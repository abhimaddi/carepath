"""Real HTTP + SSE smoke test against run_fixture_demo.py. NOT live acceptance."""

import asyncio, json, time
import httpx

BASE = "http://127.0.0.1:8100/api/v1"


async def main():
    async with (
        httpx.AsyncClient(timeout=15) as staff,
        httpx.AsyncClient(timeout=15) as patient,
    ):
        (
            await staff.post(BASE + "/auth/staff", json={"token": "fixture-staff-only"})
        ).raise_for_status()
        r = await staff.post(
            BASE + "/staff/demo/reset", json={"preset": "triage-ready"}
        )
        r.raise_for_status()
        data = r.json()
        eid = data["encounter_id"]
        token = data["patient_url"].split("#token=")[1]
        (
            await patient.post(BASE + "/auth/patient/" + eid, json={"token": token})
        ).raise_for_status()

        async def snapshot():
            for _ in range(60):
                r = await patient.get(BASE + "/journeys/" + eid)
                if r.status_code == 200:
                    return r.json()
                await asyncio.sleep(0.2)
            raise AssertionError("Projection timed out")

        initial = await snapshot()
        assert initial["current_step"] == "triage"

        async def next_update():
            async with patient.stream(
                "GET",
                BASE + "/journeys/" + eid + "/live",
                headers={"Last-Event-ID": f"{initial['run_id']}:{initial['revision']}"},
            ) as stream:
                async for line in stream.aiter_lines():
                    if line.startswith("data: "):
                        return json.loads(line[6:])

        stream_task = asyncio.create_task(next_update())
        await asyncio.sleep(0.1)
        started = time.monotonic()

        async def act(action):
            s = await snapshot()
            r = await staff.post(
                BASE + "/staff/encounters/" + eid + "/actions",
                headers={"Idempotency-Key": action},
                json={"action": action, "expected_revision": s["revision"]},
            )
            r.raise_for_status()
            for _ in range(100):
                c = await staff.get(BASE + "/staff/commands/" + r.json()["command_id"])
                if c.json()["state"] == "projected":
                    return
                await asyncio.sleep(0.1)
            raise AssertionError("Command did not project")

        await act("complete_triage")
        updated = await asyncio.wait_for(stream_task, 10)
        assert (
            updated["current_step"] == "evaluation"
            and updated["freshness"]["source"] == "webhook"
        )
        print(f"FIXTURE triage → webhook → SSE: {time.monotonic() - started:.2f}s")
        for action in [
            "start_evaluation",
            "complete_evaluation",
            "order_bloodwork",
            "order_ct",
            "authorize_consultation",
            "collect_sample",
            "start_processing",
            "complete_bloodwork",
        ]:
            await act(action)
        assert (await snapshot())["current_step"] == "ct_scan"
        await act("start_ct")
        await act("complete_ct")
        assert (await snapshot())["current_step"] == "imaging_report"
        await act("publish_imaging_report")
        for _ in range(80):
            inbox = (await staff.get(BASE + "/hcp/consultations")).json()
            inbox = [item for item in inbox if item["case_token"] == initial["run_id"]]
            if inbox:
                break
            await asyncio.sleep(0.2)
        assert inbox, "No specialist request"
        cid = inbox[0]["id"]
        (
            await staff.post(
                BASE + "/hcp/consultations/" + cid, json={"status": "accepted"}
            )
        ).raise_for_status()
        await asyncio.sleep(3)
        (
            await staff.post(
                BASE + "/hcp/consultations/" + cid,
                json={"status": "completed", "response": "Synthetic input complete."},
            )
        ).raise_for_status()
        for _ in range(80):
            s = await snapshot()
            if (
                next(n for n in s["nodes"] if n["key"] == "consultation")["status"]
                == "completed"
            ):
                break
            await asyncio.sleep(0.2)
        else:
            raise AssertionError("Specialist completion not projected")
        for action in [
            "begin_follow_up",
            "complete_follow_up",
            "begin_discharge",
            "complete_discharge",
        ]:
            await act(action)
        assert (await snapshot())["encounter_status"] == "finished"
        print("FIXTURE full diagnostics → human specialist → discharge passed")
        print("Patient URL:", data["patient_url"])
        print("Staff URL:", data["staff_url"])


asyncio.run(main())
