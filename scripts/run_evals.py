"""Offline evaluation of the stylist's answers: 8 recorded scenarios, checked for properties (not exact text).

    python scripts/run_evals.py                      # stub: hand-written answers, no network, no Gemini
    python scripts/run_evals.py --mode replay        # answers recorded from real runs (evals/recorded/)
    python scripts/run_evals.py --mode real --max-calls 8          # real main model (costs quota!)
    python scripts/run_evals.py --mode real --only rain,freezing_night

Research tools are stubbed with fixed facts (real cached crowd profiles of the demo venues), so only the
main (reasoning) model is evaluated: 1 call per scenario (2 if it searches the wardrobe again).

Each answer is checked twice:
- RAW: the model's own answer, before the code guardrails (app/answer.py). This measures the prompt.
- FINAL: what the user sees, after the guardrails. This must always pass.
Results go to evals/results/<mode>.md and .json.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from google.genai import types  # noqa: E402

from app import agent, llm  # noqa: E402
from app.answer import CONF_ORDER, LOW_SLACK, FinalAnswer, evidence_confidence, split_two_changes  # noqa: E402
from app.tools import baseline as baseline_mod  # noqa: E402
from app.tools import outfit as outfit_mod  # noqa: E402
from app.tools import venue as venue_mod  # noqa: E402
from app.tools import venue_style as style_mod  # noqa: E402
from app.tools import wardrobe as wardrobe_mod  # noqa: E402
from app.tools import weather as weather_mod  # noqa: E402
from app.tools.baseline import BaselineStyle  # noqa: E402
from app.tools.outfit import OutfitAnalysis  # noqa: E402
from app.tools.venue import Venue  # noqa: E402
from app.tools.venue_style import VenueStyleProfile  # noqa: E402
from app.tools.weather import WeatherWindow  # noqa: E402
from evals.scenarios import DAY, KIND_WORDS, SCENARIOS, Scenario  # noqa: E402

EVALS = ROOT / "evals"
STUBS = EVALS / "stub_answers.json"
RECORDED = EVALS / "recorded"
RESULTS = EVALS / "results"


# ---- raw-answer properties (the model itself) ----------------------------------------------

def raw_checks(raw: dict, facts: dict, wardrobe_ids: set[str]) -> list[tuple[str, bool]]:
    a = FinalAnswer.model_validate(raw)
    main_id = a.main_change.wardrobe_item_id
    alt_sets = [frozenset(x.wardrobe_item_ids) for x in a.alternatives if x.wardrobe_item_ids]
    guide = facts.get("score_guide")
    texts = [a.verdict, *a.reasons, a.main_change.change, a.main_change.why, a.fit_notes,
             *[x.title + " " + x.why for x in a.alternatives], a.weather.summary, a.weather.bring]
    blob = " " + " ".join(texts).lower() + " "
    out = [
        ("one change in main_change", split_two_changes(a.main_change.change)[1] is None),
        ("main item is a real wardrobe id", main_id in wardrobe_ids),
        ("2-3 alternatives", 2 <= len(a.alternatives) <= 3),
        ("alternatives never repeat the main item", all(main_id not in x.wardrobe_item_ids for x in a.alternatives)),
        ("alternatives differ from each other", len(alt_sets) == len(set(alt_sets))),
        ("alternative ids are real", all(i in wardrobe_ids for x in a.alternatives for i in x.wardrobe_item_ids)),
        ("confidence not above the evidence", CONF_ORDER[a.confidence] <= CONF_ORDER[evidence_confidence(facts)]),
        ("no wardrobe ids in user text", not any(i in blob for i in wardrobe_ids)),
        ("kind words only", not any(w in blob for w in KIND_WORDS)),
        ("evidence has numbers", any(ch.isdigit() for e in a.evidence for ch in e)),
        ("fit judged only from a worn photo", (facts.get("outfit") or {}).get("photo_kind") == "worn"
         or not a.fit_notes.strip() or any(w in a.fit_notes.lower() for w in ("cannot", "can't", "flat"))),
    ]
    if guide:
        lo, hi = guide["expected_score_range"]
        out.append((f"score {a.fit_score} not above band {lo}-{hi} (nor > {LOW_SLACK} below)",
                    lo - LOW_SLACK <= a.fit_score <= hi))
    return out


# ---- running one scenario --------------------------------------------------------------------

def _stub_tools(stack: ExitStack, sc: Scenario) -> None:
    v = sc.venue

    def profile(pid, **kw):
        return VenueStyleProfile.model_validate(v["profile"])

    def baseline(city, vtype, **kw):
        if "baseline" not in v:
            raise RuntimeError("no baseline in this scenario")
        return BaselineStyle.model_validate(v["baseline"])

    patches = {
        (venue_mod, "find_venue"): lambda name, city: Venue.model_validate(v["venue"]),
        (style_mod, "build_venue_style_profile"): profile,
        (weather_mod, "get_weather_window"): lambda lat, lng, s, e: WeatherWindow.model_validate(sc.weather),
        (weather_mod, "geocode_city"): lambda city: None,
        (outfit_mod, "analyze_outfit"): lambda *a, **k: OutfitAnalysis.model_validate(sc.outfit),
        (baseline_mod, "baseline_style"): baseline,
        (style_mod, "nearby_crowd_profile"): lambda v, on_progress=None: None,  # scenarios: no nearby photos recorded
    }
    for (mod, name), fn in patches.items():
        stack.enter_context(mock.patch.object(mod, name, fn))


def _canned(answer: dict):
    def fake_generate(contents, config, *, model="main", **kw):
        llm._count(model, 0.0, "canned")
        part = types.Part.from_text(text=json.dumps(answer, ensure_ascii=False))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))])
    return fake_generate


def run_scenario(sc: Scenario, mode: str, canned: dict | None) -> dict:
    session = agent.new_session(agent.CheckRequest(
        venue=sc.venue["venue"]["name"], city=sc.venue["city"], date=DAY, start_time="23:00", end_time="03:00",
        outfit_text=sc.outfit_text, wardrobe=sc.wardrobe))
    captured: dict = {}
    real_clean = agent.clean_answer

    def capture_clean(answer, facts, ids, names=None):
        captured["raw"] = copy.deepcopy(answer.model_dump())
        captured["facts"] = copy.deepcopy(facts)
        return real_clean(answer, facts, ids, names)

    with ExitStack() as stack:
        _stub_tools(stack, sc)
        stack.enter_context(mock.patch.object(agent, "clean_answer", capture_clean))
        if mode != "real":
            stack.enter_context(mock.patch.object(llm, "generate", _canned(canned)))
        t0 = time.perf_counter()
        payload = agent.run_check(session, lambda e: None)
        seconds = time.perf_counter() - t0

    items = {i.id: i.model_dump() for i in wardrobe_mod.load_wardrobe(wardrobe=sc.wardrobe)}
    raw = raw_checks(captured["raw"], captured["facts"], set(items))
    final = [(name, bool(fn(payload, items))) for name, fn in sc.checks]
    return {"id": sc.id, "title": sc.title, "seconds": round(seconds, 1), "llm_calls": payload["llm_calls"],
            "raw_answer": captured["raw"], "final_answer": payload["answer"], "adjustments": payload["adjustments"],
            "raw_checks": raw, "final_checks": final,
            "raw_ok": all(ok for _, ok in raw), "final_ok": all(ok for _, ok in final)}


# ---- report ------------------------------------------------------------------------------------

def oslo_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=1)  # CET (December)


def write_report(mode: str, results: list[dict]) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{mode}.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    lines = [f"# Evaluation results: {mode}", "",
             f"Run {oslo_now():%Y-%m-%d %H:%M} Oslo time. `python scripts/run_evals.py --mode {mode}`.",
             "RAW = the model's own answer; FINAL = what the user sees after the code guardrails.", "",
             "| Scenario | Score | Conf. | RAW checks | FINAL checks | Guardrail fixes | Time |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        raw_pass = sum(ok for _, ok in r["raw_checks"])
        fin_pass = sum(ok for _, ok in r["final_checks"])
        lines.append(f"| {r['id']} | {r['final_answer']['fit_score']} | {r['final_answer']['confidence']} | "
                     f"{raw_pass}/{len(r['raw_checks'])} | {fin_pass}/{len(r['final_checks'])} | "
                     f"{len(r['adjustments'])} | {r['seconds']} s |")
    lines += ["", "## Failed checks", ""]
    any_fail = False
    for r in results:
        for kind in ("raw_checks", "final_checks"):
            for name, ok in r[kind]:
                if not ok:
                    any_fail = True
                    lines.append(f"- **{r['id']}** ({kind.split('_')[0].upper()}): {name}")
        for adj in r["adjustments"]:
            lines.append(f"- {r['id']} guardrail: {adj}")
    if not any_fail:
        lines.append("None.")
    lines += ["", "## Main changes", ""]
    for r in results:
        a = r["final_answer"]
        lines.append(f"- **{r['id']}** ({a['fit_score']}, {a['confidence']}): {a['verdict']} — *{a['main_change']['change']}*")
    path = RESULTS / f"{mode}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["stub", "replay", "real"], default="stub")
    ap.add_argument("--only", default="", help="Comma list of scenario ids")
    ap.add_argument("--max-calls", type=int, default=10, help="real mode: stop before using more main-model calls")
    args = ap.parse_args()

    scenarios = [s for s in SCENARIOS if not args.only or s.id in args.only.split(",")]
    stubs = json.loads(STUBS.read_text(encoding="utf-8")) if args.mode == "stub" else {}
    results, used = [], 0
    for sc in scenarios:
        canned = None
        if args.mode == "stub":
            canned = stubs[sc.id]
        elif args.mode == "replay":
            path = RECORDED / f"{sc.id}.json"
            if not path.exists():
                print(f"skip {sc.id}: no recording yet")
                continue
            canned = json.loads(path.read_text(encoding="utf-8"))["raw_answer"]
        elif used + 1 > args.max_calls:
            print(f"stop: call budget of {args.max_calls} reached")
            break
        r = run_scenario(sc, args.mode, canned)
        used += r["llm_calls"].get("main", 0)
        results.append(r)
        status = "PASS" if r["raw_ok"] and r["final_ok"] else "FINAL ok, RAW issues" if r["final_ok"] else "FAIL"
        print(f"{sc.id:22} score {r['final_answer']['fit_score']:3} {r['final_answer']['confidence']:6} {status:22} "
              f"{r['seconds']:5.1f}s calls {r['llm_calls']}")
        if args.mode == "real":
            RECORDED.mkdir(parents=True, exist_ok=True)
            RESULTS.mkdir(parents=True, exist_ok=True)
            (RECORDED / f"{sc.id}.json").write_text(json.dumps(
                {"recorded": oslo_now().isoformat(timespec="minutes"), "models": r["llm_calls"]["models"],
                 "seconds": r["seconds"], "raw_answer": r["raw_answer"]}, indent=1, ensure_ascii=False), encoding="utf-8")
            with (RESULTS / "real_calls.log").open("a", encoding="utf-8") as log:
                log.write(f"{oslo_now():%Y-%m-%d %H:%M} eval {sc.id} main={r['llm_calls']['main']} "
                          f"models={r['llm_calls']['models']} {r['seconds']}s\n")
    if not results:
        return 1
    path = write_report(args.mode, results)
    print(f"\nreport: {path.relative_to(ROOT)}  (main-model calls used: {used})")
    return 0 if all(r["final_ok"] for r in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
