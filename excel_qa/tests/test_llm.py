import asyncio
from types import SimpleNamespace

import openai
import pytest

try:  # openai>=3 ships httpx2
    import httpx2 as httpx
except ImportError:
    import httpx

from config import Config
from llm import MAX_OUTPUT_TOKENS, FatalLLMError, LLMClient, RateLimiter, Usage, reasoning_kwargs

REQUEST = httpx.Request("POST", "https://example.test/v1/chat/completions")


def completion(text="hi", prompt=10, completion_tokens=5):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion_tokens),
    )


def status_error(cls, code):
    return cls("boom", response=httpx.Response(code, request=REQUEST), body=None)


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_client(outcomes, cfg=None, cache_dir=None):
    fake = FakeCompletions(outcomes)
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    client = LLMClient(cfg or Config(api_key="k"), cache_dir=cache_dir,
                       client=SimpleNamespace(chat=SimpleNamespace(completions=fake)), sleep=fake_sleep)
    return client, fake, sleeps


MSGS = [{"role": "user", "content": "q"}]


def test_chat_returns_text_and_usage():
    client, fake, _ = make_client([completion("answer", 12, 3)])
    response = asyncio.run(client.chat(MSGS, temperature=0.7))
    assert response.text == "answer"
    assert response.usage == Usage(12, 3)
    assert fake.calls[0]["model"] == "qwen/qwen3.7-flash"
    assert fake.calls[0]["temperature"] == 0.7
    # không đặt trần thì OpenRouter giữ tiền theo 65k token output mỗi request -> 402 khi chạy song song
    assert fake.calls[0]["max_tokens"] == MAX_OUTPUT_TOKENS


def test_retries_rate_limit_then_succeeds():
    client, fake, sleeps = make_client([status_error(openai.RateLimitError, 429), completion("ok")])
    assert asyncio.run(client.chat(MSGS)).text == "ok"
    assert len(fake.calls) == 2
    assert len(sleeps) == 1


def test_retries_in_flight_budget_402():
    client, fake, _ = make_client([status_error(openai.APIStatusError, 402), completion("ok")])
    assert asyncio.run(client.chat(MSGS)).text == "ok"
    assert len(fake.calls) == 2


def test_other_status_errors_are_not_retried():
    client, fake, _ = make_client([status_error(openai.BadRequestError, 400), completion("ok")])
    with pytest.raises(openai.BadRequestError):
        asyncio.run(client.chat(MSGS))
    assert len(fake.calls) == 1


def test_retries_connection_error():
    client, _, _ = make_client([openai.APIConnectionError(request=REQUEST), completion("ok")])
    assert asyncio.run(client.chat(MSGS)).text == "ok"


def test_gives_up_after_max_retries():
    errors = [status_error(openai.InternalServerError, 500) for _ in range(4)]
    client, fake, _ = make_client(errors)
    with pytest.raises(openai.InternalServerError):
        asyncio.run(client.chat(MSGS))
    assert len(fake.calls) == 4


def test_auth_error_is_fatal():
    client, _, _ = make_client([status_error(openai.AuthenticationError, 401)])
    with pytest.raises(FatalLLMError):
        asyncio.run(client.chat(MSGS))


def test_missing_usage_counts_zero():
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None))], usage=None)
    client, _, _ = make_client([response])
    result = asyncio.run(client.chat(MSGS))
    assert result.text == ""
    assert result.usage == Usage(0, 0)


def test_cache_hits_skip_api(tmp_path):
    cfg = Config(api_key="k", use_cache=True)
    client, fake, _ = make_client([completion("first"), completion("second")], cfg=cfg, cache_dir=tmp_path)
    assert asyncio.run(client.chat(MSGS, sample=0)).text == "first"
    assert asyncio.run(client.chat(MSGS, sample=0)).text == "first"
    assert asyncio.run(client.chat(MSGS, sample=1)).text == "second"
    assert len(fake.calls) == 2


def test_cache_disabled_by_config(tmp_path):
    client, fake, _ = make_client([completion("a"), completion("b")], cache_dir=tmp_path)
    asyncio.run(client.chat(MSGS))
    asyncio.run(client.chat(MSGS))
    assert len(fake.calls) == 2


def test_rate_limiter_spaces_requests():
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    limiter = RateLimiter(60, clock=lambda: 0.0, sleep=fake_sleep)

    async def three():
        for _ in range(3):
            await limiter.acquire()

    asyncio.run(three())
    assert sleeps == [1.0, 2.0]


def test_rate_limiter_disabled():
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    limiter = RateLimiter(0, sleep=fake_sleep)
    asyncio.run(limiter.acquire())
    assert sleeps == []


def test_reasoning_kwargs_per_provider():
    assert reasoning_kwargs(Config()) == {"extra_body": {"reasoning": {"enabled": False}}}
    assert reasoning_kwargs(Config(reasoning="low")) == {"extra_body": {"reasoning": {"effort": "low"}}}
    gemini = Config(base_url="https://generativelanguage.googleapis.com/v1beta/openai/")
    assert reasoning_kwargs(gemini) == {"reasoning_effort": "none"}


def test_usage_cost():
    cfg = Config(price_in_per_m=1.0, price_out_per_m=2.0)
    assert Usage(1_000_000, 500_000).cost(cfg) == pytest.approx(2.0)
    assert Usage(1, 2) + Usage(3, 4) == Usage(4, 6)
