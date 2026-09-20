# Public ANS-agent deployment

Status: deployed on the authorized Vultr Ubuntu server at 45.76.248.187 under /opt/carepath. Both canonical root and metadata URLs passed public HTTPS checks on September 19, 2026. Nginx presents separate Let's Encrypt certificates, expiring December 18, 2026. ANS registration has not been started.

The services and PostgreSQL are healthy. External HTTPS probes and container-to-public-hostname probes passed. UFW allows TCP 80/443 while retaining existing SSH rules; the renewal service also completed successfully. The machine-to-machine Advocate route authenticates and reads the deployment database. The VPS currently has no Medplum credentials or projected visits, so WORKER_ENABLED remains false; an authenticated request for an unknown encounter correctly returns 404. No local SSH/CSR private keys or existing Medplum secrets were transferred. Database/service secrets and HTTPS private keys were generated directly on the VPS.

## Method

Use a Linux server with a stable public IPv4 address, Docker Engine and Compose v2. Run the Advocate (`app.main:app`), Specialist (`app.specialist:service`), PostgreSQL, and Nginx using `deploy/compose.yaml`. Only Nginx publishes host ports 80/443. PostgreSQL and Python services remain on the internal Docker network. The single Advocate process runs the Journey Engine worker. The two services share the production database.

Nginx terminates TLS directly using separate certificate/key files per hostname. Its `proxy_pass` directives have no URI suffix, preserving the original request path and query. SSE buffering is disabled on Advocate. Do not put an HTTPS-terminating CDN in front unless its presented certificates are the ones registered with ANS.

This deployment does not host the Next.js frontend. Its planned frontend origin remains https://app.trycarepath.us. For this two-host deployment, PUBLIC_API_ORIGIN and PUBLIC_WEBHOOK_URL use the actual Advocate hostname. A future api.trycarepath.us alias can be deployed separately.

## DNS

At Porkbun, replace the existing parking CNAMEs with two A records:

| Type | Name | Address |
| --- | --- | --- |
| A | advocate | 45.76.248.187 |
| A | specialist | 45.76.248.187 |

Both A records have been verified publicly. Keep them pointed at the server, and remove conflicting exact-name parking CNAMEs. Do not add AAAA records unless this server has working public IPv6 ingress. Allow inbound TCP 80/443 and restricted administrative SSH. The agent URLs must not redirect to a tunnel-provider hostname.

## Private configuration

For future deployments where credential transfer is authorized, run from the repository root in a Python environment with python-dotenv installed:

```sh
.venv/bin/python deploy/prepare_env.py --source .env.local
```

This creates `deploy/runtime/.env` with mode 0600, preserves the Medplum configuration, generates independent production secrets and creates a database URL pointing at the Compose `postgres` service. It refuses to overwrite existing deployment configuration. Transfer this file privately to the same path on the server; never add it to Git or print `docker compose config` with real secrets loaded.

Exact variables required in this file:

- POSTGRES_PASSWORD
- DATABASE_URL
- MEDPLUM_BASE_URL
- MEDPLUM_PROJECT_ID
- MEDPLUM_CLIENT_ID
- MEDPLUM_CLIENT_SECRET
- ADVOCATE_SERVICE_TOKEN
- SPECIALIST_SERVICE_TOKEN
- STAFF_TOKEN
- SESSION_SECRET
- WEBHOOK_SECRET

Compose sets these public values explicitly:

```text
PUBLIC_APP_ORIGIN=https://app.trycarepath.us
PUBLIC_API_ORIGIN=https://advocate.trycarepath.us
PUBLIC_WEBHOOK_URL=https://advocate.trycarepath.us/api/v1/webhooks/fhir
ADVOCATE_HOST=advocate.trycarepath.us
SPECIALIST_HOST=specialist.trycarepath.us
ANS_MODE=disabled
ANS_EXECUTABLE=/usr/local/bin/ansbridge
```

The Advocate uses WORKER_ENABLED from the deployment env file, defaulting to false. Enable it only after Medplum is configured. Specialist and migration containers have WORKER_ENABLED=false. ANS credentials are deliberately unnecessary for this preregistration deployment.

## Bootstrap public HTTPS

On the server, with the repository and private configuration installed and DNS pointing to it:

```sh
./deploy/manage.sh bootstrap
```

This builds the image, starts PostgreSQL, applies migrations, starts both services, and exposes only the HTTP ACME challenge directory until certificates are installed. The Docker image built successfully on Vultr, migrations completed, and Nginx configuration passed runtime validation.

Optionally set ACME_EMAIL to an email address you control, then run (without it, Certbot creates an account without contact email):

```sh
./deploy/manage.sh certificates
./deploy/manage.sh https
./deploy/manage.sh status
```

Certbot obtains separate public HTTPS certificates for the real hostnames. Keys remain in Certbot's server-local storage; Nginx accesses them through symlinks rather than making additional key copies. Nginx validates the HTTPS config before reloading. No ANS registration occurs in these scripts.

The VPS has carepath-certificate-renewal.timer enabled to check renewal twice daily, with randomized delay. It runs deploy/renew-certificates.sh and reloads Nginx; symlinks pick up renewed certificates without copying keys. If ANS-issued certificates have replaced them, use the ANS certificate renewal lifecycle instead; do not silently swap back to a different certificate.

## Public acceptance gate

From outside the server:

```sh
.venv/bin/python scripts/verify_public_agents.py
```

This checks public HTTPS, both root and metadata responses, HTTP-API identity/capability metadata, and 401 rejection on unauthenticated POSTs. It does not submit consultation requests. To additionally prove that the deployed leaf certificates match the installed files, run with `--certificate-dir deploy/runtime/tls` from an environment with those public certificate files. It prints certificate fingerprints, never keys or credentials.

To fully test a successful authorized Advocate snapshot read, first provision Medplum credentials on the VPS, enable its worker, then create a fresh synthetic visit in this deployment after configuring Medplum webhooks, obtain its encounter token through the authorized staff flow, and call the API contract below. Existing localhost database encounter IDs are not automatically migrated to this production database. Do not repoint the currently working Medplum subscriptions until this deployed backend is healthy and ready for a fresh run.

## Advocate machine API

POST https://advocate.trycarepath.us/v1/journey-status

- Authorization: Bearer using ADVOCATE_SERVICE_TOKEN.
- JSON fields: `encounter_id` and `encounter_token`.
- `encounter_token` is the signed, expiring, encounter-scoped token from the authorized staff patient-link flow. It is additionally required even for a valid service credential.
- Returns the patient-safe committed Journey Engine snapshot. It has no FHIR write capability and does not trigger reconciliation or clinical actions.
- Invalid service or encounter authorization: 401; archived/missing encounter: 404; snapshot not ready: 503.

The Specialist API remains POST /v1/consultations and GET /v1/consultations/{receipt}. Register its base URL; the existing adapter appends these paths.

## Registration values — public reachability gate passed; registration not started

| Agent | agentUrl | metaDataUrl | Protocol | Function ID |
| --- | --- | --- | --- | --- |
| CarePath Advocate | https://advocate.trycarepath.us | https://advocate.trycarepath.us/.well-known/agent-card.json | HTTP-API | journey_status |
| CarePath Specialist | https://specialist.trycarepath.us | https://specialist.trycarepath.us/.well-known/agent-card.json | HTTP-API | specialist_consultation |

Generating CSRs does not install a public server certificate. Once registration is authorized and ANS issues server certificates, install each corresponding full chain and matching private key as:

```text
deploy/runtime/tls/advocate/fullchain.pem
deploy/runtime/tls/advocate/privkey.pem
deploy/runtime/tls/specialist/fullchain.pem
deploy/runtime/tls/specialist/privkey.pem
```

Reload with `./deploy/manage.sh reload-tls` and verify the public fingerprints again. Identity certificates are distinct from HTTPS server certificates. Keep all private keys and CSRs out of Git. Retain ANS_MODE=disabled until real registration, certificate presentation, and SDK verification have passed.
