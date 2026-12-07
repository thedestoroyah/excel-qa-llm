import asyncio
import csv
import json
import time
from pathlib import Path

import pytest

from config import Config
from excel_loader import load_workbook
from helpers import make_xlsx
from llm import FatalLLMError, LLMResponse, Usage
from pipeline import load_queries, run_all, write_submission

CFG = Config(api_key="k", n_votes=2, question_timeout_s=30, total_budget_s_per_q=30)


class ScriptedLLM:
    def __init__(self, code_reply, direct_reply, judge_reply="1", delay=0.0):
        self.code_reply, self.direct_reply, self.judge_reply = code_reply, direct_reply, judge_reply
        self.delay = delay
        self.judge_calls = 0

    async def chat(self, messages, temperature=0.0, sample=0):
        await asyncio.sleep(self.delay)
        system = messages[0]["content"]
        if "verifying candidate answers" in system:
            self.judge_calls += 1
            return LLMResponse(self.judge_reply, Usage(10, 1))
        if "writing Python" in system:
            return LLMResponse(self.code_reply, Usage(10, 5))
        return LLMResponse(self.direct_reply, Usage(10, 5))


class FatalLLM:
    async def chat(self, messages, temperature=0.0, sample=0):
        raise FatalLLMError("bad key")


def block(code):
    return f"```python\n{code}\n```"


@pytest.fixture(autouse=True)
def _clear_cache():
    load_workbook.cache_clear()


@pytest.fixture
def input_dir(tmp_path: Path) -> Path:
    (tmp_path / "xlsx_files").mkdir()
    make_xlsx(tmp_path / "xlsx_files" / "people.xlsx", {"People": [["Name", "Score"], ["Lan", 76], ["Minh", 92]]})
    queries = [
        {"id": "p1", "file_name": "people.xlsx", "query": "What is Lan's score? Answer with only the integer score."},
        {"id": "p2", "file_name": "missing.xlsx", "query": "Anything?"},
    ]
    (tmp_path / "queries.json").write_text(json.dumps(queries), encoding="utf-8")
    return tmp_path


def run(queries, input_dir, llm, cfg=CFG, log_dir=None):
    return asyncio.run(run_all(queries, input_dir / "xlsx_files", llm, cfg, log_dir))


def test_agreeing_solvers_and_missing_file(input_dir, tmp_path):
    llm = ScriptedLLM(block("answer = sheets['People'].loc[2, 'B']"), "ANSWER: 76")
    queries = load_queries(input_dir / "queries.json")
    results = run(queries, input_dir, llm, log_dir=tmp_path / "logs")
    assert results["p1"].answer == "76"
    assert results["p2"].answer == ""
    assert results["p1"].usage == Usage(30, 15)
    assert llm.judge_calls == 0
    log = json.loads((tmp_path / "logs" / "p1.json").read_text(encoding="utf-8"))
    assert log["answer"] == "76" and len(log["solvers"]) == 3
    assert "load failed" in json.loads((tmp_path / "logs" / "p2.json").read_text(encoding="utf-8"))["error"]


def test_tie_goes_to_judge(input_dir):
    llm = ScriptedLLM(block("answer = 'Lan'"), "ANSWER: Minh", judge_reply="2")
    cfg = Config(api_key="k", n_votes=1, question_timeout_s=30, total_budget_s_per_q=30)
    results = run(load_queries(input_dir / "queries.json")[:1], input_dir, llm, cfg)
    assert results["p1"].answer == "Minh"
    assert llm.judge_calls == 1


def test_tie_with_broken_judge_falls_back_to_code0(input_dir):
    llm = ScriptedLLM(block("answer = 'Lan'"), "ANSWER: Minh", judge_reply="no idea")
    cfg = Config(api_key="k", n_votes=1, question_timeout_s=30, total_budget_s_per_q=30)
    assert run(load_queries(input_dir / "queries.json")[:1], input_dir, llm, cfg)["p1"].answer == "Lan"


def test_invalid_candidates_lose_to_valid_ones(input_dir):
    # spec asks for an integer: the direct answer "unknown" is invalid, so the code answer wins without a tie
    llm = ScriptedLLM(block("answer = 76"), "ANSWER: unknown")
    cfg = Config(api_key="k", n_votes=1, question_timeout_s=30, total_budget_s_per_q=30)
    assert run(load_queries(input_dir / "queries.json")[:1], input_dir, llm, cfg)["p1"].answer == "76"
    assert llm.judge_calls == 0


def test_deadline_returns_quickly_with_empty_answer(input_dir):
    llm = ScriptedLLM(block("answer = 76"), "ANSWER: 76", delay=5.0)
    cfg = Config(api_key="k", n_votes=1, question_timeout_s=0.5, total_budget_s_per_q=30)
    start = time.monotonic()
    results = run(load_queries(input_dir / "queries.json"), input_dir, llm, cfg)
    assert time.monotonic() - start < 3.0
    assert results["p1"].answer == "" and results["p2"].answer == ""


def test_fatal_error_propagates(input_dir):
    with pytest.raises(FatalLLMError):
        run(load_queries(input_dir / "queries.json"), input_dir, FatalLLM())


def test_write_submission_has_every_id_and_quotes_commas(tmp_path):
    queries = [{"id": "a"}, {"id": 2}, {"id": "c"}]
    path = tmp_path / "out" / "submission.csv"
    write_submission(queries, {"a": "40.60, 37.60", "2": "7"}, path)
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    assert rows == [["id", "answer"], ["2", "7"], ["a", "40.60, 37.60"], ["c", ""]]
    assert '"40.60, 37.60"' in path.read_text(encoding="utf-8")


def test_write_submission_sorts_numeric_ids_ascending(tmp_path):
    path = tmp_path / "submission.csv"
    write_submission([{"id": 10}, {"id": 2}, {"id": 1}], {"1": "x", "2": "y", "10": "z"}, path)
    with path.open(encoding="utf-8", newline="") as f:
        assert [r[0] for r in csv.reader(f)] == ["id", "1", "2", "10"]


def test_load_queries_rejects_bad_shape(tmp_path):
    (tmp_path / "queries.json").write_text('{"id": 1}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_queries(tmp_path / "queries.json")


def test_load_queries_accepts_utf8_bom(tmp_path):
    (tmp_path / "queries.json").write_text('[{"id": "a"}]', encoding="utf-8-sig")
    assert load_queries(tmp_path / "queries.json") == [{"id": "a"}]
