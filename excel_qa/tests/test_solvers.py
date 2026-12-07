import asyncio

import pandas as pd

from llm import LLMResponse, Usage
from solvers import extract_code, judge, solve_code, solve_direct
from voter import Candidate

SHEETS = {"S": pd.DataFrame([[21]], index=pd.RangeIndex(1, 2), columns=["A"], dtype=object)}


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def chat(self, messages, temperature=0.0, sample=0):
        self.calls.append({"messages": messages, "temperature": temperature, "sample": sample})
        return LLMResponse(self.replies.pop(0), Usage(100, 20))


def block(code):
    return f"```python\n{code}\n```"


def test_extract_code_takes_last_block_or_raw_text():
    assert extract_code("x\n```python\na = 1\n```\n```python\nanswer = 2\n```") == "answer = 2"
    assert extract_code("```\nanswer = 3\n```") == "answer = 3"
    assert extract_code("answer = 4") == "answer = 4"


def test_solve_code_success_and_temperatures():
    llm = FakeLLM([block("answer = int(sheets['S'].loc[1, 'A']) * 2"), block("answer = 1")])
    result = asyncio.run(solve_code(llm, SHEETS, "grid", "q", sample=0))
    assert result.answer == 42
    assert result.usage == Usage(100, 20)
    assert "writing Python" in llm.calls[0]["messages"][0]["content"]
    assert "grid" in llm.calls[0]["messages"][1]["content"]
    assert llm.calls[0]["temperature"] == 0.0
    asyncio.run(solve_code(llm, SHEETS, "grid", "q", sample=1))
    assert llm.calls[1]["temperature"] == 0.7
    assert llm.calls[1]["sample"] == 1


def test_solve_code_repairs_after_error():
    llm = FakeLLM([block("answer = 1 / 0"), block("answer = 5")])
    result = asyncio.run(solve_code(llm, SHEETS, "grid", "q"))
    assert result.answer == 5
    assert len(llm.calls) == 2
    assert "ZeroDivisionError" in llm.calls[1]["messages"][-1]["content"]
    assert result.usage == Usage(200, 40)


def test_solve_code_gives_up_after_max_repairs():
    llm = FakeLLM([block("answer = 1 / 0")] * 3)
    result = asyncio.run(solve_code(llm, SHEETS, "grid", "q"))
    assert result.answer is None
    assert "ZeroDivisionError" in result.error
    assert len(llm.calls) == 3


def test_solve_direct_reads_answer_line():
    llm = FakeLLM(["Row 7 is the match.\nANSWER: Ngo"])
    result = asyncio.run(solve_direct(llm, "grid", "q"))
    assert result.answer == "Ngo"
    assert "writing Python" not in llm.calls[0]["messages"][0]["content"]


def test_judge_parses_choice():
    options = [Candidate("Lan", "code0", "answer = 'Lan'"), Candidate("Minh", "direct")]
    llm = FakeLLM(["2"])
    idx, usage = asyncio.run(judge(llm, "grid", "q", options))
    assert idx == 1
    assert usage == Usage(100, 20)
    prompt = llm.calls[0]["messages"][1]["content"]
    assert "[1] answer: Lan" in prompt and "[2] answer: Minh" in prompt
    assert "verifying candidate answers" in llm.calls[0]["messages"][0]["content"]


def test_judge_unparseable_or_out_of_range():
    options = [Candidate("a", "code0"), Candidate("b", "direct")]
    assert asyncio.run(judge(FakeLLM(["none"]), "g", "q", options))[0] is None
    assert asyncio.run(judge(FakeLLM(["7"]), "g", "q", options))[0] is None
