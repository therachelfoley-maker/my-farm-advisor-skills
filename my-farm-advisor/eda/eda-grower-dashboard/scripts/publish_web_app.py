#!/usr/bin/env python3
"""Publish a hosted, offline-first app distribution alongside the standalone dashboard.

Stdlib only.  Reads an existing rendered output directory:

    <out-dir>/dashboard.html          standalone self-contained snapshot (untouched)
    <out-dir>/data/dashboard.json     metadata (grower, farm, generated_utc)

and writes the installable app shell distribution in the same directory:

    <out-dir>/index.html              stable app shell (update checks, status bar, iframe)
    <out-dir>/sw.js                   stable service worker (shell cache + release cache)
    <out-dir>/manifest.webmanifest    PWA manifest
    <out-dir>/version.json            release descriptor (id, url, bytes, sha256, timestamps)
    <out-dir>/icons/*.png             app icons (192, 512, maskable 512, apple touch 180)
    <out-dir>/releases/<id>/dashboard.html   immutable release copy

Releases are content addressed by the dashboard.html SHA-256: re-publishing the
same snapshot reuses its release id; a new snapshot creates the next sequence
for that date.  The standalone dashboard.html is never modified.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import shutil
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "1.0"
ICON_NAMES = {
    "apple-touch-icon.png": 180,
    "icon-192.png": 192,
    "icon-512.png": 512,
    "icon-maskable-512.png": 512,
}


# --------------------------------------------------------------------------- #
# Icons (pure stdlib PNG writer)
# --------------------------------------------------------------------------- #
def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def _write_png(path: Path, width: int, height: int, pixel) -> None:
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            r, g, b, a = pixel(x, y, width, height)
            raw += bytes((r, g, b, a))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _png_chunk(b"IEND", b"")
    )
    path.write_bytes(data)


def _icon_pixel(maskable: bool):
    bg = (15, 45, 29)
    leaf = (163, 217, 119)
    vein = (21, 66, 43)

    def pixel(x: int, y: int, w: int, h: int):
        u = (x + 0.5) / w - 0.5
        v = (y + 0.5) / h - 0.5
        # rounded-square background for the standard icon; full bleed for maskable
        if not maskable:
            rad = 0.16
            dx = max(abs(u) - (0.5 - rad), 0.0)
            dy = max(abs(v) - (0.5 - rad), 0.0)
            if dx * dx + dy * dy > rad * rad:
                return (0, 0, 0, 0)
        scale = 0.78 if maskable else 1.0
        u /= scale
        v /= scale
        # tilted leaf = intersection of two circles (lens shape) + midrib
        ang = math.radians(28.0)
        ca, sa = math.cos(ang), math.sin(ang)
        px = u * ca - v * sa
        py = u * sa + v * ca
        r = 0.28
        cx = 0.13
        in_leaf = ((px - cx) ** 2 + py * py <= r * r) and ((px + cx) ** 2 + py * py <= r * r)
        if in_leaf:
            if abs(px) < 0.008 and -0.23 <= py <= 0.24:
                return (*vein, 255)
            return (*leaf, 255)
        return (*bg, 255)

    return pixel


def write_icons(icons_dir: Path) -> None:
    icons_dir.mkdir(parents=True, exist_ok=True)
    for name, size in ICON_NAMES.items():
        maskable = "maskable" in name
        _write_png(icons_dir / name, size, size, _icon_pixel(maskable))


# --------------------------------------------------------------------------- #
# Templates
# --------------------------------------------------------------------------- #
INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__APP_NAME_HTML__</title>
<meta name="theme-color" content="#143a26">
<link rel="manifest" href="./manifest.webmanifest">
<link rel="apple-touch-icon" href="./icons/apple-touch-icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="./icons/icon-192.png">
<style>
:root{--bg:#0f2d1d;--bar:#143a26;--ink:#eef7ee;--muted:#b8d3c2;--line:#2c5b42;--accent:#a3d977;--warn:#ffd166}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
body{display:flex;flex-direction:column}
header.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:8px 12px;background:var(--bar);border-bottom:1px solid var(--line)}
header.bar h1{font-size:14px;margin:0;font-weight:650;letter-spacing:.01em}
.spacer{flex:1}
.pill{font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid var(--line);color:var(--muted)}
.pill.ok{border-color:#3f7a58;color:var(--accent)}
.pill.off{border-color:#7a5a2e;color:var(--warn)}
button{font:inherit;font-size:12px;color:var(--ink);background:#1d4d34;border:1px solid #3f7a58;border-radius:8px;padding:5px 10px;cursor:pointer}
button:hover{background:#245c3f}
button:disabled{opacity:.55;cursor:default}
button[hidden]{display:none}
#status{padding:6px 12px;border-bottom:1px solid var(--line);background:#123222;font-size:12px;line-height:1.45}
#primary{margin:0;color:var(--ink)}
#meta{margin:2px 0 0;color:var(--muted);font-size:11px}
main{flex:1;position:relative;min-height:0}
#frame{position:absolute;inset:0;width:100%;height:100%;border:0;background:#fff}
#frame[hidden]{display:none}
#empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:24px;text-align:center;color:var(--muted);font-size:14px;line-height:1.5}
#empty[hidden]{display:none}
#empty a{color:var(--accent)}
</style>
</head>
<body>
<header class="bar">
  <h1>__APP_NAME_HTML__</h1>
  <span id="net" class="pill">—</span>
  <span class="spacer"></span>
  <button id="check" type="button">Check now</button>
  <button id="update" type="button" hidden>Restart to update</button>
  <button id="prev" type="button" hidden>Use previous version</button>
</header>
<div id="status" role="status" aria-live="polite">
  <p id="primary">Starting…</p>
  <p id="meta"></p>
</div>
<main>
  <iframe id="frame" title="Grower dashboard" hidden></iframe>
  <div id="empty" hidden><p id="emptyMsg"></p></div>
</main>
<script>
(function () {
  'use strict';
  var STATE_KEY = 'mfa_grower_dashboard_state_v1';
  var RELEASES_CACHE = 'mfa-dashboard-releases-v1';
  var SHELL_CACHE = 'mfa-dashboard-shell-v1';
  var VERSION_URL = new URL('./version.json', document.baseURI).href;
  var CHECK_TIMEOUT_MS = 4000;
  var HEALTH_TIMEOUT_MS = 12000;

  function $(id) { return document.getElementById(id); }
  var state = loadState();
  var pendingActivation = null;
  var healthTimer = null;
  var checking = false;
  var activeLoaded = false;

  function nowIso() { return new Date().toISOString().replace(/\\.\\d{3}Z$/, 'Z'); }
  function fmt(iso) { if (!iso) return '—'; var d = new Date(iso); return isNaN(d.getTime()) ? String(iso) : d.toLocaleString(); }
  function loadState() {
    try { var s = JSON.parse(localStorage.getItem(STATE_KEY) || 'null'); if (s && typeof s === 'object') return s; } catch (e) {}
    return { active: null, previous: null, pending_release: null, last_successful_update_utc: null, last_check_utc: null, last_check_status: null };
  }
  function saveState() { try { localStorage.setItem(STATE_KEY, JSON.stringify(state)); } catch (e) {} }
  function copyRel(rel) {
    return rel ? {
      release_id: rel.release_id, release_url: rel.release_url,
      dashboard_sha256: rel.dashboard_sha256, dashboard_bytes: rel.dashboard_bytes,
      data_snapshot_utc: rel.data_snapshot_utc || null, build_utc: rel.build_utc || null
    } : null;
  }

  function updateUi(message) {
    var pill = $('net');
    pill.textContent = navigator.onLine ? 'Online' : 'Offline';
    pill.className = 'pill ' + (navigator.onLine ? 'ok' : 'off');
    if (message) $('primary').textContent = message;
    var act = state.active;
    var pend = state.pending_release;
    var parts = [];
    parts.push(act ? ('Active release ' + act.release_id) : 'No active release yet');
    if (act && act.data_snapshot_utc) parts.push('data snapshot ' + fmt(act.data_snapshot_utc));
    parts.push('last successful update ' + fmt(state.last_successful_update_utc));
    if (state.previous) parts.push('previous kept: ' + state.previous.release_id);
    $('meta').textContent = parts.join(' · ');
    $('update').hidden = !pend;
    if (pend) $('update').textContent = 'Restart to update to ' + pend.release_id;
    $('prev').hidden = !state.previous;
    var hasActive = !!act;
    if (hasActive) { $('empty').hidden = true; } else { $('frame').hidden = true; $('empty').hidden = false; }
  }

  function showEmpty(msg) {
    activeLoaded = false;
    $('frame').hidden = true;
    $('frame').removeAttribute('src');
    $('empty').hidden = false;
    $('emptyMsg').textContent = msg;
  }

  function frameHealthy(frame) {
    try {
      var doc = frame.contentDocument;
      if (!doc || !doc.body) return false;
      var title = (doc.title || '').trim();
      var text = (doc.body.innerText || doc.body.textContent || '').trim();
      return title.length > 0 && text.length > 200;
    } catch (e) { return false; }
  }

  function loadRelease(url, activation) {
    var frame = $('frame');
    activeLoaded = true;
    pendingActivation = activation || null;
    clearTimeout(healthTimer);
    frame.onload = function () {
      if (pendingActivation) {
        finishActivation(frameHealthy(frame), 'load check');
      } else if (activeLoaded && !frameHealthy(frame)) {
        $('primary').textContent = 'The cached dashboard could not be opened offline. Reconnect and press Check now.';
      }
    };
    if (pendingActivation) {
      healthTimer = setTimeout(function () { finishActivation(false, 'timeout'); }, HEALTH_TIMEOUT_MS);
    }
    $('empty').hidden = true;
    frame.hidden = false;
    frame.src = url;
  }

  function finishActivation(ok, reason) {
    var act = pendingActivation;
    if (!act) return;
    pendingActivation = null;
    clearTimeout(healthTimer);
    if (ok) {
      state.last_successful_update_utc = nowIso();
      saveState();
      pruneReleaseCache();
      updateUi('Opened release ' + act.release_id + ' — first launch health check passed.');
      return;
    }
    deleteCached(act.release_url);
    var failedId = act.release_id;
    var prev = state.previous && state.previous.release_id !== failedId ? state.previous : null;
    if (prev) {
      state.active = prev;
      state.previous = null;
      state.pending_release = null;
      saveState();
      updateUi('Release ' + failedId + ' failed its first health check (' + reason + ') — rolled back to ' + prev.release_id + '.');
      loadRelease(prev.release_url, null);
    } else {
      state.active = null;
      state.pending_release = null;
      saveState();
      showEmpty('Release ' + failedId + ' failed its first health check and no previous version is cached. Connect and press Check now.');
      updateUi();
    }
  }

  async function cacheHas(url) {
    try { var c = await caches.open(RELEASES_CACHE); return !!(await c.match(url)); } catch (e) { return false; }
  }
  async function deleteCached(url) {
    try { var c = await caches.open(RELEASES_CACHE); await c.delete(url); } catch (e) {}
  }
  async function storeRelease(url, buf) {
    var c = await caches.open(RELEASES_CACHE);
    await c.put(url, new Response(buf, { headers: { 'Content-Type': 'text/html; charset=utf-8' } }));
  }
  async function pruneReleaseCache() {
    try {
      var c = await caches.open(RELEASES_CACHE);
      var keep = {};
      if (state.active) keep[state.active.release_url] = 1;
      if (state.previous) keep[state.previous.release_url] = 1;
      if (state.pending_release) keep[state.pending_release.release_url] = 1;
      var keys = await c.keys();
      for (var i = 0; i < keys.length; i++) { if (!keep[keys[i].url]) await c.delete(keys[i]); }
    } catch (e) {}
  }

  async function activateRelease(rel) {
    if (!(await cacheHas(rel.release_url))) {
      $('primary').textContent = 'Release ' + rel.release_id + ' is not cached on this device yet. Connect and press Check now.';
      return false;
    }
    var prev = state.active && state.active.release_id !== rel.release_id ? copyRel(state.active) : state.previous;
    state.previous = prev || null;
    state.active = copyRel(rel);
    state.pending_release = null;
    saveState();
    loadRelease(rel.release_url, copyRel(rel));
    updateUi('Activating release ' + rel.release_id + '…');
    return true;
  }

  async function fetchVersion() {
    var ctrl = new AbortController();
    var timer = setTimeout(function () { ctrl.abort(); }, CHECK_TIMEOUT_MS);
    try {
      var res = await fetch(VERSION_URL + '?t=' + Date.now(), { cache: 'no-store', signal: ctrl.signal });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      var v = await res.json();
      if (!v || !v.release_id || !v.release_url || !v.dashboard_sha256 || typeof v.dashboard_bytes !== 'number') {
        throw new Error('invalid version.json');
      }
      return v;
    } finally { clearTimeout(timer); }
  }

  async function downloadVerified(v, remoteUrl) {
    var res = await fetch(remoteUrl, { cache: 'no-store', headers: { 'X-MFA-Candidate': '1' } });
    if (!res.ok) throw new Error('HTTP ' + res.status + ' downloading release');
    var buf = await res.arrayBuffer();
    if (buf.byteLength !== v.dashboard_bytes) {
      throw new Error('size mismatch: expected ' + v.dashboard_bytes + ', got ' + buf.byteLength);
    }
    if (!(window.crypto && crypto.subtle)) throw new Error('SHA-256 unavailable in this context');
    var digest = await crypto.subtle.digest('SHA-256', buf);
    var hex = Array.from(new Uint8Array(digest)).map(function (b) { return b.toString(16).padStart(2, '0'); }).join('');
    if (hex !== String(v.dashboard_sha256).toLowerCase()) throw new Error('SHA-256 mismatch — candidate rejected');
    return buf;
  }

  async function checkForUpdate() {
    if (checking) return;
    checking = true; $('check').disabled = true;
    $('primary').textContent = 'Checking for updates…';
    try {
      var v = await fetchVersion();
      state.last_check_utc = nowIso(); state.last_check_status = 'ok'; saveState();
      var remoteUrl = new URL(v.release_url, VERSION_URL).href;
      var rel = {
        release_id: v.release_id, release_url: remoteUrl,
        dashboard_sha256: v.dashboard_sha256, dashboard_bytes: v.dashboard_bytes,
        data_snapshot_utc: v.data_snapshot_utc || null, build_utc: v.build_utc || null
      };
      if (state.active && state.active.release_id === rel.release_id && state.active.dashboard_sha256 === rel.dashboard_sha256) {
        if (state.pending_release) { state.pending_release = null; saveState(); }
        if (!activeLoaded) loadRelease(state.active.release_url, null);
        updateUi('Up to date — release ' + rel.release_id + ' is active.');
        return;
      }
      var pend = state.pending_release;
      if (pend && pend.release_id === rel.release_id && pend.dashboard_sha256 === rel.dashboard_sha256 && (await cacheHas(rel.release_url))) {
        if (!activeLoaded && state.active) loadRelease(state.active.release_url, null);
        updateUi('Update ready: release ' + rel.release_id + ' — press Restart to update, or it will activate next launch.');
        return;
      }
      $('primary').textContent = 'Downloading release ' + rel.release_id + '…';
      var buf = await downloadVerified(v, remoteUrl);
      await storeRelease(rel.release_url, buf);
      state.pending_release = rel;
      saveState();
      if (!state.active) {
        await activateRelease(rel);
      } else {
        if (!activeLoaded) loadRelease(state.active.release_url, null);
        updateUi('Update ready: release ' + rel.release_id + ' — press Restart to update, or it will activate next launch.');
      }
    } catch (err) {
      state.last_check_utc = nowIso();
      state.last_check_status = (err && err.name === 'AbortError') ? 'timeout' : 'failed';
      saveState();
      var why = (err && err.message) ? err.message : 'offline';
      if (state.active) {
        if (!activeLoaded) loadRelease(state.active.release_url, null);
        updateUi('Update check failed (' + why + ') — using cached release ' + state.active.release_id + ', data snapshot ' + fmt(state.active.data_snapshot_utc) + '.');
      } else {
        $('primary').textContent = 'Update check failed (' + why + ') — no cached release is available.';
        showEmpty('No dashboard release is cached on this device yet and the update check failed (' + why + '). Connect to the internet and press Check now.');
        updateUi();
      }
    } finally {
      checking = false; $('check').disabled = false;
    }
  }

  async function boot() {
    if (!window.isSecureContext || !('caches' in window) || !('serviceWorker' in navigator)) {
      showEmpty('This installable app needs an HTTPS (or localhost) origin for offline storage. The standalone dashboard.html still opens offline anywhere.');
      updateUi();
      return;
    }
    try { await navigator.serviceWorker.register('./sw.js', { scope: './' }); } catch (e) {}
    try { if (navigator.storage && navigator.storage.persist) { navigator.storage.persist().catch(function () {}); } } catch (e) {}

    if (state.pending_release && (await cacheHas(state.pending_release.release_url))) {
      await activateRelease(state.pending_release);
    } else if (state.active && (await cacheHas(state.active.release_url))) {
      loadRelease(state.active.release_url, null);
    } else if (state.active) {
      showEmpty('The cached dashboard for release ' + state.active.release_id + ' is no longer on this device (browser storage may have been cleared). Connect to the internet and press Check now. The standalone dashboard.html is unaffected.');
    } else {
      showEmpty('Connecting to load the dashboard…');
    }
    updateUi();
    checkForUpdate();
    window.addEventListener('online', function () { updateUi(); checkForUpdate(); });
    window.addEventListener('offline', function () { updateUi(); });
  }

  $('check').addEventListener('click', function () { checkForUpdate(); });
  $('update').addEventListener('click', function () { if (state.pending_release) activateRelease(state.pending_release); });
  $('prev').addEventListener('click', function () { if (state.previous) activateRelease(state.previous); });

  boot();
})();
</script>
</body>
</html>
"""

SW_JS = """/* Stable offline-first service worker for the grower dashboard app shell.
 * Serves the cached shell and immutable release HTML when offline, and picks
 * up fresh shell/release responses when online. Candidate downloads made by
 * the shell carry X-MFA-Candidate and bypass this worker's caching so only
 * size/SHA-256 verified bytes enter the release cache.
 */
'use strict';
var SHELL_CACHE = 'mfa-dashboard-shell-v1';
var RELEASES_CACHE = 'mfa-dashboard-releases-v1';
var SHELL_ASSETS = [
  './index.html',
  './manifest.webmanifest',
  './icons/apple-touch-icon.png',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/icon-maskable-512.png'
];

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(SHELL_CACHE).then(function (cache) { return cache.addAll(SHELL_ASSETS); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', function (event) {
  var req = event.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (req.headers.get('X-MFA-Candidate') === '1') return;

  if (url.pathname.slice(-13) === '/version.json' || url.pathname === '/version.json') {
    event.respondWith(networkFirstNoStore(req));
    return;
  }
  if (url.pathname.indexOf('/releases/') !== -1) {
    event.respondWith(cacheFirstRelease(req));
    return;
  }
  if (req.mode === 'navigate') {
    event.respondWith(networkFirstShell(req));
    return;
  }
});

function networkFirstNoStore(req) {
  return fetch(req, { cache: 'no-store' }).catch(function () {
    return caches.match(req, { ignoreSearch: true }).then(function (hit) {
      if (hit) return hit;
      throw new Error('offline');
    });
  });
}

function cacheFirstRelease(req) {
  return caches.open(RELEASES_CACHE).then(function (cache) {
    return cache.match(req, { ignoreSearch: true }).then(function (hit) {
      if (hit) return hit;
      return fetch(req).then(function (res) {
        if (res && res.ok) { cache.put(req, res.clone()); }
        return res;
      });
    });
  });
}

function networkFirstShell(req) {
  return fetch(req, { cache: 'no-store' }).then(function (res) {
    if (res && res.ok) {
      var copy = res.clone();
      caches.open(SHELL_CACHE).then(function (cache) { cache.put(req, copy); }).catch(function () {});
    }
    return res;
  }).catch(function () {
    return caches.open(SHELL_CACHE).then(function (cache) {
      return cache.match(req, { ignoreSearch: true }).then(function (hit) {
        return hit || cache.match(new URL('./index.html', self.registration.scope).href);
      });
    }).then(function (hit) {
      if (hit) return hit;
      throw new Error('offline');
    });
  });
}
"""


# --------------------------------------------------------------------------- #
# Publishing
# --------------------------------------------------------------------------- #
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def existing_release_for_sha(releases_dir: Path, sha: str) -> str | None:
    if not releases_dir.is_dir():
        return None
    for d in sorted(releases_dir.iterdir()):
        if not d.is_dir():
            continue
        f = d / "dashboard.html"
        if f.is_file() and sha256_file(f) == sha:
            return d.name
    return None


def next_release_id(releases_dir: Path, data_snapshot_utc: str) -> str:
    date_part = data_snapshot_utc[:10].replace("-", ".")
    seqs = []
    if releases_dir.is_dir():
        for d in releases_dir.iterdir():
            if d.is_dir() and d.name.startswith(date_part + "-"):
                tail = d.name[len(date_part) + 1:]
                if tail.isdigit():
                    seqs.append(int(tail))
    return f"{date_part}-{max(seqs) + 1 if seqs else 1}"


def publish(out_dir: Path, app_name: str | None, short_name: str | None) -> dict:
    out_dir = out_dir.resolve()
    dashboard = out_dir / "dashboard.html"
    meta_path = out_dir / "data" / "dashboard.json"
    if not dashboard.is_file():
        raise SystemExit(f"dashboard.html not found under {out_dir}")
    if not meta_path.is_file():
        raise SystemExit(f"data/dashboard.json not found under {out_dir}")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    grower = str(meta.get("grower") or "grower")
    farm = str(meta.get("farm") or "")
    data_snapshot = str(meta.get("generated_utc") or "")
    if not data_snapshot:
        raise SystemExit("data/dashboard.json has no generated_utc")

    app_name = app_name or f"My Farm Advisor — {grower} dashboard"
    short_name = short_name or "Farm Advisor"

    sha = sha256_file(dashboard)
    size = dashboard.stat().st_size
    releases_dir = out_dir / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)

    release_id = existing_release_for_sha(releases_dir, sha) or next_release_id(releases_dir, data_snapshot)
    rel_dir = releases_dir / release_id
    rel_dir.mkdir(parents=True, exist_ok=True)
    rel_html = rel_dir / "dashboard.html"
    if not rel_html.is_file() or sha256_file(rel_html) != sha:
        shutil.copyfile(dashboard, rel_html)
    if sha256_file(rel_html) != sha:
        raise SystemExit("release copy checksum mismatch")

    # Stable app shell, service worker, manifest
    (out_dir / "index.html").write_text(
        INDEX_HTML.replace("__APP_NAME_HTML__", html.escape(app_name)), encoding="utf-8"
    )
    (out_dir / "sw.js").write_text(SW_JS, encoding="utf-8")
    write_icons(out_dir / "icons")

    manifest = {
        "name": app_name,
        "short_name": short_name,
        "description": "Offline grower dashboard — soil, terrain, weather and NDVI snapshot.",
        "start_url": "./index.html",
        "scope": "./",
        "display": "standalone",
        "background_color": "#0f2d1d",
        "theme_color": "#143a26",
        "icons": [
            {"src": "icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    (out_dir / "manifest.webmanifest").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    version = {
        "schema_version": SCHEMA_VERSION,
        "app_name": app_name,
        "grower": grower,
        "farm": farm,
        "release_id": release_id,
        "release_url": f"releases/{release_id}/dashboard.html",
        "dashboard_bytes": size,
        "dashboard_sha256": sha,
        "build_utc": utc_now(),
        "data_snapshot_utc": data_snapshot,
        "standalone_url": "dashboard.html",
    }
    (out_dir / "version.json").write_text(json.dumps(version, indent=2) + "\n", encoding="utf-8")

    # Cloudflare Pages / Netlify style cache headers (harmless text file elsewhere)
    headers = (
        "/version.json\n"
        "  Cache-Control: no-store\n"
        "/sw.js\n"
        "  Cache-Control: no-cache, must-revalidate\n"
        "/index.html\n"
        "  Cache-Control: no-cache, must-revalidate\n"
        "/releases/*\n"
        "  Cache-Control: public, max-age=31536000, immutable\n"
    )
    (out_dir / "_headers").write_text(headers, encoding="utf-8")

    return {
        "out_dir": str(out_dir),
        "release_id": release_id,
        "release_url": version["release_url"],
        "dashboard_bytes": size,
        "dashboard_sha256": sha,
        "data_snapshot_utc": data_snapshot,
        "files": [
            "index.html",
            "sw.js",
            "manifest.webmanifest",
            "version.json",
            "_headers",
            "icons/icon-192.png",
            "icons/icon-512.png",
            "icons/icon-maskable-512.png",
            "icons/apple-touch-icon.png",
            version["release_url"],
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", required=True, help="Rendered dashboard output directory")
    parser.add_argument("--app-name", default=None, help="Full app name for the manifest/shell")
    parser.add_argument("--short-name", default=None, help="Short app name for the manifest")
    args = parser.parse_args()
    result = publish(Path(args.out_dir), args.app_name, args.short_name)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
