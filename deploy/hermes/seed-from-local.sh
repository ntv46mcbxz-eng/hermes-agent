#!/bin/bash
set -euo pipefail

SOURCE_HERMES_HOME="${SOURCE_HERMES_HOME:-$HOME/.hermes}"
SEED_DIR="$(cd "$(dirname "$0")" && pwd)/seed"

mkdir -p "$SEED_DIR"

copy_if_exists() {
  local name="$1"
  if [ -f "$SOURCE_HERMES_HOME/$name" ]; then
    cp "$SOURCE_HERMES_HOME/$name" "$SEED_DIR/$name"
    echo "Seeded $name"
  else
    echo "Skipped $name (not found in $SOURCE_HERMES_HOME)"
  fi
}

copy_if_exists "auth.json"
copy_if_exists "config.yaml"
copy_if_exists "SOUL.md"
copy_if_exists ".env"

echo "Seed directory ready at: $SEED_DIR"
