const ACTIVE_KEY = "openbook.workspace.active.v2";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const state = {
  user: null,
  knowledgeBases: [],
  activeId: null,
  sources: [],
  messages: [],
  topics: [],
  learningMap: null,
  exams: [],
  activeExam: null,
  mistakes: [],
  learningReflection: null,
  reflectionEligible: false,
  sourceTab: "file",
  sourceFiles: [],
  streaming: false,
  refreshing: false,
  generatingPlan: false,
  generatingMap: false,
  generatingExam: false,
  submittingExam: false,
  savingAnswers: new Set(),
  submittingReinforcements: new Set(),
  generatingReflection: false,
  pollTimer: null,
};

const elements = {
  workspace: $("#workspace"), sidebar: $("#sidebar"), knowledgeList: $("#knowledgeList"),
  emptyWorkspace: $("#emptyWorkspace"), learningLayout: $("#learningLayout"),
  knowledgeTitle: $("#knowledgeTitle"), knowledgeDescription: $("#knowledgeDescription"),
  sourceMetric: $("#sourceMetric"), readyMetric: $("#readyMetric"),
  sourceSummary: $("#sourceSummary"), sourceList: $("#sourceList"),
  tutorMessages: $("#tutorMessages"), tutorInput: $("#tutorInput"), tutorSend: $("#tutorSend"),
  tutorStatus: $("#tutorStatus"), learningReadiness: $("#learningReadiness"), toast: $("#toast"),
  topicProgress: $("#topicProgress"), topicList: $("#topicList"), learningMap: $("#learningMap"), examWorkspace: $("#examWorkspace"),
  mistakeSummary: $("#mistakeSummary"), mistakeList: $("#mistakeList"), learningReflection: $("#learningReflection"), tutorCard: $(".tutor-card"),
  knowledgeModal: $("#knowledgeModal"), sourceModal: $("#sourceModal"), examModal: $("#examModal"), passwordModal: $("#passwordModal"),
  sourceFile: $("#sourceFile"), selectedFiles: $("#selectedFiles"), sourceSubmit: $("#sourceSubmit"),
};

function cookie(name) {
  return document.cookie.split("; ").map((item) => item.split("=")).find(([key]) => key === name)?.slice(1).join("=") || "";
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const method = (options.method || "GET").toUpperCase();
  if (!(options.body instanceof FormData) && options.body !== undefined && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) headers.set("X-CSRF-Token", decodeURIComponent(cookie("openbook_csrf")));
  const response = await fetch(path, { ...options, method, headers, credentials: "same-origin" });
  if (response.status === 401) { window.location.replace("/login"); throw new Error("登录已过期"); }
  if (response.status === 204) return null;
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || payload.error || `HTTP ${response.status}`);
  return payload;
}

function normalizeKnowledgeBase(value) {
  const step = ["sources", "learn", "assess", "reinforce"].includes(value?.active_step) ? value.active_step : "sources";
  return {
    id: String(value?.id || ""), title: String(value?.title || "未命名知识库"),
    description: String(value?.description || ""), active_step: step,
    source_count: Number(value?.source_count || 0), ready_source_count: Number(value?.ready_source_count || 0),
    updated_at: value?.updated_at || null,
  };
}

function normalizeSource(value) {
  const status = ["pending", "processing", "ready", "failed"].includes(value?.status) ? value.status : "failed";
  return {
    id: String(value?.id || ""), knowledge_base_id: String(value?.knowledge_base_id || ""),
    kind: ["file", "url", "text"].includes(value?.kind) ? value.kind : "text",
    title: String(value?.title || "未命名资料"), url: value?.url ? String(value.url) : null,
    status, preview: String(value?.preview || ""), original_name: value?.original_name ? String(value.original_name) : null,
    error_message: value?.error_message ? String(value.error_message) : null,
    created_at: value?.created_at || null,
  };
}

function normalizeMessage(value) {
  return {
    id: String(value?.id || crypto.randomUUID()), role: value?.role === "assistant" ? "assistant" : "user",
    content: String(value?.content || ""), created_at: value?.created_at || null,
  };
}

function normalizeTopic(value) {
  const status = ["not_started", "learning", "mastered", "needs_review"].includes(value?.status) ? value.status : "not_started";
  return {
    id: String(value?.id || ""), title: String(value?.title || "未命名知识点"), summary: String(value?.summary || ""),
    order_index: Number(value?.order_index || 0), status, mastery_score: Number(value?.mastery_score || 0),
    source_titles: Array.isArray(value?.source_titles) ? value.source_titles.map(String) : [], updated_at: value?.updated_at || null,
  };
}

function normalizeLearningMap(value) {
  if (!value || typeof value !== "object") return null;
  const nodes = Array.isArray(value.nodes) ? value.nodes.map((node) => ({
    id: String(node?.id || ""), title: String(node?.title || "未命名节点"), summary: String(node?.summary || ""),
    level: Math.max(0, Math.min(3, Number(node?.level || 0))), topic_title: String(node?.topic_title || ""),
  })).filter((node) => node.id) : [];
  const known = new Set(nodes.map((node) => node.id));
  const edges = Array.isArray(value.edges) ? value.edges.map((edge) => ({ source: String(edge?.source || ""), target: String(edge?.target || ""), relationship: String(edge?.relationship || "related") })).filter((edge) => known.has(edge.source) && known.has(edge.target)) : [];
  return { id: String(value.id || ""), summary: String(value.summary || ""), nodes, edges, strategies: Array.isArray(value.strategies) ? value.strategies.map(String) : [], updated_at: value.updated_at || null };
}

function normalizeLearningReflection(value) {
  if (!value || typeof value !== "object") return null;
  const objects = (items, fields) => Array.isArray(items) ? items.map((item) => Object.fromEntries(fields.map((field) => [field, String(item?.[field] || "")]))).filter((item) => fields.every((field) => item[field])) : [];
  return {
    id: String(value.id || ""), evidence: Array.isArray(value.evidence) ? value.evidence.map(String) : [],
    patterns: objects(value.patterns, ["title", "detail", "evidence"]), techniques: objects(value.techniques, ["title", "when", "how"]),
    action_plan: objects(value.action_plan, ["step", "timing", "success_metric"]), stale: Boolean(value.stale), updated_at: value.updated_at || null,
  };
}

function normalizeQuestion(value) {
  const typeAliases = { single: "single_choice", multiple: "multiple_choice", fill: "fill_blank", short: "short_answer" };
  const type = typeAliases[value?.type] || value?.type || "short_answer";
  return {
    id: String(value?.id || ""), order_index: Number(value?.order_index || 0), topic_id: value?.topic_id ? String(value.topic_id) : null,
    topic_title: String(value?.topic_title || "综合"), type, difficulty: String(value?.difficulty || "medium"),
    prompt: String(value?.prompt || ""), options: Array.isArray(value?.options) ? value.options.map(String) : [], points: Number(value?.points || 0),
    source_title: String(value?.source_title || ""), response: value?.response ?? null, answered: Boolean(value?.answered),
    answer: value?.answer, rubric: Array.isArray(value?.rubric) ? value.rubric : [], explanation: String(value?.explanation || ""),
    is_correct: value?.is_correct === true, score: Number(value?.score || 0), feedback: String(value?.feedback || ""),
  };
}

function normalizeExam(value) {
  return {
    id: String(value?.id || ""), knowledge_base_id: String(value?.knowledge_base_id || ""), title: String(value?.title || "学习测评"),
    status: value?.status === "submitted" ? "submitted" : "in_progress", config: value?.config && typeof value.config === "object" ? value.config : {},
    total_points: Number(value?.total_points || 0), score: value?.score == null ? null : Number(value.score),
    duration_minutes: Number(value?.duration_minutes || 0), created_at: value?.created_at || null, started_at: value?.started_at || null,
    expires_at: value?.expires_at || null, submitted_at: value?.submitted_at || null,
    questions: Array.isArray(value?.questions) ? value.questions.map(normalizeQuestion).filter((item) => item.id) : [],
    answered_count: Number(value?.answered_count || 0),
  };
}

function normalizeReinforcement(value) {
  if (!value) return null;
  return {
    id: String(value?.id || ""), attempt_number: Number(value?.attempt_number || 1), type: String(value?.type || "short_answer"),
    prompt: String(value?.prompt || ""), options: Array.isArray(value?.options) ? value.options.map(String) : [],
    difficulty: String(value?.difficulty || "hard"), points: Number(value?.points || 0), status: String(value?.status || "pending"),
    response: value?.response ?? null, score: value?.score == null ? null : Number(value.score), feedback: String(value?.feedback || ""), answer: value?.answer,
  };
}

function normalizeMistake(value) {
  return {
    id: String(value?.id || ""), knowledge_base_id: String(value?.knowledge_base_id || ""), topic_title: String(value?.topic_title || "综合"),
    prompt: String(value?.prompt || ""), user_answer: value?.user_answer ?? null, correct_answer: value?.correct_answer ?? null,
    analysis: String(value?.analysis || ""), solution_one: String(value?.solution_one || ""), solution_two: String(value?.solution_two || ""),
    status: value?.status === "mastered" ? "mastered" : "needs_review", reinforcement_attempts: Number(value?.reinforcement_attempts || 0),
    reinforcement: normalizeReinforcement(value?.reinforcement), history: Array.isArray(value?.history) ? value.history.map(normalizeReinforcement).filter(Boolean) : [],
    created_at: value?.created_at || null, mastered_at: value?.mastered_at || null,
  };
}

function activeKnowledgeBase() {
  return state.knowledgeBases.find((item) => item.id === state.activeId) || null;
}

function showToast(message, tone = "default") {
  elements.toast.textContent = message;
  elements.toast.dataset.tone = tone;
  elements.toast.classList.add("visible");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => elements.toast.classList.remove("visible"), 2600);
}

function openModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.hidden = false;
  document.body.classList.add("modal-open");
  requestAnimationFrame(() => $("input,textarea,button", modal)?.focus());
}

function closeModal(id) {
  const modal = document.getElementById(id);
  if (!modal || modal.classList.contains("required-modal")) return;
  modal.hidden = true;
  if (!$(".modal:not([hidden])")) document.body.classList.remove("modal-open");
}

function initials(name) {
  return Array.from((name || "O").trim()).slice(0, 2).join("").toUpperCase();
}

function formatDate(value) {
  if (!value) return "刚刚";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "刚刚";
  return new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric" }).format(date);
}

function icon(href) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", href);
  svg.append(use);
  return svg;
}

function renderUser() {
  $("#userName").textContent = state.user.display_name;
  $("#userRole").textContent = state.user.role === "admin" ? "管理员" : "学习者";
  $("#userAvatar").textContent = initials(state.user.display_name);
  $("#adminLink").hidden = state.user.role !== "admin";
}

function renderKnowledgeList() {
  elements.knowledgeList.replaceChildren();
  if (!state.knowledgeBases.length) {
    const empty = document.createElement("div");
    empty.className = "sidebar-empty";
    empty.textContent = "还没有知识库";
    elements.knowledgeList.append(empty);
    return;
  }
  state.knowledgeBases.forEach((item) => {
    const button = document.createElement("button");
    button.className = `knowledge-item${item.id === state.activeId ? " active" : ""}`;
    button.dataset.id = item.id;
    const mark = document.createElement("span"); mark.className = "knowledge-mark"; mark.textContent = item.title.slice(0, 1).toUpperCase();
    const copy = document.createElement("span");
    const title = document.createElement("b"); title.textContent = item.title;
    const meta = document.createElement("small"); meta.textContent = `${item.source_count} 份资料 · ${formatDate(item.updated_at)}`;
    copy.append(title, meta); button.append(mark, copy);
    button.addEventListener("click", () => selectKnowledgeBase(item.id));
    elements.knowledgeList.append(button);
  });
}

function renderWorkspace() {
  renderKnowledgeList();
  const knowledgeBase = activeKnowledgeBase();
  elements.emptyWorkspace.hidden = Boolean(knowledgeBase);
  elements.learningLayout.hidden = !knowledgeBase;
  $("#flowStepper").classList.toggle("disabled", !knowledgeBase);
  if (!knowledgeBase) {
    elements.knowledgeTitle.textContent = "选择一个知识库";
    elements.knowledgeDescription.textContent = "把资料、学习、测评和错题收在一条清晰流程中。";
    elements.sourceMetric.textContent = "0"; elements.readyMetric.textContent = "0";
    return;
  }
  elements.knowledgeTitle.textContent = knowledgeBase.title;
  elements.knowledgeDescription.textContent = knowledgeBase.description || "沿着四步流程，把资料真正学会。";
  elements.sourceMetric.textContent = String(state.sources.length);
  elements.readyMetric.textContent = String(state.sources.filter((item) => item.status === "ready").length);
  $$('[data-step]').forEach((button) => button.classList.toggle("active", button.dataset.step === knowledgeBase.active_step));
  $$('[data-panel]').forEach((panel) => { panel.hidden = panel.dataset.panel !== knowledgeBase.active_step; });
  renderSources();
  renderTutor();
  renderLearningReadiness();
  renderLearningMap();
  renderLearningPlan();
  renderAssessment();
  renderLearningReflection();
  renderMistakes();
  const examMode = knowledgeBase.active_step === "assess" && state.activeExam?.status === "in_progress";
  elements.tutorCard.hidden = Boolean(examMode);
  elements.learningLayout.classList.toggle("exam-focus", Boolean(examMode));
}

function renderSources() {
  const ready = state.sources.filter((item) => item.status === "ready").length;
  const processing = state.sources.filter((item) => item.status === "processing").length;
  const failed = state.sources.filter((item) => item.status === "failed").length;
  elements.sourceSummary.replaceChildren();
  [["已就绪", ready, "ready"], ["解析中", processing, "processing"], ["需处理", failed, "failed"]].forEach(([label, count, tone]) => {
    const card = document.createElement("div"); card.className = `summary-stat ${tone}`;
    const number = document.createElement("b"); number.textContent = String(count);
    const text = document.createElement("span"); text.textContent = label;
    card.append(number, text); elements.sourceSummary.append(card);
  });
  elements.sourceList.replaceChildren();
  if (!state.sources.length) {
    const empty = document.createElement("div"); empty.className = "source-empty";
    empty.append(icon("#i-upload"));
    const title = document.createElement("h3"); title.textContent = "添加第一份学习资料";
    const text = document.createElement("p"); text.textContent = "可以上传教材 PDF、Word、Markdown，或添加网页和粘贴文本。";
    const button = document.createElement("button"); button.className = "secondary-button"; button.textContent = "选择资料来源"; button.addEventListener("click", () => openModal("sourceModal"));
    empty.append(title, text, button); elements.sourceList.append(empty); return;
  }
  state.sources.forEach((source) => {
    const card = document.createElement("article"); card.className = "source-card";
    const kind = document.createElement("span"); kind.className = `source-kind ${source.kind}`; kind.append(icon(source.kind === "url" ? "#i-link" : source.kind === "file" ? "#i-sources" : "#i-text"));
    const body = document.createElement("div"); body.className = "source-card-body";
    const top = document.createElement("div"); const title = document.createElement("h3"); title.textContent = source.title;
    const badge = document.createElement("span"); badge.className = `status-pill ${source.status}`; badge.textContent = { ready: "已就绪", processing: "解析中", failed: "失败", pending: "等待中" }[source.status];
    top.append(title, badge);
    const detail = document.createElement("p"); detail.textContent = source.error_message || source.preview || (source.status === "processing" ? "正在进行 OCR 和结构化解析…" : "内容已加入知识库");
    const meta = document.createElement("small"); meta.textContent = `${source.original_name || source.kind.toUpperCase()} · ${formatDate(source.created_at)}`;
    body.append(top, detail, meta);
    const actions = document.createElement("div"); actions.className = "source-actions";
    if (source.original_name?.toLowerCase().endsWith(".pdf")) {
      const preview = document.createElement("a"); preview.href = `/api/sources/${encodeURIComponent(source.id)}/preview`; preview.target = "_blank"; preview.rel = "noopener"; preview.textContent = "预览原文"; actions.append(preview);
    }
    if (source.original_name) { const download = document.createElement("a"); download.href = `/api/sources/${encodeURIComponent(source.id)}/download`; download.textContent = "下载"; actions.append(download); }
    if (source.status === "processing") { const refresh = document.createElement("button"); refresh.textContent = "刷新"; refresh.addEventListener("click", () => refreshSource(source.id)); actions.append(refresh); }
    if (source.status === "failed" && source.original_name?.toLowerCase().endsWith(".pdf")) { const retry = document.createElement("button"); retry.textContent = "重试解析"; retry.addEventListener("click", () => retrySource(source.id)); actions.append(retry); }
    const remove = document.createElement("button"); remove.className = "danger-action"; remove.setAttribute("aria-label", `删除 ${source.title}`); remove.append(icon("#i-trash")); remove.addEventListener("click", () => deleteSource(source)); actions.append(remove);
    card.append(kind, body, actions); elements.sourceList.append(card);
  });
}

function renderLearningReadiness() {
  const ready = state.sources.filter((item) => item.status === "ready").length;
  elements.learningReadiness.className = `readiness-card ${ready ? "ready" : "waiting"}`;
  elements.learningReadiness.replaceChildren();
  elements.learningReadiness.append(icon(ready ? "#i-check" : "#i-alert"));
  const copy = document.createElement("div"); const title = document.createElement("h3"); const text = document.createElement("p");
  title.textContent = ready ? `${ready} 份资料已可用于学习` : "先完成资料准备";
  text.textContent = ready ? "AI 助教已经限定在当前知识库中回答，并会标注引用来源。" : "至少添加一份解析成功的资料后，再开始导学。";
  copy.append(title, text); elements.learningReadiness.append(copy);
}

function statusLabel(status) {
  return { not_started: "未开始", learning: "学习中", mastered: "已掌握", needs_review: "待巩固" }[status] || "未开始";
}

function renderLearningPlan() {
  const ready = state.sources.some((item) => item.status === "ready");
  const button = $("#generatePlanButton");
  button.disabled = !ready || state.generatingPlan || Boolean(state.topics.length);
  button.textContent = state.generatingPlan ? "正在生成…" : state.topics.length ? "学习计划已生成" : "生成学习计划";
  if (!state.topics.length) {
    elements.topicProgress.replaceChildren(); elements.topicProgress.hidden = true;
    elements.topicList.replaceChildren();
    const empty = document.createElement("div"); empty.className = "domain-empty"; empty.append(icon("#i-learn"));
    const title = document.createElement("h3"); title.textContent = ready ? "把资料变成可执行的学习路径" : "资料就绪后生成学习计划";
    const copy = document.createElement("p"); copy.textContent = ready ? "AI 会从资料提取知识点、摘要和出处，并按建议顺序排列。" : "当前没有可用资料。";
    empty.append(title, copy); elements.topicList.append(empty); return;
  }
  elements.topicProgress.hidden = false;
  const mastered = state.topics.filter((item) => item.status === "mastered").length;
  const reviewing = state.topics.filter((item) => item.status === "needs_review").length;
  elements.topicProgress.replaceChildren();
  const text = document.createElement("div"); const title = document.createElement("b"); title.textContent = `${mastered} / ${state.topics.length} 个知识点已掌握`;
  const detail = document.createElement("small"); detail.textContent = reviewing ? `${reviewing} 个知识点需要错题巩固` : "按顺序学习，准备好后进入测评";
  text.append(title, detail); const track = document.createElement("span"); const bar = document.createElement("i"); bar.style.width = `${Math.round(mastered / state.topics.length * 100)}%`; track.append(bar);
  elements.topicProgress.append(text, track);
  elements.topicList.replaceChildren();
  state.topics.forEach((topic, index) => {
    const card = document.createElement("article"); card.className = `topic-card ${topic.status}`;
    const order = document.createElement("span"); order.className = "topic-order"; order.textContent = String(index + 1).padStart(2, "0");
    const body = document.createElement("div"); const top = document.createElement("header"); const title = document.createElement("h3"); title.textContent = topic.title;
    const badge = document.createElement("span"); badge.className = `status-pill ${topic.status}`; badge.textContent = statusLabel(topic.status); top.append(title, badge);
    const summary = document.createElement("p"); summary.textContent = topic.summary;
    const sources = document.createElement("small"); sources.textContent = topic.source_titles.length ? `来源：${topic.source_titles.join("、")}` : "来源：当前知识库";
    body.append(top, summary, sources);
    const actions = document.createElement("div"); actions.className = "topic-actions";
    if (["not_started", "learning"].includes(topic.status)) {
      const ask = document.createElement("button"); ask.className = "secondary-button"; ask.textContent = topic.status === "not_started" ? "开始学习" : "继续学习";
      ask.addEventListener("click", () => startTopic(topic)); actions.append(ask);
    } else {
      const score = document.createElement("b"); score.textContent = `${topic.mastery_score}%`; const label = document.createElement("small"); label.textContent = "掌握度"; actions.append(score, label);
    }
    card.append(order, body, actions); elements.topicList.append(card);
  });
}

function renderLearningMap() {
  const button = $("#generateMapButton");
  const ready = state.sources.some((item) => item.status === "ready") && state.topics.length;
  button.disabled = !ready || state.generatingMap;
  button.textContent = state.generatingMap ? "正在构建…" : state.learningMap ? "重新生成" : "生成思维导图";
  elements.learningMap.replaceChildren();
  if (!state.learningMap) {
    const empty = document.createElement("div"); empty.className = "map-empty";
    const text = document.createElement("p"); text.textContent = state.topics.length ? "生成教材的概念层级、先修关系和应用路径。" : "生成学习计划后即可构建思维导图。"; empty.append(text); elements.learningMap.append(empty); return;
  }
  const map = state.learningMap;
  const summary = document.createElement("p"); summary.className = "map-summary"; summary.textContent = map.summary; elements.learningMap.append(summary);
  const canvas = document.createElement("div"); canvas.className = "mind-map-canvas";
  const labels = ["全貌", "核心概念", "方法与关系", "应用与迁移"];
  const nodeById = new Map(map.nodes.map((node) => [node.id, node]));
  for (let level = 0; level <= 3; level += 1) {
    const nodes = map.nodes.filter((node) => node.level === level); if (!nodes.length) continue;
    const column = document.createElement("section"); column.className = `map-level level-${level}`;
    const heading = document.createElement("small"); heading.textContent = labels[level]; column.append(heading);
    nodes.forEach((node) => {
      const card = document.createElement(node.topic_title ? "button" : "article"); card.className = "map-node";
      if (node.topic_title) { card.type = "button"; card.addEventListener("click", () => { const topic = state.topics.find((item) => item.title === node.topic_title); if (topic) startTopic(topic); }); }
      const title = document.createElement("b"); title.textContent = node.title; const text = document.createElement("span"); text.textContent = node.summary; card.append(title, text);
      if (node.topic_title) { const action = document.createElement("em"); action.textContent = "点击学习 →"; card.append(action); }
      column.append(card);
    });
    canvas.append(column);
  }
  elements.learningMap.append(canvas);
  const relations = document.createElement("div"); relations.className = "map-relations";
  const relationLabels = { prerequisite: "先修", contains: "包含", related: "关联", application: "应用" };
  map.edges.forEach((edge) => { const source = nodeById.get(edge.source); const target = nodeById.get(edge.target); if (!source || !target) return; const chip = document.createElement("span"); chip.textContent = `${source.title}  →  ${relationLabels[edge.relationship] || "关联"}  →  ${target.title}`; relations.append(chip); });
  elements.learningMap.append(relations);
  const strategies = document.createElement("div"); strategies.className = "map-strategies"; const heading = document.createElement("b"); heading.textContent = "建议自学方法"; strategies.append(heading);
  const list = document.createElement("ol"); map.strategies.forEach((strategy) => { const item = document.createElement("li"); item.textContent = strategy; list.append(item); }); strategies.append(list); elements.learningMap.append(strategies);
}

function renderLearningReflection() {
  const button = $("#generateReflectionButton");
  button.disabled = !state.reflectionEligible || state.generatingReflection;
  button.textContent = state.generatingReflection ? "正在复盘…" : state.learningReflection ? "根据最新错题更新" : "生成学习复盘";
  elements.learningReflection.replaceChildren();
  const reflection = state.learningReflection;
  if (!reflection) {
    const empty = document.createElement("div"); empty.className = "reflection-empty";
    const title = document.createElement("b"); title.textContent = state.reflectionEligible ? "已经有足够证据，可以开始复盘" : "完成测评并产生错题后开始";
    const text = document.createElement("p"); text.textContent = state.reflectionEligible ? "系统只根据真实失分和强化表现总结方法，不做空泛评价。" : "至少需要一份已提交试卷和一道错题，避免在没有证据时猜测。"; empty.append(title, text); elements.learningReflection.append(empty); return;
  }
  if (reflection.stale) { const stale = document.createElement("div"); stale.className = "reflection-stale"; stale.textContent = "检测到新的测评或错题，建议更新这份复盘。"; elements.learningReflection.append(stale); }
  const evidence = document.createElement("div"); evidence.className = "reflection-evidence"; reflection.evidence.forEach((value) => { const chip = document.createElement("span"); chip.textContent = value; evidence.append(chip); }); elements.learningReflection.append(evidence);
  const patterns = document.createElement("div"); patterns.className = "reflection-patterns";
  reflection.patterns.forEach((item) => { const card = document.createElement("article"); const title = document.createElement("h4"); title.textContent = item.title; const detail = document.createElement("p"); detail.textContent = item.detail; const proof = document.createElement("small"); proof.textContent = `依据：${item.evidence}`; card.append(title, detail, proof); patterns.append(card); }); elements.learningReflection.append(patterns);
  const methodGrid = document.createElement("div"); methodGrid.className = "reflection-methods";
  reflection.techniques.forEach((item, index) => { const card = document.createElement("article"); const order = document.createElement("span"); order.textContent = String(index + 1).padStart(2, "0"); const body = document.createElement("div"); const title = document.createElement("h4"); title.textContent = item.title; const when = document.createElement("small"); when.textContent = `适用：${item.when}`; const how = document.createElement("p"); how.textContent = item.how; body.append(title, when, how); card.append(order, body); methodGrid.append(card); }); elements.learningReflection.append(methodGrid);
  const actions = document.createElement("ol"); actions.className = "reflection-actions";
  reflection.action_plan.forEach((item) => { const row = document.createElement("li"); const body = document.createElement("div"); const title = document.createElement("b"); title.textContent = item.step; const time = document.createElement("span"); time.textContent = item.timing; const metric = document.createElement("small"); metric.textContent = `完成标准：${item.success_metric}`; body.append(title, time, metric); row.append(body); actions.append(row); }); elements.learningReflection.append(actions);
}

function renderTutor() {
  const ready = state.sources.some((item) => item.status === "ready");
  elements.tutorStatus.textContent = state.streaming ? "正在思考…" : ready ? "基于当前知识库" : "等待资料";
  elements.tutorInput.disabled = !ready || state.streaming;
  elements.tutorSend.disabled = !ready || state.streaming || !elements.tutorInput.value.trim();
  elements.tutorMessages.replaceChildren();
  if (!state.messages.length) {
    const empty = document.createElement("div"); empty.className = "tutor-empty"; empty.append(icon("#i-learn"));
    const title = document.createElement("h3"); title.textContent = ready ? "从资料开始理解" : "添加资料后开始提问";
    const text = document.createElement("p"); text.textContent = ready ? "我会优先依据当前知识库回答，并标出使用了哪份资料。" : "助教不会脱离知识库凭空回答。";
    empty.append(title, text); elements.tutorMessages.append(empty); return;
  }
  state.messages.forEach((message) => {
    const article = document.createElement("article"); article.className = `tutor-message ${message.role}${message.streaming ? " streaming" : ""}`;
    const label = document.createElement("span"); label.textContent = message.role === "assistant" ? "OpenBook" : "你";
    const content = document.createElement("div"); content.textContent = message.content || " ";
    article.append(label, content); elements.tutorMessages.append(article);
  });
  requestAnimationFrame(() => { elements.tutorMessages.scrollTop = elements.tutorMessages.scrollHeight; });
}

function valueText(value) {
  if (Array.isArray(value)) return value.join("、");
  if (value === true) return "正确";
  if (value === false) return "错误";
  if (value == null || value === "") return "未作答";
  return String(value);
}

function typeLabel(type) {
  return { single_choice: "单选题", multiple_choice: "多选题", true_false: "判断题", fill_blank: "填空题", short_answer: "简答题", essay: "论述题" }[type] || "题目";
}

function difficultyLabel(value) {
  return { easy: "基础", medium: "中等", hard: "困难" }[value] || value;
}

function createAnswerControl(question, onSave, disabled = false) {
  const wrap = document.createElement("div"); wrap.className = "answer-control";
  const optionTypes = ["single_choice", "multiple_choice", "true_false"];
  if (optionTypes.includes(question.type)) {
    const choices = question.type === "true_false" ? [{ label: "正确", value: true }, { label: "错误", value: false }] : question.options.map((label) => ({ label, value: label }));
    choices.forEach((choice) => {
      const label = document.createElement("label"); label.className = "answer-option";
      const input = document.createElement("input"); input.type = question.type === "multiple_choice" ? "checkbox" : "radio"; input.name = `answer-${question.id}`; input.disabled = disabled;
      if (question.type === "multiple_choice") input.checked = Array.isArray(question.response) && question.response.includes(choice.value);
      else input.checked = question.response === choice.value;
      input.addEventListener("change", () => {
        const response = question.type === "multiple_choice" ? $$(`input[name="answer-${CSS.escape(question.id)}"]`, wrap).filter((item) => item.checked).map((item) => item._answerValue) : choice.value;
        onSave(response);
      });
      input._answerValue = choice.value; const span = document.createElement("span"); span.textContent = choice.label; label.append(input, span); wrap.append(label);
    });
  } else if (["short_answer", "essay"].includes(question.type)) {
    const input = document.createElement("textarea"); input.rows = question.type === "essay" ? 6 : 4; input.maxLength = 12000; input.placeholder = "在这里输入你的回答"; input.value = question.response == null ? "" : String(question.response); input.disabled = disabled;
    input.addEventListener("blur", () => onSave(input.value.trim())); wrap.append(input);
  } else {
    const input = document.createElement("input"); input.type = "text"; input.maxLength = 2000; input.placeholder = "填写答案"; input.value = question.response == null ? "" : String(question.response); input.disabled = disabled;
    input.addEventListener("change", () => onSave(input.value.trim())); wrap.append(input);
  }
  return wrap;
}

function renderAssessment() {
  elements.examWorkspace.replaceChildren();
  const generateButton = $("#openExamBuilder");
  generateButton.disabled = !state.topics.length || state.generatingExam || state.submittingExam;
  if (state.activeExam) {
    elements.examWorkspace.append(renderActiveExam(state.activeExam));
    return;
  }
  if (!state.exams.length) {
    const empty = document.createElement("div"); empty.className = "domain-empty"; empty.append(icon("#i-test"));
    const title = document.createElement("h3"); title.textContent = state.topics.length ? "生成第一份学习测评" : "先生成学习计划";
    const copy = document.createElement("p"); copy.textContent = state.topics.length ? "支持客观题确定性评分、主观题按评分点判分，并自动沉淀错题。" : "有知识点路径后，才能按范围生成试卷。";
    empty.append(title, copy); elements.examWorkspace.append(empty); return;
  }
  const intro = document.createElement("div"); intro.className = "section-intro"; const title = document.createElement("b"); title.textContent = "历史试卷"; const copy = document.createElement("small"); copy.textContent = `${state.exams.length} 份`; intro.append(title, copy); elements.examWorkspace.append(intro);
  const list = document.createElement("div"); list.className = "exam-list";
  state.exams.forEach((exam) => {
    const card = document.createElement("article"); card.className = "exam-card";
    const mark = document.createElement("span"); mark.append(icon(exam.status === "submitted" ? "#i-check" : "#i-clock"));
    const body = document.createElement("div"); const name = document.createElement("h3"); name.textContent = exam.title;
    const meta = document.createElement("p"); meta.textContent = `${formatDate(exam.created_at)} · ${exam.duration_minutes || "不限"}${exam.duration_minutes ? " 分钟" : "时"} · 满分 ${exam.total_points}`; body.append(name, meta);
    const result = document.createElement("div"); result.className = "exam-card-result";
    if (exam.status === "submitted") { const score = document.createElement("b"); score.textContent = `${exam.score ?? 0}`; const total = document.createElement("small"); total.textContent = `/ ${exam.total_points} 分`; result.append(score, total); }
    else { const badge = document.createElement("span"); badge.className = "status-pill processing"; badge.textContent = "进行中"; result.append(badge); }
    const open = document.createElement("button"); open.className = "secondary-button"; open.textContent = exam.status === "submitted" ? "查看结果" : "继续作答"; open.addEventListener("click", () => loadExam(exam.id));
    card.append(mark, body, result, open); list.append(card);
  });
  elements.examWorkspace.append(list);
}

function renderActiveExam(exam) {
  const wrap = document.createElement("div"); wrap.className = `active-exam ${exam.status}`;
  const header = document.createElement("header"); const left = document.createElement("div");
  const back = document.createElement("button"); back.className = "text-back"; back.textContent = "← 返回试卷列表"; back.addEventListener("click", () => { state.activeExam = null; renderWorkspace(); });
  const title = document.createElement("h3"); title.textContent = exam.title;
  const meta = document.createElement("p"); meta.textContent = exam.status === "submitted" ? `得分 ${exam.score ?? 0} / ${exam.total_points}` : `${exam.questions.length} 题 · ${exam.duration_minutes || "不限时"}${exam.duration_minutes ? " 分钟" : ""} · 已答 ${exam.questions.filter((item) => item.answered).length} 题`;
  left.append(back, title, meta); header.append(left);
  if (exam.status === "submitted") { const score = document.createElement("strong"); score.textContent = `${Math.round((exam.score || 0) / Math.max(exam.total_points, 1) * 100)}%`; header.append(score); }
  wrap.append(header);
  const questions = document.createElement("div"); questions.className = "question-list";
  exam.questions.forEach((question, index) => {
    const card = document.createElement("article"); card.className = `question-card${exam.status === "submitted" ? question.is_correct ? " correct" : " incorrect" : ""}`;
    const metaRow = document.createElement("div"); metaRow.className = "question-meta";
    const order = document.createElement("span"); order.textContent = `${index + 1}. ${typeLabel(question.type)}`;
    const detail = document.createElement("small"); detail.textContent = `${question.topic_title} · ${difficultyLabel(question.difficulty)} · ${question.points} 分`; metaRow.append(order, detail);
    const prompt = document.createElement("h4"); prompt.textContent = question.prompt; card.append(metaRow, prompt);
    if (exam.status === "in_progress") {
      card.append(createAnswerControl(question, (response) => saveExamAnswer(question, response)));
      const saving = document.createElement("small"); saving.className = "save-state"; saving.dataset.questionId = question.id; saving.textContent = state.savingAnswers.has(question.id) ? "正在保存…" : question.answered ? "已自动保存" : "答案会自动保存"; card.append(saving);
    } else {
      const answers = document.createElement("div"); answers.className = "answer-review";
      const mine = document.createElement("p"); const mineLabel = document.createElement("b"); mineLabel.textContent = "你的答案："; mine.append(mineLabel, document.createTextNode(valueText(question.response)));
      const correct = document.createElement("p"); const correctLabel = document.createElement("b"); correctLabel.textContent = "参考答案："; correct.append(correctLabel, document.createTextNode(valueText(question.answer)));
      const feedback = document.createElement("p"); const feedbackLabel = document.createElement("b"); feedbackLabel.textContent = `${question.score} / ${question.points} 分：`; feedback.append(feedbackLabel, document.createTextNode(question.feedback || question.explanation));
      answers.append(mine, correct, feedback); card.append(answers);
    }
    questions.append(card);
  });
  wrap.append(questions);
  if (exam.status === "in_progress") {
    const footer = document.createElement("footer"); const note = document.createElement("p"); note.textContent = "交卷后不可修改；主观题会按资料中的评分点判分。";
    const submit = document.createElement("button"); submit.className = "primary-button"; submit.disabled = state.submittingExam; submit.textContent = state.submittingExam ? "正在评分…" : "提交试卷"; submit.addEventListener("click", submitActiveExam); footer.append(note, submit); wrap.append(footer);
  } else {
    const footer = document.createElement("footer"); const note = document.createElement("p"); note.textContent = "错题已自动进入第 4 步，可查看分析并完成迁移训练。";
    const next = document.createElement("button"); next.className = "primary-button"; next.textContent = "进入错题巩固"; next.addEventListener("click", () => changeStep("reinforce")); footer.append(note, next); wrap.append(footer);
  }
  return wrap;
}

function renderMistakes() {
  const open = state.mistakes.filter((item) => item.status !== "mastered").length;
  const mastered = state.mistakes.length - open;
  elements.mistakeSummary.replaceChildren();
  [["待巩固", open], ["已掌握", mastered], ["累计错题", state.mistakes.length]].forEach(([label, count]) => { const card = document.createElement("span"); const number = document.createElement("b"); number.textContent = String(count); const text = document.createElement("small"); text.textContent = label; card.append(number, text); elements.mistakeSummary.append(card); });
  elements.mistakeList.replaceChildren();
  if (!state.mistakes.length) {
    const empty = document.createElement("div"); empty.className = "domain-empty"; empty.append(icon("#i-review"));
    const title = document.createElement("h3"); title.textContent = "还没有错题"; const copy = document.createElement("p"); copy.textContent = "完成一份测评后，答错的题会自动出现在这里。"; empty.append(title, copy); elements.mistakeList.append(empty); return;
  }
  state.mistakes.forEach((mistake) => {
    const card = document.createElement("article"); card.className = `mistake-card ${mistake.status}`;
    const header = document.createElement("header"); const title = document.createElement("div"); const topic = document.createElement("span"); topic.className = "stage-kicker"; topic.textContent = mistake.topic_title; const prompt = document.createElement("h3"); prompt.textContent = mistake.prompt; title.append(topic, prompt);
    const badge = document.createElement("span"); badge.className = `status-pill ${mistake.status}`; badge.textContent = mistake.status === "mastered" ? "已掌握" : "待巩固"; header.append(title, badge); card.append(header);
    const comparison = document.createElement("div"); comparison.className = "mistake-comparison";
    [["你的答案", valueText(mistake.user_answer)], ["正确答案", valueText(mistake.correct_answer)]].forEach(([label, value]) => { const box = document.createElement("div"); const heading = document.createElement("b"); heading.textContent = label; const text = document.createElement("p"); text.textContent = value; box.append(heading, text); comparison.append(box); }); card.append(comparison);
    const analysis = document.createElement("section"); const heading = document.createElement("h4"); heading.textContent = "错误分析"; const text = document.createElement("p"); text.textContent = mistake.analysis; analysis.append(heading, text); card.append(analysis);
    const solutions = document.createElement("div"); solutions.className = "solution-grid";
    [["解法一 · 直接思路", mistake.solution_one], ["解法二 · 换个角度", mistake.solution_two]].forEach(([label, value]) => { const box = document.createElement("section"); const heading = document.createElement("h4"); heading.textContent = label; const text = document.createElement("p"); text.textContent = value; box.append(heading, text); solutions.append(box); }); card.append(solutions);
    if (mistake.reinforcement && mistake.status !== "mastered") card.append(renderReinforcement(mistake));
    else if (mistake.status !== "mastered") {
      const retry = document.createElement("div"); retry.className = "return-learning-note";
      const copy = document.createElement("span"); const retryTitle = document.createElement("b"); retryTitle.textContent = "三次迁移仍未通过"; const retryText = document.createElement("small"); retryText.textContent = "该知识点已回到学习中，复习后可重新测评。"; copy.append(retryTitle, retryText);
      const button = document.createElement("button"); button.className = "secondary-button"; button.textContent = "返回学习"; button.addEventListener("click", () => changeStep("learn")); retry.append(copy, button); card.append(retry);
    }
    if (mistake.status === "mastered") { const done = document.createElement("div"); done.className = "mastered-note"; done.append(icon("#i-check")); const text = document.createElement("span"); text.textContent = `已通过迁移题掌握 · ${mistake.reinforcement_attempts} 次尝试`; done.append(text); card.append(done); }
    elements.mistakeList.append(card);
  });
}

function renderReinforcement(mistake) {
  const item = mistake.reinforcement; const box = document.createElement("section"); box.className = "reinforcement-box";
  const heading = document.createElement("div"); const title = document.createElement("h4"); title.textContent = `更难迁移题 · 第 ${item.attempt_number} 次`; const badge = document.createElement("span"); badge.className = "status-pill pending"; badge.textContent = `${difficultyLabel(item.difficulty)} · ${item.points} 分`; heading.append(title, badge);
  const prompt = document.createElement("p"); prompt.textContent = item.prompt; box.append(heading, prompt);
  let response = item.response;
  const question = normalizeQuestion({ ...item, response });
  box.append(createAnswerControl(question, (value) => { response = value; }, false));
  const footer = document.createElement("footer"); const note = document.createElement("small"); note.textContent = `最多 3 次机会，当前第 ${item.attempt_number} 次`; const submit = document.createElement("button"); submit.className = "primary-button"; submit.disabled = state.submittingReinforcements.has(mistake.id); submit.textContent = submit.disabled ? "正在判分…" : "提交迁移题"; submit.addEventListener("click", () => submitReinforcement(mistake, response)); footer.append(note, submit); box.append(footer); return box;
}

async function loadKnowledgeBases(preferredId) {
  const payload = await api("/api/knowledge-bases");
  state.knowledgeBases = Array.isArray(payload.knowledge_bases) ? payload.knowledge_bases.map(normalizeKnowledgeBase).filter((item) => item.id) : [];
  const stored = preferredId || sessionStorage.getItem(ACTIVE_KEY);
  const next = state.knowledgeBases.find((item) => item.id === stored)?.id || state.knowledgeBases[0]?.id || null;
  if (next) await selectKnowledgeBase(next, false); else { state.activeId = null; state.sources = []; state.messages = []; state.topics = []; state.learningMap = null; state.exams = []; state.activeExam = null; state.mistakes = []; state.learningReflection = null; state.reflectionEligible = false; renderWorkspace(); }
}

async function selectKnowledgeBase(id, closeSidebar = true) {
  if (!state.knowledgeBases.some((item) => item.id === id)) return;
  state.activeId = id; sessionStorage.setItem(ACTIVE_KEY, id);
  renderWorkspace();
  if (closeSidebar) document.body.classList.remove("sidebar-open");
  try {
    const [sourcePayload, messagePayload, topicPayload, mapPayload, examPayload, mistakePayload, reflectionPayload] = await Promise.all([
      api(`/api/knowledge-bases/${encodeURIComponent(id)}/sources`),
      api(`/api/knowledge-bases/${encodeURIComponent(id)}/messages`),
      api(`/api/knowledge-bases/${encodeURIComponent(id)}/topics`),
      api(`/api/knowledge-bases/${encodeURIComponent(id)}/learning-map`),
      api(`/api/knowledge-bases/${encodeURIComponent(id)}/exams`),
      api(`/api/knowledge-bases/${encodeURIComponent(id)}/mistakes`),
      api(`/api/knowledge-bases/${encodeURIComponent(id)}/learning-reflection`),
    ]);
    if (state.activeId !== id) return;
    state.sources = Array.isArray(sourcePayload.sources) ? sourcePayload.sources.map(normalizeSource).filter((item) => item.id) : [];
    state.messages = Array.isArray(messagePayload.messages) ? messagePayload.messages.map(normalizeMessage) : [];
    state.topics = Array.isArray(topicPayload.topics) ? topicPayload.topics.map(normalizeTopic).filter((item) => item.id) : [];
    state.learningMap = normalizeLearningMap(mapPayload.learning_map);
    state.exams = Array.isArray(examPayload.exams) ? examPayload.exams.map(normalizeExam).filter((item) => item.id) : [];
    state.activeExam = null;
    state.mistakes = Array.isArray(mistakePayload.mistakes) ? mistakePayload.mistakes.map(normalizeMistake).filter((item) => item.id) : [];
    state.learningReflection = normalizeLearningReflection(reflectionPayload.learning_reflection);
    state.reflectionEligible = Boolean(reflectionPayload.eligible);
    syncActiveCounts(); renderWorkspace();
  } catch (error) { showToast(error.message, "error"); }
}

function syncActiveCounts() {
  const item = activeKnowledgeBase(); if (!item) return;
  item.source_count = state.sources.length;
  item.ready_source_count = state.sources.filter((source) => source.status === "ready").length;
}

async function changeStep(step) {
  const item = activeKnowledgeBase();
  if (!item || item.active_step === step || !["sources", "learn", "assess", "reinforce"].includes(step)) return;
  try {
    const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}`, { method: "PATCH", body: JSON.stringify({ active_step: step }) });
    const updated = normalizeKnowledgeBase({ ...item, ...payload.knowledge_base, source_count: item.source_count, ready_source_count: item.ready_source_count });
    state.knowledgeBases = state.knowledgeBases.map((entry) => entry.id === item.id ? updated : entry);
    if (step !== "assess") state.activeExam = null;
    renderWorkspace();
  } catch (error) { showToast(error.message, "error"); }
}

async function createKnowledgeBase(event) {
  event.preventDefault();
  const title = $("#knowledgeName").value.trim(); const description = $("#knowledgeGoal").value.trim();
  if (!title) return;
  const submit = event.submitter; submit.disabled = true;
  try {
    const payload = await api("/api/knowledge-bases", { method: "POST", body: JSON.stringify({ title, description }) });
    const item = normalizeKnowledgeBase(payload.knowledge_base); state.knowledgeBases.unshift(item);
    state.activeId = item.id; state.sources = []; state.messages = []; state.topics = []; state.learningMap = null; state.exams = []; state.activeExam = null; state.mistakes = []; state.learningReflection = null; state.reflectionEligible = false; sessionStorage.setItem(ACTIVE_KEY, item.id);
    elements.knowledgeModal.hidden = true; document.body.classList.remove("modal-open"); event.target.reset(); renderWorkspace(); openModal("sourceModal");
  } catch (error) { showToast(error.message, "error"); } finally { submit.disabled = false; }
}

function selectSourceTab(tab) {
  state.sourceTab = ["file", "url", "text"].includes(tab) ? tab : "file";
  $$('[data-source-tab]').forEach((button) => button.classList.toggle("active", button.dataset.sourceTab === state.sourceTab));
  $$('[data-source-form]').forEach((panel) => { panel.hidden = panel.dataset.sourceForm !== state.sourceTab; });
  $("#sourceHint").textContent = state.sourceTab === "file" ? "文件会被安全保存并解析。" : state.sourceTab === "url" ? "只支持公开可访问的网页。" : "文本会直接加入当前知识库。";
}

function renderSelectedFiles() {
  elements.selectedFiles.replaceChildren();
  state.sourceFiles.forEach((file, index) => {
    const row = document.createElement("div"); const name = document.createElement("span"); name.textContent = file.name;
    const size = document.createElement("small"); size.textContent = `${(file.size / 1024 / 1024).toFixed(1)} MB`;
    const remove = document.createElement("button"); remove.type = "button"; remove.textContent = "×"; remove.addEventListener("click", () => { state.sourceFiles.splice(index, 1); renderSelectedFiles(); });
    row.append(name, size, remove); elements.selectedFiles.append(row);
  });
}

async function submitSource(event) {
  event.preventDefault(); const item = activeKnowledgeBase(); if (!item) return;
  elements.sourceSubmit.disabled = true; elements.sourceSubmit.textContent = "正在添加…";
  try {
    const created = [];
    if (state.sourceTab === "text") {
      const content = $("#sourceTextContent").value.trim(); if (!content) throw new Error("请先粘贴文本内容");
      const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/sources/text`, { method: "POST", body: JSON.stringify({ title: $("#sourceTextTitle").value.trim() || null, content }) });
      created.push(normalizeSource(payload.source));
    } else if (state.sourceTab === "url") {
      const urls = $("#sourceUrls").value.split("\n").map((value) => value.trim()).filter(Boolean); if (!urls.length) throw new Error("请至少输入一个网页链接");
      const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/sources/urls`, { method: "POST", body: JSON.stringify({ urls }) });
      created.push(...(payload.sources || []).map(normalizeSource));
    } else {
      if (!state.sourceFiles.length) throw new Error("请至少选择一个文件");
      for (const file of state.sourceFiles) {
        const form = new FormData(); form.append("upload", file);
        const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/sources/file`, { method: "POST", body: form });
        created.push(normalizeSource(payload.source));
      }
    }
    state.sources.unshift(...created); syncActiveCounts();
    elements.sourceModal.hidden = true; document.body.classList.remove("modal-open"); event.target.reset(); state.sourceFiles = []; renderSelectedFiles(); renderWorkspace();
    showToast(`已添加 ${created.length} 份资料`);
  } catch (error) { showToast(error.message, "error"); } finally { elements.sourceSubmit.disabled = false; elements.sourceSubmit.textContent = "添加资料"; }
}

async function refreshSource(id, quiet = false) {
  try {
    const payload = await api(`/api/sources/${encodeURIComponent(id)}/refresh`, { method: "POST" });
    const updated = normalizeSource(payload.source);
    state.sources = state.sources.map((item) => item.id === id ? updated : item); syncActiveCounts(); renderWorkspace();
    if (!quiet && updated.status !== "processing") showToast(updated.status === "ready" ? "资料解析完成" : "资料解析失败", updated.status === "ready" ? "default" : "error");
  } catch (error) { if (!quiet) showToast(error.message, "error"); }
}

async function retrySource(id) {
  try {
    const payload = await api(`/api/sources/${encodeURIComponent(id)}/retry`, { method: "POST" });
    const updated = normalizeSource(payload.source); state.sources = state.sources.map((item) => item.id === id ? updated : item); syncActiveCounts(); renderWorkspace();
    showToast(updated.status === "processing" ? "已重新提交，正在解析" : updated.error_message || "重新提交失败", updated.status === "processing" ? "default" : "error");
  } catch (error) { showToast(error.message, "error"); }
}

async function refreshProcessingSources() {
  if (state.refreshing || !state.sources.some((item) => item.status === "processing")) return;
  state.refreshing = true;
  try { for (const source of state.sources.filter((item) => item.status === "processing")) await refreshSource(source.id, true); }
  finally { state.refreshing = false; }
}

function startPolling() {
  if (!state.pollTimer) state.pollTimer = setInterval(refreshProcessingSources, 5000);
}

async function deleteSource(source) {
  if (!confirm(`删除资料“${source.title}”？此操作不可撤销。`)) return;
  try { await api(`/api/sources/${encodeURIComponent(source.id)}`, { method: "DELETE" }); state.sources = state.sources.filter((item) => item.id !== source.id); syncActiveCounts(); renderWorkspace(); showToast("资料已删除"); }
  catch (error) { showToast(error.message, "error"); }
}

async function sendTutorMessage(content) {
  const item = activeKnowledgeBase(); const text = content.trim();
  if (!item || !text || state.streaming || !state.sources.some((source) => source.status === "ready")) return;
  const userMessage = { id: crypto.randomUUID(), role: "user", content: text };
  const assistantMessage = { id: crypto.randomUUID(), role: "assistant", content: "", streaming: true };
  state.messages.push(userMessage, assistantMessage); state.streaming = true; elements.tutorInput.value = ""; renderTutor();
  try {
    const response = await fetch(`/api/knowledge-bases/${encodeURIComponent(item.id)}/chat`, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": decodeURIComponent(cookie("openbook_csrf")) },
      body: JSON.stringify({ content: text }),
    });
    if (response.status === 401) { window.location.replace("/login"); return; }
    if (!response.ok) { const payload = await response.json().catch(() => ({})); throw new Error(payload.detail || `HTTP ${response.status}`); }
    const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = "";
    while (true) {
      const { value, done } = await reader.read(); buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      const lines = buffer.split("\n"); buffer = lines.pop() || "";
      for (const line of lines) {
        if (!line.trim()) continue; const event = JSON.parse(line);
        if (event.type === "delta") { assistantMessage.content += event.text; renderTutor(); }
        if (event.type === "error") throw new Error(event.message);
      }
      if (done) break;
    }
  } catch (error) { assistantMessage.content = assistantMessage.content || `暂时无法回答：${error.message}`; showToast(error.message, "error"); }
  finally { assistantMessage.streaming = false; state.streaming = false; renderTutor(); }
}

async function generateLearningPlan() {
  const item = activeKnowledgeBase(); if (!item || state.generatingPlan || state.topics.length) return;
  state.generatingPlan = true; renderWorkspace();
  try {
    const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/topics/generate`, { method: "POST" });
    state.topics = Array.isArray(payload.topics) ? payload.topics.map(normalizeTopic).filter((topic) => topic.id) : [];
    item.active_step = "learn";
    if (!state.learningMap && state.topics.length) {
      state.generatingMap = true; renderWorkspace();
      try {
        const mapPayload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/learning-map/generate`, { method: "POST" });
        state.learningMap = normalizeLearningMap(mapPayload.learning_map);
      } catch (mapError) { showToast(`学习计划已生成，思维导图稍后可重试：${mapError.message}`, "error"); }
      finally { state.generatingMap = false; }
    }
    renderWorkspace(); if (state.learningMap) showToast(payload.generated ? "学习计划和思维导图已生成" : "已加载学习路径");
  } catch (error) { showToast(error.message, "error"); }
  finally { state.generatingPlan = false; renderWorkspace(); }
}

async function generateLearningMap() {
  const item = activeKnowledgeBase(); if (!item || state.generatingMap || !state.topics.length) return;
  state.generatingMap = true; renderWorkspace();
  try {
    const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/learning-map/generate`, { method: "POST" });
    state.learningMap = normalizeLearningMap(payload.learning_map); renderWorkspace(); showToast("教材思维导图已生成");
  } catch (error) { showToast(error.message, "error"); }
  finally { state.generatingMap = false; renderWorkspace(); }
}

async function startTopic(topic) {
  const item = activeKnowledgeBase(); if (!item) return;
  try {
    if (topic.status === "not_started") {
      const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/topics/${encodeURIComponent(topic.id)}`, { method: "PATCH", body: JSON.stringify({ status: "learning" }) });
      const updated = normalizeTopic(payload.topic); state.topics = state.topics.map((value) => value.id === updated.id ? updated : value); renderWorkspace();
    }
    await sendTutorMessage(`请依据当前知识库带我学习“${topic.title}”。先解释核心概念和关键关系，再给一个例子，最后用一个问题检查我是否理解。`);
  } catch (error) { showToast(error.message, "error"); }
}

function prepareExamModal() {
  if (!state.topics.length) { showToast("请先生成学习计划", "error"); return; }
  const options = $("#examTopicOptions"); options.replaceChildren();
  state.topics.forEach((topic) => { const label = document.createElement("label"); const input = document.createElement("input"); input.type = "checkbox"; input.name = "examTopic"; input.value = topic.id; input.checked = true; const text = document.createElement("span"); text.textContent = topic.title; label.append(input, text); options.append(label); });
  $("input[name='examMode'][value='quick']").checked = true; toggleExamMode(); openModal("examModal");
}

function toggleExamMode() {
  const mode = $("input[name='examMode']:checked")?.value || "quick"; $("#examAdvanced").hidden = mode !== "advanced";
}

async function generateExamFromForm(event) {
  event.preventDefault(); const item = activeKnowledgeBase(); if (!item || state.generatingExam) return;
  const mode = $("input[name='examMode']:checked")?.value || "quick";
  const typeMap = { single: "single_choice", multiple: "multiple_choice", true_false: "true_false", fill: "fill_blank", short: "short_answer", essay: "essay" };
  const topicIds = $$('input[name="examTopic"]:checked').map((input) => input.value);
  const questionTypes = $$('input[name="questionType"]:checked').map((input) => typeMap[input.value]).filter(Boolean);
  if (mode === "advanced" && !topicIds.length) { showToast("请至少选择一个知识点", "error"); return; }
  if (mode === "advanced" && !questionTypes.length) { showToast("请至少选择一种题型", "error"); return; }
  const body = { mode, topic_ids: topicIds, question_types: questionTypes, difficulty: $("#examDifficulty").value, count: Number($("#examCount").value), duration_minutes: Number($("#examDuration").value) };
  state.generatingExam = true; $("#examGenerateSubmit").disabled = true; $("#examGenerateSubmit").textContent = "AI 正在组卷…"; renderWorkspace();
  try {
    const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/exams`, { method: "POST", body: JSON.stringify(body) });
    const exam = normalizeExam(payload.exam); state.activeExam = exam; state.exams = [exam, ...state.exams.filter((value) => value.id !== exam.id)]; item.active_step = "assess";
    elements.examModal.hidden = true; document.body.classList.remove("modal-open"); renderWorkspace(); showToast("试卷已生成，答案会自动保存");
  } catch (error) { showToast(error.message, "error"); }
  finally { state.generatingExam = false; $("#examGenerateSubmit").disabled = false; $("#examGenerateSubmit").textContent = "开始生成"; renderWorkspace(); }
}

async function loadExam(id) {
  try { const payload = await api(`/api/exams/${encodeURIComponent(id)}`); state.activeExam = normalizeExam(payload.exam); renderWorkspace(); }
  catch (error) { showToast(error.message, "error"); }
}

async function saveExamAnswer(question, response) {
  const exam = state.activeExam; if (!exam || exam.status !== "in_progress" || state.savingAnswers.has(question.id)) return;
  question.response = response; question.answered = !(response == null || response === "" || (Array.isArray(response) && !response.length));
  state.savingAnswers.add(question.id); const status = $(`[data-question-id="${CSS.escape(question.id)}"]`); if (status) status.textContent = "正在保存…";
  try {
    await api(`/api/exams/${encodeURIComponent(exam.id)}/answer`, { method: "PUT", body: JSON.stringify({ question_id: question.id, response }) });
    const summary = state.exams.find((item) => item.id === exam.id); if (summary) summary.answered_count = exam.questions.filter((item) => item.answered).length;
    if (status) status.textContent = "已自动保存";
  } catch (error) { if (status) status.textContent = "保存失败"; showToast(`答案保存失败：${error.message}`, "error"); }
  finally { state.savingAnswers.delete(question.id); }
}

async function refreshLearningResults() {
  const item = activeKnowledgeBase(); if (!item) return;
  const [topics, exams, mistakes, reflection] = await Promise.all([
    api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/topics`),
    api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/exams`),
    api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/mistakes`),
    api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/learning-reflection`),
  ]);
  state.topics = (topics.topics || []).map(normalizeTopic); state.exams = (exams.exams || []).map(normalizeExam); state.mistakes = (mistakes.mistakes || []).map(normalizeMistake);
  state.learningReflection = normalizeLearningReflection(reflection.learning_reflection); state.reflectionEligible = Boolean(reflection.eligible);
}

async function submitActiveExam() {
  const exam = state.activeExam; if (!exam || exam.status !== "in_progress" || state.submittingExam) return;
  if (state.savingAnswers.size) { showToast("答案仍在保存，请稍后再交卷", "error"); return; }
  const unanswered = exam.questions.filter((item) => !item.answered).length;
  if (!confirm(unanswered ? `还有 ${unanswered} 题未作答，仍要提交吗？` : "确认提交试卷吗？提交后不能修改。")) return;
  state.submittingExam = true; renderWorkspace();
  try {
    const payload = await api(`/api/exams/${encodeURIComponent(exam.id)}/submit`, { method: "POST" }); state.activeExam = normalizeExam(payload.exam);
    await refreshLearningResults(); renderWorkspace(); showToast(`评分完成：${state.activeExam.score ?? 0} / ${state.activeExam.total_points} 分`);
  } catch (error) { showToast(error.message, "error"); }
  finally { state.submittingExam = false; renderWorkspace(); }
}

async function submitReinforcement(mistake, response) {
  const item = mistake.reinforcement; if (!item || state.submittingReinforcements.has(mistake.id)) return;
  if (response == null || response === "" || (Array.isArray(response) && !response.length)) { showToast("请先填写迁移题答案", "error"); return; }
  state.submittingReinforcements.add(mistake.id); renderWorkspace();
  try {
    const payload = await api(`/api/mistakes/${encodeURIComponent(mistake.id)}/reinforcement`, { method: "POST", body: JSON.stringify({ reinforcement_id: item.id, response }) });
    const updated = normalizeMistake(payload.mistake); state.mistakes = state.mistakes.map((value) => value.id === updated.id ? updated : value);
    if (state.learningReflection) state.learningReflection.stale = true;
    const topics = await api(`/api/knowledge-bases/${encodeURIComponent(updated.knowledge_base_id)}/topics`); state.topics = (topics.topics || []).map(normalizeTopic);
    renderWorkspace(); showToast(updated.status === "mastered" ? "迁移成功，这个知识点已掌握" : "还差一点，已生成新的迁移题", updated.status === "mastered" ? "default" : "error");
  } catch (error) { showToast(error.message, "error"); }
  finally { state.submittingReinforcements.delete(mistake.id); renderWorkspace(); }
}

async function generateLearningReflection() {
  const item = activeKnowledgeBase(); if (!item || state.generatingReflection || !state.reflectionEligible) return;
  state.generatingReflection = true; renderWorkspace();
  try {
    const payload = await api(`/api/knowledge-bases/${encodeURIComponent(item.id)}/learning-reflection/generate`, { method: "POST" });
    state.learningReflection = normalizeLearningReflection(payload.learning_reflection); renderWorkspace(); showToast("学习方法复盘已生成");
  } catch (error) { showToast(error.message, "error"); }
  finally { state.generatingReflection = false; renderWorkspace(); }
}

async function logout() {
  try { await api("/api/auth/logout", { method: "POST" }); } catch (_) { /* redirect regardless */ }
  sessionStorage.removeItem(ACTIVE_KEY); window.location.replace("/login");
}

async function changePassword(event) {
  event.preventDefault(); const submit = event.submitter; submit.disabled = true;
  try {
    const payload = await api("/api/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: $("#currentPassword").value, new_password: $("#newPassword").value }) });
    state.user = payload.user; elements.passwordModal.hidden = true; document.body.classList.remove("modal-open"); event.target.reset(); renderUser(); await loadKnowledgeBases(); startPolling(); showToast("密码已更新");
  } catch (error) { showToast(error.message, "error"); } finally { submit.disabled = false; }
}

function bindEvents() {
  $("#newKnowledgeBase").addEventListener("click", () => openModal("knowledgeModal"));
  $("#emptyCreate").addEventListener("click", () => openModal("knowledgeModal"));
  $("#addSourceButton").addEventListener("click", () => openModal("sourceModal"));
  $("#generatePlanButton").addEventListener("click", generateLearningPlan);
  $("#generateMapButton").addEventListener("click", generateLearningMap);
  $("#openExamBuilder").addEventListener("click", prepareExamModal);
  $("#generateReflectionButton").addEventListener("click", generateLearningReflection);
  $("#knowledgeForm").addEventListener("submit", createKnowledgeBase);
  $("#sourceForm").addEventListener("submit", submitSource);
  $("#examForm").addEventListener("submit", generateExamFromForm);
  $$("input[name='examMode']").forEach((input) => input.addEventListener("change", toggleExamMode));
  $("#passwordForm").addEventListener("submit", changePassword);
  $("#logoutButton").addEventListener("click", logout);
  $$('[data-close-modal]').forEach((button) => button.addEventListener("click", () => closeModal(button.dataset.closeModal)));
  $$('[data-step]').forEach((button) => button.addEventListener("click", () => changeStep(button.dataset.step)));
  $$('[data-source-tab]').forEach((button) => button.addEventListener("click", () => selectSourceTab(button.dataset.sourceTab)));
  elements.sourceFile.addEventListener("change", () => { state.sourceFiles.push(...Array.from(elements.sourceFile.files || [])); elements.sourceFile.value = ""; renderSelectedFiles(); });
  $("#tutorForm").addEventListener("submit", (event) => { event.preventDefault(); sendTutorMessage(elements.tutorInput.value); });
  elements.tutorInput.addEventListener("input", renderTutor);
  elements.tutorInput.addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); sendTutorMessage(elements.tutorInput.value); } });
  $$('.suggestion').forEach((button) => button.addEventListener("click", () => sendTutorMessage(button.dataset.prompt || "")));
  $("#openSidebar").addEventListener("click", () => document.body.classList.add("sidebar-open"));
  $("#closeSidebar").addEventListener("click", () => document.body.classList.remove("sidebar-open"));
  $("#sidebarBackdrop").addEventListener("click", () => document.body.classList.remove("sidebar-open"));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") { const modal = $$('.modal:not([hidden])').find((item) => !item.classList.contains("required-modal")); if (modal) closeModal(modal.id); document.body.classList.remove("sidebar-open"); } });
}

async function initialize() {
  bindEvents(); selectSourceTab("file");
  try {
    const payload = await api("/api/me"); state.user = payload.user;
    elements.workspace.hidden = false; renderUser();
    if (state.user.must_change_password) { openModal("passwordModal"); return; }
    await loadKnowledgeBases();
    startPolling();
  } catch (error) { if (!location.pathname.startsWith("/login")) showToast(error.message, "error"); }
}

initialize();
