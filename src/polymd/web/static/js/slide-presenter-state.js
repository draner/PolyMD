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
    if (eventLike.ctrlKey || eventLike.metaKey || eventLike.altKey) {
      return null;
    }
    if (eventLike.isContentEditable) {
      return null;
    }
    const tag = typeof eventLike.targetTagName === "string" ? eventLike.targetTagName.toUpperCase() : "";
    if (IGNORED_TAGS.has(tag)) {
      return null;
    }

    switch (eventLike.key) {
      case "ArrowRight":
      case "ArrowDown":
      case "PageDown":
      case " ":
      case "Spacebar":
        return "next";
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
    const hudVisible = hudPinned || overviewOpen || (opts.hudVisible !== false);
    return {
      index: index,
      total: total,
      hudVisible: hudVisible,
      hudPinned: hudPinned,
      overviewOpen: overviewOpen,
      isFullscreen: Boolean(opts.isFullscreen),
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
    const keepVisible = state.hudPinned || state.overviewOpen;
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
      hudVisible: nextOpen ? true : state.hudVisible,
    });
  }

  function setFullscreen(state, active) {
    return Object.assign({}, state, {
      isFullscreen: Boolean(active),
    });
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
    setFullscreen: setFullscreen,
  };
});
