const overviewStats = document.querySelector("#overview-stats");
const weixinRoot = document.querySelector("#weixin");
const threadListRoot = document.querySelector("#thread-list");
const threadForm = document.querySelector("#thread-form");
const threadTitleInput = document.querySelector("#thread-title");
const threadPromptInput = document.querySelector("#thread-prompt");
const threadNotifyWeixinInput = document.querySelector("#thread-notify-weixin");
const threadFeedback = document.querySelector("#thread-feedback");
const conversationTitle = document.querySelector("#conversation-title");
const conversationSubtitle = document.querySelector("#conversation-subtitle");
const threadMetaBar = document.querySelector("#thread-meta-bar");
const threadTimeline = document.querySelector("#thread-timeline");
const threadMessageForm = document.querySelector("#thread-message-form");
const threadMessageInput = document.querySelector("#thread-message-input");
const threadMessageFeedback = document.querySelector("#thread-message-feedback");
const taskSummary = document.querySelector("#task-summary");
const bindWeixinButton = document.querySelector("#bind-weixin-session");
const bindWeixinFeedback = document.querySelector("#bind-weixin-feedback");
const taskAmendForm = document.querySelector("#task-amend-form");
const taskAmendInstructionInput = document.querySelector("#task-amend-instruction");
const taskAmendFeedback = document.querySelector("#task-amend-feedback");
const approvalRequestForm = document.querySelector("#approval-request-form");
const approvalReasonInput = document.querySelector("#approval-reason");
const approvalFeedback = document.querySelector("#approval-feedback");
const jobsRoot = document.querySelector("#jobs");
const skillsRoot = document.querySelector("#skills");
const logSelector = document.querySelector("#log-selector");
const logContent = document.querySelector("#log-content");

let selectedThreadId = "";
let selectedTaskId = "";
let currentThread = null;
let currentTask = null;
let currentWeixinStatus = null;
let threadRefreshTimer = null;

function translateApiError(message, code) {
  const byCode = {
    missing_weixin_target: "已开启微信同步，但还没有配置可接收通知的微信主频道。",
    no_primary_task: "这个线程当前还没有主任务，暂时不能执行任务控制。",
    thread_not_found: "线程不存在，可能已经被清理或尚未完成创建。",
  };
  if (code && byCode[code]) return byCode[code];
  const byMessage = {
    "Weixin notifications are enabled but no Weixin target is configured.": "已开启微信同步，但还没有配置可接收通知的微信主频道。",
  };
  return byMessage[message] || message || "";
}

function parseErrorPayload(payload) {
  if (!payload || typeof payload !== "object") return { message: "", code: "" };
  if (payload.error && typeof payload.error === "object") {
    return {
      message: payload.error.message || "",
      code: payload.error.code || "",
    };
  }
  if (payload.payload) return parseErrorPayload(payload.payload);
  return { message: payload.message || "", code: payload.code || "" };
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, options);
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const parsed = parseErrorPayload(payload);
    const translated = translateApiError(parsed.message, parsed.code);
    throw new Error(translated || `${response.status} ${response.statusText}`);
  }
  return payload;
}

function translateTaskStatus(status) {
  const labels = {
    idle: "空闲",
    queued: "排队中",
    running: "运行中",
    waiting: "等待中",
    waiting_for_approval: "等待审批",
    approved: "已批准",
    denied: "已拒绝",
    resuming: "继续中",
    paused: "已暂停",
    completed: "已完成",
    failed: "失败",
    cancelled: "已取消",
  };
  return labels[status] || status || "未知";
}

function translateJobState(state) {
  const labels = {
    scheduled: "已计划",
    paused: "已暂停",
    completed: "已完成",
    running: "运行中",
    disabled: "已禁用",
  };
  return labels[state] || state || "未知";
}

function formatDateTime(timestamp) {
  if (!timestamp) return "刚刚";
  const millis = timestamp > 1e12 ? timestamp : timestamp * 1000;
  return new Date(millis).toLocaleString();
}

function summarizeEventPayload(payload) {
  if (!payload || typeof payload !== "object") return "";
  if (payload.instruction) return payload.instruction;
  if (payload.description) return payload.description;
  if (payload.error) return payload.error;
  if (payload.output) return String(payload.output).slice(-240);
  if (payload.reason) return payload.reason;
  if (payload.previous_status || payload.new_status) {
    return `${payload.previous_status || "unknown"} → ${payload.new_status || "unknown"}`;
  }
  return Object.entries(payload)
    .slice(0, 3)
    .map(([key, value]) => `${key}: ${String(value)}`)
    .join(" · ");
}

function renderOverview(data) {
  const cards = [
    ["Hermes", data.hermes.status || "未知"],
    ["活动线程", String(data.cron.active || 0)],
    ["定时任务", String(data.cron.total || 0)],
    ["已暂停任务", String(data.cron.paused || 0)],
    ["日志文件", String(data.logs.count || 0)],
    ["技能文件", String(data.skills.total || 0)],
  ];
  overviewStats.innerHTML = cards
    .map(([label, value]) => `<div class="stat"><span>${label}</span><strong>${value}</strong></div>`)
    .join("");
}

function renderWeixin(data) {
  currentWeixinStatus = data;
  const allowedUsers = (data.allowed_users || []).join(", ") || "未配置白名单";
  const groupAllowedUsers = (data.group_allowed_users || []).join(", ") || "未配置群聊白名单";
  const homeChannelName = data.home_channel?.name || "未命名";
  const homeChannelId = data.home_channel?.chat_id || "未设置";
  const statusLabel = {
    ready: "已就绪",
    needs_cli_login: "需要通过 CLI 登录",
    unconfigured: "未配置",
  }[data.health] || data.health || "未知";

  const bindTarget = data.bind_target
    ? `${data.bind_target.chat_id} · ${data.bind_target.chat_type || "dm"}`
    : "暂无最近活跃微信会话";
  const recentChats = (data.recent_chats || [])
    .map((chat) => `<li>${chat.chat_id}<span>${chat.chat_type || "dm"} · ${formatDateTime(chat.last_seen_at)}</span></li>`)
    .join("");

  weixinRoot.innerHTML = `
    <article class="row-card">
      <div>
        <h3>状态</h3>
        <p>${statusLabel}</p>
        <p class="muted">账号：${data.account_id || "未配置"} · 已保存登录：${data.login_persisted ? "是" : "否"}</p>
      </div>
    </article>
    <article class="row-card">
      <div>
        <h3>私聊 / 群聊策略</h3>
        <p>私聊：${data.dm_policy || "disabled"} · 群聊：${data.group_policy || "disabled"}</p>
        <p class="muted">私聊白名单：${allowedUsers}</p>
        <p class="muted">群聊白名单：${groupAllowedUsers}</p>
      </div>
    </article>
    <article class="row-card">
      <div>
        <h3>主频道</h3>
        <p>${homeChannelName}</p>
        <p class="muted">聊天 ID：${homeChannelId}</p>
        <p class="muted">登录命令：${data.login_command}</p>
      </div>
    </article>
    <article class="row-card">
      <div>
        <h3>最近活跃会话</h3>
        <p>${bindTarget}</p>
        <ul class="mini-list">${recentChats || "<li>还没有可用于绑定的微信会话。</li>"}</ul>
      </div>
    </article>
  `;
}

function renderThreadList(threads) {
  threadListRoot.innerHTML =
    threads
      .map((thread) => {
        const isSelected = thread.thread_id === selectedThreadId;
        return `
          <article class="thread-item ${isSelected ? "thread-selected" : ""}" data-thread-select="${thread.thread_id}">
            <div class="thread-item-main">
              <h3>${thread.title || "未命名线程"}</h3>
              <p>${thread.thread_id}</p>
              <p class="muted">状态：${translateTaskStatus(thread.status)} · 主任务：${thread.primary_task_id || "未挂载"}</p>
            </div>
            <div class="thread-item-meta">${formatDateTime(thread.updated_at)}</div>
          </article>
        `;
      })
      .join("") || `<p class="muted">还没有线程。你可以先在左上角创建一个新的共享线程。</p>`;
}

function renderTimeline(timeline) {
  const messages = timeline?.messages || [];
  const events = timeline?.events || [];
  const entries = [
    ...messages.map((message) => ({
      kind: "message",
      timestamp: message.created_at,
      data: message,
    })),
    ...events.map((event) => ({
      kind: "event",
      timestamp: event.created_at,
      data: event,
    })),
  ].sort((a, b) => (a.timestamp || 0) - (b.timestamp || 0));

  if (!entries.length) {
    threadTimeline.className = "timeline-empty";
    threadTimeline.textContent = "这个线程还没有消息或生命周期事件。";
    return;
  }

  threadTimeline.className = "timeline";
  threadTimeline.innerHTML = entries
    .map((entry) => {
      if (entry.kind === "message") {
        const message = entry.data;
        return `
          <article class="timeline-card timeline-message timeline-${message.role || "user"}">
            <div class="timeline-meta">
              <span class="pill">${message.channel || "unknown"}</span>
              <strong>${message.role === "assistant" ? "Hermes" : message.author_ref || "用户"}</strong>
              <span>${formatDateTime(message.created_at)}</span>
            </div>
            <div class="timeline-body">${(message.content || "").replaceAll("\n", "<br />")}</div>
          </article>
        `;
      }
      const event = entry.data;
      return `
        <article class="timeline-card timeline-event">
          <div class="timeline-meta">
            <span class="pill neutral">事件</span>
            <strong>${event.event_type}</strong>
            <span>${formatDateTime(event.created_at)}</span>
          </div>
          <div class="timeline-body muted">${summarizeEventPayload(event.payload)}</div>
        </article>
      `;
    })
    .join("");
}

function renderTaskSummary(task, thread) {
  if (!thread) {
    taskSummary.innerHTML = `<p class="detail-hint">还没有选中线程，右侧控制面板暂不可用。</p>`;
    return;
  }
  if (!task) {
    taskSummary.innerHTML = `
      <article class="summary-card">
        <h3>${thread.title || "未命名线程"}</h3>
        <p class="muted">线程 ID：${thread.thread_id}</p>
        <p class="muted">当前线程还没有绑定主任务。</p>
      </article>
    `;
    return;
  }
  taskSummary.innerHTML = `
    <article class="summary-card">
      <h3>${task.title || thread.title || "未命名任务"}</h3>
      <p>${task.task_id} · ${translateTaskStatus(task.status)}</p>
      <p class="muted">线程：${task.thread_id || thread.thread_id}</p>
      <p class="muted">会话：${task.session_id || "无"}</p>
      <p class="muted">运行：${task.current_run_id || "无"}</p>
      <p class="muted">微信同步：${task.notify_weixin ? "开启" : "关闭"}</p>
      <p class="muted">微信目标：${task.weixin_chat_id || "未绑定"}</p>
      <p class="muted">最近要求：${task.latest_instruction || "无"}</p>
      <pre class="task-output">${task.last_output || task.last_error || "暂无输出。"}</pre>
    </article>
  `;
}

function renderJobs(jobs) {
  jobsRoot.innerHTML = jobs
    .map((job) => {
      const actions = ["pause", "resume", "run"]
        .map((action) => {
          const labels = { pause: "暂停", resume: "继续", run: "立即运行" };
          return `<button class="button small" data-job="${job.id}" data-action="${action}">${labels[action]}</button>`;
        })
        .join("");
      return `
        <article class="row-card">
          <div>
            <h3>${job.name}</h3>
            <p>${job.schedule_display} · ${translateJobState(job.state)}</p>
            <p class="muted">下次执行：${job.next_run_at || "无"}</p>
          </div>
          <div class="actions">${actions}</div>
        </article>
      `;
    })
    .join("") || `<p class="muted">还没有定时任务。</p>`;
}

function renderSkills(lanes) {
  skillsRoot.innerHTML = lanes
    .map((lane) => `
      <article class="row-card">
        <div>
          <h3>${lane.name}</h3>
          <p>${lane.count} 个文件</p>
          <p class="muted">${lane.files.map((file) => file.name).join(", ") || "还没有文件"}</p>
        </div>
      </article>
    `)
    .join("");
}

async function loadOverview() {
  const data = await fetchJson("/api/overview");
  renderOverview(data);
}

async function loadWeixin() {
  const data = await fetchJson("/api/weixin");
  renderWeixin(data);
}

async function loadThreads() {
  const data = await fetchJson("/api/threads?limit=50");
  const threads = data.threads || [];
  renderThreadList(threads);
  if (selectedThreadId) {
    const selected = threads.find((thread) => thread.thread_id === selectedThreadId);
    if (!selected && threads[0]) {
      await selectThread(threads[0].thread_id);
    }
  } else if (threads[0]) {
    await selectThread(threads[0].thread_id);
  }
}

function stopThreadRefresh() {
  if (threadRefreshTimer) {
    clearInterval(threadRefreshTimer);
    threadRefreshTimer = null;
  }
}

async function loadTask(taskId) {
  if (!taskId) return null;
  try {
    return await fetchJson(`/api/tasks/${encodeURIComponent(taskId)}`);
  } catch {
    return null;
  }
}

async function selectThread(threadId) {
  stopThreadRefresh();
  selectedThreadId = threadId;
  const timeline = await fetchJson(`/api/threads/${encodeURIComponent(threadId)}`);
  currentThread = timeline.thread || null;
  selectedTaskId = currentThread?.primary_task_id || "";
  currentTask = await loadTask(selectedTaskId);

  conversationTitle.textContent = currentThread?.title || "共享消息流";
  conversationSubtitle.textContent = currentTask
    ? `${currentTask.task_id} · ${translateTaskStatus(currentTask.status)}`
    : "这个线程当前还没有绑定主任务。";
  threadMetaBar.textContent = currentThread
    ? `线程 ID：${currentThread.thread_id} · 主任务：${currentThread.primary_task_id || "未挂载"} · 最近更新：${formatDateTime(currentThread.updated_at)}`
    : "当前还没有选中线程。";

  renderThreadList((await fetchJson("/api/threads?limit=50")).threads || []);
  renderTimeline(timeline);
  renderTaskSummary(currentTask, currentThread);

  threadRefreshTimer = setInterval(async () => {
    if (!selectedThreadId) return;
    try {
      const latestTimeline = await fetchJson(`/api/threads/${encodeURIComponent(selectedThreadId)}`);
      currentThread = latestTimeline.thread || currentThread;
      if (currentThread?.primary_task_id) {
        selectedTaskId = currentThread.primary_task_id;
        currentTask = await loadTask(selectedTaskId);
      }
      renderTimeline(latestTimeline);
      renderTaskSummary(currentTask, currentThread);
      threadMetaBar.textContent = currentThread
        ? `线程 ID：${currentThread.thread_id} · 主任务：${currentThread.primary_task_id || "未挂载"} · 最近更新：${formatDateTime(currentThread.updated_at)}`
        : "当前还没有选中线程。";
    } catch (error) {
      threadMessageFeedback.textContent = `线程刷新失败：${error.message}`;
    }
  }, 5000);
}

async function loadJobs() {
  const data = await fetchJson("/api/jobs");
  renderJobs(data.jobs || []);
}

async function loadSkills() {
  const data = await fetchJson("/api/skills");
  renderSkills(data.lanes || []);
}

async function loadLogs() {
  const data = await fetchJson("/api/logs");
  const logs = data.logs || [];
  logSelector.innerHTML = logs.map((log) => `<option value="${log.name}">${log.name}</option>`).join("");
  if (logs[0]) {
    await loadLog(logs[0].name);
  } else {
    logContent.textContent = "还没有日志。";
  }
}

async function loadLog(name) {
  const data = await fetchJson(`/api/logs/${encodeURIComponent(name)}?tail=200`);
  logContent.textContent = (data.lines || []).join("\n") || "（空日志）";
}

async function performThreadAction(action, body = null) {
  if (!selectedThreadId) {
    throw new Error("请先选择一个线程。");
  }
  return fetchJson(`/api/threads/${encodeURIComponent(selectedThreadId)}/${action}`, {
    method: "POST",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
}

threadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = threadPromptInput.value.trim();
  const title = threadTitleInput.value.trim() || prompt.slice(0, 72);
  if (!prompt) {
    threadFeedback.textContent = "请先输入线程任务内容。";
    return;
  }
  try {
    const payload = await fetchJson("/api/threads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        prompt,
        notify_weixin: threadNotifyWeixinInput.checked,
      }),
    });
    const threadId = payload.thread?.thread_id || payload.task?.thread_id;
    threadFeedback.textContent = `已创建共享线程 ${threadId || ""}。`;
    threadTitleInput.value = "";
    threadPromptInput.value = "";
    threadNotifyWeixinInput.checked = false;
    await loadOverview();
    await loadThreads();
    if (threadId) {
      await selectThread(threadId);
    }
  } catch (error) {
    threadFeedback.textContent = `创建线程失败：${error.message}`;
  }
});

threadMessageForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = threadMessageInput.value.trim();
  if (!selectedThreadId) {
    threadMessageFeedback.textContent = "请先选择一个线程。";
    return;
  }
  if (!content) {
    threadMessageFeedback.textContent = "请输入要发送到线程的内容。";
    return;
  }
  try {
    await fetchJson(`/api/threads/${encodeURIComponent(selectedThreadId)}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content, role: "user", channel: "browser", author_ref: "browser" }),
    });
    threadMessageInput.value = "";
    threadMessageFeedback.textContent = "已发送到共享线程。";
    await selectThread(selectedThreadId);
  } catch (error) {
    threadMessageFeedback.textContent = `发送失败：${error.message}`;
  }
});

taskAmendForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const instruction = taskAmendInstructionInput.value.trim();
  if (!instruction) {
    taskAmendFeedback.textContent = "请先输入新的要求。";
    return;
  }
  try {
    await performThreadAction("amend", { instruction });
    taskAmendInstructionInput.value = "";
    taskAmendFeedback.textContent = "已向当前线程的主任务追加新要求。";
    await selectThread(selectedThreadId);
  } catch (error) {
    taskAmendFeedback.textContent = `追加要求失败：${error.message}`;
  }
});

approvalRequestForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await performThreadAction("request_approval", { reason: approvalReasonInput.value.trim() });
    approvalFeedback.textContent = "已提交审批请求。";
    await selectThread(selectedThreadId);
  } catch (error) {
    approvalFeedback.textContent = `审批请求失败：${error.message}`;
  }
});

document.addEventListener("click", async (event) => {
  const refreshThreadButton = event.target.closest("#refresh-thread");
  if (refreshThreadButton) {
    if (selectedThreadId) await selectThread(selectedThreadId);
    return;
  }

  const refreshTaskButton = event.target.closest("#refresh-task-panel");
  if (refreshTaskButton) {
    if (selectedThreadId) await selectThread(selectedThreadId);
    return;
  }

  const threadItem = event.target.closest("[data-thread-select]");
  if (threadItem) {
    await selectThread(threadItem.dataset.threadSelect);
    return;
  }

  const taskActionButton = event.target.closest("[data-thread-action]");
  if (taskActionButton) {
    const action = taskActionButton.dataset.threadAction;
    try {
      await performThreadAction(action);
      taskAmendFeedback.textContent = `已请求${action}当前线程的主任务。`;
      await selectThread(selectedThreadId);
    } catch (error) {
      taskAmendFeedback.textContent = `任务操作失败：${error.message}`;
    }
    return;
  }

  const approvalActionButton = event.target.closest("[data-approval-action]");
  if (approvalActionButton) {
    const action = approvalActionButton.dataset.approvalAction;
    try {
      const body = action === "deny" ? { reason: approvalReasonInput.value.trim() } : null;
      await performThreadAction(action, body);
      approvalFeedback.textContent = `已执行审批动作：${action}`;
      await selectThread(selectedThreadId);
    } catch (error) {
      approvalFeedback.textContent = `审批操作失败：${error.message}`;
    }
    return;
  }

  const bindWeixin = event.target.closest("#bind-weixin-session");
  if (bindWeixin) {
    if (!selectedThreadId) {
      bindWeixinFeedback.textContent = "请先选择一个线程。";
      return;
    }
    const target = currentWeixinStatus?.bind_target;
    if (!target?.chat_id) {
      bindWeixinFeedback.textContent = "还没有最近活跃的微信会话。请先在微信里给 Hermes 发一条消息。";
      return;
    }
    bindWeixin.disabled = true;
    try {
      await fetchJson(`/api/threads/${encodeURIComponent(selectedThreadId)}/bind_weixin`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          chat_id: target.chat_id,
          user_id: target.user_id || "",
          chat_name: target.chat_name || "",
        }),
      });
      bindWeixinFeedback.textContent = `已将当前线程绑定到微信会话 ${target.chat_id}。`;
      await Promise.all([loadWeixin(), selectThread(selectedThreadId)]);
    } catch (error) {
      bindWeixinFeedback.textContent = `绑定失败：${error.message}`;
    } finally {
      bindWeixin.disabled = false;
    }
    return;
  }

  const jobButton = event.target.closest("button[data-job][data-action]");
  if (jobButton) {
    const { job, action } = jobButton.dataset;
    jobButton.disabled = true;
    try {
      await fetchJson(`/api/jobs/${job}/${action}`, { method: "POST" });
      await Promise.all([loadOverview(), loadJobs()]);
    } finally {
      jobButton.disabled = false;
    }
  }
});

document.querySelector("#refresh-all").addEventListener("click", async () => {
  await Promise.all([loadOverview(), loadWeixin(), loadThreads(), loadJobs(), loadSkills(), loadLogs()]);
  if (selectedThreadId) {
    await selectThread(selectedThreadId);
  }
});
document.querySelector("#refresh-threads").addEventListener("click", loadThreads);
document.querySelector("#refresh-weixin").addEventListener("click", loadWeixin);
document.querySelector("#refresh-jobs").addEventListener("click", loadJobs);
document.querySelector("#refresh-skills").addEventListener("click", loadSkills);
logSelector.addEventListener("change", (event) => loadLog(event.target.value));

Promise.all([loadOverview(), loadWeixin(), loadThreads(), loadJobs(), loadSkills(), loadLogs()]).catch((error) => {
  logContent.textContent = `控制台加载失败：${error.message}`;
});
