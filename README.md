# bench-aurelius

A fast, single-purpose web app: a random passage from Marcus Aurelius' *Meditations*
(George Long, 1862 translation — public domain) with a modern-English interpretation
toggle and dark/light mode. A clone of Izzy's site, minus the music.

Target: https://aurelius-random.dev.initialed85.cc (home-dev cluster).

Reference screenshots of the original app live in `design/`.

Stack, build and deploy details will land with the implementation tickets
(slop-bot epic: see the repo's ticket history).

## Data

`data/passages.json` is the dataset: the 487 passages of the *Meditations* in
George Long's translation (1862), each with a modern-English restatement, plus
one clearly-flagged invented appendix entry (`app.428`, `invented: true`).
Passage ids are `<book>.<section>` (for example `7.40`), the same form the
reference app uses in its `?passage=` deep links.

See [docs/PROVENANCE.md](docs/PROVENANCE.md) for the source, the section
division, how it was verified and the origin of the appendix entry;
`scripts/` regenerates and validates it (`scripts/validate_passages.py`,
`tests/test_passages.py`).
