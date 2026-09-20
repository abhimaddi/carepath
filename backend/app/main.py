import asyncio, contextlib, hmac, json
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .config import settings
from .db import Session, Encounter, Event, Command, Interaction, now, uid
from .auth import staff, patient, mint, advocate_service, verify_encounter_token
from .actions import seed, allowed, apply_action
from .fhir import fhir
from .advocate import answer_question
from .advocate_provider import ConversationTurn
from .journey_queries import JourneyContext
from .worker import run_worker
from .locks import encounter_locks
from .discharge_models import DischargeView, DischargeTextInput, DischargeGenerateInput
from .discharge import read_discharge, save_patient_source, generate_discharge


@asynccontextmanager
async def lifespan(app):
    worker = asyncio.create_task(run_worker()) if settings().worker_enabled else None
    yield
    if worker:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker


app = FastAPI(title="CarePath", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings().public_app_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization", "Idempotency-Key"],
)


@app.middleware("http")
async def origin_guard(request, call_next):
    if (
        request.method == "POST"
        and request.headers.get("origin")
        and request.headers["origin"] != settings().public_app_origin
    ):
        return JSONResponse(
            {
                "code": "invalid_origin",
                "message": "Origin not allowed",
                "retryable": False,
                "correlation_id": uid(),
            },
            403,
        )
    return await call_next(request)


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return JSONResponse(
        {
            "code": f"http_{exc.status_code}",
            "message": str(exc.detail),
            "retryable": exc.status_code >= 500,
            "correlation_id": uid(),
        },
        exc.status_code,
    )


class SessionInput(BaseModel):
    token: str


class ActionInput(BaseModel):
    action: str
    expected_revision: int = Field(ge=0)


class ResetInput(BaseModel):
    preset: Literal["check-in", "triage-ready"] = "check-in"


class AskInput(BaseModel):
    history: list[ConversationTurn] = Field(default_factory=list, max_length=6)
    question_id: Literal["current_wait", "why_waiting", "what_next", "patient_action", "recent_progress"] | None = None
    question: str | None = Field(default=None, min_length=1, max_length=1000)
    journey_revision: int = Field(ge=1)

    @model_validator(mode="after")
    def one_question(self):
        if (self.question_id is None) == (self.question is None) or (self.question is not None and not self.question.strip()):
            raise ValueError("Provide either question or question_id")
        return self


class NodeView(BaseModel):
    key: str
    label: str
    status: str
    phase: str | None
    blocker_keys: list[str]
    started_at: str | None
    completed_at: str | None
    unknown: bool
    dependencies: list[str] = Field(default_factory=list)
    visible: bool = True
    patient_action_required: bool = False
    patient_instruction: str | None = None


class AdvocateAnswer(BaseModel):
    question_id: str
    revision: int
    answer: str
    what_next: str
    patient_instruction: str | None
    supporting_node_ids: list[str]
    mode: Literal["deterministic", "provider"]
    fallback: bool


class Snapshot(BaseModel):
    discharge_source_version: str | None = None
    scenario_version: str = "maya-v1"
    journey_context: JourneyContext | None = None
    encounter_id: str
    run_id: str
    revision: int
    updated_at: str
    patient_display_name: str
    encounter_status: str
    current_step: str | None
    current_status: str
    current_blocker: str | None
    blockers: list[str]
    next_step: str | None
    patient_action_required: bool | None
    patient_instruction: str | None
    nodes: list[NodeView]
    team: list[dict]
    freshness: dict


def lookup(db, id):
    e = db.get(Encounter, id)
    if not e or not e.active:
        raise HTTPException(404, "Encounter not found or archived")
    return e


def cookie(response, name, value):
    response.set_cookie(
        name,
        value,
        httponly=True,
        secure=settings().public_api_origin.startswith("https:"),
        samesite="lax",
        max_age=86400,
    )


@app.get("/health")
def health():
    return {
        "status": "ok",
        "fhir_configured": bool(settings().medplum_client_id),
        "ans_mode": settings().ans_mode,
    }


@app.post("/api/v1/auth/staff")
def staff_login(body: SessionInput):
    if not settings().staff_token or not hmac.compare_digest(
        body.token, settings().staff_token
    ):
        raise HTTPException(401, "Invalid staff token")
    response = JSONResponse({"ok": True})
    cookie(response, "carepath_staff", body.token)
    return response


@app.post("/api/v1/auth/patient/{id}")
def patient_login(id: str, body: SessionInput):
    # Validate via the same token validation as a cookie without issuing a broader session.
    scope = {
        "type": "http",
        "headers": [(b"cookie", f"carepath_patient={body.token}".encode())],
    }
    patient(Request(scope), id)
    with Session() as db:
        lookup(db, id)
    response = JSONResponse({"ok": True})
    cookie(response, "carepath_patient", body.token)
    return response


class JourneyStatusInput(BaseModel):
    encounter_id: str = Field(min_length=1, max_length=100)
    encounter_token: str = Field(min_length=1, max_length=4096, repr=False)


@app.post(
    "/v1/journey-status",
    response_model=Snapshot,
    dependencies=[Depends(advocate_service)],
)
def machine_journey_status(body: JourneyStatusInput):
    """Read committed deterministic workflow state with service and encounter authorization."""
    verify_encounter_token(body.encounter_token, body.encounter_id)
    with Session() as db:
        encounter = lookup(db, body.encounter_id)
        if not encounter.snapshot:
            raise HTTPException(503, "Waiting for the first FHIR update")
        return encounter.snapshot


@app.get("/api/v1/journeys/{id}", response_model=Snapshot)
def journey(id: str, request: Request):
    patient(request, id)
    with Session() as db:
        e = lookup(db, id)
        if not e.snapshot:
            raise HTTPException(503, "Waiting for the first FHIR update")
        return e.snapshot


@app.get("/api/v1/journeys/{id}/live")
async def live(id: str, request: Request):
    patient(request, id)
    with Session() as db:
        lookup(db, id)

    async def stream():
        cursor = request.headers.get("last-event-id", "")
        heartbeat = 0
        while not await request.is_disconnected():
            message = None
            archived = False
            with Session() as db:
                e = db.get(Encounter, id)
                archived = not e or not e.active
                if not archived:
                    revision = f"{e.run_id}:{e.revision}"
                    if e.snapshot and revision != cursor:
                        message = f"event: journey.updated\nid: {revision}\ndata: {json.dumps(e.snapshot)}\n\n"
                        cursor = revision
            # Never hold a database transaction while a slow client receives a chunk.
            if archived:
                yield "event: journey.archived\ndata: {}\n\n"
                return
            if message:
                yield message
            heartbeat += 1
            if heartbeat >= 30:
                yield ": heartbeat\n\n"
                heartbeat = 0
            await asyncio.sleep(0.5)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@app.get("/api/v1/journeys/{id}/discharge", response_model=DischargeView, response_model_exclude_none=True)
def discharge_read(id: str, request: Request):
    patient(request, id)
    return read_discharge(id)


@app.post("/api/v1/journeys/{id}/discharge/source", response_model=DischargeView, response_model_exclude_none=True)
def discharge_source(id: str, body: DischargeTextInput, request: Request):
    patient(request, id)
    return save_patient_source(id, body.text)


@app.post("/api/v1/journeys/{id}/discharge/generate", response_model=DischargeView, response_model_exclude_none=True)
async def discharge_generate(id: str, body: DischargeGenerateInput, request: Request):
    patient(request, id)
    key = request.headers.get("Idempotency-Key", "")
    if not 8 <= len(key) <= 128:
        raise HTTPException(422, "An Idempotency-Key is required")
    return await generate_discharge(id, body.source_fingerprint, key)


@app.post("/api/v1/journeys/{id}/ask", response_model=AdvocateAnswer)
async def ask(id: str, body: AskInput, request: Request):
    patient(request, id)
    with Session() as db:
        e = lookup(db, id)
        if body.journey_revision != e.revision:
            raise HTTPException(409, "Journey changed; refresh your question")
        if not e.snapshot:
            raise HTTPException(503, "Waiting for the first FHIR update")
        snapshot = e.snapshot
    discharge = read_discharge(id).model_dump(exclude_none=True) if snapshot.get("encounter_status") == "finished" else None
    result = await answer_question(snapshot, body.question or body.question_id,
                                   history=[turn.model_dump() for turn in body.history], discharge=discharge)
    if discharge is not None and read_discharge(id).source_fingerprint != discharge.get("source_fingerprint"):
        raise HTTPException(409, "Discharge instructions changed; ask again using the latest source")
    # Never present an answer to a superseded revision as current.
    with Session() as db:
        if lookup(db, id).revision != body.journey_revision:
            raise HTTPException(409, "Journey changed; ask again using the latest update")
    return result


@app.get("/api/v1/staff/encounters/{id}", dependencies=[Depends(staff)])
async def staff_state(id: str):
    with Session() as db:
        e = lookup(db, id)
        resources = await fhir.resources(e.fhir_id, e.patient_id)
        return {
            "encounter_id": id,
            "revision": e.revision,
            "snapshot": e.snapshot,
            "allowed_actions": allowed(resources),
            "patient_url": f"{settings().public_app_origin}/patient/{id}#token={mint(id)}",
            "commands": [
                {"id": c.id, "action": c.action, "state": c.state, "error": c.error}
                for c in db.scalars(select(Command).where(Command.encounter_id == id))
            ],
        }


@app.post(
    "/api/v1/staff/encounters/{id}/actions",
    status_code=202,
    dependencies=[Depends(staff)],
)
async def action(id: str, body: ActionInput, request: Request):
    key = request.headers.get("idempotency-key")
    if not key or len(key) > 200:
        raise HTTPException(422, "Idempotency-Key is required (max 200 characters)")
    async with encounter_locks[id]:
        with Session() as db:
            e = db.scalar(
                select(Encounter)
                .where(Encounter.id == id)
                .with_for_update(key_share=True)
            )
            if not e or not e.active:
                raise HTTPException(404, "Encounter not found")
            previous = db.scalar(
                select(Command).where(
                    Command.encounter_id == id, Command.idempotency_key == key
                )
            )
            if previous:
                if previous.action != body.action:
                    raise HTTPException(
                        409, "Idempotency key reused for a different action"
                    )
                return {"command_id": previous.id, "state": previous.state}
            if e.revision != body.expected_revision:
                raise HTTPException(409, "Journey revision has changed")
            command = Command(encounter_id=id, idempotency_key=key, action=body.action)
            db.add(command)
            db.flush()
            try:
                resources = await fhir.resources(e.fhir_id, e.patient_id)
                updates = apply_action(resources, body.action, command.id)
            except ValueError as exc:
                raise HTTPException(409, str(exc))
            except Exception:
                raise HTTPException(503, "FHIR is unavailable")
            command.references = [f"{r['resourceType']}/{r['id']}" for r in updates]
            # Persist intent before external write. Pending commands recover via FHIR command tags.
            db.commit()
            try:
                await fhir.transaction(updates)
            except Exception:
                command.error = (
                    "FHIR write not confirmed; check source state before retrying"
                )
                db.commit()
                raise HTTPException(503, command.error)
            db.refresh(command)
            command.references = [f"{r['resourceType']}/{r['id']}" for r in updates]
            if command.state != "projected":
                command.state = "fhir_committed"
            db.commit()
            return {"command_id": command.id, "state": command.state}


@app.get("/api/v1/staff/commands/{id}", dependencies=[Depends(staff)])
def command(id: str):
    with Session() as db:
        c = db.get(Command, id)
        if not c:
            raise HTTPException(404, "Command not found")
        return {
            "id": c.id,
            "state": c.state,
            "references": c.references,
            "error": c.error,
        }


@app.post("/api/v1/webhooks/fhir")
async def webhook(request: Request):
    secret = settings().webhook_secret
    if not secret or not hmac.compare_digest(
        request.headers.get("authorization", ""), f"Bearer {secret}"
    ):
        raise HTTPException(401, "Invalid webhook authorization")
    raw = await request.body()
    if len(raw) > 1_000_000:
        raise HTTPException(413, "Payload too large")
    try:
        r = json.loads(raw)
        kind = r["resourceType"]
        rid = r["id"]
        version = r["meta"]["versionId"]
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, "Expected versioned FHIR resource")
    if kind not in (
        "Encounter",
        "Task",
        "ServiceRequest",
        "DiagnosticReport",
        "Communication",
    ):
        raise HTTPException(422, "Unsupported resource type")
    ref = (
        rid
        if kind == "Encounter"
        else r.get("encounter", {}).get("reference", "").removeprefix("Encounter/")
    )
    with Session() as db:
        e = db.scalar(
            select(Encounter).where(Encounter.fhir_id == ref, Encounter.active == True)
        )
        if not e:
            return {"ignored": True}
        event = Event(
            dedupe_key=f"{kind}/{rid}/{version}",
            encounter_id=e.id,
            kind="webhook",
            payload=r,
        )
        db.add(event)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return {"duplicate": True}
        return {"event_id": event.id}


class DemoCurrent(BaseModel):
    encounter_id: str | None
    fhir_destination: str


@app.get("/api/v1/staff/demo/current", response_model=DemoCurrent, dependencies=[Depends(staff)])
def demo_current():
    """Read-only presentation entry point; no new encounter or workflow mutation."""
    from urllib.parse import urlsplit

    with Session() as db:
        ids = list(db.scalars(select(Encounter.id).where(Encounter.active == True)))
        if len(ids) > 1:
            raise HTTPException(409, "Multiple active encounters; use Staff to select or reset the demo")
        host = urlsplit(settings().medplum_base_url).hostname
        return {
            "encounter_id": ids[0] if ids else None,
            "fhir_destination": "Hosted Medplum" if host == "api.medplum.com" else "Configured FHIR server",
        }


@app.post("/api/v1/staff/demo/reset", dependencies=[Depends(staff)])
async def reset(body: ResetInput):
    resources, eid, pid = seed(body.preset)
    with Session() as db:
        e = Encounter(fhir_id=eid, patient_id=pid, reconciled_at=now())
        db.add(e)
        db.commit()
        id = e.id
    try:
        await fhir.transaction(resources)
    except Exception:
        with Session() as db:
            e = db.get(Encounter, id)
            e.active = False
            db.commit()
        raise HTTPException(503, "FHIR seed failed")
    with Session() as db:
        created = db.get(Encounter, id)
        created.fhir_id = next(
            r["id"] for r in resources if r["resourceType"] == "Encounter"
        )
        created.patient_id = next(
            r["id"] for r in resources if r["resourceType"] == "Patient"
        )
        for old in db.scalars(select(Encounter).where(Encounter.id != id)):
            old.active = False
        # Seed reconciliation is explicit; subsequent triage acceptance requires webhook.
        db.add(Event(dedupe_key=uid(), encounter_id=id, kind="seed", payload={}))
        db.commit()
    return {
        "encounter_id": id,
        "patient_url": f"{settings().public_app_origin}/patient/{id}#token={mint(id)}",
        "staff_url": f"{settings().public_app_origin}/staff/{id}",
    }


@app.get("/api/v1/network/encounters/{id}", dependencies=[Depends(staff)])
def network(id: str):
    with Session() as db:
        lookup(db, id)
        return {
            "mode": settings().ans_mode,
            "identities": [settings().advocate_host, settings().specialist_host],
            "interactions": [
                {
                    "id": i.id,
                    "stage": i.stage,
                    "data": i.data,
                    "mode": i.mode,
                    "created_at": i.created_at.isoformat(),
                }
                for i in db.scalars(
                    select(Interaction)
                    .where(Interaction.encounter_id == id)
                    .order_by(Interaction.created_at)
                )
            ],
        }


from .hcp import create_ticket
from uuid import UUID


class HcpSessionInput(BaseModel):
    receipt: UUID


@app.post("/api/v1/hcp/session", dependencies=[Depends(staff)])
def hcp_session(body: HcpSessionInput):
    response = JSONResponse({"ticket": create_ticket(settings().staff_token, body.receipt)})
    response.headers["Cache-Control"] = "no-store"
    return response


from .specialist import ResponseInput, list_consultations, respond


@app.get("/api/v1/hcp/consultations", dependencies=[Depends(staff)])
def hcp_list():
    return list_consultations()


@app.post("/api/v1/hcp/consultations/{id}", dependencies=[Depends(staff)])
def hcp_respond(id: str, body: ResponseInput):
    return respond(id, body)


@app.get("/", include_in_schema=False)
@app.get("/.well-known/agent-card.json")
def advocate_card():
    return {
        "name": "CarePath Advocate",
        "url": f"https://{settings().advocate_host}",
        "version": "1.0.0",
        "protocol": "HTTP-API",
        "capabilities": ["journey_status"],
        "functions": [
            {"id": "journey_status", "method": "POST", "path": "/v1/journey-status"}
        ],
        "authentication": {
            "scheme": "Bearer",
            "encounter_scope": "encounter_token in request body",
        },
        "synthetic": True,
    }
