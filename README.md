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
| `scripts/smoke-test.sh` | 16 assertions against a running container. |
| `tests/` | dataset validation, the render contract, the no-audio gate, and prerender output checks. |

## Build and run

```sh
.venv/bin/python -m pytest tests/ -q        # 56 tests
docker build -t aurelius-random .
scripts/smoke-test.sh aurelius-random 8099  # 16 checks against a live container
```

`.venv/` is expected: this image ships PEP 668-managed system Python, so
`pip install` outside a venv is refused.

To serve it by hand without Docker:

```sh
.venv/bin/python scripts/prerender.py --out dist
python3 -m http.server --directory dist 8099
```

The static server is not quite nginx — `/?passage=7.40` needs the map, so use
`nginx.conf` for anything beyond `/p/<id>.html`.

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

Measured locally against the built image (cluster numbers still to be recorded):

| | raw | gzip |
|---|---|---|
| passage page | 4,115 B | 1,701 B |
| `style.css` | 10,761 B | 3,748 B |
| `app.js` | 7,796 B | 2,826 B |

TTFB from the host is ~0.7 ms. The dataset itself (169 KB gzipped) is never sent
to a reader — only the 4 KB id manifest, and only when "Another thought" is used.
