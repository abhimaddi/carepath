# Configured journeys and Ask CarePath

## Boundaries

FHIR owns recorded facts. `journey.project` evaluates a trusted scenario and FHIR evidence without model/network/database access. The worker persists the relational Care Graph and a patient-safe snapshot. UI and Advocate read that state. The Advocate never writes FHIR, graph state, orders, or Specialist authorization.

Existing transport, subscriptions, staff-command transactions, CORS, cookies, TLS, and ANS bridge are unchanged by this feature. The existing Maya-specific `consultation_authorized` gate remains intact.

## Scenario configuration

`backend/app/scenarios.py` defines immutable `Step` and `Scenario` data. `maya-v1` preserves Maya's ten-step path. Each step declares its key, patient label, prerequisites, relevant Task/ServiceRequest/DiagnosticReport code mappings, report-to-order requirement, optional pending-after-task evidence, explicit patient instructions/action statuses, and presentation visibility. Runtime status always comes from recorded evidence. A step present only in configuration stays `not_started`; it is not an order. Cancellation never satisfies a prerequisite.

The worker selects `get_scenario(encounter.scenario_version)` and writes configured dependencies to the existing `journey_edges` table. No database migration or graph database is needed. Scenario versions are immutable: add a new version for a changed graph. Missing versions and invalid/cyclic graphs fail rather than substituting Maya.

To add a different journey, create a `Scenario` with different steps/mappings, register its version in `SCENARIOS`, and assign that version when creating the encounter. The generic evaluator and worker need no clinical-name branches. `test_scenarios_queries.py` demonstrates a short intake → review → instructions graph in a different declaration order, including relational persistence. The staff simulator/reset continues to create Maya; it is not yet an arbitrary-scenario authoring tool.

A future trusted graph builder can derive a Scenario from authorized FHIR orders and pass it to the same evaluator. Automatic discovery of arbitrary clinical workflows is intentionally not implemented. Current source lookup expects one relevant resource per configured workflow code. Each configured step also supplies an approved patient-facing description.

## Deterministic queries

- `get_current_wait`: follows unresolved dependencies from the current step to the first unmet prerequisite.
- `get_wait_reason`: returns recorded unfinished steps paired with all their unmet direct prerequisites, including cancellations or missing evidence.
- `get_next_steps`: traverses the forward graph frontier and returns recorded unfinished milestones, excluding the current step and unrecorded/cancelled work. A returned blocked step is conditional, not a promised next clinical decision or ETA.
- `get_expected_next_steps`: returns configured direct successors of the current step (or the first unstarted frontier after completed work). This is expected workflow, not an order or completion. It is deliberately separate from `get_next_steps`, which retains its recorded-work semantics.
- `get_patient_actions`: returns only explicit approved instructions whose configured activation status is present. Unavailable state produces no inferred actions.
- `get_recent_progress`: returns up to three timestamped completed milestones, ordered by recorded completion time. Untimestamped steps appear in completed steps but are not described as recent.

`journey_context` exposes these results plus ready steps and every patient-visible node: label, approved description, dependencies, normalized status/phase, recorded-state indicator, order evidence, and explicit patient instructions. `order_recorded=true` requires an active/completed ServiceRequest with intent=order for that node. False does not mean the care team will never order it; absent evidence in a legacy snapshot is null. Configured graph membership never establishes an order. Hidden nodes are excluded. `current_blocker`, `blockers`, and `next_step` are derived from these queries for compatibility. The model context excludes patient name, encounter/run identifiers, raw FHIR, resource references/versions, clinical values, free-text source fields, and care-team identities. Only approved scenario labels/instructions and normalized workflow phases cross the explanation boundary.

## API and conversation

`POST /api/v1/journeys/{id}/ask` accepts `{question, journey_revision}` (question: 1–1000 characters) or a legacy `question_id`: `current_wait`, `why_waiting`, `what_next`, `patient_action`, `recent_progress`. Encounter-scoped authorization is unchanged. Revision checks occur before and after explanation; stale answers return 409. Responses include answer text, revision, supporting node keys, `mode`, and `fallback`.

Ask CarePath lives at the existing `/patient/{id}/explanation` route, with suggested starters, free-form text, a message log, pending/error states, and stale-answer labels as SSE updates arrive. The conversation is page-local, clears on encounter change, and is not sent to staff. Each request carries at most six recent messages (1400 characters each), including supporting node IDs from prior responses. They are untrusted reference hints, never clinical facts. The provider resolves follow-ups semantically and checks status against the current world on every turn. The deterministic fallback resolves a single immediately discussed node for simple pronouns. History remains in page memory and clears on encounter change/navigation; no chat table or provider conversation ID is stored. Questions about unknown clinical information, staff intent, timing, or treatment receive bounded uncertainty/referral language. Scan completion does not establish report availability; report availability does not establish clinician review.

## Generative provider

Configure the backend only in `.env.local`:

```dotenv
ADVOCATE_PROVIDER=openai
ADVOCATE_MODEL=gpt-4.1-mini
```

Set `OPENAI_API_KEY` locally with your API credential; never put it in frontend variables or commit it. Optional `ADVOCATE_TIMEOUT_SECONDS` defaults to 15 seconds for the complete generation-and-review operation. Restart the local backend after configuration changes. The model name is configurable. `ADVOCATE_PROVIDER=deterministic` or a missing key keeps the safe fallback available. Existing legacy gateway fields are not used by this new provider.

`advocate_provider.py` uses the OpenAI Responses API with `store=false`, a strict structured-output schema, no tools, no redirects, and no external retrieval. First call generates natural prose from the current safe world, question, and bounded history. Second call reviews every claim against that same world. The original arbitrary question reaches the model without deterministic intent routing. Approved descriptions allow definitions of any visible step without exposing results or importing outside medical explanations.

Validation requires known supporting node IDs, exact approved patient instructions, bounded plain text, and a passing review of grounding, clinical boundaries, orders/actions, staff intent/timing, acquisition/report separation, expected/recorded separation, and relevance. Clinical-interpretation and staff-intent classifications use fixed boundary responses. Invalid schema/evidence, any failed review, timeout, refusal, or transport failure returns the deterministic answer. Unknown/inconsistent journey state bypasses the provider. Provider bodies, questions, and credentials are not logged.

These checks are defense in depth, not a mathematical guarantee about generated prose. A model reviewer can miss a semantic error; expand adversarial evaluations before using this with real patient data. User-entered questions/history may themselves contain sensitive information and are sent to the configured provider when enabled. `store=false` does not by itself assert zero provider retention.

API sources: [Responses structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [GPT-4.1 mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini).

## Run and test

- `.venv/bin/python -m pytest backend/tests -q`
- `npm --prefix frontend run typecheck`
- Existing Go bridge tests still run from `tools/ansbridge`.
- Start API from repo root: `PYTHONPATH=backend .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8200`.
- Start/build frontend: `.venv/bin/python scripts/run_live_frontend.py` (isolated `.next-live`; fixture `.next` remains separate).
- Staff: http://127.0.0.1:3200/staff. Open the current visit's private patient link; choose **Ask CarePath**. Do not reuse an archived visit URL.
- Compare all four prompts; ask about CT results, doctor follow-up, staff intent, and patient actions. Answers should distinguish recorded facts from missing information. If an authorized staff event advances the journey, existing answers become marked as earlier and new questions use the updated revision.

Remaining Maya-specific behavior: fixture identity, staff action/reset/replay handlers, synthetic Specialist request content, clinician-authorization gate, and source codes. These are scenario/integration adapters, not generic projection rules. No universal clinical planner, automatic order inference, arbitrary-scenario staff UI, or new infrastructure was introduced.

## Gemini provider

OpenAI remains supported. To select Gemini, keep the existing server-only `GEMINI_API_KEY` and set:

```dotenv
ADVOCATE_PROVIDER=gemini
ADVOCATE_MODEL=gemini-3.8-flash
```

Restart the backend after updating these settings. No frontend rebuild is required. This selects Google's stable September 2026 Flash model with `thinkingLevel=low` for latency. Gemini 3.8 does not support `minimal` thinking. The GenerateContent REST transport sends the key only in `x-goog-api-key`, uses JSON-schema output (`responseFormat.text.mimeType=APPLICATION_JSON`), and has no tools or search. Thought parts are discarded. Blocked prompts, unsafe/truncated candidates, malformed JSON, HTTP errors, absent credentials, timeouts, or failed safety reviews use deterministic fallback. Both providers share the same patient-safe context, generation/review prompts, validation, and overall timeout. There is no automatic cross-provider fallback or key forwarding.

Sources: [model](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash), [REST reference](https://ai.google.dev/api/generate-content), [thinking configuration](https://ai.google.dev/gemini-api/docs/generate-content/thinking).
