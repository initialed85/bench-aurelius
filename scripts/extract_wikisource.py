#!/usr/bin/env python3
"""Extract George Long's *Meditations* (1862 text, 1873 revision) into
canonical numbered passages.

Source of truth: en.wikisource.org, "The Thoughts of the Emperor Marcus
Aurelius Antoninus" - Long's own translation, transcribed with its
per-book section numbering. That numbering is the division the dataset uses:
Book I 1-17, II 1-17, III 1-16, IV 1-51, V 1-36, VI 1-59, VII 1-75,
VIII 1-61, IX 1-42, X 1-38, XI 1-39, XII 1-36 = 487 passages.

The extractor keeps the printed text of each numbered section and drops
editorial apparatus: reference notes, figure captions, page artefacts and the
book-end "composed at X" location notes. Paragraphs that the edition continues
without a new number are joined to the section they belong to.

Usage:
    python3 scripts/extract_wikisource.py --out data/literal.json
    python3 scripts/extract_wikisource.py --report          # per-book stats
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

BOOKS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
BASE = "https://en.wikisource.org/w/index.php"
TITLE = "The_Thoughts_of_the_Emperor_Marcus_Aurelius_Antoninus/Book_{}"

# Templates that carry no passage text at all.
DROP_CONTENT = {
    "header", "ref", "refn", "note", "sidenote", "notelist", "reflist",
    "see", "see also", "main", "main other", "file", "gallery", "clear",
    "hide", "gap", "bar", "rule", "nbsp", "pp", "smaller", "x-smaller",
    "right", "left", "engine", "blockquote", "quote", "qp", "qi", "q",
    "hanging", "toc", "toclimit", "numbered", "anchor",
}
# Templates that are layout wrappers: drop the wrapper, keep the content.
KEEP_CONTENT = {
    "c", "center", "center block", "left block", "right block", "larger",
    "x-larger", "sc", "em", "strong", "dropinitial", "indent", "float",
    "dotted", "wst-hangall", "font", "fontcolor", "rgb",
}


def _split_args(body: str) -> list[str]:
    args, depth, cur = [], 0, ""
    for ch in body:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "|" and depth == 0:
            args.append(cur)
            cur = ""
        else:
            cur += ch
    args.append(cur)
    return args


def resolve_templates(text: str) -> str:
    """Recursively unwrap {{...}} templates, keeping content for layout
    wrappers and dropping apparatus templates entirely."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text.startswith("{{", i):
            depth, j = 0, i
            while j < n:
                if text.startswith("{{", j):
                    depth += 1
                    j += 2
                elif text.startswith("}}", j):
                    depth -= 1
                    j += 2
                    if depth == 0:
                        break
                else:
                    j += 1
            inner = text[i + 2:j - 2]
            args = _split_args(inner)
            name = re.sub(r"^(template:|tl:|:)", "", args[0]).strip().lower()
            base = name.split("/")[0].strip()
            if base in DROP_CONTENT and base not in KEEP_CONTENT:
                i = j
                continue
            if base == "dropinitial" and len(args) > 1:
                out.append(args[1])                                  # raised initial
                if len(args) > 2:
                    out.append(resolve_templates(args[2]))
            elif len(args) > 1:
                out.append(resolve_templates(" ".join(a for a in args[1:] if a)))
            i = j
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def clean_wikitext(wt: str) -> str:
    wt = re.sub(r"(?s)<ref[^>]*/>", " ", wt)
    wt = re.sub(r"(?s)<ref.*?</ref>", " ", wt)
    wt = re.sub(r"(?s)<!--.*?-->", " ", wt)
    wt = wt.replace("'''", "").replace("''", "")
    wt = resolve_templates(wt)
    wt = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", wt)
    wt = re.sub(r"\[\s*(?:\d+|[aivxl]+|[Nn]\d*)\s*\]", " ", wt)      # note markers
    wt = wt.replace("†", " ").replace("‡", " ")                      # dagger markers
    wt = re.sub(r"(?i)<br\s*/?>", " ", wt)
    # Stripping a footnote that sat against punctuation leaves the punctuation
    # stranded behind a space ("giddiness<ref>...</ref> ;" -> "giddiness ;").
    # Long's text never spaces before punctuation, so pull it back up. Requires
    # whitespace on both sides so that ellipses and spaced dashes survive:
    # "text ... more" and "word - word" are untouched.
    wt = re.sub(r"\s+([;:,.!?])(?=\s|$)", r"\1 ", wt)
    return wt


def parse_book(wt: str) -> list[dict]:
    """Return [{'section': n, 'text': ...}] numbered 1..max, contiguous."""
    dc = wt.find("{{dropinitial|")
    if dc < 0:
        raise SystemExit("book page has no drop-cap: cannot locate section 1")
    txt = clean_wikitext(wt[dc:])
    txt = re.split(r"(?m)^==\s*(?:Footnotes|Notes|Index|External links)\s*==", txt)[0]

    blocks = [re.sub(r"\s+", " ", b).strip() for b in re.split(r"\n\s*\n+", txt)]
    blocks = [b for b in blocks if b]

    # Book-end location notes ("Among the Quadi at the Granua.",
    # "This in Carnuntum.") are apparatus, not passage text: the edition sets
    # them as a short unnumbered paragraph after a book's last numbered section
    # and hangs an explanatory footnote off it. Two things make this easy to
    # get wrong: in the wikitext the paragraph comes *first* and its <ref>
    # after, and an unnumbered paragraph is merged into the section above it,
    # so the note must be dropped from the block list before sections are
    # assembled - popping it off the section list afterwards would delete the
    # whole last section. Only trailing blocks are considered: short verse
    # lines inside a book are passage text, and some of them carry footnotes.
    keep = list(range(len(blocks)))

    def inside_center_block(pos: int) -> bool:
        """True if `pos` falls inside a {{center block|...}} - i.e. quoted verse.

        Book-end location notes are plain paragraphs; short quoted lines that
        carry a source reference ("So is the race of men." - Homer) are verse
        set in a centred block and are passage text, never apparatus.
        """
        head = wt[:pos]
        return head.rfind("{{center block|") > head.rfind("}}")

    def hosts_footnote(block: str) -> bool:
        """True if the source hangs a plain-prose <ref> off this paragraph.

        Matched against the raw wikitext with a window rather than by requiring
        the <ref> to sit right against a truncated prefix: the note's own tail
        ("...Granua.") comes between them, and a short note would otherwise
        match only by accident.
        """
        for needle in (re.escape(block), re.escape(block[:12])):
            for m in re.finditer(needle, wt):
                if inside_center_block(m.start()):
                    continue
                if "<ref" in wt[m.end():m.end() + len(block) + 60]:
                    return True
        return False

    while keep:
        tail = blocks[keep[-1]]
        if re.match(r"^\d{1,3}\.\s", tail) or len(tail.split()) > 12:
            break
        if not hosts_footnote(tail):
            break
        keep.pop()
    blocks = [blocks[i] for i in keep]

    sections: list[dict] = []
    for idx, blk in enumerate(blocks):
        m = re.match(r"^(\d{1,3})\.\s+(.*)$", blk)
        if m:
            sections.append({"section": int(m.group(1)), "text": m.group(2).strip()})
        elif not sections:
            sections.append({"section": 1, "text": blk})             # the drop-cap
        else:
            sections[-1]["text"] = (sections[-1]["text"] + " " + blk).strip()

    for s in sections:
        s["text"] = re.sub(r"\s+", " ", s["text"]).strip()
        # The edition sets the opening word of each book in small caps, so the
        # raised initial and the rest of the word are stored separately and both
        # come out upper case: "{{dropinitial|T}}HE substance" -> "THE".
        m = re.match(r"^([A-Z]{2,})(\s+\S.*)$", s["text"])
        if m and re.search(r"\s[a-z]", m.group(1) + m.group(2)):
            s["text"] = m.group(1)[0] + m.group(1)[1:].lower() + m.group(2)
    sections = [s for s in sections if s["text"]]

    nums = [s["section"] for s in sections]
    gaps = [n for n in range(1, (max(nums) if nums else 0) + 1) if n not in set(nums)]
    if gaps:
        raise SystemExit(f"numbering gaps {gaps} - refusing to guess a division")
    return sections


def fetch_book(roman: str, cache: Path, refresh: bool) -> str:
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"Book_{roman}.wiki"
    if refresh or not path.exists():
        url = f"{BASE}?title={TITLE.format(roman)}&action=raw"
        req = urllib.request.Request(url, headers={"User-Agent": "bench-aurelius-dataset/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            path.write_bytes(resp.read())
    return path.read_text(encoding="utf-8")


def extract(cache: Path, refresh: bool = False) -> list[dict]:
    passages = []
    for idx, roman in enumerate(BOOKS, start=1):
        for s in parse_book(fetch_book(roman, cache, refresh)):
            passages.append({
                "id": f"{idx}.{s['section']}",
                "book": idx,
                "section": s["section"],
                "literal": s["text"],
                "modern": "",
            })
    return passages


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache-dir", default="/tmp/aurelius-ws")
    ap.add_argument("--out", default="-")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    passages = extract(Path(args.cache_dir), args.refresh)
    if args.report:
        for b in range(1, 13):
            sel = [p for p in passages if p["book"] == b]
            print(f"book {b:>2}: sections={len(sel):>3} words={sum(len(p['literal'].split()) for p in sel):>5}")
        print(f"TOTAL passages: {len(passages)}  words: {sum(len(p['literal'].split()) for p in passages)}")

    if args.out == "-":
        json.dump(passages, sys.stdout, indent=1, ensure_ascii=False)
        print()
    else:
        Path(args.out).write_text(json.dumps(passages, indent=1, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
        print(f"wrote {len(passages)} passages to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
