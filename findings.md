# Findings

## Day 4+

- 搜索能力已补齐到 Tavily 路线：`/opt/data/config.yaml` 中 `web.backend=tavily`，`web` 工具已重新启用。
- 真实搜索验证通过：使用 `web_search` 检索 Tavily API 并返回 `SEARCH_OK`，说明 API key、工具启用和模型调用链路均正常。
- 浏览器自动化已补齐到 Docker 内本地 Chromium 路线：`Dockerfile.mvp` 现已包含 Node.js 运行时、`agent-browser` 依赖与 Playwright Chromium 安装。
- `docker-compose.yml` 已为 `hermes` 服务增加 `shm_size: 1gb`，避免浏览器运行时因共享内存不足而失败。
- `hermes doctor` 现在把 `Node.js`、`agent-browser (Node.js)` 和 `browser` 工具都判定为可用。
- 真实浏览器验证通过：用 `browser_navigate` 打开 `https://example.com` 并返回 `BROWSER_OK`。
- 外部长期记忆已切换到 `holographic` provider，`hermes memory status` 和 `hermes doctor` 都确认其为 active / available。
- `holographic` 使用本地 SQLite 数据库 `/opt/data/memory_store.db`，当前已经成功创建并写入事实记录。
- 跨会话验证通过：先用 `fact_store` 写入“用户默认输出语言是中文”，再在新会话中检索并返回 `FACT_RECALLED`。
- 当前路线的特点是“本地、无额外 API key、稳定”，但更偏事实库和结构化检索，不像 Honcho 那样偏用户建模与 dialectic 记忆。
- 当前运行模型为 `gpt-5.4`，provider 为 `custom`，DashScope 连通性已通过 doctor 校验。
- CLI 工具面已收敛为 `terminal/file/code_execution/vision/tts/skills/todo/memory/session_search/clarify/delegation/cronjob`。
- `/opt/data/skills` 已具备 `core / experimental / learned / deprecated` 泳道与治理文件。
- `/opt/data/memories/USER.md` 已存在，说明 built-in memory 已初始化。
- 内置 memory 能把偏好写入 `/opt/data/memories/USER.md`，但新会话中的即时召回不稳定，说明“已持久化”与“立刻稳定读取”仍有差距。
- `compression.threshold` 已从默认值调到 `0.12`，避免 `gpt-5.4` 下持续出现 compression 上下文告警。
- `skills-weekly-review` 在 2026-04-18 11:13 成功执行，并生成 `/opt/data/plans/skills-audit-2026-04-18.md`。
- `skills-session-miner` 的根因不是 cron 框架本身，而是原始任务过重且没有 job 级模型固定：CLI 入口之前无法把 `model/provider/base_url` 传给 cron job，导致自进化任务跟主聊天流共享默认路线。
- 已补齐 `hermes cron create/edit` 的 `--model / --provider / --base-url` 参数链路，底层原本支持的 per-job runtime override 现在终于能从 CLI 用起来。
- 新增 `/opt/data/scripts/recent_sessions_digest.py` 路线：session miner 先读取最近 session 摘要，再最多深挖少量候选会话，避免一上来“审全部历史”。
- `skills-session-miner` 当前已固定为 `provider=alibaba`、`model=qwen3.6-plus`、`script=recent_sessions_digest.py`、`schedule=every 24h`。
- 手动触发验证通过：`skills-session-miner` 不再卡在 `starting API call #1`，而是成功完成一次分析，并写出 `/opt/data/plans/skill-review-2026-04-18.md`。
- 当前 cron 列表显示两个自进化 job 都为 `ok`：`skills-session-miner` 和 `skills-weekly-review`。
- `OPENAI_API_KEY` 的尖括号包装是主模型认证异常的直接根因；去掉后主模型恢复可用。
- OpenAI 当前还能完成普通对话，但在 cron 验证中出现 `quota exceeded`，说明额度/计费侧仍需用户关注。
- 默认 `API_SERVER_KEY=hermes-local-dev` 已被替换成强随机值，并同步到 Hermes、Open WebUI、console。
- 新备份已生成：`/Users/achirs/hermes-agent/hermes-data-backup-day6.tgz`。
