"""Chỉ dùng khi dev: chấm exact match một submission so với đáp án, kèm thời gian/token trung bình từ log.

Chạy: python eval.py --pred submission.csv --gold <đáp_án.csv> [--logs logs]
"""
import argparse
import csv
import json
from pathlib import Path


def read_answers(path: Path) -> dict[str, str]:
    """Đọc CSV `id,answer` (cho phép BOM) thành {id: answer}."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {row["id"]: row["answer"] for row in csv.DictReader(f)}


def score(pred: dict[str, str], gold: dict[str, str]) -> tuple[int, int, list[str]]:
    """So khớp chính xác (chỉ strip khoảng trắng hai đầu) trên các id có ở cả hai.

    Returns:
        (số câu đúng, số câu được chấm, danh sách id sai).
    """
    shared = [qid for qid in pred if qid in gold]
    wrong = [qid for qid in shared if pred[qid].strip() != gold[qid].strip()]
    return len(shared) - len(wrong), len(shared), wrong


def summarize_logs(log_dir: Path, ids: list[str]) -> dict[str, float]:
    """Trung bình giây và token mỗi câu từ `<log_dir>/<id>.json`; không có log thì trả về 0."""
    records = [json.loads(p.read_text(encoding="utf-8")) for qid in ids if (p := log_dir / f"{qid}.json").exists()]
    if not records:
        return {"seconds": 0.0, "tokens": 0.0}
    n = len(records)
    return {
        "seconds": sum(r.get("seconds", 0.0) for r in records) / n,
        "tokens": sum(r.get("prompt_tokens", 0) + r.get("completion_tokens", 0) for r in records) / n,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pred", required=True, type=Path)
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--logs", default=Path("logs"), type=Path)
    args = parser.parse_args()
    pred, gold = read_answers(args.pred), read_answers(args.gold)
    correct, total, wrong = score(pred, gold)
    print(f"Exact match: {correct}/{total}")
    for qid in wrong:
        print(f"  WRONG {qid}: pred={pred[qid]!r} gold={gold[qid]!r}  log={args.logs / (qid + '.json')}")
    stats = summarize_logs(args.logs, list(pred))
    print(f"Avg seconds/q: {stats['seconds']:.1f}  Avg tokens/q: {stats['tokens']:.0f}")


if __name__ == "__main__":
    main()
