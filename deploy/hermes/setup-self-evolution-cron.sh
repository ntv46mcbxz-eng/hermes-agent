#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
COMPOSE_CMD=(docker compose -f "$ROOT_DIR/docker-compose.yml")
SESSION_MINER_PROVIDER="${SELF_EVOLUTION_PROVIDER:-alibaba}"
SESSION_MINER_MODEL="${SELF_EVOLUTION_MODEL:-qwen3.6-plus}"
SESSION_MINER_BASE_URL="${SELF_EVOLUTION_BASE_URL:-}"
SESSION_MINER_SCRIPT="recent_sessions_digest.py"

create_job() {
  local schedule="$1"
  local name="$2"
  local prompt="$3"
  shift 3

  local output
  output="$("${COMPOSE_CMD[@]}" exec -T hermes hermes cron create "$schedule" "$prompt" --name "$name" "$@")"
  printf '%s\n' "$output"
  printf '%s\n' "$output" | awk '/Created job:/ {print $3; exit}'
}

pause_job() {
  local job_id="$1"
  "${COMPOSE_CMD[@]}" exec -T hermes hermes cron pause "$job_id" >/dev/null
}

SESSION_MINER_PROMPT="Review recent Hermes sessions and identify at most one repeated successful workflow that is specific enough to become a reusable skill. If and only if the evidence is strong, draft exactly one candidate markdown skill in /opt/data/skills/experimental/ using the template in /opt/data/skills/templates/learned-skill-template.md and follow /opt/data/skills/policies/SKILL_GOVERNANCE.md. If there is no strong candidate, write a short dated report under /opt/data/plans/ explaining why no skill was proposed. Do not edit /opt/data/skills/core or /opt/data/skills/learned."
SESSION_MINER_PROMPT="Review the shortlisted recent sessions from the script output and identify at most one repeated successful workflow that is specific enough to become a reusable skill. Treat the shortlist as the full candidate pool unless it is empty. If you need deeper confirmation, inspect at most two sessions using distinctive title or last-user phrases from the shortlist. If and only if the evidence is strong, draft exactly one candidate markdown skill in /opt/data/skills/experimental/ using the template in /opt/data/skills/templates/learned-skill-template.md and follow /opt/data/skills/policies/SKILL_GOVERNANCE.md. If there is no strong candidate, write a short dated report under /opt/data/plans/ explaining why no skill was proposed. Do not edit /opt/data/skills/core or /opt/data/skills/learned."
WEEKLY_REVIEW_PROMPT="Review the skills in /opt/data/skills/experimental/. Write a dated markdown report under /opt/data/plans/ that lists duplicates, risky instructions, missing metadata, and promotion candidates. Follow /opt/data/skills/policies/SKILL_GOVERNANCE.md. Do not promote, delete, or modify any skill automatically."

echo "Syncing session miner helper script into /opt/data/scripts/ ..."
"${COMPOSE_CMD[@]}" exec -T hermes sh -lc "mkdir -p /opt/data/scripts && cp /opt/hermes/deploy/hermes/cron/${SESSION_MINER_SCRIPT} /opt/data/scripts/${SESSION_MINER_SCRIPT} && chmod 755 /opt/data/scripts/${SESSION_MINER_SCRIPT}"

session_miner_args=(
  --script "$SESSION_MINER_SCRIPT"
  --provider "$SESSION_MINER_PROVIDER"
  --model "$SESSION_MINER_MODEL"
)
if [[ -n "$SESSION_MINER_BASE_URL" ]]; then
  session_miner_args+=(--base-url "$SESSION_MINER_BASE_URL")
fi

session_miner_id="$(create_job "every 24h" "skills-session-miner" "$SESSION_MINER_PROMPT" "${session_miner_args[@]}" | tail -n 1)"
pause_job "$session_miner_id"
echo "Paused job: $session_miner_id (skills-session-miner)"

weekly_review_id="$(create_job "0 9 * * 1" "skills-weekly-review" "$WEEKLY_REVIEW_PROMPT" | tail -n 1)"
pause_job "$weekly_review_id"
echo "Paused job: $weekly_review_id (skills-weekly-review)"

echo
"${COMPOSE_CMD[@]}" exec -T hermes hermes cron list --all
