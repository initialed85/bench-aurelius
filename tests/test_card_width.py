"""The card has to fill the window (ticket 5), checked as arithmetic, not vibes.

Ticket 5 asked for the main passage card to take up "maybe 80% / 90% viewport".
Nothing in this repo measured layout before: the render contract checks strings,
the no-audio gate checks absence, and CI has no Chrome -- so a regression back to
the old `min(46rem, 100%)` column would have shipped green. This resolves the
card's own `width` declaration against a spread of viewport widths and asserts
the two things that matter:

  * it is at least 80% of the viewport everywhere (the ask), and
  * it never exceeds main's content box (so it cannot add a horizontal scrollbar,
    which is the failure mode a naive `width: 90vw` inside padded `main` invites).

`scripts/browser-test.sh` measures the same ratio in a real renderer; this is the
layer that can run where there is no Chrome.

Run with:  .venv/bin/python -m pytest tests/ -q
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "web" / "style.css"

# Viewport widths in CSS px: the narrow phone the site has to survive, a tablet,
# the usual laptops, and an ultrawide -- the last is where a broken min() or a
# missing guard would show up first.
VIEWPORTS = [320, 375, 414, 768, 1024, 1280, 1440, 1920, 2560]

REM = 16.0  # the browser default; nothing here overrides font-size on :root

# Ticket 5's ask. The floor is the ask itself; the ceiling is "must not be wider
# than the window", which is what keeps a stray vw term from scrolling sideways.
MIN_SHARE = 0.80
MAX_SHARE = 1.0


def _css() -> str:
    return CSS.read_text(encoding="utf-8")


def rule_body(css: str, selector: str) -> str:
    m = re.search(rf"^{re.escape(selector)}\s*\{{([^}}]*)\}}", css, re.M)
    assert m, f"no {selector} rule in {CSS.name}"
    return m.group(1)


def decl(body: str, prop: str) -> str:
    """One declaration's value. Comments are stripped first: the card's width
    carries a paragraph of rationale directly above it, and `[^;]+` would happily
    swallow the comment's punctuation."""
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    m = re.search(rf"(?:^|[;\n])\s*{re.escape(prop)}\s*:\s*([^;]+);", body)
    assert m, f"no {prop} declaration in rule"
    return m.group(1).strip()


def split_terms(value: str) -> list[str]:
    """Split a CSS value list on commas/whitespace *outside* parentheses.

    Needed because main's padding is `clamp(1rem, 3vw, 2rem) clamp(...) 2.5rem`:
    a plain `.split()` shreds the clamp() arguments into fragments.
    """
    terms, depth, buf = [], 0, ""
    for ch in value:
        depth += ch == "(" or ch == "["
        depth -= ch == ")" or ch == "]"
        if depth == 0 and (ch.isspace() or ch == ","):
            if buf:
                terms.append(buf)
                buf = ""
            continue
        buf += ch
    if buf:
        terms.append(buf)
    return terms


def evaluate(expr: str, vw: float, container: float) -> float:
    """Resolve one width expression to px. Only the constructs used in this file."""
    expr = " ".join(expr.split())
    fn = expr.split("(", 1)[0].strip().lower() if "(" in expr else ""
    if fn in {"min", "max", "clamp"}:
        args, depth, buf = [], 0, ""
        for ch in expr[expr.index("(") + 1 : -1]:
            depth += ch == "("
            depth -= ch == ")"
            if ch == "," and depth == 0:
                args.append(buf)
                buf = ""
            else:
                buf += ch
        args.append(buf)
        vals = [evaluate(a, vw, container) for a in args]
        if fn == "min":
            return min(vals)
        if fn == "max":
            return max(vals)
        lo, mid, hi = vals  # clamp(min, preferred, max)
        return max(lo, min(mid, hi))

    m = re.fullmatch(r"(-?[\d.]+)(px|rem|vw|%)?", expr)
    assert m, f"cannot evaluate width term {expr!r}"
    n, unit = float(m.group(1)), m.group(2) or "px"
    return {"px": n, "rem": n * REM, "vw": n / 100 * vw, "%": n / 100 * container}[unit]


def horizontal_padding(css: str, selector: str, vw: float) -> float:
    """The left/right padding of a rule, resolved in px.

    Shorthands are read positionally: 1 value = all, 2 = vertical + horizontal,
    3 = top + horizontal + bottom, 4 = T R B L. Horizontal is index 1 in every
    case but the one-value form.
    """
    vals = split_terms(decl(rule_body(css, selector), "padding"))
    assert vals, f"{selector} has no padding"
    return evaluate(vals[1] if len(vals) > 1 else vals[0], vw, vw)


def content_box(vw: float) -> float:
    css = _css()
    return vw - 2 * horizontal_padding(css, "main", vw)


@pytest.fixture(scope="module")
def card_width_expr() -> str:
    css = _css()
    return decl(rule_body(css, ".thought"), "width")


@pytest.mark.parametrize("vw", VIEWPORTS)
def test_card_fills_at_least_80_of_the_viewport(card_width_expr: str, vw: float) -> None:
    card = evaluate(card_width_expr, vw, content_box(vw))
    share = card / vw
    assert MIN_SHARE <= share <= MAX_SHARE, (
        f"at {vw:.0f}px the card is {card:.0f}px = {share:.1%} of the viewport "
        f"(want >= {MIN_SHARE:.0%}); width: {card_width_expr}"
    )


@pytest.mark.parametrize("vw", VIEWPORTS)
def test_card_never_overflows_main(card_width_expr: str, vw: float) -> None:
    content = content_box(vw)
    card = evaluate(card_width_expr, vw, content)
    assert card <= content + 0.5, (
        f"at {vw:.0f}px the card is {card:.0f}px inside a {content:.0f}px content "
        f"box -- that is a horizontal scrollbar"
    )


def test_width_tracks_the_window(card_width_expr: str) -> None:
    """The regression this file exists for: a rem-only fixed column."""
    assert "vw" in card_width_expr, (
        f"width: {card_width_expr} never mentions vw, so it cannot track the "
        "window -- ticket 5 asked for a share of the viewport"
    )