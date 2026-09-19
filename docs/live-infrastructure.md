# Live infrastructure verification — September 19, 2026

## Verified live

- OAuth client credentials and authenticated project match.
- Synthetic Maya Patient, Practitioner, Encounter and Tasks created/read in Hosted Medplum.
- Complete Triage committed to Hosted Medplum; Encounter became triaged and evaluation ready.
- Real PostgreSQL 16.2: Alembic upgrade/downgrade/upgrade and 20 backend tests passed, including concurrent webhook insertion during a projection lock. Two subsequently added ANS preflight tests passed in the ordinary test suite (21 passed, PostgreSQL-only test skipped there).
- Authenticated Medplum subscriptions deliver through a temporary public HTTPS Cloudflare tunnel into the live backend. Inbox events are stored in PostgreSQL.
- A staff browser clicked Complete Triage. Two separate patient browser contexts received revision 2 via SSE and showed Clinician evaluation. Neither browser refreshed or navigated after the action.
- The durable trace links the staff command tag, received FHIR resource/version, webhook event, published revision and browser observations.
- Initial two-browser action-to-visible measurement: 3.616 seconds. After parallelizing independent FHIR reads: 3.081 seconds. The under-three-second target remains unmet; these are individual local-browser measurements, not production latency statistics.
- Live bloodwork order/collection/processing/completion, explicit CT order/start/completion, and final imaging report all projected from webhooks. Bloodwork did not invent a CT order; completed CT did not imply a report; available report did not create consultation authorization.

## Fixes exposed by live testing

New FHIR resources use transaction POST entries and temporary fullUrl references; server-assigned IDs are resolved into encounter mappings and command references. Existing resources retain version-checked PUT writes. Unexpected non-transaction responses are rejected.

PostgreSQL encounter processing now uses FOR NO KEY UPDATE, preserving serialization while permitting incoming foreign-key event inserts. Timezone-aware timestamps are converted to UTC rather than relabeled, avoiding continuous premature reconciliation. The fixture transport was updated for server-assigned IDs too.

## Running validation environment

- Frontend: http://127.0.0.1:3200/staff
- API: http://127.0.0.1:8200
- PostgreSQL: loopback only, port 55432, password protected.
- Public webhook URL is saved in root `.env.local`; it uses a temporary `trycloudflare.com` hostname forwarding to port 8200.
- `WEBHOOK_SECRET`, `SESSION_SECRET`, `STAFF_TOKEN`, and the database connection are privately saved in `.env.local`; file permissions are 0600. Medplum credentials were preserved.
- Patient SSE travels directly from the local browser to the local API. The public tunnel carries Medplum notifications. This is real hosted integration validation, not a completed public production deployment.
- ANS remains disabled. No live ANS registration, discovery, certificate verification or specialist communication is claimed.

Keep the backend, frontend, database and tunnel running for this environment to remain usable. The tunnel hostname is ephemeral and has no uptime guarantee. If it changes, update PUBLIC_WEBHOOK_URL and rerun subscription setup. Do not use the earlier fixture frontend on port 3100 for this live validation; use port 3200.

## Reproduce

From the CarePath repository root:

```sh
.venv/bin/python scripts/validate_medplum.py
.venv/bin/python scripts/configure_medplum.py
.venv/bin/python scripts/prepare_live_browser.py
node scripts/verify_live_browser.cjs
.venv/bin/python scripts/validate_live_diagnostics.py
```

The browser validator expects installed Google Chrome and Playwright under `work/browser/node_modules`. Preparation creates a fresh visit and archives prior application runs. Private browser input is stored under work/ with mode 0600; do not publish it. The resource-only validator independently creates synthetic resources and does not count as webhook acceptance.

Disposable PostgreSQL validation (requires shared-memory access outside the restricted sandbox):

```sh
.venv/bin/python scripts/validate_postgres.py
```

Durable operational evidence is in PostgreSQL. Sanitized test reports are in `work/live-correlation-result.json` and `work/live-diagnostics-result.json`; raw resource records and credentials are excluded.

## Next external requirements

A permanent backend/frontend hosting destination and DNS access are still needed for `api.trycarepath.us` and `app.trycarepath.us`. No DNS records were changed. Configure stable HTTPS ingress with SSE streaming, credentialed CORS for the frontend origin, and buffering disabled for the live route. The current loopback-only database must remain colocated with this local backend or be replaced by a deployment-accessible PostgreSQL service.

The user confirmed ANS credentials, registrations and certificates are not yet available. Keep the planned identities `advocate.trycarepath.us` and `specialist.trycarepath.us`. Run `scripts/validate_ans.py` to report missing variable names. After registration and credentials exist, `scripts/validate_ans.py --connect` performs discovery and verification only; it never submits a consultation. A live specialist request still requires explicit clinician authorization and an available imaging report.
