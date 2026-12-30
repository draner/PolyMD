/* PolyMD Swiss Academic Studio — Session Reader, Responsive Scrollspy TOC,
 * Accessible Segmented Tabs, Lab Starter Kit Copy Feedback, and Rich Assets (UMD, offline).
 */

(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDSessionReader = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var COPY_RESET_MS = 1600;
  var BOTTOM_TOLERANCE_PX = 2;
  var TOC_REFERENCE_OFFSET_PX = 120;

  function formatProgressLabel(pct) {
    if (!Number.isFinite(pct)) {
      return "0%";
    }
    var clamped = Math.max(0, Math.min(100, Math.round(pct)));
    return String(clamped) + "%";
  }

  function resolveNextTabIndex(currentIndex, total, key) {
    if (!total || total <= 0 || currentIndex < 0 || currentIndex >= total) {
      return -1;
    }
    if (key === "ArrowRight") {
      return (currentIndex + 1) % total;
    }
    if (key === "ArrowLeft") {
      return (currentIndex - 1 + total) % total;
    }
    if (key === "Home") {
      return 0;
    }
    if (key === "End") {
      return total - 1;
    }
    return -1;
  }

  function resolveCopyFeedback(copiedLabel, toastTemplate, itemLabel) {
    var buttonLabel = copiedLabel && String(copiedLabel).trim() ? String(copiedLabel).trim() : "Copied";
    var announcement = buttonLabel;
    if (toastTemplate && String(toastTemplate).trim()) {
      announcement = String(toastTemplate).replace("{label}", String(itemLabel || ""));
    }
    return {
      buttonLabel: buttonLabel,
      announcement: announcement,
    };
  }

  function shouldSmoothScroll(prefersReducedMotion) {
    return !prefersReducedMotion;
  }

  function syncTocLinks(links, activeId) {
    if (!Array.isArray(links)) {
      return;
    }
    links.forEach(function (link) {
      if (!link || typeof link.getAttribute !== "function") {
        return;
      }
      var id = link.getAttribute("data-toc-link");
      var isActive = Boolean(activeId && id === activeId);
      if (link.classList && typeof link.classList.toggle === "function") {
        link.classList.toggle("is-active", isActive);
      }
      if (isActive) {
        link.setAttribute("aria-current", "location");
      } else if (typeof link.removeAttribute === "function") {
        link.removeAttribute("aria-current");
      }
    });
  }

  function _prefersReducedMotion() {
    if (typeof window === "undefined" || !window.matchMedia) {
      return false;
    }
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function initKatex() {
    if (typeof window === "undefined" || typeof window.renderMathInElement !== "function") {
      return;
    }
    var target = document.getElementById("main-content");
    if (!target) {
      return;
    }
    window.renderMathInElement(target, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "\\[", right: "\\]", display: true },
        { left: "$", right: "$", display: false },
        { left: "\\(", right: "\\)", display: false },
      ],
      throwOnError: false,
    });
  }

  var lastMermaidTheme = null;

  function renderMermaidDiagrams() {
    if (typeof window === "undefined" || !window.mermaid || typeof document === "undefined") {
      return;
    }
    var diagrams = Array.prototype.slice.call(document.querySelectorAll(".mermaid"));
    if (!diagrams.length) {
      return;
    }
    var isDark = document.documentElement.getAttribute("data-theme") === "dark";
    var nextTheme = isDark ? "dark" : "neutral";
    if (lastMermaidTheme === nextTheme && diagrams[0].hasAttribute("data-processed")) {
      return;
    }
    diagrams.forEach(function (el) {
      if (!el.hasAttribute("data-mermaid-source")) {
        el.setAttribute("data-mermaid-source", el.textContent || "");
      } else {
        el.removeAttribute("data-processed");
        el.textContent = el.getAttribute("data-mermaid-source") || "";
      }
    });
    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: nextTheme,
    });
    lastMermaidTheme = nextTheme;
    window.mermaid.run({ nodes: diagrams });
  }

  function initMermaid() {
    if (typeof window === "undefined" || !window.mermaid || typeof document === "undefined") {
      return;
    }
    renderMermaidDiagrams();
    if (typeof MutationObserver === "function") {
      var observer = new MutationObserver(function (mutations) {
        for (var i = 0; i < mutations.length; i += 1) {
          if (mutations[i].attributeName === "data-theme") {
            renderMermaidDiagrams();
            break;
          }
        }
      });
      observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }
  }

  function initAccessibleTabs() {
    if (typeof document === "undefined") {
      return;
    }
    document.querySelectorAll('[role="tablist"]').forEach(function (tablist) {
      if (tablist.hasAttribute("data-custom-tablist")) {
        return;
      }
      var tabs = Array.prototype.slice.call(tablist.querySelectorAll('[role="tab"]'));
      if (!tabs.length) {
        return;
      }
      tablist.addEventListener("keydown", function (event) {
        var currentIndex = tabs.indexOf(document.activeElement);
        var nextIndex = resolveNextTabIndex(currentIndex, tabs.length, event.key);
        if (nextIndex !== -1 && tabs[nextIndex]) {
          event.preventDefault();
          tabs[nextIndex].focus();
        }
      });
    });
  }

  function initReadingProgressAndToc() {
    if (typeof window === "undefined" || typeof document === "undefined") {
      return;
    }
    var progressApi = window.PolyMDReadingProgress;
    if (!progressApi) {
      return;
    }

    var fill = document.getElementById("sas-reading-progress-fill");
    var progressEl = fill ? fill.closest('[role="progressbar"]') : null;
    var progressTextEls = Array.prototype.slice.call(document.querySelectorAll("[data-reading-progress-text]"));
    var progressBarEls = Array.prototype.slice.call(document.querySelectorAll("[data-reading-progress-bar]"));
    var article = document.querySelector("[data-reading-article]");
    var tocLinks = Array.prototype.slice.call(document.querySelectorAll("[data-toc-link]"));

    var hasProgressTargets =
      Boolean(article) && Boolean(fill || progressBarEls.length || progressTextEls.length);

    var seenIds = {};
    var headings = [];
    tocLinks.forEach(function (link) {
      var id = link.getAttribute("data-toc-link");
      if (id && !seenIds[id]) {
        var heading = document.getElementById(id);
        if (heading) {
          seenIds[id] = true;
          headings.push({ id: id, heading: heading });
        }
      }
    });

    var update = function () {
      var scrollY = window.scrollY || window.pageYOffset || 0;
      var viewportHeight = window.innerHeight || document.documentElement.clientHeight || 0;
      var documentHeight = Math.max(
        document.documentElement.scrollHeight || 0,
        document.body ? document.body.scrollHeight || 0 : 0
      );

      if (hasProgressTargets) {
        var rect = article.getBoundingClientRect();
        var pct = progressApi.calculateReadingProgress({
          articleTop: rect.top + scrollY,
          articleHeight: rect.height || article.offsetHeight || 0,
          scrollY: scrollY,
          viewportHeight: viewportHeight,
          documentHeight: documentHeight,
          tolerancePx: BOTTOM_TOLERANCE_PX,
        });
        var label = formatProgressLabel(pct);
        if (fill) {
          fill.style.width = label;
        }
        if (progressEl) {
          progressEl.setAttribute("aria-valuenow", String(pct));
        }
        progressTextEls.forEach(function (el) {
          el.textContent = label;
        });
        progressBarEls.forEach(function (el) {
          el.style.width = label;
        });
      }

      if (headings.length) {
        var maxScroll = Math.max(0, documentHeight - viewportHeight);
        var atBottom = scrollY >= maxScroll - BOTTOM_TOLERANCE_PX;
        var referenceY = scrollY + TOC_REFERENCE_OFFSET_PX;
        var measured = headings.map(function (entry) {
          return {
            id: entry.id,
            top: entry.heading.getBoundingClientRect().top + scrollY,
          };
        });
        var activeId = progressApi.selectActiveTocHeading(measured, {
          referenceY: referenceY,
          atBottom: atBottom,
        });
        syncTocLinks(tocLinks, activeId);
      }
    };

    if (hasProgressTargets || headings.length) {
      var ticking = false;
      var onScroll = function () {
        if (ticking) {
          return;
        }
        ticking = true;
        var run = function () {
          ticking = false;
          update();
        };
        if (typeof window.requestAnimationFrame === "function") {
          window.requestAnimationFrame(run);
        } else {
          run();
        }
      };
      window.addEventListener("scroll", onScroll, { passive: true });
      window.addEventListener("resize", onScroll, { passive: true });
      update();
    }

    tocLinks.forEach(function (link) {
      link.addEventListener("click", function (event) {
        var id = link.getAttribute("data-toc-link");
        var target = id ? document.getElementById(id) : null;
        if (!target) {
          return;
        }
        event.preventDefault();
        var details = link.closest ? link.closest("details[data-toc-mobile]") : null;
        if (details && details.open) {
          details.open = false;
        }
        var behavior = shouldSmoothScroll(_prefersReducedMotion()) ? "smooth" : "auto";
        if (typeof target.scrollIntoView === "function") {
          target.scrollIntoView({ behavior: behavior, block: "start" });
        }
        if (window.history && typeof window.history.replaceState === "function") {
          window.history.replaceState(null, "", "#" + id);
        }
        syncTocLinks(tocLinks, id);
      });
    });

    document.querySelectorAll("[data-scroll-top]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var behavior = shouldSmoothScroll(_prefersReducedMotion()) ? "smooth" : "auto";
        window.scrollTo({ top: 0, behavior: behavior });
      });
    });
  }

  function initCopyButtons(options) {
    var opts = options || {};
    var doc = opts.doc || (typeof document !== "undefined" ? document : null);
    if (!doc) {
      return;
    }
    var clipboard =
      opts.clipboard || (typeof navigator !== "undefined" && navigator.clipboard ? navigator.clipboard : null);
    var feedbackApi =
      opts.feedbackApi || (typeof window !== "undefined" ? window.PolyMDFeedback : null);
    var setTimeoutFn =
      typeof opts.setTimeoutFn === "function" ? opts.setTimeoutFn : setTimeout;
    var liveRegion =
      typeof doc.querySelector === "function" ? doc.querySelector("[data-copy-live]") : null;

    var buttons = Array.prototype.slice.call(doc.querySelectorAll("[data-copy-target], .polymd-copy-btn"));
    buttons.forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var text = btn.getAttribute("data-copy-text") || "";
        var targetId = btn.getAttribute("data-copy-target");
        if (!text && targetId && typeof doc.getElementById === "function") {
          var el = doc.getElementById(targetId);
          text = el ? el.textContent || "" : "";
        }
        if (!text && typeof btn.closest === "function") {
          var wrapper = btn.closest(".polymd-code-block");
          var codeEl = wrapper && typeof wrapper.querySelector === "function"
            ? wrapper.querySelector("pre code, pre")
            : null;
          text = codeEl ? codeEl.textContent || "" : "";
        }
        if (!text || !clipboard || typeof clipboard.writeText !== "function") {
          return;
        }
        try {
          await clipboard.writeText(text);
        } catch (_err) {
          return;
        }

        var labelTarget = typeof btn.querySelector === "function" ? btn.querySelector("[data-copy-label]") : null;
        var originalLabel = labelTarget ? labelTarget.textContent : btn.textContent;
        var feedback = resolveCopyFeedback(
          btn.getAttribute("data-copied-label"),
          btn.getAttribute("data-copied-toast"),
          ""
        );

        if (labelTarget) {
          labelTarget.textContent = feedback.buttonLabel;
        } else {
          btn.textContent = feedback.buttonLabel;
        }
        if (btn.classList && typeof btn.classList.add === "function") {
          btn.classList.add("is-copied");
        }
        if (feedbackApi && typeof feedbackApi.toast === "function") {
          var toastRegion =
            typeof doc.getElementById === "function"
              ? doc.getElementById("sas-toast-region")
              : null;
          var dismissLabel =
            toastRegion && typeof toastRegion.getAttribute === "function"
              ? toastRegion.getAttribute("data-label-dismiss") || undefined
              : undefined;
          feedbackApi.toast(feedback.announcement, {
            type: "success",
            dismissLabel: dismissLabel,
          });
        } else if (liveRegion) {
          liveRegion.textContent = feedback.announcement;
        }

        setTimeoutFn(function () {
          if (labelTarget) {
            labelTarget.textContent = originalLabel;
          } else {
            btn.textContent = originalLabel;
          }
          if (btn.classList && typeof btn.classList.remove === "function") {
            btn.classList.remove("is-copied");
          }
        }, COPY_RESET_MS);
      });
    });
  }

  function init() {
    initKatex();
    initMermaid();
    initAccessibleTabs();
    initReadingProgressAndToc();
    initCopyButtons();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init);
    } else {
      init();
    }
  }

  return {
    COPY_RESET_MS: COPY_RESET_MS,
    formatProgressLabel: formatProgressLabel,
    resolveNextTabIndex: resolveNextTabIndex,
    resolveCopyFeedback: resolveCopyFeedback,
    shouldSmoothScroll: shouldSmoothScroll,
    syncTocLinks: syncTocLinks,
    initKatex: initKatex,
    initMermaid: initMermaid,
    initAccessibleTabs: initAccessibleTabs,
    initReadingProgressAndToc: initReadingProgressAndToc,
    initCopyButtons: initCopyButtons,
  };
});
