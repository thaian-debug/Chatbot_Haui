"use strict";

const $ = (id) => document.getElementById(id);
const state = {
  meta: null,
  turns: [],
  request: null,
  library: null,
  libraryLoading: false,
  libraryError: null,
};

const categories = {
  admissions: { label: "Tuyển sinh", icon: "brand" },
  programs: { label: "Ngành đào tạo", icon: "doc" },
  tuition: { label: "Học phí", icon: "cash" },
  campus: { label: "Cơ sở và liên hệ", icon: "pin" },
  contact: { label: "Liên hệ", icon: "chat" },
  student_life: { label: "Học vụ và sinh viên", icon: "people" },
  student: { label: "Sinh viên", icon: "people" },
  services: { label: "Dịch vụ sinh viên", icon: "people" },
  general: { label: "Thông tin chung", icon: "chat" },
};

const initialExamples = [
  { category: "admissions", text: "HaUI tuyển sinh theo những phương thức nào?" },
  { category: "programs", text: "HaUI đào tạo ngành Công nghệ thông tin không?" },
  { category: "campus", text: "Cơ sở 3 của HaUI ở đâu?" },
  { category: "services", text: "Sinh viên tìm thông tin ký túc xá ở đâu?" },
];

function element(tag, className = "", content = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = content;
  return node;
}

function glyph(name) {
  const namespace = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(namespace, "svg");
  const use = document.createElementNS(namespace, "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

function button(label, className, callback) {
  const node = element("button", className, label);
  node.type = "button";
  node.addEventListener("click", callback);
  return node;
}

function sourceLink(label, url, className) {
  let destination;
  try {
    destination = new URL(url);
  } catch {
    return element("span", className, label);
  }
  if (!(["http:", "https:"].includes(destination.protocol))) {
    return element("span", className, label);
  }
  const link = element("a", className, label);
  link.href = destination.href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function categoryInfo(category) {
  const info = categories[category];
  const serverLabel = state.meta?.categories?.find(({ id }) => id === category)?.label;
  return { label: serverLabel || info?.label || category || "Thông tin HaUI", icon: info?.icon || "chat" };
}

async function getJson(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.error || "Dịch vụ đang gặp sự cố. Vui lòng thử lại.");
  if (!data) throw new Error("Dịch vụ trả về dữ liệu không hợp lệ. Vui lòng thử lại.");
  return data;
}

function setConnection(value) {
  $("connection").dataset.state = value ? "ready" : "offline";
  $("connection-label").textContent = value ? "Đã kết nối" : "Chưa kết nối";
}

function renderExamples() {
  const samples = state.meta?.sample_questions;
  const examples = Array.isArray(samples) && samples.length ? samples.slice(0, 4) : initialExamples;
  const cards = examples.map(({ category, text }) => {
    const { label, icon } = categoryInfo(category);
    const card = element("button", "example-card");
    card.type = "button";
    card.disabled = Boolean(state.request);
    const picture = element("span", "example-icon");
    picture.append(glyph(icon));
    const body = element("span");
    body.append(element("span", "example-label", label), element("span", "example-question", text));
    card.append(picture, body);
    card.addEventListener("click", () => newTurn(text));
    return card;
  });
  $("example-grid").replaceChildren(...cards);
}

function formatVietnameseDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return "";
  const [year, month, day] = value.split("-");
  return `${day}/${month}/${year}`;
}

async function loadMeta() {
  try {
    state.meta = await getJson("/api/meta");
    setConnection(true);
    $("collection-detail").textContent = `${state.meta.record_count} đoạn tri thức · ${state.meta.source_count} nguồn`;
    $("collection").hidden = false;
    if (!state.turns.length) renderExamples();
  } catch {
    setConnection(false);
  }
}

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
    const loading = element("p", "panel-description", "Đang tải kho nguồn…");
    loading.setAttribute("role", "status");
    container.append(loading);
    return;
  }
  if (state.libraryError) {
    const alert = element("div", "panel-alert");
    alert.append(element("span", "", state.libraryError), button("Thử lại", "action-button", loadLibrary));
    container.append(alert);
    return;
  }
  const items = state.library || [];
  if (!items.length) {
    container.append(element("p", "panel-description", "Chưa có nguồn nào để hiển thị."));
    return;
  }
  container.append(element("p", "panel-description", `${items.length} nguồn dùng trong kho tri thức. Mở từng nguồn để đọc thông tin gốc.`));
  const list = element("ul", "library-list");
  items.forEach((source) => {
    const item = element("li", "library-item");
    const link = sourceLink(source.title || "Xem nguồn", source.url);
    if (link.tagName === "A") link.append(glyph("link"));
    const topics = (source.categories || []).map((category) => categoryInfo(category).label);
    const details = [`${source.record_count} đoạn tri thức`, ...topics];
    item.append(link, element("p", "", details.join(" · ")));
    list.append(item);
  });
  container.append(list);
  const date = formatVietnameseDate(state.meta?.verified_on);
  if (date) container.append(element("p", "library-note", `Kho tri thức được đối chiếu nguồn ngày ${date}.`));
}

function openLibrary() {
  if (!state.library && !state.libraryError) loadLibrary();
  $("source-library").showModal();
  $("library-content").scrollTop = 0;
}

function appendCitations(container, text, sources) {
  const matches = text.matchAll(/\[(\d+)\]/g);
  let start = 0;
  for (const match of matches) {
    const index = Number(match[1]) - 1;
    const source = sources[index];
    if (!source) continue;
    container.append(document.createTextNode(text.slice(start, match.index)));
    const label = source.title || source.document_title || "Nguồn HaUI";
    const link = sourceLink(match[0], source.url, "citation");
    link.setAttribute("aria-label", `Nguồn ${index + 1}, ${label}`);
    link.title = label;
    container.append(link);
    start = match.index + match[0].length;
  }
  container.append(document.createTextNode(text.slice(start)));
}

function answerBody(answer, sources) {
  const body = element("div", "answer-text");
  let paragraph = null;
  let list = null;
  for (const line of answer.split(/\r?\n/)) {
    if (!line.trim()) {
      paragraph = null;
      list = null;
      continue;
    }
    const item = line.match(/^\s*(?:[•*-]|(\d+)[.)])\s+(.+)$/);
    if (item) {
      paragraph = null;
      const listTag = item[1] ? "OL" : "UL";
      if (list?.tagName !== listTag) {
        list = element(listTag.toLowerCase());
        if (item[1]) list.start = Number(item[1]);
        body.append(list);
      }
      const li = element("li");
      appendCitations(li, item[2], sources);
      list.append(li);
    } else {
      list = null;
      if (paragraph) paragraph.append(document.createTextNode("\n"));
      else {
        paragraph = element("p");
        body.append(paragraph);
      }
      appendCitations(paragraph, line, sources);
    }
  }
  return body;
}

function answerNode(result) {
  const main = element("div");
  const heading = element("div", "answer-heading");
  heading.append(element("strong", "", "Hỏi HaUI"));
  const sources = Array.isArray(result.sources) ? result.sources : [];
  main.append(heading, answerBody(result.answer, sources));

  if (sources.length) {
    const links = element("div", "answer-sources");
    links.setAttribute("aria-label", "Nguồn tham khảo");
    sources.forEach((source, index) => {
      const label = source.title || source.document_title || "Nguồn HaUI";
      const link = sourceLink(label, source.url, "source-chip");
      link.prepend(element("span", "source-number", `[${index + 1}]`));
      if (link.tagName === "A") link.append(glyph("link"));
      links.append(link);
    });
    main.append(links);
  }

  if (result.suggestions?.length) {
    const suggestions = element("div", "suggestions");
    suggestions.setAttribute("aria-label", "Câu hỏi gợi ý tiếp theo");
    result.suggestions.forEach((question) => suggestions.append(button(question, "suggestion", () => newTurn(question))));
    main.append(suggestions);
  }
  return main;
}

function setPending(turn) {
  const loader = element("div", "response-pending");
  const dots = element("span", "loading-dots");
  dots.setAttribute("aria-hidden", "true");
  dots.append(element("i"), element("i"), element("i"));
  loader.append(dots, element("span", "", "Đang xử lý câu hỏi…"));
  turn.reply.replaceChildren(loader);
}

function renderError(turn, error) {
  const row = element("div", "response-error");
  row.append(glyph("alert"), element("span", "", error), button("Thử lại", "action-button retry", () => ask(turn)));
  turn.reply.replaceChildren(row);
}

function showConversation() {
  const active = state.turns.length > 0;
  $("welcome").hidden = active;
  $("conversation").hidden = !active;
}

function updateComposer() {
  const input = $("message");
  input.style.height = "auto";
  input.style.height = `${input.scrollHeight}px`;
  $("send-message").disabled = !input.value.trim() || Boolean(state.request);
  $("character-count").hidden = input.value.length < input.maxLength - 150;
  $("character-count").textContent = `${input.value.length}/${input.maxLength}`;
}

function refreshInteractiveState() {
  const busy = Boolean(state.request);
  $("chat-form").setAttribute("aria-busy", String(busy));
  document.querySelectorAll(".example-card, .suggestion, .retry").forEach((node) => { node.disabled = busy; });
  updateComposer();
}

function scrollToEnd() {
  const area = $("chat-scroll");
  area.scrollTop = area.scrollHeight;
}

function closeToEnd() {
  const area = $("chat-scroll");
  return area.scrollHeight - area.scrollTop - area.clientHeight < 100;
}

function revealAnswer(turn) {
  const area = $("chat-scroll");
  const reply = turn.reply.getBoundingClientRect();
  const view = area.getBoundingClientRect();
  if (reply.bottom <= view.bottom) return;
  area.scrollTop += Math.max(0, reply.top - view.top - 15);
}

function newTurn(question) {
  const query = question.trim();
  if (!query || state.request) return;
  const row = element("article", "turn");
  const userMessage = element("div", "message-user", query);
  const label = element("span", "sr-only", "Bạn hỏi: ");
  userMessage.prepend(label);
  const assistant = element("div", "answer");
  const avatar = element("span", "answer-avatar");
  avatar.append(glyph("spark"));
  const reply = element("div");
  assistant.append(avatar, reply);
  row.append(userMessage, assistant);
  const turn = { query, reply, answer: null };
  state.turns.push(turn);
  $("conversation").append(row);
  $("message").value = "";
  showConversation();
  $("message").focus({ preventScroll: true });
  ask(turn);
}

async function ask(turn) {
  if (state.request) return;
  const index = state.turns.indexOf(turn);
  if (index < 0) return;
  const history = state.turns.slice(0, index).filter(({ answer }) => answer).slice(-4).flatMap(({ query, answer }) => [
    { role: "user", content: query },
    { role: "assistant", content: answer.slice(0, 1500) },
  ]);
  const request = new AbortController();
  state.request = request;
  setPending(turn);
  refreshInteractiveState();
  if (index === state.turns.length - 1) scrollToEnd();
  try {
    const result = await getJson("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: turn.query, history }),
      signal: request.signal,
    });
    if (request !== state.request) return;
    if (typeof result.answer !== "string" || !result.answer.trim()) throw new Error("Câu trả lời trống. Vui lòng thử lại.");
    const followAnswer = index === state.turns.length - 1 && closeToEnd();
    turn.answer = result.answer;
    turn.reply.replaceChildren(answerNode(result));
    setConnection(true);
    if (!state.meta) loadMeta();
    if (followAnswer) revealAnswer(turn);
  } catch (error) {
    if (request !== state.request) return;
    const networkError = error instanceof TypeError;
    if (networkError) setConnection(false);
    renderError(turn, networkError ? "Chưa kết nối được với máy chủ. Vui lòng thử lại." : error.message);
    if (index === state.turns.length - 1 && closeToEnd()) scrollToEnd();
  } finally {
    if (request === state.request) {
      state.request = null;
      refreshInteractiveState();
    }
  }
}

function resetConversation() {
  state.request?.abort();
  state.request = null;
  state.turns = [];
  $("conversation").replaceChildren();
  $("message").value = "";
  showConversation();
  renderExamples();
  refreshInteractiveState();
  $("chat-scroll").scrollTop = 0;
  $("message").focus({ preventScroll: true });
}

$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  newTurn($("message").value);
});
$("message").addEventListener("input", updateComposer);
$("message").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    if (!$("send-message").disabled) $("chat-form").requestSubmit();
  }
});
$("new-chat").addEventListener("click", resetConversation);
$("open-library").addEventListener("click", openLibrary);
$("close-library").addEventListener("click", () => $("source-library").close());
$("source-library").addEventListener("click", (event) => {
  const dialog = event.currentTarget;
  if (event.target === dialog && event.clientX < dialog.getBoundingClientRect().left) {
    dialog.close();
  }
});

renderExamples();
updateComposer();
loadMeta();
