"""Chạy code pandas do LLM sinh ra trong tiến trình con riêng, có giới hạn thời gian và bộ nhớ."""
import asyncio
import json
import os
import pickle
import sys
import tempfile
import weakref
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

TIMEOUT_S = 10.0
MAX_CONCURRENT = 4
MEMORY_LIMIT_BYTES = 768 * 1024 * 1024  # thấp hơn ~600 MiB thì import numpy/pandas đã lỗi; thực tế dùng ~80 MB
ERROR_TAIL_CHARS = 1500
_SECRET_ENV = ("LLM_API_KEY",)  # code của LLM không được thấy khoá API

# script của tiến trình con: argv = sheets.pkl, code.py, out.json, giới hạn bộ nhớ

_RUNNER = r'''
import datetime, decimal, json, math, pickle, sys, traceback
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (int(sys.argv[4]), int(sys.argv[4])))
except (ImportError, ValueError, OSError):
    pass  # không phải Linux: chỉ dựa vào timeout
import numpy as np
import pandas as pd

def to_jsonable(v):
    if v is None or v is pd.NaT:
        return None
    if isinstance(v, np.datetime64):
        v = pd.Timestamp(v).to_pydatetime()
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, (pd.Series, pd.Index, np.ndarray)):
        v = list(v)
    if isinstance(v, (list, tuple)):
        return [to_jsonable(x) for x in v]
    if isinstance(v, datetime.datetime):
        return v.date().isoformat() if v.time() == datetime.time() else v.isoformat(sep=" ")
    if isinstance(v, datetime.date):
        return v.isoformat()
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, decimal.Decimal):
        return str(v)
    if isinstance(v, (bool, int, float, str)):
        return v
    return str(v)

sheets = pickle.load(open(sys.argv[1], "rb"))
code = open(sys.argv[2], encoding="utf-8").read()
namespace = {"sheets": sheets, "pd": pd, "np": np}
try:
    exec(compile(code, "<llm_code>", "exec"), namespace)
    out = {"ok": True, "answer": to_jsonable(namespace.get("answer"))}
except BaseException:
    out = {"ok": False, "error": traceback.format_exc()}
with open(sys.argv[3], "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False)
'''


@dataclass(frozen=True)
class SandboxResult:
    """Kết quả chạy code: ok=True kèm `answer` (đã đổi sang kiểu JSON), hoặc ok=False kèm `error` (traceback rút gọn)."""

    ok: bool
    answer: object = None
    error: str = ""


_semaphores: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()


def _semaphore() -> asyncio.Semaphore:
    # mỗi event loop một semaphore (test tạo nhiều loop); giới hạn số tiến trình con chạy cùng lúc
    loop = asyncio.get_running_loop()
    if loop not in _semaphores:
        _semaphores[loop] = asyncio.Semaphore(MAX_CONCURRENT)
    return _semaphores[loop]


def _child_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _SECRET_ENV}
    return {**env, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}


def _tail(text: str) -> str:
    return text[-ERROR_TAIL_CHARS:]


async def run_code(code: str, sheets: dict[str, pd.DataFrame], timeout_s: float = TIMEOUT_S) -> SandboxResult:
    """Chạy `code` với biến `sheets`, `pd`, `np` có sẵn và lấy giá trị biến `answer`.

    Args:
        code: mã Python do LLM sinh ra.
        sheets: lưới từ excel_loader (được pickle sang tiến trình con, bản gốc không bị sửa).
        timeout_s: quá thời gian thì kill tiến trình con.

    Returns:
        SandboxResult. `answer` rỗng, None hoặc chưa gán cũng tính là lỗi để solver gửi lại cho LLM sửa.
    """
    async with _semaphore():
        with tempfile.TemporaryDirectory(prefix="xlqa_") as tmp:
            result = await _run_in(Path(tmp), code, sheets, timeout_s)
    if isinstance(result, SandboxResult):
        return result
    if not result["ok"]:
        return SandboxResult(ok=False, error=_tail(result["error"]))
    answer = result["answer"]
    if answer is None or answer == "" or answer == []:
        return SandboxResult(ok=False, error="`answer` is empty or was never assigned. Assign the final value to `answer`.")
    return SandboxResult(ok=True, answer=answer)


async def _run_in(tmp: Path, code: str, sheets, timeout_s: float):
    data, source, out = tmp / "sheets.pkl", tmp / "code.py", tmp / "out.json"
    data.write_bytes(pickle.dumps(sheets))
    source.write_text(code, encoding="utf-8")
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-c", _RUNNER, str(data), str(source), str(out), str(MEMORY_LIMIT_BYTES),
        cwd=str(tmp), env=_child_env(),
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout_s)
    except asyncio.TimeoutError:
        return SandboxResult(ok=False, error=f"Timeout: code ran longer than {timeout_s:.0f}s")
    finally:
        if proc.returncode is None:  # timeout hoặc task bị huỷ: không bao giờ để tiến trình con chạy tiếp
            proc.kill()
            await proc.wait()
    if not out.exists():
        return SandboxResult(ok=False, error=_tail(stderr.decode("utf-8", "replace")) or f"exit code {proc.returncode}")
    return json.loads(out.read_text(encoding="utf-8"))
