#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
COMPOSE_CMD=(docker compose -f "$ROOT_DIR/docker-compose.yml")

echo "== docker compose ps =="
"${COMPOSE_CMD[@]}" ps

echo
echo "== hermes doctor =="
"${COMPOSE_CMD[@]}" exec -T hermes hermes doctor

echo
echo "== hermes status =="
"${COMPOSE_CMD[@]}" exec -T hermes hermes status
echo "Note: in Docker mode, 'Gateway Service: stopped' is expected here."
echo "      Hermes gateway is running as PID 1 in the container, not as a host service."

echo
echo "== live chat check =="
"${COMPOSE_CMD[@]}" exec -T hermes hermes chat -q "Reply with exactly: DEPLOYMENT_OK"

echo
echo "== cron jobs =="
"${COMPOSE_CMD[@]}" exec -T hermes hermes cron list --all

echo
echo "== cron pipeline verification =="
"$ROOT_DIR/deploy/hermes/verify-cron.sh"

echo
echo "== browser stack verification =="
"$ROOT_DIR/deploy/hermes/verify-browser-stack.sh"
