from copy import deepcopy
from datetime import datetime, timezone
from .journey import CODE_SYSTEM, code, project
from .db import uid


def coding(key):
    return {"coding": [{"system": CODE_SYSTEM, "code": key}]}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def resource(kind, key, encounter, patient, **fields):
    return {
        "resourceType": kind,
        "id": uid(),
        "code": coding(key),
        "subject": {"reference": f"Patient/{patient}"},
        "encounter": {"reference": f"Encounter/{encounter}"},
        **fields,
    }


def task(key, e, p, status="requested", order=None):
    r = resource("Task", key, e, p, status=status, intent="order")
    r["for"] = r.pop("subject")
    if order:
        r.update(
            focus={"reference": f"ServiceRequest/{order['id']}"},
            basedOn=[{"reference": f"ServiceRequest/{order['id']}"}],
        )
    return r


ACTIONS = [
    "complete_check_in",
    "complete_triage",
    "start_evaluation",
    "complete_evaluation",
    "order_bloodwork",
    "collect_sample",
    "start_processing",
    "complete_bloodwork",
    "order_ct",
    "start_ct",
    "complete_ct",
    "publish_imaging_report",
    "authorize_consultation",
    "begin_follow_up",
    "complete_follow_up",
    "begin_discharge",
    "complete_discharge",
]


def allowed(resources):
    snap = project(resources)
    nodes = {n["key"]: n for n in snap["nodes"]}
    tasks = {code(r): r for r in resources if r["resourceType"] == "Task"}
    orders = {code(r): r for r in resources if r["resourceType"] == "ServiceRequest"}
    status = lambda k: tasks.get(k, {}).get("status")
    complete = lambda k: nodes[k]["status"] == "completed"
    if snap["encounter_status"] == "finished":
        return []
    flags = {
        "complete_check_in": status("check_in") == "ready",
        "complete_triage": complete("check_in") and status("triage") == "ready",
        "start_evaluation": complete("triage") and status("evaluation") == "ready",
        "complete_evaluation": status("evaluation") == "in-progress",
        "order_bloodwork": complete("evaluation") and "bloodwork" not in orders,
        "collect_sample": status("bloodwork") == "requested",
        "start_processing": tasks.get("bloodwork", {})
        .get("businessStatus", {})
        .get("text")
        == "sample-collected",
        "complete_bloodwork": tasks.get("bloodwork", {})
        .get("businessStatus", {})
        .get("text")
        == "processing",
        "order_ct": complete("evaluation") and "ct_scan" not in orders,
        "start_ct": complete("bloodwork") and status("ct_scan") == "requested",
        "complete_ct": status("ct_scan") == "in-progress",
        "publish_imaging_report": complete("ct_scan")
        and not complete("imaging_report"),
        "authorize_consultation": "ct_scan" in orders and "consultation" not in orders,
        "begin_follow_up": complete("bloodwork")
        and complete("imaging_report")
        and complete("consultation")
        and status("clinician_follow_up") in (None, "ready"),
        "complete_follow_up": status("clinician_follow_up") == "in-progress",
        "begin_discharge": complete("clinician_follow_up")
        and status("discharge_preparation") in (None, "ready"),
        "complete_discharge": status("discharge_preparation") == "in-progress",
    }
    return [a for a in ACTIONS if flags[a]]


def apply_action(resources, action, command_id):
    if action not in allowed(resources):
        raise ValueError("Action is not available for the current FHIR state")
    rs = deepcopy(resources)
    enc = next(r for r in rs if r["resourceType"] == "Encounter")
    e = enc["id"]
    p = enc["subject"]["reference"].split("/")[-1]
    tasks = {code(r): r for r in rs if r["resourceType"] == "Task"}
    orders = {code(r): r for r in rs if r["resourceType"] == "ServiceRequest"}
    changed = []

    def change_task(k, status):
        t = tasks.get(k) or task(k, e, p)
        t["status"] = status
        if status in ("in-progress", "completed"):
            t.setdefault("executionPeriod", {})[
                "start" if status == "in-progress" else "end"
            ] = timestamp()
        changed.append(t)
        return t

    def order(k):
        o = resource(
            "ServiceRequest",
            k,
            e,
            p,
            status="active",
            intent="order",
            requester={"reference": enc["participant"][0]["individual"]["reference"]},
            authoredOn=timestamp(),
        )
        changed.extend([o, task(k, e, p, order=o)])
        return changed[-1]

    if action == "complete_check_in":
        change_task("check_in", "completed")
        change_task("triage", "ready")
        enc["status"] = "arrived"
        changed.append(enc)
    elif action == "complete_triage":
        change_task("triage", "completed")
        change_task("evaluation", "ready")
        enc["status"] = "triaged"
        changed.append(enc)
    elif action == "start_evaluation":
        change_task("evaluation", "in-progress")
        enc["status"] = "in-progress"
        changed.append(enc)
    elif action == "complete_evaluation":
        change_task("evaluation", "completed")
    elif action == "order_bloodwork":
        order("bloodwork")
    elif action in ("collect_sample", "start_processing"):
        change_task("bloodwork", "in-progress")["businessStatus"] = {
            "text": "sample-collected" if action == "collect_sample" else "processing"
        }
    elif action == "complete_bloodwork":
        change_task("bloodwork", "completed")
        o = orders["bloodwork"]
        o["status"] = "completed"
        changed.extend(
            [
                o,
                resource(
                    "DiagnosticReport",
                    "bloodwork",
                    e,
                    p,
                    status="final",
                    basedOn=[{"reference": f"ServiceRequest/{o['id']}"}],
                    issued=timestamp(),
                ),
            ]
        )
    elif action == "order_ct":
        order("ct_scan")
    elif action == "start_ct":
        change_task("ct_scan", "in-progress")
    elif action == "complete_ct":
        change_task("ct_scan", "completed")
    elif action == "publish_imaging_report":
        o = orders["ct_scan"]
        o["status"] = "completed"
        changed.extend(
            [
                o,
                resource(
                    "DiagnosticReport",
                    "imaging_report",
                    e,
                    p,
                    status="final",
                    basedOn=[{"reference": f"ServiceRequest/{o['id']}"}],
                    issued=timestamp(),
                ),
            ]
        )
    elif action == "authorize_consultation":
        t = order("consultation")
        t["input"] = [
            {
                "type": coding("requires-imaging-report"),
                "valueReference": {
                    "reference": f"ServiceRequest/{orders['ct_scan']['id']}"
                },
            }
        ]
    elif action == "begin_follow_up":
        change_task("clinician_follow_up", "in-progress")
    elif action == "complete_follow_up":
        change_task("clinician_follow_up", "completed")
    elif action == "begin_discharge":
        change_task("discharge_preparation", "in-progress")
    elif action == "complete_discharge":
        change_task("discharge_preparation", "completed")
        enc["status"] = "finished"
        enc.setdefault("period", {})["end"] = timestamp()
        changed.append(enc)
        comm = resource(
            "Communication",
            "discharge-instructions",
            e,
            p,
            status="completed",
            topic=coding("discharge-instructions"),
            sent=timestamp(),
            recipient=[{"reference": f"Patient/{p}"}],
            payload=[
                {
                    "contentString": (
                        "SYNTHETIC DEMONSTRATION — not a real patient's discharge instructions.\n"
                        "Care team message: Your visit for abdominal discomfort is complete.\n"
                        "Body region: The abdomen is the area discussed in these instructions.\n"
                        "Home care: Rest at home today and follow the written instructions provided by your care team.\n"
                        "Follow-up: Contact your usual care team within two days to arrange follow-up.\n"
                        "Return precautions: Seek urgent medical care if your abdominal pain becomes severe or you cannot keep fluids down."
                    )
                }
            ],
        )
        comm.pop("code")
        changed.append(comm)
    if not any(r["resourceType"] == "Encounter" for r in changed):
        changed.append(enc)
    for r in changed:
        r.setdefault("meta", {}).setdefault("tag", []).append(
            {"system": "https://trycarepath.us/command", "code": command_id}
        )
    return changed


def seed(preset="check-in"):
    p, e, pr = uid(), uid(), uid()
    patient = {
        "resourceType": "Patient",
        "id": p,
        "name": [{"text": "Maya Patel", "given": ["Maya"], "family": "Patel"}],
    }
    practitioner = {
        "resourceType": "Practitioner",
        "id": pr,
        "name": [{"text": "Sarah Chen, MD"}],
    }
    encounter = {
        "resourceType": "Encounter",
        "id": e,
        "status": "arrived" if preset == "triage-ready" else "planned",
        "class": {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": "EMER",
        },
        "subject": {"reference": f"Patient/{p}"},
        "participant": [
            {
                "individual": {
                    "reference": f"Practitioner/{pr}",
                    "display": "Sarah Chen, MD",
                }
            }
        ],
    }
    resources = [
        patient,
        practitioner,
        encounter,
        task("check_in", e, p, "completed" if preset == "triage-ready" else "ready"),
    ]
    if preset == "triage-ready":
        resources.append(task("triage", e, p, "ready"))
    return resources, e, p
