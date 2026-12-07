import asyncio
import datetime as dt

import pandas as pd

from sandbox import run_code

SHEETS = {
    "S": pd.DataFrame(
        [["Name", "Score", "Date"], ["Lan", 5, dt.datetime(2024, 3, 4)]],
        index=pd.RangeIndex(1, 3), columns=["A", "B", "C"], dtype=object,
    )
}


def run(code, timeout_s=10.0):
    return asyncio.run(run_code(code, SHEETS, timeout_s=timeout_s))


def test_simple_code():
    result = run("answer = int(sheets['S'].loc[2, 'B']) + 1")
    assert result.ok, result.error
    assert result.answer == 6


def test_numpy_values_become_json():
    result = run("answer = list(np.array([1, 2]) * 2)")
    assert result.answer == [2, 4]


def test_datetime_answer_is_iso_date():
    result = run("answer = sheets['S'].loc[2, 'C']")
    assert result.answer == "2024-03-04"


def test_exception_reports_traceback():
    result = run("answer = 1 / 0")
    assert not result.ok
    assert "ZeroDivisionError" in result.error


def test_missing_answer_is_error():
    result = run("x = 1")
    assert not result.ok
    assert "never assigned" in result.error


def test_empty_answer_is_error():
    assert not run("answer = ''").ok
    assert not run("answer = []").ok


def test_timeout():
    result = run("while True:\n    pass", timeout_s=1.0)
    assert not result.ok
    assert "Timeout" in result.error


def test_exit_call_is_contained():
    result = run("import sys; sys.exit(3)")
    assert not result.ok
    assert "SystemExit" in result.error


def test_api_key_not_visible(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "secret-key")
    result = run("import os; answer = os.environ.get('LLM_API_KEY', 'missing')")
    assert result.answer == "missing"


def test_numpy_datetime64_answer_is_iso_date():
    result = run("answer = np.datetime64('2023-05-01T00:00:00.000000000')")
    assert result.answer == "2023-05-01"
