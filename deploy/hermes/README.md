# Hermes Docker MVP

This deployment packages Hermes as a long-running Docker service with persistent state, a guarded self-evolving Skills workflow, an Open WebUI chat frontend, and a lightweight browser console for ops.

## What This MVP Includes

- Docker Compose service for Hermes
- Open WebUI browser chat frontend on `http://127.0.0.1:3000`
- Lightweight browser console on `http://127.0.0.1:3001`
- Persistent `HERMES_HOME` volume at `/opt/data`
- `hermes gateway` as the long-running process
- Hermes API server for browser frontends on internal port `8642`
- Bootstrap of persistent directories, config files, and skill governance docs
- Skills lanes for `core`, `experimental`, `learned`, and `deprecated`

## Directory Model

Persistent state lives in `/opt/data` inside the container:

- `config.yaml`
- `.env`
- `logs/`
- `sessions/`
- `cron/`
- `memories/`
- `skills/`
- `state.db`

Operator-managed files:

- `/opt/data/.env`
- `/opt/data/config.yaml`
- `/opt/data/skills/policies/*`
- `/opt/data/skills/templates/*`

Agent-generated files:

- `/opt/data/logs/*`
- `/opt/data/sessions/*`
- `/opt/data/memories/*`
- `/opt/data/cron/*`
- `/opt/data/skills/experimental/*`

## First-Time Setup

1. Copy `deploy/hermes/.env.example` to `deploy/hermes/.env`.
2. Add at least one provider credential.
3. If you already have a working local Hermes profile, seed it into Docker:

```bash
./deploy/hermes/seed-from-local.sh
```

This copies local `auth.json`, `config.yaml`, `SOUL.md`, and `.env` into the ignored `deploy/hermes/seed/` directory. On first container boot, those files are copied into the mounted `/opt/data` volume if the target files do not already exist.
4. Build and start Hermes:

```bash
docker compose up -d --build
```

5. Verify container health and browser services:

```bash
docker compose ps
docker compose logs -f hermes
docker compose exec hermes hermes doctor
docker compose exec hermes hermes status
./deploy/hermes/verify-deployment.sh
./deploy/hermes/verify-cron.sh
./deploy/hermes/verify-browser-stack.sh
```

Note: in Docker mode, `hermes status` may still report `Gateway Service: stopped` because that check is geared toward systemd/host service management. Treat `docker compose ps`, container logs, and the container process list as the source of truth for the foreground gateway process.
`./deploy/hermes/verify-cron.sh` creates a temporary recurring job, forces one scheduler tick, confirms `last_status=ok`, and removes the proof job.
The browser console talks to Hermes over the internal Docker network and reads `/opt/data` in read-only mode for logs and skills. Open WebUI also uses the internal API server and stays decoupled from whichever model/provider Hermes is using.

## Personal Weixin Entry

This first version uses CLI QR login for the initial personal Weixin binding and the browser console for read-only visibility.

1. Set `WEIXIN_ACCOUNT_ID` and related `WEIXIN_*` values in `deploy/hermes/.env` if they are not already present in your seeded profile.
2. Run the one-time login flow:

```bash
docker compose exec hermes hermes gateway setup
```

3. Scan the QR code in the container terminal and finish the iLink Bot login flow.
4. Hermes persists the login under `/opt/data/weixin/accounts/`, so normal container restarts do not require another scan.
5. Open the browser console on `http://127.0.0.1:3001` to check:
   - login status
   - DM and group allowlist settings
   - home channel configuration
   - whether the saved login is healthy or still needs CLI setup

The browser console does not perform QR login itself in this MVP; it only surfaces status and the operator command to run when login is missing.
For personal control, the recommended setting is `WEIXIN_DM_POLICY=pairing`, which lets Hermes return a one-time pairing code in DMs and keeps group replies disabled by default.

## Browser Tasks And Weixin Control

The browser console now includes an `Activity / Tasks` area. Tasks created there get a stable `task_id` and run through the Hermes API server.

- Browser: open `http://127.0.0.1:3001`, create a task, and optionally turn on `Sync updates to Weixin`
- Weixin: use the same task ID to monitor or control the task

Supported Weixin commands:

- `任务列表`
- `任务 <task_id>`
- `追加 <task_id> <新的要求>`
- `任务 <task_id> 追加要求：<新的要求>`
- `暂停 <task_id>`
- `继续 <task_id>`
- `取消 <task_id>`

The first implementation treats `暂停` as an interrupt plus task pause marker, and `继续` as a new run against the same Hermes session so the task can keep going with preserved context.
Appending a new requirement keeps the same `task_id`, interrupts the current run if needed, and starts a fresh run on the same Hermes session with the original prompt, latest progress, and the new operator instruction combined.
If `Sync updates to Weixin` is enabled, Hermes also pushes task lifecycle updates there, including started, waiting for approval, resumed, failed, completed, and cancelled.

## Day-2 Operations

Common commands:

```bash
docker compose logs -f hermes
docker compose logs -f open-webui
docker compose logs -f console
docker compose restart hermes
docker compose restart open-webui console
docker compose exec hermes hermes doctor
docker compose exec hermes hermes status
docker compose exec hermes hermes cron list
```

Run the Docker MVP test target without adding test dependencies to the production container:

```bash
docker compose --profile test run --rm hermes-test
```

Run a focused Docker test subset:

```bash
docker compose --profile test run --rm hermes-test ./.venv/bin/python -m pytest tests/gateway/test_thread_hub.py -q
```

Create the initial self-evolution cron jobs in paused mode:

```bash
./deploy/hermes/setup-self-evolution-cron.sh
```

## Upgrade and Rollback

Before upgrading, back up the mounted Hermes state:

```bash
docker compose down
docker run --rm -v hermes-agent_hermes_data:/data -v "$PWD":/backup alpine \
  tar czf /backup/hermes-data-backup.tgz -C /data .
```

Upgrade:

```bash
docker compose up -d --build
```

Rollback strategy:

- Restore the previous image tag or git revision
- Restore the `/opt/data` backup if schema-sensitive changes were introduced

## Skills Evolution Guardrails

- Auto-generated skills may only land in `skills/experimental/`
- Promotion into `skills/learned/` requires human review
- `skills/core/` is reserved for curated skills and must not be auto-edited
- Security policy and approval behavior must not be changed by generated skills

## Future Extensions

This layout is intentionally compatible with a later browser control plane or reverse proxy, but this MVP does not expose any HTTP surface.
