import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from make_robustness_set import build  # noqa: E402


def test_build_creates_files_and_matching_gold(tmp_path):
    build(tmp_path)
    queries = json.loads((tmp_path / "queries.json").read_text(encoding="utf-8"))
    with (tmp_path / "gold.csv").open(encoding="utf-8", newline="") as f:
        gold = {row["id"]: row["answer"] for row in csv.DictReader(f)}
    assert len(queries) >= 4
    assert set(gold) == {q["id"] for q in queries}
    for q in queries:
        assert (tmp_path / "xlsx_files" / q["file_name"]).exists()
    assert gold["r_vn"] == "Trần Thị Bình"
