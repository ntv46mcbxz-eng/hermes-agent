"""Thread storage implementation.

Provides atomic CRUD operations for threads, messages, events, channel bindings,
and task projections.
"""

import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from hermes_constants import get_hermes_home

logger = logging.getLogger(__name__)


class ThreadStore:
    """Persistent storage for thread entities."""
    
    SCHEMA_VERSION = 2
    
    SCHEMA_SQL = """
    CREATE TABLE IF NOT EXISTS schema_version (
        version INTEGER NOT NULL
    );
    
    CREATE TABLE IF NOT EXISTS threads (
        thread_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL,
        primary_task_id TEXT,
        active_channel_refs TEXT DEFAULT '[]'
    );
    
    CREATE TABLE IF NOT EXISTS messages (
        message_id INTEGER PRIMARY KEY AUTOINCREMENT,
        thread_id TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
        channel TEXT NOT NULL,
        role TEXT NOT NULL,
        author_ref TEXT,
        content TEXT,
        created_at REAL NOT NULL
    );
    
    CREATE TABLE IF NOT EXISTS events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        thread_id TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
        task_id TEXT,
        run_id TEXT,
        event_type TEXT NOT NULL,
        payload TEXT NOT NULL,  -- JSON
        created_at REAL NOT NULL
    );
    
    CREATE TABLE IF NOT EXISTS channel_bindings (
        binding_id INTEGER PRIMARY KEY AUTOINCREMENT,
        thread_id TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
        channel TEXT NOT NULL,
        external_chat_id TEXT NOT NULL,
        external_user_id TEXT NOT NULL,
        state TEXT DEFAULT 'active',
        created_at REAL NOT NULL,
        UNIQUE(channel, external_chat_id, external_user_id)
    );
    
    CREATE TABLE IF NOT EXISTS task_snapshots (
        thread_id TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
        task_id TEXT NOT NULL,
        snapshot TEXT NOT NULL,  -- JSON
        updated_at REAL NOT NULL,
        PRIMARY KEY (thread_id, task_id)
    );

    CREATE TABLE IF NOT EXISTS thread_deliveries (
        delivery_id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id INTEGER NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
        binding_id INTEGER NOT NULL REFERENCES channel_bindings(binding_id) ON DELETE CASCADE,
        state TEXT NOT NULL DEFAULT 'pending',
        attempts INTEGER NOT NULL DEFAULT 0,
        last_error TEXT,
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL,
        UNIQUE(event_id, binding_id)
    );
    
    CREATE INDEX IF NOT EXISTS idx_threads_status ON threads(status);
    CREATE INDEX IF NOT EXISTS idx_threads_updated ON threads(updated_at DESC);
    CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages(thread_id, created_at);
    CREATE INDEX IF NOT EXISTS idx_events_thread ON events(thread_id, created_at);
    CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id);
    CREATE INDEX IF NOT EXISTS idx_bindings_thread ON channel_bindings(thread_id);
    CREATE INDEX IF NOT EXISTS idx_bindings_external ON channel_bindings(channel, external_chat_id, external_user_id);
    CREATE INDEX IF NOT EXISTS idx_deliveries_event ON thread_deliveries(event_id);
    CREATE INDEX IF NOT EXISTS idx_deliveries_binding ON thread_deliveries(binding_id);
    """
    
    def __init__(self, db_path: Optional[Union[str, Path]] = None):
        if db_path is None:
            db_path = get_hermes_home() / "threads.db"
        self.db_path = Path(db_path)
        self._init_db()
    
    def _init_db(self):
        """Initialize database schema."""
        with self._get_connection() as conn:
            conn.executescript(self.SCHEMA_SQL)
            # Ensure schema version is set
            conn.execute("INSERT OR IGNORE INTO schema_version (version) VALUES (?)", 
                        (self.SCHEMA_VERSION,))
            conn.commit()
    
    def _get_connection(self) -> sqlite3.Connection:
        """Get a database connection."""
        conn = sqlite3.connect(self.db_path)
        # Enable foreign keys
        conn.execute("PRAGMA foreign_keys = ON")
        # Enable WAL mode for better concurrency
        conn.execute("PRAGMA journal_mode = WAL")
        return conn
    
    @staticmethod
    def _generate_id(prefix: str = "thread") -> str:
        """Generate a unique ID."""
        import random
        import string
        suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=12))
        return f"{prefix}_{suffix}"
    
    def create_thread(self, title: str, status: str = "active", **kwargs) -> Dict[str, Any]:
        """Create a new thread."""
        thread_id = self._generate_id("thread")
        created_at = updated_at = time.time()
        active_channel_refs = json.dumps(kwargs.get("active_channel_refs", []))
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO threads 
                (thread_id, title, status, created_at, updated_at, primary_task_id, active_channel_refs)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (thread_id, title, status, created_at, updated_at, 
                 kwargs.get("primary_task_id"), active_channel_refs)
            )
            conn.commit()
        
        return {
            "thread_id": thread_id,
            "title": title,
            "status": status,
            "created_at": created_at,
            "updated_at": updated_at,
            "primary_task_id": kwargs.get("primary_task_id"),
            "active_channel_refs": json.loads(active_channel_refs)
        }
    
    def get_thread(self, thread_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a thread by ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT thread_id, title, status, created_at, updated_at, primary_task_id, active_channel_refs FROM threads WHERE thread_id = ?",
                (thread_id,)
            )
            row = cursor.fetchone()
            if not row:
                return None
            return {
                "thread_id": row[0],
                "title": row[1],
                "status": row[2],
                "created_at": row[3],
                "updated_at": row[4],
                "primary_task_id": row[5],
                "active_channel_refs": json.loads(row[6]) if row[6] else []
            }

    def list_threads(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        status: Optional[str] = None,
        channel: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """List threads ordered by recent activity."""
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("t.status = ?")
            params.append(status)
        if channel:
            clauses.append(
                "EXISTS (SELECT 1 FROM channel_bindings cb WHERE cb.thread_id = t.thread_id AND cb.channel = ? AND cb.state = 'active')"
            )
            params.append(channel)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT t.thread_id, t.title, t.status, t.created_at, t.updated_at, t.primary_task_id, t.active_channel_refs
            FROM threads t
            {where_sql}
            ORDER BY t.updated_at DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, tuple(params))
            rows = cursor.fetchall()
        return [
            {
                "thread_id": row[0],
                "title": row[1],
                "status": row[2],
                "created_at": row[3],
                "updated_at": row[4],
                "primary_task_id": row[5],
                "active_channel_refs": json.loads(row[6]) if row[6] else [],
            }
            for row in rows
        ]
    
    def append_message(self, thread_id: str, channel: str, role: str, 
                      author_ref: str, content: str) -> Dict[str, Any]:
        """Append a message to a thread."""
        created_at = time.time()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO messages (thread_id, channel, role, author_ref, content, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (thread_id, channel, role, author_ref, content, created_at)
            )
            message_id = cursor.lastrowid
            # Update thread's updated_at
            cursor.execute(
                "UPDATE threads SET updated_at = ? WHERE thread_id = ?",
                (created_at, thread_id)
            )
            conn.commit()
        
        return {
            "message_id": message_id,
            "thread_id": thread_id,
            "channel": channel,
            "role": role,
            "author_ref": author_ref,
            "content": content,
            "created_at": created_at
        }
    
    def get_thread_messages(self, thread_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        """Get messages for a thread."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT message_id, thread_id, channel, role, author_ref, content, created_at
                FROM messages 
                WHERE thread_id = ?
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (thread_id, limit)
            )
            rows = cursor.fetchall()
            return [
                {
                    "message_id": row[0],
                    "thread_id": row[1],
                    "channel": row[2],
                    "role": row[3],
                    "author_ref": row[4],
                    "content": row[5],
                    "created_at": row[6]
                }
                for row in rows
            ]
    
    def append_event(self, thread_id: str, event_type: str, payload: Dict[str, Any],
                    task_id: Optional[str] = None, run_id: Optional[str] = None) -> Dict[str, Any]:
        """Append an event to a thread."""
        created_at = time.time()
        payload_json = json.dumps(payload)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO events (thread_id, task_id, run_id, event_type, payload, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (thread_id, task_id, run_id, event_type, payload_json, created_at)
            )
            event_id = cursor.lastrowid
            # Update thread's updated_at
            cursor.execute(
                "UPDATE threads SET updated_at = ? WHERE thread_id = ?",
                (created_at, thread_id)
            )
            conn.commit()
        
        return {
            "event_id": event_id,
            "thread_id": thread_id,
            "task_id": task_id,
            "run_id": run_id,
            "event_type": event_type,
            "payload": payload,
            "created_at": created_at
        }
    
    def get_thread_events(self, thread_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        """Get events for a thread."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT event_id, thread_id, task_id, run_id, event_type, payload, created_at
                FROM events 
                WHERE thread_id = ?
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (thread_id, limit)
            )
            rows = cursor.fetchall()
            return [
                {
                    "event_id": row[0],
                    "thread_id": row[1],
                    "task_id": row[2],
                    "run_id": row[3],
                    "event_type": row[4],
                    "payload": json.loads(row[5]),
                    "created_at": row[6]
                }
                for row in rows
            ]
    
    def bind_channel(self, thread_id: str, channel: str, 
                    external_chat_id: str, external_user_id: str) -> Dict[str, Any]:
        """Bind a channel to a thread."""
        created_at = time.time()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO channel_bindings (thread_id, channel, external_chat_id, external_user_id, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(channel, external_chat_id, external_user_id) DO UPDATE SET
                    thread_id = excluded.thread_id,
                    state = 'active'
                """,
                (thread_id, channel, external_chat_id, external_user_id, created_at)
            )
            cursor.execute(
                """
                SELECT binding_id, created_at FROM channel_bindings
                WHERE channel = ? AND external_chat_id = ? AND external_user_id = ?
                """,
                (channel, external_chat_id, external_user_id),
            )
            row = cursor.fetchone()
            binding_id = row[0] if row else cursor.lastrowid
            binding_created_at = row[1] if row else created_at
            self._refresh_active_channel_refs(cursor, thread_id)
            conn.commit()
        
        return {
            "binding_id": binding_id,
            "thread_id": thread_id,
            "channel": channel,
            "external_chat_id": external_chat_id,
            "external_user_id": external_user_id,
            "state": "active",
            "created_at": binding_created_at,
        }

    def _refresh_active_channel_refs(self, cursor: sqlite3.Cursor, thread_id: str) -> None:
        cursor.execute(
            """
            SELECT channel, external_chat_id, external_user_id
            FROM channel_bindings
            WHERE thread_id = ? AND state = 'active'
            ORDER BY created_at ASC
            """,
            (thread_id,),
        )
        refs = [
            {
                "channel": row[0],
                "external_chat_id": row[1],
                "external_user_id": row[2],
            }
            for row in cursor.fetchall()
        ]
        cursor.execute(
            "UPDATE threads SET active_channel_refs = ? WHERE thread_id = ?",
            (json.dumps(refs), thread_id),
        )
    
    def get_channel_bindings(self, thread_id: str, channel: Optional[str] = None) -> List[Dict[str, Any]]:
        """Get channel bindings for a thread."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if channel:
                cursor.execute(
                    """
                    SELECT binding_id, thread_id, channel, external_chat_id, external_user_id, state, created_at
                    FROM channel_bindings 
                    WHERE thread_id = ? AND channel = ?
                    ORDER BY created_at ASC
                    """,
                    (thread_id, channel)
                )
            else:
                cursor.execute(
                    """
                    SELECT binding_id, thread_id, channel, external_chat_id, external_user_id, state, created_at
                    FROM channel_bindings 
                    WHERE thread_id = ?
                    ORDER BY created_at ASC
                    """,
                    (thread_id,)
                )
            rows = cursor.fetchall()
            return [
                {
                    "binding_id": row[0],
                    "thread_id": row[1],
                    "channel": row[2],
                    "external_chat_id": row[3],
                    "external_user_id": row[4],
                    "state": row[5],
                    "created_at": row[6]
                }
                for row in rows
            ]
    
    def resolve_thread_for_channel(self, channel: str, external_chat_id: str, 
                                  external_user_id: str) -> Optional[str]:
        """Resolve thread ID for a channel reference."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT thread_id FROM channel_bindings 
                WHERE channel = ? AND external_chat_id = ? AND external_user_id = ? AND state = 'active'
                """,
                (channel, external_chat_id, external_user_id)
            )
            row = cursor.fetchone()
            if row:
                return row[0]
            cursor.execute(
                """
                SELECT thread_id FROM channel_bindings
                WHERE channel = ? AND external_chat_id = ? AND external_user_id = '' AND state = 'active'
                """,
                (channel, external_chat_id),
            )
            row = cursor.fetchone()
            return row[0] if row else None
    
    def update_task_snapshot(self, thread_id: str, task_id: str, snapshot: Dict[str, Any]):
        """Update task snapshot for a thread."""
        updated_at = time.time()
        snapshot_json = json.dumps(snapshot)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO task_snapshots (thread_id, task_id, snapshot, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(thread_id, task_id) DO UPDATE SET
                    snapshot = excluded.snapshot,
                    updated_at = excluded.updated_at
                """,
                (thread_id, task_id, snapshot_json, updated_at)
            )
            conn.commit()
    
    def get_task_snapshot(self, thread_id: str, task_id: str) -> Optional[Dict[str, Any]]:
        """Get task snapshot for a thread."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT snapshot FROM task_snapshots WHERE thread_id = ? AND task_id = ?",
                (thread_id, task_id)
            )
            row = cursor.fetchone()
            return json.loads(row[0]) if row else None
    
    def get_thread_id_for_task(self, task_id: str) -> Optional[str]:
        """Get thread ID for a given task ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT thread_id FROM task_snapshots WHERE task_id = ? LIMIT 1",
                (task_id,)
            )
            row = cursor.fetchone()
            return row[0] if row else None
    
    def list_task_snapshots(self, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        """List task snapshots ordered by updated_at descending."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT thread_id, task_id, snapshot, updated_at 
                FROM task_snapshots 
                ORDER BY updated_at DESC 
                LIMIT ? OFFSET ?
                """,
                (limit, offset)
            )
            rows = cursor.fetchall()
            result = []
            for row in rows:
                snapshot = json.loads(row[2])
                snapshot["thread_id"] = row[0]
                snapshot["updated_at"] = row[3]
                result.append(snapshot)
            return result

    def claim_event_delivery(self, event_id: int, binding_id: int) -> bool:
        """Reserve delivery for one event/binding pair.

        Returns False when the event was already delivered or is currently
        being delivered by another caller.
        """
        now = time.time()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR IGNORE INTO thread_deliveries
                (event_id, binding_id, state, attempts, created_at, updated_at)
                VALUES (?, ?, 'pending', 0, ?, ?)
                """,
                (event_id, binding_id, now, now),
            )
            cursor.execute(
                """
                UPDATE thread_deliveries
                SET state = 'delivering', attempts = attempts + 1, updated_at = ?
                WHERE event_id = ?
                  AND binding_id = ?
                  AND state IN ('pending', 'failed')
                """,
                (now, event_id, binding_id),
            )
            claimed = cursor.rowcount == 1
            conn.commit()
            return claimed

    def mark_event_delivery(
        self,
        event_id: int,
        binding_id: int,
        *,
        success: bool,
        error: str = "",
    ) -> None:
        """Mark a previously claimed event delivery as delivered or failed."""
        now = time.time()
        state = "delivered" if success else "failed"
        with self._get_connection() as conn:
            conn.execute(
                """
                UPDATE thread_deliveries
                SET state = ?, last_error = ?, updated_at = ?
                WHERE event_id = ? AND binding_id = ?
                """,
                (state, str(error or "")[:1000], now, event_id, binding_id),
            )
            conn.commit()
