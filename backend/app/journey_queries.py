"""Deterministic graph queries and an allowlisted explanation boundary.

Inputs are projected state, never raw clinical values or external instructions.
"""

from pydantic import BaseModel, Field


class Milestone(BaseModel):
    key: str
    label: str
    status: str
    phase: str | None = None
    unknown: bool = False


class WaitReason(BaseModel):
    step: Milestone
    prerequisites: list[Milestone]


class PatientAction(BaseModel):
    step_key: str
    instruction: str


class JourneyNode(Milestone):
    description: str = ""
    dependencies: list[str] = Field(default_factory=list)
    order_recorded: bool | None = None
    recorded_state: str
    patient_action_required: bool | None = None
    safe_instructions: list[str] = Field(default_factory=list)


class JourneyContext(BaseModel):
    nodes: list[JourneyNode] = Field(default_factory=list)
    expected_next_steps: list[Milestone] = Field(default_factory=list)
    ready_steps: list[Milestone] = Field(default_factory=list)
    status_available: bool
    current_wait: Milestone | None = None
    wait_reason: list[WaitReason] = Field(default_factory=list)
    completed_steps: list[Milestone] = Field(default_factory=list)
    active_steps: list[Milestone] = Field(default_factory=list)
    blocked_steps: list[Milestone] = Field(default_factory=list)
    next_steps: list[Milestone] = Field(default_factory=list)
    patient_actions: list[PatientAction] = Field(default_factory=list)
    recent_progress: list[Milestone] = Field(default_factory=list)
    safe_instructions: list[str] = Field(default_factory=list)


def milestone(node):
    safe = {k: node[k] for k in ("key", "label", "status", "unknown") if k in node}
    # FHIR businessStatus.text is free text; do not send arbitrary source text to a provider.
    phase = node.get("phase")
    safe["phase"] = (
        phase
        if phase
        in {
            "ready",
            "requested",
            "received",
            "accepted",
            "in-progress",
            "completed",
            "cancelled",
            "sample-collected",
            "processing",
            "awaiting-report",
            "request-sent",
            "acknowledged",
            "specialist-input-received",
        }
        else None
    )
    return Milestone(**safe).model_dump()


def get_current_wait(snapshot):
    nodes = snapshot["nodes"]
    by_key = {n["key"]: n for n in nodes}
    node = by_key.get(snapshot.get("current_step"))
    seen = set()
    while node and node["key"] not in seen:
        seen.add(node["key"])
        blockers = [
            by_key[d]
            for d in node.get("dependencies", node.get("blocker_keys", []))
            if d in by_key and by_key[d]["status"] != "completed"
        ]
        if not blockers:
            break
        node = blockers[0]
    return milestone(node) if node and node["status"] != "completed" else None


def get_wait_reason(snapshot):
    by_key = {n["key"]: n for n in snapshot["nodes"]}
    reasons = []
    for n in snapshot["nodes"]:
        if n["status"] in ("not_started", "cancelled", "completed"):
            continue
        unmet = [
            milestone(by_key[d])
            for d in n.get("dependencies", n.get("blocker_keys", []))
            if d in by_key and by_key[d]["status"] != "completed"
        ]
        if unmet:
            reasons.append({"step": milestone(n), "prerequisites": unmet})
    return reasons


def get_next_steps(snapshot):
    """Forward graph frontier, restricted to recorded work. No invented orders."""
    nodes = snapshot["nodes"]
    current = snapshot.get("current_step")
    if not current:
        return []
    frontier = [current]
    visited = {current}
    result = []
    while frontier:
        parent = frontier.pop(0)
        for n in nodes:
            if n["key"] in visited or parent not in n.get("dependencies", []):
                continue
            visited.add(n["key"])
            if n["status"] not in ("not_started", "cancelled", "completed"):
                result.append(milestone(n))
            else:
                frontier.append(n["key"])
    return result


def get_patient_actions(snapshot):
    if snapshot.get("current_status") == "unavailable":
        return []
    return [
        {"step_key": n["key"], "instruction": n["patient_instruction"]}
        for n in snapshot["nodes"]
        if n.get("patient_action_required") is True
        and n.get("patient_instruction")
        and not n.get("unknown")
        and n["status"] not in ("cancelled", "blocked", "not_started")
    ]


def get_recent_progress(snapshot):
    # Only timestamped completions can be called recent; never use scenario order as time.
    nodes = [
        n
        for n in snapshot["nodes"]
        if n["status"] == "completed" and n.get("completed_at")
    ]
    from datetime import datetime

    def stamp(n):
        try:
            return datetime.fromisoformat(
                n["completed_at"].replace("Z", "+00:00")
            ).timestamp()
        except (ValueError, TypeError):
            return float("-inf")

    return [
        milestone(n)
        for n in sorted(nodes, key=stamp, reverse=True)[:3]
        if stamp(n) != float("-inf")
    ]


def get_expected_next_steps(snapshot):
    """Configured forward frontier, explicitly not evidence of clinical orders."""
    nodes = snapshot["nodes"]
    current = snapshot.get("current_step")
    if current:
        return [
            milestone(n)
            for n in nodes
            if current in n.get("dependencies", [])
            and n["status"] not in ("completed", "cancelled")
        ]
    # After recorded work ends, show the first configured milestones with satisfied dependencies.
    by_key = {n["key"]: n for n in nodes}
    return [
        milestone(n)
        for n in nodes
        if n["status"] == "not_started"
        and n.get("dependencies")
        and all(
            by_key.get(d, {}).get("status") == "completed" for d in n["dependencies"]
        )
    ]


def journey_context(snapshot):
    # All explanation queries operate on the same patient-visible graph.
    snapshot = {
        **snapshot,
        "nodes": [n for n in snapshot["nodes"] if n.get("visible", True)],
    }
    nodes = snapshot["nodes"]
    visible_keys = {n["key"] for n in nodes}
    actions = {a["step_key"]: a["instruction"] for a in get_patient_actions(snapshot)}
    return JourneyContext(
        nodes=[
            JourneyNode(
                **milestone(n),
                description=n.get("description", ""),
                dependencies=[
                    d for d in n.get("dependencies", []) if d in visible_keys
                ],
                order_recorded=n.get("order_recorded"),
                recorded_state="unknown"
                if n.get("unknown")
                else ("order_recorded" if n.get("order_recorded") else "not_recorded")
                if n["status"] == "not_started"
                else n["status"],
                patient_action_required=None
                if n.get("unknown")
                else n["key"] in actions,
                safe_instructions=[actions[n["key"]]] if n["key"] in actions else [],
            )
            for n in nodes
        ],
        expected_next_steps=get_expected_next_steps(snapshot),
        ready_steps=[
            milestone(n)
            for n in nodes
            if n["status"] == "ready" and not n.get("unknown")
        ],
        status_available=snapshot.get("current_status") != "unavailable",
        current_wait=get_current_wait(snapshot),
        wait_reason=get_wait_reason(snapshot),
        completed_steps=[milestone(n) for n in nodes if n["status"] == "completed"],
        active_steps=[
            milestone(n)
            for n in nodes
            if n["status"] in ("ready", "pending", "in_progress")
        ],
        blocked_steps=[milestone(n) for n in nodes if n["status"] == "blocked"],
        next_steps=get_next_steps(snapshot),
        patient_actions=get_patient_actions(snapshot),
        recent_progress=get_recent_progress(snapshot),
        safe_instructions=[snapshot["patient_instruction"]]
        if snapshot.get("patient_instruction")
        and snapshot.get("current_status") != "unavailable"
        else [],
    ).model_dump()
