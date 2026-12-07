"""Chuyển lưới ô thành văn bản cho prompt, giữ số dòng Excel và chữ cột của từng ô."""
import datetime as dt

import pandas as pd

# sheet dài hơn MAX_ROWS chỉ in đầu/cuối để prompt gọn; code trong sandbox vẫn chạy trên dữ liệu đầy đủ
MAX_ROWS = 150
HEAD_ROWS = 40
TAIL_ROWS = 5


def format_cell(value) -> str:
    """Định dạng một ô: None/NaN -> "", ngày -> ISO, float nguyên -> "12", ký tự "|" -> "/" để không vỡ dòng."""
    if value is None or (isinstance(value, float) and value != value):
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(sep=" ")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return " ".join(str(value).split()).replace("|", "/")


def render_sheet(name: str, grid: pd.DataFrame) -> str:
    """Render một sheet thành dòng tiêu đề + mỗi dòng Excel một dòng dạng `12 | A=Manufacturing | B=15570`.

    Args:
        name: tên sheet.
        grid: lưới từ excel_loader.load_workbook.

    Returns:
        Văn bản; bỏ dòng/cột trống hoàn toàn, bỏ ô rỗng; quá MAX_ROWS dòng thì cắt giữa kèm ghi chú.
    """
    rows = grid.dropna(how="all")
    if rows.empty:
        return f"### Sheet: {name} (empty)"
    rows = rows.loc[:, rows.notna().any()]
    cols = list(rows.columns)
    header = f"### Sheet: {name} (rows {rows.index[0]}-{rows.index[-1]}, cols {cols[0]}-{cols[-1]})"
    # mỗi ô ghi kèm chữ cột và bỏ ô rỗng: với bảng pipe rộng, LLM hay đếm lệch cột
    body = [
        f"{idx} | " + " | ".join(f"{col}={format_cell(v)}" for col, v in zip(cols, values) if format_cell(v))
        for idx, values in zip(rows.index, rows.itertuples(index=False))
    ]
    if len(body) > MAX_ROWS:
        omitted = len(body) - HEAD_ROWS - TAIL_ROWS
        body = [*body[:HEAD_ROWS], f"... {omitted} rows omitted; full data available in code ...", *body[-TAIL_ROWS:]]
    return "\n".join([header, *body])


def render_workbook(sheets: dict[str, pd.DataFrame]) -> str:
    """Render mọi sheet, cách nhau một dòng trống."""
    return "\n\n".join(render_sheet(name, grid) for name, grid in sheets.items())
