# Aurelius

A random passage from Marcus Aurelius' *Meditations* — George Long translation,
1862, public domain — with a plain-English interpretation panel and dark/light
theming. A clone of an earlier site with the music removed; there is no audio
anywhere, and `tests/test_no_audio.py` enforces that rather than trusting it.

Built static-first: the whole site is prerendered at image build time and served
by nginx with **no application runtime**. Reading a passage does not require
JavaScript, and the passage text is in the first paint.

## Layout

| path | what it is |
|---|---|
| `data/passages.json` | 488 entries: 487 canonical Long passages (books I–XII) plus one invented appendix entry. Owned by the data ticket; this repo consumes it and never regenerates it. |
| `templates/passage.html` | the one markup contract, derived from `web/preview.html`. Every passage page comes from it. |
| `scripts/prerender.py` | renders `dist/`: one HTML file per passage per panel state, plus `index.html`, `passage-ids.json` and the generated `nginx-paths.conf`. |
| `web/style.css`, `web/app.js` | the design system and the progressive-enhancement layer. |
| `nginx.conf` | routing. Deep links resolve through a generated exact-match map — config, not application logic. |
| `scripts/smoke-test.sh` | End-to-end assertions against a running container: routing, content types, honest 404s, no audio, no third-party requests. |
| `tests/` | dataset validation, the render contract, the no-audio gate, and prerender output checks. |

## Build and run

```sh
.venv/bin/python -m pytest tests/ -q        # dataset, render contract, no-audio, prerender

docker build -t aurelius-random .
scripts/smoke-test.sh aurelius-random 8099 # against a live container
```

Both print a count of what they ran; nothing here hardcodes an expected total,
because a number in prose goes stale the first time a test is added.

`.venv/` is expected: this image ships PEP 668-managed system Python, so
`pip install` outside a venv is refused.

To serve it by hand without Docker:

```sh
.venv/bin/python scripts/prerender.py --out dist
python3 -m http.server --directory dist 8099
```

The static server is not quite nginx — `/?passage=7.40` needs the map, so use
`nginx.conf` for anything beyond `/p/<id>.html`.

The browser suite runs against whatever is serving `dist/`, and does not need
nginx or Docker (it exercises `/p/<id>.html`, `app.js` and the id manifest,
all real files):

```sh
scripts/browser-test.sh dist http://127.0.0.1:8099
```

Pointing it at an image-backed container instead fails loudly on purpose: that
container serves its own baked copy and cannot see the test page written into
`dist/`, which is not a pass and not a defect in the app.

## URLs

| URL | serves |
|---|---|
| `/` | one passage, prerendered into `index.html` |
| `/?passage=7.40` | that passage |
| `/?passage=7.40&modern=1` | that passage with the interpretation panel **open, without JS** |
| `/?passage=app.428` | the appendix entry, labelled as invented |

An unknown or malformed `?passage=` renders a real passage rather than 404ing:
ids that are not in the generated map simply never resolve to a file.

The interpretation panel ships in both panel states as separate files, because
`?modern=1` has to work with no runtime to open it. The interpretation text is
present in either case; only `hidden` and `aria-expanded` differ.

## The counter is computed, never hardcoded

The header reads **487 public-domain passages**. That number is `sum()` over the
dataset at build time, excluding the appendix — the appendix *is* in the random
pool and deep-linkable, but it is not Marcus Aurelius and not George Long, so it
is not counted in a public-domain claim. It carries its own attribution
("Marcus Aurelius Minor, an invented later hand") and an on-page notice saying
it is invented.

`tests/render_contract.json` is generated from the dataset, not hand-written. If
the dataset changes and the contract is not regenerated, the tests fail — which
is the point: a stale counter or an uppercase reference is a bug, not a style
choice.

## Deploy

CI is `.woodpecker/build.yaml`, adapted from bench-chroma-rush: it builds on
`beefcake-ci-1`'s own dockerd and pushes `docker.io/initialed85/aurelius-random`
tagged `:<sha>` and `:latest`, then a `kustomize-deploy` plugin stamps the sha
into `clusters/dev/applications/aurelius-random` in home-ops, where Argo CD
rolls it out.

Two CI notes that cost other repos real pipelines:

- **Pin `DOCKER_HOST` to ci-1 and leave it there.** Only that node has a running
  daemon; the other three CI nodes report Ready while their docker is inactive
  and disabled, so YAML looks uniform and three of four spellings are dead. See
  `AGENTS.md`.
- **The first pipeline after a node is added may fail** with
  `Cannot connect to the Docker daemon` while the listener is actually up — the
  EndpointSlice lags the Endpoints object. Re-run before debugging the
  Dockerfile.

`privileged: true` on the build step needs the repo flagged `trusted.security`
in Woodpecker; trust is per-repo and set server-side, so it is not visible in
this tree.

## Performance

The numbers that count are the deployed ones, measured against the live URL and
given in full under "Against the deployment" below. A localhost run against the
built image reads higher than reality on two counts, which is why it is not the
headline: it flatters TTFB (no network path) and it hid the one accessibility
deduction that only a real browser at the real URL surfaces.

Two things were below the bar before they were fixed, and neither is visible by
reading the page:

- A missing favicon cost 4 points of best-practices, because browsers request
  `/favicon.ico` whether or not the page asks for one, and the 404 lands in the
  console. Fixed by inlining an SVG data URI, which removes the request instead
  of serving a file — no extra blocking resource.
- No `<meta name="description">` cost 10 points of SEO. Every page now has one,
  built from the passage itself so a shared deep link previews as the passage it
  is; the appendix's leads with its invented status rather than passing off as
  Long.

Measured transfer sizes (as served by nginx, `Accept-Encoding: gzip`):

| | raw | gzip on the wire |
|---|---|---|
| passage page (`/p/7.40.html`) | 4,906 B | 2,059 B |
| root passage (`/`) | 4,855 B | 2,029 B |
| `style.css` | 10,761 B | 3,748 B |
| `app.js` | 7,335 B | 2,848 B |
| `passage-ids.json` | 3,425 B | 1,111 B |

Those gzip figures are what nginx actually puts on the wire, not what a local
`gzip -9` produces: nginx has no `gzip_comp_level` set, so it uses its default
(level 1) and its own zlib build. `gzip -1` of the same files gives 2,071 / 3,748 /
2,847 / 1,128 B — close, but the served column is the one a reader pays.

The dataset itself (169 KB gzipped) is never sent to a reader — only the 3.4 KB
id manifest, and only when "Another thought" is used.

### Against the deployment

`https://aurelius-random.dev.initialed85.cc/`, measured 2026-12-19:

- **TTFB 23–38 ms** over ten cold requests across two sampling runs (target:
  <100 ms). Lighthouse's own server-response-time reads 10 ms, which is the
  server's share with the network excluded; the curl figure is what a reader
  waits.
- **Lighthouse 13.9.1 mobile: best-practices 100, SEO 100**; First Contentful
  Paint 0.9 s, CLS 0. Performance is 100 in most runs and not always: across the
  runs recorded here it scored 100 six times and **92 once** (TBT 50 ms, FCP
  unchanged), so the honest figure is "100, with an occasional 92" rather than a
  flat 100. Total Blocking Time reads 40–60 ms in these runs, not 0 ms as an
  earlier revision claimed from one run on an older build; the page has no
  long tasks to speak of and the variance is this host's, not the page's, but a
  single-run number should not be quoted as the score.
- **Accessibility 94 on some passage pages, 100 on others** — the same stylesheet
  either way. The single deduction is `color-contrast` on `.watermark`, the
  `aria-hidden` ambient Roman numeral, which composites to `#f5efe6` on `#f7f3ec`
  (1.03:1) in light mode. It is decoration: `aria-hidden="true"`, `opacity: 0.14`,
  behind the card, no information in it. No *text* element fails contrast on any
  page. Audited `?passage=7.40` and `?passage=4.1` report 94; `/`, `?passage=1.1`,
  `?passage=12.35` and `?passage=7.48` report 100. Which pages trip it did not
  reduce to a rule — the markup and computed styles are identical across them
  (measured: same watermark rect, colour and opacity on 1.1 and 7.40), so the
  variance is not explained here and is not claimed to be. Treat 94 on a passage
  page as that decoration being seen, not as a legibility regression.

Earlier revisions of this README claimed "every category 100" from a localhost
run against the built image. That was true of the run and not of the deployment:
the watermark contrast only shows up when the real light palette is measured in
a real browser at the real URL. Numbers above are the deployed ones.
