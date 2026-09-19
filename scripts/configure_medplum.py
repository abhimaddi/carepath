"""Upsert authenticated subscriptions after hosted preflight and public ingress setup."""

import asyncio
import sys
from pathlib import Path
from urllib.parse import urlsplit
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.config import settings
from app.fhir import fhir
from validate_medplum import validate

TAG_SYSTEM = "https://trycarepath.us/fhir/subscriptions"


async def main():
    s = settings()
    endpoint = s.public_webhook_url or s.public_api_origin + "/api/v1/webhooks/fhir"
    url = urlsplit(endpoint)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or not s.webhook_secret
    ):
        raise ValueError(
            "HTTPS webhook URL without credentials/query and WEBHOOK_SECRET are required"
        )
    await validate()
    for kind in (
        "Encounter",
        "Task",
        "ServiceRequest",
        "DiagnosticReport",
        "Communication",
    ):
        # Let Medplum assign IDs. Only subscriptions owned by this setup are changed.
        tag = {"system": TAG_SYSTEM, "code": kind.lower()}
        found = await fhir.request(
            "GET",
            "/fhir/R4/Subscription",
            params={"_tag": TAG_SYSTEM + "|" + tag["code"], "_count": "2"},
        )
        matches = [
            entry["resource"] for entry in found.get("entry", []) if "resource" in entry
        ]
        if len(matches) > 1 or any(
            link.get("relation") == "next" for link in found.get("link", [])
        ):
            raise ValueError(
                f"Duplicate CarePath {kind} subscriptions; resolve duplicates before retrying"
            )
        sub = (
            matches[0]
            if matches
            else {"resourceType": "Subscription", "meta": {"tag": [tag]}}
        )
        sub.update(
            status="active",
            reason="CarePath synthetic journey updates",
            criteria=kind,
            channel={
                "type": "rest-hook",
                "endpoint": endpoint,
                "payload": "application/fhir+json",
                "header": [f"Authorization: Bearer {s.webhook_secret}"],
            },
        )
        if matches:
            headers = {"If-Match": 'W/"' + sub["meta"]["versionId"] + '"'}
            saved = await fhir.request(
                "PUT", "/fhir/R4/Subscription/" + sub["id"], json=sub, headers=headers
            )
        else:
            saved = await fhir.request("POST", "/fhir/R4/Subscription", json=sub)
        if saved.get("status") != "active":
            raise ValueError(f"{kind}: subscription did not become active")
        print(f"{kind}: active subscription saved (delivery unverified)")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except httpx.HTTPStatusError as exc:
        raise SystemExit(
            f"Subscription setup failed: HTTP {exc.response.status_code}"
        ) from None
    except httpx.RequestError:
        raise SystemExit("Subscription setup failed: network/TLS error") from None
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
