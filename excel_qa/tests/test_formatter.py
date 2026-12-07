import datetime as dt
from decimal import Decimal

import pytest

from formatter import (
    FormatSpec, clean_text, extract_final, format_answer, is_valid, parse_spec, to_decimal,
)


# --- parse_spec: every dev-set pattern plus predicted variants ---
@pytest.mark.parametrize("query, expected", [
    ("Who was the second-youngest person? Answer with only the last name.", FormatSpec()),
    ("What score did they receive? Answer with only the integer score.", FormatSpec(integer=True)),
    ("Is X greater than Y? Answer with only Yes or No.", FormatSpec(yes_no=True)),
    ("Does A exceed B? Provide 'Yes' or 'No'. Answer with only Yes or No.", FormatSpec(yes_no=True)),
    ("Answer with only the integer, without commas or units.", FormatSpec(integer=True, strip_units=True)),
    ("Answer with only the number rounded to two decimal places.", FormatSpec(decimals=2)),
    ("Answer with the three sector names in descending order, separated by a comma and one space, without numbering.",
     FormatSpec(multi=True)),
    ("Answer as two integers in the order `a, b`, separated by a comma and one space, without thousands separators or units.",
     FormatSpec(integer=True, strip_units=True, multi=True)),
    ("Answer as `men, women`, using exactly two decimal places and separating the values with a comma and one space.",
     FormatSpec(decimals=2, multi=True)),
    ("Round to one decimal place.", FormatSpec(decimals=1)),
    ("Give the value to 3 decimal places.", FormatSpec(decimals=3)),
    ("Answer with only the whole number.", FormatSpec(integer=True)),
    ("Answer with only the percentage.", FormatSpec()),
    ("Answer in thousands.", FormatSpec()),
    ("Chỉ trả lời họ tên.", FormatSpec()),
    # đa ngôn ngữ: Public data 2 (vi, fr, ko, zh) và biến thể dự đoán
    ("Chỉ trả lời bằng số với đúng một chữ số thập phân.", FormatSpec(decimals=1)),
    ("Làm tròn đến một chữ số thập phân, chỉ trả lời bằng số, không kèm ký hiệu %.", FormatSpec(decimals=1, strip_units=True)),
    ("Chỉ trả lời bằng số nguyên, không có dấu phẩy.", FormatSpec(integer=True, strip_units=True)),
    ("Làm tròn đến 2 chữ số thập phân.", FormatSpec(decimals=2)),
    ("Répondez uniquement par le nombre avec une décimale, sans le symbole %.", FormatSpec(decimals=1, strip_units=True)),
    ("Arrondissez à deux décimales.", FormatSpec(decimals=2)),
    ("소수점 둘째 자리까지, % 기호 없이 숫자만 답하십시오.", FormatSpec(decimals=2, strip_units=True)),
    ("소수점 이하 1자리로 답하십시오.", FormatSpec(decimals=1)),
    ("소수점 둘째 자리에서 반올림하십시오.", FormatSpec()),  # "làm tròn ở chữ số thứ 2" = 1 chữ số: để LLM tự lo
    ("정수로만 답하십시오.", FormatSpec(integer=True)),
    ("只回答数字，保留一位小数。", FormatSpec(decimals=1)),
    ("请保留两位小数。", FormatSpec(decimals=2)),
    ("只回答整数。", FormatSpec(integer=True)),
    ("Responda solo con el número con dos decimales.", FormatSpec(decimals=2)),
    ("Antworten Sie mit zwei Nachkommastellen.", FormatSpec(decimals=2)),
    ("小数点以下2桁で答えてください。", FormatSpec(decimals=2)),
])
def test_parse_spec(query, expected):
    assert parse_spec(query) == expected


# --- format_answer ---
@pytest.mark.parametrize("value, spec, expected", [
    (3.1374999999999997, FormatSpec(decimals=2), "3.14"),
    ("40.6", FormatSpec(decimals=2), "40.60"),
    ([40.6, 37.6], FormatSpec(decimals=2, multi=True), "40.60, 37.60"),
    ("40.6, 37.6", FormatSpec(decimals=2, multi=True), "40.60, 37.60"),
    (2.675, FormatSpec(decimals=2), "2.68"),               # half-up, Python round() gives 2.67
    ("2.0049999999999999", FormatSpec(decimals=2), "2.01"),  # float noise removed before rounding
    ("7,668", FormatSpec(integer=True, strip_units=True), "7668"),
    (7668.0, FormatSpec(integer=True), "7668"),
    (7667.9999999, FormatSpec(integer=True), "7668"),
    ("7668 people", FormatSpec(integer=True, strip_units=True), "7668"),
    ("34,282, 118,705", FormatSpec(integer=True, strip_units=True, multi=True), "34282, 118705"),
    ([34282, 118705], FormatSpec(integer=True, strip_units=True, multi=True), "34282, 118705"),
    ("No.", FormatSpec(yes_no=True), "No"),
    ("yes, it is greater", FormatSpec(yes_no=True), "Yes"),
    (True, FormatSpec(yes_no=True), "Yes"),
    ("Không", FormatSpec(yes_no=True), "No"),
    (["Manufacturing", "Construction", "Agriculture"], FormatSpec(multi=True),
     "Manufacturing, Construction, Agriculture"),
    ("Manufacturing, Construction, Agriculture", FormatSpec(multi=True),
     "Manufacturing, Construction, Agriculture"),
    ("Food away from home(1)", FormatSpec(), "Food away from home"),
    ("Hospital services(1)(3)", FormatSpec(), "Hospital services"),
    ("Trade balance 3/", FormatSpec(), "Trade balance"),
    ("Con- struction", FormatSpec(), "Construction"),
    ("ANSWER: Ngo", FormatSpec(), "Ngo"),
    ("**Airline fares**", FormatSpec(), "Airline fares"),
    ('"Leisure and hospitality"', FormatSpec(), "Leisure and hospitality"),
    ("35 hours and over", FormatSpec(), "35 hours and over"),
    ("83.0", FormatSpec(), "83"),
    (83, FormatSpec(), "83"),
    (dt.datetime(2024, 3, 4), FormatSpec(), "2024-03-04"),
    ("2024-03-04", FormatSpec(), "2024-03-04"),
    ("12.5%", FormatSpec(), "12.5%"),
    ("Leisure and hospitality", FormatSpec(strip_units=True), "Leisure and hospitality"),
    ("Let me compute.\nThe sum is 5.\nANSWER: 134", FormatSpec(integer=True), "134"),
    (None, FormatSpec(), ""),
])
def test_format_answer(value, spec, expected):
    assert format_answer(value, spec) == expected


def test_to_decimal_strict_and_loose():
    assert to_decimal("1,234") == Decimal("1234")
    assert to_decimal("3.10%") == Decimal("3.10")
    assert to_decimal("$5") == Decimal("5")
    assert to_decimal("35 hours and over") is None
    assert to_decimal("35 hours and over", allow_units=True) == Decimal("35")
    assert to_decimal("34282, 118705") is None
    assert to_decimal(True) is None
    assert to_decimal(float("nan")) is None
    assert to_decimal(2.5) == Decimal("2.5")


def test_clean_text_keeps_abbreviation_dot():
    assert clean_text("Sep.") == "Sep."
    assert clean_text("  Leisure   and hospitality. ") == "Leisure and hospitality"


@pytest.mark.parametrize("answer, spec, ok", [
    ("", FormatSpec(), False),
    ("Ngo", FormatSpec(), True),
    ("Yes", FormatSpec(yes_no=True), True),
    ("maybe", FormatSpec(yes_no=True), False),
    ("7668", FormatSpec(integer=True), True),
    ("about seven thousand", FormatSpec(integer=True), False),
    ("40.60, 37.60", FormatSpec(decimals=2, multi=True), True),
    ("40.60, n/a", FormatSpec(decimals=2, multi=True), False),
])
def test_is_valid(answer, spec, ok):
    assert is_valid(answer, spec) is ok


def test_extract_final():
    assert extract_final("thinking...\nANSWER: 76") == "76"
    assert extract_final("ANSWER: 1\nwait\n**ANSWER:** 2") == "** 2"
    assert extract_final("no marker\n\n42\n") == "42"
    assert extract_final("") == ""


@pytest.mark.parametrize("value, expected", [
    (3.1399999999999997, "3.14"),
    (0.1 + 0.2, "0.3"),
    (2.5, "2.5"),
    (1e-05, "0.00001"),
])
def test_float_noise_removed_without_format_instruction(value, expected):
    assert format_answer(value, FormatSpec()) == expected


@pytest.mark.parametrize("value, expected", [
    ("Leisure\nand\nhospitality", "Leisure and hospitality"),
    ("Con-\nstruction", "Construction"),
    ("Public\nadminis-\ntration", "Public administration"),
])
def test_multiline_labels_are_joined_not_truncated(value, expected):
    assert format_answer(value, FormatSpec()) == expected
