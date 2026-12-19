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

# Shown under the attribution of the one invented entry, in both panel states.
# It sits outside the interpretation section on purpose -- see the template.
NOTICE = (
    '<p class="notice" data-invented-notice>Invented appendix \u2014 not Marcus '
    'Aurelius, not George Long.</p>'
)

# Footer credit, per passage. The canonical claim is true for the canonical
# text and false for the appendix, so it cannot be a constant in the template:
# an invented pastiche credited to "George Long · 1862 · public domain" is a
# silent misattribution sitting on the same page as its own disclaimer.
FOOTER_CANONICAL = "George Long translation \u00b7 1862 \u00b7 public domain"
FOOTER_APPENDIX = (
    "Invented pastiche \u00b7 not George Long, not 1862 \u00b7 no public-domain claim"
)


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
    # A per-passage description so a shared deep link preview says what the
    # passage actually is. Truncated on a word boundary; the appendix leads with
    # its invented status rather than pretending to be Long.
    if appendix:
        blurb = f"Appendix · {pid.split('.')[-1]} — an invented later hand, not Marcus Aurelius."
    else:
        snippet = re.sub(r"\s+", " ", p["literal"]).strip()
        if len(snippet) > 150:
            snippet = snippet[:150].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
        blurb = f"{ref} — {snippet}"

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
        "DESCRIPTION": html.escape(blurb, quote=True),
        # The label has to be right in the FIRST paint, not only after a click:
        # a deep link with modern=1 renders the panel open, so the button must
        # already read "Hide interpretation" or it lies about its own state.
        "INTERP_LABEL": "Hide interpretation" if modern_open else "Modern interpretation",
        "APPENDIX_NOTICE": NOTICE if appendix else "",
        "FOOTER": FOOTER_APPENDIX if appendix else FOOTER_CANONICAL,
    }.items():
        out = out.replace("{{" + token + "}}", value)

    out = out.replace("<section class=\"interpretation\" id=\"interpretation\" data-interpretation hidden>",
                      f"<section class=\"interpretation\" id=\"interpretation\" data-interpretation{hidden}>")
    out = out.replace('data-interpretation-toggle aria-expanded="false" aria-controls="interpretation"',
                      f'data-interpretation-toggle aria-expanded="{expanded}" aria-controls="interpretation"')
    # The interpretation is the appendix's, so it must be labelled as invented.
    # This lives in the always-visible attribution block (see APPENDIX_NOTICE),
    # NOT in the interpretation section: that section is `hidden` unless the
    # panel is open, and a disclosure nobody can see is not a disclosure.
    return out


def write_path_map(out: Path, ids: list[str]) -> None:
    """Generate the nginx map that turns ?passage=<id> into a prerendered file.

    Exact-match keys generated from the dataset, on purpose: a regex would let
    $arg_passage carry `../` through to the filesystem, and this runs in the
    request path. With a literal map, only ids that exist can resolve --
    anything else maps to "" and falls back to index.html.

    The modern variant is a separate map so the two combine by string
    concatenation instead of a 976-entry cross product.
    """
    lines = ["# GENERATED by scripts/prerender.py -- do not edit by hand.", ""]

    lines.append("map $arg_passage $passage_base {")
    lines.append("    default        \"\";")
    for pid in ids:
        lines.append(f"    {pid:<12} /p/{pid};")
    lines.append("}")
    lines.append("")

    lines.append("map $arg_modern $passage_variant {")
    lines.append('    default    "";')
    lines.append('    "1"        "--modern";')
    lines.append("}")
    lines.append("")

    lines.append("# nginx.conf joins the two with try_files; an empty base means")
    lines.append("# 'no such passage', which falls back to /index.html so an")
    lines.append("# unknown ?passage= still renders a thought instead of 404ing.")
    lines.append("")

    (out / "nginx-paths.conf").write_text("\n".join(lines) + "\n", encoding="utf-8")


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
    write_path_map(out, ids)
    shutil.copyfile(WEB / "style.css", out / "style.css")
    app_js = WEB / "app.js"
    if app_js.exists():
        shutil.copyfile(app_js, out / "app.js")

    print(f"prerendered {written} passage files + index.html "
          f"({len(ids)} ids, counter {counter}) into {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
