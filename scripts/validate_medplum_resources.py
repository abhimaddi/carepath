"""Create one synthetic Maya visit and validate triage against hosted FHIR.

Writes synthetic resources; does not inject webhooks or claim end-to-end acceptance.
Run from the repository root after configuring .env.local.
"""

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.actions import seed, apply_action
from app.fhir import fhir
from app.journey import project
from validate_medplum import validate


async def main():
    await validate()
    resources, encounter_id, patient_id = seed("triage-ready")
    evidence = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "encounter_id": encounter_id,
        "patient_id": patient_id,
        "resources": [f"{r['resourceType']}/{r['id']}" for r in resources],
        "seed_committed": False,
        "triage_verified": False,
        "webhook_sse_verified": False,
    }
    directory = ROOT / "work" / "live-validation"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (encounter_id + ".json")

    def save():
        path.write_text(json.dumps(evidence, indent=2) + "\n")

    # Keep intended IDs even if the server commits but the response is lost.
    save()
    await fhir.transaction(resources)
    encounter_id = next(r["id"] for r in resources if r["resourceType"] == "Encounter")
    patient_id = next(r["id"] for r in resources if r["resourceType"] == "Patient")
    evidence.update(
        encounter_id=encounter_id,
        patient_id=patient_id,
        resources=[f"{r['resourceType']}/{r['id']}" for r in resources],
    )
    evidence["seed_committed"] = True
    save()
    current = await fhir.resources(encounter_id, patient_id)
    if project(current)["current_step"] != "triage":
        raise ValueError("Hosted seed did not produce triage-ready state")
    # Practitioner is not included in the encounter search projection.
    practitioner = next(r for r in resources if r["resourceType"] == "Practitioner")
    await fhir.request("GET", "/fhir/R4/Practitioner/" + practitioner["id"])
    print("PASS: synthetic Maya seed committed and read back from Medplum")
    command_id = str(uuid4())
    evidence["command_id"] = command_id
    save()
    changes = apply_action(current, "complete_triage", command_id)
    await fhir.transaction(changes)
    committed = await fhir.resources(encounter_id, patient_id)
    snapshot = project(committed)
    if (
        snapshot["current_step"] != "evaluation"
        or snapshot["encounter_status"] != "triaged"
    ):
        raise ValueError(
            "Hosted triage transaction did not produce expected FHIR state"
        )
    evidence["versions"] = {
        f"{r['resourceType']}/{r['id']}": r.get("meta", {}).get("versionId")
        for r in committed
    }
    evidence["triage_verified"] = True
    save()
    print("PASS: Complete Triage committed; encounter triaged and evaluation ready")
    print("Evidence: " + str(path.relative_to(ROOT)))
    print(
        "Webhook, database projection, SSE, and patient browser remain unverified by this test."
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except httpx.HTTPStatusError as exc:
        raise SystemExit(
            f"Hosted resource validation failed: HTTP {exc.response.status_code}; inspect Medplum permissions/server logs"
        ) from None
    except httpx.RequestError:
        raise SystemExit(
            "Hosted resource validation failed: network/TLS error; inspect saved resource IDs before retrying"
        ) from None
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
