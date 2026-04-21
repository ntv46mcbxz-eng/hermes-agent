# Hermes Docker 能力补齐计划

## 目标

在当前 Docker 部署基础上，继续补齐高价值能力项，并通过真实验证让 Hermes 进入更强的个人试运行状态。

## 阶段

| 阶段 | 状态 | 内容 |
|---|---|---|
| Day 3-4 搜索 | complete | 配置 Tavily、启用 `web` 工具并完成真实搜索验证 |
| 浏览器自动化 | complete | 补 Docker 浏览器依赖、启用 `browser` 工具并完成真实网页导航验证 |
| 外部长期记忆 | complete | 启用 `holographic` memory provider，并完成事实写入/跨会话检索验证 |
| Day 4 | complete | 记忆策略确认、skills 泳道治理、基础验证 |
| Day 5 | complete | 自进化 cron 复测、调度入口补强、session miner 稳定化 |
| Day 6 | complete | 安全项和备份流程加固 |
| Day 7 | complete | 真实试运行、回归验证、最终验收 |
| 总结 | in_progress | 汇总结果、已知限制、后续建议 |

## 关键决策

- 记忆策略默认保持内置 memory provider，不额外接入外部 provider。
- 工具面已经完成收敛，Day 4 之后不再额外扩工具范围。
- 搜索能力优先选择 Tavily，先用单一 provider 打通“搜索 + 基础提取”链路。
- 浏览器自动化优先采用 Docker 内本地 Chromium 路线，避免新增 Browserbase 等外部凭证依赖。
- 外部长期记忆优先采用本地 `holographic` provider，先获得稳定的跨会话事实存储，再视需要升级到云端建模型 provider。
- 自进化 cron 以“先验证可跑，再决定是否保持 active”为原则，避免重复噪声失败。
- `skills-session-miner` 采用 job 级 provider/model 固定，并通过预处理脚本缩小分析范围，避免再次卡在首个 API 调用。
- 以 Docker 版为唯一正式运行形态，所有验证均在容器内完成。

## 风险

- 微信登录态可能再次过期，需要重新扫码。
- 自进化 cron 已从“历史性首跳超时”修复到“可稳定完成一轮并产出报告”，但 OpenAI 主模型额度不足时仍可能触发 fallback。
- 已暴露过的 OpenAI/DashScope key 需要在总结中再次提醒轮换。
- 运行镜像中没有 `pytest`，本轮以集成验收脚本为主要测试证据。
