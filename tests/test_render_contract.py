"""Render-contract tests: what the app must *display*, independent of how it renders.

The stack is not decided yet (prerendered-static vs server-rendered are both on
the table), but the rendered strings are the same either way. These tests pin
that contract against data/passages.json so that whichever implementation lands,
it cannot drift from the dataset -- and so that regenerating the dataset (ticket 2
does this routinely) fails loudly here until the contract is rebuilt.

Run with:  .venv/bin/python -m pytest tests/ -q
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data" / "passages.json"
CONTRACT = ROOT / "tests" / "render_contract.json"

ROMAN = [
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII",
    "IX", "X", "XI", "XII", "XIII", "XIV", "XV",
]


@pytest.fixture(scope="module")
def passages() -> list[dict]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def contract() -> dict:
    return json.loads(CONTRACT.read_text(encoding="utf-8"))


def expected_reference(p: dict) -> str:
    """The rule both implementations must follow, stated once here."""
    if p.get("invented") is True:
        return f"Appendix · {p['id'].split('.')[-1]}"
    return f"Book {ROMAN[p['book'] - 1]} · {p['section']}"


def test_contract_exists_and_is_not_empty(contract: dict) -> None:
    assert CONTRACT.exists(), f"{CONTRACT} is missing"
    assert contract["cases"], "contract has no cases"


def test_contract_counter_matches_the_dataset(contract: dict, passages: list[dict]) -> None:
    """The counter is 'N public-domain passages' and must stay honest.

    Canonical only: the invented appendix is excluded from that claim while
    remaining deep-linkable and in the random pool.
    """
    canonical = [p for p in passages if p.get("invented") is not True]
    assert contract["counter_expected"] == len(canonical)
    assert contract["total_expected"] == len(passages)


def test_every_contract_case_matches_the_dataset(contract: dict, passages: list[dict]) -> None:
    """Catches a dataset regeneration that would leave rendered strings stale."""
    by_id = {p["id"]: p for p in passages}
    for case in contract["cases"]:
        pid = case["id"]
        assert pid in by_id, f"contract references {pid} which is not in the dataset"
        p = by_id[pid]
        assert case["reference"] == expected_reference(p), (
            f"{pid}: contract says {case['reference']!r}, dataset implies "
            f"{expected_reference(p)!r} -- regenerate tests/render_contract.json"
        )
        # the appendix is the only entry that carries its own attribution
        assert case["author"] == (p.get("attribution") or "Marcus Aurelius")
        assert case["work"] == "Meditations"
        assert case["invented_notice"] is (p.get("invented") is True), (
            f"{pid}: an invented entry must render an attribution notice"
        )
        assert case["counter_included"] is (p.get("invented") is not True), (
            f"{pid}: public-domain counter membership is wrong"
        )


def test_references_use_the_blessed_shape(contract: dict) -> None:
    """'Book XII · 35' -- title-case book, roman numeral, arabic section.

    The screenshots read all-caps because CSS uppercases them; the DOM text is
    title-case, and a stack that emitted 'BOOK XII · 35' would be wrong.
    """
    for case in contract["cases"]:
        ref = case["reference"]
        if case["invented_notice"]:
            assert re.fullmatch(r"Appendix · \d+", ref), ref
        else:
            assert re.fullmatch(r"Book (?:X{0,3}(?:IX|IV|V?I{0,3})) · \d+", ref), ref
            # never raw arabic book numbers in the rendered reference
            assert not re.search(r"Book \d", ref), ref


def test_every_book_has_a_covered_case(contract: dict) -> None:
    """All twelve books are reachable, so roman numerals are exercised throughout."""
    covered = {c["reference"].split(" ")[1] for c in contract["cases"] if not c["invented_notice"]}
    assert len(covered) >= 12, f"only {len(covered)} books covered: {sorted(covered)}"


def test_appendix_is_deep_linkable_but_not_counted(contract: dict) -> None:
    """Ed approved the appendix in the random pool, clearly marked as invented.

    It must appear (deep link + pool) yet never inflate the public-domain claim.
    """
    appendix = [c for c in contract["cases"] if c["id"].startswith("app.")]
    assert len(appendix) == 1, "exactly one appendix case expected"
    assert appendix[0]["invented_notice"] is True
    assert appendix[0]["counter_included"] is False
