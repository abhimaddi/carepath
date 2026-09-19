"""Extend the prepared synthetic live visit through bloodwork, CT and final report."""

import asyncio, json, sys
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import settings


async def main():
    cfg = json.loads((ROOT / "work/live-browser.json").read_text())
    eid = cfg["encounter_id"]
    s = settings()
    records = []
    async with httpx.AsyncClient(
        base_url=s.public_api_origin + "/api/v1", timeout=30
    ) as c:
        (await c.post("/auth/staff", json={"token": s.staff_token})).raise_for_status()

        async def state():
            r = await c.get("/staff/encounters/" + eid)
            r.raise_for_status()
            return r.json()

        async def action(name):
            before = await state()
            r = await c.post(
                "/staff/encounters/" + eid + "/actions",
                headers={"Idempotency-Key": "live-diagnostic-" + name},
                json={"action": name, "expected_revision": before["revision"]},
            )
            r.raise_for_status()
            command = r.json()["command_id"]
            for _ in range(100):
                status = (await c.get("/staff/commands/" + command)).json()
                if status.get("state") == "projected":
                    break
                await asyncio.sleep(0.2)
            else:
                raise RuntimeError("Command projection timed out: " + name)
            after = await state()
            records.append(
                {
                    "action": name,
                    "command_id": command,
                    "revision": after["revision"],
                    "source": after["snapshot"]["freshness"]["source"],
                }
            )
            print("PASS: " + name + " -> " + after["snapshot"]["freshness"]["source"])
            return after["snapshot"]

        for name in (
            "start_evaluation",
            "complete_evaluation",
            "order_bloodwork",
            "collect_sample",
            "start_processing",
            "complete_bloodwork",
        ):
            snapshot = await action(name)
        nodes = {n["key"]: n for n in snapshot["nodes"]}
        assert nodes["ct_scan"]["status"] == "not_started", (
            "Bloodwork invented CT order"
        )
        await action("order_ct")
        await action("start_ct")
        snapshot = await action("complete_ct")
        assert (
            next(n for n in snapshot["nodes"] if n["key"] == "imaging_report")["status"]
            != "completed"
        )
        snapshot = await action("publish_imaging_report")
        assert (
            next(n for n in snapshot["nodes"] if n["key"] == "imaging_report")["status"]
            == "completed"
        )
        assert (
            next(n for n in snapshot["nodes"] if n["key"] == "consultation")["status"]
            == "not_started"
        )
        assert all(r["source"] == "webhook" for r in records), (
            "A diagnostic update required reconciliation"
        )
        (ROOT / "work/live-diagnostics-result.json").write_text(
            json.dumps(
                {"encounter_id": eid, "actions": records, "guardrails_passed": True},
                indent=2,
            )
        )
        print(
            "PASS: diagnostic milestones and no unrequested CT/consultation; all projections from webhooks"
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except httpx.HTTPStatusError as exc:
        raise SystemExit(
            f"Live diagnostic HTTP failure: {exc.response.status_code}"
        ) from None
