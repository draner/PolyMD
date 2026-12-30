(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.PolyMDSlidePresenterState = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const IGNORED_TAGS = new Set(["INPUT", "TEXTAREA", "SELECT"]);
  const RATIO_PATTERN = /^(\d{1,2})\s*[:/]\s*(\d{1,2})$/;
  const TOOL_NAMES = Object.freeze(["cursor", "pen", "highlighter", "arrow", "eraser", "laser"]);
  const INK_TOOLS = new Set(["pen", "highlighter", "arrow"]);
  const DEFAULT_COLORS = Object.freeze(["#ef4444", "#2563eb", "#16a34a", "#f59e0b", "#ffffff", "#18181b"]);
  const DEFAULT_STROKE_WIDTHS = Object.freeze([2, 4, 8]);
  const CURTAIN_MODES = Object.freeze(["none", "black", "white"]);
  const SYNC_PROTOCOL_VERSION = 1;
  const SYNC_MESSAGE_TYPES = Object.freeze(["hello", "state", "navigate", "curtain", "timer"]);
  const SYNC_MESSAGE_TYPE_SET = new Set(SYNC_MESSAGE_TYPES);
  const DEFAULT_NOTES_SCALE = 100;
  const MIN_NOTES_SCALE = 75;
  const MAX_NOTES_SCALE = 200;
  const NOTES_SCALE_STEP = 25;

  function sanitizeCurtainMode(mode) {
    return mode === "black" || mode === "white" ? mode : "none";
  }

  function toggleCurtain(current, target) {
    if (target !== "black" && target !== "white") {
      return sanitizeCurtainMode(current);
    }
    return current === target ? "none" : target;
  }

  function createTimerState(initial) {
    const opts = initial || {};
    const running = Boolean(opts.running);
    const elapsedMs = Number.isFinite(opts.elapsedMs) && opts.elapsedMs > 0 ? opts.elapsedMs : 0;
    const startedAtMs = running && Number.isFinite(opts.startedAtMs) ? opts.startedAtMs : null;
    return {
      running: running && startedAtMs !== null,
      elapsedMs: elapsedMs,
      startedAtMs: running && startedAtMs !== null ? startedAtMs : null,
    };
  }

  function getElapsedMs(timer, nowMs) {
    const t = timer || createTimerState();
    const base = Number.isFinite(t.elapsedMs) && t.elapsedMs > 0 ? t.elapsedMs : 0;
    if (!t.running || !Number.isFinite(t.startedAtMs)) {
      return base;
    }
    const now = Number.isFinite(nowMs) ? nowMs : t.startedAtMs;
    return base + Math.max(0, now - t.startedAtMs);
  }

  function toggleTimer(timer, nowMs) {
    const t = timer || createTimerState();
    const now = Number.isFinite(nowMs) ? nowMs : 0;
    if (t.running) {
      return {
        running: false,
        elapsedMs: getElapsedMs(t, now),
        startedAtMs: null,
      };
    }
    return {
      running: true,
      elapsedMs: Number.isFinite(t.elapsedMs) && t.elapsedMs > 0 ? t.elapsedMs : 0,
      startedAtMs: now,
    };
  }

  function resetTimer() {
    return {
      running: false,
      elapsedMs: 0,
      startedAtMs: null,
    };
  }

  function pad2(value) {
    return value < 10 ? `0${value}` : String(value);
  }

  function formatElapsed(elapsedMs) {
    const safeMs = Number.isFinite(elapsedMs) && elapsedMs > 0 ? elapsedMs : 0;
    const totalSeconds = Math.floor(safeMs / 1000);
    const hours = Math.floor(totalSeconds / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);
    const seconds = totalSeconds % 60;
    if (hours > 0) {
      return `${pad2(hours)}:${pad2(minutes)}:${pad2(seconds)}`;
    }
    return `${pad2(minutes)}:${pad2(seconds)}`;
  }

  function clampUnit(value) {
    if (!Number.isFinite(value)) {
      return 0;
    }
    if (value < 0) {
      return 0;
    }
    if (value > 1) {
      return 1;
    }
    return value;
  }

  function normalizeSlideKey(slideIndex) {
    if (!Number.isFinite(slideIndex) || slideIndex < 0) {
      return 0;
    }
    return Math.floor(slideIndex);
  }

  function normalizePoint(clientX, clientY, rect) {
    if (!rect || !Number.isFinite(rect.width) || !Number.isFinite(rect.height) || rect.width <= 0 || rect.height <= 0) {
      return { x: 0, y: 0 };
    }
    const left = Number.isFinite(rect.left) ? rect.left : 0;
    const top = Number.isFinite(rect.top) ? rect.top : 0;
    return {
      x: clampUnit((clientX - left) / rect.width),
      y: clampUnit((clientY - top) / rect.height),
    };
  }

  function denormalizePoint(point, rect) {
    if (!point || !rect || !Number.isFinite(rect.width) || !Number.isFinite(rect.height) || rect.width <= 0 || rect.height <= 0) {
      return { x: 0, y: 0 };
    }
    return {
      x: clampUnit(point.x) * rect.width,
      y: clampUnit(point.y) * rect.height,
    };
  }

  function createAnnotationState() {
    return {
      nextId: 1,
      strokesBySlide: {},
      undoBySlide: {},
      redoBySlide: {},
    };
  }

  function getSlideStrokes(annotations, slideIndex) {
    if (!annotations || !annotations.strokesBySlide) {
      return [];
    }
    const key = normalizeSlideKey(slideIndex);
    const list = annotations.strokesBySlide[key];
    return Array.isArray(list) ? list.slice() : [];
  }

  function pushSlideSnapshot(store, key, previousStrokes, nextStrokes) {
    const nextStrokesBySlide = Object.assign({}, store.strokesBySlide);
    if (nextStrokes.length > 0) {
      nextStrokesBySlide[key] = nextStrokes;
    } else {
      delete nextStrokesBySlide[key];
    }
    const nextUndoBySlide = Object.assign({}, store.undoBySlide);
    const undoStack = Array.isArray(nextUndoBySlide[key]) ? nextUndoBySlide[key].slice() : [];
    undoStack.push(previousStrokes.slice());
    nextUndoBySlide[key] = undoStack;
    const nextRedoBySlide = Object.assign({}, store.redoBySlide);
    nextRedoBySlide[key] = [];
    return {
      strokesBySlide: nextStrokesBySlide,
      undoBySlide: nextUndoBySlide,
      redoBySlide: nextRedoBySlide,
    };
  }

  function addStroke(annotations, slideIndex, stroke) {
    const store = annotations || createAnnotationState();
    if (!stroke || !INK_TOOLS.has(stroke.tool) || !Array.isArray(stroke.points) || stroke.points.length === 0) {
      return store;
    }
    const normalizedPoints = stroke.points
      .filter(function (pt) {
        return pt && Number.isFinite(pt.x) && Number.isFinite(pt.y);
      })
      .map(function (pt) {
        return { x: clampUnit(pt.x), y: clampUnit(pt.y) };
      });
    if (normalizedPoints.length === 0) {
      return store;
    }
    const key = normalizeSlideKey(slideIndex);
    const currentId = Number.isFinite(store.nextId) && store.nextId > 0 ? Math.floor(store.nextId) : 1;
    const width = Number.isFinite(stroke.width) && stroke.width > 0 ? stroke.width : DEFAULT_STROKE_WIDTHS[1];
    const color = typeof stroke.color === "string" && stroke.color.trim() ? stroke.color.trim() : DEFAULT_COLORS[0];
    const entry = {
      id: stroke.id != null ? stroke.id : currentId,
      tool: stroke.tool,
      color: color,
      width: width,
      points: normalizedPoints,
    };
    const existing = Array.isArray(store.strokesBySlide[key]) ? store.strokesBySlide[key] : [];
    const nextExisting = existing.slice();
    nextExisting.push(entry);
    const updated = pushSlideSnapshot(store, key, existing, nextExisting);
    return {
      nextId: currentId + 1,
      strokesBySlide: updated.strokesBySlide,
      undoBySlide: updated.undoBySlide,
      redoBySlide: updated.redoBySlide,
    };
  }

  function canUndo(annotations, slideIndex) {
    if (!annotations) {
      return false;
    }
    const key = normalizeSlideKey(slideIndex);
    const undoStack = annotations.undoBySlide && annotations.undoBySlide[key];
    return Array.isArray(undoStack) && undoStack.length > 0;
  }

  function canRedo(annotations, slideIndex) {
    if (!annotations || !annotations.redoBySlide) {
      return false;
    }
    const key = normalizeSlideKey(slideIndex);
    const redo = annotations.redoBySlide[key];
    return Array.isArray(redo) && redo.length > 0;
  }

  function undoStroke(annotations, slideIndex) {
    const store = annotations || createAnnotationState();
    const key = normalizeSlideKey(slideIndex);
    const undoStack = store.undoBySlide && Array.isArray(store.undoBySlide[key])
      ? store.undoBySlide[key]
      : [];
    if (undoStack.length === 0) {
      return store;
    }
    const existing = Array.isArray(store.strokesBySlide[key]) ? store.strokesBySlide[key].slice() : [];
    const prevSnapshot = undoStack[undoStack.length - 1];
    const nextUndoBySlide = Object.assign({}, store.undoBySlide);
    nextUndoBySlide[key] = undoStack.slice(0, undoStack.length - 1);

    const nextStrokesBySlide = Object.assign({}, store.strokesBySlide);
    if (prevSnapshot.length > 0) {
      nextStrokesBySlide[key] = prevSnapshot.slice();
    } else {
      delete nextStrokesBySlide[key];
    }

    const nextRedoBySlide = Object.assign({}, store.redoBySlide);
    const redo = Array.isArray(nextRedoBySlide[key]) ? nextRedoBySlide[key].slice() : [];
    redo.push(existing);
    nextRedoBySlide[key] = redo;

    return {
      nextId: store.nextId,
      strokesBySlide: nextStrokesBySlide,
      undoBySlide: nextUndoBySlide,
      redoBySlide: nextRedoBySlide,
    };
  }

  function redoStroke(annotations, slideIndex) {
    const store = annotations || createAnnotationState();
    const key = normalizeSlideKey(slideIndex);
    const redo = Array.isArray(store.redoBySlide[key]) ? store.redoBySlide[key] : [];
    if (redo.length === 0) {
      return store;
    }
    const existing = Array.isArray(store.strokesBySlide[key]) ? store.strokesBySlide[key].slice() : [];
    const restoredSnapshot = redo[redo.length - 1];
    const nextRedoBySlide = Object.assign({}, store.redoBySlide);
    nextRedoBySlide[key] = redo.slice(0, redo.length - 1);

    const nextUndoBySlide = Object.assign({}, store.undoBySlide);
    const undoStack = Array.isArray(nextUndoBySlide[key]) ? nextUndoBySlide[key].slice() : [];
    undoStack.push(existing);
    nextUndoBySlide[key] = undoStack;

    const nextStrokesBySlide = Object.assign({}, store.strokesBySlide);
    if (restoredSnapshot.length > 0) {
      nextStrokesBySlide[key] = restoredSnapshot.slice();
    } else {
      delete nextStrokesBySlide[key];
    }

    return {
      nextId: store.nextId,
      strokesBySlide: nextStrokesBySlide,
      undoBySlide: nextUndoBySlide,
      redoBySlide: nextRedoBySlide,
    };
  }

  function clearSlide(annotations, slideIndex) {
    const store = annotations || createAnnotationState();
    const key = normalizeSlideKey(slideIndex);
    const existing = Array.isArray(store.strokesBySlide[key]) ? store.strokesBySlide[key] : [];
    if (existing.length === 0) {
      return store;
    }
    const updated = pushSlideSnapshot(store, key, existing, []);
    return {
      nextId: store.nextId,
      strokesBySlide: updated.strokesBySlide,
      undoBySlide: updated.undoBySlide,
      redoBySlide: updated.redoBySlide,
    };
  }

  function clearAll(annotations) {
    const store = annotations || createAnnotationState();
    return {
      nextId: store.nextId,
      strokesBySlide: {},
      undoBySlide: {},
      redoBySlide: {},
    };
  }

  function pointToSegmentDistance(px, py, x1, y1, x2, y2) {
    const dx = x2 - x1;
    const dy = y2 - y1;
    const lenSq = dx * dx + dy * dy;
    if (lenSq === 0) {
      return Math.hypot(px - x1, py - y1);
    }
    const t = clampUnit(((px - x1) * dx + (py - y1) * dy) / lenSq);
    return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
  }

  function hitTestStroke(stroke, point, tolerance) {
    if (!stroke || !Array.isArray(stroke.points) || stroke.points.length === 0 || !point) {
      return false;
    }
    const tol = Number.isFinite(tolerance) && tolerance > 0 ? tolerance : 0.025;
    const pts = stroke.points;
    if (pts.length === 1) {
      return Math.hypot(point.x - pts[0].x, point.y - pts[0].y) <= tol;
    }
    if (stroke.tool === "arrow") {
      const first = pts[0];
      const last = pts[pts.length - 1];
      return pointToSegmentDistance(point.x, point.y, first.x, first.y, last.x, last.y) <= tol;
    }
    for (let i = 1; i < pts.length; i += 1) {
      if (pointToSegmentDistance(point.x, point.y, pts[i - 1].x, pts[i - 1].y, pts[i].x, pts[i].y) <= tol) {
        return true;
      }
    }
    return false;
  }

  function eraseStrokesAt(annotations, slideIndex, point, tolerance) {
    const store = annotations || createAnnotationState();
    const key = normalizeSlideKey(slideIndex);
    const existing = Array.isArray(store.strokesBySlide[key]) ? store.strokesBySlide[key] : [];
    if (existing.length === 0) {
      return { annotations: store, removedCount: 0 };
    }
    const remaining = existing.filter(function (stroke) {
      return !hitTestStroke(stroke, point, tolerance);
    });
    const removedCount = existing.length - remaining.length;
    if (removedCount === 0) {
      return { annotations: store, removedCount: 0 };
    }
    const updated = pushSlideSnapshot(store, key, existing, remaining);
    return {
      annotations: {
        nextId: store.nextId,
        strokesBySlide: updated.strokesBySlide,
        undoBySlide: updated.undoBySlide,
        redoBySlide: updated.redoBySlide,
      },
      removedCount: removedCount,
    };
  }

  function clampSlideIndex(index, total) {
    const safeTotal = Number.isFinite(total) && total > 0 ? Math.floor(total) : 0;
    if (safeTotal === 0) {
      return 0;
    }
    if (!Number.isFinite(index)) {
      return 0;
    }
    const intIndex = Math.floor(index);
    if (intIndex < 0) {
      return 0;
    }
    if (intIndex >= safeTotal) {
      return safeTotal - 1;
    }
    return intIndex;
  }

  function nextSlideIndex(current, total) {
    return clampSlideIndex((Number.isFinite(current) ? Math.floor(current) : 0) + 1, total);
  }

  function prevSlideIndex(current, total) {
    return clampSlideIndex((Number.isFinite(current) ? Math.floor(current) : 0) - 1, total);
  }

  function parseSlideKeyAction(eventLike) {
    if (!eventLike || typeof eventLike.key !== "string") {
      return null;
    }
    if (eventLike.altKey) {
      return null;
    }
    if (eventLike.isContentEditable) {
      return null;
    }
    const tag = typeof eventLike.targetTagName === "string" ? eventLike.targetTagName.toUpperCase() : "";
    if (IGNORED_TAGS.has(tag)) {
      return null;
    }

    if (eventLike.ctrlKey || eventLike.metaKey) {
      if (eventLike.key === "z" || eventLike.key === "Z") {
        return eventLike.shiftKey ? "redo" : "undo";
      }
      if (eventLike.key === "y" || eventLike.key === "Y") {
        return "redo";
      }
      return null;
    }

    switch (eventLike.key) {
      case "ArrowRight":
      case "ArrowDown":
      case "PageDown":
      case " ":
      case "Spacebar":
        return eventLike.shiftKey ? "prev" : "next";
      case "ArrowLeft":
      case "ArrowUp":
      case "PageUp":
        return "prev";
      case "Home":
        return "first";
      case "End":
        return "last";
      case "f":
      case "F":
        return "fullscreen";
      case "p":
      case "P":
        return "presenter_window";
      case "l":
      case "L":
        return "laser";
      case "b":
      case "B":
        return "blackout";
      case "w":
      case "W":
        return "whiteout";
      case "c":
      case "C":
        return "clear_slide";
      case "?":
        return "shortcuts";
      case "Escape":
        return "escape";
      default:
        return null;
    }
  }

  function detectAspectRatio(sizeStr) {
    if (typeof sizeStr === "string") {
      const match = RATIO_PATTERN.exec(sizeStr.trim());
      if (match) {
        const width = Number.parseInt(match[1], 10);
        const height = Number.parseInt(match[2], 10);
        if (width > 0 && height > 0) {
          return { width, height, cssRatio: `${width} / ${height}` };
        }
      }
    }
    return { width: 16, height: 9, cssRatio: "16 / 9" };
  }

  function formatSlideCounter(index, total) {
    const safeTotal = Number.isFinite(total) && total > 0 ? Math.floor(total) : 0;
    if (safeTotal === 0) {
      return "0 / 0";
    }
    return `${clampSlideIndex(index, safeTotal) + 1} / ${safeTotal}`;
  }

  function buildSlideOverviewItems(rawItems, fallbackPrefix) {
    const prefix = typeof fallbackPrefix === "string" && fallbackPrefix.trim() ? fallbackPrefix.trim() : "Slide";
    if (!Array.isArray(rawItems)) {
      return [];
    }
    return rawItems.map(function (item, idx) {
      const slideIndex = item && Number.isFinite(item.index) ? Math.floor(item.index) : idx;
      const number = slideIndex + 1;
      const rawTitle = item && typeof item.title === "string" ? item.title.trim() : "";
      const rawNote = item && typeof item.note === "string" ? item.note.trim() : "";
      return {
        index: slideIndex,
        number: number,
        title: rawTitle || `${prefix} ${number}`,
        note: rawNote,
      };
    });
  }

  function createPresenterState(initial) {
    const opts = initial || {};
    const total = Number.isFinite(opts.total) && opts.total > 0 ? Math.floor(opts.total) : 0;
    const index = clampSlideIndex(opts.index || 0, total);
    const hudPinned = Boolean(opts.hudPinned);
    const overviewOpen = Boolean(opts.overviewOpen);
    const shortcutsOpen = overviewOpen ? false : Boolean(opts.shortcutsOpen);
    const activeTool = typeof opts.activeTool === "string" && TOOL_NAMES.indexOf(opts.activeTool) !== -1
      ? opts.activeTool
      : "cursor";
    const strokeColor = typeof opts.strokeColor === "string" && opts.strokeColor.trim()
      ? opts.strokeColor.trim()
      : DEFAULT_COLORS[0];
    const strokeWidth = Number.isFinite(opts.strokeWidth) && opts.strokeWidth > 0
      ? opts.strokeWidth
      : DEFAULT_STROKE_WIDTHS[1];
    const hudVisible = hudPinned || overviewOpen || shortcutsOpen || activeTool !== "cursor" || (opts.hudVisible !== false);
    return {
      index: index,
      total: total,
      hudVisible: hudVisible,
      hudPinned: hudPinned,
      overviewOpen: overviewOpen,
      shortcutsOpen: shortcutsOpen,
      activeTool: activeTool,
      strokeColor: strokeColor,
      strokeWidth: strokeWidth,
      isFullscreen: Boolean(opts.isFullscreen),
      curtain: sanitizeCurtainMode(opts.curtain),
      timer: createTimerState(opts.timer),
    };
  }

  function setTotalSlides(state, total) {
    const safeTotal = Number.isFinite(total) && total > 0 ? Math.floor(total) : 0;
    return Object.assign({}, state, {
      total: safeTotal,
      index: clampSlideIndex(state.index, safeTotal),
    });
  }

  function goToSlide(state, index) {
    return Object.assign({}, state, {
      index: clampSlideIndex(index, state.total),
    });
  }

  function stepSlide(state, delta) {
    const step = Number.isFinite(delta) ? Math.trunc(delta) : 0;
    return goToSlide(state, state.index + step);
  }

  function setHudVisible(state, visible) {
    const keepVisible = state.hudPinned || state.overviewOpen || state.shortcutsOpen || state.activeTool !== "cursor";
    return Object.assign({}, state, {
      hudVisible: keepVisible ? true : Boolean(visible),
    });
  }

  function toggleHudPinned(state) {
    const nextPinned = !state.hudPinned;
    return Object.assign({}, state, {
      hudPinned: nextPinned,
      hudVisible: nextPinned ? true : state.hudVisible,
    });
  }

  function setOverviewOpen(state, open) {
    const nextOpen = Boolean(open);
    return Object.assign({}, state, {
      overviewOpen: nextOpen,
      shortcutsOpen: nextOpen ? false : state.shortcutsOpen,
      hudVisible: nextOpen ? true : state.hudVisible,
    });
  }

  function setShortcutsOpen(state, open) {
    const nextOpen = Boolean(open);
    return Object.assign({}, state, {
      shortcutsOpen: nextOpen,
      overviewOpen: nextOpen ? false : state.overviewOpen,
      hudVisible: nextOpen ? true : state.hudVisible,
    });
  }

  function setActiveTool(state, tool) {
    const valid = typeof tool === "string" && TOOL_NAMES.indexOf(tool) !== -1 ? tool : "cursor";
    return Object.assign({}, state, {
      activeTool: valid,
      hudVisible: valid !== "cursor" ? true : state.hudVisible,
    });
  }

  function setStrokeColor(state, color) {
    if (typeof color !== "string" || !color.trim()) {
      return state;
    }
    return Object.assign({}, state, {
      strokeColor: color.trim(),
    });
  }

  function setStrokeWidth(state, width) {
    if (!Number.isFinite(width) || width <= 0) {
      return state;
    }
    return Object.assign({}, state, {
      strokeWidth: width,
    });
  }

  function setFullscreen(state, active) {
    return Object.assign({}, state, {
      isFullscreen: Boolean(active),
    });
  }

  function setCurtain(state, mode) {
    return Object.assign({}, state, {
      curtain: sanitizeCurtainMode(mode),
    });
  }

  function toggleStateCurtain(state, target) {
    return Object.assign({}, state, {
      curtain: toggleCurtain(state.curtain, target),
    });
  }

  function clearCurtain(state) {
    return setCurtain(state, "none");
  }

  function buildPresenterChannelName(courseSlug, sessionId) {
    const slug = typeof courseSlug === "string" && courseSlug.trim() ? courseSlug.trim() : "default";
    const session = typeof sessionId === "string" && sessionId.trim() ? sessionId.trim() : "default";
    return `polymd:slides:${encodeURIComponent(slug)}:${encodeURIComponent(session)}`;
  }

  function normalizeSyncPayload(type, rawPayload) {
    const p = rawPayload && typeof rawPayload === "object" ? rawPayload : {};
    if (type === "hello") {
      return {};
    }
    if (type === "curtain") {
      return { curtain: sanitizeCurtainMode(p.curtain) };
    }
    if (type === "timer") {
      return createTimerState(p);
    }
    if (type === "navigate") {
      const hasTotal = Number.isFinite(p.total) && p.total >= 0;
      if (hasTotal) {
        const total = Math.floor(p.total);
        return {
          index: clampSlideIndex(p.index, total),
          total: total,
        };
      }
      const rawIndex = Number.isFinite(p.index) && p.index > 0 ? Math.floor(p.index) : 0;
      return { index: rawIndex };
    }
    if (type === "state") {
      const total = Number.isFinite(p.total) && p.total > 0 ? Math.floor(p.total) : 0;
      return {
        index: clampSlideIndex(p.index, total),
        total: total,
        curtain: sanitizeCurtainMode(p.curtain),
        timer: createTimerState(p.timer),
      };
    }
    return null;
  }

  function createSyncMessage(type, payload, senderId) {
    if (typeof type !== "string" || !SYNC_MESSAGE_TYPE_SET.has(type)) {
      return null;
    }
    const cleanSender = typeof senderId === "string" ? senderId.trim() : "";
    if (!cleanSender) {
      return null;
    }
    const normalizedPayload = normalizeSyncPayload(type, payload);
    if (normalizedPayload === null) {
      return null;
    }
    return {
      version: SYNC_PROTOCOL_VERSION,
      type: type,
      senderId: cleanSender,
      payload: normalizedPayload,
    };
  }

  function normalizeSyncMessage(raw) {
    if (!raw || typeof raw !== "object") {
      return null;
    }
    if (raw.version !== SYNC_PROTOCOL_VERSION) {
      return null;
    }
    return createSyncMessage(raw.type, raw.payload, raw.senderId);
  }

  function shouldIgnoreSyncMessage(message, localSenderId) {
    if (!message || typeof message !== "object" || !message.senderId) {
      return true;
    }
    return message.senderId === localSenderId;
  }

  function clampNotesFontScale(scale) {
    if (!Number.isFinite(scale)) {
      return DEFAULT_NOTES_SCALE;
    }
    const snapped = Math.round(scale / NOTES_SCALE_STEP) * NOTES_SCALE_STEP;
    if (snapped < MIN_NOTES_SCALE) {
      return MIN_NOTES_SCALE;
    }
    if (snapped > MAX_NOTES_SCALE) {
      return MAX_NOTES_SCALE;
    }
    return snapped;
  }

  function stepNotesFontScale(scale, delta) {
    const base = clampNotesFontScale(scale);
    const steps = Number.isFinite(delta) ? Math.trunc(delta) : 0;
    return clampNotesFontScale(base + steps * NOTES_SCALE_STEP);
  }

  function formatWallClock(date) {
    if (!(date instanceof Date) || Number.isNaN(date.getTime())) {
      return "--:--:--";
    }
    return `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
  }

  return {
    clampSlideIndex: clampSlideIndex,
    nextSlideIndex: nextSlideIndex,
    prevSlideIndex: prevSlideIndex,
    parseSlideKeyAction: parseSlideKeyAction,
    detectAspectRatio: detectAspectRatio,
    formatSlideCounter: formatSlideCounter,
    buildSlideOverviewItems: buildSlideOverviewItems,
    createPresenterState: createPresenterState,
    setTotalSlides: setTotalSlides,
    goToSlide: goToSlide,
    stepSlide: stepSlide,
    setHudVisible: setHudVisible,
    toggleHudPinned: toggleHudPinned,
    setOverviewOpen: setOverviewOpen,
    setShortcutsOpen: setShortcutsOpen,
    setActiveTool: setActiveTool,
    setStrokeColor: setStrokeColor,
    setStrokeWidth: setStrokeWidth,
    setFullscreen: setFullscreen,
    TOOL_NAMES: TOOL_NAMES,
    DEFAULT_COLORS: DEFAULT_COLORS,
    DEFAULT_STROKE_WIDTHS: DEFAULT_STROKE_WIDTHS,
    normalizePoint: normalizePoint,
    denormalizePoint: denormalizePoint,
    createAnnotationState: createAnnotationState,
    getSlideStrokes: getSlideStrokes,
    addStroke: addStroke,
    canUndo: canUndo,
    canRedo: canRedo,
    undoStroke: undoStroke,
    redoStroke: redoStroke,
    clearSlide: clearSlide,
    clearAll: clearAll,
    hitTestStroke: hitTestStroke,
    eraseStrokesAt: eraseStrokesAt,
    CURTAIN_MODES: CURTAIN_MODES,
    sanitizeCurtainMode: sanitizeCurtainMode,
    toggleCurtain: toggleCurtain,
    setCurtain: setCurtain,
    toggleStateCurtain: toggleStateCurtain,
    clearCurtain: clearCurtain,
    createTimerState: createTimerState,
    getElapsedMs: getElapsedMs,
    toggleTimer: toggleTimer,
    resetTimer: resetTimer,
    formatElapsed: formatElapsed,
    buildPresenterChannelName: buildPresenterChannelName,
    SYNC_PROTOCOL_VERSION: SYNC_PROTOCOL_VERSION,
    SYNC_MESSAGE_TYPES: SYNC_MESSAGE_TYPES,
    createSyncMessage: createSyncMessage,
    normalizeSyncMessage: normalizeSyncMessage,
    shouldIgnoreSyncMessage: shouldIgnoreSyncMessage,
    DEFAULT_NOTES_SCALE: DEFAULT_NOTES_SCALE,
    MIN_NOTES_SCALE: MIN_NOTES_SCALE,
    MAX_NOTES_SCALE: MAX_NOTES_SCALE,
    NOTES_SCALE_STEP: NOTES_SCALE_STEP,
    clampNotesFontScale: clampNotesFontScale,
    stepNotesFontScale: stepNotesFontScale,
    formatWallClock: formatWallClock,
  };
});
