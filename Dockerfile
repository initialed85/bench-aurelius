# Multi-stage on purpose: the prerenderer needs Python, the served image must not
# carry an interpreter. Same shape as bench-chroma-rush's runtime, plus a build stage.

FROM docker.io/library/python:3.12-alpine AS build
WORKDIR /src
# Only the dataset, the template and the generator are needed to build the site.
COPY data/passages.json data/passages.json
COPY templates/passage.html templates/passage.html
COPY web/style.css web/app.js web/
COPY scripts/prerender.py scripts/prerender.py
RUN python scripts/prerender.py --out /out

FROM docker.io/nginxinc/nginx-unprivileged:1.27-alpine

LABEL org.opencontainers.image.title="Aurelius" \
      org.opencontainers.image.description="A random passage from Marcus Aurelius' Meditations (George Long, 1862), prerendered static" \
      org.opencontainers.image.source="https://github.com/initialed85/bench-aurelius"

# nginx.conf references $passage_base/$passage_variant, which the generated map defines.
# Maps must live at http level, so this goes in conf.d alongside the server block --
# copying the whole tree into the web root would both fail to load the map and
# publish a generated config file to the internet.
COPY --from=build /out/p /usr/share/nginx/html/p/
COPY --from=build /out/index.html /out/style.css /out/app.js /out/passage-ids.json \
     /usr/share/nginx/html/
COPY --from=build /out/nginx-paths.conf /etc/nginx/conf.d/passage-maps.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 8080

# The unprivileged image runs as uid 101 and listens on 8080, so this matches the
# containerPort the home-ops manifest declares.
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8080/healthz >/dev/null || exit 1
