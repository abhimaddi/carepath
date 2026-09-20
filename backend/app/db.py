import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from .config import settings


def uid():
    return str(uuid.uuid4())


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Encounter(Base):
    __tablename__ = "encounters"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    run_id: Mapped[str] = mapped_column(String, default=uid)
    patient_id: Mapped[str] = mapped_column(String)
    fhir_id: Mapped[str] = mapped_column(String, unique=True)
    scenario_version: Mapped[str] = mapped_column(String, default="maya-v1")
    revision: Mapped[int] = mapped_column(Integer, default=0)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(default=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class Node(Base):
    __tablename__ = "journey_nodes"
    __table_args__ = (UniqueConstraint("encounter_id", "key"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"))
    key: Mapped[str] = mapped_column(String)
    data: Mapped[dict] = mapped_column(JSON)


class Edge(Base):
    __tablename__ = "journey_edges"
    __table_args__ = (UniqueConstraint("encounter_id", "source", "target"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"))
    source: Mapped[str] = mapped_column(String)
    target: Mapped[str] = mapped_column(String)
    relationship: Mapped[str] = mapped_column(String, default="required_before")


class Source(Base):
    __tablename__ = "journey_node_sources"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    node_id: Mapped[str] = mapped_column(ForeignKey("journey_nodes.id"))
    reference: Mapped[str] = mapped_column(String)
    version: Mapped[str] = mapped_column(String)


class Event(Base):
    __tablename__ = "journey_events"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    dedupe_key: Mapped[str] = mapped_column(String, unique=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    kind: Mapped[str] = mapped_column(String)
    payload: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now
    )


class Update(Base):
    __tablename__ = "journey_updates"
    __table_args__ = (UniqueConstraint("encounter_id", "revision"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"))
    revision: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    event_id: Mapped[str] = mapped_column(String)


class Command(Base):
    __tablename__ = "staff_commands"
    __table_args__ = (UniqueConstraint("encounter_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"))
    idempotency_key: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    state: Mapped[str] = mapped_column(String, default="pending")
    references: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(String, nullable=True)


class Job(Base):
    __tablename__ = "integration_jobs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"))
    key: Mapped[str] = mapped_column(String, unique=True)
    state: Mapped[str] = mapped_column(String, default="pending")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now
    )


class Interaction(Base):
    __tablename__ = "agent_interactions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"))
    stage: Mapped[str] = mapped_column(String)
    data: Mapped[dict] = mapped_column(JSON)
    mode: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


engine = create_engine(settings().database_url, pool_pre_ping=True)
if settings().database_url.startswith("sqlite:"):
    from sqlalchemy import event as sqlalchemy_event

    @sqlalchemy_event.listens_for(engine, "connect")
    def sqlite_settings(connection, record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


Session = sessionmaker(engine, expire_on_commit=False)


class Consultation(Base):
    __tablename__ = "specialist_consultations"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    request_id: Mapped[str] = mapped_column(String, unique=True)
    request: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String, default="received")
    response: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class DischargeRecord(Base):
    __tablename__ = "discharge_records"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), primary_key=True)
    patient_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    fhir_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    fhir_references: Mapped[list] = mapped_column(JSON, default=list)
    source_type: Mapped[str | None] = mapped_column(String, nullable=True)
    source_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_fingerprint: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="pending")
    guide: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    attempt_key: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
