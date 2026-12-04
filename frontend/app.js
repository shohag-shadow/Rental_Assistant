const ACCESS_KEY = "rent_assist_access";
const REFRESH_KEY = "rent_assist_refresh";

const state = {
  access: localStorage.getItem(ACCESS_KEY),
  refresh: localStorage.getItem(REFRESH_KEY),
  user: null,
  chats: [],
  activeThread: null,
  sending: false,
  contextFull: false,
};

const $ = (id) => document.getElementById(id);

const authView = $("auth-view");
const appView = $("app-view");
const authError = $("auth-error");
const chatError = $("chat-error");
const messagesEl = $("messages");
const chatListEl = $("chat-list");
const chatTitleEl = $("chat-title");
const composer = $("composer");
const contextFullEl = $("context-full");
const messageInput = $("message-input");
const sendBtn = $("send-btn");
const renameBtn = $("rename-btn");
const deleteBtn = $("delete-btn");

/* ---------------- Tokens & API ---------------- */

function setTokens(pair) {
  state.access = pair.access_token;
  state.refresh = pair.refresh_token;
  localStorage.setItem(ACCESS_KEY, state.access);
  localStorage.setItem(REFRESH_KEY, state.refresh);
}

function clearTokens() {
  state.access = null;
  state.refresh = null;
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

async function refreshTokens() {
  if (!state.refresh) return false;
  try {
    const res = await fetch("/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: state.refresh }),
    });
    if (!res.ok) return false;
    setTokens(await res.json());
    return true;
  } catch {
    return false;
  }
}

async function api(path, { method = "GET", body, retry = true } = {}) {
  const res = await fetch(path, {
    method,
    headers: {
      ...(body ? { "Content-Type": "application/json" } : {}),
      ...(state.access ? { Authorization: `Bearer ${state.access}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });

  if (res.status === 401 && retry && state.refresh) {
    if (await refreshTokens()) {
      return api(path, { method, body, retry: false });
    }
    showAuth();
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") detail = data.detail;
      else if (data.detail) detail = JSON.stringify(data.detail);
    } catch {
      /* ignore non-JSON errors */
    }
    throw new Error(detail);
  }

  if (res.status === 204) return null;
  return res.json();
}

/* ---------------- Errors & loading ---------------- */

function showError(node, message) {
  node.textContent = message;
  node.classList.toggle("is-hidden", !message);
}

function setSending(isSending) {
  state.sending = isSending;
  sendBtn.disabled = isSending;
  messageInput.disabled = isSending;
}

// A full conversation cannot accept more messages, so the composer is replaced
// by a prompt to start a fresh one.
function setContextFull(isFull) {
  state.contextFull = isFull;
  composer.classList.toggle("is-hidden", isFull);
  contextFullEl.classList.toggle("is-hidden", !isFull);
}

/* ---------------- Auth views ---------------- */

function showAuth() {
  appView.classList.add("is-hidden");
  authView.classList.remove("is-hidden");
  state.user = null;
  state.chats = [];
  state.activeThread = null;
  setContextFull(false);
}

function showApp() {
  authView.classList.add("is-hidden");
  appView.classList.remove("is-hidden");
  $("user-label").textContent = state.user
    ? `${state.user.full_name || state.user.username} · ${state.user.email}`
    : "";
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document
      .querySelectorAll(".tab")
      .forEach((t) => t.classList.toggle("is-active", t === tab));
    const login = tab.dataset.tab === "login";
    $("login-form").classList.toggle("is-hidden", !login);
    $("signup-form").classList.toggle("is-hidden", login);
    showError(authError, "");
  });
});

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  showError(authError, "");
  const form = event.currentTarget;
  const username = form.username.value.trim();
  const password = form.password.value;

  if (!username || !password) {
    showError(authError, "Enter your username and password.");
    return;
  }

  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const pair = await fetch("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!pair.ok) {
      let detail = "Incorrect username or password";
      try {
        const data = await pair.json();
        if (typeof data.detail === "string") detail = data.detail;
      } catch {
        /* ignore */
      }
      throw new Error(detail);
    }
    setTokens(await pair.json());
    form.reset();
    await bootApp();
  } catch (error) {
    showError(authError, error.message);
  } finally {
    button.disabled = false;
  }
});

$("signup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  showError(authError, "");
  const form = event.currentTarget;
  const payload = {
    username: form.username.value.trim(),
    email: form.email.value.trim(),
    password: form.password.value,
    full_name: form.full_name.value.trim() || null,
  };

  if (!payload.username || !payload.email || !payload.password) {
    showError(authError, "Username, email and password are required.");
    return;
  }

  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const res = await fetch("/auth/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      let detail = "Could not create the account";
      try {
        const data = await res.json();
        if (typeof data.detail === "string") detail = data.detail;
        else if (data.detail) detail = JSON.stringify(data.detail);
      } catch {
        /* ignore */
      }
      throw new Error(detail);
    }
    form.reset();

    // Log the new account straight in.
    const pair = await fetch("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: payload.username,
        password: payload.password,
      }),
    });
    if (!pair.ok) throw new Error("Account created — please log in.");
    setTokens(await pair.json());
    await bootApp();
  } catch (error) {
    showError(authError, error.message);
  } finally {
    button.disabled = false;
  }
});

$("logout-btn").addEventListener("click", () => {
  clearTokens();
  showAuth();
});

/* ---------------- Chat list ---------------- */

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

function renderChats() {
  chatListEl.replaceChildren();

  if (!state.chats.length) {
    const hint = document.createElement("p");
    hint.className = "muted";
    hint.style.fontSize = "13px";
    hint.style.padding = "8px";
    hint.textContent = "No chats yet.";
    chatListEl.append(hint);
    return;
  }

  for (const chat of state.chats) {
    const row = document.createElement("div");
    row.className = "chat-item";
    if (chat.thread_id === state.activeThread) row.classList.add("is-active");

    const open = document.createElement("button");
    open.className = "chat-open";
    open.type = "button";
    open.title = chat.title;
    open.append(document.createTextNode(chat.title));
    const date = document.createElement("span");
    date.className = "chat-date";
    date.textContent = formatDate(chat.created_at);
    open.append(date);
    open.addEventListener("click", () => openChat(chat));

    const actions = document.createElement("div");
    actions.className = "chat-actions";

    const rename = document.createElement("button");
    rename.className = "icon-btn";
    rename.type = "button";
    rename.title = "Rename chat";
    rename.textContent = "✎";
    rename.addEventListener("click", () => renameChat(chat));

    const remove = document.createElement("button");
    remove.className = "icon-btn danger";
    remove.type = "button";
    remove.title = "Delete chat";
    remove.textContent = "✕";
    remove.addEventListener("click", () => deleteChat(chat));

    actions.append(rename, remove);
    row.append(open, actions);
    chatListEl.append(row);
  }
}

async function loadChats() {
  state.chats = await api("/chats/");
  renderChats();
}

async function createChat() {
  showError(chatError, "");
  const chat = await api("/chats/", {
    method: "POST",
    body: { title: "New Chat" },
  });
  state.chats.unshift(chat);
  renderChats();
  await openChat(chat);
  messageInput.focus();
}

async function renameChat(chat) {
  const title = window.prompt("Rename chat", chat.title);
  if (!title || !title.trim() || title.trim() === chat.title) return;
  try {
    const updated = await api(`/chats/${chat.thread_id}`, {
      method: "PATCH",
      body: { title: title.trim() },
    });
    Object.assign(chat, updated);
    if (state.activeThread === chat.thread_id) {
      chatTitleEl.textContent = chat.title;
    }
    renderChats();
  } catch (error) {
    showError(chatError, error.message);
  }
}

async function deleteChat(chat) {
  if (!window.confirm(`Delete “${chat.title}”? This cannot be undone.`)) return;
  try {
    await api(`/chats/${chat.thread_id}`, { method: "DELETE" });
    state.chats = state.chats.filter((c) => c.thread_id !== chat.thread_id);
    if (state.activeThread === chat.thread_id) {
      state.activeThread = null;
      chatTitleEl.textContent = "Select a chat";
      showEmptyMessages();
      setChatActionsEnabled(false);
      setContextFull(false);
    }
    renderChats();
  } catch (error) {
    showError(chatError, error.message);
  }
}

function setChatActionsEnabled(enabled) {
  renameBtn.disabled = !enabled;
  deleteBtn.disabled = !enabled;
  sendBtn.disabled = !enabled || state.sending;
  messageInput.disabled = !enabled || state.sending;
}

/* ---------------- Messages ---------------- */

function showEmptyMessages() {
  messagesEl.replaceChildren();
  const empty = document.createElement("div");
  empty.className = "empty";
  const first = document.createElement("p");
  first.textContent = "Pick a chat on the left, or start a new one.";
  const second = document.createElement("p");
  second.className = "muted";
  second.textContent =
    "Try: “2 bedroom flat in Dhaka under 20000” or “cheapest option in Chattogram”.";
  empty.append(first, second);
  messagesEl.append(empty);
}

function escapeHtml(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

// Assistant replies are Markdown. Raw HTML is escaped first so model output
// (or a prompt-injected reply) cannot inject markup into the page.
function renderMarkdown(text) {
  if (!window.marked) return escapeHtml(text);
  return window.marked.parse(escapeHtml(text), { gfm: true, breaks: true });
}

function addBubble(role, text, extraClass) {
  const bubble = document.createElement("div");
  bubble.className = `bubble ${role}${extraClass ? ` ${extraClass}` : ""}`;

  if (role === "assistant" && extraClass !== "typing") {
    bubble.innerHTML = renderMarkdown(text);

    // Keep wide tables scrollable instead of stretching the bubble.
    bubble.querySelectorAll("table").forEach((table) => {
      const wrap = document.createElement("div");
      wrap.className = "table-scroll";
      table.replaceWith(wrap);
      wrap.append(table);
    });

    bubble.querySelectorAll("a").forEach((link) => {
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    });
  } else {
    bubble.textContent = text;
  }

  messagesEl.append(bubble);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return bubble;
}

function renderMessages(messages) {
  messagesEl.replaceChildren();
  const visible = messages.filter(
    (m) => (m.role === "user" || m.role === "assistant") && m.content,
  );

  if (!visible.length) {
    addBubble("assistant", "Hi! Ask me about rental homes — city, bedrooms and budget.");
    return;
  }

  for (const message of visible) {
    addBubble(message.role, message.content);
  }
}

async function openChat(chat) {
  showError(chatError, "");
  state.activeThread = chat.thread_id;
  chatTitleEl.textContent = chat.title;
  setChatActionsEnabled(true);
  setContextFull(false);
  renderChats();

  messagesEl.replaceChildren();
  const loading = addBubble("assistant", "Loading conversation…", "typing");

  try {
    const history = await api(`/chats/${chat.thread_id}`);
    chatTitleEl.textContent = history.title || chat.title;
    renderMessages(history.messages || []);
    setContextFull(Boolean(history.context_full));
  } catch (error) {
    loading.remove();
    showError(chatError, error.message);
    showEmptyMessages();
    setContextFull(false);
  }
}

composer.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.activeThread || state.sending || state.contextFull) return;

  const text = messageInput.value.trim();
  if (!text) return;

  showError(chatError, "");
  if (messagesEl.querySelector(".empty")) messagesEl.replaceChildren();

  messageInput.value = "";
  autoGrow();
  addBubble("user", text);
  const typing = addBubble("assistant", "Thinking…", "typing");
  setSending(true);

  try {
    const turn = await api(`/chats/${state.activeThread}/messages`, {
      method: "POST",
      body: { content: text },
    });
    typing.remove();
    addBubble("assistant", turn.reply || "(empty reply)");
    setContextFull(Boolean(turn.context_full));
  } catch (error) {
    typing.remove();
    showError(chatError, error.message);
    addBubble("assistant", "Sorry, something went wrong. Please try again.");
  } finally {
    setSending(false);
  }
});

messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    composer.requestSubmit();
  }
});

function autoGrow() {
  messageInput.style.height = "auto";
  messageInput.style.height = `${Math.min(messageInput.scrollHeight, 160)}px`;
}

messageInput.addEventListener("input", autoGrow);

/* ---------------- Boot ---------------- */

async function bootApp() {
  try {
    state.user = await api("/users/me");
    showApp();
    await loadChats();

    if (state.chats.length) {
      await openChat(state.chats[0]);
    } else {
      showEmptyMessages();
      setChatActionsEnabled(false);
      setContextFull(false);
      chatTitleEl.textContent = "Select a chat";
    }
    autoGrow();
  } catch (error) {
    clearTokens();
    showAuth();
    showError(authError, error.message);
  }
}

$("new-chat-btn").addEventListener("click", () => {
  createChat().catch((error) => showError(chatError, error.message));
});

$("context-full-new-chat").addEventListener("click", () => {
  createChat().catch((error) => showError(chatError, error.message));
});

renameBtn.addEventListener("click", () => {
  const chat = state.chats.find((c) => c.thread_id === state.activeThread);
  if (chat) renameChat(chat);
});

deleteBtn.addEventListener("click", () => {
  const chat = state.chats.find((c) => c.thread_id === state.activeThread);
  if (chat) deleteChat(chat);
});

if (state.access || state.refresh) {
  bootApp();
} else {
  showAuth();
}
