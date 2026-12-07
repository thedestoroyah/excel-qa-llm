import json

from eval import read_answers, score, summarize_logs


def test_read_answers_handles_bom(tmp_path):
    path = tmp_path / "gold.csv"
    path.write_text('﻿id,answer\nq1,Ngo\nq2,"40.60, 37.60"\n', encoding="utf-8")
    assert read_answers(path) == {"q1": "Ngo", "q2": "40.60, 37.60"}


def test_score_exact_match_over_shared_ids():
    pred = {"q1": "Ngo", "q2": "40.6, 37.6", "q3": "x"}
    gold = {"q1": "Ngo", "q2": "40.60, 37.60", "q4": "y"}
    assert score(pred, gold) == (1, 2, ["q2"])


def test_summarize_logs(tmp_path):
    for qid, sec, p, c in [("a", 2.0, 100, 10), ("b", 4.0, 300, 30)]:
        (tmp_path / f"{qid}.json").write_text(json.dumps(
            {"seconds": sec, "prompt_tokens": p, "completion_tokens": c}), encoding="utf-8")
    assert summarize_logs(tmp_path, ["a", "b", "missing"]) == {"seconds": 3.0, "tokens": 220.0}
