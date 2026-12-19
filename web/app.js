/* Progressive enhancement only. Every passage, reference and interpretation is
   already in the prerendered HTML, so with JS off the page is fully readable --
   this file adds randomness, the toggles and the clipboard, and nothing else.

   Every control is wired by delegation on `document`. That is not stylistic:
   "Another thought" replaces the <main> node, so any listener attached to a
   specific element dies with it. An earlier version cached its elements and
   cloned replacements back in, and missed [data-another] -- whose href="/\"
   then won the click and threw the reader back to the root passage. Delegation
   makes that class of bug unrepresentable. */
(function () {
  "use strict";

  var root = document.documentElement;
  var THEME_KEY = "aurelius-theme";

  /* ---------- theme: saved choice wins, otherwise follow the system ---------- */

  function systemTheme() {
    try {
      return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    } catch (e) {
      return "dark";
    }
  }

  function savedTheme() {
    try {
      var v = localStorage.getItem(THEME_KEY);
      return v === "light" || v === "dark" ? v : null;
    } catch (e) {
      return null; /* private mode / blocked storage */
    }
  }

  function applyTheme(theme) {
    root.setAttribute("data-theme", theme);
    var btn = document.querySelector("[data-theme-toggle]");
    if (btn) {
      var light = theme === "light";
      btn.setAttribute("aria-pressed", String(light));
      btn.setAttribute(
        "aria-label",
        light ? "Switch to dark theme" : "Switch to light theme"
      );
    }
  }

  applyTheme(savedTheme() || systemTheme());

  /* ---------- interpretation panel ---------- */

  function panel() {
    return document.querySelector("[data-interpretation]");
  }

  var LABEL_OPEN = "Hide interpretation";
  var LABEL_CLOSED = "Modern interpretation";

  function setPanel(open, push) {
    var el = panel();
    if (!el) return;
    if (open) el.removeAttribute("hidden");
    else el.setAttribute("hidden", "");
    var btn = document.querySelector("[data-interpretation-toggle]");
    if (btn) btn.setAttribute("aria-expanded", String(open));
    /* The button names the action it will perform, so its text has to track the
       panel -- otherwise it keeps offering to open something already open. */
    var label = document.querySelector("[data-interpretation-label]");
    if (label) label.textContent = open ? LABEL_OPEN : LABEL_CLOSED;
    if (push) syncUrl();
  }

  /* ---------- deep link: keep the address bar honest ---------- */

  function currentId() {
    var el = document.querySelector("[data-passage-id]");
    if (el) return el.getAttribute("data-passage-id");
    var m = /[?&]passage=([^&]+)/.exec(window.location.search);
    return m ? decodeURIComponent(m[1]) : null;
  }

  function syncUrl() {
    var id = currentId();
    if (!id) return;
    var params = new URLSearchParams();
    params.set("passage", id);
    var p = panel();
    if (p && !p.hasAttribute("hidden")) params.set("modern", "1");
    var url = window.location.pathname + "?" + params.toString();
    try {
      history.replaceState({ passage: id }, "", url);
    } catch (e) {
      window.location.search = params.toString();
    }
  }

  /* ---------- copy link ---------- */

  function copyLink(label) {
    var url = window.location.href;
    var done = function (ok) {
      if (label) label.textContent = ok ? "Link copied" : "Copy failed";
      if (label) {
        setTimeout(function () {
          if (label.textContent !== "Copy link") label.textContent = "Copy link";
        }, 1600);
      }
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(
        function () { done(true); },
        function () { done(false); }
      );
      return;
    }
    /* file:// and older browsers have no async clipboard */
    try {
      var ta = document.createElement("textarea");
      ta.value = url;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      done(ok);
    } catch (e) {
      done(false);
    }
  }

  /* ---------- another thought: random, never the one you are reading ---------- */

  var ids = null;

  function loadIds() {
    if (ids) return Promise.resolve(ids);
    return fetch("/passage-ids.json")
      .then(function (r) {
        return r.ok ? r.json() : Promise.reject(new Error("no ids"));
      })
      .then(function (list) {
        ids = list;
        return list;
      })
      .catch(function () {
        return null; /* caller falls back to a plain navigation */
      });
  }

  function pickNext() {
    return loadIds().then(function (list) {
      if (!list || !list.length) return null;
      var current = currentId();
      var pool = list.filter(function (id) { return id !== current; });
      if (!pool.length) pool = list;
      return pool[Math.floor(Math.random() * pool.length)];
    });
  }

  function anotherThought() {
    pickNext().then(function (next) {
      if (!next) {
        window.location.href = "/";
        return;
      }
      fetch("/p/" + encodeURIComponent(next) + ".html")
        .then(function (r) { return r.ok ? r.text() : Promise.reject(new Error("bad")); })
        .then(function (html) {
          var doc = new DOMParser().parseFromString(html, "text/html");
          var fresh = doc.querySelector("main");
          if (!fresh) throw new Error("no main");
          document.title = doc.title;
          document.querySelector("main").replaceWith(fresh);
          /* The footer carries the per-passage credit (the appendix makes no
             public-domain claim), so it has to travel with the card. Replacing
             only <main> left "George Long · 1862 · public domain" underneath an
             invented pastiche -- a misattribution no test on the card could see. */
          var freshFoot = doc.querySelector("[data-site-footer]");
          var liveFoot = document.querySelector("[data-site-footer]");
          if (freshFoot && liveFoot) liveFoot.replaceWith(freshFoot);
          try {
            history.pushState({ passage: next }, "", "/?passage=" + encodeURIComponent(next));
          } catch (e) {}
        })
        /* if the swap cannot happen, navigate -- the passage still loads, the
           reader just loses the in-place transition */
        .catch(function () {
          window.location.href = "/?passage=" + encodeURIComponent(next);
        });
    });
  }

  /* ---------- one listener for every control, present or future ---------- */

  document.addEventListener("click", function (ev) {
    var t = ev.target;
    if (!t || typeof t.closest !== "function") return;

    var theme = t.closest("[data-theme-toggle]");
    if (theme) {
      var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
      applyTheme(next);
      try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
      return;
    }

    var interp = t.closest("[data-interpretation-toggle]");
    if (interp) {
      ev.preventDefault();
      var p = panel();
      setPanel(!!p && p.hasAttribute("hidden"), true);
      return;
    }

    var copy = t.closest("[data-copy-link]");
    if (copy) {
      ev.preventDefault();
      copyLink(copy.querySelector("[data-copy-label]"));
      return;
    }

    var another = t.closest("[data-another]");
    if (another) {
      ev.preventDefault();
      anotherThought();
    }
  });

  /* ---------- open the panel when the URL says so, even on a closed variant ---------- */

  if (/[?&]modern=1(&|$)/.test(window.location.search)) setPanel(true, false);
})();
