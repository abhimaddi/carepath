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
