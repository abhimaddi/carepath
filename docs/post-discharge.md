# Post-discharge CarePath

Functional extension of checkpoint `5884e95`. No commit or push. The existing Journey Engine, FHIR transport, active-care UI, Demo EHR/Recorded Activity, Network, Specialist and SSE transport remain authoritative.

## Activation and source flow

The patient UI switches modes only when the committed snapshot has `encounter_status: finished`. The backend enforces the same condition and existing encounter-scoped patient authentication on every discharge operation. Active-care pages retain their prior rendering. Completed history remains accessible in the discharge panel and the first guide screen.

The existing hospital discharge action now writes a completed FHIR R4 `Communication` with:

- `topic.coding`: the existing CarePath workflow CodeSystem plus `discharge-instructions`;
- patient `subject`, matching `encounter`, patient `recipient`, and `sent`;
- `payload[].contentString`: clearly synthetic care-team message, broad body region, home-care, follow-up and return precautions. No medication is invented.

This extends the Communication already used by the hospital flow rather than introducing a new FHIR resource type. Communication records information delivered to a patient and supports textual payloads: https://hl7.org/fhir/R4/communication.html.

The existing Medplum resource reader already retrieves Communications. After its normal FHIR read and deterministic projection, the durable event worker extracts explicitly marked, completed, matching-patient/encounter Communications and saves the source in the same database transaction as the projection. The snapshot gains only `discharge_source_version`, a fingerprint used to refresh source availability through existing SSE. Raw discharge text and generated guides are not added to the journey snapshot.

When multiple Communications exist, use the most recent `sent` (otherwise `meta.lastUpdated`) with timezone-aware ordering. Do not merge documents. Conflicting equally recent documents or multiple documents with unknown recency are treated as unusable. Attachments/PDFs and unmarked Communications are not parsed. Source text is bounded to 16,000 characters and never silently truncated.

## Durable persistence and retry

Additive Alembic migration `004_discharge` creates `discharge_records`, one row per encounter, using the existing SQLAlchemy/PostgreSQL patterns. It stores original patient text separately from FHIR text and FHIR reference/version metadata, the selected original source and type, normalized-content fingerprint, status, guide, safe error, attempt key, and timestamps.

Precedence is usable projected FHIR source → saved patient text → paste field. Previously saved patient text is retained when FHIR becomes preferred. Different subsequent patient text is rejected with 409 rather than silently replacing the accepted text. No merge or model-based conflict resolution occurs.

Endpoints, all under `/api/v1/journeys/{id}`:

- `GET /discharge`: read persisted state; never invokes a provider.
- `POST /discharge/source`: validate and commit original text; never invokes a provider.
- `POST /discharge/generate`: explicit generation using `source_fingerprint` and an `Idempotency-Key` header.

The single Build button first saves the source, waits for acceptance, then requests generation. Lost responses trigger a read of persisted state. Refresh/navigation and SSE updates only read existing state. A valid guide is reused for the same selected source. Concurrent generation is serialized by the existing encounter row lock and a durable attempt lease. A repeated key returns that attempt; an active lease prevents duplicate calls. A new key retries failed work. Expired leases become retryable (at least 60 seconds, or configured provider timeout plus 15 seconds). Results from superseded sources/attempts cannot overwrite the current guide.

Provider errors, malformed output, unsafe output, timeouts, 429s and 503s leave the original source saved. The UI shows the saved-source retry state, not a new paste form. Original instructions remain readable even if generation fails.

## Structured guide and grounding

`DischargeGuide` uses Pydantic models with `extra=forbid`; every section is optional:

- `summary`, `care_team_message`: `{text, source_quote}`;
- `medications`: list of `{name, text, source_quote}`;
- `home_care`, `warning_signs`: lists of `{text, source_quote}`;
- `follow_up`: list of `{text, source_quote, timing?}`;
- `body_region`: `{region, text, source_quote}`.

Each populated item needs an exact source excerpt. Clinical instructions and region text must be verbatim complete source lines (a known section heading may be omitted). This prevents substring extraction from dropping a negation or condition. Medication names and timing must occur in their cited instruction. Unsupported fields are omitted. No markup/links are rendered as generated content. Body regions use a closed enum and must be explicitly named in their source quote.

Generation reuses the existing configured Gemini/OpenAI structured request transports. A separate review checks source grounding, clinical facts, unchanged instructions, operational/clinical separation, section classification, supported anatomy and prompt injection. All checks must pass before a guide is saved. Every generation attempt uses up to two provider requests: generation and independent review. Failures expose a fixed safe message, never provider exception bodies. Prompts distinguish operational completed-journey facts from clinical discharge information; the frontend draws the operational recap itself.

Semantic review is model-based and is not a formal guarantee of clinical correctness. Deterministic evidence and exact-instruction checks reduce its burden. A very long single-line instruction may fail the bounded guide schema; the full accepted source remains available for reading and retry.

## Patient story and existing Ask CarePath

The mobile story constructs screens dynamically: actual visit recap, optional summary/care-team message, optional body region, then one medication, home-care item, follow-up or return precaution per screen. No unsupported/empty sections appear. Back/next controls, labeled progress controls and focused headings support navigation. Original instructions and completed history remain accessible.

The recap derives nodes/dependencies from the current snapshot, retains only confirmed completed nodes, removes links to absent nodes, and orders nodes by their actual dependencies. It contains no Maya step names or presenter event indexes and does not expose untouched future nodes.

The existing Ask CarePath route/component gains post-discharge prompts and context: current completed operational nodes, selected original source, and persisted derived guide. It retains bounded history, the shared provider transport, evidence validation, independent review and deterministic fallback. The fallback quotes saved guide evidence or explicitly labeled source lines; unsupported information is reported as unavailable. Active-care generation/review remains on its original path. A changed source or journey revision invalidates an answer in flight.

## Anatomy implementation and licensing

Real interactive 3D was implemented, within the bounded evaluation:

- Repository: https://github.com/ashemag/human-atlas
- Revision: `1c38bf35c254a891200d3cedecfd57abebe83d8d`.
- Reused geometry only: BodyParts3D 4.0 `FJ2810` / `FMA7163` (Skin), extracted using `public/models/atlas.json` from `public/models/body-10.bin`.
- Included asset: `frontend/public/anatomy/body-surface.bin`, 811,752 bytes, 22,902 vertices and 44,744 triangles. No other structures or Human Atlas application code were copied.
- Data license: CC BY 4.0, confirmed against the upstream official database license: https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html. Human Atlas's separate MIT application license was inspected but is not used to license the geometry.
- Attribution: `THIRD_PARTY_NOTICES.md`, public `/anatomy/ATTRIBUTION.txt`, and an expandable viewer credit. Both notices include the Three.js/OrbitControls MIT notice.
- CarePath's original renderer uses Three.js/OrbitControls, computes normals and colors deterministic broad surface groups. Fixed coordinate bands on the skin mesh implement head/chest/abdomen/pelvis/left/right arms/legs/general. Anatomical left is +X, checked against upstream left/right bone bounds. Gemini cannot choose a mesh or organ.
- The viewer lazy-loads only on its screen, caps device pixel ratio at 1.5, renders on changes, supports drag and button rotation/reset, and disposes resources on exit. Network/geometry/WebGL failure falls back to an original CarePath SVG without blocking the story.

This is an adult male reference surface, not Maya's scan or patient-specific anatomy. Highlight boundaries are approximate orientation bands, not organ or disease segmentation. No licensing ambiguity remains for the selected asset; sources and transformations are documented.

## Local activation and exact Maya demo sequence

The migration was validated on an isolated scratch SQLite database; it was **not applied to the existing running database**, and the live stack was not restarted. Before demoing the changed code on the normal stack, run the existing migration workflow (`alembic -c backend/alembic.ini upgrade head`) with the intended database configuration, rebuild/restart the frontend and backend/worker using the existing startup workflow. The migration is additive; no secret configuration changes are needed. The existing configured explanation provider supplies guide generation.

1. Open `/demo/ehr`; reset to triage and open the new private patient link. Keep the patient page open.
2. Record: Triage completed → evaluation started → evaluation completed → bloodwork ordered → sample collected → processing started → bloodwork finalized → CT ordered → consultation preauthorized → CT started → CT completed → imaging report finalized.
3. Use the existing human Specialist workflow to acknowledge/respond. Do not fabricate specialist completion. Once its recorded completion appears, record follow-up started → follow-up completed → discharge preparation started → discharge completed.
4. The final EHR action writes the Encounter finish and the synthetic discharge Communication through the normal FHIR transaction. The webhook/worker commit is what changes the patient page through SSE.
5. In the patient page, choose Build my discharge guide. Read Your visit → summary → Where is that? → home care → follow-up → return precautions (exact count depends on supported generated sections). Ask CarePath remains available.
6. For an encounter with no usable FHIR discharge source, paste instructions once, build, and use Try again if generation fails. Refresh should show the saved source/guide, never demand another paste after acceptance.

No live replay of this sequence was performed during implementation.

## Validation and remaining limits

- 80 focused backend checks passed across discharge, active-care conversation, generative safety, Journey Engine, durable pipeline, Gemini transport mocks and EHR entry tests. Providers and FHIR were mocked; two existing test-library deprecation warnings remain.
- 13 frontend unit tests passed (discharge modes/recap/slides/region mapping and existing EHR event/filter behavior).
- Frontend TypeScript check passed.
- Frontend production build passed in an isolated copy with the same source/dependencies; pre-existing local Next.js configuration changes were preserved.
- Additive migration successfully reached `004_discharge` in a scratch SQLite database. Actual PostgreSQL migration/concurrency was not exercised against the running stack.
- Isolated production-browser acceptance passed at 390px: existing active-care UI, real local SSE transition after the durable worker commit, FHIR precedence, no-source paste, source-before-generation, failure/retry, refresh without generation, lost source-response recovery, existing Ask CarePath, interactive 3D, failed-model SVG fallback, and no horizontal overflow. The FHIR store and provider were local fakes. No external browser requests occurred.
- Real Gemini requests: **0**. Production ANS/Medplum calls: **0**. Live provider quality and hosted end-to-end behavior for this new feature remain untested.
- No generic discharge-document ingestion: only the explicitly coded Communication text path is supported. Other FHIR document formats and PDFs remain out of scope.
- No source editor/merge flow; saved patient input is preserved. Retry uses stored source.
- Physical-device touch/performance and clinical validation are not established by desktop browser checks.

Final visual polish should address unified Patient/EHR/Network/Discharge typography, mobile screen density, spacing, and the visual treatment of the recap and approximate region boundaries. No final-polish pass was attempted.
