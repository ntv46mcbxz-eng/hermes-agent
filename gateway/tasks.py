from __future__ import annotations

import copy
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from hermes_constants import get_hermes_home
from utils import atomic_json_write, read_json_file


RUNNING_STATUSES = {"queued", "running", "waiting", "resuming"}
TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
CONTROL_ACTIONS = {"pause", "resume", "cancel"}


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


def parse_task_command(text: str) -> Optional[dict[str, str]]:
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw in {"任务列表", "tasks", "task list"}:
        return {"action": "list"}

    amend_patterns = (
        r"^(?:追加|amend)\s+(\S+)\s+(.+)$",
        r"^(?:任务|task)\s+(\S+)\s+(?:追加要求|追加|amend)\s*[:：]?\s*(.+)$",
    )
    for pattern in amend_patterns:
        match = re.match(pattern, raw, flags=re.IGNORECASE)
        if match:
            return {
                "action": "amend",
                "task_id": match.group(1),
                "instruction": match.group(2).strip(),
            }

    patterns = (
        (r"^(?:任务|task)\s+(\S+)$", "show"),
        (r"^(?:暂停|pause)\s+(\S+)$", "pause"),
        (r"^(?:继续|resume)\s+(\S+)$", "resume"),
        (r"^(?:取消|cancel)\s+(\S+)$", "cancel"),
    )
    for pattern, action in patterns:
        match = re.match(pattern, raw, flags=re.IGNORECASE)
        if match:
            return {"action": action, "task_id": match.group(1)}
    return None


class TaskRegistry:
    """JSON-backed task registry for shared browser / messaging control."""

    HISTORY_LIMIT = 100

    def __init__(self, root: Optional[Path] = None):
        self.root = Path(root or get_hermes_home())
        self.tasks_dir = self.root / "tasks"
        self.tasks_file = self.tasks_dir / "tasks.json"
        self._lock = threading.Lock()
        self.tasks_dir.mkdir(parents=True, exist_ok=True)

    def _load(self) -> dict[str, Any]:
        payload = read_json_file(self.tasks_file, default=None)
        if not isinstance(payload, dict):
            return {"tasks": {}}
        tasks = payload.get("tasks")
        if not isinstance(tasks, dict):
            payload["tasks"] = {}
        return payload

    def _save(self, payload: dict[str, Any]) -> None:
        atomic_json_write(self.tasks_file, payload)

    def _mutate(self, updater):
        with self._lock:
            payload = self._load()
            result = updater(payload)
            self._save(payload)
            return result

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
        now = _now_ts()
        task = {
            "task_id": _task_id(),
            "title": title.strip() or _preview_text(prompt, 72) or "Untitled task",
            "prompt": prompt,
            "source": source,
            "session_id": session_id,
            "current_run_id": "",
            "status": "queued",
            "notify_weixin": bool(notify_weixin),
            "weixin_chat_id": weixin_chat_id,
            "weixin_chat_name": weixin_chat_name,
            "resume_count": 0,
            "amendment_count": 0,
            "latest_instruction": "",
            "amendments": [],
            "control_state": "",
            "created_at": now,
            "updated_at": now,
            "last_event": "task.created",
            "last_error": "",
            "last_output": "",
            "last_tool": "",
            "history": [
                {
                    "event": "task.created",
                    "timestamp": now,
                    "text": _preview_text(prompt, 240),
                }
            ],
        }

        def _updater(payload: dict[str, Any]) -> dict[str, Any]:
            payload["tasks"][task["task_id"]] = task
            return copy.deepcopy(task)

        return self._mutate(_updater)

    def list_tasks(self, *, limit: int = 50) -> list[dict[str, Any]]:
        payload = self._load()
        tasks = list(payload["tasks"].values())
        tasks.sort(key=lambda item: float(item.get("updated_at", 0)), reverse=True)
        if limit > 0:
            tasks = tasks[:limit]
        return [copy.deepcopy(task) for task in tasks]

    def get_task(self, task_id: str) -> Optional[dict[str, Any]]:
        payload = self._load()
        task = payload["tasks"].get(task_id)
        return copy.deepcopy(task) if isinstance(task, dict) else None

    def resolve_task_id(self, value: str) -> Optional[str]:
        needle = str(value or "").strip()
        if not needle:
            return None
        payload = self._load()
        if needle in payload["tasks"]:
            return needle
        matches = [task_id for task_id in payload["tasks"] if task_id.startswith(needle)]
        if len(matches) == 1:
            return matches[0]
        return None

    def attach_run(self, task_id: str, run_id: str, *, resumed: bool = False) -> dict[str, Any]:
        now = _now_ts()

        def _updater(payload: dict[str, Any]) -> dict[str, Any]:
            task = payload["tasks"][task_id]
            task["current_run_id"] = run_id
            task["status"] = "running"
            task["updated_at"] = now
            task["control_state"] = ""
            task["last_event"] = "task.resumed" if resumed else "task.started"
            if resumed:
                task["resume_count"] = int(task.get("resume_count", 0)) + 1
            self._append_history(task, task["last_event"], now, run_id=run_id)
            return copy.deepcopy(task)

        return self._mutate(_updater)

    def apply_event(self, task_id: str, event: dict[str, Any]) -> dict[str, Any]:
        now = float(event.get("timestamp") or _now_ts())

        def _updater(payload: dict[str, Any]) -> dict[str, Any]:
            task = payload["tasks"][task_id]
            event_name = str(event.get("event") or "").strip() or "task.event"
            event_run_id = str(event.get("run_id") or "").strip()
            current_run_id = str(task.get("current_run_id") or "").strip()
            if task.get("control_state") in {"paused", "cancelled"} and event_name.startswith(("run.", "tool.", "message.", "reasoning.")):
                return copy.deepcopy(task)
            if current_run_id and event_run_id and event_run_id != current_run_id and event_name.startswith(("run.", "tool.", "message.", "reasoning.")):
                return copy.deepcopy(task)
            task["updated_at"] = now
            task["last_event"] = event_name

            if event_name == "tool.started":
                task["last_tool"] = str(event.get("tool") or "")
            elif event_name == "run.completed":
                task["last_output"] = str(event.get("output") or "")
                task["status"] = "completed"
                task["current_run_id"] = ""
                task["control_state"] = ""
            elif event_name == "run.failed":
                if task.get("control_state") == "paused":
                    task["current_run_id"] = ""
                elif task.get("control_state") == "cancelled":
                    task["current_run_id"] = ""
                else:
                    task["status"] = "failed"
                    task["last_error"] = str(event.get("error") or "Run failed")
                    task["current_run_id"] = ""
            elif event_name == "message.delta":
                delta = str(event.get("delta") or "")
                task["last_output"] = (task.get("last_output") or "") + delta
                if len(task["last_output"]) > 4000:
                    task["last_output"] = task["last_output"][-4000:]
            elif event_name == "run.started":
                task["status"] = "running"
            elif event_name == "run.waiting":
                task["status"] = "waiting"

            self._append_history(
                task,
                event_name,
                now,
                text=str(event.get("output") or event.get("error") or event.get("delta") or event.get("preview") or ""),
                run_id=str(event.get("run_id") or task.get("current_run_id") or ""),
                tool=str(event.get("tool") or ""),
            )
            return copy.deepcopy(task)

        return self._mutate(_updater)

    def pause_task(self, task_id: str) -> dict[str, Any]:
        return self._control(task_id, "pause", status="paused", clear_run=True)

    def resume_task(self, task_id: str) -> dict[str, Any]:
        return self._control(task_id, "resume", status="resuming", clear_run=True)

    def amend_task(self, task_id: str, instruction: str) -> dict[str, Any]:
        text = str(instruction or "").strip()
        if not text:
            raise ValueError("Instruction is required")
        now = _now_ts()

        def _updater(payload: dict[str, Any]) -> dict[str, Any]:
            task = payload["tasks"][task_id]
            if _normalize_status(task.get("status", "queued")) == "cancelled":
                raise ValueError("Task is cancelled")
            task["latest_instruction"] = text
            task["amendment_count"] = int(task.get("amendment_count", 0)) + 1
            task.setdefault("amendments", []).append(
                {
                    "instruction": text,
                    "timestamp": now,
                }
            )
            task["updated_at"] = now
            task["last_event"] = "task.amended"
            self._append_history(task, "task.amended", now, text=text)
            return copy.deepcopy(task)

        return self._mutate(_updater)

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        return self._control(task_id, "cancel", status="cancelled", clear_run=True)

    def _control(self, task_id: str, action: str, *, status: str, clear_run: bool = False) -> dict[str, Any]:
        if action not in CONTROL_ACTIONS:
            raise ValueError(f"Unsupported control action: {action}")
        now = _now_ts()

        def _updater(payload: dict[str, Any]) -> dict[str, Any]:
            task = payload["tasks"][task_id]
            current = _normalize_status(task.get("status", "queued"))
            if action == "pause" and current not in {"running", "waiting"}:
                raise ValueError("Task is not running")
            if action == "resume" and current != "paused":
                raise ValueError("Task is not paused")
            if action == "cancel" and current in TERMINAL_STATUSES:
                raise ValueError("Task is already finished")

            task["status"] = status
            task["control_state"] = status if action in {"pause", "cancel"} else ""
            task["updated_at"] = now
            task["last_event"] = _control_event_name(action)
            if clear_run:
                task["current_run_id"] = ""
            self._append_history(task, task["last_event"], now)
            return copy.deepcopy(task)

        return self._mutate(_updater)

    @classmethod
    def _append_history(
        cls,
        task: dict[str, Any],
        event_name: str,
        timestamp: float,
        *,
        text: str = "",
        run_id: str = "",
        tool: str = "",
    ) -> None:
        history = task.setdefault("history", [])
        history.append(
            {
                "event": event_name,
                "timestamp": timestamp,
                "text": _preview_text(text, 240),
                "run_id": run_id,
                "tool": tool,
            }
        )
        if len(history) > cls.HISTORY_LIMIT:
            del history[:-cls.HISTORY_LIMIT]
