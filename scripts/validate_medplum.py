"""Read-only hosted Medplum preflight. Never prints credentials or FHIR records."""

import asyncio
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.config import settings
from app.fhir import fhir

KINDS = (
    "Patient",
    "Practitioner",
    "Encounter",
    "Task",
    "ServiceRequest",
    "DiagnosticReport",
    "Communication",
    "Subscription",
)


async def validate():
    s = settings()
    required = (
        "medplum_base_url",
        "medplum_project_id",
        "medplum_client_id",
        "medplum_client_secret",
    )
    missing = [key.upper() for key in required if not getattr(s, key)]
    if missing:
        raise ValueError("Missing configuration: " + ", ".join(missing))
    origin = urlsplit(s.medplum_base_url)
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username
        or origin.password
        or origin.query
        or origin.fragment
        or origin.path.strip("/")
    ):
        raise ValueError(
            "MEDPLUM_BASE_URL must be an HTTPS origin without credentials, path, or query"
        )
    # /auth/me is available to the authenticated client even when its access
    # policy does not allow direct reads of ClientApplication resources.
    identity = await fhir.request("GET", "/auth/me")
    if identity.get("profile", {}).get("id") != s.medplum_client_id:
        raise ValueError("Authenticated profile does not match configured client")
    if identity.get("project", {}).get("id") != s.medplum_project_id:
        raise ValueError(
            "Authenticated project does not match MEDPLUM_PROJECT_ID; no resources written"
        )
    print("PASS: OAuth authentication and configured project membership")
    for kind in KINDS:
        result = await fhir.request(
            "GET", "/fhir/R4/" + kind, params={"_summary": "count", "_count": "0"}
        )
        if result.get("resourceType") != "Bundle":
            raise ValueError(f"{kind} search did not return a FHIR Bundle")
        print(f"PASS: {kind} search permission")
    print(
        "Read-only preflight complete. Write permissions, subscriptions, and delivery remain unverified."
    )


def main():
    try:
        asyncio.run(validate())
    except httpx.HTTPStatusError as exc:
        # Remote response bodies and token-bearing request details are deliberately omitted.
        raise SystemExit(
            f"Medplum preflight failed: HTTP {exc.response.status_code}; check client permissions/configuration"
        ) from None
    except httpx.RequestError:
        raise SystemExit("Medplum preflight failed: network/TLS error") from None
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
