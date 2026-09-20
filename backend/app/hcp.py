"""Same-origin presenter session for the existing remote specialist operations."""
import hashlib
import hmac
import secrets
import time
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from urllib.parse import parse_qs
from fastapi.responses import RedirectResponse
from .config import settings

router = APIRouter(prefix="/hcp/api/v1")
COOKIE = "carepath_hcp"


def origin_guard(request: Request):
    if request.headers.get("origin") != f"https://{settings().specialist_host}":
        raise HTTPException(403, "Use the Specialist inbox to perform this action")


def signature(value: str, secret: str | None = None):
    return hmac.new((secret or settings().hcp_staff_token).encode(), value.encode(), hashlib.sha256).hexdigest()


def create_ticket(secret: str, receipt: UUID):
    if not secret:
        raise HTTPException(503, "Specialist inbox sign-in is unavailable")
    value = f"handoff.{int(time.time()) + 60}.{secrets.token_hex(16)}.{receipt}"
    return f"{value}.{signature(value, secret)}"


used_tickets: dict[str, int] = {}


def staff(request: Request):
    cookie = request.cookies.get(COOKIE, "")
    try:
        expires, nonce, signed = cookie.split(".")
        valid = (settings().hcp_staff_token and int(expires) > time.time()
                 and hmac.compare_digest(signed, signature(f"session.{expires}.{nonce}")))
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise HTTPException(401, "Staff sign-in required")


@router.post("/auth/session")
async def exchange(request: Request):
    # The authenticated CarePath backend mints a short-lived single-use handoff.
    # No shared staff/service credential is sent to or from the browser.
    raw = await request.body()
    if len(raw) > 2048:
        raise HTTPException(400, "Invalid Specialist sign-in")
    ticket = parse_qs(raw.decode("utf-8", errors="replace")).get("ticket", [""])[0]
    try:
        purpose, expires, nonce, receipt, signed = ticket.split(".")
        value = f"{purpose}.{expires}.{nonce}.{receipt}"
        expiry = int(expires)
        UUID(receipt)
        valid = (settings().hcp_staff_token and purpose == "handoff"
                 and time.time() < expiry <= time.time() + 60
                 and hmac.compare_digest(signed, signature(value)))
    except (ValueError, TypeError):
        valid = False
    if not valid or nonce in used_tickets:
        raise HTTPException(401, "Open the Specialist inbox from CarePath Network to sign in")
    for key, deadline in list(used_tickets.items()):
        if deadline <= time.time():
            del used_tickets[key]
    used_tickets[nonce] = expiry
    value = f"{int(time.time()) + 28800}.{secrets.token_hex(16)}"
    response = RedirectResponse(f"/hcp?receipt={receipt}", status_code=303)
    response.set_cookie(COOKIE, f"{value}.{signature('session.' + value)}", max_age=28800,
                        path="/hcp", secure=True, httponly=True, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/hcp/consultations", dependencies=[Depends(staff)])
def inbox(response: Response, receipt: UUID | None = None):
    from .specialist import list_consultations
    response.headers["Cache-Control"] = "no-store"
    return [{"id": item["id"], "status": item["status"],
             "context": {"request": item["context"].get("request", "Specialist consultation")},
             "updated_at": item["updated_at"]}
            for item in list_consultations()
            if receipt is None or item["id"] == str(receipt)]


def install(service, response_type):
    # Import after specialist's functions are defined to avoid a circular import.
    @router.post("/hcp/consultations/{id}", dependencies=[Depends(origin_guard), Depends(staff)])
    def respond_to_consultation(id: UUID, body: response_type, response: Response):
        from .specialist import respond
        response.headers["Cache-Control"] = "no-store"
        return respond(str(id), body)
    service.include_router(router)
