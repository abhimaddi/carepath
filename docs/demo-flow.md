# Demo and verification

1. Start the API/worker, configured FHIR integration and frontend.
2. Staff signs in and creates a triage-ready visit. Open the private patient URL in two tabs.
3. Click Complete Triage. Both views must update to clinician evaluation without navigation or refresh.
4. Start and complete evaluation. Order bloodwork, then order CT and authorize consultation in advance.
5. Collect sample, start processing, complete bloodwork. Patient now waits for CT because CT was explicitly ordered.
6. Start CT, complete CT. Patient waits for the imaging report, not specialist input yet.
7. Publish imaging report. The preauthorized consultation becomes eligible for dispatch.
8. Open Network view. Only recorded discovery/verification/submission appears. Fixture mode is visibly simulated.
9. Open `/hcp`, acknowledge, then submit synthetic input. Patient progress updates through FHIR/webhook/SSE.
10. Begin/complete follow-up, begin discharge, complete discharge.

## Live acceptance still required

- Hosted Medplum successfully executes the FHIR transaction and authenticated resource webhook.
- Event trace reports `webhook`, not `reconciliation`, as the triage update source.
- Both patient browser views update without refresh; measure latency under healthy network conditions.
- PostgreSQL migrations and worker restart recovery pass in the chosen deployment.
- ANS registration is active for advocate.trycarepath.us and specialist.trycarepath.us.
- Live discovery finds the capability; SDK verification succeeds against the actual endpoint/certificate; request and human response are recorded.
- Repeat reset three times; prior-run events must not affect the active encounter.

A localhost fixture demonstration does not check these live integration boxes.
