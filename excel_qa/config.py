"""Cấu hình lúc chạy, đọc từ biến môi trường hoặc file .env (biến môi trường được ưu tiên)."""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

DEFAULT_DOTENV = Path(__file__).resolve().with_name(".env")


@dataclass(frozen=True)
class Config:
    """Toàn bộ tham số chạy; giá trị mặc định chính là cấu hình nộp bài (OpenRouter + Qwen3.7 Flash)."""

    base_url: str = "https://openrouter.ai/api/v1"
    api_key: str = ""
    model: str = "qwen/qwen3.7-flash"
    rpm_limit: int = 0
    n_votes: int = 3
    reasoning: str = "off"
    use_cache: bool = False
    question_timeout_s: float = 90.0
    total_budget_s_per_q: float = 90.0
    price_in_per_m: float = 0.03  # giá OpenRouter qwen/qwen3.7-flash, USD / 1M token
    price_out_per_m: float = 0.13
    cost_cap_per_q: float = 0.05


def read_dotenv(path: Path) -> dict[str, str]:
    """Đọc các dòng KEY=VALUE của file .env.

    Args:
        path: đường dẫn file .env; file không tồn tại thì coi như rỗng.

    Returns:
        dict khoá -> giá trị (đã bỏ dấu nháy bao quanh); dòng trống, comment `#` và dòng sai cú pháp bị bỏ qua.
    """
    if not path.is_file():
        return {}
    pairs: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        pairs[key.strip()] = value.strip().strip('"').strip("'")
    return pairs


def _flag(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "yes")


def load_config(env: Mapping[str, str] | None = None, dotenv: Path = DEFAULT_DOTENV) -> Config:
    """Tạo Config từ các biến LLM_*, N_VOTES, REASONING, ...

    Args:
        env: nguồn biến dùng cho test; None nghĩa là đọc `dotenv` rồi ghi đè bằng os.environ.
        dotenv: đường dẫn file .env (mặc định nằm cạnh config.py).

    Returns:
        Config; biến vắng hoặc rỗng thì lấy giá trị mặc định.

    Raises:
        ValueError: REASONING khác "off"/"low", hoặc số không ép kiểu được.
    """
    source = {**read_dotenv(dotenv), **os.environ} if env is None else dict(env)
    defaults = Config()

    def get(key: str, default, cast: Callable = str):
        raw = source.get(key, "")
        return cast(raw) if raw != "" else default

    reasoning = get("REASONING", defaults.reasoning)
    if reasoning not in ("off", "low"):
        raise ValueError(f"REASONING must be 'off' or 'low', got {reasoning!r}")
    return Config(
        base_url=get("LLM_BASE_URL", defaults.base_url),
        api_key=get("LLM_API_KEY", defaults.api_key),
        model=get("LLM_MODEL", defaults.model),
        rpm_limit=get("RPM_LIMIT", defaults.rpm_limit, int),
        n_votes=get("N_VOTES", defaults.n_votes, int),
        reasoning=reasoning,
        use_cache=get("LLM_CACHE", defaults.use_cache, _flag),
        question_timeout_s=get("QUESTION_TIMEOUT_S", defaults.question_timeout_s, float),
        total_budget_s_per_q=get("TOTAL_BUDGET_S_PER_Q", defaults.total_budget_s_per_q, float),
        price_in_per_m=get("PRICE_IN_PER_M", defaults.price_in_per_m, float),
        price_out_per_m=get("PRICE_OUT_PER_M", defaults.price_out_per_m, float),
    )
