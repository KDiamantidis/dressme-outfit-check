"""Build docs/submission/slides.html from slides_template.html: one self-contained file (fonts, photos,
screenshots inlined) with the numbers taken from the recorded real runs in data/replays/.

    python scripts/build_slides.py --live-url https://... --repo-url https://github.com/...

Then screenshot each .slide (1920x1080) to docs/submission/slides/NN.png and run with --pdf to make slides.pdf.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "docs" / "submission" / "slides_template.html"
OUT = ROOT / "docs" / "submission" / "slides.html"
MIME = {".woff2": "font/woff2", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
TODO = "[after the real run]"


def data_uri(rel: str) -> str | None:
    path = ROOT / rel
    if not path.is_file():
        return None
    return f"data:{MIME.get(path.suffix.lower(), 'application/octet-stream')};base64," + base64.b64encode(path.read_bytes()).decode()


def replay_result(replay_id: str) -> dict | None:
    path = ROOT / "data" / "replays" / f"{replay_id}.json"
    if not path.is_file():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    res = next((x["event"]["data"] for x in d.get("events", []) if x.get("event", {}).get("type") == "result"), None)
    if res is not None:
        res["_recorded_at"] = d.get("recorded_at", "")
    return res


def numbers(ww: dict | None, vog: dict | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, res in (("ww", ww), ("vog", vog)):
        a = (res or {}).get("answer") or {}
        w = (res or {}).get("weather") or {}
        p = (res or {}).get("profile") or {}
        out[f"{key}.score"] = str(a["fit_score"]) if "fit_score" in a else "–"
        out[f"{key}.verdict"] = a.get("verdict") or TODO
        out[f"{key}.change"] = (a.get("main_change") or {}).get("change") or TODO
        out[f"{key}.cold"] = (f"{round(w['min_feels_like_c'])}°C at {w['coldest_time'][11:16]}"
                              if w.get("available") and w.get("min_feels_like_c") is not None else TODO)
        t = (res or {}).get("travel") or {}
        out[f"{key}.trip"] = t["line"] if t.get("available") and t.get("line") else f"Coldest: feels like {out[f'{key}.cold']}"
        out[f"{key}.evidence"] = (f"{p.get('photos_with_people', 0)} of {p['photos_used']} venue photos show guests"
                                  if p.get("photos_used") else TODO)
    out["cmp.summary"] = compare_summary(ww, vog)
    times = [r["timing"]["total_ms"] / 1000 for r in (ww, vog) if r and (r.get("timing") or {}).get("total_ms")]
    out["seconds"] = f"{statistics.median(times):.0f} s" if times else "–"
    dates = sorted({r["_recorded_at"][:10] for r in (ww, vog) if r and r.get("_recorded_at")})
    out["recorded"] = ", ".join(dates) or TODO
    return out


def compare_summary(a: dict | None, b: dict | None) -> str:
    """The page's one line on top of "Which place fits your outfit better?" (same rule as static/app.js)."""
    def entry(res: dict | None) -> tuple[str, int, str] | None:
        if not res:
            return None
        ans = res.get("answer") or {}
        name = (res.get("venue") or {}).get("name") or ""
        city = ((res.get("venue") or {}).get("address") or "")
        for c in ("Thessaloniki", "Trondheim", "Oslo"):  # "VOG CLUB Thessaloniki" reads as "VOG CLUB"
            if name.endswith(" " + c) and c in city:
                name = name[: -len(c) - 1]
        return name, int(ans.get("fit_score", 0)), (ans.get("main_change") or {}).get("change", "")
    ea, eb = entry(a), entry(b)
    if not ea or not eb:
        return TODO
    win, lose = (ea, eb) if ea[1] >= eb[1] else (eb, ea)
    line = (f"Your outfit fits {ea[0]} and {eb[0]} about the same." if abs(ea[1] - eb[1]) < 5
            else f"Your outfit fits {win[0]} better.")
    if lose[2]:
        line += f" For {lose[0]}, {lose[2][0].lower()}{lose[2][1:].rstrip('. ')}."
    return line


def test_count() -> str:
    try:
        res = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT, capture_output=True,
                             text=True, timeout=180)
        m = re.search(r"(\d+) tests? collected", res.stdout)
        return m.group(1) if m else "–"
    except Exception:  # noqa: BLE001 - the deck still builds
        return "–"


def build(live_url: str, repo_url: str, ww_id: str, vog_id: str, seconds: str | None = None) -> str:
    tpl = TEMPLATE.read_text(encoding="utf-8")
    values = numbers(replay_result(ww_id), replay_result(vog_id))
    values.update({"tests": test_count(), "live_url": live_url, "repo_url": repo_url})
    if seconds:
        values["seconds"] = seconds

    def asset(m: re.Match) -> str:
        kind, rel = m.group(1), m.group(2)
        uri = data_uri(rel)
        if kind == "shot":
            if not uri:
                return f'<div class="missing" style="height:100%">Screenshot after the real run: {html.escape(Path(rel).name)}</div>'
            return f'<img src="{uri}" alt="">'
        return uri or ""

    tpl = re.sub(r"\{\{(font|img|shot):([^}]+)\}\}", asset, tpl)
    tpl = re.sub(r"\{\{([a-z_.]+)\}\}", lambda m: html.escape(values.get(m.group(1), TODO)), tpl)
    return tpl.replace("<!-- Template. Build with:", "<!-- Built file (do not edit). Source: slides_template.html, built with:")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live-url", default="[live URL]")
    ap.add_argument("--repo-url", default="[GitHub URL]")
    ap.add_argument("--ww", default="work-work-walk")
    ap.add_argument("--vog", default="vog-club-men")  # same wardrobe as the Work-Work run, like the page's comparison
    ap.add_argument("--seconds", help="override the check time shown (e.g. '5 s' from a normal-load run)")
    ap.add_argument("--pdf", action="store_true", help="only combine docs/submission/slides/*.png into slides.pdf")
    args = ap.parse_args()
    if args.pdf:
        from PIL import Image
        pngs = sorted((OUT.parent / "slides").glob("*.png"))
        if not pngs:
            sys.exit("no slide PNGs yet: render slides.html first (one screenshot per .slide, 1920x1080)")
        pages = [Image.open(p).convert("RGB") for p in pngs]
        pdf = OUT.with_suffix(".pdf")
        pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=144)
        print(f"wrote {pdf.relative_to(ROOT)} ({len(pages)} pages, {pdf.stat().st_size // 1024} KB)")
        return
    OUT.write_text(build(args.live_url, args.repo_url, args.ww, args.vog, args.seconds), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
