(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.PolyMDSlidePresenterBridge = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const IGNORED_TAGS = new Set(["INPUT", "TEXTAREA", "SELECT"]);
  const STANDARD_RATIOS = new Set(["16:9", "4:3", "16:10"]);
  const MARP_NATIVE_BLOCKED_KEYS = new Set(["o", "O", "F11"]);

  function generateSenderId(prefix) {
    const cleanPrefix = typeof prefix === "string" && prefix.trim() ? prefix.trim() : "sp";
    if (
      typeof globalThis !== "undefined" &&
      globalThis.crypto &&
      typeof globalThis.crypto.randomUUID === "function"
    ) {
      return `${cleanPrefix}-${globalThis.crypto.randomUUID()}`;
    }
    return `${cleanPrefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }

  function injectStyleIfMissing(doc, attrName, attrValue, cssText) {
    if (!doc || !doc.head) {
      return;
    }
    if (doc.querySelector(`style[${attrName}="${attrValue}"]`)) {
      return;
    }
    const style = doc.createElement("style");
    style.setAttribute(attrName, attrValue);
    style.textContent = cssText;
    doc.head.appendChild(style);
  }

  function extractTitleFromElement(el) {
    if (!el) {
      return "";
    }
    const heading = el.querySelector("h1, h2, h3");
    if (heading && heading.textContent) {
      return heading.textContent.trim().replace(/\s+/g, " ");
    }
    return "";
  }

  function extractMarpNotes(doc, slideCount) {
    const notes = new Array(slideCount).fill("");
    const noteNodes = doc.querySelectorAll(".bespoke-marp-note");
    noteNodes.forEach(function (node, idx) {
      const rawIndex = node.getAttribute("data-index");
      const parsedIndex = rawIndex !== null ? Number.parseInt(rawIndex, 10) : idx;
      if (Number.isFinite(parsedIndex) && parsedIndex >= 0 && parsedIndex < slideCount) {
        const text = (node.textContent || "").trim();
        if (text) {
          notes[parsedIndex] = notes[parsedIndex] ? `${notes[parsedIndex]}\n\n${text}` : text;
        }
      }
    });
    return notes;
  }

  function isEditableTarget(event) {
    const target = event && event.target;
    if (!target) {
      return false;
    }
    if (target.isContentEditable) {
      return true;
    }
    const tag = typeof target.tagName === "string" ? target.tagName.toUpperCase() : "";
    return IGNORED_TAGS.has(tag);
  }

  function isBlockedMarpNativeKey(event) {
    if (!event || typeof event.key !== "string") {
      return false;
    }
    if (event.ctrlKey || event.metaKey || event.altKey) {
      return false;
    }
    if (isEditableTarget(event)) {
      return false;
    }
    return MARP_NATIVE_BLOCKED_KEYS.has(event.key);
  }

  function stopEventCompletely(event) {
    if (typeof event.preventDefault === "function") {
      event.preventDefault();
    }
    if (typeof event.stopPropagation === "function") {
      event.stopPropagation();
    }
    if (typeof event.stopImmediatePropagation === "function") {
      event.stopImmediatePropagation();
    }
  }

  function bindCaptureKeydown(win, handler) {
    if (!win || typeof win.addEventListener !== "function") {
      return function () {};
    }
    const wrapped = function (ev) {
      const handled = typeof handler === "function" ? Boolean(handler(ev)) : false;
      if (handled || isBlockedMarpNativeKey(ev)) {
        stopEventCompletely(ev);
      }
    };
    win.addEventListener("keydown", wrapped, true);
    return function () {
      try {
        win.removeEventListener("keydown", wrapped, true);
      } catch (_err) {
        // Frame may already be unloaded.
      }
    };
  }

  function createDeckAdapter(iframe, stateApi, options) {
    if (!iframe || !stateApi) {
      return null;
    }
    const opts = options || {};
    const collectNotes = opts.collectNotes !== false;
    const slidePrefix = typeof opts.slidePrefix === "string" ? opts.slidePrefix : "Slide";
    const initStaticSlide = opts.initStaticSlide !== false;

    let doc;
    let win;
    try {
      doc = iframe.contentDocument;
      win = iframe.contentWindow;
    } catch (_err) {
      return null;
    }
    if (!doc || !win) {
      return null;
    }

    const isMarp = Boolean(
      doc.querySelector(".bespoke-marp-parent, .bespoke-marp-osc, .bespoke-marp-active, svg[data-marpit-svg]")
    );

    if (isMarp) {
      injectStyleIfMissing(
        doc,
        "data-polymd-slide-embed",
        "presenter",
        ".bespoke-marp-osc { display: none !important; }"
      );

      let slideSections = Array.from(doc.querySelectorAll("svg[data-marpit-svg] > foreignObject > section"));
      let slideContainers = Array.from(doc.querySelectorAll("svg[data-marpit-svg]"));

      if (slideSections.length === 0) {
        slideSections = Array.from(doc.querySelectorAll(".bespoke-marp-slide > section, section.bespoke-marp-slide"));
        slideContainers = slideSections;
      }
      if (slideSections.length === 0) {
        slideSections = Array.from(doc.querySelectorAll("section"));
        slideContainers = slideSections;
      }

      const count = slideSections.length;
      const notes = collectNotes ? extractMarpNotes(doc, count) : [];
      const rawMeta = slideSections.map(function (sec, idx) {
        return {
          index: idx,
          title: extractTitleFromElement(sec),
          note: notes[idx] || "",
        };
      });

      function readCurrentIndex() {
        for (let i = 0; i < slideContainers.length; i += 1) {
          const node = slideContainers[i];
          if (
            node.classList.contains("bespoke-marp-active") ||
            (node.parentElement && node.parentElement.classList.contains("bespoke-marp-active"))
          ) {
            return i;
          }
        }
        for (let i = 0; i < slideSections.length; i += 1) {
          if (slideSections[i].classList.contains("bespoke-marp-active")) {
            return i;
          }
        }
        if (win.location && win.location.hash) {
          const hashMatch = /^#(\d+)$/.exec(win.location.hash.trim());
          if (hashMatch) {
            return stateApi.clampSlideIndex(Number.parseInt(hashMatch[1], 10) - 1, count);
          }
        }
        return 0;
      }

      return {
        kind: "marp",
        isMarp: true,
        count: count,
        notes: notes,
        meta: stateApi.buildSlideOverviewItems(rawMeta, slidePrefix),
        doc: doc,
        win: win,
        getIndex: readCurrentIndex,
        goTo: function (targetIdx) {
          const clamped = stateApi.clampSlideIndex(targetIdx, count);
          if (win.location) {
            win.location.hash = `#${clamped + 1}`;
          }
        },
      };
    }

    let sections = Array.from(doc.querySelectorAll("section.slide"));
    if (sections.length === 0) {
      sections = Array.from(doc.querySelectorAll("section"));
    }

    injectStyleIfMissing(
      doc,
      "data-polymd-static-deck",
      "true",
      [
        "html, body { margin: 0 !important; padding: 0 !important; width: 100% !important; height: 100% !important; overflow: hidden !important; background: #000 !important; }",
        ".deck { display: block !important; max-width: none !important; padding: 0 !important; margin: 0 !important; width: 100% !important; height: 100% !important; position: relative !important; }",
        "section.slide, section { display: none !important; }",
        "section.polymd-slide-active { display: flex !important; width: 100% !important; height: 100% !important; max-width: none !important; max-height: none !important; border-radius: 0 !important; box-shadow: none !important; margin: 0 !important; aspect-ratio: auto !important; }",
      ].join("\n")
    );

    const count = sections.length;
    const notes = collectNotes ? new Array(count).fill("") : [];
    let currentIndex = 0;
    const rawMeta = sections.map(function (sec, idx) {
      return {
        index: idx,
        title: extractTitleFromElement(sec),
        note: "",
      };
    });

    function showStatic(targetIdx) {
      currentIndex = stateApi.clampSlideIndex(targetIdx, count);
      sections.forEach(function (sec, idx) {
        sec.classList.toggle("polymd-slide-active", idx === currentIndex);
      });
    }

    if (initStaticSlide && count > 0) {
      showStatic(0);
    }

    return {
      kind: "static",
      isMarp: false,
      count: count,
      notes: notes,
      meta: stateApi.buildSlideOverviewItems(rawMeta, slidePrefix),
      doc: doc,
      win: win,
      getIndex: function () {
        return currentIndex;
      },
      goTo: showStatic,
    };
  }

  function applyDynamicAspectRatio(containerEl, sizeStr, stateApi, options) {
    if (!containerEl || !stateApi || typeof stateApi.detectAspectRatio !== "function") {
      return false;
    }
    const ratio = stateApi.detectAspectRatio(sizeStr);
    const key = `${ratio.width}:${ratio.height}`;
    if (STANDARD_RATIOS.has(key)) {
      return false;
    }
    const opts = options || {};
    const fallbackClasses = Array.isArray(opts.fallbackClasses) ? opts.fallbackClasses : [];
    if (containerEl.classList && typeof containerEl.classList.remove === "function") {
      fallbackClasses.forEach(function (cls) {
        containerEl.classList.remove(cls);
      });
    }
    containerEl.style.aspectRatio = ratio.cssRatio;
    if (opts.mode === "stage") {
      containerEl.style.width = `min(100vw, calc(100dvh * ${ratio.width} / ${ratio.height}))`;
      containerEl.style.height = `min(100dvh, calc(100vw * ${ratio.height} / ${ratio.width}))`;
    }
    return true;
  }

  return {
    generateSenderId: generateSenderId,
    injectStyleIfMissing: injectStyleIfMissing,
    extractTitleFromElement: extractTitleFromElement,
    extractMarpNotes: extractMarpNotes,
    isBlockedMarpNativeKey: isBlockedMarpNativeKey,
    stopEventCompletely: stopEventCompletely,
    bindCaptureKeydown: bindCaptureKeydown,
    createDeckAdapter: createDeckAdapter,
    applyDynamicAspectRatio: applyDynamicAspectRatio,
  };
});
