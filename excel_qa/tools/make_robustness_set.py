"""Sinh bộ kiểm tra độ bền nhỏ (có đáp án): nhiều sheet, hai bảng trong một sheet, tiếng Việt, bảng 1000 dòng.

Chạy: python tools/make_robustness_set.py [thư_mục_ra]   (mặc định robustness_set/)
"""
import csv
import json
import random
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import openpyxl


def _save(path: Path, sheets: dict[str, list[list]]) -> None:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(path)


def build(out_dir: Path) -> None:
    """Ghi `out_dir/xlsx_files/*.xlsx`, `queries.json` và `gold.csv`; seed cố định nên lần nào cũng ra cùng dữ liệu."""
    xlsx = out_dir / "xlsx_files"
    xlsx.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    queries, gold = [], {}

    _save(xlsx / "multi_sheet.xlsx", {
        "2023": [["Region", "Sales"], ["North", 120], ["South", 95]],
        "2024": [["Region", "Sales"], ["North", 150], ["South", 101]],
    })
    queries.append({"id": "r_multi", "file_name": "multi_sheet.xlsx",
                    "query": "What were the sales of the North region in 2024? Answer with only the integer."})
    gold["r_multi"] = "150"

    _save(xlsx / "two_tables.xlsx", {"Trade": [
        ["Exports"], ["Country", "Value"], ["Japan", 40], ["Korea", 25], [],
        ["Imports"], ["Country", "Value"], ["Japan", 31], ["Korea", 58],
    ]})
    queries.append({"id": "r_two", "file_name": "two_tables.xlsx",
                    "query": "Which country had the higher import value? Answer with only the country name."})
    gold["r_two"] = "Korea"

    _save(xlsx / "vietnamese.xlsx", {"Điểm thi": [
        ["Họ tên", "Điểm"], ["Nguyễn Văn An", 7.5], ["Trần Thị Bình", 9.25], ["Lê Văn Cường", 8.0],
    ]})
    queries.append({"id": "r_vn", "file_name": "vietnamese.xlsx",
                    "query": "Ai có điểm cao nhất? Chỉ trả lời họ tên."})
    gold["r_vn"] = "Trần Thị Bình"

    depts = ["Sales", "Engineering", "Support"]
    rows = [["Employee ID", "Department", "Salary"]]
    rows += [[i, rng.choice(depts), rng.randint(30_000, 90_000)] for i in range(1, 1001)]
    _save(xlsx / "big_table.xlsx", {"Staff": rows})
    sales = [r[2] for r in rows[1:] if r[1] == "Sales"]
    avg = (Decimal(sum(sales)) / Decimal(len(sales))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    queries.append({"id": "r_big", "file_name": "big_table.xlsx",
                    "query": "What is the average salary in the Sales department? "
                             "Answer with only the number rounded to two decimal places."})
    gold["r_big"] = f"{avg:f}"

    (out_dir / "queries.json").write_text(json.dumps(queries, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out_dir / "gold.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "answer"])
        writer.writerows(gold.items())


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "robustness_set"))
