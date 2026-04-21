from pathlib import Path

import pytest

from gateway.tasks import TaskRegistry
from gateway.tasks import parse_task_command
from gateway.thread_task_registry import ThreadTaskRegistry


def test_task_registry_creates_and_lists_tasks(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)

    created = registry.create_task(
        title="Browser Task",
        prompt="Investigate build failure",
        source="browser",
        session_id="session-1",
        notify_weixin=True,
        weixin_chat_id="wx-chat",
    )

    assert created["task_id"].startswith("task_")
    assert created["status"] == "queued"
    assert created["notify_weixin"] is True

    tasks = registry.list_tasks()

    assert len(tasks) == 1
    assert tasks[0]["task_id"] == created["task_id"]


def test_task_registry_folds_run_events_into_task_state(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Write a report",
        source="browser",
        session_id="session-2",
    )
    registry.attach_run(task["task_id"], "run_123")
    registry.apply_event(task["task_id"], {"event": "tool.started", "tool": "read_file", "timestamp": 10})
    updated = registry.apply_event(
        task["task_id"],
        {"event": "run.completed", "output": "All done", "run_id": "run_123", "timestamp": 11},
    )

    assert updated["status"] == "completed"
    assert updated["last_tool"] == "read_file"
    assert updated["last_output"] == "All done"
    assert updated["current_run_id"] == ""


def test_thread_task_registry_accumulates_message_deltas(tmp_path: Path) -> None:
    registry = ThreadTaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Stream a report",
        source="browser",
        session_id="session-thread-1",
    )
    registry.attach_run(task["task_id"], "run_stream")

    registry.apply_event(
        task["task_id"],
        {"event": "message.delta", "delta": "hello ", "run_id": "run_stream", "timestamp": 10},
    )
    updated = registry.apply_event(
        task["task_id"],
        {"event": "message.delta", "delta": "world", "run_id": "run_stream", "timestamp": 11},
    )

    assert updated["last_output"] == "hello world"


def test_thread_task_registry_migrates_legacy_json_tasks(tmp_path: Path) -> None:
    tasks_dir = tmp_path / "tasks"
    tasks_dir.mkdir()
    (tasks_dir / "tasks.json").write_text(
        """
        {
          "tasks": {
            "task_legacy": {
              "title": "Legacy task",
              "prompt": "Finish the old task",
              "source": "browser",
              "session_id": "session-old",
              "status": "paused"
            }
          }
        }
        """,
        encoding="utf-8",
    )

    registry = ThreadTaskRegistry(tmp_path)
    migrated = registry.get_task("task_legacy")

    assert migrated is not None
    assert migrated["task_id"] == "task_legacy"
    assert migrated["thread_id"].startswith("thread_")
    assert migrated["prompt"] == "Finish the old task"


def test_task_registry_keeps_pause_state_when_old_run_finishes_late(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Run something slow",
        source="browser",
        session_id="session-6",
    )
    registry.attach_run(task["task_id"], "run_slow")
    registry.pause_task(task["task_id"])

    updated = registry.apply_event(
        task["task_id"],
        {"event": "run.completed", "output": "done", "run_id": "run_slow", "timestamp": 12},
    )

    assert updated["status"] == "paused"
    assert updated["control_state"] == "paused"


def test_task_registry_ignores_runtime_events_after_pause(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Pause me",
        source="browser",
        session_id="session-7",
    )
    registry.attach_run(task["task_id"], "run_pause")
    paused = registry.pause_task(task["task_id"])

    updated = registry.apply_event(
        task["task_id"],
        {"event": "message.delta", "delta": "still running", "run_id": "run_pause", "timestamp": 13},
    )

    assert paused["status"] == "paused"
    assert paused["current_run_id"] == ""
    assert updated["status"] == "paused"
    assert updated["last_output"] == ""


def test_task_registry_ignores_stale_run_events_after_reattach(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Switch runs",
        source="browser",
        session_id="session-10",
    )
    registry.attach_run(task["task_id"], "run_old")
    registry.pause_task(task["task_id"])
    registry.attach_run(task["task_id"], "run_new", resumed=True)

    updated = registry.apply_event(
        task["task_id"],
        {"event": "run.completed", "output": "old output", "run_id": "run_old", "timestamp": 13},
    )

    assert updated["status"] == "running"
    assert updated["current_run_id"] == "run_new"
    assert updated["last_output"] == ""


def test_task_registry_marks_waiting_state_for_approval_events(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Run something that needs approval",
        source="browser",
        session_id="session-8",
    )
    registry.attach_run(task["task_id"], "run_wait")

    updated = registry.apply_event(
        task["task_id"],
        {"event": "run.waiting", "description": "Dangerous command requires approval", "timestamp": 14},
    )

    assert updated["status"] == "waiting"
    assert updated["last_event"] == "run.waiting"


def test_task_registry_pause_resume_cancel_controls(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Refactor module",
        source="browser",
        session_id="session-3",
    )
    registry.attach_run(task["task_id"], "run_abc")

    paused = registry.pause_task(task["task_id"])
    assert paused["status"] == "paused"
    assert paused["control_state"] == "paused"

    resumed = registry.resume_task(task["task_id"])
    assert resumed["status"] == "resuming"
    assert resumed["current_run_id"] == ""

    reattached = registry.attach_run(task["task_id"], "run_def", resumed=True)
    assert reattached["resume_count"] == 1
    assert reattached["status"] == "running"

    cancelled = registry.cancel_task(task["task_id"])
    assert cancelled["status"] == "cancelled"
    assert cancelled["current_run_id"] == ""
    assert cancelled["last_event"] == "task.cancelled"


def test_task_registry_records_amendments(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Build the report",
        source="browser",
        session_id="session-9",
    )
    registry.attach_run(task["task_id"], "run_ghi")

    amended = registry.amend_task(task["task_id"], "Add a short executive summary.")

    assert amended["amendment_count"] == 1
    assert amended["latest_instruction"] == "Add a short executive summary."
    assert amended["history"][-1]["event"] == "task.amended"


def test_task_registry_resolves_unique_prefix(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Inspect logs",
        source="browser",
        session_id="session-4",
    )

    resolved = registry.resolve_task_id(task["task_id"][:8])

    assert resolved == task["task_id"]


def test_task_registry_rejects_invalid_state_transitions(tmp_path: Path) -> None:
    registry = TaskRegistry(tmp_path)
    task = registry.create_task(
        title="Task",
        prompt="Inspect logs",
        source="browser",
        session_id="session-5",
    )

    with pytest.raises(ValueError):
        registry.pause_task(task["task_id"])


def test_parse_task_command_supports_chinese_controls() -> None:
    assert parse_task_command("任务列表") == {"action": "list"}
    assert parse_task_command("任务 task_123") == {"action": "show", "task_id": "task_123"}
    assert parse_task_command("暂停 task_123") == {"action": "pause", "task_id": "task_123"}
    assert parse_task_command("继续 task_123") == {"action": "resume", "task_id": "task_123"}
    assert parse_task_command("取消 task_123") == {"action": "cancel", "task_id": "task_123"}
    assert parse_task_command("追加 task_123 加上英文摘要") == {
        "action": "amend",
        "task_id": "task_123",
        "instruction": "加上英文摘要",
    }
    assert parse_task_command("任务 task_123 追加要求：加上风险说明") == {
        "action": "amend",
        "task_id": "task_123",
        "instruction": "加上风险说明",
    }
