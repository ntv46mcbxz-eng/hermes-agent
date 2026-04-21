#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
COMPOSE_CMD=(docker compose -f "$ROOT_DIR/docker-compose.yml")

echo "== docker compose ps =="
"${COMPOSE_CMD[@]}" ps

echo
echo "== waiting for console =="
for _ in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:3001/health >/dev/null; then
    break
  fi
  sleep 2
done
curl --fail --silent http://127.0.0.1:3001/health

echo
echo
echo "== console overview =="
curl --fail --silent http://127.0.0.1:3001/api/overview

echo
echo
echo "== waiting for Open WebUI =="
for _ in $(seq 1 45); do
  if curl --fail --silent --head http://127.0.0.1:3000 >/dev/null; then
    break
  fi
  sleep 2
done
curl --fail --silent --head http://127.0.0.1:3000
