import datetime as dt
from pathlib import Path

import pytest

from excel_loader import load_workbook
from helpers import make_xlsx

REAL_DATA = Path(__file__).resolve().parents[2] / "Public data 1" / "xlsx_files"


@pytest.fixture(autouse=True)
def _clear_cache():
    load_workbook.cache_clear()


def test_grid_uses_excel_coordinates(tmp_path):
    path = make_xlsx(tmp_path / "a.xlsx", {"S": [["Name", "Score"], ["Lan", 76]]})
    grid = load_workbook(str(path))["S"]
    assert list(grid.columns) == ["A", "B"]
    assert list(grid.index) == [1, 2]
    assert grid.loc[2, "A"] == "Lan"
    assert grid.loc[2, "B"] == 76


def test_merged_cells_repeat_top_left_value(tmp_path):
    rows = [["No", "Name", None, None], [None, "First", "Middle", "Last"]]
    path = make_xlsx(tmp_path / "m.xlsx", {"S": rows}, merges={"S": ["B1:D1", "A1:A2"]})
    grid = load_workbook(str(path))["S"]
    assert [grid.loc[1, c] for c in "BCD"] == ["Name", "Name", "Name"]
    assert grid.loc[2, "A"] == "No"


def test_simple_reference_formula_is_resolved(tmp_path):
    path = make_xlsx(tmp_path / "f.xlsx", {"S": [["Month", "September"], ["Copy", "=B1"]]})
    assert load_workbook(str(path))["S"].loc[2, "B"] == "September"


def test_cross_sheet_reference_chain_is_resolved(tmp_path):
    path = make_xlsx(tmp_path / "x.xlsx", {
        "Data": [[2024, "=A1"]],
        "View": [["=Data!B1"]],
    })
    assert load_workbook(str(path))["View"].loc[1, "A"] == 2024


def test_complex_formula_kept_as_text(tmp_path):
    path = make_xlsx(tmp_path / "c.xlsx", {"S": [[1], [2], ["=SUM(A1:A2)"]]})
    assert load_workbook(str(path))["S"].loc[3, "A"] == "=SUM(A1:A2)"


def test_strings_stripped_and_blank_becomes_none(tmp_path):
    path = make_xlsx(tmp_path / "s.xlsx", {"S": [["  Con-\nstruction  ", "   "]]})
    grid = load_workbook(str(path))["S"]
    assert grid.loc[1, "A"] == "Con-\nstruction"
    assert grid.loc[1, "B"] is None


def test_dates_stay_datetime(tmp_path):
    path = make_xlsx(tmp_path / "d.xlsx", {"S": [[dt.datetime(2024, 3, 4)]]})
    assert load_workbook(str(path))["S"].loc[1, "A"] == dt.datetime(2024, 3, 4)


def test_all_sheets_loaded_in_order(tmp_path):
    path = make_xlsx(tmp_path / "w.xlsx", {"Năm 2023": [[1]], "Năm 2024": [[2]]})
    assert list(load_workbook(str(path))) == ["Năm 2023", "Năm 2024"]


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_workbook(str(tmp_path / "missing.xlsx"))


@pytest.mark.skipif(not REAL_DATA.exists(), reason="public data not present")
def test_real_file_formula_cell():
    grid = load_workbook(str(REAL_DATA / "p4_t02.xlsx"))["Monsumtable"]
    assert grid.loc[9, "H"] == "September"
    assert grid.loc[4, "G"] == pytest.approx(174.428419723)
