#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Only renew/reload the bootstrap certificates while Nginx still points at them.
# ANS-managed server certificates require their own renewal lifecycle.
for agent in advocate specialist; do
  for file in fullchain.pem privkey.pem; do
    expected="../../letsencrypt/live/$agent.trycarepath.us/$file"
    if [[ "$(readlink "deploy/runtime/tls/$agent/$file" || true)" != "$expected" ]]; then
      echo 'Bootstrap renewal skipped: TLS material is managed separately.'
      exit 0
    fi
  done
done
compose=(docker compose --env-file deploy/runtime/.env -f deploy/compose.yaml)
"${compose[@]}" run --rm certbot renew --quiet
"${compose[@]}" exec -T nginx nginx -t
"${compose[@]}" exec -T nginx nginx -s reload
