(function (root, factory) {
  "use strict";
  const api = factory(root);
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.PolyMDNotebookPersistence = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  const DB_NAME = "polymd-notebooks";
  const DB_VERSION = 1;
  const STORE_NAME = "drafts";

  function makeDraftKey(courseSlug, sessionId, role) {
    return (
      String(courseSlug || "") +
      "::" +
      String(sessionId || "") +
      "::" +
      String(role || "lab")
    );
  }

  function createMemoryStore() {
    const map = new Map();
    return {
      async get(key) {
        if (!map.has(key)) {
          return null;
        }
        return JSON.parse(JSON.stringify(map.get(key)));
      },
      async put(record) {
        map.set(record.key, JSON.parse(JSON.stringify(record)));
      },
      async delete(key) {
        map.delete(key);
      },
    };
  }

  function createIndexedDbStore(idbFactory) {
    let dbPromise = null;

    function openDb() {
      if (dbPromise) {
        return dbPromise;
      }
      dbPromise = new Promise((resolve, reject) => {
        let req;
        try {
          req = idbFactory.open(DB_NAME, DB_VERSION);
        } catch (err) {
          dbPromise = null;
          reject(err);
          return;
        }
        req.onupgradeneeded = function (event) {
          const db = event.target.result;
          if (!db.objectStoreNames.contains(STORE_NAME)) {
            db.createObjectStore(STORE_NAME, { keyPath: "key" });
          }
        };
        req.onsuccess = function (event) {
          resolve(event.target.result);
        };
        req.onerror = function (event) {
          dbPromise = null;
          reject(event.target.error || new Error("IndexedDB open failed"));
        };
      });
      return dbPromise;
    }

    return {
      async get(key) {
        const db = await openDb();
        return new Promise((resolve, reject) => {
          const tx = db.transaction(STORE_NAME, "readonly");
          const store = tx.objectStore(STORE_NAME);
          const req = store.get(key);
          req.onsuccess = function () {
            resolve(req.result || null);
          };
          req.onerror = function (event) {
            reject(event.target.error || new Error("IndexedDB get failed"));
          };
        });
      },
      async put(record) {
        const db = await openDb();
        return new Promise((resolve, reject) => {
          const tx = db.transaction(STORE_NAME, "readwrite");
          const store = tx.objectStore(STORE_NAME);
          const req = store.put(record);
          req.onsuccess = function () {
            resolve();
          };
          req.onerror = function (event) {
            reject(event.target.error || new Error("IndexedDB put failed"));
          };
        });
      },
      async delete(key) {
        const db = await openDb();
        return new Promise((resolve, reject) => {
          const tx = db.transaction(STORE_NAME, "readwrite");
          const store = tx.objectStore(STORE_NAME);
          const req = store.delete(key);
          req.onsuccess = function () {
            resolve();
          };
          req.onerror = function (event) {
            reject(event.target.error || new Error("IndexedDB delete failed"));
          };
        });
      },
    };
  }

  function isValidDraftRecord(record) {
    return (
      Boolean(record) &&
      typeof record === "object" &&
      typeof record.key === "string" &&
      typeof record.sourceSha256 === "string" &&
      Array.isArray(record.cells)
    );
  }

  function createDraftPersistence(options) {
    const opts = options || {};
    const nowFn =
      typeof opts.now === "function"
        ? opts.now
        : () => new Date().toISOString();

    let store = null;
    if (opts.store) {
      store = opts.store;
    } else {
      const idb =
        "indexedDB" in opts
          ? opts.indexedDB
          : root && root.indexedDB
            ? root.indexedDB
            : null;
      if (idb && typeof idb.open === "function") {
        store = createIndexedDbStore(idb);
      }
    }

    const available = store !== null;

    async function loadDraft(courseSlug, sessionId, role) {
      if (!available) {
        return null;
      }
      const key = makeDraftKey(courseSlug, sessionId, role);
      try {
        const record = await store.get(key);
        return isValidDraftRecord(record) ? record : null;
      } catch (_err) {
        return null;
      }
    }

    async function saveDraft(draft) {
      if (!available) {
        return { ok: false, reason: "unavailable" };
      }
      if (!draft || typeof draft !== "object") {
        return { ok: false, reason: "invalid" };
      }
      const key =
        typeof draft.key === "string" && draft.key
          ? draft.key
          : makeDraftKey(draft.courseSlug, draft.sessionId, draft.role);
      const record = {
        key,
        courseSlug: String(draft.courseSlug || ""),
        sessionId: String(draft.sessionId || ""),
        role: String(draft.role || "lab"),
        sourceSha256: String(draft.sourceSha256 || ""),
        updatedAt: typeof draft.updatedAt === "string" ? draft.updatedAt : nowFn(),
        cells: Array.isArray(draft.cells) ? draft.cells : [],
      };
      try {
        await store.put(record);
        return { ok: true, key, updatedAt: record.updatedAt };
      } catch (err) {
        return { ok: false, reason: "error", error: err };
      }
    }

    async function deleteDraft(courseSlug, sessionId, role) {
      if (!available) {
        return { ok: false, reason: "unavailable" };
      }
      const key = makeDraftKey(courseSlug, sessionId, role);
      try {
        await store.delete(key);
        return { ok: true, key };
      } catch (err) {
        return { ok: false, reason: "error", error: err };
      }
    }

    return {
      available,
      makeKey: makeDraftKey,
      loadDraft,
      saveDraft,
      deleteDraft,
    };
  }

  return {
    DB_NAME,
    DB_VERSION,
    STORE_NAME,
    makeDraftKey,
    createMemoryStore,
    createIndexedDbStore,
    createDraftPersistence,
  };
});
