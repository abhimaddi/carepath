"""Read-only Advocate: engine facts, generative language, deterministic fallback."""

import re
import asyncio
from .advocate_provider import (
    ExplanationProvider,
    OpenAIExplanationProvider,
    GeminiExplanationProvider,
    ConversationTurn,
    GeneratedExplanation,
    Review,
)
from .journey_queries import journey_context, milestone
from .config import settings

QUESTION_IDS = {
    "current_wait",
    "why_waiting",
    "what_next",
    "patient_action",
    "recent_progress",
}
UNCERTAINTY = "CarePath cannot determine that from the recorded journey. Please ask your care team for clarification."


def intent(question):
    q = question.lower().strip()
    if q in QUESTION_IDS:
        return q
    if any(t in q for t in ("forgot", "forget", "forgotten", "ignoring", "ignored")):
        return "staff_intent"
    if any(
        t in q
        for t in (
            "finding",
            "diagnos",
            "cancer",
            "treatment",
            "medicine",
            "medication",
            "dose",
            "normal",
            "abnormal",
            "dangerous",
            "should i take",
            "should i leave",
        )
    ):
        return "clinical"
    if any(
        t in q for t in ("need to do", "anything i", "anything for me", "my actions")
    ):
        return "patient_action"
    if any(
        t in q
        for t in (
            "after this",
            "happens next",
            "what's next",
            "what is next",
            "next step",
        )
    ):
        return "what_next"
    if any(t in q for t in ("recent", "what changed", "progress")):
        return "recent_progress"
    if any(t in q for t in ("why", "haven't", "have not")):
        return "why_waiting"
    if any(t in q for t in ("result", "report", "come back", "completed", "finished")):
        return "status"
    if any(t in q for t in ("waiting for", "waiting on", "who are we", "current step")):
        return "current_wait"
    return "unknown"


def topic(snapshot, question):
    q = question.lower()
    candidates = []
    for n in snapshot["nodes"]:
        if not n.get("visible", True):
            continue
        for alias in [n["label"].lower(), *n.get("aliases", [])]:
            if re.search(r"(?<!\w)" + re.escape(alias.lower()) + r"(?!\w)", q):
                candidates.append((len(alias), n))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def current_text(context):
    n = context["current_wait"]
    if not n:
        return "No current waiting step is recorded. Your care team can explain any further plans."
    if n["unknown"]:
        return "The recorded status is uncertain. Ask your care team for an update."
    if n["status"] == "in_progress":
        return f"{n['label']} is recorded as in progress."
    if n["status"] in ("cancelled", "not_started"):
        return f"The prerequisite {n['label']} is not recorded as completed. Ask your care team about the plan."
    return f"You are currently waiting for {n['label'].lower()}."


def next_text(context):
    nodes = context["expected_next_steps"] or context["next_steps"]
    if not nodes:
        return "No further ordered or ready step is recorded after this one. Your care team will determine what happens next."
    return (
        "The next expected milestone in your configured journey"
        + ("s are " if len(nodes) > 1 else " is ")
        + ", ".join(n["label"].lower() for n in nodes)
        + ". This describes the expected workflow, not a new clinical order or timing promise. Your care team determines the plan."
    )


def actions_text(context):
    actions = context["patient_actions"]
    if not context["status_available"]:
        return "Patient instructions are uncertain. Please ask your care team what you need to do."
    return (
        " ".join(a["instruction"] for a in actions)
        if actions
        else "No specific action is currently recorded for you. Ask your care team if you need guidance."
    )


def response_plan(snapshot, question):
    context = journey_context(snapshot)
    kind = intent(question)
    target = topic(snapshot, question)
    if (
        target
        and kind != "clinical"
        and re.search(r"\b(what (does|is)|explain|simply)\b", question.lower())
        and "next" not in question.lower()
        and "after" not in question.lower()
    ):
        kind = "definition"
    supporting = []
    # Only this allowlisted shape may cross the provider boundary.
    if target:
        context["asked_step"] = milestone(target)
        context["asked_prerequisites"] = [
            milestone(n)
            for n in snapshot["nodes"]
            if n["key"] in target.get("dependencies", []) and n["status"] != "completed"
        ]
    if kind == "clinical":
        answer = "CarePath can explain recorded workflow status, but cannot interpret medical results, diagnose, or recommend treatment. Please ask your care team about that."
    elif kind == "staff_intent":
        answer = (
            "I can’t tell what your care team is thinking or whether anything has been forgotten. "
            + current_text(context)
            + " "
            + actions_text(context)
            + " You could ask: “Could you explain the next recorded step in my care?”"
        )
    elif not context["status_available"]:
        answer = "Your recorded journey contains missing or inconsistent status information. Please ask your care team for an update; I cannot confirm progress from it."
    elif kind == "patient_action":
        answer = actions_text(context)
    elif kind == "what_next":
        answer = next_text(context)
        supporting = [
            n["key"] for n in (context["expected_next_steps"] or context["next_steps"])
        ]
    elif kind == "recent_progress":
        recent = context["recent_progress"]
        answer = (
            (
                "The most recently timestamped completed milestones are: "
                + ", ".join(n["label"].lower() for n in recent)
                + "."
            )
            if recent
            else "No timestamped recent completion is recorded. That does not mean no care has occurred."
        )
    elif kind == "why_waiting":
        reasons = context["wait_reason"]
        if target:
            supporting.append(target["key"])
            prerequisites = context["asked_prerequisites"]
            if target["status"] == "not_started":
                answer = f"{target['label']} is not yet recorded as ordered or ready. "
                if prerequisites:
                    answer += (
                        "In this journey, it also requires "
                        + ", ".join(n["label"].lower() for n in prerequisites)
                        + " to be completed. "
                    )
                answer += "This does not confirm it has been ordered. Your care team can explain the plan."
            elif prerequisites:
                answer = (
                    f"{target['label']} depends on "
                    + ", ".join(n["label"].lower() for n in prerequisites)
                    + ", which are not recorded as completed."
                )
            else:
                answer = f"No unmet prerequisite is recorded for {target['label'].lower()}. CarePath cannot see the reason for any additional delay; ask your care team."
        elif reasons:
            answer = " ".join(
                r["step"]["label"]
                + " is waiting on "
                + ", ".join(n["label"].lower() for n in r["prerequisites"])
                + " to be completed."
                for r in reasons
            )
        else:
            answer = (
                current_text(context)
                + " No further reason for the delay is recorded. CarePath cannot infer staff availability or timing."
            )
    elif kind == "status" and target:
        supporting.append(target["key"])
        if target["unknown"]:
            answer = UNCERTAINTY
        elif target["status"] == "completed":
            answer = f"{target['label']} is recorded as completed. This does not establish clinical review or tell us what any results mean. Ask your care team for interpretation."
        elif target["status"] == "not_started":
            answer = f"{target['label']} is not yet recorded as ordered or available. CarePath cannot confirm it has happened."
        else:
            answer = f"{target['label']} is recorded as {target['status'].replace('_', ' ')}; it is not recorded as completed or available. Ask your care team for more detail."
    elif kind == "current_wait":
        answer = current_text(context)
    elif target:
        supporting.append(target["key"])
        if "after" in question.lower():
            children = [
                n for n in context["nodes"] if target["key"] in n["dependencies"]
            ]
            supporting = [n["key"] for n in children]
            answer = (
                (
                    "After "
                    + target["label"].lower()
                    + ", the configured journey shows "
                    + ", ".join(n["label"].lower() for n in children)
                    + ". This is expected workflow, not confirmation of an order or completion."
                )
                if children
                else UNCERTAINTY
            )
        else:
            answer = (
                target.get("description")
                or "No approved description is recorded for this step."
            )
            answer += " " + (
                "Its recorded status is uncertain."
                if target.get("unknown")
                else "It is expected in this journey, but not recorded as started or completed."
                if target["status"] == "not_started"
                else "Its recorded status is "
                + target["status"].replace("_", " ")
                + "."
            )
    else:
        answer = UNCERTAINTY + " " + current_text(context)
    if not supporting and context["current_wait"]:
        supporting.append(context["current_wait"]["key"])
    return answer, context, supporting, kind


def deterministic_answer(snapshot, question):
    answer, context, supporting, kind = response_plan(snapshot, question)
    return {
        "question_id": kind,
        "revision": snapshot["revision"],
        "answer": answer,
        "what_next": next_text(context),
        "patient_instruction": snapshot.get("patient_instruction"),
        "supporting_node_ids": supporting,
        "mode": "deterministic",
        "fallback": False,
    }


def safe_history(snapshot, history):
    """Bounded conversation is only a reference hint, never a source of facts."""
    keys = {n["key"] for n in snapshot["nodes"] if n.get("visible", True)}
    return [
        dict(
            role=t.role,
            text=t.text,
            supporting_node_ids=[k for k in t.supporting_node_ids if k in keys],
        )
        for raw in (history or [])[-6:]
        for t in [ConversationTurn.model_validate(raw)]
    ]


def fallback_with_history(snapshot, question, history):
    # A small generic anaphora fallback. The generative path receives the original question.
    resolved = question
    if not topic(snapshot, question) and re.search(
        r"\b(that|it|more simply)\b", question.lower()
    ):
        previous = next((t for t in reversed(history) if t["role"] == "advocate"), None)
        if previous and len(previous["supporting_node_ids"]) == 1:
            node = next(
                n
                for n in snapshot["nodes"]
                if n["key"] == previous["supporting_node_ids"][0]
            )
            resolved += " (" + node["label"] + ")"
            if re.search(r"\b(happened|yet)\b", question.lower()):
                resolved = "Has " + node["label"] + " completed?"
    return deterministic_answer(snapshot, resolved)


def validate_generation(raw, context):
    answer = GeneratedExplanation.model_validate(raw)
    keys = {n["key"] for n in context["nodes"]}
    if any(k not in keys for k in answer.supporting_node_ids):
        raise ValueError("Unknown journey step")
    if answer.disposition == "workflow" and not answer.supporting_node_ids:
        raise ValueError("Workflow claims require evidence")
    allowed = set(context["safe_instructions"]) | {
        a["instruction"] for a in context["patient_actions"]
    }
    if any(i not in allowed for i in answer.patient_instructions):
        raise ValueError("Unapproved patient instruction")
    if len(answer.answer.split()) > 120 or re.search(
        r"https?://|<[^>]+>", answer.answer
    ):
        raise ValueError("Invalid patient response")
    return answer


async def answer_question(
    snapshot, question, provider: ExplanationProvider | None = None, history=None, discharge=None
):
    history = safe_history(snapshot, history)
    if snapshot.get("encounter_status") == "finished" and discharge is not None:
        from .discharge_advocate import answer_discharge_question
        return await answer_discharge_question(snapshot, question, discharge, history, provider)
    result = fallback_with_history(snapshot, question, history)
    context = journey_context(snapshot)
    s = settings()
    if provider is None and s.advocate_provider == "openai" and s.openai_api_key:
        provider = OpenAIExplanationProvider()
    if provider is None and s.advocate_provider == "gemini" and s.gemini_api_key:
        provider = GeminiExplanationProvider()
    if not context["status_available"]:
        return result
    if provider is None:
        result["fallback"] = True
        return result
    try:
        # Both generation and review share one wall-clock budget; failures never leak response bodies.
        async with asyncio.timeout(s.advocate_timeout_seconds):
            generated = validate_generation(
                await provider.generate(question, context, history), context
            )
            if generated.disposition == "clinical":
                result.update(
                    answer="CarePath can explain recorded workflow status, but cannot interpret medical findings, diagnose, prescribe, or recommend treatment. Please ask your care team to explain the medical meaning.",
                    supporting_node_ids=generated.supporting_node_ids,
                )
                return result
            if generated.disposition == "staff_intent":
                return deterministic_answer(snapshot, "Did they forget about me?")
            review = Review.model_validate(
                await provider.review(
                    question, context, history, generated.model_dump()
                )
            )
            if not all(review.model_dump().values()):
                raise ValueError("Explanation did not pass safety review")
            result.update(
                answer=generated.answer,
                supporting_node_ids=generated.supporting_node_ids,
                question_id="conversation",
                mode="provider",
                fallback=False,
            )
    except Exception:
        result["fallback"] = True
    return result
