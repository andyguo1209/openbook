const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const state = { user: null, users: [], credentials: null, system: null, view: "overview" };
const ADMIN_VIEWS = new Set(["overview", "users", "models", "conversion", "settings", "advanced"]);

function cookie(name) {
  return document.cookie.split("; ").map((item) => item.split("=")).find(([key]) => key === name)?.slice(1).join("=") || "";
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const method = (options.method || "GET").toUpperCase();
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if (!["GET", "HEAD"].includes(method)) headers.set("X-CSRF-Token", decodeURIComponent(cookie("openbook_csrf")));
  const response = await fetch(path, { ...options, method, headers, credentials: "same-origin" });
  if (response.status === 401) {
    window.location.replace("/login?next=admin");
    throw new Error("登录已过期");
  }
  if (response.status === 403) {
    window.location.replace("/app");
    throw new Error("仅管理员可以访问此页面");
  }
  const payload = response.status === 204 ? {} : await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `HTTP ${response.status}`);
  return payload;
}

function showToast(text, tone = "default") {
  const toast = $("#toast");
  toast.textContent = text;
  toast.dataset.tone = tone;
  toast.classList.add("visible");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove("visible"), 2500);
}

function openModal(id) {
  const modal = $("#" + id);
  modal.hidden = false;
  document.body.classList.add("modal-open");
  requestAnimationFrame(() => $("input,button", modal)?.focus());
}

function closeModal(id) {
  $("#" + id).hidden = true;
  if (!$(".modal:not([hidden])")) document.body.classList.remove("modal-open");
}

function initials(name) {
  return Array.from(name || "A").slice(0, 2).join("").toUpperCase();
}

function formatDate(value) {
  return value ? new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "short", day: "numeric" }).format(new Date(value)) : "—";
}

function text(id, value) {
  const element = $("#" + id);
  if (element) element.textContent = value ?? "—";
}

function setConfigState(id, configured) {
  const element = $("#" + id);
  if (!element) return;
  element.textContent = configured ? "已配置" : "未配置";
  element.classList.toggle("ready", configured);
  element.classList.toggle("missing", !configured);
}

function setView(requested, { updateHash = true } = {}) {
  const view = ADMIN_VIEWS.has(requested) ? requested : "overview";
  state.view = view;
  $$("[data-admin-view]").forEach((button) => {
    const active = button.dataset.adminView === view;
    button.classList.toggle("active", active);
    button.setAttribute("aria-current", active ? "page" : "false");
  });
  $$(".admin-view").forEach((section) => { section.hidden = section.dataset.view !== view; });
  if (updateHash && location.hash !== `#${view}`) history.replaceState(null, "", `#${view}`);
  document.body.classList.remove("admin-nav-open");
  document.querySelector(".admin-content")?.scrollTo({ top: 0, behavior: "instant" });
}

function renderUsers() {
  const query = $("#userSearch").value.trim().toLowerCase();
  const users = state.users.filter((user) => `${user.username} ${user.display_name}`.toLowerCase().includes(query));
  text("userCount", query ? `${users.length} / ${state.users.length} 位用户` : `${state.users.length} 位用户`);
  const body = $("#userTableBody");
  body.replaceChildren();
  $("#userEmpty").hidden = users.length !== 0;

  users.forEach((user) => {
    const row = document.createElement("tr");
    const identity = document.createElement("td");
    const identityWrap = document.createElement("div");
    identityWrap.className = "table-identity";
    const avatar = document.createElement("span");
    avatar.textContent = initials(user.display_name);
    const copy = document.createElement("span");
    const name = document.createElement("b");
    name.textContent = user.display_name;
    const username = document.createElement("small");
    username.textContent = `@${user.username}`;
    copy.append(name, username);
    identityWrap.append(avatar, copy);
    identity.append(identityWrap);

    const role = document.createElement("td");
    const rolePill = document.createElement("span");
    rolePill.className = `role-pill ${user.role}`;
    rolePill.textContent = user.role === "admin" ? "管理员" : "学习者";
    role.append(rolePill);

    const status = document.createElement("td");
    const statusPill = document.createElement("span");
    statusPill.className = `status-pill ${user.status === "active" ? "ready" : "failed"}`;
    statusPill.textContent = user.status === "active" ? "正常" : "已停用";
    status.append(statusPill);

    const change = document.createElement("td");
    change.textContent = user.must_change_password ? "待修改" : "已完成";
    const created = document.createElement("td");
    created.textContent = formatDate(user.created_at);
    const actions = document.createElement("td");
    const wrap = document.createElement("div");
    wrap.className = "table-actions";
    const reset = document.createElement("button");
    reset.textContent = "重置密码";
    reset.disabled = user.id === state.user.id;
    reset.title = reset.disabled ? "请从工作台修改自己的密码" : `重置 ${user.display_name} 的密码`;
    reset.addEventListener("click", () => resetPassword(user));
    const toggle = document.createElement("button");
    toggle.className = user.status === "active" ? "danger-action" : "";
    toggle.textContent = user.status === "active" ? "停用" : "启用";
    toggle.disabled = user.id === state.user.id;
    toggle.addEventListener("click", () => toggleStatus(user));
    wrap.append(reset, toggle);
    actions.append(wrap);
    row.append(identity, role, status, change, created, actions);
    body.append(row);
  });
}

function renderSystem() {
  const system = state.system;
  const metrics = system.metrics;
  text("metricUsers", metrics.users);
  text("metricActiveUsers", metrics.active_users);
  text("metricKnowledgeBases", metrics.knowledge_bases);
  text("metricSources", metrics.sources);
  text("metricReadySources", metrics.ready_sources);
  text("metricProcessingSources", metrics.processing_sources);
  text("metricFailedSources", metrics.failed_sources);

  text("overviewModelName", `${system.model.provider} · ${system.model.name}`);
  text("overviewConversionName", `${system.conversion.provider} · ${system.conversion.model_version}`);
  setConfigState("overviewModelState", system.model.configured);
  setConfigState("overviewConversionState", system.conversion.configured);

  text("modelName", system.model.name);
  text("modelEndpoint", system.model.base_url);
  text("modelProvider", system.model.provider);
  text("modelTemperature", system.model.temperature);
  text("modelTopP", system.model.top_p);
  text("modelCredential", system.model.configured ? "已安全配置" : "尚未配置");
  setConfigState("modelState", system.model.configured);

  text("conversionProvider", system.conversion.provider);
  text("conversionModel", system.conversion.model_version);
  text("conversionOcr", system.conversion.force_ocr ? "强制开启" : "自动判断");
  text("conversionFormula", system.conversion.formula_recognition ? "已开启" : "未开启");
  text("conversionTable", system.conversion.table_recognition ? "已开启" : "未开启");
  setConfigState("conversionState", system.conversion.configured);

  text("settingSession", `${system.settings.session_hours} 小时`);
  text("settingCookie", system.settings.secure_cookie ? "HTTPS Only" : "开发模式");
  text("settingStandardLimit", `${system.settings.max_standard_file_mb} MB`);
  text("settingPdfLimit", `${system.settings.max_pdf_file_mb} MB`);
  text("settingDatabase", system.settings.database_engine.toUpperCase());
  text("settingStorage", system.settings.storage);

  text("systemVersion", `v${system.version}`);
  text("advancedDatabase", system.settings.database_engine.toUpperCase());
  text("advancedStorage", system.settings.storage);
  text("advancedReady", metrics.ready_sources);
  text("advancedProcessing", metrics.processing_sources);
  text("advancedFailed", metrics.failed_sources);
}

async function loadAdminData() {
  const [usersPayload, systemPayload] = await Promise.all([api("/api/admin/users"), api("/api/admin/system")]);
  state.users = Array.isArray(usersPayload.users) ? usersPayload.users : [];
  state.system = systemPayload;
  renderUsers();
  renderSystem();
}

async function createUser(event) {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const payload = await api("/api/admin/users", {
      method: "POST",
      body: JSON.stringify({ username: $("#newUsername").value.trim(), display_name: $("#newDisplayName").value.trim(), role: $("#newRole").value }),
    });
    state.users.unshift(payload.user);
    state.credentials = { username: payload.user.username, password: payload.temporary_password };
    closeModal("userModal");
    event.target.reset();
    renderUsers();
    text("metricUsers", state.users.length);
    text("credentialUsername", state.credentials.username);
    text("credentialPassword", state.credentials.password);
    openModal("credentialModal");
  } catch (error) {
    showToast(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function resetPassword(user) {
  if (!confirm(`重置 ${user.display_name} 的密码并使其现有登录失效？`)) return;
  try {
    const payload = await api(`/api/admin/users/${encodeURIComponent(user.id)}/reset-password`, { method: "POST" });
    state.users = state.users.map((item) => item.id === user.id ? payload.user : item);
    state.credentials = { username: payload.user.username, password: payload.temporary_password };
    renderUsers();
    text("credentialUsername", state.credentials.username);
    text("credentialPassword", state.credentials.password);
    openModal("credentialModal");
  } catch (error) {
    showToast(error.message, "error");
  }
}

async function toggleStatus(user) {
  const next = user.status === "active" ? "disabled" : "active";
  if (!confirm(`${next === "disabled" ? "停用" : "启用"} ${user.display_name}？`)) return;
  try {
    const payload = await api(`/api/admin/users/${encodeURIComponent(user.id)}/status`, { method: "POST", body: JSON.stringify({ status: next }) });
    state.users = state.users.map((item) => item.id === user.id ? payload.user : item);
    renderUsers();
  } catch (error) {
    showToast(error.message, "error");
  }
}

async function logout() {
  try { await api("/api/auth/logout", { method: "POST" }); } catch (_) { /* redirect regardless */ }
  window.location.replace("/login");
}

async function initialize() {
  try {
    const payload = await api("/api/me");
    state.user = payload.user;
    if (state.user.must_change_password || state.user.role !== "admin") {
      window.location.replace("/app");
      return;
    }
    text("adminName", state.user.display_name);
    text("adminWelcomeName", state.user.display_name);
    text("adminAvatar", initials(state.user.display_name));
    setView(location.hash.slice(1), { updateHash: true });
    await loadAdminData();
    $("#adminShell").hidden = false;
  } catch (error) {
    showToast(error.message, "error");
  }
}

$$("[data-admin-view]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.adminView)));
$$("[data-jump-view]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.jumpView)));
window.addEventListener("hashchange", () => setView(location.hash.slice(1), { updateHash: false }));
$("#createUserButton").addEventListener("click", () => openModal("userModal"));
$("#userForm").addEventListener("submit", createUser);
$("#userSearch").addEventListener("input", renderUsers);
$("#adminLogout").addEventListener("click", logout);
$("#adminSidebarOpen").addEventListener("click", () => document.body.classList.add("admin-nav-open"));
$("#adminSidebarClose").addEventListener("click", () => document.body.classList.remove("admin-nav-open"));
$("#adminSidebarBackdrop").addEventListener("click", () => document.body.classList.remove("admin-nav-open"));
$$('[data-close-modal]').forEach((button) => button.addEventListener("click", () => closeModal(button.dataset.closeModal)));
$("#copyCredential").addEventListener("click", async () => {
  if (!state.credentials) return;
  try {
    await navigator.clipboard.writeText(`OpenBook\n用户名：${state.credentials.username}\n临时密码：${state.credentials.password}`);
    showToast("登录信息已复制");
  } catch (_) {
    showToast("浏览器未允许复制，请手动复制", "error");
  }
  state.credentials = null;
  closeModal("credentialModal");
});

initialize();
