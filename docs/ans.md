# ANS integration

The bridge in `tools/ansbridge` pins Agent Name Service Go SDK v0.1.18. Python invokes it with JSON on stdin and reads JSON on stdout. Secrets are supplied through environment configuration, never command arguments or interaction records.

Operations: `discover`, `verify`, `submit_consultation`, `get_consultation`.

Discovery reads the configured production Specialist registration by its pinned agent ID and selects its registered HTTP-API endpoint. The registered metadata URL must bind to the same host, and its ANS-verified agent card must advertise `specialist_consultation`. It uses returned registration endpoints, never a hardcoded specialist URL. Verification rereads registration identity/status/capabilities, checks endpoint-host binding, then validates TLS and ANS badge identity during the TLS handshake before transmitting requests. Redirects and private-network destinations are rejected.

Configuration: `ANS_BASE_URL`; either `ANS_OAUTH_TOKEN` or `ANS_API_KEY` + `ANS_API_SECRET`; `ANS_EXECUTABLE`; `SPECIALIST_SERVICE_TOKEN`; `SPECIALIST_HOST`; `ANS_MODE=live`. The shared service credential is bound to that configured provider host and is never sent to a different discovered provider.

The adapter uses the production registry at `https://api.godaddy.com`. Advocate ID: `71b0fac4-44bd-4264-907c-6fe8d85d2e72`. Specialist ID: `bf63f0ae-1836-4d38-925c-be7186701ea4`. Settings load `.env.ans.local` after `.env.local`; both files must remain ignored. The CLI-style combined `ANS_API_KEY=key:secret` format and separate key/secret variables are supported.

Register:

- Advocate host: `advocate.trycarepath.us`, capability `journey_status`, endpoint routed to the CarePath API.
- Specialist host: `specialist.trycarepath.us`, capability `specialist_consultation`, protocol `HTTP-API`, endpoint URL `https://specialist.trycarepath.us`.

Use ANS CLI's registration/CSR/domain-validation flow with your actual environment and credentials. Publish its returned DNS records, not invented verification records. The specialist exposes `/.well-known/agent-card.json`, `POST /v1/consultations` and `GET /v1/consultations/{receipt}`. Staff HCP actions are on the main API and require the staff session.

The request contains a synthetic case token, clinician-approved intent and workflow context. The external response updates Task and Communication resources before the journey changes. Request IDs are stable across retries. An accepted response and a completed response are distinct.

Fixture mode substitutes local discovery and simulated verification, marks every interaction `fixture`, and displays a patient fixture badge. Never present that mode as real ANS verification.

Source: https://github.com/agentnameservice/ans-sdk-go

## Preflight

`python scripts/validate_ans.py` checks configuration without contacting the registry and reports only missing variable names. `--connect` requires `ANS_MODE=live`, discovers the CarePath specialist endpoint through the registry, and verifies it through the SDK adapter. It never submits a consultation. Neither check provisions registrations or replaces the registrar's DNS/certificate challenge flow.

## Live sponsor acceptance — September 20, 2026

Passed against production ANS, the deployed Specialist, Hosted Medplum, and local PostgreSQL. A synthetic clinician-preauthorized order remained blocked until imaging publication. Discovery, verification, submission, acknowledgement, and completion were recorded as live interactions. Task, ServiceRequest, and Communication were reread from Medplum; each consultation phase had a processed webhook and committed projection. Two Chrome patient sessions received the same final revision via SSE without navigation. The Network screen rendered the persisted trace.

The human acknowledgement/response endpoints were exercised by an authorized test script with clearly labeled synthetic content. This was not a real clinical consultation.

Primary live demo: configured PUBLIC_APP_ORIGIN (currently port 3200), API port 8200. Port 3100 remains the explicitly separate fixture fallback. The current Medplum webhook uses a development Cloudflare tunnel, so it requires the local API, PostgreSQL, and tunnel to remain running. Agent identities continue to use their canonical public VPS hostnames.

Reproduce with `scripts/prepare_live_sponsor.py`, then `node scripts/verify_live_sponsor.cjs`. The latter runs two patient browsers, publishes imaging, exercises the VPS HCP endpoints over SSH without copying staff credentials, and checks Network rendering. Private browser session inputs stay under ignored `work/`; sanitized evidence is `work/live-sponsor-result.json`. The only VPS credential copied locally for this test was SPECIALIST_SERVICE_TOKEN, with explicit user permission.

