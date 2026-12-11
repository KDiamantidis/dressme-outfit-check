"""The offline evaluation (scripts/run_evals.py) runs in the test suite with hand-written answers."""

from scripts import run_evals
from evals.scenarios import SCENARIOS


def test_stub_evaluation_passes_after_guardrails():
    import json

    stubs = json.loads(run_evals.STUBS.read_text(encoding="utf-8"))
    results = [run_evals.run_scenario(sc, "stub", stubs[sc.id]) for sc in SCENARIOS]
    assert len(results) == 8
    failed = [(r["id"], n) for r in results for n, ok in r["final_checks"] if not ok]
    assert failed == []
    # The planted mistakes are caught on the RAW answer and fixed by the guardrails.
    raw_fail = {(r["id"], n.split(" ")[0]) for r in results for n, ok in r["raw_checks"] if not ok}
    assert ("casual_at_vog", "one") in raw_fail and ("flat_lay_at_vog", "fit") in raw_fail
    assert ("dressy_at_workwork", "alternatives") in raw_fail
    by_id = {r["id"]: r for r in results}
    assert by_id["casual_at_vog"]["final_answer"]["fit_score"] <= 74
    assert by_id["casual_at_vog"]["final_answer"]["fit_score"] < by_id["casual_at_workwork"]["final_answer"]["fit_score"]
