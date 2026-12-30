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
    assert.equal(stateModule.parseSlideKeyAction({ key: " ", shiftKey: true }), "prev");
    assert.equal(stateModule.parseSlideKeyAction({ key: "Spacebar" }), "next");
    assert.equal(stateModule.parseSlideKeyAction({ key: "Spacebar", shiftKey: true }), "prev");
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

  it("normalizes and denormalizes pointer coordinates strictly within [0, 1]", () => {
    const rect = { left: 100, top: 50, width: 800, height: 450 };
    assert.deepEqual(stateModule.normalizePoint(500, 275, rect), { x: 0.5, y: 0.5 });
    assert.deepEqual(stateModule.normalizePoint(20, -10, rect), { x: 0, y: 0 });
    assert.deepEqual(stateModule.normalizePoint(1200, 900, rect), { x: 1, y: 1 });
    assert.deepEqual(stateModule.normalizePoint(50, 50, { left: 0, top: 0, width: 0, height: 0 }), { x: 0, y: 0 });

    assert.deepEqual(stateModule.denormalizePoint({ x: 0.25, y: 0.5 }, { width: 1600, height: 900 }), {
      x: 400,
      y: 450,
    });
    assert.deepEqual(stateModule.denormalizePoint({ x: 1.5, y: -0.2 }, { width: 800, height: 400 }), {
      x: 800,
      y: 0,
    });
  });

  it("stores normalized ink strokes per slide in memory and ignores non-ink tools like laser", () => {
    let store = stateModule.createAnnotationState();
    assert.deepEqual(stateModule.getSlideStrokes(store, 0), []);

    store = stateModule.addStroke(store, 0, {
      tool: "pen",
      color: "#ef4444",
      width: 4,
      points: [
        { x: -0.1, y: 0.2 },
        { x: 0.5, y: 1.4 },
      ],
    });
    store = stateModule.addStroke(store, 2, {
      tool: "highlighter",
      color: "#f59e0b",
      width: 8,
      points: [
        { x: 0.1, y: 0.1 },
        { x: 0.6, y: 0.1 },
      ],
    });
    // Non-ink tools MUST never be persisted as strokes.
    const afterLaser = stateModule.addStroke(store, 0, {
      tool: "laser",
      color: "#ef4444",
      width: 4,
      points: [{ x: 0.4, y: 0.4 }],
    });
    assert.equal(afterLaser, store);
    assert.equal(stateModule.addStroke(store, 0, { tool: "cursor", points: [{ x: 0.2, y: 0.2 }] }), store);
    assert.equal(stateModule.addStroke(store, 0, { tool: "pen", points: [] }), store);

    const slide0 = stateModule.getSlideStrokes(store, 0);
    const slide1 = stateModule.getSlideStrokes(store, 1);
    const slide2 = stateModule.getSlideStrokes(store, 2);
    assert.equal(slide0.length, 1);
    assert.deepEqual(slide0[0].points, [
      { x: 0, y: 0.2 },
      { x: 0.5, y: 1 },
    ]);
    assert.equal(slide1.length, 0);
    assert.equal(slide2.length, 1);
    assert.equal(slide2[0].tool, "highlighter");
  });

  it("supports per-slide undo/redo, clearSlide vs clearAll, and clears redo when new stroke is drawn", () => {
    let store = stateModule.createAnnotationState();
    assert.equal(stateModule.canUndo(store, 0), false);
    assert.equal(stateModule.canRedo(store, 0), false);

    store = stateModule.addStroke(store, 0, {
      tool: "pen",
      color: "#ef4444",
      width: 4,
      points: [{ x: 0.1, y: 0.1 }, { x: 0.3, y: 0.3 }],
    });
    store = stateModule.addStroke(store, 0, {
      tool: "arrow",
      color: "#2563eb",
      width: 4,
      points: [{ x: 0.2, y: 0.8 }, { x: 0.7, y: 0.2 }],
    });
    store = stateModule.addStroke(store, 1, {
      tool: "pen",
      color: "#16a34a",
      width: 2,
      points: [{ x: 0.5, y: 0.5 }],
    });

    assert.equal(stateModule.canUndo(store, 0), true);
    assert.equal(stateModule.canRedo(store, 0), false);

    store = stateModule.undoStroke(store, 0);
    assert.equal(stateModule.getSlideStrokes(store, 0).length, 1);
    assert.equal(stateModule.getSlideStrokes(store, 1).length, 1);
    assert.equal(stateModule.canRedo(store, 0), true);

    store = stateModule.redoStroke(store, 0);
    assert.equal(stateModule.getSlideStrokes(store, 0).length, 2);
    assert.equal(stateModule.canRedo(store, 0), false);

    // Undo then draw a new stroke invalidates redo branch on that slide only.
    store = stateModule.undoStroke(store, 0);
    store = stateModule.addStroke(store, 0, {
      tool: "pen",
      color: "#ffffff",
      width: 2,
      points: [{ x: 0.8, y: 0.8 }],
    });
    assert.equal(stateModule.canRedo(store, 0), false);

    // Clear slide removes only target slide strokes, and is undoable / redoable.
    store = stateModule.clearSlide(store, 0);
    assert.equal(stateModule.getSlideStrokes(store, 0).length, 0);
    assert.equal(stateModule.getSlideStrokes(store, 1).length, 1);
    assert.equal(stateModule.canUndo(store, 0), true);

    store = stateModule.undoStroke(store, 0);
    assert.equal(stateModule.getSlideStrokes(store, 0).length, 2);
    assert.equal(stateModule.canRedo(store, 0), true);

    store = stateModule.redoStroke(store, 0);
    assert.equal(stateModule.getSlideStrokes(store, 0).length, 0);

    // Clearing an already-empty slide is a no-op and does not pollute undo history.
    const emptyCleared = stateModule.clearSlide(stateModule.createAnnotationState(), 0);
    assert.equal(stateModule.canUndo(emptyCleared, 0), false);

    // Clear all removes strokes across every slide.
    store = stateModule.clearAll(store);
    assert.equal(stateModule.getSlideStrokes(store, 0).length, 0);
    assert.equal(stateModule.getSlideStrokes(store, 1).length, 0);
    assert.equal(stateModule.canUndo(store, 1), false);
    assert.equal(stateModule.canRedo(store, 0), false);
  });

  it("hit-tests and erases only intersected vector strokes on the active slide", () => {
    let store = stateModule.createAnnotationState();
    store = stateModule.addStroke(store, 0, {
      tool: "pen",
      color: "#ef4444",
      width: 4,
      points: [{ x: 0.1, y: 0.2 }, { x: 0.5, y: 0.2 }],
    });
    store = stateModule.addStroke(store, 0, {
      tool: "arrow",
      color: "#2563eb",
      width: 4,
      points: [{ x: 0.2, y: 0.8 }, { x: 0.8, y: 0.8 }],
    });

    const penStroke = stateModule.getSlideStrokes(store, 0)[0];
    assert.equal(stateModule.hitTestStroke(penStroke, { x: 0.3, y: 0.21 }, 0.025), true);
    assert.equal(stateModule.hitTestStroke(penStroke, { x: 0.3, y: 0.6 }, 0.025), false);

    const miss = stateModule.eraseStrokesAt(store, 0, { x: 0.9, y: 0.1 }, 0.025);
    assert.equal(miss.removedCount, 0);
    assert.equal(stateModule.getSlideStrokes(miss.annotations, 0).length, 2);

    const hit = stateModule.eraseStrokesAt(store, 0, { x: 0.3, y: 0.205 }, 0.025);
    assert.equal(hit.removedCount, 1);
    const remaining = stateModule.getSlideStrokes(hit.annotations, 0);
    assert.equal(remaining.length, 1);
    assert.equal(remaining[0].tool, "arrow");

    // Erasing strokes is undoable and redoable via slide snapshots.
    const undone = stateModule.undoStroke(hit.annotations, 0);
    assert.equal(stateModule.getSlideStrokes(undone, 0).length, 2);
    assert.equal(stateModule.canRedo(undone, 0), true);
    const redone = stateModule.redoStroke(undone, 0);
    assert.equal(stateModule.getSlideStrokes(redone, 0).length, 1);
    assert.equal(stateModule.getSlideStrokes(redone, 0)[0].tool, "arrow");
  });

  it("exposes sanitizeCurtainMode consistently for curtain normalization", () => {
    assert.equal(stateModule.sanitizeCurtainMode("black"), "black");
    assert.equal(stateModule.sanitizeCurtainMode("white"), "white");
    assert.equal(stateModule.sanitizeCurtainMode("none"), "none");
    assert.equal(stateModule.sanitizeCurtainMode("purple"), "none");
    assert.equal(stateModule.sanitizeCurtainMode(null), "none");
    assert.equal(stateModule.sanitizeCurtainMode(undefined), "none");
  });

  it("toggles and restores blackout/whiteout curtains cleanly", () => {
    assert.equal(stateModule.toggleCurtain("none", "black"), "black");
    assert.equal(stateModule.toggleCurtain("black", "black"), "none");
    assert.equal(stateModule.toggleCurtain("black", "white"), "white");
    assert.equal(stateModule.toggleCurtain("white", "white"), "none");
    assert.equal(stateModule.toggleCurtain("white", "black"), "black");
    assert.equal(stateModule.toggleCurtain("none", "invalid"), "none");

    let state = stateModule.createPresenterState({ total: 3 });
    assert.equal(state.curtain, "none");
    state = stateModule.toggleStateCurtain(state, "black");
    assert.equal(state.curtain, "black");
    state = stateModule.toggleStateCurtain(state, "black");
    assert.equal(state.curtain, "none");
    state = stateModule.setCurtain(state, "white");
    assert.equal(state.curtain, "white");
    state = stateModule.clearCurtain(state);
    assert.equal(state.curtain, "none");
  });

  it("tracks elapsed classroom timer across start/pause/resume/reset and formats MM:SS or HH:MM:SS", () => {
    let timer = stateModule.createTimerState();
    assert.equal(timer.running, false);
    assert.equal(stateModule.getElapsedMs(timer, 1000), 0);
    assert.equal(stateModule.formatElapsed(0), "00:00");
    assert.equal(stateModule.formatElapsed(59_900), "00:59");
    assert.equal(stateModule.formatElapsed(305_000), "05:05");
    assert.equal(stateModule.formatElapsed(3_600_000), "01:00:00");
    assert.equal(stateModule.formatElapsed(3_725_000), "01:02:05");
    assert.equal(stateModule.formatElapsed(-500), "00:00");

    // Start at t=1000ms
    timer = stateModule.toggleTimer(timer, 1000);
    assert.equal(timer.running, true);
    assert.equal(stateModule.getElapsedMs(timer, 4500), 3500);

    // Pause at t=6000ms (accumulates 5000ms)
    timer = stateModule.toggleTimer(timer, 6000);
    assert.equal(timer.running, false);
    assert.equal(stateModule.getElapsedMs(timer, 20000), 5000);

    // Resume at t=20000ms, check at t=22500ms -> 7500ms
    timer = stateModule.toggleTimer(timer, 20000);
    assert.equal(timer.running, true);
    assert.equal(stateModule.getElapsedMs(timer, 22500), 7500);

    // Reset clears accumulated time and stops running
    timer = stateModule.resetTimer();
    assert.equal(timer.running, false);
    assert.equal(stateModule.getElapsedMs(timer, 99999), 0);
  });

  it("maps classroom tool keyboard shortcuts and undo/redo chords while keeping form fields ignored", () => {
    assert.equal(stateModule.parseSlideKeyAction({ key: "l" }), "laser");
    assert.equal(stateModule.parseSlideKeyAction({ key: "L" }), "laser");
    assert.equal(stateModule.parseSlideKeyAction({ key: "b" }), "blackout");
    assert.equal(stateModule.parseSlideKeyAction({ key: "B" }), "blackout");
    assert.equal(stateModule.parseSlideKeyAction({ key: "w" }), "whiteout");
    assert.equal(stateModule.parseSlideKeyAction({ key: "W" }), "whiteout");
    assert.equal(stateModule.parseSlideKeyAction({ key: "c" }), "clear_slide");
    assert.equal(stateModule.parseSlideKeyAction({ key: "C" }), "clear_slide");
    assert.equal(stateModule.parseSlideKeyAction({ key: "?" }), "shortcuts");
    assert.equal(stateModule.parseSlideKeyAction({ key: "z", ctrlKey: true }), "undo");
    assert.equal(stateModule.parseSlideKeyAction({ key: "z", metaKey: true }), "undo");
    assert.equal(stateModule.parseSlideKeyAction({ key: "Z", ctrlKey: true, shiftKey: true }), "redo");
    assert.equal(stateModule.parseSlideKeyAction({ key: "z", metaKey: true, shiftKey: true }), "redo");
    assert.equal(stateModule.parseSlideKeyAction({ key: "y", ctrlKey: true }), "redo");
    assert.equal(stateModule.parseSlideKeyAction({ key: "z", ctrlKey: true, altKey: true }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "z", ctrlKey: true, targetTagName: "INPUT" }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "b", targetTagName: "TEXTAREA" }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "?", targetTagName: "INPUT" }), null);
  });

  it("keeps HUD visible when an annotation tool or shortcuts dialog is active and enforces popover mutual exclusion", () => {
    let state = stateModule.createPresenterState({ total: 4 });
    assert.equal(state.activeTool, "cursor");
    assert.equal(state.shortcutsOpen, false);
    assert.equal(state.strokeColor, stateModule.DEFAULT_COLORS[0]);
    assert.equal(state.strokeWidth, stateModule.DEFAULT_STROKE_WIDTHS[1]);

    // Selecting pen keeps HUD visible even when unpinned.
    state = stateModule.setActiveTool(state, "pen");
    assert.equal(state.activeTool, "pen");
    assert.equal(state.hudVisible, true);
    state = stateModule.setHudVisible(state, false);
    assert.equal(state.hudVisible, true);

    // Unknown tool falls back to cursor.
    state = stateModule.setActiveTool(state, "spraypaint");
    assert.equal(state.activeTool, "cursor");
    state = stateModule.setHudVisible(state, false);
    assert.equal(state.hudVisible, false);

    // Opening shortcuts keeps HUD visible and closes overview; vice versa.
    state = stateModule.setOverviewOpen(state, true);
    assert.equal(state.overviewOpen, true);
    state = stateModule.setShortcutsOpen(state, true);
    assert.equal(state.shortcutsOpen, true);
    assert.equal(state.overviewOpen, false);
    assert.equal(state.hudVisible, true);
    state = stateModule.setHudVisible(state, false);
    assert.equal(state.hudVisible, true);

    state = stateModule.setOverviewOpen(state, true);
    assert.equal(state.overviewOpen, true);
    assert.equal(state.shortcutsOpen, false);

    // Swatch and width setters sanitize invalid input.
    state = stateModule.setStrokeColor(state, "#2563eb");
    assert.equal(state.strokeColor, "#2563eb");
    state = stateModule.setStrokeColor(state, "");
    assert.equal(state.strokeColor, "#2563eb");

    state = stateModule.setStrokeWidth(state, 8);
    assert.equal(state.strokeWidth, 8);
    state = stateModule.setStrokeWidth(state, -4);
    assert.equal(state.strokeWidth, 8);
  });

  it("builds deterministic course- and session-scoped BroadcastChannel names", () => {
    assert.equal(
      stateModule.buildPresenterChannelName("demo-course", "s1"),
      "polymd:slides:demo-course:s1"
    );
    assert.notEqual(
      stateModule.buildPresenterChannelName("course-a", "s1"),
      stateModule.buildPresenterChannelName("course-b", "s1")
    );
    assert.notEqual(
      stateModule.buildPresenterChannelName("demo-course", "s1"),
      stateModule.buildPresenterChannelName("demo-course", "s2")
    );
    assert.equal(
      stateModule.buildPresenterChannelName("my course/1", "s 2"),
      "polymd:slides:my%20course%2F1:s%202"
    );
    assert.equal(
      stateModule.buildPresenterChannelName("", "  "),
      "polymd:slides:default:default"
    );
  });

  it("creates, normalizes, and filters BroadcastChannel sync messages safely", () => {
    assert.deepEqual(
      stateModule.SYNC_MESSAGE_TYPES,
      ["hello", "state", "navigate", "curtain", "timer"]
    );

    const stateMsg = stateModule.createSyncMessage(
      "state",
      {
        index: 9,
        total: 4,
        curtain: "black",
        timer: { running: true, elapsedMs: 5000, startedAtMs: 123456 },
      },
      "win-stage"
    );
    assert.equal(stateMsg.version, stateModule.SYNC_PROTOCOL_VERSION);
    assert.equal(stateMsg.type, "state");
    assert.equal(stateMsg.senderId, "win-stage");
    assert.equal(stateMsg.payload.index, 3);
    assert.equal(stateMsg.payload.total, 4);
    assert.equal(stateMsg.payload.curtain, "black");
    assert.deepEqual(stateMsg.payload.timer, {
      running: true,
      elapsedMs: 5000,
      startedAtMs: 123456,
    });

    // Self-echo filtering
    assert.equal(stateModule.shouldIgnoreSyncMessage(stateMsg, "win-stage"), true);
    assert.equal(stateModule.shouldIgnoreSyncMessage(stateMsg, "win-presenter"), false);
    assert.equal(stateModule.shouldIgnoreSyncMessage(null, "win-presenter"), true);

    // Navigate clamping & normalization
    const nav = stateModule.normalizeSyncMessage({
      version: stateModule.SYNC_PROTOCOL_VERSION,
      type: "navigate",
      senderId: "win-presenter",
      payload: { index: -2, total: 5 },
    });
    assert.deepEqual(nav.payload, { index: 0, total: 5 });

    const navNoTotal = stateModule.normalizeSyncMessage({
      version: stateModule.SYNC_PROTOCOL_VERSION,
      type: "navigate",
      senderId: "win-presenter",
      payload: { index: 2.9 },
    });
    assert.deepEqual(navNoTotal.payload, { index: 2 });

    // Curtain sanitization
    const curtainBad = stateModule.normalizeSyncMessage({
      version: stateModule.SYNC_PROTOCOL_VERSION,
      type: "curtain",
      senderId: "win-presenter",
      payload: { curtain: "purple" },
    });
    assert.deepEqual(curtainBad.payload, { curtain: "none" });

    // Timer sanitization (running without startedAtMs becomes paused)
    const timerMsg = stateModule.normalizeSyncMessage({
      version: stateModule.SYNC_PROTOCOL_VERSION,
      type: "timer",
      senderId: "win-presenter",
      payload: { running: true, elapsedMs: -100, startedAtMs: null },
    });
    assert.deepEqual(timerMsg.payload, {
      running: false,
      elapsedMs: 0,
      startedAtMs: null,
    });

    // Hello message carries empty payload
    const hello = stateModule.createSyncMessage("hello", {}, "win-presenter");
    assert.deepEqual(hello.payload, {});

    // Malformed messages rejected safely
    assert.equal(stateModule.normalizeSyncMessage(null), null);
    assert.equal(stateModule.normalizeSyncMessage("state"), null);
    assert.equal(stateModule.normalizeSyncMessage({ version: 99, type: "hello", senderId: "a" }), null);
    assert.equal(stateModule.normalizeSyncMessage({ version: stateModule.SYNC_PROTOCOL_VERSION, type: "unknown", senderId: "a" }), null);
    assert.equal(stateModule.normalizeSyncMessage({ version: stateModule.SYNC_PROTOCOL_VERSION, type: "hello", senderId: "" }), null);
    assert.equal(stateModule.createSyncMessage("unknown", {}, "a"), null);
    assert.equal(stateModule.createSyncMessage("hello", {}, "  "), null);
  });

  it("clamps speaker notes font-size scale steps, formats wall clock, and maps P shortcut", () => {
    assert.equal(stateModule.DEFAULT_NOTES_SCALE, 100);
    assert.equal(stateModule.MIN_NOTES_SCALE, 75);
    assert.equal(stateModule.MAX_NOTES_SCALE, 200);
    assert.equal(stateModule.NOTES_SCALE_STEP, 25);

    assert.equal(stateModule.clampNotesFontScale(50), 75);
    assert.equal(stateModule.clampNotesFontScale(240), 200);
    assert.equal(stateModule.clampNotesFontScale(118), 125);
    assert.equal(stateModule.clampNotesFontScale(Number.NaN), 100);

    assert.equal(stateModule.stepNotesFontScale(100, 1), 125);
    assert.equal(stateModule.stepNotesFontScale(100, -1), 75);
    assert.equal(stateModule.stepNotesFontScale(75, -1), 75);
    assert.equal(stateModule.stepNotesFontScale(200, 1), 200);

    assert.equal(stateModule.formatWallClock(new Date(2026, 0, 1, 9, 5, 7)), "09:05:07");
    assert.equal(stateModule.formatWallClock(new Date(2026, 0, 1, 23, 59, 0)), "23:59:00");
    assert.equal(stateModule.formatWallClock(null), "--:--:--");

    assert.equal(stateModule.parseSlideKeyAction({ key: "p" }), "presenter_window");
    assert.equal(stateModule.parseSlideKeyAction({ key: "P" }), "presenter_window");
    assert.equal(stateModule.parseSlideKeyAction({ key: "p", targetTagName: "INPUT" }), null);
    assert.equal(stateModule.parseSlideKeyAction({ key: "p", ctrlKey: true }), null);
  });
});
