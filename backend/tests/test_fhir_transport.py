import asyncio
from app.fhir import Medplum


def test_transaction_resolves_server_assigned_ids_and_preserves_version_checks(
    monkeypatch,
):
    gateway = Medplum()
    resources = [
        {
            "resourceType": "Task",
            "id": "new-task",
            "encounter": {"reference": "Encounter/existing"},
        },
        {
            "resourceType": "Encounter",
            "id": "existing",
            "meta": {"versionId": "opaque-version"},
            "reasonReference": [{"reference": "Task/new-task"}],
        },
    ]

    async def request(method, path, **kwargs):
        entries = kwargs["json"]["entry"]
        assert entries[0]["request"] == {"method": "POST", "url": "Task"}
        assert "id" not in entries[0]["resource"]
        assert entries[1]["request"]["ifMatch"] == 'W/"opaque-version"'
        assert (
            entries[1]["resource"]["reasonReference"][0]["reference"]
            == entries[0]["fullUrl"]
        )
        return {
            "type": "transaction-response",
            "entry": [
                {
                    "response": {
                        "status": "201 Created",
                        "location": "Task/server-task/_history/v1",
                        "etag": 'W/"v1"',
                    }
                },
                {
                    "response": {
                        "status": "200 OK",
                        "location": "Encounter/existing/_history/v2",
                        "etag": 'W/"v2"',
                    }
                },
            ],
        }

    monkeypatch.setattr(gateway, "request", request)
    asyncio.run(gateway.transaction(resources))
    assert resources[0]["id"] == "server-task"
    assert resources[1]["reasonReference"][0]["reference"] == "Task/server-task"
    assert resources[1]["meta"]["versionId"] == "v2"


def test_postgres_projection_lock_allows_webhook_insert(database):
    import pytest
    from sqlalchemy import select, text
    from app.db import Encounter, Event

    with database() as setup:
        if setup.bind.dialect.name != "postgresql":
            pytest.skip("Requires real PostgreSQL")
        encounter = Encounter(fhir_id="lock-test", patient_id="synthetic")
        setup.add(encounter)
        setup.commit()
        eid = encounter.id
    with database() as processor, database() as ingress:
        processor.scalar(
            select(Encounter).where(Encounter.id == eid).with_for_update(key_share=True)
        )
        ingress.execute(text("SET LOCAL lock_timeout = '500ms'"))
        ingress.add(
            Event(encounter_id=eid, kind="webhook", dedupe_key="lock-event", payload={})
        )
        ingress.commit()


def test_reconciliation_preserves_timezone_instant():
    from datetime import datetime, timedelta, timezone
    from app.worker import as_utc

    local = datetime(2026, 9, 19, 14, 0, tzinfo=timezone(timedelta(hours=-4)))
    assert as_utc(local) == datetime(2026, 9, 19, 18, 0, tzinfo=timezone.utc)
    assert as_utc(datetime(2026, 9, 19, 18, 0)) == as_utc(local)
