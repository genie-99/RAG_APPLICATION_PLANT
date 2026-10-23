"use strict";

const $ = (id) => document.getElementById(id);
const histories = new Map();
const guides = new Map();
let plants = [];
let busy = false;
function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}
function status(text, error = false) {
  $("status").textContent = text;
  $("status").classList.toggle("error", error);
}
function setBusy(value) {
  busy = value;
  document.querySelectorAll("button, select").forEach((element) => {
    element.disabled = value || plants.length === 0;
  });
}
async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  let data;
  try { data = await response.json(); }
  catch { throw new Error("서버 응답을 읽지 못했습니다. 연결을 확인하세요."); }
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "요청을 처리하지 못했습니다.");
  return data;
}
async function perform(label, action) {
  if (busy) return;
  setBusy(true);
  status(label);
  try { await action(); }
  catch (error) { status(error.message || "요청 처리에 실패했습니다.", true); }
  finally { setBusy(false); }
}
function evidenceView(response, parent) {
  parent.append(node("p", response.answer));
  for (const notice of response.notices || []) parent.append(node("p", notice, "muted"));
  for (const evidence of response.cited_evidence || []) {
    const details = node("details");
    const page = evidence.page == null ? "" : " · " + evidence.page + "쪽";
    details.append(node("summary", "[근거 " + evidence.number + "] " + evidence.title + page));
    details.append(node("p", "출처 유형: " + evidence.source_type, "muted"));
    try {
      const url = new URL(evidence.uri);
      if (url.protocol === "https:" || url.protocol === "http:") {
        const link = node("a", "원문 보기");
        link.href = url.href; link.target = "_blank"; link.rel = "noopener noreferrer";
        details.append(link);
      } else { details.append(node("span", evidence.uri)); }
    } catch { details.append(node("span", evidence.uri)); }
    details.append(node("p", evidence.text, "evidence-text"));
    parent.append(details);
  }
}
function renderChat() {
  const parent = $("conversation");
  parent.replaceChildren();
  const history = histories.get($("plant").value) || [];
  if (!history.length) parent.append(node("p", "이 식물에 관해 궁금한 점을 물어보세요.", "muted"));
  for (const message of history) {
    const card = node("article", undefined, "message " + message.role);
    card.append(node("span", message.role === "user" ? "나의 질문" : "식물 도우미", "role"));
    if (message.response) evidenceView(message.response, card);
    else card.append(node("p", message.content));
    parent.append(card);
  }
}
function renderPlant() {
  const plant = plants.find((value) => value.item_id === $("plant").value);
  if (!plant) return;
  $("title").textContent = plant.title;
  $("summary").textContent = plant.summary || "";
  $("attributes").replaceChildren();
  for (const [key, value] of Object.entries(plant.attributes || {})) {
    $("attributes").append(node("dt", key), node("dd", value == null ? "정보 없음" : String(value)));
  }
  renderChat();
  $("guide").replaceChildren();
  const guide = guides.get(plant.item_id);
  if (guide) evidenceView(guide, $("guide"));
}
document.querySelectorAll("[data-panel]").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll("[data-panel]").forEach((tab) => {
      const selected = tab === button;
      tab.setAttribute("aria-pressed", String(selected));
      $(tab.dataset.panel).hidden = !selected;
    });
  });
});
$("plant").addEventListener("change", renderPlant);
$("clear").addEventListener("click", () => {
  histories.delete($("plant").value); renderChat(); status("선택한 식물의 대화를 지웠습니다.");
});
$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  perform("문서를 확인하고 답변을 생성하고 있습니다.", async () => {
    const itemId = $("plant").value, question = $("question").value.trim();
    if (!question) throw new Error("질문을 입력하세요.");
    const history = histories.get(itemId) || [];
    const response = await api("/chat", { item_id: itemId, question,
      history: history.slice(-20).map(({ role, content }) => ({ role, content })) });
    history.push({ role: "user", content: question }, { role: "assistant", content: response.answer, response });
    histories.set(itemId, history);
    $("question").value = ""; renderChat(); status("답변을 준비했습니다.");
  });
});
$("discovery-form").addEventListener("submit", (event) => {
  event.preventDefault();
  perform("식물의 실제 속성과 조건을 대조하고 있습니다.", async () => {
    $("matches").replaceChildren();
    const data = await api("/discover", { conditions: $("conditions").value.trim() });
    for (const plant of data.items) {
      const card = node("article", undefined, "result");
      card.append(node("h3", plant.title));
      const button = node("button", "이 식물로 대화하기");
      button.addEventListener("click", () => {
        $("plant").value = plant.item_id; renderPlant();
        document.querySelector('[data-panel="chat"]').click();
      });
      card.append(button); $("matches").append(card);
    }
    status(data.items.length ? data.items.length + "종의 조건 충족을 확인했습니다." : "조건 충족을 확인할 수 있는 식물이 없습니다.");
  });
});
$("feature-form").addEventListener("submit", (event) => {
  event.preventDefault();
  perform("근거를 바탕으로 관리 가이드를 만들고 있습니다.", async () => {
    const itemId = $("plant").value;
    const response = await api("/feature", { item_id: itemId, request: $("request").value.trim() });
    guides.set(itemId, response);
    $("guide").replaceChildren(); evidenceView(response, $("guide")); status("관리 가이드를 준비했습니다.");
  });
});
$("prepare").addEventListener("click", () => perform("식물 정보를 색인하고 있습니다.", async () => {
  const data = await api("/prepare"); status(data.indexed_items + "건의 저장을 확인했습니다.");
}));
(async () => {
  try {
    const data = await api("/items");
    plants = data.items;
    for (const plant of plants) {
      const option = node("option", plant.title); option.value = plant.item_id; $("plant").append(option);
    }
    $("disclaimer").textContent = data.disclaimer || "";
    setBusy(false); renderPlant();
    status(plants.length ? "식물을 선택하고 질문해 보세요." : "식물 데이터가 없습니다.");
  } catch (error) { status(error.message, true); }
})();
