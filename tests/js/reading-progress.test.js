"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {
  calculateReadingProgress,
  selectActiveTocHeading,
} = require("../../src/polymd/web/static/js/reading-progress.js");

test("calculateReadingProgress reports 0 at top, 50 mid-article, and 100 at bottom", () => {
  const base = {
    articleTop: 0,
    articleHeight: 2000,
    viewportHeight: 800,
    documentHeight: 2000,
  };

  assert.equal(calculateReadingProgress({ ...base, scrollY: 0 }), 0);
  assert.equal(calculateReadingProgress({ ...base, scrollY: 600 }), 50);
  assert.equal(calculateReadingProgress({ ...base, scrollY: 1200 }), 100);
});

test("calculateReadingProgress snaps cleanly to 100 within bottom tolerancePx", () => {
  const base = {
    articleTop: 100,
    articleHeight: 1000,
    viewportHeight: 800,
    documentHeight: 1100,
  };

  // maxScroll is 300, article end scroll is 300, span is 200 (100 -> 300)
  // Without snap: 298 -> 198/200 = 99%, 296 -> 196/200 = 98%
  assert.equal(calculateReadingProgress({ ...base, scrollY: 298 }), 100);
  assert.equal(calculateReadingProgress({ ...base, scrollY: 296, tolerancePx: 4 }), 100);
  assert.equal(calculateReadingProgress({ ...base, scrollY: 296, tolerancePx: 2 }), 98);
});

test("calculateReadingProgress returns 100 immediately when article fits in viewport or page cannot scroll", () => {
  assert.equal(
    calculateReadingProgress({
      articleTop: 120,
      articleHeight: 400,
      scrollY: 0,
      viewportHeight: 800,
      documentHeight: 600,
    }),
    100
  );

  // Even when a footer makes the document slightly scrollable, a fully visible article is 100%
  assert.equal(
    calculateReadingProgress({
      articleTop: 120,
      articleHeight: 500,
      scrollY: 0,
      viewportHeight: 800,
      documentHeight: 1100,
    }),
    100
  );

  // No scrollable distance at all
  assert.equal(
    calculateReadingProgress({
      articleTop: 0,
      articleHeight: 800,
      scrollY: 0,
      viewportHeight: 800,
      documentHeight: 800,
    }),
    100
  );
});

test("calculateReadingProgress handles short article extending slightly past fold and viewport resize", () => {
  // Article fits inside viewport height (600 <= 800) but starts at 250 so bottom 50px is below fold
  const shortBelowFold = {
    articleTop: 250,
    articleHeight: 600,
    viewportHeight: 800,
    documentHeight: 1000,
  };
  assert.equal(calculateReadingProgress({ ...shortBelowFold, scrollY: 0 }), 0);
  assert.equal(calculateReadingProgress({ ...shortBelowFold, scrollY: 25 }), 50);
  assert.equal(calculateReadingProgress({ ...shortBelowFold, scrollY: 50 }), 100);

  // Resizing a viewport taller changes mid-article progress and can reach 100%
  const tallDoc = {
    articleTop: 100,
    articleHeight: 1400,
    scrollY: 400,
    documentHeight: 1600,
  };
  assert.equal(calculateReadingProgress({ ...tallDoc, viewportHeight: 600 }), 38);
  assert.equal(calculateReadingProgress({ ...tallDoc, viewportHeight: 1000 }), 75);
  assert.equal(calculateReadingProgress({ ...tallDoc, viewportHeight: 1200 }), 100);
});

test("selectActiveTocHeading picks last heading at or above referenceY", () => {
  const headings = [
    { id: "intro", top: 150 },
    { id: "setup", top: 600 },
    { id: "lab", top: 1200 },
    { id: "summary", top: 1850 },
  ];

  assert.equal(selectActiveTocHeading(headings, { referenceY: 100, atBottom: false }), "intro");
  assert.equal(selectActiveTocHeading(headings, { referenceY: 150, atBottom: false }), "intro");
  assert.equal(selectActiveTocHeading(headings, { referenceY: 599, atBottom: false }), "intro");
  assert.equal(selectActiveTocHeading(headings, { referenceY: 600, atBottom: false }), "setup");
  assert.equal(selectActiveTocHeading(headings, { referenceY: 1500, atBottom: false }), "lab");
  assert.equal(selectActiveTocHeading(headings, { referenceY: 1900, atBottom: false }), "summary");
});

test("selectActiveTocHeading activates final heading when atBottom is true and returns null when empty", () => {
  const headings = [
    { id: "intro", top: 150 },
    { id: "setup", top: 600 },
    { id: "summary", top: 1850 },
  ];

  // Even if referenceY is still above the last heading, bottom of page activates it
  assert.equal(selectActiveTocHeading(headings, { referenceY: 700, atBottom: true }), "summary");
  assert.equal(selectActiveTocHeading([], { referenceY: 0, atBottom: false }), null);
  assert.equal(selectActiveTocHeading([], { referenceY: 500, atBottom: true }), null);
});
