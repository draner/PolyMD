"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");

// Minimal DOM stub sufficient to exercise notebook-workbench.js without jsdom.
class FakeClassList {
  constructor(el) {
    this._el = el;
  }
  _set() {
    const raw = (this._el.attributes.get("class") || "").trim();
    return new Set(raw ? raw.split(/\s+/) : []);
  }
  _save(set) {
    this._el.attributes.set("class", Array.from(set).join(" "));
  }
  add(name) {
    const s = this._set();
    s.add(name);
    this._save(s);
  }
  remove(name) {
    const s = this._set();
    s.delete(name);
    this._save(s);
  }
  contains(name) {
    return this._set().has(name);
  }
  toggle(name, force) {
    const s = this._set();
    const next = force !== undefined ? Boolean(force) : !s.has(name);
    if (next) s.add(name);
    else s.delete(name);
    this._save(s);
    return next;
  }
}

class FakeElement {
  constructor(tagName) {
    this.tagName = String(tagName).toUpperCase();
    this.attributes = new Map();
    this.children = [];
    this.parentNode = null;
    this.textContent = "";
    this.hidden = false;
    this.disabled = false;
    this.open = false;
    this.listeners = new Map();
    this.classList = new FakeClassList(this);
  }
  get className() {
    return this.attributes.get("class") || "";
  }
  set className(val) {
    this.attributes.set("class", String(val || ""));
  }
  get firstChild() {
    return this.children[0] || null;
  }
  get nextSibling() {
    if (!this.parentNode) return null;
    const idx = this.parentNode.children.indexOf(this);
    if (idx === -1 || idx + 1 >= this.parentNode.children.length) return null;
    return this.parentNode.children[idx + 1];
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
    if (name === "hidden") this.hidden = true;
    if (name === "open") this.open = true;
  }
  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  removeAttribute(name) {
    this.attributes.delete(name);
    if (name === "hidden") this.hidden = false;
    if (name === "open") this.open = false;
  }
  appendChild(child) {
    if (child.parentNode) child.remove();
    child.parentNode = this;
    this.children.push(child);
    return child;
  }
  insertBefore(newNode, refNode) {
    if (!refNode) return this.appendChild(newNode);
    if (newNode.parentNode) newNode.remove();
    const idx = this.children.indexOf(refNode);
    if (idx === -1) return this.appendChild(newNode);
    newNode.parentNode = this;
    this.children.splice(idx, 0, newNode);
    return newNode;
  }
  remove() {
    if (!this.parentNode) return;
    const idx = this.parentNode.children.indexOf(this);
    if (idx !== -1) this.parentNode.children.splice(idx, 1);
    this.parentNode = null;
  }
  cloneNode(deep) {
    const copy = new FakeElement(this.tagName);
    copy.attributes = new Map(this.attributes);
    copy.textContent = this.textContent;
    copy.hidden = this.hidden;
    copy.disabled = this.disabled;
    if (deep) {
      this.children.forEach((child) => {
        copy.appendChild(child.cloneNode(true));
      });
    }
    return copy;
  }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  click() {
    (this.listeners.get("click") || []).forEach((fn) => fn({ target: this }));
  }
  showModal() {
    this.open = true;
    this.attributes.set("open", "");
  }
  close() {
    this.open = false;
    this.attributes.delete("open");
    (this.listeners.get("close") || []).forEach((fn) => fn({ target: this }));
  }
  focus() {}
  dispatchEvent() {}
  matches(selector) {
    if (selector.startsWith(".")) {
      return this.classList.contains(selector.slice(1));
    }
    const attrEq = /^\[([a-zA-Z0-9_-]+)="([^"]*)"\]$/.exec(selector);
    if (attrEq) {
      return this.getAttribute(attrEq[1]) === attrEq[2];
    }
    const attrHas = /^\[([a-zA-Z0-9_-]+)\]$/.exec(selector);
    if (attrHas) {
      return this.attributes.has(attrHas[1]);
    }
    const tagAttr = /^([a-zA-Z0-9]+)\[([a-zA-Z0-9_-]+)\]$/.exec(selector);
    if (tagAttr) {
      return this.tagName === tagAttr[1].toUpperCase() && this.attributes.has(tagAttr[2]);
    }
    return this.tagName === selector.toUpperCase();
  }
  querySelectorAll(selector) {
    const results = [];
    const visit = (node) => {
      node.children.forEach((child) => {
        if (child.matches(selector)) results.push(child);
        visit(child);
      });
    };
    visit(this);
    return results;
  }
  querySelector(selector) {
    const all = this.querySelectorAll(selector);
    return all.length > 0 ? all[0] : null;
  }
}

function makeCodeCellEl(id, deletable) {
  const article = new FakeElement("article");
  article.className = "sas-nb-cell sas-nb-cell--code";
  article.setAttribute("data-cell-id", id);
  article.setAttribute("data-cell-type", "code");
  article.setAttribute("data-cell-editable", "true");
  article.setAttribute("data-cell-deletable", deletable ? "true" : "false");

  const execCount = new FakeElement("span");
  execCount.setAttribute("data-cell-exec-count", "");
  article.appendChild(execCount);

  const modBadge = new FakeElement("span");
  modBadge.setAttribute("data-cell-modified", "");
  modBadge.hidden = true;
  article.appendChild(modBadge);

  const runBtn = new FakeElement("button");
  runBtn.setAttribute("data-cell-run", "");
  article.appendChild(runBtn);

  const resetBtn = new FakeElement("button");
  resetBtn.setAttribute("data-cell-reset", "");
  resetBtn.hidden = true;
  article.appendChild(resetBtn);

  const addBelow = new FakeElement("button");
  addBelow.setAttribute("data-cell-add-below", "");
  article.appendChild(addBelow);

  if (deletable) {
    const delBtn = new FakeElement("button");
    delBtn.setAttribute("data-cell-delete", "");
    article.appendChild(delBtn);
  }

  const host = new FakeElement("div");
  host.setAttribute("data-cell-editor-host", "");
  article.appendChild(host);

  const outputs = new FakeElement("div");
  outputs.setAttribute("data-cell-outputs", "");
  outputs.hidden = true;
  article.appendChild(outputs);

  return article;
}

function makeMdCellEl(id) {
  const article = new FakeElement("article");
  article.className = "sas-nb-cell sas-nb-cell--markdown";
  article.setAttribute("data-cell-id", id);
  article.setAttribute("data-cell-type", "markdown");
  return article;
}

function setupDomAndWorkbench(config, savedDraft) {
  const origDoc = global.document;
  const origCss = global.CSS;
  const origCm = globalThis.PolyMDCodeMirror;
  const origSetTimeout = global.setTimeout;

  // Flush live-region timeouts synchronously for deterministic assertions.
  global.setTimeout = (fn) => {
    fn();
    return 0;
  };
  global.CSS = { escape: (s) => String(s) };
  global.document = {
    readyState: "complete",
    documentElement: new FakeElement("html"),
    createElement: (tag) => new FakeElement(tag),
    addEventListener: () => {},
  };

  const editorInstances = new Map();
  globalThis.PolyMDCodeMirror = {
    createEditor(opts) {
      let value = opts.doc;
      const inst = {
        getValue: () => value,
        setValue: (next) => {
          value = next;
        },
        setTheme: () => {},
        focus: () => {},
        destroy: () => {},
        simulateInput: (next) => {
          value = next;
          opts.onChange(next);
        },
      };
      const cid = opts.parent.parentNode.getAttribute("data-cell-id");
      editorInstances.set(cid, inst);
      return inst;
    },
  };

  const State = require("../../src/polymd/web/static/js/notebook-state.js");
  const Sanitizer = require("../../src/polymd/web/static/js/notebook-sanitizer.js");
  const Persistence = require("../../src/polymd/web/static/js/notebook-persistence.js");
  globalThis.PolyMDNotebookState = State;
  globalThis.PolyMDNotebookSanitizer = Sanitizer;
  globalThis.PolyMDNotebookPersistence = Persistence;

  const wbModulePath = require.resolve("../../src/polymd/web/static/js/notebook-workbench.js");
  delete require.cache[wbModulePath];
  const Workbench = require(wbModulePath);

  const rootEl = new FakeElement("section");
  const cfgEl = new FakeElement("script");
  cfgEl.setAttribute("data-notebook-config", "");
  cfgEl.textContent = JSON.stringify(config);
  rootEl.appendChild(cfgEl);

  const liveEl = new FakeElement("span");
  liveEl.setAttribute("data-notebook-live", "");
  rootEl.appendChild(liveEl);

  const cellCountEl = new FakeElement("span");
  cellCountEl.setAttribute("data-notebook-cell-count", "");
  rootEl.appendChild(cellCountEl);

  const resetBtn = new FakeElement("button");
  resetBtn.setAttribute("data-notebook-reset", "");
  rootEl.appendChild(resetBtn);

  const clearOutputsBtn = new FakeElement("button");
  clearOutputsBtn.setAttribute("data-notebook-clear-outputs", "");
  rootEl.appendChild(clearOutputsBtn);

  const loadNewBtn = new FakeElement("button");
  loadNewBtn.setAttribute("data-notebook-load-new", "");
  rootEl.appendChild(loadNewBtn);

  const conflictBanner = new FakeElement("div");
  conflictBanner.setAttribute("data-notebook-conflict-banner", "");
  conflictBanner.hidden = true;
  rootEl.appendChild(conflictBanner);

  const resetDialog = new FakeElement("dialog");
  resetDialog.setAttribute("data-notebook-reset-dialog", "");
  const dialogTitle = new FakeElement("h3");
  dialogTitle.className = "sas-nb-dialog-title";
  dialogTitle.textContent = config.strings.resetConfirmTitle;
  const dialogDesc = new FakeElement("p");
  dialogDesc.className = "sas-nb-dialog-desc";
  dialogDesc.textContent = config.strings.resetConfirmBody;
  const cancelBtn = new FakeElement("button");
  cancelBtn.setAttribute("data-notebook-reset-cancel", "");
  const confirmBtn = new FakeElement("button");
  confirmBtn.setAttribute("data-notebook-reset-confirm", "");
  confirmBtn.textContent = config.strings.resetConfirmAction;
  resetDialog.appendChild(dialogTitle);
  resetDialog.appendChild(dialogDesc);
  resetDialog.appendChild(cancelBtn);
  resetDialog.appendChild(confirmBtn);
  rootEl.appendChild(resetDialog);

  const cellsContainer = new FakeElement("div");
  cellsContainer.setAttribute("data-notebook-cells", "");
  config.cells.forEach((cell) => {
    if (cell.cell_type === "markdown") {
      cellsContainer.appendChild(makeMdCellEl(cell.id));
    } else {
      cellsContainer.appendChild(makeCodeCellEl(cell.id, cell.deletable));
    }
  });
  rootEl.appendChild(cellsContainer);

  const store = Persistence.createMemoryStore();
  const persistence = Persistence.createDraftPersistence({ store });
  if (savedDraft) {
    persistence.saveDraft(savedDraft);
  }

  const ctrl = Workbench.mount(rootEl, { persistence });

  function teardown() {
    ctrl.destroy();
    global.document = origDoc;
    global.CSS = origCss;
    globalThis.PolyMDCodeMirror = origCm;
    global.setTimeout = origSetTimeout;
  }

  return {
    ctrl,
    rootEl,
    cellsContainer,
    liveEl,
    cellCountEl,
    resetBtn,
    clearOutputsBtn,
    loadNewBtn,
    resetDialog,
    dialogTitle,
    dialogDesc,
    cancelBtn,
    confirmBtn,
    editorInstances,
    persistence,
    teardown,
  };
}

function makeConfig(overrides) {
  return Object.assign(
    {
      mode: "local",
      courseSlug: "demo",
      sessionId: "s1",
      role: "lab",
      sourceSha256: "sha-v2",
      language: "python",
      kernelDisplayName: "Python 3",
      exportFilename: "demo-s1-lab.ipynb",
      cells: [
        { id: "md-1", cell_type: "markdown", source: "# Title", editable: false, deletable: false, outputs: [] },
        { id: "c-1", cell_type: "code", source: "x = 1", editable: true, deletable: true, outputs: [] },
        { id: "c-2", cell_type: "code", source: "y = 2", editable: true, deletable: true, outputs: [] },
      ],
      strings: {
        cellCountOne: "1 cellule",
        cellCountMany: "{count} cellules",
        resetConfirmTitle: "Reset notebook?",
        resetConfirmBody: "Discard all edits.",
        resetConfirmCancel: "Cancel",
        resetConfirmAction: "Reset notebook",
        resetCellConfirmTitle: "Reset cell?",
        resetCellConfirmBody: "Discard cell edits.",
        resetCellConfirmAction: "Reset cell",
        conflictTitle: "Notebook updated since your last visit",
        conflictLoadedNew: "Loaded the new version of the notebook.",
        notebookResetDone: "Notebook restored to original version.",
        cellResetDone: "Cell restored to original source.",
        outputsCleared: "All outputs cleared.",
        draftRestored: "Saved draft restored.",
      },
    },
    overrides || {}
  );
}

describe("notebook-workbench", () => {
  it("announces conflictLoadedNew when loading new version and formats FR cell counts", async () => {
    const draft = {
      courseSlug: "demo",
      sessionId: "s1",
      role: "lab",
      sourceSha256: "sha-v1",
      updatedAt: 1000,
      cells: [{ id: "c-1", cell_type: "code", source: "x = 99", editable: true, deletable: true, outputs: [] }],
    };
    const env = setupDomAndWorkbench(makeConfig(), draft);
    try {
      await env.ctrl.ready;
      assert.equal(env.cellCountEl.textContent, "3 cellules");
      env.loadNewBtn.click();
      assert.equal(env.liveEl.textContent, "Loaded the new version of the notebook.");
      assert.notEqual(env.liveEl.textContent, "Notebook restored to original version.");
    } finally {
      env.teardown();
    }
  });

  it("confirms Reset Cell through the dialog before discarding edits", async () => {
    const env = setupDomAndWorkbench(makeConfig());
    try {
      await env.ctrl.ready;
      const ed = env.editorInstances.get("c-1");
      ed.simulateInput("x = 42");
      const c1El = env.cellsContainer.querySelector('[data-cell-id="c-1"]');
      const resetCellBtn = c1El.querySelector("[data-cell-reset]");
      assert.equal(resetCellBtn.hidden, false);

      // Open dialog and cancel -> edits preserved.
      resetCellBtn.click();
      assert.equal(env.resetDialog.open, true);
      assert.equal(env.dialogTitle.textContent, "Reset cell?");
      assert.equal(env.dialogDesc.textContent, "Discard cell edits.");
      assert.equal(env.confirmBtn.textContent, "Reset cell");

      env.cancelBtn.click();
      assert.equal(env.resetDialog.open, false);
      assert.equal(env.ctrl.getState().cells.find((c) => c.id === "c-1").source, "x = 42");

      // Re-open dialog and confirm -> edits discarded.
      resetCellBtn.click();
      env.confirmBtn.click();
      assert.equal(env.resetDialog.open, false);
      assert.equal(env.ctrl.getState().cells.find((c) => c.id === "c-1").source, "x = 1");
      assert.equal(env.liveEl.textContent, "Cell restored to original source.");
    } finally {
      env.teardown();
    }
  });

  it("recreates deleted original cells in order on Reset Notebook and removes stale DOM nodes on draft restore", async () => {
    // 1. Draft omits c-1 -> stale SSR node c-1 must be removed from DOM.
    const draftWithoutC1 = {
      courseSlug: "demo",
      sessionId: "s1",
      role: "lab",
      sourceSha256: "sha-v2",
      updatedAt: 1000,
      cells: [
        { id: "md-1", cell_type: "markdown", source: "# Title", editable: false, deletable: false, outputs: [] },
        { id: "c-2", cell_type: "code", source: "y = 200", editable: true, deletable: true, outputs: [] },
      ],
    };
    const env = setupDomAndWorkbench(makeConfig(), draftWithoutC1);
    try {
      await env.ctrl.ready;
      assert.deepEqual(
        env.cellsContainer.children.map((el) => el.getAttribute("data-cell-id")),
        ["md-1", "c-2"]
      );

      // Reset Notebook -> deleted original cell c-1 must reappear between md-1 and c-2!
      env.resetBtn.click();
      assert.equal(env.dialogTitle.textContent, "Reset notebook?");
      env.confirmBtn.click();
      assert.deepEqual(
        env.cellsContainer.children.map((el) => el.getAttribute("data-cell-id")),
        ["md-1", "c-1", "c-2"]
      );
      assert.equal(env.ctrl.getState().cells.find((c) => c.id === "c-1").source, "x = 1");
      assert.equal(env.ctrl.getState().cells.find((c) => c.id === "c-2").source, "y = 2");
    } finally {
      env.teardown();
    }
  });

  it("enables Reset Notebook when cell outputs or execution counts change and resets cleanly", async () => {
    const env = setupDomAndWorkbench(makeConfig());
    try {
      await env.ctrl.ready;
      assert.equal(env.resetBtn.disabled, true);

      env.ctrl.appendCellOutput("c-1", { output_type: "stream", name: "stdout", text: "hello\n" });
      assert.equal(env.resetBtn.disabled, false);

      env.ctrl.setCellOutputs(
        "c-1",
        [{ output_type: "stream", name: "stdout", text: "hello\n" }],
        1
      );
      assert.equal(env.resetBtn.disabled, false);

      // Confirm draft was saved, then reset via the dialog.
      const savedBefore = await env.persistence.loadDraft("demo", "s1", "lab");
      assert.ok(savedBefore);

      env.resetBtn.click();
      assert.equal(env.resetDialog.open, true);
      env.confirmBtn.click();

      const c1 = env.ctrl.getState().cells.find((c) => c.id === "c-1");
      assert.deepEqual(c1.outputs, []);
      assert.equal(c1.execution_count, null);
      assert.equal(env.resetBtn.disabled, true);

      const savedAfter = await env.persistence.loadDraft("demo", "s1", "lab");
      assert.equal(savedAfter, null);
    } finally {
      env.teardown();
    }
  });

  it("clears all outputs and execution counts without discarding code edits", async () => {
    const env = setupDomAndWorkbench(makeConfig());
    try {
      await env.ctrl.ready;
      assert.equal(env.clearOutputsBtn.disabled, true);

      const ed = env.editorInstances.get("c-1");
      ed.simulateInput("x = 99");
      assert.equal(env.clearOutputsBtn.disabled, true);

      env.ctrl.setCellOutputs(
        "c-1",
        [{ output_type: "stream", name: "stdout", text: "99\n" }],
        1
      );
      env.ctrl.setCellOutputs(
        "c-2",
        [{ output_type: "stream", name: "stdout", text: "2\n" }],
        2
      );
      assert.equal(env.clearOutputsBtn.disabled, false);

      env.clearOutputsBtn.click();

      const c1 = env.ctrl.getState().cells.find((c) => c.id === "c-1");
      const c2 = env.ctrl.getState().cells.find((c) => c.id === "c-2");
      assert.equal(c1.source, "x = 99");
      assert.deepEqual(c1.outputs, []);
      assert.equal(c1.execution_count, null);
      assert.deepEqual(c2.outputs, []);
      assert.equal(c2.execution_count, null);
      assert.equal(env.clearOutputsBtn.disabled, true);
      assert.equal(env.liveEl.textContent, "All outputs cleared.");

      const saved = await env.persistence.loadDraft("demo", "s1", "lab");
      assert.ok(saved);
      assert.equal(saved.cells.find((c) => c.id === "c-1").source, "x = 99");
      assert.deepEqual(saved.cells.find((c) => c.id === "c-1").outputs, []);
    } finally {
      env.teardown();
    }
  });
});
