import type { Snapshot } from "./api";

// Presentation order only. The backend's FHIR-backed allowed_actions is authoritative.
// Preview fields describe the existing action, not a fabricated resource or receipt.
export type HospitalEvent = {
  action: string;
  node: string;
  title: string;
  note: string;
  resource: string;
  fields: Record<string, string>;
};
export const hospitalEvents: HospitalEvent[] = [
  {
    action: "complete_check_in",
    node: "check_in",
    title: "Check-in completed",
    note: "Record arrival and make triage ready.",
    resource: "Task",
    fields: { status: "completed", "Encounter.status": "arrived" },
  },
  {
    action: "complete_triage",
    node: "triage",
    title: "Triage completed",
    note: "Record the completed triage assessment and make clinician evaluation ready.",
    resource: "Task",
    fields: { status: "completed", "Encounter.status": "triaged" },
  },
  {
    action: "start_evaluation",
    node: "evaluation",
    title: "Clinician evaluation started",
    note: "Record that the clinician has begun the evaluation.",
    resource: "Task",
    fields: { status: "in-progress", "Encounter.status": "in-progress" },
  },
  {
    action: "complete_evaluation",
    node: "evaluation",
    title: "Clinician evaluation completed",
    note: "Record completion of the initial evaluation.",
    resource: "Task",
    fields: { status: "completed" },
  },
  {
    action: "order_bloodwork",
    node: "bloodwork",
    title: "Bloodwork ordered",
    note: "Create a clinician-authored order and a collection task.",
    resource: "ServiceRequest",
    fields: { status: "active", intent: "order", "Task.status": "requested" },
  },
  {
    action: "collect_sample",
    node: "bloodwork",
    title: "Blood sample collected",
    note: "Record sample collection against the existing bloodwork order.",
    resource: "Task",
    fields: { status: "in-progress", businessStatus: "sample-collected" },
  },
  {
    action: "start_processing",
    node: "bloodwork",
    title: "Laboratory processing started",
    note: "Record that the sample is being processed.",
    resource: "Task",
    fields: { status: "in-progress", businessStatus: "processing" },
  },
  {
    action: "complete_bloodwork",
    node: "bloodwork",
    title: "Bloodwork report finalized",
    note: "Record a final laboratory report and complete the ordered bloodwork.",
    resource: "DiagnosticReport",
    fields: {
      status: "final",
      "Task.status": "completed",
      "ServiceRequest.status": "completed",
    },
  },
  {
    action: "order_ct",
    node: "ct_scan",
    title: "CT imaging ordered",
    note: "Create the explicit CT order and acquisition task.",
    resource: "ServiceRequest",
    fields: { status: "active", intent: "order", "Task.status": "requested" },
  },
  // Clinician authorization precedes imaging availability and automatic ANS dispatch.
  {
    action: "authorize_consultation",
    node: "consultation",
    title: "Specialist consultation preauthorized",
    note: "Record the clinician’s consultation order. Dispatch remains blocked until the imaging report is available.",
    resource: "ServiceRequest",
    fields: {
      status: "active",
      intent: "order",
      "Task.status": "requested",
      prerequisite: "Final imaging report for the CT order",
    },
  },
  {
    action: "start_ct",
    node: "ct_scan",
    title: "CT acquisition started",
    note: "Record the start of the ordered scan.",
    resource: "Task",
    fields: { status: "in-progress" },
  },
  {
    action: "complete_ct",
    node: "ct_scan",
    title: "CT acquisition completed",
    note: "Record scan completion. This does not mean an imaging report is available.",
    resource: "Task",
    fields: { status: "completed" },
  },
  {
    action: "publish_imaging_report",
    node: "imaging_report",
    title: "Imaging report finalized",
    note: "Record the final imaging report. CarePath can then coordinate the preauthorized consultation.",
    resource: "DiagnosticReport",
    fields: { status: "final", "ServiceRequest.status": "completed" },
  },
  {
    action: "begin_follow_up",
    node: "clinician_follow_up",
    title: "Clinician follow-up started",
    note: "Record the clinician’s follow-up after the required reports and specialist input.",
    resource: "Task",
    fields: { status: "in-progress" },
  },
  {
    action: "complete_follow_up",
    node: "clinician_follow_up",
    title: "Clinician follow-up completed",
    note: "Record the completed follow-up.",
    resource: "Task",
    fields: { status: "completed" },
  },
  {
    action: "begin_discharge",
    node: "discharge_preparation",
    title: "Discharge preparation started",
    note: "Record preparation of the patient’s discharge instructions.",
    resource: "Task",
    fields: { status: "in-progress" },
  },
  {
    action: "complete_discharge",
    node: "discharged",
    title: "Discharge completed",
    note: "Record instructions and close the encounter.",
    resource: "Encounter",
    fields: {
      status: "finished",
      "Task.status": "completed",
      "Communication.status": "completed",
    },
  },
];
export function nextHospitalEvent(
  allowed: string[],
  nodes: { key: string; status: string; unknown: boolean }[],
) {
  // Some source actions retain a business phase after completion. Never replay
  // a completed milestone just because that action remains in allowed_actions.
  // Both constraints come from the server; this creates no independent state.
  return hospitalEvents.find((event) => {
    const node = nodes.find((node) => node.key === event.node);
    return (
      allowed.includes(event.action) &&
      !!node &&
      !node.unknown &&
      node.status !== "completed" &&
      node.status !== "cancelled"
    );
  });
}

// Scenario membership alone is not recorded activity. A recorded order can
// precede a Task, so retain ordered nodes even while their status is not_started.
export function recordedActivity(
  snapshot: Pick<Snapshot, "nodes" | "journey_context">,
) {
  return snapshot.nodes.filter(
    (node) =>
      [
        "ready",
        "pending",
        "in_progress",
        "completed",
        "cancelled",
        "blocked",
      ].includes(node.status) ||
      snapshot.journey_context?.nodes?.some(
        (recorded) =>
          recorded.key === node.key && recorded.order_recorded === true,
      ),
  );
}
