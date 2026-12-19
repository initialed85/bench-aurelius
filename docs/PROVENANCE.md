# Provenance

`data/passages.json` holds every passage of Marcus Aurelius' *Meditations* in
George Long's translation, with a modern-English restatement of each.

```json
{ "id": "7.40", "book": 7, "section": 40,
  "literal": "Life must be reaped like the ripe ears of corn. One man is born; another dies.",
  "modern": "Life has to be gathered in the way ripe grain is cut down. ..." }
```

* **487 canonical passages** - 12 books, sections numbered from 1 inside each book.
* `id` is `"<book>.<section>"` (for example `7.40`), URL-safe, unique, and the
  same string the reference app uses in its `?passage=` deep links.
* `literal` is Long's printed text; `modern` is a machine restatement of it.
* Public domain (Long died in 1897).

Plus **one non-canonical entry** (see "The appendix entry" below): `app.428`,
flagged `invented: true`, carrying an attribution. It is not Long, not Marcus
Aurelius, and is never counted among the 487.

Regenerate everything:

```sh
python3 scripts/extract_wikisource.py --out data/passages.json   # literal text
python3 scripts/generate_modern.py                               # modern text
python3 scripts/appendix.py                                      # the one invented entry
python3 scripts/validate_passages.py                             # contract check
python3 -m pytest tests/ -q                                      # same, as tests
```

## Source of truth

The text and the section division both come from
[en.wikisource.org, "The Thoughts of the Emperor Marcus Aurelius
Antoninus"](https://en.wikisource.org/wiki/The_Thoughts_of_the_Emperor_Marcus_Aurelius_Antoninus),
one subpage per book, fetched as wikitext
(`?action=raw`) by `scripts/extract_wikisource.py`.

That edition is Long's own translation - its preface is signed "George Long" -
and it is the only clean transcription found that carries the section numbering
the translation is conventionally cited by. Wikisource numbers each book's
sections contiguously, so the division is read off the source rather than
inferred:

| book | sections | words | | book | sections | words |
|------|---------:|------:|-|------|---------:|------:|
| I    | 17 | 2 809 | | VII  | 75 | 4 282 |
| II   | 17 | 2 332 | | VIII | 61 | 4 480 |
| III  | 16 | 2 805 | | IX   | 42 | 4 211 |
| IV   | 51 | 4 257 | | X    | 38 | 4 499 |
| V    | 36 | 4 425 | | XI   | 39 | 3 855 |
| VI   | 59 | 4 501 | | XII  | 36 | 3 096 |
|      |    |      | |      |    |      |
| **total** | **487** | **45 552** | | | | |

The extractor fails loudly if any book's numbering has a gap, so a silent
re-division is not possible.

### What is kept and what is dropped from `literal`

Kept: the section's prose exactly as printed, including Long's editorial
supplements in square brackets (`[I learned]`, `[the world]`), Greek words and
phrases where the edition prints them, and quoted lines of verse.

Dropped, because it is apparatus rather than the passage:

* reference notes and their markers (`<ref>`, daggers, `[1]`-style links);
* figure captions and page artefacts (`2em`, stray numbers);
* the book-end location notes the edition sets after the last section of a
  book ("Among the Quadi at the Granua.", "This in Carnuntum.") - these say
  where a group of passages was composed, not what Marcus wrote. They are
  dropped from the paragraph list before sections are assembled, since in the
  source the note comes *before* its explanatory `<ref>` and an unnumbered
  paragraph would otherwise be merged into the section above it. Quoted verse
  inside `{{center block|...}}` is kept even when the source footnotes it
  ("So is the race of men." - Homer): `tests/test_passages.py` covers both
  directions, because the notes did once leak into 1.17 and 2.17;
* source citations set beside a quotation (Book XI §§31-32 end with
  "Odyssey, ix. 413." and "Hesiod, Works and Days, 184.");
* the small-caps setting of each book's opening word, which the source stores
  as a drop-cap plus an upper-case remainder (`{{dropinitial|T}}HE substance`
  -> "The substance", not "THE substance");

Where removing apparatus leaves punctuation stranded in the middle of a
sentence, the space is closed up again: a footnote between a word and its
semicolon produced "giddiness ;" in 1.17, and "young and perfect ." in 12.23.
Long's text never spaces before punctuation, so the extractor rejoins them and
the validator rejects any that survive.

Continuation paragraphs - where the edition runs a passage on without a new
number (for example the second paragraph of Book IV §49, the leaf simile in
Book X §34, or the nine rules of Book XI §18) - are joined to the section they
belong to, matching how the passage reads in the book.

## The appendix entry

`app.428` - "On calling a man by his name" - is **not** part of George Long's
translation and **not** public domain in the same sense as the rest of the
dataset. It is an invented pastiche, approved word for word by Ed on
2026-12-19 (via slack #dog-shit), and lives in `scripts/appendix.py` so its
text cannot drift: `scripts/validate_passages.py` compares it against that
module and fails on any change, and `tests/test_passages.py` checks that it is
the only entry flagged `invented`.

It carries `"invented": true`, the attribution "Marcus Aurelius Minor, an
invented later hand", and `book`/`section` are `null` because it belongs to no
book. The ticket asked for it as entry #428 on the assumption that the canonical
division had 427 sections; the division actually has 487 (evidence below), so
the id `app.428` is kept verbatim as approved rather than renumbered, and the
canonical count stays 487. The line "The oil returns on Thursday" is deliberate
- "that's where the marble cracks".

## Verification

1. **Numbering is contiguous.** Every book runs 1..N with no gaps or repeats
   (checked by the extractor and by `tests/test_passages.py`).
2. **Same text as an independent edition.** Per-book word counts agree with
   the Standard Ebooks edition of Long's translation (its `<p>` prose,
   headings and footnotes excluded) to within -0.99% .. +0.31% for eleven
   books and +1.45% for Book XI (45 552 vs 45 487 words overall, +0.14%). The
   Book XI difference is the quoted-source lines noted above.
3. **Spot-checked against the raw wikitext.** A seeded random sample of 14
   passages spanning all twelve books was compared against a fresh
   `?action=raw` fetch through a *separate* normalisation path from the
   extractor (unescape + tag strip + template resolution, no shared code):
   the first and last 60 characters of every sampled `literal` are present in
   the source verbatim. This is the check that catches apparatus leaking into
   passage text - an extractor-vs-extractor comparison cannot, because both
   sides make the same mistake.
4. **Not the truncated sources.** The Internet Classics Archive copy has no
   section numbering and its Book XII stops early - 2 416 words against 3 097
   in the complete text - so it cannot be the source. Project Gutenberg
   ebook 2680 is the **Casaubon** translation, not Long, and was discarded.
5. **Cross-checked against the reference app.** 336 passages were sampled from
   `https://aurelius-random.israel-seymour.chatgpt.site/api/quote` and compared
   word for word: 327 match this dataset exactly. The remaining 9 differ only
   where the app's data is wrong - typos its source does not have ("who snowed"
   for "who showed", 5.15; "when them art gone out" for "when thou art gone
   out", 5.29) or leaked figure captions ("Interior of the Parthenon", 4.20;
   "The Forum", 9.20). Those defects were not copied.
5. **The reference app's own count is stale.** Its ids are dense 1-based
   indices into the canonical order: for every sampled passage
   `id == canonical_index + 1`, with zero violations across 363 distinct
   passages spanning all 12 books, and the highest id observed is 487. The
   dataset behind that app is therefore 487 passages, matching this one; the
   "427" it displays is a wrong count (see the ticket-2 comment for the full
   evidence). Deep links `?passage=<book>.<section>` return Long's text for
   every book's last section and fall back to a random quote out of range.

## Sources considered and rejected

| source | verdict |
|--------|---------|
| Wikisource, Long's *Thoughts of the Emperor Marcus Aurelius Antoninus* | **used** - clean text, printed numbering |
| Standard Ebooks (Long) | cross-check only - no section numbers in the text |
| Internet Classics Archive (Long) | rejected - no numbering, Book XII truncated |
| Project Gutenberg ebook 2680 | rejected - Casaubon translation |
| Long 1898 scan, archive.org OCR | rejected - numbering too noisy to parse (35 resets) |
| archive.org 1910 Long djvu text | rejected - OCR too garbled to read |
| Wikisource, Farquharson edition | rejected - different translation (471 sections) |
| mlschmitt/classic-books-markdown (Long) | rejected - no section numbering |

## Modern restatements

`scripts/generate_modern.py` asks an OpenAI-compatible chat model to restate
each passage; the prompt, model and parameters are in that file, and results
are cached in `.cache/modern.jsonl` so a rerun only fills what is missing.
Each cache record carries a fingerprint of the `literal` it was made from, so
a passage whose literal changes under a stable id is restated again rather than
served a stale restatement. The cache is resumable and never authoritative: a
filtered run (`--book N`) regenerates that book and merges the results back by
id, leaving the rest of the dataset - including the appendix entry - untouched.
Deleting the cache and rerunning regenerates every modern text from scratch.

These are restatements, not interpretations: no commentary, no examples, no
added meaning. They are generated text and should be treated as such -
`docs/interpretation-sample.md` exists so a human can spot-check them, and the
sample is regenerated deterministically with `scripts/make_sample_doc.py`.
