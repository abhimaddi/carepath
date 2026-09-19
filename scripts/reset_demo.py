import argparse, asyncio, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import httpx
from app.config import settings


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--preset", choices=["check-in", "triage-ready"], default="check-in")
    args = p.parse_args()
    s = settings()
    async with httpx.AsyncClient(
        timeout=60, headers={"Authorization": f"Bearer {s.staff_token}"}
    ) as c:
        r = await c.post(
            s.public_api_origin + "/api/v1/staff/demo/reset",
            json={"preset": args.preset},
        )
        r.raise_for_status()
        data = r.json()
        for _ in range(60):
            status = await c.get(
                s.public_api_origin + "/api/v1/staff/encounters/" + data["encounter_id"]
            )
            status.raise_for_status()
            if status.json()["revision"] > 0:
                print("Patient:", data["patient_url"])
                print("Staff:", data["staff_url"])
                return
            await asyncio.sleep(1)
        raise SystemExit(
            "FHIR seeded, but no projection within 60s. Inspect webhook/worker configuration."
        )


asyncio.run(main())
