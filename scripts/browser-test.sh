#!/usr/bin/env bash
# Browser-test the interactive layer in headless Chrome.
#
#   scripts/browser-test.sh [dist-dir] [url]
#
# Why this exists: the prerender, nginx and pytest layers all pass while the
# reader-facing behaviour is broken. The first version of app.js cached its
# control elements and cloned replacements after a passage swap, but missed
# [data-another] -- so the second click on "Another thought" fell through to the
# anchor's href="/" and threw the reader back to the root passage. Every page
# still rendered correctly; nothing server-side could see it.
#
# This builds its test page from a REAL prerendered file so app.js runs exactly
# as it does in production -- no reconstruction, no iframe, no reimplementation.
# Skips (exit 0) if no Chrome is present, so it is safe in CI images that lack one.
set -uo pipefail

DIST="${1:-dist}"
BASE="${2:-http://127.0.0.1:8099}"
PAGE="$DIST/__browser-test.html"

CHROME=""
for c in google-chrome-stable google-chrome chromium chromium-browser /usr/bin/chromium; do
  command -v "$c" >/dev/null 2>&1 && { CHROME="$c"; break; }
done
if [ -z "$CHROME" ]; then
  echo "SKIP  no Chrome found; browser test not run"
  exit 0
fi
if ! curl -sf -o /dev/null "$BASE/passage-ids.json" && ! curl -sf -o /dev/null "$BASE/healthz"; then
  echo "SKIP  nothing serving $BASE that can answer for passage-ids.json or /healthz"
  exit 0
fi
# The test needs real files (a passage page, app.js, the id manifest) but not the
# nginx map, so it works against a plain static server too -- which is why the
# probe above accepts either, and why this does not require a built image.

python3 - "$DIST" <<'PY'
import pathlib, sys
dist = pathlib.Path(sys.argv[1])
src = (dist / "p" / "7.40.html").read_text(encoding="utf-8")
test = """
<script>
window.addEventListener('error', function(e){
 document.documentElement.setAttribute('data-results','FAIL uncaught: '+(e.message||e.type));
});
window.addEventListener('load', function(){
 var R=[]; function ok(n,c,d){R.push((c?'PASS ':'FAIL ')+n+(d?'['+d+']':''));}
 try{
 var el=document.querySelector('[data-passage-id]');
 if(!el){ok('passage markup present',false);document.documentElement.setAttribute('data-results',R.join(' | '));return;}
 var id0=el.getAttribute('data-passage-id');
 ok('app.js ran (theme applied)', document.documentElement.hasAttribute('data-theme'));
 var t=document.querySelector('[data-theme-toggle]'), b=document.documentElement.getAttribute('data-theme');
 t.click(); var a=document.documentElement.getAttribute('data-theme');
 ok('theme toggle flips', b!==a, b+'->'+a);
 ok('theme choice persists', localStorage.getItem('aurelius-theme')===a);
 var p=document.querySelector('[data-interpretation]'), pt=document.querySelector('[data-interpretation-toggle]');
 ok('panel starts closed', p.hasAttribute('hidden'));
 pt.click(); ok('panel opens', !p.hasAttribute('hidden'));
 ok('aria-expanded follows', pt.getAttribute('aria-expanded')==='true');
 ok('URL records the open panel', /modern=1/.test(location.search), location.search);
 var seen=[id0], n=0;
 function step(){
   var cur=document.querySelector('[data-passage-id]');
   if(!cur){fin();return;}
   seen.push(cur.getAttribute('data-passage-id'));
   if(++n<3){document.querySelector('[data-another]').click(); setTimeout(step,300);} else fin();
 }
 function fin(){
   ok('passage changed', seen[1]!==id0, seen.join(','));
   ok('never repeats the one just read', !seen.slice(1).some(function(x,i){return x===seen[i];}), seen.join(','));
   ok('stayed on / (no fallback navigation)', location.pathname==='/', location.pathname);
   ok('every pick was distinct', new Set(seen).size===seen.length, seen.join(','));
   document.documentElement.setAttribute('data-results', R.join(' | '));
 }
 document.querySelector('[data-another]').click(); setTimeout(step,400);
 }catch(err){ ok('harness ran without throwing', false, err.message);
   document.documentElement.setAttribute('data-results', R.join(' | ')); }
});
</script>
"""
pathlib.Path(sys.argv[1], "__browser-test.html").write_text(
    src.replace("</body>", test + "</body>"), encoding="utf-8")
PY

if ! curl -sf -o /dev/null "$BASE/__browser-test.html"; then
  rm -f "$PAGE"
  echo "FAIL  $BASE is not serving $DIST (test page 404s)."
  echo "      Point this at a server rooted on that directory, e.g.:"
  echo "        python3 -m http.server <port> --directory $DIST"
  echo "      An image-backed container serves its own baked copy and cannot see"
  echo "      this file; that is not a pass and not a fail of the app."
  exit 1
fi

DOM=$(timeout 90 "$CHROME" --headless --disable-gpu --no-sandbox \
      --virtual-time-budget=15000 --dump-dom "$BASE/__browser-test.html" 2>/dev/null)
RESULTS=$(printf '%s' "$DOM" | grep -oE 'data-results="[^"]*"' | head -1 \
          | sed 's/data-results="//;s/"$//' | sed 's/&gt;/>/g;s/&lt;/</g')

rm -f "$PAGE"

if [ -z "$RESULTS" ]; then
  echo "FAIL  browser test produced no results (page did not execute)"
  exit 1
fi

FAIL=0
printf '%s' "$RESULTS" | tr '|' '\n' | sed 's/^ *//' | while IFS= read -r line; do
  [ -z "$line" ] && continue
  case "$line" in
    PASS*) printf '  ok    %s\n' "${line#PASS }" ;;
    *)     printf '  FAIL  %s\n' "$line"; echo "$line" >> /tmp/.browser-fail ;;
  esac
done
[ -s /tmp/.browser-fail ] && { rm -f /tmp/.browser-fail; echo; echo "BROWSER FAIL"; exit 1; }
rm -f /tmp/.browser-fail
echo
echo "BROWSER PASS"
