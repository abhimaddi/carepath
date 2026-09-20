from typing import Literal
import hmac
from fastapi import FastAPI, HTTPException, Request, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from .db import Session, Consultation, now
from .config import settings

service = FastAPI(title="CarePath synthetic specialist", version="0.1.0")


class ConsultationInput(BaseModel):
    request_id: str = Field(max_length=100)
    case_token: str = Field(max_length=100)
    capability: Literal["specialist_consultation"]
    context: dict


class ResponseInput(BaseModel):
    status: Literal["accepted", "completed", "rejected"]
    response: str | None = Field(default=None, max_length=2000)


def service_auth(request: Request):
    token = settings().specialist_service_token
    if not token or not hmac.compare_digest(
        request.headers.get("authorization", ""), f"Bearer {token}"
    ):
        raise HTTPException(401, "Service authentication required")


@service.get("/", include_in_schema=False)
@service.get("/.well-known/agent-card.json")
def card():
    return {
        "name": "CarePath Specialist",
        "url": f"https://{settings().specialist_host}",
        "version": "1.0.0",
        "protocol": "HTTP-API",
        "capabilities": ["specialist_consultation"],
        "functions": [
            {
                "id": "specialist_consultation",
                "method": "POST",
                "path": "/v1/consultations",
            }
        ],
        "authentication": {"scheme": "Bearer"},
        "synthetic": True,
    }


@service.post(
    "/v1/consultations", dependencies=[Depends(service_auth)], status_code=202
)
def submit(body: ConsultationInput):
    with Session() as db:
        c = db.scalar(
            select(Consultation).where(Consultation.request_id == body.request_id)
        )
        if c and c.request != body.model_dump():
            raise HTTPException(409, "Request ID reused with different content")
        if not c:
            c = Consultation(request_id=body.request_id, request=body.model_dump())
            db.add(c)
            db.commit()
        return {"receipt_id": c.id, "status": c.status}


@service.get("/v1/consultations/{id}", dependencies=[Depends(service_auth)])
def status(id: str):
    with Session() as db:
        c = db.get(Consultation, id)
        if not c:
            raise HTTPException(404, "Consultation not found")
        return {
            "receipt_id": c.id,
            "status": c.status,
            "response": c.response,
            "updated_at": c.updated_at.isoformat(),
        }


# HCP operations are exposed by the main API with its same-origin staff session.
def list_consultations():
    with Session() as db:
        return [
            {
                "id": c.id,
                "status": c.status,
                "context": c.request["context"],
                "case_token": c.request["case_token"],
                "updated_at": c.updated_at.isoformat(),
            }
            for c in db.scalars(
                select(Consultation).order_by(Consultation.updated_at.desc())
            )
        ]


def respond(id, body):
    with Session() as db:
        c = db.get(Consultation, id)
        if not c:
            raise HTTPException(404, "Consultation not found")
        if c.status in ("completed", "rejected") or (
            body.status == "completed" and c.status != "accepted"
        ):
            raise HTTPException(409, "Invalid specialist transition")
        if body.status == "completed" and not (body.response and body.response.strip()):
            raise HTTPException(
                422, "Specialist input is required to complete the consultation"
            )
        c.status = body.status
        c.response = body.response
        c.updated_at = now()
        db.commit()
        return {"status": c.status}


# Same-host browser access reuses the existing HCP operations and database.
from .hcp import install as install_hcp

install_hcp(service, ResponseInput)
