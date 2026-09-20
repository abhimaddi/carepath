import base64, hashlib, hmac, json, time
from fastapi import HTTPException, Request
from .config import settings


def mint(encounter_id):
    secret = settings().session_secret
    if not secret:
        raise HTTPException(503, "Session signing is not configured")
    payload = base64.urlsafe_b64encode(
        json.dumps({"encounter": encounter_id, "expires": time.time() + 86400}).encode()
    ).decode()
    return (
        payload
        + "."
        + hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    )


def staff(request: Request):
    secret = settings().staff_token
    value = request.cookies.get("carepath_staff") or request.headers.get(
        "authorization", ""
    ).removeprefix("Bearer ")
    if not secret or not hmac.compare_digest(secret, value):
        raise HTTPException(401, "Staff session required")


def verify_encounter_token(token: str, encounter_id: str):
    try:
        payload, sig = token.split(".")
        expected = hmac.new(
            settings().session_secret.encode(), payload.encode(), hashlib.sha256
        ).hexdigest()
        data = json.loads(base64.urlsafe_b64decode(payload))
        valid = (
            settings().session_secret
            and hmac.compare_digest(sig, expected)
            and data["encounter"] == encounter_id
            and data["expires"] > time.time()
        )
        if not valid:
            raise ValueError("Invalid encounter scope")
    except Exception:
        raise HTTPException(401, "Encounter session required")


def patient(request: Request, encounter_id):
    verify_encounter_token(request.cookies.get("carepath_patient", ""), encounter_id)


def advocate_service(request: Request):
    secret = settings().advocate_service_token
    value = request.headers.get("authorization", "")
    if not secret or not hmac.compare_digest(value, "Bearer " + secret):
        raise HTTPException(401, "Advocate service authentication required")
