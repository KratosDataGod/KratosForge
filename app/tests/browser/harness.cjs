// Opens the real app UI (app/ui/index.html) in Chromium with the desktop shell replaced by a stub,
// so pages can be driven and screenshotted without Windows, Tauri or a Fabric tenant.
// Engine calls listed in `engine` go to the real Python engine (python -m fabric_desktop.server);
// every other call is answered by `mocks` (a method name -> function(params) map) or fails, as
// it does when the engine can't reach Fabric.
//
// Needs Playwright and a Chromium: NODE_PATH="$(npm root -g)" node --test --test-concurrency=1 "app/tests/browser/*.test.cjs"
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const readline = require("node:readline");
const { spawn } = require("node:child_process");

let playwright = null;
try { playwright = require("playwright"); } catch { /* not installed: tests skip */ }

const ROOT = path.join(__dirname, "..", "..", "..");
const INDEX = path.join(ROOT, "app", "ui", "index.html");

// The Python engine, one JSON request per line, as the shell runs it.
function startEngine(engineEnv = {}) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "fd-engine-"));
  const python = process.env.FABRIC_DESKTOP_PYTHON || (process.platform === "win32" ? "python" : "python3");
  const proc = spawn(python, ["-m", "fabric_desktop.server"], {
    cwd: path.join(ROOT, "sidecar"),
    env: { ...process.env, LOCALAPPDATA: home, HOME: home, USERPROFILE: home, ...engineEnv },
    stdio: ["pipe", "pipe", "inherit"],
  });
  const waiting = new Map();
  let next = 1;
  proc.on("exit", (code, signal) => {  // nothing more will answer: settle every call still waiting
    for (const done of waiting.values()) done({ exited: code ?? signal, error: "the engine stopped" });
    waiting.clear();
  });
  proc.stdin.on("error", () => {});  // a write to an engine that has stopped: the exit above answers it
  readline.createInterface({ input: proc.stdout }).on("line", (line) => {
    const reply = JSON.parse(line);
    const done = waiting.get(reply.id);
    waiting.delete(reply.id);
    if (done) done(reply);
  });
  return {
    call(method, params) {
      const id = next++;
      return new Promise((resolve) => {
        waiting.set(id, resolve);
        proc.stdin.write(JSON.stringify({ id, method, params }) + "\n");
      });
    },
    home,
    stop() { proc.kill(); fs.rmSync(home, { recursive: true, force: true }); },
  };
}

// The policy the shell sets (tauri.conf.json app.security.csp), with a fresh style nonce added the way
// Tauri adds one: to style-src, and to each <style> in index.html (the editors read it from #style-nonce).
function appCsp(nonce) {
  const conf = JSON.parse(fs.readFileSync(path.join(ROOT, "app", "src-tauri", "tauri.conf.json"), "utf8"));
  const csp = { ...conf.app.security.csp };
  csp["style-src"] = `${csp["style-src"]} 'nonce-${nonce}'`;
  return Object.entries(csp).map(([k, v]) => `${k} ${[].concat(v).join(" ")}`).join("; ");
}

// Serves app/ui from an http origin with the shell's CSP header, so 'self' means the app's own files
// and anything the policy blocks fails here as it would in the packaged app (HD-020).
async function serveWithCsp(page) {
  const nonce = require("node:crypto").randomBytes(16).toString("base64");
  const policy = appCsp(nonce);
  const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".png": "image/png",
    ".svg": "image/svg+xml", ".json": "application/json", ".woff2": "font/woff2" };
  await page.route("http://app.test/**", async (route) => {
    const rel = decodeURIComponent(new URL(route.request().url()).pathname).replace(/^\/+/, "");
    const file = path.join(ROOT, "app", "ui", rel);
    if (!file.startsWith(path.join(ROOT, "app", "ui")) || !fs.existsSync(file)) return route.fulfill({ status: 404 });
    let body = fs.readFileSync(file);
    if (rel === "index.html") body = body.toString("utf8").replace(/<style\b/g, `<style nonce="${nonce}"`);
    await route.fulfill({ status: 200, body, headers: {
      "content-type": types[path.extname(file)] || "application/octet-stream", "content-security-policy": policy } });
  });
  return "http://app.test/index.html";
}

// holdCheck: the component and update check doesn't answer until the test calls
// page.evaluate(() => __fdReleaseCheck()), as a slow release check would (UX-020).
// csp: serve the page with the shell's Content Security Policy; `violations` collects what it blocks.
// Use csp for a test that reloads the page and reads localStorage back: from file://, Chromium
// sometimes loses the page's localStorage across a reload under load (back-forward.test.cjs).
// search: added to the page's address, as the shell opens a pop-out window with ?popout=<section>.
// video: a folder to record the session into as a .webm (the skins demo); saved when close() ends it.
// scale: the device pixel ratio, for a sharper screenshot (2 for a review image).
// engine: "all" sends every call to the real engine (mocks are then unused); engineEnv adds to its environment.
// Shell commands (anything but rpc) are recorded in window.__fdShellCalls; window.__fdEmit(event, payload)
// delivers an event to the page's listeners, as the shell's emit does.
async function openApp({ mocks = {}, engine = [], storage = {}, viewport = { width: 1440, height: 940 }, holdCheck = false,
  csp = false, search = "", video = null, scale = 1, nullText = [], engineEnv = {} } = {}) {
  // Start the engine and wait for it (Python and its imports, seconds on a busy runner) before the browser
  // opens, so that time isn't counted against the first test's own waits, and a failure leaves no browser
  // open. Any method answers once it is up; this one is unknown, so the engine only refuses it.
  const real = engine.length ? startEngine(engineEnv) : null;
  if (real) {
    let timer;
    const up = await Promise.race([real.call("test_harness_engine_started", {}),
      new Promise((resolve) => { timer = setTimeout(resolve, 120000); })]);
    clearTimeout(timer);
    if (!up || "exited" in up) {
      real.stop();
      throw new Error(up ? `The engine stopped as it started (exit code ${up.exited})` : "The engine didn't start in 120 s");
    }
  }
  const browser = await playwright.chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  const page = await browser.newPage(video ? { viewport, deviceScaleFactor: scale, recordVideo: { dir: video, size: viewport } }
    : { viewport, deviceScaleFactor: scale });
  const calls = [];
  mocks = { environment: () => ({ python: "Python 3 (test)", user: null }), ...mocks };
  await page.exposeFunction("__fdCall", async (method, params) => {
    calls.push({ method, params });
    if (real && (engine === "all" || engine.includes(method))) {
      const reply = await real.call(method, params);
      return reply.error ? { error: reply.error } : { result: reply.result };
    }
    try {
      const fn = mocks[method];
      if (!fn) return { error: `${method} isn't available in this test` };
      return { result: await fn(params || {}) };
    } catch (err) {
      return { error: String(err.message || err) };
    }
  });
  // The one-time KratosForge announcement covers the window; only its own test wants it.
  storage = { "fd.rename.kratosforge.seen": "1", ...storage };
  await page.addInitScript(({ storage, holdCheck }) => {
    for (const [k, v] of Object.entries(storage)) localStorage.setItem(k, v);
    const shell = {
      check_components: { app: { version: "0.0.0-test", commit: "" }, sidecar: { version: "test", editable: true },
        latest: { channel: "stable" }, python_ok: true, python: "Python 3 (test)" },
    };
    window.__TAURI__ = {
      core: {
        invoke: async (cmd, args) => {
          // The real shell answers after every script has loaded; so does this one.
          if (document.readyState === "loading") await new Promise((r) => addEventListener("DOMContentLoaded", r));
          if (cmd !== "rpc") { window.__fdShellCalls.push({ cmd, args }); return shell[cmd] ?? null; }
          const out = await window.__fdCall(args.method, args.params);
          if (out.error) throw out.error;
          return out.result;
        },
      },
      event: { listen: async (name, fn) => { (listeners[name] ||= []).push(fn); return () => {}; } },
    };
    window.__fdShellCalls = [];
    const listeners = {};
    window.__fdEmit = (name, payload) => (listeners[name] || []).forEach((fn) => fn({ event: name, payload }));
    if (holdCheck) {
      const held = new Promise((resolve) => { window.__fdReleaseCheck = resolve; });
      const invoke = window.__TAURI__.core.invoke;
      window.__TAURI__.core.invoke = async (cmd, args) => {
        if (cmd === "check_components") await held;
        return invoke(cmd, args);
      };
    }
  }, { storage, holdCheck });
  const errors = [];
  const violations = [];
  page.on("pageerror", (err) => errors.push(String(err)));
  const shownNull = await watchNullText(page);
  if (csp) {
    await page.exposeFunction("__fdCspViolation", (v) => { violations.push(v); });
    await page.addInitScript(() => document.addEventListener("securitypolicyviolation", (e) =>
      window.__fdCspViolation(`${e.violatedDirective} blocked ${e.blockedURI || "inline"} (${e.sourceFile || "?"}:${e.lineNumber})`)));
  }
  await page.goto((csp ? await serveWithCsp(page) : `file://${INDEX}`) + search);
  await page.waitForFunction(() => typeof openSqlQuery === "function");
  return {
    page, calls, errors, violations, engineHome: real?.home,
    shownNull,
    async close() {
      await browser.close();
      real?.stop();
      nullTextCheck(shownNull, nullText);
    },
  };
}

// A missing value the page shows as text. replaceChildren(a, null, b), append(undefined) or `${x}` with x
// undefined writes the words "null" or "undefined" into the window (WR-523 was one), and nothing else fails.
// Every page opened here is watched: a text node that is only "null" or "undefined", and a node method handed
// null or undefined as a child, are recorded with where they were added, and close() fails the test for them.
// A test that shows the word on purpose (a SQL cell's value, say) names where: `nullText` takes CSS selectors
// whose elements may hold it; that excuses the text only, never a node method handed null or undefined. The
// check runs in close(), so a test that never calls it isn't checked. NULLTEXT_REPORT=<file> appends what was
// found there instead of failing.
async function watchNullText(page) {
  const found = [];
  await page.exposeFunction("__fdNullText", (hit) => { found.push(hit); });
  await page.addInitScript(() => {
    const where = (el) => {
      const path = [];
      for (let n = el; n && n.nodeType === 1 && path.length < 5; n = n.parentElement) {
        path.unshift(n.localName + (n.id ? `#${n.id}` : "") + [...n.classList].slice(0, 2).map((c) => `.${c}`).join(""));
      }
      return path.join(" > ");
    };
    const say = (kind, text, el, stack) => window.__fdNullText({ kind, text, where: where(el), stack: stack || "" })
      .catch(() => {});
    const bare = (t) => /^\s*(null|undefined)\s*$/.test(t);
    // a node method handed null or undefined: the call site, which the text alone can't say
    for (const proto of [Element.prototype, Document.prototype, DocumentFragment.prototype, CharacterData.prototype]) {
      for (const name of ["append", "prepend", "replaceChildren", "before", "after", "replaceWith"]) {
        const real = Object.getOwnPropertyDescriptor(proto, name)?.value;
        if (typeof real !== "function") continue;
        Object.defineProperty(proto, name, { configurable: true, writable: true, value: function (...nodes) {
          if (nodes.some((n) => n === null || n === undefined)) {
            const stack = String(new Error().stack || "").split("\n").slice(2, 6).map((l) => l.trim()).join(" | ");
            say(`${name}(${nodes.map((n) => (n === null ? "null" : n === undefined ? "undefined" : "...")).join(", ")})`,
              "", this.nodeType === 1 ? this : this.parentElement, stack);
          }
          return real.apply(this, nodes);
        } });
      }
    }
    const check = (node) => {
      if (node.nodeType === 3) {
        if (bare(node.data)) window.__fdNullTextSeen(node);
      } else if (node.nodeType === 1 || node.nodeType === 11) {
        const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
        for (let t = walk.nextNode(); t; t = walk.nextNode()) if (bare(t.data)) window.__fdNullTextSeen(t);
      }
    };
    const seen = new WeakSet();
    window.__fdNullTextSeen = (t) => {
      if (seen.has(t) || !t.isConnected) return;
      seen.add(t);
      say("text", t.data.trim(), t.parentElement);
    };
    const watch = new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === "characterData") check(r.target);
        else r.addedNodes.forEach(check);
      }
    });
    watch.observe(document, { childList: true, subtree: true, characterData: true });
  });
  return found;
}

// Where a page shows data as it is, the word is the value: a result table's cell, a JSON null, a chart's
// category label, a column's most common values.
const DATA_SHOWN = ["td", ".json-null", ".chart-label", ".top-values"];

function nullTextCheck(found, allowedHere) {
  const allowed = [...DATA_SHOWN, ...allowedHere];
  const hits = found.filter((h) => !(h.kind === "text" && allowed.some((sel) => h.where && h.where.split(" > ")
    .some((part) => matchesPart(part, sel)))));
  if (!hits.length) return;
  const lines = [...new Set(hits.map((h) => `${h.kind}${h.text ? ` "${h.text}"` : ""} in ${h.where || "?"}${h.stack ? ` at ${h.stack}` : ""}`))];
  if (process.env.NULLTEXT_REPORT) {
    fs.appendFileSync(process.env.NULLTEXT_REPORT, lines.map((l) => JSON.stringify({ test: process.argv[1], hit: l })).join("\n") + "\n");
    return;
  }
  throw new Error(`The page showed a missing value as text (null or undefined):\n  ${lines.join("\n  ")}`);
}

// `part` is one step of a recorded path (tag#id.class.class); `sel` a simple selector: .class, #id or tag
function matchesPart(part, sel) {
  if (sel.startsWith(".")) return part.split(".").slice(1).includes(sel.slice(1));
  if (sel.startsWith("#")) return part.includes(sel) && /^[^.]*$/.test(part.split(sel)[1].split(".")[0] || "");
  return part.split(/[#.]/)[0] === sel;
}

// Engine calls for the SQL page's managed runs (SQL-003) that finish at once: `answer(params)` returns
// { columns, rows } for a query, or throws to fail it with that message.
function sqlRunMocks(answer) {
  const done = new Map();
  let next = 1;
  return {
    sql_start: (params) => {
      const id = `run${next++}`;
      let status;
      try {
        const { columns, rows } = answer(params);
        done.set(id, { columns, rows });
        status = { id, state: "completed", target: "lakehouse", rows: rows.length, columns, seconds: 0.01 };
      } catch (err) {
        status = { id, state: "failed", error: String(err.message || err), error_kind: err.kind || "sql", rows: 0, columns: [], seconds: 0.01,
          ...(err.batch ? { failed_batch: err.batch } : {}) };
      }
      return status;
    },
    sql_status: ({ execution }) => ({ id: execution, state: "completed", rows: done.get(execution).rows.length, seconds: 0.01 }),
    sql_page: ({ execution, offset = 0, limit = 1000 }) => {
      const { columns, rows } = done.get(execution);
      const page = rows.slice(offset, offset + limit);
      return { id: execution, offset, limit, rows: page, columns, total: rows.length,
        has_previous: offset > 0, has_next: offset + page.length < rows.length };
    },
  };
}

// The app reads Source control's repositories once, 1.5 s after it starts (git.js). A test that counts the
// calls one action makes waits for that read first, so it isn't counted when the page starts slowly.
async function startupReads(app) {
  for (const end = Date.now() + 10000; !app.calls.some((c) => c.method === "git_info"); await new Promise((r) => setTimeout(r, 25))) {
    if (Date.now() > end) throw new Error("the app's startup read of Source control (git_info) never came");
  }
}

// axe-core, when installed (the axe tests skip without it).
let axeSource = null;
try { axeSource = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8"); } catch { /* not installed */ }

// Resolves once every animation that ends has ended; endless ones (a spinner) don't hold it up.
function animationsDone(page) {
  return page.waitForFunction(() => document.getAnimations()
    .every((a) => a.playState !== "running" || a.effect?.getComputedTiming().iterations === Infinity));
}

// Before axe looks: no motion, and every animation that ends has ended. Dialogs and panels fade in
// (motion.js), and axe measures contrast on the colors as drawn, so mid-way it sees faded text
// (#1297, #1334, #1337).
async function settleForAxe(page) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await animationsDone(page);
}

// The serious and critical axe findings in `scope` (a CSS selector), as "rule @ targets" lines.
// It settles the page first (settleForAxe).
async function axeFindings(page, scope, { tags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"], off = [] } = {}) {
  await settleForAxe(page);
  if (!(await page.evaluate(() => typeof window.axe === "object"))) await page.addScriptTag({ content: axeSource });
  return page.evaluate(async ([scope, tags, off]) => {
    const rules = Object.fromEntries(off.map((id) => [id, { enabled: false }]));  // e.g. contrast, which a contrast theme sets
    const r = await window.axe.run(document.querySelector(scope), { runOnly: tags, rules });
    return r.violations.filter((v) => ["serious", "critical"].includes(v.impact)).map((v) => `${v.id} @ ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
  }, [scope, tags, off]);
}

// Settings > General folds its rarely changed groups (WR-549). Tests of what is inside them start with
// every fold open, as someone who opened them once sees the page: pass it as (part of) openApp's storage.
const SETTINGS_FOLDS_OPEN = Object.fromEntries(["layout", "living", "editor", "notifications", "updates.more", "optimize"]
  .map((id) => [`fd.fold.settings.${id}`, "0"]));

module.exports = { playwright, openApp, SETTINGS_FOLDS_OPEN, sqlRunMocks, startupReads, axeSource, axeFindings, animationsDone, settleForAxe };
