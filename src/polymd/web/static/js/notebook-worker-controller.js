(function (root, factory) {
  "use strict";
  const api = factory(root);
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.PolyMDNotebookWorkerController = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  const controllers = new WeakMap();

  function formatString(template, params) {
    let out = String(template || "");
    if (!params) {
      return out;
    }
    Object.keys(params).forEach((key) => {
      out = out.replace(new RegExp("\\{" + key + "\\}", "g"), String(params[key]));
    });
    return out;
  }

  function createWorkerController(workbenchCtrl, options) {
    const config = (workbenchCtrl && workbenchCtrl.config) || {};
    const strings = config.strings || {};
    const opts = options || {};
    const workerFactory =
      typeof opts.createWorker === "function"
        ? opts.createWorker
        : (url) => new root.Worker(url);

    let worker = null;
    let initPromise = null;
    let ready = false;
    let reqSeq = 0;
    const pendingExecs = new Map();
    let execChain = Promise.resolve();
    let initResolve = null;

    function isRunnable() {
      return (
        config.mode !== "disabled" &&
        typeof config.runtimeBaseUrl === "string" &&
        config.runtimeBaseUrl.length > 0 &&
        typeof config.workerUrl === "string" &&
        config.workerUrl.length > 0
      );
    }

    function setStatus(status, detail) {
      if (workbenchCtrl && typeof workbenchCtrl.setRuntimeStatus === "function") {
        workbenchCtrl.setRuntimeStatus(status, detail);
      }
    }

    function formatPhaseDetail(msg) {
      const phase = msg.phase || "loading";
      if (phase === "loading") {
        return (
          msg.message ||
          strings.statusLoadingPyodide ||
          strings.statusLoading ||
          "Loading Python runtime..."
        );
      }
      if (phase === "installing") {
        const count =
          typeof msg.count === "number"
            ? msg.count
            : Array.isArray(msg.packages)
              ? msg.packages.length
              : 0;
        return (
          msg.message ||
          formatString(
            strings.statusInstallingPackages || "Installing packages ({count})...",
            { count }
          )
        );
      }
      if (phase === "mounting") {
        const count = typeof msg.count === "number" ? msg.count : 0;
        return (
          msg.message ||
          formatString(
            strings.statusMountingFiles || "Mounting lab files ({count})...",
            { count }
          )
        );
      }
      if (phase === "ready") {
        return msg.message || strings.statusReady || "Python ready";
      }
      if (phase === "running") {
        return msg.message || strings.statusRunning || "Running...";
      }
      return msg.message || strings.statusError || "Runtime error";
    }

    function buildInitPayload() {
      const allowPypi = config.mode === "cdn" && Boolean(config.allowPypi);
      return {
        type: "init",
        mode: config.mode,
        runtimeBaseUrl: config.runtimeBaseUrl,
        allowPypi,
        packages: Array.isArray(config.packages) ? config.packages.slice() : [],
        files: Array.isArray(config.files)
          ? config.files.map((entry) => ({
              path: String(entry.path || ""),
              url: String(entry.url || ""),
            }))
          : [],
        strings: {
          inputUnsupported:
            strings.inputUnsupported ||
            "input() is not supported in the browser Python runtime (v1). Assign a variable directly instead.",
          packageErrorLocal:
            strings.packageErrorLocal ||
            'Package "{package}" is not available locally. Place a pure-Python wheel in wheels/ inside local_dir and list it in wheels/index.json.',
          packageErrorPypiDisabled:
            strings.packageErrorPypiDisabled ||
            'Package "{package}" requires allow_pypi: true in cdn mode.',
          mountFileError:
            strings.mountFileError ||
            'Failed to mount file "{path}": {error}',
        },
      };
    }

    function settlePendingCancelled() {
      pendingExecs.forEach((entry) => {
        if (workbenchCtrl && typeof workbenchCtrl.setCellRunning === "function") {
          workbenchCtrl.setCellRunning(entry.cellId, false);
        }
        entry.resolve({ ok: false, cancelled: true, cellId: entry.cellId });
      });
      pendingExecs.clear();
    }

    function handleWorkerMessage(event) {
      const msg = event && event.data;
      if (!msg || typeof msg !== "object") {
        return;
      }

      if (msg.type === "status") {
        const phase = msg.phase || "loading";
        const mappedStatus =
          phase === "ready"
            ? "ready"
            : phase === "running"
              ? "running"
              : phase === "error"
                ? "error"
                : "loading";
        setStatus(mappedStatus, formatPhaseDetail(msg));
        return;
      }

      if (msg.type === "ready") {
        ready = true;
        setStatus("ready", strings.statusReady || "Python ready");
        if (initResolve) {
          const resolveFn = initResolve;
          initResolve = null;
          resolveFn({ ok: true });
        }
        return;
      }

      if (msg.type === "init_error") {
        ready = false;
        const errText = msg.message || strings.statusError || "Runtime error";
        const detail = formatString(
          strings.statusErrorInit || "Failed to start Python runtime: {error}",
          { error: errText }
        );
        setStatus("error", detail);
        if (initResolve) {
          const resolveFn = initResolve;
          initResolve = null;
          resolveFn({ ok: false, error: errText });
        }
        return;
      }

      if (msg.type === "stream") {
        const pending = pendingExecs.get(msg.requestId);
        if (!pending) return;
        workbenchCtrl.appendCellOutput(pending.cellId, {
          output_type: "stream",
          name: msg.name === "stderr" ? "stderr" : "stdout",
          text: typeof msg.text === "string" ? msg.text : "",
        });
        return;
      }

      if (msg.type === "display_data") {
        const pending = pendingExecs.get(msg.requestId);
        if (!pending) return;
        workbenchCtrl.appendCellOutput(pending.cellId, {
          output_type: "display_data",
          data: msg.data && typeof msg.data === "object" ? msg.data : {},
          metadata: msg.metadata && typeof msg.metadata === "object" ? msg.metadata : {},
        });
        return;
      }

      if (msg.type === "execute_result") {
        const pending = pendingExecs.get(msg.requestId);
        if (!pending) return;
        workbenchCtrl.appendCellOutput(pending.cellId, {
          output_type: "execute_result",
          execution_count:
            typeof msg.execution_count === "number" ? msg.execution_count : null,
          data: msg.data && typeof msg.data === "object" ? msg.data : {},
          metadata: msg.metadata && typeof msg.metadata === "object" ? msg.metadata : {},
        });
        return;
      }

      if (msg.type === "error") {
        const pending = pendingExecs.get(msg.requestId);
        if (!pending) return;
        workbenchCtrl.appendCellOutput(pending.cellId, {
          output_type: "error",
          ename: msg.ename || "Error",
          evalue: msg.evalue || "",
          traceback: Array.isArray(msg.traceback) ? msg.traceback : [],
        });
        return;
      }

      if (msg.type === "execute_done") {
        const pending = pendingExecs.get(msg.requestId);
        if (!pending) return;
        pendingExecs.delete(msg.requestId);
        const state = workbenchCtrl.getState();
        const cell = state.cells.find((c) => c.id === pending.cellId);
        const outputs = cell && Array.isArray(cell.outputs) ? cell.outputs : [];
        const execCount =
          typeof msg.execution_count === "number" ? msg.execution_count : null;
        workbenchCtrl.setCellOutputs(pending.cellId, outputs, execCount);
        workbenchCtrl.setCellRunning(pending.cellId, false);
        if (pendingExecs.size === 0 && ready) {
          setStatus("ready", strings.statusReady || "Python ready");
        }
        pending.resolve({
          ok: Boolean(msg.ok),
          cellId: pending.cellId,
          executionCount: execCount,
        });
      }
    }

    function handleWorkerError(event) {
      const errText =
        (event && event.message) || strings.statusError || "Runtime error";
      ready = false;
      const detail = formatString(
        strings.statusErrorInit || "Failed to start Python runtime: {error}",
        { error: errText }
      );
      setStatus("error", detail);
      if (initResolve) {
        const resolveFn = initResolve;
        initResolve = null;
        resolveFn({ ok: false, error: errText });
      }
      settlePendingCancelled();
    }

    function terminateWorker() {
      settlePendingCancelled();
      initPromise = null;
      ready = false;
      if (initResolve) {
        const resolveFn = initResolve;
        initResolve = null;
        resolveFn({ ok: false, cancelled: true });
      }
      if (worker) {
        const old = worker;
        worker = null;
        if (typeof old.terminate === "function") {
          old.terminate();
        }
      }
    }

    function startRuntime() {
      if (!isRunnable()) {
        return Promise.resolve({ ok: false, reason: "disabled" });
      }
      if (ready && worker) {
        return Promise.resolve({ ok: true });
      }
      if (initPromise) {
        return initPromise;
      }

      setStatus(
        "loading",
        strings.statusLoadingPyodide ||
          strings.statusLoading ||
          "Loading Python runtime..."
      );

      let nextWorker;
      try {
        nextWorker = workerFactory(config.workerUrl);
      } catch (err) {
        const errText = err && err.message ? err.message : String(err);
        setStatus(
          "error",
          formatString(
            strings.statusErrorInit || "Failed to start Python runtime: {error}",
            { error: errText }
          )
        );
        return Promise.resolve({ ok: false, error: errText });
      }

      worker = nextWorker;
      worker.onmessage = handleWorkerMessage;
      worker.onerror = handleWorkerError;

      initPromise = new Promise((resolve) => {
        initResolve = resolve;
      });

      worker.postMessage(buildInitPayload());
      return initPromise;
    }

    function runCellImmediate(cell) {
      return new Promise((resolve) => {
        if (!worker || !ready) {
          resolve({ ok: false, cellId: cell.id, reason: "not_ready" });
          return;
        }
        const state = workbenchCtrl.getState();
        const latestCell = state.cells.find((c) => c.id === cell.id) || cell;
        const requestId = "exec-" + String(++reqSeq);

        workbenchCtrl.clearCellOutputs(latestCell.id);
        workbenchCtrl.setCellRunning(latestCell.id, true);
        setStatus("running", strings.statusRunning || "Running...");

        pendingExecs.set(requestId, { cellId: latestCell.id, resolve });
        worker.postMessage({
          type: "execute",
          requestId,
          cellId: latestCell.id,
          code: latestCell.source,
        });
      });
    }

    function executeCell(cell) {
      if (!isRunnable()) {
        return Promise.resolve({ ok: false, reason: "disabled" });
      }
      if (!cell || cell.cell_type !== "code") {
        return Promise.resolve({ ok: true, skipped: true });
      }
      const task = () =>
        startRuntime().then((initRes) => {
          if (!initRes.ok) {
            return initRes;
          }
          return runCellImmediate(cell);
        });
      const chained = execChain.then(task, task);
      execChain = chained.then(
        () => undefined,
        () => undefined
      );
      return chained;
    }

    function executeAll() {
      if (!isRunnable()) {
        return Promise.resolve({ ok: false, reason: "disabled" });
      }
      const task = async () => {
        const initRes = await startRuntime();
        if (!initRes.ok) {
          return initRes;
        }
        const state = workbenchCtrl.getState();
        const codeCells = state.cells.filter((c) => c.cell_type === "code");
        for (let i = 0; i < codeCells.length; i += 1) {
          const res = await runCellImmediate(codeCells[i]);
          if (!res.ok) {
            return {
              ok: false,
              failedCellId: codeCells[i].id,
              cancelled: Boolean(res.cancelled),
            };
          }
        }
        return { ok: true, executedCount: codeCells.length };
      };
      const chained = execChain.then(task, task);
      execChain = chained.then(
        () => undefined,
        () => undefined
      );
      return chained;
    }

    function restartKernel() {
      if (!isRunnable()) {
        return Promise.resolve({ ok: false, reason: "disabled" });
      }
      terminateWorker();
      execChain = Promise.resolve();
      if (workbenchCtrl && typeof workbenchCtrl.announce === "function") {
        workbenchCtrl.announce(
          strings.statusRestarting || "Restarting Python kernel..."
        );
      }
      return startRuntime();
    }

    function stopExecution() {
      if (!worker) {
        return Promise.resolve({ ok: true });
      }
      terminateWorker();
      execChain = Promise.resolve();
      setStatus("idle", strings.statusStopped || "Execution stopped.");
      return Promise.resolve({ ok: true });
    }

    function destroy() {
      terminateWorker();
    }

    return {
      isRunnable,
      hasWorker: () => worker !== null,
      isReady: () => ready,
      startRuntime,
      executeCell,
      executeAll,
      restartKernel,
      stopExecution,
      destroy,
    };
  }

  function getOrCreateForWorkbench(wb) {
    if (!wb || typeof wb !== "object") {
      return null;
    }
    let ctrl = controllers.get(wb);
    if (!ctrl) {
      ctrl = createWorkerController(wb);
      controllers.set(wb, ctrl);
    }
    return ctrl;
  }

  if (
    typeof document !== "undefined" &&
    root.PolyMDNotebookWorkbench &&
    typeof root.PolyMDNotebookWorkbench.setHooks === "function"
  ) {
    root.PolyMDNotebookWorkbench.setHooks({
      onMount(wb) {
        getOrCreateForWorkbench(wb);
      },
      onStartRuntime(wb) {
        const ctrl = getOrCreateForWorkbench(wb);
        if (ctrl) {
          ctrl.startRuntime();
        }
      },
      onExecuteCell(cell, wb) {
        const ctrl = getOrCreateForWorkbench(wb);
        if (ctrl) {
          ctrl.executeCell(cell);
        }
      },
      onExecuteAll(wb) {
        const ctrl = getOrCreateForWorkbench(wb);
        if (ctrl) {
          ctrl.executeAll();
        }
      },
      onRestartKernel(wb) {
        const ctrl = getOrCreateForWorkbench(wb);
        if (ctrl) {
          ctrl.restartKernel();
        }
      },
      onStopExecution(wb) {
        const ctrl = getOrCreateForWorkbench(wb);
        if (ctrl) {
          ctrl.stopExecution();
        }
      },
    });
  }

  return {
    createWorkerController,
    getOrCreateForWorkbench,
  };
});
