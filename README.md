# CarePath

**Know what’s happening. Know what’s next. Know who’s helping.**

CarePath is a patient journey navigator built for VTHacks. It turns recorded healthcare events into a clear view of what is happening now, why a step is waiting, and what the patient needs to do. After discharge, it turns the care team’s recorded instructions into a saved, source-grounded guide.

The demo follows a synthetic patient, Maya, through evaluation, diagnostics, a human-operated specialist consultation, and discharge. Hospital actions write real FHIR resources to hosted Medplum. The patient’s journey emerges from that recorded state and updates without a page refresh.

**FHIR owns facts. The Journey Engine owns workflow. AI explains recorded information.**

## What you can see

- **Hospital EHR — `/demo/ehr`:** a presenter-facing hospital interface with FHIR previews and a **Record in EHR** action. **Recorded Activity** reveals completed, active, ordered, or otherwise activated milestones; untouched future scenario nodes stay hidden.
- **Patient journey:** the current step, dependency-based waiting explanations, confirmed progress, and approved patient actions, delivered through Server-Sent Events (SSE).
- **Ask CarePath:** conversational explanations grounded in the current journey. Gemini and OpenAI providers are supported, with validation, an independent review, and a deterministic fallback.
- **CarePath Network:** recorded ANS discovery, identity verification, consultation submission, acknowledgement, and completion.
- **Specialist inbox:** [specialist.trycarepath.us/hcp](https://specialist.trycarepath.us/hcp), reached through **Open Specialist Inbox →** in Network. A human acknowledges the actual remote consultation and submits synthetic specialist input.
- **Post-discharge guidance:** a mobile slide-based guide grounded in saved discharge instructions, a recap of actual completed milestones, an interactive 3D body-region view, and follow-up questions through the existing Advocate.

The configured Maya scenario determines which synthetic event the presenter can generate next. It does **not** establish that the hospital has already ordered or performed that activity.

## Working demo status

The full flow has passed manual end-to-end testing. The known-good functional checkpoint is **`0d82829` — `Checkpoint working end-to-end CarePath demo`**.

| Area | Verified behavior |
| --- | --- |
| Hospital integration | EHR actions write hosted Medplum FHIR transactions |
| Durable workflow | Real webhooks → worker → Journey Engine → PostgreSQL |
| Patient updates | An already-open patient page updates through SSE, including the discharge transition |
| Specialist coordination | Production ANS discovery, verification, and submission to the remote Specialist |
| Presenter HCP workflow | Network opens the canonical HTTPS inbox through an authenticated handoff; acknowledgement and response use the real consultation |
| Discharge source | Instructions are read from the hosted FHIR `Communication` |
| Guide generation | Real configured Gemini generation, structured validation, and persisted guide storage |
| Refresh behavior | The saved guide returns without another generation request |
| Mobile guidance | Generated slides and the BodyParts3D viewer were exercised at approximately 390px width |
| Post-discharge questions | Ask CarePath uses saved discharge evidence without advancing the journey |

The demo uses a **hybrid deployment**: the patient/EHR frontend and journey backend run on the configured local demo stack, with public HTTPS webhook ingress, hosted Medplum, and remote agents. The Specialist inbox and agent endpoints are deployed over HTTPS on `trycarepath.us`. This does not imply that the entire patient application is publicly hosted.

## How it works

```mermaid
sequenceDiagram
    participant Hospital as Demo EHR / Staff
    participant API as CarePath API
    participant FHIR as Hosted Medplum
    participant DB as PostgreSQL
    participant Worker as Worker / Journey Engine
    participant Patient as Patient UI
    Hospital->>API: Authorized hospital event
    API->>FHIR: Version-checked FHIR transaction
    FHIR->>API: Authenticated resource webhook
    API->>DB: Persist and deduplicate event
    Worker->>DB: Consume pending event
    Worker->>FHIR: Read authoritative resources
    Worker->>DB: Commit graph and revisioned snapshot
    API-->>Patient: SSE journey.updated
```

The patient UI does not advance optimistically from a staff click. Delayed events trigger a reread of current FHIR state; reconciliation provides recovery and is distinguished from webhook delivery.

Specialist coordination follows the existing integration path:

```text
Clinician-authorized consultation + required report
  → ANS discovery and verification
  → remote Specialist submission
  → human acknowledgement and synthetic response
  → worker records the result in hosted FHIR
  → webhook → Journey Engine → PostgreSQL → SSE
```

Scan completion does not imply report availability. Submission does not imply specialist acknowledgement. A configured future step does not imply an order.

### From discharge to home

The real discharge event finishes the encounter and records a discharge-instructions `Communication`. The worker saves its source and provenance; the committed snapshot moves the patient page into post-discharge mode through SSE.

Guide generation is an explicit patient action. Supported sections can include a care-team message, home care, medications, follow-up, warning signs, and a broad body region. Instructions must be grounded in the saved source; unsupported sections are omitted. The guide is persisted, so refresh and navigation read the saved result instead of generating it again. Original instructions remain available if generation fails.

The completed-journey recap contains only confirmed completed nodes. The 3D viewer provides approximate anatomical orientation, not a patient-specific scan or diagnosis.

## Present the live demo

Use the existing configured stack and staff sign-in. With the standard local demo configuration, open `http://127.0.0.1:3200/demo/ehr`.

1. **Prepare the visit.** Resume the current encounter, or deliberately choose **Reset Demo → Reset to triage** for a fresh demonstration. A reset creates a new encounter: open its **new private patient link** and keep that tab open.
2. **Record hospital activity.** Use **Record in EHR** to advance triage, evaluation, bloodwork, CT acquisition, and the imaging report. Wait for recorded confirmation between actions. Watch Recorded Activity reveal the relevant milestones progressively.
3. **Open Network.** Once the consultation is submitted, click **Open Specialist Inbox →**. It opens [the canonical HTTPS HCP page](https://specialist.trycarepath.us/hcp) and focuses the submitted receipt.
4. **Act as the specialist.** Click **Acknowledge**. Wait for Network to show `acknowledged`, then click **Submit synthetic input**. Wait for the real completion to reach CarePath.
5. **Finish the hospital visit.** Return to EHR and continue clinician follow-up, discharge preparation, and discharge. Observe the already-open patient tab switch modes without refreshing.
6. **Show the discharge guide.** Choose **Build my discharge guide**, navigate the generated slides and body-region view, then refresh to demonstrate persistence. Ask a source-supported question such as **“When should I follow up?”**

Opening `/hcp` directly without a Specialist session asks you to enter through Network. Its authenticated handoff uses a short-lived, single-use ticket; shared staff and service credentials remain server-side. No receipt copying, developer tools, or API helper is needed for the presenter flow.

See [EHR walkthrough](docs/ehr-demo.md) and [Specialist inbox operation and deployment](docs/specialist-hcp.md).

## Run the credential-free fixture demo

Requires **Python 3.12+** and **Node.js 22+**.

```sh
git clone https://github.com/abhimaddi/carepath.git
cd carepath
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
npm ci --prefix frontend
.venv/bin/python scripts/run_fixture_demo.py --production
```

Open `http://127.0.0.1:3100/staff` and use the non-secret fixture token `fixture-staff-only`. Create a **triage-ready** visit, open its private patient link, and complete triage in the staff view to observe the update.

This mode uses an in-memory FHIR server, SQLite, and explicitly simulated ANS verification. It is separate from the live Medplum/PostgreSQL/remote-Specialist flow. Stop with Ctrl+C; create a new visit after restarting because fixture FHIR data is ephemeral.

While the fixture demo is running, the following smoke test exercises its synthetic workflow. It creates a new visit and archives earlier application runs, so run it separately from a manual presentation:

```sh
.venv/bin/python scripts/smoke_fixture.py
```

## Configure the live stack

Copy `.env.example` to a private `.env.local` and configure the repository’s existing startup workflow. Preserve an existing working environment and database rather than provisioning replacements.

| Configuration | Purpose |
| --- | --- |
| `DATABASE_URL` | Existing PostgreSQL connection using `postgresql+psycopg://...` |
| `MEDPLUM_BASE_URL`, `MEDPLUM_PROJECT_ID` | Hosted Medplum origin and expected project |
| `MEDPLUM_CLIENT_ID`, `MEDPLUM_CLIENT_SECRET` | Server-side FHIR authentication |
| `PUBLIC_APP_ORIGIN`, `PUBLIC_API_ORIGIN` | Actual frontend and API origins |
| `PUBLIC_WEBHOOK_URL`, `WEBHOOK_SECRET` | Public HTTPS webhook delivery and authentication |
| `STAFF_TOKEN`, `SESSION_SECRET` | Staff and patient-session authentication |
| `ANS_MODE`, `ANS_EXECUTABLE`, ANS credentials | Live discovery and verification through the Go SDK bridge |
| `SPECIALIST_SERVICE_TOKEN` | Server-to-server Specialist authentication |
| `HCP_STAFF_TOKEN` | Private Specialist-host handoff key matching the originating backend’s staff token |
| `ADVOCATE_PROVIDER`, `ADVOCATE_MODEL` | Explanation provider and model selection |
| `GEMINI_API_KEY` or `OPENAI_API_KEY` | Server-only credential for the selected provider |

Apply migrations to the intended PostgreSQL database before starting changed backend code. This includes additive migration `004_discharge` for persisted discharge sources and guides.

For the standard local live configuration, with API port 8200 and frontend port 3200:

```sh
.venv/bin/python scripts/validate_medplum.py
.venv/bin/alembic -c backend/alembic.ini upgrade head
.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8200 --workers 1
```

In another terminal, from the repository root:

```sh
.venv/bin/python scripts/run_live_frontend.py
```

The frontend launcher builds `.next-live` using the configured public origins and canonical Specialist inbox URL. Explicit `localhost`/`127.0.0.1` aliases redirect to the configured frontend origin to preserve credentialed CORS and session behavior. These local origins are for the demo stack; the Specialist inbox uses HTTPS at `specialist.trycarepath.us/hcp`.

For initial webhook setup, once public HTTPS ingress reaches the backend, use `scripts/configure_medplum.py`. It configures real subscriptions; do not repoint a working stack unnecessarily. The Medplum project needs the required FHIR permissions for Patient, Practitioner, Encounter, Task, ServiceRequest, DiagnosticReport, Communication, Organization, and Subscription.

Use one API process with the embedded worker for this MVP. Public ingress must support long-lived SSE without proxy buffering. Additional worker/database coordination is required before horizontal scaling.

### Public Specialist deployment

The existing Vultr/Nginx/TLS deployment serves the Specialist inbox on the same host as the agent. It exports only the existing HCP page; it does not deploy the entire CarePath frontend. Path-based routing preserves the consultation API and `/.well-known/agent-card.json`.

- [Specialist inbox and minimal deployment instructions](docs/specialist-hcp.md)
- [Public Specialist agent metadata](https://specialist.trycarepath.us/.well-known/agent-card.json)
- [Public Advocate agent metadata](https://advocate.trycarepath.us/.well-known/agent-card.json)

Keep `.env` files, certificates/private keys, service tokens, and runtime output out of Git. Only public configuration belongs in `NEXT_PUBLIC_*` variables.

### ANS SDK bridge

Build with **Go 1.25+**:

```sh
mkdir -p bin
cd tools/ansbridge
go build -o ../../bin/ansbridge .
go test ./...
cd ../..
```

Set the bridge path and private ANS configuration for your environment. A new deployment must complete registration and certificate setup before enabling live mode. The adapter fails closed on verification errors and sends consultation context only after verification. See [ANS setup and trust boundaries](docs/ans.md).

## Tests and API contracts

Focused HCP and presentation regressions:

```sh
.venv/bin/python -m pytest backend/tests/test_hcp.py backend/tests/test_network.py -q
node --test frontend/tests/specialist-inbox.test.cjs frontend/tests/ehr-events.test.cjs frontend/tests/discharge.test.cjs
npm run typecheck --prefix frontend
npm run build --prefix frontend
.venv/bin/python scripts/build_hcp_frontend.py
```

The functional checkpoint passed **7 focused backend tests, 15 frontend tests, frontend typecheck, and both frontend production builds**. Action tests use isolated fixtures; they do not acknowledge or complete live consultations.

Run the broader backend suite with `.venv/bin/python -m pytest backend/tests -q`. For disposable PostgreSQL validation, install `backend/requirements-postgres-test.txt` and run `scripts/validate_postgres.py`; that runner uses an isolated test database rather than the application’s configured database. Live acceptance scripts are opt-in and can reset encounters, write FHIR resources, or invoke configured providers.

Regenerate API contracts after backend schema changes:

```sh
.venv/bin/python scripts/export_openapi.py
npm run generate:types --prefix frontend
```

## Stack and repository

| Layer | Technology |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| API and worker | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Persistence | PostgreSQL; SQLite for lightweight fixtures |
| Healthcare integration | Hosted Medplum, FHIR R4 transactions and subscriptions |
| Live transport | SSE with revision cursors and reconnect support |
| Agent networking | Python adapter and Go ANS SDK bridge |
| Grounded explanations | Configurable Gemini/OpenAI transport, validation, and review |
| Anatomy | Three.js and attributed BodyParts3D geometry |

```text
backend/app/         API, FHIR gateway, Journey Engine, worker, agents, discharge
backend/migrations/  Versioned database schema
backend/tests/       Workflow, authentication, provider, and integration tests
backend/fixtures/    Explicitly simulated FHIR transport
frontend/            Patient, EHR, staff, Network, and HCP interfaces
scripts/             Setup, builds, API generation, and verification
tools/ansbridge/     ANS SDK discovery, verification, and communication
deploy/              Agent containers, Nginx routing, and HCP deployment
docs/                Architecture, contracts, and operational notes
```

## Boundaries and attribution

CarePath uses synthetic patients and workflows. It is a demonstration, not a clinically validated decision system. AI cannot order care, write clinical facts, or advance the journey. Identity verification through ANS is not proof of clinical qualification. Provider validation and review reduce risk but do not guarantee clinical correctness.

Patient access is encounter-scoped and separate from staff access. Questions and discharge source text are sent to the configured model provider when generation is enabled; use synthetic data for this demo.

The body viewer uses an adult reference surface with approximate region highlights, not Maya’s anatomy. BodyParts3D geometry is attributed under CC BY 4.0; Three.js/OrbitControls notices are included in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and the [public anatomy attribution](frontend/public/anatomy/ATTRIBUTION.txt).

Further implementation details: [architecture](docs/architecture.md), [Journey Engine and Advocate](docs/journey-and-advocate.md), [post-discharge design](docs/post-discharge.md), and [OpenAPI contract](docs/openapi.json). Older implementation/verification notes describe their original test stage; the working-demo status above reflects the later end-to-end checkpoint.


## Contributors
Created by: Abhinav Maddi & Ronit Manchanda