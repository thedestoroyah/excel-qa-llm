"""Các solver dùng LLM: sinh code chạy trong sandbox, trả lời trực tiếp, và trọng tài khi hoà phiếu."""
import re
from dataclasses import dataclass, field
from pathlib import Path
from string import Template

import pandas as pd

from formatter import extract_final
from llm import Usage
from sandbox import run_code
from voter import Candidate

PROMPT_DIR = Path(__file__).resolve().with_name("prompts")
MAX_REPAIRS = 2
SAMPLE_TEMPERATURE = 0.7  # phiếu 0 dùng nhiệt độ 0; các phiếu sau cần đa dạng để bỏ phiếu có ý nghĩa
_CODE_BLOCK = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)```", re.S)


@dataclass(frozen=True)
class SolverResult:
    """Kết quả một solver: `answer` thô (chưa format; None khi thất bại), code cuối cùng, lỗi cuối cùng, token đã dùng."""

    answer: object = None
    code: str = ""
    error: str = ""
    usage: Usage = field(default_factory=Usage)


def _prompt(name: str) -> Template:
    return Template((PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8"))


def extract_code(text: str) -> str:
    """Lấy khối ```python cuối cùng trong câu trả lời; không có khối nào thì coi cả văn bản là code."""
    blocks = _CODE_BLOCK.findall(text)
    return blocks[-1].strip() if blocks else text.strip()


def _question_messages(system: str, grid_text: str, query: str) -> list[dict]:
    return [
        {"role": "system", "content": _prompt(system).template},
        {"role": "user", "content": _prompt("code_user").substitute(grid=grid_text, query=query)},
    ]


async def solve_code(llm, sheets: dict[str, pd.DataFrame], grid_text: str, query: str, sample: int = 0) -> SolverResult:
    """Cho LLM viết code pandas, chạy trong sandbox; lỗi thì gửi traceback để LLM sửa, tối đa MAX_REPAIRS lần.

    Args:
        llm: đối tượng có `async chat(messages, temperature, sample)` (LLMClient hoặc fake khi test).
        sheets: lưới đầy đủ, truyền vào sandbox.
        grid_text: lưới đã render (có thể bị cắt) để đưa vào prompt.
        query: câu hỏi.
        sample: số thứ tự phiếu; 0 dùng nhiệt độ 0, còn lại SAMPLE_TEMPERATURE.

    Returns:
        SolverResult; hết lượt sửa mà vẫn lỗi thì answer=None kèm lỗi cuối cùng.
    """
    temperature = 0.0 if sample == 0 else SAMPLE_TEMPERATURE
    messages = _question_messages("code_system", grid_text, query)
    usage, code, error = Usage(), "", ""
    for _ in range(MAX_REPAIRS + 1):
        response = await llm.chat(messages, temperature=temperature, sample=sample)
        usage = usage + response.usage
        code = extract_code(response.text)
        result = await run_code(code, sheets)
        if result.ok:
            return SolverResult(result.answer, code, "", usage)
        error = result.error
        messages = [
            *messages,
            {"role": "assistant", "content": response.text},
            {"role": "user", "content": _prompt("repair").substitute(error=error)},
        ]
    return SolverResult(None, code, error, usage)


async def solve_direct(llm, grid_text: str, query: str) -> SolverResult:
    """Cho LLM đọc lưới và trả lời thẳng (kết thúc bằng dòng `ANSWER:`); là một phiếu độc lập với code."""
    response = await llm.chat(_question_messages("direct_system", grid_text, query), temperature=0.0)
    answer = extract_final(response.text)
    return SolverResult(answer or None, "", "" if answer else "no ANSWER line", response.usage)


def _describe(number: int, candidate: Candidate) -> str:
    if candidate.code:
        return f"[{number}] answer: {candidate.answer}\ncode:\n```python\n{candidate.code}\n```"
    return f"[{number}] answer: {candidate.answer} (read directly from the grid, no code)"


async def judge(llm, grid_text: str, query: str, options: list[Candidate]) -> tuple[int | None, Usage]:
    """Khi hoà phiếu, đưa các ứng viên (kèm code) cho LLM chọn một.

    Returns:
        (chỉ số 0-based của ứng viên được chọn, hoặc None khi câu trả lời không đọc được hay ngoài phạm vi; Usage).
    """
    listing = "\n\n".join(_describe(i, c) for i, c in enumerate(options, 1))
    messages = [
        {"role": "system", "content": _prompt("judge_system").template},
        {"role": "user", "content": _prompt("judge_user").substitute(grid=grid_text, query=query, candidates=listing)},
    ]
    response = await llm.chat(messages, temperature=0.0)
    match = re.search(r"\d+", response.text)
    index = int(match.group()) - 1 if match else -1
    return (index if 0 <= index < len(options) else None), response.usage
