"""Build the SVG launcher.

An `.svg` opened directly is an *XML* document, not an HTML one: `document.body`
is null, and `document.createElement("canvas")` returns an `SVGElement` with no
`getContext`. The game cannot run inside it.

The launcher does **not** embed the game. It acquires `stickfrag.html` at
runtime, keeps it in this origin's IndexedDB vault, and launches it into an
`about:blank` tab whose bootstrap reads the stored copy and becomes it:

1. **Acquire the HTML.** Over http(s) the sibling `stickfrag.html` is fetched
   (or the URL named by `?src=`), with a progress readout. From `file://` a
   sibling cannot be fetched, so the launcher asks for the file once through a
   file input; that single pick is stored and every later open is instant.
2. **Store it in IndexedDB** (`stickfrag` / `files` / `stickfrag.html`) as a
   Blob together with the boot script. Best-effort: if storage is unavailable
   the fetched text stays in memory and is written into the tab directly.
3. **Launch it in `about:blank`.** A click opens a tab with a tiny bootstrap.
   That bootstrap reads the file from IndexedDB and becomes it with
   `document.write`. If the tab cannot use storage it asks the opener for the
   file and the opener writes it directly.
4. **On `file://`, prefer an inline blob frame.** A double-clicked SVG should
   just open the game in place, and Chromium grants pointer lock inside a blob
   frame from `file://`. If the frame fails, a click falls back to the tab.

The payload is never part of this document; only the launcher UI and its script
are. The single file itself is built by `build-single.py`.
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "stickfrag.com" / "stickfrag.html"
OUT = ROOT / "stickfrag.com" / "stickfrag.svg"

TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<!-- No viewBox and no preserveAspectRatio on purpose. An SVG with a viewBox
     scales its contents to fit, which would hand the frame a fixed 1000x620
     stage at any window size: on a phone the game would render 497 px wide
     inside a 360 px window and stay there. Without one, SVG lengths are CSS
     pixels and the frame fills the real viewport. The launcher keeps its own
     coordinate space in a nested svg element. -->
<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%"
     style="background:#16121c;display:block"
     role="application" aria-label="StickFrag">
  <title>STICKFRAG</title>
  <defs>
    <linearGradient id="sf-sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#1d1730"/>
      <stop offset="1" stop-color="#0d0a13"/>
    </linearGradient>
  </defs>

  <rect width="100%" height="100%" fill="url(#sf-sky)"/>

  <!-- Shown until the game takes over: the launcher on http(s), or a brief
       splash before the inline frame on file://. -->
  <svg id="sf-screen" viewBox="0 0 1000 620" preserveAspectRatio="xMidYMid meet"
       x="0" y="0" width="100%" height="100%">
    <text x="500" y="268" text-anchor="middle"
          font-family="Impact, 'Arial Black', 'Helvetica Neue', sans-serif"
          font-size="116" font-weight="900" letter-spacing="8"
          fill="#ff2a4d" stroke="#000" stroke-width="12"
          paint-order="stroke" stroke-linejoin="round">STICKFRAG</text>

    <text id="sf-hint" x="500" y="330" text-anchor="middle"
          font-family="'Helvetica Neue', Arial, sans-serif" font-size="21"
          letter-spacing="4" fill="#c9c4d6">LOADING</text>

    <g id="sf-button" style="cursor:pointer">
      <rect x="368" y="376" width="264" height="70" rx="8"
            fill="#ff2a4d" stroke="#000" stroke-width="6"/>
      <text x="500" y="423" text-anchor="middle"
            font-family="Impact, 'Arial Black', sans-serif" font-size="30"
            letter-spacing="3" fill="#fff" stroke="#000" stroke-width="4"
            paint-order="stroke">OPEN THE GAME</text>
    </g>

    <text id="sf-note" x="500" y="500" text-anchor="middle"
          font-family="'Helvetica Neue', Arial, sans-serif" font-size="15"
          letter-spacing="2" fill="#7d7690">CLICK ANYWHERE TO START</text>
  </svg>

  <foreignObject id="sf-frame-holder" x="0" y="0" width="100%" height="100%"
                 style="display:none">
    <iframe xmlns="http://www.w3.org/1999/xhtml" id="sf-frame"
            allow="pointer-lock; fullscreen; gamepad; accelerometer; gyroscope"
            style="width:100%;height:100%;border:0;display:block;background:#16121c"></iframe>
  </foreignObject>

  <!-- file:// cannot fetch a sibling document, so the launcher asks for the
       game once through this input. The pick is stored; later opens skip it. -->
  <foreignObject x="0" y="0" width="1" height="1" style="overflow:visible">
    <input xmlns="http://www.w3.org/1999/xhtml" id="sf-file" type="file"
           accept=".html,text/html"
           style="position:fixed;left:-9999px;top:0;width:1px;height:1px;opacity:0"/>
  </foreignObject>

  <!-- The tiny document a new about:blank tab starts from. It reads the stored
       file and becomes it. Kept as text so the launcher can substitute the
       wrapper's URL and query before writing it. -->
  <script type="text/plain" id="sf-boot-template"><![CDATA[<!doctype html>
<meta charset="utf-8">
<title>STICKFRAG</title>
<style>
  html, body { margin: 0; height: 100%; background: #16121c; color: #fff4dc;
    font: 800 14px/1.6 ui-sans-serif, system-ui, sans-serif; letter-spacing: .14em; }
  body { display: grid; place-content: center; text-align: center; }
</style>
<div id="s">LOADING STICKFRAG</div>
<script>
(function () {
  var status = document.getElementById("s");
  var told = false;
  function need(reason) {
    if (told) return;
    told = true;
    status.textContent = reason || "ASKING THE LAUNCHER FOR THE FILE";
    try { opener.postMessage({ __sf: "need-file" }, "*"); } catch (e) {}
  }
  function write(html, boot) {
    if (!html || !boot) { need("THE STORED GAME IS EMPTY"); return; }
    window.__SF_LOAD_SOURCE = "idb";
    var read = html.text ? html.text() : Promise.resolve(html);
    read.then(function (h) {
      var at = h.indexOf("</head>");
      document.open();
      document.write(at < 0 ? boot + h : h.slice(0, at) + boot + h.slice(at));
      document.close();
      try { opener.postMessage({ __sf: "launched" }, "*"); } catch (e) {}
    }, function () { need("THE STORED GAME COULD NOT BE READ"); });
  }
  try {
    var req = indexedDB.open("stickfrag", 1);
    req.onupgradeneeded = function () {
      var db = req.result;
      if (!db.objectStoreNames.contains("files")) db.createObjectStore("files");
    };
    req.onerror = function () { need("STORAGE IS UNAVAILABLE"); };
    req.onsuccess = function () {
      var db = req.result;
      try {
        var tx = db.transaction("files", "readonly");
        var get = tx.objectStore("files").get("stickfrag.html");
        get.onerror = function () { need("THE STORED GAME COULD NOT BE READ"); };
        get.onsuccess = function () {
          var v = get.result;
          if (!v || !v.html || !v.boot) { need("NO STORED GAME YET"); return; }
          write(v.html, v.boot);
        };
      } catch (e) { need("STORAGE IS UNAVAILABLE"); }
    };
  } catch (e) { need("STORAGE IS UNAVAILABLE"); }
})();
</script>
]]></script>

  <script><![CDATA[
  (function () {
    var hint = document.getElementById("sf-hint");
    var note = document.getElementById("sf-note");
    var screen = document.getElementById("sf-screen");
    var holder = document.getElementById("sf-frame-holder");
    var frame = document.getElementById("sf-frame");
    var bootTpl = document.getElementById("sf-boot-template");
    var fileInput = document.getElementById("sf-file");
    if (!bootTpl) return;

    var q = "", base = "";
    try {
      var href = String(location.href || "");
      var at = href.indexOf("?");
      if (at >= 0) q = href.slice(at);
      base = href.split("?")[0].split("#")[0];
    } catch (e) {}

    var Q = new URLSearchParams(q);
    var srcOverride = "";
    try {
      if (Q.get("src")) srcOverride = new URL(Q.get("src"), location.href).href;
    } catch (e) {}

    var payloadText = null;  // the game, in memory, this session (fetched or picked)
    var record = null;       // the vault record {html: Blob, boot, nonce, q, source, stamp}
    var blobUrl = null;
    var popup = null;
    var launched = false;
    var launching = false;
    var refilling = false;
    var pending = false;
    var forceTab = false;
    var storage = "idle"; // idle | checking | downloading | storing | ready | failed
    var fromDisk = false;
    try { fromDisk = location.protocol === "file:"; } catch (e) {}

    // HOME returns to the menu, not into the same room again. The launch query
    // (peer/room/mode/map/play) belongs to the first match only.
    var menuQ = "";
    try {
      var mq = new URLSearchParams(q);
      var strip = ["peer", "room", "mode", "map", "play", "bots", "nobots", "offline", "embed", "slot"];
      for (var si = 0; si < strip.length; si++) mq.delete(strip[si]);
      var ms = mq.toString();
      menuQ = ms ? "?" + ms : "";
    } catch (e) { menuQ = q; }

    function safe(v) { return JSON.stringify(v).replace(/</g, "\\\\u003c"); }

    function status(text) { if (hint) hint.textContent = text; }
    function footnote(text) { if (note) note.textContent = text; }

    function looksHtml(s) {
      var head = String(s || "").replace(/^\\uFEFF/, "").replace(/^\\s+/, "").slice(0, 120).toLowerCase();
      return head.indexOf("<!doctype html") === 0 || head.indexOf("<html") === 0;
    }

    function nonceOf(html) {
      var m = /<script nonce="([^"]+)"/.exec(html || "");
      return m ? m[1] : "";
    }

    // Everything the payload needs before its own scripts run: a storage shim
    // for opaque origins, the wrapper flags, the query and the invite base.
    // The payload must not frame its own URL -- inside the wrapper that URL is
    // the SVG, not a game -- so it runs in place in this disposable document.
    function makeBoot(query, nonce) {
      var qq = query === undefined ? q : query;
      return "<script" + (nonce ? ' nonce="' + nonce + '"' : "") + ">(function(){" +
        "try{localStorage.setItem('__sf_probe','1');localStorage.removeItem('__sf_probe');" +
        "localStorage.getItem('__sf_probe')}catch(e){" +
        "var mem=function(){var d={};return{" +
        "getItem:function(k){return Object.prototype.hasOwnProperty.call(d,k)?d[k]:null}," +
        "setItem:function(k,v){d[k]=String(v)}," +
        "removeItem:function(k){delete d[k]}," +
        "clear:function(){d={}}," +
        "key:function(i){return Object.keys(d)[i]??null}," +
        "get length(){return Object.keys(d).length}" +
        "}};" +
        "for(var n of ['localStorage','sessionStorage']){try{" +
        "Object.defineProperty(window,n,{value:mem(),configurable:true})}catch(_){}}" +
        "}" +
        "window.__SF_NO_SELF_FRAME=true;" +
        "window.__SF_FORCE_EMBED=true;" +
        "window.__SF_IN_PLACE=true;" +
        "window.__SF_RELOAD_ON_HOME=true;" +
        "window.__SF_INVITE_BASE=" + safe(base) + ";" +
        (qq ? "window.__SF_PARENT_QUERY=" + safe(qq) + ";" : "") +
        "})();" + "</" + "script>";
    }

    function withBoot(html, query, nonce) {
      var boot = makeBoot(query, nonce === undefined ? nonceOf(html) : nonce);
      var at = html.indexOf("</head>");
      return at < 0 ? boot + html : html.slice(0, at) + boot + html.slice(at);
    }

    function bootDocument() {
      if (!bootTpl) return "";
      return bootTpl.textContent
        .split('"__SF_Q__"').join(safe(q))
        .split('"__SF_BASE__"').join(safe(base));
    }

    // --- IndexedDB vault ---------------------------------------------------
    function dbOpen() {
      return new Promise(function (res, rej) {
        var r = indexedDB.open("stickfrag", 1);
        r.onupgradeneeded = function () {
          var d = r.result;
          if (!d.objectStoreNames.contains("files")) d.createObjectStore("files");
        };
        r.onsuccess = function () { res(r.result); };
        r.onerror = function () { rej(r.error); };
      });
    }
    function vaultGet() {
      return dbOpen().then(function (db) {
        return new Promise(function (res, rej) {
          var g = db.transaction("files", "readonly").objectStore("files").get("stickfrag.html");
          g.onsuccess = function () { res(g.result || null); };
          g.onerror = function () { rej(g.error); };
        });
      });
    }
    function vaultPut(rec) {
      return dbOpen().then(function (db) {
        return new Promise(function (res, rej) {
          var t = db.transaction("files", "readwrite");
          t.objectStore("files").put(rec, "stickfrag.html");
          t.oncomplete = function () { res(); };
          t.onerror = t.onabort = function () { rej(t.error); };
        });
      });
    }
    function vaultClear() {
      return dbOpen().then(function (db) {
        return new Promise(function (res, rej) {
          var t = db.transaction("files", "readwrite");
          t.objectStore("files").clear();
          t.oncomplete = function () { res(); };
          t.onerror = t.onabort = function () { rej(t.error); };
        });
      });
    }

    function blobText(b) {
      return b && b.text ? b.text() : Promise.resolve(b);
    }

    // The game text, from memory if this session has it, else from the vault.
    function readPayload() {
      if (payloadText != null) return Promise.resolve(payloadText);
      if (record && record.html) {
        return blobText(record.html).then(function (h) { payloadText = h; return h; });
      }
      return vaultGet().then(function (rec) {
        if (!rec || !rec.html) return "";
        record = rec;
        return blobText(rec.html).then(function (h) { payloadText = h; return h; });
      });
    }

    // Persist the game and remember it. The Blob is written to storage; the
    // text stays in memory so a tab that cannot read storage is still served.
    function storeText(html, source, stamp) {
      payloadText = html;
      var nonce = nonceOf(html);
      var rec = {
        html: new Blob([html], { type: "text/html" }),
        boot: makeBoot(q, nonce),
        nonce: nonce,
        q: q,
        source: source,
        stamp: stamp
      };
      record = rec;
      return vaultPut(rec).then(function () { return rec; });
    }

    // --- acquiring the game ------------------------------------------------
    function bytes(n) {
      if (!isFinite(n) || n <= 0) return "0 B";
      var u = ["B", "KB", "MB", "GB"], i = 0;
      while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
      return (n >= 10 || i === 0 ? n.toFixed(0) : n.toFixed(1)) + " " + u[i];
    }

    function progress(have, total) {
      if (total) {
        var pct = Math.max(0, Math.min(100, Math.round(have / total * 100)));
        status("DOWNLOADING THE GAME " + pct + "%");
        footnote(bytes(have) + " OF " + bytes(total));
      } else {
        status("DOWNLOADING THE GAME");
        footnote(bytes(have));
      }
    }

    function headStamp(url) {
      return fetch(url, { method: "HEAD", cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error("HEAD " + r.status);
        return (r.headers.get("last-modified") || "") + "|" + (r.headers.get("content-length") || "");
      });
    }

    function fetchText(url, onProgress) {
      return fetch(url, { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status + " for " + url);
        var total = Number(r.headers.get("content-length") || 0);
        if (!r.body || !r.body.getReader) return r.text();
        var reader = r.body.getReader(), dec = new TextDecoder(), parts = [], have = 0;
        function pump() {
          return reader.read().then(function (step) {
            if (step.done) { parts.push(dec.decode()); return parts.join(""); }
            have += step.value.length;
            parts.push(dec.decode(step.value, { stream: true }));
            if (onProgress) onProgress(have, total);
            return pump();
          });
        }
        return pump();
      });
    }

    function acquire() {
      storage = "checking";
      status("CHECKING");
      footnote("");
      var got;
      try { got = vaultGet(); } catch (e) { got = Promise.reject(e); }
      return got.catch(function () { return null; }).then(function (rec) {
        if (fromDisk) {
          if (rec && rec.html) { record = rec; storage = "ready"; ready(); return; }
          storage = "idle";
          status("THE GAME IS NOT STORED YET");
          footnote("CLICK TO CHOOSE stickfrag.html — OR SERVE THIS FOLDER OVER http://");
          return;
        }
        var src = srcOverride || new URL("stickfrag.html", location.href).href;
        var stampP = headStamp(src).catch(function () { return ""; });
        return stampP.then(function (stamp) {
          if (rec && rec.html && rec.source === src && (!stamp || rec.stamp === stamp)) {
            record = rec;
            if (rec.q !== q) {
              var fresh = {
                html: rec.html, boot: makeBoot(q, rec.nonce || ""),
                nonce: rec.nonce || "", q: q, source: rec.source, stamp: rec.stamp
              };
              record = fresh;
              vaultPut(fresh).catch(function () {});
            }
            storage = "ready";
            ready();
            return;
          }
          storage = "downloading";
          progress(0, 0);
          return fetchText(src, progress).then(function (html) {
            if (!looksHtml(html)) throw new Error("The file at " + src + " is not an HTML document.");
            return storeText(html, src, stamp || ("len:" + html.length))
              .catch(function () { /* storage failed: keep it in memory */ })
              .then(function () { storage = "ready"; ready(); });
          });
        });
      }).catch(function (e) {
        storage = "failed";
        status("COULD NOT LOAD THE GAME");
        footnote(((e && e.message) ? e.message : "unknown error").slice(0, 140));
      });
    }

    // --- launcher ----------------------------------------------------------
    function show() {
      if (screen) screen.style.display = "";
      if (holder) holder.setAttribute("style", "display:none");
    }

    function hide() {
      if (screen) screen.style.display = "none";
      if (holder) holder.setAttribute("style", "display:block");
    }

    function pick() {
      if (fileInput) { try { fileInput.click(); } catch (e) {} }
      status("CHOOSE stickfrag.html");
      footnote("THE GAME FILE — IT IS STORED AFTER THIS ONE PICK");
    }

    function ready() {
      if (launched) return;
      if (pending) {
        pending = false;
        // A file:// inline launch does not need a fresh gesture. A tab does:
        // this callback comes from IndexedDB, so window.open would be blocked.
        if (fromDisk && !forceTab) { launch(); return; }
        show();
        status("READY — CLICK TO START");
        footnote("THE GAME IS STORED — CLICK ANYWHERE TO OPEN IT");
        return;
      }
      status("CLICK TO START");
      footnote("IF NOTHING HAPPENS, CLICK ANYWHERE");
      if (fromDisk && !forceTab) launch();
    }

    function failInline(why) {
      if (blobUrl) {
        try { URL.revokeObjectURL(blobUrl); } catch (e) {}
        blobUrl = null;
      }
      try { frame.removeAttribute("src"); } catch (e) {}
      launched = false;
      launching = false;
      forceTab = true;
      show();
      status("COULD NOT START IN PLACE");
      footnote(why || "CLICK TO TRY THE TAB INSTEAD");
    }

    function openInline() {
      hide();
      status("");
      footnote("RUNNING IN THIS PAGE");
      launched = true;
      launching = false;
      readPayload().then(function (html) {
        if (!html) { failInline("THE STORED GAME IS EMPTY"); return; }
        try {
          var doc = withBoot(html);
          blobUrl = URL.createObjectURL(new Blob([doc], { type: "text/html" }));
          var done = false;
          var guard = setTimeout(function () {
            if (!done) failInline("THE INLINE FRAME DID NOT LOAD");
          }, 20000);
          frame.addEventListener("load", function () {
            if (done) return;
            done = true;
            clearTimeout(guard);
            var loadedUrl = blobUrl;
            blobUrl = null;
            setTimeout(function () {
              if (loadedUrl) { try { URL.revokeObjectURL(loadedUrl); } catch (e) {} }
            }, 1500);
          });
          frame.src = blobUrl;
        } catch (e) {
          failInline("THE INLINE FRAME COULD NOT START");
        }
      }, function () { failInline("THE STORED GAME COULD NOT BE READ"); });
      return true;
    }

    function openTab() {
      var win = null;
      try { win = window.open("about:blank", "_blank"); } catch (e) { win = null; }
      if (!win) {
        status("THE BROWSER BLOCKED THE TAB");
        footnote("ALLOW POP-UPS FOR THIS PAGE, THEN CLICK AGAIN");
        return false;
      }
      popup = win;
      try { win.focus(); } catch (e) {}
      try {
        var doc = win.document;
        doc.open();
        doc.write(bootDocument());
        doc.close();
      } catch (e) {
        try { win.close(); } catch (c) {}
        status("THE TAB COULD NOT BE WRITTEN");
        footnote("ALLOW POP-UPS AND TRY AGAIN");
        return false;
      }
      launched = true;
      launching = false;
      hide();
      status("");
      footnote("RUNNING IN THE TAB THAT JUST OPENED");
      // A closed tab must not leave the launcher hidden forever. `closed` is
      // readable cross-origin, so this works without any message from it.
      var watch = setInterval(function () {
        if (!launched) { clearInterval(watch); return; }
        if (popup && popup.closed) {
          clearInterval(watch);
          launched = false;
          launching = false;
          show();
          status("CLICK TO START");
          footnote("THE TAB WAS CLOSED — CLICK ANYWHERE TO OPEN IT AGAIN");
        }
      }, 1000);
      return true;
    }

    function launch() {
      if (launched || launching) return true;
      // The about:blank tab reads the stored file. Wait for the store rather
      // than racing it and falling back to a direct write every time.
      if (storage === "checking" || storage === "downloading" || storage === "storing") {
        pending = true;
        status("PREPARING");
        return false;
      }
      if (storage !== "ready") {
        if (fromDisk) { pick(); return false; }
        status("THE GAME IS NOT READY YET");
        footnote("CHECK THE MESSAGE ABOVE, THEN CLICK AGAIN");
        return false;
      }
      launching = true;
      try {
        if (!forceTab && fromDisk && openInline()) return true;
        if (openTab()) return true;
      } catch (e) {}
      launched = false;
      launching = false;
      show();
      return false;
    }

    function retry() {
      if (launched) return;
      if (fromDisk && storage !== "ready") { pick(); return; }
      launch();
    }

    document.documentElement.addEventListener("click", retry);

    // HOME from the inline frame: navigate the same iframe to a fresh copy of
    // the payload. The old game realm (module cache, listeners, GL context) is
    // destroyed by the navigation. Reloading the whole SVG page would also
    // work, but Firefox refuses the follow-up blob load from a reloaded
    // file:// document.
    function refillInline() {
      if (refilling) return;
      refilling = true;
      show();
      status("RETURNING TO THE MENU");
      footnote("LOADING");
      try { frame.src = "about:blank"; } catch (e) {}
      setTimeout(function () {
        readPayload().then(function (html) {
          if (!html) {
            refilling = false;
            launched = false;
            launching = false;
            show();
            status("COULD NOT RETURN TO THE MENU");
            footnote("CLICK TO START AGAIN");
            return;
          }
          try {
            var doc = withBoot(html, menuQ);
            if (blobUrl) {
              try { URL.revokeObjectURL(blobUrl); } catch (e) {}
              blobUrl = null;
            }
            blobUrl = URL.createObjectURL(new Blob([doc], { type: "text/html" }));
            var guard = setTimeout(function () {
              if (!launched) { refilling = false; return; }
              refilling = false;
              launched = false;
              launching = false;
              show();
              status("COULD NOT RETURN TO THE MENU");
              footnote("CLICK TO START AGAIN");
            }, 20000);
            var back = function () {
              if (frame.src !== blobUrl) return;
              frame.removeEventListener("load", back);
              clearTimeout(guard);
              refilling = false;
              hide();
              status("");
              footnote("RUNNING IN THIS PAGE");
            };
            frame.addEventListener("load", back);
            frame.src = blobUrl;
            launched = true;
            launching = false;
          } catch (e) {
            refilling = false;
            launched = false;
            launching = false;
            show();
            status("COULD NOT RETURN TO THE MENU");
            footnote("CLICK TO START AGAIN");
          }
        }, function () {
          refilling = false;
          launched = false;
          launching = false;
          show();
          status("COULD NOT RETURN TO THE MENU");
          footnote("CLICK TO START AGAIN");
        });
      }, 80);
    }

    function refillTab() {
      readPayload().then(function (html) {
        try {
          var doc = popup.document;
          doc.open();
          doc.write(withBoot(html, menuQ));
          doc.close();
          try { popup.focus(); } catch (e) {}
        } catch (e) {
          launched = false;
          launching = false;
          show();
          status("COULD NOT RETURN TO THE MENU");
          footnote("CLICK TO START AGAIN");
        }
      }, function () {
        launched = false;
        launching = false;
        show();
        status("COULD NOT RETURN TO THE MENU");
        footnote("CLICK TO START AGAIN");
      });
    }

    addEventListener("message", function (event) {
      var data = event.data || {};
      if (data.__sf === "home") {
        if (popup && event.source === popup) {
          refillTab();
          return;
        }
        if (frame && event.source === frame.contentWindow) {
          refillInline();
          return;
        }
      }
      if (!popup || event.source !== popup) return;
      if (data.__sf === "need-file") {
        readPayload().then(function (html) {
          try {
            if (!html) throw new Error("empty");
            var doc = popup.document;
            doc.open();
            doc.write(withBoot(html));
            doc.close();
            try { popup.postMessage({ __sf: "launched" }, "*"); } catch (e) {}
          } catch (e) {
            launched = false;
            launching = false;
            show();
            status("THE TAB COULD NOT READ THE GAME");
            footnote("CLOSE THE TAB, ALLOW POP-UPS, AND CLICK AGAIN");
          }
        });
      }
      // `launched` is informational; the payload stays for HOME.
    });

    if (fileInput) {
      fileInput.addEventListener("change", function () {
        var f = fileInput.files && fileInput.files[0];
        if (!f) return;
        storage = "storing";
        status("READING THE GAME");
        footnote(f.name || "");
        var reader = new FileReader();
        reader.onload = function () {
          var html = String(reader.result || "");
          if (!looksHtml(html)) {
            storage = "failed";
            status("THAT FILE IS NOT THE GAME");
            footnote("CHOOSE stickfrag.html");
            return;
          }
          storeText(html, "file:" + (f.name || ""), "len:" + html.length)
            .catch(function () { /* memory only */ })
            .then(function () { storage = "ready"; ready(); });
        };
        reader.onerror = function () {
          storage = "failed";
          status("THE FILE COULD NOT BE READ");
        };
        reader.readAsText(f);
      });
    }

    // Read the stored copy, else fetch the sibling (http) or ask for the file
    // (file://) before offering the button.
    var booting = Q.get("reset") === "1"
      ? vaultClear().catch(function () {}).then(acquire)
      : acquire();
    booting.catch(function () {});
  })();
  ]]></script>
</svg>
"""


def build() -> None:
    if not SRC.is_file():
        sys.exit(f"build-svg: missing {SRC.relative_to(ROOT)}; build the single file first")
    doc = TEMPLATE
    # An SVG is parsed as XML, so a stray token is a blank page, not a warning.
    try:
        ET.fromstring(doc)
    except ET.ParseError as exc:
        sys.exit(f"build-svg: the wrapper is not well-formed XML: {exc}")
    OUT.write_text(doc, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}  {OUT.stat().st_size:,} bytes")


if __name__ == "__main__":
    build()
