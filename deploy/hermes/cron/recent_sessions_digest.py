#!/usr/bin/env python3
"""Emit a compact digest of recent Hermes sessions for self-evolution cron jobs.

The session miner only needs a shortlist of promising recent sessions; asking the
LLM to reason over the entire state database is slow and often stalls on the very
first API call. This helper limits the candidate pool to a small, deterministic
set of non-cron sessions with enough activity to be worth reviewing.
"""

from __future__ import annotations

import os
import sqlite3
import textwrap
from datetime import datetime, timezone
from pathlib import Path


MAX_SESSIONS = 8
SNIPPET_LIMIT = 180


def _state_db_path() -> Path:
    hermes_home = Path(os.environ.get("HERMES_HOME", "~/.hermes")).expanduser()
    return hermes_home / "state.db"


def _clean(text: str | None) -> str:
    if not text:
        return ""
    collapsed = " ".join(str(text).split())
    if len(collapsed) <= SNIPPET_LIMIT:
        return collapsed
    return collapsed[: SNIPPET_LIMIT - 3].rstrip() + "..."


def _fmt_ts(value: float | None) -> str:
    if not value:
        return "unknown"
    return datetime.fromtimestamp(value, tz=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")


def main() -> int:
    db_path = _state_db_path()
    if not db_path.exists():
        print(f"State database not found: {db_path}")
        return 0

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    rows = conn.execute(
        """
        SELECT
            id,
            source,
            model,
            title,
            started_at,
            message_count,
            tool_call_count
        FROM sessions
        WHERE source != 'cron'
          AND COALESCE(message_count, 0) >= 4
        ORDER BY started_at DESC
        LIMIT ?
        """,
        (MAX_SESSIONS,),
    ).fetchall()

    total_recent = conn.execute(
        """
        SELECT COUNT(*)
        FROM sessions
        WHERE source != 'cron'
          AND started_at >= strftime('%s', 'now', '-7 day')
        """
    ).fetchone()[0]

    print("# Recent Session Digest")
    print()
    print(f"- state_db: {db_path}")
    print(f"- recent_non_cron_sessions_last_7d: {total_recent}")
    print(f"- shortlisted_sessions: {len(rows)}")
    print("- selection_rule: most recent non-cron sessions with at least 4 messages")
    print()

    if not rows:
        print("No recent sessions matched the shortlist rule.")
        return 0

    for idx, row in enumerate(rows, start=1):
        last_user = conn.execute(
            """
            SELECT content
            FROM messages
            WHERE session_id = ? AND role = 'user' AND content IS NOT NULL
            ORDER BY timestamp DESC, id DESC
            LIMIT 1
            """,
            (row["id"],),
        ).fetchone()
        last_assistant = conn.execute(
            """
            SELECT content
            FROM messages
            WHERE session_id = ? AND role = 'assistant' AND content IS NOT NULL
            ORDER BY timestamp DESC, id DESC
            LIMIT 1
            """,
            (row["id"],),
        ).fetchone()

        print(f"## Session {idx}")
        print(f"- id: {row['id']}")
        print(f"- started_at: {_fmt_ts(row['started_at'])}")
        print(f"- source: {row['source']}")
        print(f"- model: {row['model'] or 'unknown'}")
        print(f"- title: {_clean(row['title']) or '(untitled)'}")
        print(f"- message_count: {row['message_count'] or 0}")
        print(f"- tool_call_count: {row['tool_call_count'] or 0}")
        print(f"- last_user: {_clean(last_user['content'] if last_user else '') or '(none)'}")
        print(
            f"- last_assistant: "
            f"{_clean(last_assistant['content'] if last_assistant else '') or '(none)'}"
        )
        print()

    print(
        textwrap.dedent(
            """
            ## Review Guidance
            - Use this shortlist as the only candidate pool unless it is empty.
            - Prefer sessions with multiple tool calls and clear success criteria.
            - If you need deeper inspection, query at most two sessions using distinctive
              title or last_user phrases from the shortlist above.
            """
        ).strip()
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
