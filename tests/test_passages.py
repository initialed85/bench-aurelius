"""Contract tests for data/passages.json.

Run with:  python3 -m pytest tests/ -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import appendix as appendix_mod  # noqa: E402
from validate_passages import (  # noqa: E402
    EXPECTED_SECTION_COUNTS,
    EXPECTED_TOTAL,
    validate,
)

DATASET = ROOT / "data" / "passages.json"


@pytest.fixture(scope="module")
def passages() -> list[dict]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def canonical(passages: list[dict]) -> list[dict]:
    return [p for p in passages if p.get("invented") is not True]


@pytest.fixture(scope="module")
def invented(passages: list[dict]) -> list[dict]:
    return [p for p in passages if p.get("invented") is True]


def test_dataset_exists_and_is_populated(canonical: list[dict]) -> None:
    assert DATASET.exists(), f"{DATASET} is missing"
    assert len(canonical) == EXPECTED_TOTAL


def test_dataset_has_no_contract_violations(passages: list[dict]) -> None:
    errors = validate(passages)
    assert not errors, "dataset validation failed:\n" + "\n".join(f"  - {e}" for e in errors[:40])


def test_every_book_present_with_canonical_count(canonical: list[dict]) -> None:
    counts: dict[int, int] = {}
    for p in canonical:
        counts[p["book"]] = counts.get(p["book"], 0) + 1
    assert counts == EXPECTED_SECTION_COUNTS


def test_sections_are_contiguous_from_one_per_book(canonical: list[dict]) -> None:
    by_book: dict[int, list[int]] = {}
    for p in canonical:
        by_book.setdefault(p["book"], []).append(p["section"])
    for book, sections in by_book.items():
        assert sorted(sections) == list(range(1, len(sections) + 1)), f"book {book} has gaps"


def test_ids_are_unique_and_dotted_book_section(passages: list[dict], canonical: list[dict]) -> None:
    ids = [p["id"] for p in passages]
    assert len(set(ids)) == len(ids), "duplicate ids"
    for p in passages:
        assert "." in p["id"], f"{p['id']!r} is not <book>.<section>"
    for p in canonical:
        assert p["id"] == f"{p['book']}.{p['section']}"


def test_ids_are_url_safe_and_match_the_app_deep_link(passages: list[dict]) -> None:
    """The app deep-links passages as ?passage=<book>.<section>; ids must survive a URL."""
    import re
    from urllib.parse import quote

    for p in passages:
        assert re.fullmatch(r"[a-z0-9]+(?:\.[a-z0-9]+)*", p["id"]), f"{p['id']!r} is not URL-safe"
        assert quote(p["id"], safe="") == p["id"], f"{p['id']!r} is not URL-safe unescaped"


def test_every_passage_has_literal_and_modern_text(passages: list[dict]) -> None:
    for p in passages:
        assert p["literal"].strip(), f"{p['id']} has no literal text"
        assert p["modern"].strip(), f"{p['id']} has no modern text"


def test_modern_is_a_restatement_not_a_copy(canonical: list[dict]) -> None:
    unchanged = [p["id"] for p in canonical if p["modern"].strip() == p["literal"].strip()]
    assert not unchanged, f"these passages were copied verbatim: {unchanged[:10]}"


def test_literal_text_is_english_and_substantive(canonical: list[dict]) -> None:
    for p in canonical:
        words = p["literal"].split()
        assert len(words) >= 5, f"{p['id']} literal is a fragment: {p['literal']!r}"
        letters = sum(1 for ch in p["literal"] if ch.isalpha())
        assert letters / max(len(p["literal"]), 1) > 0.6, f"{p['id']} looks garbled: {p['literal'][:80]!r}"


# --- the appendix entry -----------------------------------------------------


def test_there_is_exactly_one_invented_entry(invented: list[dict]) -> None:
    assert len(invented) == 1, f"expected exactly 1 invented entry, got {len(invented)}"
    assert invented[0]["id"] == appendix_mod.APPENDIX_ID


def test_appendix_is_verbatim_the_approved_text(invented: list[dict]) -> None:
    assert not appendix_mod.check(invented), "\n".join(appendix_mod.check(invented))
    entry = invented[0]
    assert entry["invented"] is True
    assert entry["attribution"] == appendix_mod.APPENDIX_ATTRIBUTION
    assert entry["book"] is None and entry["section"] is None


def test_no_canonical_entry_is_flagged_invented(canonical: list[dict]) -> None:
    for p in canonical:
        assert "invented" not in p or p["invented"] is False, f"{p['id']} is flagged invented"
        assert "attribution" not in p, f"{p['id']} carries an attribution"


def test_validator_rejects_an_unflagged_appendix_copy(canonical: list[dict]) -> None:
    """If the joke entry lost its flag it must fail validation, not slip through."""
    smuggled = [dict(p) for p in canonical] + [
        {**appendix_mod.APPENDIX, "invented": False, "attribution": None,
         "book": 12, "section": 37}
    ]
    assert validate(smuggled), "validator accepted an unflagged appendix entry"


def test_validator_rejects_a_drifted_appendix(canonical: list[dict]) -> None:
    drifted = [dict(p) for p in canonical] + [{**appendix_mod.APPENDIX, "modern": "Credits reset never."}]
    errors = validate(drifted)
    assert any("drifted" in e for e in errors), errors


def test_validator_rejects_a_second_invented_entry(canonical: list[dict]) -> None:
    doubled = [dict(p) for p in canonical] + [dict(appendix_mod.APPENDIX) for _ in range(2)]
    assert validate(doubled), "validator accepted two invented entries"


def test_extractor_round_trips_the_committed_dataset() -> None:
    """The committed dataset must equal a fresh extraction from the source."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from extract_wikisource import extract

    cache = Path("/tmp/aurelius-ws")
    if not cache.exists():
        pytest.skip("wikisource cache not present; run scripts/extract_wikisource.py once")
    fresh = extract(cache)
    committed = [p for p in json.loads(DATASET.read_text(encoding="utf-8"))
                 if p.get("invented") is not True]
    assert [p["id"] for p in fresh] == [p["id"] for p in committed]
    assert [p["literal"] for p in fresh] == [p["literal"] for p in committed]
