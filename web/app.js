const token = document.querySelector('meta[name="jarvis-token"]').content;
const authHeaders = { Authorization: `Bearer ${token}` };
const messagesNode = document.querySelector("#messages");
const inputNode = document.querySelector("#message-input");
const modelNode = document.querySelector("#model-select");
const contextNode = document.querySelector("#context-select");
const sendNode = document.querySelector("#send-button");
const stopNode = document.querySelector("#stop-button");
const toastNode = document.querySelector("#toast");
const automationModeNode = document.querySelector("#automation-mode");
const supervisedAppsNode = document.querySelector("#supervised-applications");
const modelKey = "jarvis.local.v1.model";
const contextKey = "jarvis.local.v1.context";
const settingsKey = "jarvis.local.v1.inference";
const voiceKey = "jarvis.local.v2.voice";
const projectKey = "jarvis.active-project";
const projectId = sessionStorage.getItem(projectKey) || "";
const projectsNode = document.querySelector("#project-select");
const replyToggle = document.querySelector("#voice-replies");
let voiceDraft = false;
let live = null;
const liveToggle = document.querySelector("#live-toggle");
const livePause = document.querySelector("#live-pause");
let capturePending = false;

const conversationKey = "jarvis.local.v1.conversation" + (projectId ? "." + projectId : "");
let conversationId = sessionStorage.getItem(conversationKey) || localStorage.getItem(conversationKey)
  || projectId || crypto.randomUUID();
function rememberChat(id) {
  conversationId = id;
  sessionStorage.setItem(conversationKey, id);
  localStorage.setItem(conversationKey, id);
}
rememberChat(conversationId);
const welcomeTemplate = document.querySelector("#welcome-card").cloneNode(true);
const chatList = document.querySelector("#chat-list");
const chatFilter = document.querySelector("#chat-filter");
const newChat = document.querySelector("#new-chat");
const tabChats = new Map();
let savedChats = [];
let listVersion = 0;
let changingChat = false;
let screenPending = false;
let selectedCapabilities = [];
let currentRequest = null;
let currentTaskId = "";
let toastTimer = null;
let voicePollTimer = null;
let voicePhase = "";
const inputLanguage = document.querySelector("#input-language");
const inputDevice = document.querySelector("#input-device");
let speechPollTimer = null;
let voiceSessionId = "";
let lastAppliedVoiceSession = "";
let activeSpeechButton = null;
let activeAutomationMode = "assistant";
let activeAutomationApplications = [];

function showToast(message) {
  toastNode.textContent = message;
  toastNode.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastNode.classList.add("hidden"), 3600);
}

async function api(path, options = {}) {
  const headers = { ...authHeaders, ...(options.headers || {}) };
  if (options.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  const response = await fetch(path, { ...options, headers });
  const contentType = response.headers.get("content-type") || "";
  const result = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) throw new Error(result?.error || `Request failed (${response.status}).`);
  return result;
}

function updateModeControls(mode, applications = []) {
  activeAutomationMode = mode;
  activeAutomationApplications = applications;
  automationModeNode.value = mode;
  const selected = new Set(applications);
  for (const option of supervisedAppsNode.options) {
    option.selected = selected.has(option.value);
  }
}

async function saveAutomationMode(mode = automationModeNode.value) {
  const applications = [...supervisedAppsNode.selectedOptions].map((option) => option.value);
  try {
    const result = await api("/api/security/mode", {
      method: "POST",
      body: JSON.stringify({ mode, applications }),
    });
    updateModeControls(
      result.automation_mode.mode,
      result.automation_mode.applications,
    );
    const expiry = result.automation_mode.expires_in_seconds;
    showToast(
      mode === "supervised"
        ? `Supervised mode enabled for ${Math.ceil(expiry / 60)} minutes.`
        : `${mode[0].toUpperCase()}${mode.slice(1)} mode enabled.`,
    );
  } catch (error) {
    updateModeControls(activeAutomationMode, activeAutomationApplications);
    showToast(error.message);
  }
}

function formatBytes(bytes) {
  if (!bytes) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(index > 2 ? 1 : 0)} ${units[index]}`;
}

function setMeter(id, value) {
  const node = document.querySelector(id);
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    node.style.width = "0%";
    return;
  }
  node.style.width = `${Math.max(0, Math.min(100, Number(value)))}%`;
}

function renderMetrics(metrics = {}) {
  const cpu = metrics.cpu_percent;
  document.querySelector("#cpu-value").textContent = cpu == null ? "N/A" : `${Math.round(cpu)}%`;
  setMeter("#cpu-meter", cpu);

  const ram = metrics.ram_percent;
  document.querySelector("#ram-value").textContent = ram == null ? "N/A" : `${Math.round(ram)}%`;
  document.querySelector("#ram-detail").textContent =
    metrics.ram_used_gb == null
      ? "RAM usage unavailable"
      : `${metrics.ram_used_gb} / ${metrics.ram_total_gb} GB · ${metrics.ram_available_gb} GB free`;
  setMeter("#ram-meter", ram);

  const gpu = metrics.gpu;
  document.querySelector("#gpu-value").textContent =
    gpu?.utilization_percent == null ? "N/A" : `${Math.round(gpu.utilization_percent)}%`;
  document.querySelector("#gpu-detail").textContent = gpu
    ? `${gpu.name} · ${gpu.vram_used_mb} / ${gpu.vram_total_mb} MB VRAM`
    : "GPU telemetry unavailable";
  setMeter("#gpu-meter", gpu?.utilization_percent);

  const diskTotal = metrics.disk_total_gb;
  const diskFree = metrics.disk_free_gb;
  document.querySelector("#disk-value").textContent =
    diskFree == null ? "N/A" : `${diskFree} GB`;
  setMeter("#disk-meter", diskTotal ? ((diskTotal - diskFree) / diskTotal) * 100 : null);

  const battery = metrics.battery_percent;
  document.querySelector("#battery-value").textContent =
    battery == null ? "Not available" : `${Math.round(battery)}%`;
  setMeter("#battery-meter", battery);
}

function setConnection(connected, error = "") {
  const pill = document.querySelector("#connection-pill");
  pill.classList.toggle("connected", connected);
  pill.classList.toggle("disconnected", !connected);
  document.querySelector("#connection-label").textContent = connected
    ? "Ollama connected"
    : "Ollama offline";
  const welcome = document.querySelector(".welcome-kicker");
  if (welcome) {
    welcome.textContent = connected ? "LOCAL ENGINE ONLINE" : "WAITING FOR LOCAL ENGINE";
  }
  if (!connected && error) document.querySelector("#model-hint").textContent = error;
}

function safeText(node, value) {
  node.textContent = value == null ? "" : String(value);
}

function renderActions(actions = []) {
  const recent = document.querySelector("#recent-actions");
  const activity = document.querySelector("#activity-list");
  const rows = actions.length
    ? actions
        .map(
          (action) =>
            `<div class="action-row"><span class="action-mark">✓</span><span><strong>${escapeHTML(action.tool_name)}</strong><small>${escapeHTML(action.outcome)} · ${new Date(action.created_at).toLocaleString()}</small></span></div>`,
        )
        .join("")
    : '<p class="empty-note">No tool actions yet.</p>';
  recent.innerHTML = rows;
  activity.innerHTML = rows;
}

function escapeHTML(value) {
  return String(value).replace(/[&<>"']/g, (char) => {
    const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
    return entities[char];
  });
}

async function refreshStatus() {
  const model = modelNode.value || localStorage.getItem(modelKey) || "";
  try {
    const status = await api(`/api/status?model=${encodeURIComponent(model)}`, {signal: AbortSignal.timeout(10000)});
    if (
      status.automation_mode &&
      document.activeElement !== automationModeNode &&
      document.activeElement !== supervisedAppsNode
    ) {
      updateModeControls(
        status.automation_mode.mode,
        status.automation_mode.applications,
      );
    }
    setConnection(status.ollama_connected, status.ollama_error);
    renderMetrics(status.metrics);
    renderActions(status.actions || []);
    const models = status.models || [];
    if (models.length) {
      const current = modelNode.value || localStorage.getItem(modelKey);
      modelNode.replaceChildren(
        ...models.map((item) => {
          const option = document.createElement("option");
          option.value = item.name;
          option.textContent = `${item.name} · ${formatBytes(item.size)}`;
          return option;
        }),
      );
      const chosen = models.some((item) => item.name === current)
        ? current
        : models.find((item) => item.name === "qwen3.5:4b")?.name || models[0].name;
      modelNode.value = chosen;
      localStorage.setItem(modelKey, chosen);
      selectedCapabilities = status.capabilities || [];
      document.querySelector("#active-model-name").textContent = chosen;
      document.querySelector("#model-capabilities").textContent =
        selectedCapabilities.length
          ? selectedCapabilities.join(" · ")
          : "Installed local model";
      document.querySelector("#model-hint").textContent =
        `${models.length} installed · model loads on first request`;
      document.querySelector("#screen-button").disabled =
        !selectedCapabilities.includes("vision") ||
        !navigator.mediaDevices?.getDisplayMedia;
      document.querySelector("#screen-button").title =
        selectedCapabilities.includes("vision")
          ? "Choose a screen window to analyze once"
          : "Select a vision-capable model to analyze the screen";
      document.querySelector("#think-toggle").disabled =
        !selectedCapabilities.includes("thinking");
    } else {
      modelNode.replaceChildren(new Option("No installed models", ""));
      document.querySelector("#active-model-name").textContent = "Not connected";
      document.querySelector("#model-capabilities").textContent = "No local models found";
      document.querySelector("#screen-button").disabled = true;
    }
    renderMemoryPreview();
  } catch (error) {
    setConnection(false, error.message);
    renderMetrics({});
    modelNode.replaceChildren(new Option("Ollama unavailable", ""));
  }
}

function addMessage(role, text, { pending = false, parent = messagesNode } = {}) {
  document.querySelector("#welcome-card")?.remove();
  const article = document.createElement("article");
  article.className = `message ${role}`;
  const avatar = document.createElement("span");
  avatar.className = "message-avatar";
  avatar.textContent = role === "assistant" ? "J" : "S";
  const body = document.createElement("div");
  body.className = "message-body";
  const label = document.createElement("div");
  label.className = "message-label";
  label.textContent = role === "assistant" ? "JARVIS" : "YOU";
  const content = document.createElement("div");
  content.className = "message-content";
  content.textContent = text;
  if (pending) content.classList.add("streaming");
  const speechButton = document.createElement("button");
  speechButton.className = "speech-button";
  speechButton.textContent = "◖ Speak";
  speechButton.hidden = role !== "assistant" || pending;
  speechButton.addEventListener("click", () => speakText(content.textContent, speechButton));
  const progress = document.createElement("div");
  progress.className = "task-progress hidden";
  body.append(label, content, speechButton, progress);
  article.append(avatar, body);
  parent.append(article);
  if (parent === messagesNode) messagesNode.scrollTop = messagesNode.scrollHeight;
  return { article, content, speechButton, progress };
}

function addToolNote(message, tool) {
  const note = document.createElement("div");
  note.className = `tool-note ${tool.ok ? "" : "tool-failed"}`;
  note.textContent = `${tool.ok ? "✓" : "!"} ${tool.name.replaceAll("_", " ")} ${tool.ok ? "completed" : "failed"}`;
  message.content.append(document.createElement("br"), note);
}

function taskKey() { return "jarvis.pending." + conversationId; }

function updateChatControls() {
  const busy = !!currentRequest || changingChat || !!live;
  projectsNode.disabled = busy || projectsNode.options.length < 2;
  newChat.disabled = busy;
  for (const row of chatList.children) row.disabled = busy;
  inputNode.disabled = changingChat;
}

function historyDrawer(open) {
  document.body.classList.toggle("history-open", open);
  document.querySelector("#history-toggle").setAttribute("aria-expanded", String(open));
  if (open) chatFilter.focus();
}

function renderChats() {
  const entries = new Map(savedChats.map(chat => [chat.id, chat]));
  for (const [id, cached] of tabChats) {
    if (!entries.has(id)) entries.set(id, {id, title: cached.draft ? "Draft" : "Local session"});
  }
  if (!entries.has(conversationId)) {
    const hasMessages = !!messagesNode.querySelector(".message");
    entries.set(conversationId, {id: conversationId, title: hasMessages ? "Local session" : "New chat"});
  }
  const query = chatFilter.value.trim().toLowerCase();
  const rows = document.createDocumentFragment();
  const ordered = [entries.get(conversationId), ...Array.from(entries.values()).filter(c => c.id !== conversationId)];
  for (const chat of ordered) {
    if (!chat.title.toLowerCase().includes(query)) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chat-row";
    button.title = chat.title;
    button.setAttribute("aria-current", String(chat.id === conversationId));
    button.disabled = !!currentRequest || changingChat || !!live;
    const title = document.createElement("span");
    title.textContent = chat.title;
    const detail = document.createElement("small");
    detail.textContent = chat.updated
      ? new Date(chat.updated).toLocaleString(undefined, {month:"short", day:"numeric", hour:"numeric", minute:"2-digit"})
      : "This tab";
    if (tabChats.get(chat.id)?.draft) detail.textContent += " · Draft";
    button.append(title, detail);
    button.addEventListener("click", () => selectChat(chat.id));
    rows.append(button);
  }
  if (!rows.childElementCount) {
    const empty = document.createElement("p");
    empty.className = "empty-note";
    empty.textContent = "No matching chats.";
    rows.append(empty);
  }
  chatList.replaceChildren(rows);
}

async function refreshChats() {
  const version = ++listVersion;
  try {
    const data = await api("/api/chats?project_id=" + encodeURIComponent(projectId));
    if (version !== listVersion) return;
    savedChats = data.chats;
    renderChats();
  } catch { showToast("Couldn’t load the chat list. Reload to reconnect."); }
}

function historyPage(id, before) {
  return api("/api/history?conversation_id=" + encodeURIComponent(id) +
    (before ? "&before=" + before : ""), {signal: AbortSignal.timeout(8000)});
}

function showPage(result, olderButton = null) {
  const page = document.createDocumentFragment();
  if (result.before) {
    const earlier = document.createElement("button");
    earlier.type = "button";
    earlier.className = "load-older";
    earlier.textContent = "Load earlier messages";
    earlier.addEventListener("click", async () => {
      const id = conversationId;
      earlier.disabled = true;
      try {
        const older = await historyPage(id, result.before);
        if (conversationId === id && earlier.isConnected) showPage(older, earlier);
      } catch { showToast("Couldn’t load earlier messages."); }
      finally { earlier.disabled = false; }
    });
    page.append(earlier);
  }
  for (const message of result.messages) addMessage(message.role, message.content, {parent: page});
  if (olderButton) {
    const height = messagesNode.scrollHeight;
    const top = messagesNode.scrollTop;
    olderButton.replaceWith(page);
    messagesNode.scrollTo({top: top + messagesNode.scrollHeight - height, behavior:"instant"});
  } else {
    messagesNode.append(page);
    messagesNode.scrollTo({top: messagesNode.scrollHeight, behavior:"instant"});
  }
}

async function loadHistory() {
  changingChat = true;
  updateChatControls();
  try { showPage(await historyPage(conversationId)); }
  catch (error) { showToast(error.message); }
  finally {
    changingChat = false;
    updateChatControls();
  }
}

async function selectChat(id) {
  if (live || changingChat || currentRequest || screenPending || sendNode.disabled || voicePollTimer ||
      capturePending || activeSpeechButton) {
    showToast("Finish the current task or voice session before switching chats.");
    return;
  }
  historyDrawer(false);
  setView("chat");
  if (id === conversationId) { inputNode.focus(); return; }
  changingChat = true;
  updateChatControls();
  try {
    const fresh = !id;
    if (fresh) {
      const created = await api("/api/chats", {method:"POST", body:JSON.stringify({project_id: projectId || null})});
      id = created.id;
    }
    const cached = tabChats.get(id);
    const page = !fresh && !cached ? await historyPage(id) : null;
    // Detached nodes keep unsaved drafts and local-only actions in this page's
    // memory. Neither sensitive commands nor transcripts enter browser storage.
    if (messagesNode.querySelector(".message") || inputNode.value) {
      tabChats.set(conversationId, {nodes: Array.from(messagesNode.children),
        draft: inputNode.value, voice: voiceDraft});
    }
    rememberChat(id);
    tabChats.delete(id);
    messagesNode.replaceChildren();
    if (cached) {
      messagesNode.append(...cached.nodes);
    } else if (page?.messages.length) {
      showPage(page);
    } else {
      const welcome = welcomeTemplate.cloneNode(true);
      configureWelcome(welcome);
      messagesNode.append(welcome);
    }
    inputNode.value = cached?.draft || "";
    inputNode.dispatchEvent(new Event("input"));
    voiceDraft = !!cached?.voice;
    chatFilter.value = "";
    renderChats();
    chatList.scrollTop = 0;
    messagesNode.scrollTo({top: cached ? messagesNode.scrollHeight : messagesNode.scrollTop, behavior:"instant"});
  } catch (error) {
    showToast(error.message);
  } finally {
    changingChat = false;
    updateChatControls();
    inputNode.focus();
  }
}

newChat.addEventListener("click", () => selectChat(null));
chatFilter.addEventListener("input", renderChats);
document.querySelector("#history-toggle").addEventListener("click", () => historyDrawer(true));
for (const id of ["history-close", "history-dismiss"]) {
  document.getElementById(id).addEventListener("click", () => historyDrawer(false));
}
document.addEventListener("keydown", event => {
  if (event.key === "Escape") historyDrawer(false);
});
window.addEventListener("focus", () => { if (!currentRequest) refreshChats(); });
const terminal = new Set(["completed", "cancelled", "failed"]);

function progress(message, state, label) {
  message.progress.dataset.state = state;
  message.progress.textContent = label;
  message.progress.classList.remove("hidden");
}

async function reconcile(id, message) {
  progress(message, "pending", "Checking task status…");
  const deadline = Date.now() + 125000;
  try {
    while (Date.now() < deadline) {
      const status = await api("/api/task?request_id=" + encodeURIComponent(id), {
        signal: AbortSignal.timeout(4000),
      });
      if (status.state === "unknown") break;
      const label = status.kind === "chat" ? "Response" : "Task";
      if (terminal.has(status.state)) {
        progress(message, status.state, label + " " + status.state);
        message.content.textContent = "Stream interrupted. " + label + " " + status.state + ".";
        return;
      }
      progress(message, status.state, label + " " + status.state + "…");
      await new Promise(resolve => setTimeout(resolve, 500));
    }
  } catch {}
  progress(message, "failed", "Status unavailable");
  message.content.textContent = "Connection lost. Check the result before retrying. Reload if JARVIS restarted.";
}

function confirmSave(message, event) {
  const panel = document.createElement("div");
  panel.className = "save-confirmation";
  const prompt = document.createElement("p");
  prompt.textContent = event.modified + " of " + event.tabs + " Notepad tabs have changes. " +
    "Save them to their current files and close this window? " +
    "Choose filenames in Notepad if prompted. This request expires in 45 seconds.";
  panel.append(prompt);
  let sent = false;
  for (const approve of [true, false]) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = approve ? "primary-button" : "text-button";
    button.textContent = approve ? "Save all and close" : "Cancel";
    button.addEventListener("click", async () => {
      if (sent || currentTaskId !== event.request_id || !panel.isConnected) return;
      sent = true;
      for (const control of panel.querySelectorAll("button")) control.disabled = true;
      try {
        await api("/api/chat/confirm-save", {
          method: "POST", signal: AbortSignal.timeout(4000),
          body: JSON.stringify({request_id: event.request_id, nonce: event.nonce, approve}),
        });
        panel.remove();
      } catch {
        prompt.textContent = "Couldn’t verify your choice. Check the task status before retrying.";
      }
    });
    panel.append(button);
  }
  message.progress.after(panel);
  return panel;
}

async function consumeStream(response, assistantMessage) {
  if (!response.ok || !response.body) {
    const result = await response.json().catch(() => ({}));
    throw new Error(result.error || "Chat request failed.");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let buffer = "";
  let previous = 0;
  let confirmation;
  let chat = false;
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() || "";
      for (const frame of frames) {
        const line = frame.split(/\r?\n/).find(entry => entry.startsWith("data: "));
        if (!line) continue;
        const event = JSON.parse(line.slice(6));
        if (event.seq <= previous) continue;
        if (event.seq !== previous + 1) throw new Error("Stream interrupted.");
        previous = event.seq;
        if (event.type === "accepted") {
          if (event.request_id !== currentTaskId) throw new Error("Task changed.");
          chat = event.kind === "chat";
          assistantMessage.phase?.(chat ? "Thinking" : "Working");
          progress(assistantMessage, "pending", event.position > 1 ? "Queue position " + event.position : "Accepted");
        }
        if (event.type === "confirm_save") {
          if (chat || confirmation || event.request_id !== currentTaskId) throw new Error("Task changed.");
          confirmation = confirmSave(assistantMessage, event);
          assistantMessage.phase?.("Confirm save");
        }
        if (event.type === "care" && !chat) {
          renderCare(event.section, event.report);
          const link = careElement("button", "Open PC care", "primary-button care-link");
          link.addEventListener("click", () => setView("care"));
          assistantMessage.content.after(link);
        }
        if (event.type === "delta") {
          if (chat) assistantMessage.phase?.("Answering");
          assistantMessage.content.textContent += event.text;
        }
        if (event.type === "progress") {
          if (!chat && event.state === "executing") assistantMessage.phase?.("Working");
          progress(assistantMessage, event.state, event.message);
        }
        if (event.type === "error") assistantMessage.content.textContent = event.error;
        if (event.type === "done") {
          if (!terminal.has(event.state)) throw new Error("Missing task status.");
          if (event.state === "cancelled") assistantMessage.content.textContent = "Stopped. Completed steps remain in place.";
          progress(assistantMessage, event.state, chat ? "Response " + event.state : "Task " + event.state);
          return event.state;
        }
        messagesNode.scrollTop = messagesNode.scrollHeight;
      }
      if (done) throw new Error("Stream interrupted.");
    }
  } finally {
    confirmation?.remove();
    await reader.cancel().catch(() => {});
  }
}

async function approval(action, target, label) {
  const result = await api("/api/approval", {
    method: "POST", body: JSON.stringify({ action, target }),
  });
  if (!confirm(label)) return null;
  return { "X-Jarvis-Approval": result.approval };
}

function setBusy(id) {
  currentTaskId = id;
  currentRequest = id ? new AbortController() : null;
  if (id) sessionStorage.setItem(taskKey(), id);
  else sessionStorage.removeItem(taskKey());
  stopNode.classList.toggle("hidden", !id);
  sendNode.classList.toggle("hidden", !!id && !live);
  updateChatControls();
  setPhase(id ? "Working" : "Ready");
}

async function stopTask() {
  if (!currentTaskId) return;
  try {
    const result = await api("/api/chat/cancel", {
      method: "POST", body: JSON.stringify({request_id: currentTaskId}),
      signal: AbortSignal.timeout(3000),
    });
    if (!result.cancelled) showToast("Checking final task status…");
  } catch {
    showToast("Could not confirm cancellation. Check task status.");
  }
}

async function sendMessage(text = inputNode.value, image = null, owner = null, item = null) {
  if (changingChat) return;
  const prompt = text.trimStart();
  if (!prompt) return;
  if (!owner && !image && !live && /^(?:start|resume) live (?:commands|mode)[.! ]*$/i.test(prompt)) {
    if (text === inputNode.value) inputNode.value = "";
    return startLive();
  }
  if (live && !owner) {
    if (image) return showToast("Pause live commands before a screen request.");
    if (/^(?:stop|pause|cancel|stop listening|pause live|ruk jao|bas karo)[.! ]*$/i.test(prompt)) {
      if (text === inputNode.value) inputNode.value = "";
      return pauseLive();
    }
    if (!live.id) return showToast("Wait for the live microphone to start.");
    const session = live;
    if (text === inputNode.value) {
      inputNode.value = "";
      inputNode.style.height = "auto";
    }
    try {
      await liveRequest("text", {live_id: session.id, message: prompt});
      return "queued";
    } catch (error) {
      if (!inputNode.value) inputNode.value = text;
      if (live === session) pauseLive(error.message);
      return;
    }
  }
  if (owner && live !== owner) return;
  if (currentRequest) {
    if (/^(?:stop|cancel|stop (?:that )?task|ruk jao)[.! ]*$/i.test(prompt)) {
      inputNode.value = "";
      await stopTask();
    } else if (document.querySelector(".save-confirmation")) {
      showToast("Use Save all and close or Cancel in the Notepad prompt.");
    } else showToast("Wait for the current task or stop it first.");
    return;
  }
  addMessage("user", image ? prompt + "\n[One-time screen capture attached]" : prompt);
  const speakReply = voiceDraft && !image && prompt === inputNode.value.trimStart() && replyToggle.checked;
  if (!owner) {
    voiceDraft = false;
    inputNode.value = "";
    inputNode.style.height = "auto";
  }
  const message = addMessage("assistant", "", { pending: true });
  message.phase = setPhase;
  const search = !image && prompt.match(/^(?:search (?:the )?web for|google) (.{1,300})$/i);
  if (search) {
    sendNode.disabled = true;
    try {
      const headers = await approval("search", search[1], "Send this query to Google?\n" + search[1]);
      if (owner) {
        if (live !== owner) { message.content.textContent = "Search cancelled."; return; }
        const result = await api("/api/live/search", {method:"POST", headers: headers || {}, body:JSON.stringify({
          message:prompt, request_id:item.id, live_id:owner.id, conversation_id:conversationId, approve:!!headers
        })});
        message.content.textContent = result.requested ? "Browser launch requested." : "Search cancelled.";
      } else if (!headers) message.content.textContent = "Search cancelled.";
      else {
        const result = await api("/api/search", {method:"POST", headers, body: JSON.stringify({query:search[1]})});
        message.content.textContent = result.requested ? "Browser launch requested. Check the browser for results." : "Browser unavailable.";
      }
    } catch {
      message.content.textContent = "Search unavailable or confirmation expired.";
      if (owner && live === owner) pauseLive();
    }
    finally { sendNode.disabled = false; message.content.classList.remove("streaming"); renderChats(); }
    return "completed";
  }
  setBusy(item?.id || crypto.randomUUID());
  const timeout = setTimeout(() => currentRequest?.abort(), 130000);
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { ...authHeaders, "Content-Type": "application/json" },
      signal: currentRequest.signal,
      body: JSON.stringify({
        message: prompt,
        request_id: currentTaskId,
        ...(owner ? {live_id: owner.id} : {}),
        conversation_id: conversationId,
        model: modelNode.value,
        context: Number(contextNode.value),
        ...getInferenceSettings(),
        image,
      }),
    });
    if (!response.ok) {
      const failure = await response.json().catch(() => ({}));
      progress(message, "failed", "Request rejected");
      message.content.textContent = response.status === 403 ? "Reload to reconnect to JARVIS." : failure.error || "Request rejected.";
      return;
    }
    const state = await consumeStream(response, message);
    if (owner && live === owner && replyToggle.checked && !activeSpeechButton &&
        state !== "cancelled" && !owner.pending) {
      const answer = message.content.textContent.trim();
      await speakText(answer.length > 420 ? answer.slice(0, 400) + " See the rest in chat." : answer,
        message.speechButton, owner);
    } else if (!owner && state === "completed" && speakReply && replyToggle.checked && !voicePollTimer && !capturePending
        && !document.hidden && !activeSpeechButton) {
      await speakText(message.content.textContent, message.speechButton);
    }
    return state;
  } catch {
    await reconcile(currentTaskId, message);
  } finally {
    clearTimeout(timeout);
    message.content.classList.remove("streaming");
    message.speechButton.hidden = !message.content.textContent.trim();
    setBusy("");
    refreshChats();
  }
}

function getInferenceSettings() {
  const settings = {
    temperature: Number(document.querySelector("#temperature-select").value),
    max_tokens: Number(document.querySelector("#output-select").value),
    gpu_mode: document.querySelector("#gpu-select").value,
    keep_alive: document.querySelector("#keep-alive-select").value,
    think:
      document.querySelector("#think-toggle").checked &&
      !document.querySelector("#think-toggle").disabled,
  };
  localStorage.setItem(settingsKey, JSON.stringify(settings));
  return settings;
}

async function analyzeScreen() {
  if (live) return showToast("Pause live commands before a screen request.");
  if (changingChat || screenPending || currentRequest) return;
  if (!selectedCapabilities.includes("vision")) {
    showToast("Choose a vision-capable model first.");
    return;
  }
  screenPending = true;
  let stream;
  try {
    stream = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: "window" },
      audio: false,
    });
    const video = document.createElement("video");
    video.srcObject = stream;
    await video.play();
    await new Promise((resolve) => setTimeout(resolve, 200));
    const track = stream.getVideoTracks()[0];
    const settings = track.getSettings();
    const canvas = document.createElement("canvas");
    canvas.width = Math.min(settings.width || video.videoWidth, 1920);
    canvas.height = Math.min(settings.height || video.videoHeight, 1080);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    const image = canvas.toDataURL("image/jpeg", 0.75);
    canvas.width = canvas.height = 0;
    video.srcObject = null;
    stream.getTracks().forEach((item) => item.stop());
    stream = null;
    const question =
      inputNode.value.trim() || "Describe what is on my screen and help me with anything that needs attention.";
    inputNode.value = "";
    await sendMessage(question, image);
  } catch (error) {
    showToast(error.name === "NotAllowedError" ? "Screen capture was cancelled." : error.message);
  } finally {
    stream?.getTracks().forEach((track) => track.stop());
    screenPending = false;
  }
}

async function renderMemoryPreview() {
  try {
    const result = await api("/api/memory");
    const node = document.querySelector("#memory-preview");
    node.replaceChildren();
    if (!result.memories.length) {
      node.innerHTML = '<p class="empty-note">Nothing saved yet.</p>';
      return;
    }
    for (const memory of result.memories.slice(0, 3)) {
      const item = document.createElement("p");
      item.className = "memory-preview-item";
      item.textContent = memory.content;
      node.append(item);
    }
  } catch {}
}

async function loadAudioCapabilities() {
  const voiceNode = document.querySelector("#voice-select");
  const micButton = document.querySelector("#mic-button");
  try {
    const audio = await api("/api/audio/capabilities");
    const voices = Array.isArray(audio.voices) ? audio.voices : audio.voices ? [audio.voices] : [];
    const recognizers = Array.isArray(audio.recognizers)
      ? audio.recognizers
      : audio.recognizers
        ? [audio.recognizers]
        : [];
    voiceNode.replaceChildren(
      ...voices.map((voice) => {
        const option = document.createElement("option");
        option.value = voice.name;
        option.textContent = voice.label || `${voice.name} · ${voice.culture}`;
        return option;
      }),
    );
    if (!voices.length) {
      voiceNode.replaceChildren(new Option("No local voice installed", ""));
    } else {
      const savedVoice = localStorage.getItem(voiceKey);
      const preferred =
        voices.find((voice) => voice.name === savedVoice)?.name ||
        voices.find((voice) => voice.name.startsWith("Piper Neural"))?.name ||
        voices.find((voice) => /Zira/i.test(voice.name))?.name ||
        voices[0].name;
      voiceNode.value = preferred;
      localStorage.setItem(voiceKey, preferred);
    }
    const inputs = [];
    if (audio.whisper) {
      inputs.push(new Option("Whisper · English", "en"), new Option("Whisper · Auto-detect", "auto"),
        new Option("Whisper · Hindi", "hi"));
      if (audio.default_input) inputDevice.options[0].text = "Windows default · " + audio.default_input;
      for (const [id, name] of Object.entries(audio.microphones)) inputDevice.add(new Option(name, id));
      const saved = localStorage.getItem("jarvis.microphone");
      const device = [...inputDevice.options].find(item => item.text === saved);
      if (device) inputDevice.value = device.value;
    }
    if (recognizers.length) inputs.push(new Option("Windows dictation · English", "windows"));
    inputLanguage.replaceChildren(...inputs);
    const language = localStorage.getItem("jarvis.input-language");
    if (inputs.some(item => item.value === language)) inputLanguage.value = language;
    inputLanguage.disabled = !inputs.length;
    micButton.disabled = !inputs.length;
    replyToggle.disabled = !voices.length || !inputs.length;
    replyToggle.checked = !replyToggle.disabled && sessionStorage.getItem("jarvis.voice-replies") === "yes";
    renderMicrophone("");
    if (!voices.length) document.querySelector("#stop-speaking").disabled = true;
  } catch (error) {
    voiceNode.replaceChildren(new Option("Speech unavailable", ""));
    micButton.disabled = true;
    micButton.title = error.message;
  }
}

function renderMicrophone(phase) {
  voicePhase = phase;
  window.chrome?.webview?.postMessage(live || phase ? "mic-on" : "mic-off");
  const button = document.querySelector("#mic-button");
  const state = document.querySelector("#voice-state");
  const windows = inputLanguage.value === "windows";
  const finish = phase === "Listening" && !windows;
  inputLanguage.disabled = !!live || !!phase || !inputLanguage.options.length;
  inputDevice.disabled = !!live || !!phase || windows || inputDevice.options.length < 2;
  button.disabled = !!live || !inputLanguage.options.length || (!!phase && !finish);
  liveToggle.disabled = !!phase || windows || !inputLanguage.options.length;
  liveToggle.title = windows ? "Choose Whisper in Inference settings to use live commands." :
    "Continuously listen and automatically send each phrase until you say stop.";
  button.textContent = finish ? "■ Finish" : "◉ Push to talk";
  button.title = finish ? "Finish and transcribe (Alt+M)" :
    (inputLanguage.selectedOptions[0]?.text || "No local speech recognizer") + " · Ctrl+Alt+J or Alt+M";
  button.classList.toggle("listening", phase === "Listening");
  const micName = inputDevice.selectedOptions[0].text.replace(/^Windows default · /, "").split(" (")[0];
  state.textContent = phase ? phase + " · " + (windows ? "Windows" : finish ? micName : "Whisper") : "";
  const meter = document.querySelector("#mic-level");
  meter.classList.toggle("hidden", !finish);
  meter.value = 0;
  state.classList.toggle("hidden", !phase);
  document.querySelector("#cancel-mic").classList.toggle("hidden", !phase);
  renderPhase();
}

function clearCapture() {
  clearInterval(voicePollTimer);
  voicePollTimer = null;
  voiceSessionId = "";
  renderMicrophone("");
}

async function cancelCapture() {
  if (!voicePhase) return;
  const session_id = voiceSessionId;
  clearCapture();
  if (session_id) {
    try {
      await api("/api/voice/stop", {method:"POST", body: JSON.stringify({session_id}), keepalive:true});
    } catch (error) { showToast(error.message); }
  }
}

async function toggleVoiceCapture() {
  if (document.querySelector("#mic-button").disabled || capturePending || changingChat) return;
  capturePending = true;
  try {
    if (voiceSessionId) {
      const session_id = voiceSessionId;
      renderMicrophone("Transcribing");
      await api("/api/voice/finish", {method:"POST", body: JSON.stringify({session_id})});
      return;
    }
    renderMicrophone("Starting");
    if (activeSpeechButton) await stopSpeaking();
    if (!voicePhase) return;
    const result = await api("/api/voice/start", {method:"POST", body: JSON.stringify({
      language: inputLanguage.value, device: inputLanguage.value === "windows" ? "default" : inputDevice.value,
    })});
    if (!voicePhase) {
      await api("/api/voice/stop", {method:"POST", body: JSON.stringify({session_id:result.session_id})});
      return;
    }
    voiceSessionId = result.session_id;
    voicePollTimer = setInterval(checkVoiceCapture, 220);
    checkVoiceCapture();
  } catch (error) {
    await cancelCapture();
    showToast(error.message);
  } finally {
    capturePending = false;
    renderPhase();
  }
}

async function checkVoiceCapture() {
  const session = voiceSessionId;
  try {
    const result = await api("/api/voice/status", {signal: AbortSignal.timeout(4000)});
    if (!voicePollTimer || session !== voiceSessionId) return;
    if (result.session_id !== session) {
      clearCapture();
      return;
    }
    const phase = {starting:"Starting", listening:"Listening", transcribing:"Transcribing"}[result.state];
    if (phase) {
      if (phase === "Transcribing" || (phase === "Listening" && voicePhase === "Starting")) {
        if (phase !== voicePhase) renderMicrophone(phase);
      }
      if (voicePhase === "Listening") document.querySelector("#mic-level").value = result.level || 0;
      return;
    }
    clearCapture();
    if (result.state === "recognized" && result.result && session !== lastAppliedVoiceSession) {
      lastAppliedVoiceSession = session;
      if (currentRequest && /^(?:stop|cancel|stop task|ruk jao)[.! ]*$/i.test(result.result)) {
        await stopTask();
        return;
      }
      if (inputNode.value.trim()) {
        showToast("Voice input left your existing draft unchanged.");
        return;
      }
      inputNode.value = result.result;
      inputNode.dispatchEvent(new Event("input"));
      voiceDraft = true;
      inputNode.focus();
      showToast("Speech transcribed locally. Review it, then send.");
    } else if (result.state === "error") {
      showToast(result.error || "No speech was recognized.");
    }
  } catch (error) {
    if (session !== voiceSessionId) return;
    await cancelCapture();
    showToast(error.message);
  }
}

inputLanguage.addEventListener("change", () => {
  localStorage.setItem("jarvis.input-language", inputLanguage.value);
  renderMicrophone("");
});
inputDevice.addEventListener("change", () =>
  localStorage.setItem("jarvis.microphone", inputDevice.selectedOptions[0].text));
document.querySelector("#cancel-mic").addEventListener("click", cancelCapture);
window.addEventListener("pagehide", cancelCapture);

function liveRequest(action, body, keepalive = false) {
  return api("/api/live/" + action, {
    method: "POST", body: JSON.stringify(body), keepalive,
    signal: AbortSignal.timeout(6000),
  });
}

function renderLive() {
  document.body.classList.toggle("live-on", !!live);
  liveToggle.setAttribute("aria-pressed", String(!!live));
  liveToggle.textContent = live ? "Ⅱ Pause live" : "▶ Live commands";
  livePause.classList.toggle("hidden", !live);
  document.querySelector("#live-strip").classList.toggle("hidden", !live);
  sendNode.classList.toggle("hidden", !!currentRequest && !live);
  updateChatControls();
  renderMicrophone("");
}

async function pauseLive(reason = "Live commands paused.", notify = true) {
  const owner = live;
  if (!owner) return;
  live = null;
  clearTimeout(owner.timer);
  renderLive();
  if (reason) showToast(reason);
  if (owner.id && notify) {
    try { await liveRequest("pause", {live_id: owner.id}, true); }
    catch { showToast("Lost contact. The microphone will stop when the session expires."); }
  }
}

async function pollLive(owner) {
  if (live !== owner) return;
  try {
    const result = await liveRequest("poll", {live_id: owner.id});
    if (live !== owner) return;
    if (result.state === "paused") return pauseLive(result.notice, false);
    const next = result.next;
    owner.pending = result.pending - (next && next.id === owner.last ? 1 : 0);
    owner.phase = {starting:"Starting", listening:"Listening", transcribing:"Transcribing"}[result.state];
    const micStatus = document.querySelector("#live-state");
    const status = result.stop_only ? "Listening for stop only" :
      result.state === "starting" ? "Starting Whisper…" : "Mic on · " + owner.phase;
    if (micStatus.textContent !== status) micStatus.textContent = status;
    document.querySelector("#live-level").value = result.level;
    const queue = document.querySelector("#live-queue");
    queue.textContent = result.notice || (owner.pending ? owner.pending + " queued" : "Auto-send on");
    renderPhase();
    if (next && next.id !== owner.last && !owner.dispatching && !currentRequest && !activeSpeechButton) {
      owner.dispatching = true;
      owner.last = next.id;
      owner.pending = result.pending - 1;
      // Keep polling while the task streams so voice stop can interrupt it.
      sendMessage(next.text, null, owner, next).then(state => {
        if (live === owner && !state) pauseLive("Live paused. Check the last task before resuming.");
      }).catch(() => {
        if (live === owner) pauseLive("Live paused after a task error.");
      }).finally(() => { owner.dispatching = false; });
    }
    owner.timer = setTimeout(() => pollLive(owner), 300);
  } catch (error) {
    if (live === owner) pauseLive(error.message);
  }
}

async function startLive() {
  if (live || currentRequest || changingChat || voicePhase || capturePending || screenPending || activeSpeechButton ||
      liveToggle.disabled || sendNode.disabled) {
    showToast("Finish the current task and choose Whisper in Inference settings first.");
    return;
  }
  if (activeAutomationMode !== "assistant") return showToast("Live commands require Assistant mode.");
  if (!sessionStorage.getItem("jarvis.live.info")) {
    if (!confirm("Start live commands? JARVIS will listen continuously and send speech to this chat automatically, including nearby voices. Say “stop” to pause. Ordinary chat is saved locally.")) return;
    sessionStorage.setItem("jarvis.live.info", "seen");
  }
  const owner = live = {id:"", phase:"Starting", pending:0};
  document.querySelector("#live-state").textContent = "Starting Whisper…";
  document.querySelector("#live-queue").textContent = "";
  document.querySelector("#live-level").value = 0;
  renderLive();
  try {
    const data = await liveRequest("start", {
      conversation_id: conversationId, language: inputLanguage.value, device: inputDevice.value,
    });
    owner.id = data.live_id;
    if (live !== owner) {
      await liveRequest("pause", {live_id: owner.id}, true);
      return;
    }
    pollLive(owner);
  } catch (error) {
    if (live === owner) pauseLive(error.message);
  }
}
liveToggle.addEventListener("click", () => live ? pauseLive() : startLive());
livePause.addEventListener("click", () => pauseLive());
window.addEventListener("pagehide", () => { if (live) pauseLive(""); });

async function speakText(text, button, owner = null) {
  if (!text.trim()) return;
  try {
    await api("/api/speak", {
      method: "POST",
      body: JSON.stringify({
        text: text.slice(0, 4000),
        ...(owner ? {live_id: owner.id} : {}),
        voice: document.querySelector("#voice-select").value,
        rate: Number(document.querySelector("#speech-rate").value),
        volume: Number(document.querySelector("#speech-volume").value),
      }),
    });
    if (owner && live !== owner) return;
    activeSpeechButton = button;
    renderPhase();
    button.textContent = "◖ Speaking…";
    document.querySelector("#stop-speaking").classList.remove("hidden");
    if (speechPollTimer) clearInterval(speechPollTimer);
    speechPollTimer = setInterval(checkSpeechOutput, 500);
  } catch (error) {
    showToast(error.message);
  }
}

async function checkSpeechOutput() {
  try {
    const result = await api("/api/speak/status");
    if (result.state === "speaking") return;
    clearInterval(speechPollTimer);
    speechPollTimer = null;
    if (activeSpeechButton) activeSpeechButton.textContent = "◖ Speak";
    activeSpeechButton = null;
    document.querySelector("#stop-speaking").classList.add("hidden");
    if (result.state === "error" && result.error) showToast(result.error);
  } catch (error) {
    clearInterval(speechPollTimer);
    speechPollTimer = null;
    document.querySelector("#stop-speaking").classList.add("hidden");
    if (activeSpeechButton) activeSpeechButton.textContent = "◖ Speak";
    activeSpeechButton = null;
    showToast(error.message);
  } finally { renderPhase(); }
}

async function stopSpeaking() {
  try {
    await api("/api/speak/stop", { method: "POST", body: "{}" });
  } catch (error) {
    showToast(error.message);
  }
  if (speechPollTimer) clearInterval(speechPollTimer);
  speechPollTimer = null;
  if (activeSpeechButton) activeSpeechButton.textContent = "◖ Speak";
  activeSpeechButton = null;
  renderPhase();
  document.querySelector("#stop-speaking").classList.add("hidden");
}

async function loadMemories(query = "") {
  try {
    const result = await api("/api/memory/search", { method: "POST", body: JSON.stringify({query}) });
    const list = document.querySelector("#memory-list");
    list.replaceChildren();
    if (!result.memories.length) {
      list.innerHTML = '<p class="empty-note">No saved memories. Ask JARVIS to remember a useful preference or add one above.</p>';
      return;
    }
    for (const memory of result.memories) {
      const card = document.createElement("article");
      card.className = "memory-card";
      const text = document.createElement("p");
      text.textContent = memory.content;
      const meta = document.createElement("small");
      meta.textContent = `${memory.source} · ${new Date(memory.created_at).toLocaleString()}`;
      const remove = document.createElement("button");
      remove.className = "delete-button";
      remove.textContent = "Forget";
      remove.setAttribute("aria-label", `Forget memory: ${memory.content}`);
      remove.addEventListener("click", async () => {
        try {
          const headers = await approval("forget", String(memory.id), "Forget this saved memory?");
          if (!headers) return;
          await api(`/api/memory/${memory.id}`, { method: "DELETE", headers });
          loadMemories(query);
          renderMemoryPreview();
        } catch (error) {
          showToast(error.message);
        }
      });
      card.append(text, meta, remove);
      list.append(card);
    }
  } catch (error) {
    showToast(error.message);
  }
}

const careNode = name => document.querySelector("#care-" + name);
function careElement(tag, text, style = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = style;
  return node;
}
const careRequest = (action, data = {}, headers = {}) =>
  api("/api/care/" + action, {method: "POST", body: JSON.stringify(data), headers});

function renderCare(section, report) {
  if (section === "large_files") {
    const results = careNode("results");
    results.replaceChildren(careElement("p", (report.partial ? "Partial results. " : "") +
      (report.large.length ? "Largest documents, archives and media found in personal folders, 10 MB or more." :
        "No matching large files found in the folders checked.")));
    for (const file of report.large) {
      const row = careElement("div", "", "care-row");
      const reveal = careElement("button", "Show in Explorer", "text-button");
      reveal.addEventListener("click", () => {
        if (currentRequest || inputNode.value.trim() || voiceSessionId) {
          showToast("Finish the current task, draft or voice session first.");
          return;
        }
        setView("chat");
        sendMessage('Reveal file "' + file.path + '"');
      });
      row.append(careElement("span", formatBytes(file.size) + " · " + file.path), reveal);
      results.append(row);
    }
    return;
  }
  if (section === "storage_review") return renderCleanup(report);
  for (const name of ["errors", "apps", "security"]) {
    careNode(name).replaceChildren(...report[name].map(line => careElement("div", line)));
  }
  const drives = careNode("drives");
  drives.replaceChildren();
  if (!report.drives.length) drives.textContent = "Disk information unavailable";
  for (const disk of report.drives) {
    const meter = document.createElement("meter");
    meter.max = disk.total;
    meter.value = disk.total - disk.free;
    meter.setAttribute("aria-label", disk.name + " used space");
    drives.append(careElement("div", disk.name + " · " + (disk.free ? formatBytes(disk.free) : "0 B") +
      " free of " + formatBytes(disk.total) + (disk.low ? " · Low space" : "")), meter);
  }
  careNode("time").textContent = "Checked " + new Date(report.checked * 1000).toLocaleTimeString();
  const badge = careNode("count");
  badge.classList.toggle("hidden", !report.alerts.length);
  badge.textContent = report.alerts.length;
  badge.title = report.alerts.join(", ");
  if (report.alerts.length && careNode("notify").checked &&
      localStorage.getItem("jarvis.care.last") !== report.fingerprint) {
    showToast("PC care · " + badge.title);
    window.chrome?.webview?.postMessage("care-alert");
  }
  localStorage.setItem("jarvis.care.last", report.fingerprint);
}

function renderCleanup(report) {
  const review = careNode("review");
  review.replaceChildren(careElement("p", report.files.length ?
    "Up to 12 old .tmp files in your local Temp folder. Check only files you no longer need. Deletion skips the Recycle Bin." :
    "No eligible .tmp files found in the local Temp folder. Try Windows cleanup for more options."));
  if (!report.files.length) return;
  const remove = careElement("button", "Delete selected permanently", "primary-button care-delete");
  const selected = new Set();
  remove.disabled = true;
  for (const file of report.files) {
    const label = careElement("label", "", "care-row");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.addEventListener("change", () => {
      if (box.checked) selected.add(file.id);
      else selected.delete(file.id);
      remove.disabled = !selected.size;
    });
    label.append(box, careElement("span", file.name), careElement("small", file.days + " days · " + formatBytes(file.size)));
    review.append(label);
  }
  remove.addEventListener("click", async () => {
    const files = report.files.filter(file => selected.has(file.id));
    const ids = files.map(file => file.id).sort();
    const target = [report.preview, ...ids].join(":");
    const names = files.map(file => file.name + " (" + formatBytes(file.size) + ")").join("\n");
    const controls = [...review.querySelectorAll("input, button")];
    controls.forEach(control => control.disabled = true);
    try {
      const headers = await approval("cleanup", target,
        "Permanently delete these files from your local Temp folder?\n\n" + names +
        "\n\nThis skips the Recycle Bin and cannot be undone.");
      if (!headers || !remove.isConnected) return;
      const result = await careRequest("clean", {preview: report.preview, ids}, headers);
      const skipped = files.filter(file => !result.removed.includes(file.id));
      review.replaceChildren(careElement("p", result.removed.length + " deletions verified. " +
        (skipped.length ? "Skipped or unverified — " + skipped.map(f => f.name).join(", ") : "")));
      refreshCare(true);
    } catch (error) {
      showToast(error.message);
    } finally {
      controls.forEach(control => control.disabled = false);
    }
  });
  review.append(remove);
}

async function refreshCare(refresh = false) {
  const button = careNode("refresh");
  if (button.disabled) return;
  button.disabled = true;
  careNode("time").textContent = "Checking Windows…";
  try {
    renderCare("pc_health", await careRequest("health", {refresh}));
  } catch (error) {
    careNode("time").textContent = error.message;
  } finally { button.disabled = false; }
}

careNode("notify").checked = localStorage.getItem("jarvis.care.notify") !== "off";
careNode("notify").addEventListener("change", event =>
  localStorage.setItem("jarvis.care.notify", event.target.checked ? "on" : "off"));
careNode("refresh").addEventListener("click", () => refreshCare(true));
for (const [action, section] of [["preview", "storage_review"], ["large", "large_files"]]) {
  const button = careNode(action);
  button.addEventListener("click", async () => {
    button.disabled = true;
    const label = button.textContent;
    button.textContent = "Checking…";
    try { renderCare(section, await careRequest(action)); }
    catch (error) { showToast(error.message); }
    finally { button.disabled = false; button.textContent = label; }
  });
}
document.querySelectorAll("[data-settings]").forEach(button =>
  button.addEventListener("click", () => careRequest("settings", {page: button.dataset.settings})
    .catch(error => showToast(error.message))));

function setView(view) {
  const names = { chat: "Conversation", memory: "Memory", activity: "Activity", care: "PC care" };
  for (const name of Object.keys(names)) {
    document.querySelector(`#${name}-view`).classList.toggle("hidden", name !== view);
  }
  document.querySelector("#page-title").textContent = names[view];
  document.querySelectorAll("[data-view]").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === view);
  });
  document.querySelector("#focus-toggle").classList.toggle("hidden", view !== "chat");
  if (view !== "chat") focusMode(false);
  if (view === "memory") { loadMemories(); loadProjectNotes(); }
  if (view === "activity") refreshStatus();
  if (view === "care") refreshCare();
}

document.querySelectorAll("[data-view]").forEach((button) => {
  button.addEventListener("click", () => setView(button.dataset.view));
});
messagesNode.addEventListener("click", event => {
  const button = event.target.closest(".suggestion");
  if (button) sendMessage(button.dataset.prompt);
});
sendNode.addEventListener("click", () => sendMessage());
stopNode.addEventListener("click", () => live ? pauseLive() : stopTask());
inputNode.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.repeat && !event.isComposing) {
    event.preventDefault();
    sendMessage();
  }
});
inputNode.addEventListener("input", () => {
  voiceDraft = false;
  inputNode.style.height = "auto";
  inputNode.style.height = `${Math.min(inputNode.scrollHeight, 160)}px`;
});
modelNode.addEventListener("change", () => {
  localStorage.setItem(modelKey, modelNode.value);
  refreshStatus();
});
contextNode.value = localStorage.getItem(contextKey) || "4096";
contextNode.addEventListener("change", () => localStorage.setItem(contextKey, contextNode.value));
try {
  const settings = JSON.parse(localStorage.getItem(settingsKey) || "{}");
  if (settings.temperature != null) document.querySelector("#temperature-select").value = settings.temperature;
  if (settings.max_tokens != null) document.querySelector("#output-select").value = settings.max_tokens;
  if (settings.gpu_mode) document.querySelector("#gpu-select").value = settings.gpu_mode;
  if (settings.keep_alive != null) document.querySelector("#keep-alive-select").value = settings.keep_alive;
  document.querySelector("#think-toggle").checked = settings.think === true;
} catch {
  localStorage.removeItem(settingsKey);
}
document.querySelectorAll(
  "#temperature-select, #output-select, #gpu-select, #keep-alive-select, #think-toggle",
).forEach((control) => {
  control.addEventListener("change", getInferenceSettings);
});
document.querySelector("#screen-button").addEventListener("click", analyzeScreen);
document.querySelector("#mic-button").addEventListener("click", toggleVoiceCapture);
document.querySelector("#stop-speaking").addEventListener("click", stopSpeaking);
document.querySelector("#voice-select").addEventListener("change", (event) => {
  localStorage.setItem(voiceKey, event.target.value);
});
automationModeNode.addEventListener("change", () => {
  saveAutomationMode(automationModeNode.value);
});
supervisedAppsNode.addEventListener("change", () => {
  if (activeAutomationMode === "supervised") {
    saveAutomationMode("supervised");
  }
});
document.querySelector("#memory-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const field = document.querySelector("#memory-input");
  if (!field.value.trim()) return;
  try {
    await api("/api/memory", { method: "POST", body: JSON.stringify({ content: field.value }) });
    field.value = "";
    await loadMemories();
    renderMemoryPreview();
    showToast("Memory saved locally.");
  } catch (error) {
    showToast(error.message);
  }
});
document.querySelector("#unload-model").addEventListener("click", async () => {
  const model = modelNode.value;
  if (!model) return;
  try {
    const headers = await approval("unload", model, "Unload " + model + " from Ollama?");
    if (!headers) return;
    await api("/api/model/unload", {
      method: "POST", headers, body: JSON.stringify({ model }),
    });
    showToast("Selected model unloaded.");
    refreshStatus();
  } catch (error) {
    showToast(error.message);
  }
});

const focusToggle = document.querySelector("#focus-toggle");
const phaseLabel = document.querySelector("#focus-phase");
const canvas = document.querySelector("#focus-canvas");
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
let taskPhase = "Ready";
let frameId = 0;
let lastFrame = 0;

function setPhase(value) {
  taskPhase = value;
  renderPhase();
}

function renderPhase() {
  const next = voicePhase || (activeSpeechButton ? "Speaking" :
    live && !currentRequest ? live.phase : taskPhase);
  if (phaseLabel.textContent === next) return;
  phaseLabel.textContent = next;
  if (reduceMotion.matches) drawFocus(0);
}

function focusMode(active) {
  document.body.classList.toggle("focused", active);
  focusToggle.setAttribute("aria-pressed", String(active));
  focusToggle.textContent = active ? "× Exit focus" : "◉ Focus";
  if (frameId) cancelAnimationFrame(frameId);
  frameId = 0;
  if (active) drawFocus(0);
  messagesNode.scrollTop = messagesNode.scrollHeight;
}

function drawFocus(now) {
  if (!document.body.classList.contains("focused") || document.hidden) return;
  const still = reduceMotion.matches;
  if (!still) frameId = requestAnimationFrame(drawFocus);
  if (!still && now && now - lastFrame < 40) return;
  lastFrame = now;
  const {clientWidth: width, clientHeight: height} = canvas;
  if (!width || !height) return;
  const scale = Math.min(devicePixelRatio || 1, 2);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
  }
  ctx.setTransform(scale, 0, 0, scale, width * scale / 2, height * scale / 2);
  ctx.clearRect(-width / 2, -height / 2, width, height);
  const phase = phaseLabel.textContent;
  const color = ({Listening:"#65f6bb", Speaking:"#5deaff", Thinking:"#9b9eff",
    Working:"#60baff", Answering:"#5be6df", "Confirm save":"#ffbc72"})[phase] || "#50c8ef";
  const t = still ? 0 : now * 0.001;
  const radius = Math.min(width, height) * 0.32;
  const turn = Math.PI * 2;
  const energy = phase === "Ready" ? 0.22 : phase === "Speaking" ? 1.4 : 0.85;
  const glow = ctx.createRadialGradient(0, 0, radius * 0.1, 0, 0, radius * 1.55);
  glow.addColorStop(0, color + "16");
  glow.addColorStop(0.56, color + "28");
  glow.addColorStop(1, color + "00");
  ctx.fillStyle = glow;
  ctx.fillRect(-width / 2, -height / 2, width, height);
  ctx.strokeStyle = color;
  for (let ring = 0; ring < 19; ring++) {
    const p = ring / 18;
    ctx.globalAlpha = 0.2 + 0.58 * Math.pow(Math.cos(p * Math.PI + t), 4);
    ctx.lineWidth = ring % 6 ? 0.8 : 1.6;
    ctx.beginPath();
    for (let i = 0; i <= 144; i++) {
      const a = i * turn / 144;
      const wave = Math.sin(a * 3 - t * 1.9 + p * 4) + Math.cos(a * 5 + t * 1.5 + p * 3)
        + energy * Math.sin(a * 9 - t * 3.7 - p * 4) * 0.5;
      const r = radius * (0.75 + p * 0.31 + wave * 0.068 * energy);
      ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r);
    }
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
  ctx.fillStyle = color;
  for (let i = 0; i < 96; i++) {
    const a = turn * i / 96;
    const r = radius * 1.31;
    ctx.globalAlpha = 0.26 + 0.7 * Math.pow(Math.cos(a - t * energy), 12);
    ctx.beginPath();
    ctx.arc(Math.cos(a) * r, Math.sin(a) * r, i % 8 ? 0.9 : 2, 0, turn);
    ctx.fill();
  }
  ctx.globalAlpha = 1;
}

function redrawFocus() {
  if (frameId) cancelAnimationFrame(frameId);
  frameId = 0;
  drawFocus(0);
}
focusToggle.addEventListener("click", () => focusMode(!document.body.classList.contains("focused")));
document.addEventListener("visibilitychange", redrawFocus);
reduceMotion.addEventListener("change", redrawFocus);
window.addEventListener("resize", redrawFocus);
function jarvisPauseMicrophone() {
  if (live) return pauseLive();
  if (voicePhase) return cancelCapture();
}

function jarvisVoiceShortcut() {
  if (live) return pauseLive();
  if (projectDialog.open || changingChat || screenPending) return;
  if (voicePhase === "Starting" || voicePhase === "Transcribing") return;
  if (!voicePhase && document.querySelector("#mic-button").disabled) {
    showToast("Voice input is still loading or unavailable. Check Inference settings.");
    return;
  }
  if (focusToggle.classList.contains("hidden")) setView("chat");
  historyDrawer(false);
  toggleVoiceCapture();
}

document.addEventListener("keydown", event => {
  if (event.repeat || event.isComposing || projectDialog.open) return;
  if (live && event.key === "Escape") {
    event.preventDefault();
    pauseLive();
    return;
  }
  if (event.ctrlKey && event.altKey && !event.shiftKey && !event.metaKey && event.code === "KeyJ") {
    event.preventDefault();
    jarvisVoiceShortcut();
    return;
  }
  if (focusToggle.classList.contains("hidden")) return;
  if (event.key === "Escape" && voicePhase) {
    cancelCapture();
    return;
  }
  if (event.key === "Escape" && document.body.classList.contains("focused")) focusMode(false);
  if (event.altKey && !event.ctrlKey && !event.metaKey && event.code === "KeyM") {
    event.preventDefault();
    toggleVoiceCapture();
  }
});

async function loadProjects() {
  const {projects} = await api("/api/projects");
  const project = projects.find(item => item.id === projectId);
  if (projectId && !project) {
    switchProject("");
    return;
  }
  projectsNode.replaceChildren(new Option("General", ""),
    ...projects.map(item => new Option(item.name, item.id)), new Option("+ New project", "new"));
  projectsNode.value = projectId;
  updateChatControls();
  if (!project) return;
  document.querySelector("#history-project").textContent = project.name;
  document.querySelector("#project-link").classList.remove("hidden");
  document.querySelector("#notebook").classList.remove("hidden");
  document.querySelector("#notebook-title").textContent = project.name;
  document.querySelector("#notebook-path").textContent =
    "Notes live in data/notebooks/" + project.name + "/. Your latest note and relevant entries inform this project’s chat.";
  configureWelcome(document.querySelector("#welcome-card"));
}

function configureWelcome(welcome) {
  if (welcome && document.querySelector("#connection-pill").classList.contains("connected")) {
    welcome.querySelector(".welcome-kicker").textContent = "LOCAL ENGINE ONLINE";
  }
  if (welcome && projectId && !welcome.querySelector(".resume-button")) {
    welcome.querySelector("h2").textContent = document.querySelector("#history-project").textContent;
    welcome.querySelector("p").textContent = "Try “Save project note” followed by a decision or next step.";
    const resume = document.createElement("button");
    resume.className = "primary-button resume-button";
    resume.textContent = "Where did we leave off?";
    resume.addEventListener("click", () => sendMessage(resume.textContent));
    welcome.querySelector(".suggestions").before(resume);
  }
}

function switchProject(id) {
  if (id) sessionStorage.setItem(projectKey, id);
  else sessionStorage.removeItem(projectKey);
  location.reload();
}

async function loadProjectNotes() {
  if (!projectId) return;
  const list = document.querySelector("#note-list");
  try {
    const response = await api("/api/project-notes?conversation_id=" + encodeURIComponent(projectId));
    list.replaceChildren();
    if (!response.notes.length) list.textContent = "No project notes yet.";
    for (const note of response.notes) {
      const card = document.createElement("article");
      card.className = "memory-card";
      const text = document.createElement("p");
      text.textContent = note.text;
      const date = document.createElement("small");
      date.textContent = note.date;
      card.append(text, date);
      list.append(card);
    }
  } catch { list.textContent = "Couldn’t read this project’s notes."; }
}

const projectDialog = document.querySelector("#project-dialog");
projectsNode.addEventListener("change", () => {
  const value = projectsNode.value;
  projectsNode.value = projectId;
  if (live || currentRequest || voicePollTimer || capturePending || activeSpeechButton || changingChat || screenPending ||
      inputNode.value.trim() || Array.from(tabChats.values()).some(chat => chat.draft.trim())) {
    showToast("Finish the current task, voice session or draft before switching projects.");
    return;
  }
  if (value === "new") {
    document.querySelector("#project-error").textContent = "";
    projectDialog.showModal();
  } else switchProject(value);
});
document.querySelector("#project-cancel").addEventListener("click", () => projectDialog.close());
document.querySelector("#project-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("[type=submit]");
  button.disabled = true;
  try {
    const name = document.querySelector("#project-name").value.trim();
    const project = await api("/api/projects", {method: "POST", body: JSON.stringify({name})});
    switchProject(project.id);
  } catch (error) {
    document.querySelector("#project-error").textContent = error.message;
  } finally { button.disabled = false; }
});
document.querySelector("#note-form").addEventListener("submit", async event => {
  event.preventDefault();
  const field = document.querySelector("#note-input");
  if (!field.value.trim() || live || currentRequest || inputNode.value.trim()) {
    showToast("Finish your current chat or draft before adding a note.");
    return;
  }
  const button = event.currentTarget.querySelector("[type=submit]");
  button.disabled = field.disabled = true;
  try {
    const state = await sendMessage("Save project note: " + field.value.trim());
    if (state === "completed") {
      field.value = "";
      await loadProjectNotes();
    } else showToast("Note not saved. Check the message in Conversation.");
  } finally { button.disabled = field.disabled = false; }
});
replyToggle.addEventListener("change", () =>
  sessionStorage.setItem("jarvis.voice-replies", replyToggle.checked ? "yes" : "no"));
loadProjects().catch(() => showToast("Projects unavailable. Reload to reconnect."));
const pendingTask = sessionStorage.getItem(taskKey());
refreshChats();
if (pendingTask) setBusy(pendingTask);
loadHistory().then(async () => {
  if (!pendingTask) return;
  try { await reconcile(pendingTask, addMessage("assistant", "")); }
  finally { setBusy(""); }
});
refreshStatus();
loadAudioCapabilities();
setTimeout(() => refreshCare(), 6000);
setInterval(() => refreshCare(), 15 * 60 * 1000);
setInterval(() => { if (!document.hidden && !currentRequest) refreshStatus(); }, 15000);
