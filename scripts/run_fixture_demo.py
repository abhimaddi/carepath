"""Launch explicit fixture mode. Uses SQLite only for this credential-free demo."""

import argparse, os, secrets, subprocess, time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument(
    "--production", action="store_true", help="Build and serve the production frontend"
)
args = parser.parse_args()
ROOT = Path(__file__).resolve().parents[1]
work = ROOT / "work"
work.mkdir(exist_ok=True)
env = {
    **os.environ,
    "DATABASE_URL": f"sqlite:///{work}/fixture.db",
    "MEDPLUM_BASE_URL": "http://127.0.0.1:8101",
    "MEDPLUM_CLIENT_ID": "fixture",
    "MEDPLUM_CLIENT_SECRET": "fixture",
    "PUBLIC_API_ORIGIN": "http://127.0.0.1:8100",
    "PUBLIC_APP_ORIGIN": "http://127.0.0.1:3100",
    "NEXT_PUBLIC_API_ORIGIN": "http://127.0.0.1:8100",
    "WEBHOOK_SECRET": secrets.token_urlsafe(24),
    "STAFF_TOKEN": "fixture-staff-only",
    "SESSION_SECRET": secrets.token_urlsafe(32),
    "SPECIALIST_SERVICE_TOKEN": secrets.token_urlsafe(24),
    "ANS_MODE": "fixture",
    "FIXTURE_SPECIALIST_URL": "http://127.0.0.1:8102",
    "PYTHONPATH": str(ROOT / "backend"),
    "WORKER_ENABLED": "true",
    "WATCHPACK_POLLING": "true",
    "RECONCILIATION_SECONDS": "30",
}
python = ROOT / ".venv/bin/python"
subprocess.run(
    [str(python), "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"],
    cwd=ROOT,
    env=env,
    check=True,
)
if args.production:
    subprocess.run(["npm", "run", "build"], cwd=ROOT / "frontend", env=env, check=True)
# The FHIR fixture is ephemeral: archive previous fixture visits on startup.
import sqlite3

with sqlite3.connect(work / "fixture.db") as connection:
    connection.execute("UPDATE encounters SET active=0")
    connection.execute(
        "UPDATE journey_events SET state='ignored' WHERE state='pending'"
    )
commands = [
    (
        [str(python), "-m", "uvicorn", "fixtures.fhir_server:app", "--port", "8101"],
        ROOT,
    ),
    ([str(python), "-m", "uvicorn", "app.specialist:service", "--port", "8102"], ROOT),
    ([str(python), "-m", "uvicorn", "app.main:app", "--port", "8100"], ROOT),
    (
        ["npm", "run", "start" if args.production else "dev", "--", "--port", "3100"],
        ROOT / "frontend",
    ),
]
processes = []
try:
    for command, cwd in commands:
        processes.append(subprocess.Popen(command, cwd=cwd, env=env))
    print(
        "\nFIXTURE MODE — not live Medplum or ANS acceptance.\nOpen http://127.0.0.1:3100/staff\nStaff token: fixture-staff-only\n",
        flush=True,
    )
    while all(p.poll() is None for p in processes):
        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for p in processes:
        p.terminate()
    for p in processes:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
