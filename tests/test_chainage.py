"""Unit tests for pure-Python chainage parsing and spatial overlap."""

from apps.linking.chainage import (
    chainage_overlap_score,
    extract_chainage_range,
    format_chainage,
    parse_chainage,
)


def test_parse_chainage_variants():
    assert parse_chainage("2+400") == 2400
    assert parse_chainage("CH 2+400") == 2400
    assert parse_chainage("ch2+500") == 2500
    assert parse_chainage("CH 2400") == 2400
    assert parse_chainage("km 2.4") == 2400
    assert parse_chainage("km 1.5") == 1500
    assert parse_chainage("no chainage here") is None


def test_extract_chainage_range():
    assert extract_chainage_range("Laid 120m pipe near ch 2+400") == (2400, 2400)
    assert extract_chainage_range("Hydrotest ch 0+500 to 1+000") == (500, 1000)
    assert extract_chainage_range("Sand bedding between 1+100 and 1+380") == (1100, 1380)
    assert extract_chainage_range("Completed bedding in section 2") == (None, None)


def test_format_chainage():
    assert format_chainage(2400) == "2+400"
    assert format_chainage(50) == "0+050"
    assert format_chainage(None) == "-"


def test_chainage_overlap_score():
    # Inside section 2 (2000..4000)
    assert chainage_overlap_score(2400, 2400, 2000, 4000) == 1.0
    # Range fully inside section 2
    assert chainage_overlap_score(2200, 2800, 2000, 4000) == 1.0
    # Range 50% overlapping section 2
    assert chainage_overlap_score(1500, 2500, 2000, 4000) == 0.5
    # Missing entry chainage -> neutral 0.5
    assert chainage_overlap_score(None, None, 2000, 4000) == 0.5
    # Far outside -> 0.0
    assert chainage_overlap_score(500, 500, 2000, 4000) == 0.0
