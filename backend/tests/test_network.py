import pytest
from app.network import ANSAdapter
from app.specialist import ConsultationInput, ResponseInput
from app import specialist


@pytest.mark.asyncio
async def test_verification_fails_closed(monkeypatch):
    adapter = ANSAdapter()

    async def forged(operation, payload):
        return {
            "identity_valid": True,
            "registration_active": True,
            "certificate_valid": False,
            "endpoint_bound": True,
            "capability_compatible": True,
        }

    monkeypatch.setattr(adapter, "call", forged)
    with pytest.raises(RuntimeError, match="verification failed"):
        await adapter.verify({"identity": "unverified"})


def test_specialist_idempotency_and_human_transition(database, monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setattr(specialist, "Session", database)
    body = ConsultationInput(
        request_id="once",
        case_token="synthetic",
        capability="specialist_consultation",
        context={"request": "Synthetic input"},
    )
    first = specialist.submit(body)
    second = specialist.submit(body)
    assert first["receipt_id"] == second["receipt_id"]
    with pytest.raises(HTTPException) as exc:
        specialist.respond(first["receipt_id"], ResponseInput(status="completed"))
    assert exc.value.status_code == 409
    specialist.respond(first["receipt_id"], ResponseInput(status="accepted"))
    specialist.respond(
        first["receipt_id"],
        ResponseInput(status="completed", response="Synthetic response"),
    )
    assert specialist.status(first["receipt_id"])["status"] == "completed"
    with pytest.raises(HTTPException):
        specialist.submit(body.model_copy(update={"case_token": "different"}))


@pytest.mark.asyncio
async def test_receipt_survives_next_poll_and_phases_follow_fhir(database, monkeypatch):
    from app import network
    from app.config import settings
    from app.db import Encounter, Job, Interaction, now
    from app.journey import project
    from test_journey import diagnostic_fixture, advance
    from test_pipeline import FixtureFHIR
    from sqlalchemy import select

    rs = diagnostic_fixture()
    for action in [
        "complete_bloodwork",
        "order_ct",
        "authorize_consultation",
        "start_ct",
        "complete_ct",
        "publish_imaging_report",
    ]:
        rs = advance(rs, action)
    enc = next(r for r in rs if r["resourceType"] == "Encounter")
    gateway = FixtureFHIR(rs)
    monkeypatch.setattr(network, "fhir", gateway)
    monkeypatch.setattr(settings(), "ans_mode", "fixture")
    calls = []
    remote = {"status": "received"}

    async def call(self, operation, payload):
        calls.append(operation)
        if operation == "discover":
            return {"candidates": [{"identity": "fixture-specialist"}]}
        if operation == "verify":
            return dict.fromkeys(
                [
                    "identity_valid",
                    "registration_active",
                    "certificate_valid",
                    "endpoint_bound",
                    "capability_compatible",
                ],
                True,
            )
        if operation == "submit_consultation":
            return {"receipt_id": "stable-receipt", "status": "received"}
        return dict(remote)

    monkeypatch.setattr(ANSAdapter, "call", call)
    with database() as db:
        e = Encounter(
            fhir_id=enc["id"], patient_id=enc["subject"]["reference"].split("/")[-1]
        )
        db.add(e)
        db.flush()
        job = Job(
            encounter_id=e.id,
            key="one-consultation",
            payload={"request_id": "stable-request"},
        )
        db.add(job)
        db.commit()
        jid = job.id

    async def poll():
        with database() as db:
            db.get(Job, jid).next_attempt_at = now()
            db.commit()
        await network.process_jobs()

    await poll()
    with database() as db:
        assert db.get(Job, jid).payload["receipt"]["receipt_id"] == "stable-receipt"
    await poll()
    assert calls.count("submit_consultation") == 1
    remote["status"] = "accepted"
    await poll()
    node = next(
        n
        for n in project(list(gateway.store.values()))["nodes"]
        if n["key"] == "consultation"
    )
    assert node["phase"] == "acknowledged"
    remote.update(status="completed", response="Synthetic specialist input")
    await poll()
    node = next(
        n
        for n in project(list(gateway.store.values()))["nodes"]
        if n["key"] == "consultation"
    )
    assert (
        node["status"] == "completed" and node["phase"] == "specialist-input-received"
    )
    with database() as db:
        assert db.get(Job, jid).state == "completed"
        assert [i.stage for i in db.scalars(select(Interaction))] == [
            "discovered",
            "verified",
            "submitted",
            "acknowledged",
            "completed",
        ]
