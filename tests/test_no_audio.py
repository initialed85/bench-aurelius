"""The no-audio gate: a hard requirement, so it gets a machine-checked proof.

The ticket asks for "no audio anywhere" as a hard requirement, and the
friend's original site has a soundtrack toggle that must NOT be cloned. That
is easy to satisfy by accident and just as easy to break by accident -- a
copied component, an ambient mp3 "for atmosphere", a WebAudio sting on the
theme toggle. This test is stack-agnostic: it greps the web assets that
actually ship, whatever builds them.

Run with:  .venv/bin/python -m pytest tests/ -q
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Directories that can end up in the served payload. Anything the app ships is
# scanned; dataset tooling and design references are not part of the app.
SCAN_ROOTS = ["web", "dist", "static", "public", "templates"]

# A media element, a media file reference, or a WebAudio entry point.
FORBIDDEN = [
    (r"<\s*audio\b", "audio element"),
    (r"<\s*video\b", "video element"),
    (r"\.mp3\b", "mp3 reference"),
    (r"\.ogg\b", "ogg reference"),
    (r"\.wav\b", "wav reference"),
    (r"\.m4a\b", "m4a reference"),
    (r"\baudio(?:context|Context)\b", "WebAudio"),
    (r"\bcreateMediaElementSource\b", "media element source"),
    (r"background-?(?:music|soundtrack|song)", "soundtrack reference"),
    (r"play\s*\(\s*\)\s*;?\s*//.*sound", "play() with sound intent"),
]

# The footer of the original carries a music credit; ours must not.
FORBIDDEN_TEXT = [
    (r"soundtrack", "soundtrack credit"),
    (r"creative\s*commons", "creative commons credit"),
    (r"scottbuckley", "original site's musician credit"),
]

COMPILED = [(re.compile(p, re.I), why) for p, why in FORBIDDEN + FORBIDDEN_TEXT]


def shipped_files() -> list[Path]:
    out: list[Path] = []
    for name in SCAN_ROOTS:
        base = ROOT / name
        if not base.is_dir():
            continue
        for f in base.rglob("*"):
            if f.is_file() and f.suffix.lower() in {
                ".html", ".css", ".js", ".ts", ".htm", ".svg", ".xml",
            }:
                out.append(f)
    return out


def test_there_are_shippable_files_to_scan() -> None:
    """Guard against the gate passing vacuously because nothing was scanned."""
    assert shipped_files(), "no shippable web assets found -- the gate would be vacuous"


@pytest.mark.parametrize(
    "pattern,why",
    [(p, why) for p, why in FORBIDDEN + FORBIDDEN_TEXT],
    ids=[why for _, why in FORBIDDEN + FORBIDDEN_TEXT],
)
def test_no_forbidden_audio_anywhere(pattern: str, why: str) -> None:
    rx = re.compile(pattern, re.I)
    offenders = []
    for f in shipped_files():
        for lineno, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if rx.search(line):
                offenders.append(f"{f.relative_to(ROOT)}:{lineno}: {line.strip()[:80]}")
    assert not offenders, (
        f"this app must contain no {why}; found:\n" + "\n".join(offenders[:10])
    )


def test_footer_carries_no_music_credit() -> None:
    """The original's footer credits a soundtrack; ours says only the translation."""
    html = ROOT / "web" / "preview.html"
    if not html.exists():
        pytest.skip("no markup yet")
    text = html.read_text(encoding="utf-8").lower()
    footer = text.split("<footer", 1)[-1]
    for word in ("soundtrack", "music", "audio", "song", "play"):
        assert word not in footer, f"footer mentions {word!r}; no audio anywhere"
