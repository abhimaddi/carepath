"""Check ANS configuration; --connect performs discovery/verification only."""

import argparse
import asyncio
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.config import settings
from app.network import ANSAdapter


def configuration_errors(s):
    missing = [
        key.upper()
        for key in ("ans_base_url", "ans_executable", "specialist_service_token")
        if not getattr(s, key)
    ]
    if not s.ans_oauth_token and not (
        s.ans_api_key and (s.ans_api_secret or ":" in s.ans_api_key)
    ):
        missing.append("ANS_OAUTH_TOKEN or ANS_API_KEY + ANS_API_SECRET")
    errors = ["Missing: " + ", ".join(missing)] if missing else []
    if s.ans_base_url:
        origin = urlsplit(s.ans_base_url)
        if (
            origin.scheme != "https"
            or not origin.hostname
            or origin.username
            or origin.password
            or origin.query
            or origin.fragment
        ):
            errors.append(
                "ANS_BASE_URL must use HTTPS without embedded credentials/query"
            )
    if s.ans_executable and not (
        Path(s.ans_executable).is_file() and os.access(s.ans_executable, os.X_OK)
    ):
        errors.append("ANS_EXECUTABLE is not an executable file")
    if (
        s.advocate_host != "advocate.trycarepath.us"
        or s.specialist_host != "specialist.trycarepath.us"
    ):
        errors.append(
            "Configured identities differ from the agreed CarePath identities"
        )
    return errors


async def connect(s):
    if s.ans_mode != "live":
        raise RuntimeError("ANS_MODE must explicitly be live before connecting")
    adapter = ANSAdapter()
    result = await adapter.discover()
    candidates = result.get("candidates", [])
    target = [
        c
        for c in candidates
        if urlsplit(c.get("endpoint", "")).hostname == s.specialist_host
    ]
    if not target:
        raise RuntimeError(
            "No registered compatible CarePath specialist endpoint discovered"
        )
    for candidate in target:
        await adapter.verify(candidate)
    print("PASS: live discovery and verification; no consultation submitted")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connect", action="store_true")
    args = parser.parse_args()
    s = settings()
    errors = configuration_errors(s)
    if errors:
        raise SystemExit("\n".join(errors))
    print("Configuration present; registry/certificate validity not yet verified")
    if args.connect:
        try:
            asyncio.run(connect(s))
        except Exception:
            raise SystemExit(
                "ANS discovery/verification failed; no consultation submitted"
            ) from None
