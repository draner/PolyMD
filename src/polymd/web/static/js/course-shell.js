/* PolyMD Swiss Academic Studio — Collapsible Course Sidebar, Accessible Mobile Drawer,
 * and Optional Browser-Local Study Tracking (UMD, offline, scoped by course_slug).
 */

(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDCourseShell = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var SIDEBAR_STORAGE_KEY = "polymd-sidebar-collapsed";
  var STUDY_STORAGE_PREFIX = "polymd-study:";
  var DESKTOP_MEDIA_QUERY = "(min-width: 1024px)";
  var FOCUSABLE_SELECTOR =
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

  function resolveSidebarCollapsed(options) {
    var opts = options || {};
    if (opts.storedValue === "true") {
      return true;
    }
    if (opts.storedValue === "false") {
      return false;
    }
    return Boolean(opts.defaultCollapsed);
  }

  function buildStudyStorageKey(courseSlug) {
    return STUDY_STORAGE_PREFIX + String(courseSlug || "");
  }

  function _uniqueStrings(value) {
    if (!Array.isArray(value)) {
      return [];
    }
    var seen = {};
    var out = [];
    for (var i = 0; i < value.length; i += 1) {
      var item = value[i];
      if (typeof item === "string" && item.length > 0 && !seen[item]) {
        seen[item] = true;
        out.push(item);
      }
    }
    return out;
  }

  function parseStudyState(rawJson) {
    if (!rawJson || typeof rawJson !== "string") {
      return { visited: [], completed: [] };
    }
    try {
      var parsed = JSON.parse(rawJson);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        return { visited: [], completed: [] };
      }
      return {
        visited: _uniqueStrings(parsed.visited),
        completed: _uniqueStrings(parsed.completed),
      };
    } catch (_err) {
      return { visited: [], completed: [] };
    }
  }

  function markSessionVisited(state, sessionId) {
    var base = state || { visited: [], completed: [] };
    var visited = _uniqueStrings(base.visited);
    var completed = _uniqueStrings(base.completed);
    if (typeof sessionId === "string" && sessionId.length > 0 && visited.indexOf(sessionId) === -1) {
      visited.push(sessionId);
    }
    return { visited: visited, completed: completed };
  }

  function toggleSessionCompleted(state, sessionId) {
    var base = state || { visited: [], completed: [] };
    var visited = _uniqueStrings(base.visited);
    var completed = _uniqueStrings(base.completed);
    if (typeof sessionId !== "string" || sessionId.length === 0) {
      return { visited: visited, completed: completed };
    }
    var idx = completed.indexOf(sessionId);
    if (idx === -1) {
      completed.push(sessionId);
      if (visited.indexOf(sessionId) === -1) {
        visited.push(sessionId);
      }
    } else {
      completed.splice(idx, 1);
    }
    return { visited: visited, completed: completed };
  }

  function summarizeStudyState(state, sessionIds) {
    var safeState = state || { visited: [], completed: [] };
    var validIds = _uniqueStrings(sessionIds);
    var validSet = {};
    for (var i = 0; i < validIds.length; i += 1) {
      validSet[validIds[i]] = true;
    }
    var visitedCount = 0;
    var visitedList = _uniqueStrings(safeState.visited);
    for (var j = 0; j < visitedList.length; j += 1) {
      if (validSet[visitedList[j]]) {
        visitedCount += 1;
      }
    }
    var completedCount = 0;
    var completedList = _uniqueStrings(safeState.completed);
    for (var k = 0; k < completedList.length; k += 1) {
      if (validSet[completedList[k]]) {
        completedCount += 1;
      }
    }
    return {
      visitedCount: visitedCount,
      completedCount: completedCount,
      totalCount: validIds.length,
    };
  }

  function resolveNextFocusIndex(currentIndex, total, shiftKey) {
    if (!total || total <= 0) {
      return -1;
    }
    if (currentIndex < 0 || currentIndex >= total) {
      return shiftKey ? total - 1 : 0;
    }
    if (shiftKey && currentIndex === 0) {
      return total - 1;
    }
    if (!shiftKey && currentIndex === total - 1) {
      return 0;
    }
    return -1;
  }

  function _readStorage(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (_err) {
      return null;
    }
  }

  function _writeStorage(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (_err) {
      // Ignore storage denials in strict privacy modes.
    }
  }

  function _isDesktop() {
    if (typeof window === "undefined" || !window.matchMedia) {
      return true;
    }
    return window.matchMedia(DESKTOP_MEDIA_QUERY).matches;
  }

  function initIcons() {
    if (typeof window !== "undefined" && window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  function initCourseSidebar() {
    var shell = document.querySelector("[data-course-shell]");
    var sidebar = document.querySelector("[data-course-sidebar]");
    if (!shell || !sidebar) {
      return;
    }

    var defaultCollapsed = shell.getAttribute("data-sidebar-default-collapsed") === "true";
    var collapsed = resolveSidebarCollapsed({
      storedValue: _readStorage(SIDEBAR_STORAGE_KEY),
      defaultCollapsed: defaultCollapsed,
    });

    var collapseBtns = Array.prototype.slice.call(document.querySelectorAll("[data-sidebar-toggle]"));
    var drawerOpenBtns = Array.prototype.slice.call(document.querySelectorAll("button[data-drawer-open]"));
    var drawerCloseBtns = Array.prototype.slice.call(document.querySelectorAll("[data-drawer-close]"));
    var backdrop = document.querySelector("[data-drawer-backdrop]");
    var lastFocused = null;
    var drawerOpen = false;

    var applyCollapsed = function (nextCollapsed) {
      collapsed = nextCollapsed;
      shell.setAttribute("data-sidebar-collapsed", collapsed ? "true" : "false");
      collapseBtns.forEach(function (btn) {
        btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
        var label = btn.getAttribute(collapsed ? "data-label-expand" : "data-label-collapse");
        if (label) {
          btn.setAttribute("aria-label", label);
        }
        var icon = btn.querySelector("[data-sidebar-toggle-icon]");
        if (icon) {
          icon.setAttribute("data-lucide", collapsed ? "panel-left-open" : "panel-left-close");
        }
      });
      initIcons();
    };

    var getDrawerFocusable = function () {
      return Array.prototype.slice.call(sidebar.querySelectorAll(FOCUSABLE_SELECTOR)).filter(function (el) {
        return !el.hidden && el.offsetParent !== null;
      });
    };

    var openDrawer = function (opener) {
      if (drawerOpen) {
        return;
      }
      drawerOpen = true;
      lastFocused = opener || document.activeElement;
      shell.setAttribute("data-drawer-open", "true");
      sidebar.setAttribute("role", "dialog");
      sidebar.setAttribute("aria-modal", "true");
      var drawerLabel = sidebar.getAttribute("data-drawer-label");
      if (drawerLabel) {
        sidebar.setAttribute("aria-label", drawerLabel);
      }
      if (backdrop) {
        backdrop.hidden = false;
      }
      document.body.classList.add("sas-drawer-lock");
      drawerOpenBtns.forEach(function (btn) {
        btn.setAttribute("aria-expanded", "true");
      });
      var focusable = getDrawerFocusable();
      if (focusable.length) {
        focusable[0].focus();
      } else {
        sidebar.focus();
      }
    };

    var closeDrawer = function (restoreFocus) {
      if (!drawerOpen) {
        return;
      }
      drawerOpen = false;
      shell.setAttribute("data-drawer-open", "false");
      sidebar.removeAttribute("role");
      sidebar.removeAttribute("aria-modal");
      sidebar.removeAttribute("aria-label");
      if (backdrop) {
        backdrop.hidden = true;
      }
      document.body.classList.remove("sas-drawer-lock");
      drawerOpenBtns.forEach(function (btn) {
        btn.setAttribute("aria-expanded", "false");
      });
      if (restoreFocus && lastFocused && typeof lastFocused.focus === "function") {
        lastFocused.focus();
      }
      lastFocused = null;
    };

    applyCollapsed(collapsed);

    collapseBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var next = !collapsed;
        _writeStorage(SIDEBAR_STORAGE_KEY, next ? "true" : "false");
        applyCollapsed(next);
      });
    });

    drawerOpenBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (drawerOpen) {
          closeDrawer(true);
        } else {
          openDrawer(btn);
        }
      });
    });

    drawerCloseBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        closeDrawer(true);
      });
    });

    if (backdrop) {
      backdrop.addEventListener("click", function () {
        closeDrawer(true);
      });
    }

    document.addEventListener("keydown", function (event) {
      if (!drawerOpen) {
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        closeDrawer(true);
        return;
      }
      if (event.key === "Tab") {
        var focusable = getDrawerFocusable();
        var currentIndex = focusable.indexOf(document.activeElement);
        var nextIndex = resolveNextFocusIndex(currentIndex, focusable.length, event.shiftKey);
        if (nextIndex !== -1 && focusable[nextIndex]) {
          event.preventDefault();
          focusable[nextIndex].focus();
        }
      }
    });

    if (typeof window !== "undefined" && window.matchMedia) {
      var mq = window.matchMedia(DESKTOP_MEDIA_QUERY);
      var onMediaChange = function () {
        if (_isDesktop() && drawerOpen) {
          closeDrawer(false);
        }
      };
      if (typeof mq.addEventListener === "function") {
        mq.addEventListener("change", onMediaChange);
      }
    }
  }

  function initStudyTracking() {
    var shell = document.querySelector("[data-course-shell]");
    var courseSlug = shell ? shell.getAttribute("data-course-slug") : null;
    if (!courseSlug) {
      return;
    }

    var storageKey = buildStudyStorageKey(courseSlug);
    var state = parseStudyState(_readStorage(storageKey));

    var visitMarker = document.querySelector("[data-mark-session-visited]");
    if (visitMarker) {
      var visitedId = visitMarker.getAttribute("data-mark-session-visited");
      if (visitedId) {
        state = markSessionVisited(state, visitedId);
        _writeStorage(storageKey, JSON.stringify(state));
      }
    }

    var sessionRows = Array.prototype.slice.call(document.querySelectorAll("[data-study-session-id]"));
    var summaryEl = document.querySelector("[data-study-summary]");
    if (!sessionRows.length && !summaryEl) {
      return;
    }

    var sessionIds = sessionRows.map(function (el) {
      return el.getAttribute("data-study-session-id") || "";
    }).filter(Boolean);

    var render = function () {
      var visitedSet = {};
      var completedSet = {};
      state.visited.forEach(function (id) {
        visitedSet[id] = true;
      });
      state.completed.forEach(function (id) {
        completedSet[id] = true;
      });

      sessionRows.forEach(function (row) {
        var sessionId = row.getAttribute("data-study-session-id") || "";
        var isCompleted = Boolean(completedSet[sessionId]);
        var isVisited = Boolean(visitedSet[sessionId]);
        row.setAttribute("data-study-state", isCompleted ? "completed" : (isVisited ? "visited" : "new"));

        var badge = row.querySelector("[data-study-badge]");
        if (badge) {
          var labelCompleted = badge.getAttribute("data-label-completed") || "Completed";
          var labelVisited = badge.getAttribute("data-label-visited") || "Visited";
          if (isCompleted) {
            badge.textContent = labelCompleted;
            badge.hidden = false;
            badge.classList.add("is-completed");
          } else if (isVisited) {
            badge.textContent = labelVisited;
            badge.hidden = false;
            badge.classList.remove("is-completed");
          } else {
            badge.textContent = "";
            badge.hidden = true;
            badge.classList.remove("is-completed");
          }
        }

        var toggleBtn = row.querySelector("[data-study-toggle]");
        if (toggleBtn) {
          toggleBtn.setAttribute("aria-pressed", isCompleted ? "true" : "false");
          var textEl = toggleBtn.querySelector("[data-study-toggle-text]");
          var label = toggleBtn.getAttribute(isCompleted ? "data-label-unmark" : "data-label-mark");
          if (textEl && label) {
            textEl.textContent = label;
          }
        }
      });

      if (summaryEl) {
        var summary = summarizeStudyState(state, sessionIds);
        var template = summaryEl.getAttribute("data-summary-template") || "{completed}/{total} completed · {visited} visited";
        summaryEl.textContent = template
          .replace("{completed}", String(summary.completedCount))
          .replace("{visited}", String(summary.visitedCount))
          .replace("{total}", String(summary.totalCount));
      }
    };

    sessionRows.forEach(function (row) {
      var sessionId = row.getAttribute("data-study-session-id") || "";
      var toggleBtn = row.querySelector("[data-study-toggle]");
      if (toggleBtn && sessionId) {
        toggleBtn.addEventListener("click", function () {
          state = toggleSessionCompleted(state, sessionId);
          _writeStorage(storageKey, JSON.stringify(state));
          render();
        });
      }
    });

    render();
  }

  function init() {
    initCourseSidebar();
    initStudyTracking();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init);
    } else {
      init();
    }
  }

  return {
    SIDEBAR_STORAGE_KEY: SIDEBAR_STORAGE_KEY,
    STUDY_STORAGE_PREFIX: STUDY_STORAGE_PREFIX,
    resolveSidebarCollapsed: resolveSidebarCollapsed,
    buildStudyStorageKey: buildStudyStorageKey,
    parseStudyState: parseStudyState,
    markSessionVisited: markSessionVisited,
    toggleSessionCompleted: toggleSessionCompleted,
    summarizeStudyState: summarizeStudyState,
    resolveNextFocusIndex: resolveNextFocusIndex,
    initCourseSidebar: initCourseSidebar,
    initStudyTracking: initStudyTracking,
  };
});
