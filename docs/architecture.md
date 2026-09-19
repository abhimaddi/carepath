# Architecture and implementation boundaries

Staff UI → authenticated command → FHIR transaction → resource subscription → authenticated webhook → durable event → current-resource reread → deterministic graph → committed revision → SSE → patient.

The command route never updates a patient snapshot. Specialist responses also write FHIR first. The inbox persists before returning success. Resource type/ID/version deduplicates delivery; versions are opaque. Corrections reproject current resources. The worker prioritizes webhooks, retries failures with bounded exponential backoff, and reconciles active encounters every 30 seconds.

## Persistence

- `encounters`: run/clinical identifiers, scenario version, active flag, revision, snapshot, last reconciliation.
- `journey_nodes`: unique encounter/key, typed JSON projection with status/phase/timestamps/owner/instructions.
- `journey_edges`: unique encounter/source/target `required_before` relationships.
- `journey_node_sources`: source resource reference and opaque version per node.
- `journey_events`: unique source version, transport kind, payload, attempts, error, retry time.
- `journey_updates`: unique encounter/revision snapshot and event correlation.
- `staff_commands`: unique encounter/idempotency key, action, FHIR references, state/error.
- `integration_jobs`: unique run consultation request, durable receipt and retry state.
- `agent_interactions`: stage, evidence, integration mode, timestamp.
- `specialist_consultations`: idempotent external request and human response.

Migrations 001/002/003 introduce those stages separately. JSON node data is deliberate MVP storage, not a graph database. The complete projection can be rebuilt from FHIR plus versioned scenario rules. Never edit generated patient snapshots as a workflow shortcut.

## State rules

The Maya graph covers check-in, triage, evaluation, bloodwork, CT acquisition, imaging report, consultation, clinician follow-up, discharge preparation and discharged. Orders may precede availability of prerequisites. Unordered future steps remain not started. Cancelled prerequisites never satisfy dependencies; unknown statuses prevent reassuring action claims.

The lab completion source is its final DiagnosticReport. CT acquisition completion is a Task. Imaging availability is a separate final DiagnosticReport. Consultation requires an active order by an Encounter practitioner, an explicit input referencing the CT order, and a matching final imaging report. No lab values or imaging findings are interpreted.

## Authentication and deployment

Patient links contain an expiring, encounter-scoped bootstrap token in the URL fragment. The browser exchanges it for an HttpOnly cookie and removes the fragment. Staff access uses a separate HttpOnly session. HTTPS deployments use Secure cookies. Cross-origin requests must match the configured application origin. Resource IDs alone grant no access.

Deployment uses the configured trycarepath.us hostnames. One backend process runs the durable worker. The first milestone's verification gate remains a hosted Medplum webhook reaching two patient browsers through SSE. SQLite and HTTP fixtures verify application logic only; PostgreSQL deployment must be exercised with actual infrastructure.

## Known scope limits

No autonomous diagnosis, real patient data, general medical chatbot, LLM generation, deployment automation, multilingual speech, or stall escalation. These are not required for the implemented deterministic MVP. ANS domain ownership, certificates, credentials and live registry behavior remain external configuration. Production identity management and comprehensive clinical interoperability profiles are beyond the synthetic hackathon scope.
