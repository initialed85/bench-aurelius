/* Progressive enhancement only. Every passage, reference and interpretation is
   already in the prerendered HTML, so with JS off the page is fully readable --
   this file adds randomness, the toggles and the clipboard, and nothing else.
   It is deliberately dependency-free and small enough to inline later. */
(function () {
  "use strict";

  var root = document.documentElement;
  var THEME_KEY = "aurelius-theme";

  /* ---------- theme: saved choice wins, otherwise follow the system ---------- */

  function systemTheme() {
    try {
      return window.matchMedia("(prefers-color-scheme: light)").matches
        ? "light" : "dark";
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
      btn.setAttribute("aria-label", light ? "Switch to dark theme" : "Switch to light theme");
    }
  }

  applyTheme(savedTheme() || systemTheme());

  var themeBtn = document.querySelector("[data-theme-toggle]");
  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
      applyTheme(next);
      try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
    });
  }

  /* ---------- interpretation panel ---------- */

  var panel = document.querySelector("[data-interpretation]");
  var panelBtn = document.querySelector("[data-interpretation-toggle]");

  function setPanel(open, push) {
    if (!panel) return;
    if (open) panel.removeAttribute("hidden");
    else panel.setAttribute("hidden", "");
    if (panelBtn) panelBtn.setAttribute("aria-expanded", String(open));
    if (push) syncUrl();
  }

  if (panelBtn) {
    panelBtn.addEventListener("click", function () {
      var open = panel && panel.hasAttribute("hidden");
      setPanel(open, true);
    });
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
    if (panel && !panel.hasAttribute("hidden")) params.set("modern", "1");
    var url = window.location.pathname + "?" + params.toString();
    try {
      history.replaceState({ passage: id }, "", url);
    } catch (e) {
      window.location.search = params.toString();
    }
  }

  /* ---------- copy link ---------- */

  var copyBtn = document.querySelector("[data-copy-link]");
  if (copyBtn) {
    var label = copyBtn.querySelector("[data-copy-label]");
    var reset = null;
    copyBtn.addEventListener("click", function () {
      var url = window.location.href;
      var done = function (ok) {
        if (!label) return;
        label.textContent = ok ? "Link copied" : "Copy failed";
        clearTimeout(reset);
        reset = setTimeout(function () { label.textContent = "Copy link"; }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(function () { done(true); }, function () { done(false); });
      } else {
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
        } catch (e) { done(false); }
      }
    });
  }

  /* ---------- another thought: random, never the one you are reading ---------- */

  var another = document.querySelector("[data-another]");
  var current = currentId();

  if (another) {
    var ids = null;
    var load = function () {
      if (ids) return Promise.resolve(ids);
      return fetch("/passage-ids.json")
        .then(function (r) { return r.ok ? r.json() : Promise.reject(new Error("no ids")); })
        .then(function (list) { ids = list; return list; })
        /* if the manifest cannot be read, fall back to a plain navigation and
           let the server choose; reading the current passage must still work */
        .catch(function () { return null; });
    };

    another.addEventListener("click", function (ev) {
      ev.preventDefault();
      load().then(function (list) {
        if (!list || !list.length) { window.location.href = "/"; return; }
        var pool = list.filter(function (id) { return id !== current; });
        if (!pool.length) pool = list;
        var next = pool[Math.floor(Math.random() * pool.length)];
        /* pushState + swap: no round trip to fetch a passage we can already
           reach, and the back button still returns to what was read */
        fetch("/p/" + encodeURIComponent(next) + ".html")
          .then(function (r) { return r.ok ? r.text() : Promise.reject(new Error("bad")); })
          .then(function (html) {
            var doc = new DOMParser().parseFromString(html, "text/html");
            var fresh = doc.querySelector("main");
            if (!fresh) throw new Error("no main");
            document.title = doc.title;
            document.querySelector("main").replaceWith(fresh);
            try { history.pushState({ passage: next }, "", "/?passage=" + encodeURIComponent(next)); } catch (e) {}
            /* rebind the swapped-in controls, which are new nodes now */
            rebind();
          })
          .catch(function () { window.location.href = "/?passage=" + encodeURIComponent(next); });
      });
    });
  }

  /* ---------- wire the controls that exist right now ---------- */

  function rebind() {
    /* the panel handler is bound once above; after a swap the button is a new
       node, so re-attach by replacing it with an equivalent listener */
    var btn = document.querySelector("[data-interpretation-toggle]");
    if (btn) {
      var fresh = btn.cloneNode(true);
      btn.parentNode.replaceChild(fresh, btn);
      fresh.addEventListener("click", function () {
        var p = document.querySelector("[data-interpretation]");
        if (!p) return;
        var open = p.hasAttribute("hidden");
        if (open) p.removeAttribute("hidden"); else p.setAttribute("hidden", "");
        fresh.setAttribute("aria-expanded", String(open));
        syncUrl();
      });
    }
    var c = document.querySelector("[data-copy-link]");
    if (c) {
      var cc = c.cloneNode(true);
      c.parentNode.replaceChild(cc, c);
      cc.addEventListener("click", function () {
        var url = window.location.href;
        var lab = cc.querySelector("[data-copy-label]");
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(url).then(
            function () { if (lab) lab.textContent = "Link copied"; },
            function () { if (lab) lab.textContent = "Copy failed"; }
          );
        }
      });
    }
  }

  /* ---------- open the panel when the URL says so, even on a closed variant ---------- */

  if (/[?&]modern=1(&|$)/.test(window.location.search)) setPanel(true, false);
})();
