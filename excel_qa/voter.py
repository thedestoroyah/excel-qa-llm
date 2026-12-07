"""Bỏ phiếu đa số giữa các ứng viên đã format, so sánh theo nghĩa chứ không theo cách viết."""
import re
from dataclasses import dataclass

from formatter import clean_text, to_decimal

_PART_SPLIT = re.compile(r",\s+")


@dataclass(frozen=True)
class Candidate:
    """Một ứng viên: đáp án đã format, nguồn ("code0", "code1", ..., "direct") và code sinh ra nó (nếu có)."""

    answer: str
    source: str
    code: str = ""


def semantic_key(answer: str) -> tuple:
    """Khoá so sánh theo nghĩa: tách theo ", ", số so bằng Decimal (3.1 = 3.10 = 3.10%), chữ so không phân biệt hoa thường."""
    return tuple(_part_key(part) for part in _PART_SPLIT.split(answer))


def _part_key(part: str) -> tuple:
    number = to_decimal(part)
    return ("n", number) if number is not None else ("s", clean_text(part).casefold())


def top_groups(candidates: list[Candidate]) -> list[list[Candidate]]:
    """Gom ứng viên theo semantic_key và trả về các nhóm đông nhất.

    Returns:
        Danh sách nhóm đồng hạng (một nhóm = thắng, nhiều nhóm = hoà, cần judge); rỗng khi không có ứng viên.
    """
    groups: dict[tuple, list[Candidate]] = {}
    for candidate in candidates:
        groups.setdefault(semantic_key(candidate.answer), []).append(candidate)
    if not groups:
        return []
    best = max(len(g) for g in groups.values())
    # phần tử đầu nhóm là đáp án đại diện: ưu tiên bản còn dấu "%" (sort ổn định nên các trường hợp khác giữ thứ tự nguồn)
    return [sorted(g, key=lambda c: "%" not in c.answer) for g in groups.values() if len(g) == best]


def fallback_choice(groups: list[list[Candidate]]) -> Candidate:
    """Chọn khi judge không dùng được: nhóm có code0 (nhiệt độ 0, ổn định nhất), không có thì nhóm đầu tiên."""
    for group in groups:
        if any(c.source == "code0" for c in group):
            return group[0]
    return groups[0][0]
