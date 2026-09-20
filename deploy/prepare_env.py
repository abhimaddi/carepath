"""Create private deployment configuration from an existing Medplum env file."""

import argparse
from pathlib import Path
import secrets
from dotenv import dotenv_values, set_key

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source", type=Path, required=True)
args = parser.parse_args()
source = dotenv_values(args.source)
required = (
    "MEDPLUM_BASE_URL",
    "MEDPLUM_PROJECT_ID",
    "MEDPLUM_CLIENT_ID",
    "MEDPLUM_CLIENT_SECRET",
)
missing = [key for key in required if not source.get(key)]
if missing:
    raise SystemExit("Missing source values: " + ", ".join(missing))
target = Path(__file__).resolve().parent / "runtime/.env"
target.parent.mkdir(parents=True, exist_ok=True)
# Exclusive creation preserves existing deployments and their database passwords.
with target.open("x"):
    pass
target.chmod(0o600)
password = secrets.token_urlsafe(48)
values = {key: source[key] for key in required}
values.update(
    POSTGRES_PASSWORD=password,
    DATABASE_URL=f"postgresql+psycopg://carepath:{password}@postgres:5432/carepath",
)
for key in (
    "ADVOCATE_SERVICE_TOKEN",
    "SPECIALIST_SERVICE_TOKEN",
    "STAFF_TOKEN",
    "SESSION_SECRET",
    "WEBHOOK_SECRET",
):
    values[key] = secrets.token_urlsafe(48)
for key, value in values.items():
    set_key(str(target), key, value)
print("Private deployment configuration created with mode 0600; no secrets displayed")
