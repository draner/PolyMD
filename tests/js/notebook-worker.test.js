"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");

const State = require("../../src/polymd/web/static/js/notebook-state.js");
const Sanitizer = require("../../src/polymd/web/static/js/notebook-sanitizer.js");
const Persistence = require("../../src/polymd/web/static/js/notebook-persistence.js");
const WorkerCtrl = require("../../src/polymd/web/static/js/notebook-worker-controller.js");

function createFakeWorkerHarness() {
  const workers = [];
  function createWorker(url) {
    const sent = [];
    const listeners = new Map();
    const worker = {
      url,
      sent,
      terminated: false,
      onmessage: null,
      onerror: null,
      addEventListener(type, fn) {
        if (!listeners.has(type)) {
          listeners.set(type, []);
        }
        listeners.get(type).push(fn);
      },
      removeEventListener(type, fn) {
        const list = listeners.get(type);
        if (!list) return;
        const idx = list.indexOf(fn);
        if (idx !== -1) list.splice(idx, 1);
      },
      postMessage(msg) {
        if (this.terminated) {
          throw new Error("Cannot postMessage to terminated worker");
        }
        sent.push(JSON.parse(JSON.stringify(msg)));
      },
      terminate() {
        this.terminated = true;
      },
      emit(data) {
        if (this.terminated) return;
        const evt = { data };
        if (typeof this.onmessage === "function") {
          this.onmessage(evt);
        }
        (listeners.get("message") || []).forEach((fn) => fn(evt));
      },
      emitError(err) {
        if (this.terminated) return;
        const evt = err instanceof Error ? { message: err.message } : err;
        if (typeof this.onerror === "function") {
          this.onerror(evt);
        }
        (listeners.get("error") || []).forEach((fn) => fn(evt));
      },
    };
    workers.push(worker);
    return worker;
  }
  return { workers, createWorker };
}

function createFakeWorkbench(config, persistence) {
  let state = State.createState(config);
  const announcements = [];
  const statusHistory = [];
  const runningEvents = [];

  const wb = {
    config,
    getState() {
      return state;
    },
    setRuntimeStatus(status, detail) {
      state = State.setRuntimeStatus(state, status, detail);
      statusHistory.push({ status, detail: detail || "" });
      if (detail) {
        announcements.push(detail);
      }
    },
    setCellRunning(cellId, running) {
      runningEvents.push({ cellId, running });
    },
    setCellOutputs(cellId, outputs, executionCount) {
      const clean = (outputs || []).map((o) => Sanitizer.sanitizeOutput(o)).filter(Boolean);
      state = State.setCellOutputs(state, cellId, clean, executionCount);
      if (persistence && persistence.available) {
        persistence.saveDraft(State.serializeDraft(state));
      }
    },
    appendCellOutput(cellId, output) {
      const clean = Sanitizer.sanitizeOutput(output);
      if (!clean) return;
      state = State.appendCellOutput(state, cellId, clean);
    },
    clearCellOutputs(cellId) {
      state = State.clearCellOutputs(state, cellId);
    },
    clearAllOutputs() {
      state = State.clearAllOutputs(state);
    },
    announce(msg) {
      if (msg) announcements.push(String(msg));
    },
    updateSource(cellId, nextSource) {
      state = State.updateCellSource(state, cellId, nextSource);
    },
    getAnnouncements() {
      return announcements;
    },
    getStatusHistory() {
      return statusHistory;
    },
    getRunningEvents() {
      return runningEvents;
    },
  };
  return wb;
}

function baseConfig(overrides) {
  return Object.assign(
    {
      mode: "local",
      runtimeBaseUrl: "/runtime/pyodide/",
      workerUrl: "/static/js/pyodide-worker.js",
      allowPypi: false,
      packages: ["numpy", "matplotlib"],
      files: [
        {
          path: "s1/data/sample.csv",
          url: "/c/demo/session/s1/notebook/lab/files/s1/data/sample.csv",
        },
      ],
      courseSlug: "demo",
      sessionId: "s1",
      role: "lab",
      sourceSha256: "abc123",
      language: "python",
      kernelDisplayName: "Python 3",
      cells: [
        { id: "md-1", cell_type: "markdown", source: "# Intro", editable: false, deletable: false, outputs: [] },
        { id: "c-1", cell_type: "code", source: "x = 2\nprint(x)", editable: true, deletable: true, outputs: [] },
        { id: "c-2", cell_type: "code", source: "x * 21", editable: true, deletable: true, outputs: [] },
      ],
      strings: {
        startPython: "Start Python",
        statusIdle: "Python ready on demand",
        statusLoading: "Loading runtime...",
        statusLoadingPyodide: "Loading Python runtime...",
        statusInstallingPackages: "Installing packages ({count})...",
        statusMountingFiles: "Mounting lab files ({count})...",
        statusReady: "Python ready",
        statusRunning: "Running...",
        statusRestarting: "Restarting Python kernel...",
        statusError: "Runtime error",
        statusErrorInit: "Failed to start Python runtime: {error}",
        runtimeNotInitialized: "Python runtime is not initialized (localized).",
        inputUnsupported: "input() is not supported in the browser Python runtime (v1). Assign a variable directly instead.",
        packageErrorLocal: "Package \"{package}\" is not available locally.",
        packageErrorPypiDisabled: "Package \"{package}\" requires allow_pypi: true in cdn mode.",
        mountFileError: "Failed to mount file \"{path}\": {error}",
      },
    },
    overrides || {}
  );
}

describe("notebook-worker-controller", () => {
  it("stays strictly lazy on creation and never spawns a worker in disabled mode", async () => {
    const harness = createFakeWorkerHarness();
    const wb = createFakeWorkbench(baseConfig());
    const ctrl = WorkerCtrl.createWorkerController(wb, { createWorker: harness.createWorker });
    assert.equal(harness.workers.length, 0, "Worker must not be created on page load");
    assert.equal(ctrl.hasWorker(), false);

    // Disabled mode must never create a worker even when actions are invoked.
    const disabledHarness = createFakeWorkerHarness();
    const disabledWb = createFakeWorkbench(
      baseConfig({
        mode: "disabled",
        runtimeBaseUrl: null,
        workerUrl: null,
      })
    );
    const disabledCtrl = WorkerCtrl.createWorkerController(disabledWb, {
      createWorker: disabledHarness.createWorker,
    });
    const res = await disabledCtrl.startRuntime();
    assert.equal(res.ok, false);
    assert.equal(res.reason, "disabled");
    await disabledCtrl.executeCell(disabledWb.getState().cells[1]);
    await disabledCtrl.executeAll();
    assert.equal(disabledHarness.workers.length, 0);
  });

  it("emits localized loading/installing/mounting/ready transitions and aria-live announcements", async () => {
    const harness = createFakeWorkerHarness();
    const wb = createFakeWorkbench(baseConfig());
    const ctrl = WorkerCtrl.createWorkerController(wb, { createWorker: harness.createWorker });

    const startPromise = ctrl.startRuntime();
    assert.equal(harness.workers.length, 1);
    const w = harness.workers[0];
    assert.equal(w.url, "/static/js/pyodide-worker.js");
    assert.equal(w.sent.length, 1);
    assert.equal(w.sent[0].type, "init");
    assert.equal(w.sent[0].mode, "local");
    assert.equal(w.sent[0].runtimeBaseUrl, "/runtime/pyodide/");
    assert.equal(w.sent[0].allowPypi, false);
    assert.deepEqual(w.sent[0].packages, ["numpy", "matplotlib"]);
    assert.deepEqual(w.sent[0].files, [
      {
        path: "s1/data/sample.csv",
        url: "/c/demo/session/s1/notebook/lab/files/s1/data/sample.csv",
      },
    ]);
    assert.equal(w.sent[0].strings.inputUnsupported, wb.config.strings.inputUnsupported);

    w.emit({ type: "status", phase: "loading" });
    w.emit({ type: "status", phase: "installing", count: 2, packages: ["numpy", "matplotlib"] });
    w.emit({ type: "status", phase: "mounting", count: 1 });
    w.emit({ type: "ready" });

    const result = await startPromise;
    assert.equal(result.ok, true);
    assert.equal(wb.getState().runtimeStatus, "ready");
    assert.deepEqual(
      wb.getStatusHistory().map((h) => h.detail),
      [
        "Loading Python runtime...",
        "Loading Python runtime...",
        "Installing packages (2)...",
        "Mounting lab files (1)...",
        "Python ready",
      ]
    );
    assert.ok(wb.getAnnouncements().includes("Installing packages (2)..."));
    assert.ok(wb.getAnnouncements().includes("Mounting lab files (1)..."));
    assert.ok(wb.getAnnouncements().includes("Python ready"));
  });

  it("double-guards allowPypi to false in local mode and forwards true only in cdn mode", async () => {
    const localHarness = createFakeWorkerHarness();
    const localWb = createFakeWorkbench(baseConfig({ mode: "local", allowPypi: true }));
    const localCtrl = WorkerCtrl.createWorkerController(localWb, {
      createWorker: localHarness.createWorker,
    });
    const pLocal = localCtrl.startRuntime();
    assert.equal(localHarness.workers[0].sent[0].allowPypi, false);
    localHarness.workers[0].emit({ type: "ready" });
    await pLocal;

    const cdnOffHarness = createFakeWorkerHarness();
    const cdnOffWb = createFakeWorkbench(
      baseConfig({
        mode: "cdn",
        runtimeBaseUrl: "https://cdn.example.invalid/pyodide/v0.27.5/full/",
        allowPypi: false,
      })
    );
    const cdnOffCtrl = WorkerCtrl.createWorkerController(cdnOffWb, {
      createWorker: cdnOffHarness.createWorker,
    });
    const pOff = cdnOffCtrl.startRuntime();
    assert.equal(cdnOffHarness.workers[0].sent[0].mode, "cdn");
    assert.equal(cdnOffHarness.workers[0].sent[0].allowPypi, false);
    assert.equal(
      cdnOffHarness.workers[0].sent[0].runtimeBaseUrl,
      "https://cdn.example.invalid/pyodide/v0.27.5/full/"
    );
    cdnOffHarness.workers[0].emit({ type: "ready" });
    await pOff;

    const cdnOnHarness = createFakeWorkerHarness();
    const cdnOnWb = createFakeWorkbench(
      baseConfig({
        mode: "cdn",
        runtimeBaseUrl: "https://cdn.example.invalid/pyodide/v0.27.5/full/",
        allowPypi: true,
      })
    );
    const cdnOnCtrl = WorkerCtrl.createWorkerController(cdnOnWb, {
      createWorker: cdnOnHarness.createWorker,
    });
    const pOn = cdnOnCtrl.startRuntime();
    assert.equal(cdnOnHarness.workers[0].sent[0].mode, "cdn");
    assert.equal(cdnOnHarness.workers[0].sent[0].allowPypi, true);
    cdnOnHarness.workers[0].emit({ type: "ready" });
    await pOn;
  });

  it("streams stdout/stderr, repr, matplotlib PNG/SVG, sanitized HTML/SVG, persists outputs to IndexedDB, and exports nbformat v4", async () => {
    const store = Persistence.createMemoryStore();
    const persistence = Persistence.createDraftPersistence({ store });
    const harness = createFakeWorkerHarness();
    const wb = createFakeWorkbench(baseConfig(), persistence);
    const ctrl = WorkerCtrl.createWorkerController(wb, { createWorker: harness.createWorker });

    const execPromise = ctrl.executeCell(wb.getState().cells[1]);
    await Promise.resolve();
    const w = harness.workers[0];
    w.emit({ type: "ready" });
    await new Promise((r) => setImmediate(r));

    const execMsg = w.sent.find((m) => m.type === "execute");
    assert.ok(execMsg, "Expected execute message after lazy ready");
    assert.equal(execMsg.cellId, "c-1");

    w.emit({ type: "stream", requestId: execMsg.requestId, cellId: "c-1", name: "stdout", text: "2\n" });
    w.emit({ type: "stream", requestId: execMsg.requestId, cellId: "c-1", name: "stderr", text: "warn\n" });
    w.emit({
      type: "display_data",
      requestId: execMsg.requestId,
      cellId: "c-1",
      data: {
        "image/png": "iVBORw0KGgo=",
        "image/svg+xml": '<svg><script>alert(1)</script><circle onload="xss()" cx="5" cy="5" r="4"/></svg>',
        "text/html": '<div><table><tr><td>42</td></tr></table><script>evil()</script></div>',
      },
      metadata: {},
    });
    w.emit({
      type: "execute_result",
      requestId: execMsg.requestId,
      cellId: "c-1",
      execution_count: 1,
      data: { "text/plain": "42" },
      metadata: {},
    });
    w.emit({
      type: "execute_done",
      requestId: execMsg.requestId,
      cellId: "c-1",
      execution_count: 1,
      ok: true,
    });

    const execRes = await execPromise;
    assert.equal(execRes.ok, true);
    assert.equal(wb.getState().runtimeStatus, "ready");

    const cell = wb.getState().cells.find((c) => c.id === "c-1");
    assert.equal(cell.execution_count, 1);
    assert.equal(cell.outputs.length, 4);
    assert.equal(cell.outputs[0].text, "2\n");
    assert.equal(cell.outputs[1].name, "stderr");
    assert.equal(cell.outputs[2].data["image/png"], "iVBORw0KGgo=");
    assert.ok(!cell.outputs[2].data["image/svg+xml"].includes("<script"));
    assert.ok(!cell.outputs[2].data["image/svg+xml"].includes("onload"));
    assert.ok(cell.outputs[2].data["text/html"].includes("<td>42</td>"));
    assert.ok(!cell.outputs[2].data["text/html"].includes("<script"));
    assert.equal(cell.outputs[3].data["text/plain"], "42");

    // Verify immediate IndexedDB persistence and clean nbformat v4 export.
    const saved = await persistence.loadDraft("demo", "s1", "lab");
    assert.ok(saved, "Draft with runtime outputs should be persisted");
    const savedCell = saved.cells.find((c) => c.id === "c-1");
    assert.equal(savedCell.execution_count, 1);
    assert.equal(savedCell.outputs.length, 4);

    const exported = State.exportToNbformat(wb.getState());
    assert.equal(exported.nbformat, 4);
    const expCell = exported.cells.find((c) => c.id === "c-1");
    assert.equal(expCell.execution_count, 1);
    assert.equal(expCell.outputs[0].output_type, "stream");
    assert.deepEqual(expCell.outputs[0].text, ["2\n"]);
    assert.equal(expCell.outputs[2].data["image/png"], "iVBORw0KGgo=");
    assert.equal(expCell.outputs[3].output_type, "execute_result");
    assert.deepEqual(expCell.outputs[3].data["text/plain"], ["42"]);
  });

  it("executes Run All sequentially across code cells and stops on first error", async () => {
    const harness = createFakeWorkerHarness();
    const wb = createFakeWorkbench(baseConfig());
    const ctrl = WorkerCtrl.createWorkerController(wb, { createWorker: harness.createWorker });

    const runAllPromise = ctrl.executeAll();
    await Promise.resolve();
    const w = harness.workers[0];
    w.emit({ type: "ready" });
    await new Promise((r) => setImmediate(r));

    const firstExec = w.sent.filter((m) => m.type === "execute");
    assert.equal(firstExec.length, 1, "Second cell must wait for first cell to finish");
    assert.equal(firstExec[0].cellId, "c-1");

    w.emit({ type: "execute_done", requestId: firstExec[0].requestId, cellId: "c-1", execution_count: 1, ok: true });
    await new Promise((r) => setImmediate(r));

    const allExecs = w.sent.filter((m) => m.type === "execute");
    assert.equal(allExecs.length, 2);
    assert.equal(allExecs[1].cellId, "c-2");

    w.emit({
      type: "error",
      requestId: allExecs[1].requestId,
      cellId: "c-2",
      ename: "RuntimeError",
      evalue: wb.config.strings.inputUnsupported,
      traceback: ["Traceback (most recent call last):", "RuntimeError: " + wb.config.strings.inputUnsupported],
    });
    w.emit({ type: "execute_done", requestId: allExecs[1].requestId, cellId: "c-2", execution_count: 2, ok: false });

    const res = await runAllPromise;
    assert.equal(res.ok, false);
    assert.equal(res.failedCellId, "c-2");
    assert.equal(wb.getState().runtimeStatus, "ready");
    const c2 = wb.getState().cells.find((c) => c.id === "c-2");
    assert.equal(c2.outputs[0].output_type, "error");
    assert.ok(c2.outputs[0].evalue.includes("input()"));
  });

  it("restarts kernel by terminating old worker, recreating it, and preserving student edits", async () => {
    const harness = createFakeWorkerHarness();
    const wb = createFakeWorkbench(baseConfig());
    const ctrl = WorkerCtrl.createWorkerController(wb, { createWorker: harness.createWorker });

    const p1 = ctrl.startRuntime();
    harness.workers[0].emit({ type: "ready" });
    await p1;

    wb.updateSource("c-1", "student_var = 999\nprint(student_var)");

    const restartPromise = ctrl.restartKernel();
    assert.equal(harness.workers.length, 2);
    assert.equal(harness.workers[0].terminated, true);
    assert.equal(harness.workers[1].terminated, false);
    assert.equal(harness.workers[1].sent[0].type, "init");
    assert.ok(wb.getAnnouncements().includes("Restarting Python kernel..."));

    harness.workers[1].emit({ type: "ready" });
    const restartRes = await restartPromise;
    assert.equal(restartRes.ok, true);
    assert.equal(wb.getState().runtimeStatus, "ready");
    assert.equal(
      wb.getState().cells.find((c) => c.id === "c-1").source,
      "student_var = 999\nprint(student_var)"
    );
  });

  it("handles init error cleanly and clears initPromise so retry succeeds", async () => {
    const harness = createFakeWorkerHarness();
    const wb = createFakeWorkbench(baseConfig());
    const ctrl = WorkerCtrl.createWorkerController(wb, { createWorker: harness.createWorker });

    const p = ctrl.startRuntime();
    harness.workers[0].emit({ type: "init_error", message: "Missing pyodide.js" });
    const res = await p;
    assert.equal(res.ok, false);
    assert.equal(wb.getState().runtimeStatus, "error");
    assert.ok(wb.getAnnouncements().some((msg) => msg.includes("Missing pyodide.js")));

    // Retrying without Restart Kernel must spawn a fresh worker and succeed.
    const p2 = ctrl.startRuntime();
    assert.equal(harness.workers.length, 2);
    harness.workers[1].emit({ type: "ready" });
    const res2 = await p2;
    assert.equal(res2.ok, true);
    assert.equal(wb.getState().runtimeStatus, "ready");
  });

  it("clears initPromise on worker.onerror so retry succeeds", async () => {
    const harness = createFakeWorkerHarness();
    const wb = createFakeWorkbench(baseConfig());
    const ctrl = WorkerCtrl.createWorkerController(wb, { createWorker: harness.createWorker });

    const p1 = ctrl.startRuntime();
    harness.workers[0].emitError({ message: "Worker crash" });
    const res1 = await p1;
    assert.equal(res1.ok, false);
    assert.equal(wb.getState().runtimeStatus, "error");

    const p2 = ctrl.startRuntime();
    assert.equal(harness.workers.length, 2);
    harness.workers[1].emit({ type: "ready" });
    const res2 = await p2;
    assert.equal(res2.ok, true);
    assert.equal(wb.getState().runtimeStatus, "ready");
  });

  it("pyodide-worker resolves local wheelUrl to absolute URL and uses localized not-initialized message", async () => {
    const fs = require("node:fs");
    const path = require("node:path");
    const vm = require("node:vm");

    const workerSrc = fs.readFileSync(
      path.resolve(__dirname, "../../src/polymd/web/static/js/pyodide-worker.js"),
      "utf8"
    );

    const posted = [];
    const globalsMap = new Map();
    const sandbox = {
      URL,
      console,
      Uint8Array,
      ArrayBuffer,
      RegExp,
      Object,
      Array,
      JSON,
      String,
      Number,
      Boolean,
      Error,
      Promise,
      fetch: async (url) => {
        if (String(url).endsWith("wheels/index.json")) {
          return { ok: true, json: async () => ["mypkg-1.0.0-py3-none-any.whl"] };
        }
        return { ok: false, status: 404 };
      },
    };
    sandbox.self = {
      location: { href: "https://poly.example.edu/static/js/pyodide-worker.js" },
      postMessage: (msg) => posted.push(msg),
      importScripts: () => {
        sandbox.self.loadPyodide = async () => ({
          loadPackage: async (pkg) => {
            if (pkg === "mypkg") {
              throw new Error("not built-in");
            }
          },
          setStdout: () => {},
          setStderr: () => {},
          globals: {
            set: (k, v) => globalsMap.set(k, v),
            get: (k) => {
              if (k === "_polymd_configure") return () => {};
              return globalsMap.get(k);
            },
          },
          runPythonAsync: async () => {},
          FS: { mkdir: () => {}, writeFile: () => {} },
        });
      },
    };
    vm.runInNewContext(workerSrc, sandbox, { filename: "pyodide-worker.js" });

    // Execute before init -> localized fallback message.
    await sandbox.self.onmessage({
      data: { type: "execute", requestId: "r0", cellId: "c1", code: "1" },
    });
    assert.equal(posted[0].type, "error");
    assert.equal(posted[0].evalue, "Python runtime is not initialized.");

    // Init with localized runtimeNotInitialized and local wheel -> absolute URL passed to micropip.
    posted.length = 0;
    await sandbox.self.onmessage({
      data: {
        type: "init",
        mode: "local",
        runtimeBaseUrl: "/runtime/pyodide/",
        allowPypi: false,
        packages: ["mypkg"],
        files: [],
        strings: {
          runtimeNotInitialized: "Runtime Python non initialise.",
        },
      },
    });
    assert.equal(
      globalsMap.get("_polymd_wheel_url"),
      "https://poly.example.edu/runtime/pyodide/wheels/mypkg-1.0.0-py3-none-any.whl"
    );
    assert.ok(posted.some((m) => m.type === "ready"));

    // Simulate uninitialized error path with localized string.
    const sandbox2 = Object.assign({}, sandbox, {
      self: {
        location: sandbox.self.location,
        postMessage: (m) => posted2.push(m),
        importScripts: () => {
          throw new Error("boom");
        },
      },
    });
    const posted2 = [];
    vm.runInNewContext(workerSrc, sandbox2, { filename: "pyodide-worker.js" });
    await sandbox2.self.onmessage({
      data: {
        type: "init",
        mode: "local",
        runtimeBaseUrl: "/runtime/pyodide/",
        strings: { runtimeNotInitialized: "Runtime Python non initialise." },
      },
    });
    await sandbox2.self.onmessage({
      data: { type: "execute", requestId: "r1", cellId: "c1", code: "1" },
    });
    const errMsg = posted2.find((m) => m.type === "error");
    assert.ok(errMsg);
    assert.equal(errMsg.evalue, "Runtime Python non initialise.");
  });
});
