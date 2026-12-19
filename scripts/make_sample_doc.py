#!/usr/bin/env python3
"""Render docs/interpretation-sample.md - a deterministic spot-check sample.

One passage per book (the middle section of that book's division), so a reader
can eyeball whether the modern restatement tracks Long's wording without
reading all 487. Passages that stress the extractor - editorial supplements,
Greek, quoted sources - are listed separately.

Usage:
    python3 scripts/make_sample_doc.py [--passages data/passages.json]
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

# Passages that exercise something unusual in the source text.
STRESS_PASSAGES = ["1-1", "8-57", "11-31", "12-36"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--passages", default="data/passages.json")
    ap.add_argument("--out", default="docs/interpretation-sample.md")
    args = ap.parse_args()

    passages = json.loads(Path(args.passages).read_text(encoding="utf-8"))
    by_book: dict[int, list[dict]] = {}
    for p in passages:
        by_book.setdefault(p["book"], []).append(p)

    selected: list[dict] = []
    for book in sorted(by_book):
        rows = by_book[book]
        selected.append(rows[math.ceil(len(rows) / 2) - 1])
    picked = {p["id"] for p in selected}
    for pid in STRESS_PASSAGES:
        if pid not in picked:
            match = next((p for p in passages if p["id"] == pid), None)
            if match:
                selected.append(match)
    selected.sort(key=lambda p: (p["book"], p["section"]))

    lines = [
        "# Interpretation sample",
        "",
        "A deterministic spot-check of the modern restatements: the middle section of",
        "every book, plus passages that stress the source text (editorial supplements,",
        "Greek, quoted sources). Regenerate with `python3 scripts/make_sample_doc.py`.",
        "",
        "The literal column is George Long's translation exactly as published; anything",
        "in square brackets is an editorial supplement in the source, not the model's.",
        "",
    ]
    for p in selected:
        lines += [
            f"## {p['id']} - Book {p['book']}, section {p['section']}",
            "",
            "**Literal (George Long, 1862)**",
            "",
            f"> {p['literal']}",
            "",
            "**Modern interpretation**",
            "",
            f"> {p['modern']}",
            "",
        ]
    Path(args.out).write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {args.out} with {len(selected)} passages: "
          + ", ".join(p["id"] for p in selected))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
