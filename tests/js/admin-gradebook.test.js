"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");

const adminCourse = require("../../src/polymd/web/static/js/admin-course.js");

test("parseAdminUrlState parses valid section, tab, and aggregation params", () => {
  assert.deepEqual(
    adminCourse.parseAdminUrlState("?section=analytics&tab=gradebook&aggregation=latest"),
    {
      section: "analytics",
      tab: "gradebook",
      aggregation: "latest",
    }
  );
  assert.deepEqual(adminCourse.parseAdminUrlState("?section=sync"), {
    section: "sync",
    tab: "quiz",
    aggregation: "best",
  });
  // Explicit tab without section implies analytics section.
  assert.deepEqual(adminCourse.parseAdminUrlState("?tab=submissions"), {
    section: "analytics",
    tab: "submissions",
    aggregation: "best",
  });
  // Unknown values fall back safely.
  assert.deepEqual(
    adminCourse.parseAdminUrlState("?section=bogus&tab=unknown&aggregation=median"),
    {
      section: "drip",
      tab: "quiz",
      aggregation: "best",
    }
  );
});

test("buildAdminUrl preserves unrelated query parameters and updates section/tab/aggregation", () => {
  const url = adminCourse.buildAdminUrl(
    "https://polymd.local/c/demo/admin?section=drip&aggregation=best&foo=bar",
    { section: "analytics", tab: "gradebook" }
  );
  const parsed = new URL(url);
  assert.equal(parsed.pathname, "/c/demo/admin");
  assert.equal(parsed.searchParams.get("section"), "analytics");
  assert.equal(parsed.searchParams.get("tab"), "gradebook");
  assert.equal(parsed.searchParams.get("aggregation"), "best");
  assert.equal(parsed.searchParams.get("foo"), "bar");

  // Leaving analytics clears tab parameter only when requested.
  const dripUrl = adminCourse.buildAdminUrl(url, { section: "drip", tab: null });
  const parsedDrip = new URL(dripUrl);
  assert.equal(parsedDrip.searchParams.get("section"), "drip");
  assert.equal(parsedDrip.searchParams.has("tab"), false);
  assert.equal(parsedDrip.searchParams.get("aggregation"), "best");
});

test("nextSortState uses intuitive initial direction and toggles on repeat click", () => {
  assert.deepEqual(adminCourse.nextSortState("student", "asc", "student"), {
    key: "student",
    dir: "desc",
  });
  assert.deepEqual(adminCourse.nextSortState("student", "desc", "student"), {
    key: "student",
    dir: "asc",
  });
  assert.deepEqual(adminCourse.nextSortState("student", "asc", "avg_attempted_pct"), {
    key: "avg_attempted_pct",
    dir: "desc",
  });
  assert.deepEqual(
    adminCourse.nextSortState("avg_attempted_pct", "desc", "avg_attempted_pct"),
    {
      key: "avg_attempted_pct",
      dir: "asc",
    }
  );
  assert.deepEqual(adminCourse.nextSortState("avg_all_pct", "desc", "student"), {
    key: "student",
    dir: "asc",
  });
});

test("sortGradebookRows sorts strings with accent folding and places nulls last", () => {
  const rows = [
    {
      student_name: "Élodie Martin",
      student_key: "elodie martin",
      completed: 2,
      avg_attempted_pct: 90,
      avg_all_pct: 90,
      cohort_report_score: null,
      scores: {
        s1: { score: 2, total: 2, percentage: 100 },
        s2: { score: 1.6, total: 2, percentage: 80 },
      },
    },
    {
      student_name: "Alice Dupont",
      student_key: "alice dupont",
      completed: 1,
      avg_attempted_pct: 50,
      avg_all_pct: 25,
      cohort_report_score: 18,
      scores: {
        s1: { score: 1, total: 2, percentage: 50 },
      },
    },
    {
      student_name: "Bruno Moreau",
      student_key: "bruno moreau",
      completed: 0,
      avg_attempted_pct: null,
      avg_all_pct: 0,
      cohort_report_score: 14,
      scores: {},
    },
  ];

  // String sort ascending (accent-folded)
  const byNameAsc = adminCourse.sortGradebookRows(rows, "student", "asc");
  assert.deepEqual(
    byNameAsc.map((r) => r.student_key),
    ["alice dupont", "bruno moreau", "elodie martin"]
  );
  // Input array must not be mutated.
  assert.equal(rows[0].student_key, "elodie martin");

  // Nullable numeric sort descending (nulls MUST stay last in both directions!)
  const byAvgDesc = adminCourse.sortGradebookRows(rows, "avg_attempted_pct", "desc");
  assert.deepEqual(
    byAvgDesc.map((r) => r.student_key),
    ["elodie martin", "alice dupont", "bruno moreau"]
  );

  const byAvgAsc = adminCourse.sortGradebookRows(rows, "avg_attempted_pct", "asc");
  assert.deepEqual(
    byAvgAsc.map((r) => r.student_key),
    ["alice dupont", "elodie martin", "bruno moreau"]
  );

  // Per-quiz score column sort (nulls last)
  const byS1Desc = adminCourse.sortGradebookRows(rows, "quiz:s1", "desc");
  assert.deepEqual(
    byS1Desc.map((r) => r.student_key),
    ["elodie martin", "alice dupont", "bruno moreau"]
  );

  // Cohort report score sort ascending (nulls last)
  const byCohortAsc = adminCourse.sortGradebookRows(rows, "cohort_report_score", "asc");
  assert.deepEqual(
    byCohortAsc.map((r) => r.student_key),
    ["bruno moreau", "alice dupont", "elodie martin"]
  );

  // Completed count sort descending
  const byCompletedDesc = adminCourse.sortGradebookRows(rows, "completed", "desc");
  assert.deepEqual(
    byCompletedDesc.map((r) => r.student_key),
    ["elodie martin", "alice dupont", "bruno moreau"]
  );
});
