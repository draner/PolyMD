"use strict";

const assert = require("node:assert/strict");
const { describe, it } = require("node:test");

const ui = require("../../src/polymd/web/static/js/assessments-ui.js");

const SAMPLE_VIEWS = ["rubric", "peer_review", "final_exam", "reports"];
const SAMPLE_TEAMS = ["team-alpha", "team-beta", "team-gamma"];

describe("assessments-ui URL deep-linking state", () => {
  it("defaults to the first configured view and overview team when query is empty", () => {
    assert.deepEqual(
      ui.resolveAssessmentState({
        search: "",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      { view: "rubric", team: "overview" }
    );
  });

  it("honors explicit valid ?view= query parameter", () => {
    assert.deepEqual(
      ui.resolveAssessmentState({
        search: "?view=final_exam",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      { view: "final_exam", team: "overview" }
    );
  });

  it("honors ?view=reports&team=<id> deep-link", () => {
    assert.deepEqual(
      ui.resolveAssessmentState({
        search: "?view=reports&team=team-beta",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      { view: "reports", team: "team-beta" }
    );
  });

  it("implicitly opens reports tab when ?team=<id> is valid without ?view=", () => {
    assert.deepEqual(
      ui.resolveAssessmentState({
        search: "?team=team-gamma",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      { view: "reports", team: "team-gamma" }
    );
  });

  it("falls back safely on invalid view or unknown team id", () => {
    assert.deepEqual(
      ui.resolveAssessmentState({
        search: "?view=nope",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      { view: "rubric", team: "overview" }
    );
    assert.deepEqual(
      ui.resolveAssessmentState({
        search: "?view=reports&team=does-not-exist",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      { view: "reports", team: "overview" }
    );
    assert.deepEqual(
      ui.resolveAssessmentState({
        search: "?view=rubric&team=team-alpha",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      { view: "rubric", team: "overview" }
    );
  });

  it("builds normalized query strings while preserving unrelated params", () => {
    assert.equal(
      ui.buildAssessmentSearch({
        currentSearch: "?ref=share",
        view: "reports",
        team: "team-beta",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      "?ref=share&view=reports&team=team-beta"
    );

    // Strips team param when switching back to overview or another tab.
    assert.equal(
      ui.buildAssessmentSearch({
        currentSearch: "?view=reports&team=team-beta",
        view: "reports",
        team: "overview",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      "?view=reports"
    );
    assert.equal(
      ui.buildAssessmentSearch({
        currentSearch: "?view=reports&team=team-beta",
        view: "peer_review",
        team: "team-beta",
        availableViews: SAMPLE_VIEWS,
        validTeamIds: SAMPLE_TEAMS,
      }),
      "?view=peer_review"
    );
  });

  it("handles empty availableViews safely", () => {
    assert.deepEqual(
      ui.resolveAssessmentState({
        search: "?view=reports&team=team-alpha",
        availableViews: [],
        validTeamIds: [],
      }),
      { view: "", team: "overview" }
    );
  });
});

describe("assessments-ui Cohort Report sorting", () => {
  const ROWS = [
    { id: "team-gamma", rank: 3, name: "Équipe Gamma", score: 14, bonus: 0 },
    { id: "team-alpha", rank: 1, name: "Team Alpha", score: 18, bonus: 1 },
    { id: "team-beta", rank: 1, name: "team beta", score: 18, bonus: 2 },
    { id: "team-delta", rank: 4, name: "Alpha Delta", score: 12.5, bonus: 0.5 },
  ];

  it("selects intuitive default directions and toggles on repeat click", () => {
    assert.deepEqual(ui.nextSortDirection("rank", "ascending", "rank"), {
      column: "rank",
      direction: "descending",
    });
    assert.deepEqual(ui.nextSortDirection("rank", "descending", "rank"), {
      column: "rank",
      direction: "ascending",
    });
    assert.deepEqual(ui.nextSortDirection("rank", "ascending", "name"), {
      column: "name",
      direction: "ascending",
    });
    assert.deepEqual(ui.nextSortDirection("rank", "ascending", "score"), {
      column: "score",
      direction: "descending",
    });
    assert.deepEqual(ui.nextSortDirection("score", "descending", "bonus"), {
      column: "bonus",
      direction: "descending",
    });
    assert.deepEqual(ui.nextSortDirection("bonus", "descending", "bonus"), {
      column: "bonus",
      direction: "ascending",
    });
  });

  it("sorts by rank numerically without mutating input", () => {
    const originalIds = ROWS.map((r) => r.id);
    const asc = ui.sortCohortRows(ROWS, "rank", "ascending");
    assert.deepEqual(
      asc.map((r) => r.id),
      ["team-alpha", "team-beta", "team-gamma", "team-delta"]
    );
    const desc = ui.sortCohortRows(ROWS, "rank", "descending");
    assert.deepEqual(
      desc.map((r) => r.id),
      ["team-delta", "team-gamma", "team-alpha", "team-beta"]
    );
    assert.deepEqual(
      ROWS.map((r) => r.id),
      originalIds
    );
  });

  it("sorts by team name case-insensitively and accent-insensitively", () => {
    const asc = ui.sortCohortRows(ROWS, "name", "ascending");
    assert.deepEqual(
      asc.map((r) => r.id),
      ["team-delta", "team-gamma", "team-alpha", "team-beta"]
    );
    const desc = ui.sortCohortRows(ROWS, "name", "descending");
    assert.deepEqual(
      desc.map((r) => r.id),
      ["team-beta", "team-alpha", "team-gamma", "team-delta"]
    );
  });

  it("sorts by score and bonus numerically with deterministic tie-breaking", () => {
    const scoreDesc = ui.sortCohortRows(ROWS, "score", "descending");
    assert.deepEqual(
      scoreDesc.map((r) => r.id),
      ["team-alpha", "team-beta", "team-gamma", "team-delta"]
    );
    const scoreAsc = ui.sortCohortRows(ROWS, "score", "ascending");
    assert.deepEqual(
      scoreAsc.map((r) => r.id),
      ["team-delta", "team-gamma", "team-alpha", "team-beta"]
    );
    const bonusDesc = ui.sortCohortRows(ROWS, "bonus", "descending");
    assert.deepEqual(
      bonusDesc.map((r) => r.id),
      ["team-beta", "team-alpha", "team-delta", "team-gamma"]
    );
    const bonusAsc = ui.sortCohortRows(ROWS, "bonus", "ascending");
    assert.deepEqual(
      bonusAsc.map((r) => r.id),
      ["team-gamma", "team-delta", "team-alpha", "team-beta"]
    );
  });

  it("resolves adjacent teams for Previous/Next navigation", () => {
    assert.deepEqual(ui.resolveAdjacentTeams(SAMPLE_TEAMS, "team-alpha"), {
      prevId: null,
      nextId: "team-beta",
      index: 0,
      total: 3,
    });
    assert.deepEqual(ui.resolveAdjacentTeams(SAMPLE_TEAMS, "team-beta"), {
      prevId: "team-alpha",
      nextId: "team-gamma",
      index: 1,
      total: 3,
    });
    assert.deepEqual(ui.resolveAdjacentTeams(SAMPLE_TEAMS, "team-gamma"), {
      prevId: "team-beta",
      nextId: null,
      index: 2,
      total: 3,
    });
    assert.deepEqual(ui.resolveAdjacentTeams(["only"], "only"), {
      prevId: null,
      nextId: null,
      index: 0,
      total: 1,
    });
    assert.deepEqual(ui.resolveAdjacentTeams(SAMPLE_TEAMS, "unknown"), {
      prevId: null,
      nextId: null,
      index: -1,
      total: 3,
    });
  });
});
