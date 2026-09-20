"""Prepare a synthetic clinician-preauthorized visit; stop before imaging publication."""

import asyncio
import json
import sys
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import settings


async def main():
    s = settings()
    async with httpx.AsyncClient(
        base_url=s.public_api_origin + "/api/v1", timeout=40
    ) as c:
        (await c.post("/auth/staff", json={"token": s.staff_token})).raise_for_status()
        r = await c.post("/staff/demo/reset", json={"preset": "triage-ready"})
        r.raise_for_status()
        cfg = r.json()
        eid = cfg["encounter_id"]
        cfg.update(
            api_origin=s.public_api_origin,
            app_origin=s.public_app_origin,
            staff_token=s.staff_token,
        )
        path = ROOT / "work/live-sponsor.json"
        path.write_text(json.dumps(cfg))
        path.chmod(0o600)

        async def state():
            r = await c.get("/staff/encounters/" + eid)
            r.raise_for_status()
            return r.json()

        for _ in range(150):
            if (await state())["revision"] > 0:
                break
            await asyncio.sleep(0.2)
        records = []
        for action in [
            "complete_triage",
            "start_evaluation",
            "complete_evaluation",
            "order_bloodwork",
            "collect_sample",
            "start_processing",
            "complete_bloodwork",
            "order_ct",
            "authorize_consultation",
            "start_ct",
            "complete_ct",
        ]:
            before = await state()
            r = await c.post(
                "/staff/encounters/" + eid + "/actions",
                headers={"Idempotency-Key": "live-sponsor-" + action},
                json={"action": action, "expected_revision": before["revision"]},
            )
            r.raise_for_status()
            cid = r.json()["command_id"]
            for _ in range(150):
                r = await c.get("/staff/commands/" + cid)
                r.raise_for_status()
                status = r.json()
                if status["state"] == "failed":
                    raise RuntimeError("FHIR command failed: " + action)
                if status["state"] == "projected":
                    break
                await asyncio.sleep(0.2)
            else:
                raise RuntimeError("Projection timeout: " + action)
            after = await state()
            snap = after["snapshot"]
            records.append(
                {
                    "action": action,
                    "command_id": cid,
                    "revision": snap["revision"],
                    "source": snap["freshness"]["source"],
                }
            )
            print(action, "projected via", snap["freshness"]["source"], flush=True)
        snap = (await state())["snapshot"]
        node = next(n for n in snap["nodes"] if n["key"] == "consultation")
        assert node["status"] == "blocked"
        r = await c.get("/network/encounters/" + eid)
        r.raise_for_status()
        assert not r.json()["interactions"]
        (ROOT / "work/live-sponsor-preparation.json").write_text(
            json.dumps(
                {
                    "encounter_id": eid,
                    "actions": records,
                    "blocked_before_imaging": True,
                },
                indent=2,
            )
        )
        print(
            "PASS: authorized consultation remains blocked; no ANS dispatch before imaging"
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except httpx.HTTPStatusError as e:
        raise SystemExit(
            "Live sponsor preparation HTTP " + str(e.response.status_code)
        ) from None
