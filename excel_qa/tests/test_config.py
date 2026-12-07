from pathlib import Path

import pytest

from config import Config, load_config, read_dotenv


def test_defaults_are_submission_setup():
    cfg = load_config(env={})
    assert cfg.base_url == "https://openrouter.ai/api/v1"
    assert cfg.model == "qwen/qwen3.7-flash"
    assert cfg.n_votes == 3
    assert cfg.rpm_limit == 0
    assert cfg.use_cache is False
    assert cfg.reasoning == "off"
    assert cfg.question_timeout_s == 90.0
    assert cfg.total_budget_s_per_q == 90.0
    assert cfg.cost_cap_per_q == 0.05
    assert (cfg.price_in_per_m, cfg.price_out_per_m) == (0.03, 0.13)


def test_env_values_are_parsed_to_types():
    cfg = load_config(env={
        "LLM_BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "LLM_API_KEY": "k",
        "LLM_MODEL": "gemini-3.1-flash-lite",
        "RPM_LIMIT": "15",
        "N_VOTES": "1",
        "REASONING": "low",
        "LLM_CACHE": "1",
        "QUESTION_TIMEOUT_S": "600",
        "TOTAL_BUDGET_S_PER_Q": "120",
        "PRICE_IN_PER_M": "0.1",
        "PRICE_OUT_PER_M": "0.4",
    })
    assert cfg == Config(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key="k",
        model="gemini-3.1-flash-lite",
        rpm_limit=15,
        n_votes=1,
        reasoning="low",
        use_cache=True,
        question_timeout_s=600.0,
        total_budget_s_per_q=120.0,
        price_in_per_m=0.1,
        price_out_per_m=0.4,
    )


def test_invalid_reasoning_rejected():
    with pytest.raises(ValueError, match="REASONING"):
        load_config(env={"REASONING": "high"})


def test_read_dotenv_skips_comments_and_quotes(tmp_path: Path):
    path = tmp_path / ".env"
    path.write_text('# comment\nLLM_MODEL="m1"\n\nN_VOTES = 2\nbroken line\n', encoding="utf-8")
    assert read_dotenv(path) == {"LLM_MODEL": "m1", "N_VOTES": "2"}


def test_process_env_overrides_dotenv(tmp_path: Path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("LLM_MODEL=from-file\nN_VOTES=2\n", encoding="utf-8")
    monkeypatch.setenv("LLM_MODEL", "from-env")
    monkeypatch.delenv("N_VOTES", raising=False)
    cfg = load_config(dotenv=path)
    assert cfg.model == "from-env"
    assert cfg.n_votes == 2


def test_missing_dotenv_is_fine(tmp_path: Path):
    assert read_dotenv(tmp_path / "nope.env") == {}
