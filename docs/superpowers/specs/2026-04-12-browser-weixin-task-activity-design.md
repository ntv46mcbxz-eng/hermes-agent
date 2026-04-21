# Browser And Weixin Task Activity Design

## Goal

Add a unified task layer that lets Hermes runs started from the browser be monitored and controlled from both the browser console and Weixin. Each task has a stable `task_id`, persists its state, can opt into Weixin notifications, and exposes a minimum control set: list, inspect, pause, resume, and cancel.

## Scope

This design covers:

- A persistent task registry for Docker deployments
- Browser console task APIs and an Activity / Tasks page
- Browser task creation with a "sync to Weixin" toggle
- Run lifecycle tracking using the existing API server `/v1/runs` and SSE events
- Weixin command handling for task list/detail/pause/resume/cancel
- Weixin notifications for task start, waiting, completion, failure, and cancellation

This design intentionally does not include full task editing. "Modify task goal" is deferred until the shared task control plane is stable.

## Existing Foundations

- `gateway/platforms/api_server.py` already exposes asynchronous run creation and structured SSE events.
- `hermes_state.py` already persists sessions and message history.
- `gateway/run.py` already handles Weixin message routing, slash commands, approval notifications, and long-running progress notices.
- `deploy/hermes/console/app.py` already provides a lightweight browser console backed by Hermes APIs and the shared `/opt/data` volume.

## Recommended Approach

Introduce a separate task registry instead of overloading sessions or raw API run IDs. A task is the operator-facing unit. It may span multiple runs over time, especially when "pause" interrupts a live run and "resume" continues from the same Hermes session later.

Why this approach:

- A `session_id` is a conversation container, not a task lifecycle record.
- A `run_id` is too short-lived to represent pauses, resumes, or cross-channel control.
- A dedicated task record cleanly supports browser visibility, Weixin control, and event notifications.

## Architecture

### 1. Task Registry

Create a persistent task store under Hermes home that records:

- `task_id`
- `session_id`
- `current_run_id`
- `source`
- `title`
- `prompt`
- `status`
- `notify_weixin`
- `weixin_chat_id`
- `created_at`
- `updated_at`
- `last_event`
- `last_error`
- `last_output`
- `last_tool`
- `control_state`
- `history`

Use a JSON-backed registry for the MVP because the browser console and gateway both run inside the same Docker volume and the data model is small. The registry must be safe for concurrent access and support atomic writes.

### 2. API Server Run Control

Extend the API server run implementation so active runs can be interrupted by run ID. This is needed for:

- browser cancel
- browser pause
- Weixin cancel
- Weixin pause

The API server should maintain a mapping from `run_id` to the active agent instance while the run is alive. Add a control endpoint for interruption.

### 3. Task Manager

Add a task manager layer used by the browser console. It should:

- create a task before a run starts
- launch a run through the API server
- subscribe to the run SSE stream
- fold incoming events into task state
- emit Weixin notifications when enabled
- support pause, resume, and cancel operations

Pause and resume behavior for the MVP:

- `pause` interrupts the current run and marks the task as paused
- `resume` starts a new run tied to the same `session_id`
- the resume prompt is system-generated and instructs Hermes to continue the paused task using the persisted task prompt and last known task summary

This is not a byte-for-byte continuation of the interrupted turn, but it preserves operator intent and the session context well enough for the first complete workflow.

### 4. Browser Console

Add an `Activity / Tasks` section to the browser console with:

- task list
- status chips
- task detail view
- create task form
- "sync to Weixin" toggle
- pause / resume / cancel buttons

The console continues to be an ops-focused control plane, not a chat client replacement.

### 5. Weixin Commands

Add a minimal task command parser in the gateway runner for Weixin DMs:

- `任务列表`
- `任务 <id>`
- `暂停 <id>`
- `继续 <id>`
- `取消 <id>`

The same handler may also support English aliases for future reuse, but the user-facing documentation should prioritize the Chinese commands above.

### 6. Weixin Notifications

When `notify_weixin` is enabled for a task, send messages to the originating Weixin DM or configured home channel for:

- task started
- task waiting for approval/input
- task paused
- task resumed
- task failed
- task completed
- task cancelled

## Data Flow

1. Browser creates a task in the console.
2. Console task manager allocates `task_id` and `session_id`.
3. Console task manager starts `/v1/runs`.
4. API server emits structured SSE events.
5. Console task manager writes task state updates to the task registry.
6. If Weixin sync is enabled, task manager sends notification updates through the gateway delivery path.
7. Later, Weixin commands resolve the same `task_id` from the registry and call pause/resume/cancel through the same task manager APIs.

## Error Handling

- If the API server run start fails, mark the task as `failed` with `last_error`.
- If SSE disconnects unexpectedly, do not delete the task. Mark it as `unknown` unless a terminal event already arrived.
- If notification delivery fails, keep the task running and record the delivery error in task history.
- If a Weixin user references an unknown task ID, return a concise error.
- If pause/resume/cancel is attempted in an invalid state, return a user-safe explanation instead of mutating the task.

## Testing Strategy

### Unit tests

- task registry create/read/update/control transitions
- task manager event folding from SSE payloads
- API server run interruption endpoint
- console task API handlers
- Weixin command parsing and routing

### Integration tests

- create a browser task, observe task state changes
- pause a running task, verify interrupted status
- resume the paused task, verify a new run attaches to the same task
- cancel a task, verify terminal status
- Weixin command tests for task list/detail/control

### Docker verification

- browser console serves the new tasks page
- task creation works against the running Hermes API server
- Weixin-synced tasks generate notifications

## Deferred Work

- editing task goals mid-flight
- full browser view of all session transcripts
- multi-user access control for the console
- richer run artifact display beyond summary and recent output
