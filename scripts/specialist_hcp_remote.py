"""Exercise authorized synthetic HCP actions on the VPS; credentials stay there."""

import argparse
import subprocess
import uuid

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("receipt")
parser.add_argument("status", choices=["accepted", "completed"])
a = parser.parse_args()
uuid.UUID(a.receipt)
body = {"status": a.status}
if a.status == "completed":
    body["response"] = (
        "Synthetic demonstration response: specialist input recorded for the treating clinician to review. This is not medical advice or a clinical interpretation."
    )
code = """import os,json,httpx
with httpx.Client(base_url="https://advocate.trycarepath.us",timeout=20) as c:
 r=c.post("/api/v1/auth/staff",json={"token":os.environ["STAFF_TOKEN"]});r.raise_for_status()
 r=c.post("/api/v1/hcp/consultations/"+RECEIPT,json=BODY);r.raise_for_status()
 print(json.dumps({"status":r.json()["status"]}))
""".replace("RECEIPT", repr(a.receipt)).replace("BODY", repr(body))
r = subprocess.run(
    [
        "ssh",
        "-i",
        "/Users/abhimaddi/.ssh/id_ed25519",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "root@45.76.248.187",
        "cd /opt/carepath && docker compose --env-file deploy/runtime/.env -f deploy/compose.yaml exec -T advocate python -",
    ],
    input=code,
    text=True,
    capture_output=True,
)
if r.returncode:
    raise SystemExit("Remote HCP action failed; credentials remained on VPS")
print(r.stdout.strip())
