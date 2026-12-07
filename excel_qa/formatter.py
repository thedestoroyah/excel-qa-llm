"""Chuẩn hoá đáp án bằng luật: lưới an toàn phía sau phần định dạng do LLM tự làm.

Luật chỉ can thiệp khi nhận ra mẫu chắc chắn; mẫu lạ thì giữ nguyên đáp án.
"""
import datetime as dt
import math
import re
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

# số đếm viết bằng chữ: en, vi, fr, es, de, zh, ko (câu hỏi tập ẩn có thể ở nhiều ngôn ngữ)
_WORD_NUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "một": 1, "hai": 2, "ba": 3, "bốn": 4,
    "un": 1, "une": 1, "deux": 2, "trois": 3,
    "una": 1, "dos": 2, "tres": 3,
    "einer": 1, "eine": 1, "zwei": 2, "drei": 3,
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "첫째": 1, "둘째": 2, "셋째": 3, "넷째": 4,
}
_N = "(\\d+|" + "|".join(sorted(_WORD_NUM, key=len, reverse=True)) + ")"
_YES_NO = re.compile(r"\byes['\"]?\s+or\s+['\"]?no\b", re.I)
_INTEGER = re.compile(
    r"\b(?:integers?|whole numbers?|số nguyên|(?:nombres?\s+)?entiers?|(?:número\s+)?enteros?|ganzen?\s+Zahl)\b|整数|정수",
    re.I,
)
_DECIMALS = [re.compile(p, re.I) for p in (
    rf"\b{_N}\s+(?:decimal\s+places?|decimal(?:es)?|décimales?|Nachkommastellen?|Dezimalstellen?)\b",
    rf"\b{_N}\s+(?:chữ\s+)?số\s+(?:thập\s+phân|sau\s+dấu\s+(?:phẩy|chấm))",
    rf"(?:保留|小数点后)\s*{_N}\s*位",
    rf"小数点以下\s*{_N}\s*桁",
    rf"소수점\s*(?:이하\s*)?{_N}\s*(?:번째\s*)?자리(?!\s*에서)",  # "...자리에서 반올림" = làm tròn tại chữ số đó: bỏ qua
)]
_STRIP_UNITS = re.compile(
    r"without (?:thousands separators|commas|units)|\bno (?:commas|units)\b"
    r"|không\s+(?:có\s+|kèm\s+)?(?:dấu\s+phẩy|đơn\s+vị|ký\s+hiệu)|sans\s+(?:le\s+symbole|virgules?|unités?|séparateurs?)"
    r"|sin\s+(?:comas|unidades|el\s+símbolo)|ohne\s+(?:Einheit|Komma|Tausendertrennzeichen)"
    r"|(?:기호|단위|쉼표)\s*없이|不(?:带|含|要|加)",
    re.I,
)
_MULTI = re.compile(
    r"separat\w*\b[^.]*?\bcomma|\b(?:two|three|four|five)\s+(?:integers|numbers|values|names|\w+\s+names)\b", re.I
)
_NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)"
_STRICT_NUM = re.compile(rf"^\s*[$€£]?\s*({_NUMBER})\s*%?\s*$")
_LOOSE_NUM = re.compile(rf"^\s*[$€£]?\s*({_NUMBER})\s*(?:%|[A-Za-z][A-Za-z .]*)?\s*$")
_ANSWER_PREFIX = re.compile(r"^\s*\**\s*(?:final\s+)?answer\s*\**\s*[:：]\s*\**\s*", re.I)
_FINAL_LINE = re.compile(r"(?:final\s+)?answer\**\s*[:：]\s*(.+)", re.I)
_FOOTNOTE = re.compile(r"(?:\s*\(\d+\))+$|\s+\d+/$")
_HYPHEN_BREAK = re.compile(r"([a-z])-\s+([a-z])")
_MULTI_SPLIT = re.compile(r",\s+")
_YES = {"yes", "true", "có", "đúng", "y"}
_NO = {"no", "false", "không", "sai", "n"}
_NOISE_EXPONENT = -9  # sai số float nhị phân nằm sau chữ số thập phân thứ 9


@dataclass(frozen=True)
class FormatSpec:
    """Yêu cầu định dạng tách từ câu hỏi: Yes/No, số nguyên, số chữ số thập phân, bỏ đơn vị, nhiều giá trị."""

    yes_no: bool = False
    integer: bool = False
    decimals: int | None = None
    strip_units: bool = False
    multi: bool = False


def parse_spec(query: str) -> FormatSpec:
    """Đọc chỉ dẫn định dạng trong câu hỏi (en, vi, fr, es, de, zh, ja, ko).

    Args:
        query: nội dung câu hỏi.

    Returns:
        FormatSpec; không nhận ra mẫu nào thì mọi cờ đều tắt. Có số chữ số thập phân thì `integer` luôn False.
    """
    match = next((m for m in (p.search(query) for p in _DECIMALS) if m), None)
    decimals = None
    if match:
        word = match.group(1).lower()
        decimals = int(word) if word.isdigit() else _WORD_NUM[word]
    return FormatSpec(
        yes_no=bool(_YES_NO.search(query)),
        integer=bool(_INTEGER.search(query)) and decimals is None,
        decimals=decimals,
        strip_units=bool(_STRIP_UNITS.search(query)),
        multi=bool(_MULTI.search(query)),
    )


def to_decimal(value, allow_units: bool = False) -> Decimal | None:
    """Chuyển giá trị thành Decimal để so sánh hoặc làm tròn chính xác.

    Args:
        value: int, float, Decimal hoặc chuỗi (dấu phẩy hàng nghìn bị bỏ; cho phép `$`, `€`, `£`, `%`).
        allow_units: True thì chấp nhận đơn vị chữ phía sau ("12 million"); False thì chỉ nhận số thuần.

    Returns:
        Decimal, hoặc None khi không phải số (bool, NaN/inf, chuỗi có chữ).
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value)) if math.isfinite(value) else None
    if not isinstance(value, str):
        return None
    pattern = _LOOSE_NUM if allow_units else _STRICT_NUM
    match = pattern.match(value.replace(",", ""))
    return Decimal(match.group(1)) if match else None


def clean_text(text: str) -> str:
    """Làm sạch đáp án văn bản: bỏ `ANSWER:`, dấu nháy bao quanh, chú thích cuối `(1)`/`3/`,
    nối từ bị ngắt dòng (`Con- struction`), gộp khoảng trắng, bỏ dấu chấm cuối câu dài."""
    s = _ANSWER_PREFIX.sub("", text.strip()).strip().strip("`*").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1]
    s = _HYPHEN_BREAK.sub(r"\1\2", s)
    s = " ".join(s.split())
    s = _FOOTNOTE.sub("", s).strip().rstrip(",;:").strip()
    if len(s.split()) >= 3:  # câu dài bỏ dấu chấm cuối; viết tắt ngắn như "Sep." thì giữ
        s = s.rstrip(".")
    return s


def extract_final(text: str) -> str:
    """Lấy đáp án từ văn bản có suy luận: dòng `ANSWER:` cuối cùng, không có thì dòng không rỗng cuối cùng."""
    matches = _FINAL_LINE.findall(text)
    if matches:
        return matches[-1].strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def format_answer(value, spec: FormatSpec) -> str:
    """Đưa một ứng viên (giá trị từ sandbox hoặc văn bản của LLM) về dạng nộp bài.

    Args:
        value: chuỗi, số, ngày, bool, hoặc list/tuple (nối bằng ", ").
        spec: kết quả parse_spec của câu hỏi.

    Returns:
        Chuỗi đáp án; làm tròn half-up bằng Decimal, Yes/No chuẩn hoá. Không khớp luật nào thì trả về văn bản đã làm sạch.
    """
    if isinstance(value, (list, tuple)):
        single = replace(spec, multi=False)
        return ", ".join(format_answer(v, single) for v in value)
    text = value if isinstance(value, str) else _scalar_to_text(value)
    if "\n" in text.strip() and _FINAL_LINE.search(text):  # có suy luận kèm dòng ANSWER; nhãn nhiều dòng (không có ANSWER) để clean_text nối lại
        text = extract_final(text)
    text = clean_text(text)
    if spec.multi and _MULTI_SPLIT.search(text):
        single = replace(spec, multi=False)
        return ", ".join(format_answer(part, single) for part in _MULTI_SPLIT.split(text))
    if spec.yes_no:
        return _yes_no(text) or text
    if spec.integer or spec.decimals is not None or spec.strip_units:
        number = to_decimal(text, allow_units=True)
        return _format_number(_denoise(number), spec) if number is not None else text
    if re.fullmatch(r"-?\d+\.0+", text):
        return text.split(".")[0]
    return text


def is_valid(answer: str, spec: FormatSpec) -> bool:
    """Đáp án đã format có đúng dạng câu hỏi yêu cầu không (voter loại ứng viên sai dạng); chuỗi rỗng luôn False."""
    if not answer:
        return False
    if spec.yes_no:
        return answer in ("Yes", "No")
    if spec.integer or spec.decimals is not None:
        parts = _MULTI_SPLIT.split(answer) if spec.multi else [answer]
        return all(to_decimal(p) is not None for p in parts)
    return True


def _scalar_to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        return str(int(value)) if value.is_integer() else f"{_denoise(Decimal(repr(value))).normalize():f}"
    if isinstance(value, Decimal):
        return f"{value:f}"
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(sep=" ")
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value)


def _yes_no(text: str) -> str | None:
    words = re.findall(r"[^\W\d_]+", text.lower())
    if not words:
        return None
    if words[0] in _YES:
        return "Yes"
    if words[0] in _NO:
        return "No"
    return None


def _denoise(number: Decimal) -> Decimal:
    """Bỏ nhiễu float nhị phân (2.0049999999999999 -> 2.005) trước khi làm tròn lần cuối."""
    if number.as_tuple().exponent < _NOISE_EXPONENT:
        return number.quantize(Decimal(1).scaleb(_NOISE_EXPONENT), rounding=ROUND_HALF_UP)
    return number


def _format_number(number: Decimal, spec: FormatSpec) -> str:
    if spec.decimals is not None:
        return f"{number.quantize(Decimal(1).scaleb(-spec.decimals), rounding=ROUND_HALF_UP):f}"
    if spec.integer or number == number.to_integral_value():
        return str(int(number.quantize(Decimal(1), rounding=ROUND_HALF_UP)))
    return f"{number:f}"
