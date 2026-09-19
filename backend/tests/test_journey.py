from copy import deepcopy
from app.actions import seed, apply_action
from app.journey import project, code


def advance(rs, action):
    changes = apply_action(rs, action, action)
    ids = {r["id"] for r in changes}
    return [r for r in rs if r["id"] not in ids] + changes


def diagnostic_fixture():
    rs, _, _ = seed("triage-ready")
    for action in [
        "complete_triage",
        "start_evaluation",
        "complete_evaluation",
        "order_bloodwork",
        "collect_sample",
        "start_processing",
    ]:
        rs = advance(rs, action)
    return rs


def test_triage():
    rs, _, _ = seed("triage-ready")
    rs = advance(rs, "complete_triage")
    s = project(rs)
    assert s["current_step"] == "evaluation"
    assert next(n for n in s["nodes"] if n["key"] == "triage")["status"] == "completed"


def test_no_invented_ct_order():
    s = project(advance(diagnostic_fixture(), "complete_bloodwork"))
    assert s["current_step"] is None
    assert (
        next(n for n in s["nodes"] if n["key"] == "ct_scan")["status"] == "not_started"
    )


def test_ct_then_report_then_authorized_consult():
    rs = advance(diagnostic_fixture(), "order_ct")
    assert (
        next(n for n in project(rs)["nodes"] if n["key"] == "ct_scan")["status"]
        == "blocked"
    )
    rs = advance(rs, "complete_bloodwork")
    assert project(rs)["current_step"] == "ct_scan"
    rs = advance(rs, "start_ct")
    rs = advance(rs, "complete_ct")
    assert project(rs)["current_step"] == "imaging_report"
    rs = advance(rs, "publish_imaging_report")
    assert (
        next(n for n in project(rs)["nodes"] if n["key"] == "consultation")["status"]
        == "not_started"
    )
    rs = advance(rs, "authorize_consultation")
    assert project(rs)["current_step"] == "consultation"


def test_cancellation_does_not_satisfy_dependency():
    rs = advance(diagnostic_fixture(), "order_ct")
    next(
        r
        for r in rs
        if r["resourceType"] == "ServiceRequest" and code(r) == "bloodwork"
    )["status"] = "revoked"
    assert (
        next(n for n in project(rs)["nodes"] if n["key"] == "ct_scan")["status"]
        == "blocked"
    )


def test_unknown_task_status_is_not_reassuring():
    rs, _, _ = seed("triage-ready")
    next(r for r in rs if r["resourceType"] == "Task" and code(r) == "triage")[
        "status"
    ] = "failed"
    assert project(rs)["current_status"] == "unavailable"
    assert project(rs)["patient_action_required"] is None


def test_consult_requires_matching_clinician_and_imaging_order():
    from app.journey import consultation_authorized

    rs = diagnostic_fixture()
    for action in [
        "order_ct",
        "authorize_consultation",
        "complete_bloodwork",
        "start_ct",
        "complete_ct",
        "publish_imaging_report",
    ]:
        rs = advance(rs, action)
    assert consultation_authorized(rs)
    modified = deepcopy(rs)
    next(
        r
        for r in modified
        if r["resourceType"] == "ServiceRequest" and code(r) == "consultation"
    )["requester"] = {"reference": "Patient/arbitrary"}
    assert not consultation_authorized(modified)
    next(
        r
        for r in rs
        if r["resourceType"] == "DiagnosticReport" and code(r) == "imaging_report"
    )["basedOn"] = [{"reference": "ServiceRequest/unrelated"}]
    assert not consultation_authorized(rs)


def test_cancelled_order_not_completed_by_report():
    rs = advance(diagnostic_fixture(), "complete_bloodwork")
    next(
        r
        for r in rs
        if r["resourceType"] == "ServiceRequest" and code(r) == "bloodwork"
    )["status"] = "revoked"
    assert (
        next(n for n in project(rs)["nodes"] if n["key"] == "bloodwork")["status"]
        == "cancelled"
    )


def test_unrelated_report_does_not_complete_lab():
    rs = advance(diagnostic_fixture(), "complete_bloodwork")
    next(r for r in rs if r["resourceType"] == "DiagnosticReport")["basedOn"] = [
        {"reference": "ServiceRequest/unrelated"}
    ]
    snapshot = project(rs)
    assert snapshot["current_status"] == "unavailable"
    assert (
        next(n for n in snapshot["nodes"] if n["key"] == "bloodwork")["status"]
        != "completed"
    )
