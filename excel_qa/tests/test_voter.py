from voter import Candidate, fallback_choice, semantic_key, top_groups


def c(answer, source="code1", code=""):
    return Candidate(answer, source, code)


def test_numeric_keys_ignore_formatting():
    assert semantic_key("3.1") == semantic_key("3.10") == semantic_key("3.10%")
    assert semantic_key("1,234") == semantic_key("1234")
    assert semantic_key("3.1") != semantic_key("3.14")


def test_text_keys_ignore_case_and_footnotes():
    assert semantic_key("Airline fares") == semantic_key("airline fares(1)")
    assert semantic_key("40.60, 37.60") == semantic_key("40.6, 37.6")
    assert semantic_key("Ngo") != semantic_key("Nguyen")


def test_majority_wins():
    groups = top_groups([c("76", "code0"), c("76.0", "code1"), c("77", "direct")])
    assert len(groups) == 1
    assert groups[0][0].answer == "76"


def test_tie_returns_all_top_groups_in_order():
    groups = top_groups([c("Lan", "code0"), c("Minh", "direct")])
    assert [g[0].answer for g in groups] == ["Lan", "Minh"]


def test_empty_candidates():
    assert top_groups([]) == []


def test_fallback_prefers_code0_group():
    groups = [[c("Minh", "direct")], [c("Lan", "code0")]]
    assert fallback_choice(groups).answer == "Lan"


def test_fallback_without_code0_takes_first_group():
    groups = [[c("Minh", "code1")], [c("Lan", "direct")]]
    assert fallback_choice(groups).answer == "Minh"


def test_group_representative_keeps_percent_sign():
    groups = top_groups([c("12.5", "code0"), c("12.5%", "direct"), c("12.5%", "code1")])
    assert len(groups) == 1
    assert groups[0][0].answer == "12.5%"
