"""Trusted, versioned workflow configuration. No patient facts live here."""

from dataclasses import dataclass

CODE_SYSTEM = "https://trycarepath.us/fhir/CodeSystem/workflow"


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    dependencies: tuple[str, ...] = ()
    task_code: str | None = None
    order_code: str | None = None
    report_code: str | None = None
    report_order_code: str | None = None
    pending_after_task: str | None = None
    encounter_complete_status: str | None = None
    patient_instruction: str | None = None
    action_statuses: tuple[str, ...] = ()
    visible_after: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    owner_role: str | None = None
    phases: tuple[str, ...] = ()
    description: str = ""


@dataclass(frozen=True)
class Scenario:
    version: str
    steps: tuple[Step, ...]
    safe_instruction: str | None = None

    def ordered(self):
        """Stable topological order; reject ambiguous or cyclic configuration."""
        by_key = {s.key: s for s in self.steps}
        if len(by_key) != len(self.steps):
            raise ValueError("Duplicate scenario node key")
        for s in self.steps:
            if any(d not in by_key for d in s.dependencies + s.visible_after):
                raise ValueError("Unknown scenario prerequisite")
            if s.action_statuses and not s.patient_instruction:
                raise ValueError("Patient actions require approved instructions")
        result = []
        remaining = list(self.steps)
        while remaining:
            available = next(
                (
                    s
                    for s in remaining
                    if all(d in {n.key for n in result} for d in s.dependencies)
                ),
                None,
            )
            if available is None:
                raise ValueError("Cyclic scenario graph")
            result.append(available)
            remaining.remove(available)
        return result


MAYA = Scenario(
    "maya-v1",
    (
        Step(
            "check_in",
            "Check-in",
            task_code="check_in",
            description="Check-in records your arrival and starts your visit.",
        ),
        Step(
            "triage",
            "Triage",
            ("check_in",),
            task_code="triage",
            description="Triage is an initial assessment by the care team to understand your needs and help organize care.",
        ),
        Step(
            "evaluation",
            "Clinician evaluation",
            ("triage",),
            task_code="evaluation",
            description="A clinician meets with you to assess your concerns and discuss the plan.",
            aliases=("doctor", "clinician"),
        ),
        Step(
            "bloodwork",
            "Bloodwork",
            ("evaluation",),
            task_code="bloodwork",
            description="This step tracks a blood sample from collection through processing to a recorded laboratory report. It does not explain the medical meaning of the results.",
            order_code="bloodwork",
            report_code="bloodwork",
            report_order_code="bloodwork",
            aliases=("blood", "lab"),
            phases=("sample-collected", "processing"),
        ),
        Step(
            "ct_scan",
            "CT scan",
            ("bloodwork",),
            task_code="ct_scan",
            description="This step tracks taking CT images. Finishing the scan is separate from having an imaging report available.",
            order_code="ct_scan",
            aliases=("scan", "ct"),
        ),
        Step(
            "imaging_report",
            "Imaging report",
            ("ct_scan",),
            report_code="imaging_report",
            description="An imaging report is the written assessment of the images by a qualified clinician. It follows image acquisition; scan completion alone does not mean a report is available or reviewed with you.",
            report_order_code="ct_scan",
            pending_after_task="ct_scan",
            aliases=("ct results", "scan results", "imaging", "report"),
        ),
        Step(
            "consultation",
            "Specialist input",
            ("imaging_report",),
            task_code="consultation",
            description="This step tracks clinician-authorized specialist input. The workflow alone does not explain the medical reason for requesting it.",
            order_code="consultation",
            aliases=("specialist",),
            owner_role="Specialist",
            phases=("request-sent", "acknowledged", "specialist-input-received"),
        ),
        Step(
            "clinician_follow_up",
            "Care team follow-up",
            ("bloodwork", "imaging_report", "consultation"),
            task_code="clinician_follow_up",
            description="This step tracks a follow-up discussion with your care team after the configured prerequisites are complete.",
            aliases=("doctor again", "follow-up", "follow up"),
        ),
        Step(
            "discharge_preparation",
            "Discharge preparation",
            ("clinician_follow_up",),
            task_code="discharge_preparation",
            description="This step tracks preparation of instructions by your care team.",
            visible_after=("clinician_follow_up",),
        ),
        Step(
            "discharged",
            "Discharged",
            ("discharge_preparation",),
            encounter_complete_status="finished",
            description="This step records that the visit has ended and care-team discharge instructions apply.",
            patient_instruction="Follow the discharge instructions provided by your care team.",
            action_statuses=("completed",),
            visible_after=("clinician_follow_up",),
        ),
    ),
    safe_instruction="Remain available and follow instructions from your care team.",
)

SCENARIOS = {MAYA.version: MAYA}


def get_scenario(version: str) -> Scenario:
    # Never silently substitute Maya for an unknown scenario.
    return SCENARIOS[version]


# Compatibility for Maya's staff simulator; the evaluator does not use these.
KEYS = [s.key for s in MAYA.ordered()]
LABELS = {s.key: s.label for s in MAYA.steps}
DEPS = {s.key: list(s.dependencies) for s in MAYA.steps}
