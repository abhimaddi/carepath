from copy import deepcopy
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app import main
from app.actions import seed
from app.db import Encounter, Event, Command, Update
from app.worker import process_event
from app.auth import mint


class FixtureFHIR:
    def __init__(self, resources):
        self.store = {r["id"]: deepcopy(r) for r in resources}
        for r in self.store.values():
            r.setdefault("meta", {})["versionId"] = "opaque-v1"

    async def resources(self, e, p):
        return deepcopy(list(self.store.values()))

    async def transaction(self, resources):
        for r in resources:
            r = deepcopy(r)
            r.setdefault("meta", {})["versionId"] = "opaque-v2"
            self.store[r["id"]] = r
        return {"resourceType": "Bundle", "type": "transaction-response"}


@pytest.mark.asyncio
async def test_staff_fhir_webhook_projection_idempotency(database, monkeypatch):
    resources, e, p = seed("triage-ready")
    gateway = FixtureFHIR(resources)
    monkeypatch.setattr(main, "fhir", gateway)
    with database() as db:
        enc = Encounter(fhir_id=e, patient_id=p)
        db.add(enc)
        db.flush()
        eid = enc.id
        event = Event(dedupe_key="seed", encounter_id=eid, kind="seed", payload={})
        db.add(event)
        db.commit()
        event_id = event.id
    await process_event(event_id, gateway)
    with TestClient(main.app) as client:
        headers = {
            "Authorization": "Bearer test-staff",
            "Idempotency-Key": "triage-once",
        }
        response = client.post(
            f"/api/v1/staff/encounters/{eid}/actions",
            headers=headers,
            json={"action": "complete_triage", "expected_revision": 1},
        )
        assert response.status_code == 202, response.text
        cmd = response.json()["command_id"]
        with database() as db:
            assert (
                db.get(Encounter, eid).snapshot["current_step"] == "triage"
            )  # command cannot project
        changed = [
            r
            for r in gateway.store.values()
            if any(t.get("code") == cmd for t in r.get("meta", {}).get("tag", []))
        ]
        event_ids = []
        for r in changed:
            result = client.post(
                "/api/v1/webhooks/fhir",
                headers={"Authorization": "Bearer test-hook"},
                json=r,
            )
            assert result.status_code == 200
            event_ids.append(result.json()["event_id"])
            assert client.post(
                "/api/v1/webhooks/fhir",
                headers={"Authorization": "Bearer test-hook"},
                json=r,
            ).json()["duplicate"]
        for event_id in reversed(event_ids):
            await process_event(event_id, gateway)
        with database() as db:
            enc = db.get(Encounter, eid)
            assert enc.snapshot["current_step"] == "evaluation"
            assert enc.revision == 2
            assert db.get(Command, cmd).state == "projected"
            assert len(list(db.scalars(select(Update)))) == 2
        repeated = client.post(
            f"/api/v1/staff/encounters/{eid}/actions",
            headers=headers,
            json={"action": "complete_triage", "expected_revision": 1},
        )
        assert repeated.json()["command_id"] == cmd
        client.cookies.set("carepath_patient", mint(eid))
        response = client.get(f"/api/v1/journeys/{eid}")
        assert (
            response.status_code == 200
            and response.json()["current_step"] == "evaluation"
        )
        assert client.get("/api/v1/journeys/someone-else").status_code == 401
        assert client.post("/api/v1/webhooks/fhir", json=changed[0]).status_code == 401
        assert (
            client.post(
                f"/api/v1/journeys/{eid}/ask",
                json={"question_id": "why_waiting", "journey_revision": 1},
            ).status_code
            == 409
        )


@pytest.mark.asyncio
async def test_old_run_event_is_ignored(database):
    resources, e, p = seed()
    gateway = FixtureFHIR(resources)
    with database() as db:
        enc = Encounter(fhir_id=e, patient_id=p, active=False)
        db.add(enc)
        db.flush()
        event = Event(dedupe_key="old", encounter_id=enc.id, kind="webhook", payload={})
        db.add(event)
        db.commit()
        eid = event.id
    await process_event(eid, gateway)
    with database() as db:
        assert db.get(Event, eid).state == "ignored"


@pytest.mark.asyncio
async def test_queued_seed_cannot_project_later_staff_change(database, monkeypatch):
    resources, e, p = seed("triage-ready")
    with database() as db:
        enc = Encounter(fhir_id=e, patient_id=p, revision=1)
        db.add(enc)
        db.flush()
        event = Event(
            dedupe_key="late-seed", encounter_id=enc.id, kind="seed", payload={}
        )
        db.add(event)
        db.commit()
        eid = event.id

    class MustNotRead:
        async def resources(self, *args):
            raise AssertionError("Stale seed must not re-read newer facts")

    await process_event(eid, MustNotRead())
    with database() as db:
        assert db.get(Event, eid).state == "superseded"
