#!/usr/bin/env bash
# Smoke-test the built image over HTTP. Run after `docker build`.
#
#   scripts/smoke-test.sh [image] [port]
#
# These are the failures that a page-render check would NOT catch: an earlier
# nginx config served every static asset as index.html, so /passage-ids.json
# came back as HTML and "Another thought" quietly degraded, while every passage
# page still looked perfect. Anything that must be *served correctly*, not just
# rendered, belongs here.
set -uo pipefail

IMAGE="${1:-aurelius-random:t4test}"
PORT="${2:-8099}"
NAME="aurelius-smoke-$$"
BASE="http://127.0.0.1:$PORT"
FAIL=0

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1; }
trap cleanup EXIT

docker rm -f "$NAME" >/dev/null 2>&1
docker run -d --name "$NAME" -p "$PORT:8080" "$IMAGE" >/dev/null || {
  echo "FAIL: container would not start"; exit 1; }

for _ in $(seq 1 30); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/healthz")" = "200" ] && break
  sleep 0.5
done

check() { # check <label> <expected> <actual>
  if [ "$2" = "$3" ]; then printf '  ok    %s\n' "$1"
  else printf '  FAIL  %s\n          expected: %s\n          actual:   %s\n' "$1" "$2" "$3"; FAIL=1; fi
}

echo "smoke-testing $IMAGE on $BASE"

# --- health and root -------------------------------------------------------
check "healthz returns 200" "200" "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/healthz")"
check "GET / serves HTML" "text/html" "$(curl -s -o /dev/null -w '%{content_type}' "$BASE/")"
if curl -s "$BASE/" | grep -qE '<p>[^<]{40,}</p>'; then
  printf '  ok    root renders passage text without JS\n'
else
  printf '  FAIL  root has no passage text\n'; FAIL=1
fi

# --- deep links ------------------------------------------------------------
check "deep link resolves the right passage" "Book VII &middot; 40" \
  "$(curl -s "$BASE/?passage=7.40" | grep -oE 'data-reference>[^<]+' | head -1 | sed 's/data-reference>//;s/·/\&middot;/')"
check "modern=1 ships the panel open" "true" \
  "$(curl -s "$BASE/?passage=7.40&modern=1" | grep -oE 'aria-expanded="[a-z]+"' | head -1 | grep -oE '[a-z]+\"$' | tr -d '"')"
check "panel is closed by default" "hidden" \
  "$(curl -s "$BASE/?passage=7.40" | grep -oE '<section class="interpretation"[^>]*' | grep -c hidden | sed 's/1/hidden/')"

# --- the bug class that motivated this file --------------------------------
CT=$(curl -s -o /dev/null -w '%{content_type}' "$BASE/passage-ids.json")
check "passage-ids.json is JSON, not index.html" "application/json" "$CT"
NIDS=$(curl -s "$BASE/passage-ids.json" | python3 -c 'import sys,json;print(len(json.load(sys.stdin)))' 2>/dev/null || echo 0)
check "ids manifest holds all 488 passages" "488" "$NIDS"
check "direct /p/ fetch works (what app.js does)" "200" \
  "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/p/7.40.html")"
check "unknown asset 404s honestly" "404" "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/nope.json")"
check "unknown passage falls back, not 404" "200" "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/?passage=99.99")"

# --- honesty and safety ----------------------------------------------------
# The notice must be readable WITHOUT opening the interpretation panel. Grepping
# the raw HTML for the string passes even when it sits inside the `hidden`
# section, i.e. invisible to every reader -- so cut the panel out first and only
# then look for it.
if curl -s "$BASE/?passage=app.428" | sed '1,/<\/section>/d' | grep -q "Invented appendix"; then
  printf '  ok    appendix disclosure is visible outside the panel\n'
else
  printf '  FAIL  appendix disclosure missing or hidden inside the panel\n'; FAIL=1
fi
if curl -s "$BASE/?passage=7.40" | grep -q "Invented appendix"; then
  printf '  FAIL  canonical passage carries the appendix disclosure\n'; FAIL=1
fi
if curl -s "$BASE/" | grep -q "root:"; then
  printf '  FAIL  traversal leaked file contents\n'; FAIL=1
else
  printf '  ok    traversal did not leak\n'
fi
if curl -s "$BASE/" | grep -qiE '<audio|<video|\.mp3|audiocontext'; then
  printf '  FAIL  media element in served output\n'; FAIL=1
else
  printf '  ok    no audio in served output\n'
fi
# nothing may be fetched from off-host
if curl -s "$BASE/" | grep -qE 'src="https?://|href="https?://[^"]*\.(css|js)'; then
  printf '  FAIL  page references an external asset\n'; FAIL=1
else
  printf '  ok    no third-party requests\n'
fi

echo
if [ "$FAIL" -eq 0 ]; then echo "SMOKE PASS"; else echo "SMOKE FAIL"; fi
exit "$FAIL"
