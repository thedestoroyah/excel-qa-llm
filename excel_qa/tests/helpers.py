"""Hàm phụ trợ dùng chung cho các file test."""
from pathlib import Path

import openpyxl


def make_xlsx(path: Path, sheets: dict[str, list[list]], merges: dict[str, list[str]] | None = None) -> Path:
    """Tạo file .xlsx, mỗi mục của `sheets` là một sheet (các dòng ghi từ dòng 1); `merges` = {sheet: ["A1:B1", ...]}."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
        for cell_range in (merges or {}).get(name, []):
            ws.merge_cells(cell_range)
    wb.save(path)
    return path
