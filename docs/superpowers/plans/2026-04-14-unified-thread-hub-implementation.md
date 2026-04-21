# Hermes 统一线程中枢实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**目标：** 将 Hermes 重构为“浏览器和微信共享同一个任务线程”的统一线程系统，统一消息、控制动作、生命周期事件与审批状态。

**架构：** 引入统一线程中枢作为真相源，在其之上构建任务执行与状态机，再让浏览器和微信都通过同一线程/事件模型接入，逐步摆脱当前 split browser / webhook / notification-sync 模式。

**技术栈：** Python、aiohttp、Hermes gateway/API server、持久化 Hermes home、浏览器控制台前端、Weixin 适配器、pytest、Docker Compose

---

## 文件 / 模块地图

- Create: `/Users/achirs/hermes-agent/gateway/thread_hub.py`
  Responsibility: 统一线程创建、消息追加、绑定解析、事件分发。
- Create: `/Users/achirs/hermes-agent/gateway/thread_store.py`
  Responsibility: 线程、消息、事件、绑定关系、快照的持久化存储。
- Modify: `/Users/achirs/hermes-agent/gateway/tasks.py`
  Responsibility: 从任务独立注册表演进为线程事件之上的任务投影层。
- Modify: `/Users/achirs/hermes-agent/gateway/platforms/api_server.py`
  Responsibility: 提供 thread-aware 浏览器 API、任务执行编排、active run 控制。
- Modify: `/Users/achirs/hermes-agent/gateway/run.py`
  Responsibility: 将微信消息路由进统一线程中枢。
- Modify: `/Users/achirs/hermes-agent/deploy/hermes/console/app.py`
  Responsibility: 提供 thread-aware 浏览器接口，并桥接 Hermes 内部 API。
- Modify: `/Users/achirs/hermes-agent/deploy/hermes/console/static/index.html`
  Responsibility: 将现有 task 面板升级为线程工作区。
- Modify: `/Users/achirs/hermes-agent/deploy/hermes/console/static/app.js`
  Responsibility: 渲染线程列表、消息时间线、共享控制与审批状态。
- Modify: `/Users/achirs/hermes-agent/deploy/hermes/console/static/styles.css`
  Responsibility: 布局为左侧线程栏、中间消息流、右侧任务状态区。
- Modify: `/Users/achirs/hermes-agent/deploy/hermes/README.md`
  Responsibility: 说明统一浏览器 + 微信任务线程模型的使用方式。
- Create: `/Users/achirs/hermes-agent/tests/gateway/test_thread_hub.py`
  Responsibility: 线程创建、消息、事件、绑定和投影的单测。
- Modify: `/Users/achirs/hermes-agent/tests/gateway/test_tasks.py`
  Responsibility: 将现有 task 测试迁移到 thread-backed 行为。
- Modify: `/Users/achirs/hermes-agent/tests/gateway/test_api_server.py`
  Responsibility: thread-aware helper 和 API 投影的定向测试。
- Modify: `/Users/achirs/hermes-agent/tests/deploy/test_console_app.py`
  Responsibility: 浏览器控制台线程接口与载荷测试。

---

## Phase 1：统一线程基础设施

### 任务 1：定义线程存储模型与失败测试
- [ ] 在 `tests/gateway/test_thread_hub.py` 中补充失败单测，覆盖：
  - 线程创建
  - 消息追加顺序
  - 渠道绑定注册
  - 事件追加
  - 任务快照投影
- [ ] 运行定向 pytest 并确认测试先失败。
- [ ] 定义统一实体结构：
  - `thread`
  - `message`
  - `event`
  - `binding`
  - `task snapshot`

### 任务 2：实现持久化线程存储
- [ ] 创建 `gateway/thread_store.py`，支持原子写入。
- [ ] 支持以下对象的 CRUD：
  - threads
  - thread messages
  - thread events
  - channel bindings
  - task projections
- [ ] 使用 `get_hermes_home()` 保证 profile-safe。
- [ ] 重新运行定向 pytest 并确认通过。

### 任务 3：实现 `ThreadHub`
- [ ] 创建 `gateway/thread_hub.py`
- [ ] 提供以下核心方法：
  - create thread
  - append message
  - append event
  - bind channel
  - resolve active thread for channel
  - load thread timeline
  - load task snapshot for thread
- [ ] 确保浏览器和微信能够确定性地解析到同一条线程。
- [ ] 增加渠道绑定解析和 fanout 幂等性的单测。

---

## Phase 2：将任务模型重构到线程之上

### 任务 4：让 task 模型变成 thread 投影
- [ ] 重构 `gateway/tasks.py`，使任务从“独立注册表”转变为“线程事件投影”。
- [ ] 保留现有 `task_id` 兼容性，避免现有命令和 API 失效。
- [ ] 确保每个 task 精确属于一个 `thread_id`。
- [ ] 确保 task 仍然维护：
  - `session_id`
  - `current_run_id`
  - `status`
  - `control_state`
  - `latest_instruction`

### 任务 5：统一任务状态机与锁规则
- [ ] 增加失败测试，覆盖：
  - 同一任务只允许一个 active run
  - amend 会中断当前 run
  - pause/resume 串行化
  - 旧 run 迟到事件被拒绝
- [ ] 固化统一状态机：
  - `idle`
  - `queued`
  - `running`
  - `waiting`
  - `paused`
  - `resuming`
  - `completed`
  - `failed`
  - `cancelled`
- [ ] 重新运行定向 pytest 并确认通过。

### 任务 6：让 API server 的任务执行具备 thread-aware 能力
- [ ] 修改 `gateway/platforms/api_server.py`，使浏览器发起任务时先创建或选择统一线程。
- [ ] 在启动 run 前，将浏览器发起的任务提示写入线程消息。
- [ ] 将 assistant 输出和生命周期事件写回同一线程。
- [ ] 确保现有中断和 amend 流程通过线程中枢写入。

---

## Phase 3：让微信成为真正的线程参与者

### 任务 7：将微信流量接入统一线程
- [ ] 增加失败测试，覆盖：
  - 微信普通消息 -> 线程消息
  - 微信命令 -> 控制事件
  - 微信 resume/pause/cancel -> 线程投影更新
- [ ] 修改 `gateway/run.py`，使微信不再只是命令桥接器。
- [ ] 定义微信线程上下文解析规则：
  - 显式 `task_id`
  - 已绑定的 active thread
  - 无法确定时的 fallback / disambiguation

### 任务 8：区分普通消息与控制动作
- [ ] 保留当前命令语法：
  - `任务 <id>`
  - `暂停 <id>`
  - `继续 <id>`
  - `取消 <id>`
  - `追加 <id> ...`
- [ ] 增加线程上下文能力，使自由输入的微信消息可以自动追加到当前任务线程。
- [ ] 确保普通消息不会误触发控制行为。

### 任务 9：将统一线程事件回推给微信
- [ ] 让微信可看到：
  - 浏览器发起的用户消息
  - assistant 回复
  - waiting / approval 提示
  - pause / resume / cancel / amend 事件
- [ ] fanout 必须幂等，避免重试或重启后重复发微信。

---

## Phase 4：浏览器原生统一线程 UI

### 任务 10：用线程工作区替换现有 task 面板
- [ ] 重新设计控制台前端布局：
  - 左侧：线程列表
  - 中间：消息时间线
  - 右侧：任务控制与元数据
- [ ] 短期内保留当前轻量 console 部署方式，不立即替换 Open WebUI。
- [ ] 在 UI 上区分：
  - 线程消息
  - 生命周期事件
  - 审批等待

### 任务 11：增加浏览器线程 API 和投影接口
- [ ] 扩展 `deploy/hermes/console/app.py`，增加：
  - thread list
  - thread detail
  - thread messages
  - send message
  - send control action
  - approval status
- [ ] 保持浏览器 API 尽量薄，核心逻辑放在线程中枢和任务管理器中。
- [ ] 增加 payload shape 和上游错误行为的定向测试。

### 任务 12：实现浏览器与微信的双向可见
- [ ] 增加集成型测试，覆盖：
  - 浏览器消息出现在微信投影中
  - 微信消息出现在浏览器线程中
  - 浏览器 pause/resume/cancel 在微信中可见
  - 微信 amend 在浏览器时间线中可见
- [ ] 浏览器时间线中要能标识消息来源，但不能将线程割裂成两条。

---

## Phase 5：共享审批、迁移与上线

### 任务 13：统一审批等待状态
- [ ] 将审批请求追加为线程事件，而不是保留在适配器私有逻辑中。
- [ ] 浏览器和微信都从同一事件源渲染审批等待。
- [ ] 任一端批准都必须解除同一条等待状态。

### 任务 14：将现有任务记录迁移到 thread-backed 模型
- [ ] 设计从当前 JSON task registry 到 thread-backed snapshot 的迁移路径。
- [ ] 保留现有 `task_id` 不变。
- [ ] 尽可能保留当前浏览器 task 链接和微信引用。
- [ ] 为 Docker 用户增加可回滚的迁移步骤。

### 任务 15：明确 Open WebUI 的角色与 rollout 路线
- [ ] 初期保留 Open WebUI 作为通用浏览器聊天入口。
- [ ] 停止把 Open WebUI 当作任务线程的权威真相源。
- [ ] 在文档中明确长期方向：
  - Hermes 原生线程 UI 承担任务流
  - Open WebUI 只保留为可选通用聊天

### 任务 16：端到端验证
- [ ] 运行 thread hub、task projection、console helper、Weixin routing 的定向单测。
- [ ] 重建 Docker 服务并验证：
  - 浏览器线程 UI 正常加载
  - 微信绑定可持久化
  - thread 和 task 状态在重启后保持一致
- [ ] 人工验证以下链路：
  - 浏览器启动 -> 微信接管
  - 微信 amend -> 浏览器同步
  - 浏览器 pause -> 微信同步
  - 微信 resume -> 浏览器同步
  - approval wait 双端可见

---

## 交付说明

- 这是产品级与架构级改造，不是一个小功能分支。
- 迁移过程中必须保持当前 `task_id` 兼容。
- 除了迁移安全需要，不再继续投资当前 split browser-console + notification-sync 模式。
- 即使短期内保留旧接口，内部抽象也要优先以 thread-first 为核心。
