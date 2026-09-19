"""Create a fresh hosted visit and private browser-test input without printing tokens."""

import asyncio, json, sys
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import settings


async def main():
    s = settings()
    async with httpx.AsyncClient(base_url=s.public_api_origin, timeout=30) as c:
        r = await c.post("/api/v1/auth/staff", json={"token": s.staff_token})
        r.raise_for_status()
        r = await c.post("/api/v1/staff/demo/reset", json={"preset": "triage-ready"})
        r.raise_for_status()
        data = r.json()
        for _ in range(100):
            r = await c.get("/api/v1/staff/encounters/" + data["encounter_id"])
            if r.status_code == 200 and r.json().get("revision", 0) > 0:
                break
            await asyncio.sleep(0.2)
        data.update(
            api_origin=s.public_api_origin,
            app_origin=s.public_app_origin,
            staff_token=s.staff_token,
        )
        path = ROOT / "work/live-browser.json"
        path.write_text(json.dumps(data))
        path.chmod(0o600)
        print("Fresh hosted visit prepared; private browser input saved")


asyncio.run(main())
