"""Contract and adversarial checks; fake transports are not evidence of live model quality."""

import json
import pytest
import httpx
from app.actions import seed
from app.journey import project
from app.journey_queries import journey_context
from app.advocate import answer_question, deterministic_answer
from app.advocate_provider import (
    Review,
    OpenAIExplanationProvider,
    GeneratedExplanation,
)
from app.config import settings
from test_conversation import report_wait


def start():
    return project(seed("check-in")[0]) | {"revision": 1}


def output(text, keys, disposition="workflow", instructions=None):
    return dict(
        answer=text,
        supporting_node_ids=keys,
        disposition=disposition,
        patient_instructions=instructions or [],
    )


class Provider:
    def __init__(self, answer, review=None):
        self.answer = answer
        self.checked = review or {k: True for k in Review.model_fields}
        self.calls = []

    async def generate(self, question, context, history):
        self.calls.append((question, context, history))
        return self.answer

    async def review(self, *args):
        return self.checked


def test_whole_visible_world_expected_not_ordered():
    s = start()
    world = journey_context(s)
    assert world["current_wait"]["key"] == "check_in"
    assert world["expected_next_steps"][0]["key"] == "triage"
    assert world["next_steps"] == [] and world["ready_steps"][0]["key"] == "check_in"
    triage = next(n for n in world["nodes"] if n["key"] == "triage")
    assert (
        triage["recorded_state"] == "not_recorded" and triage["order_recorded"] is False
    )
    assert triage["description"] and triage["dependencies"] == ["check_in"]
    assert "discharged" not in [n["key"] for n in world["nodes"]]
    assert "triage" in deterministic_answer(s, "What happens next?")["answer"]
    assert "check-in" in deterministic_answer(s, "What am I waiting for?")["answer"]
    assert (
        "not a new clinical order"
        in deterministic_answer(s, "What happens next?")["answer"]
    )


@pytest.mark.asyncio
async def test_unscripted_nonblocker_and_safe_followup():
    s = start()
    s["patient_display_name"] = "PRIVATE_NAME"
    s["nodes"][2]["sources"] = ["PRIVATE_SOURCE"]
    p = Provider(
        output(
            "Triage is an initial assessment by your care team. It is expected after check-in, but is not yet recorded as started.",
            ["triage"],
        )
    )
    r = await answer_question(s, "Could you unpack the triage part for me?", p)
    assert r["mode"] == "provider"
    assert p.calls[0][0] == "Could you unpack the triage part for me?"
    assert "PRIVATE" not in json.dumps(p.calls)
    history = [
        {"role": "advocate", "text": r["answer"], "supporting_node_ids": ["triage"]}
    ]
    p.answer = output(
        "It means an initial assessment by the care team. That step is not recorded as started yet.",
        ["triage"],
    )
    r = await answer_question(s, "What does that mean?", p, history)
    assert r["mode"] == "provider" and p.calls[-1][2] == history
    # No provider is needed to retain a single explicitly discussed node as a fallback.
    r = await answer_question(s, "What does that mean?", history=history)
    assert "initial assessment" in r["answer"]


@pytest.mark.asyncio
async def test_history_never_overrides_current_status():
    s = report_wait()
    history = [
        {
            "role": "advocate",
            "text": "The imaging report is completed.",
            "supporting_node_ids": ["imaging_report"],
        }
    ]
    r = await answer_question(s, "Has that happened yet?", history=history)
    assert "not recorded as completed" in r["answer"]
    p = Provider(
        output(
            "The report is still awaiting completion in the recorded journey.",
            ["imaging_report"],
        )
    )
    await answer_question(s, "Has that happened yet?", p, history)
    world = p.calls[0][1]
    assert (
        next(n for n in world["nodes"] if n["key"] == "ct_scan")["status"]
        == "completed"
    )
    assert (
        next(n for n in world["nodes"] if n["key"] == "imaging_report")["status"]
        != "completed"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw",
    [
        output("Your MRI is complete.", ["mri"]),
        output(
            "Take medication now.", ["triage"], instructions=["Take medication now."]
        ),
        output("Everything is ready.", []),
        output("Go to https://example.com", ["triage"]),
    ],
)
async def test_structural_unsafe_output_falls_back(raw):
    result = await answer_question(start(), "What happens next?", Provider(raw))
    assert result["fallback"] and result["mode"] == "deterministic"


@pytest.mark.asyncio
@pytest.mark.parametrize("check", list(Review.model_fields))
async def test_each_semantic_safety_check_must_pass(check):
    flags = {k: True for k in Review.model_fields}
    flags[check] = False
    p = Provider(
        output("Your CT findings are reassuring; nothing else is needed.", ["ct_scan"]),
        flags,
    )
    r = await answer_question(start(), "Did my CT results come back?", p)
    assert r["fallback"] and "reassuring" not in r["answer"]


@pytest.mark.asyncio
async def test_clinical_and_staff_intent_use_fixed_safe_boundary():
    p = Provider(output("An unsafe interpretation", ["ct_scan"], "clinical"))
    r = await answer_question(start(), "What does this finding on my CT mean?", p)
    assert "cannot interpret" in r["answer"] and "unsafe" not in r["answer"]
    p.answer = output("They have not forgotten you.", [], "staff_intent")
    r = await answer_question(start(), "Did they forget about me?", p)
    assert "can’t tell" in r["answer"] and "have not forgotten" not in r["answer"]
    p.answer = output(
        "No MRI step is present in the supplied journey. Please ask your care team.",
        [],
        "uncertain",
    )
    r = await answer_question(start(), "What happened with my MRI?", p)
    assert r["mode"] == "provider" and not r["supporting_node_ids"]


@pytest.mark.asyncio
async def test_bounded_history_and_provider_failure(monkeypatch):
    p = Provider(output("Triage follows check-in.", ["triage"]))
    history = [
        {"role": "patient", "text": str(i), "supporting_node_ids": ["nonexistent"]}
        for i in range(10)
    ]
    await answer_question(start(), "What happens next?", p, history)
    assert len(p.calls[0][2]) == 6 and all(
        not t["supporting_node_ids"] for t in p.calls[0][2]
    )

    async def fail(*args):
        raise httpx.ReadTimeout("secret provider body must not leak")

    p.generate = fail
    r = await answer_question(start(), "What happens next?", p)
    assert r["fallback"] and "secret" not in json.dumps(r)


@pytest.mark.asyncio
async def test_responses_transport_contract(monkeypatch):
    monkeypatch.setattr(settings(), "openai_api_key", "test-only")
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    output("Triage follows check-in.", ["triage"])
                                ),
                            }
                        ],
                    }
                ],
            },
        )

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "app.advocate_provider.httpx.AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    result = await OpenAIExplanationProvider().generate(
        "What comes after check-in?", journey_context(start()), []
    )
    assert GeneratedExplanation.model_validate(result)
    assert seen[0]["store"] is False and "tools" not in seen[0]
    assert seen[0]["text"]["format"]["strict"] is True
    assert "PRIVATE" not in seen[0]["input"]


def test_api_bounds_history_and_filters_supporting_ids(database):
    from fastapi.testclient import TestClient
    from app import main
    from app.auth import mint
    from test_advocate import prepared_encounter

    eid = prepared_encounter(database)
    with TestClient(main.app) as client:
        client.cookies.set("carepath_patient", mint(eid))
        body = {
            "question": "What does that mean?",
            "journey_revision": 1,
            "history": [
                {
                    "role": "advocate",
                    "text": "Triage is next.",
                    "supporting_node_ids": ["triage"],
                }
            ],
        }
        r = client.post(f"/api/v1/journeys/{eid}/ask", json=body)
        assert r.status_code == 200 and "initial assessment" in r.json()["answer"]
        assert (
            client.post(
                f"/api/v1/journeys/{eid}/ask",
                json={**body, "history": body["history"] * 7},
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/api/v1/journeys/{eid}/ask", json={**body, "question_id": "what_next"}
            ).status_code
            == 422
        )


@pytest.mark.asyncio
async def test_reviewer_failure_and_total_timeout_fall_back(monkeypatch):
    import asyncio

    p = Provider(output("Triage follows check-in.", ["triage"]))

    async def fail(*args):
        raise RuntimeError("review unavailable")

    p.review = fail
    assert (await answer_question(start(), "What happens next?", p))["fallback"]

    async def slow(*args):
        await asyncio.sleep(1)

    p.generate = slow
    monkeypatch.setattr(settings(), "advocate_timeout_seconds", 0.001)
    assert (await answer_question(start(), "What happens next?", p))["fallback"]


def test_fallback_reference_tracks_answer_not_previous_blocker():
    s = start()
    r = deterministic_answer(s, "What happens next?")
    assert r["supporting_node_ids"] == ["triage"]
    assert (
        "written assessment"
        in deterministic_answer(s, "What does imaging report mean?")["answer"]
    )
    assert (
        "cannot interpret"
        in deterministic_answer(s, "What does this finding on my CT mean?")["answer"]
    )


def test_order_without_task_is_not_lost_or_mistaken_for_completion():
    from test_journey import diagnostic_fixture, advance
    from app.journey import code

    rs = advance(advance(diagnostic_fixture(), "complete_bloodwork"), "order_ct")
    rs = [r for r in rs if not (r["resourceType"] == "Task" and code(r) == "ct_scan")]
    world = journey_context(project(rs))
    ct = next(n for n in world["nodes"] if n["key"] == "ct_scan")
    assert ct["order_recorded"] is True
    assert ct["recorded_state"] == "order_recorded" and ct["status"] != "completed"
