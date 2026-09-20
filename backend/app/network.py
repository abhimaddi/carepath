"""Fail-closed ANS adapter. External executable performs SDK verification/transport."""

import asyncio, json, os
import httpx
from datetime import timedelta
from sqlalchemy import select
from .config import settings
from .db import Session, Job, Encounter, Interaction, now
from .fhir import fhir
from .journey import code, consultation_authorized
from .actions import resource, timestamp, task as make_task
from uuid import uuid5, NAMESPACE_URL


class ANSAdapter:
    async def call(self, operation, payload):
        s = settings()
        if s.ans_mode == "fixture":
            if operation == "discover":
                return {
                    "candidates": [
                        {
                            "identity": "fixture-specialist",
                            "endpoint": s.fixture_specialist_url,
                        }
                    ],
                    "fixture": True,
                }
            if operation == "verify":
                return {
                    k: True
                    for k in (
                        "identity_valid",
                        "registration_active",
                        "certificate_valid",
                        "endpoint_bound",
                        "capability_compatible",
                    )
                } | {
                    "fixture": True,
                    "notice": "SIMULATED verification, not ANS evidence",
                }
            async with httpx.AsyncClient(
                timeout=10,
                headers={"Authorization": f"Bearer {s.specialist_service_token}"},
            ) as client:
                if operation == "submit_consultation":
                    r = await client.post(
                        s.fixture_specialist_url + "/v1/consultations",
                        json=payload["request"],
                    )
                else:
                    r = await client.get(
                        s.fixture_specialist_url
                        + "/v1/consultations/"
                        + payload["receipt"]["receipt_id"]
                    )
                r.raise_for_status()
                return r.json()
        if s.ans_mode != "live" or not s.ans_executable:
            raise RuntimeError("Live ANS SDK executable is not configured")
        proc = await asyncio.create_subprocess_exec(
            s.ans_executable,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={
                **os.environ,
                **{
                    k.upper(): str(v)
                    for k, v in s.model_dump().items()
                    if k.startswith("ans_")
                    or k in ("specialist_service_token", "specialist_host")
                },
            },
        )
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(
                    json.dumps({"operation": operation, "payload": payload}).encode()
                ),
                30,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise
        if proc.returncode:
            raise RuntimeError("ANS operation failed")
        data = json.loads(out)
        if data.get("error"):
            raise RuntimeError("ANS operation failed")
        return data

    async def discover(self):
        return await self.call(
            "discover",
            {"capability": "specialist_consultation", "protocol": "HTTP-API"},
        )

    async def verify(self, candidate):
        proof = await self.call("verify", candidate)
        if not all(
            proof.get(k) is True
            for k in (
                "identity_valid",
                "registration_active",
                "certificate_valid",
                "endpoint_bound",
                "capability_compatible",
            )
        ):
            raise RuntimeError("ANS verification failed")
        return proof


async def process_jobs():
    if settings().ans_mode == "disabled":
        return
    with Session() as db:
        ids = list(
            db.scalars(
                select(Job.id).where(
                    Job.state.in_(["pending", "waiting"]), Job.next_attempt_at <= now()
                )
            )
        )
    for jid in ids:
        try:
            with Session() as db:
                job = db.get(Job, jid)
                enc = db.get(Encounter, job.encounter_id)
                if not enc.active:
                    job.state = "cancelled"
                    db.commit()
                    continue
                rs = await fhir.resources(enc.fhir_id, enc.patient_id)
                order = next(
                    (
                        r
                        for r in rs
                        if r["resourceType"] == "ServiceRequest"
                        and code(r) == "consultation"
                    ),
                    None,
                )
                task = next(
                    (
                        r
                        for r in rs
                        if r["resourceType"] == "Task" and code(r) == "consultation"
                    ),
                    None,
                )
                if not consultation_authorized(rs):
                    job.state = "cancelled"
                    db.commit()
                    continue
                adapter = ANSAdapter()
                payload = dict(job.payload)

                def record(stage, data):
                    db.add(
                        Interaction(
                            encounter_id=enc.id,
                            stage=stage,
                            data=data,
                            mode=settings().ans_mode,
                        )
                    )
                    db.commit()

                if not payload.get("receipt"):
                    candidate = payload.get("candidate")
                    if not candidate:
                        candidates = await adapter.discover()
                        record("discovered", candidates)
                        candidates = candidates.get("candidates", [])
                        if not candidates:
                            raise RuntimeError("No specialist found")
                        candidate = sorted(candidates, key=lambda c: c["identity"])[0]
                        payload["candidate"] = candidate
                        job.payload = dict(payload)
                        db.commit()
                    proof = await adapter.verify(candidate)
                    record("verified", proof)
                    receipt = await adapter.call(
                        "submit_consultation",
                        {
                            "candidate": candidate,
                            "request": {
                                "request_id": payload["request_id"],
                                "case_token": enc.run_id,
                                "capability": "specialist_consultation",
                                "context": {
                                    "imaging_report_available": True,
                                    "request": "Clinician-authorized synthetic specialist input requested.",
                                },
                            },
                        },
                    )
                    payload["receipt"] = receipt
                    job.payload = dict(payload)
                    job.state = "waiting"
                    record("submitted", receipt)
                    db.commit()
                # Recover FHIR recording after a crash following remote submission.
                if (
                    task.get("businessStatus", {}).get("text") != "request-sent"
                    and task["status"] == "requested"
                ):
                    task["businessStatus"] = {"text": "request-sent"}
                    await fhir.transaction([task])
                    rs = await fhir.resources(enc.fhir_id, enc.patient_id)
                    task = next(
                        r
                        for r in rs
                        if r["resourceType"] == "Task" and code(r) == "consultation"
                    )
                await adapter.verify(payload["candidate"])
                status = await adapter.call(
                    "get_consultation",
                    {"candidate": payload["candidate"], "receipt": payload["receipt"]},
                )
                if status["status"] == "accepted" and task["status"] != "accepted":
                    task["status"] = "accepted"
                    task["businessStatus"] = {"text": "acknowledged"}
                    organization = {
                        "resourceType": "Organization",
                        "id": str(
                            uuid5(NAMESPACE_URL, payload["candidate"]["identity"])
                        ),
                        "name": "Synthetic specialist service",
                        "active": True,
                    }
                    task["owner"] = {
                        "reference": "Organization/" + organization["id"],
                        "display": "Synthetic specialist service",
                    }
                    await fhir.transaction([organization, task])
                    record("acknowledged", {"status": "accepted"})
                elif status["status"] == "completed":
                    if (
                        not isinstance(status.get("response"), str)
                        or not status["response"].strip()
                    ):
                        raise RuntimeError(
                            "Specialist completion did not include input"
                        )
                    comm = resource(
                        "Communication",
                        "specialist-input",
                        enc.fhir_id,
                        enc.patient_id,
                        status="completed",
                        payload=[{"contentString": status["response"]}],
                    )
                    comm.pop("code")
                    task.update(
                        status="completed",
                        businessStatus={"text": "specialist-input-received"},
                        output=[
                            {
                                "type": {"text": "specialist-input"},
                                "valueReference": {
                                    "reference": f"Communication/{comm['id']}"
                                },
                            }
                        ],
                    )
                    task.setdefault("executionPeriod", {})["end"] = timestamp()
                    order["status"] = "completed"
                    follow_up = next(
                        (
                            r
                            for r in rs
                            if r["resourceType"] == "Task"
                            and code(r) == "clinician_follow_up"
                        ),
                        None,
                    )
                    updates = [comm, task, order]
                    if not follow_up:
                        updates.append(
                            make_task(
                                "clinician_follow_up",
                                enc.fhir_id,
                                enc.patient_id,
                                "ready",
                            )
                        )
                    await fhir.transaction(updates)
                    record("completed", {"status": "completed"})
                    job.state = "completed"
                elif status["status"] == "rejected":
                    record("rejected", {"status": "rejected"})
                    job.state = "failed"
                job.next_attempt_at = now() + timedelta(seconds=2)
                db.commit()
        except Exception as exc:
            with Session() as db:
                job = db.get(Job, jid)
                job.attempts += 1
                job.next_attempt_at = now() + timedelta(
                    seconds=min(60, 2 ** min(job.attempts, 6))
                )
                db.add(
                    Interaction(
                        encounter_id=job.encounter_id,
                        stage="failed",
                        data={"error": type(exc).__name__, "retrying": True},
                        mode=settings().ans_mode,
                    )
                )
                db.commit()
