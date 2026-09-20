#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose --env-file deploy/runtime/.env -f deploy/compose.yaml)
case "${1:-}" in
  bootstrap)
    mkdir -p deploy/runtime/{nginx,acme,tls,letsencrypt}
    if [[ -f deploy/runtime/nginx/agents.conf ]]; then
      echo 'An ingress configuration already exists; refusing to replace it with bootstrap HTTP.' >&2
      exit 1
    fi
    cp deploy/nginx/bootstrap.conf deploy/runtime/nginx/agents.conf
    "${compose[@]}" up -d --build nginx
    ;;
  certificates)
    account=(--register-unsafely-without-email)
    if [[ -n "${ACME_EMAIL:-}" ]]; then account=(--email "$ACME_EMAIL"); fi
    for host in advocate.trycarepath.us specialist.trycarepath.us; do
      "${compose[@]}" run --rm certbot certonly --webroot -w /var/www/acme \
        --non-interactive --agree-tos "${account[@]}" -d "$host"
    done
    for agent in advocate specialist; do
      dest="deploy/runtime/tls/$agent"
      if [[ -e "$dest/fullchain.pem" || -e "$dest/privkey.pem" ]]; then
        echo 'Existing TLS material preserved; install renewed certificates explicitly.' >&2
        exit 1
      fi
      mkdir -p "$dest"
      ln -s "../../letsencrypt/live/$agent.trycarepath.us/fullchain.pem" "$dest/fullchain.pem"
      ln -s "../../letsencrypt/live/$agent.trycarepath.us/privkey.pem" "$dest/privkey.pem"
    done
    ;;
  https)
    for agent in advocate specialist; do
      test -s "deploy/runtime/tls/$agent/fullchain.pem"
      test -s "deploy/runtime/tls/$agent/privkey.pem"
    done
    # Validate a candidate config without replacing the running HTTP configuration.
    "${compose[@]}" run --rm --no-deps \
      -v "$PWD/deploy/nginx/agents.conf:/etc/nginx/conf.d/agents.conf:ro" nginx nginx -t
    cp deploy/nginx/agents.conf deploy/runtime/nginx/agents.conf
    "${compose[@]}" exec nginx nginx -t
    "${compose[@]}" exec nginx nginx -s reload
    ;;
  reload-tls)
    "${compose[@]}" exec nginx nginx -t
    "${compose[@]}" exec nginx nginx -s reload
    ;;
  status)
    "${compose[@]}" ps
    ;;
  *)
    echo 'Usage: deploy/manage.sh bootstrap|certificates|https|reload-tls|status' >&2
    exit 2
    ;;
esac
