// dressme — Outfit Check (front end). Plain JS, no build step.
// All model text is inserted with textContent (never innerHTML).

const $ = (sel) => document.querySelector(sel);
const form = $("#check-form");
const submitBtn = $("#submit");
const research = $("#research");
const progress = $("#progress");
const clock = $("#research-clock");
const notice = $("#notice");
const resultEl = $("#result");
const chat = $("#chat");
const chatLog = $("#chat-log");
const chatForm = $("#chat-form");
const formError = $("#form-error");
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

let demoMode = new URLSearchParams(location.search).has("demo");
let sessionId = null;
let wardrobe = {};
let replayList = [];
let lastRequest = null;
const pastChecks = []; // results seen on this page, newest first, one per venue
let running = false;

// One-click demos: the same outfit at two very different venues.
const DEMOS = {
  "work-work": { venue: "Work-Work", city: "Trondheim", wardrobe: "men",
    outfit_text: "black jeans, white sneakers, grey hoodie", start: "23:00", end: "03:00" },
  "vog-club": { venue: "VOG CLUB Thessaloniki", city: "Thessaloniki", wardrobe: "women",
    outfit_text: "black jeans, white sneakers, grey hoodie", start: "23:00", end: "03:00" },
};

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

function svg(markup) {
  const t = document.createElement("template");
  t.innerHTML = markup.trim(); // static markup only, never model text
  return t.content.firstChild;
}

const COLORS = {
  black: "#151515", white: "#f7f7f5", grey: "#9a9a96", gray: "#9a9a96", charcoal: "#3b3b3b", silver: "#c9c9c9",
  navy: "#1f2a44", blue: "#3d5a80", "dark blue": "#22304d", "light blue": "#9db7d1", denim: "#4a6a8a", indigo: "#2f3b63",
  brown: "#6b4a32", "dark brown": "#4a3222", beige: "#d9c9ad", camel: "#b98b55", tan: "#c4a07a",
  cream: "#efe6d2", olive: "#6b6b3a", green: "#3f6b4a", "dark green": "#2a4433", burgundy: "#6d1f2c",
  red: "#a3272f", pink: "#e3a3b0", yellow: "#e3c24a", orange: "#d9772f", purple: "#6a4a7a",
};
function swatch(color) {
  const c = (color || "").toLowerCase();
  const key = Object.keys(COLORS).sort((a, b) => b.length - a.length).find((k) => c.includes(k));
  return key ? COLORS[key] : "#cfc7ba";
}

const FORMALITY = ["", "Very casual", "Casual", "Smart casual", "Dressy", "Formal"];
const WARMTH = ["", "Light", "Light", "Mid-weight", "Warm", "Very warm"];

function piece(item, { meta = false, used = false } = {}) {
  if (!item) return null;
  const visual = item.image
    ? el("img", { src: item.image, alt: item.name, loading: "lazy", decoding: "async", width: "300", height: "375" })
    : el("span", { class: "swatch", style: `background:${swatch(item.color)}`, role: "img",
        "aria-label": `${item.name} (no photo, shown by its colour)` });
  return el("figure", { class: `piece-photo${used ? " used" : ""}` },
    el("div", { class: "frame" }, visual),
    el("figcaption", {},
      item.name,
      meta ? el("span", { class: "piece-meta", text: `${FORMALITY[item.formality] || ""} · ${WARMTH[item.warmth] || ""}` }) : null,
      !meta && item.credit ? el("span", { class: "credit-line", text: `Photo: ${item.credit}` }) : null,
    ),
  );
}

const secs = (ms) => `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;

function prettyDate(iso) {
  if (!iso) return "";
  const d = new Date(`${iso}T12:00:00`);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

function todayISO(offsetDays = 0) {
  const d = new Date(Date.now() + offsetDays * 86400000);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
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
          try { onEvent(JSON.parse(line.slice(6))); } catch { /* ignore a bad line */ }
        }
      }
    }
  }
}

async function errorOf(res) {
  try {
    const body = await res.json();
    return { text: body.error || "Something went wrong.", code: body.code || "error" };
  } catch {
    return { text: "Something went wrong. Please try again.", code: "error" };
  }
}

// ---------- demo mode ----------
function setDemoMode(on) {
  demoMode = on;
  $("#demo-banner").hidden = !on;
  const url = new URL(location.href);
  if (on) url.searchParams.set("demo", "1"); else url.searchParams.delete("demo");
  history.replaceState(null, "", url);
  updateWardrobeHint();
}

async function loadReplays() {
  try {
    replayList = (await (await fetch("/api/demo/replays")).json()).replays || [];
  } catch { replayList = []; }
}

function replayFor(venue, wardrobeName) {
  const v = (venue || "").toLowerCase();
  const matches = replayList.filter((r) => (r.request.venue || "").toLowerCase().includes(v) && v);
  return matches.find((r) => r.request.wardrobe === wardrobeName) || matches[0] || null;
}

// ---------- form helpers ----------
function selectedWardrobe() {
  return (document.querySelector('input[name="wardrobe"]:checked') || {}).value || "men";
}

function setWardrobe(name) {
  const radio = document.querySelector(`input[name="wardrobe"][value="${name}"]`);
  if (radio && !radio.checked) { radio.checked = true; loadWardrobe(); }
  updateWardrobeHint();
}

function updateWardrobeHint() {
  const w = selectedWardrobe();
  $("#wardrobe-hint").replaceChildren(
    demoMode ? "Demo replay: plays a recorded real run. " : "Using the ",
    demoMode ? "" : el("strong", { text: w === "women" ? "women's" : "men's" }),
    demoMode ? "" : " demo wardrobe.",
  );
}

function fillForm(d) {
  form.elements.venue.value = d.venue;
  form.elements.city.value = d.city;
  form.elements.date.value = demoMode && d.date ? d.date : todayISO();
  form.elements.start.value = d.start || "23:00";
  form.elements.end.value = d.end || "03:00";
  form.elements.outfit_text.value = d.outfit_text || "";
  clearPhoto();
  if (document.querySelector(`input[name="wardrobe"][value="${d.wardrobe}"]`)) setWardrobe(d.wardrobe);
  else if (!d.wardrobe) setWardrobe("men");
  hideFormError();
}

function showFormError(text, field) {
  formError.textContent = text;
  formError.hidden = false;
  form.querySelectorAll("[aria-invalid]").forEach((n) => n.removeAttribute("aria-invalid"));
  if (field && form.elements[field]) form.elements[field].setAttribute("aria-invalid", "true");
}
function hideFormError() {
  formError.hidden = true;
  form.querySelectorAll("[aria-invalid]").forEach((n) => n.removeAttribute("aria-invalid"));
}

function fieldFor(text) {
  const t = text.toLowerCase();
  if (t.includes("venue") || t.includes("city")) return form.elements.venue.value.trim() ? "city" : "venue";
  if (t.includes("time") || t.includes("same")) return "start";
  if (t.includes("date") || t.includes("past")) return "date";
  return null;
}

// ---------- research steps ----------
const MARK = `<svg class="step-mark" viewBox="0 0 16 16" aria-hidden="true">
  <circle cx="8" cy="8" r="7"/><path class="arc" d="M8 1 a7 7 0 0 1 7 7"/>
  <path class="tick" d="M4.6 8.3 L7 10.6 L11.6 5.6"/><path class="bang" d="M8 4.2 V9.2 M8 11.4 V11.6"/></svg>`;

const pending = new Map(); // tool -> <li>; steps run in parallel, so a "…" line is closed by ITS tool's done-line
let clockTimer = null;
let clockStart = 0;

function startClock() {
  clockStart = performance.now();
  clearInterval(clockTimer);
  clockTimer = setInterval(() => { clock.textContent = secs(performance.now() - clockStart); }, 100);
}
function stopClock() { clearInterval(clockTimer); clockTimer = null; }

function closeStep(li) { li.classList.remove("pending"); li.classList.add("done"); }

function addStep(ev) {
  const key = ev.tool || "_";
  if (ev.done || ev.warn) {
    if (pending.has(key)) { closeStep(pending.get(key)); pending.delete(key); }
  } else if (!ev.tool) {
    finishSteps(); // a general step starts a new phase
  }
  const state = ev.warn ? "warn" : ev.done ? "done" : "pending";
  const li = el("li", { class: `step ${state}` },
    svg(MARK),
    el("span", { class: "step-text", text: ev.text }),
    typeof ev.ms === "number" && ev.ms >= 50 ? el("span", { class: "step-time", text: secs(ev.ms) }) : el("span"),
  );
  progress.append(li);
  if (state === "pending") {
    if (pending.has(key)) closeStep(pending.get(key)); // same tool moved on to its next sub-step
    pending.set(key, li);
  }
}

function finishSteps() {
  for (const li of pending.values()) closeStep(li);
  pending.clear();
}

function timingLine(data) {
  const t = data.timing || {};
  const c = data.llm_calls || {};
  const parts = [];
  if (typeof t.total_ms === "number") parts.push(`${data.replay ? "The recorded run took" : "Done in"} ${secs(t.total_ms)}`);
  if (typeof data.tool_calls === "number") parts.push(`${data.tool_calls} research steps`);
  if (c.main !== undefined) parts.push(`${c.main} reasoning + ${c.fast} vision calls to Gemini`);
  return parts.join(" · ");
}

// ---------- notices: error, quota, limit, demo ----------
function showNotice({ title, text, actions = [] }) {
  notice.replaceChildren(
    el("h2", { text: title }),
    el("p", { text }),
    actions.length ? el("div", { class: "actions" }, actions) : null,
  );
  notice.hidden = false;
  notice.focus({ preventScroll: true });
  notice.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
}

function replayButton(label = "Watch a recorded run instead") {
  const b = el("button", { type: "button", class: "primary", text: label });
  b.addEventListener("click", () => {
    setDemoMode(true);
    const venue = form.elements.venue.value;
    const r = replayFor(venue, selectedWardrobe()) || replayList[0];
    if (r && !replayFor(venue, selectedWardrobe())) fillForm({ ...r.request });
    runCheck();
  });
  return b;
}

function handleError(text, code) {
  if (code === "quota" || code === "limit") {
    showNotice({
      title: code === "quota" ? "Live checks are paused for now" : "That was today's last live check",
      text: `${text} Recorded runs show exactly what the agent does, step by step, with its recorded timing.`,
      actions: replayList.length ? [replayButton()] : [],
    });
  } else if (code === "demo") {
    const actions = replayList.map((r) => {
      const b = el("button", { type: "button", text: r.title });
      b.addEventListener("click", () => { fillForm({ ...r.request }); runCheck(); });
      return b;
    });
    showNotice({ title: "No recording for this venue", text, actions });
  } else {
    const retry = el("button", { type: "button", text: "Try again" });
    retry.addEventListener("click", () => runCheck());
    showNotice({ title: "This check did not finish", text, actions: [retry] });
  }
}

// ---------- the check ----------
function setBusy(on) {
  running = on;
  submitBtn.disabled = on;
  submitBtn.classList.toggle("busy", on);
  submitBtn.querySelector(".btn-label").textContent = on ? (demoMode ? "Replaying…" : "Researching…") : "Check my outfit";
  document.querySelectorAll(".try").forEach((b) => { b.disabled = on; });
}

function validate(fd) {
  if (!String(fd.get("venue") || "").trim()) return ["Please give the venue name.", "venue"];
  if (!String(fd.get("city") || "").trim()) return ["Please give the city.", "city"];
  if (!fd.get("date")) return ["Please pick a date.", "date"];
  if (demoMode) return null;
  const photo = fd.get("photo");
  if ((!photo || !photo.size) && !String(fd.get("outfit_text") || "").trim()) {
    return ["Please add a photo of your outfit, or describe it in a few words.", "outfit_text"];
  }
  if (photo && photo.size > 8 * 1024 * 1024) return ["The photo is too big. Please use a photo under 8 MB.", null];
  if (fd.get("start") && fd.get("start") === fd.get("end")) return ["The start and end time are the same.", "end"];
  return null;
}

async function runCheck() {
  if (running) return;
  const fd = new FormData(form);
  const problem = validate(fd);
  if (problem) { showFormError(...problem); return; }
  hideFormError();

  lastRequest = { venue: fd.get("venue"), city: fd.get("city"), date: fd.get("date"),
    start: fd.get("start"), end: fd.get("end"), wardrobe: selectedWardrobe() };
  progress.replaceChildren();
  pending.clear();
  notice.hidden = true;
  resultEl.hidden = true;
  resultEl.classList.remove("reveal");
  chat.hidden = true;
  chatLog.replaceChildren();
  sessionId = null;
  research.hidden = false;
  clock.textContent = "";
  setBusy(true);
  research.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });

  let body = fd;
  let url = "/api/check";
  if (demoMode) {
    const r = replayFor(lastRequest.venue, lastRequest.wardrobe);
    body = new FormData();
    body.set("replay", r ? r.id : "");
    body.set("venue", lastRequest.venue);
    body.set("wardrobe", lastRequest.wardrobe);
    url = "/api/demo/check";
    if (r) {
      Object.assign(lastRequest, r.request);
      for (const k of ["venue", "city", "date"]) if (r.request[k]) form.elements[k].value = r.request[k];
      if (r.request.start) form.elements.start.value = r.request.start;
      if (r.request.end) form.elements.end.value = r.request.end;
    }
  }

  startClock();
  let gotResult = false;
  try {
    const res = await fetch(url, { method: "POST", body });
    if (!res.ok) {
      const err = await errorOf(res);
      research.hidden = true;
      if (err.code === "input") showFormError(err.text, fieldFor(err.text));
      else handleError(err.text, err.code);
      return;
    }
    await streamEvents(res, (ev) => {
      if (ev.type === "step") addStep(ev);
      else if (ev.type === "result") {
        gotResult = true;
        finishSteps();
        stopClock();
        sessionId = ev.data.session_id;
        progress.append(el("li", { class: "step summary", text: timingLine(ev.data) }));
        try {
          renderResult(ev.data);
          setupChat(ev.data);
        } catch (err) {
          console.error(err);
          resultEl.hidden = true;
          handleError("The answer arrived, but part of it could not be shown. Please try again.", "error");
        }
      } else if (ev.type === "error") {
        finishSteps();
        handleError(ev.text, ev.code);
      }
    });
    if (!gotResult && notice.hidden) handleError("The connection closed before the answer arrived. Please try again.", "error");
  } catch {
    handleError("Lost the connection. Please check your internet and try again.", "error");
  } finally {
    finishSteps();
    stopClock();
    setBusy(false);
  }
}

form.addEventListener("submit", (event) => { event.preventDefault(); runCheck(); });
form.addEventListener("input", (e) => { if (e.target.getAttribute("aria-invalid")) hideFormError(); });

// ---------- result ----------
function countUp(node, target) {
  if (reduceMotion) { node.textContent = target; return; }
  const t0 = performance.now();
  const dur = 900;
  const tick = (now) => {
    const p = Math.min(1, (now - t0) / dur);
    node.textContent = Math.round(target * (1 - Math.pow(1 - p, 3)));
    if (p < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

const CONF_TEXT = { high: "High confidence", medium: "Medium confidence", low: "Low confidence" };

function replayTag(data) {
  if (!data.replay) return null;
  const id = (data.session_id || "").replace(/^demo:/, "");
  const r = replayList.find((x) => x.id === id);
  const when = r && r.recorded_at ? new Date(r.recorded_at).toLocaleString("en-GB",
    { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
  return el("p", { class: "replay-tag" },
    el("strong", { text: "Demo replay" }),
    el("span", { text: `A recorded real run${when ? ` from ${when}` : ""}, played back with its recorded steps (long waits shortened). No live AI call.` }),
  );
}

function renderResult(data) {
  const raw = data.answer || {};
  const a = {
    ...raw,
    fit_score: Number.isFinite(raw.fit_score) ? raw.fit_score : 0,
    main_change: raw.main_change || { change: "", why: "" },
    alternatives: (raw.alternatives || []).map((x) => ({ ...x, wardrobe_item_ids: x.wardrobe_item_ids || [] })),
    weather: raw.weather || { summary: "", bring: "" },
    reasons: raw.reasons || [],
    evidence: raw.evidence || [],
  };
  data = { ...data, answer: a };
  const items = { ...wardrobe, ...(data.items || {}) };
  const req = lastRequest || {};
  const venue = data.venue;
  const profile = data.profile || {};

  const scoreNum = el("span", { class: "score-num", text: "0" });
  const gaugeFill = el("span");
  gaugeFill.style.setProperty("--fit", Math.max(0, Math.min(100, a.fit_score)) / 100);
  const score = el("div", { class: "score", role: "img", "aria-label": `Venue fit ${a.fit_score} out of 100` },
    scoreNum, el("span", { class: "score-of", text: "out of 100 · venue fit" }), el("div", { class: "gauge" }, gaugeFill));

  const evidenceBadge = profile.photos_used
    ? el("span", { class: "badge plain", text: `${profile.photos_with_people ?? 0} of ${profile.photos_used} photos show guests` })
    : data.baseline_used ? el("span", { class: "badge plain", text: "General knowledge" }) : null;

  const metaBits = [venue ? venue.name : `${req.venue || ""} (not found on Google Maps)`];
  if (req.date) metaBits.push(`${prettyDate(req.date)}, ${req.start}–${req.end}`);
  const warnings = [];
  if (data.venue_mismatch) {
    warnings.push(`The place found is about ${Math.round(data.venue_mismatch.km)} km from ${data.venue_mismatch.city}. If it is not the right one, check the venue name.`);
  }
  (data.notes || []).forEach((n) => warnings.push(n));

  const head = el("header", { class: "verdict-head" },
    score,
    el("div", {},
      el("h2", { class: "verdict-title", id: "verdict-title", text: a.verdict }),
      el("p", { class: "verdict-meta", text: metaBits.join(" · ") }),
      el("div", { class: "badges" },
        el("span", { class: `badge conf-${a.confidence}`, text: CONF_TEXT[a.confidence] || a.confidence }),
        evidenceBadge),
      warnings.map((w) => el("p", { class: "warn-line", text: w })),
    ),
  );

  const crowdText = profile.crowd ? profile.crowd.summary
    : data.baseline_used ? "Too few guests in the venue photos, so this is based on general knowledge of places like this." : null;
  const crowd = crowdText ? el("figure", { class: "crowd-quote" },
    el("blockquote", { text: crowdText }),
    el("figcaption", { text: profile.crowd ? `The crowd at ${venue ? venue.name : "this venue"}, from its photos` : "Typical style (general knowledge)" }),
  ) : null;

  const mainItem = items[a.main_change.wardrobe_item_id];
  const main = el("section", { class: "block" },
    el("h3", { class: "block-title", text: "The one change" }),
    el("div", { class: "look" },
      mainItem ? piece(mainItem) : null,
      el("div", { class: "look-text" },
        el("p", { class: "change", text: a.main_change.change }),
        el("p", { class: "why", text: a.main_change.why }),
      ),
    ),
  );
  if (!mainItem) main.querySelector(".look").style.gridTemplateColumns = "1fr";

  const alts = a.alternatives.length ? el("section", { class: "block" },
    el("h3", { class: "block-title", text: "Or try" }),
    el("ol", { class: "alts" }, a.alternatives.map((alt) => el("li", { class: "alt" },
      alt.wardrobe_item_ids.length ? el("div", { class: "alt-pieces" }, alt.wardrobe_item_ids.map((id) => piece(items[id]))) : null,
      el("p", { class: "alt-title", text: alt.title }),
      el("p", { class: "alt-why", text: alt.why }),
    ))),
  ) : null;

  const w = data.weather;
  let hours = null;
  if (w && w.available && w.hours && w.hours.length) {
    hours = el("ol", { class: "hours", "aria-label": "Feels-like temperature per hour" }, w.hours.map((h) => {
      const coldest = h.time === w.coldest_time;
      const temp = typeof h.feels_like_c === "number" ? `${Math.round(h.feels_like_c)}°` : "–";
      return el("li", { class: coldest ? "coldest" : "" },
        el("span", { class: "h-time", text: (h.time || "").slice(11, 16) }),
        el("span", { class: "h-temp", text: temp }),
        el("span", { class: "h-rain", text: h.rain_probability ? `${Math.round(h.rain_probability)}% rain` : "dry" }),
        el("span", { class: "h-note", text: coldest ? "coldest" : "" }),
      );
    }));
  }
  const weather = el("section", { class: "block" },
    el("h3", { class: "block-title", text: "Tonight's weather" }),
    el("p", { class: "weather-summary", text: a.weather.summary }),
    hours,
    hours ? el("p", { class: "hours-legend", text: "Feels-like temperature for each hour you are out; the darkest one is the coldest." }) : null,
    a.weather.bring ? el("p", { class: "bring" }, el("strong", { text: "Bring: " }), a.weather.bring) : null,
  );

  const reasons = el("section", { class: "block" },
    el("h3", { class: "block-title", text: "Why this score" }),
    el("ul", { class: "reasons" }, a.reasons.map((r) => el("li", { text: r }))),
  );

  const fit = a.fit_notes ? el("section", { class: "block" },
    el("h3", { class: "block-title", text: "Fit" }), el("p", { class: "fit-notes", text: a.fit_notes })) : null;

  const evidence = el("section", { class: "block" },
    el("h3", { class: "block-title", text: "What this is based on" }),
    el("ul", { class: "evidence-list" }, a.evidence.map((e) => el("li", { text: e }))),
  );

  const anyPhoto = Object.values(items).some((i) => i && i.image);
  const credits = [data.places_used ? "Venue data from Google Maps" : null, w && w.available ? "Weather from Open-Meteo" : null,
    anyPhoto ? "Wardrobe photos from Pixabay" : null].filter(Boolean).join(" · ");
  const colophon = el("footer", { class: "colophon" },
    el("span", { text: credits }), el("span", { class: "timing", text: timingLine(data) }));

  resultEl.replaceChildren(...[replayTag(data), head, crowd, main, alts, weather, reasons, fit, evidence, colophon].filter(Boolean));
  resultEl.hidden = false;
  void resultEl.offsetWidth; // restart the entrance
  resultEl.classList.add("reveal");
  countUp(scoreNum, a.fit_score);
  markUsed(data);
  remember(data, items);
  const next = nextDemo(req.venue);
  if (next) resultEl.append(next);
  renderCompare();
  resultEl.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  resultEl.focus({ preventScroll: true });
}

// ---------- same outfit, two rooms ----------
function outfitOf(req) {
  return (form.elements.outfit_text.value || "").trim().toLowerCase() || (req && req.outfit_text) || "";
}

function remember(data, items) {
  const a = data.answer;
  const req = lastRequest || {};
  const w = data.weather;
  const coldest = w && w.available && (w.hours || []).find((h) => h.time === w.coldest_time);
  const entry = {
    venue: data.venue ? data.venue.name : req.venue, city: req.city, score: a.fit_score, verdict: a.verdict,
    change: a.main_change.change, item: items[a.main_change.wardrobe_item_id] || null, confidence: a.confidence,
    crowd: data.profile && data.profile.crowd ? data.profile.crowd.formality : null,
    cold: coldest && typeof coldest.feels_like_c === "number" ? `${Math.round(coldest.feels_like_c)}° at ${(coldest.time || "").slice(11, 16)}` : null,
    outfit: outfitOf(req), replay: !!data.replay,
  };
  const i = pastChecks.findIndex((h) => h.venue === entry.venue);
  if (i >= 0) pastChecks.splice(i, 1);
  pastChecks.unshift(entry);
  pastChecks.length = Math.min(pastChecks.length, 2);
}

function nextDemo(venue) {
  const v = (venue || "").toLowerCase();
  const here = Object.entries(DEMOS).find(([, d]) => v && d.venue.toLowerCase().includes(v.split(" ")[0]));
  if (!here || pastChecks.length > 1) return null;
  const [, other] = Object.entries(DEMOS).find(([k]) => k !== here[0]);
  const b = el("button", { type: "button", class: "next-demo" },
    el("span", { class: "try-kicker", text: "Next" }), `Same outfit at ${other.venue.replace(" Thessaloniki", "")}, ${other.city}`);
  b.addEventListener("click", () => {
    const r = replayFor(other.venue, other.wardrobe);
    fillForm(demoMode && r ? { ...other, ...r.request } : { ...other, outfit_text: form.elements.outfit_text.value || other.outfit_text });
    runCheck();
  });
  return el("p", { class: "next-row" }, b);
}

function renderCompare() {
  const box = $("#compare");
  if (pastChecks.length < 2) { box.hidden = true; return; }
  const sameOutfit = pastChecks[0].outfit && pastChecks[0].outfit === pastChecks[1].outfit;
  const cols = [...pastChecks].reverse().map((h) => el("article", { class: "cmp" },
    el("p", { class: "cmp-venue" }, el("span", { text: h.venue }), el("span", { class: "cmp-city", text: h.city || "" })),
    el("p", { class: "cmp-score" }, el("span", { class: "cmp-num", text: String(h.score) }), el("span", { class: "cmp-of", text: "/ 100" })),
    el("div", { class: "gauge" }, (() => { const s = el("span"); s.style.setProperty("--fit", h.score / 100); return s; })()),
    el("p", { class: "cmp-verdict", text: h.verdict }),
    el("dl", { class: "cmp-facts" },
      h.crowd ? [el("dt", { text: "Crowd" }), el("dd", { text: `${FORMALITY[h.crowd] || h.crowd} (${h.crowd}/5)` })] : null,
      h.cold ? [el("dt", { text: "Coldest" }), el("dd", { text: `feels like ${h.cold}` })] : null,
      [el("dt", { text: "Confidence" }), el("dd", { text: h.confidence })],
    ),
    el("div", { class: "cmp-change" },
      h.item ? piece(h.item) : null,
      el("p", {}, el("span", { class: "cmp-label", text: "The one change" }), h.change)),
  ));
  box.replaceChildren(
    el("h2", { class: "section-title", id: "compare-title", text: sameOutfit ? "Same outfit, two rooms" : "Your last two checks" }),
    sameOutfit ? el("p", { class: "cmp-outfit", text: `“${pastChecks[0].outfit}”` }) : null,
    el("div", { class: "cmp-grid" }, cols),
  );
  box.hidden = false;
}

function markUsed(data) {
  const a = data.answer;
  const used = new Set([a.main_change.wardrobe_item_id, ...a.alternatives.flatMap((x) => x.wardrobe_item_ids || [])]);
  document.querySelectorAll("#wardrobe-list [data-id]").forEach((n) => n.classList.toggle("used", used.has(n.dataset.id)));
}

// ---------- follow-up chat ----------
async function setupChat(data) {
  chat.hidden = false;
  if (data.replay && !replayList.length) await loadReplays();
  const box = $("#chat-suggestions");
  let questions = [];
  if (data.replay) {
    const r = replayList.find((x) => `demo:${x.id}` === data.session_id);
    questions = r ? r.questions : [];
  } else {
    const items = { ...wardrobe, ...(data.items || {}) };
    const alt = ((data.answer || {}).alternatives || []).find((x) => (x.wardrobe_item_ids || []).length);
    const altItem = alt && items[alt.wardrobe_item_ids[0]];
    if (altItem) questions.push(`What if I wear the ${altItem.name.toLowerCase()} instead?`);
    questions.push("Is it OK if I skip the change?");
  }
  box.replaceChildren(...questions.slice(0, 3).map((q) => {
    const b = el("button", { type: "button", class: "chip", text: q });
    b.addEventListener("click", () => { $("#chat-input").value = q; chatForm.requestSubmit(); });
    return b;
  }));
}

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
  const demo = sessionId.startsWith("demo:");
  try {
    const res = await fetch(demo ? "/api/demo/chat" : "/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message }),
    });
    if (!res.ok) { thinking.textContent = (await errorOf(res)).text; return; }
    await streamEvents(res, (ev) => {
      if (ev.type === "step") thinking.textContent = ev.text;
      else if (ev.type === "reply") {
        const d = ev.data;
        const its = Object.values(d.items || {});
        thinking.replaceChildren(
          el("span", { text: d.reply }),
          d.updated_fit_score !== null && d.updated_fit_score !== undefined
            ? el("span", { class: "new-score", text: `New venue fit: ${d.updated_fit_score} / 100` }) : null,
          its.length ? el("span", { class: "alt-pieces" }, its.map((it) => piece(it))) : null,
          d.timing ? el("span", { class: "reply-meta", text: `${d.replay ? "Recorded answer, took" : "Answered in"} ${secs(d.timing.total_ms)}` }) : null,
        );
      } else if (ev.type === "error") {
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

// ---------- wardrobe rail ----------
const GROUPS = [
  ["outerwear", "Outerwear"], ["top", "Tops"], ["dress", "Dresses"], ["bottom", "Trousers & skirts"],
  ["shoes", "Shoes"], ["accessory", "Accessories"],
];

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
        el("ul", {}, group.map((item) => {
          const li = el("li", { "data-id": item.id }, piece(item, { meta: true }));
          if (item.credit) li.title = `Photo: ${item.credit}`;
          return li;
        })))];
    }));
  } catch {
    $("#wardrobe-count").textContent = "Could not load the wardrobe.";
  } finally {
    list.removeAttribute("aria-busy");
  }
}

document.querySelectorAll('input[name="wardrobe"]').forEach((r) => r.addEventListener("change", () => {
  try { localStorage.setItem("dressme-wardrobe", r.value); } catch { /* private mode */ }
  loadWardrobe();
  updateWardrobeHint();
}));

// ---------- photo input ----------
const photoInput = form.elements.photo;
const preview = $("#photo-preview");
const drop = $("#drop");

function showPhoto(file) {
  if (preview.src) URL.revokeObjectURL(preview.src);
  if (file) {
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
    $(".drop-title").textContent = file.name.length > 40 ? `${file.name.slice(0, 37)}…` : file.name;
    $("#photo-clear").hidden = false;
  } else {
    preview.hidden = true;
    preview.removeAttribute("src");
    $(".drop-title").textContent = "Add a photo";
    $("#photo-clear").hidden = true;
  }
}
function clearPhoto() { photoInput.value = ""; showPhoto(null); }

photoInput.addEventListener("change", () => { showPhoto(photoInput.files[0]); hideFormError(); });
$("#photo-clear").addEventListener("click", clearPhoto);
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("dragging"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("dragging")));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  const file = e.dataTransfer.files[0];
  if (!file) return;
  const dt = new DataTransfer();
  dt.items.add(file);
  photoInput.files = dt.files;
  showPhoto(file);
});

// ---------- demo buttons ----------
document.querySelectorAll(".try").forEach((b) => b.addEventListener("click", () => {
  const d = DEMOS[b.dataset.demo];
  const r = replayFor(d.venue, d.wardrobe);
  fillForm(demoMode && r ? { ...d, ...r.request } : d);
  if (demoMode) { runCheck(); return; }
  document.querySelector("#form-title").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  submitBtn.focus({ preventScroll: true });
}));

$("#demo-exit").addEventListener("click", (e) => { e.preventDefault(); setDemoMode(false); });

// ---------- start ----------
async function checkHealth() {
  const status = $("#status");
  try {
    const data = await (await fetch("/api/health")).json();
    status.textContent = data.status === "ok" ? "Service is up" : "Service has a problem";
  } catch {
    status.textContent = "Service is not reachable";
  }
}

try {
  const saved = localStorage.getItem("dressme-wardrobe");
  const radio = saved && document.querySelector(`input[name="wardrobe"][value="${saved}"]`);
  if (radio) radio.checked = true;
} catch { /* private mode */ }

form.elements.date.value = todayISO();
form.elements.date.min = todayISO(-1);
form.elements.date.max = todayISO(365);
setDemoMode(demoMode);
loadWardrobe();
loadReplays();
checkHealth();
