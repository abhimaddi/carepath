"""Run real PostgreSQL validation in an isolated disposable local cluster.

Requires: pip install -r backend/requirements-postgres-test.txt
Never connects to or alters the application's configured database.
"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    from pgserver._commands import POSTGRES_BIN_PATH
    from urllib.parse import quote
    import psycopg

    (ROOT / "work").mkdir(exist_ok=True)
    # Unix socket paths on macOS have a short length limit.
    with tempfile.TemporaryDirectory(
        prefix="carepath-pg-", dir="/private/tmp" if sys.platform == "darwin" else None
    ) as directory:
        data = Path(directory) / "data"
        subprocess.run(
            [
                str(POSTGRES_BIN_PATH / "initdb"),
                "-D",
                str(data),
                "-U",
                "postgres",
                "-A",
                "trust",
                "--no-locale",
                "--encoding=UTF8",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                str(POSTGRES_BIN_PATH / "pg_ctl"),
                "-D",
                str(data),
                "-l",
                str(Path(directory) / "postgres.log"),
                "-o",
                f"-k {directory} -h ''",
                "-w",
                "start",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        try:
            uri = "postgresql://postgres@/postgres?host=" + quote(directory, safe="")
            with psycopg.connect(uri, autocommit=True) as connection:
                version = connection.execute("SELECT version()").fetchone()[0]
                print(version, flush=True)
            url = uri.replace("postgresql://", "postgresql+psycopg://", 1)
            environment = {
                **os.environ,
                "DATABASE_URL": url,
                "TEST_DATABASE_URL": url,
                "WORKER_ENABLED": "false",
            }
            for target in ("head", "base", "head"):
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "alembic",
                        "-c",
                        "backend/alembic.ini",
                        "downgrade" if target == "base" else "upgrade",
                        target,
                    ],
                    cwd=ROOT,
                    env=environment,
                    check=True,
                )
            subprocess.run(
                [sys.executable, "-m", "pytest", "backend/tests", "-q"],
                cwd=ROOT,
                env=environment,
                check=True,
            )
            print(
                "PASS: real PostgreSQL migrations and backend/runtime tests", flush=True
            )
        finally:
            subprocess.run(
                [
                    str(POSTGRES_BIN_PATH / "pg_ctl"),
                    "-D",
                    str(data),
                    "-m",
                    "fast",
                    "-w",
                    "stop",
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )


if __name__ == "__main__":
    main()
