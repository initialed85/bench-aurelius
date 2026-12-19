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


def test_validator_requires_the_appendix_entry(canonical: list[dict]) -> None:
    """The shipped dataset must carry it; a canonical-only file must say so explicitly."""
    assert validate(canonical), "validator accepted a dataset with no appendix entry"
    assert not validate(canonical, require_appendix=False)


# --- book-end location notes ------------------------------------------------

# Long's edition closes Books I and II with an editorial note saying where the
# passage group was composed. It is apparatus, not Marcus, and must not leak
# into the text (it did, once: 1.17 and 2.17 ended with it).
LOCATION_NOTES = ("Among the Quadi at the Granua", "This in Carnuntum")


def test_no_location_note_leaks_into_the_dataset(canonical: list[dict]) -> None:
    for p in canonical:
        for note in LOCATION_NOTES:
            assert note not in p["literal"], f"{p['id']} literal ends with apparatus: {note}"
            assert note.lower() not in p["modern"].lower(), \
                f"{p['id']} modern paraphrases apparatus: {note}"


def test_extractor_drops_a_trailing_location_note() -> None:
    """The note goes, and the section it followed survives intact."""
    wikitext = '''{{dropinitial|T}}HE substance of my life was from my grandfather Verus.

2. Beginnings are not always auspicious, but the commencement is half divine.

3. Never lose this power of calling the gods to help you.

This in Carnuntum.<ref>Carnuntum was a town of Pannonia.</ref>

==Footnotes==
{{reflist}}
'''
    from extract_wikisource import parse_book

    sections = parse_book(wikitext)
    assert [s["section"] for s in sections] == [1, 2, 3]
    assert sections[-1]["text"] == "Never lose this power of calling the gods to help you."


def test_extractor_keeps_quoted_verse_that_carries_a_source_note() -> None:
    """Short verse lines are passage text even when the source footnotes them."""
    wikitext = '''{{dropinitial|T}}HE substance of my life.

2. To him who is penetrated by true principles even the briefest precept is sufficient.

{{center block|
"Leaves, some the wind scatters on the ground—<br />
So is the race of men."<ref>Homer, Il., {{sc|vi.}} 146.</ref>
}}
'''
    from extract_wikisource import parse_book

    sections = parse_book(wikitext)
    assert [s["section"] for s in sections] == [1, 2]
    assert "So is the race of men." in sections[-1]["text"]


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


# --- the generator must never truncate the dataset ---------------------------

def test_per_book_run_does_not_truncate_the_dataset(tmp_path: Path,
                                                     passages: list[dict]) -> None:
    """`--book N` narrows what is generated, never what is written back.

    It used to filter the passage list and write that subset back, so one
    per-book run left 36 of 488 entries and dropped app.428.
    """
    import subprocess

    dataset = passages
    target = tmp_path / "passages.json"
    target.write_text(json.dumps(dataset, indent=1, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    cache = tmp_path / "modern.jsonl"
    cache.write_text("".join(
        json.dumps({"id": p["id"], "modern": p["modern"]}, ensure_ascii=False) + "\n"
        for p in dataset if p["modern"]
    ), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "generate_modern.py"),
         "--passages", str(target), "--cache", str(cache), "--book", "7"],
        capture_output=True, text=True, timeout=300,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]

    out = json.loads(target.read_text(encoding="utf-8"))
    assert len(out) == len(dataset), f"per-book run wrote {len(out)} of {len(dataset)} entries"
    assert {p["id"] for p in out} == {p["id"] for p in dataset}, "ids were lost or reordered"
    assert "app.428" in {p["id"] for p in out}, "the appendix entry was dropped"
    assert out == dataset, "a per-book run altered text it was not asked to touch"


def test_fresh_per_book_run_keeps_other_books_cached(tmp_path: Path,
                                                     passages: list[dict]) -> None:
    """`--fresh --book N` prunes that book's checkpoint, not the whole cache."""
    from generate_modern import load_checkpoint, prune_checkpoint

    cache = tmp_path / "modern.jsonl"
    cache.write_text("".join(
        json.dumps({"id": p["id"], "modern": p["modern"]}, ensure_ascii=False) + "\n"
        for p in passages
    ), encoding="utf-8")
    book7 = {p["id"] for p in passages if p["book"] == 7}

    done = prune_checkpoint(cache, book7)

    assert not (book7 & set(done)), "pruned ids survived in the checkpoint"
    assert len(done) == len(passages) - len(book7)
    assert load_checkpoint(cache) == done, "checkpoint file and returned map disagree"


def test_a_changed_literal_is_not_served_from_a_stale_cache_entry(
        passages: list[dict]) -> None:
    """The cache records the literal it restated, so extractor fixes propagate."""
    from generate_modern import literal_fingerprint, stale_ids

    done = {p["id"]: (p["modern"], literal_fingerprint(p["literal"])) for p in passages}
    assert not stale_ids(passages, done), "unmodified literals reported as stale"

    edited = [dict(p) for p in passages]
    edited[0]["literal"] += " Among the Quadi at the Granua."
    assert stale_ids(edited, done) == {edited[0]["id"]}, \
        "a literal that changed under a stable id was not marked stale"

    legacy = {i: (m, None) for i, (m, _) in done.items()}
    assert not stale_ids(edited, legacy), "pre-fingerprint records should still be trusted"
