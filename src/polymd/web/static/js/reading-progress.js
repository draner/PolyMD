/* PolyMD reading progress and TOC scrollspy helpers (offline, dual-mode UMD). */

(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDReadingProgress = api;
  }
})(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  function calculateReadingProgress(options) {
    const opts = options || {};
    const articleTop = Number.isFinite(opts.articleTop) ? opts.articleTop : 0;
    const articleHeight = Math.max(0, Number.isFinite(opts.articleHeight) ? opts.articleHeight : 0);
    const scrollY = Math.max(0, Number.isFinite(opts.scrollY) ? opts.scrollY : 0);
    const viewportHeight = Math.max(0, Number.isFinite(opts.viewportHeight) ? opts.viewportHeight : 0);
    const documentHeight = Math.max(0, Number.isFinite(opts.documentHeight) ? opts.documentHeight : 0);
    const tolerancePx = Math.max(0, Number.isFinite(opts.tolerancePx) ? opts.tolerancePx : 2);
    const maxScroll = Math.max(0, documentHeight - viewportHeight);
    if (maxScroll <= tolerancePx) {
      return 100;
    }
    const end = Math.min(maxScroll, articleTop + articleHeight - viewportHeight);
    if (end <= tolerancePx) {
      return 100;
    }
    if (scrollY >= maxScroll - tolerancePx || scrollY >= end - tolerancePx) {
      return 100;
    }
    const start = end > Math.max(0, articleTop) ? Math.max(0, articleTop) : 0;
    const span = end - start;
    if (span <= 0) {
      return 100;
    }
    const ratio = (scrollY - start) / span;
    return Math.max(0, Math.min(100, Math.round(ratio * 100)));
  }

  function selectActiveTocHeading(headings, options) {
    if (!Array.isArray(headings) || headings.length === 0) {
      return null;
    }
    const valid = headings.filter(function (entry) {
      return entry && typeof entry.id === "string" && entry.id.length > 0 && Number.isFinite(entry.top);
    });
    if (valid.length === 0) {
      return null;
    }
    const opts = options || {};
    if (opts.atBottom) {
      return valid[valid.length - 1].id;
    }
    const referenceY = Number.isFinite(opts.referenceY) ? opts.referenceY : 0;
    let activeId = valid[0].id;
    for (let i = 0; i < valid.length; i += 1) {
      if (valid[i].top <= referenceY) {
        activeId = valid[i].id;
      } else {
        break;
      }
    }
    return activeId;
  }

  return {
    calculateReadingProgress,
    selectActiveTocHeading,
  };
});
