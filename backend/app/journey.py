"""Pure workflow projection. No network, database, or model calls."""

from .scenarios import CODE_SYSTEM, MAYA, Scenario


def code(r):
    return next(
        (
            c["code"]
            for c in r.get("code", {}).get("coding", [])
            if c.get("system") == CODE_SYSTEM
        ),
        "",
    )


def project(resources, scenario: Scenario = MAYA):
    steps = scenario.ordered()
    tasks = {code(r): r for r in resources if r["resourceType"] == "Task"}
    orders = {code(r): r for r in resources if r["resourceType"] == "ServiceRequest"}
    reports = {code(r): r for r in resources if r["resourceType"] == "DiagnosticReport"}
    encounter = next(r for r in resources if r["resourceType"] == "Encounter")
    nodes = []
    status_map = {
        "ready": "ready",
        "requested": "pending",
        "received": "pending",
        "accepted": "pending",
        "in-progress": "in_progress",
        "completed": "completed",
        "cancelled": "cancelled",
    }
    for definition in steps:
        key = definition.key
        t = tasks.get(definition.task_code)
        evidence = [t] if t else []
        status = status_map.get(t.get("status"), "blocked") if t else "not_started"
        business_phase = (t or {}).get("businessStatus", {}).get("text")
        phase = business_phase or (t or {}).get("status")
        unknown = bool(t and t.get("status") not in status_map)
        if business_phase and business_phase not in definition.phases:
            # Free-text FHIR business status is not approved patient instruction/content.
            phase, unknown = None, True
        if definition.order_code:
            order = orders.get(definition.order_code)
            if order:
                evidence.append(order)
            if t and not order:
                status, unknown = "blocked", True
            elif order and order.get("status") in ("revoked", "entered-in-error"):
                status = "cancelled"
            elif order and order.get("status") not in ("active", "completed"):
                status, unknown = "blocked", True
        if definition.report_code:
            report = reports.get(definition.report_code)
            if report:
                evidence.append(report)
            source_order = orders.get(definition.report_order_code)
            report_matches = bool(
                source_order
                and {"reference": "ServiceRequest/" + source_order["id"]}
                in (report or {}).get("basedOn", [])
            )
            if report and not report_matches:
                status, unknown = "blocked", True
            elif (
                report
                and report.get("status") in ("final", "amended", "corrected")
                and status != "cancelled"
            ):
                status = "completed"
            elif status == "completed":
                status, phase = "pending", "awaiting-report"
            elif (
                definition.pending_after_task
                and tasks.get(definition.pending_after_task, {}).get("status")
                == "completed"
            ):
                status, phase = "pending", "awaiting-report"
        if (
            definition.encounter_complete_status
            and encounter.get("status") == definition.encounter_complete_status
        ):
            status = "completed"
            evidence.append(encounter)
        blockers = [
            d
            for d in definition.dependencies
            if next(n for n in nodes if n["key"] == d)["status"] != "completed"
        ]
        if status in ("ready", "pending") and blockers:
            status = "blocked"
        if status in ("in_progress", "completed") and blockers:
            # Preserve an observed fact, but flag inconsistent sequencing.
            unknown = True
        period = (t or {}).get("executionPeriod", {})
        nodes.append(
            dict(
                key=key,
                label=definition.label,
                description=definition.description,
                order_recorded=bool(
                    definition.order_code
                    and orders.get(definition.order_code, {}).get("intent") == "order"
                    and orders.get(definition.order_code, {}).get("status")
                    in ("active", "completed")
                ),
                dependencies=list(definition.dependencies),
                aliases=list(definition.aliases),
                patient_action_required=bool(
                    definition.patient_instruction
                    and status in definition.action_statuses
                    and not unknown
                ),
                patient_instruction=definition.patient_instruction
                if status in definition.action_statuses and not unknown
                else None,
                visible=True,
                status=status,
                phase=phase,
                blocker_keys=blockers if status == "blocked" else [],
                started_at=period.get("start"),
                completed_at=period.get("end")
                or (
                    reports.get(definition.report_code, {}).get("issued")
                    if status == "completed"
                    else None
                ),
                unknown=unknown,
                sources=[
                    {
                        "reference": f"{r['resourceType']}/{r['id']}",
                        "version": r.get("meta", {}).get("versionId", ""),
                    }
                    for r in evidence
                ],
            )
        )
    by_key = {n["key"]: n for n in nodes}
    for definition in steps:
        by_key[definition.key]["visible"] = all(
            by_key[d]["status"] == "completed" for d in definition.visible_after
        )
    active = next(
        (n for n in nodes if n["status"] in ("ready", "pending", "in_progress")), None
    )
    if not active:
        active = next((n for n in nodes if n["status"] == "blocked"), None)
    if active and active["blocker_keys"]:
        blocker = active["blocker_keys"][0]
        active = next(n for n in nodes if n["key"] == blocker)
    done = encounter.get("status") == "finished"
    current = active["key"] if active else None
    unknown = any(n["unknown"] for n in nodes)
    patient = next((r for r in resources if r["resourceType"] == "Patient"), {})
    name = patient.get("name", [{}])[0]
    display = (
        name.get("text")
        or " ".join(name.get("given", []) + [name.get("family", "")]).strip()
        or "Your visit"
    )
    snapshot = dict(
        scenario_version=scenario.version,
        patient_display_name=display,
        encounter_status=encounter["status"],
        current_step=current,
        current_status="unavailable"
        if unknown
        else (
            "completed" if done else active["status"] if active else "awaiting_update"
        ),
        current_blocker=current,
        next_step=None,
        blockers=[
            n["key"] for n in nodes if n["status"] in ("pending", "blocked", "ready")
        ],
        patient_action_required=None
        if unknown
        else any(n["patient_action_required"] for n in nodes),
        patient_instruction=None
        if unknown
        else (
            next(
                (
                    n["patient_instruction"]
                    for n in nodes
                    if n["patient_action_required"]
                ),
                scenario.safe_instruction,
            )
        ),
        nodes=nodes,
        team=[
            {
                "name": p["individual"].get("display", "Treating clinician"),
                "role": "Care team",
                "status": "visit complete" if done else "active",
            }
            for p in encounter.get("participant", [])
            if p.get("individual")
        ]
        + [
            {
                "name": t["owner"].get("display", "Specialist service"),
                "role": next(
                    d.owner_role
                    for d in steps
                    if d.task_code == code(t) and d.owner_role
                ),
                "status": t["status"],
            }
            for t in tasks.values()
            if any(d.task_code == code(t) and d.owner_role for d in steps)
            and t.get("owner")
        ],
    )

    from .journey_queries import journey_context

    context = journey_context(snapshot)
    snapshot["journey_context"] = context
    snapshot["current_blocker"] = (
        context["current_wait"]["key"] if context["current_wait"] else None
    )
    snapshot["blockers"] = list(
        dict.fromkeys(
            p["key"]
            for reason in context["wait_reason"]
            for p in reason["prerequisites"]
        )
    )
    snapshot["next_step"] = (
        context["next_steps"][0]["key"] if context["next_steps"] else None
    )
    return snapshot


def explain(snapshot, question):
    # Backward-compatible deterministic entry point; no provider calls here.
    from .advocate import deterministic_answer

    return deterministic_answer(snapshot, question)


def consultation_authorized(resources):
    orders = {code(r): r for r in resources if r["resourceType"] == "ServiceRequest"}
    consult = orders.get("consultation", {})
    ct = orders.get("ct_scan", {})
    encounter = next((r for r in resources if r["resourceType"] == "Encounter"), {})
    clinicians = {
        p.get("individual", {}).get("reference")
        for p in encounter.get("participant", [])
        if p.get("individual", {})
        .get("reference", "")
        .startswith(("Practitioner/", "PractitionerRole/"))
    }
    task = next(
        (
            r
            for r in resources
            if r["resourceType"] == "Task" and code(r) == "consultation"
        ),
        {},
    )
    ct_ref = "ServiceRequest/" + ct.get("id", "")
    dependency = any(
        any(
            c.get("system") == CODE_SYSTEM
            and c.get("code") == "requires-imaging-report"
            for c in i.get("type", {}).get("coding", [])
        )
        and i.get("valueReference", {}).get("reference") == ct_ref
        for i in task.get("input", [])
    )
    report_ready = any(
        r["resourceType"] == "DiagnosticReport"
        and code(r) == "imaging_report"
        and r.get("status") in ("final", "amended", "corrected")
        and {"reference": ct_ref} in r.get("basedOn", [])
        for r in resources
    )
    return bool(
        consult.get("status") == "active"
        and consult.get("intent") == "order"
        and consult.get("requester", {}).get("reference") in clinicians
        and ct
        and dependency
        and report_ready
        and task.get("status") in ("requested", "accepted", "received")
    )
