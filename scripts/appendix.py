#!/usr/bin/env python3
"""The one approved, non-canonical entry: the appendix pastiche.

This is **not** George Long, **not** Marcus Aurelius and **not** public domain
in the same sense as the rest of the dataset. Ed approved including it verbatim
on 2026-12-19 (via slack #dog-shit); the wording below is his, character for
character, including "Thursday" - "that's where the marble cracks".

It is marked `invented: true` with an attribution so it can never be mistaken
for canonical text, counted among public-domain passages, or served as though
it were Marcus. `scripts/validate_passages.py` enforces that it is the only
such entry and that its text has not drifted.

Usage:
    python3 scripts/appendix.py                      # append to data/passages.json
    python3 scripts/appendix.py --check              # verify it is already correct
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

APPENDIX_ID = "app.428"
APPENDIX_ATTRIBUTION = "Marcus Aurelius Minor, an invented later hand"
APPENDIX_LITERAL = (
    "When thou callest into a room and another man answers, consider first "
    "whether thou didst name the man thou soughtest. If thou namedst him and "
    "he is silent, consider whether he is able to answer. A bell may be heard "
    "in a house where the oil is spent. Leave word at the door, and go about "
    "thy work. The oil returns on Thursday."
)
APPENDIX_MODERN = (
    "If the wrong Codex answers, check who you tagged. If the right one stays "
    "quiet, it might have got your message and run out of credits. Leave a note "
    "and get on with your day. Credits reset Thursday."
)
# Field order matters for a readable diff; book/section are null because the
# entry belongs to no book and has no canonical section number.
APPENDIX = {
    "id": APPENDIX_ID,
    "book": None,
    "section": None,
    "literal": APPENDIX_LITERAL,
    "modern": APPENDIX_MODERN,
    "invented": True,
    "attribution": APPENDIX_ATTRIBUTION,
}


def is_appendix(passage: dict) -> bool:
    return passage.get("invented") is True or passage.get("id") == APPENDIX_ID


def append(passages: list[dict]) -> list[dict]:
    """Return `passages` with the appendix entry present exactly once, at the end."""
    out = [p for p in passages if not is_appendix(p)]
    out.append(dict(APPENDIX))
    return out


def check(passages: list[dict]) -> list[str]:
    """Problems with the appendix entry as it appears in `passages`."""
    errors: list[str] = []
    entries = [p for p in passages if is_appendix(p)]
    if len(entries) != 1:
        errors.append(f"expected exactly 1 appendix entry, found {len(entries)}")
    for entry in entries:
        if entry.get("id") != APPENDIX_ID:
            errors.append(f"appendix id is {entry.get('id')!r}, expected {APPENDIX_ID!r}")
        if entry.get("invented") is not True:
            errors.append("appendix is missing invented: true")
        if entry.get("attribution") != APPENDIX_ATTRIBUTION:
            errors.append(f"appendix attribution is {entry.get('attribution')!r}")
        if entry.get("literal") != APPENDIX_LITERAL:
            errors.append("appendix literal text has drifted from the approved wording")
        if entry.get("modern") != APPENDIX_MODERN:
            errors.append("appendix modern text has drifted from the approved wording")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--passages", default="data/passages.json")
    ap.add_argument("--check", action="store_true", help="do not write; report problems")
    args = ap.parse_args()

    path = Path(args.passages)
    passages = json.loads(path.read_text(encoding="utf-8"))

    if args.check:
        errors = check(passages)
        for err in errors:
            print(f"FAIL: {err}")
        if not errors:
            print(f"OK: {APPENDIX_ID} present and verbatim")
        return 1 if errors else 0

    updated = append(passages)
    path.write_text(json.dumps(updated, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{APPENDIX_ID} present in {path}: {len(updated)} entries "
          f"({len(updated) - 1} canonical + 1 invented)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
