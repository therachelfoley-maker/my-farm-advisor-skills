#!/usr/bin/env node
/*
 * Dependency-free smoke test for the hosted app shell (index.html inline script).
 *
 * Usage: node tests/web_app_smoke.mjs <out-dir>/index.html
 *
 * Uses a small fake DOM / Cache Storage / fetch layer to exercise:
 *   - first launch online (download + SHA-256 verify + activate + health check)
 *   - offline relaunch (cached release served, update check failure explained)
 *   - offline first launch with no cache (clear message, no crash)
 *   - newer release discovered -> pending + "Restart to update" -> activation
 *   - corrupt candidate (SHA-256 mismatch) rejected, active untouched
 *   - failed first health check -> rollback to the previous working release
 *   - "Use previous version" toggle
 */

import fs from "node:fs";
import vm from "node:vm";
import nodeCrypto from "node:crypto";

const indexPath = process.argv[2];
if (!indexPath) {
  console.error("usage: node web_app_smoke.mjs <out-dir>/index.html");
  process.exit(2);
}
const html = fs.readFileSync(indexPath, "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
if (!scripts.length) {
  console.error("no inline script found in " + indexPath);
  process.exit(2);
}
const shellScript = scripts[scripts.length - 1];

const failures = [];
const check = (cond, msg) => { if (!cond) failures.push(msg); };
const BASE = "https://example.test/ia-grower/index.html";
const APP_BASE = new URL("./", BASE).href;
const sha = (buf) => nodeCrypto.createHash("sha256").update(Buffer.from(buf)).digest("hex");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function dashboardHtml(tag) {
  return `<!doctype html><html><head><title>Grower dashboard ${tag}</title></head><body><h1>Dashboard ${tag}</h1><p>${"soil weather field data ".repeat(30)}</p></body></html>`;
}
const BROKEN_HTML = "<!doctype html><html><head></head><body></body></html>";

function makeDoc(text) {
  const titleMatch = text.match(/<title>([\s\S]*?)<\/title>/i);
  const bodyMatch = text.match(/<body[^>]*>([\s\S]*?)<\/body>/i);
  const inner = (bodyMatch ? bodyMatch[1] : text)
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return { title: titleMatch ? titleMatch[1] : "", body: { innerText: inner, textContent: inner } };
}

function release(id, htmlText, opts = {}) {
  const bytes = Buffer.from(htmlText, "utf8");
  const digest = opts.wrongSha ? "0".repeat(64) : sha(bytes);
  return {
    id,
    htmlText,
    bytes,
    version: {
      schema_version: "1.0",
      release_id: id,
      release_url: `releases/${id}/dashboard.html`,
      dashboard_bytes: bytes.length,
      dashboard_sha256: digest,
      build_utc: "2026-12-23T01:00:00Z",
      data_snapshot_utc: opts.snapshot || "2026-12-23T00:53:06Z",
    },
  };
}

function launch({ env, served = [], cached = [], stateJson = null }) {
  env = env || { version: null, offline: false };
  const stateMap = new Map();
  if (stateJson) stateMap.set("mfa_grower_dashboard_state_v1", stateJson);
  const cacheStores = new Map();
  if (cached.length) {
    const m = new Map();
    for (const r of cached) m.set(APP_BASE + r.version.release_url, { seed: r.id });
    cacheStores.set("mfa-dashboard-releases-v1", m);
  }
  const caches = {
    async open(name) {
      if (!cacheStores.has(name)) cacheStores.set(name, new Map());
      const m = cacheStores.get(name);
      return {
        async match(req) { const url = typeof req === "string" ? req : req.url; return m.get(url) || null; },
        async put(req, res) { const url = typeof req === "string" ? req : req.url; m.set(url, res); },
        async keys() { return [...m.keys()].map((url) => ({ url })); },
        async delete(req) { const url = typeof req === "string" ? req : req.url; return m.delete(url); },
        async addAll() {},
      };
    },
  };

  const elements = {};
  const elementDefaults = { update: { hidden: true }, prev: { hidden: true }, frame: { hidden: true }, empty: { hidden: true } };
  function makeEl(id) {
    const e = {
      id,
      textContent: "",
      className: "",
      hidden: !!(elementDefaults[id] && elementDefaults[id].hidden),
      disabled: false,
      listeners: {},
      addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
      click() { for (const fn of this.listeners.click || []) fn({ preventDefault() {} }); },
      removeAttribute(n) { if (n === "src") this._src = ""; },
      setAttribute() {},
      get src() { return this._src || ""; },
      set src(v) {
        this._src = String(v);
        const self = this;
        setTimeout(() => { self._load(); }, 5);
      },
      _load() {
        const path = new URL(this._src, BASE).pathname;
        let text = "";
        for (const r of served) {
          if (path.endsWith("/" + r.version.release_url)) { text = r.htmlText; break; }
        }
        this.contentDocument = makeDoc(text);
        if (typeof this.onload === "function") this.onload();
      },
      contentDocument: makeDoc(""),
    };
    return e;
  }
  for (const id of ["net", "primary", "meta", "check", "update", "prev", "frame", "empty", "emptyMsg"]) {
    elements[id] = makeEl(id);
  }

  const winListeners = new Map();
  async function fetchStub(input, opts = {}) {
    if (env.offline) throw new TypeError("Failed to fetch");
    const urlStr = typeof input === "string" ? input : input.url;
    const u = new URL(urlStr, BASE);
    if (u.pathname.endsWith("/version.json")) {
      if (!env.version) return new Response("not found", { status: 404 });
      const descriptor = env.version && env.version.version ? env.version.version : env.version;
      return new Response(JSON.stringify(descriptor), { status: 200, headers: { "content-type": "application/json" } });
    }
    for (const r of served) {
      if (u.pathname.endsWith("/" + r.version.release_url)) {
        return new Response(r.bytes, { status: 200, headers: { "content-type": "text/html" } });
      }
    }
    return new Response("not found", { status: 404 });
  }

  const sandbox = {
    console,
    URL,
    URLSearchParams,
    AbortController,
    Response,
    setTimeout,
    clearTimeout,
    crypto: globalThis.crypto,
    document: { baseURI: BASE, getElementById: (id) => elements[id] || null },
    isSecureContext: true,
    navigator: {
      onLine: !env.offline,
      serviceWorker: { register: async () => ({}) },
      storage: { persist: async () => true },
    },
    localStorage: {
      getItem: (k) => (stateMap.has(k) ? stateMap.get(k) : null),
      setItem: (k, v) => stateMap.set(k, String(v)),
      removeItem: (k) => stateMap.delete(k),
    },
    caches,
    fetch: fetchStub,
    addEventListener(type, fn) {
      if (!winListeners.has(type)) winListeners.set(type, []);
      winListeners.get(type).push(fn);
    },
    dispatchEvent(ev) { for (const fn of winListeners.get(ev.type) || []) fn(ev); },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(shellScript, sandbox);

  return {
    env,
    elements,
    stateMap,
    cacheStores,
    async settle(ms = 120) { await sleep(ms); },
    state() {
      const raw = stateMap.get("mfa_grower_dashboard_state_v1");
      return raw ? JSON.parse(raw) : null;
    },
    cacheUrls(name = "mfa-dashboard-releases-v1") {
      const m = cacheStores.get(name);
      return m ? [...m.keys()] : [];
    },
    setOnline(online) {
      env.offline = !online;
      sandbox.navigator.onLine = online;
      sandbox.dispatchEvent({ type: online ? "online" : "offline" });
    },
  };
}

// --------------------------------------------------------------------------- //

async function waitFor(fn, timeoutMs = 4000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (fn()) return true;
    await sleep(10);
  }
  return false;
}

const A = release("2026.12.23-1", dashboardHtml("A"));
const B = release("2026.12.24-1", dashboardHtml("B"), { snapshot: "2026-12-24T00:00:00Z" });
const C = release("2026.12.25-1", dashboardHtml("C"), { wrongSha: true });
const D = release("2026.12.25-2", BROKEN_HTML);

// 1. first launch online: download, verify, activate, health check
const app1 = launch({ env: { version: A, offline: false }, served: [A] });
await waitFor(() => {
  const st = app1.state();
  return !!(st && st.active && st.last_successful_update_utc);
});
{
  const st = app1.state();
  check(st && st.active && st.active.release_id === A.id, "S1: active release A after first launch");
  check(!!(st && st.last_successful_update_utc), "S1: last successful update recorded");
  check(app1.elements.frame.hidden === false, "S1: iframe visible");
  check(app1.elements.frame.src.endsWith(A.version.release_url), "S1: iframe src is release A");
  check(app1.elements.empty.hidden === true, "S1: empty state hidden");
  check(app1.elements.meta.textContent.includes(A.id), "S1: meta shows active release id");
  check(app1.cacheUrls().some((u) => u.endsWith(A.version.release_url)), "S1: release A stored in cache");
  check(app1.elements.update.hidden === true, "S1: update button hidden when current");
}
const stateA = app1.state();

// 2. offline relaunch with cached A; then coming online discovers B
{
  const app = launch({ env: { version: A, offline: true }, served: [A, B], cached: [A], stateJson: JSON.stringify(stateA) });
  await waitFor(() => app.state() && app.state().active && app.elements.primary.textContent.includes("using cached release"));
  check(app.state().active.release_id === A.id, "S2: active release A stays on offline relaunch");
  check(app.elements.frame.src.endsWith(A.version.release_url), "S2: cached release loaded in iframe");
  check(app.elements.primary.textContent.includes("using cached release"), "S2: offline uses cached release message");
  check(app.elements.net.textContent === "Offline", "S2: offline pill");
  // device comes back online and remote now advertises B
  app.env.version = B;
  app.setOnline(true);
  await waitFor(() => app.state().pending_release && app.state().pending_release.release_id === B.id);
  check(app.state().active.release_id === A.id, "S2b: active stays A while update pending");
  check(app.state().pending_release && app.state().pending_release.release_id === B.id, "S2b: online event discovers pending B");
  check(app.elements.update.hidden === false, "S2b: Restart to update shown");
}
// 2c. offline first launch, nothing cached
{
  const app = launch({ env: { version: A, offline: true }, served: [A] });
  await waitFor(() => app.elements.emptyMsg.textContent.includes("No dashboard release is cached"));
  check(app.elements.empty.hidden === false, "S2c: empty state shown");
  check(app.elements.emptyMsg.textContent.includes("No dashboard release is cached"), "S2c: clear no-cache message");
  check(app.elements.primary.textContent.toLowerCase().includes("update check failed"), "S2c: failed update check explained");
}

// 3. update available while active: pending + restart activation + previous retained
{
  const app = launch({ env: { version: B, offline: false }, served: [A, B], cached: [A], stateJson: JSON.stringify(stateA) });
  await waitFor(() => app.state() && app.state().pending_release && app.state().pending_release.release_id === B.id);
  check(app.state().active.release_id === A.id, "S3: active stays A before restart");
  check(app.state().pending_release && app.state().pending_release.release_id === B.id, "S3: pending B recorded");
  check(app.elements.update.hidden === false && app.elements.update.textContent.includes(B.id), "S3: Restart to update names B");
  check(app.cacheUrls().some((u) => u.endsWith(B.version.release_url)), "S3: B downloaded into cache");
  app.elements.update.click();
  await waitFor(() => {
    const st = app.state();
    return st && st.active && st.active.release_id === B.id && st.previous && st.previous.release_id === A.id;
  });
  const st = app.state();
  check(st.active.release_id === B.id, "S3: after restart active is B");
  check(st.previous && st.previous.release_id === A.id, "S3: previous A retained");
  check(st.pending_release === null, "S3: pending cleared after activation");
  check(app.elements.prev.hidden === false, "S3: Use previous version shown");
}
const stateB = launch({ env: { version: B, offline: false }, served: [A, B], cached: [A], stateJson: JSON.stringify(stateA) });
await waitFor(() => stateB.state() && stateB.state().pending_release);
stateB.elements.update.click();
await waitFor(() => stateB.state() && stateB.state().active && stateB.state().active.release_id === B.id);
const stateAfterB = stateB.state();

// 4. corrupt candidate rejected (SHA-256 mismatch); active untouched
{
  const app = launch({ env: { version: C, offline: false }, served: [A, B, C], cached: [A, B], stateJson: JSON.stringify(stateAfterB) });
  await waitFor(() => app.elements.primary.textContent.includes("SHA-256 mismatch"));
  check(app.state().active.release_id === B.id, "S4: active stays B after corrupt candidate");
  check(!app.state().pending_release, "S4: no pending release on checksum mismatch");
  check(!app.cacheUrls().some((u) => u.endsWith(C.version.release_url)), "S4: corrupt candidate not stored");
  check(app.elements.primary.textContent.includes("SHA-256 mismatch"), "S4: checksum rejection reported");
}

// 5. failed first health check -> rollback to previous working release
{
  const app = launch({ env: { version: D, offline: false }, served: [A, B, D], cached: [A, B], stateJson: JSON.stringify(stateAfterB) });
  await waitFor(() => app.state() && app.state().pending_release && app.state().pending_release.release_id === D.id);
  check(app.state().pending_release && app.state().pending_release.release_id === D.id, "S5: pending broken D downloaded");
  app.elements.update.click();
  await waitFor(() => app.elements.primary.textContent.includes("rolled back"));
  const st = app.state();
  check(st.active.release_id === B.id, "S5: rolled back to previous working B");
  check(!app.cacheUrls().some((u) => u.endsWith(D.version.release_url)), "S5: broken D removed from cache");
  check(app.elements.primary.textContent.includes("rolled back"), "S5: rollback reported to user");
}

// 6. "Use previous version" toggles active/previous
{
  const app = launch({ env: { version: B, offline: false }, served: [A, B], cached: [A, B], stateJson: JSON.stringify(stateAfterB) });
  await waitFor(() => app.state() && app.state().active && app.elements.frame.hidden === false);
  app.elements.prev.click();
  await waitFor(() => app.state() && app.state().active && app.state().active.release_id === A.id);
  check(app.state().active.release_id === A.id, "S6: previous version activated");
  check(app.state().previous && app.state().previous.release_id === B.id, "S6: former active kept as previous");
}

if (failures.length) {
  console.error("FAILURES:");
  for (const f of failures) console.error(" - " + f);
  process.exit(1);
}
console.log("ok — web app shell smoke tests passed");
