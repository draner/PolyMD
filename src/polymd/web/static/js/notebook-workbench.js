(function (root, factory) {
  "use strict";
  const api = factory(root);
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.PolyMDNotebookWorkbench = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  const instances = new Map();
  let globalHooks = Object.assign({}, root.PolyMDNotebookWorkbenchHooks || {});

  function getCurrentTheme() {
    if (typeof document === "undefined" || !document.documentElement) {
      return "light";
    }
    return document.documentElement.getAttribute("data-theme") === "dark"
      ? "dark"
      : "light";
  }

  function refreshIcons(scope) {
    if (root.lucide && typeof root.lucide.createIcons === "function") {
      try {
        root.lucide.createIcons(scope ? { root: scope } : undefined);
      } catch (_err) {
        // Non-fatal icon decoration failure.
      }
    }
  }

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

  function triggerJsonDownload(filename, payloadObj) {
    if (typeof document === "undefined" || typeof Blob === "undefined") {
      return false;
    }
    const json = JSON.stringify(payloadObj, null, 2);
    const blob = new Blob([json], { type: "application/x-ipynb+json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename || "notebook.ipynb";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return true;
  }

  function renderOutputNode(rawOutput, strings, sanitizer) {
    const out = sanitizer ? sanitizer.sanitizeOutput(rawOutput) : rawOutput;
    if (!out || typeof document === "undefined") {
      return null;
    }
    if (out.output_type === "stream") {
      const pre = document.createElement("pre");
      pre.className =
        "sas-nb-output sas-nb-output-stream" +
        (out.name === "stderr" ? " sas-nb-output-stderr" : "");
      if (out.name === "stderr") {
        pre.setAttribute("aria-label", strings.outputStderr || "Stderr");
      }
      const code = document.createElement("code");
      code.textContent = typeof out.text === "string" ? out.text : "";
      pre.appendChild(code);
      return pre;
    }
    if (out.output_type === "error") {
      const wrap = document.createElement("div");
      wrap.className = "sas-nb-output sas-nb-output-error";
      wrap.setAttribute("role", "alert");
      const title = document.createElement("strong");
      title.className = "sas-nb-output-error-title";
      title.textContent =
        (out.ename || "Error") + (out.evalue ? ": " + out.evalue : "");
      wrap.appendChild(title);
      if (Array.isArray(out.traceback) && out.traceback.length > 0) {
        const pre = document.createElement("pre");
        pre.className = "sas-nb-output-traceback";
        const code = document.createElement("code");
        code.textContent = out.traceback.join("\n");
        pre.appendChild(code);
        wrap.appendChild(pre);
      }
      return wrap;
    }
    if (out.output_type === "execute_result" || out.output_type === "display_data") {
      const data = out.data && typeof out.data === "object" ? out.data : {};
      const wrap = document.createElement("div");
      wrap.className = "sas-nb-output sas-nb-output-rich";
      wrap.setAttribute("aria-label", strings.outputLabel || "Output");

      if (typeof data["text/html"] === "string") {
        const htmlBox = document.createElement("div");
        htmlBox.className = "sas-nb-output-html";
        htmlBox.innerHTML = sanitizer
          ? sanitizer.sanitizeHtml(data["text/html"])
          : data["text/html"];
        wrap.appendChild(htmlBox);
      } else if (typeof data["image/svg+xml"] === "string") {
        const media = document.createElement("div");
        media.className = "sas-nb-output-media";
        media.innerHTML = sanitizer
          ? sanitizer.sanitizeSvg(data["image/svg+xml"])
          : data["image/svg+xml"];
        wrap.appendChild(media);
      } else if (typeof data["image/png"] === "string") {
        const media = document.createElement("div");
        media.className = "sas-nb-output-media";
        const img = document.createElement("img");
        img.src = "data:image/png;base64," + data["image/png"];
        img.alt = strings.outputImageAlt || "Notebook output figure";
        media.appendChild(img);
        wrap.appendChild(media);
      } else if (typeof data["image/jpeg"] === "string") {
        const media = document.createElement("div");
        media.className = "sas-nb-output-media";
        const img = document.createElement("img");
        img.src = "data:image/jpeg;base64," + data["image/jpeg"];
        img.alt = strings.outputImageAlt || "Notebook output figure";
        media.appendChild(img);
        wrap.appendChild(media);
      } else if (typeof data["image/webp"] === "string") {
        const media = document.createElement("div");
        media.className = "sas-nb-output-media";
        const img = document.createElement("img");
        img.src = "data:image/webp;base64," + data["image/webp"];
        img.alt = strings.outputImageAlt || "Notebook output figure";
        media.appendChild(img);
        wrap.appendChild(media);
      } else if (typeof data["text/plain"] === "string") {
        const pre = document.createElement("pre");
        pre.className = "sas-nb-output-stream";
        const code = document.createElement("code");
        code.textContent = data["text/plain"];
        pre.appendChild(code);
        wrap.appendChild(pre);
      } else {
        return null;
      }
      return wrap;
    }
    return null;
  }

  function createIconEl(name) {
    const icon = document.createElement("i");
    icon.setAttribute("data-lucide", name);
    icon.setAttribute("aria-hidden", "true");
    return icon;
  }

  function mount(rootEl, options) {
    if (!rootEl || typeof document === "undefined") {
      return null;
    }
    if (instances.has(rootEl)) {
      return instances.get(rootEl);
    }

    const State = root.PolyMDNotebookState;
    const Sanitizer = root.PolyMDNotebookSanitizer;
    const Persistence = root.PolyMDNotebookPersistence;
    const CM = root.PolyMDCodeMirror;

    if (!State) {
      return null;
    }

    const configScript = rootEl.querySelector("script[data-notebook-config]");
    if (!configScript) {
      return null;
    }

    let config;
    try {
      config = JSON.parse(configScript.textContent || "{}");
    } catch (_err) {
      return null;
    }

    const strings = config.strings || {};
    const interactive = config.mode !== "disabled";
    const opts = options || {};
    const persistence =
      opts.persistence ||
      (Persistence && interactive ? Persistence.createDraftPersistence() : null);

    let state = State.createState(config);
    let hooks = Object.assign({}, globalHooks, opts.hooks || {});
    let saveTimer = null;
    let themeObserver = null;
    const editors = new Map();
    const runningCells = new Set();
    const originalCellTemplates = new Map();
    let pendingResetAction = null;

    const cellsContainer = rootEl.querySelector("[data-notebook-cells]");
    const liveEl = rootEl.querySelector("[data-notebook-live]");
    const statusEl = rootEl.querySelector("[data-notebook-status]");
    const statusTextEl = rootEl.querySelector("[data-notebook-status-text]");
    const conflictBanner = rootEl.querySelector("[data-notebook-conflict-banner]");
    const cellCountEl = rootEl.querySelector("[data-notebook-cell-count]");
    const resetBtn = rootEl.querySelector("[data-notebook-reset]");
    const clearOutputsBtn = rootEl.querySelector("[data-notebook-clear-outputs]");
    const addCellBtn = rootEl.querySelector("[data-notebook-add-cell]");
    const exportBtn = rootEl.querySelector("[data-notebook-export]");
    const exportDraftBtn = rootEl.querySelector("[data-notebook-export-draft]");
    const loadNewBtn = rootEl.querySelector("[data-notebook-load-new]");
    const startBtn = rootEl.querySelector("[data-notebook-start]");
    const runAllBtn = rootEl.querySelector("[data-notebook-run-all]");
    const restartBtn = rootEl.querySelector("[data-notebook-restart]");
    const resetDialog = rootEl.querySelector("[data-notebook-reset-dialog]");
    const resetCancelBtn = rootEl.querySelector("[data-notebook-reset-cancel]");
    const resetConfirmBtn = rootEl.querySelector("[data-notebook-reset-confirm]");
    const resetDialogTitleEl = resetDialog
      ? resetDialog.querySelector(".sas-nb-dialog-title")
      : null;
    const resetDialogDescEl = resetDialog
      ? resetDialog.querySelector(".sas-nb-dialog-desc")
      : null;
    const defaultResetTitle = resetDialogTitleEl
      ? resetDialogTitleEl.textContent
      : strings.resetConfirmTitle || "Reset notebook?";
    const defaultResetBody = resetDialogDescEl
      ? resetDialogDescEl.textContent
      : strings.resetConfirmBody || "";
    const defaultResetAction = resetConfirmBtn
      ? resetConfirmBtn.textContent
      : strings.resetConfirmAction || "Reset notebook";

    function announce(message) {
      if (liveEl && message) {
        liveEl.textContent = "";
        setTimeout(() => {
          liveEl.textContent = String(message);
        }, 10);
      }
    }

    function scheduleSave(immediate) {
      if (!interactive || !persistence || !persistence.available) {
        return;
      }
      if (state.hasConflict) {
        // Never overwrite a preserved conflict draft automatically.
        return;
      }
      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
      const doSave = () => {
        saveTimer = null;
        persistence.saveDraft(State.serializeDraft(state));
      };
      if (immediate) {
        doSave();
      } else {
        saveTimer = setTimeout(doSave, 250);
      }
    }

    function updateStatusDom() {
      if (!statusEl || !statusTextEl) {
        return;
      }
      const s = state.runtimeStatus;
      statusEl.setAttribute("data-status", s);
      statusEl.className = "sas-nb-status sas-nb-status--" + s;
      const labelMap = {
        idle: strings.statusIdle || "Python ready on demand",
        loading: strings.statusLoading || "Loading runtime...",
        ready: strings.statusReady || "Python ready",
        running: strings.statusRunning || "Running...",
        error: strings.statusError || "Runtime error",
      };
      statusTextEl.textContent = state.runtimeDetail || labelMap[s] || s;
      if (startBtn) {
        startBtn.hidden = s !== "idle";
      }
      if (restartBtn) {
        restartBtn.hidden = s === "idle" || s === "disabled";
      }
    }

    function updateCellCountDom() {
      if (!cellCountEl) {
        return;
      }
      const count = state.cells.length;
      if (count === 1 && strings.cellCountOne) {
        cellCountEl.textContent = strings.cellCountOne;
      } else if (strings.cellCountMany) {
        cellCountEl.textContent = formatString(strings.cellCountMany, { count });
      } else {
        cellCountEl.textContent = count === 1 ? "1 cell" : String(count) + " cells";
      }
    }

    function updateToolbarDom() {
      if (resetBtn) {
        resetBtn.disabled = !State.hasUnsavedChanges(state);
      }
      if (clearOutputsBtn) {
        clearOutputsBtn.disabled = !State.hasAnyOutputs(state);
      }
      if (conflictBanner) {
        conflictBanner.hidden = !state.hasConflict;
      }
      updateStatusDom();
      updateCellCountDom();
    }

    function getCellEl(cellId) {
      if (!cellsContainer) {
        return null;
      }
      return cellsContainer.querySelector(
        '[data-cell-id="' + CSS.escape(cellId) + '"]'
      );
    }

    function renderCellOutputsDom(cellEl, cell) {
      const outputsEl = cellEl.querySelector("[data-cell-outputs]");
      if (!outputsEl) {
        return;
      }
      outputsEl.innerHTML = "";
      if (!Array.isArray(cell.outputs) || cell.outputs.length === 0) {
        outputsEl.hidden = true;
        return;
      }
      outputsEl.hidden = false;
      cell.outputs.forEach((out) => {
        const node = renderOutputNode(out, strings, Sanitizer);
        if (node) {
          outputsEl.appendChild(node);
        }
      });
    }

    function syncCellMetaDom(cellEl, cell) {
      const execEl = cellEl.querySelector("[data-cell-exec-count]");
      if (execEl) {
        if (runningCells.has(cell.id)) {
          execEl.textContent = "[*]";
        } else if (typeof cell.execution_count === "number") {
          execEl.textContent = "[" + String(cell.execution_count) + "]";
        } else {
          execEl.textContent = strings.executionCountEmpty || "[ ]";
        }
      }
      const modified = State.isCellModified(state, cell.id);
      cellEl.classList.toggle("is-modified", modified && !cell.isTemporary);
      cellEl.classList.toggle("is-temporary", Boolean(cell.isTemporary));
      cellEl.classList.toggle("is-running", runningCells.has(cell.id));
      cellEl.setAttribute("aria-busy", runningCells.has(cell.id) ? "true" : "false");

      const modBadge = cellEl.querySelector("[data-cell-modified]");
      if (modBadge) {
        modBadge.hidden = !modified || Boolean(cell.isTemporary);
      }
      const resetCellBtn = cellEl.querySelector("[data-cell-reset]");
      if (resetCellBtn) {
        resetCellBtn.hidden = !modified || Boolean(cell.isTemporary) || !cell.editable;
      }
    }

    function handleRunCell(cellId) {
      if (!interactive) {
        return;
      }
      if (typeof hooks.onExecuteCell === "function") {
        const cell = state.cells.find((c) => c.id === cellId);
        if (cell) {
          hooks.onExecuteCell(cell, controller);
        }
      } else if (typeof hooks.onStartRuntime === "function") {
        hooks.onStartRuntime(controller);
      }
    }

    function bindCellActions(cellEl, cellId) {
      const runBtn = cellEl.querySelector("[data-cell-run]");
      if (runBtn) {
        runBtn.addEventListener("click", () => handleRunCell(cellId));
      }
      const resetCellBtn = cellEl.querySelector("[data-cell-reset]");
      if (resetCellBtn) {
        resetCellBtn.addEventListener("click", () => {
          openResetConfirm(cellId);
        });
      }
      const addBelowBtn = cellEl.querySelector("[data-cell-add-below]");
      if (addBelowBtn) {
        addBelowBtn.addEventListener("click", () => addTemporaryCell(cellId));
      }
      const deleteBtn = cellEl.querySelector("[data-cell-delete]");
      if (deleteBtn) {
        deleteBtn.addEventListener("click", () => removeCell(cellId));
      }
    }

    function mountCodeEditor(cellEl, cell, codeIndex) {
      const host = cellEl.querySelector("[data-cell-editor-host]");
      if (!host || !CM || typeof CM.createEditor !== "function") {
        return;
      }
      if (editors.has(cell.id)) {
        return;
      }
      const isReadOnly = !interactive || !cell.editable;
      const ariaLabel = formatString(
        strings.editorLabel || "Python code cell {index}",
        { index: codeIndex }
      );
      const editor = CM.createEditor({
        parent: host,
        doc: cell.source,
        language: state.language || "python",
        readOnly: isReadOnly,
        theme: getCurrentTheme(),
        ariaLabel,
        onChange(nextText) {
          if (!interactive || !cell.editable) {
            return;
          }
          state = State.updateCellSource(state, cell.id, nextText);
          const updated = state.cells.find((c) => c.id === cell.id);
          if (updated) {
            syncCellMetaDom(cellEl, updated);
          }
          updateToolbarDom();
          scheduleSave(false);
        },
        onRunCell() {
          handleRunCell(cell.id);
        },
        onEscape() {
          const focusBack =
            cellEl.querySelector("[data-cell-run]") ||
            cellEl.querySelector("[data-cell-add-below]");
          if (focusBack && typeof focusBack.focus === "function") {
            focusBack.focus();
          }
        },
      });
      editors.set(cell.id, editor);
    }

    function createTemporaryCellElement(cell) {
      const article = document.createElement("article");
      article.className = "sas-nb-cell sas-nb-cell--code is-temporary";
      article.setAttribute("data-cell-id", cell.id);
      article.setAttribute("data-cell-type", "code");
      article.setAttribute("data-cell-editable", "true");
      article.setAttribute("data-cell-deletable", "true");

      const header = document.createElement("div");
      header.className = "sas-nb-cell-header";

      const meta = document.createElement("div");
      meta.className = "sas-nb-cell-meta";
      const exec = document.createElement("span");
      exec.className = "sas-nb-exec-count sas-mono tabular-nums";
      exec.setAttribute("data-cell-exec-count", "");
      exec.textContent = strings.executionCountEmpty || "[ ]";
      const langSpan = document.createElement("span");
      langSpan.className = "sas-nb-cell-lang sas-mono";
      langSpan.textContent = state.language || "python";
      const tempBadge = document.createElement("span");
      tempBadge.className = "sas-nb-temp-badge";
      tempBadge.textContent = strings.temporaryCell || "Temporary cell";
      meta.appendChild(exec);
      meta.appendChild(langSpan);
      meta.appendChild(tempBadge);
      header.appendChild(meta);

      const actions = document.createElement("div");
      actions.className = "sas-nb-cell-actions";

      const runBtn = document.createElement("button");
      runBtn.type = "button";
      runBtn.className = "sas-nb-cell-btn sas-nb-cell-btn--run";
      runBtn.setAttribute("data-cell-run", "");
      runBtn.setAttribute("aria-label", strings.runCell || "Run");
      runBtn.title = (strings.runCell || "Run") + " (Shift+Enter)";
      runBtn.appendChild(createIconEl("play"));
      const runLabel = document.createElement("span");
      runLabel.textContent = strings.runCell || "Run";
      runBtn.appendChild(runLabel);
      actions.appendChild(runBtn);

      const addBelowBtn = document.createElement("button");
      addBelowBtn.type = "button";
      addBelowBtn.className = "sas-nb-cell-btn";
      addBelowBtn.setAttribute("data-cell-add-below", "");
      addBelowBtn.setAttribute("aria-label", strings.addCellBelow || "Add cell below");
      addBelowBtn.title = strings.addCellBelow || "Add cell below";
      addBelowBtn.appendChild(createIconEl("plus"));
      actions.appendChild(addBelowBtn);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "sas-nb-cell-btn sas-nb-cell-btn--danger";
      delBtn.setAttribute("data-cell-delete", "");
      delBtn.setAttribute("aria-label", strings.deleteCell || "Delete cell");
      delBtn.title = strings.deleteCell || "Delete cell";
      delBtn.appendChild(createIconEl("trash-2"));
      actions.appendChild(delBtn);

      header.appendChild(actions);
      article.appendChild(header);

      const codeWrap = document.createElement("div");
      codeWrap.className = "sas-nb-code-wrap";
      codeWrap.setAttribute("data-cell-editor-host", "");
      article.appendChild(codeWrap);

      const outputs = document.createElement("div");
      outputs.className = "sas-nb-outputs";
      outputs.setAttribute("data-cell-outputs", "");
      outputs.hidden = true;
      article.appendChild(outputs);

      return article;
    }

    function addTemporaryCell(afterCellId) {
      if (!interactive || !cellsContainer) {
        return;
      }
      const prevIds = new Set(state.cells.map((c) => c.id));
      state = State.addCell(state, afterCellId, "");
      const newCell = state.cells.find((c) => !prevIds.has(c.id));
      if (!newCell) {
        return;
      }
      const newEl = createTemporaryCellElement(newCell);
      const anchorEl = afterCellId ? getCellEl(afterCellId) : null;
      if (anchorEl && anchorEl.nextSibling) {
        cellsContainer.insertBefore(newEl, anchorEl.nextSibling);
      } else {
        cellsContainer.appendChild(newEl);
      }
      bindCellActions(newEl, newCell.id);
      const codeIndex = state.cells.filter((c) => c.cell_type === "code").indexOf(newCell) + 1;
      mountCodeEditor(newEl, newCell, codeIndex);
      refreshIcons(newEl);
      updateToolbarDom();
      scheduleSave(true);
      const editor = editors.get(newCell.id);
      if (editor) {
        editor.focus();
      }
      announce(strings.cellAdded || "Temporary code cell added.");
    }

    function removeCell(cellId) {
      if (!interactive) {
        return;
      }
      const next = State.deleteCell(state, cellId);
      if (next === state) {
        return;
      }
      state = next;
      const editor = editors.get(cellId);
      if (editor) {
        editor.destroy();
        editors.delete(cellId);
      }
      const cellEl = getCellEl(cellId);
      if (cellEl) {
        cellEl.remove();
      }
      updateToolbarDom();
      scheduleSave(true);
      announce(strings.cellDeleted || "Cell removed.");
    }

    function rebuildAllCellsFromState() {
      if (!cellsContainer) {
        return;
      }
      const stateCellIds = new Set(state.cells.map((c) => c.id));
      // Remove any DOM cell nodes absent from state (stale SSR nodes or deleted temp cells).
      Array.from(cellsContainer.querySelectorAll("[data-cell-id]")).forEach((el) => {
        const cid = el.getAttribute("data-cell-id");
        if (!cid || !stateCellIds.has(cid)) {
          if (cid && editors.has(cid)) {
            editors.get(cid).destroy();
            editors.delete(cid);
          }
          el.remove();
        }
      });

      let codeIdx = 0;
      let prevEl = null;
      state.cells.forEach((cell) => {
        if (cell.cell_type === "code") {
          codeIdx += 1;
        }
        let el = getCellEl(cell.id);
        let created = false;
        if (!el) {
          if (cell.isTemporary) {
            el = createTemporaryCellElement(cell);
            created = true;
          } else if (originalCellTemplates.has(cell.id)) {
            el = originalCellTemplates.get(cell.id).cloneNode(true);
            created = true;
          } else if (cell.cell_type === "code") {
            el = createTemporaryCellElement(cell);
            created = true;
          }
        }
        if (el) {
          const expectedNext = prevEl ? prevEl.nextSibling : cellsContainer.firstChild;
          if (el !== expectedNext) {
            cellsContainer.insertBefore(el, expectedNext);
          }
          if (created) {
            bindCellActions(el, cell.id);
            refreshIcons(el);
          }
          if (cell.cell_type === "code") {
            const editor = editors.get(cell.id);
            if (editor) {
              editor.setValue(cell.source);
            } else {
              mountCodeEditor(el, cell, codeIdx);
            }
            syncCellMetaDom(el, cell);
            renderCellOutputsDom(el, cell);
          }
          prevEl = el;
        }
      });
      updateToolbarDom();
    }

    function performResetCell(cellId) {
      state = State.resetCell(state, cellId);
      const cell = state.cells.find((c) => c.id === cellId);
      const cellEl = getCellEl(cellId);
      const editor = editors.get(cellId);
      if (editor && cell) {
        editor.setValue(cell.source);
      }
      if (cell && cellEl) {
        syncCellMetaDom(cellEl, cell);
        renderCellOutputsDom(cellEl, cell);
      }
      updateToolbarDom();
      scheduleSave(true);
      announce(strings.cellResetDone || "Cell restored to original source.");
    }

    function performClearAllOutputs() {
      state = State.clearAllOutputs(state);
      state.cells.forEach((cell) => {
        const cellEl = getCellEl(cell.id);
        if (cellEl && cell.cell_type === "code") {
          syncCellMetaDom(cellEl, cell);
          renderCellOutputsDom(cellEl, cell);
        }
      });
      updateToolbarDom();
      scheduleSave(true);
      announce(strings.outputsCleared || "All outputs cleared.");
    }

    function performResetNotebook() {
      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
      state = State.resetNotebook(state);
      runningCells.clear();
      rebuildAllCellsFromState();
      if (persistence && persistence.available) {
        persistence.deleteDraft(state.courseSlug, state.sessionId, state.role);
      }
      announce(strings.notebookResetDone || "Notebook restored to original version.");
    }

    function exportCurrentIpynb() {
      const payload = State.exportToNbformat(state);
      const ok = triggerJsonDownload(state.exportFilename, payload);
      if (ok) {
        announce(strings.notebookExported || "Notebook exported as .ipynb.");
      }
      return payload;
    }

    function exportDraftIpynb() {
      if (!state.conflictDraft || !Array.isArray(state.conflictDraft.cells)) {
        return null;
      }
      const baseName = state.exportFilename.replace(/\.ipynb$/i, "");
      const payload = State.exportDraftToNbformat(
        {
          language: state.language,
          kernelDisplayName: state.kernelDisplayName,
        },
        state.conflictDraft.cells
      );
      const ok = triggerJsonDownload(baseName + "-draft.ipynb", payload);
      if (ok) {
        announce(strings.draftExported || "Draft exported as .ipynb.");
      }
      return payload;
    }

    function openResetConfirm(actionTarget) {
      const target = actionTarget || "notebook";
      if (!resetDialog) {
        if (target === "notebook") {
          performResetNotebook();
        } else {
          performResetCell(target);
        }
        return;
      }
      pendingResetAction = target;
      if (target === "notebook") {
        if (resetDialogTitleEl) resetDialogTitleEl.textContent = defaultResetTitle;
        if (resetDialogDescEl) resetDialogDescEl.textContent = defaultResetBody;
        if (resetConfirmBtn) resetConfirmBtn.textContent = defaultResetAction;
      } else {
        if (resetDialogTitleEl) {
          resetDialogTitleEl.textContent = strings.resetCellConfirmTitle || "Reset cell?";
        }
        if (resetDialogDescEl) {
          resetDialogDescEl.textContent =
            strings.resetCellConfirmBody ||
            "This will discard your edits and outputs for this cell and restore its original source.";
        }
        if (resetConfirmBtn) {
          resetConfirmBtn.textContent = strings.resetCellConfirmAction || "Reset cell";
        }
      }
      if (typeof resetDialog.showModal === "function") {
        resetDialog.showModal();
      } else {
        resetDialog.setAttribute("open", "");
      }
    }

    function closeResetConfirm() {
      pendingResetAction = null;
      if (!resetDialog) {
        return;
      }
      if (typeof resetDialog.close === "function" && resetDialog.open) {
        resetDialog.close();
      } else {
        resetDialog.removeAttribute("open");
      }
    }

    // Snapshot clean SSR elements before CodeMirror mutates editor hosts, then mount editors.
    let initialCodeIdx = 0;
    state.cells.forEach((cell) => {
      const cellEl = getCellEl(cell.id);
      if (!cellEl) {
        return;
      }
      if (!cell.isTemporary) {
        originalCellTemplates.set(cell.id, cellEl.cloneNode(true));
      }
      if (cell.cell_type === "code") {
        initialCodeIdx += 1;
        mountCodeEditor(cellEl, cell, initialCodeIdx);
        bindCellActions(cellEl, cell.id);
        syncCellMetaDom(cellEl, cell);
      }
    });

    // Bind toolbar actions.
    if (addCellBtn) {
      addCellBtn.addEventListener("click", () => {
        const last = state.cells[state.cells.length - 1];
        addTemporaryCell(last ? last.id : null);
      });
    }
    if (clearOutputsBtn) {
      clearOutputsBtn.addEventListener("click", performClearAllOutputs);
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", () => openResetConfirm("notebook"));
    }
    if (resetCancelBtn) {
      resetCancelBtn.addEventListener("click", closeResetConfirm);
    }
    if (resetConfirmBtn) {
      resetConfirmBtn.addEventListener("click", () => {
        const action = pendingResetAction || "notebook";
        closeResetConfirm();
        if (action === "notebook") {
          performResetNotebook();
        } else {
          performResetCell(action);
        }
      });
    }
    if (exportBtn) {
      exportBtn.addEventListener("click", exportCurrentIpynb);
    }
    if (exportDraftBtn) {
      exportDraftBtn.addEventListener("click", exportDraftIpynb);
    }
    if (loadNewBtn) {
      loadNewBtn.addEventListener("click", () => {
        if (saveTimer) {
          clearTimeout(saveTimer);
          saveTimer = null;
        }
        state = State.resolveConflictLoadNewVersion(state);
        rebuildAllCellsFromState();
        if (persistence && persistence.available) {
          persistence.deleteDraft(state.courseSlug, state.sessionId, state.role);
        }
        announce(
          strings.conflictLoadedNew || "Loaded the new version of the notebook."
        );
      });
    }
    if (startBtn) {
      startBtn.addEventListener("click", () => {
        if (typeof hooks.onStartRuntime === "function") {
          hooks.onStartRuntime(controller);
        }
      });
    }
    if (runAllBtn) {
      runAllBtn.addEventListener("click", () => {
        if (typeof hooks.onExecuteAll === "function") {
          hooks.onExecuteAll(controller);
        } else if (typeof hooks.onStartRuntime === "function") {
          hooks.onStartRuntime(controller);
        }
      });
    }
    if (restartBtn) {
      restartBtn.addEventListener("click", () => {
        if (typeof hooks.onRestartKernel === "function") {
          hooks.onRestartKernel(controller);
        }
      });
    }

    // React to topbar.js theme toggles via MutationObserver (no custom event is emitted).
    if (typeof MutationObserver !== "undefined" && document.documentElement) {
      themeObserver = new MutationObserver(() => {
        const nextTheme = getCurrentTheme();
        editors.forEach((editor) => editor.setTheme(nextTheme));
      });
      themeObserver.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
      });
    }

    updateToolbarDom();

    // Hydrate persisted IndexedDB draft and detect SHA-256 Git sync conflicts.
    const readyPromise = (async () => {
      if (!interactive || !persistence || !persistence.available) {
        return state;
      }
      const savedDraft = await persistence.loadDraft(
        state.courseSlug,
        state.sessionId,
        state.role
      );
      const resolution = State.detectSyncConflict(state, savedDraft);
      if (resolution.status === "restore") {
        state = State.applyDraft(state, resolution.draft);
        rebuildAllCellsFromState();
        announce(strings.draftRestored || "Saved draft restored.");
      } else if (resolution.status === "conflict") {
        state = State.markConflict(state, resolution.draft);
        updateToolbarDom();
        announce(strings.conflictTitle || "Notebook updated since your last visit");
      }
      return state;
    })();

    const controller = {
      root: rootEl,
      config,
      ready: readyPromise,
      getState() {
        return state;
      },
      dispatch(nextState, dispatchOpts) {
        state = nextState;
        rebuildAllCellsFromState();
        if (!dispatchOpts || dispatchOpts.persist !== false) {
          scheduleSave(true);
        }
      },
      setRuntimeStatus(status, detail) {
        state = State.setRuntimeStatus(state, status, detail);
        updateStatusDom();
        if (detail) {
          announce(detail);
        }
      },
      setCellRunning(cellId, running) {
        if (running) {
          runningCells.add(cellId);
        } else {
          runningCells.delete(cellId);
        }
        const cell = state.cells.find((c) => c.id === cellId);
        const cellEl = getCellEl(cellId);
        if (cell && cellEl) {
          syncCellMetaDom(cellEl, cell);
        }
      },
      setCellOutputs(cellId, outputs, executionCount) {
        const clean = Array.isArray(outputs)
          ? outputs
              .map((out) => (Sanitizer ? Sanitizer.sanitizeOutput(out) : out))
              .filter(Boolean)
          : [];
        state = State.setCellOutputs(state, cellId, clean, executionCount);
        const cell = state.cells.find((c) => c.id === cellId);
        const cellEl = getCellEl(cellId);
        if (cell && cellEl) {
          syncCellMetaDom(cellEl, cell);
          renderCellOutputsDom(cellEl, cell);
        }
        updateToolbarDom();
        scheduleSave(true);
      },
      appendCellOutput(cellId, output) {
        const clean = Sanitizer ? Sanitizer.sanitizeOutput(output) : output;
        if (!clean) {
          return;
        }
        state = State.appendCellOutput(state, cellId, clean);
        const cell = state.cells.find((c) => c.id === cellId);
        const cellEl = getCellEl(cellId);
        if (cell && cellEl) {
          renderCellOutputsDom(cellEl, cell);
        }
        updateToolbarDom();
        scheduleSave(false);
      },
      clearCellOutputs(cellId) {
        state = State.clearCellOutputs(state, cellId);
        const cell = state.cells.find((c) => c.id === cellId);
        const cellEl = getCellEl(cellId);
        if (cell && cellEl) {
          syncCellMetaDom(cellEl, cell);
          renderCellOutputsDom(cellEl, cell);
        }
        updateToolbarDom();
      },
      clearAllOutputs() {
        state = State.clearAllOutputs(state);
        state.cells.forEach((cell) => {
          const cellEl = getCellEl(cell.id);
          if (cellEl && cell.cell_type === "code") {
            syncCellMetaDom(cellEl, cell);
            renderCellOutputsDom(cellEl, cell);
          }
        });
        updateToolbarDom();
      },
      announce,
      exportCurrentIpynb,
      exportDraftIpynb,
      registerHooks(nextHooks) {
        if (nextHooks && typeof nextHooks === "object") {
          hooks = Object.assign({}, hooks, nextHooks);
        }
      },
      getHooks() {
        return Object.assign({}, hooks);
      },
      destroy() {
        if (saveTimer) {
          clearTimeout(saveTimer);
          saveTimer = null;
        }
        if (themeObserver) {
          themeObserver.disconnect();
          themeObserver = null;
        }
        editors.forEach((editor) => editor.destroy());
        editors.clear();
        instances.delete(rootEl);
      },
    };

    instances.set(rootEl, controller);
    if (typeof hooks.onMount === "function") {
      hooks.onMount(controller);
    }
    if (typeof root.CustomEvent === "function") {
      const evt = new root.CustomEvent("polymd:notebook-mounted", {
        detail: controller,
        bubbles: true,
      });
      rootEl.dispatchEvent(evt);
    }
    return controller;
  }

  function mountAll(doc) {
    const scope = doc || (typeof document !== "undefined" ? document : null);
    if (!scope || typeof scope.querySelectorAll !== "function") {
      return [];
    }
    const mounted = [];
    scope.querySelectorAll("[data-notebook-root]").forEach((el) => {
      const ctrl = mount(el);
      if (ctrl) {
        mounted.push(ctrl);
      }
    });
    return mounted;
  }

  function setHooks(nextHooks) {
    if (!nextHooks || typeof nextHooks !== "object") {
      return;
    }
    globalHooks = Object.assign({}, globalHooks, nextHooks);
    instances.forEach((ctrl) => {
      ctrl.registerHooks(nextHooks);
      if (typeof nextHooks.onMount === "function") {
        nextHooks.onMount(ctrl);
      }
    });
  }

  function getInstance(keyOrEl) {
    if (keyOrEl && instances.has(keyOrEl)) {
      return instances.get(keyOrEl);
    }
    if (typeof keyOrEl === "string") {
      for (const ctrl of instances.values()) {
        const key =
          ctrl.config.courseSlug +
          "::" +
          ctrl.config.sessionId +
          "::" +
          ctrl.config.role;
        if (key === keyOrEl) {
          return ctrl;
        }
      }
    }
    return null;
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", () => mountAll(document));
    } else {
      mountAll(document);
    }
  }

  return {
    mount,
    mountAll,
    setHooks,
    getInstance,
    getInstances() {
      return Array.from(instances.values());
    },
  };
});
