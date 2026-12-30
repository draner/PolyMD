"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {
  foldText,
  filterCatalogItems,
  formatCatalogCount,
  resolveNextPasswordState,
} = require("../../src/polymd/web/static/js/topbar.js");

test("foldText strips diacritics, lowercases, and trims whitespace", () => {
  assert.equal(foldText("  Systèmes d'Exploitation — Épreuve  "), "systemes d'exploitation — epreuve");
  assert.equal(foldText("Algèbre Linéaire"), "algebre lineaire");
  assert.equal(foldText(""), "");
});

test("filterCatalogItems performs accent-folded multi-token matching", () => {
  const items = [
    { searchText: "SYS-201 Systèmes d'exploitation Unix C" },
    { searchText: "ML-301 Apprentissage automatique Python" },
    { searchText: "NET-104 Réseaux informatiques TCP IP" },
    { searchText: "DB-202 Bases de données SQL PostgreSQL" },
  ];

  assert.deepEqual(
    filterCatalogItems(items, "").map((x) => x.visible),
    [true, true, true, true]
  );
  assert.deepEqual(
    filterCatalogItems(items, "systemes unix").map((x) => x.visible),
    [true, false, false, false]
  );
  assert.deepEqual(
    filterCatalogItems(items, "reseaux").map((x) => x.visible),
    [false, false, true, false]
  );
  assert.deepEqual(
    filterCatalogItems(items, "postgresql sql").map((x) => x.visible),
    [false, false, false, true]
  );
  assert.deepEqual(
    filterCatalogItems(items, "quantum").map((x) => x.visible),
    [false, false, false, false]
  );
});

test("formatCatalogCount handles singular, zero, and plural templates", () => {
  const labels = {
    zero: "No courses",
    one: "1 course available",
    many: "{count} courses available",
  };
  assert.equal(formatCatalogCount(0, labels), "No courses");
  assert.equal(formatCatalogCount(1, labels), "1 course available");
  assert.equal(formatCatalogCount(5, labels), "5 courses available");
});

test("resolveNextPasswordState toggles input type, aria-pressed, and accessible label", () => {
  const labels = { show: "Show password", hide: "Hide password" };

  assert.deepEqual(resolveNextPasswordState("password", labels), {
    type: "text",
    pressed: "true",
    label: "Hide password",
    icon: "eye-off",
  });

  assert.deepEqual(resolveNextPasswordState("text", labels), {
    type: "password",
    pressed: "false",
    label: "Show password",
    icon: "eye",
  });
});
