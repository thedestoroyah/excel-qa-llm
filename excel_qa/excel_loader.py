"""Đọc file .xlsx thành lưới ô cho từng sheet, giữ nguyên toạ độ Excel (số dòng, chữ cột)."""
import re
from functools import lru_cache

import openpyxl
import pandas as pd
from openpyxl.utils import column_index_from_string, get_column_letter

_CELL_REF = re.compile(r"^=\s*(?:'?(?P<sheet>[^'!]+)'?!)?\$?(?P<col>[A-Z]{1,3})\$?(?P<row>\d+)\s*$")
_MAX_REF_DEPTH = 5


@lru_cache(maxsize=32)
def load_workbook(path: str) -> dict[str, pd.DataFrame]:
    """Đọc mọi sheet của một workbook (có cache theo đường dẫn).

    Ô gộp được lặp giá trị ô góc trên-trái; ô công thức không có giá trị lưu sẵn thì theo tham chiếu `=H1`,
    `=Sheet!H1`; chuỗi bị strip, chuỗi rỗng thành None.

    Args:
        path: đường dẫn file .xlsx (str để dùng được lru_cache).

    Returns:
        {tên sheet: DataFrame dtype object}, index = số dòng Excel (từ 1), cột = chữ cái A, B, ...
        Dùng chung qua cache nên chỉ được đọc, không được sửa.

    Raises:
        Lỗi của openpyxl/OSError khi file thiếu hoặc hỏng (pipeline bắt lỗi theo từng câu).
    """
    values_wb = openpyxl.load_workbook(path, data_only=True)
    formulas_wb = openpyxl.load_workbook(path, data_only=False)
    return {ws.title: _sheet_to_grid(ws, formulas_wb[ws.title], formulas_wb) for ws in values_wb.worksheets}


def _sheet_to_grid(ws, formula_ws, formulas_wb) -> pd.DataFrame:
    n_rows, n_cols = ws.max_row, ws.max_column
    rows = [
        [_cell_value(ws, formula_ws, formulas_wb, r, c) for c in range(1, n_cols + 1)]
        for r in range(1, n_rows + 1)
    ]
    for merged in ws.merged_cells.ranges:
        top_left = rows[merged.min_row - 1][merged.min_col - 1]
        for r in range(merged.min_row, merged.max_row + 1):
            for c in range(merged.min_col, merged.max_col + 1):
                rows[r - 1][c - 1] = top_left
    return pd.DataFrame(
        rows,
        index=pd.RangeIndex(1, n_rows + 1),
        columns=[get_column_letter(c) for c in range(1, n_cols + 1)],
        dtype=object,
    )


def _cell_value(ws, formula_ws, formulas_wb, row: int, col: int):
    value = ws.cell(row=row, column=col).value
    if value is None:
        raw = formula_ws.cell(row=row, column=col).value
        if isinstance(raw, str) and raw.startswith("="):
            value = _resolve_formula(raw, formula_ws, formulas_wb, depth=0)
    return _clean(value)


def _resolve_formula(formula: str, ws, wb, depth: int):
    """Theo chuỗi tham chiếu '=H1' / '=Sheet!H1' tối đa _MAX_REF_DEPTH bước; công thức khác giữ nguyên dạng chuỗi."""
    match = _CELL_REF.match(formula)
    if not match or depth >= _MAX_REF_DEPTH:
        return formula
    sheet = match["sheet"]
    if sheet and sheet not in wb.sheetnames:
        return formula
    target_ws = wb[sheet] if sheet else ws
    value = target_ws.cell(row=int(match["row"]), column=column_index_from_string(match["col"])).value
    if isinstance(value, str) and value.startswith("="):
        return _resolve_formula(value, target_ws, wb, depth + 1)
    return value


def _clean(value):
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value
