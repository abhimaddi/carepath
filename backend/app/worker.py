import asyncio, logging
from datetime import timedelta, timezone
from sqlalchemy import select, delete, case
from .db import (
    Session,
    Encounter,
    Node,
    Edge,
    Source,
    Event,
    Update,
    Command,
    Job,
    now,
    uid,
)
from .journey import project, code, consultation_authorized
from .scenarios import get_scenario
from .fhir import fhir
from .config import settings
from .locks import encounter_locks

logger = logging.getLogger(__name__)


def as_utc(value):
    return (
        value.astimezone(timezone.utc)
        if value.tzinfo
        else value.replace(tzinfo=timezone.utc)
    )


async def process_event(event_id, gateway=None):
    with Session() as db:
        event = db.get(Event, event_id)
        if not event:
            return
        encounter_id = event.encounter_id
    async with encounter_locks[encounter_id]:
        await _process_event(event_id, gateway)


async def _process_event(event_id, gateway=None):
    gateway = gateway or fhir
    with Session() as db:
        event = db.get(Event, event_id)
        if not event or event.state == "processed":
            return
        encounter = db.scalar(
            select(Encounter)
            .where(Encounter.id == event.encounter_id)
            .with_for_update(key_share=True)
        )
        if not encounter.active:
            event.state = "ignored"
            db.commit()
            return
        stale_seed = event.kind == "seed" and encounter.revision > 0
        stale_reconciliation = (
            event.kind == "reconciliation"
            and encounter.reconciled_at is not None
            and as_utc(encounter.reconciled_at) >= as_utc(event.received_at)
        )
        if stale_seed or stale_reconciliation:
            event.state = "superseded"
            db.commit()
            return
        resources = await gateway.resources(encounter.fhir_id, encounter.patient_id)
        scenario = get_scenario(encounter.scenario_version)
        snapshot = project(resources, scenario)
        from .discharge import sync_fhir_source
        if snapshot.get("encounter_status") == "finished":
            snapshot["discharge_source_version"] = sync_fhir_source(db, encounter, snapshot, resources)
        # Sources are retained internally, never exposed to patient endpoints.
        for n in snapshot["nodes"]:
            node = db.scalar(
                select(Node).where(
                    Node.encounter_id == encounter.id, Node.key == n["key"]
                )
            )
            if not node:
                node = Node(encounter_id=encounter.id, key=n["key"], data={})
                db.add(node)
                db.flush()
            sources = n.pop("sources")
            node.data = dict(n)
            db.execute(delete(Source).where(Source.node_id == node.id))
            for source in sources:
                db.add(Source(node_id=node.id, **source))
        if not db.scalar(select(Edge).where(Edge.encounter_id == encounter.id)):
            for step in scenario.ordered():
                for source in step.dependencies:
                    db.add(Edge(encounter_id=encounter.id, source=source, target=step.key))
        old = {
            k: v
            for k, v in encounter.snapshot.items()
            if k
            not in ("revision", "updated_at", "freshness", "encounter_id", "run_id")
        }
        changed = snapshot != old
        if changed:
            encounter.revision += 1
            snapshot.update(
                encounter_id=encounter.id,
                run_id=encounter.run_id,
                revision=encounter.revision,
                updated_at=now().isoformat(),
                freshness={
                    "source": event.kind,
                    "received_at": event.received_at.isoformat(),
                    "integration_mode": settings().ans_mode
                    if settings().ans_mode == "fixture"
                    else "live",
                },
            )
            encounter.snapshot = snapshot
            db.add(
                Update(
                    encounter_id=encounter.id,
                    revision=encounter.revision,
                    snapshot=snapshot,
                    event_id=event.id,
                )
            )
        tags = {
            t["code"]
            for r in resources
            for t in r.get("meta", {}).get("tag", [])
            if t.get("system") == "https://trycarepath.us/command"
        }
        for command in db.scalars(
            select(Command).where(
                Command.encounter_id == encounter.id,
                Command.state.in_(["pending", "fhir_committed"]),
            )
        ):
            if command.id in tags:
                command.state = "projected"
        {code(r): r for r in resources if r["resourceType"] == "Task"}
        orders = {
            code(r): r for r in resources if r["resourceType"] == "ServiceRequest"
        }
        orders.get("consultation", {})
        ready = (
            next((n for n in snapshot["nodes"] if n["key"] == "consultation"), {}).get("status")
            == "pending"
        )
        if (
            ready
            and consultation_authorized(resources)
            and settings().ans_mode != "disabled"
        ):
            key = f"{encounter.run_id}:consultation"
            if not db.scalar(select(Job).where(Job.key == key)):
                db.add(
                    Job(
                        encounter_id=encounter.id,
                        key=key,
                        payload={"request_id": uid()},
                    )
                )
        event.state = "processed"
        event.error = None
        encounter.reconciled_at = now()
        db.commit()


async def run_worker():
    while True:
        try:
            with Session() as db:
                for enc in db.scalars(
                    select(Encounter).where(Encounter.active == True)
                ):
                    last = enc.reconciled_at
                    if (
                        not last
                        or (now() - as_utc(last)).total_seconds()
                        >= settings().reconciliation_seconds
                    ):
                        if not db.scalar(
                            select(Event).where(
                                Event.encounter_id == enc.id, Event.state == "pending"
                            )
                        ):
                            db.add(
                                Event(
                                    dedupe_key=uid(),
                                    encounter_id=enc.id,
                                    kind="reconciliation",
                                    payload={},
                                )
                            )
                db.commit()
                ids = list(
                    db.scalars(
                        select(Event.id)
                        .where(Event.state == "pending", Event.next_attempt_at <= now())
                        .order_by(
                            case((Event.kind == "webhook", 0), else_=1),
                            Event.received_at,
                        )
                        .limit(20)
                    )
                )
            for eid in ids:
                try:
                    await process_event(eid)
                except Exception as exc:
                    logger.warning("Event processing failed: %s", type(exc).__name__)
                    with Session() as db:
                        event = db.get(Event, eid)
                        event.attempts += 1
                        event.error = type(exc).__name__
                        event.next_attempt_at = now() + timedelta(
                            seconds=min(60, 2 ** min(event.attempts, 6))
                        )
                        db.commit()
            from .network import process_jobs

            await process_jobs()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Worker iteration failed")
        await asyncio.sleep(0.5)
