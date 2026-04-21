# Progress Log

## 2026-04-18

- 为 Day 3-4 搜索能力选择 Tavily 作为单一 provider，并把运行时 `web.backend` 设为 `tavily`。
- 将 Tavily API key 写入 `deploy/hermes/.env` 和容器内 `/opt/data/.env`，重启 `hermes` 与 `console`。
- 重新启用 `web` 工具集，并通过 `hermes doctor` 确认 `web` 已恢复为可用状态。
- 执行真实搜索验证：`web_search` 检索 Tavily API 成功返回 `SEARCH_OK`。
- 为浏览器自动化改造 `Dockerfile.mvp`：改用多阶段 Node 运行时复制，安装 `agent-browser` 依赖并在镜像构建时下载 Playwright Chromium。
- 为 `hermes` 服务增加 `shm_size: 1gb`，降低 Chromium 在 Docker 内运行时的共享内存问题。
- 重建 `hermes` 镜像并重新启用 `browser` 工具。
- `hermes doctor` 确认 `Node.js`、`agent-browser`、`browser` 工具均为可用状态。
- 执行真实浏览器验证：让 Hermes 使用 `browser_navigate` 打开 `https://example.com`，最终返回 `BROWSER_OK`。
- 将外部 memory provider 切换为 `holographic`，并开启 `plugins.hermes-memory-store.auto_extract=true`。
- 用 `hermes memory status` 和 `hermes doctor` 验证 `holographic` provider 已激活。
- 触发 `fact_store` 写入事实“用户默认输出语言是中文”，确认 `/opt/data/memory_store.db` 已创建并有 1 条记录。
- 在新会话中再次调用 `fact_store` 检索该事实，返回 `FACT_RECALLED`，验证跨会话检索生效。
- 建立 Day 4 到 Day 7 的执行文件。
- 核对当前 Docker 栈、`hermes status`、`hermes doctor`。
- 确认 Day 3 工具面收敛已经生效。
- 开始执行 Day 4：记忆与 skills 治理验证。
- 检查 `/opt/data/skills` 泳道与治理文件，确认 `SKILL_GOVERNANCE.md`、`SKILL_REVIEW_CHECKLIST.md` 齐全。
- 做 built-in memory 验证：记忆写入成功并落到 `/opt/data/memories/USER.md`，但新会话即时召回未稳定命中。
- 将 `compression.threshold` 调整为 `0.12`，消除 `gpt-5.4` 的 compression 警告。
- 复测自进化 cron：`skills-weekly-review` 成功，生成 `skills-audit-2026-04-18.md`；`skills-session-miner` 继续表现出历史性超时风险。
- 为自进化稳定性补 CLI 能力：给 `hermes cron create/edit` 增加 `--model / --provider / --base-url`，并用单测验证 runtime override 能透传到底层 job 存储。
- 新增 `deploy/hermes/cron/recent_sessions_digest.py`，用来输出最近非 cron 会话的紧凑候选清单，减少 session miner 的分析范围。
- 更新 `deploy/hermes/setup-self-evolution-cron.sh`：session miner 默认改为每日执行、固定到 `alibaba / qwen3.6-plus`，并挂载 `recent_sessions_digest.py` 作为预处理脚本。
- 为了让新镜像构建更稳，给 `Dockerfile.mvp` 中的 Playwright 安装增加了重试逻辑，规避 Debian 镜像偶发 `502 Bad Gateway`。
- 重建 `hermes` 镜像，并把 live 的 `skills-session-miner` job 更新为新的 prompt、schedule、provider、model 和 script。
- 手动运行 `skills-session-miner` 一次，确认它成功读取脚本输出、分析 8 个 shortlisted sessions，并写出 `/opt/data/plans/skill-review-2026-04-18.md`。
- 再次运行 `verify-cron.sh`，确认 cron pipeline 仍然可用；主模型 quota 不足时验证任务会自动 fallback 到 Qwen。
- 发现 `OPENAI_API_KEY` 在 `.env` 中被尖括号包住，修正后主模型恢复正常对话。
- 将默认 `API_SERVER_KEY` 轮换为随机强密钥，并重建 Docker 栈验证 `3000/3001` 正常。
- 生成备份文件 `/Users/achirs/hermes-agent/hermes-data-backup-day6.tgz`。
- 运行 `verify-browser-stack.sh`、`verify-deployment.sh`、`verify-cron.sh` 完成最终回归。
- 补做两条真实任务验证：短问题和复杂售电研究报告框架都返回正常。
