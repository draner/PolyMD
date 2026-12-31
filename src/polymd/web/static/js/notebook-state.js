(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.PolyMDNotebookState = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const VALID_RUNTIME_STATUSES = new Set([
    "idle",
    "loading",
    "ready",
    "running",
    "error",
    "disabled",
  ]);

  let tempSeq = 1;

  function cloneOutput(out) {
    if (!out || typeof out !== "object") {
      return null;
    }
    const copy = { output_type: out.output_type };
    if (out.output_type === "stream") {
      copy.name = out.name === "stderr" ? "stderr" : "stdout";
      copy.text = typeof out.text === "string"
        ? out.text
        : Array.isArray(out.text)
          ? out.text.join("")
          : "";
      return copy;
    }
    if (out.output_type === "error") {
      copy.ename = typeof out.ename === "string" ? out.ename : "Error";
      copy.evalue = typeof out.evalue === "string" ? out.evalue : "";
      copy.traceback = Array.isArray(out.traceback)
        ? out.traceback.map((line) => String(line))
        : [];
      return copy;
    }
    if (out.output_type === "execute_result" || out.output_type === "display_data") {
      const rawData = out.data && typeof out.data === "object" ? out.data : {};
      const dataCopy = {};
      Object.keys(rawData).forEach((key) => {
        const val = rawData[key];
        dataCopy[key] = Array.isArray(val) ? val.map((item) => String(item)) : val;
      });
      copy.data = dataCopy;
      copy.metadata =
        out.metadata && typeof out.metadata === "object"
          ? Object.assign({}, out.metadata)
          : {};
      if (out.output_type === "execute_result") {
        copy.execution_count =
          typeof out.execution_count === "number" ? out.execution_count : null;
      }
      return copy;
    }
    return null;
  }

  function cloneOutputs(outputs) {
    if (!Array.isArray(outputs)) {
      return [];
    }
    return outputs.map(cloneOutput).filter(Boolean);
  }

  function cloneCell(raw) {
    const cellType =
      raw && (raw.cell_type === "markdown" || raw.cell_type === "code" || raw.cell_type === "raw")
        ? raw.cell_type
        : "code";
    const source =
      typeof raw.source === "string"
        ? raw.source
        : Array.isArray(raw.source)
          ? raw.source.join("")
          : "";
    return {
      id: String(raw.id || "cell-0"),
      cell_type: cellType,
      source: source.replace(/\r\n/g, "\n").replace(/\r/g, "\n"),
      execution_count:
        cellType === "code" && typeof raw.execution_count === "number"
          ? raw.execution_count
          : null,
      editable: typeof raw.editable === "boolean" ? raw.editable : true,
      deletable: typeof raw.deletable === "boolean" ? raw.deletable : true,
      isTemporary: Boolean(raw.isTemporary),
      outputs: cellType === "code" ? cloneOutputs(raw.outputs) : [],
    };
  }

  function makeDraftKey(courseSlug, sessionId, role) {
    return String(courseSlug || "") + "::" + String(sessionId || "") + "::" + String(role || "lab");
  }

  function createState(config) {
    const cfg = config || {};
    const rawCells = Array.isArray(cfg.cells) ? cfg.cells : [];
    const originalCells = rawCells.map(cloneCell);
    const cells = originalCells.map(cloneCell);
    const mode = typeof cfg.mode === "string" ? cfg.mode : "disabled";
    return {
      courseSlug: String(cfg.courseSlug || ""),
      sessionId: String(cfg.sessionId || ""),
      role: String(cfg.role || "lab"),
      mode,
      sourceSha256: String(cfg.sourceSha256 || ""),
      exportFilename: String(cfg.exportFilename || "notebook.ipynb"),
      language: String(cfg.language || "python"),
      kernelDisplayName: String(cfg.kernelDisplayName || "Python 3"),
      originalCells,
      cells,
      runtimeStatus: mode === "disabled" ? "disabled" : "idle",
      runtimeDetail: "",
      activeCellId: null,
      hasConflict: false,
      conflictDraft: null,
    };
  }

  function findOriginalCell(state, cellId) {
    for (let i = 0; i < state.originalCells.length; i += 1) {
      if (state.originalCells[i].id === cellId) {
        return state.originalCells[i];
      }
    }
    return null;
  }

  function updateCellSource(state, cellId, nextSource) {
    const idx = state.cells.findIndex((c) => c.id === cellId);
    if (idx === -1) {
      return state;
    }
    const cell = state.cells[idx];
    if (cell.cell_type !== "code" || !cell.editable) {
      return state;
    }
    const normalized = String(nextSource == null ? "" : nextSource)
      .replace(/\r\n/g, "\n")
      .replace(/\r/g, "\n");
    if (cell.source === normalized) {
      return state;
    }
    const nextCells = state.cells.slice();
    nextCells[idx] = Object.assign({}, cell, { source: normalized });
    return Object.assign({}, state, { cells: nextCells });
  }

  function generateTempId(existingCells) {
    const ids = new Set(existingCells.map((c) => c.id));
    let candidate = "";
    do {
      candidate = "student-cell-" + String(Date.now()) + "-" + String(tempSeq++);
    } while (ids.has(candidate));
    return candidate;
  }

  function addCell(state, afterCellId, initialSource, options) {
    const opts = options || {};
    const ids = new Set(state.cells.map((c) => c.id));
    const requestedId =
      typeof opts.id === "string" && opts.id.trim() ? opts.id.trim() : null;
    const cellId =
      requestedId && !ids.has(requestedId) ? requestedId : generateTempId(state.cells);
    const newCell = {
      id: cellId,
      cell_type: "code",
      source: String(initialSource == null ? "" : initialSource)
        .replace(/\r\n/g, "\n")
        .replace(/\r/g, "\n"),
      execution_count: null,
      editable: true,
      deletable: true,
      isTemporary: true,
      outputs: [],
    };
    const nextCells = state.cells.slice();
    if (afterCellId) {
      const idx = nextCells.findIndex((c) => c.id === afterCellId);
      if (idx !== -1) {
        nextCells.splice(idx + 1, 0, newCell);
        return Object.assign({}, state, { cells: nextCells });
      }
    }
    nextCells.push(newCell);
    return Object.assign({}, state, { cells: nextCells });
  }

  function deleteCell(state, cellId) {
    const idx = state.cells.findIndex((c) => c.id === cellId);
    if (idx === -1) {
      return state;
    }
    if (!state.cells[idx].deletable) {
      return state;
    }
    const nextCells = state.cells.slice();
    nextCells.splice(idx, 1);
    return Object.assign({}, state, { cells: nextCells });
  }

  function resetCell(state, cellId) {
    const idx = state.cells.findIndex((c) => c.id === cellId);
    if (idx === -1) {
      return state;
    }
    const original = findOriginalCell(state, cellId);
    if (!original) {
      return state;
    }
    const nextCells = state.cells.slice();
    nextCells[idx] = cloneCell(original);
    return Object.assign({}, state, { cells: nextCells });
  }

  function resetNotebook(state) {
    return Object.assign({}, state, {
      cells: state.originalCells.map(cloneCell),
      activeCellId: null,
      hasConflict: false,
      conflictDraft: null,
    });
  }

  function setRuntimeStatus(state, status, detail) {
    const nextStatus = VALID_RUNTIME_STATUSES.has(status) ? status : state.runtimeStatus;
    return Object.assign({}, state, {
      runtimeStatus: nextStatus,
      runtimeDetail: typeof detail === "string" ? detail : "",
    });
  }

  function setActiveCell(state, cellId) {
    return Object.assign({}, state, {
      activeCellId: cellId || null,
    });
  }

  function setCellOutputs(state, cellId, outputs, executionCount) {
    const idx = state.cells.findIndex((c) => c.id === cellId);
    if (idx === -1 || state.cells[idx].cell_type !== "code") {
      return state;
    }
    const cell = state.cells[idx];
    const nextExec =
      executionCount === undefined ? cell.execution_count : executionCount;
    const nextCells = state.cells.slice();
    nextCells[idx] = Object.assign({}, cell, {
      outputs: cloneOutputs(outputs),
      execution_count: typeof nextExec === "number" ? nextExec : null,
    });
    return Object.assign({}, state, { cells: nextCells });
  }

  function appendCellOutput(state, cellId, output) {
    const cloned = cloneOutput(output);
    if (!cloned) {
      return state;
    }
    const idx = state.cells.findIndex((c) => c.id === cellId);
    if (idx === -1 || state.cells[idx].cell_type !== "code") {
      return state;
    }
    const cell = state.cells[idx];
    const nextCells = state.cells.slice();
    nextCells[idx] = Object.assign({}, cell, {
      outputs: cell.outputs.concat([cloned]),
    });
    return Object.assign({}, state, { cells: nextCells });
  }

  function clearCellOutputs(state, cellId) {
    return setCellOutputs(state, cellId, [], null);
  }

  function clearAllOutputs(state) {
    const nextCells = state.cells.map((cell) => {
      if (cell.cell_type !== "code") {
        return cell;
      }
      return Object.assign({}, cell, { outputs: [], execution_count: null });
    });
    return Object.assign({}, state, { cells: nextCells });
  }

  function detectSyncConflict(state, persistedDraft) {
    if (
      !persistedDraft ||
      typeof persistedDraft !== "object" ||
      !Array.isArray(persistedDraft.cells)
    ) {
      return { status: "none", draft: null };
    }
    const draftHash = String(persistedDraft.sourceSha256 || "");
    if (!draftHash || draftHash !== state.sourceSha256) {
      return { status: "conflict", draft: persistedDraft };
    }
    return { status: "restore", draft: persistedDraft };
  }

  function applyDraft(state, draft) {
    if (!draft || !Array.isArray(draft.cells) || draft.cells.length === 0) {
      return state;
    }
    const origById = new Map();
    state.originalCells.forEach((c) => origById.set(c.id, c));

    const nextCells = draft.cells.map((raw) => {
      const cloned = cloneCell(raw);
      const orig = origById.get(cloned.id);
      if (orig) {
        // Respect authoritative read-only/non-deletable flags from current source.
        cloned.editable = orig.editable;
        cloned.deletable = orig.deletable;
        cloned.isTemporary = false;
        if (!orig.editable) {
          cloned.source = orig.source;
        }
      }
      return cloned;
    });

    return Object.assign({}, state, {
      cells: nextCells,
      hasConflict: false,
      conflictDraft: null,
    });
  }

  function markConflict(state, draft) {
    return Object.assign({}, state, {
      hasConflict: true,
      conflictDraft: draft || null,
    });
  }

  function resolveConflictLoadNewVersion(state) {
    return Object.assign({}, state, {
      cells: state.originalCells.map(cloneCell),
      hasConflict: false,
      conflictDraft: null,
    });
  }

  function isCellModified(state, cellId) {
    const cell = state.cells.find((c) => c.id === cellId);
    if (!cell) {
      return false;
    }
    if (cell.isTemporary) {
      return true;
    }
    const original = findOriginalCell(state, cellId);
    if (!original) {
      return true;
    }
    return cell.source !== original.source;
  }

  function outputsEqual(a, b) {
    const listA = Array.isArray(a) ? a : [];
    const listB = Array.isArray(b) ? b : [];
    if (listA.length !== listB.length) {
      return false;
    }
    if (listA.length === 0) {
      return true;
    }
    return JSON.stringify(listA) === JSON.stringify(listB);
  }

  function hasAnyOutputs(state) {
    return state.cells.some(
      (cell) =>
        cell.cell_type === "code" &&
        ((Array.isArray(cell.outputs) && cell.outputs.length > 0) ||
          typeof cell.execution_count === "number")
    );
  }

  function hasUnsavedChanges(state) {
    if (state.cells.length !== state.originalCells.length) {
      return true;
    }
    for (let i = 0; i < state.cells.length; i += 1) {
      const cur = state.cells[i];
      const orig = state.originalCells[i];
      if (
        cur.id !== orig.id ||
        cur.source !== orig.source ||
        cur.isTemporary ||
        cur.execution_count !== orig.execution_count ||
        !outputsEqual(cur.outputs, orig.outputs)
      ) {
        return true;
      }
    }
    return false;
  }

  function splitSourceLines(text) {
    const normalized = String(text == null ? "" : text)
      .replace(/\r\n/g, "\n")
      .replace(/\r/g, "\n");
    if (normalized === "") {
      return [];
    }
    const parts = normalized.split("\n");
    const lines = [];
    for (let i = 0; i < parts.length; i += 1) {
      if (i < parts.length - 1) {
        lines.push(parts[i] + "\n");
      } else if (parts[i] !== "") {
        lines.push(parts[i]);
      }
    }
    return lines;
  }

  function serializeOutputToNbformat(out) {
    if (!out || typeof out !== "object") {
      return null;
    }
    if (out.output_type === "stream") {
      const textStr =
        typeof out.text === "string"
          ? out.text
          : Array.isArray(out.text)
            ? out.text.join("")
            : "";
      return {
        output_type: "stream",
        name: out.name === "stderr" ? "stderr" : "stdout",
        text: splitSourceLines(textStr),
      };
    }
    if (out.output_type === "error") {
      return {
        output_type: "error",
        ename: typeof out.ename === "string" ? out.ename : "Error",
        evalue: typeof out.evalue === "string" ? out.evalue : "",
        traceback: Array.isArray(out.traceback)
          ? out.traceback.map((line) => String(line))
          : [],
      };
    }
    if (out.output_type === "execute_result" || out.output_type === "display_data") {
      const rawData = out.data && typeof out.data === "object" ? out.data : {};
      const data = {};
      Object.keys(rawData).forEach((mime) => {
        const val = rawData[mime];
        if (mime.startsWith("text/") || mime === "image/svg+xml") {
          data[mime] = Array.isArray(val)
            ? val.map((line) => String(line))
            : splitSourceLines(String(val == null ? "" : val));
        } else {
          data[mime] = val;
        }
      });
      const result = {
        output_type: out.output_type,
        data,
        metadata:
          out.metadata && typeof out.metadata === "object"
            ? Object.assign({}, out.metadata)
            : {},
      };
      if (out.output_type === "execute_result") {
        result.execution_count =
          typeof out.execution_count === "number" ? out.execution_count : null;
      }
      return result;
    }
    return null;
  }

  function exportDraftToNbformat(meta, cells) {
    const info = meta || {};
    const language = String(info.language || "python");
    const displayName = String(info.kernelDisplayName || "Python 3");
    const nbCells = (Array.isArray(cells) ? cells : []).map((raw) => {
      const cell = cloneCell(raw);
      const cellMeta = {
        editable: cell.editable,
        deletable: cell.deletable,
      };
      if (cell.isTemporary) {
        cellMeta.polymd_temporary = true;
      }
      const base = {
        id: cell.id,
        cell_type: cell.cell_type,
        metadata: cellMeta,
        source: splitSourceLines(cell.source),
      };
      if (cell.cell_type === "code") {
        base.execution_count = cell.execution_count;
        base.outputs = cell.outputs.map(serializeOutputToNbformat).filter(Boolean);
      }
      return base;
    });

    return {
      nbformat: 4,
      nbformat_minor: 5,
      metadata: {
        kernelspec: {
          name: language === "python" ? "python3" : language,
          display_name: displayName,
          language,
        },
        language_info: {
          name: language,
        },
      },
      cells: nbCells,
    };
  }

  function exportToNbformat(state) {
    return exportDraftToNbformat(
      {
        language: state.language,
        kernelDisplayName: state.kernelDisplayName,
      },
      state.cells
    );
  }

  function serializeDraft(state, nowIso) {
    return {
      key: makeDraftKey(state.courseSlug, state.sessionId, state.role),
      courseSlug: state.courseSlug,
      sessionId: state.sessionId,
      role: state.role,
      sourceSha256: state.sourceSha256,
      updatedAt: nowIso || new Date().toISOString(),
      cells: state.cells.map(cloneCell),
    };
  }

  return {
    makeDraftKey,
    createState,
    updateCellSource,
    addCell,
    deleteCell,
    resetCell,
    resetNotebook,
    setRuntimeStatus,
    setActiveCell,
    setCellOutputs,
    appendCellOutput,
    clearCellOutputs,
    clearAllOutputs,
    detectSyncConflict,
    applyDraft,
    markConflict,
    resolveConflictLoadNewVersion,
    isCellModified,
    hasAnyOutputs,
    hasUnsavedChanges,
    splitSourceLines,
    exportToNbformat,
    exportDraftToNbformat,
    serializeDraft,
  };
});
