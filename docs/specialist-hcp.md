# Presenter Specialist inbox

The live Network page exposes **Open Specialist Inbox →** after a submitted receipt is recorded. It opens `https://specialist.trycarepath.us/hcp` and focuses that receipt. The existing staff session authorizes a server-signed, 60-second, single-use handoff sent by a browser form POST, never in the URL. The Specialist exchanges it for an eight-hour Secure, HttpOnly, SameSite=Strict cookie. Staff and service credentials stay server-side. No patient/journey state changes during sign-in or inbox reads.

If opening `/hcp` directly in a browser without its session, first use **Open Specialist Inbox** from the authenticated Network page. Once signed in, the canonical URL works directly. Acknowledge the received consultation; wait until Network records `acknowledged`; then click **Submit synthetic input**. Both actions call the existing remote Specialist operations. The existing worker observes the response and continues the FHIR/Medplum/webhook/Journey Engine/SSE path. Do not reset or submit another consultation just to access this inbox.

## Deployment

- `scripts/run_live_frontend.py` supplies the canonical public inbox URL. Intentional fixture builds with no `NEXT_PUBLIC_SPECIALIST_INBOX_URL` retain local `/hcp` behavior.
- `python scripts/build_hcp_frontend.py` exports only the existing HCP page and shared presentation dependencies to ignored `work/hcp-export/out`. Copy its contents to the existing VPS deployment's `deploy/runtime/hcp`. Directories must be readable/traversable by Nginx (755) and static files readable (644).
- The existing Specialist container gets `HCP_STAFF_TOKEN` from private `deploy/runtime/.env`. Provision it securely with the same value as the originating CarePath backend's existing `STAFF_TOKEN`. Never put it in a public variable, browser bundle, command argument, or source file.
- `deploy/Dockerfile.hcp` overlays only the three necessary Specialist Python modules on the existing `carepath-agents:local` image. That base image must already exist (on a fresh deployment, build the base Advocate image first). The existing database is reused; no migration is required.
- Back up the existing deployment configuration privately. Build only `specialist`; install `deploy/nginx/agents.conf` in the existing runtime Nginx directory; validate with `docker compose --env-file deploy/runtime/.env -f deploy/compose.yaml run --rm --no-deps nginx nginx -t`. Restart only Specialist and Nginx with `--no-deps`; require Specialist health before Nginx restart. The Nginx service mounts the exported HCP files. Leave Advocate, PostgreSQL, TLS files, and DNS unchanged.
- Nginx adds `/hcp`, `/hcp/_next/`, and `/hcp/api/`. Its existing catch-all agent API and well-known metadata routing remains intact. No extra frontend server or agent is deployed.
- Restart the originating CarePath backend for the authenticated handoff endpoint and rebuild its frontend for the Network link. Preserve its configured origins and private environment.

The single-use ticket cache follows the existing single-worker Specialist deployment. Restarting it expires outstanding handoffs; the presenter can simply reopen from Network. Do not run multiple Specialist workers without replacing that cache with a shared replay store.

## Verification

Focused tests: `pytest backend/tests/test_hcp.py backend/tests/test_network.py -q` and `node --test frontend/tests/specialist-inbox.test.cjs`. Actions are tested against isolated fixtures; browser action tests must mock requests. For a pending live consultation, verify only sign-in, GET/display, enabled Acknowledge, disabled Submit, valid HTTPS, unchanged receipt/status, and unchanged agent metadata. Stop before either live action.
