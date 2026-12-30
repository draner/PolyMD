/* PolyMD v0.2.0 Course Admin Console controller (offline, zero external deps). */

(function () {
  "use strict";

  var OPTION_LETTERS = ["A", "B", "C", "D"];
  var BUCKET_KEYS = ["0_49", "50_74", "75_89", "90_100"];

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

  function showFeedback(feedbackEl, message, isError) {
    if (!feedbackEl) {
      return;
    }
    feedbackEl.textContent = "";
    feedbackEl.hidden = false;
    feedbackEl.setAttribute("role", isError ? "alert" : "status");
    var box = el(
      "div",
      "polymd-alert " + (isError ? "polymd-alert-caution" : "polymd-alert-tip"),
      message
    );
    feedbackEl.appendChild(box);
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
    var pill = document.querySelector("[data-drip-progress-pill]");
    if (pill) {
      pill.setAttribute("data-unlocked", String(summary.unlocked));
      pill.setAttribute("data-total", String(summary.total));
      var pillTpl =
        root.getAttribute("data-drip-pill-template") ||
        labels.drip_pill_template ||
        "{unlocked}/{total} open ({percentage}%)";
      pill.textContent = fmt(pillTpl, {
        unlocked: summary.unlocked,
        total: summary.total,
        percentage: summary.percentage,
      });
    }
  }

  function applyPillState(btn, contentType, visible, labels) {
    btn.className = "drip-pill " + (visible ? "is-on-" + contentType : "is-off");
    btn.setAttribute("aria-pressed", visible ? "true" : "false");
    btn.textContent = visible
      ? labels.drip_published || "Published"
      : labels.drip_hidden || "Hidden";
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
            showFeedback(feedbackEl, data.detail || labels.toggle_error || "Update failed.", true);
            return;
          }
          applyPillState(btn, ct, Boolean(data.is_visible), labels);
          updateDripSummaryUi(root, labels, data.summary);
          showFeedback(feedbackEl, labels.toggle_updated || "Visibility updated.", false);
        } catch (_err) {
          showFeedback(feedbackEl, labels.toggle_error || "Update failed.", true);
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
            showFeedback(feedbackEl, data.detail || labels.toggle_error || "Update failed.", true);
            return;
          }
          applyMatrixToPills(root, data.matrix, labels);
          updateDripSummaryUi(root, labels, data.summary);
          showFeedback(feedbackEl, labels.toggle_updated || "Visibility updated.", false);
        } catch (_err) {
          showFeedback(feedbackEl, labels.toggle_error || "Update failed.", true);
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
          showFeedback(feedbackEl, labels.import_error || "Invalid JSON payload.", true);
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
            showFeedback(feedbackEl, data.detail || labels.import_error || "Invalid JSON payload.", true);
            return;
          }
          applyMatrixToPills(root, data.matrix, labels);
          updateDripSummaryUi(root, labels, data.summary);
          showFeedback(feedbackEl, labels.import_success || "Imported.", false);
        } catch (_err) {
          showFeedback(feedbackEl, labels.import_error || "Invalid JSON payload.", true);
        }
      });
    }
  }

  function initAdminTabs(root) {
    var tabs = Array.from(root.querySelectorAll('[data-admin-tab][role="tab"]'));
    var panels = Array.from(root.querySelectorAll('[data-admin-panel][role="tabpanel"]'));
    if (!tabs.length || !panels.length) {
      return;
    }

    function activate(tabName, moveFocus) {
      tabs.forEach(function (tab) {
        var active = tab.getAttribute("data-admin-tab") === tabName;
        tab.setAttribute("aria-selected", active ? "true" : "false");
        tab.setAttribute("tabindex", active ? "0" : "-1");
        if (active && moveFocus) {
          tab.focus();
        }
      });
      panels.forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-admin-panel") !== tabName;
      });
    }

    tabs.forEach(function (tab) {
      tab.addEventListener("click", function () {
        activate(tab.getAttribute("data-admin-tab"), false);
      });
    });

    var tablist = tabs[0].closest('[role="tablist"]');
    if (tablist) {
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
          activate(tabs[next].getAttribute("data-admin-tab"), true);
        }
      });
    }
  }

  function formatTimestamp(iso) {
    return String(iso || "").slice(0, 19).replace("T", " ");
  }

  function avgBadgeClass(pct) {
    if (pct >= 70) {
      return "badge polymd-mono badge-green";
    }
    if (pct >= 50) {
      return "badge polymd-mono badge-accent";
    }
    return "badge polymd-mono badge-crimson";
  }

  function accuracyBadgeClass(acc) {
    if (acc >= 70) {
      return "badge badge-green";
    }
    if (acc >= 50) {
      return "badge badge-amber";
    }
    return "badge badge-crimson";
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

    function renderDrilldown(quiz) {
      var container = root.querySelector("[data-quiz-drilldown]");
      if (!container) {
        return;
      }
      container.textContent = "";
      if (!quiz) {
        container.appendChild(
          el("p", "admin-muted text-xs", labels.select_quiz_hint || "Select a quiz.")
        );
        return;
      }

      var head = el("div", "admin-drilldown-head");
      var headLeft = el("div", "admin-inline-row");
      headLeft.appendChild(el("strong", "", quiz.title));
      headLeft.appendChild(el("span", "polymd-mono text-xs admin-muted", quiz.quiz_id));
      if (quiz.archived) {
        headLeft.appendChild(
          el("span", "badge badge-amber", labels.quiz_archived_badge || "Archived")
        );
      }
      head.appendChild(headLeft);
      head.appendChild(
        el(
          "span",
          "polymd-mono text-xs admin-muted",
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

      var grid = el("div", "split-2");

      var distCard = el("div", "admin-subcard");
      distCard.appendChild(
        el(
          "h3",
          "admin-subcard-title",
          fmt(labels.quiz_distribution_heading || "Score distribution ({policy})", {
            policy: state.aggregation,
          })
        )
      );
      var barList = el("div", "admin-bar-list");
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
        var row = el("div", "bar-row");
        row.appendChild(el("span", "", labels["quiz_bucket_" + key] || key));
        var track = el("div", "bar-track");
        track.setAttribute("aria-hidden", "true");
        var fill = el("div", "bar-fill");
        fill.style.width = pct + "%";
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el("span", "admin-cell-num polymd-mono", count));
        barList.appendChild(row);
      });
      distCard.appendChild(barList);
      grid.appendChild(distCard);

      var qCard = el("div", "admin-subcard");
      qCard.appendChild(
        el(
          "h3",
          "admin-subcard-title",
          labels.quiz_distractors_heading || "Question accuracy & distractors"
        )
      );
      var perQ = Array.isArray(quiz.per_question) ? quiz.per_question : [];
      if (!perQ.length) {
        qCard.appendChild(
          el("p", "admin-muted text-xs", labels.quiz_no_attempts || "No submissions.")
        );
      } else {
        var qList = el("div", "admin-question-list");
        perQ.forEach(function (pq) {
          var item = el("div", "admin-question-item");
          var top = el("div", "admin-inline-between");
          top.appendChild(
            el(
              "strong",
              "text-xs",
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

          var optsWrap = el("div", "admin-option-badges");
          var opts = pq.options || {};
          OPTION_LETTERS.forEach(function (letter) {
            optsWrap.appendChild(
              el("span", "badge polymd-mono", letter + ":" + Number(opts[letter] || 0))
            );
          });
          Object.keys(opts)
            .sort()
            .forEach(function (k) {
              if (OPTION_LETTERS.indexOf(k) === -1) {
                optsWrap.appendChild(
                  el("span", "badge polymd-mono", k + ":" + Number(opts[k] || 0))
                );
              }
            });
          optsWrap.appendChild(
            el(
              "span",
              "badge badge-amber polymd-mono",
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

    function bindQuizPickRows() {
      var rows = Array.from(root.querySelectorAll("[data-quiz-pick]"));
      rows.forEach(function (row) {
        var selectRow = function () {
          var qid = row.getAttribute("data-quiz-pick") || "";
          state.selectedQuizId = qid;
          rows.forEach(function (r) {
            var active = r.getAttribute("data-quiz-pick") === qid;
            r.classList.toggle("is-selected-row", active);
            r.setAttribute("aria-pressed", active ? "true" : "false");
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
        };
        row.addEventListener("click", selectRow);
        row.addEventListener("keydown", function (event) {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            selectRow();
          }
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
          var mean = Math.round((attempted.reduce(function (a, b) { return a + b; }, 0) / attempted.length) * 100) / 100;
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

      // Render quiz picker table
      var quizBody = root.querySelector("[data-quiz-pick-body]");
      if (quizBody) {
        quizBody.textContent = "";
        quizzes.forEach(function (qz) {
          var isSelected = selectedQuiz && qz.quiz_id === selectedQuiz.quiz_id;
          var tr = el("tr", "is-clickable" + (isSelected ? " is-selected-row" : ""));
          tr.setAttribute("data-quiz-pick", qz.quiz_id);
          tr.setAttribute("tabindex", "0");
          tr.setAttribute("role", "button");
          tr.setAttribute("aria-pressed", isSelected ? "true" : "false");

          var th = el("th", "polymd-table-rowhead");
          th.setAttribute("scope", "row");
          th.appendChild(el("strong", "", qz.title));
          var meta = el("div", "admin-quiz-meta");
          meta.appendChild(el("span", "polymd-mono text-xs admin-muted", qz.quiz_id));
          if (qz.archived) {
            meta.appendChild(
              el("span", "badge badge-amber", labels.quiz_archived_badge || "Archived")
            );
          }
          th.appendChild(meta);
          tr.appendChild(th);
          tr.appendChild(el("td", "polymd-cell-center polymd-mono", qz.attempt_count));
          tr.appendChild(el("td", "polymd-cell-center polymd-mono", qz.distinct_students));

          var avgTd = el("td", "polymd-cell-center");
          avgTd.appendChild(el("span", avgBadgeClass(Number(qz.avg_percentage || 0)), qz.avg_percentage + "%"));
          tr.appendChild(avgTd);
          tr.appendChild(el("td", "polymd-cell-center polymd-mono", qz.pass_rate + "%"));
          quizBody.appendChild(tr);
        });
        bindQuizPickRows();
      }
      renderDrilldown(selectedQuiz || null);

      // Render gradebook head & body together so archived quiz removal stays aligned.
      var gbHead = root.querySelector("[data-gb-table-head]");
      if (gbHead) {
        gbHead.textContent = "";
        var headTr = el("tr");
        var studentTh = el("th", "", labels.student_column || "Student");
        studentTh.setAttribute("scope", "col");
        headTr.appendChild(studentTh);

        gbCols.forEach(function (col) {
          var qTh = el("th", "polymd-cell-center");
          qTh.setAttribute("scope", "col");
          qTh.appendChild(document.createTextNode(col.quiz_id));
          if (col.archived) {
            qTh.appendChild(document.createTextNode(" "));
            qTh.appendChild(
              el("span", "badge badge-amber", labels.archived_short || "arch.")
            );
          }
          headTr.appendChild(qTh);
        });

        var compTh = el("th", "polymd-cell-center", labels.gb_completed_col || "Completed");
        compTh.setAttribute("scope", "col");
        headTr.appendChild(compTh);

        var avgAttTh = el("th", "admin-cell-num", labels.gb_avg_attempted_col || "Avg (att.)");
        avgAttTh.setAttribute("scope", "col");
        headTr.appendChild(avgAttTh);

        var avgAllTh = el("th", "admin-cell-num", labels.gb_avg_all_col || "Avg (all)");
        avgAllTh.setAttribute("scope", "col");
        headTr.appendChild(avgAllTh);

        if (state.hasCohort) {
          var cohortTh = el("th", "admin-cell-num", labels.gb_cohort_col || "Report");
          cohortTh.setAttribute("scope", "col");
          headTr.appendChild(cohortTh);
        }
        gbHead.appendChild(headTr);
      }

      var gbBody = root.querySelector("[data-gb-table-body]");
      if (gbBody) {
        gbBody.textContent = "";
        if (!gbRows.length) {
          var emptyTr = el("tr");
          var emptyTd = el("td", "admin-muted", labels.no_submissions || "No submissions.");
          emptyTd.setAttribute("colspan", String(4 + gbCols.length + (state.hasCohort ? 1 : 0)));
          emptyTr.appendChild(emptyTd);
          gbBody.appendChild(emptyTr);
        } else {
          gbRows.forEach(function (row) {
            var tr = el("tr");
            tr.setAttribute("data-gb-row", "");
            tr.setAttribute(
              "data-gb-search-text",
              (row.student_name + " " + row.student_key).toLowerCase()
            );
            var th = el("th", "polymd-table-rowhead");
            th.setAttribute("scope", "row");
            th.appendChild(el("strong", "", row.student_name));
            th.appendChild(el("div", "polymd-mono admin-muted admin-key-sub", row.student_key));
            tr.appendChild(th);

            gbCols.forEach(function (col) {
              var cell = row.scores ? row.scores[col.quiz_id] : null;
              var td = el("td", "polymd-cell-center polymd-mono");
              if (cell) {
                td.appendChild(el("strong", "", cell.score + "/" + cell.total));
                td.appendChild(el("div", "admin-muted admin-key-sub", cell.percentage + "%"));
              } else {
                td.appendChild(el("span", "admin-muted", "—"));
              }
              tr.appendChild(td);
            });

            tr.appendChild(
              el("td", "polymd-cell-center polymd-mono", row.completed + "/" + row.total_active)
            );
            var avgAttTd = el("td", "admin-cell-num polymd-mono");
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
            tr.appendChild(el("td", "admin-cell-num polymd-mono admin-muted", row.avg_all_pct + "%"));

            if (state.hasCohort) {
              var cohortTd = el("td", "admin-cell-num polymd-mono");
              if (row.cohort_report_score !== null && row.cohort_report_score !== undefined) {
                cohortTd.appendChild(el("span", "badge badge-accent", row.cohort_report_score));
              } else {
                cohortTd.appendChild(el("span", "admin-muted", "—"));
              }
              tr.appendChild(cohortTd);
            }
            gbBody.appendChild(tr);
          });
        }
        applyGradebookSearch();
      }

      var policyNote = root.querySelector("[data-gb-policy-note]");
      if (policyNote) {
        policyNote.textContent = fmt(
          labels.gb_cohort_note || "Active policy: {policy}.",
          { policy: state.aggregation }
        );
      }

      // Render submission filter options + body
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
          var noSubTd = el("td", "admin-muted", labels.no_submissions || "No submissions.");
          noSubTd.setAttribute("colspan", "5");
          noSubTr.appendChild(noSubTd);
          subBody.appendChild(noSubTr);
        } else {
          subs.forEach(function (sub) {
            var tr = el("tr");
            tr.setAttribute("data-sub-row", "");
            tr.setAttribute("data-sub-quiz", sub.quiz_id);
            tr.appendChild(el("td", "polymd-mono polymd-table-date", formatTimestamp(sub.submitted_at)));
            var sTh = el("th", "polymd-table-rowhead");
            sTh.setAttribute("scope", "row");
            sTh.appendChild(el("strong", "", sub.student_name));
            sTh.appendChild(el("div", "polymd-mono admin-muted admin-key-sub", sub.student_key));
            tr.appendChild(sTh);

            var qTd = el("td");
            qTd.appendChild(el("span", "polymd-mono", sub.quiz_id));
            if (sub.archived) {
              qTd.appendChild(document.createTextNode(" "));
              qTd.appendChild(
                el("span", "badge badge-amber", labels.quiz_archived_badge || "Archived")
              );
            }
            if (sub.is_single_attempt) {
              qTd.appendChild(document.createTextNode(" "));
              qTd.appendChild(
                el("span", "badge badge-accent", labels.quiz_single_attempt_badge || "Single attempt")
              );
            }
            tr.appendChild(qTd);

            var scoreText = sub.score + " / " + sub.total + " (" + sub.percentage + "%)";
            tr.appendChild(el("td", "polymd-cell-center polymd-mono", scoreText));

            var actTd = el("td", "admin-cell-num");
            var delBtn = el("button", "btn btn-xs btn-crimson", labels.sub_delete_button || "Delete");
            delBtn.type = "button";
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
      if (restoreFocus && state.lastDeleteTrigger && document.body.contains(state.lastDeleteTrigger)) {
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
            modal.querySelectorAll('button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])')
          );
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
            showFeedback(feedbackEl, labels.sub_delete_failed || "Could not delete submission.", true);
            closeDeleteModal(true);
            return;
          }
          closeDeleteModal(false);
          showFeedback(feedbackEl, labels.sub_deleted || "Submission deleted.", false);
          await fetchAndRender();
          var subTab = root.querySelector("#admin-tab-submissions");
          if (subTab) {
            subTab.focus();
          }
        } catch (_err) {
          showFeedback(feedbackEl, labels.sub_delete_failed || "Could not delete submission.", true);
          closeDeleteModal(true);
        } finally {
          modalConfirm.disabled = false;
        }
      });
    }

    if (aggSelect) {
      aggSelect.addEventListener("change", function () {
        state.aggregation = aggSelect.value || "best";
        if (window.history && typeof window.history.replaceState === "function") {
          var nextUrl = new URL(window.location.href);
          nextUrl.searchParams.set("aggregation", state.aggregation);
          window.history.replaceState({}, "", nextUrl.toString());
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

    bindQuizPickRows();
    bindDeleteButtons();
    updateExportLinks();
    // Hydrate full analytics JSON silently so drilldown switching works instantaneously.
    fetchAndRender();
  }

  document.addEventListener("DOMContentLoaded", function () {
    var root = document.querySelector("[data-course-admin]");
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
    var feedbackEl = document.getElementById("course-admin-feedback");
    initDripControls(root, feedbackEl, labels);
    initAdminTabs(root);
    initAnalyticsApp(root, feedbackEl, labels);
  });
})();
