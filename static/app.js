// dressme — Outfit Check (front end). Plain JS, no build step.
// All model text is inserted with textContent (never innerHTML).

const $ = (sel) => document.querySelector(sel);
const statusEl = $("#status");
const form = $("#check-form");
const progress = $("#progress");
const resultEl = $("#result");
const chat = $("#chat");
const chatLog = $("#chat-log");
const chatForm = $("#chat-form");
const submitBtn = form.querySelector("button[type=submit]");

let sessionId = null;
let wardrobe = {};

// ---------- helpers ----------
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

const COLORS = {
  black: "#151515", white: "#f7f7f5", grey: "#9a9a96", gray: "#9a9a96", charcoal: "#3b3b3b",
  navy: "#1f2a44", blue: "#3d5a80", "dark blue": "#22304d", "light blue": "#9db7d1", denim: "#4a6a8a",
  brown: "#6b4a32", "dark brown": "#4a3222", beige: "#d9c9ad", camel: "#b98b55", tan: "#c4a07a",
  cream: "#efe6d2", olive: "#6b6b3a", green: "#3f6b4a", "dark green": "#2a4433", burgundy: "#6d1f2c",
  red: "#a3272f", pink: "#e3a3b0", yellow: "#e3c24a", orange: "#d9772f",
};
function swatch(color) {
  const c = (color || "").toLowerCase();
  const key = Object.keys(COLORS).sort((a, b) => b.length - a.length).find((k) => c.includes(k));
  return key ? COLORS[key] : "#cfc7ba";
}

function itemThumb(item, size = "sm") {
  if (!item) return null;
  const pic = item.image
    ? el("img", { src: item.image, alt: item.name, loading: "lazy" })
    : el("span", { class: "swatch", style: `background:${swatch(item.color)}`, "aria-hidden": "true" });
  return el("figure", { class: `item item-${size}` }, pic, el("figcaption", { text: item.name }));
}

// ---------- SSE over fetch (POST) ----------
async function streamEvents(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      for (const line of chunk.split("\n")) {
        if (line.startsWith("data: ")) {
          try { onEvent(JSON.parse(line.slice(6))); } catch { /* ignore bad line */ }
        }
      }
    }
  }
}

async function errorText(res) {
  try { return (await res.json()).error || "Something went wrong."; }
  catch { return "Something went wrong. Please try again."; }
}

// ---------- progress ----------
const secs = (ms) => `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;

function timingLine(data) {
  const t = data.timing || {};
  const c = data.llm_calls || {};
  const parts = [];
  if (typeof t.total_ms === "number") parts.push(`Done in ${secs(t.total_ms)}`);
  if (typeof data.tool_calls === "number") parts.push(`${data.tool_calls} research steps`);
  if (c.main !== undefined) parts.push(`${c.main} reasoning + ${c.fast} vision calls to Gemini`);
  return parts.join(" · ");
}

// Steps run in parallel, so a "…" line is closed only by the done-line of the SAME tool.
const pending = new Map(); // tool -> <li>
function closeStep(li) { li.classList.remove("pending"); li.classList.add("done"); }
function addStep(ev) {
  const key = ev.tool || "_";
  if (ev.done || ev.warn) {
    if (pending.has(key)) { closeStep(pending.get(key)); pending.delete(key); }
  } else if (!ev.tool) {
    finishSteps(); // a general step starts a new phase
  }
  const li = el("li", { class: ev.warn ? "warn" : ev.done ? "done" : "pending" },
    el("span", { text: ev.text }),
    typeof ev.ms === "number" ? el("span", { class: "step-time", text: secs(ev.ms) }) : null,
  );
  progress.append(li);
  if (!ev.done && !ev.warn) {
    if (pending.has(key)) closeStep(pending.get(key)); // same tool moved on to its next sub-step
    pending.set(key, li);
  }
}
function finishSteps() {
  for (const li of pending.values()) closeStep(li);
  pending.clear();
}

// ---------- result card ----------
function renderResult(data) {
  const a = data.answer;
  const items = { ...wardrobe, ...(data.items || {}) };
  resultEl.replaceChildren();

  const venue = data.venue;
  const head = el("header", { class: "card-head" },
    el("p", { class: "eyebrow", text: venue ? `${venue.name} · ${venue.address || ""}` : "Venue not found" }),
    el("h2", { text: a.verdict }),
  );

  const score = el("div", { class: "score" },
    el("span", { class: "score-num", text: a.fit_score }),
    el("span", { class: "score-of", text: "/ 100 venue fit" }),
    el("span", { class: `badge conf-${a.confidence}`, text: `${a.confidence} confidence` }),
  );

  const crowd = data.profile && data.profile.crowd
    ? el("p", { class: "crowd" }, el("span", { class: "label", text: "The crowd here" }), data.profile.crowd.summary)
    : data.baseline_used
      ? el("p", { class: "crowd" }, el("span", { class: "label", text: "Typical style (general)" }),
          "Not enough guests in the venue photos, so this is based on general knowledge.")
      : null;

  const reasons = el("section", { class: "block" },
    el("h3", { text: "Why" }),
    el("ul", { class: "reasons" }, a.reasons.map((r) => el("li", { text: r }))),
  );

  const mainItem = items[a.main_change.wardrobe_item_id];
  const main = el("section", { class: "block main-change" },
    el("h3", { text: "The one change" }),
    el("div", { class: "change-row" },
      itemThumb(mainItem, "lg"),
      el("div", {}, el("p", { class: "change", text: a.main_change.change }), el("p", { class: "muted", text: a.main_change.why })),
    ),
  );

  const alts = a.alternatives.length ? el("section", { class: "block" },
    el("h3", { text: "Or try" }),
    el("ol", { class: "alts" }, a.alternatives.map((alt) => el("li", {},
      el("p", { class: "alt-title", text: alt.title }),
      el("p", { class: "muted", text: alt.why }),
      el("div", { class: "alt-items" }, alt.wardrobe_item_ids.map((id) => itemThumb(items[id]))),
    ))),
  ) : null;

  const w = data.weather;
  let hours = null;
  if (w && w.available && w.hours && w.hours.length) {
    hours = el("ol", { class: "hours" }, w.hours.map((h) => el("li", { class: h.time === w.coldest_time ? "coldest" : "" },
      el("span", { class: "h-time", text: h.time.slice(11, 16) }),
      el("span", { class: "h-temp", text: `${Math.round(h.feels_like_c)}°` }),
      el("span", { class: "h-rain", text: h.rain_probability ? `${h.rain_probability}%` : "" }),
    )));
  }
  const weather = el("section", { class: "block" },
    el("h3", { text: "Weather while you are out" }),
    el("p", { text: a.weather.summary }),
    hours,
    hours ? el("p", { class: "muted small", text: "Feels-like temperature per hour; rain chance below." }) : null,
    el("p", { class: "bring", text: a.weather.bring }),
  );

  const fit = a.fit_notes ? el("section", { class: "block" }, el("h3", { text: "Fit" }), el("p", { text: a.fit_notes })) : null;

  const evidence = el("section", { class: "block evidence" },
    el("h3", { text: "What this is based on" }),
    el("ul", {}, a.evidence.map((e) => el("li", { text: e }))),
    el("p", { class: "muted small", text: timingLine(data) }),
  );

  const foot = data.places_used
    ? el("footer", { class: "attribution", text: "Venue data from Google Maps" })
    : null;

  // Optional sections can be null: append only real nodes (append(null) would print "null").
  resultEl.append(...[head, score, crowd, reasons, main, alts, weather, fit, evidence, foot].filter(Boolean));
  resultEl.hidden = false;
  resultEl.scrollIntoView({ behavior: "smooth", block: "start" });
}

// ---------- check ----------
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const fd = new FormData(form);
  const photo = fd.get("photo");
  if ((!photo || !photo.size) && !String(fd.get("outfit_text") || "").trim()) {
    progress.replaceChildren(el("li", { class: "warn", text: "Please add a photo of your outfit or describe it." }));
    return;
  }
  if (photo && photo.size > 8 * 1024 * 1024) {
    progress.replaceChildren(el("li", { class: "warn", text: "The photo is too big. Please use a photo under 8 MB." }));
    return;
  }
  progress.replaceChildren();
  resultEl.hidden = true;
  chat.hidden = true;
  chatLog.replaceChildren();
  sessionId = null;
  submitBtn.disabled = true;
  submitBtn.textContent = "Researching…";

  try {
    const res = await fetch("/api/check", { method: "POST", body: fd });
    if (!res.ok) {
      progress.append(el("li", { class: "warn", text: await errorText(res) }));
      return;
    }
    await streamEvents(res, (ev) => {
      if (ev.type === "step") addStep(ev);
      else if (ev.type === "result") {
        finishSteps();
        sessionId = ev.data.session_id;
        progress.append(el("li", { class: "summary", text: timingLine(ev.data) }));
        renderResult(ev.data);
        chat.hidden = false;
      } else if (ev.type === "error") {
        finishSteps();
        progress.append(el("li", { class: "warn", text: ev.text }));
      }
    });
  } catch {
    progress.append(el("li", { class: "warn", text: "Lost the connection. Please try again." }));
  } finally {
    finishSteps();
    submitBtn.disabled = false;
    submitBtn.textContent = "Check my outfit";
  }
});

// ---------- follow-up chat ----------
chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = chatForm.elements.message;
  const message = input.value.trim();
  if (!message || !sessionId) return;
  input.value = "";
  chatLog.append(el("p", { class: "msg me", text: message }));
  const thinking = el("p", { class: "msg bot pending", text: "Thinking…" });
  chatLog.append(thinking);
  const btn = chatForm.querySelector("button");
  btn.disabled = true;
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message }),
    });
    if (!res.ok) { thinking.textContent = await errorText(res); thinking.classList.remove("pending"); return; }
    await streamEvents(res, (ev) => {
      if (ev.type === "step") thinking.textContent = ev.text;
      else if (ev.type === "reply") {
        const d = ev.data;
        thinking.classList.remove("pending");
        thinking.replaceChildren(
          el("span", { text: d.reply }),
          d.updated_fit_score !== null && d.updated_fit_score !== undefined
            ? el("span", { class: "new-score", text: ` New venue fit: ${d.updated_fit_score} / 100` }) : null,
          d.timing ? el("span", { class: "reply-time", text: secs(d.timing.total_ms) }) : null,
          Object.keys(d.items || {}).length
            ? el("span", { class: "alt-items" }, Object.values(d.items).map((it) => itemThumb(it))) : null,
        );
      } else if (ev.type === "error") {
        thinking.classList.remove("pending");
        thinking.textContent = ev.text;
      }
    });
  } catch {
    thinking.textContent = "Lost the connection. Please try again.";
  } finally {
    thinking.classList.remove("pending");
    btn.disabled = false;
  }
});

// ---------- wardrobe panel ----------
const GROUPS = [
  ["outerwear", "Outerwear"], ["top", "Tops"], ["dress", "Dresses"], ["bottom", "Trousers & skirts"],
  ["shoes", "Shoes"], ["accessory", "Accessories"],
];
const FORMALITY = ["", "Very casual", "Casual", "Smart casual", "Dressy", "Formal"];
const WARMTH = ["", "Light", "Light", "Mid-weight", "Warm", "Very warm"];

function itemCard(item) {
  const img = item.image
    ? el("img", { src: item.image, alt: "", loading: "lazy", width: "300", height: "375" })
    : el("span", { class: "swatch", style: `background:${swatch(item.color)}`, "aria-hidden": "true" });
  return el("li", { class: "piece", title: item.credit ? `Photo: ${item.credit}` : "" },
    el("div", { class: "piece-img" }, img),
    el("p", { class: "piece-name", text: item.name }),
    el("p", { class: "piece-meta", text: `${FORMALITY[item.formality] || ""} · ${WARMTH[item.warmth] || ""}` }),
  );
}

function selectedWardrobe() {
  return (document.querySelector('input[name="wardrobe"]:checked') || {}).value || "men";
}

async function loadWardrobe() {
  const list = $("#wardrobe-list");
  const set = selectedWardrobe();
  list.setAttribute("aria-busy", "true");
  try {
    const { items } = await (await fetch(`/api/wardrobe?set=${encodeURIComponent(set)}`)).json();
    if (set !== selectedWardrobe()) return; // the user switched again meanwhile
    wardrobe = Object.fromEntries(items.map((i) => [i.id, i]));
    $("#wardrobe-count").textContent = `${items.length} pieces`;
    list.replaceChildren(...GROUPS.flatMap(([type, label]) => {
      const group = items.filter((i) => i.type === type);
      if (!group.length) return [];
      return [el("section", { class: "rail-group" },
        el("h3", { text: label }),
        el("ul", {}, group.map(itemCard)))];
    }));
  } catch {
    $("#wardrobe-count").textContent = "Could not load your wardrobe.";
  } finally {
    list.removeAttribute("aria-busy");
  }
}

document.querySelectorAll('input[name="wardrobe"]').forEach((r) => r.addEventListener("change", () => {
  try { localStorage.setItem("dressme-wardrobe", r.value); } catch { /* private mode */ }
  loadWardrobe();
}));
try {
  const saved = localStorage.getItem("dressme-wardrobe");
  const radio = saved && document.querySelector(`input[name="wardrobe"][value="${saved}"]`);
  if (radio) radio.checked = true;
} catch { /* private mode */ }

async function checkHealth() {
  try {
    const data = await (await fetch("/api/health")).json();
    statusEl.textContent = data.status === "ok" ? "Service is up" : "Service has a problem";
  } catch {
    statusEl.textContent = "Service is not reachable";
  }
}

// Default date: today (local).
const today = new Date();
form.elements.date.value = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0, 10);

// Show the chosen photo as a small preview.
form.elements.photo.addEventListener("change", () => {
  const f = form.elements.photo.files[0];
  const prev = $("#photo-preview");
  if (prev.src) URL.revokeObjectURL(prev.src);
  if (f) { prev.src = URL.createObjectURL(f); prev.hidden = false; } else { prev.hidden = true; prev.removeAttribute("src"); }
});

loadWardrobe();
checkHealth();
