from fastapi.testclient import TestClient
from app import main
from app.specialist import service
from app.config import settings
from app.auth import mint
from app.actions import seed
from app.journey import project
from app.db import Encounter, now


def prepared_encounter(database):
    resources, eid, pid = seed("triage-ready")
    snapshot = project(resources)
    with database() as db:
        encounter = Encounter(fhir_id=eid, patient_id=pid)
        db.add(encounter)
        db.flush()
        snapshot.update(
            encounter_id=encounter.id,
            run_id=encounter.run_id,
            revision=1,
            updated_at=now().isoformat(),
            freshness={"source": "webhook"},
        )
        encounter.snapshot = snapshot
        encounter.revision = 1
        db.commit()
        return encounter.id


def test_machine_status_requires_both_service_and_encounter_authorization(
    database, monkeypatch
):
    monkeypatch.setattr(settings(), "advocate_service_token", "advocate-test-only")
    eid = prepared_encounter(database)
    body = {"encounter_id": eid, "encounter_token": mint(eid)}
    with TestClient(main.app) as client:
        assert client.post("/v1/journey-status", json=body).status_code == 401
        assert (
            client.post(
                "/v1/journey-status",
                json=body,
                headers={"Authorization": "Bearer test-staff"},
            ).status_code
            == 401
        )
        headers = {"Authorization": "Bearer advocate-test-only"}
        assert (
            client.post(
                "/v1/journey-status",
                json={**body, "encounter_token": mint("other")},
                headers=headers,
            ).status_code
            == 401
        )
        response = client.post("/v1/journey-status", json=body, headers=headers)
        assert response.status_code == 200
        assert response.json()["current_step"] == "triage"
        assert response.json()["revision"] == 1
        assert all("sources" not in node for node in response.json()["nodes"])
    with database() as db:
        assert db.get(Encounter, eid).revision == 1


def test_machine_status_rejects_archived_and_unprojected_visits(database, monkeypatch):
    monkeypatch.setattr(settings(), "advocate_service_token", "advocate-test-only")
    eid = prepared_encounter(database)
    with database() as db:
        db.get(Encounter, eid).snapshot = {}
        db.commit()
    with TestClient(main.app) as client:
        body = {"encounter_id": eid, "encounter_token": mint(eid)}
        headers = {"Authorization": "Bearer advocate-test-only"}
        assert (
            client.post("/v1/journey-status", json=body, headers=headers).status_code
            == 503
        )
        with database() as db:
            db.get(Encounter, eid).active = False
            db.commit()
        assert (
            client.post("/v1/journey-status", json=body, headers=headers).status_code
            == 404
        )


def test_agent_metadata_and_base_urls_are_http_api():
    for app, host, capability, path in (
        (main.app, "advocate.trycarepath.us", "journey_status", "/v1/journey-status"),
        (
            service,
            "specialist.trycarepath.us",
            "specialist_consultation",
            "/v1/consultations",
        ),
    ):
        with TestClient(app) as client:
            card = client.get("/.well-known/agent-card.json")
            assert card.status_code == 200
            assert card.json()["protocol"] == "HTTP-API"
            assert card.json()["url"] == "https://" + host
            assert card.json()["functions"] == [
                {"id": capability, "method": "POST", "path": path}
            ]
            assert client.get("/").json() == card.json()
