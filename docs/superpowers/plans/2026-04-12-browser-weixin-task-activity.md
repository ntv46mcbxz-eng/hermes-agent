# Browser And Weixin Task Activity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a shared task control layer so browser-created Hermes runs can be listed, monitored, and controlled from both the browser console and Weixin.

**Architecture:** Add a JSON-backed task registry in Hermes home, extend the API server with run interruption, layer a task manager on top for browser task creation and event folding, then expose the same tasks through browser APIs and Weixin commands.

**Tech Stack:** Python, aiohttp, existing Hermes API server SSE runs, gateway runner, lightweight browser console, pytest

---

## File Structure

- Create: `gateway/tasks.py`
- Modify: `gateway/platforms/api_server.py`
- Modify: `gateway/run.py`
- Modify: `deploy/hermes/console/app.py`
- Modify: `deploy/hermes/console/static/index.html`
- Modify: `deploy/hermes/console/static/app.js`
- Modify: `deploy/hermes/console/static/styles.css`
- Modify: `deploy/hermes/README.md`
- Create: `tests/gateway/test_tasks.py`
- Modify: `tests/deploy/test_console_app.py`

## Task Sequence

### Task 1: Add Task Registry And Tests
- [ ] Write failing tests for task creation, updates, and valid control-state transitions in `tests/gateway/test_tasks.py`
- [ ] Run `./venv/bin/pytest tests/gateway/test_tasks.py -q` and confirm failure
- [ ] Implement `gateway/tasks.py` with atomic JSON persistence and registry helpers
- [ ] Re-run `./venv/bin/pytest tests/gateway/test_tasks.py -q`

### Task 2: Add API Server Run Interrupt Support
- [ ] Write failing tests for run interruption in `tests/gateway/test_tasks.py`
- [ ] Run targeted pytest and confirm failure
- [ ] Extend `gateway/platforms/api_server.py` to track active agents by `run_id` and add a run interruption endpoint
- [ ] Re-run targeted pytest and confirm pass

### Task 3: Add Console Task APIs
- [ ] Write failing console tests for task list/detail/create/control in `tests/deploy/test_console_app.py`
- [ ] Run targeted pytest and confirm failure
- [ ] Extend `deploy/hermes/console/app.py` with task API routes backed by the task registry and Hermes API server
- [ ] Re-run the console test file and confirm pass

### Task 4: Add Browser Activity / Tasks UI
- [ ] Add failing DOM-level expectations through console API tests where practical
- [ ] Update the console static files to add the tasks page, create form, and control buttons
- [ ] Verify the browser console loads without JS errors

### Task 5: Add Weixin Commands And Notifications
- [ ] Write failing tests for Weixin task command parsing and task notification helpers in `tests/gateway/test_tasks.py`
- [ ] Run targeted pytest and confirm failure
- [ ] Extend `gateway/run.py` to resolve task commands and dispatch pause/resume/cancel/list/detail
- [ ] Add task event notification helpers for Weixin-enabled tasks
- [ ] Re-run targeted pytest and confirm pass

### Task 6: End-To-End Verification
- [ ] Run `./venv/bin/pytest tests/gateway/test_tasks.py tests/deploy/test_console_app.py -q`
- [ ] Rebuild the Docker stack with `docker compose up -d --build`
- [ ] Verify browser stack plus task APIs
- [ ] Manually validate create task -> pause -> resume -> cancel flow
- [ ] Manually validate Weixin task commands against the same task IDs
