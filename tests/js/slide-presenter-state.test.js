"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");

const stateModule = require("../../src/polymd/web/static/js/slide-presenter-state.js");

describe("PolyMDSlidePresenterState", () => {
  it("clamps slide indices strictly within deck bounds", () => {
    assert.equal(stateModule.clampSlideIndex(-3, 5), 0);
    assert.equal(stateModule.clampSlideIndex(0, 5), 0);
    assert.equal(stateModule.clampSlideIndex(2, 5), 2);
    assert.equal(stateModule.clampSlideIndex(9, 5), 4);
    assert.equal(stateModule.clampSlideIndex(3, 0), 0);
    assert.equal(stateModule.clampSlideIndex(Number.NaN, 4), 0);
  });

  it("computes next and previous slide indices without wrapping", () => {
    assert.equal(stateModule.nextSlideIndex(0, 3), 1);
    assert.equal(stateModule.nextSlideIndex(2, 3), 2);
    assert.equal(stateModule.prevSlideIndex(2, 3), 1);
    assert.equal(stateModule.prevSlideIndex(0, 3), 0);
    assert.equal(stateModule.nextSlideIndex(0, 0), 0);
    assert.equal(stateModule.prevSlideIndex(0, 0), 0);
  });

  it("maps keyboard events to navigation and stage actions while ignoring form fields and chords", () => {
    assert.equal(stateModule.parseSlideKeyAction({ key: "ArrowRight" }), "next");
    assert.equal(stateModule.parseSlideKeyAction({ key: "ArrowDown" }), "next");
    assert.equal(stateModule.parseSlideKeyAction({ key: "PageDown" }), "next");
    assert.equal(stateModule.parseSlideKeyAction({ key: " " }), "next");
    assert.equal(stateModule.parseSlideKeyAction({ key: "ArrowLeft" }), "prev");
    assert.equal(stateModule.parseSlideKeyAction({ key: "ArrowUp" }), "prev");
    assert.equal(stateModule.parseSlideKeyAction({ key: "PageUp" }), "prev");
    assert.equal(stateModule.parseSlideKeyAction({ key: "Home" }), "first");
    assert.equal(stateModule.parseSlideKeyAction({ key: "End" }), "last");
    assert.equal(stateModule.parseSlideKeyAction({ key: "f" }), "fullscreen");
    assert.equal(stateModule.parseSlideKeyAction({ key: "F" }), "fullscreen");
    assert.equal(stateModule.parseSlideKeyAction({ key: "Escape" }), "escape");

    assert.equal(stateModule.parseSlideKeyAction({ key: "ArrowRight", targetTagName: "INPUT" }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: " ", targetTagName: "TEXTAREA" }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "ArrowDown", targetTagName: "SELECT" }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "f", ctrlKey: true }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "f", metaKey: true }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "ArrowRight", altKey: true }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "x" }), null);
  });

  it("parses deck aspect ratio strings with a 16:9 default", () => {
    assert.deepEqual(stateModule.detectAspectRatio("16:9"), {
      width: 16,
      height: 9,
      cssRatio: "16 / 9",
    });
    assert.deepEqual(stateModule.detectAspectRatio("4:3"), {
      width: 4,
      height: 3,
      cssRatio: "4 / 3",
    });
    assert.deepEqual(stateModule.detectAspectRatio("16:10"), {
      width: 16,
      height: 10,
      cssRatio: "16 / 10",
    });
    assert.deepEqual(stateModule.detectAspectRatio(""), {
      width: 16,
      height: 9,
      cssRatio: "16 / 9",
    });
    assert.deepEqual(stateModule.detectAspectRatio("invalid"), {
      width: 16,
      height: 9,
      cssRatio: "16 / 9",
    });
  });

  it("formats slide counters and normalizes overview metadata items", () => {
    assert.equal(stateModule.formatSlideCounter(0, 5), "1 / 5");
    assert.equal(stateModule.formatSlideCounter(9, 5), "5 / 5");
    assert.equal(stateModule.formatSlideCounter(0, 0), "0 / 0");

    const items = stateModule.buildSlideOverviewItems(
      [
        { index: 0, title: "  Intro  ", note: "Welcome note" },
        { index: 1, title: "", note: "" },
      ],
      "Slide"
    );
    assert.deepEqual(items, [
      { index: 0, number: 1, title: "Intro", note: "Welcome note" },
      { index: 1, number: 2, title: "Slide 2", note: "" },
    ]);
  });

  it("transitions presenter state cleanly and enforces pinning and overview HUD visibility", () => {
    let state = stateModule.createPresenterState({ total: 4 });
    assert.equal(state.index, 0);
    assert.equal(state.total, 4);
    assert.equal(state.hudVisible, true);
    assert.equal(state.hudPinned, false);
    assert.equal(state.overviewOpen, false);
    assert.equal(state.isFullscreen, false);

    state = stateModule.stepSlide(state, 1);
    assert.equal(state.index, 1);
    state = stateModule.goToSlide(state, 99);
    assert.equal(state.index, 3);

    // Unpinned and overview closed -> HUD can hide.
    state = stateModule.setHudVisible(state, false);
    assert.equal(state.hudVisible, false);

    // Pinning keeps HUD visible and blocks hiding.
    state = stateModule.toggleHudPinned(state);
    assert.equal(state.hudPinned, true);
    assert.equal(state.hudVisible, true);
    state = stateModule.setHudVisible(state, false);
    assert.equal(state.hudVisible, true);

    // Unpinning allows hiding again unless overview is open.
    state = stateModule.toggleHudPinned(state);
    assert.equal(state.hudPinned, false);
    state = stateModule.setOverviewOpen(state, true);
    assert.equal(state.overviewOpen, true);
    assert.equal(state.hudVisible, true);
    state = stateModule.setHudVisible(state, false);
    assert.equal(state.hudVisible, true);

    // Closing overview + setting fullscreen updates state cleanly.
    state = stateModule.setOverviewOpen(state, false);
    state = stateModule.setFullscreen(state, true);
    assert.equal(state.isFullscreen, true);
    state = stateModule.setHudVisible(state, false);
    assert.equal(state.hudVisible, false);
  });
});
