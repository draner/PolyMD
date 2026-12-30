/* PolyMD Swiss Academic Studio — Drip-aware Course Search Palette (Ctrl+K / Cmd+K).
 * Pure UMD module (offline-first, safe DOM rendering, zero external dependencies).
 */

(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDCourseSearch = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var MIN_QUERY_LENGTH = 2;
  var DEBOUNCE_MS = 180;

  function foldText(input) {
    var text = String(input || "").trim().toLowerCase();
    if (!text) {
      return "";
    }
    if (typeof text.normalize === "function") {
      text = text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
    }
    return text.replace(/\s+/g, " ");
  }

  function foldWithOffsets(text) {
    var src = String(text || "");
    var folded = "";
    var offsets = [];
    for (var i = 0; i < src.length; i += 1) {
      var ch = src.charAt(i);
      var decomposed = typeof ch.normalize === "function" ? ch.normalize("NFKD") : ch;
      for (var j = 0; j < decomposed.length; j += 1) {
        var part = decomposed.charAt(j);
        if (/[\u0300-\u036f]/.test(part)) {
          continue;
        }
        var lowered = part.toLowerCase();
        for (var k = 0; k < lowered.length; k += 1) {
          folded += lowered.charAt(k);
          offsets.push(i);
        }
      }
    }
    return { folded: folded, offsets: offsets };
  }

  function tokenizeQuery(query) {
    var folded = foldText(query);
    if (!folded) {
      return [];
    }
    return folded.split(" ").filter(Boolean);
  }

  function buildHighlightSegments(text, query) {
    var raw = String(text || "");
    if (!raw) {
      return [];
    }
    var tokens = tokenizeQuery(query);
    if (!tokens.length) {
      return [{ text: raw, match: false }];
    }

    var mapped = foldWithOffsets(raw);
    var ranges = [];
    tokens.forEach(function (token) {
      if (!token) {
        return;
      }
      var from = 0;
      while (from < mapped.folded.length) {
        var idx = mapped.folded.indexOf(token, from);
        if (idx === -1) {
          break;
        }
        var startChar = mapped.offsets[idx];
        var endChar = mapped.offsets[idx + token.length - 1] + 1;
        ranges.push([startChar, endChar]);
        from = idx + token.length;
      }
    });

    if (!ranges.length) {
      return [{ text: raw, match: false }];
    }

    ranges.sort(function (a, b) {
      return a[0] - b[0] || a[1] - b[1];
    });
    var merged = [ranges[0].slice()];
    for (var r = 1; r < ranges.length; r += 1) {
      var prev = merged[merged.length - 1];
      if (ranges[r][0] <= prev[1]) {
        if (ranges[r][1] > prev[1]) {
          prev[1] = ranges[r][1];
        }
      } else {
        merged.push(ranges[r].slice());
      }
    }

    var segments = [];
    var cursor = 0;
    merged.forEach(function (range) {
      if (range[0] > cursor) {
        segments.push({ text: raw.slice(cursor, range[0]), match: false });
      }
      segments.push({ text: raw.slice(range[0], range[1]), match: true });
      cursor = range[1];
    });
    if (cursor < raw.length) {
      segments.push({ text: raw.slice(cursor), match: false });
    }
    return segments;
  }

  function resolvePaletteNextIndex(currentIndex, total, key) {
    if (!total || total <= 0) {
      return -1;
    }
    if (key === "ArrowDown") {
      return currentIndex < 0 ? 0 : (currentIndex + 1) % total;
    }
    if (key === "ArrowUp") {
      return currentIndex < 0 ? total - 1 : (currentIndex - 1 + total) % total;
    }
    if (key === "Home") {
      return 0;
    }
    if (key === "End") {
      return total - 1;
    }
    return currentIndex;
  }

  function sanitizeResultUrl(rawUrl) {
    var value = String(rawUrl || "").trim();
    if (!value) {
      return null;
    }
    if (value.charAt(0) !== "/" || value.charAt(1) === "/") {
      return null;
    }
    return value;
  }

  function resolveFocusTrapIndex(currentIndex, count, shiftKey) {
    if (!count || count <= 0) {
      return -1;
    }
    if (currentIndex === -1) {
      return shiftKey ? count - 1 : 0;
    }
    if (!shiftKey && currentIndex === count - 1) {
      return 0;
    }
    if (shiftKey && currentIndex === 0) {
      return count - 1;
    }
    return -1;
  }

  function flattenGroupedResults(groups) {
    var flat = [];
    if (!Array.isArray(groups)) {
      return flat;
    }
    groups.forEach(function (group) {
      if (!group || !Array.isArray(group.items)) {
        return;
      }
      group.items.forEach(function (item) {
        var safeUrl = sanitizeResultUrl(item && item.url);
        if (!safeUrl) {
          return;
        }
        flat.push({
          title: String(item.title || ""),
          type: String(item.type || ""),
          badge: String(item.badge || ""),
          excerpt: String(item.excerpt || ""),
          meta: String(item.meta || ""),
          url: safeUrl,
          groupKey: String(group.key || ""),
          groupLabel: String(group.label || ""),
        });
      });
    });
    return flat;
  }

  function isShortcutTrigger(event) {
    if (!event) {
      return false;
    }
    var key = String(event.key || "").toLowerCase();
    return key === "k" && Boolean(event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey;
  }

  function formatLabel(template, vars) {
    var out = String(template || "");
    Object.keys(vars || {}).forEach(function (k) {
      out = out.replace("{" + k + "}", String(vars[k]));
    });
    return out;
  }

  function appendHighlightedText(parent, text, query) {
    buildHighlightSegments(text, query).forEach(function (seg) {
      if (seg.match) {
        var mark = document.createElement("mark");
        mark.className = "sas-search-mark";
        mark.textContent = seg.text;
        parent.appendChild(mark);
      } else {
        parent.appendChild(document.createTextNode(seg.text));
      }
    });
  }

  function getFocusableElements(container) {
    var selector = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    return Array.prototype.slice.call(container.querySelectorAll(selector)).filter(function (el) {
      return !el.hidden && el.offsetParent !== null;
    });
  }

  function initIcons() {
    if (typeof window !== "undefined" && window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  function initCourseSearch() {
    var backdrop = document.querySelector("[data-course-search-modal]");
    if (!backdrop) {
      return;
    }
    var dialog = backdrop.querySelector('[role="dialog"]');
    var input = backdrop.querySelector("[data-course-search-input]");
    var clearBtn = backdrop.querySelector("[data-course-search-clear]");
    var statusEl = backdrop.querySelector("[data-course-search-status]");
    var resultsEl = backdrop.querySelector("[data-course-search-results]");
    var closeBtns = Array.prototype.slice.call(backdrop.querySelectorAll("[data-course-search-close]"));
    var triggers = Array.prototype.slice.call(document.querySelectorAll("[data-course-search-trigger]"));
    var searchUrl = backdrop.getAttribute("data-search-url") || "";

    if (!dialog || !input || !resultsEl || !searchUrl) {
      return;
    }

    var labels = {
      empty: backdrop.getAttribute("data-label-empty") || "Type at least 2 characters to search.",
      tooShort: backdrop.getAttribute("data-label-too-short") || "Enter at least 2 characters.",
      loading: backdrop.getAttribute("data-label-loading") || "Searching...",
      noResults: backdrop.getAttribute("data-label-no-results") || 'No matches found for "{query}".',
      error: backdrop.getAttribute("data-label-error") || "Search is temporarily unavailable.",
      countOne: backdrop.getAttribute("data-label-count-one") || "1 result found",
      countMany: backdrop.getAttribute("data-label-count-many") || "{count} results found",
    };

    var lastOpener = null;
    var timerId = null;
    var abortController = null;
    var activeIndex = -1;
    var optionElements = [];
    var flatItems = [];

    var setStatus = function (message) {
      if (statusEl) {
        statusEl.textContent = message;
      }
    };

    var renderStateMessage = function (message, isError) {
      resultsEl.textContent = "";
      optionElements = [];
      flatItems = [];
      activeIndex = -1;
      input.removeAttribute("aria-activedescendant");
      var box = document.createElement("p");
      box.className = "sas-search-state" + (isError ? " sas-search-state-error" : "");
      box.textContent = message;
      resultsEl.appendChild(box);
    };

    var updateActiveOption = function (nextIndex) {
      activeIndex = nextIndex;
      optionElements.forEach(function (el, idx) {
        var isActive = idx === activeIndex;
        el.classList.toggle("is-active", isActive);
        el.setAttribute("aria-selected", isActive ? "true" : "false");
        if (isActive) {
          input.setAttribute("aria-activedescendant", el.id);
          if (typeof el.scrollIntoView === "function") {
            el.scrollIntoView({ block: "nearest" });
          }
        }
      });
      if (activeIndex < 0) {
        input.removeAttribute("aria-activedescendant");
      }
    };

    var renderGroupedResults = function (groups, query) {
      resultsEl.textContent = "";
      optionElements = [];
      flatItems = flattenGroupedResults(groups);
      activeIndex = -1;

      if (!flatItems.length) {
        var emptyMsg = formatLabel(labels.noResults, { query: query });
        renderStateMessage(emptyMsg, false);
        setStatus(emptyMsg);
        return;
      }

      var globalIdx = 0;
      groups.forEach(function (group) {
        var safeGroupItems = (group.items || []).filter(function (it) {
          return sanitizeResultUrl(it && it.url) !== null;
        });
        if (!safeGroupItems.length) {
          return;
        }
        var section = document.createElement("div");
        section.className = "sas-search-group";
        section.setAttribute("role", "group");
        var headingId = "sas-search-group-" + String(group.key || globalIdx);
        section.setAttribute("aria-labelledby", headingId);
        var heading = document.createElement("div");
        heading.id = headingId;
        heading.className = "sas-search-group-label";
        heading.textContent = String(group.label || "");
        section.appendChild(heading);

        safeGroupItems.forEach(function (item) {
          var currentIdx = globalIdx;
          globalIdx += 1;
          var safeUrl = sanitizeResultUrl(item.url);

          var link = document.createElement("a");
          link.id = "sas-search-opt-" + String(currentIdx);
          link.href = safeUrl;
          link.className = "sas-search-result";
          link.setAttribute("role", "option");
          link.setAttribute("aria-selected", "false");

          var top = document.createElement("div");
          top.className = "sas-search-result-top";

          var title = document.createElement("span");
          title.className = "sas-search-result-title";
          appendHighlightedText(title, item.title || "", query);
          top.appendChild(title);

          if (item.badge) {
            var badge = document.createElement("span");
            badge.className = "sas-badge" + (item.type === "solution" ? " sas-badge-danger" : "");
            badge.textContent = String(item.badge);
            top.appendChild(badge);
          }
          link.appendChild(top);

          if (item.excerpt) {
            var excerpt = document.createElement("p");
            excerpt.className = "sas-search-result-excerpt";
            appendHighlightedText(excerpt, item.excerpt, query);
            link.appendChild(excerpt);
          }

          link.addEventListener("mouseenter", function () {
            updateActiveOption(currentIdx);
          });
          link.addEventListener("click", function () {
            closePalette(false);
          });

          section.appendChild(link);
          optionElements.push(link);
        });

        resultsEl.appendChild(section);
      });

      var countText =
        flatItems.length === 1
          ? labels.countOne
          : formatLabel(labels.countMany, { count: flatItems.length });
      setStatus(countText);
      updateActiveOption(0);
    };

    var executeSearch = function () {
      var raw = input.value.trim();
      if (clearBtn) {
        clearBtn.hidden = !input.value.length;
      }
      if (abortController) {
        abortController.abort();
        abortController = null;
      }
      if (!raw) {
        renderStateMessage(labels.empty, false);
        setStatus("");
        return;
      }
      if (raw.length < MIN_QUERY_LENGTH) {
        renderStateMessage(labels.tooShort, false);
        setStatus(labels.tooShort);
        return;
      }

      setStatus(labels.loading);
      renderStateMessage(labels.loading, false);
      var controller = typeof AbortController === "function" ? new AbortController() : null;
      abortController = controller;
      var separator = searchUrl.indexOf("?") === -1 ? "?" : "&";
      var reqUrl = searchUrl + separator + "q=" + encodeURIComponent(raw);

      fetch(reqUrl, {
        headers: { Accept: "application/json" },
        signal: controller ? controller.signal : undefined,
      })
        .then(function (resp) {
          if (!resp.ok) {
            throw new Error("HTTP " + String(resp.status));
          }
          return resp.json();
        })
        .then(function (payload) {
          if (abortController === controller) {
            abortController = null;
          }
          if (payload && payload.too_short) {
            renderStateMessage(labels.tooShort, false);
            setStatus(labels.tooShort);
            return;
          }
          renderGroupedResults((payload && payload.groups) || [], raw);
        })
        .catch(function (err) {
          if (err && err.name === "AbortError") {
            return;
          }
          renderStateMessage(labels.error, true);
          setStatus(labels.error);
        });
    };

    var scheduleSearch = function () {
      if (clearBtn) {
        clearBtn.hidden = !input.value.length;
      }
      if (timerId !== null) {
        window.clearTimeout(timerId);
      }
      timerId = window.setTimeout(executeSearch, DEBOUNCE_MS);
    };

    var openPalette = function (opener) {
      if (!backdrop.hidden) {
        input.focus();
        input.select();
        return;
      }
      lastOpener = opener || document.activeElement;
      backdrop.hidden = false;
      input.setAttribute("aria-expanded", "true");
      document.body.classList.add("sas-drawer-lock");
      triggers.forEach(function (btn) {
        btn.setAttribute("aria-expanded", "true");
      });
      initIcons();
      if (!input.value.trim()) {
        renderStateMessage(labels.empty, false);
        setStatus("");
      }
      input.focus();
      input.select();
    };

    var closePalette = function (restoreFocus) {
      if (backdrop.hidden) {
        return;
      }
      if (timerId !== null) {
        window.clearTimeout(timerId);
        timerId = null;
      }
      if (abortController) {
        abortController.abort();
        abortController = null;
      }
      backdrop.hidden = true;
      input.setAttribute("aria-expanded", "false");
      document.body.classList.remove("sas-drawer-lock");
      triggers.forEach(function (btn) {
        btn.setAttribute("aria-expanded", "false");
      });
      if (restoreFocus && lastOpener && typeof lastOpener.focus === "function") {
        lastOpener.focus();
      }
      lastOpener = null;
    };

    triggers.forEach(function (btn) {
      btn.addEventListener("click", function () {
        openPalette(btn);
      });
    });

    closeBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        closePalette(true);
      });
    });

    backdrop.addEventListener("click", function (event) {
      if (event.target === backdrop) {
        closePalette(true);
      }
    });

    if (clearBtn) {
      clearBtn.addEventListener("click", function () {
        input.value = "";
        executeSearch();
        input.focus();
      });
    }

    input.addEventListener("input", scheduleSearch);

    input.addEventListener("keydown", function (event) {
      if (
        event.key === "ArrowDown" ||
        event.key === "ArrowUp" ||
        event.key === "Home" ||
        event.key === "End"
      ) {
        if (optionElements.length) {
          event.preventDefault();
          updateActiveOption(resolvePaletteNextIndex(activeIndex, optionElements.length, event.key));
        }
      } else if (event.key === "Enter" && activeIndex >= 0 && flatItems[activeIndex]) {
        event.preventDefault();
        var targetUrl = flatItems[activeIndex].url;
        closePalette(false);
        window.location.assign(targetUrl);
      }
    });

    backdrop.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        event.preventDefault();
        closePalette(true);
        return;
      }
      if (event.key === "Tab") {
        var focusables = getFocusableElements(dialog);
        var currentIdx = focusables.indexOf(document.activeElement);
        var wrapIdx = resolveFocusTrapIndex(currentIdx, focusables.length, event.shiftKey);
        if (wrapIdx !== -1 && focusables[wrapIdx]) {
          event.preventDefault();
          focusables[wrapIdx].focus();
        }
      }
    });

    document.addEventListener("keydown", function (event) {
      if (isShortcutTrigger(event)) {
        event.preventDefault();
        openPalette(document.activeElement);
      }
    });
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initCourseSearch);
    } else {
      initCourseSearch();
    }
  }

  return {
    foldText: foldText,
    tokenizeQuery: tokenizeQuery,
    buildHighlightSegments: buildHighlightSegments,
    resolvePaletteNextIndex: resolvePaletteNextIndex,
    sanitizeResultUrl: sanitizeResultUrl,
    resolveFocusTrapIndex: resolveFocusTrapIndex,
    flattenGroupedResults: flattenGroupedResults,
    isShortcutTrigger: isShortcutTrigger,
    initCourseSearch: initCourseSearch,
  };
});
