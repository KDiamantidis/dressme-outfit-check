// dressme — /about: shows the numbers of the last check made in this browser (saved by app.js).
(() => {
  let s = null;
  try { s = JSON.parse(localStorage.getItem("dressme-last-stats") || "null"); } catch { s = null; }
  if (!s || typeof s !== "object") return;
  const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const cells = [];
  const ms = num(s.total_ms);
  if (ms !== null) cells.push([`${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`, s.replay ? "recorded run time" : "total time"]);
  if (num(s.tool_calls)) cells.push([String(s.tool_calls), "research steps"]);
  if (num(s.photos_used)) cells.push([String(s.photos_used), `venue photos looked at${num(s.photos_with_people) !== null ? ` (${s.photos_with_people} with guests)` : ""}`]);
  if (num(s.reviews_checked)) cells.push([String(s.reviews_checked), "reviews read"]);
  if (num(s.main) !== null) cells.push([String((num(s.fast) || 0) + s.main), `AI calls (${num(s.fast) || 0} vision, ${s.main} reasoning)`]);
  if (s.place) cells.push([s.from_cache ? "Cached" : "Fresh", s.from_cache ? "venue research (kept 7 days)" : "venue research, done for this check"]);
  if (!cells.length) return;
  const dl = document.getElementById("hood");
  for (const [v, k] of cells) {
    const div = document.createElement("div");
    const dt = document.createElement("dt");
    const dd = document.createElement("dd");
    dt.textContent = k;
    dd.textContent = v;
    div.append(dt, dd);
    dl.append(div);
  }
  dl.hidden = false;
  const venue = typeof s.venue === "string" ? s.venue.slice(0, 80) : "";
  document.getElementById("hood-intro").textContent =
    `Your last check${venue ? `, ${venue}` : ""}${s.replay ? " (a recorded demo run)" : ""}:`;
})();
