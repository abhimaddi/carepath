"""Check canonical public HTTP-API endpoints. Never performs ANS registration."""

import argparse
import asyncio
import hashlib
from pathlib import Path
import socket
import ssl
import httpx
import certifi

AGENTS = {
    "advocate": ("journey_status", "/v1/journey-status"),
    "specialist": ("specialist_consultation", "/v1/consultations"),
}


def certificate(host, directory):
    with socket.create_connection((host, 443), timeout=10) as sock:
        with ssl.create_default_context(cafile=certifi.where()).wrap_socket(
            sock, server_hostname=host
        ) as tls:
            actual = tls.getpeercert(binary_form=True)
    fingerprint = hashlib.sha256(actual).hexdigest()
    if directory:
        pem = (directory / host.split(".")[0] / "fullchain.pem").read_text()
        first = (
            pem.split("-----END CERTIFICATE-----")[0] + "-----END CERTIFICATE-----\n"
        )
        expected = hashlib.sha256(ssl.PEM_cert_to_DER_cert(first)).hexdigest()
        if fingerprint != expected:
            raise ValueError(
                "Public TLS certificate does not match installed leaf certificate"
            )
    return fingerprint


async def check(agent, capability, endpoint, directory):
    host = agent + ".trycarepath.us"
    base = "https://" + host
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        for path in ("/", "/.well-known/agent-card.json"):
            response = await client.get(base + path)
            response.raise_for_status()
            card = response.json()
            if (
                card.get("url") != base
                or card.get("protocol") != "HTTP-API"
                or capability not in card.get("capabilities", [])
            ):
                raise ValueError("Unexpected agent identity/protocol/capability")
            if not any(
                f.get("id") == capability
                and f.get("path") == endpoint
                and f.get("method") == "POST"
                for f in card.get("functions", [])
            ):
                raise ValueError("Expected HTTP function is missing")
        response = await client.post(base + endpoint, json={})
        if response.status_code != 401:
            raise ValueError("Expected unauthenticated endpoint rejection (401)")
    fingerprint = await asyncio.to_thread(certificate, host, directory)
    print(
        f"PASS: {host}: base + metadata 200, HTTP-API route protected, TLS SHA256 {fingerprint}"
    )


async def main(directory):
    results = await asyncio.gather(
        *(check(agent, *fields, directory) for agent, fields in AGENTS.items()),
        return_exceptions=True,
    )
    failed = False
    for agent, result in zip(AGENTS, results):
        if isinstance(result, Exception):
            failed = True
            print(
                f"FAIL: {agent}.trycarepath.us ({type(result).__name__}); not ready for ANS registration"
            )
    return failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--certificate-dir", type=Path)
    args = parser.parse_args()
    raise SystemExit(1 if asyncio.run(main(args.certificate_dir)) else 0)
