/* PolyMD Swiss Academic Studio — Assessments URL deep-linking, Cohort Report
 * navigation, and accessible leaderboard sorting (offline, dual-mode UMD).
 */

(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDAssessmentsUI = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var DEFAULT_SORT_DIRECTIONS = {
    rank: "ascending",
    name: "ascending",
    score: "descending",
    bonus: "descending",
  };

  function _normalizeList(list) {
    if (!Array.isArray(list)) {
      return [];
    }
    var out = [];
    for (var i = 0; i < list.length; i += 1) {
      var item = String(list[i] || "").trim();
      if (item && out.indexOf(item) === -1) {
        out.push(item);
      }
    }
    return out;
  }

  function _foldName(value) {
    var text = String(value || "").trim().toLowerCase();
    if (text && typeof text.normalize === "function") {
      text = text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
    }
    return text;
  }

  function _toNumber(value) {
    var num = Number(value);
    return Number.isFinite(num) ? num : 0;
  }

  function _formatTemplate(template, values) {
    return String(template || "").replace(/\{(\w+)\}/g, function (_match, key) {
      return Object.prototype.hasOwnProperty.call(values, key) ? String(values[key]) : "";
    });
  }

  function resolveAssessmentState(options) {
    var opts = options || {};
    var availableViews = _normalizeList(opts.availableViews);
    var validTeamIds = _normalizeList(opts.validTeamIds);
    var params = new URLSearchParams(opts.search || "");
    var rawView = (params.get("view") || "").trim();
    var rawTeam = (params.get("team") || "").trim();

    var hasValidView = rawView && availableViews.indexOf(rawView) !== -1;
    var hasValidTeam = rawTeam && validTeamIds.indexOf(rawTeam) !== -1;
    var hasReports = availableViews.indexOf("reports") !== -1;

    var activeView = "";
    if (hasValidView) {
      activeView = rawView;
    } else if (hasValidTeam && hasReports) {
      activeView = "reports";
    } else if (availableViews.length > 0) {
      activeView = availableViews[0];
    }

    var activeTeam = "overview";
    if (activeView === "reports" && hasValidTeam) {
      activeTeam = rawTeam;
    }

    return {
      view: activeView,
      team: activeTeam,
    };
  }

  function buildAssessmentSearch(options) {
    var opts = options || {};
    var availableViews = _normalizeList(opts.availableViews);
    var validTeamIds = _normalizeList(opts.validTeamIds);
    var params = new URLSearchParams(opts.currentSearch || "");

    var view = String(opts.view || "").trim();
    var team = String(opts.team || "").trim();

    if (view && availableViews.indexOf(view) !== -1) {
      params.set("view", view);
    } else {
      params.delete("view");
    }

    if (
      view === "reports" &&
      team &&
      team !== "overview" &&
      validTeamIds.indexOf(team) !== -1
    ) {
      params.set("team", team);
    } else {
      params.delete("team");
    }

    var qs = params.toString();
    return qs ? "?" + qs : "";
  }

  function nextSortDirection(currentColumn, currentDirection, targetColumn) {
    var col = String(targetColumn || "").trim();
    if (!col) {
      return {
        column: currentColumn || "rank",
        direction: currentDirection === "descending" ? "descending" : "ascending",
      };
    }
    if (col === currentColumn) {
      return {
        column: col,
        direction: currentDirection === "ascending" ? "descending" : "ascending",
      };
    }
    return {
      column: col,
      direction: DEFAULT_SORT_DIRECTIONS[col] || "ascending",
    };
  }

  function _compareNames(a, b) {
    return _foldName(a.name).localeCompare(_foldName(b.name), undefined, {
      sensitivity: "base",
      numeric: true,
    });
  }

  function _compareIds(a, b) {
    return String(a.id || "").localeCompare(String(b.id || ""));
  }

  function sortCohortRows(rows, column, direction) {
    if (!Array.isArray(rows)) {
      return [];
    }
    var dir = direction === "descending" ? -1 : 1;
    var col = String(column || "rank");

    return rows.slice().sort(function (a, b) {
      var cmp = 0;
      if (col === "name") {
        cmp = _compareNames(a, b);
        if (cmp === 0) {
          cmp = _toNumber(a.rank) - _toNumber(b.rank);
        }
      } else if (col === "score") {
        cmp = _toNumber(a.score) - _toNumber(b.score);
        if (cmp === 0) {
          // Higher-ranked (smaller rank number) stays ahead on ties.
          cmp = (_toNumber(a.rank) - _toNumber(b.rank)) * dir;
        }
      } else if (col === "bonus") {
        cmp = _toNumber(a.bonus) - _toNumber(b.bonus);
        if (cmp === 0) {
          cmp = (_toNumber(a.rank) - _toNumber(b.rank)) * dir;
        }
      } else {
        cmp = _toNumber(a.rank) - _toNumber(b.rank);
      }

      if (cmp === 0) {
        cmp = _compareNames(a, b) * dir;
      }
      if (cmp === 0) {
        cmp = _compareIds(a, b) * dir;
      }
      return cmp * dir;
    });
  }

  function resolveAdjacentTeams(teamIds, currentTeamId) {
    var list = _normalizeList(teamIds);
    var idx = list.indexOf(String(currentTeamId || ""));
    if (idx === -1) {
      return {
        prevId: null,
        nextId: null,
        index: -1,
        total: list.length,
      };
    }
    return {
      prevId: idx > 0 ? list[idx - 1] : null,
      nextId: idx < list.length - 1 ? list[idx + 1] : null,
      index: idx,
      total: list.length,
    };
  }

  function _initIcons(win) {
    if (win && win.lucide && typeof win.lucide.createIcons === "function") {
      win.lucide.createIcons();
    }
  }

  function _initKatex(doc, win) {
    if (!doc || !win || typeof win.renderMathInElement !== "function") {
      return;
    }
    var target = doc.getElementById("main-content");
    if (!target) {
      return;
    }
    win.renderMathInElement(target, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "\\[", right: "\\]", display: true },
        { left: "$", right: "$", display: false },
        { left: "\\(", right: "\\)", display: false },
      ],
      throwOnError: false,
    });
  }

  function _renderMermaidIn(container, doc, win, forceRerender) {
    if (!container || !doc || !win || !win.mermaid) {
      return;
    }
    var allDiagrams = Array.prototype.slice.call(container.querySelectorAll(".mermaid"));
    if (!allDiagrams.length) {
      return;
    }
    var visible = allDiagrams.filter(function (el) {
      if (forceRerender) {
        return !el.closest("[hidden]");
      }
      return !el.closest("[hidden]") && !el.hasAttribute("data-processed");
    });
    if (!visible.length) {
      return;
    }
    var isDark = doc.documentElement.getAttribute("data-theme") === "dark";
    var nextTheme = isDark ? "dark" : "neutral";
    visible.forEach(function (el) {
      if (!el.hasAttribute("data-mermaid-source")) {
        el.setAttribute("data-mermaid-source", el.textContent || "");
      } else if (forceRerender) {
        el.removeAttribute("data-processed");
        el.textContent = el.getAttribute("data-mermaid-source") || "";
      }
    });
    win.mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: nextTheme,
    });
    win.mermaid.run({ nodes: visible });
  }

  function _parseDataList(el, attrName) {
    var raw = el.getAttribute(attrName) || "";
    if (!raw.trim()) {
      return [];
    }
    return _normalizeList(raw.split(","));
  }

  function _initCohortSorting(explorer, win) {
    var table = explorer.querySelector("[data-cohort-leaderboard]");
    if (!table) {
      return;
    }
    var tbody = table.querySelector("tbody");
    if (!tbody) {
      return;
    }
    var headers = Array.prototype.slice.call(table.querySelectorAll("th[data-sort-col]"));
    var statusEl = explorer.querySelector("[data-sort-status]");
    var announceTemplate =
      table.getAttribute("data-label-sorted") || "Sorted by {column}, {direction}";
    var ascLabel = table.getAttribute("data-label-asc") || "ascending";
    var descLabel = table.getAttribute("data-label-desc") || "descending";

    var currentColumn = "rank";
    var currentDirection = "ascending";

    var updateHeaderState = function () {
      headers.forEach(function (th) {
        var col = th.getAttribute("data-sort-col");
        var isActive = col === currentColumn;
        var nextAria = isActive ? currentDirection : "none";
        th.setAttribute("aria-sort", nextAria);
        var icon = th.querySelector("[data-sort-icon]");
        if (icon) {
          var iconName = "arrow-up-down";
          if (isActive) {
            iconName = currentDirection === "ascending" ? "arrow-up" : "arrow-down";
          }
          icon.setAttribute("data-lucide", iconName);
        }
      });
      _initIcons(win);
    };

    var applySort = function (targetColumn, announce) {
      var next = nextSortDirection(currentColumn, currentDirection, targetColumn);
      currentColumn = next.column;
      currentDirection = next.direction;

      var rowRecords = Array.prototype.slice
        .call(tbody.querySelectorAll("tr[data-sort-row]"))
        .map(function (tr) {
          return {
            el: tr,
            id: tr.getAttribute("data-team-id") || "",
            rank: _toNumber(tr.getAttribute("data-sort-rank")),
            name: tr.getAttribute("data-sort-name") || "",
            score: _toNumber(tr.getAttribute("data-sort-score")),
            bonus: _toNumber(tr.getAttribute("data-sort-bonus")),
          };
        });

      var sorted = sortCohortRows(rowRecords, currentColumn, currentDirection);
      sorted.forEach(function (record) {
        tbody.appendChild(record.el);
      });

      updateHeaderState();

      if (announce && statusEl) {
        var activeTh = headers.find(function (th) {
          return th.getAttribute("data-sort-col") === currentColumn;
        });
        var colLabel = activeTh
          ? activeTh.getAttribute("data-sort-label") || currentColumn
          : currentColumn;
        var dirLabel = currentDirection === "descending" ? descLabel : ascLabel;
        statusEl.textContent = _formatTemplate(announceTemplate, {
          column: colLabel,
          direction: dirLabel,
        });
      }
    };

    headers.forEach(function (th) {
      var trigger = th.querySelector("[data-sort-trigger]");
      var col = th.getAttribute("data-sort-col");
      if (!trigger || !col) {
        return;
      }
      trigger.addEventListener("click", function () {
        applySort(col, true);
      });
    });
  }

  function initAssessmentsUI(doc, win) {
    var safeDoc = doc || (typeof document !== "undefined" ? document : null);
    var safeWin = win || (typeof window !== "undefined" ? window : null);
    if (!safeDoc || !safeWin) {
      return;
    }

    var root = safeDoc.querySelector("[data-assessments-root]");
    if (!root) {
      return;
    }

    var availableViews = _parseDataList(root, "data-available-views");
    var validTeamIds = _parseDataList(root, "data-valid-teams");
    var tabs = Array.prototype.slice.call(root.querySelectorAll("[data-client-tab]"));
    var panels = Array.prototype.slice.call(root.querySelectorAll("[data-client-panel]"));
    var explorer = root.querySelector("[data-cohort-explorer]");
    var panes = explorer
      ? Array.prototype.slice.call(explorer.querySelectorAll("[data-cohort-pane]"))
      : [];

    var state = {
      view: root.getAttribute("data-active-view") || availableViews[0] || "",
      team: root.getAttribute("data-active-team") || "overview",
    };

    var syncUrl = function (pushHistory) {
      if (!pushHistory || !safeWin.history || typeof safeWin.history.pushState !== "function") {
        return;
      }
      var nextSearch = buildAssessmentSearch({
        currentSearch: safeWin.location.search,
        view: state.view,
        team: state.team,
        availableViews: availableViews,
        validTeamIds: validTeamIds,
      });
      var nextUrl = safeWin.location.pathname + nextSearch + safeWin.location.hash;
      var currentUrl = safeWin.location.pathname + safeWin.location.search + safeWin.location.hash;
      if (nextUrl !== currentUrl) {
        safeWin.history.pushState({ view: state.view, team: state.team }, "", nextUrl);
      }
    };

    var applyTeamPane = function (teamId, options) {
      if (!panes.length) {
        return;
      }
      var opts = options || {};
      var normalized =
        teamId && teamId !== "overview" && validTeamIds.indexOf(teamId) !== -1
          ? teamId
          : "overview";
      state.team = normalized;

      panes.forEach(function (pane) {
        var isTarget = pane.getAttribute("data-cohort-pane") === normalized;
        pane.hidden = !isTarget;
        if (isTarget) {
          _renderMermaidIn(pane, safeDoc, safeWin, false);
          if (opts.focusHeading) {
            var heading = pane.querySelector("h3");
            if (heading) {
              heading.setAttribute("tabindex", "-1");
              heading.focus();
            }
          }
        }
      });

      if (explorer) {
        explorer.querySelectorAll("[data-cohort-team-select]").forEach(function (sel) {
          var paneParent = sel.closest("[data-cohort-pane]");
          if (paneParent) {
            sel.value = paneParent.getAttribute("data-cohort-pane") || normalized;
          } else if (normalized !== "overview") {
            sel.value = normalized;
          }
        });
      }
    };

    var applyState = function (nextView, nextTeam, options) {
      var opts = options || {};
      var view =
        nextView && availableViews.indexOf(nextView) !== -1
          ? nextView
          : availableViews[0] || "";
      state.view = view;

      tabs.forEach(function (tab) {
        var isActive = tab.getAttribute("data-client-tab") === view;
        tab.classList.toggle("is-active", isActive);
        tab.setAttribute("aria-selected", isActive ? "true" : "false");
        tab.setAttribute("tabindex", isActive ? "0" : "-1");
      });

      panels.forEach(function (panel) {
        var isActive = panel.getAttribute("data-client-panel") === view;
        panel.hidden = !isActive;
        if (isActive) {
          _renderMermaidIn(panel, safeDoc, safeWin, false);
        }
      });

      var teamToShow = view === "reports" ? nextTeam : "overview";
      applyTeamPane(teamToShow, { focusHeading: Boolean(opts.focusHeading) });
      syncUrl(Boolean(opts.pushHistory));
    };

    // Level-1 Assessment tabs (click + WAI-ARIA roving keyboard navigation).
    tabs.forEach(function (tab, index) {
      tab.addEventListener("click", function () {
        var key = tab.getAttribute("data-client-tab");
        if (key) {
          applyState(key, "overview", { pushHistory: true });
        }
      });

      tab.addEventListener("keydown", function (event) {
        var nextIndex = -1;
        if (event.key === "ArrowRight") {
          nextIndex = (index + 1) % tabs.length;
        } else if (event.key === "ArrowLeft") {
          nextIndex = (index - 1 + tabs.length) % tabs.length;
        } else if (event.key === "Home") {
          nextIndex = 0;
        } else if (event.key === "End") {
          nextIndex = tabs.length - 1;
        }
        if (nextIndex !== -1) {
          event.preventDefault();
          var targetTab = tabs[nextIndex];
          var targetKey = targetTab.getAttribute("data-client-tab");
          targetTab.focus();
          if (targetKey) {
            applyState(targetKey, "overview", { pushHistory: true });
          }
        }
      });
    });

    // Level-2 Cohort Report navigation.
    if (explorer) {
      explorer.querySelectorAll("[data-cohort-jump]").forEach(function (trigger) {
        trigger.addEventListener("click", function (event) {
          var targetId = trigger.getAttribute("data-cohort-jump");
          if (targetId) {
            event.preventDefault();
            applyState("reports", targetId, { pushHistory: true, focusHeading: true });
          }
        });
      });

      explorer.querySelectorAll("[data-cohort-overview-btn]").forEach(function (btn) {
        btn.addEventListener("click", function (event) {
          event.preventDefault();
          applyState("reports", "overview", { pushHistory: true });
          var tableHeading = explorer.querySelector("[data-cohort-leaderboard-heading]");
          if (tableHeading) {
            tableHeading.setAttribute("tabindex", "-1");
            tableHeading.focus();
          }
        });
      });

      explorer.querySelectorAll("[data-cohort-team-select]").forEach(function (selectEl) {
        selectEl.addEventListener("change", function () {
          var selectedTeam = selectEl.value;
          if (selectedTeam) {
            applyState("reports", selectedTeam, { pushHistory: true, focusHeading: true });
          }
        });
      });

      explorer.querySelectorAll("[data-cohort-prev-btn], [data-cohort-next-btn]").forEach(
        function (btn) {
          btn.addEventListener("click", function () {
            var targetId = btn.getAttribute("data-target-team");
            if (targetId && !btn.disabled) {
              applyState("reports", targetId, { pushHistory: true, focusHeading: true });
            }
          });
        }
      );

      _initCohortSorting(explorer, safeWin);
    }

    // Browser Back/Forward synchronization.
    safeWin.addEventListener("popstate", function () {
      var resolved = resolveAssessmentState({
        search: safeWin.location.search,
        availableViews: availableViews,
        validTeamIds: validTeamIds,
      });
      applyState(resolved.view, resolved.team, { pushHistory: false });
    });

    // Offline rich-asset initialization (KaTeX + Mermaid + theme re-render).
    _initIcons(safeWin);
    _initKatex(safeDoc, safeWin);
    _renderMermaidIn(root, safeDoc, safeWin, false);

    if (safeWin.mermaid && typeof safeWin.MutationObserver === "function") {
      var lastTheme = safeDoc.documentElement.getAttribute("data-theme") || "light";
      var observer = new safeWin.MutationObserver(function () {
        var nextTheme = safeDoc.documentElement.getAttribute("data-theme") || "light";
        if (nextTheme !== lastTheme) {
          lastTheme = nextTheme;
          _renderMermaidIn(root, safeDoc, safeWin, true);
        }
      });
      observer.observe(safeDoc.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
      });
    }
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", function () {
        initAssessmentsUI(document, window);
      });
    } else {
      initAssessmentsUI(document, window);
    }
  }

  return {
    resolveAssessmentState: resolveAssessmentState,
    buildAssessmentSearch: buildAssessmentSearch,
    nextSortDirection: nextSortDirection,
    sortCohortRows: sortCohortRows,
    resolveAdjacentTeams: resolveAdjacentTeams,
    initAssessmentsUI: initAssessmentsUI,
  };
});
