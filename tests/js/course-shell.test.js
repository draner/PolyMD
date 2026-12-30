"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {
  resolveSidebarCollapsed,
  buildStudyStorageKey,
  parseStudyState,
  markSessionVisited,
  toggleSessionCompleted,
  summarizeStudyState,
  resolveNextFocusIndex,
} = require("../../src/polymd/web/static/js/course-shell.js");

test("resolveSidebarCollapsed prioritizes explicit localStorage override over manifest default", () => {
  assert.equal(resolveSidebarCollapsed({ storedValue: null, defaultCollapsed: false }), false);
  assert.equal(resolveSidebarCollapsed({ storedValue: null, defaultCollapsed: true }), true);
  assert.equal(resolveSidebarCollapsed({ storedValue: "true", defaultCollapsed: false }), true);
  assert.equal(resolveSidebarCollapsed({ storedValue: "false", defaultCollapsed: true }), false);
  assert.equal(resolveSidebarCollapsed({ storedValue: "garbage", defaultCollapsed: true }), true);
  assert.equal(resolveSidebarCollapsed({ storedValue: "", defaultCollapsed: false }), false);
});

test("buildStudyStorageKey scopes study state by course_slug", () => {
  assert.equal(buildStudyStorageKey("sys-201"), "polymd-study:sys-201");
  assert.equal(buildStudyStorageKey("algo-fr"), "polymd-study:algo-fr");
});

test("parseStudyState safely handles empty, valid, and corrupt payloads", () => {
  assert.deepEqual(parseStudyState(null), { visited: [], completed: [] });
  assert.deepEqual(parseStudyState(""), { visited: [], completed: [] });
  assert.deepEqual(parseStudyState("{not json"), { visited: [], completed: [] });
  assert.deepEqual(parseStudyState("[]"), { visited: [], completed: [] });
  assert.deepEqual(
    parseStudyState(JSON.stringify({ visited: ["s1", "s1", 42, ""], completed: ["s1", "s2"] })),
    { visited: ["s1"], completed: ["s1", "s2"] }
  );
  assert.deepEqual(
    parseStudyState(JSON.stringify({ visited: "oops", completed: null })),
    { visited: [], completed: [] }
  );
});

test("markSessionVisited is idempotent and does not mutate input state", () => {
  const initial = { visited: ["s1"], completed: [] };
  const next = markSessionVisited(initial, "s2");
  assert.deepEqual(initial, { visited: ["s1"], completed: [] });
  assert.deepEqual(next, { visited: ["s1", "s2"], completed: [] });

  const again = markSessionVisited(next, "s2");
  assert.deepEqual(again, { visited: ["s1", "s2"], completed: [] });
  assert.deepEqual(markSessionVisited(next, ""), { visited: ["s1", "s2"], completed: [] });
});

test("toggleSessionCompleted marks visited on completion and preserves visited on uncheck", () => {
  const s0 = { visited: [], completed: [] };
  const s1 = toggleSessionCompleted(s0, "s1");
  assert.deepEqual(s0, { visited: [], completed: [] });
  assert.deepEqual(s1, { visited: ["s1"], completed: ["s1"] });

  const s2 = toggleSessionCompleted(s1, "s1");
  assert.deepEqual(s2, { visited: ["s1"], completed: [] });
});

test("summarizeStudyState counts only sessions belonging to the current manifest", () => {
  const state = {
    visited: ["s1", "s2", "removed-session"],
    completed: ["s1", "archived-session"],
  };
  assert.deepEqual(summarizeStudyState(state, ["s1", "s2", "s3"]), {
    visitedCount: 2,
    completedCount: 1,
    totalCount: 3,
  });
  assert.deepEqual(summarizeStudyState(state, []), {
    visitedCount: 0,
    completedCount: 0,
    totalCount: 0,
  });
});

test("resolveNextFocusIndex wraps Tab and Shift+Tab within drawer boundaries", () => {
  assert.equal(resolveNextFocusIndex(0, 0, false), -1);
  assert.equal(resolveNextFocusIndex(2, 3, false), 0);
  assert.equal(resolveNextFocusIndex(0, 3, true), 2);
  assert.equal(resolveNextFocusIndex(-1, 3, false), 0);
  assert.equal(resolveNextFocusIndex(-1, 3, true), 2);
  assert.equal(resolveNextFocusIndex(0, 3, false), -1);
  assert.equal(resolveNextFocusIndex(1, 3, true), -1);
});
