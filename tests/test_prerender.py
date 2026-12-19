"""Tests for the prerendered output: what actually ships, checked as HTML.

The render contract says what must be displayed; these tests prove the build
actually displays it. They run the real prerenderer into a temp directory, so a
regression in scripts/prerender.py fails here rather than in production.

Run with:  .venv/bin/python -m pytest tests/ -q
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PRERENDER = ROOT / "scripts" / "prerender.py"
CONTRACT = ROOT / "tests" / "render_contract.json"


@pytest.fixture(scope="module")
def dist(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("dist")
    r = subprocess.run(
        [sys.executable, str(PRERENDER), "--out", str(out)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"prerender failed: {r.stderr}"
    return out


@pytest.fixture(scope="module")
def contract() -> dict:
    return json.loads(CONTRACT.read_text(encoding="utf-8"))


def read(dist: Path, name: str) -> str:
    f = dist / "p" / name
    assert f.exists(), f"{name} was not prerendered"
    return f.read_text(encoding="utf-8")


def test_every_passage_is_prerendered_in_both_panel_states(dist: Path) -> None:
    """A deep link must resolve without JS, so the closed and open variants both ship.

    `?modern=1` opens the panel; with no runtime to run it, that has to be a file.
    """
    ids = json.loads((dist / "passage-ids.json").read_text(encoding="utf-8"))
    assert len(ids) == 488, f"expected 488 ids, got {len(ids)}"
    missing = [
        f"{pid}{suffix}.html"
        for pid in ids
        for suffix in ("", "--modern")
        if not (dist / "p" / f"{pid}{suffix}.html").exists()
    ]
    assert not missing, f"{len(missing)} missing, e.g. {missing[:5]}"


def test_passage_text_is_in_the_initial_html(dist: Path) -> None:
    """The acceptance bar: first paint contains the passage without JS."""
    dataset = json.loads((ROOT / "data" / "passages.json").read_text(encoding="utf-8"))
    by_id = {p["id"]: p for p in dataset}
    # sample across the dataset rather than one convenient passage
    for pid in ("1.1", "7.40", "12.35", "app.428"):
        page = read(dist, f"{pid}.html")
        assert html.escape(by_id[pid]["literal"], quote=False) in page, (
            f"{pid}: literal text is not present verbatim in the prerendered HTML"
        )
        assert html.escape(by_id[pid]["modern"], quote=False) in page, (
            f"{pid}: interpretation missing -- the panel must not depend on JS for content"
        )


def test_counter_is_the_real_canonical_count(dist: Path, contract: dict) -> None:
    page = read(dist, "1.1.html")
    m = re.search(r"data-counter>(\d+)<", page)
    assert m, "no counter in the page"
    assert int(m.group(1)) == contract["counter_expected"] == 487


def test_reference_format_matches_the_contract(dist: Path, contract: dict) -> None:
    by_id = {c["id"]: c for c in contract["cases"]}
    for case in contract["cases"]:
        page = read(dist, f"{case['id']}.html")
        m = re.search(r'data-reference>([^<]+)<', page)
        assert m, f"{case['id']}: no reference element"
        assert m.group(1) == case["reference"], (
            f"{case['id']}: page says {m.group(1)!r}, contract says {case['reference']!r}"
        )
        assert html.escape(case["author"], quote=False) in page


def test_modern_variant_opens_the_panel_and_the_closed_one_does_not(dist: Path) -> None:
    """The only difference between the two files is the panel state."""
    closed = read(dist, "7.40.html")
    opened = read(dist, "7.40--modern.html")

    closed_panel = re.search(r'<section class="interpretation"[^>]*>', closed)
    opened_panel = re.search(r'<section class="interpretation"[^>]*>', opened)
    assert "hidden" in closed_panel.group(0), "default variant must ship the panel closed"
    assert "hidden" not in opened_panel.group(0), "?modern=1 variant must ship it open"

    assert 'aria-expanded="false"' in closed
    assert 'aria-expanded="true"' in opened


def test_appendix_is_marked_as_invented_in_the_output(dist: Path) -> None:
    """app.428 is in the random pool and deep-linkable, but never passed off as Long."""
    page = read(dist, "app.428.html")
    assert "Invented appendix" in page, "appendix must say it is invented"
    assert "Marcus Aurelius Minor" in page, "appendix must carry its own attribution"
    assert "Appendix · 428" in page

    # and the canonical pages must not claim it
    assert "Invented appendix" not in read(dist, "12.35.html")


def test_root_serves_a_passage_without_a_query_string(dist: Path) -> None:
    """A bare GET / must render, not 404 or require JS."""
    index = (dist / "index.html")
    assert index.exists(), "no index.html for GET /"
    text = index.read_text(encoding="utf-8")
    assert "data-counter" in text
    assert re.search(r'<p>[^<]{40,}</p>', text), "no passage text in index.html"


def test_no_audio_in_the_shipped_output(dist: Path) -> None:
    """The gate is enforced on source; this re-checks the artefact itself."""
    offenders = []
    for f in list(dist.rglob("*.html")) + [dist / "app.js", dist / "style.css"]:
        if not f.exists():
            continue
        low = f.read_text(encoding="utf-8", errors="ignore").lower()
        for bad in ("<audio", "<video", ".mp3", "audiocontext", "soundtrack"):
            if bad in low:
                offenders.append(f"{f.name}: {bad}")
    assert not offenders, f"audio in shipped output: {offenders[:10]}"


def test_output_is_deterministic(dist: Path, tmp_path_factory) -> None:
    """Same dataset in, same bytes out -- reproducible builds, cacheable images."""
    other = tmp_path_factory.mktemp("dist2")
    subprocess.run(
        [sys.executable, str(PRERENDER), "--out", str(other)],
        capture_output=True, text=True, check=True,
    )
    a = sorted(p.name for p in (dist / "p").iterdir())
    b = sorted(p.name for p in (other / "p").iterdir())
    assert a == b
    assert (dist / "index.html").read_bytes() == (other / "index.html").read_bytes()
    assert (dist / "p" / "7.40.html").read_bytes() == (other / "p" / "7.40.html").read_bytes()


def test_ids_cannot_escape_the_output_directory(dist: Path) -> None:
    """The nginx rewrite passes $arg_passage through, so the build must not create
    anything reachable by traversal. Ids are constrained to a strict shape."""
    names = {p.name for p in (dist / "p").iterdir()}
    assert all(re.fullmatch(r"(?:[0-9]{1,2}\.[0-9]{1,3}|app\.[0-9]{1,3})(?:--modern)?\.html", n)
               for n in names), "an id produced a non-conforming filename"
    assert not any("/" in n or ".." in n for n in names)


def test_hostile_characters_are_escaped_not_injected() -> None:
    """Escaping is insurance against a future dataset, not against this one.

    No passage in the committed data contains <, > or & (checked), so dropping
    html.escape() would pass every other test here. That is exactly why it needs
    its own assertion: if ticket 2 ever regenerates the dataset with an ampersand
    or an angle bracket, unescaped text would corrupt the page or inject markup.
    """
    sys.path.insert(0, str(ROOT / "scripts"))
    import prerender

    template = (ROOT / "templates" / "passage.html").read_text(encoding="utf-8")
    hostile = {
        "id": "1.1", "book": 1, "section": 1,
        "literal": 'a <b>bold</b> & "quoted" <script>alert(1)</script>',
        "modern": "50% & 5 < 6 > 4",
    }
    out = prerender.render(template, hostile, 487, modern_open=False)

    assert "<script>alert(1)</script>" not in out, "raw script tag survived escaping"
    assert "&lt;b&gt;bold&lt;/b&gt;" in out, "angle brackets were not escaped"
    assert "&amp;" in out, "ampersand was not escaped"
    # the escaped text must still be present and readable, just inert
    assert "a &lt;b&gt;bold&lt;/b&gt;" in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out


def test_passage_id_is_escaped_for_use_in_an_attribute() -> None:
    """The id is emitted into data-passage-id=\"...\"; a quote there would break out."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import prerender

    template = (ROOT / "templates" / "passage.html").read_text(encoding="utf-8")
    out = prerender.render(template, {"id": '1" onmouseover="x', "book": 1, "section": 1,
                                      "literal": "t", "modern": "m"}, 487, modern_open=False)
    assert 'data-passage-id="1&quot; onmouseover=&quot;x"' in out
