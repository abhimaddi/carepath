"""In-memory FHIR transport fixture. Explicitly NOT Medplum or live acceptance."""

import asyncio, os
from uuid import uuid4
from copy import deepcopy
import httpx
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks

app = FastAPI(title="CarePath FHIR FIXTURE")
store = {}


async def notify(resources):
    async with httpx.AsyncClient() as client:
        for r in resources:
            if r["resourceType"] not in (
                "Encounter",
                "Task",
                "ServiceRequest",
                "DiagnosticReport",
                "Communication",
            ):
                continue
            for attempt in range(5):
                try:
                    response = await client.post(
                        os.environ["PUBLIC_API_ORIGIN"] + "/api/v1/webhooks/fhir",
                        headers={
                            "Authorization": "Bearer " + os.environ["WEBHOOK_SECRET"]
                        },
                        json=r,
                    )
                    response.raise_for_status()
                    break
                except httpx.HTTPError:
                    await asyncio.sleep(0.5 * (attempt + 1))


@app.post("/oauth2/token")
def token():
    return {"access_token": "fixture-only", "expires_in": 3600}


@app.post("/fhir/R4")
async def transaction(request: Request, background: BackgroundTasks):
    bundle = await request.json()
    updates = []
    replacements = {
        e["fullUrl"]: e["resource"]["resourceType"] + "/" + str(uuid4())
        for e in bundle["entry"]
        if e["request"]["method"] == "POST"
    }

    def resolve(value):
        if isinstance(value, dict):
            return {
                k: replacements.get(v, v)
                if k == "reference" and isinstance(v, str)
                else resolve(v)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [resolve(v) for v in value]
        return value

    for entry in bundle["entry"]:
        r = resolve(deepcopy(entry["resource"]))
        if entry["request"]["method"] == "POST":
            r["id"] = replacements[entry["fullUrl"]].split("/")[-1]
        key = f"{r['resourceType']}/{r['id']}"
        old = store.get(key)
        expected = entry["request"].get("ifMatch")
        if expected and (not old or expected != f'W/"{old["meta"]["versionId"]}"'):
            raise HTTPException(412, "FHIR version conflict")
        r.setdefault("meta", {})["versionId"] = (
            str(int(old.get("meta", {}).get("versionId", "0")) + 1) if old else "1"
        )
        updates.append(r)
    for r in updates:
        store[f"{r['resourceType']}/{r['id']}"] = r
    background.add_task(notify, updates)
    return {
        "resourceType": "Bundle",
        "type": "transaction-response",
        "entry": [
            {
                "response": {
                    "status": "200",
                    "location": f"{r['resourceType']}/{r['id']}",
                }
            }
            for r in updates
        ],
    }


@app.get("/fhir/R4/{kind}/{id}")
def read(kind: str, id: str):
    if kind + "/" + id not in store:
        raise HTTPException(404)
    return store[kind + "/" + id]


@app.get("/fhir/R4/{kind}")
def search(kind: str, encounter: str = ""):
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            {"resource": r}
            for r in store.values()
            if r["resourceType"] == kind
            and r.get("encounter", {}).get("reference") == encounter
        ],
    }
