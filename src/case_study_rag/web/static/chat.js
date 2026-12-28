import { dayName, hours } from "./shared.js";

const $ = id => document.getElementById(id);
const FIRST_CARDS = 3;
const ERRORS = {
  429: "Příliš mnoho dotazů najednou. Zkuste to prosím za minutu.",
  503: "Data o prodejnách teď nejsou dostupná. Zkuste to prosím za chvíli.",
};

// Kept in this tab, so the conversation is still here after a visit to the map.
const SAVED = "conversation";
let saved = { id: null, turns: [] };
try { saved = JSON.parse(sessionStorage.getItem(SAVED)) ?? saved; } catch { /* start a new one */ }
const save = () => { try { sessionStorage.setItem(SAVED, JSON.stringify(saved)); } catch { /* full or off */ } };

/** Make an element. Text goes in as text, never as HTML. */
function el(tag, props = {}, ...children) {
  const element = Object.assign(document.createElement(tag), props);
  element.append(...children.filter(child => child !== null && child !== undefined));
  return element;
}

const link = (href, text, props = {}) => el("a", { href, ...props }, text);

function card(store) {
  const usual = store.days.some(day => day.source === "regular");
  return el("article", { className: "card" },
    el("div", {}, el("h2", {}, store.name), store.address),
    el("div", {},
      el("dl", {}, ...store.days.flatMap(day => [el("dt", {}, dayName(day.date)), el("dd", {}, hours(day))])),
      usual ? el("small", {}, "Běžná doba, o svátcích se může lišit") : null),
    el("div", { className: "links" },
      link(store.map_link, "Ukázat na mapě"),
      store.phone ? link(`tel:${store.phone.replaceAll(" ", "")}`, store.phone) : null,
      store.email ? link(`mailto:${store.email}`, store.email) : null,
      link(store.url, "Detail prodejny", { target: "_blank", rel: "noopener" })));
}

function mapLink(answer) {
  if (["off_topic", "too_broad"].includes(answer.status) || answer.cards.length === 1) return null;
  const town = new URLSearchParams(answer.map_link.split("?")[1]).get("q");
  if (town) return link(answer.map_link, `Všechny prodejny na mapě: ${town}`);
  return answer.cards.length ? null : link(answer.map_link, "Najít nejbližší prodejnu na mapě");
}

/** Small models sometimes format their answer. Keep the bullets, drop the asterisks. */
const tidy = text => text.replace(/^\s*[*-]\s+/gm, "• ").replaceAll("**", "");

function showAnswer(place, answer) {
  const cards = answer.cards.map(card);
  const more = cards.slice(FIRST_CARDS);
  const button = more.length ? el("button", { type: "button", className: "more" }, `Zobrazit další prodejny (${more.length})`) : null;
  if (button) button.onclick = () => button.replaceWith(...more);
  const old = answer.is_fallback
    ? el("p", { className: "note" }, `Pracuji se starší kopií dat (${new Date(answer.exported_at).toLocaleDateString("cs")}).`) : null;
  place.replaceChildren(...[el("p", {}, tidy(answer.answer)), ...cards.slice(0, FIRST_CARDS), button, mapLink(answer), old].filter(Boolean));
}

function addTurn(question) {
  $("start").hidden = true;
  $("new").hidden = false;
  const place = el("div", { className: "answer" });
  const bubble = el("p", { className: "question" }, question);
  $("log").append(bubble, place);
  toLastQuestion();
  return place;
}

function toLastQuestion() {
  const chat = $("chat");
  chat.scrollTop = [...chat.querySelectorAll(".question")].at(-1).offsetTop - 16;
}

let waiting = null;

async function ask(question) {
  const place = addTurn(question);
  place.append(el("p", { className: "waiting" }, "Hledám odpověď…"));
  const mine = waiting = new AbortController();
  $("send").disabled = true;
  try {
    const response = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, conversation: saved.id }),
      signal: mine.signal,
    });
    if (!response.ok) throw Object.assign(new Error(`/ask: ${response.status}`), { status: response.status });
    const answer = await response.json();
    if (mine.signal.aborted) return;
    showAnswer(place, answer);
    toLastQuestion(); // now there is enough below it to bring it to the top
    saved.id = answer.conversation;
    saved.turns.push({ question, answer });
    save();
  } catch (error) {
    if (mine.signal.aborted) return; // a new conversation has started
    console.error(error);
    place.replaceChildren(el("p", { className: "failed" }, ERRORS[error.status] ?? "Odpověď se nepodařilo načíst. Zkuste to prosím znovu."));
    if (!$("question").value) $("question").value = question;
  } finally {
    if (waiting === mine) {
      waiting = null;
      $("send").disabled = false;
    }
  }
}

$("form").onsubmit = event => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (!question || waiting) return;
  $("question").value = "";
  ask(question);
};

$("examples").onclick = event => {
  if (event.target.matches("button") && !waiting) ask(event.target.textContent);
};

$("new").onclick = () => {
  waiting?.abort();
  waiting = null;
  $("send").disabled = false;
  saved = { id: null, turns: [] };
  save();
  $("log").replaceChildren();
  $("start").hidden = false;
  $("new").hidden = true;
  $("question").focus();
};

for (const { question, answer } of saved.turns) showAnswer(addTurn(question), answer);
if (saved.turns.length) toLastQuestion();
