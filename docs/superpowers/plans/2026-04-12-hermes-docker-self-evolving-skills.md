# Hermes Docker + Self-Evolving Skills Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy Hermes Agent in Docker as a long-running service with persistent state, background execution, cron-driven automations, log management, and a guarded self-evolving Skills pipeline.

**Architecture:** Run Hermes inside a container with `HERMES_HOME` mounted to a persistent volume and `hermes gateway` as the long-running control plane. Build a self-evolving Skills loop around Hermes's existing memory, session search, cron, and skills directories so the agent can propose, review, and promote learned skills safely over time.

**Tech Stack:** Docker, Docker Compose, Hermes gateway/cron, mounted `HERMES_HOME`, YAML config, structured logs, cron jobs, skills directories, optional reverse proxy.

---

## File/Module Map

- Existing: `/Users/achirs/hermes-agent/Dockerfile`
  Responsibility: Base container image, Hermes install, `HERMES_HOME=/opt/data`, entrypoint.
- Existing: `/Users/achirs/hermes-agent/docker/entrypoint.sh`
  Responsibility: Container boot logic.
- Existing: `/Users/achirs/hermes-agent/cron/jobs.py`
  Responsibility: Cron job storage and skill-aware job definitions.
- Existing: `/Users/achirs/hermes-agent/cron/scheduler.py`
  Responsibility: Scheduled execution loop and persisted job output.
- Existing: `/Users/achirs/hermes-agent/agent/skill_commands.py`
  Responsibility: Skill discovery from `~/.hermes/skills`.
- Existing: `/Users/achirs/hermes-agent/tools/skills_sync.py`
  Responsibility: Seed bundled skills.
- Create: `/Users/achirs/hermes-agent/docker-compose.yml`
  Responsibility: Long-running Hermes service, mounted volumes, restart policy, env wiring.
- Create: `/Users/achirs/hermes-agent/deploy/hermes/.env.example`
  Responsibility: Deployment-time environment template for containerized Hermes.
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`
  Responsibility: Operator runbook for Docker deployment, persistence, upgrades, rollback.
- Create: `/Users/achirs/hermes-agent/deploy/hermes/bootstrap-skills.sh`
  Responsibility: Initialize skills directory layout and seed governance files into mounted `HERMES_HOME`.
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/README.md`
  Responsibility: Explain `core`, `experimental`, `learned`, and `deprecated` skill lanes.
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/policies/SKILL_GOVERNANCE.md`
  Responsibility: Rules for when Hermes may create, update, promote, or deprecate skills.
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/policies/SKILL_REVIEW_CHECKLIST.md`
  Responsibility: Human review checklist before promoting a learned skill.
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/templates/learned-skill-template.md`
  Responsibility: Standard format for auto-proposed skills.
- Create: `/Users/achirs/hermes-agent/deploy/hermes/cron/self-evolution-jobs.md`
  Responsibility: Document the cron jobs that run skill extraction, review, and cleanup.
- Optional later: `/Users/achirs/hermes-agent/deploy/hermes/nginx.conf`
  Responsibility: Reverse proxy for future web control plane / HTTPS.

## Phase 0: Operating Model

### Task 1: Lock deployment scope and trust boundaries

**Files:**
- Modify: `/Users/achirs/hermes-agent/docs/superpowers/plans/2026-04-12-hermes-docker-self-evolving-skills.md`
- Create later: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Define deployment mode as single-tenant first.
- [ ] State that the container is a long-running personal agent, not a multi-user SaaS.
- [ ] State that skill evolution is human-gated for promotion and automatic only for proposal generation.
- [ ] Freeze the first release scope to:
  - Dockerized Hermes runtime
  - Persistent `HERMES_HOME`
  - `hermes gateway` background operation
  - Cron-based self-evolution workflow
  - Log visibility and retention
  - Security restrictions for execution and skill promotion

### Task 2: Define persistent state layout

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Treat `/opt/data` as the only mutable container state.
- [ ] Persist at minimum:
  - `/opt/data/config.yaml`
  - `/opt/data/.env`
  - `/opt/data/logs/`
  - `/opt/data/sessions/`
  - `/opt/data/cron/`
  - `/opt/data/memories/`
  - `/opt/data/skills/`
  - `/opt/data/state.db`
- [ ] Separate operator-managed files from agent-generated files:
  - Operator-managed: `.env`, `config.yaml`, governance docs
  - Agent-generated: `sessions`, `logs`, `memories`, `experimental/learned skills`

## Phase 1: Docker Runtime

### Task 3: Add Docker Compose for persistent service management

**Files:**
- Create: `/Users/achirs/hermes-agent/docker-compose.yml`
- Create: `/Users/achirs/hermes-agent/deploy/hermes/.env.example`

- [ ] Define a `hermes` service that builds from the repo Dockerfile.
- [ ] Mount a named volume or bind mount into `/opt/data`.
- [ ] Set restart policy to `unless-stopped`.
- [ ] Expose only the ports actually needed later; for initial release, no public ports are required if using CLI/gateway only.
- [ ] Pass environment from a deployment-scoped `.env`.
- [ ] Keep container filesystem otherwise immutable except for the mounted volume.

- [ ] Recommended compose shape:

```yaml
services:
  hermes:
    build:
      context: .
      dockerfile: Dockerfile
    container_name: hermes-agent
    restart: unless-stopped
    env_file:
      - ./deploy/hermes/.env
    environment:
      HERMES_HOME: /opt/data
      PYTHONUNBUFFERED: "1"
    volumes:
      - hermes_data:/opt/data
      - ./:/opt/hermes:ro
    command: ["hermes", "gateway"]

volumes:
  hermes_data:
```

- [ ] Decide before implementation whether the repo mount should be `ro` bind mount for rapid iteration or image-only for production stability.

### Task 4: Normalize container boot behavior

**Files:**
- Modify: `/Users/achirs/hermes-agent/docker/entrypoint.sh`
- Create: `/Users/achirs/hermes-agent/deploy/hermes/bootstrap-skills.sh`

- [ ] Ensure entrypoint creates the full `/opt/data` directory tree on first boot.
- [ ] Ensure `.env`, `config.yaml`, `SOUL.md`, `skills/`, `memories/`, `logs/`, `sessions/`, and `cron/` exist before starting Hermes.
- [ ] Call a bootstrap script that seeds skill governance docs and directory structure only if missing.
- [ ] Ensure the entrypoint ends by `exec`-ing Hermes so signals and restarts work cleanly.

### Task 5: Define upgrade and rollback workflow

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Document image rebuild and restart flow.
- [ ] Document that `hermes_data` is the rollback-safe state boundary.
- [ ] Require backup of `/opt/data` before upgrades that touch cron/skill governance.
- [ ] Provide operator commands for:
  - build
  - up
  - logs
  - restart
  - rollback to previous image tag

## Phase 2: Long-Running Hermes Service

### Task 6: Standardize on `hermes gateway` as the long-running control plane

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Use `hermes gateway` as the primary background process because cron is already tied to the gateway tick loop.
- [ ] Treat interactive `hermes` TUI sessions as optional operators' consoles, not as the primary daemon.
- [ ] Document that all recurring jobs and asynchronous automations depend on the gateway being alive.

### Task 7: Add health and status checks

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Use existing gateway PID/runtime status behavior to define health checks.
- [ ] Standardize operator checks:
  - `docker compose ps`
  - `docker compose logs -f hermes`
  - `docker compose exec hermes hermes doctor`
  - `docker compose exec hermes hermes status`
- [ ] Add a lightweight container healthcheck later if needed, based on `hermes status` or gateway pid/state file presence.

## Phase 3: Self-Evolving Skills Model

### Task 8: Create skill lanes and promotion policy

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/README.md`
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/policies/SKILL_GOVERNANCE.md`

- [ ] Create four logical lanes under the mounted skills root:
  - `core/`
  - `experimental/`
  - `learned/`
  - `deprecated/`
- [ ] Define lane semantics:
  - `core`: manually curated, never auto-edited
  - `experimental`: auto-proposed skills waiting for review
  - `learned`: reviewed skills approved for normal use
  - `deprecated`: disabled or retired skills kept for audit
- [ ] Require that automatic generation may only write to `experimental/`.
- [ ] Require human review before promotion into `learned/`.

### Task 9: Define what counts as “self-evolution”

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/policies/SKILL_GOVERNANCE.md`

- [ ] Treat self-evolution as a controlled loop:
  - Observe tasks
  - Detect repetition or successful multi-step workflows
  - Draft a new or revised skill
  - Review it
  - Promote, revise, or reject
- [ ] Explicitly ban these from auto-evolution:
  - Security policy changes
  - Approval allowlist expansion
  - Credential management
  - Dangerous command bypass
  - Changes to `core` skills without human review

### Task 10: Standardize learned skill document format

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/templates/learned-skill-template.md`

- [ ] Require each learned skill to include:
  - Name
  - Purpose
  - Trigger conditions
  - Non-trigger conditions
  - Ordered workflow
  - Required tools
  - Safety notes
  - Source sessions / examples
  - Review status
  - Last updated timestamp
- [ ] Ensure skills are auditable and diff-friendly.

## Phase 4: Automation Loop for Skill Evolution

### Task 11: Add cron jobs that propose candidate skills

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/cron/self-evolution-jobs.md`

- [ ] Create one recurring cron job for session mining.
- [ ] The session-mining job should:
  - scan recent sessions
  - identify repeated tasks or successful multi-step workflows
  - draft a candidate skill into `experimental/`
  - attach metadata linking back to source sessions
- [ ] Limit generation frequency to avoid noisy skill spam.
- [ ] Start conservative: daily or twice-daily runs, not continuous generation.

### Task 12: Add cron jobs that review and prune skills

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/cron/self-evolution-jobs.md`

- [ ] Create a separate weekly review job that:
  - summarizes new experimental skills
  - flags duplicates
  - suggests merges
  - suggests deprecation for low-value skills
- [ ] Keep review and generation as separate jobs so operator oversight stays simple.

### Task 13: Use existing Hermes capabilities in the loop

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/policies/SKILL_GOVERNANCE.md`

- [ ] Use existing Hermes building blocks instead of inventing new state stores:
  - session history in `sessions/`
  - session search / SQLite state
  - `memories/` for long-term summaries
  - `skills/` as the artifact store
  - cron for scheduling
- [ ] Avoid creating a second memory system outside Hermes unless metrics later prove the need.

## Phase 5: Logging, Observability, and Review

### Task 14: Define log surfaces

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Treat these as primary observability surfaces:
  - container stdout/stderr
  - `/opt/data/logs/agent.log`
  - `/opt/data/logs/errors.log`
  - `/opt/data/logs/gateway.log` if separately emitted
  - cron job output artifacts
- [ ] Document how operators inspect each one.

### Task 15: Add skill-audit logging requirements

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/policies/SKILL_GOVERNANCE.md`

- [ ] Require every auto-generated skill event to record:
  - source session ids
  - generation timestamp
  - model used
  - reason for generation
  - promotion/rejection decision
- [ ] Keep these records inside the mounted volume so audits survive container replacement.

### Task 16: Define retention and cleanup

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Set retention expectations for:
  - logs
  - session history
  - deprecated skills
  - experimental skill drafts
- [ ] Decide whether to rotate logs inside the container or externally via the runtime.

## Phase 6: Security and Guardrails

### Task 17: Restrict what the container can touch

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Run with only the mounted state volume writable.
- [ ] Avoid mounting the full host filesystem into Hermes.
- [ ] If task execution needs host directories, mount only narrow workspaces explicitly.
- [ ] Prefer read-only source mount in production.

### Task 18: Keep approval and dangerous actions human-gated

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/skills/policies/SKILL_GOVERNANCE.md`

- [ ] Keep dangerous command approval enabled.
- [ ] Do not let self-evolving skills silently widen allowlists.
- [ ] Require manual review for any skill that:
  - shells out
  - writes outside task workspace
  - touches deployment files
  - changes auth, networking, or execution policy

### Task 19: Prepare for future browser/Web control plane safely

**Files:**
- Optional later: `/Users/achirs/hermes-agent/deploy/hermes/nginx.conf`
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Keep the Docker design compatible with a future browser UI by reserving the pattern:
  - Hermes runtime container
  - optional web control-plane container
  - optional reverse proxy
- [ ] Require authentication, TLS, and role separation before exposing anything publicly.
- [ ] Do not expose raw logs, `.env`, or skill drafts directly over HTTP.

## Phase 7: Operator Workflow

### Task 20: Define day-1 bootstrap sequence

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Build image.
- [ ] Start container with mounted volume.
- [ ] Run `hermes doctor` inside container.
- [ ] Complete `hermes setup` or copy prepared `config.yaml` and `.env`.
- [ ] Verify `hermes gateway` is stable.
- [ ] Seed governance docs and lane directories.
- [ ] Create first low-risk self-evolution cron job in paused mode.

### Task 21: Define day-2 operations

**Files:**
- Create: `/Users/achirs/hermes-agent/deploy/hermes/README.md`

- [ ] Daily:
  - check gateway health
  - inspect recent logs
  - review experimental skills
- [ ] Weekly:
  - approve/reject/promote candidate skills
  - prune duplicates
  - back up mounted volume
  - inspect cron outcomes
- [ ] Monthly:
  - rotate logs
  - clean deprecated skills
  - update image and dependencies

## Phase 8: Success Criteria

### Task 22: Define MVP acceptance criteria

**Files:**
- Modify: `/Users/achirs/hermes-agent/docs/superpowers/plans/2026-04-12-hermes-docker-self-evolving-skills.md`

- [ ] Hermes runs in Docker with persistent state across restarts.
- [ ] `hermes gateway` survives restarts and continues ticking cron.
- [ ] Skills, memories, sessions, and logs survive container replacement.
- [ ] Hermes can generate candidate skills into `experimental/`.
- [ ] No candidate skill auto-promotes into `learned/` without review.
- [ ] Operators can inspect logs and trace where each learned skill came from.
- [ ] Dangerous command policies are not weakened by the evolution loop.

## Recommended Implementation Order

1. Docker Compose + persistent volume
2. Entry-point bootstrap and operator runbook
3. Gateway health checks and log conventions
4. Skill directory lanes + governance docs
5. Candidate-skill cron job
6. Review/prune cron job
7. Audit logging + retention
8. Optional future browser control plane

## Notes for the Implementer

- Reuse Hermes’s existing gateway/cron design instead of building a second scheduler.
- Reuse Hermes’s existing skill discovery from `~/.hermes/skills`.
- Keep the first release single-user and review-gated.
- Treat browser/Web UI as a later layer on top of a stable Dockerized runtime, not as part of the MVP.
