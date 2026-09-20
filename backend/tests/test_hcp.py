"""Presenter auth/actions use isolated fixture consultations, never live services."""
from uuid import UUID
import time
from fastapi.testclient import TestClient
from app import hcp, specialist, main
from app.config import settings

HOST = "https://specialist.trycarepath.us"


def setup_inbox(database, monkeypatch):
    monkeypatch.setattr(specialist, "Session", database)
    monkeypatch.setattr(settings(), "hcp_staff_token", "test-staff")
    receipt = specialist.submit(specialist.ConsultationInput(
        request_id="hcp-fixture", case_token="private-case-value",
        capability="specialist_consultation", context={"request": "Synthetic consultation"}
    ))["receipt_id"]
    return TestClient(specialist.service, base_url=HOST), receipt


def sign_in(client, receipt):
    ticket = hcp.create_ticket("test-staff", UUID(receipt))
    response = client.post("/hcp/api/v1/auth/session", data={"ticket": ticket}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == f"/hcp?receipt={receipt}"
    cookie = response.headers["set-cookie"]
    assert all(value in cookie for value in ("HttpOnly", "Secure", "SameSite=strict", "Path=/hcp"))
    assert "test-staff" not in cookie
    assert client.post("/hcp/api/v1/auth/session", data={"ticket": ticket}, follow_redirects=False).status_code == 401


def test_readonly_authenticated_inbox(database, monkeypatch):
    client, receipt = setup_inbox(database, monkeypatch)
    assert client.get("/hcp/api/v1/hcp/consultations").status_code == 401
    sign_in(client, receipt)
    response = client.get(f"/hcp/api/v1/hcp/consultations?receipt={receipt}")
    assert response.status_code == 200
    assert response.json()[0]["status"] == "received"
    assert "case_token" not in response.text and "private-case-value" not in response.text
    assert "test-staff" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert specialist.status(receipt)["response"] is None
    assert client.get("/hcp/api/v1/hcp/consultations?receipt=00000000-0000-0000-0000-000000000000").json() == []


def test_real_operations_on_fixture_only(database, monkeypatch):
    client, receipt = setup_inbox(database, monkeypatch)
    path = f"/hcp/api/v1/hcp/consultations/{receipt}"
    assert client.post(path, json={"status": "accepted"}, headers={"Origin": HOST}).status_code == 401
    sign_in(client, receipt)
    assert client.post(path, json={"status": "accepted"}, headers={"Origin": "https://untrusted.invalid"}).status_code == 403
    assert specialist.status(receipt)["status"] == "received"
    assert client.post(path, json={"status": "completed", "response": "Synthetic"}, headers={"Origin": HOST}).status_code == 409
    assert client.post(path, json={"status": "accepted"}, headers={"Origin": HOST}).json() == {"status": "accepted"}
    assert client.post(path, json={"status": "completed", "response": "Synthetic specialist input"}, headers={"Origin": HOST}).json() == {"status": "completed"}
    assert specialist.status(receipt)["response"] == "Synthetic specialist input"


def test_handoff_requires_existing_staff_session_and_cannot_be_forged(database, monkeypatch):
    remote, receipt = setup_inbox(database, monkeypatch)
    local = TestClient(main.app)
    assert local.post("/api/v1/hcp/session", json={"receipt": receipt}).status_code == 401
    reply = local.post("/api/v1/hcp/session", json={"receipt": receipt}, headers={"Authorization": "Bearer test-staff"})
    assert reply.status_code == 200
    ticket = reply.json()["ticket"]
    assert "test-staff" not in ticket
    assert remote.post("/hcp/api/v1/auth/session", data={"ticket": ticket + "bad"}).status_code == 401
    assert remote.post("/hcp/api/v1/auth/session", data={"ticket": "invalid"}).status_code == 401
    monkeypatch.setattr(hcp.time, "time", lambda: 9999999999)
    assert remote.post("/hcp/api/v1/auth/session", data={"ticket": ticket}).status_code == 401


def test_original_local_fixture_inbox_preserved(database, monkeypatch):
    _, receipt = setup_inbox(database, monkeypatch)
    client = TestClient(main.app, headers={"Authorization": "Bearer test-staff"})
    assert client.get("/api/v1/hcp/consultations").json()[0]["id"] == receipt
    assert client.post(f"/api/v1/hcp/consultations/{receipt}", json={"status": "accepted"}).json() == {"status": "accepted"}
