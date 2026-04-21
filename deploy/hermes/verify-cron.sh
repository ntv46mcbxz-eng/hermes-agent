#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
COMPOSE_CMD=(docker compose -f "$ROOT_DIR/docker-compose.yml")

output="$("${COMPOSE_CMD[@]}" exec -T hermes hermes cron create "every 30m" "Reply with exactly: CRON_PIPELINE_OK" --name "cron-pipeline-check")"
printf '%s\n' "$output"
job_id="$(printf '%s\n' "$output" | awk '/Created job:/ {print $3; exit}')"

if [ -z "$job_id" ]; then
  echo "Failed to parse job id" >&2
  exit 1
fi

"${COMPOSE_CMD[@]}" exec -T hermes hermes cron run "$job_id"
"${COMPOSE_CMD[@]}" exec -T hermes hermes cron tick

proof="$("${COMPOSE_CMD[@]}" exec -T hermes sh -lc "python - '$job_id' <<'PY'
import json
import sys
from pathlib import Path

job_id = sys.argv[1]
jobs = json.loads(Path('/opt/data/cron/jobs.json').read_text()).get('jobs', [])
for job in jobs:
    if job.get('id') == job_id:
        print(job.get('last_status') or '')
        print(job.get('last_run_at') or '')
        break
else:
    raise SystemExit(2)
PY")"

last_status="$(printf '%s\n' "$proof" | sed -n '1p')"
last_run_at="$(printf '%s\n' "$proof" | sed -n '2p')"

if [ "$last_status" != "ok" ] || [ -z "$last_run_at" ]; then
  echo "Cron pipeline verification failed for job $job_id" >&2
  "${COMPOSE_CMD[@]}" exec -T hermes hermes cron list --all >&2
  exit 1
fi

echo "Verified cron execution for job $job_id at $last_run_at"
"${COMPOSE_CMD[@]}" exec -T hermes hermes cron remove "$job_id" >/dev/null
