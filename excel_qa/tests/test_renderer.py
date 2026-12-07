import datetime as dt

import pandas as pd

from renderer import HEAD_ROWS, format_cell, render_sheet, render_workbook


def grid(rows: list[list]) -> pd.DataFrame:
    cols = [chr(ord("A") + i) for i in range(len(rows[0]))]
    return pd.DataFrame(rows, index=pd.RangeIndex(1, len(rows) + 1), columns=cols, dtype=object)


def test_format_cell_values():
    assert format_cell(None) == ""
    assert format_cell(float("nan")) == ""
    assert format_cell(100.0) == "100"
    assert format_cell(139.724153422) == "139.724153422"
    assert format_cell(dt.datetime(2024, 3, 4)) == "2024-03-04"
    assert format_cell(dt.datetime(2024, 3, 4, 8, 30)) == "2024-03-04 08:30:00"
    assert format_cell("Con-\nstruction") == "Con- struction"
    assert format_cell("a|b") == "a/b"


def test_render_sheet_has_coordinates_and_skips_blank_rows_and_columns():
    g = grid([["Name", None, "Score"], [None, None, None], ["Lan", None, 76]])
    text = render_sheet("People", g)
    lines = text.splitlines()
    assert lines[0] == "### Sheet: People (rows 1-3, cols A-C)"
    assert lines[1] == "1 | A=Name | C=Score"
    assert lines[2] == "3 | A=Lan | C=76"
    assert len(lines) == 3


def test_empty_cells_are_omitted_and_letters_stay_explicit():
    g = grid([["x", None, None, "d"], [None, "b", None, None]])
    assert render_sheet("S", g).splitlines()[1:] == ["1 | A=x | D=d", "2 | B=b"]


def test_large_sheet_is_truncated_with_note():
    g = grid([[i, f"name{i}"] for i in range(1, 201)])
    text = render_sheet("Big", g)
    assert "155 rows omitted; full data available in code" in text
    assert "\n1 | A=1 | B=name1" in text
    assert "\n200 | A=200 | B=name200" in text
    assert "\n100 | A=100 | B=name100" not in text
    assert len(text.splitlines()) == 1 + HEAD_ROWS + 1 + 5


def test_empty_sheet():
    g = grid([[None, None]])
    assert render_sheet("E", g) == "### Sheet: E (empty)"


def test_render_workbook_joins_sheets_with_vietnamese_names():
    text = render_workbook({"Năm 2023": grid([[1]]), "Năm 2024": grid([[2]])})
    assert "### Sheet: Năm 2023" in text
    assert "### Sheet: Năm 2024" in text
    assert text.index("Năm 2023") < text.index("Năm 2024")
