from pathlib import Path

from aiohttp import web

from deploy.hermes.console.app import (
    build_overview_payload,
    collect_skill_lanes,
    create_app,
    extract_error_message,
    load_env_file,
    _raise_upstream_error,
    read_log_excerpt,
    read_weixin_status,
)


def test_collect_skill_lanes_groups_files_by_lane(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    for lane in ("core", "experimental", "learned", "deprecated"):
        (skills_dir / lane).mkdir(parents=True)
    (skills_dir / "core" / "alpha.md").write_text("# alpha\n", encoding="utf-8")
    (skills_dir / "experimental" / "beta.md").write_text("# beta\n", encoding="utf-8")

    lanes = collect_skill_lanes(skills_dir)

    assert [lane["name"] for lane in lanes] == ["core", "experimental", "learned", "deprecated"]
    assert lanes[0]["count"] == 1
    assert lanes[0]["files"][0]["name"] == "alpha.md"
    assert lanes[1]["count"] == 1
    assert lanes[1]["files"][0]["name"] == "beta.md"
    assert lanes[2]["count"] == 0


def test_read_log_excerpt_rejects_path_traversal(tmp_path: Path) -> None:
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()

    try:
        read_log_excerpt(logs_dir, "../secrets.txt")
    except ValueError as exc:
        assert "Invalid log file name" in str(exc)
    else:
        raise AssertionError("expected traversal to be rejected")


def test_read_log_excerpt_returns_latest_lines(tmp_path: Path) -> None:
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    (logs_dir / "agent.log").write_text("1\n2\n3\n4\n", encoding="utf-8")

    excerpt = read_log_excerpt(logs_dir, "agent.log", max_lines=2)

    assert excerpt["name"] == "agent.log"
    assert excerpt["lines"] == ["3", "4"]


def test_build_overview_payload_combines_api_and_filesystem_data(tmp_path: Path) -> None:
    data_dir = tmp_path
    logs_dir = data_dir / "logs"
    logs_dir.mkdir()
    (logs_dir / "agent.log").write_text("hello\n", encoding="utf-8")

    skills_dir = data_dir / "skills" / "experimental"
    skills_dir.mkdir(parents=True)
    (skills_dir / "candidate.md").write_text("# candidate\n", encoding="utf-8")

    payload = build_overview_payload(
        hermes_health={"status": "ok"},
        jobs=[
            {"id": "1", "state": "paused"},
            {"id": "2", "state": "scheduled"},
        ],
        data_dir=data_dir,
    )

    assert payload["hermes"]["status"] == "ok"
    assert payload["cron"]["total"] == 2
    assert payload["cron"]["paused"] == 1
    assert payload["logs"]["count"] == 1
    assert payload["skills"]["total"] == 1


def test_load_env_file_reads_simple_key_value_pairs(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "WEIXIN_ACCOUNT_ID=wx-123\nWEIXIN_DM_POLICY=allowlist\n# comment\nEMPTY=\n",
        encoding="utf-8",
    )

    loaded = load_env_file(env_file)

    assert loaded["WEIXIN_ACCOUNT_ID"] == "wx-123"
    assert loaded["WEIXIN_DM_POLICY"] == "allowlist"
    assert loaded["EMPTY"] == ""


def test_read_weixin_status_reports_config_and_saved_login(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "WEIXIN_ACCOUNT_ID=wx-123",
                "WEIXIN_DM_POLICY=allowlist",
                "WEIXIN_ALLOWED_USERS=user_a,user_b",
                "WEIXIN_GROUP_POLICY=disabled",
                "WEIXIN_HOME_CHANNEL=filehelper",
                "WEIXIN_HOME_CHANNEL_NAME=Hermes Home",
            ]
        ),
        encoding="utf-8",
    )
    accounts_dir = tmp_path / "weixin" / "accounts"
    accounts_dir.mkdir(parents=True)
    (accounts_dir / "wx-123.json").write_text(
        '{"token":"secret-token","base_url":"https://ilinkai.weixin.qq.com","saved_at":"2026-04-12T12:00:00Z"}',
        encoding="utf-8",
    )
    (accounts_dir / "wx-123.activity.json").write_text(
        '{"recent_chats":[{"chat_id":"wx-chat-1","user_id":"user-a","chat_type":"dm","last_seen_at":1712900000.0}]}',
        encoding="utf-8",
    )

    status = read_weixin_status(tmp_path)

    assert status["configured"] is True
    assert status["login_persisted"] is True
    assert status["account_id"] == "wx-123"
    assert status["dm_policy"] == "allowlist"
    assert status["allowed_users"] == ["user_a", "user_b"]
    assert status["home_channel"]["chat_id"] == "filehelper"
    assert status["saved_at"] == "2026-04-12T12:00:00Z"
    assert status["bind_target"]["chat_id"] == "wx-chat-1"


def test_read_weixin_status_reports_missing_login_when_account_file_absent(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("WEIXIN_ACCOUNT_ID=wx-456\n", encoding="utf-8")

    status = read_weixin_status(tmp_path)

    assert status["configured"] is True
    assert status["login_persisted"] is False
    assert status["health"] == "needs_cli_login"


def test_extract_error_message_finds_nested_upstream_error() -> None:
    payload = {
        "status": 400,
        "payload": {
            "error": {
                "message": "Weixin notifications are enabled but no Weixin target is configured.",
                "code": "missing_weixin_target",
            }
        },
    }

    assert extract_error_message(payload) == "Weixin notifications are enabled but no Weixin target is configured."


def test_raise_upstream_error_preserves_client_status() -> None:
    try:
        _raise_upstream_error(400, {"error": {"message": "bad request"}})
    except web.HTTPBadRequest as exc:
        assert exc.status == 400
        assert "bad request" in exc.text
    else:
        raise AssertionError("expected upstream 400 to become HTTPBadRequest")


def test_create_app_registers_thread_proxy_routes() -> None:
    app = create_app()
    resources = {getattr(resource, "canonical", None) for resource in app.router.resources()}

    assert "/api/threads" in resources
    assert "/api/threads/{thread_id}" in resources
    assert "/api/threads/{thread_id}/messages" in resources
    assert "/api/threads/{thread_id}/{action}" in resources
