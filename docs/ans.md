# ANS integration

The bridge in `tools/ansbridge` pins Agent Name Service Go SDK v0.1.18. Python invokes it with JSON on stdin and reads JSON on stdout. Secrets are supplied through environment configuration, never command arguments or interaction records.

Operations: `discover`, `verify`, `submit_consultation`, `get_consultation`.

Discovery enumerates active HTTP-API registrations and selects advertised `specialist_consultation` functions. It uses returned registration endpoints, never a hardcoded specialist URL. Verification rereads registration identity/status/capabilities, checks endpoint-host binding, then validates TLS and ANS badge identity during the TLS handshake before transmitting requests. Redirects and private-network destinations are rejected.

Configuration: `ANS_BASE_URL`; either `ANS_OAUTH_TOKEN` or `ANS_API_KEY` + `ANS_API_SECRET`; `ANS_EXECUTABLE`; `SPECIALIST_SERVICE_TOKEN`; `SPECIALIST_HOST`; `ANS_MODE=live`. The shared service credential is bound to that configured provider host and is never sent to a different discovered provider.

The current adapter targets the SDK's published registry API. Sponsor environments with a different authentication/API lane require a connection check. No live registry behavior has been asserted without credentials.

Register:

- Advocate host: `advocate.trycarepath.us`, capability `journey_status`, endpoint routed to the CarePath API.
- Specialist host: `specialist.trycarepath.us`, capability `specialist_consultation`, protocol `HTTP-API`, endpoint URL `https://specialist.trycarepath.us`.

Use ANS CLI's registration/CSR/domain-validation flow with your actual environment and credentials. Publish its returned DNS records, not invented verification records. The specialist exposes `/.well-known/agent-card.json`, `POST /v1/consultations` and `GET /v1/consultations/{receipt}`. Staff HCP actions are on the main API and require the staff session.

The request contains a synthetic case token, clinician-approved intent and workflow context. The external response updates Task and Communication resources before the journey changes. Request IDs are stable across retries. An accepted response and a completed response are distinct.

Fixture mode substitutes local discovery and simulated verification, marks every interaction `fixture`, and displays a patient fixture badge. Never present that mode as real ANS verification.

Sources: https://github.com/agentnameservice/ans-sdk-go ; https://developer.godaddy.com/doc/endpoint/ans

## Preflight

`python scripts/validate_ans.py` checks configuration without contacting the registry and reports only missing variable names. `--connect` requires `ANS_MODE=live`, discovers the CarePath specialist endpoint through the registry, and verifies it through the SDK adapter. It never submits a consultation. Neither check provisions registrations or replaces the registrar's DNS/certificate challenge flow.

As of September 19, 2026 the user confirmed that ANS credentials and registrations/certificates are not yet available. Live ANS remains unverified; leave ANS_MODE disabled until configured. Hosted Medplum and PostgreSQL now pass the triage vertical slice independently of ANS.
