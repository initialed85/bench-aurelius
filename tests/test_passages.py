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

from validate_passages import (  # noqa: E402
    EXPECTED_SECTION_COUNTS,
    EXPECTED_TOTAL,
    validate,
)

DATASET = ROOT / "data" / "passages.json"


@pytest.fixture(scope="module")
def passages() -> list[dict]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


def test_dataset_exists_and_is_populated(passages: list[dict]) -> None:
    assert DATASET.exists(), f"{DATASET} is missing"
    assert len(passages) == EXPECTED_TOTAL


def test_dataset_has_no_contract_violations(passages: list[dict]) -> None:
    errors = validate(passages)
    assert not errors, "dataset validation failed:\n" + "\n".join(f"  - {e}" for e in errors[:40])


def test_every_book_present_with_canonical_count(passages: list[dict]) -> None:
    counts: dict[int, int] = {}
    for p in passages:
        counts[p["book"]] = counts.get(p["book"], 0) + 1
    assert counts == EXPECTED_SECTION_COUNTS


def test_sections_are_contiguous_from_one_per_book(passages: list[dict]) -> None:
    by_book: dict[int, list[int]] = {}
    for p in passages:
        by_book.setdefault(p["book"], []).append(p["section"])
    for book, sections in by_book.items():
        assert sorted(sections) == list(range(1, len(sections) + 1)), f"book {book} has gaps"


def test_ids_are_unique_and_derived_from_book_section(passages: list[dict]) -> None:
    ids = [p["id"] for p in passages]
    assert len(set(ids)) == len(ids), "duplicate ids"
    for p in passages:
        assert p["id"] == f"{p['book']}-{p['section']}"


def test_every_passage_has_literal_and_modern_text(passages: list[dict]) -> None:
    for p in passages:
        assert p["literal"].strip(), f"{p['id']} has no literal text"
        assert p["modern"].strip(), f"{p['id']} has no modern text"


def test_modern_is_a_restatement_not_a_copy(passages: list[dict]) -> None:
    unchanged = [p["id"] for p in passages if p["modern"].strip() == p["literal"].strip()]
    assert not unchanged, f"these passages were copied verbatim: {unchanged[:10]}"


def test_literal_text_is_english_and_substantive(passages: list[dict]) -> None:
    for p in passages:
        words = p["literal"].split()
        assert len(words) >= 5, f"{p['id']} literal is a fragment: {p['literal']!r}"
        letters = sum(1 for ch in p["literal"] if ch.isalpha())
        assert letters / max(len(p["literal"]), 1) > 0.6, f"{p['id']} looks garbled: {p['literal'][:80]!r}"


def test_extractor_round_trips_the_committed_dataset() -> None:
    """The committed dataset must equal a fresh extraction from the source."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from extract_wikisource import extract

    cache = Path("/tmp/aurelius-ws")
    if not cache.exists():
        pytest.skip("wikisource cache not present; run scripts/extract_wikisource.py once")
    fresh = extract(cache)
    committed = json.loads(DATASET.read_text(encoding="utf-8"))
    assert [p["id"] for p in fresh] == [p["id"] for p in committed]
    assert [p["literal"] for p in fresh] == [p["literal"] for p in committed]
