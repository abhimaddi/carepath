import time
import asyncio
from copy import deepcopy
import re
import httpx
from .config import settings


class Medplum:
    def __init__(self):
        self.token = ""
        self.expires = 0

    async def request(self, method, path, **kwargs):
        s = settings()
        if (
            not s.medplum_base_url
            or not s.medplum_client_id
            or not s.medplum_client_secret
        ):
            raise RuntimeError("Medplum credentials are not configured")
        async with httpx.AsyncClient(timeout=20) as client:
            if time.time() >= self.expires:
                r = await client.post(
                    s.medplum_base_url.rstrip("/") + "/oauth2/token",
                    data={
                        "grant_type": "client_credentials",
                        "client_id": s.medplum_client_id,
                        "client_secret": s.medplum_client_secret,
                    },
                )
                r.raise_for_status()
                data = r.json()
                self.token = data["access_token"]
                self.expires = time.time() + data["expires_in"] - 30
            r = await client.request(
                method,
                s.medplum_base_url.rstrip("/") + path,
                headers={
                    **kwargs.pop("headers", {}),
                    "Authorization": f"Bearer {self.token}",
                },
                **kwargs,
            )
            r.raise_for_status()
            return r.json()

    async def transaction(self, resources):
        temporary = {
            f"{r['resourceType']}/{r['id']}": f"urn:uuid:{r['id']}"
            for r in resources
            if not r.get("meta", {}).get("versionId")
        }

        def references(value, mapping):
            if isinstance(value, dict):
                return {
                    k: mapping.get(v, v)
                    if k == "reference" and isinstance(v, str)
                    else references(v, mapping)
                    for k, v in value.items()
                }
            if isinstance(value, list):
                return [references(v, mapping) for v in value]
            return value

        entries = []
        for r in resources:
            ref = f"{r['resourceType']}/{r['id']}"
            body = references(deepcopy(r), temporary)
            if ref in temporary:
                body.pop("id")
                entry = {
                    "fullUrl": temporary[ref],
                    "resource": body,
                    "request": {"method": "POST", "url": r["resourceType"]},
                }
            else:
                entry = {
                    "resource": body,
                    "request": {
                        "method": "PUT",
                        "url": ref,
                        "ifMatch": f'W/"{r["meta"]["versionId"]}"',
                    },
                }
            entries.append(entry)
        result = await self.request(
            "POST",
            "/fhir/R4",
            json={"resourceType": "Bundle", "type": "transaction", "entry": entries},
        )
        if result.get("type") != "transaction-response":
            raise RuntimeError(
                "Medplum did not confirm atomic transaction semantics; check project transaction-bundles support"
            )
        responses = result.get("entry", [])
        if len(responses) != len(resources):
            raise RuntimeError("Incomplete FHIR transaction response")
        mapping = {}
        for original, response in zip(resources, responses):
            status = response.get("response", {}).get("status", "")
            if not str(status).startswith("2"):
                raise RuntimeError("FHIR transaction entry failed")
            location = response.get("response", {}).get("location", "")
            match = re.search(
                r"(?:^|/)(" + original["resourceType"] + r"/[A-Za-z0-9.-]+)(?:/|$)",
                location,
            )
            if not match:
                raise RuntimeError(
                    "FHIR transaction response missing resource location"
                )
            mapping[f"{original['resourceType']}/{original['id']}"] = match[1]
        for original, response in zip(resources, responses):
            ref = f"{original['resourceType']}/{original['id']}"
            updated = references(original, mapping)
            updated["id"] = mapping[ref].split("/")[-1]
            original.clear()
            original.update(updated)
            etag = response.get("response", {}).get("etag")
            if etag:
                original.setdefault("meta", {})["versionId"] = etag.removeprefix(
                    "W/"
                ).strip('"')
        return result

    async def resources(self, encounter_id, patient_id):
        async def search(kind):
            out = []
            path = f"/fhir/R4/{kind}?encounter=Encounter/{encounter_id}&_count=100"
            while path:
                bundle = await self.request("GET", path)
                out.extend(
                    e["resource"] for e in bundle.get("entry", []) if "resource" in e
                )
                nxt = next(
                    (
                        x["url"]
                        for x in bundle.get("link", [])
                        if x["relation"] == "next"
                    ),
                    None,
                )
                base = settings().medplum_base_url.rstrip("/")
                if nxt and not nxt.startswith(base + "/"):
                    raise ValueError("Unexpected FHIR pagination origin")
                path = nxt[len(base) :] if nxt else None
            return out

        results = await asyncio.gather(
            self.request("GET", f"/fhir/R4/Encounter/{encounter_id}"),
            self.request("GET", f"/fhir/R4/Patient/{patient_id}"),
            *(
                search(kind)
                for kind in (
                    "Task",
                    "ServiceRequest",
                    "DiagnosticReport",
                    "Communication",
                )
            ),
        )
        return [
            results[0],
            results[1],
            *(resource for group in results[2:] for resource in group),
        ]


fhir = Medplum()
