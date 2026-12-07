"""Một client chat chuẩn OpenAI dùng chung cho Gemini (AI Studio) và OpenRouter; chỉ khác base_url."""
import asyncio
import hashlib
import json
import random
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import openai

from config import Config

MAX_RETRIES = 3
PAYMENT_REQUIRED = 402  # lỗi 'in-flight budget' của OpenRouter tự hết khi các request khác chạy xong
REQUEST_TIMEOUT_S = 60.0
# OpenRouter tạm giữ tiền theo max_tokens cho mỗi request đang chạy; mặc định của Qwen là 65k token, nhân với
# ~120 request song song là vượt số dư -> 402. Đáp án/code thực tế dưới ~2k token mỗi lần gọi.
MAX_OUTPUT_TOKENS = 4096
_RETRYABLE = (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError)
_FATAL = (openai.AuthenticationError, openai.PermissionDeniedError)


class FatalLLMError(RuntimeError):
    """Lỗi xác thực/quyền (401/403): thử lại vô ích, dừng cả lượt chạy."""


@dataclass(frozen=True)
class Usage:
    """Số token đã dùng; cộng được bằng `+`."""

    prompt_tokens: int = 0
    completion_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(self.prompt_tokens + other.prompt_tokens, self.completion_tokens + other.completion_tokens)

    def cost(self, cfg: Config) -> float:
        """Chi phí ước tính theo USD với đơn giá trong cfg (giá 0 thì ra 0)."""
        return (self.prompt_tokens * cfg.price_in_per_m + self.completion_tokens * cfg.price_out_per_m) / 1e6


@dataclass(frozen=True)
class LLMResponse:
    """Nội dung trả lời của model kèm Usage."""

    text: str
    usage: Usage


class RateLimiter:
    """Giãn đều thời điểm bắt đầu request để mỗi phút có tối đa `rpm` request; rpm <= 0 thì tắt."""

    def __init__(self, rpm: int, clock=time.monotonic, sleep=asyncio.sleep):
        self._interval = 60.0 / rpm if rpm > 0 else 0.0
        self._clock, self._sleep = clock, sleep
        self._next = 0.0
        self._lock: asyncio.Lock | None = None

    async def acquire(self) -> None:
        if self._interval == 0.0:
            return
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            now = self._clock()
            wait = self._next - now
            self._next = max(now, self._next) + self._interval
        if wait > 0:
            await self._sleep(wait)


def reasoning_kwargs(cfg: Config) -> dict:
    """Ánh xạ REASONING=off|low sang tham số riêng của từng provider (đã kiểm chứng khi chạy thật ở Task 10).

    Returns:
        kwargs thêm vào `chat.completions.create`: OpenRouter dùng extra_body.reasoning, Gemini dùng reasoning_effort.
    """
    if "openrouter.ai" in cfg.base_url:
        setting = {"off": {"enabled": False}, "low": {"effort": "low"}}[cfg.reasoning]
        return {"extra_body": {"reasoning": setting}}
    return {"reasoning_effort": {"off": "none", "low": "low"}[cfg.reasoning]}


def _to_response(completion) -> LLMResponse:
    text = (completion.choices[0].message.content or "") if completion.choices else ""
    usage = completion.usage
    return LLMResponse(text, Usage(
        getattr(usage, "prompt_tokens", 0) or 0,
        getattr(usage, "completion_tokens", 0) or 0,
    ))


class LLMClient:
    """Client có rate limit, retry khi lỗi tạm thời và cache đĩa tuỳ chọn (cfg.use_cache)."""

    def __init__(self, cfg: Config, cache_dir: Path | None = None, client=None, sleep=asyncio.sleep):
        self._cfg = cfg
        self._cache_dir = cache_dir if cfg.use_cache else None
        self._client = client or openai.AsyncOpenAI(
            base_url=cfg.base_url, api_key=cfg.api_key, timeout=REQUEST_TIMEOUT_S, max_retries=0
        )
        self._limiter = RateLimiter(cfg.rpm_limit, sleep=sleep)
        self._sleep = sleep

    async def chat(self, messages: list[dict], temperature: float = 0.0, sample: int = 0) -> LLMResponse:
        """Gửi một lượt chat.

        Args:
            messages: danh sách message chuẩn OpenAI.
            temperature: nhiệt độ lấy mẫu.
            sample: số thứ tự mẫu, chỉ dùng trong khoá cache để các phiếu khác nhau không trùng cache.

        Returns:
            LLMResponse (lấy từ cache nếu bật và đã có).

        Raises:
            FatalLLMError: lỗi 401/403.
            openai.APIError: lỗi khác, hoặc lỗi tạm thời (429, 402, 5xx, mạng) vẫn còn sau MAX_RETRIES lần thử lại.
        """
        cache_path = self._cache_path(messages, temperature, sample)
        if cache_path is not None and cache_path.exists():
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            return LLMResponse(data["text"], Usage(**data["usage"]))
        response = await self._call_with_retry(messages, temperature)
        if cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"text": response.text, "usage": asdict(response.usage)}
            cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return response

    def _cache_path(self, messages, temperature, sample) -> Path | None:
        if self._cache_dir is None:
            return None
        key_src = [self._cfg.base_url, self._cfg.model, self._cfg.reasoning, messages, temperature, sample]
        digest = hashlib.sha256(json.dumps(key_src, ensure_ascii=False).encode("utf-8")).hexdigest()
        return self._cache_dir / f"{digest}.json"

    async def _call_with_retry(self, messages, temperature) -> LLMResponse:
        for attempt in range(MAX_RETRIES + 1):
            await self._limiter.acquire()
            try:
                completion = await self._client.chat.completions.create(
                    model=self._cfg.model, messages=messages, temperature=temperature, max_tokens=MAX_OUTPUT_TOKENS,
                    **reasoning_kwargs(self._cfg),
                )
            except _FATAL as exc:
                raise FatalLLMError(f"LLM authentication/permission failed: {exc}") from exc
            except (*_RETRYABLE, openai.APIStatusError) as exc:
                transient = isinstance(exc, _RETRYABLE) or exc.status_code == PAYMENT_REQUIRED
                if not transient or attempt == MAX_RETRIES:
                    raise
                await self._sleep(2 ** attempt + random.random())
                continue
            return _to_response(completion)
        raise AssertionError("unreachable")
