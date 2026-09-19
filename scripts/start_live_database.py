"""Start a private local PostgreSQL cluster for hosted Medplum validation."""

from pathlib import Path
import secrets
import subprocess
from dotenv import dotenv_values, set_key
from pgserver._commands import POSTGRES_BIN_PATH

root = Path(__file__).resolve().parents[1]
env = root / ".env.local"
values = dotenv_values(env)
if values.get("DATABASE_URL"):
    raise SystemExit(
        "DATABASE_URL already configured; existing configuration preserved"
    )
data = root / "work" / "live-postgres"
if data.exists():
    raise SystemExit(
        "Existing cluster found; restore its configuration before starting again"
    )
password = secrets.token_urlsafe(32)
pwfile = root / "work" / ".pg-init-password"
pwfile.write_text(password)
pwfile.chmod(0o600)
try:
    subprocess.run(
        [
            str(POSTGRES_BIN_PATH / "initdb"),
            "-D",
            str(data),
            "-U",
            "carepath",
            "--pwfile=" + str(pwfile),
            "-A",
            "scram-sha-256",
            "--no-locale",
            "--encoding=UTF8",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
finally:
    pwfile.unlink(missing_ok=True)
subprocess.run(
    [
        str(POSTGRES_BIN_PATH / "pg_ctl"),
        "-D",
        str(data),
        "-l",
        str(root / "work/live-postgres.log"),
        "-o",
        "-h 127.0.0.1 -p 55432 -k ''",
        "-w",
        "start",
    ],
    check=True,
    stdout=subprocess.DEVNULL,
)
set_key(
    str(env),
    "DATABASE_URL",
    f"postgresql+psycopg://carepath:{password}@127.0.0.1:55432/postgres",
)
for key in ("WEBHOOK_SECRET", "SESSION_SECRET", "STAFF_TOKEN"):
    if not values.get(key):
        set_key(str(env), key, secrets.token_urlsafe(48))
env.chmod(0o600)
print(
    "Private PostgreSQL started on loopback port 55432; configuration saved without displaying secrets"
)
