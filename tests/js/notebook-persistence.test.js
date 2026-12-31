"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");

const Persistence = require("../../src/polymd/web/static/js/notebook-persistence.js");

describe("notebook-persistence adapter", () => {
  it("builds stable keys scoped by (course_slug, session_id, notebook_role)", () => {
    assert.equal(
      Persistence.makeDraftKey("python-101", "s3", "lab"),
      "python-101::s3::lab"
    );
    assert.equal(
      Persistence.makeDraftKey("python-101", "s3", "solution"),
      "python-101::s3::solution"
    );
  });

  it("saves, loads, isolates, and deletes drafts via an injectable store", async () => {
    const store = Persistence.createMemoryStore();
    const adapter = Persistence.createDraftPersistence({
      store,
      now: () => "2026-12-31T10:00:00.000Z",
    });

    assert.equal(adapter.available, true);
    assert.equal(await adapter.loadDraft("c1", "s3", "lab"), null);

    const saved = await adapter.saveDraft({
      courseSlug: "c1",
      sessionId: "s3",
      role: "lab",
      sourceSha256: "hash-a",
      cells: [{ id: "c1", cell_type: "code", source: "x = 1", outputs: [] }],
    });
    assert.equal(saved.ok, true);
    assert.equal(saved.key, "c1::s3::lab");

    // Different course/session/role are isolated.
    assert.equal(await adapter.loadDraft("c1", "s3", "solution"), null);
    assert.equal(await adapter.loadDraft("c2", "s3", "lab"), null);
    assert.equal(await adapter.loadDraft("c1", "s4", "lab"), null);

    const loaded = await adapter.loadDraft("c1", "s3", "lab");
    assert.equal(loaded.key, "c1::s3::lab");
    assert.equal(loaded.sourceSha256, "hash-a");
    assert.equal(loaded.updatedAt, "2026-12-31T10:00:00.000Z");
    assert.equal(loaded.cells[0].source, "x = 1");

    const deleted = await adapter.deleteDraft("c1", "s3", "lab");
    assert.equal(deleted.ok, true);
    assert.equal(await adapter.loadDraft("c1", "s3", "lab"), null);
  });

  it("falls back gracefully when IndexedDB is unavailable or throws", async () => {
    const noIdb = Persistence.createDraftPersistence({ indexedDB: null });
    assert.equal(noIdb.available, false);
    assert.equal(await noIdb.loadDraft("c1", "s3", "lab"), null);
    const saveRes = await noIdb.saveDraft({
      courseSlug: "c1",
      sessionId: "s3",
      role: "lab",
      sourceSha256: "h",
      cells: [],
    });
    assert.equal(saveRes.ok, false);
    assert.equal(saveRes.reason, "unavailable");

    const failingStore = {
      async get() {
        throw new Error("QuotaExceededError");
      },
      async put() {
        throw new Error("QuotaExceededError");
      },
      async delete() {
        throw new Error("SecurityError");
      },
    };
    const degraded = Persistence.createDraftPersistence({ store: failingStore });
    assert.equal(await degraded.loadDraft("c1", "s3", "lab"), null);
    const failedSave = await degraded.saveDraft({
      courseSlug: "c1",
      sessionId: "s3",
      role: "lab",
      sourceSha256: "h",
      cells: [],
    });
    assert.equal(failedSave.ok, false);
    assert.equal(failedSave.reason, "error");
    const failedDelete = await degraded.deleteDraft("c1", "s3", "lab");
    assert.equal(failedDelete.ok, false);
  });

  it("ignores malformed persisted records safely", async () => {
    const store = Persistence.createMemoryStore();
    await store.put({ key: "c1::s3::lab", sourceSha256: 123, cells: "oops" });
    const adapter = Persistence.createDraftPersistence({ store });
    assert.equal(await adapter.loadDraft("c1", "s3", "lab"), null);
  });
});
