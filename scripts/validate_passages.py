#!/usr/bin/env python3
"""Validate data/passages.json against the dataset contract.

Checks, in order:
  1. shape        - JSON array of objects carrying the contract fields
  2. types        - id/literal/modern are non-empty strings; book/section ints
                    for canonical entries, null for the appendix entry
  3. ids          - "<book>.<section>" (or "app.428"), URL-safe, unique
  4. division     - books 1..12 present; sections contiguous from 1 per book;
                    per-book counts equal the canonical Long division
  5. appendix     - at most one entry may be flagged `invented`, it must be the
                    approved pastiche verbatim, and no canonical entry may carry
                    `invented` or `attribution`
  6. text hygiene - no wiki/HTML/footnote apparatus left in the text, no
                    obvious commentary in the modern restatement

The canonical count is derived from EXPECTED_SECTION_COUNTS below - that is the
single place to change if the shipped division ever changes. The appendix entry
is counted separately and never towards the canonical total.

Usage:
    python3 scripts/validate_passages.py [data/passages.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import appendix  # noqa: E402  (the approved non-canonical entry)

# The canonical section division of George Long's translation, as numbered by
# the edition itself (see docs/PROVENANCE.md). 487 passages in total.
EXPECTED_SECTION_COUNTS = {
    1: 17, 2: 17, 3: 16, 4: 51, 5: 36, 6: 59, 7: 75,
    8: 61, 9: 42, 10: 38, 11: 39, 12: 36,
}
EXPECTED_TOTAL = sum(EXPECTED_SECTION_COUNTS.values())

FIELDS = {"id", "book", "section", "literal", "modern"}

# Artefacts that mean markup leaked into the text rather than Long's wording.
APPARATUS_PATTERNS = [
    (r"\{\{|\}\}", "wikitable markup"),
    (r"<[a-zA-Z/][^>]*>", "HTML tag"),
    (r"†|‡", "footnote dagger"),
    (r"\[\s*\d+\s*\]", "note reference"),
    (r"\b2em\b|\b3em\b", "CSS length left in text"),
    (r"\s+[;:,.!?](?=\s|$)", "punctuation stranded by a stripped footnote"),
    (r"\[\s*(?:https?://|\w+:\S*\.\w+)\]", "raw link"),
    (r"^(?:THE THOUGHTS|MARCUS AURELIUS ANTONINUS|\d{1,3})\.", "title artefact"),
]
# Phrases that signal the model commented instead of restating. Kept narrow on
# purpose: "Here is what ..." and similar openings are ordinary prose.
COMMENTARY_PATTERNS = [
    r"\bin this passage\b",
    r"^\s*(?:this|the) (?:passage|quote|quotation|text)\b",
    r"\bthe author (?:is|means|wants|wishes|advises)\b",
    r"\bmarcus aurelius\b",
    r"\bit is (?:important to note|worth noting)\b",
    r"^\s*here[, ](?:we see|the author|marcus)",
]


def validate(passages: object, require_appendix: bool = True) -> list[str]:
    """Return a list of human-readable problems; empty means valid."""
    errors: list[str] = []
    if not isinstance(passages, list):
        return [f"top level is {type(passages).__name__}, expected a list"]

    seen_ids: dict[str, int] = {}
    per_book: dict[int, list[int]] = {}
    appendix_entries: list[tuple[int, dict]] = []

    for n, p in enumerate(passages):
        where = f"passage[{n}]"
        if not isinstance(p, dict):
            errors.append(f"{where}: expected an object, got {type(p).__name__}")
            continue
        invented = p.get("invented") is True
        allowed = FIELDS | ({"invented", "attribution"} if invented else {"invented"})
        extra = set(p) - allowed
        missing = FIELDS - set(p)
        if missing:
            errors.append(f"{where}: missing fields {sorted(missing)}")
        if extra:
            errors.append(f"{where}: unexpected fields {sorted(extra)}")
        if not invented:
            if "invented" in p and p["invented"] is not False:
                errors.append(f"{where}: invented must be true only on the appendix entry")
            if "attribution" in p:
                errors.append(f"{where}: invented/attribution are appendix-only; "
                              f"a canonical entry must not carry them")
        if missing or extra:
            continue
        if invented:
            appendix_entries.append((n, p))

        book, section = p["book"], p["section"]
        if not invented:
            if not isinstance(book, int) or isinstance(book, bool):
                errors.append(f"{where}: book must be an int, got {book!r}")
            if not isinstance(section, int) or isinstance(section, bool):
                errors.append(f"{where}: section must be an int, got {section!r}")
        elif book is not None or section is not None:
            errors.append(f"{where}: the appendix entry must not claim a book/section "
                          f"(got {book!r}/{section!r})")
        for field in ("id", "literal", "modern"):
            value = p[field]
            if not isinstance(value, str):
                errors.append(f"{where}: {field} must be a string, got {type(value).__name__}")
            elif not value.strip():
                errors.append(f"{where}: {field} is empty")
        if errors and not isinstance(p.get("id"), str):
            continue

        pid = p["id"]
        if not isinstance(pid, str) or not re.fullmatch(r"[a-z0-9]+(?:\.[a-z0-9]+)*", pid):
            errors.append(f"{where}: id {pid!r} is not URL-safe (<book>.<section>)")
        if pid in seen_ids:
            errors.append(f"{where}: duplicate id {pid!r} (first at index {seen_ids[pid]})")
        else:
            seen_ids[pid] = n
        if not invented and isinstance(book, int) and isinstance(section, int):
            if pid != f"{book}.{section}":
                errors.append(f"{where}: id {pid!r} does not match book/section {book}.{section}")
            per_book.setdefault(book, []).append(section)

            for field in ("literal", "modern"):
                text = p[field]
                if not isinstance(text, str):
                    continue
                for pattern, label in APPARATUS_PATTERNS:
                    if re.search(pattern, text, flags=re.I | re.M):
                        errors.append(f"{where}: {field} contains {label}: {pattern!r}")
                if field == "modern":
                    for pattern in COMMENTARY_PATTERNS:
                        if re.search(pattern, text, flags=re.I):
                            errors.append(f"{where}: modern reads as commentary, not a restatement: {pattern!r}")
                            break
            words = len(p["literal"].split())
            if words < 5:
                errors.append(f"{where}: literal is only {words} words - probably a fragment")
            modern_words = len(p["modern"].split())
            if modern_words and modern_words > words * 4 + 40:
                errors.append(f"{where}: modern ({modern_words} words) is far longer than "
                              f"literal ({words} words)")

    for book in range(1, 13):
        sections = sorted(per_book.get(book, []))
        if not sections:
            errors.append(f"book {book}: no passages")
            continue
        expected = EXPECTED_SECTION_COUNTS[book]
        if len(sections) != expected:
            errors.append(f"book {book}: {len(sections)} sections, canonical division has {expected}")
        gaps = [s for s in range(1, expected + 1) if s not in set(sections)]
        if gaps:
            errors.append(f"book {book}: missing sections {gaps}")
        dupes = sorted({s for s in sections if sections.count(s) > 1})
        if dupes:
            errors.append(f"book {book}: duplicated sections {dupes}")

    unexpected = sorted(set(per_book) - set(EXPECTED_SECTION_COUNTS))
    if unexpected:
        errors.append(f"unexpected books present: {unexpected}")
    canonical = len(passages) - len(appendix_entries)
    if canonical != EXPECTED_TOTAL:
        errors.append(f"{canonical} canonical passages, canonical division has {EXPECTED_TOTAL}")

    # The appendix entry: exactly the approved pastiche, flagged, and the only
    # entry allowed to be flagged. Text is compared verbatim so neither the
    # joke nor its attribution can drift silently.
    if len(appendix_entries) > 1:
        errors.append(f"{len(appendix_entries)} invented entries, expected at most 1 "
                      f"(id {appendix.APPENDIX_ID})")
    if require_appendix and not appendix_entries:
        errors.append("no invented appendix entry: the shipped dataset must carry exactly "
                      f"one (id {appendix.APPENDIX_ID}); run scripts/appendix.py")
    for n, entry in appendix_entries:
        where = f"passage[{n}]"
        for err in appendix.check([entry]):
            errors.append(f"{where}: {err}")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("passages", nargs="?", default="data/passages.json")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--allow-no-appendix", action="store_true",
                    help="validate a canonical-only file (e.g. straight out of the extractor)")
    args = ap.parse_args()

    path = Path(args.passages)
    try:
        passages = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"FAIL: cannot read {path}: {exc}")
        return 1

    errors = validate(passages, require_appendix=not args.allow_no_appendix)
    if errors:
        print(f"FAIL {path}: {len(errors)} problem(s)")
        for err in errors[:60]:
            print(f"  - {err}")
        if len(errors) > 60:
            print(f"  ... and {len(errors) - 60} more")
        return 1

    if not args.quiet:
        canonical = [p for p in passages if p.get("invented") is not True]
        invented = [p for p in passages if p.get("invented") is True]
        filled = sum(1 for p in canonical if (p.get("modern") or "").strip())
        words = sum(len(p["literal"].split()) for p in canonical)
        extra = f", plus {len(invented)} invented appendix entr{'y' if len(invented) == 1 else 'ies'}" \
            if invented else ""
        print(f"OK {path}: {len(canonical)} canonical passages across 12 books, "
              f"{words} literal words, {filled} with modern text{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
