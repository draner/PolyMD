/* PolyMD Swiss Academic Studio — Course Admin Console Controller (UMD, offline). */

(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDAdminCourse = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var OPTION_LETTERS = ["A", "B", "C", "D"];
  var BUCKET_KEYS = ["0_49", "50_74", "75_89", "90_100"];
  var VALID_SECTIONS = { drip: true, analytics: true, sync: true };
  var VALID_TABS = { quiz: true, gradebook: true, submissions: true };
  var VALID_AGGREGATIONS = { best: true, latest: true, first: true };
  var STATUS_BADGE_CLASSES = {
    ok: "sas-badge sas-badge-success",
    local: "sas-badge sas-badge-info",
    error: "sas-badge sas-badge-danger",
    never: "sas-badge",
  };

  function fmt(template, params) {
    return Object.keys(params || {}).reduce(function (acc, key) {
      return acc.replace(new RegExp("\\{" + key + "\\}", "g"), String(params[key]));
    }, template || "");
  }

  function foldText(str) {
    var s = String(str || "").toLowerCase();
    if (typeof s.normalize === "function") {
      s = s.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    }
    return s;
  }

  /* Pure URL-state helpers (tested via node --test). */
  function parseAdminUrlState(search) {
    var params = new URLSearchParams(search || "");
    var rawSection = String(params.get("section") || "").trim().toLowerCase();
    var rawTab = String(params.get("tab") || "").trim().toLowerCase();
    var rawAgg = String(params.get("aggregation") || "").trim().toLowerCase();

    var tab = VALID_TABS[rawTab] ? rawTab : "quiz";
    var section;
    if (VALID_SECTIONS[rawSection]) {
      section = rawSection;
    } else if (VALID_TABS[rawTab]) {
      section = "analytics";
    } else {
      section = "drip";
    }
    var aggregation = VALID_AGGREGATIONS[rawAgg] ? rawAgg : "best";
    return {
      section: section,
      tab: tab,
      aggregation: aggregation,
    };
  }

  function buildAdminUrl(currentHref, patch) {
    var url = new URL(currentHref);
    var changes = patch || {};
    if (Object.prototype.hasOwnProperty.call(changes, "section")) {
      if (changes.section && VALID_SECTIONS[changes.section]) {
        url.searchParams.set("section", changes.section);
      } else if (changes.section === null) {
        url.searchParams.delete("section");
      }
    }
    if (Object.prototype.hasOwnProperty.call(changes, "tab")) {
      if (changes.tab && VALID_TABS[changes.tab]) {
        url.searchParams.set("tab", changes.tab);
      } else if (changes.tab === null) {
        url.searchParams.delete("tab");
      }
    }
    if (Object.prototype.hasOwnProperty.call(changes, "aggregation")) {
      if (changes.aggregation && VALID_AGGREGATIONS[changes.aggregation]) {
        url.searchParams.set("aggregation", changes.aggregation);
      } else if (changes.aggregation === null) {
        url.searchParams.delete("aggregation");
      }
    }
    return url.toString();
  }

  /* Pure Gradebook sorting helpers (tested via node --test). */
  function nextSortState(currentKey, currentDir, clickedKey) {
    if (currentKey === clickedKey) {
      return {
        key: clickedKey,
        dir: currentDir === "asc" ? "desc" : "asc",
      };
    }
    return {
      key: clickedKey,
      dir: clickedKey === "student" ? "asc" : "desc",
    };
  }

  function getSortValue(row, sortKey) {
    if (!row || typeof row !== "object") {
      return null;
    }
    if (sortKey === "student") {
      return foldText(row.student_name || row.student_key || "");
    }
    if (sortKey === "completed") {
      return typeof row.completed === "number" ? row.completed : null;
    }
    if (sortKey === "avg_attempted_pct") {
      return typeof row.avg_attempted_pct === "number" ? row.avg_attempted_pct : null;
    }
    if (sortKey === "avg_all_pct") {
      return typeof row.avg_all_pct === "number" ? row.avg_all_pct : null;
    }
    if (sortKey === "cohort_report_score") {
      return typeof row.cohort_report_score === "number" ? row.cohort_report_score : null;
    }
    if (typeof sortKey === "string" && sortKey.indexOf("quiz:") === 0) {
      var qid = sortKey.slice(5);
      var cell = row.scores && row.scores[qid] ? row.scores[qid] : null;
      if (cell && typeof cell.percentage === "number") {
        return cell.percentage;
      }
      if (cell && typeof cell.score === "number") {
        return cell.score;
      }
      return null;
    }
    return null;
  }

  function compareGradebookRows(a, b, sortKey, dir) {
    var va = getSortValue(a, sortKey);
    var vb = getSortValue(b, sortKey);
    var aNull = va === null || va === undefined || (typeof va === "number" && isNaN(va));
    var bNull = vb === null || vb === undefined || (typeof vb === "number" && isNaN(vb));

    // Null / missing values always stay at the bottom regardless of sort direction.
    if (aNull && bNull) {
      return foldText(a.student_key).localeCompare(foldText(b.student_key));
    }
    if (aNull) {
      return 1;
    }
    if (bNull) {
      return -1;
    }

    var cmp = 0;
    if (typeof va === "number" && typeof vb === "number") {
      cmp = va - vb;
    } else {
      cmp = String(va).localeCompare(String(vb));
    }
    if (cmp === 0) {
      return foldText(a.student_key).localeCompare(foldText(b.student_key));
    }
    return dir === "desc" ? -cmp : cmp;
  }

  function sortGradebookRows(rows, sortKey, dir) {
    if (!Array.isArray(rows)) {
      return [];
    }
    return rows.slice().sort(function (a, b) {
      return compareGradebookRows(a, b, sortKey || "student", dir === "desc" ? "desc" : "asc");
    });
  }

  /* DOM helpers. */
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined && text !== null) {
      node.textContent = String(text);
    }
    return node;
  }

  function refreshIcons(scope) {
    if (
      typeof window !== "undefined" &&
      window.lucide &&
      typeof window.lucide.createIcons === "function"
    ) {
      try {
        window.lucide.createIcons(scope ? { root: scope } : undefined);
      } catch (_err) {
        // Ignore icon hydration errors in minimal environments.
      }
    }
  }

  function showSuccess(feedbackEl, message, labels) {
    if (
      typeof window !== "undefined" &&
      window.PolyMDFeedback &&
      typeof window.PolyMDFeedback.toast === "function"
    ) {
      window.PolyMDFeedback.toast(message, {
        type: "success",
        dismissLabel: (labels && labels.dismiss_label) || undefined,
      });
      return;
    }
    if (!feedbackEl) {
      return;
    }
    feedbackEl.textContent = "";
    feedbackEl.hidden = false;
    feedbackEl.setAttribute("role", "status");
    feedbackEl.appendChild(el("div", "sas-alert sas-alert-success", message));
  }

  function showError(feedbackEl, message, labels) {
    if (
      typeof window !== "undefined" &&
      window.PolyMDFeedback &&
      typeof window.PolyMDFeedback.alert === "function"
    ) {
      window.PolyMDFeedback.alert(message, {
        type: "error",
        container: document.getElementById("sas-alert-region") || null,
        dismissLabel: (labels && labels.dismiss_label) || undefined,
      });
      return;
    }
    if (!feedbackEl) {
      return;
    }
    feedbackEl.textContent = "";
    feedbackEl.hidden = false;
    feedbackEl.setAttribute("role", "alert");
    feedbackEl.appendChild(el("div", "sas-alert sas-alert-error", message));
  }

  function updateDripSummaryUi(root, labels, summary) {
    if (!summary || typeof summary !== "object") {
      return;
    }
    var summaryEl = document.querySelector("[data-drip-summary-text]");
    if (summaryEl) {
      var tpl = summaryEl.getAttribute("data-summary-template");
      if (tpl) {
        summaryEl.textContent = fmt(tpl, {
          unlocked: summary.unlocked,
          total: summary.total,
          percentage: summary.percentage,
        });
      }
    }
    var kpiPct = root.querySelector("[data-kpi-drip-pct]");
    if (kpiPct) {
      kpiPct.textContent = String(summary.percentage) + "%";
    }
    var kpiSub = root.querySelector("[data-kpi-drip-sub]");
    if (kpiSub) {
      kpiSub.textContent = fmt(labels.drip_kpi_sub || "{unlocked} / {total} items", {
        unlocked: summary.unlocked,
        total: summary.total,
      });
    }
  }

  function syncSidebarSessionState(sessionId, isOpen) {
    if (typeof document === "undefined" || !sessionId) {
      return;
    }
    var links = document.querySelectorAll("[data-sidebar-session-state]");
    Array.prototype.forEach.call(links, function (link) {
      if (link.getAttribute("data-session-id") !== sessionId) {
        return;
      }
      var state = isOpen ? "open" : "locked";
      link.setAttribute("data-sidebar-session-state", state);
      link.classList.toggle("is-locked", !isOpen);

      var iconWrap = link.querySelector(".sas-sidebar-session-icon");
      if (iconWrap) {
        iconWrap.textContent = "";
        var icon = document.createElement("i");
        icon.setAttribute("data-lucide", isOpen ? "book-open" : "lock");
        icon.className = isOpen ? "sas-sidebar-icon-open" : "sas-sidebar-icon-locked";
        iconWrap.appendChild(icon);
        refreshIcons(iconWrap);
      }

      var metaSr = link.querySelector(".sas-sidebar-state-meta .sr-only");
      if (metaSr) {
        var openLabel = link.getAttribute("data-label-open") || "Open";
        var lockedLabel = link.getAttribute("data-label-locked") || "Locked";
        metaSr.textContent = " — " + (isOpen ? openLabel : lockedLabel);
      }
    });
  }

  function syncSidebarFromMatrix(matrix) {
    if (!matrix || typeof matrix !== "object") {
      return;
    }
    Object.keys(matrix).forEach(function (sid) {
      var row = matrix[sid];
      if (!row || typeof row !== "object") {
        return;
      }
      var isOpen = Object.keys(row).some(function (ct) {
        return Boolean(row[ct]);
      });
      syncSidebarSessionState(sid, isOpen);
    });
  }

  function syncSidebarFromRowPills(root, sessionId) {
    if (!root || !sessionId) {
      return;
    }
    var buttons = root.querySelectorAll("button[data-drip-toggle]");
    var anyOpen = false;
    Array.prototype.forEach.call(buttons, function (btn) {
      if (btn.getAttribute("data-session-id") === sessionId && btn.getAttribute("aria-pressed") === "true") {
        anyOpen = true;
      }
    });
    syncSidebarSessionState(sessionId, anyOpen);
  }

  function applyPillState(btn, contentType, visible, labels) {
    btn.className = "sas-drip-pill " + (visible ? "is-on-" + contentType : "is-off");
    btn.setAttribute("aria-pressed", visible ? "true" : "false");
    var labelEl = btn.querySelector("[data-drip-pill-label]");
    var labelText = visible
      ? labels.drip_published || "Published"
      : labels.drip_hidden || "Hidden";
    if (labelEl) {
      labelEl.textContent = labelText;
    } else {
      btn.textContent = labelText;
    }
    var existingIcon = btn.querySelector("svg, [data-drip-pill-icon]");
    if (existingIcon && typeof document !== "undefined") {
      var replacement = document.createElement("i");
      replacement.setAttribute("data-lucide", visible ? "eye" : "eye-off");
      replacement.setAttribute("data-drip-pill-icon", "");
      replacement.setAttribute("aria-hidden", "true");
      existingIcon.replaceWith(replacement);
      refreshIcons(btn);
    }
  }

  function applyMatrixToPills(root, matrix, labels) {
    if (!matrix || typeof matrix !== "object") {
      return;
    }
    root.querySelectorAll("button[data-drip-toggle]").forEach(function (btn) {
      var sid = btn.getAttribute("data-session-id") || "";
      var ct = btn.getAttribute("data-content-type") || "";
      if (sid && ct && matrix[sid] && typeof matrix[sid][ct] === "boolean") {
        applyPillState(btn, ct, matrix[sid][ct], labels);
      }
    });
  }

  function initDripControls(root, feedbackEl, labels) {
    root.querySelectorAll("button[data-drip-toggle]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var url = btn.getAttribute("data-toggle-url") || "";
        var sid = btn.getAttribute("data-session-id") || "";
        var ct = btn.getAttribute("data-content-type") || "";
        var current = btn.getAttribute("aria-pressed") === "true";
        var desired = !current;
        btn.disabled = true;
        try {
          var resp = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sid, content_type: ct, is_visible: desired }),
          });
          var data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            showError(feedbackEl, data.detail || labels.toggle_error || "Update failed.", labels);
            return;
          }
          applyPillState(btn, ct, Boolean(data.is_visible), labels);
          syncSidebarFromRowPills(root, sid);
          updateDripSummaryUi(root, labels, data.summary);
          showSuccess(feedbackEl, labels.toggle_updated || "Visibility updated.", labels);
        } catch (_err) {
          showError(feedbackEl, labels.toggle_error || "Update failed.", labels);
        } finally {
          btn.disabled = false;
        }
      });
    });

    root.querySelectorAll("button[data-drip-row-toggle]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var url = btn.getAttribute("data-toggle-session-url") || "";
        var sid = btn.getAttribute("data-session-id") || "";
        var sessionTitle = btn.getAttribute("data-session-title") || sid;
        var desired = btn.getAttribute("data-is-visible") === "true";
        if (!url || !sid) {
          return;
        }
        btn.disabled = true;
        try {
          var resp = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sid, is_visible: desired }),
          });
          var data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            showError(feedbackEl, data.detail || labels.toggle_error || "Update failed.", labels);
            return;
          }
          applyMatrixToPills(root, data.matrix, labels);
          syncSidebarFromMatrix(data.matrix);
          updateDripSummaryUi(root, labels, data.summary);
          showSuccess(
            feedbackEl,
            fmt(labels.row_toggle_updated || "Session visibility updated ({session}).", {
              session: sessionTitle,
            }),
            labels
          );
        } catch (_err) {
          showError(feedbackEl, labels.toggle_error || "Update failed.", labels);
        } finally {
          btn.disabled = false;
        }
      });
    });

    root.querySelectorAll("[data-admin-drip-bulk]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        var url = btn.getAttribute("data-admin-drip-bulk") || "";
        btn.disabled = true;
        try {
          var resp = await fetch(url, { method: "POST" });
          var data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            showError(feedbackEl, data.detail || labels.toggle_error || "Update failed.", labels);
            return;
          }
          applyMatrixToPills(root, data.matrix, labels);
          syncSidebarFromMatrix(data.matrix);
          updateDripSummaryUi(root, labels, data.summary);
          showSuccess(feedbackEl, labels.toggle_updated || "Visibility updated.", labels);
        } catch (_err) {
          showError(feedbackEl, labels.toggle_error || "Update failed.", labels);
        } finally {
          btn.disabled = false;
        }
      });
    });

    var importForm = root.querySelector("form[data-admin-drip-import-form]");
    if (importForm) {
      importForm.addEventListener("submit", async function (event) {
        event.preventDefault();
        var textarea = importForm.querySelector('textarea[name="matrix_json"]');
        var parsed;
        try {
          parsed = JSON.parse(textarea ? textarea.value : "");
        } catch (_err) {
          showError(feedbackEl, labels.import_error || "Invalid JSON payload.", labels);
          return;
        }
        try {
          var resp = await fetch(importForm.getAttribute("action") || "", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(parsed),
          });
          var data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            showError(
              feedbackEl,
              data.detail || labels.import_error || "Invalid JSON payload.",
              labels
            );
            return;
          }
          applyMatrixToPills(root, data.matrix, labels);
          syncSidebarFromMatrix(data.matrix);
          updateDripSummaryUi(root, labels, data.summary);
          showSuccess(feedbackEl, labels.import_success || "Imported.", labels);
        } catch (_err) {
          showError(feedbackEl, labels.import_error || "Invalid JSON payload.", labels);
        }
      });
    }
  }

  function initSyncButton(root, feedbackEl, labels) {
    var buttons = root.querySelectorAll("[data-sync-trigger]");
    Array.prototype.forEach.call(buttons, function (btn) {
      btn.addEventListener("click", async function () {
        var url = btn.getAttribute("data-sync-url") || "";
        var slug = btn.getAttribute("data-sync-slug") || "";
        var labelDefault = btn.getAttribute("data-label-default") || btn.textContent;
        var labelBusy = btn.getAttribute("data-label-busy") || "Syncing...";
        var labelSuccess = btn.getAttribute("data-label-success") || "Sync completed ({status}).";
        var labelError = btn.getAttribute("data-label-error") || "Sync failed: {error}";
        if (!url) {
          return;
        }
        btn.disabled = true;
        btn.setAttribute("aria-busy", "true");
        var labelSpan = btn.querySelector("[data-sync-btn-label]");
        if (labelSpan) {
          labelSpan.textContent = labelBusy;
        }
        try {
          var resp = await fetch(url, {
            method: "POST",
            headers: { Accept: "application/json" },
          });
          var data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            showError(
              feedbackEl,
              fmt(labelError, { error: data.detail || resp.statusText || "HTTP " + resp.status }),
              labels
            );
            return;
          }
          var statusBadge = root.querySelector('[data-sync-status="' + slug + '"]');
          if (statusBadge && data.status) {
            var sLabels = {};
            try {
              sLabels = JSON.parse(statusBadge.getAttribute("data-status-labels") || "{}") || {};
            } catch (_err) {
              sLabels = {};
            }
            statusBadge.className = STATUS_BADGE_CLASSES[data.status] || "sas-badge";
            statusBadge.textContent = sLabels[data.status] || data.status;
          }
          var commitEl = root.querySelector('[data-sync-commit="' + slug + '"]');
          if (commitEl) {
            commitEl.textContent = data.commit_sha ? String(data.commit_sha).slice(0, 7) : "—";
          }
          var timeEl = root.querySelector('[data-sync-time="' + slug + '"]');
          if (timeEl) {
            timeEl.textContent = data.synced_at
              ? String(data.synced_at).slice(0, 19).replace("T", " ")
              : "—";
          }
          var errBox = root.querySelector("[data-sync-error-box]");
          var errText = root.querySelector('[data-sync-error="' + slug + '"]');
          var noErr = root.querySelector("[data-sync-no-error]");
          if (data.last_error) {
            if (errText) {
              errText.textContent = data.last_error;
            }
            if (errBox) {
              errBox.hidden = false;
            }
            if (noErr) {
              noErr.hidden = true;
            }
            showError(feedbackEl, fmt(labelError, { error: data.last_error }), labels);
          } else {
            if (errText) {
              errText.textContent = "";
            }
            if (errBox) {
              errBox.hidden = true;
            }
            if (noErr) {
              noErr.hidden = false;
            }
            showSuccess(feedbackEl, fmt(labelSuccess, { status: data.status }), labels);
          }
        } catch (err) {
          showError(
            feedbackEl,
            fmt(labelError, { error: err && err.message ? err.message : "Network error" }),
            labels
          );
        } finally {
          btn.disabled = false;
          btn.removeAttribute("aria-busy");
          if (labelSpan) {
            labelSpan.textContent = labelDefault;
          }
        }
      });
    });
  }

  function bindTablistKeyboard(tablist, tabs, onActivate) {
    if (!tablist || !tabs.length) {
      return;
    }
    tablist.addEventListener("keydown", function (event) {
      var idx = tabs.indexOf(document.activeElement);
      if (idx === -1) {
        return;
      }
      var next = -1;
      if (event.key === "ArrowRight") {
        next = (idx + 1) % tabs.length;
      } else if (event.key === "ArrowLeft") {
        next = (idx - 1 + tabs.length) % tabs.length;
      } else if (event.key === "Home") {
        next = 0;
      } else if (event.key === "End") {
        next = tabs.length - 1;
      }
      if (next !== -1) {
        event.preventDefault();
        onActivate(tabs[next], true);
      }
    });
  }

  function initUrlSyncedNavigation(root) {
    var sectionTabs = Array.from(root.querySelectorAll('[data-admin-section-tab][role="tab"]'));
    var sectionPanels = Array.from(
      root.querySelectorAll('[data-admin-section-panel][role="tabpanel"]')
    );
    var subTabs = Array.from(root.querySelectorAll('[data-admin-tab][role="tab"]'));
    var subPanels = Array.from(root.querySelectorAll('[data-admin-panel][role="tabpanel"]'));

    function applySection(sectionName, moveFocus) {
      var target = VALID_SECTIONS[sectionName] ? sectionName : "drip";
      sectionTabs.forEach(function (tab) {
        var active = tab.getAttribute("data-admin-section-tab") === target;
        tab.setAttribute("aria-selected", active ? "true" : "false");
        tab.setAttribute("tabindex", active ? "0" : "-1");
        if (active && moveFocus) {
          tab.focus();
        }
      });
      sectionPanels.forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-admin-section-panel") !== target;
      });
      return target;
    }

    function applySubTab(tabName, moveFocus) {
      var target = VALID_TABS[tabName] ? tabName : "quiz";
      subTabs.forEach(function (tab) {
        var active = tab.getAttribute("data-admin-tab") === target;
        tab.setAttribute("aria-selected", active ? "true" : "false");
        tab.setAttribute("tabindex", active ? "0" : "-1");
        if (active && moveFocus) {
          tab.focus();
        }
      });
      subPanels.forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-admin-panel") !== target;
      });
      return target;
    }

    function pushUrlPatch(patch) {
      if (
        typeof window !== "undefined" &&
        window.history &&
        typeof window.history.pushState === "function" &&
        window.location &&
        window.location.href
      ) {
        var nextHref = buildAdminUrl(window.location.href, patch);
        if (nextHref !== window.location.href) {
          window.history.pushState({}, "", nextHref);
        }
      }
    }

    sectionTabs.forEach(function (tab) {
      tab.addEventListener("click", function () {
        var nextSection = applySection(tab.getAttribute("data-admin-section-tab"), false);
        pushUrlPatch({
          section: nextSection,
          tab: nextSection === "analytics" ? undefined : null,
        });
      });
    });

    if (sectionTabs.length) {
      bindTablistKeyboard(
        sectionTabs[0].closest('[role="tablist"]'),
        sectionTabs,
        function (targetTab, moveFocus) {
          var nextSection = applySection(
            targetTab.getAttribute("data-admin-section-tab"),
            moveFocus
          );
          pushUrlPatch({
            section: nextSection,
            tab: nextSection === "analytics" ? undefined : null,
          });
        }
      );
    }

    subTabs.forEach(function (tab) {
      tab.addEventListener("click", function () {
        applySection("analytics", false);
        var nextTab = applySubTab(tab.getAttribute("data-admin-tab"), false);
        pushUrlPatch({ section: "analytics", tab: nextTab });
      });
    });

    if (subTabs.length) {
      bindTablistKeyboard(
        subTabs[0].closest('[role="tablist"]'),
        subTabs,
        function (targetTab, moveFocus) {
          applySection("analytics", false);
          var nextTab = applySubTab(targetTab.getAttribute("data-admin-tab"), moveFocus);
          pushUrlPatch({ section: "analytics", tab: nextTab });
        }
      );
    }

    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("popstate", function () {
        var parsed = parseAdminUrlState(window.location ? window.location.search : "");
        applySection(parsed.section, false);
        applySubTab(parsed.tab, false);
      });
    }
  }

  function formatTimestamp(iso) {
    return String(iso || "").slice(0, 19).replace("T", " ");
  }

  function avgBadgeClass(pct) {
    if (pct >= 70) {
      return "sas-badge sas-mono sas-badge-success";
    }
    if (pct >= 50) {
      return "sas-badge sas-mono sas-badge-info";
    }
    return "sas-badge sas-mono sas-badge-danger";
  }

  function accuracyBadgeClass(acc) {
    if (acc >= 70) {
      return "sas-badge sas-badge-success";
    }
    if (acc >= 50) {
      return "sas-badge sas-badge-warning";
    }
    return "sas-badge sas-badge-danger";
  }

  function initAnalyticsApp(root, feedbackEl, labels) {
    var analyticsUrl = root.getAttribute("data-analytics-url") || "";
    var gbCsvBase = root.getAttribute("data-export-gradebook-url") || "";
    var quizCsvBase = root.getAttribute("data-export-quiz-url") || "";
    var jsonBase = root.getAttribute("data-export-json-url") || "";
    var deleteUrlTpl = root.getAttribute("data-delete-url-template") || "";

    var state = {
      aggregation: root.getAttribute("data-aggregation") || "best",
      selectedQuizId: root.getAttribute("data-selected-quiz") || "",
      hasCohort: root.getAttribute("data-has-cohort") === "true",
      excelFr: false,
      gbSearch: "",
      gbSortKey: "student",
      gbSortDir: "asc",
      subFilter: "all",
      data: null,
      pendingDeleteId: null,
      lastDeleteTrigger: null,
    };

    var aggSelect = root.querySelector("[data-aggregation-select]");
    var gbSearchInput = root.querySelector("[data-gb-search]");
    var excelToggle = root.querySelector("[data-excel-fr-toggle]");
    var subFilterSelect = root.querySelector("[data-sub-filter]");
    var modal = document.getElementById("delete-submission-modal");
    var modalCancel = modal ? modal.querySelector("[data-modal-cancel]") : null;
    var modalConfirm = modal ? modal.querySelector("[data-modal-confirm]") : null;

    function updateExportLinks() {
      var gbParams = new URLSearchParams({ aggregation: state.aggregation });
      if (state.excelFr) {
        gbParams.set("delimiter", "semicolon");
        gbParams.set("bom", "true");
      }
      var gbLink = root.querySelector("[data-export-gradebook]");
      if (gbLink && gbCsvBase) {
        gbLink.setAttribute("href", gbCsvBase + "?" + gbParams.toString());
      }

      var quizLink = root.querySelector("[data-export-quiz]");
      if (quizLink && quizCsvBase) {
        if (state.selectedQuizId) {
          var quizParams = new URLSearchParams({
            quiz_id: state.selectedQuizId,
            aggregation: state.aggregation,
          });
          if (state.excelFr) {
            quizParams.set("delimiter", "semicolon");
            quizParams.set("bom", "true");
          }
          quizLink.setAttribute("href", quizCsvBase + "?" + quizParams.toString());
          quizLink.removeAttribute("aria-disabled");
          quizLink.removeAttribute("tabindex");
        } else {
          quizLink.removeAttribute("href");
          quizLink.setAttribute("aria-disabled", "true");
          quizLink.setAttribute("tabindex", "-1");
        }
      }

      var jsonLink = root.querySelector("[data-export-json]");
      if (jsonLink && jsonBase) {
        jsonLink.setAttribute(
          "href",
          jsonBase + "?aggregation=" + encodeURIComponent(state.aggregation)
        );
      }
    }

    function applyGradebookSearch() {
      var q = foldText(state.gbSearch.trim());
      var rows = root.querySelectorAll("[data-gb-row]");
      rows.forEach(function (tr) {
        var hay = foldText(tr.getAttribute("data-gb-search-text") || tr.textContent || "");
        tr.hidden = Boolean(q && hay.indexOf(q) === -1);
      });
    }

    function applySubmissionFilter() {
      var filterVal = state.subFilter;
      root.querySelectorAll("[data-sub-row]").forEach(function (tr) {
        var qid = tr.getAttribute("data-sub-quiz") || "";
        tr.hidden = filterVal !== "all" && qid !== filterVal;
      });
    }

    function makeSortHeaderCell(labelText, sortKey, cellClass, badgeText) {
      var th = el("th", cellClass || "");
      th.setAttribute("scope", "col");
      var isActive = state.gbSortKey === sortKey;
      th.setAttribute("aria-sort", isActive ? (state.gbSortDir === "asc" ? "ascending" : "descending") : "none");

      var btn = el("button", "sas-sort-btn");
      btn.type = "button";
      btn.setAttribute("data-gb-sort-key", sortKey);
      btn.setAttribute(
        "aria-label",
        fmt(labels.sort_by_aria || "Sort by {column}", { column: labelText })
      );
      btn.appendChild(el("span", "", labelText));
      if (badgeText) {
        btn.appendChild(el("span", "sas-badge sas-badge-warning", badgeText));
      }
      var indicator = el("span", "sas-sort-indicator", isActive ? (state.gbSortDir === "asc" ? "▲" : "▼") : "↕");
      indicator.setAttribute("aria-hidden", "true");
      btn.appendChild(indicator);
      btn.addEventListener("click", function () {
        var next = nextSortState(state.gbSortKey, state.gbSortDir, sortKey);
        state.gbSortKey = next.key;
        state.gbSortDir = next.dir;
        if (state.data && state.data.gradebook) {
          renderGradebook(state.data.gradebook.quizzes || [], state.data.gradebook.rows || [], {
            restoreFocusKey: sortKey,
            announceLabel: labelText,
          });
        }
      });
      th.appendChild(btn);
      return th;
    }

    function renderGradebook(gbCols, gbRows, options) {
      var opts = options || {};
      var gbHead = root.querySelector("[data-gb-table-head]");
      if (gbHead) {
        gbHead.textContent = "";
        var headTr = el("tr");
        headTr.appendChild(
          makeSortHeaderCell(labels.student_column || "Student", "student", "sas-sticky-col")
        );
        gbCols.forEach(function (col) {
          headTr.appendChild(
            makeSortHeaderCell(
              col.quiz_id,
              "quiz:" + col.quiz_id,
              "sas-cell-center",
              col.archived ? labels.archived_short || "arch." : null
            )
          );
        });
        headTr.appendChild(
          makeSortHeaderCell(
            labels.gb_completed_col || "Completed",
            "completed",
            "sas-cell-center"
          )
        );
        headTr.appendChild(
          makeSortHeaderCell(
            labels.gb_avg_attempted_col || "Avg (att.)",
            "avg_attempted_pct",
            "sas-cell-num"
          )
        );
        headTr.appendChild(
          makeSortHeaderCell(labels.gb_avg_all_col || "Avg (all)", "avg_all_pct", "sas-cell-num")
        );
        if (state.hasCohort) {
          headTr.appendChild(
            makeSortHeaderCell(
              labels.gb_cohort_col || "Report",
              "cohort_report_score",
              "sas-cell-num"
            )
          );
        }
        gbHead.appendChild(headTr);

        if (opts.restoreFocusKey) {
          var sortButtons = gbHead.querySelectorAll("button[data-gb-sort-key]");
          for (var i = 0; i < sortButtons.length; i += 1) {
            if (sortButtons[i].getAttribute("data-gb-sort-key") === opts.restoreFocusKey) {
              sortButtons[i].focus();
              break;
            }
          }
        }
      }

      if (opts.announceLabel) {
        var sortStatus = root.querySelector("[data-gb-sort-status]");
        if (sortStatus) {
          var dirLabel =
            state.gbSortDir === "asc"
              ? labels.sort_ascending || "ascending"
              : labels.sort_descending || "descending";
          sortStatus.textContent = fmt(
            labels.sorted_announcement || "Sorted by {column}, {direction}",
            { column: opts.announceLabel, direction: dirLabel }
          );
        }
      }

      var gbBody = root.querySelector("[data-gb-table-body]");
      if (gbBody) {
        gbBody.textContent = "";
        var sortedRows = sortGradebookRows(gbRows, state.gbSortKey, state.gbSortDir);
        if (!sortedRows.length) {
          var emptyTr = el("tr");
          var emptyTd = el("td", "sas-admin-muted", labels.no_submissions || "No submissions.");
          emptyTd.setAttribute("colspan", String(4 + gbCols.length + (state.hasCohort ? 1 : 0)));
          emptyTr.appendChild(emptyTd);
          gbBody.appendChild(emptyTr);
        } else {
          sortedRows.forEach(function (row) {
            var tr = el("tr");
            tr.setAttribute("data-gb-row", "");
            tr.setAttribute(
              "data-gb-search-text",
              (row.student_name + " " + row.student_key).toLowerCase()
            );
            var th = el("th", "sas-sticky-col");
            th.setAttribute("scope", "row");
            th.appendChild(el("strong", "", row.student_name));
            th.appendChild(el("div", "sas-mono sas-table-sub", row.student_key));
            tr.appendChild(th);

            gbCols.forEach(function (col) {
              var cell = row.scores ? row.scores[col.quiz_id] : null;
              var td = el("td", "sas-cell-center sas-mono");
              if (cell) {
                td.appendChild(el("strong", "", cell.score + "/" + cell.total));
                td.appendChild(el("div", "sas-table-sub", cell.percentage + "%"));
              } else {
                td.appendChild(el("span", "sas-admin-meta", "—"));
              }
              tr.appendChild(td);
            });

            tr.appendChild(
              el("td", "sas-cell-center sas-mono", row.completed + "/" + row.total_active)
            );
            var avgAttTd = el("td", "sas-cell-num sas-mono");
            avgAttTd.appendChild(
              el(
                "strong",
                "",
                row.avg_attempted_pct !== null && row.avg_attempted_pct !== undefined
                  ? row.avg_attempted_pct + "%"
                  : "—"
              )
            );
            tr.appendChild(avgAttTd);
            tr.appendChild(el("td", "sas-cell-num sas-mono sas-admin-meta", row.avg_all_pct + "%"));

            if (state.hasCohort) {
              var cohortTd = el("td", "sas-cell-num sas-mono");
              if (row.cohort_report_score !== null && row.cohort_report_score !== undefined) {
                cohortTd.appendChild(el("span", "sas-badge sas-badge-info", row.cohort_report_score));
              } else {
                cohortTd.appendChild(el("span", "sas-admin-meta", "—"));
              }
              tr.appendChild(cohortTd);
            }
            gbBody.appendChild(tr);
          });
        }
        applyGradebookSearch();
      }
    }

    function renderDrilldown(quiz) {
      var container = root.querySelector("[data-quiz-drilldown]");
      if (!container) {
        return;
      }
      container.textContent = "";
      if (!quiz) {
        container.appendChild(
          el("p", "sas-admin-muted", labels.select_quiz_hint || "Select a quiz.")
        );
        return;
      }

      var head = el("div", "sas-drilldown-head");
      var headLeft = el("div", "sas-inline-row");
      headLeft.appendChild(el("strong", "", quiz.title));
      headLeft.appendChild(el("span", "sas-mono sas-admin-meta", quiz.quiz_id));
      if (quiz.archived) {
        headLeft.appendChild(
          el("span", "sas-badge sas-badge-warning", labels.quiz_archived_badge || "Archived")
        );
      }
      head.appendChild(headLeft);
      head.appendChild(
        el(
          "span",
          "sas-mono sas-admin-meta",
          (labels.quiz_median_label || "Median") +
            ": " +
            quiz.median_percentage +
            "% · " +
            (labels.quiz_minmax_label || "Min / Max") +
            ": " +
            quiz.min_percentage +
            "% / " +
            quiz.max_percentage +
            "%"
        )
      );
      container.appendChild(head);

      var grid = el("div", "sas-split-2");

      var distCard = el("div", "sas-subcard");
      distCard.appendChild(
        el(
          "h3",
          "sas-subcard-title",
          fmt(labels.quiz_distribution_heading || "Score distribution ({policy})", {
            policy: state.aggregation,
          })
        )
      );
      var barList = el("div", "sas-bar-list");
      var dist = quiz.distribution || {};
      var maxCount = Math.max.apply(
        null,
        [1].concat(
          BUCKET_KEYS.map(function (k) {
            return Number(dist[k] || 0);
          })
        )
      );
      BUCKET_KEYS.forEach(function (key) {
        var count = Number(dist[key] || 0);
        var pct = Math.round((count / maxCount) * 100);
        var row = el("div", "sas-bar-row");
        row.appendChild(el("span", "", labels["quiz_bucket_" + key] || key));
        var track = el("div", "sas-bar-track");
        track.setAttribute("aria-hidden", "true");
        var fill = el("div", "sas-bar-fill");
        fill.style.width = pct + "%";
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el("span", "sas-cell-num sas-mono", count));
        barList.appendChild(row);
      });
      distCard.appendChild(barList);
      grid.appendChild(distCard);

      var qCard = el("div", "sas-subcard");
      qCard.appendChild(
        el(
          "h3",
          "sas-subcard-title",
          labels.quiz_distractors_heading || "Question accuracy & distractors"
        )
      );
      var perQ = Array.isArray(quiz.per_question) ? quiz.per_question : [];
      if (!perQ.length) {
        qCard.appendChild(
          el("p", "sas-admin-muted", labels.quiz_no_attempts || "No submissions.")
        );
      } else {
        var qList = el("div", "sas-question-list");
        perQ.forEach(function (pq) {
          var item = el("div", "sas-question-item");
          var top = el("div", "sas-inline-between");
          top.appendChild(
            el(
              "strong",
              "",
              fmt(labels.question_label || "Question {number}", {
                number: pq.question_number,
              })
            )
          );
          top.appendChild(
            el(
              "span",
              accuracyBadgeClass(Number(pq.accuracy || 0)),
              fmt(labels.quiz_correct_badge || "{acc}% correct", { acc: pq.accuracy })
            )
          );
          item.appendChild(top);

          var optsWrap = el("div", "sas-option-badges");
          var opts = pq.options || {};
          OPTION_LETTERS.forEach(function (letter) {
            optsWrap.appendChild(
              el("span", "sas-badge sas-mono", letter + ":" + Number(opts[letter] || 0))
            );
          });
          Object.keys(opts)
            .sort()
            .forEach(function (k) {
              if (OPTION_LETTERS.indexOf(k) === -1) {
                optsWrap.appendChild(
                  el("span", "sas-badge sas-mono", k + ":" + Number(opts[k] || 0))
                );
              }
            });
          optsWrap.appendChild(
            el(
              "span",
              "sas-badge sas-badge-warning sas-mono",
              fmt(labels.quiz_unanswered_label || "Unanswered: {count}", {
                count: Number(pq.unanswered || 0),
              })
            )
          );
          item.appendChild(optsWrap);
          qList.appendChild(item);
        });
        qCard.appendChild(qList);
      }
      grid.appendChild(qCard);
      container.appendChild(grid);
    }

    function bindQuizPickButtons() {
      var buttons = Array.from(root.querySelectorAll("button[data-quiz-pick]"));
      buttons.forEach(function (btn) {
        btn.addEventListener("click", function () {
          var qid = btn.getAttribute("data-quiz-pick") || "";
          state.selectedQuizId = qid;
          buttons.forEach(function (b) {
            var active = b.getAttribute("data-quiz-pick") === qid;
            b.setAttribute("aria-pressed", active ? "true" : "false");
            var row = b.closest("tr");
            if (row) {
              row.classList.toggle("is-selected-row", active);
            }
          });
          if (state.data && Array.isArray(state.data.quizzes)) {
            var match = state.data.quizzes.find(function (q) {
              return q.quiz_id === qid;
            });
            renderDrilldown(match || null);
          } else {
            fetchAndRender();
            return;
          }
          updateExportLinks();
        });
      });
    }

    function bindDeleteButtons() {
      root.querySelectorAll("[data-delete-submission-btn]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          openDeleteModal(btn);
        });
      });
    }

    function renderAll(payload) {
      state.data = payload;
      state.aggregation = payload.aggregation || state.aggregation;
      var summary = payload.summary || {};
      var quizzes = Array.isArray(payload.quizzes) ? payload.quizzes : [];
      var gb = payload.gradebook || {};
      var gbCols = Array.isArray(gb.quizzes) ? gb.quizzes : [];
      var gbRows = Array.isArray(gb.rows) ? gb.rows : [];
      var subs = Array.isArray(payload.submissions) ? payload.submissions : [];

      var kpiStudents = root.querySelector("[data-kpi-students]");
      if (kpiStudents) {
        kpiStudents.textContent = String(summary.distinct_students || 0);
      }
      var kpiSubs = root.querySelector("[data-kpi-submissions]");
      if (kpiSubs) {
        kpiSubs.textContent = String(summary.total_submissions || 0);
      }
      var kpiSubsSub = root.querySelector("[data-kpi-submissions-sub]");
      if (kpiSubsSub) {
        kpiSubsSub.textContent = fmt(labels.kpi_submissions_sub || "{active} active quizzes", {
          active: summary.active_quiz_count || 0,
        });
      }

      var avgSummaryEl = root.querySelector("[data-analytics-avg-summary]");
      if (avgSummaryEl) {
        var attempted = gbRows
          .map(function (r) {
            return r.avg_attempted_pct;
          })
          .filter(function (v) {
            return typeof v === "number";
          });
        if (attempted.length) {
          var mean =
            Math.round(
              (attempted.reduce(function (a, b) {
                return a + b;
              }, 0) /
                attempted.length) *
                100
            ) / 100;
          avgSummaryEl.textContent = fmt(
            labels.analytics_avg_summary || "Mean student score ({policy}): {avg}%",
            { policy: state.aggregation, avg: mean }
          );
        } else {
          avgSummaryEl.textContent = labels.analytics_no_avg || "No quiz attempts recorded yet.";
        }
      }

      var subTabCount = root.querySelector("[data-sub-tab-count]");
      if (subTabCount) {
        subTabCount.textContent = String(subs.length);
      }
      var quizTab = root.querySelector("#admin-tab-quiz");
      if (quizTab) {
        quizTab.textContent = quizTab.textContent.replace(/\(\d+\)$/, "(" + quizzes.length + ")");
      }
      var gbTab = root.querySelector("#admin-tab-gradebook");
      if (gbTab) {
        gbTab.textContent = gbTab.textContent.replace(/\(\d+\)$/, "(" + gbRows.length + ")");
      }

      var selectedQuiz = quizzes.find(function (q) {
        return q.quiz_id === state.selectedQuizId;
      });
      if (!selectedQuiz && quizzes.length) {
        selectedQuiz = quizzes[0];
        state.selectedQuizId = selectedQuiz.quiz_id;
      } else if (!selectedQuiz) {
        state.selectedQuizId = "";
      }

      // Render semantic quiz picker table (buttons inside title cell, zero <tr role="button">).
      var quizBody = root.querySelector("[data-quiz-pick-body]");
      if (quizBody) {
        quizBody.textContent = "";
        quizzes.forEach(function (qz) {
          var isSelected = selectedQuiz && qz.quiz_id === selectedQuiz.quiz_id;
          var tr = el("tr", isSelected ? "is-selected-row" : "");
          tr.setAttribute("data-quiz-row", qz.quiz_id);

          var th = el("th", "sas-sticky-col");
          th.setAttribute("scope", "row");
          var pickBtn = el("button", "sas-quiz-pick-btn");
          pickBtn.type = "button";
          pickBtn.setAttribute("data-quiz-pick", qz.quiz_id);
          pickBtn.setAttribute("aria-pressed", isSelected ? "true" : "false");
          pickBtn.setAttribute(
            "aria-label",
            fmt(labels.select_quiz_aria || "Inspect analytics for {title}", { title: qz.title })
          );
          pickBtn.appendChild(el("strong", "", qz.title));
          var meta = el("span", "sas-quiz-pick-meta");
          meta.appendChild(el("span", "sas-mono sas-table-sub", qz.quiz_id));
          if (qz.archived) {
            meta.appendChild(
              el("span", "sas-badge sas-badge-warning", labels.quiz_archived_badge || "Archived")
            );
          }
          pickBtn.appendChild(meta);
          th.appendChild(pickBtn);
          tr.appendChild(th);
          tr.appendChild(el("td", "sas-cell-center sas-mono", qz.attempt_count));
          tr.appendChild(el("td", "sas-cell-center sas-mono", qz.distinct_students));

          var avgTd = el("td", "sas-cell-center");
          avgTd.appendChild(
            el("span", avgBadgeClass(Number(qz.avg_percentage || 0)), qz.avg_percentage + "%")
          );
          tr.appendChild(avgTd);
          tr.appendChild(el("td", "sas-cell-center sas-mono", qz.pass_rate + "%"));
          quizBody.appendChild(tr);
        });
        bindQuizPickButtons();
      }
      renderDrilldown(selectedQuiz || null);

      renderGradebook(gbCols, gbRows);

      var policyNote = root.querySelector("[data-gb-policy-note]");
      if (policyNote) {
        policyNote.textContent = fmt(labels.gb_cohort_note || "Active policy: {policy}.", {
          policy: state.aggregation,
        });
      }

      if (subFilterSelect) {
        var prev = state.subFilter;
        subFilterSelect.textContent = "";
        var allOpt = el(
          "option",
          "",
          fmt(labels.sub_filter_all || "All ({count})", { count: subs.length })
        );
        allOpt.value = "all";
        subFilterSelect.appendChild(allOpt);
        quizzes.forEach(function (qz) {
          var opt = el(
            "option",
            "",
            qz.quiz_id + (qz.archived ? " (" + (labels.archived_short || "arch.") + ")" : "")
          );
          opt.value = qz.quiz_id;
          subFilterSelect.appendChild(opt);
        });
        var stillExists =
          prev === "all" ||
          quizzes.some(function (q) {
            return q.quiz_id === prev;
          });
        state.subFilter = stillExists ? prev : "all";
        subFilterSelect.value = state.subFilter;
      }

      var subBody = root.querySelector("[data-sub-table-body]");
      if (subBody) {
        subBody.textContent = "";
        if (!subs.length) {
          var noSubTr = el("tr");
          var noSubTd = el("td", "sas-admin-muted", labels.no_submissions || "No submissions.");
          noSubTd.setAttribute("colspan", "5");
          noSubTr.appendChild(noSubTd);
          subBody.appendChild(noSubTr);
        } else {
          subs.forEach(function (sub) {
            var tr = el("tr");
            tr.setAttribute("data-sub-row", "");
            tr.setAttribute("data-sub-quiz", sub.quiz_id);
            tr.appendChild(el("td", "sas-mono sas-cell-date", formatTimestamp(sub.submitted_at)));
            var sTh = el("th", "sas-sticky-col");
            sTh.setAttribute("scope", "row");
            sTh.appendChild(el("strong", "", sub.student_name));
            sTh.appendChild(el("div", "sas-mono sas-table-sub", sub.student_key));
            tr.appendChild(sTh);

            var qTd = el("td");
            qTd.appendChild(el("span", "sas-mono", sub.quiz_id));
            if (sub.archived) {
              qTd.appendChild(document.createTextNode(" "));
              qTd.appendChild(
                el("span", "sas-badge sas-badge-warning", labels.quiz_archived_badge || "Archived")
              );
            }
            if (sub.is_single_attempt) {
              qTd.appendChild(document.createTextNode(" "));
              qTd.appendChild(
                el(
                  "span",
                  "sas-badge sas-badge-info",
                  labels.quiz_single_attempt_badge || "Single attempt"
                )
              );
            }
            tr.appendChild(qTd);

            var scoreText = sub.score + " / " + sub.total + " (" + sub.percentage + "%)";
            tr.appendChild(el("td", "sas-cell-center sas-mono", scoreText));

            var actTd = el("td", "sas-cell-num");
            var delBtn = el("button", "sas-btn sas-btn-sm sas-btn-danger");
            delBtn.type = "button";
            var trashIcon = document.createElement("i");
            trashIcon.setAttribute("data-lucide", "trash-2");
            trashIcon.setAttribute("aria-hidden", "true");
            delBtn.appendChild(trashIcon);
            delBtn.appendChild(el("span", "", labels.sub_delete_button || "Delete"));
            delBtn.setAttribute("data-delete-submission-btn", "");
            delBtn.setAttribute("data-submission-id", String(sub.id));
            delBtn.setAttribute("data-submission-student", sub.student_name);
            delBtn.setAttribute("data-submission-quiz", sub.quiz_id);
            delBtn.setAttribute("data-submission-score", scoreText);
            delBtn.setAttribute(
              "aria-label",
              fmt(labels.sub_delete_aria || "Delete submission from {student} for {quiz}", {
                student: sub.student_name,
                quiz: sub.quiz_id,
              })
            );
            actTd.appendChild(delBtn);
            tr.appendChild(actTd);
            subBody.appendChild(tr);
          });
          refreshIcons(subBody);
          bindDeleteButtons();
        }
        applySubmissionFilter();
      }

      updateExportLinks();
    }

    async function fetchAndRender() {
      if (!analyticsUrl) {
        return;
      }
      var url = analyticsUrl + "?aggregation=" + encodeURIComponent(state.aggregation);
      try {
        var resp = await fetch(url, { headers: { Accept: "application/json" } });
        if (!resp.ok) {
          return;
        }
        var data = await resp.json();
        renderAll(data);
      } catch (_err) {
        // Keep current server-rendered state on transient network failure.
      }
    }

    function openDeleteModal(triggerBtn) {
      if (!modal) {
        return;
      }
      state.pendingDeleteId = triggerBtn.getAttribute("data-submission-id");
      state.lastDeleteTrigger = triggerBtn;
      var stEl = modal.querySelector("[data-modal-student]");
      var qzEl = modal.querySelector("[data-modal-quiz]");
      var scEl = modal.querySelector("[data-modal-score]");
      if (stEl) {
        stEl.textContent = triggerBtn.getAttribute("data-submission-student") || "—";
      }
      if (qzEl) {
        qzEl.textContent = triggerBtn.getAttribute("data-submission-quiz") || "—";
      }
      if (scEl) {
        scEl.textContent = triggerBtn.getAttribute("data-submission-score") || "—";
      }
      modal.hidden = false;
      if (modalCancel) {
        modalCancel.focus();
      }
    }

    function closeDeleteModal(restoreFocus) {
      if (!modal) {
        return;
      }
      modal.hidden = true;
      state.pendingDeleteId = null;
      if (
        restoreFocus &&
        state.lastDeleteTrigger &&
        document.body.contains(state.lastDeleteTrigger)
      ) {
        state.lastDeleteTrigger.focus();
      }
      state.lastDeleteTrigger = null;
    }

    if (modal) {
      modal.addEventListener("click", function (event) {
        if (event.target === modal) {
          closeDeleteModal(true);
        }
      });
      modal.addEventListener("keydown", function (event) {
        if (event.key === "Escape") {
          event.preventDefault();
          closeDeleteModal(true);
          return;
        }
        if (event.key === "Tab") {
          var focusables = Array.from(
            modal.querySelectorAll(
              'button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])'
            )
          ).filter(function (node) {
            return !node.hidden && node.offsetParent !== null;
          });
          if (!focusables.length) {
            return;
          }
          var first = focusables[0];
          var last = focusables[focusables.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
          }
        }
      });
    }

    if (modalCancel) {
      modalCancel.addEventListener("click", function () {
        closeDeleteModal(true);
      });
    }

    if (modalConfirm) {
      modalConfirm.addEventListener("click", async function () {
        if (!state.pendingDeleteId || !deleteUrlTpl) {
          return;
        }
        var targetUrl = deleteUrlTpl.replace("{id}", encodeURIComponent(state.pendingDeleteId));
        modalConfirm.disabled = true;
        try {
          var resp = await fetch(targetUrl, { method: "DELETE" });
          if (!resp.ok) {
            showError(
              feedbackEl,
              labels.sub_delete_failed || "Could not delete submission.",
              labels
            );
            closeDeleteModal(true);
            return;
          }
          closeDeleteModal(false);
          showSuccess(feedbackEl, labels.sub_deleted || "Submission deleted.", labels);
          await fetchAndRender();
          var subTab = root.querySelector("#admin-tab-submissions");
          if (subTab) {
            subTab.focus();
          }
        } catch (_err) {
          showError(
            feedbackEl,
            labels.sub_delete_failed || "Could not delete submission.",
            labels
          );
          closeDeleteModal(true);
        } finally {
          modalConfirm.disabled = false;
        }
      });
    }

    if (aggSelect) {
      aggSelect.addEventListener("change", function () {
        state.aggregation = aggSelect.value || "best";
        if (
          typeof window !== "undefined" &&
          window.history &&
          typeof window.history.replaceState === "function"
        ) {
          var nextUrl = buildAdminUrl(window.location.href, { aggregation: state.aggregation });
          window.history.replaceState({}, "", nextUrl);
        }
        updateExportLinks();
        fetchAndRender();
      });
    }

    if (gbSearchInput) {
      gbSearchInput.addEventListener("input", function () {
        state.gbSearch = gbSearchInput.value || "";
        applyGradebookSearch();
      });
    }

    if (excelToggle) {
      excelToggle.addEventListener("change", function () {
        state.excelFr = Boolean(excelToggle.checked);
        updateExportLinks();
      });
    }

    if (subFilterSelect) {
      subFilterSelect.addEventListener("change", function () {
        state.subFilter = subFilterSelect.value || "all";
        applySubmissionFilter();
      });
    }

    bindQuizPickButtons();
    bindDeleteButtons();
    updateExportLinks();
    fetchAndRender();
  }

  function bootstrap(doc) {
    var root = doc.querySelector("[data-course-admin]");
    if (!root) {
      return;
    }
    var labels = {};
    var rawLabels = root.getAttribute("data-i18n");
    if (rawLabels) {
      try {
        labels = JSON.parse(rawLabels) || {};
      } catch (_err) {
        labels = {};
      }
    }
    var feedbackEl = doc.getElementById("course-admin-feedback");
    initDripControls(root, feedbackEl, labels);
    initSyncButton(root, feedbackEl, labels);
    initUrlSyncedNavigation(root);
    initAnalyticsApp(root, feedbackEl, labels);
  }

  if (typeof document !== "undefined") {
    document.addEventListener("DOMContentLoaded", function () {
      bootstrap(document);
    });
  }

  return {
    parseAdminUrlState: parseAdminUrlState,
    buildAdminUrl: buildAdminUrl,
    nextSortState: nextSortState,
    compareGradebookRows: compareGradebookRows,
    sortGradebookRows: sortGradebookRows,
    bootstrap: bootstrap,
  };
});
