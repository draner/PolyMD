"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

const {
  foldText,
  tokenizeQuery,
  buildHighlightSegments,
  resolvePaletteNextIndex,
  sanitizeResultUrl,
  resolveFocusTrapIndex,
  flattenGroupedResults,
  isShortcutTrigger,
} = require("../../src/polymd/web/static/js/course-search.js");

const {
  parseResourcesUrlState,
  buildResourcesUrlSearch,
  resolveActiveTabKey,
  resolveSelectedItemId,
  resolveMobilePaneState,
} = require("../../src/polymd/web/static/js/resources-explorer.js");

test("foldText and tokenizeQuery perform accent-folded normalization", () => {
  assert.equal(foldText("  Réseau &   Sécurité  "), "reseau & securite");
  assert.equal(foldText(""), "");
  assert.deepEqual(tokenizeQuery("  Réseau   TCP  "), ["reseau", "tcp"]);
  assert.deepEqual(tokenizeQuery("   "), []);
});

test("buildHighlightSegments matches accents safely without emitting HTML", () => {
  const segs = buildHighlightSegments("Architecture Réseau TCP/IP <script>", "reseau <script>");
  assert.deepEqual(segs, [
    { text: "Architecture ", match: false },
    { text: "Réseau", match: true },
    { text: " TCP/IP ", match: false },
    { text: "<script>", match: true },
  ]);

  assert.deepEqual(buildHighlightSegments("Plain text", ""), [
    { text: "Plain text", match: false },
  ]);
  assert.deepEqual(buildHighlightSegments("", "tcp"), []);
});

test("resolvePaletteNextIndex handles ArrowDown, ArrowUp, Home, and End", () => {
  assert.equal(resolvePaletteNextIndex(-1, 0, "ArrowDown"), -1);
  assert.equal(resolvePaletteNextIndex(-1, 3, "ArrowDown"), 0);
  assert.equal(resolvePaletteNextIndex(0, 3, "ArrowDown"), 1);
  assert.equal(resolvePaletteNextIndex(2, 3, "ArrowDown"), 0);
  assert.equal(resolvePaletteNextIndex(-1, 3, "ArrowUp"), 2);
  assert.equal(resolvePaletteNextIndex(0, 3, "ArrowUp"), 2);
  assert.equal(resolvePaletteNextIndex(2, 3, "ArrowUp"), 1);
  assert.equal(resolvePaletteNextIndex(1, 3, "Home"), 0);
  assert.equal(resolvePaletteNextIndex(0, 3, "End"), 2);
  assert.equal(resolvePaletteNextIndex(1, 3, "Escape"), 1);
});

test("sanitizeResultUrl allows only safe same-origin relative paths", () => {
  assert.equal(sanitizeResultUrl("/c/demo/session/s1?tab=lab"), "/c/demo/session/s1?tab=lab");
  assert.equal(sanitizeResultUrl("/c/demo/resources?tab=coll-refs&item=REF-1"), "/c/demo/resources?tab=coll-refs&item=REF-1");
  assert.equal(sanitizeResultUrl("javascript:alert(1)"), null);
  assert.equal(sanitizeResultUrl("https://evil.example/c/demo"), null);
  assert.equal(sanitizeResultUrl("//evil.example/path"), null);
  assert.equal(sanitizeResultUrl("relative/path"), null);
  assert.equal(sanitizeResultUrl(""), null);
});

test("resolveFocusTrapIndex wraps Tab and Shift+Tab inside palette dialog", () => {
  assert.equal(resolveFocusTrapIndex(0, 0, false), -1);
  assert.equal(resolveFocusTrapIndex(2, 3, false), 0);
  assert.equal(resolveFocusTrapIndex(0, 3, true), 2);
  assert.equal(resolveFocusTrapIndex(-1, 3, false), 0);
  assert.equal(resolveFocusTrapIndex(-1, 3, true), 2);
  assert.equal(resolveFocusTrapIndex(1, 3, false), -1);
  assert.equal(resolveFocusTrapIndex(1, 3, true), -1);
});

test("flattenGroupedResults preserves group order and filters unsafe URLs", () => {
  const flat = flattenGroupedResults([
    {
      key: "sessions",
      label: "Sessions",
      items: [
        { title: "S1", url: "/c/demo/session/s1?tab=lesson" },
        { title: "Bad", url: "javascript:alert(1)" },
      ],
    },
    {
      key: "collections",
      label: "Collections",
      items: [{ title: "Ref", url: "/c/demo/resources?tab=coll-r&item=A" }],
    },
  ]);
  assert.equal(flat.length, 2);
  assert.equal(flat[0].groupKey, "sessions");
  assert.equal(flat[1].groupKey, "collections");
});

test("isShortcutTrigger detects Ctrl+K and Cmd+K without colliding combos", () => {
  assert.equal(isShortcutTrigger({ key: "k", ctrlKey: true, metaKey: false, altKey: false, shiftKey: false }), true);
  assert.equal(isShortcutTrigger({ key: "K", ctrlKey: false, metaKey: true, altKey: false, shiftKey: false }), true);
  assert.equal(isShortcutTrigger({ key: "k", ctrlKey: true, metaKey: false, altKey: true, shiftKey: false }), false);
  assert.equal(isShortcutTrigger({ key: "k", ctrlKey: true, metaKey: false, altKey: false, shiftKey: true }), false);
  assert.equal(isShortcutTrigger({ key: "k", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false }), false);
  assert.equal(isShortcutTrigger({ key: "p", ctrlKey: true, metaKey: false, altKey: false, shiftKey: false }), false);
});

test("parseResourcesUrlState and buildResourcesUrlSearch sync tab and item cleanly", () => {
  assert.deepEqual(parseResourcesUrlState("?tab=coll-refs&item=REF-01"), {
    tab: "coll-refs",
    item: "REF-01",
  });
  assert.deepEqual(parseResourcesUrlState(""), { tab: "", item: "" });

  assert.equal(
    buildResourcesUrlSearch("?foo=1&tab=page-a", { tab: "coll-refs", item: "REF-02" }),
    "?foo=1&tab=coll-refs&item=REF-02"
  );
  assert.equal(
    buildResourcesUrlSearch("?tab=coll-refs&item=REF-02", { tab: "page-a", item: "" }),
    "?tab=page-a"
  );
  assert.equal(
    buildResourcesUrlSearch("?tab=page-a&item=REF-02", { tab: "", item: "" }),
    ""
  );
});

test("resolveActiveTabKey, resolveSelectedItemId, and resolveMobilePaneState handle fallbacks", () => {
  assert.equal(resolveActiveTabKey("coll-refs", ["page-a", "coll-refs"]), "coll-refs");
  assert.equal(resolveActiveTabKey("missing", ["page-a", "coll-refs"]), "page-a");
  assert.equal(resolveActiveTabKey("", []), "");

  assert.equal(resolveSelectedItemId("REF-02", ["REF-01", "REF-02"]), "REF-02");
  assert.equal(resolveSelectedItemId("UNKNOWN", ["REF-01", "REF-02"]), "REF-01");
  assert.equal(resolveSelectedItemId("REF-01", []), "");

  assert.equal(resolveMobilePaneState(true, true), "detail");
  assert.equal(resolveMobilePaneState(false, true), "master");
  assert.equal(resolveMobilePaneState(false, false), "split");
});
