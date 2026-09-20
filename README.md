# CarePath

**A live view of what happens next in your care.**

CarePath is a patient journey navigator built for VTHacks. It turns recorded hospital workflow events into a clear patient timeline: what is happening now, why a step is waiting, what comes next, and whether the patient needs to do anything.

The MVP follows a synthetic patient, Maya, through triage, clinician evaluation, bloodwork, CT imaging, specialist consultation, and discharge. Staff record actions in FHIR; the patient sees confirmed changes arrive automatically without refreshing the page.

Canonical domain: **trycarepath.us**. Public deployment and ANS registration are still in progress.

## What it does

- **Patient journey:** a live timeline with the current step, dependency-based waiting explanations, and patient instructions.
- **Staff simulator:** authorized actions such as Complete Triage, Collect Sample, and Publish Imaging Report write FHIR resources to Medplum.
- **Deterministic Journey Engine:** projects FHIR evidence into workflow state, preserving the difference between an order, work in progress, a completed scan, and an available report.
- **Live updates:** authenticated webhooks enter a durable PostgreSQL inbox; committed snapshots reach patient browsers through Server-Sent Events (SSE).
- **Specialist coordination:** a prepared ANS adapter discovers and verifies a specialist service. Human acknowledgement and response are separate milestones, recorded back into FHIR.
- **Operational trace:** command IDs, FHIR resource versions, received events, and published journey revisions can be correlated.

### Safety boundaries

**FHIR owns facts. The Journey Engine owns workflow. AI only explains.**

The current explanation layer uses deterministic templates and needs no LLM credential. Future generated explanations cannot write clinical facts or advance workflow. Specialist engagement requires an existing clinician-authorized order and its required imaging report. ANS identity verification is not proof of clinical qualification.

This repository uses synthetic demo patients and workflows. It is an MVP, not a validated clinical decision system.

## Verified implementation status

| Area | Status |
| --- | --- |
| Hosted Medplum OAuth and project validation | Verified live |
| Synthetic Maya FHIR creation and triage transaction | Verified live |
| PostgreSQL migrations and workflow regression tests | Verified on PostgreSQL 16.2 |
| Medplum → public webhook → Journey Engine → SSE → patient UI | Verified live in two independent browser sessions, without refresh |
| Bloodwork → explicit CT order/acquisition → final imaging report | Verified live through Medplum webhooks |
| ANS SDK adapter and specialist service | Implemented; live credentials, registrations, and certificates pending |
| Permanent `trycarepath.us` deployment | Pending; live testing used temporary HTTPS webhook ingress |

The latest measured triage action-to-update time across two local patient browsers was **3.08 seconds**. The target is under three seconds; that performance target remains open. Live testing used Hosted Medplum, a local PostgreSQL/backend runtime, and a public tunnel for webhook delivery. It does not imply the production domains are deployed.

See [live verification details](docs/live-infrastructure.md).

## How it works

```mermaid
sequenceDiagram
    participant Staff as Staff UI
    participant API as FastAPI
    participant FHIR as Hosted Medplum
    participant DB as PostgreSQL inbox
    participant Engine as Journey Engine
    participant Patient as Patient UI
    Staff->>API: Complete Triage + revision + idempotency key
    API->>FHIR: Version-checked FHIR transaction
    FHIR->>API: Authenticated resource webhook
    API->>DB: Persist and deduplicate event
    Engine->>DB: Consume pending event
    Engine->>FHIR: Read current authoritative resources
    Engine->>DB: Commit graph and revisioned snapshot
    API-->>Patient: SSE journey.updated
```

The patient UI never advances optimistically from a staff click. Delayed events cause a reread of current FHIR state, rather than restoring stale state. Reconciliation provides recovery, but is recorded separately from webhook delivery.

The journey is:

```text
Check-in → Triage → Evaluation → Bloodwork → CT scan → Imaging report
         → Authorized consultation → Clinician follow-up → Discharge
```

Collection, processing, and specialist acknowledgement are phases within these steps. Future unordered work stays unstarted. Cancellation does not satisfy a dependency, and scan completion does not imply report availability.

## Stack and repository

| Layer | Technology |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| API and worker | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Persistence | PostgreSQL; SQLite only for the lightweight fixture demo |
| Healthcare integration | Hosted Medplum, FHIR R4 transaction bundles and subscriptions |
| Live transport | SSE with revision cursors and reconnect support |
| Agent networking | Python adapter + Go ANS SDK bridge |

```text
backend/app/        API, FHIR gateway, Journey Engine, worker, specialist service
backend/migrations/ Versioned database schema
backend/tests/      Workflow, security, integration, and PostgreSQL regression tests
backend/fixtures/   Explicitly simulated FHIR transport
frontend/           Patient, staff, network, and HCP interfaces
scripts/            Setup, OpenAPI generation, demos, and live validation
tools/ansbridge/   ANS SDK discovery, verification, and verified communication
docs/              Architecture, contracts, demo flow, and verification notes
```

## Run the credential-free demo

Requires **Python 3.12+** and **Node.js 22+**.

```sh
git clone https://github.com/abhimaddi/carepath.git
cd carepath
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
npm ci --prefix frontend
.venv/bin/python scripts/run_fixture_demo.py --production
```

Open **http://127.0.0.1:3100/staff** and sign in with the non-secret fixture token `fixture-staff-only`.

1. Create a **triage-ready** visit.
2. Open its private patient link in another tab.
3. Click **complete triage** in the staff view.
4. Watch the patient timeline update automatically.

This demo uses an in-memory FHIR server, SQLite, and explicitly simulated ANS verification. It is labeled as a fixture and does not count as live integration acceptance. Stop with Ctrl+C. Create a new visit after restarting because fixture FHIR data is ephemeral.

While the demo is running, exercise the complete synthetic workflow:

```sh
.venv/bin/python scripts/smoke_fixture.py
```

The smoke test creates a new visit and archives earlier application runs, so run it separately from a manual demonstration.

## Connect Hosted Medplum and PostgreSQL

Copy `.env.example` to a private `.env.local` and populate it for your environment. The example contains variable names only; never commit real credentials.

| Configuration | Purpose |
| --- | --- |
| `MEDPLUM_BASE_URL`, `MEDPLUM_PROJECT_ID` | Hosted Medplum origin and expected project |
| `MEDPLUM_CLIENT_ID`, `MEDPLUM_CLIENT_SECRET` | Server-side client-credentials authentication |
| `DATABASE_URL` | PostgreSQL SQLAlchemy connection URL, using `postgresql+psycopg://...` |
| `PUBLIC_APP_ORIGIN`, `PUBLIC_API_ORIGIN` | Actual browser and API origins |
| `PUBLIC_WEBHOOK_URL` | Public HTTPS URL ending in `/api/v1/webhooks/fhir` |
| `WEBHOOK_SECRET` | Shared authentication secret configured on FHIR subscriptions |
| `STAFF_TOKEN`, `SESSION_SECRET` | Independent random staff/session secrets |
| `ANS_MODE` | Keep `disabled` until live ANS is configured |

The planned public origins are `https://app.trycarepath.us` and `https://api.trycarepath.us`. Local development origins are explicit environment overrides. Set `NEXT_PUBLIC_API_ORIGIN` in `frontend/.env.local` before building the frontend; this value is public and embedded at build time.

For a local PostgreSQL service, `docker compose up -d` starts the development database described in `compose.yaml`. Match `DATABASE_URL` to that configuration. Public deployments need their own private database connection and credentials.

```sh
.venv/bin/python scripts/validate_medplum.py
.venv/bin/alembic -c backend/alembic.ini upgrade head
.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --workers 1
```

In another terminal, after HTTPS ingress reaches that backend:

```sh
.venv/bin/python scripts/configure_medplum.py
.venv/bin/python scripts/reset_demo.py --preset triage-ready
```

Run the frontend with `npm run dev --prefix frontend`, or build and start it for a production-mode local test. Ensure its configured origin matches `PUBLIC_APP_ORIGIN`.

Medplum access must allow the required FHIR resources, including Patient, Practitioner, Encounter, Task, ServiceRequest, DiagnosticReport, Communication, and Subscription; specialist response handling also uses Organization. Subscription setup preserves server-assigned IDs and uses optimistic concurrency for updates.

Use **one API process** with the embedded worker for this MVP. Public ingress must support long-lived SSE responses without proxy buffering. Horizontal scaling requires additional worker/database coordination work.

## ANS integration

Planned identities:

- `advocate.trycarepath.us` — authorized journey-status capability.
- `specialist.trycarepath.us` — `specialist_consultation` capability.

Build the SDK bridge with **Go 1.25+**:

```sh
mkdir -p bin
cd tools/ansbridge
go build -o ../../bin/ansbridge .
go test ./...
cd ../..
```

Configure `ANS_EXECUTABLE`, `ANS_BASE_URL`, the appropriate ANS credentials, and `SPECIALIST_SERVICE_TOKEN`. Registration, DNS challenges, and certificate provisioning must be completed in the chosen ANS environment before enabling live mode.

```sh
.venv/bin/python scripts/validate_ans.py
# Once credentials/registrations exist and ANS_MODE=live:
.venv/bin/python scripts/validate_ans.py --connect
```

The connection check performs discovery and verification only; it never submits a consultation. The adapter discovers endpoints through ANS, fails closed on verification errors, and transmits consultation context only after verification. The specialist service is `app.specialist:service`; its human-operated controls are exposed through the authenticated CarePath HCP screen.

See [ANS setup and trust boundaries](docs/ans.md).

## Tests and API contracts

```sh
.venv/bin/pytest backend/tests -q
npm run typecheck --prefix frontend
npm run build --prefix frontend
```

For a disposable real PostgreSQL cluster:

```sh
.venv/bin/pip install -r backend/requirements-postgres-test.txt
.venv/bin/python scripts/validate_postgres.py
```

The PostgreSQL runner requires permission to start a local database process and use shared memory. It tests migrations and isolated schemas without targeting the application's configured database.

Regenerate the frontend API types when backend contracts change:

```sh
.venv/bin/python scripts/export_openapi.py
npm run generate:types --prefix frontend
```

Application endpoints use `/api/v1`. Patient access uses encounter-scoped sessions; staff access is separate. Credentials, raw FHIR payloads, and clinical result values are excluded from patient snapshots.

## Further reading

- [Architecture and Care Graph](docs/architecture.md)
- [Demo walkthrough](docs/demo-flow.md)
- [Live infrastructure verification](docs/live-infrastructure.md)
- [ANS integration](docs/ans.md)
- [Generated OpenAPI contract](docs/openapi.json)

### Live local frontend

Run `.venv/bin/python scripts/run_live_frontend.py` from the repository root. It builds the live frontend in `.next-live`, using the backend's configured `PUBLIC_APP_ORIGIN` and `PUBLIC_API_ORIGIN`, without passing backend secrets to the frontend. The fixture build remains separate. When a loopback host alias is used (for example `localhost:3200` instead of the configured `127.0.0.1:3200`), Next.js redirects to the configured origin before login. This keeps credentialed CORS and session cookies on the same site. Backend CORS deliberately remains restricted to the configured frontend origin.

`node scripts/verify_live_login.cjs` tests the alias redirect, real staff sign-in form, and an authenticated read of the existing live sponsor encounter; it does not reset or advance the visit.
