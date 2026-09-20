from dataclasses import replace
import pytest
from app.actions import seed, task
from app.scenarios import Scenario, Step, MAYA, SCENARIOS
from app.journey import project
from app.journey_queries import (
    get_current_wait,
    get_wait_reason,
    get_next_steps,
    get_patient_actions,
    get_recent_progress,
)
from test_journey import diagnostic_fixture, advance


def small():
    rs, e, p = seed("triage-ready")
    rs = [r for r in rs if r["resourceType"] != "Task"]
    graph = Scenario(
        "short-visit-v1",
        (
            Step(
                "review", "Review with the care team", ("intake",), task_code="review"
            ),
            Step("intake", "Intake conversation", task_code="intake"),
            Step(
                "instructions",
                "Recorded instructions",
                ("review",),
                task_code="instructions",
                patient_instruction="Ask your care team for the recorded instructions.",
                action_statuses=("ready",),
            ),
        ),
    )
    rs += [task("intake", e, p, "requested"), task("review", e, p, "requested")]
    return rs, graph, e, p


def test_second_graph_and_distinct_queries_without_engine_changes():
    rs, graph, _, _ = small()
    snap = project(rs, graph)
    assert [n["key"] for n in snap["nodes"]] == ["intake", "review", "instructions"]
    assert get_current_wait(snap)["key"] == "intake"
    assert get_wait_reason(snap)[0]["step"]["key"] == "review"
    assert get_wait_reason(snap)[0]["prerequisites"][0]["key"] == "intake"
    assert [n["key"] for n in get_next_steps(snap)] == ["review"]
    assert get_patient_actions(snap) == []
    rs[-2]["status"] = "completed"
    snap = project(rs, graph)
    assert snap["current_step"] == "review"
    assert get_wait_reason(snap) == []
    assert get_next_steps(snap) == []  # instructions have not been recorded


def test_new_prerequisite_changes_context_and_no_inferred_actions():
    rs, graph, e, p = small()
    rs[-2]["status"] = "completed"
    initial = project(rs, graph)
    extended = replace(
        graph,
        steps=graph.steps
        + (Step("confirmation", "Care-team confirmation", task_code="confirmation"),),
    )
    extended = replace(
        extended,
        steps=tuple(
            replace(s, dependencies=("intake", "confirmation"))
            if s.key == "review"
            else s
            for s in extended.steps
        ),
    )
    rs.append(task("confirmation", e, p, "requested"))
    after = project(rs, extended)
    assert initial["journey_context"]["wait_reason"] == []
    assert (
        after["journey_context"]["wait_reason"][0]["prerequisites"][0]["key"]
        == "confirmation"
    )
    assert get_patient_actions(after) == []
    # Optional/unrecorded scenario nodes are not announced as orders or patient actions.
    assert all(n["key"] != "instructions" for n in get_next_steps(after))


def test_explicit_action_and_timestamped_progress_only():
    rs, graph, e, p = small()
    for r in rs:
        if r["resourceType"] == "Task":
            r["status"] = "completed"
    rs[-1]["executionPeriod"] = {"end": "2026-09-20T12:00:00Z"}
    rs.append(task("instructions", e, p, "ready"))
    snap = project(rs, graph)
    assert get_patient_actions(snap) == [
        {
            "step_key": "instructions",
            "instruction": "Ask your care team for the recorded instructions.",
        }
    ]
    assert [n["key"] for n in get_recent_progress(snap)] == ["review"]
    rs[-1]["status"] = "cancelled"
    assert get_patient_actions(project(rs, graph)) == []


def test_invalid_graph_fails_closed():
    with pytest.raises(ValueError, match="Cyclic"):
        Scenario("bad", (Step("a", "A", ("b",)), Step("b", "B", ("a",)))).ordered()
    with pytest.raises(ValueError, match="Unknown"):
        Scenario("bad", (Step("a", "A", ("missing",)),)).ordered()


def test_maya_configuration_preserves_report_and_order_boundaries():
    rs = advance(diagnostic_fixture(), "complete_bloodwork")
    snap = project(rs, MAYA)
    assert snap["current_step"] is None and get_next_steps(snap) == []
    for action in ["order_ct", "authorize_consultation", "start_ct", "complete_ct"]:
        rs = advance(rs, action)
    snap = project(rs, MAYA)
    assert get_current_wait(snap)["key"] == "imaging_report"
    assert get_next_steps(snap)[0]["key"] == "consultation"
    assert get_wait_reason(snap)[0]["prerequisites"][0]["key"] == "imaging_report"
    assert "imaging_report" not in [
        n["key"] for n in snap["journey_context"]["completed_steps"]
    ]


@pytest.mark.asyncio
async def test_worker_persists_second_scenario_edges(database, monkeypatch):
    from app.db import Encounter, Event, Edge
    from app.worker import process_event
    from test_pipeline import FixtureFHIR
    from sqlalchemy import select

    rs, graph, e, p = small()
    monkeypatch.setitem(SCENARIOS, graph.version, graph)
    with database() as db:
        enc = Encounter(fhir_id=e, patient_id=p, scenario_version=graph.version)
        db.add(enc)
        db.flush()
        event = Event(
            encounter_id=enc.id, dedupe_key="second", kind="webhook", payload={}
        )
        db.add(event)
        db.commit()
        eid = enc.id
        event_id = event.id
    await process_event(event_id, FixtureFHIR(rs))
    with database() as db:
        assert db.get(Encounter, eid).snapshot["current_step"] == "intake"
        assert {(e.source, e.target) for e in db.scalars(select(Edge))} == {
            ("intake", "review"),
            ("review", "instructions"),
        }


def test_unapproved_source_text_never_enters_patient_snapshot():
    rs, graph, _, _ = small()
    rs[-1]["businessStatus"] = {"text": "PRIVATE CLINICAL TEXT"}
    snap = project(rs, graph)
    import json

    assert "PRIVATE CLINICAL TEXT" not in json.dumps(
        {k: v for k, v in snap.items() if k != "sources"}
    )
    assert snap["current_status"] == "unavailable"
