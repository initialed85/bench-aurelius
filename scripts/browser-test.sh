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
 /* Ticket 5: the card fills most of the window. pytest resolves the CSS as
    arithmetic (tests/test_card_width.py); this measures what a renderer actually
    lays out, which is the half that can still be wrong -- a width that only
    looks right in the source, or main's padding squeezing it back down. */
 var th=document.querySelector('.thought');
 var vwv=document.documentElement.clientWidth||window.innerWidth;
 if(!th){ok('card measurable',false,'.thought missing');}
 else{
   var cw=th.getBoundingClientRect().width;
   ok('card fills >=80% of the viewport', cw/vwv>=0.8, Math.round(cw)+'px of '+vwv+'px = '+Math.round(cw/vwv*100)+'%');
   ok('card never wider than the window', cw<=vwv+0.5, Math.round(cw)+'px vs '+vwv+'px');
 }
 ok('no horizontal scrollbar', document.documentElement.scrollWidth<=vwv+1,
    'scrollWidth '+document.documentElement.scrollWidth+' vs '+vwv);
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
 /* Force the next random pick onto app.428. The footer credit travels with the
    passage, and a footer left behind is invisible to every other layer: pytest
    reads prerendered files, smoke-test fetches static ones, and only this
    browser sees what app.js writes into the live document. Walking the random
    pool would land on the appendix about once in 488 clicks -- i.e. never -- so
    the pick is pinned instead of hoped for. */
 function footerPhase(cb){
   fetch('/passage-ids.json').then(function(r){return r.json();}).then(function(ids){
     var cur=document.querySelector('[data-passage-id]');
     var here=cur?cur.getAttribute('data-passage-id'):null;
     var pool=ids.filter(function(x){return x!==here;});
     var idx=pool.indexOf('app.428');
     if(idx<0){cb(false,'app.428 missing from the id manifest');return;}
     Math.random=function(){return (idx+0.5)/pool.length;};
     document.querySelector('[data-another]').click();
     setTimeout(function(){
       var c2=document.querySelector('[data-passage-id]');
       var got=c2?c2.getAttribute('data-passage-id'):null;
       if(got!=='app.428'){cb(false,'pinned pick landed on '+got);return;}
       var f=document.querySelector('[data-site-footer]');
       var txt=f?f.textContent.replace(/\\s+/g,' ').trim():'';
       if(/George Long translation/i.test(txt)){cb(false,'footer still credits Long: '+txt);return;}
       if(!/Invented pastiche/i.test(txt)){cb(false,'footer does not say what it is: '+txt);return;}
       cb(true,txt);
     },700);
   }).catch(function(e){cb(false,'phase threw: '+e.message);});
 }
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
   footerPhase(function(passed, detail){
     ok('footer credit follows the swapped passage onto the appendix', passed, detail);
     document.documentElement.setAttribute('data-results', R.join(' | '));
   });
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

# --window-size makes the card-width measurement representative of a laptop
# rather than headless Chrome's small default; every other check here is about
# content and behaviour, not layout, so the size cannot mask a failure.
DOM=$(timeout 90 "$CHROME" --headless --disable-gpu --no-sandbox \
      --window-size=1280,900 \
      --virtual-time-budget=15000 --dump-dom "$BASE/__browser-test.html" 2>/dev/null)
RESULTS=$(printf '%s' "$DOM" | grep -oE 'data-results="[^"]*"' | head -1 \
          | sed 's/data-results="//;s/"$//' | sed 's/&gt;/>/g;s/&lt;/</g')

rm -f "$PAGE"

if [ -z "$RESULTS" ]; then
  echo "FAIL  browser test produced no results (page did not execute)"
  exit 1
fi

FAIL=0
# The trailing newline is load-bearing. Without it `read` hits EOF on the last
# record, the loop body never runs for it, and the FINAL assertion is silently
# dropped -- a check that can only ever report success by not existing. It was
# doing exactly that ('every pick was distinct' went unreported for a whole
# review cycle). Never trim this to printf '%s'.
printf '%s\n' "$RESULTS" | tr '|' '\n' | sed 's/^ *//' | while IFS= read -r line; do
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
