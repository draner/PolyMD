"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");

const State = require("../../src/polymd/web/static/js/notebook-state.js");

function makeConfig(overrides) {
  return Object.assign(
    {
      courseSlug: "intro-python",
      sessionId: "s3",
      role: "lab",
      mode: "local",
      sourceSha256: "aaa111",
      exportFilename: "intro-python-s3-lab.ipynb",
      language: "python",
      kernelDisplayName: "Python 3",
      cells: [
        {
          id: "c-md",
          cell_type: "markdown",
          source: "# Lab 3\n\nHello",
          execution_count: null,
          editable: false,
          deletable: false,
          outputs: [],
        },
        {
          id: "c-locked",
          cell_type: "code",
          source: "x = 10",
          execution_count: 1,
          editable: false,
          deletable: false,
          outputs: [{ output_type: "stream", name: "stdout", text: "10\n" }],
        },
        {
          id: "c-edit",
          cell_type: "code",
          source: "y = x + 1\ny",
          execution_count: null,
          editable: true,
          deletable: true,
          outputs: [],
        },
      ],
    },
    overrides || {}
  );
}

describe("notebook-state reducer", () => {
  it("initializes state with cloned original snapshot and working cells", () => {
    const state = State.createState(makeConfig());
    assert.equal(state.courseSlug, "intro-python");
    assert.equal(state.sessionId, "s3");
    assert.equal(state.role, "lab");
    assert.equal(state.sourceSha256, "aaa111");
    assert.equal(state.runtimeStatus, "idle");
    assert.equal(state.hasConflict, false);
    assert.equal(state.cells.length, 3);
    assert.equal(state.originalCells.length, 3);
    assert.notEqual(state.cells, state.originalCells);
    assert.equal(State.hasUnsavedChanges(state), false);
  });

  it("updates editable code cells and refuses edits on locked or non-code cells", () => {
    const state = State.createState(makeConfig());

    const edited = State.updateCellSource(state, "c-edit", "y = x + 99\ny");
    assert.equal(edited.cells[2].source, "y = x + 99\ny");
    assert.equal(State.isCellModified(edited, "c-edit"), true);
    assert.equal(State.hasUnsavedChanges(edited), true);
    // Original snapshot and previous state stay immutable.
    assert.equal(state.cells[2].source, "y = x + 1\ny");
    assert.equal(edited.originalCells[2].source, "y = x + 1\ny");

    const lockedAttempt = State.updateCellSource(edited, "c-locked", "hack = 1");
    assert.equal(lockedAttempt, edited);
    assert.equal(lockedAttempt.cells[1].source, "x = 10");

    const mdAttempt = State.updateCellSource(edited, "c-md", "# Changed");
    assert.equal(mdAttempt, edited);
    assert.equal(mdAttempt.cells[0].source, "# Lab 3\n\nHello");
  });

  it("adds temporary student code cells and deletes only deletable cells", () => {
    const state = State.createState(makeConfig());

    const added = State.addCell(state, "c-locked", "print('scratch')", { id: "temp-1" });
    assert.equal(added.cells.length, 4);
    assert.equal(added.cells[2].id, "temp-1");
    assert.equal(added.cells[2].cell_type, "code");
    assert.equal(added.cells[2].editable, true);
    assert.equal(added.cells[2].deletable, true);
    assert.equal(added.cells[2].isTemporary, true);
    assert.equal(added.cells[2].source, "print('scratch')");
    assert.equal(State.hasUnsavedChanges(added), true);

    // Non-deletable cell cannot be deleted.
    const refused = State.deleteCell(added, "c-locked");
    assert.equal(refused, added);
    assert.equal(refused.cells.length, 4);

    // Deletable temporary cell can be deleted.
    const removed = State.deleteCell(added, "temp-1");
    assert.equal(removed.cells.length, 3);
    assert.equal(removed.cells.some((c) => c.id === "temp-1"), false);
  });

  it("resets a single cell and resets the entire notebook to original snapshot", () => {
    let state = State.createState(makeConfig());
    state = State.updateCellSource(state, "c-edit", "y = 42");
    state = State.setCellOutputs(
      state,
      "c-edit",
      [{ output_type: "execute_result", execution_count: 5, data: { "text/plain": "42" }, metadata: {} }],
      5
    );
    state = State.addCell(state, "c-edit", "z = 1", { id: "temp-2" });
    assert.equal(state.cells.length, 4);

    const cellReset = State.resetCell(state, "c-edit");
    assert.equal(cellReset.cells[2].source, "y = x + 1\ny");
    assert.equal(cellReset.cells[2].execution_count, null);
    assert.deepEqual(cellReset.cells[2].outputs, []);
    assert.equal(State.isCellModified(cellReset, "c-edit"), false);
    // Temporary cell stays until full notebook reset or explicit delete.
    assert.equal(cellReset.cells.length, 4);

    const fullReset = State.resetNotebook(state);
    assert.equal(fullReset.cells.length, 3);
    assert.equal(fullReset.cells[2].source, "y = x + 1\ny");
    assert.equal(fullReset.cells[1].outputs.length, 1);
    assert.equal(State.hasUnsavedChanges(fullReset), false);
    assert.equal(fullReset.hasConflict, false);
  });

  it("updates runtime status and cell outputs cleanly for worker integration", () => {
    let state = State.createState(makeConfig());
    state = State.setRuntimeStatus(state, "loading", "Installing numpy");
    assert.equal(state.runtimeStatus, "loading");
    assert.equal(state.runtimeDetail, "Installing numpy");

    state = State.clearCellOutputs(state, "c-locked");
    assert.deepEqual(state.cells[1].outputs, []);
    assert.equal(state.cells[1].execution_count, null);

    state = State.appendCellOutput(state, "c-edit", {
      output_type: "stream",
      name: "stdout",
      text: "hello\n",
    });
    assert.equal(state.cells[2].outputs.length, 1);
    assert.equal(state.cells[2].outputs[0].text, "hello\n");

    state = State.clearAllOutputs(state);
    assert.equal(state.cells[2].outputs.length, 0);
  });

  it("treats execution_count and output changes as unsaved without marking source modified", () => {
    const state = State.createState(makeConfig());
    assert.equal(State.hasUnsavedChanges(state), false);

    const ranWithOutput = State.setCellOutputs(
      state,
      "c-edit",
      [{ output_type: "stream", name: "stdout", text: "hi\n" }],
      1
    );
    assert.equal(State.hasUnsavedChanges(ranWithOutput), true);
    assert.equal(State.isCellModified(ranWithOutput, "c-edit"), false);

    const execCountOnly = State.setCellOutputs(state, "c-edit", [], 2);
    assert.equal(State.hasUnsavedChanges(execCountOnly), true);
    assert.equal(State.isCellModified(execCountOnly, "c-edit"), false);

    const reset = State.resetNotebook(ranWithOutput);
    assert.equal(State.hasUnsavedChanges(reset), false);
    assert.deepEqual(reset.cells[2].outputs, []);
    assert.equal(reset.cells[2].execution_count, null);
  });

  it("reports whether any code cell has outputs or execution count via hasAnyOutputs", () => {
    const empty = State.createState(
      makeConfig({
        cells: [
          { id: "c-md", cell_type: "markdown", source: "# Hi", editable: false, deletable: false, outputs: [] },
          { id: "c-1", cell_type: "code", source: "x = 1", execution_count: null, editable: true, deletable: true, outputs: [] },
        ],
      })
    );
    assert.equal(State.hasAnyOutputs(empty), false);

    const withExecCount = State.setCellOutputs(empty, "c-1", [], 1);
    assert.equal(State.hasAnyOutputs(withExecCount), true);

    const withOutput = State.appendCellOutput(empty, "c-1", {
      output_type: "stream",
      name: "stdout",
      text: "ok\n",
    });
    assert.equal(State.hasAnyOutputs(withOutput), true);

    const cleared = State.clearAllOutputs(withOutput);
    assert.equal(State.hasAnyOutputs(cleared), false);
  });

  it("detects SHA-256 Git sync conflicts without overwriting drafts", () => {
    const state = State.createState(makeConfig({ sourceSha256: "bbb222" }));

    assert.deepEqual(State.detectSyncConflict(state, null), {
      status: "none",
      draft: null,
    });

    const sameState = State.createState(makeConfig({ sourceSha256: "aaa111" }));
    const matchingDraft = State.serializeDraft(
      State.updateCellSource(sameState, "c-edit", "saved"),
      "2026-12-31T00:00:00Z"
    );
    assert.equal(State.detectSyncConflict(sameState, matchingDraft).status, "restore");

    const restored = State.applyDraft(sameState, matchingDraft);
    assert.equal(restored.cells[2].source, "saved");
    assert.equal(restored.hasConflict, false);

    // Mismatched hash => preserve draft, raise conflict, do not overwrite cells yet.
    const conflict = State.detectSyncConflict(state, matchingDraft);
    assert.equal(conflict.status, "conflict");
    const flagged = State.markConflict(state, matchingDraft);
    assert.equal(flagged.hasConflict, true);
    assert.equal(flagged.conflictDraft, matchingDraft);
    assert.equal(flagged.cells[2].source, "y = x + 1\ny");

    // Explicit "Load new version" clears the conflict banner and preserves new server cells.
    const resolved = State.resolveConflictLoadNewVersion(flagged);
    assert.equal(resolved.hasConflict, false);
    assert.equal(resolved.conflictDraft, null);
    assert.equal(resolved.cells[2].source, "y = x + 1\ny");
  });

  it("exports valid nbformat v4 JSON including student edits, temporary cells, and outputs", () => {
    let state = State.createState(makeConfig());
    state = State.updateCellSource(state, "c-edit", "result = 21 * 2\nresult");
    state = State.setCellOutputs(
      state,
      "c-edit",
      [
        {
          output_type: "execute_result",
          execution_count: 3,
          data: { "text/plain": "42" },
          metadata: {},
        },
        {
          output_type: "stream",
          name: "stdout",
          text: "line 1\nline 2\n",
        },
        {
          output_type: "error",
          ename: "ValueError",
          evalue: "bad",
          traceback: ["Traceback..."],
        },
      ],
      3
    );
    state = State.addCell(state, "c-edit", "extra = 1\nextra", { id: "temp-export" });

    const nb = State.exportToNbformat(state);
    assert.equal(nb.nbformat, 4);
    assert.equal(nb.nbformat_minor, 5);
    assert.equal(nb.metadata.kernelspec.language, "python");
    assert.equal(nb.cells.length, 4);

    assert.equal(nb.cells[0].cell_type, "markdown");
    assert.equal(nb.cells[0].metadata.editable, false);
    assert.equal(nb.cells[0].metadata.deletable, false);
    assert.deepEqual(nb.cells[0].source, ["# Lab 3\n", "\n", "Hello"]);
    assert.equal("execution_count" in nb.cells[0], false);
    assert.equal("outputs" in nb.cells[0], false);

    assert.equal(nb.cells[2].id, "c-edit");
    assert.equal(nb.cells[2].execution_count, 3);
    assert.deepEqual(nb.cells[2].source, ["result = 21 * 2\n", "result"]);
    assert.equal(nb.cells[2].outputs.length, 3);
    assert.deepEqual(nb.cells[2].outputs[0].data["text/plain"], ["42"]);
    assert.deepEqual(nb.cells[2].outputs[1].text, ["line 1\n", "line 2\n"]);
    assert.equal(nb.cells[2].outputs[2].ename, "ValueError");

    assert.equal(nb.cells[3].id, "temp-export");
    assert.equal(nb.cells[3].metadata.polymd_temporary, true);

    // Export from conflict draft preserves the student's old draft safely.
    const draftNb = State.exportDraftToNbformat(
      {
        language: "python",
        kernelDisplayName: "Python 3",
      },
      [
        {
          id: "old-1",
          cell_type: "code",
          source: "keep_me = 1",
          execution_count: 1,
          editable: true,
          deletable: true,
          outputs: [],
        },
      ]
    );
    assert.equal(draftNb.nbformat, 4);
    assert.equal(draftNb.cells[0].id, "old-1");
    assert.deepEqual(draftNb.cells[0].source, ["keep_me = 1"]);
  });

  it("serializes drafts with scoped persistence metadata", () => {
    const state = State.createState(makeConfig());
    const edited = State.updateCellSource(state, "c-edit", "a = 1");
    const draft = State.serializeDraft(edited, "2026-12-31T12:00:00.000Z");
    assert.equal(draft.courseSlug, "intro-python");
    assert.equal(draft.sessionId, "s3");
    assert.equal(draft.role, "lab");
    assert.equal(draft.key, "intro-python::s3::lab");
    assert.equal(draft.sourceSha256, "aaa111");
    assert.equal(draft.updatedAt, "2026-12-31T12:00:00.000Z");
    assert.equal(draft.cells.length, 3);
    assert.equal(draft.cells[2].source, "a = 1");
  });
});
