#!/usr/bin/env python3
"""Prerender one HTML file per passage — the whole app, with no app runtime.

The ticket is explicit that reading needs no server ("from prerendered output,
no app runtime"), so the random-pick, the deep link and the interpretation panel
all have to be baked at build time. nginx then does the routing with a rewrite;
this script only writes files.

Output (dist/):
  index.html              a default passage, for a bare GET /
  p/<id>.html             one per passage, interpretation panel closed
  p/<id>--modern.html     same, panel open — so ?modern=1 needs no JS either
  style.css, app.js       copied from web/
  passage-ids.json        every id, for "Another thought" to pick from lazily

Run with:  .venv/bin/python scripts/prerender.py [--out dist]
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "templates" / "passage.html"
DATASET = ROOT / "data" / "passages.json"
WEB = ROOT / "web"

ROMAN = [
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII",
    "IX", "X", "XI", "XII", "XIII", "XIV", "XV",
]

# Only these shapes may reach the filesystem. ids come from our own dataset,
# but the nginx rewrite passes $arg_passage through unsanitised, so the build
# refuses to create anything that could resolve outside p/.
ID_RE = re.compile(r"^(?:[0-9]{1,2}\.[0-9]{1,3}|app\.[0-9]{1,3})$")


def reference_of(p: dict) -> str:
    if p.get("invented") is True:
        return f"Appendix · {p['id'].split('.')[-1]}"
    return f"Book {ROMAN[p['book'] - 1]} · {p['section']}"


def watermark_of(p: dict) -> str:
    """Decorative numeral. The appendix has no book, so no watermark."""
    if p.get("book") is None:
        return ""
    return ROMAN[p["book"] - 1]


def render(template: str, p: dict, counter: int, *, modern_open: bool) -> str:
    appendix = p.get("invented") is True
    pid = p["id"]
    text = html.escape(p["literal"], quote=False)
    modern = html.escape(p.get("modern") or "", quote=False)
    ref = reference_of(p)
    title = f"{ref} — Meditations"

    # The panel is in the document either way (content must not depend on JS);
    # only its open state differs, which is the whole reason two variants exist.
    hidden = "" if modern_open else " hidden"
    expanded = "true" if modern_open else "false"
    pressed = "true" if modern_open else "false"

    out = template
    for token, value in {
        "COUNTER": str(counter),
        "WATERMARK": watermark_of(p),
        "LITERAL": text,
        "MODERN": modern,
        "AUTHOR": html.escape(p.get("attribution") or "Marcus Aurelius", quote=False),
        "REFERENCE": ref,
        "TITLE": html.escape(title, quote=False),
        "CSS_PATH": "/style.css",
        "ID": html.escape(pid, quote=True),
    }.items():
        out = out.replace("{{" + token + "}}", value)

    out = out.replace("<section class=\"interpretation\" data-interpretation hidden>",
                      f"<section class=\"interpretation\" data-interpretation{hidden}>")
    out = out.replace('data-interpretation-toggle aria-expanded="false" aria-controls="interpretation"',
                      f'data-interpretation-toggle aria-expanded="{expanded}" aria-controls="interpretation"')
    # The interpretation is the appendix's, so it must be labelled as invented,
    # not presented as a plain-English gloss on Long's Latin.
    if appendix:
        out = out.replace(
            "<h2>Plain English</h2>",
            "<h2>Plain English</h2>\n        <p class=\"notice\" data-invented-notice>Invented appendix — not Marcus Aurelius, not George Long.</p>",
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist"))
    args = ap.parse_args()
    out = Path(args.out)

    passages = json.loads(DATASET.read_text(encoding="utf-8"))
    template = TEMPLATE.read_text(encoding="utf-8")

    counter = sum(1 for p in passages if p.get("invented") is not True)
    if counter == 0:
        print("refusing to prerender: counter would be zero", file=sys.stderr)
        return 1

    if out.exists():
        shutil.rmtree(out)
    (out / "p").mkdir(parents=True)

    ids, written = [], 0
    for p in passages:
        pid = p["id"]
        if not ID_RE.match(pid):
            print(f"refusing id {pid!r}: not in the expected shape", file=sys.stderr)
            return 1
        for modern in (False, True):
            name = f"{pid}--modern.html" if modern else f"{pid}.html"
            (out / "p" / name).write_text(
                render(template, p, counter, modern_open=modern), encoding="utf-8"
            )
            written += 1
        ids.append(pid)

    # Root serves one passage. Picking a fixed one keeps the build reproducible;
    # randomness lives in app.js so the same image always renders the same bytes.
    first = passages[0]
    (out / "index.html").write_text(
        render(template, first, counter, modern_open=False), encoding="utf-8"
    )

    (out / "passage-ids.json").write_text(
        json.dumps(ids, separators=(",", ":")), encoding="utf-8"
    )
    shutil.copyfile(WEB / "style.css", out / "style.css")
    app_js = WEB / "app.js"
    if app_js.exists():
        shutil.copyfile(app_js, out / "app.js")

    print(f"prerendered {written} passage files + index.html "
          f"({len(ids)} ids, counter {counter}) into {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
