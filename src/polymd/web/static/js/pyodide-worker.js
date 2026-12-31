/* PolyMD Pyodide Web Worker — classic worker (no COOP/COEP headers required). */
"use strict";

let pyodide = null;
let activeRequestId = null;
let activeCellId = null;
let workerStrings = {};

/* POLYMD_PYTHON_BOOTSTRAP_START */
const PYTHON_BOOTSTRAP = `
import ast
import base64
import builtins
import io
import json
import os
import sys
import traceback

os.environ.setdefault("MPLBACKEND", "Agg")

_POLYMD_USER_NS = {"__name__": "__main__"}
_POLYMD_EXEC_COUNT = 0
_POLYMD_INPUT_HINT = "input() is not supported in the browser Python runtime (v1). Assign a variable directly instead."

def _polymd_input(_prompt=""):
    raise RuntimeError(_POLYMD_INPUT_HINT)

def _polymd_configure(input_hint):
    global _POLYMD_INPUT_HINT
    if input_hint:
        _POLYMD_INPUT_HINT = str(input_hint)
    builtins.input = _polymd_input
    try:
        import matplotlib
        matplotlib.use("Agg", force=True)
        import matplotlib.pyplot as plt
        plt.show = lambda *_args, **_kwargs: None
    except Exception:
        pass

def _polymd_extract_rich_data(value):
    data = {}
    if value is None:
        return data
    for method_name, mime in (
        ("_repr_html_", "text/html"),
        ("_repr_svg_", "image/svg+xml"),
        ("_repr_png_", "image/png"),
    ):
        method = getattr(value, method_name, None)
        if callable(method):
            try:
                out = method()
                if out is None:
                    continue
                if mime == "image/png" and isinstance(out, (bytes, bytearray)):
                    data[mime] = base64.b64encode(bytes(out)).decode("ascii")
                else:
                    data[mime] = str(out)
            except Exception:
                pass
    try:
        data["text/plain"] = repr(value)
    except Exception:
        data["text/plain"] = str(type(value))
    return data

def _polymd_capture_matplotlib():
    displays = []
    plt = sys.modules.get("matplotlib.pyplot")
    if plt is None:
        return displays
    try:
        fignums = list(plt.get_fignums())
    except Exception:
        return displays
    if not fignums:
        return displays
    for num in fignums:
        try:
            fig = plt.figure(num)
            buf = io.BytesIO()
            fig.savefig(buf, format="png", bbox_inches="tight")
            buf.seek(0)
            encoded = base64.b64encode(buf.read()).decode("ascii")
            displays.append({"image/png": encoded})
        except Exception:
            pass
    try:
        plt.close("all")
    except Exception:
        pass
    return displays

def _polymd_run_cell(source):
    global _POLYMD_EXEC_COUNT
    _POLYMD_EXEC_COUNT += 1
    result_data = None
    error_payload = None
    try:
        tree = ast.parse(source, filename="<cell>", mode="exec")
        last_expr = None
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            last_expr = tree.body.pop()
        if tree.body:
            exec(compile(tree, "<cell>", "exec"), _POLYMD_USER_NS)
        if last_expr is not None:
            expr_mod = ast.Expression(body=last_expr.value)
            value = eval(compile(expr_mod, "<cell>", "eval"), _POLYMD_USER_NS)
            if value is not None:
                result_data = _polymd_extract_rich_data(value)
    except BaseException as exc:
        tb_lines = []
        raw_tb = traceback.extract_tb(exc.__traceback__)
        user_frames = [
            frame
            for frame in raw_tb
            if frame.filename not in ("<pyodide-bootstrap>", "<exec>", "<string>")
        ]
        if user_frames:
            tb_lines.append("Traceback (most recent call last):")
            tb_lines.extend(traceback.format_list(user_frames))
        tb_lines.extend(traceback.format_exception_only(type(exc), exc))
        error_payload = {
            "ename": type(exc).__name__,
            "evalue": str(exc),
            "traceback": [line.rstrip("\\n") for line in tb_lines],
        }
    displays = _polymd_capture_matplotlib()
    return json.dumps({
        "ok": error_payload is None,
        "execution_count": _POLYMD_EXEC_COUNT,
        "result_data": result_data,
        "displays": displays,
        "error": error_payload,
    })
`;
/* POLYMD_PYTHON_BOOTSTRAP_END */

function formatTemplate(template, params) {
  let out = String(template || "");
  if (!params) {
    return out;
  }
  Object.keys(params).forEach(function (key) {
    out = out.replace(new RegExp("\\{" + key + "\\}", "g"), String(params[key]));
  });
  return out;
}

function normalizeBaseUrl(raw) {
  const s = String(raw || "").trim();
  if (!s) {
    return "";
  }
  return s.endsWith("/") ? s : s + "/";
}

function normalizePkgName(name) {
  return String(name || "")
    .trim()
    .split(/[<>=!~\[;]/)[0]
    .trim()
    .toLowerCase()
    .replace(/[-_.]+/g, "-");
}

function sanitizeVfsPath(rawPath) {
  const cleaned = String(rawPath || "")
    .replace(/\\/g, "/")
    .replace(/^\/+/, "")
    .replace(/^\.\//, "");
  if (!cleaned || cleaned.indexOf("\0") !== -1) {
    throw new Error("Invalid file path: " + rawPath);
  }
  const parts = cleaned.split("/").filter(Boolean);
  for (let i = 0; i < parts.length; i += 1) {
    if (parts[i] === "..") {
      throw new Error("Path traversal rejected: " + rawPath);
    }
  }
  return parts.join("/");
}

function ensureParentDirs(fs, vfsPath) {
  const idx = vfsPath.lastIndexOf("/");
  if (idx === -1) {
    return;
  }
  const parts = vfsPath.slice(0, idx).split("/").filter(Boolean);
  let current = "";
  for (let i = 0; i < parts.length; i += 1) {
    current = current ? current + "/" + parts[i] : parts[i];
    try {
      fs.mkdir(current);
    } catch (_err) {
      // Directory already exists.
    }
  }
}

async function fetchLocalWheelsIndex(baseUrl) {
  try {
    const resp = await fetch(baseUrl + "wheels/index.json", {
      credentials: "same-origin",
    });
    if (!resp.ok) {
      return null;
    }
    return await resp.json();
  } catch (_err) {
    return null;
  }
}

function resolveLocalWheelFilename(indexData, pkgSpec) {
  if (!indexData) {
    return null;
  }
  const target = normalizePkgName(pkgSpec);
  if (Array.isArray(indexData)) {
    for (let i = 0; i < indexData.length; i += 1) {
      const entry = String(indexData[i] || "");
      const distPart = entry.split("-")[0];
      if (normalizePkgName(distPart) === target) {
        return entry;
      }
    }
    return null;
  }
  if (typeof indexData === "object") {
    const keys = Object.keys(indexData);
    for (let i = 0; i < keys.length; i += 1) {
      if (normalizePkgName(keys[i]) === target) {
        return String(indexData[keys[i]]);
      }
    }
  }
  return null;
}

async function installPackages(packages, mode, baseUrl, allowPypi) {
  if (!Array.isArray(packages) || packages.length === 0) {
    return;
  }
  self.postMessage({
    type: "status",
    phase: "installing",
    count: packages.length,
    packages: packages.slice(),
  });

  const fallback = [];
  for (let i = 0; i < packages.length; i += 1) {
    const pkg = packages[i];
    try {
      await pyodide.loadPackage(pkg);
    } catch (_err) {
      fallback.push(pkg);
    }
  }

  if (fallback.length === 0) {
    return;
  }

  if (mode === "local") {
    const indexData = await fetchLocalWheelsIndex(baseUrl);
    await pyodide.loadPackage("micropip");
    for (let i = 0; i < fallback.length; i += 1) {
      const pkg = fallback[i];
      const wheelName = resolveLocalWheelFilename(indexData, pkg);
      if (!wheelName) {
        throw new Error(
          formatTemplate(
            workerStrings.packageErrorLocal ||
              'Package "{package}" is not available locally.',
            { package: pkg }
          )
        );
      }
      const relativeWheelUrl = baseUrl + "wheels/" + encodeURIComponent(wheelName);
      const wheelUrl =
        typeof self !== "undefined" && self.location && self.location.href
          ? new URL(relativeWheelUrl, self.location.href).href
          : relativeWheelUrl;
      pyodide.globals.set("_polymd_wheel_url", wheelUrl);
      await pyodide.runPythonAsync(
        "await __import__('micropip').install(_polymd_wheel_url, deps=False)"
      );
    }
    return;
  }

  if (mode === "cdn" && allowPypi === true) {
    await pyodide.loadPackage("micropip");
    pyodide.globals.set("_polymd_pkgs", fallback);
    await pyodide.runPythonAsync(
      "await __import__('micropip').install(list(_polymd_pkgs))"
    );
    return;
  }

  throw new Error(
    formatTemplate(
      workerStrings.packageErrorPypiDisabled ||
        'Package "{package}" requires allow_pypi: true in cdn mode.',
      { package: fallback[0] }
    )
  );
}

async function mountFiles(files) {
  if (!Array.isArray(files) || files.length === 0) {
    return;
  }
  self.postMessage({
    type: "status",
    phase: "mounting",
    count: files.length,
  });

  for (let i = 0; i < files.length; i += 1) {
    const entry = files[i];
    const relPath = sanitizeVfsPath(entry && entry.path);
    const url = String((entry && entry.url) || "");
    if (!url) {
      throw new Error(
        formatTemplate(
          workerStrings.mountFileError || 'Failed to mount file "{path}": {error}',
          { path: relPath, error: "missing URL" }
        )
      );
    }
    const resp = await fetch(url, { credentials: "same-origin" });
    if (!resp.ok) {
      throw new Error(
        formatTemplate(
          workerStrings.mountFileError || 'Failed to mount file "{path}": {error}',
          { path: relPath, error: "HTTP " + String(resp.status) }
        )
      );
    }
    const bytes = new Uint8Array(await resp.arrayBuffer());
    ensureParentDirs(pyodide.FS, relPath);
    pyodide.FS.writeFile(relPath, bytes);
  }
}

async function handleInit(msg) {
  const mode = msg.mode === "cdn" ? "cdn" : "local";
  const allowPypi = mode === "cdn" && msg.allowPypi === true;
  const baseUrl = normalizeBaseUrl(msg.runtimeBaseUrl);
  workerStrings = msg.strings && typeof msg.strings === "object" ? msg.strings : {};

  if (!baseUrl) {
    throw new Error("Missing runtimeBaseUrl");
  }

  self.postMessage({ type: "status", phase: "loading" });

  self.importScripts(baseUrl + "pyodide.js");
  if (typeof self.loadPyodide !== "function") {
    throw new Error("loadPyodide not found after loading pyodide.js");
  }

  pyodide = await self.loadPyodide({ indexURL: baseUrl });

  if (typeof pyodide.setStdout === "function") {
    pyodide.setStdout({
      batched: function (line) {
        if (activeRequestId) {
          self.postMessage({
            type: "stream",
            requestId: activeRequestId,
            cellId: activeCellId,
            name: "stdout",
            text: String(line) + "\n",
          });
        }
      },
    });
  }
  if (typeof pyodide.setStderr === "function") {
    pyodide.setStderr({
      batched: function (line) {
        if (activeRequestId) {
          self.postMessage({
            type: "stream",
            requestId: activeRequestId,
            cellId: activeCellId,
            name: "stderr",
            text: String(line) + "\n",
          });
        }
      },
    });
  }

  await installPackages(msg.packages, mode, baseUrl, allowPypi);
  await mountFiles(msg.files);

  await pyodide.runPythonAsync(PYTHON_BOOTSTRAP);
  const configure = pyodide.globals.get("_polymd_configure");
  configure(workerStrings.inputUnsupported || "");

  self.postMessage({ type: "ready" });
}

async function handleExecute(msg) {
  const requestId = msg.requestId;
  const cellId = msg.cellId;
  const code = typeof msg.code === "string" ? msg.code : "";

  activeRequestId = requestId;
  activeCellId = cellId;

  let payload;
  try {
    const runCell = pyodide.globals.get("_polymd_run_cell");
    const rawJson = runCell(code);
    payload = JSON.parse(String(rawJson));
  } catch (err) {
    const message = err && err.message ? err.message : String(err);
    payload = {
      ok: false,
      execution_count: null,
      result_data: null,
      displays: [],
      error: {
        ename: "RuntimeError",
        evalue: message,
        traceback: [message],
      },
    };
  } finally {
    activeRequestId = null;
    activeCellId = null;
  }

  if (Array.isArray(payload.displays)) {
    for (let i = 0; i < payload.displays.length; i += 1) {
      self.postMessage({
        type: "display_data",
        requestId,
        cellId,
        data: payload.displays[i],
        metadata: {},
      });
    }
  }

  if (payload.result_data && typeof payload.result_data === "object") {
    self.postMessage({
      type: "execute_result",
      requestId,
      cellId,
      execution_count: payload.execution_count,
      data: payload.result_data,
      metadata: {},
    });
  }

  if (payload.error) {
    self.postMessage({
      type: "error",
      requestId,
      cellId,
      ename: payload.error.ename || "Error",
      evalue: payload.error.evalue || "",
      traceback: Array.isArray(payload.error.traceback)
        ? payload.error.traceback
        : [],
    });
  }

  self.postMessage({
    type: "execute_done",
    requestId,
    cellId,
    execution_count: payload.execution_count,
    ok: Boolean(payload.ok),
  });
}

self.onmessage = async function (event) {
  const msg = event && event.data;
  if (!msg || typeof msg !== "object") {
    return;
  }
  if (msg.type === "init") {
    try {
      await handleInit(msg);
    } catch (err) {
      self.postMessage({
        type: "init_error",
        message: err && err.message ? err.message : String(err),
      });
    }
    return;
  }
  if (msg.type === "execute") {
    if (!pyodide) {
      const notInitMsg =
        workerStrings.runtimeNotInitialized || "Python runtime is not initialized.";
      self.postMessage({
        type: "error",
        requestId: msg.requestId,
        cellId: msg.cellId,
        ename: "RuntimeError",
        evalue: notInitMsg,
        traceback: ["RuntimeError: " + notInitMsg],
      });
      self.postMessage({
        type: "execute_done",
        requestId: msg.requestId,
        cellId: msg.cellId,
        execution_count: null,
        ok: false,
      });
      return;
    }
    await handleExecute(msg);
  }
};
