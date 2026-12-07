import csv
import json

import main as main_module
from config import Config
from helpers import make_xlsx
from llm import FatalLLMError


class FatalLLM:
    async def chat(self, messages, temperature=0.0, sample=0):
        raise FatalLLMError("bad key")


def make_input(tmp_path):
    (tmp_path / "xlsx_files").mkdir()
    make_xlsx(tmp_path / "xlsx_files" / "a.xlsx", {"S": [["x", 1]]})
    queries = [{"id": 2, "file_name": "a.xlsx", "query": "?"}, {"id": 1, "file_name": "a.xlsx", "query": "?"}]
    (tmp_path / "queries.json").write_text(json.dumps(queries), encoding="utf-8")
    return tmp_path


def grader_args(data, out, key="k"):
    """Đúng 6 tham số mà hệ thống chấm truyền vào (Hướng dẫn nộp bài, mục 3)."""
    return ["--xlsx-dir", str(data / "xlsx_files"), "--queries", str(data / "queries.json"), "--output", str(out),
            "--openrouter-key", key, "--openrouter-model", "qwen/qwen3.7-flash",
            "--openrouter-base-url", "https://openrouter.ai/api/v1"]


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def test_missing_api_key_exits_2(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "load_config", lambda: Config(api_key=""))
    assert main_module.main(["--input", str(make_input(tmp_path))]) == 2


def test_bad_queries_exits_2(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "load_config", lambda: Config(api_key="k"))
    assert main_module.main(["--input", str(tmp_path)]) == 2


def test_grader_args_override_config_and_fatal_llm_still_exits_0(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "load_config", lambda: Config(api_key="", model="m", base_url="u"))
    seen = {}

    def fake_client(cfg, cache_dir):
        seen["cfg"] = cfg
        return FatalLLM()

    monkeypatch.setattr(main_module, "LLMClient", fake_client)
    out = tmp_path / "out" / "submission.csv"
    assert main_module.main(grader_args(make_input(tmp_path), out, key="sk-test")) == 0
    cfg = seen["cfg"]
    assert (cfg.api_key, cfg.model, cfg.base_url) == ("sk-test", "qwen/qwen3.7-flash", "https://openrouter.ai/api/v1")
    assert read_rows(out) == [["id", "answer"], ["1", ""], ["2", ""]]


def test_no_log_files_unless_requested(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "load_config", lambda: Config(api_key="k"))
    monkeypatch.setattr(main_module, "LLMClient", lambda cfg, cache_dir: FatalLLM())
    monkeypatch.setattr(main_module, "ROOT", tmp_path / "app")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "in").mkdir()
    main_module.main(grader_args(make_input(tmp_path / "in"), tmp_path / "sub.csv"))
    assert not (tmp_path / "logs").exists() and not (tmp_path / "app").exists()


def test_ids_filter(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "load_config", lambda: Config(api_key="k"))
    monkeypatch.setattr(main_module, "LLMClient", lambda cfg, cache_dir: FatalLLM())
    out = tmp_path / "sub.csv"
    main_module.main(["--input", str(make_input(tmp_path)), "--output", str(out), "--ids", "2"])
    assert read_rows(out) == [["id", "answer"], ["2", ""]]
