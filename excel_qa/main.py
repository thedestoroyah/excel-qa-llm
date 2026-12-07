"""CLI entry point.

Hệ thống chấm:  python main.py --xlsx-dir <dir> --queries <queries.json> --output <csv>
                    --openrouter-key <key> --openrouter-model <model> --openrouter-base-url <url>
Chạy dev:       python main.py --input <thư mục có xlsx_files/ và queries.json> --output submission.csv
"""
import argparse
import asyncio
import dataclasses
import sys
import time
from pathlib import Path

from config import Config, load_config
from llm import FatalLLMError, LLMClient, Usage
from pipeline import QuestionResult, load_queries, run_all, write_submission

ROOT = Path(__file__).resolve().parent


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Đọc tham số; --input là lối tắt dev cho --xlsx-dir <input>/xlsx_files và --queries <input>/queries.json."""
    parser = argparse.ArgumentParser(description="Answer natural-language questions over Excel files.")
    parser.add_argument("--xlsx-dir", type=Path, help="folder containing the .xlsx files")
    parser.add_argument("--queries", type=Path, help="path to queries.json")
    parser.add_argument("--input", type=Path, help="dev shortcut: folder containing xlsx_files/ and queries.json")
    parser.add_argument("--output", default=Path("submission.csv"), type=Path, help="output CSV path")
    parser.add_argument("--openrouter-key", default="", help="API key (overrides LLM_API_KEY)")
    parser.add_argument("--openrouter-model", default="", help="model ID (overrides LLM_MODEL)")
    parser.add_argument("--openrouter-base-url", default="", help="API base URL (overrides LLM_BASE_URL)")
    parser.add_argument("--ids", default="", help="comma-separated query ids to run (dev only)")
    parser.add_argument("--log-dir", type=Path, help="write per-question JSON logs here (dev only; off by default)")
    args = parser.parse_args(argv)
    if args.input is not None:
        args.xlsx_dir = args.xlsx_dir or args.input / "xlsx_files"
        args.queries = args.queries or args.input / "queries.json"
    if args.xlsx_dir is None or args.queries is None:
        parser.error("need --xlsx-dir and --queries (or --input)")
    return args


def main(argv: list[str] | None = None) -> int:
    """Chạy toàn bộ câu hỏi và ghi CSV.

    Returns:
        0 khi đã ghi xong CSV (kể cả khi lỗi LLM làm một số câu rỗng); 2 khi thiếu key hoặc không đọc được queries.
    """
    args = parse_args(argv)
    cfg = load_config()
    overrides = {"api_key": args.openrouter_key, "model": args.openrouter_model, "base_url": args.openrouter_base_url}
    cfg = dataclasses.replace(cfg, **{k: v for k, v in overrides.items() if v})
    if not cfg.api_key:
        print("error: no API key (pass --openrouter-key or set LLM_API_KEY)", file=sys.stderr)
        return 2
    try:
        queries = load_queries(args.queries)
    except (OSError, ValueError) as exc:
        print(f"error: cannot read {args.queries}: {exc}", file=sys.stderr)
        return 2
    if args.ids:
        wanted = set(args.ids.split(","))
        queries = [q for q in queries if str(q["id"]) in wanted]
    llm = LLMClient(cfg, cache_dir=ROOT / "cache")
    start = time.monotonic()
    results: dict[str, QuestionResult] = {}
    try:
        results = asyncio.run(run_all(queries, args.xlsx_dir, llm, cfg, args.log_dir))
    except FatalLLMError as exc:
        # BTC chỉ chấm khi thoát mã 0 sau khi ghi kết quả: CSV vẫn được ghi đủ id ở finally
        print(f"error: {exc}", file=sys.stderr)
    finally:
        write_submission(queries, {qid: r.answer for qid, r in results.items()}, args.output)
    _print_summary(results, time.monotonic() - start, cfg)
    return 0


def _print_summary(results: dict[str, QuestionResult], elapsed: float, cfg: Config) -> None:
    n = max(1, len(results))
    usage = sum((r.usage for r in results.values()), Usage())
    print(
        f"{len(results)} questions in {elapsed:.1f}s ({elapsed / n:.1f}s/q), "
        f"tokens/q: {(usage.prompt_tokens + usage.completion_tokens) / n:.0f}, "
        f"est. cost/q: ${usage.cost(cfg) / n:.4f}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    sys.exit(main())
