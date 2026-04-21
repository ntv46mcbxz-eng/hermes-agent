from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

from aiohttp import ClientSession, web


LANE_NAMES = ("core", "experimental", "learned", "deprecated")
STATIC_DIR = Path(__file__).with_name("static")


def _safe_resolve_child(root: Path, name: str) -> Path:
    if not name or Path(name).name != name:
        raise ValueError("Invalid log file name")
    candidate = (root / name).resolve()
    root_resolved = root.resolve()
    if candidate.parent != root_resolved:
        raise ValueError("Invalid log file name")
    return candidate


def _iso_timestamp(path: Path) -> str:
    return path.stat().st_mtime_ns and path.stat().st_mtime and __import__("datetime").datetime.fromtimestamp(
        path.stat().st_mtime,
        tz=__import__("datetime").timezone.utc,
    ).isoformat()


def load_env_file(path: Path) -> dict[str, str]:
    if not path.exists() or not path.is_file():
        return {}

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def extract_error_message(payload: Any) -> str:
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            if isinstance(message, str) and message.strip():
                return message.strip()
        nested = payload.get("payload")
        if nested is not None:
            nested_message = extract_error_message(nested)
            if nested_message:
                return nested_message
        message = payload.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    return ""


def _raise_upstream_error(status: int, payload: Any) -> None:
    text = json.dumps({"status": status, "payload": payload}, ensure_ascii=False)
    if status == 400:
        raise web.HTTPBadRequest(text=text, content_type="application/json")
    if status == 401:
        raise web.HTTPUnauthorized(text=text, content_type="application/json")
    if status == 403:
        raise web.HTTPForbidden(text=text, content_type="application/json")
    if status == 404:
        raise web.HTTPNotFound(text=text, content_type="application/json")
    if status == 409:
        raise web.HTTPConflict(text=text, content_type="application/json")
    if status == 429:
        raise web.HTTPTooManyRequests(text=text, content_type="application/json")
    raise web.HTTPBadGateway(text=text, content_type="application/json")


def list_log_files(logs_dir: Path) -> list[dict[str, Any]]:
    if not logs_dir.exists():
        return []
    files = [path for path in logs_dir.iterdir() if path.is_file()]
    files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return [
        {
            "name": path.name,
            "size": path.stat().st_size,
            "modified_at": _iso_timestamp(path),
        }
        for path in files
    ]


def read_log_excerpt(logs_dir: Path, name: str, max_lines: int = 200) -> dict[str, Any]:
    path = _safe_resolve_child(logs_dir, name)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(name)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    tail = lines[-max(1, min(max_lines, 500)) :]
    return {
        "name": path.name,
        "lines": tail,
        "size": path.stat().st_size,
        "modified_at": _iso_timestamp(path),
    }


def collect_skill_lanes(skills_dir: Path) -> list[dict[str, Any]]:
    lanes: list[dict[str, Any]] = []
    for lane_name in LANE_NAMES:
        lane_dir = skills_dir / lane_name
        files = []
        if lane_dir.exists():
            lane_files = [path for path in lane_dir.iterdir() if path.is_file()]
            lane_files.sort(key=lambda path: path.name.lower())
            files = [
                {
                    "name": path.name,
                    "size": path.stat().st_size,
                    "modified_at": _iso_timestamp(path),
                }
                for path in lane_files
            ]
        lanes.append(
            {
                "name": lane_name,
                "count": len(files),
                "files": files,
            }
        )
    return lanes


def read_weixin_status(data_dir: Path) -> dict[str, Any]:
    env = load_env_file(data_dir / ".env")
    account_id = env.get("WEIXIN_ACCOUNT_ID", "")
    configured = bool(account_id)
    allowed_users = [
        user.strip()
        for user in env.get("WEIXIN_ALLOWED_USERS", "").split(",")
        if user.strip()
    ]
    group_allowed_users = [
        user.strip()
        for user in env.get("WEIXIN_GROUP_ALLOWED_USERS", "").split(",")
        if user.strip()
    ]
    account_file = data_dir / "weixin" / "accounts" / f"{account_id}.json"
    saved_account: dict[str, Any] = {}
    if account_id and account_file.exists() and account_file.is_file():
        saved_account = json.loads(account_file.read_text(encoding="utf-8", errors="replace"))
    recent_chats: list[dict[str, Any]] = []
    activity_file = data_dir / "weixin" / "accounts" / f"{account_id}.activity.json"
    if account_id and activity_file.exists() and activity_file.is_file():
        try:
            payload = json.loads(activity_file.read_text(encoding="utf-8", errors="replace"))
            chats = payload.get("recent_chats", [])
            if isinstance(chats, list):
                recent_chats = chats[:5]
        except Exception:
            recent_chats = []

    login_persisted = bool(saved_account)
    if not configured:
        health = "unconfigured"
    elif not login_persisted:
        health = "needs_cli_login"
    else:
        health = "ready"

    return {
        "health": health,
        "configured": configured,
        "login_persisted": login_persisted,
        "account_id": account_id or None,
        "dm_policy": env.get("WEIXIN_DM_POLICY", "disabled"),
        "group_policy": env.get("WEIXIN_GROUP_POLICY", "disabled"),
        "allowed_users": allowed_users,
        "group_allowed_users": group_allowed_users,
        "home_channel": {
            "chat_id": env.get("WEIXIN_HOME_CHANNEL", ""),
            "name": env.get("WEIXIN_HOME_CHANNEL_NAME", ""),
        },
        "saved_at": saved_account.get("saved_at"),
        "base_url": saved_account.get("base_url") or env.get("WEIXIN_BASE_URL", ""),
        "login_command": "docker compose exec hermes hermes gateway setup",
        "recent_chats": recent_chats,
        "bind_target": recent_chats[0] if recent_chats else None,
    }


def build_overview_payload(
    hermes_health: dict[str, Any],
    jobs: list[dict[str, Any]],
    data_dir: Path,
) -> dict[str, Any]:
    log_files = list_log_files(data_dir / "logs")
    lanes = collect_skill_lanes(data_dir / "skills")
    paused = sum(1 for job in jobs if job.get("state") == "paused")
    active = sum(
        1
        for job in jobs
        if job.get("enabled", True) and job.get("state") not in {"paused", "completed"}
    )
    completed = sum(1 for job in jobs if job.get("state") == "completed")
    skill_total = sum(lane["count"] for lane in lanes)
    return {
        "hermes": hermes_health,
        "cron": {
            "total": len(jobs),
            "active": active,
            "paused": paused,
            "completed": completed,
        },
        "logs": {
            "count": len(log_files),
            "recent": log_files[:5],
        },
        "skills": {
            "total": skill_total,
            "lanes": lanes,
        },
        "weixin": read_weixin_status(data_dir),
    }


async def _fetch_json(session: ClientSession, method: str, url: str, api_key: str, **kwargs: Any) -> dict[str, Any]:
    headers = kwargs.pop("headers", {})
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    async with session.request(method, url, headers=headers, **kwargs) as response:
        payload = await response.json()
        if response.status >= 400:
            _raise_upstream_error(response.status, payload)
        return payload


async def _handle_index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(STATIC_DIR / "index.html")


async def _handle_health(_: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


async def _handle_overview(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    data_dir: Path = request.app["data_dir"]

    health_task = _fetch_json(session, "GET", f"{api_base}/health", api_key)
    jobs_task = _fetch_json(session, "GET", f"{api_base}/api/jobs?include_disabled=true", api_key)
    health_result, jobs_result = await asyncio.gather(health_task, jobs_task, return_exceptions=True)

    health_payload: dict[str, Any]
    jobs: list[dict[str, Any]]

    if isinstance(health_result, Exception):
        health_payload = {"status": "error", "error": str(health_result)}
    else:
        health_payload = health_result

    if isinstance(jobs_result, Exception):
        jobs = []
        health_payload = {
            **health_payload,
            "jobs_error": str(jobs_result),
        }
    else:
        jobs = jobs_result.get("jobs", [])

    return web.json_response(build_overview_payload(health_payload, jobs, data_dir))


async def _handle_jobs(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    payload = await _fetch_json(session, "GET", f"{api_base}/api/jobs?include_disabled=true", api_key)
    return web.json_response(payload)


async def _handle_job_action(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    job_id = request.match_info["job_id"]
    action = request.match_info["action"]
    if action not in {"pause", "resume", "run"}:
        raise web.HTTPNotFound()
    payload = await _fetch_json(session, "POST", f"{api_base}/api/jobs/{job_id}/{action}", api_key)
    return web.json_response(payload)


async def _handle_tasks(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    payload = await _fetch_json(session, "GET", f"{api_base}/api/tasks?limit=50", api_key)
    return web.json_response(payload)


async def _handle_task_create(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    body = await request.json()
    payload = await _fetch_json(session, "POST", f"{api_base}/api/tasks", api_key, json=body)
    return web.json_response(payload, status=201)


async def _handle_task_detail(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    task_id = request.match_info["task_id"]
    payload = await _fetch_json(session, "GET", f"{api_base}/api/tasks/{task_id}", api_key)
    return web.json_response(payload)


async def _handle_task_action(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    task_id = request.match_info["task_id"]
    action = request.match_info["action"]
    if action not in {"pause", "resume", "cancel", "amend"}:
        raise web.HTTPNotFound()
    body = await request.json() if action == "amend" else None
    payload = await _fetch_json(session, "POST", f"{api_base}/api/tasks/{task_id}/{action}", api_key, json=body)
    return web.json_response(payload)


async def _handle_threads(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    limit = request.query.get("limit", "50")
    payload = await _fetch_json(session, "GET", f"{api_base}/api/threads?limit={limit}", api_key)
    return web.json_response(payload)


async def _handle_thread_create(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    body = await request.json()
    payload = await _fetch_json(session, "POST", f"{api_base}/api/threads", api_key, json=body)
    return web.json_response(payload, status=201)


async def _handle_thread_detail(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    thread_id = request.match_info["thread_id"]
    payload = await _fetch_json(session, "GET", f"{api_base}/api/threads/{thread_id}", api_key)
    return web.json_response(payload)


async def _handle_thread_message(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    thread_id = request.match_info["thread_id"]
    body = await request.json()
    payload = await _fetch_json(
        session,
        "POST",
        f"{api_base}/api/threads/{thread_id}/messages",
        api_key,
        json=body,
    )
    return web.json_response(payload, status=201)


async def _handle_thread_action(request: web.Request) -> web.Response:
    session: ClientSession = request.app["http_session"]
    api_base = request.app["hermes_api_base"]
    api_key = request.app["hermes_api_key"]
    thread_id = request.match_info["thread_id"]
    action = request.match_info["action"]
    if action not in {"pause", "resume", "cancel", "amend", "request_approval", "approve", "deny", "bind_weixin"}:
        raise web.HTTPNotFound()
    body = await request.json() if request.can_read_body else None
    payload = await _fetch_json(
        session,
        "POST",
        f"{api_base}/api/threads/{thread_id}/{action}",
        api_key,
        json=body,
    )
    return web.json_response(payload)


async def _handle_logs(request: web.Request) -> web.Response:
    data_dir: Path = request.app["data_dir"]
    return web.json_response({"logs": list_log_files(data_dir / "logs")})


async def _handle_log_detail(request: web.Request) -> web.Response:
    data_dir: Path = request.app["data_dir"]
    max_lines = int(request.query.get("tail", "200"))
    try:
        payload = read_log_excerpt(data_dir / "logs", request.match_info["name"], max_lines=max_lines)
    except FileNotFoundError:
        raise web.HTTPNotFound(text="log file not found")
    except ValueError as exc:
        raise web.HTTPBadRequest(text=str(exc))
    return web.json_response(payload)


async def _handle_skills(request: web.Request) -> web.Response:
    data_dir: Path = request.app["data_dir"]
    lanes = collect_skill_lanes(data_dir / "skills")
    return web.json_response({"lanes": lanes})


async def _handle_weixin(request: web.Request) -> web.Response:
    data_dir: Path = request.app["data_dir"]
    return web.json_response(read_weixin_status(data_dir))


async def _on_startup(app: web.Application) -> None:
    app["http_session"] = ClientSession()


async def _on_cleanup(app: web.Application) -> None:
    session: ClientSession = app["http_session"]
    await session.close()


def create_app() -> web.Application:
    app = web.Application()
    app["hermes_api_base"] = os.getenv("HERMES_API_BASE_URL", "http://hermes:8642").rstrip("/")
    app["hermes_api_key"] = os.getenv("HERMES_API_KEY", "hermes-local-dev")
    app["data_dir"] = Path(os.getenv("HERMES_DATA_DIR", "/opt/data"))

    app.router.add_get("/", _handle_index)
    app.router.add_get("/health", _handle_health)
    app.router.add_get("/api/overview", _handle_overview)
    app.router.add_get("/api/jobs", _handle_jobs)
    app.router.add_post("/api/jobs/{job_id}/{action}", _handle_job_action)
    app.router.add_get("/api/tasks", _handle_tasks)
    app.router.add_post("/api/tasks", _handle_task_create)
    app.router.add_get("/api/tasks/{task_id}", _handle_task_detail)
    app.router.add_post("/api/tasks/{task_id}/{action}", _handle_task_action)
    app.router.add_get("/api/threads", _handle_threads)
    app.router.add_post("/api/threads", _handle_thread_create)
    app.router.add_get("/api/threads/{thread_id}", _handle_thread_detail)
    app.router.add_post("/api/threads/{thread_id}/messages", _handle_thread_message)
    app.router.add_post("/api/threads/{thread_id}/{action}", _handle_thread_action)
    app.router.add_get("/api/logs", _handle_logs)
    app.router.add_get("/api/logs/{name}", _handle_log_detail)
    app.router.add_get("/api/skills", _handle_skills)
    app.router.add_get("/api/weixin", _handle_weixin)
    app.router.add_static("/static/", STATIC_DIR)
    app.on_startup.append(_on_startup)
    app.on_cleanup.append(_on_cleanup)
    return app


def main() -> None:
    app = create_app()
    web.run_app(
        app,
        host=os.getenv("CONSOLE_HOST", "0.0.0.0"),
        port=int(os.getenv("CONSOLE_PORT", "3001")),
    )


if __name__ == "__main__":
    main()
