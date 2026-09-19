"""Pure workflow projection. No network, database, or model calls."""

KEYS = [
    "check_in",
    "triage",
    "evaluation",
    "bloodwork",
    "ct_scan",
    "imaging_report",
    "consultation",
    "clinician_follow_up",
    "discharge_preparation",
    "discharged",
]
LABELS = dict(
    zip(
        KEYS,
        [
            "Check-in",
            "Triage",
            "Clinician evaluation",
            "Bloodwork",
            "CT scan",
            "Imaging report",
            "Specialist input",
            "Care team follow-up",
            "Discharge preparation",
            "Discharged",
        ],
    )
)
DEPS = {k: [KEYS[i - 1]] if i else [] for i, k in enumerate(KEYS)}
DEPS["clinician_follow_up"] = ["bloodwork", "imaging_report", "consultation"]
CODE_SYSTEM = "https://trycarepath.us/fhir/CodeSystem/workflow"


def code(r):
    return next(
        (
            c["code"]
            for c in r.get("code", {}).get("coding", [])
            if c.get("system") == CODE_SYSTEM
        ),
        "",
    )


def project(resources):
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
    for key in KEYS:
        t = tasks.get(key)
        evidence = [t] if t else []
        status = status_map.get(t.get("status"), "blocked") if t else "not_started"
        phase = (
            t.get("businessStatus", {}).get("text") or t.get("status") if t else None
        )
        unknown = bool(t and t.get("status") not in status_map)
        if key in ("bloodwork", "ct_scan", "consultation"):
            order = orders.get(key)
            if order:
                evidence.append(order)
            if t and not order:
                status, unknown = "blocked", True
            elif order and order.get("status") in ("revoked", "entered-in-error"):
                status = "cancelled"
            elif order and order.get("status") not in ("active", "completed"):
                status, unknown = "blocked", True
        if key in ("bloodwork", "imaging_report"):
            report = reports.get(key)
            if report:
                evidence.append(report)
            source_order = orders.get("bloodwork" if key == "bloodwork" else "ct_scan")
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
            elif key == "bloodwork" and status == "completed":
                status, phase = "pending", "awaiting-report"
            elif (
                key == "imaging_report"
                and tasks.get("ct_scan", {}).get("status") == "completed"
            ):
                status, phase = "pending", "awaiting-report"
        if key == "discharged" and encounter.get("status") == "finished":
            status = "completed"
            evidence.append(encounter)
        blockers = [
            d
            for d in DEPS[key]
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
                label=LABELS[key],
                status=status,
                phase=phase,
                blocker_keys=blockers if status == "blocked" else [],
                started_at=period.get("start"),
                completed_at=period.get("end"),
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
    next_step = (
        next(
            (
                n["key"]
                for n in nodes[KEYS.index(current) + 1 :]
                if n["status"] not in ("completed", "cancelled", "not_started")
            ),
            None,
        )
        if current
        else None
    )
    patient = next((r for r in resources if r["resourceType"] == "Patient"), {})
    name = patient.get("name", [{}])[0]
    display = (
        name.get("text")
        or " ".join(name.get("given", []) + [name.get("family", "")]).strip()
        or "Your visit"
    )
    return dict(
        patient_display_name=display,
        encounter_status=encounter["status"],
        current_step=current,
        current_status="unavailable"
        if unknown
        else (
            "completed" if done else active["status"] if active else "awaiting_update"
        ),
        current_blocker=current,
        next_step=next_step,
        blockers=[
            n["key"] for n in nodes if n["status"] in ("pending", "blocked", "ready")
        ],
        patient_action_required=None if unknown else (True if done else False),
        patient_instruction=None
        if unknown
        else (
            "Follow the discharge instructions provided by your care team."
            if done
            else "Remain available and follow instructions from your care team."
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
                "role": "Specialist",
                "status": t["status"],
            }
            for t in tasks.values()
            if code(t) == "consultation" and t.get("owner")
        ],
    )


def explain(snapshot, question):
    key = snapshot["current_step"]
    if snapshot["current_status"] == "unavailable":
        text = "Your current status is unavailable. Ask your care team for an update."
    elif snapshot["encounter_status"] == "finished":
        text = "Your visit is complete. Follow the instructions provided by your care team."
    elif key:
        text = f"You're currently {'receiving' if snapshot['current_status'] == 'in_progress' else 'waiting for'} {LABELS[key].lower()}."
    else:
        text = "Your recorded steps are complete. We are waiting for your care team’s next update."
    upcoming = snapshot.get("next_step")
    return {
        "question_id": question,
        "revision": snapshot["revision"],
        "answer": text,
        "what_next": f"The next recorded step is {LABELS[upcoming].lower()}."
        if upcoming
        else "Your care team will determine the next step.",
        "patient_instruction": snapshot["patient_instruction"],
        "supporting_node_ids": [key] if key else [],
    }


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
