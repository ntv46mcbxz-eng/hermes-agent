"""Thread-backed task registry.

Replaces JSON-backed registry with unified thread hub storage.
Tasks are projected from thread event streams.
"""

import copy
import json
import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from hermes_constants import get_hermes_home
from .thread_hub import ThreadHub
from .thread_store import ThreadStore

logger = logging.getLogger(__name__)


RUNNING_STATUSES = {"queued", "running", "waiting", "resuming"}
TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
CONTROL_ACTIONS = {"pause", "resume", "cancel"}
APPROVAL_EVENT_TYPES = {
    "approval.requested": "waiting_for_approval",
    "approval.approved": "approved",
    "approval.denied": "denied",
}


def _now_ts() -> float:
    return time.time()


def _task_id() -> str:
    return f"task_{uuid.uuid4().hex[:10]}"


def _normalize_status(status: str) -> str:
    value = str(status or "").strip().lower()
    return value or "queued"


def _preview_text(text: str, limit: int = 500) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1] + "…"


def _control_event_name(action: str) -> str:
    if action == "resume":
        return "task.resumed"
    if action == "cancel":
        return "task.cancelled"
    return f"task.{action}d"


class ThreadTaskRegistry:
    """Thread-backed task registry for shared browser / messaging control."""

    HISTORY_LIMIT = 100

    def __init__(self, root: Optional[Path] = None):
        self.root = Path(root or get_hermes_home())
        self._lock = threading.Lock()
        self.root.mkdir(parents=True, exist_ok=True)
        self.hub = ThreadHub(ThreadStore(self.root / "threads.db"))
        self._migrate_legacy_tasks()

    def _migrate_legacy_tasks(self) -> None:
        """Project legacy JSON tasks into thread-backed snapshots.

        The old registry stored tasks in ``tasks/tasks.json`` without a thread.
        Keep task IDs stable by creating one backing thread per legacy task and
        writing the old task body as the initial snapshot.
        """
        legacy_file = self.root / "tasks" / "tasks.json"
        if not legacy_file.exists():
            return
        try:
            payload = json.loads(legacy_file.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            logger.debug("Failed to read legacy task registry %s", legacy_file, exc_info=True)
            return
        tasks = payload.get("tasks") if isinstance(payload, dict) else None
        if not isinstance(tasks, dict):
            return
        for task_id, task in tasks.items():
            if not isinstance(task, dict) or not task_id:
                continue
            if self.hub.store.get_thread_id_for_task(task_id):
                continue
            try:
                title = str(task.get("title") or task_id)
                prompt = str(task.get("prompt") or "")
                thread = self.hub.create_thread(
                    title=title,
                    status="active",
                    primary_task_id=task_id,
                )
                thread_id = thread["thread_id"]
                snapshot = copy.deepcopy(task)
                snapshot["task_id"] = task_id
                snapshot["thread_id"] = thread_id
                snapshot.setdefault("title", title)
                snapshot.setdefault("prompt", prompt)
                snapshot.setdefault("source", "legacy")
                snapshot.setdefault("session_id", "")
                snapshot.setdefault("status", "queued")
                snapshot.setdefault("control_state", "")
                snapshot.setdefault("current_run_id", "")
                snapshot.setdefault("latest_instruction", "")
                snapshot.setdefault("amendments", [])
                snapshot.setdefault("resume_count", 0)
                snapshot.setdefault("amendment_count", 0)
                snapshot.setdefault("last_event", "task.migrated")
                snapshot.setdefault("last_error", "")
                snapshot.setdefault("last_output", "")
                snapshot.setdefault("last_tool", "")
                snapshot.setdefault("created_at", _now_ts())
                snapshot.setdefault("updated_at", _now_ts())
                self.hub.store.update_task_snapshot(thread_id, task_id, snapshot)
                if prompt:
                    self.hub.append_message(thread_id, "legacy", "user", "legacy", prompt)
                self.hub.append_event(
                    thread_id,
                    "task.migrated",
                    {"task_id": task_id, "source": "tasks.json"},
                    task_id=task_id,
                )
            except Exception:
                logger.debug("Failed to migrate legacy task %s", task_id, exc_info=True)

    def create_task(
        self,
        *,
        title: str,
        prompt: str,
        source: str,
        session_id: str,
        notify_weixin: bool = False,
        weixin_chat_id: str = "",
        weixin_chat_name: str = "",
    ) -> dict[str, Any]:
        """Create a new task with a backing thread."""
        now = _now_ts()
        task_id = _task_id()
        
        # Create a thread for this task
        thread = self.hub.create_thread(
            title=title.strip() or _preview_text(prompt, 72) or "Untitled task",
            status="active",
            primary_task_id=task_id,
        )
        thread_id = thread["thread_id"]
        
        # Append task.created event
        self.hub.append_event(
            thread_id=thread_id,
            event_type="task.created",
            payload={
                "task_id": task_id,
                "title": title,
                "prompt": prompt,
                "source": source,
                "session_id": session_id,
                "notify_weixin": notify_weixin,
                "weixin_chat_id": weixin_chat_id,
                "weixin_chat_name": weixin_chat_name,
            },
            task_id=task_id,
        )
        
        # Initial task snapshot
        snapshot = self._make_snapshot(
            task_id=task_id,
            thread_id=thread_id,
            title=title,
            prompt=prompt,
            source=source,
            session_id=session_id,
            notify_weixin=notify_weixin,
            weixin_chat_id=weixin_chat_id,
            weixin_chat_name=weixin_chat_name,
            status="queued",
            current_run_id="",
            control_state="",
            latest_instruction="",
            amendments=[],
            resume_count=0,
            amendment_count=0,
            last_event="task.created",
            last_error="",
            last_output="",
            last_tool="",
            created_at=now,
            updated_at=now,
        )
        self.hub.store.update_task_snapshot(thread_id, task_id, snapshot)
        
        return snapshot

    def list_tasks(self, *, limit: int = 50) -> list[dict[str, Any]]:
        """List tasks, ordered by updated_at descending."""
        snapshots = self.hub.store.list_task_snapshots(limit=limit)
        # Ensure each snapshot has required fields
        for snap in snapshots:
            # Ensure thread_id is present (already added by list_task_snapshots)
            if "thread_id" not in snap:
                # Fallback: try to get from store
                thread_id = self.hub.store.get_thread_id_for_task(snap["task_id"])
                if thread_id:
                    snap["thread_id"] = thread_id
        return snapshots

    def get_task(self, task_id: str) -> Optional[dict[str, Any]]:
        """Get task by ID."""
        # First find thread_id for this task
        thread_id = self.hub.store.get_thread_id_for_task(task_id)
        if not thread_id:
            return None
        snapshot = self.hub.store.get_task_snapshot(thread_id, task_id)
        if snapshot and "thread_id" not in snapshot:
            snapshot["thread_id"] = thread_id
        return snapshot

    def get_thread_id_for_task(self, task_id: str) -> Optional[str]:
        """Resolve the backing thread ID for a task."""
        return self.hub.store.get_thread_id_for_task(task_id)

    def bind_channel(
        self,
        task_id: str,
        *,
        channel: str,
        external_chat_id: str,
        external_user_id: str,
    ) -> Optional[dict[str, Any]]:
        """Bind a channel reference to the thread that owns the task."""
        thread_id = self.get_thread_id_for_task(task_id)
        if not thread_id:
            return None
        return self.hub.bind_channel(
            thread_id=thread_id,
            channel=channel,
            external_chat_id=external_chat_id,
            external_user_id=external_user_id,
        )

    def set_weixin_target(self, task_id: str, *, chat_id: str, chat_name: str = "") -> Optional[dict[str, Any]]:
        """Persist the Weixin notification target onto the task snapshot."""
        task_snapshot = self.get_task(task_id)
        if not task_snapshot:
            return None
        thread_id = task_snapshot.get("thread_id")
        if not thread_id:
            return None
        updated_snapshot = copy.deepcopy(task_snapshot)
        updated_snapshot["notify_weixin"] = True
        updated_snapshot["weixin_chat_id"] = str(chat_id or "").strip()
        updated_snapshot["weixin_chat_name"] = str(chat_name or "").strip()
        updated_snapshot["updated_at"] = _now_ts()
        updated_snapshot["last_event"] = "thread.weixin_bound"
        self.hub.store.update_task_snapshot(thread_id, task_id, updated_snapshot)
        return updated_snapshot

    def resolve_task_id(self, value: str) -> Optional[str]:
        """Resolve partial task ID to full ID."""
        needle = str(value or "").strip()
        if not needle:
            return None
        # Get all task snapshots (limit to reasonable number)
        snapshots = self.hub.store.list_task_snapshots(limit=100)
        matching_ids = []
        for snap in snapshots:
            task_id = snap.get("task_id")
            if task_id == needle:
                return task_id
            if task_id.startswith(needle):
                matching_ids.append(task_id)
        if len(matching_ids) == 1:
            return matching_ids[0]
        return None

    def attach_run(self, task_id: str, run_id: str, *, resumed: bool = False) -> dict[str, Any]:
        """Attach a run to a task."""
        # Get task snapshot and thread_id
        task_snapshot = self.get_task(task_id)
        if not task_snapshot:
            raise ValueError(f"Task {task_id} not found")
        
        thread_id = task_snapshot.get("thread_id")
        if not thread_id:
            raise ValueError(f"Task {task_id} has no thread_id")
        
        now = _now_ts()
        event_type = "task.resumed" if resumed else "task.started"
        
        # Append run attachment event to thread
        self.hub.append_event(
            thread_id=thread_id,
            event_type=event_type,
            payload={
                "task_id": task_id,
                "run_id": run_id,
                "resumed": resumed,
            },
            task_id=task_id,
            run_id=run_id,
        )
        
        # Update task snapshot
        updated_snapshot = copy.deepcopy(task_snapshot)
        updated_snapshot["current_run_id"] = run_id
        updated_snapshot["status"] = "running"
        updated_snapshot["updated_at"] = now
        updated_snapshot["control_state"] = ""
        updated_snapshot["last_event"] = event_type
        
        if resumed:
            updated_snapshot["resume_count"] = updated_snapshot.get("resume_count", 0) + 1
        
        # Save updated snapshot
        self.hub.store.update_task_snapshot(thread_id, task_id, updated_snapshot)
        
        return updated_snapshot

    def apply_event(self, task_id: str, event: dict[str, Any]) -> dict[str, Any]:
        """Apply an event to a task."""
        # Get task snapshot and thread_id
        task_snapshot = self.get_task(task_id)
        if not task_snapshot:
            raise ValueError(f"Task {task_id} not found")
        
        thread_id = task_snapshot.get("thread_id")
        if not thread_id:
            raise ValueError(f"Task {task_id} has no thread_id")
        
        now = float(event.get("timestamp") or _now_ts())
        event_name = str(event.get("event") or "").strip() or "task.event"
        event_run_id = str(event.get("run_id") or "").strip()
        current_run_id = str(task_snapshot.get("current_run_id") or "").strip()
        
        # Check if event should be ignored due to control state
        if task_snapshot.get("control_state") in {"paused", "cancelled"} and event_name.startswith(("run.", "tool.", "message.", "reasoning.")):
            return task_snapshot
        
        # Check if event belongs to different run
        if current_run_id and event_run_id and event_run_id != current_run_id and event_name.startswith(("run.", "tool.", "message.", "reasoning.")):
            return task_snapshot
        
        # Append event to thread (already logged by caller, but we ensure it's in thread)
        self.hub.append_event(
            thread_id=thread_id,
            event_type=event_name,
            payload=event,
            task_id=task_id,
            run_id=event_run_id or None,
        )
        
        # Update task snapshot based on event type
        updated_snapshot = copy.deepcopy(task_snapshot)
        updated_snapshot["updated_at"] = now
        updated_snapshot["last_event"] = event_name
        
        # Handle specific event types
        if event_name == "tool.started":
            updated_snapshot["last_tool"] = str(event.get("tool") or "")
        elif event_name == "run.completed":
            updated_snapshot["last_output"] = str(event.get("output") or "")
            updated_snapshot["status"] = "completed"
            updated_snapshot["current_run_id"] = ""
            updated_snapshot["control_state"] = ""
        elif event_name == "run.failed":
            if task_snapshot.get("control_state") in {"paused", "cancelled"}:
                updated_snapshot["current_run_id"] = ""
            else:
                updated_snapshot["last_error"] = str(event.get("error") or "")
                updated_snapshot["status"] = "failed"
                updated_snapshot["current_run_id"] = ""
                updated_snapshot["control_state"] = ""
        elif event_name == "run.started":
            updated_snapshot["status"] = "running"
        elif event_name == "run.waiting":
            updated_snapshot["status"] = "waiting"
        elif event_name in {"run.output", "message.delta"}:
            delta = str(event.get("delta") or "")
            current_output = updated_snapshot.get("last_output", "")
            updated_snapshot["last_output"] = current_output + delta
            if len(updated_snapshot["last_output"]) > 4000:
                updated_snapshot["last_output"] = updated_snapshot["last_output"][-4000:]
        
        # Save updated snapshot
        self.hub.store.update_task_snapshot(thread_id, task_id, updated_snapshot)
        
        return updated_snapshot

    def pause_task(self, task_id: str) -> dict[str, Any]:
        """Pause a task."""
        return self._control(task_id, "pause", status="paused", clear_run=True)

    def resume_task(self, task_id: str) -> dict[str, Any]:
        """Resume a paused task."""
        return self._control(task_id, "resume", status="resuming", clear_run=True)

    def amend_task(self, task_id: str, instruction: str) -> dict[str, Any]:
        """Amend a task with new instruction."""
        text = str(instruction or "").strip()
        if not text:
            raise ValueError("Instruction is required")
        
        # Get task snapshot and thread_id
        task_snapshot = self.get_task(task_id)
        if not task_snapshot:
            raise ValueError(f"Task {task_id} not found")
        
        thread_id = task_snapshot.get("thread_id")
        if not thread_id:
            raise ValueError(f"Task {task_id} has no thread_id")
        
        # Check if task is cancelled
        if _normalize_status(task_snapshot.get("status", "queued")) == "cancelled":
            raise ValueError("Task is cancelled")
        
        now = _now_ts()
        
        # Append amendment event to thread
        self.hub.append_event(
            thread_id=thread_id,
            event_type="task.amended",
            payload={
                "task_id": task_id,
                "instruction": text,
            },
            task_id=task_id,
        )
        
        # Update task snapshot
        updated_snapshot = copy.deepcopy(task_snapshot)
        updated_snapshot["latest_instruction"] = text
        updated_snapshot["amendment_count"] = updated_snapshot.get("amendment_count", 0) + 1
        updated_snapshot.setdefault("amendments", []).append({
            "instruction": text,
            "timestamp": now,
        })
        updated_snapshot["updated_at"] = now
        updated_snapshot["last_event"] = "task.amended"
        
        # Save updated snapshot
        self.hub.store.update_task_snapshot(thread_id, task_id, updated_snapshot)
        
        return updated_snapshot

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        """Cancel a task."""
        return self._control(task_id, "cancel", status="cancelled", clear_run=True)

    def request_approval(self, task_id: str, reason: str = "") -> dict[str, Any]:
        """Request approval for a task."""
        task_snapshot = self.get_task(task_id)
        if not task_snapshot:
            raise ValueError(f"Task {task_id} not found")
        thread_id = task_snapshot.get("thread_id")
        if not thread_id:
            raise ValueError(f"Task {task_id} has no thread_id")
        now = _now_ts()
        # Append approval.requested event
        event = self.hub.append_event(
            thread_id,
            "approval.requested",
            {"reason": reason, "previous_status": task_snapshot.get("status")},
            task_id=task_id
        )
        # Update task snapshot
        updated_snapshot = copy.deepcopy(task_snapshot)
        updated_snapshot["status"] = "waiting_for_approval"
        updated_snapshot["approval_reason"] = reason
        updated_snapshot["previous_status"] = task_snapshot.get("status")
        updated_snapshot["updated_at"] = now
        updated_snapshot["last_event"] = "approval.requested"
        self.hub.store.update_task_snapshot(thread_id, task_id, updated_snapshot)
        return updated_snapshot

    def approve_task(self, task_id: str) -> dict[str, Any]:
        """Approve a task that is waiting for approval."""
        task_snapshot = self.get_task(task_id)
        if not task_snapshot:
            raise ValueError(f"Task {task_id} not found")
        if task_snapshot.get("status") != "waiting_for_approval":
            raise ValueError(f"Task {task_id} is not waiting for approval")
        thread_id = task_snapshot.get("thread_id")
        if not thread_id:
            raise ValueError(f"Task {task_id} has no thread_id")
        now = _now_ts()
        # Append approval.approved event
        event = self.hub.append_event(
            thread_id,
            "approval.approved",
            {"previous_status": task_snapshot.get("previous_status", "idle")},
            task_id=task_id
        )
        # Restore previous status or default to idle
        previous_status = task_snapshot.get("previous_status", "idle")
        updated_snapshot = copy.deepcopy(task_snapshot)
        updated_snapshot["status"] = previous_status
        updated_snapshot.pop("approval_reason", None)
        updated_snapshot["updated_at"] = now
        updated_snapshot["last_event"] = "approval.approved"
        self.hub.store.update_task_snapshot(thread_id, task_id, updated_snapshot)
        return updated_snapshot

    def deny_task(self, task_id: str, reason: str = "") -> dict[str, Any]:
        """Deny approval for a task."""
        task_snapshot = self.get_task(task_id)
        if not task_snapshot:
            raise ValueError(f"Task {task_id} not found")
        if task_snapshot.get("status") != "waiting_for_approval":
            raise ValueError(f"Task {task_id} is not waiting for approval")
        thread_id = task_snapshot.get("thread_id")
        if not thread_id:
            raise ValueError(f"Task {task_id} has no thread_id")
        now = _now_ts()
        # Append approval.denied event
        event = self.hub.append_event(
            thread_id,
            "approval.denied",
            {"reason": reason},
            task_id=task_id
        )
        # Mark task as denied (terminal state)
        updated_snapshot = copy.deepcopy(task_snapshot)
        updated_snapshot["status"] = "denied"
        updated_snapshot["approval_reason"] = reason
        updated_snapshot["updated_at"] = now
        updated_snapshot["last_event"] = "approval.denied"
        self.hub.store.update_task_snapshot(thread_id, task_id, updated_snapshot)
        return updated_snapshot

    def _control(self, task_id: str, action: str, *, status: str, clear_run: bool = False) -> dict[str, Any]:
        """Internal control action."""
        if action not in CONTROL_ACTIONS:
            raise ValueError(f"Unsupported control action: {action}")
        
        # Get task snapshot and thread_id
        task_snapshot = self.get_task(task_id)
        if not task_snapshot:
            raise ValueError(f"Task {task_id} not found")
        
        thread_id = task_snapshot.get("thread_id")
        if not thread_id:
            raise ValueError(f"Task {task_id} has no thread_id")
        
        # Validate current status
        current_status = task_snapshot.get("status", "queued")
        if action == "pause" and current_status not in {"running", "waiting"}:
            raise ValueError("Task is not running")
        if action == "resume" and current_status != "paused":
            raise ValueError("Task is not paused")
        if action == "cancel" and current_status in TERMINAL_STATUSES:
            raise ValueError("Task is already finished")
        
        now = _now_ts()
        event_type = _control_event_name(action)
        
        # Append control event to thread
        self.hub.append_event(
            thread_id=thread_id,
            event_type=event_type,
            payload={
                "task_id": task_id,
                "action": action,
                "previous_status": current_status,
                "new_status": status,
            },
            task_id=task_id,
        )
        
        # Update task snapshot
        updated_snapshot = copy.deepcopy(task_snapshot)
        updated_snapshot["status"] = status
        updated_snapshot["control_state"] = status if action in {"pause", "cancel"} else ""
        updated_snapshot["updated_at"] = now
        updated_snapshot["last_event"] = event_type
        if clear_run:
            updated_snapshot["current_run_id"] = ""
        
        # Save updated snapshot
        self.hub.store.update_task_snapshot(thread_id, task_id, updated_snapshot)
        
        return updated_snapshot

    def _make_snapshot(
        self,
        task_id: str,
        thread_id: str,
        title: str,
        prompt: str,
        source: str,
        session_id: str,
        notify_weixin: bool,
        weixin_chat_id: str,
        weixin_chat_name: str,
        status: str,
        current_run_id: str,
        control_state: str,
        latest_instruction: str,
        amendments: list,
        resume_count: int,
        amendment_count: int,
        last_event: str,
        last_error: str,
        last_output: str,
        last_tool: str,
        created_at: float,
        updated_at: float,
    ) -> dict[str, Any]:
        """Create a task snapshot dictionary."""
        return {
            "task_id": task_id,
            "thread_id": thread_id,
            "title": title,
            "prompt": prompt,
            "source": source,
            "session_id": session_id,
            "current_run_id": current_run_id,
            "status": status,
            "notify_weixin": notify_weixin,
            "weixin_chat_id": weixin_chat_id,
            "weixin_chat_name": weixin_chat_name,
            "resume_count": resume_count,
            "amendment_count": amendment_count,
            "latest_instruction": latest_instruction,
            "amendments": amendments,
            "control_state": control_state,
            "created_at": created_at,
            "updated_at": updated_at,
            "last_event": last_event,
            "last_error": last_error,
            "last_output": last_output,
            "last_tool": last_tool,
            "history": [],  # History is stored in thread events
        }
