"""Configuration guard tests; these never count as hosted integration acceptance."""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import validate_medplum
import configure_medplum


def config(**overrides):
    values = dict(
        medplum_base_url="https://api.medplum.com",
        medplum_project_id="project-a",
        medplum_client_id="client-a",
        medplum_client_secret="test-only",
    )
    return SimpleNamespace(**(values | overrides))


def test_preflight_missing_configuration_never_connects(monkeypatch):
    monkeypatch.setattr(
        validate_medplum, "settings", lambda: config(medplum_client_secret="")
    )
    with pytest.raises(ValueError, match="MEDPLUM_CLIENT_SECRET"):
        asyncio.run(validate_medplum.validate())


def test_preflight_rejects_wrong_project(monkeypatch):
    monkeypatch.setattr(validate_medplum, "settings", config)

    async def request(*args, **kwargs):
        return {"project": {"id": "other-project"}, "profile": {"id": "client-a"}}

    monkeypatch.setattr(validate_medplum.fhir, "request", request)
    with pytest.raises(ValueError, match="project does not match"):
        asyncio.run(validate_medplum.validate())


def test_preflight_checks_search_access_without_printing_records(monkeypatch, capsys):
    monkeypatch.setattr(validate_medplum, "settings", config)
    seen = []

    async def request(method, path, **kwargs):
        seen.append((method, path, kwargs))
        return (
            {"project": {"id": "project-a"}, "profile": {"id": "client-a"}}
            if path == "/auth/me"
            else {"resourceType": "Bundle"}
        )

    monkeypatch.setattr(validate_medplum.fhir, "request", request)
    asyncio.run(validate_medplum.validate())
    assert len(seen) == 9
    assert seen[0][1] == "/auth/me"
    assert all(item[2]["params"]["_summary"] == "count" for item in seen[1:])
    assert "test-only" not in capsys.readouterr().out


def test_subscription_setup_reuses_remote_id_and_version(monkeypatch):
    monkeypatch.setattr(
        configure_medplum,
        "settings",
        lambda: SimpleNamespace(
            public_webhook_url="https://api.trycarepath.us/api/v1/webhooks/fhir",
            public_api_origin="https://api.trycarepath.us",
            webhook_secret="hook-test",
        ),
    )

    async def validate():
        pass

    monkeypatch.setattr(configure_medplum, "validate", validate)
    writes = []

    async def request(method, path, **kwargs):
        if method == "GET":
            return {
                "entry": [
                    {
                        "resource": {
                            "resourceType": "Subscription",
                            "id": "remote-id",
                            "meta": {"versionId": "opaque-v"},
                        }
                    }
                ]
            }
        writes.append((method, path, kwargs))
        return kwargs["json"]

    monkeypatch.setattr(configure_medplum.fhir, "request", request)
    asyncio.run(configure_medplum.main())
    assert len(writes) == 5
    assert all(
        method == "PUT"
        and path.endswith("/remote-id")
        and body["headers"]["If-Match"] == 'W/"opaque-v"'
        for method, path, body in writes
    )


def test_ans_preflight_reports_missing_names_only():
    from app.config import Settings
    from validate_ans import configuration_errors

    s = Settings(
        _env_file=None,
        ans_base_url="",
        ans_executable="",
        ans_api_key="",
        ans_api_secret="",
        ans_oauth_token="",
        specialist_service_token="",
    )
    errors = configuration_errors(s)
    assert any("ANS_BASE_URL" in error for error in errors)
    assert any("ANS_OAUTH_TOKEN" in error for error in errors)


def test_ans_preflight_never_connects_in_fixture_mode():
    from app.config import Settings
    from validate_ans import connect

    with pytest.raises(RuntimeError, match="explicitly be live"):
        asyncio.run(connect(Settings(_env_file=None, ans_mode="fixture")))
