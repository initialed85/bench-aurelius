#!/usr/bin/env python3
"""Generate the modern-English interpretation for every passage.

The literal text in data/passages.json comes from George Long's translation
(see docs/PROVENANCE.md). This script asks an OpenAI-compatible chat model to
restate each passage in plain contemporary English, with no commentary, and
writes the result back into the `modern` field.

Design notes:
  * Resumable - results are appended to a JSONL checkpoint as they arrive, so
    an interrupted run picks up where it stopped (`--fresh` to start over).
  * Bounded concurrency (`--workers`); failures are retried with backoff and
    reported at the end rather than silently dropped.
  * The API key is never stored in the repo. It is read from
    $AURELIUS_LLM_KEY, else $ROOTER_API_KEY, else the `rooter` entry of
    ~/.pi/agent/auth.json (local convenience).

Usage:
    python3 scripts/generate_modern.py --workers 6
    python3 scripts/generate_modern.py --limit 5 --fresh     # smoke test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

DEFAULT_BASE_URL = "https://rooter.dev.initialed85.cc/v1"
DEFAULT_MODEL = "auto"

SYSTEM_PROMPT = (
    "You restate passages from Marcus Aurelius' Meditations (George Long "
    "translation) in plain, natural contemporary English. Keep every idea, in "
    "the same order, with the same meaning and register. Do not add "
    "commentary, explanation, examples, headings or moralising; do not answer "
    "the passage. Square brackets in the source mark editorial supplements: "
    "carry their sense into the restatement without brackets. Output only the "
    "restated passage."
)


def load_api_key(explicit: str | None) -> str:
    if explicit:
        return explicit
    for env in ("AURELIUS_LLM_KEY", "ROOTER_API_KEY"):
        if os.environ.get(env):
            return os.environ[env]
    auth = Path.home() / ".pi" / "agent" / "auth.json"
    if auth.exists():
        try:
            entry = json.loads(auth.read_text()).get("rooter", {})
            if entry.get("key"):
                return entry["key"]
        except (json.JSONDecodeError, AttributeError):
            pass
    raise SystemExit("no API key: set AURELIUS_LLM_KEY or ROOTER_API_KEY")


def clean_output(text: str) -> str:
    """Strip fences, quotes and reasoning left-overs; collapse whitespace."""
    text = text.strip()
    text = re.sub(r"^(?:```[a-zA-Z]*\s*|\s*```)$", "", text, flags=re.M).strip()
    text = re.sub(r"^(?:restated passage|modern english|output)\s*:\s*", "", text, flags=re.I)
    if len(text) > 2 and text[0] in "\"“'" and text[-1] in "\"”'":
        text = text[1:-1].strip()
    return re.sub(r"\s+", " ", text).strip()


def complete(base_url: str, key: str, model: str, temperature: float,
             max_tokens: int, literal: str, timeout: int) -> str:
    body = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": literal},
        ],
    }
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-api-key": key},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read())
    choice = data["choices"][0]["message"]
    return clean_output(choice.get("content") or "")


def literal_fingerprint(literal: str) -> str:
    """Short hash of a passage's literal text.

    Stored alongside each cached restatement so that a literal which changes
    under a stable id (a fix to the extractor, say) is recognised as needing a
    new restatement instead of being served stale from the cache. Records
    written before this field existed have none and are still trusted.
    """
    return hashlib.sha256(literal.encode("utf-8")).hexdigest()[:16]


def stale_ids(passages: list[dict], done: dict[str, tuple[str, str | None]]) -> set[str]:
    """Ids whose cached restatement was made from different literal text."""
    out = set()
    for p in passages:
        entry = done.get(p["id"])
        if entry and entry[1] is not None and entry[1] != literal_fingerprint(p["literal"]):
            out.add(p["id"])
    return out


def load_checkpoint(path: Path) -> dict[str, tuple[str, str | None]]:
    """Return {id: (modern, literal fingerprint or None)} from the checkpoint."""
    done: dict[str, tuple[str, str | None]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("modern"):
                done[rec["id"]] = (rec["modern"], rec.get("literal"))
    return done


def prune_checkpoint(path: Path, drop_ids: set[str]) -> dict[str, tuple[str, str | None]]:
    """Remove `drop_ids` from the checkpoint, keeping everything else.

    `--fresh` used to delete the whole file, so `--fresh --book 3` threw away
    the cached restatements of the other eleven books too.
    """
    if not path.exists():
        return {}
    kept: list[str] = []
    done: dict[str, tuple[str, str | None]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("id") in drop_ids:
            continue
        kept.append(line)
        if rec.get("modern"):
            done[rec["id"]] = (rec["modern"], rec.get("literal"))
    path.write_text("".join(l + "\n" for l in kept), encoding="utf-8")
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--passages", default="data/passages.json")
    ap.add_argument("--cache", default=".cache/modern.jsonl")
    ap.add_argument("--base-url", default=os.environ.get("AURELIUS_LLM_BASE_URL", DEFAULT_BASE_URL))
    ap.add_argument("--model", default=os.environ.get("AURELIUS_LLM_MODEL", DEFAULT_MODEL))
    ap.add_argument("--temperature", type=float, default=0.2)
    ap.add_argument("--max-tokens", type=int, default=3000)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0, help="process only the first N pending passages")
    ap.add_argument("--book", type=int, default=0, help="only this book (1-12)")
    ap.add_argument("--fresh", action="store_true", help="ignore the checkpoint")
    ap.add_argument("--api-key", default=None)
    args = ap.parse_args()

    # `--book` narrows what gets *generated*; it must never narrow what gets
    # written. Filtering the list in place and writing that back would leave a
    # 36-passage dataset (and lose app.428) after one per-book run.
    all_passages = json.loads(Path(args.passages).read_text(encoding="utf-8"))
    selected = [p for p in all_passages if not args.book or p["book"] == args.book]
    # The appendix entry is Ed's approved wording, not a restatement of Long:
    # never send it to the model, keep the text as it stands.
    todo_source = [p for p in selected if p.get("invented") is not True]

    fingerprints = {p["id"]: literal_fingerprint(p["literal"]) for p in all_passages}
    cache = Path(args.cache)
    if args.fresh:
        if args.book:
            done = prune_checkpoint(cache, {p["id"] for p in todo_source})
        elif cache.exists():
            cache.unlink()
            done = {}
        else:
            done = {}
    else:
        done = load_checkpoint(cache)

    stale = stale_ids(all_passages, done)
    todo = [p for p in todo_source if not done.get(p["id"]) or p["id"] in stale]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(all_passages)} passages ({len(selected)} in scope), {len(todo)} pending "
          f"({len(done)} cached), model={args.model} workers={args.workers}", flush=True)
    if not todo:
        write_passages(Path(args.passages), all_passages, done)
        print("nothing to do")
        return 0

    key = load_api_key(args.api_key)
    cache.parent.mkdir(parents=True, exist_ok=True)
    failures: list[tuple[str, str]] = []
    started = time.time()

    def work(passage: dict) -> tuple[str, str]:
        last = ""
        for attempt in range(1, args.retries + 1):
            try:
                text = complete(args.base_url, key, args.model, args.temperature,
                                args.max_tokens, passage["literal"], args.timeout)
                if not text:
                    raise RuntimeError("empty completion")
                return passage["id"], text
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
                    RuntimeError, OSError, json.JSONDecodeError) as exc:
                last = f"{type(exc).__name__}: {exc}"[:200]
                if attempt < args.retries:
                    time.sleep(2.0 * attempt)
        return passage["id"], f"\x00{last}"

    with cache.open("a", encoding="utf-8") as log, ThreadPoolExecutor(args.workers) as pool:
        futures = {pool.submit(work, p): p for p in todo}
        for n, fut in enumerate(as_completed(futures), start=1):
            pid, text = fut.result()
            fingerprint = fingerprints[pid]
            if text.startswith("\x00"):
                failures.append((pid, text[1:]))
                print(f"  [{n}/{len(todo)}] {pid} FAILED {text[1:]}", flush=True)
                continue
            done[pid] = (text, fingerprint)
            log.write(json.dumps({"id": pid, "literal": fingerprint, "modern": text},
                                 ensure_ascii=False) + "\n")
            log.flush()
            if n % 10 == 0 or n == len(todo):
                rate = n / max(time.time() - started, 1e-6)
                print(f"  [{n}/{len(todo)}] {rate:.1f}/s elapsed={time.time()-started:.0f}s", flush=True)

    written = write_passages(Path(args.passages), all_passages, done)
    print(f"wrote {args.passages}: {written}/{len(all_passages)} passages have a modern text; "
          f"{len(failures)} failures")
    for pid, err in failures[:10]:
        print(f"  failed {pid}: {err}")
    return 1 if failures else 0


def write_passages(path: Path, passages: list[dict], done: dict[str, str]) -> int:
    """Rewrite the *whole* dataset with `modern` filled, preserving field order.

    `passages` must be the complete file, not a filtered subset: entries with
    no cached restatement keep whatever `modern` they already had, so a
    per-book run can never blank or drop other books' work.
    """
    out = []
    for p in passages:
        entry = done.get(p["id"])
        record = {
            "id": p["id"],
            "book": p["book"],
            "section": p["section"],
            "literal": p["literal"],
            "modern": entry[0] if entry else p.get("modern", ""),
        }
        # Carry the appendix markers through untouched.
        for field in ("invented", "attribution"):
            if field in p:
                record[field] = p[field]
        out.append(record)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return sum(1 for p in out if p["modern"])


if __name__ == "__main__":
    raise SystemExit(main())
