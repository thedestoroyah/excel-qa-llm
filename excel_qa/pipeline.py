"""Trả lời mọi câu hỏi: nạp workbook -> render -> chạy các solver song song -> format -> bỏ phiếu."""
import asyncio
import csv
import json
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from config import Config
from excel_loader import load_workbook
from formatter import FormatSpec, format_answer, is_valid, parse_spec
from llm import FatalLLMError, Usage
from renderer import render_workbook
from solvers import SolverResult, judge, solve_code, solve_direct
from voter import Candidate, fallback_choice, top_groups


@dataclass(frozen=True)
class QuestionResult:
    """Đáp án cuối của một câu (rỗng khi lỗi/hết giờ), token đã dùng, số giây xử lý."""

    answer: str
    usage: Usage
    seconds: float


def load_queries(path: Path) -> list[dict]:
    """Đọc queries.json (cho phép BOM); ném ValueError nếu không phải list các object có 'id'."""
    queries = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(queries, list) or not all(isinstance(q, dict) and "id" in q for q in queries):
        raise ValueError("queries.json must be a list of objects with an 'id' field")
    return queries


def _id_order(query: dict) -> tuple:
    qid = str(query["id"])
    return (0, int(qid), "") if qid.isdigit() else (1, 0, qid)


def write_submission(queries: list[dict], answers: dict[str, str], path: Path) -> None:
    """Ghi CSV UTF-8 `id,answer`, mỗi id một dòng, xếp theo id tăng dần (BTC yêu cầu); thiếu đáp án thì để rỗng."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "answer"])
        for query in sorted(queries, key=_id_order):
            writer.writerow([query["id"], answers.get(str(query["id"]), "")])


async def run_all(queries: list[dict], xlsx_dir: Path, llm, cfg: Config, log_dir: Path | None = None) -> dict[str, QuestionResult]:
    """Chạy song song mọi câu với đồng hồ tổng = cfg.total_budget_s_per_q × số câu.

    Args:
        queries: danh sách từ load_queries.
        xlsx_dir: thư mục chứa các file .xlsx.
        llm: client có `async chat(...)`.
        cfg: cấu hình.
        log_dir: thư mục ghi log JSON từng câu; None thì không ghi.

    Returns:
        {id dạng str: QuestionResult}; câu lỗi bất ngờ nhận đáp án rỗng (cảnh báo ra stderr).

    Raises:
        FatalLLMError: khi có câu gặp lỗi 401/403 (main vẫn ghi CSV đủ id).
    """
    deadline = time.monotonic() + cfg.total_budget_s_per_q * max(1, len(queries))
    outcomes = await asyncio.gather(
        *(answer_question(q, xlsx_dir, llm, cfg, deadline, log_dir) for q in queries), return_exceptions=True
    )
    fatal = next((o for o in outcomes if isinstance(o, FatalLLMError)), None)
    if fatal is not None:
        raise fatal
    results: dict[str, QuestionResult] = {}
    for query, outcome in zip(queries, outcomes):
        if isinstance(outcome, BaseException):
            print(f"[warn] {query['id']}: {outcome!r}", file=sys.stderr)
        results[str(query["id"])] = outcome if isinstance(outcome, QuestionResult) else QuestionResult("", Usage(), 0.0)
    return results


async def answer_question(query: dict, xlsx_dir: Path, llm, cfg: Config, deadline: float,
                          log_dir: Path | None = None) -> QuestionResult:
    """Trả lời một câu: N phiếu code + 1 phiếu trực tiếp, format, bỏ phiếu, hoà thì gọi judge.

    Args:
        query: object có `id`, `file_name`, `query`.
        deadline: mốc time.monotonic() của đồng hồ tổng; hạn của câu = min(deadline, bắt đầu + question_timeout_s).

    Returns:
        QuestionResult; file thiếu/hỏng hoặc không có ứng viên thì đáp án rỗng.

    Raises:
        FatalLLMError: lỗi 401/403 từ bất kỳ solver nào.
    """
    start = time.monotonic()
    text = str(query.get("query", ""))
    log = {"id": str(query["id"]), "query": text, "file_name": query.get("file_name")}
    try:
        sheets = load_workbook(str(xlsx_dir / str(query.get("file_name", ""))))
    except Exception as exc:  # file thiếu hoặc hỏng không được làm dừng các câu khác
        return _finish({**log, "error": f"load failed: {exc!r}"}, "", Usage(), start, log_dir)
    grid = render_workbook(sheets)
    q_deadline = min(start + cfg.question_timeout_s, deadline)
    sources = [f"code{i}" for i in range(cfg.n_votes)] + ["direct"]
    coros = [solve_code(llm, sheets, grid, text, sample=i) for i in range(cfg.n_votes)]
    outcomes = await _gather_until([*coros, solve_direct(llm, grid, text)], q_deadline)
    fatal = next((o for o in outcomes if isinstance(o, FatalLLMError)), None)
    if fatal is not None:
        raise fatal
    usage = sum((o.usage for o in outcomes if isinstance(o, SolverResult)), Usage())
    spec = parse_spec(text)
    candidates = _candidates(sources, outcomes, spec)
    answer, judge_usage, note = await _choose(candidates, spec, llm, grid, text, cfg, usage, q_deadline)
    log = {
        **log,
        "spec": asdict(spec),
        "solvers": _describe_outcomes(sources, outcomes),
        "candidates": [{"source": c.source, "answer": c.answer} for c in candidates],
        "judge": note,
    }
    return _finish(log, answer, usage + judge_usage, start, log_dir)


async def _gather_until(coros: list, deadline: float) -> list:
    """Chạy song song các coroutine; cái nào còn chạy khi tới hạn thì bị huỷ và trả về TimeoutError."""
    tasks = [asyncio.ensure_future(c) for c in coros]
    _, pending = await asyncio.wait(tasks, timeout=max(0.0, deadline - time.monotonic()))
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)  # chờ huỷ xong để sandbox đang chạy bị kill
    return [_outcome(t) for t in tasks]


def _outcome(task: asyncio.Task):
    if task.cancelled():
        return asyncio.TimeoutError("question deadline reached")
    return task.exception() or task.result()


def _candidates(sources: list[str], outcomes: list, spec: FormatSpec) -> list[Candidate]:
    return [
        Candidate(format_answer(o.answer, spec), source, o.code)
        for source, o in zip(sources, outcomes)
        if isinstance(o, SolverResult) and o.answer is not None
    ]


async def _choose(candidates: list[Candidate], spec: FormatSpec, llm, grid: str, text: str, cfg: Config,
                  usage: Usage, deadline: float) -> tuple[str, Usage, str]:
    # trả về (đáp án, token của judge, ghi chú cho log); ưu tiên ứng viên đúng dạng, chỉ khi không có mới xét phần còn lại
    pool = [c for c in candidates if is_valid(c.answer, spec)] or [c for c in candidates if c.answer]
    groups = top_groups(pool)
    if not groups:
        return "", Usage(), "no candidates"
    if len(groups) == 1:
        return groups[0][0].answer, Usage(), "majority"
    fallback = fallback_choice(groups).answer
    remaining = deadline - time.monotonic()
    # shortcut: trần chi phí chỉ chặn judge; số lần sửa code đã bị giới hạn bởi MAX_REPAIRS
    if usage.cost(cfg) >= cfg.cost_cap_per_q or remaining <= 0:
        return fallback, Usage(), "tie: judge skipped (budget)"
    try:
        index, judge_usage = await asyncio.wait_for(judge(llm, grid, text, [g[0] for g in groups]), remaining)
    except FatalLLMError:
        raise
    except Exception as exc:  # judge là tuỳ chọn; lỗi thì dùng lựa chọn tất định
        return fallback, Usage(), f"tie: judge failed {exc!r}"
    if index is None:
        return fallback, judge_usage, "tie: judge unparseable"
    return groups[index][0].answer, judge_usage, f"tie: judge picked {index + 1}"


def _describe_outcomes(sources: list[str], outcomes: list) -> list[dict]:
    return [
        {"source": s, "answer": o.answer, "error": o.error, "code": o.code}
        if isinstance(o, SolverResult) else {"source": s, "error": repr(o)}
        for s, o in zip(sources, outcomes)
    ]


def _finish(log: dict, answer: str, usage: Usage, start: float, log_dir: Path | None) -> QuestionResult:
    seconds = time.monotonic() - start
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        record = {**log, "answer": answer, "prompt_tokens": usage.prompt_tokens,
                  "completion_tokens": usage.completion_tokens, "seconds": round(seconds, 2)}
        name = re.sub(r"[^\w.-]", "_", log["id"])
        (log_dir / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return QuestionResult(answer, usage, seconds)
