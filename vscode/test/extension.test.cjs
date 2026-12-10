// The extension's own controller (src/extension.ts, WR-515): the kernel's run, pairing, Stop and the
// commands, against a stand-in for VS Code's API and a stand-in KratosForge that proves the hello and
// answers each route as a test scripts it. channel.test.cjs and compat.test.cjs cover the channel against
// the real engine; remote.test.cjs covers remote windows.
const { test, beforeEach, before, after } = require("node:test");
const assert = require("node:assert");
const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const Module = require("node:module");
const os = require("node:os");
const path = require("node:path");

const HELLO = "hello_" + "e".repeat(32);
const TOKEN = "kfp_" + "K".repeat(43);
const NEW_TOKEN = "kfp_" + "N".repeat(43);

// "KratosForge": answers each route with what `routes` gives for it, and records every call.
let server, home, calls, routes;
before(async () => {
  home = fs.mkdtempSync(path.join(os.tmpdir(), "kf-ext-"));
  const dir = path.join(home, "FabricDesktop");
  fs.mkdirSync(dir);
  server = http.createServer((req, res) => {
    let text = "";
    req.on("data", (c) => { text += c; });
    req.on("end", () => {
      const url = new URL(req.url, "http://127.0.0.1");
      const send = (status, payload) => { res.writeHead(status, { "Content-Type": "application/json" }); res.end(JSON.stringify(payload)); };
      if (url.pathname === "/v1/hello") {
        return send(200, { ok: true, result: { proof: crypto.createHmac("sha256", HELLO).update(url.searchParams.get("nonce") || "").digest("hex"), api: 1 } });
      }
      const call = { method: req.method, path: url.pathname, auth: req.headers.authorization || "", hello: req.headers["x-kratosforge-hello"] || "",
        body: text ? JSON.parse(text) : undefined };
      calls.push(call);
      const route = routes[`${req.method} ${url.pathname.replace(/^\/v1\/pair\/.+$/, "/v1/pair/:id")}`];
      const got = route ? route(call) : { status: 404, error: { code: "not_found", message: "Not a route this stand-in knows." } };
      send(got.status || 200, got.error ? { ok: false, error: got.error } : { ok: true, result: got.result });
    });
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  fs.writeFileSync(path.join(dir, "editor-port"), `${server.address().port} ${HELLO}`);
});
after(() => server.close());

const saved = { LOCALAPPDATA: process.env.LOCALAPPDATA };
before(() => { process.env.LOCALAPPDATA = home; });
after(() => { if (saved.LOCALAPPDATA === undefined) delete process.env.LOCALAPPDATA; else process.env.LOCALAPPDATA = saved.LOCALAPPDATA; });

const NOT_PAIRED = { status: 401, error: { code: "not_paired", message: "This VS Code window isn't paired with KratosForge, or its pairing ended. Pick KratosForge as the kernel again to pair it." } };
const snap = (status, version, outputs, count = 7) => ({ result: { status, version, execution_count: count, seconds: 0.1, outputs } });

beforeEach(() => {
  calls = [];
  routes = {
    "GET /v1/status": (c) => (c.auth === `Bearer ${TOKEN}` || c.auth === `Bearer ${NEW_TOKEN}` ? { result: { app: "KratosForge", version: "1", pairing: {} } } : NOT_PAIRED),
    "POST /v1/run": () => snap("ok", 1, [{ type: "stream", text: "hi\n" }]),
  };
});

// The parts of VS Code's API the extension uses, recording what it shows.
function fakeVscode({ file = path.join(home, "repo", "nb", "a.ipynb"), scheme = "file", untitled = false, workspace = null,
  answer = undefined, cancelled = false, openFails = false } = {}) {
  const shown = [];
  const commands = {};
  const runs = [];
  const status = { text: "", tooltip: "", shown: 0 };
  let controller;
  const notebook = { uri: { scheme, fsPath: file, toString: () => `${scheme}://${file}` }, isUntitled: untitled };
  const progress = [];
  let cancelPairing = false;
  const vscode = {
    env: {
      remoteName: undefined,
      openExternal: async (t) => {
        shown.push(["open", typeof t === "string" ? t : `uri:${t.toString()}`]);
        if (openFails && typeof t === "string") throw new Error("not a link VS Code opens as text");
        return true;
      },
    },
    StatusBarAlignment: { Left: 1 },
    ProgressLocation: { Notification: 15 },
    NotebookCellKind: { Markup: 1, Code: 2 },
    Uri: { parse: (s) => ({ toString: () => s }) },
    NotebookCellOutput: class { constructor(items) { this.items = items; } },
    NotebookCellOutputItem: class {
      static error(e) { return { error: e }; }
      static text(t, mime) { return { text: t, mime }; }
      constructor(bytes, mime) { this.bytes = bytes; this.mime = mime; }
    },
    window: {
      createStatusBarItem: () => Object.assign(status, { show() { status.shown++; }, dispose() {} }),
      showWarningMessage: async (m, ...picks) => { shown.push(["warning", m, ...picks]); return typeof answer === "function" ? answer(m, picks) : answer; },
      showInformationMessage: async (m, ...picks) => { shown.push(["info", m, ...picks]); return typeof answer === "function" ? answer(m, picks) : answer; },
      withProgress: async (opts, task) => task({ report: (p) => progress.push(p.message) },
        { get isCancellationRequested() { return cancelPairing; } }),
      get activeNotebookEditor() { return file === null ? undefined : { notebook }; },
    },
    workspace: { getWorkspaceFolder: () => (workspace ? { uri: { fsPath: workspace } } : undefined) },
    commands: { registerCommand: (id, fn) => { commands[id] = fn; return { dispose() {} }; } },
    notebooks: {
      createNotebookController: () => (controller = {
        dispose() {},
        createNotebookCellExecution: (cell) => {
          const listeners = [];
          const run = { cell, outputs: [], cleared: 0, start() { run.started = true; }, end(ok) { run.ok = ok; },
            clearOutput() { run.cleared++; }, replaceOutput(o) { run.outputs.push(o); },
            token: { isCancellationRequested: cancelled,
              onCancellationRequested(cb) {
                listeners.push(cb);
                return { dispose() { run.disposed = true; listeners.splice(listeners.indexOf(cb), 1); } };
              } },
            stop() { run.token.isCancellationRequested = true; for (const cb of listeners) cb(); } };
          runs.push(run);
          return run;
        },
      }),
    },
  };
  return { vscode, shown, commands, runs, notebook, status, progress, controller: () => controller,
    cancelPairing: () => { cancelPairing = true; } };
}

function load(fake) {
  const real = Module._load;
  Module._load = function (request, ...rest) { return request === "vscode" ? fake.vscode : real.call(this, request, ...rest); };
  try {
    for (const f of ["extension", "channel"]) delete require.cache[require.resolve(`../out/${f}.js`)];
    return require("../out/extension.js");
  } finally {
    Module._load = real;
  }
}

function context(kept = {}) {
  const store = new Map(Object.entries(kept));
  return { subscriptions: [], extension: { packageJSON: { version: "9.9.9" } }, store,
    secrets: { get: async (k) => store.get(k), store: async (k, v) => { store.set(k, v); }, delete: async (k) => { store.delete(k); } } };
}

// Starts the extension in a fake VS Code; channel waits are shortened so the tests take moments.
function start(opts = {}, kept = {}) {
  const fake = fakeVscode(opts);
  const ext = load(fake);
  const ctx = context(kept);
  ext.activate(ctx);
  return { fake, ext, ctx };
}
const code = (text) => ({ kind: 2, document: { getText: () => text } });
const markdown = { kind: 1, document: { getText: () => "# notes" } };
const execute = (fake, cells) => fake.controller().executeHandler(cells, fake.notebook, fake.controller());
const folderKey = (folder) => `kratosforge.pairing:${folder}`;
const NB_FOLDER = () => path.join(home, "repo", "nb");
// Waits for the fake app to get a call; one that never comes fails the test instead of hanging it.
async function called(what, match, ms = 5000) {
  const until = Date.now() + ms;
  while (!calls.some(match)) {
    assert.ok(Date.now() < until, `the app was never sent ${what}`);
    await new Promise((r) => setTimeout(r, 5));
  }
}

test("a kept pairing runs a cell: its output, its number and a success, and only code cells run", async () => {
  const { fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN });
  await execute(fake, [markdown, code("print('hi')")]);
  assert.strictEqual(fake.runs.length, 1);
  const [run] = fake.runs;
  assert.strictEqual(run.ok, true);
  assert.strictEqual(run.executionOrder, 7);
  assert.strictEqual(run.cleared, 1);
  assert.deepStrictEqual(run.outputs.at(-1).map((o) => o.items), [[{ text: "hi\n", mime: "application/vnd.code.notebook.stdout" }]]);
  assert.deepStrictEqual(calls.map((c) => `${c.method} ${c.path}`), ["GET /v1/status", "POST /v1/run"]);
  assert.strictEqual(calls[1].auth, `Bearer ${TOKEN}`);
  assert.deepStrictEqual(calls[1].body, { path: fake.notebook.uri.fsPath, code: "print('hi')" });
  assert.match(fake.status.text, /\$\(plug\) KratosForge/);
  assert.ok(run.disposed, "the Stop listener is let go");
});

test("a kept pairing the app has ended pairs again; a pairing kept for 8 hours is stored for the folder", async () => {
  routes["POST /v1/pair"] = (c) => ({ result: { id: "pq_1", code: "K7Q-2P", expires_in: 300 } });
  routes["GET /v1/pair/:id"] = () => ({ result: { state: "paired", token: NEW_TOKEN, keep: "8h" } });
  const { fake, ctx } = start({}, { [folderKey(NB_FOLDER())]: "kfp_" + "O".repeat(43) });
  await execute(fake, [code("x = 1")]);
  assert.strictEqual(fake.runs[0].ok, true);
  assert.deepStrictEqual(calls.map((c) => `${c.method} ${c.path}`), ["GET /v1/status", "POST /v1/pair", "GET /v1/pair/pq_1", "POST /v1/run"]);
  assert.deepStrictEqual(calls[1].body, { window: NB_FOLDER(), client: "KratosForge for VS Code 9.9.9" });
  assert.strictEqual(calls[1].hello, HELLO);
  assert.strictEqual(calls[1].auth, "", "the old token isn't sent with the pairing request");
  assert.strictEqual(calls[3].auth, `Bearer ${NEW_TOKEN}`);
  assert.strictEqual(ctx.store.get(folderKey(NB_FOLDER())), NEW_TOKEN);
  assert.ok(fake.progress.some((m) => /Pairing code K7Q-2P\. Check KratosForge shows the same code/.test(m)), fake.progress.join(" | "));
  assert.ok(fake.shown.some(([k, m]) => k === "info" && /^Paired with KratosForge\./.test(m)));
});

test("a pairing for this session only is never stored", async () => {
  routes["POST /v1/pair"] = () => ({ result: { id: "pq_2", code: "AB", expires_in: 300 } });
  routes["GET /v1/pair/:id"] = () => ({ result: { state: "paired", token: NEW_TOKEN, keep: "session" } });
  const { fake, ctx } = start();
  await execute(fake, [code("x = 1")]);
  assert.strictEqual(fake.runs[0].ok, true);
  assert.strictEqual(ctx.store.size, 0);
});

test("the workspace folder is what pairs, and two windows' worth of asks share one pairing request", async () => {
  let release;
  const held = new Promise((r) => { release = r; });
  routes["POST /v1/pair"] = () => ({ result: { id: "pq_3", code: "AB", expires_in: 300 } });
  let collects = 0;
  routes["GET /v1/pair/:id"] = () => (++collects < 2 ? { result: { state: "waiting" } } : { result: { state: "paired", token: NEW_TOKEN, keep: "7d" } });
  const workspace = path.join(home, "repo");
  const { fake, ctx } = start({ workspace });
  const one = fake.commands["kratosforge.pair"]();
  const two = fake.commands["kratosforge.pair"]();
  release();
  await held;
  await Promise.all([one, two]);
  assert.strictEqual(calls.filter((c) => c.path === "/v1/pair").length, 1, "one request for both asks");
  assert.strictEqual(calls.find((c) => c.path === "/v1/pair").body.window, workspace);
  assert.strictEqual(ctx.store.get(folderKey(workspace)), NEW_TOKEN);
});

test("a cell that fails ends as failed, and Run all stops there, as in Jupyter", async () => {
  routes["POST /v1/run"] = () => snap("error", 1, [{ type: "error", ename: "ZeroDivisionError", evalue: "division by zero", traceback: [] }]);
  const { fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN });
  await execute(fake, [code("1/0"), code("print(2)")]);
  assert.strictEqual(fake.runs.length, 1, "the cell after a failed one doesn't run");
  assert.strictEqual(fake.runs[0].ok, false);
  assert.deepStrictEqual(fake.runs[0].outputs.at(-1)[0].items[0].error.name, "ZeroDivisionError");
});

test("Stop while a cell runs interrupts it in KratosForge, and the cell ends as not a success", async () => {
  let polls = 0;
  let interrupted = false;
  routes["POST /v1/run"] = () => snap("running", 1, []);
  routes["GET /v1/run"] = () => (interrupted ? snap("cancelled", 1000, []) : snap("running", 2 + polls++, [{ type: "stream", text: `${polls}\n` }]));
  routes["POST /v1/interrupt"] = () => { interrupted = true; return { result: {} }; };
  const { fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN });
  const running = execute(fake, [code("while True: pass"), code("print('after')")]);
  await called("a status poll", (c) => c.method === "GET" && c.path === "/v1/run");
  fake.runs[0].stop();
  await running;
  assert.strictEqual(fake.runs.length, 1, "nothing runs after a Stop");
  assert.strictEqual(fake.runs[0].ok, false);
  assert.deepStrictEqual(calls.filter((c) => c.path === "/v1/interrupt").map((c) => c.body), [{ path: fake.notebook.uri.fsPath }]);
  assert.ok(!fake.runs[0].outputs.flat().some((o) => o.items?.[0]?.text?.startsWith("Stopped before it ran")));
});

test("Stop while the cell is on its way is sent once the app says it started; a cell stopped in KratosForge stops Run all", async () => {
  let fake;
  routes["POST /v1/run"] = () => { fake.runs[0].stop(); return snap("running", 1, []); };
  routes["GET /v1/run"] = () => snap("cancelled", 2, []);
  routes["POST /v1/interrupt"] = () => ({ result: {} });
  ({ fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN }));
  await execute(fake, [code("x"), code("y")]);
  assert.strictEqual(fake.runs.length, 1);
  assert.strictEqual(fake.runs[0].ok, false);
  assert.strictEqual(calls.filter((c) => c.path === "/v1/interrupt").length, 1, "asked once");
  // Stopped in KratosForge, not here: the cells after it don't run either.
  calls.length = 0;
  routes["POST /v1/run"] = () => snap("cancelled", 1, []);
  ({ fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN }));
  await execute(fake, [code("x"), code("y")]);
  assert.strictEqual(fake.runs.length, 1);
  assert.strictEqual(fake.runs[0].ok, false);
  assert.strictEqual(calls.filter((c) => c.path === "/v1/interrupt").length, 0);
});

test("Stop pressed as a cell finishes leaves that cell a success, and Run all still stops there", async () => {
  let fake;
  routes["POST /v1/run"] = () => snap("running", 1, []);
  routes["GET /v1/run"] = () => { fake.runs[0].stop(); return snap("ok", 2, [{ type: "stream", text: "done\n" }]); };
  routes["POST /v1/interrupt"] = () => ({ result: {} });
  ({ fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN }));
  await execute(fake, [code("print('done')"), code("print('after')")]);
  assert.strictEqual(fake.runs[0].ok, true, "the cell finished, so it ends as a success");
  assert.strictEqual(fake.runs.length, 1, "Stop was pressed, so the cell after it doesn't run");
  // The Stop still asks KratosForge to interrupt; wait for it so it lands in this test.
  await called("the interrupt", (c) => c.path === "/v1/interrupt");
});

test("Run all stopped while a cell waits in line says that cell didn't run", async () => {
  const { fake, ext } = start({ cancelled: true }, { [folderKey(NB_FOLDER())]: TOKEN });
  await execute(fake, [code("x"), code("y")]);
  assert.strictEqual(fake.runs.length, 1);
  assert.deepStrictEqual(fake.runs[0].outputs.at(-1).items, [{ text: ext.STOPPED_BEFORE, mime: "text/plain" }]);
  assert.deepStrictEqual(calls, []);
});

test("Stop pressed while the window checks its pairing sends nothing and says the cell didn't run", async () => {
  let fake;
  routes["GET /v1/status"] = () => { fake.runs[0].stop(); return { result: { app: "KratosForge", version: "1", pairing: {} } }; };
  ({ fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN }));
  const ext = require("../out/extension.js");
  await execute(fake, [code("x"), code("y")]);
  assert.strictEqual(fake.runs.length, 1);
  assert.strictEqual(fake.runs[0].ok, false);
  assert.deepStrictEqual(fake.runs[0].outputs.at(-1).items, [{ text: ext.STOPPED_BEFORE, mime: "text/plain" }]);
  assert.deepStrictEqual(calls.map((c) => c.path), ["/v1/status"], "the cell isn't sent");
});

test("with KratosForge not listening the cell says so, and the warning opens KratosForge's settings", async () => {
  const port = path.join(home, "FabricDesktop", "editor-port");
  const kept = fs.readFileSync(port, "utf8");
  fs.rmSync(port);
  try {
    const { fake } = start({ answer: "Open KratosForge" }, { [folderKey(NB_FOLDER())]: TOKEN });
    await execute(fake, [code("x"), code("y")]);
    assert.strictEqual(fake.runs.length, 1, "Run all stops at the first refusal");
    assert.strictEqual(fake.runs[0].ok, false);
    assert.match(fake.runs[0].outputs.at(-1).items[0].error.message, /^KratosForge isn't running/);
    await new Promise((r) => setImmediate(r));
    assert.deepStrictEqual(fake.shown.filter(([k]) => k === "open"), [["open", "uri:kratosforge://page/settings"]]);
    assert.deepStrictEqual(calls, []);
  } finally {
    fs.writeFileSync(port, kept);
  }
});

test("a pairing ended while a cell starts marks the window unpaired", async () => {
  routes["POST /v1/run"] = () => NOT_PAIRED;
  const { fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN });
  await execute(fake, [code("x")]);
  assert.strictEqual(fake.runs[0].ok, false);
  assert.match(fake.status.text, /debug-disconnect/);
  assert.strictEqual(fake.shown.filter(([k]) => k === "open").length, 0);
});

test("a status call that fails for another reason fails the cell without pairing again", async () => {
  routes["GET /v1/status"] = () => ({ status: 503, error: { code: "busy", message: "KratosForge has too many editor connections open right now. Try again in a moment." } });
  const { fake, ctx } = start({}, { [folderKey(NB_FOLDER())]: TOKEN });
  await execute(fake, [code("x")]);
  assert.strictEqual(fake.runs[0].ok, false);
  assert.match(fake.runs[0].outputs.at(-1).items[0].error.message, /too many editor connections/);
  assert.ok(!calls.some((c) => c.path === "/v1/pair"));
  assert.strictEqual(ctx.store.get(folderKey(NB_FOLDER())), TOKEN, "the kept pairing stays");
});

test("pairing cancelled in VS Code's progress fails the cell and stores nothing", async () => {
  routes["POST /v1/pair"] = () => ({ result: { id: "pq_4", code: "AB", expires_in: 300 } });
  let fake;
  routes["GET /v1/pair/:id"] = () => { fake.cancelPairing(); return { result: { state: "waiting" } }; };
  const started = start();
  fake = started.fake;
  await execute(fake, [code("x")]);
  assert.strictEqual(fake.runs[0].ok, false);
  assert.match(fake.runs[0].outputs.at(-1).items[0].error.message, /^Pairing was cancelled/);
  assert.strictEqual(started.ctx.store.size, 0);
});

test("an unsaved or non-file notebook asks to be saved first and runs nothing", async () => {
  for (const opts of [{ untitled: true }, { scheme: "untitled" }]) {
    const { fake } = start(opts);
    await execute(fake, [code("x")]);
    assert.strictEqual(fake.runs.length, 0);
    assert.match(fake.shown[0][1], /^Save the notebook in KratosForge's notebooks folder/);
  }
  assert.deepStrictEqual(calls, []);
});

test("an image output reaches VS Code as bytes", async () => {
  const png = Buffer.from([0x89, 0x50, 0x4e, 0x47]).toString("base64");
  routes["POST /v1/run"] = () => snap("ok", 1, [{ type: "image", mime: "image/png", data: png }]);
  const { fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN });
  await execute(fake, [code("plot()")]);
  const [item] = fake.runs[0].outputs.at(-1)[0].items;
  assert.strictEqual(item.mime, "image/png");
  assert.deepStrictEqual([...item.bytes], [0x89, 0x50, 0x4e, 0x47]);
});

test("the kernel's interrupt asks KratosForge to stop the notebook's cell, and a failure there is quiet", async () => {
  routes["POST /v1/interrupt"] = () => ({ status: 500, error: { code: "failed", message: "x" } });
  const { fake } = start({}, { [folderKey(NB_FOLDER())]: TOKEN });
  await fake.controller().interruptHandler(fake.notebook);
  assert.deepStrictEqual(calls.map((c) => `${c.method} ${c.path}`), ["POST /v1/interrupt"]);
});

test("Pair with no notebook open says to open one; a pairing that fails says why", async () => {
  {
    const { fake } = start({ file: null });
    await fake.commands["kratosforge.pair"]();
    assert.deepStrictEqual(fake.shown, [["info", "Open a saved notebook to pair its folder with KratosForge."]]);
  }
  routes["POST /v1/pair"] = () => ({ result: { id: "pq_5", code: "AB", expires_in: 300 } });
  routes["GET /v1/pair/:id"] = () => ({ result: { state: "denied" } });
  const { fake } = start();
  await fake.commands["kratosforge.pair"]();
  assert.match(fake.shown.at(-1)[1], /^Pairing was denied in KratosForge/);
});

test("End pairing: unpaired says so; declining keeps it; ending it tells the app and forgets the token", async () => {
  {
    const { fake } = start();
    await fake.commands["kratosforge.unpair"]();
    assert.deepStrictEqual(fake.shown, [["info", "This window isn't paired with KratosForge."]]);
  }
  {
    const { fake, ctx } = start({ answer: undefined }, { [folderKey(NB_FOLDER())]: TOKEN });
    await fake.commands["kratosforge.unpair"]();
    assert.deepStrictEqual(fake.shown, [["info", "This window is paired with KratosForge.", "End pairing"]]);
    assert.strictEqual(ctx.store.get(folderKey(NB_FOLDER())), TOKEN);
    assert.deepStrictEqual(calls, []);
  }
  routes["DELETE /v1/pair"] = () => ({ status: 500, error: { code: "failed", message: "x" } });  // the app's answer doesn't keep it
  const { fake, ctx } = start({ answer: "End pairing" }, { [folderKey(NB_FOLDER())]: TOKEN });
  await fake.commands["kratosforge.unpair"]();
  assert.deepStrictEqual(calls.map((c) => [c.method, c.path, c.auth]), [["DELETE", "/v1/pair", `Bearer ${TOKEN}`]]);
  assert.strictEqual(ctx.store.size, 0);
  assert.match(fake.status.text, /debug-disconnect/);
});

test("Open in KratosForge opens the notebook's link as text, falls back to a parsed link, and opens the app with no notebook", async () => {
  {
    const { fake } = start();
    fake.commands["kratosforge.openInApp"]();
    await new Promise((r) => setImmediate(r));
    assert.strictEqual(fake.shown.length, 1);
    assert.match(fake.shown[0][1], /^kratosforge:\/\/notebook\?path=/);
  }
  {
    const { fake } = start({ openFails: true });
    fake.commands["kratosforge.openInApp"]();
    await new Promise((r) => setTimeout(r, 10));
    assert.strictEqual(fake.shown.length, 2);
    assert.match(fake.shown[1][1], /^uri:kratosforge:\/\/notebook\?path=/);
  }
  const { fake } = start({ file: null });
  fake.commands["kratosforge.openInApp"]();
  await new Promise((r) => setImmediate(r));
  assert.deepStrictEqual(fake.shown, [["open", "kratosforge://"]]);
});

test("the status bar starts unpaired and ending pairing is its command", () => {
  const { fake, ctx } = start();
  assert.match(fake.status.text, /debug-disconnect/);
  assert.strictEqual(fake.status.command, "kratosforge.unpair");
  assert.ok(fake.status.shown > 0);
  assert.strictEqual(ctx.subscriptions.length, 5);
  assert.strictEqual(fake.controller().supportsExecutionOrder, true);
  assert.deepStrictEqual(fake.controller().supportedLanguages, ["python"]);
});
