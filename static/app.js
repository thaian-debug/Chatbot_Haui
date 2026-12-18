"use strict";

const $ = (id) => document.getElementById(id);

const STORAGE_KEYS = {
  THEME: "haui_ai_theme",
  SIDEBAR: "haui_ai_sidebar_collapsed",
  SESSIONS: "haui_ai_sessions_v1",
};

const state = {
  meta: null,
  sessions: [],
  activeSessionId: null,
  turns: [],
  request: null,
  streamTimer: null,
  streamingTurn: null,
  library: null,
  libraryLoading: false,
  libraryError: null,
  libraryQuery: "",
  historyQuery: "",
  attachments: [],
  contextSessionId: null,
  recognition: null,
  isRecording: false,
  voiceSessionToken: 0,
  userScrolledUp: false,
};

const categories = {
  admissions: { label: "Tuyển sinh", icon: "brand" },
  programs: { label: "Ngành đào tạo", icon: "doc" },
  tuition: { label: "Học phí", icon: "cash" },
  campus: { label: "Cơ sở & địa chỉ", icon: "pin" },
  contact: { label: "Liên hệ", icon: "chat" },
  student_life: { label: "Học vụ & sinh viên", icon: "people" },
  student: { label: "Sinh viên", icon: "people" },
  services: { label: "Dịch vụ sinh viên", icon: "people" },
  general: { label: "Thông tin chung", icon: "chat" },
};

const initialExamples = [
  { category: "admissions", text: "HaUI có những phương thức xét tuyển nào năm 2026?" },
  { category: "programs", text: "Mã ngành Công nghệ thông tin của HaUI là gì?" },
  { category: "tuition", text: "Học phí đại học chính quy năm học 2026–2027 là bao nhiêu?" },
  { category: "campus", text: "Cơ sở 3 của HaUI ở đâu?" },
];

const REDUCED_MOTION = () =>
  window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/* ==========================================================================
   DOM & Utility Helpers
   ========================================================================== */
function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function glyph(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

function safeLink(label, url, className = "") {
  let destination;
  try {
    destination = new URL(url);
  } catch {
    return el("span", className, label);
  }
  if (!["http:", "https:"].includes(destination.protocol)) {
    return el("span", className, label);
  }
  const link = el("a", className, label);
  link.href = destination.href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function formatVietnameseDate(value) {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return "";
  const [year, month, day] = value.split("-");
  return `${day}/${month}/${year}`;
}

function categoryInfo(category) {
  const info = categories[category];
  const serverLabel = state.meta?.categories?.find(({ id }) => id === category)?.label;
  return {
    label: serverLabel || info?.label || category || "Thông tin HaUI",
    icon: info?.icon || "chat",
  };
}

async function getJson(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(data?.error || "Dịch vụ đang gặp sự cố. Vui lòng thử lại.");
  }
  if (!data) {
    throw new Error("Dịch vụ trả về dữ liệu không hợp lệ. Vui lòng thử lại.");
  }
  return data;
}

function showToast(message, iconName = "check") {
  const region = $("toast-region");
  const toast = el("div", "toast");
  toast.append(glyph(iconName), el("span", "", message));
  region.append(toast);
  setTimeout(() => {
    toast.classList.add("is-leaving");
    setTimeout(() => toast.remove(), 200);
  }, 2400);
}

async function copyToClipboard(text, successMsg = "Đã sao chép vào bộ nhớ tạm") {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = el("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.className = "sr-only";
      document.body.append(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    showToast(successMsg, "check");
    return true;
  } catch {
    showToast("Không thể sao chép nội dung", "alert");
    return false;
  }
}

/* ==========================================================================
   Theme & Sidebar Management
   ========================================================================== */
function applyTheme(theme) {
  const resolved = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", resolved);
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) {
    metaTheme.setAttribute("content", resolved === "light" ? "#f8f9fc" : "#0b0d14");
  }
  try {
    localStorage.setItem(STORAGE_KEYS.THEME, resolved);
  } catch { /* ignore */ }
}

function initTheme() {
  let saved = null;
  try {
    saved = localStorage.getItem(STORAGE_KEYS.THEME);
  } catch { /* ignore */ }
  applyTheme(saved || "dark");
}

function toggleTheme() {
  const current = document.documentElement.getAttribute("data-theme");
  applyTheme(current === "dark" ? "light" : "dark");
}

function isMobileViewport() {
  return window.innerWidth <= 900;
}

function setSidebarCollapsed(collapsed) {
  const shell = $("app-shell");
  if (isMobileViewport()) {
    shell.classList.toggle("is-mobile-sidebar-open", !collapsed);
  } else {
    shell.classList.toggle("is-sidebar-collapsed", collapsed);
    try {
      localStorage.setItem(STORAGE_KEYS.SIDEBAR, collapsed ? "1" : "0");
    } catch { /* ignore */ }
  }
}

function toggleSidebar() {
  const shell = $("app-shell");
  if (isMobileViewport()) {
    shell.classList.toggle("is-mobile-sidebar-open");
  } else {
    setSidebarCollapsed(!shell.classList.contains("is-sidebar-collapsed"));
  }
}

function closeMobileSidebar() {
  $("app-shell").classList.remove("is-mobile-sidebar-open");
}

function initSidebar() {
  try {
    if (localStorage.getItem(STORAGE_KEYS.SIDEBAR) === "1" && !isMobileViewport()) {
      $("app-shell").classList.add("is-sidebar-collapsed");
    }
  } catch { /* ignore */ }
}

/* ==========================================================================
   Sessions & Chat History Persistence (localStorage)
   ========================================================================== */
function loadSessions() {
  try {
    const raw = localStorage.getItem(STORAGE_KEYS.SESSIONS);
    const parsed = raw ? JSON.parse(raw) : [];
    state.sessions = Array.isArray(parsed) ? parsed : [];
  } catch {
    state.sessions = [];
  }
}

function saveSessions() {
  try {
    // Keep up to 40 recent sessions, stripping large base64 images if quota is tight
    const compact = state.sessions.slice(0, 40).map((s) => ({
      id: s.id,
      title: s.title,
      updatedAt: s.updatedAt,
      turns: s.turns.map((t) => ({
        query: t.query,
        answer: t.answer,
        sources: t.sources || [],
        suggestions: t.suggestions || [],
        mode: t.mode || null,
        llm_fallback: Boolean(t.llm_fallback),
        status: t.status || null,
        agent: t.agent || null,
        feedback: t.feedback || null,
        attachments: (t.attachments || []).map((a) => ({
          name: a.name,
          isImage: a.isImage,
          preview: a.isImage && a.preview && a.preview.length < 60000 ? a.preview : null,
        })),
      })),
    }));
    localStorage.setItem(STORAGE_KEYS.SESSIONS, JSON.stringify(compact));
  } catch { /* ignore storage quota errors */ }
}

function createSessionTitle(query) {
  const clean = query.replace(/\s+/g, " ").trim();
  return clean.length > 48 ? clean.slice(0, 48).trim() + "…" : clean;
}

function syncActiveSession() {
  if (!state.turns.length) return;
  let session = state.sessions.find((s) => s.id === state.activeSessionId);
  if (!session) {
    session = {
      id: "chat-" + Date.now() + "-" + Math.random().toString(36).slice(2, 7),
      title: createSessionTitle(state.turns[0].query),
      updatedAt: Date.now(),
      turns: [],
    };
    state.activeSessionId = session.id;
    state.sessions.unshift(session);
  }
  session.updatedAt = Date.now();
  session.turns = state.turns.map((t) => ({
    query: t.query,
    answer: t.answer,
    sources: t.sources || [],
    images: t.images || [],
    suggestions: t.suggestions || [],
    mode: t.mode || null,
    llm_fallback: Boolean(t.llm_fallback),
    status: t.status || null,
    agent: t.agent || null,
    feedback: t.feedback || null,
    attachments: t.attachments || [],
  }));
  // Move active session to top
  state.sessions.sort((a, b) => b.updatedAt - a.updatedAt);
  saveSessions();
  renderHistory();
  updateTopbarTitle();
}

function getTimeGroup(timestamp) {
  const now = new Date();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startYesterday = startToday - 86400000;
  const startWeek = startToday - 7 * 86400000;
  if (timestamp >= startToday) return "Hôm nay";
  if (timestamp >= startYesterday) return "Hôm qua";
  if (timestamp >= startWeek) return "7 ngày qua";
  return "Trước đó";
}

function renderHistory() {
  const container = $("history-list");
  container.replaceChildren();

  const q = state.historyQuery.trim().toLowerCase();
  const filtered = state.sessions.filter((s) => {
    if (!q) return true;
    if (s.title.toLowerCase().includes(q)) return true;
    return s.turns.some((t) => (t.query || "").toLowerCase().includes(q));
  });

  if (!filtered.length) {
    const emptyMsg = q
      ? "Không tìm thấy cuộc trò chuyện nào khớp từ khóa."
      : "Chưa có lịch sử trò chuyện. Hãy bắt đầu bằng một câu hỏi về HaUI.";
    container.append(el("div", "history-empty", emptyMsg));
    return;
  }

  const groups = new Map();
  for (const session of filtered) {
    const label = getTimeGroup(session.updatedAt || Date.now());
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(session);
  }

  for (const [label, items] of groups) {
    const section = el("div", "history-group");
    section.append(el("div", "history-group-label", label));
    const ul = el("ul", "history-items");

    for (const session of items) {
      const li = el("li", "history-item" + (session.id === state.activeSessionId ? " is-active" : ""));
      const selectBtn = el("button", "history-item-btn");
      selectBtn.type = "button";
      selectBtn.title = session.title;
      selectBtn.append(glyph("chat"), el("span", "history-item-title", session.title));
      selectBtn.addEventListener("click", () => {
        openSession(session.id);
        closeMobileSidebar();
      });

      const moreBtn = el("button", "history-more-btn");
      moreBtn.type = "button";
      moreBtn.setAttribute("aria-label", `Tùy chọn cho ${session.title}`);
      moreBtn.append(glyph("more"));
      moreBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        openHistoryMenu(session.id, moreBtn);
      });

      li.append(selectBtn, moreBtn);
      ul.append(li);
    }

    section.append(ul);
    container.append(section);
  }
}

function openSession(sessionId) {
  const session = state.sessions.find((s) => s.id === sessionId);
  if (!session) return;
  stopActiveWork();
  stopVoiceInput(true);
  state.activeSessionId = session.id;
  state.turns = [];
  $("conversation").replaceChildren();

  for (const savedTurn of session.turns) {
    const turn = createTurnDOM(savedTurn.query, savedTurn.attachments || []);
    turn.answer = savedTurn.answer;
    turn.sources = savedTurn.sources || [];
    turn.images = savedTurn.images || [];
    turn.suggestions = savedTurn.suggestions || [];
    turn.mode = savedTurn.mode;
    turn.llm_fallback = Boolean(savedTurn.llm_fallback);
    turn.status = savedTurn.status || null;
    turn.agent = savedTurn.agent;
    turn.feedback = savedTurn.feedback || null;
    if (turn.answer) {
      turn.reply.replaceChildren(
        buildAnswerNode(turn, {
          answer: turn.answer,
          sources: turn.sources,
          images: turn.images,
          suggestions: turn.suggestions,
          mode: turn.mode,
          llm_fallback: turn.llm_fallback,
          status: turn.status,
          agent: turn.agent,
        })
      );
    }
    state.turns.push(turn);
  }

  showConversation();
  renderHistory();
  updateTopbarTitle();
  refreshInteractiveState();
  scrollToBottom(true);
}

function openHistoryMenu(sessionId, anchorEl) {
  state.contextSessionId = sessionId;
  const menu = $("history-menu");
  const rect = anchorEl.getBoundingClientRect();
  menu.hidden = false;
  const menuWidth = menu.offsetWidth || 184;
  const menuHeight = menu.offsetHeight || 88;
  const left = Math.min(rect.right - menuWidth, window.innerWidth - menuWidth - 12);
  const top = Math.min(rect.bottom + 4, window.innerHeight - menuHeight - 12);
  menu.style.left = `${Math.max(12, left)}px`;
  menu.style.top = `${Math.max(12, top)}px`;
}

function closeHistoryMenu() {
  $("history-menu").hidden = true;
}

function openRenameModal(sessionId) {
  const session = state.sessions.find((s) => s.id === sessionId);
  if (!session) return;
  state.contextSessionId = sessionId;
  $("rename-input").value = session.title;
  $("rename-modal").showModal();
  $("rename-input").select();
}

function deleteSession(sessionId) {
  const idx = state.sessions.findIndex((s) => s.id === sessionId);
  if (idx < 0) return;
  state.sessions.splice(idx, 1);
  saveSessions();
  if (state.activeSessionId === sessionId) {
    resetConversation();
  } else {
    renderHistory();
  }
  showToast("Đã xóa cuộc trò chuyện", "trash");
}

function updateTopbarTitle() {
  const titleEl = $("topbar-chat-title");
  const session = state.sessions.find((s) => s.id === state.activeSessionId);
  if (session && state.turns.length) {
    titleEl.textContent = session.title;
    titleEl.hidden = false;
  } else {
    titleEl.textContent = "";
    titleEl.hidden = true;
  }
}

/* ==========================================================================
   Welcome Greeting, Meta & Connection
   ========================================================================== */
function setSmartGreeting() {
  const hour = new Date().getHours();
  let greeting = "Chào buổi tối";
  if (hour >= 5 && hour < 12) greeting = "Chào buổi sáng";
  else if (hour >= 12 && hour < 18) greeting = "Chào buổi chiều";
  $("welcome-greeting").textContent = `${greeting} · Trợ lý thông tin HaUI`;
}

function setConnection(online) {
  $("connection").dataset.state = online ? "ready" : "offline";
  $("connection-label").textContent = online ? "Trực tuyến" : "Mất kết nối";
}

function renderExamples() {
  const samples = state.meta?.sample_questions;
  const examples = Array.isArray(samples) && samples.length ? samples.slice(0, 4) : initialExamples;
  const busy = isBusy();

  const cards = examples.map(({ category, text }) => {
    const { label, icon } = categoryInfo(category);
    const card = el("button", "example-card");
    card.type = "button";
    card.disabled = busy;

    const iconWrap = el("span", "example-icon");
    iconWrap.append(glyph(icon));

    const body = el("span", "example-body");
    body.append(el("span", "example-label", label), el("span", "example-question", text));

    const arrow = el("span", "example-arrow");
    arrow.append(glyph("arrow-up-right"));

    card.append(iconWrap, body, arrow);
    card.addEventListener("click", () => startTurn(text));
    return card;
  });

  $("example-grid").replaceChildren(...cards);
}

async function loadMeta() {
  try {
    state.meta = await getJson("/api/meta");
    setConnection(true);
    $("collection-detail").textContent = `${state.meta.record_count} mục tri thức · ${state.meta.source_count} nguồn`;
    const badge = $("source-count-badge");
    badge.textContent = String(state.meta.source_count);
    badge.hidden = false;

    const modeLabel =
      state.meta.mode === "llm" && state.meta.model
        ? state.meta.model
        : "HaUI Agent · Trích xuất";
    $("model-name").textContent = modeLabel;

    if (!state.turns.length) renderExamples();
  } catch {
    setConnection(false);
  }
}

/* ==========================================================================
   Source Library Drawer
   ========================================================================== */
async function loadLibrary() {
  if (state.library || state.libraryLoading) return;
  state.libraryLoading = true;
  state.libraryError = null;
  renderLibrary();
  try {
    const payload = await getJson("/api/sources");
    state.library = Array.isArray(payload.sources) ? payload.sources : [];
    setConnection(true);
  } catch {
    state.libraryError = "Chưa tải được kho nguồn. Hãy kiểm tra kết nối và thử lại.";
  } finally {
    state.libraryLoading = false;
    renderLibrary();
  }
}

function renderLibrary() {
  const container = $("library-content");
  container.replaceChildren();

  if (state.libraryLoading) {
    const skeleton = el("div", "skeleton-lines");
    skeleton.append(
      el("div", "skeleton-line w-92"),
      el("div", "skeleton-line w-78"),
      el("div", "skeleton-line w-54")
    );
    container.append(el("p", "panel-description", "Đang tải danh mục nguồn…"), skeleton);
    return;
  }

  if (state.libraryError) {
    const alert = el("div", "panel-alert");
    const retryBtn = el("button", "btn btn-ghost", "Thử lại");
    retryBtn.type = "button";
    retryBtn.addEventListener("click", loadLibrary);
    alert.append(el("span", "", state.libraryError), retryBtn);
    container.append(alert);
    return;
  }

  const allItems = state.library || [];
  const q = state.libraryQuery.trim().toLowerCase();
  const items = q
    ? allItems.filter((s) => {
        const title = (s.title || "").toLowerCase();
        const cats = (s.categories || []).map((c) => categoryInfo(c).label.toLowerCase()).join(" ");
        return title.includes(q) || cats.includes(q);
      })
    : allItems;

  if (!items.length) {
    container.append(
      el("p", "panel-description", q ? "Không tìm thấy tài liệu phù hợp." : "Chưa có nguồn nào để hiển thị.")
    );
    return;
  }

  container.append(
    el("p", "panel-description", `Hiển thị ${items.length}/${allItems.length} nguồn chính thức dùng trong kho tri thức.`)
  );

  const list = el("ul", "library-list");
  items.forEach((source) => {
    const item = el("li", "library-item");
    const link = safeLink(source.title || "Xem nguồn", source.url);
    if (link.tagName === "A") link.append(glyph("link"));
    const topics = (source.categories || []).map((c) => categoryInfo(c).label);
    const details = [`${source.record_count} mục tri thức`, ...topics];
    item.append(link, el("p", "", details.join(" · ")));
    list.append(item);
  });
  container.append(list);

  const date = formatVietnameseDate(state.meta?.verified_on);
  if (date) {
    container.append(el("p", "library-note", `Kho tri thức được đối chiếu nguồn chính thức ngày ${date}.`));
  }
}

function openLibrary() {
  if (!state.library && !state.libraryError) loadLibrary();
  $("source-library").showModal();
  $("library-content").scrollTop = 0;
  closeMobileSidebar();
}

/* ==========================================================================
   Rich Markdown, Syntax Highlighting & Citations Renderer
   ========================================================================== */
const CODE_KEYWORDS = new Set([
  "const", "let", "var", "function", "return", "if", "else", "for", "while", "async", "await",
  "class", "import", "from", "export", "default", "try", "catch", "new", "true", "false", "null",
  "def", "elif", "None", "True", "False", "with", "as", "in", "not", "and", "or", "pass", "yield",
  "SELECT", "FROM", "WHERE", "INSERT", "UPDATE", "DELETE", "JOIN", "ORDER", "BY", "GROUP",
]);

function highlightCode(codeEl, rawCode) {
  // Lightweight safe tokenizer (comments, strings, numbers, identifiers/keywords)
  const tokenRegex = /(\/\/[^\n]*|#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b\d+(?:\.\d+)?\b|\b[A-Za-z_]\w*\b)/g;
  let lastIndex = 0;
  for (const match of rawCode.matchAll(tokenRegex)) {
    if (match.index > lastIndex) {
      codeEl.append(document.createTextNode(rawCode.slice(lastIndex, match.index)));
    }
    const tok = match[0];
    let cls = "";
    if (tok.startsWith("//") || tok.startsWith("#")) cls = "tok-com";
    else if (tok.startsWith('"') || tok.startsWith("'") || tok.startsWith("`")) cls = "tok-str";
    else if (/^\d/.test(tok)) cls = "tok-num";
    else if (CODE_KEYWORDS.has(tok)) cls = "tok-kw";
    else if (rawCode[match.index + tok.length] === "(") cls = "tok-fn";

    if (cls) codeEl.append(el("span", cls, tok));
    else codeEl.append(document.createTextNode(tok));

    lastIndex = match.index + tok.length;
  }
  if (lastIndex < rawCode.length) {
    codeEl.append(document.createTextNode(rawCode.slice(lastIndex)));
  }
}

function buildCodeBlock(lang, codeText) {
  const wrap = el("div", "code-block");
  const header = el("div", "code-block-header");
  header.append(el("span", "code-lang", lang || "text"));

  const copyBtn = el("button", "code-copy-btn");
  copyBtn.type = "button";
  const copyIcon = glyph("copy");
  const copyLabel = el("span", "", "Sao chép");
  copyBtn.append(copyIcon, copyLabel);
  copyBtn.addEventListener("click", async () => {
    const ok = await copyToClipboard(codeText, "Đã sao chép mã nguồn");
    if (ok) {
      copyBtn.replaceChildren(glyph("check"), el("span", "", "Đã chép"));
      setTimeout(() => copyBtn.replaceChildren(glyph("copy"), el("span", "", "Sao chép")), 1800);
    }
  });
  header.append(copyBtn);

  const pre = el("pre");
  const code = el("code", "code-block-code");
  highlightCode(code, codeText);
  pre.append(code);

  wrap.append(header, pre);
  return wrap;
}

function appendInlineFormatted(container, text, sources) {
  // Matches: [1] citations, `inline code`, **bold**, *italic*, [label](https://...)
  const inlineRegex = /(\[(\d+)\]|`([^`]+)`|\*\*([^*]+)\*\*|\*([^*]+)\*|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\))/g;
  let lastIndex = 0;

  for (const match of text.matchAll(inlineRegex)) {
    if (match.index > lastIndex) {
      container.append(document.createTextNode(text.slice(lastIndex, match.index)));
    }
    if (match[2]) {
      const idx = Number(match[2]) - 1;
      const source = sources[idx];
      if (source) {
        const label = source.title || source.document_title || "Nguồn HaUI";
        const link = safeLink(match[2], source.url, "citation");
        link.setAttribute("aria-label", `Nguồn ${idx + 1}: ${label}`);
        link.title = label;
        container.append(link);
      } else {
        container.append(document.createTextNode(match[0]));
      }
    } else if (match[3]) {
      container.append(el("code", "", match[3]));
    } else if (match[4]) {
      const strong = el("strong");
      appendInlineFormatted(strong, match[4], sources);
      container.append(strong);
    } else if (match[5]) {
      const em = el("em");
      appendInlineFormatted(em, match[5], sources);
      container.append(em);
    } else if (match[6] && match[7]) {
      container.append(safeLink(match[6], match[7]));
    }
    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < text.length) {
    container.append(document.createTextNode(text.slice(lastIndex)));
  }
}

function renderMarkdown(markdownText, sources = []) {
  const root = el("div", "answer-text");
  const lines = markdownText.split(/\r?\n/);
  let i = 0;

  const isFence = (l) => /^```([\w+-]*)\s*$/.test(l);
  const isHr = (l) => /^\s*(?:---|\*\*\*|___)\s*$/.test(l);
  const isHeading = (l) => /^(#{1,4})\s+(.+)$/.test(l);
  const isBlockquote = (l) => l.trim().startsWith(">");
  const isListItem = (l) => /^\s*(?:[•*-]|(\d+)[.)])\s+(.+)$/.test(l);
  const isTableAt = (idx) =>
    lines[idx].includes("|") &&
    idx + 1 < lines.length &&
    /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(lines[idx + 1]);

  while (i < lines.length) {
    const line = lines[i];

    // Blank line
    if (!line.trim()) {
      i++;
      continue;
    }

    // Fenced code block
    const fence = line.match(/^```([\w+-]*)\s*$/);
    if (fence) {
      const lang = fence[1] || "";
      const codeLines = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      root.append(buildCodeBlock(lang, codeLines.join("\n")));
      continue;
    }

    // Horizontal rule
    if (isHr(line)) {
      root.append(el("hr"));
      i++;
      continue;
    }

    // Heading
    const heading = line.match(/^(#{1,4})\s+(.+)$/);
    if (heading) {
      const level = heading[1].length;
      const h = el(`h${level}`);
      appendInlineFormatted(h, heading[2], sources);
      root.append(h);
      i++;
      continue;
    }

    // Blockquote
    if (isBlockquote(line)) {
      const bq = el("blockquote");
      const bqLines = [];
      while (i < lines.length && isBlockquote(lines[i])) {
        bqLines.push(lines[i].replace(/^\s*>\s?/, ""));
        i++;
      }
      const p = el("p");
      appendInlineFormatted(p, bqLines.join("\n"), sources);
      bq.append(p);
      root.append(bq);
      continue;
    }

    // Markdown Table
    if (isTableAt(i)) {
      const parseCells = (row) =>
        row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const headers = parseCells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        rows.push(parseCells(lines[i]));
        i++;
      }
      const wrap = el("div", "table-wrap");
      const table = el("table", "md-table");
      const thead = el("thead");
      const headTr = el("tr");
      headers.forEach((h) => {
        const th = el("th");
        appendInlineFormatted(th, h, sources);
        headTr.append(th);
      });
      thead.append(headTr);
      table.append(thead);

      const tbody = el("tbody");
      rows.forEach((r) => {
        const tr = el("tr");
        headers.forEach((_, colIdx) => {
          const td = el("td");
          appendInlineFormatted(td, r[colIdx] || "", sources);
          tr.append(td);
        });
        tbody.append(tr);
      });
      table.append(tbody);
      wrap.append(table);
      root.append(wrap);
      continue;
    }

    // Lists (ordered or unordered)
    const listMatch = line.match(/^\s*(?:[•*-]|(\d+)[.)])\s+(.+)$/);
    if (listMatch) {
      const isOrdered = Boolean(listMatch[1]);
      const listEl = el(isOrdered ? "ol" : "ul");
      if (isOrdered) listEl.start = Number(listMatch[1]);
      while (i < lines.length) {
        const m = lines[i].match(/^\s*(?:[•*-]|(\d+)[.)])\s+(.+)$/);
        if (!m || Boolean(m[1]) !== isOrdered) break;
        const li = el("li");
        appendInlineFormatted(li, m[2], sources);
        listEl.append(li);
        i++;
      }
      root.append(listEl);
      continue;
    }

    // Paragraph (always advances i by at least 1 so infinite loops are impossible)
    const paraLines = [];
    do {
      paraLines.push(lines[i]);
      i++;
    } while (
      i < lines.length &&
      lines[i].trim() &&
      !isFence(lines[i]) &&
      !isHr(lines[i]) &&
      !isHeading(lines[i]) &&
      !isBlockquote(lines[i]) &&
      !isListItem(lines[i]) &&
      !isTableAt(i)
    );
    const p = el("p");
    paraLines.forEach((pLine, idx) => {
      if (idx > 0) p.append(el("br"));
      appendInlineFormatted(p, pLine, sources);
    });
    root.append(p);
  }

  return root;
}

/* ==========================================================================
   Answer Node, Streaming Effect & Turn Controls
   ========================================================================== */
function buildAnswerNode(turn, result, isStreaming = false) {
  const main = el("div", "answer-main");
  const heading = el("div", "answer-heading");
  heading.append(el("strong", "", "HaUI AI"));

  if (result.mode) {
    const modeText =
      result.mode === "llm"
        ? "LLM · Tổng hợp"
        : result.llm_fallback
          ? "Fallback trích xuất"
          : "Trích xuất cục bộ";
    heading.append(el("span", "answer-badge", modeText));
  }

  const sources = Array.isArray(result.sources) ? result.sources : [];
  const body = renderMarkdown(result.answer || "", sources);
  if (isStreaming) {
    const lastBlock = body.lastElementChild || body;
    lastBlock.append(el("span", "stream-cursor"));
  }
  main.append(heading, body);

  if (!isStreaming) {
    // Campus / official image gallery
    const images = Array.isArray(result.images)
      ? result.images.filter((img) => img && typeof img.url === "string" && img.url.startsWith("/static/"))
      : [];
    if (images.length) {
      const gallery = el("div", "answer-gallery" + (images.length === 1 ? " is-single" : ""));
      gallery.setAttribute("aria-label", "Hình ảnh minh họa");
      images.forEach((img) => {
        const figure = el("figure", "answer-figure");
        const link = el("a", "answer-figure-link");
        link.href = img.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.title = "Mở ảnh kích thước đầy đủ";
        const imageNode = el("img");
        imageNode.src = img.url;
        imageNode.alt = img.alt || img.caption || "Hình ảnh HaUI";
        imageNode.loading = "lazy";
        link.append(imageNode);
        figure.append(link);
        if (img.caption) {
          figure.append(el("figcaption", "", img.caption));
        }
        gallery.append(figure);
      });
      main.append(gallery);
    }

    // Sources strip
    if (sources.length) {
      const links = el("div", "answer-sources");
      links.setAttribute("aria-label", "Nguồn tham khảo");
      sources.forEach((source, index) => {
        const label = source.title || source.document_title || "Nguồn HaUI";
        const link = safeLink(label, source.url, "source-chip");
        link.prepend(el("span", "source-number", String(index + 1)));
        if (link.tagName === "A") link.append(glyph("link"));
        links.append(link);
      });
      main.append(links);
    }

    // Action Bar: Copy, Regenerate, Like, Dislike
    const actions = el("div", "answer-actions");

    const copyBtn = el("button", "msg-action-btn");
    copyBtn.type = "button";
    copyBtn.setAttribute("aria-label", "Sao chép câu trả lời");
    copyBtn.title = "Sao chép câu trả lời";
    copyBtn.append(glyph("copy"), el("span", "", "Sao chép"));
    copyBtn.addEventListener("click", async () => {
      const ok = await copyToClipboard(result.answer, "Đã sao chép câu trả lời");
      if (ok) {
        copyBtn.replaceChildren(glyph("check"), el("span", "", "Đã chép"));
        setTimeout(() => copyBtn.replaceChildren(glyph("copy"), el("span", "", "Sao chép")), 1800);
      }
    });

    const regenBtn = el("button", "msg-action-btn retry");
    regenBtn.type = "button";
    regenBtn.setAttribute("aria-label", "Tạo lại câu trả lời");
    regenBtn.title = "Tạo lại câu trả lời";
    regenBtn.disabled = isBusy();
    regenBtn.append(glyph("refresh"), el("span", "", "Tạo lại"));
    regenBtn.addEventListener("click", () => askTurn(turn));

    const likeBtn = el("button", "msg-action-btn" + (turn.feedback === "up" ? " is-active" : ""));
    likeBtn.type = "button";
    likeBtn.setAttribute("aria-label", "Câu trả lời hữu ích");
    likeBtn.setAttribute("aria-pressed", turn.feedback === "up" ? "true" : "false");
    likeBtn.title = "Hữu ích";
    likeBtn.append(glyph("thumb-up"));

    const dislikeBtn = el("button", "msg-action-btn" + (turn.feedback === "down" ? " is-active" : ""));
    dislikeBtn.type = "button";
    dislikeBtn.setAttribute("aria-label", "Câu trả lời chưa tốt");
    dislikeBtn.setAttribute("aria-pressed", turn.feedback === "down" ? "true" : "false");
    dislikeBtn.title = "Chưa tốt";
    dislikeBtn.append(glyph("thumb-down"));

    function persistFeedback(rating) {
      fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          rating,
          question: turn.query,
          answer: result.answer || "",
          mode: result.mode || "extractive",
          llm_fallback: Boolean(result.llm_fallback),
          status: result.status || "",
          source_ids: sources.map((s) => s.record_id).filter(Boolean),
        }),
      }).catch(() => { /* ignore local logging failure */ });
    }

    likeBtn.addEventListener("click", () => {
      turn.feedback = turn.feedback === "up" ? null : "up";
      likeBtn.classList.toggle("is-active", turn.feedback === "up");
      likeBtn.setAttribute("aria-pressed", turn.feedback === "up" ? "true" : "false");
      dislikeBtn.classList.remove("is-active");
      dislikeBtn.setAttribute("aria-pressed", "false");
      syncActiveSession();
      if (turn.feedback === "up") {
        persistFeedback("up");
        showToast("Cảm ơn đánh giá của bạn!", "thumb-up");
      }
    });

    dislikeBtn.addEventListener("click", () => {
      turn.feedback = turn.feedback === "down" ? null : "down";
      dislikeBtn.classList.toggle("is-active", turn.feedback === "down");
      dislikeBtn.setAttribute("aria-pressed", turn.feedback === "down" ? "true" : "false");
      likeBtn.classList.remove("is-active");
      likeBtn.setAttribute("aria-pressed", "false");
      syncActiveSession();
      if (turn.feedback === "down") {
        persistFeedback("down");
        showToast("Đã ghi nhận phản hồi của bạn", "thumb-down");
      }
    });

    actions.append(copyBtn, regenBtn, likeBtn, dislikeBtn);
    main.append(actions);

    // Follow-up suggestions
    if (Array.isArray(result.suggestions) && result.suggestions.length) {
      const sugWrap = el("div", "suggestions");
      sugWrap.setAttribute("aria-label", "Câu hỏi gợi ý tiếp theo");
      result.suggestions.forEach((question) => {
        const btn = el("button", "suggestion");
        btn.type = "button";
        btn.disabled = isBusy();
        btn.append(glyph("spark"), el("span", "", question));
        btn.addEventListener("click", () => startTurn(question));
        sugWrap.append(btn);
      });
      main.append(sugWrap);
    }
  }

  return main;
}

function streamAnswer(turn, result) {
  const fullText = result.answer;
  if (REDUCED_MOTION() || fullText.length < 24) {
    finishStream(turn, result);
    return;
  }

  state.streamingTurn = { turn, result };
  refreshInteractiveState();

  const words = fullText.match(/\S+\s*/g) || [fullText];
  let cursor = 0;
  const chunkSize = Math.max(1, Math.ceil(words.length / 36));

  function step() {
    if (!state.streamingTurn || state.streamingTurn.turn !== turn) return;
    cursor = Math.min(words.length, cursor + chunkSize);
    const partial = words.slice(0, cursor).join("");
    const done = cursor >= words.length;

    if (done) {
      finishStream(turn, result);
    } else {
      turn.reply.replaceChildren(buildAnswerNode(turn, { ...result, answer: partial }, true));
      if (!state.userScrolledUp) scrollToBottom(true);
      state.streamTimer = setTimeout(step, 26);
    }
  }

  step();
}

function finishStream(turn, result) {
  clearTimeout(state.streamTimer);
  state.streamTimer = null;
  state.streamingTurn = null;

  turn.answer = result.answer;
  turn.sources = Array.isArray(result.sources) ? result.sources : [];
  turn.images = Array.isArray(result.images) ? result.images : [];
  turn.suggestions = Array.isArray(result.suggestions) ? result.suggestions : [];
  turn.mode = result.mode || null;
  turn.llm_fallback = Boolean(result.llm_fallback);
  turn.status = result.status || null;
  turn.agent = result.agent || null;

  turn.reply.replaceChildren(buildAnswerNode(turn, result, false));
  syncActiveSession();
  refreshInteractiveState();
  if (!state.userScrolledUp) scrollToBottom(false);
}

function setPending(turn) {
  const card = el("div", "thinking-card");
  const status = el("div", "thinking-status");
  const dots = el("span", "loading-dots");
  dots.setAttribute("aria-hidden", "true");
  dots.append(el("i"), el("i"), el("i"));
  status.append(dots, el("span", "", "Đang tra cứu kho tri thức HaUI…"));

  const skel = el("div", "skeleton-lines");
  skel.setAttribute("aria-hidden", "true");
  skel.append(
    el("div", "skeleton-line w-92"),
    el("div", "skeleton-line w-78"),
    el("div", "skeleton-line w-54")
  );

  card.append(status, skel);
  turn.reply.replaceChildren(card);
}

function renderError(turn, message) {
  const row = el("div", "response-error");
  const retryBtn = el("button", "btn btn-ghost retry", "Thử lại");
  retryBtn.type = "button";
  retryBtn.addEventListener("click", () => askTurn(turn));
  row.append(glyph("alert"), el("span", "", message), retryBtn);
  turn.reply.replaceChildren(row);
}

/* ==========================================================================
   Scroll Management (Smart Auto-Scroll)
   ========================================================================== */
function isNearBottom() {
  const area = $("chat-scroll");
  return area.scrollHeight - area.scrollTop - area.clientHeight < 90;
}

function scrollToBottom(instant = false) {
  const area = $("chat-scroll");
  if (instant) {
    area.scrollTo({ top: area.scrollHeight, behavior: "auto" });
  } else {
    area.scrollTo({ top: area.scrollHeight, behavior: "smooth" });
  }
  state.userScrolledUp = false;
  $("scroll-bottom-btn").hidden = true;
}

function handleChatScroll() {
  const near = isNearBottom();
  state.userScrolledUp = !near;
  $("scroll-bottom-btn").hidden = near || state.turns.length === 0;
}

/* ==========================================================================
   Conversation & API Flow
   ========================================================================== */
function isBusy() {
  return Boolean(state.request || state.streamingTurn);
}

function stopActiveWork() {
  if (state.request) {
    state.request.abort();
    state.request = null;
  }
  if (state.streamingTurn) {
    const { turn, result } = state.streamingTurn;
    finishStream(turn, result);
  }
  clearTimeout(state.streamTimer);
  state.streamTimer = null;
}

function showConversation() {
  const active = state.turns.length > 0;
  $("welcome").hidden = active;
  $("conversation").hidden = !active;
  if (!active) $("scroll-bottom-btn").hidden = true;
}

function updateComposer() {
  const input = $("message");
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 168)}px`;

  const busy = isBusy();
  const sendBtn = $("send-message");
  sendBtn.classList.toggle("is-streaming", busy);
  sendBtn.setAttribute("aria-label", busy ? "Dừng phản hồi" : "Gửi câu hỏi");
  sendBtn.title = busy ? "Dừng phản hồi" : "Gửi câu hỏi";
  sendBtn.disabled = !busy && !input.value.trim();

  const charCount = $("character-count");
  charCount.hidden = input.value.length < input.maxLength - 180;
  charCount.textContent = `${input.value.length}/${input.maxLength}`;
}

function refreshInteractiveState() {
  const busy = isBusy();
  $("chat-form").setAttribute("aria-busy", String(busy));
  document.querySelectorAll(".example-card, .suggestion, .retry").forEach((node) => {
    node.disabled = busy;
  });
  updateComposer();
}

function createTurnDOM(query, attachments = []) {
  const row = el("article", "turn");

  const userRow = el("div", "user-row");
  if (attachments.length) {
    const attWrap = el("div", "user-attachments");
    attachments.forEach((att) => {
      if (att.isImage && typeof att.preview === "string" && att.preview.startsWith("data:image/")) {
        const img = el("img", "user-attachment-img");
        img.src = att.preview;
        img.alt = att.name;
        attWrap.append(img);
      } else {
        const pill = el("span", "user-attachment-file");
        pill.append(glyph("doc"), el("span", "", att.name));
        attWrap.append(pill);
      }
    });
    userRow.append(attWrap);
  }

  const userBubble = el("div", "message-user", query);
  userBubble.prepend(el("span", "sr-only", "Bạn hỏi: "));
  userRow.append(userBubble);

  const assistant = el("div", "answer");
  const avatar = el("span", "answer-avatar");
  avatar.append(glyph("spark"));
  const reply = el("div", "answer-main");
  assistant.append(avatar, reply);

  row.append(userRow, assistant);
  $("conversation").append(row);

  return {
    query,
    attachments,
    reply,
    answer: null,
    sources: [],
    images: [],
    suggestions: [],
    mode: null,
    agent: null,
    feedback: null,
  };
}

function startTurn(question) {
  const query = question.trim();
  if (!query || isBusy()) return;
  stopVoiceInput(true);

  const currentAttachments = state.attachments.slice();
  if (currentAttachments.length) {
    showToast("Đã gửi câu hỏi (hệ thống HaUI hiện xử lý nội dung văn bản)", "doc");
  }
  state.attachments = [];
  renderAttachments();

  const turn = createTurnDOM(query, currentAttachments);
  state.turns.push(turn);
  $("message").value = "";
  showConversation();
  state.userScrolledUp = false;
  $("message").focus({ preventScroll: true });
  syncActiveSession();
  askTurn(turn);
}

async function askTurn(turn) {
  if (isBusy()) return;
  const index = state.turns.indexOf(turn);
  if (index < 0) return;

  const history = state.turns
    .slice(0, index)
    .filter(({ answer }) => answer)
    .slice(-4)
    .flatMap(({ query, answer }) => [
      { role: "user", content: query },
      { role: "assistant", content: answer.slice(0, 1500) },
    ]);

  const controller = new AbortController();
  state.request = controller;
  setPending(turn);
  refreshInteractiveState();
  if (index === state.turns.length - 1) scrollToBottom(false);

  try {
    const result = await getJson("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: turn.query, history }),
      signal: controller.signal,
    });
    if (controller !== state.request) return;
    if (typeof result.answer !== "string" || !result.answer.trim()) {
      throw new Error("Câu trả lời trống. Vui lòng thử lại.");
    }
    state.request = null;
    setConnection(true);
    if (!state.meta) loadMeta();
    streamAnswer(turn, result);
  } catch (error) {
    if (controller !== state.request) return;
    state.request = null;
    if (error.name === "AbortError") {
      renderError(turn, "Đã dừng phản hồi theo yêu cầu.");
    } else {
      const networkError = error instanceof TypeError;
      if (networkError) setConnection(false);
      renderError(
        turn,
        networkError ? "Chưa kết nối được với máy chủ. Vui lòng thử lại." : error.message
      );
    }
    refreshInteractiveState();
    if (index === state.turns.length - 1 && !state.userScrolledUp) scrollToBottom(false);
  }
}

function resetConversation() {
  stopActiveWork();
  stopVoiceInput(true);
  state.activeSessionId = null;
  state.turns = [];
  state.attachments = [];
  renderAttachments();
  $("conversation").replaceChildren();
  $("message").value = "";
  showConversation();
  renderExamples();
  renderHistory();
  updateTopbarTitle();
  refreshInteractiveState();
  $("chat-scroll").scrollTop = 0;
  $("message").focus({ preventScroll: true });
  closeMobileSidebar();
}

/* ==========================================================================
   Attachments (Files & Images) & Voice Input
   ========================================================================== */
function renderAttachments() {
  const strip = $("attachment-strip");
  strip.replaceChildren();
  if (!state.attachments.length) {
    strip.hidden = true;
    return;
  }
  strip.hidden = false;

  state.attachments.forEach((att, idx) => {
    const chip = el("div", "attachment-chip");
    if (att.isImage && att.preview) {
      const img = el("img", "attachment-thumb");
      img.src = att.preview;
      img.alt = att.name;
      chip.append(img);
    } else {
      chip.append(glyph("doc"));
    }
    chip.append(el("span", "attachment-name", att.name));

    const removeBtn = el("button", "attachment-remove");
    removeBtn.type = "button";
    removeBtn.setAttribute("aria-label", `Gỡ ${att.name}`);
    removeBtn.append(glyph("close"));
    removeBtn.addEventListener("click", () => {
      state.attachments.splice(idx, 1);
      renderAttachments();
    });
    chip.append(removeBtn);
    strip.append(chip);
  });
}

function handleFileSelection(fileList, isImagePicker) {
  const files = Array.from(fileList || []).slice(0, 4);
  if (!files.length) return;

  files.forEach((file) => {
    if (state.attachments.length >= 4) return;
    const isImage = isImagePicker || file.type.startsWith("image/");
    const item = { name: file.name, isImage, preview: null };
    state.attachments.push(item);

    if (isImage) {
      const reader = new FileReader();
      reader.onload = () => {
        item.preview = typeof reader.result === "string" ? reader.result : null;
        renderAttachments();
      };
      reader.readAsDataURL(file);
    } else {
      renderAttachments();
    }
  });
  renderAttachments();
  $("message").focus();
}

function normalizeVoiceText(text) {
  return String(text || "")
    .trim()
    .replace(/\s+/g, " ")
    .replace(/[.,!?;:…]+$/g, "")
    .trim()
    .toLocaleLowerCase("vi-VN");
}

function appendVoiceSegment(segments, rawText) {
  const text = String(rawText || "").trim().replace(/\s+/g, " ");
  if (!text) return;

  const normNext = normalizeVoiceText(text);
  if (!normNext) return;

  if (segments.length) {
    const combined = segments.join(" ");
    const normCombined = normalizeVoiceText(combined);
    if (normNext === normCombined) {
      if (text.length > combined.length) {
        segments.splice(0, segments.length, text);
      }
      return;
    }
    if (normNext.startsWith(normCombined + " ")) {
      segments.splice(0, segments.length, text);
      return;
    }
    if (
      normCombined.startsWith(normNext + " ") ||
      normCombined.endsWith(" " + normNext)
    ) {
      return;
    }

    const prev = segments[segments.length - 1];
    const normPrev = normalizeVoiceText(prev);
    if (normNext === normPrev) {
      if (text.length > prev.length) {
        segments[segments.length - 1] = text;
      }
      return;
    }
    if (normNext.startsWith(normPrev + " ")) {
      segments[segments.length - 1] = text;
      return;
    }
    if (normPrev.startsWith(normNext + " ")) {
      return;
    }
  }

  segments.push(text);
}

function buildVoiceTranscript(results) {
  if (!results || !results.length) return "";
  const finalSegments = [];
  const interimSegments = [];

  for (let i = 0; i < results.length; i += 1) {
    const item = results[i];
    const transcript = item?.[0]?.transcript || "";
    if (!transcript.trim()) continue;
    if (item.isFinal) {
      appendVoiceSegment(finalSegments, transcript);
    } else {
      appendVoiceSegment(interimSegments, transcript);
    }
  }

  const merged = finalSegments.slice();
  for (const seg of interimSegments) {
    appendVoiceSegment(merged, seg);
  }
  return merged.join(" ");
}

function setVoiceRecordingUI(recording) {
  state.isRecording = recording;
  const btn = $("voice-input-btn");
  if (!btn) return;
  btn.classList.toggle("is-recording", recording);
  btn.setAttribute("aria-pressed", recording ? "true" : "false");
  const label = recording ? "Dừng ghi âm giọng nói" : "Nhập bằng giọng nói";
  btn.setAttribute("aria-label", label);
  btn.title = label;
}

function stopVoiceInput(cancel = false) {
  if (cancel) {
    state.voiceSessionToken += 1;
  }
  const recognition = state.recognition;
  state.recognition = null;
  setVoiceRecordingUI(false);
  if (!recognition) return;
  try {
    if (cancel) {
      recognition.abort();
    } else {
      recognition.stop();
    }
  } catch {
    // Ignore errors when stopping an inactive recognition session
  }
}

function initVoiceInput() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const btn = $("voice-input-btn");
  if (!SpeechRecognition) {
    btn.hidden = true;
    return;
  }
  btn.hidden = false;
  btn.setAttribute("aria-pressed", "false");

  btn.addEventListener("click", () => {
    if (state.isRecording) {
      stopVoiceInput(false);
      return;
    }

    const sessionToken = ++state.voiceSessionToken;
    const input = $("message");
    const voiceBaseText = input.value.trim();

    const recognition = new SpeechRecognition();
    recognition.lang = "vi-VN";
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    recognition.addEventListener("result", (event) => {
      if (sessionToken !== state.voiceSessionToken) return;
      const spoken = buildVoiceTranscript(event.results);
      if (!spoken) return;

      const combined = [voiceBaseText, spoken].filter(Boolean).join(" ");
      input.value =
        input.maxLength > 0 ? combined.slice(0, input.maxLength) : combined;
      updateComposer();
      input.focus();
    });

    recognition.addEventListener("end", () => {
      if (sessionToken !== state.voiceSessionToken) return;
      if (state.recognition === recognition) {
        state.recognition = null;
      }
      setVoiceRecordingUI(false);
    });

    recognition.addEventListener("error", (event) => {
      if (sessionToken !== state.voiceSessionToken) return;
      if (state.recognition === recognition) {
        state.recognition = null;
      }
      setVoiceRecordingUI(false);

      const errorCode = event?.error || "";
      if (errorCode === "aborted") return;

      const errorMessages = {
        "no-speech": "Không nghe thấy giọng nói, vui lòng thử lại",
        "audio-capture": "Không tìm thấy micro để ghi âm",
        "not-allowed": "Trình duyệt chưa được cấp quyền sử dụng micro",
        "service-not-allowed": "Quyền truy cập dịch vụ giọng nói bị từ chối",
        network: "Lỗi kết nối mạng khi nhận diện giọng nói",
      };
      showToast(errorMessages[errorCode] || "Không thể nhận diện giọng nói", "alert");
    });

    state.recognition = recognition;
    setVoiceRecordingUI(true);
    try {
      recognition.start();
      showToast("Đang lắng nghe… hãy nói câu hỏi của bạn", "mic");
    } catch {
      if (state.recognition === recognition) {
        state.recognition = null;
      }
      setVoiceRecordingUI(false);
      showToast("Không thể bắt đầu nhận diện giọng nói", "alert");
    }
  });
}

/* ==========================================================================
   Event Bindings & Initialization
   ========================================================================== */
$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (isBusy()) {
    stopActiveWork();
    refreshInteractiveState();
    return;
  }
  startTurn($("message").value);
});

$("message").addEventListener("input", updateComposer);
$("message").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    if (!isBusy() && $("message").value.trim()) {
      $("chat-form").requestSubmit();
    }
  }
});

$("new-chat").addEventListener("click", resetConversation);
$("sidebar-collapse").addEventListener("click", () => setSidebarCollapsed(true));
$("sidebar-expand").addEventListener("click", toggleSidebar);
$("sidebar-backdrop").addEventListener("click", closeMobileSidebar);

$("theme-toggle-sidebar").addEventListener("click", toggleTheme);
$("theme-toggle-topbar").addEventListener("click", toggleTheme);

$("open-library").addEventListener("click", openLibrary);
$("topbar-open-library").addEventListener("click", openLibrary);
$("close-library").addEventListener("click", () => $("source-library").close());
$("source-library").addEventListener("click", (event) => {
  const dialog = event.currentTarget;
  if (event.target === dialog && event.clientX < dialog.getBoundingClientRect().left) {
    dialog.close();
  }
});
$("library-search").addEventListener("input", (event) => {
  state.libraryQuery = event.target.value;
  renderLibrary();
});

$("history-search").addEventListener("input", (event) => {
  state.historyQuery = event.target.value;
  $("history-search-clear").hidden = !state.historyQuery;
  renderHistory();
});
$("history-search-clear").addEventListener("click", () => {
  $("history-search").value = "";
  state.historyQuery = "";
  $("history-search-clear").hidden = true;
  renderHistory();
  $("history-search").focus();
});

$("menu-rename").addEventListener("click", () => {
  closeHistoryMenu();
  if (state.contextSessionId) openRenameModal(state.contextSessionId);
});
$("menu-delete").addEventListener("click", () => {
  closeHistoryMenu();
  if (state.contextSessionId) deleteSession(state.contextSessionId);
});

$("rename-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const nextTitle = $("rename-input").value.trim();
  const session = state.sessions.find((s) => s.id === state.contextSessionId);
  if (session && nextTitle) {
    session.title = nextTitle;
    saveSessions();
    renderHistory();
    updateTopbarTitle();
    showToast("Đã đổi tên cuộc trò chuyện", "check");
  }
  $("rename-modal").close();
});
$("rename-cancel").addEventListener("click", () => $("rename-modal").close());
$("rename-cancel-x").addEventListener("click", () => $("rename-modal").close());

document.addEventListener("click", (event) => {
  const menu = $("history-menu");
  if (!menu.hidden && !menu.contains(event.target)) {
    closeHistoryMenu();
  }
});

$("attach-file-btn").addEventListener("click", () => $("file-input").click());
$("attach-image-btn").addEventListener("click", () => $("image-input").click());
$("file-input").addEventListener("change", (event) => {
  handleFileSelection(event.target.files, false);
  event.target.value = "";
});
$("image-input").addEventListener("change", (event) => {
  handleFileSelection(event.target.files, true);
  event.target.value = "";
});

$("chat-scroll").addEventListener("scroll", handleChatScroll, { passive: true });
$("scroll-bottom-btn").addEventListener("click", () => scrollToBottom(false));

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    closeHistoryMenu();
    closeMobileSidebar();
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    resetConversation();
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "b") {
    event.preventDefault();
    toggleSidebar();
  }
});

// Boot sequence
initTheme();
initSidebar();
loadSessions();
setSmartGreeting();
renderHistory();
renderExamples();
updateComposer();
initVoiceInput();
loadMeta();
