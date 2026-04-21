#!/bin/bash
set -euo pipefail

HERMES_HOME="${HERMES_HOME:-/opt/data}"
INSTALL_DIR="${INSTALL_DIR:-/opt/hermes}"
DEPLOY_DIR="$INSTALL_DIR/deploy/hermes"
SKILLS_DIR="$HERMES_HOME/skills"

mkdir -p \
  "$SKILLS_DIR/core" \
  "$SKILLS_DIR/experimental" \
  "$SKILLS_DIR/learned" \
  "$SKILLS_DIR/deprecated" \
  "$SKILLS_DIR/policies" \
  "$SKILLS_DIR/templates"

copy_if_missing() {
  local src="$1"
  local dest="$2"
  if [ -f "$src" ] && [ ! -f "$dest" ]; then
    cp "$src" "$dest"
  fi
}

copy_if_missing "$DEPLOY_DIR/skills/README.md" "$SKILLS_DIR/README.md"
copy_if_missing "$DEPLOY_DIR/skills/policies/SKILL_GOVERNANCE.md" "$SKILLS_DIR/policies/SKILL_GOVERNANCE.md"
copy_if_missing "$DEPLOY_DIR/skills/policies/SKILL_REVIEW_CHECKLIST.md" "$SKILLS_DIR/policies/SKILL_REVIEW_CHECKLIST.md"
copy_if_missing "$DEPLOY_DIR/skills/templates/learned-skill-template.md" "$SKILLS_DIR/templates/learned-skill-template.md"
