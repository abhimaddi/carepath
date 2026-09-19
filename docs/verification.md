# Verification handoff

The real Hosted Medplum → public authenticated webhook → PostgreSQL Journey Engine → SSE → two patient browsers path passed on September 19, 2026. Both browsers showed clinician evaluation at the same revision with no refresh. The latest measured latency was 3.081 seconds, so the under-three-second target remains open.

Live bloodwork → explicit CT → final imaging report also passed through Medplum webhooks, with order/report/consultation guardrails intact.

See `docs/live-infrastructure.md` for exact scope, regression checks, runtime configuration, sanitized evidence and remaining deployment/ANS requirements. Older fixture results do not substitute for these live results. ANS credentials and registrations remain unavailable; ANS stays disabled.
