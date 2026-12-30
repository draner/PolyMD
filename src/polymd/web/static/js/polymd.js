/* PolyMD progressive enhancement helpers (offline, zero external dependencies). */

(function () {
  "use strict";

  function initIcons() {
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  function initKatex() {
    if (typeof window.renderMathInElement === "function") {
      const target = document.getElementById("main-content");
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
  }

  var THEME_STORAGE_KEY = "polymd-theme";

  function applyTheme(nextTheme) {
    var root = document.documentElement;
    root.setAttribute("data-theme", nextTheme);
    var isDark = nextTheme === "dark";
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", isDark ? "true" : "false");
      var label = btn.getAttribute(isDark ? "data-label-light" : "data-label-dark");
      var text = btn.getAttribute(isDark ? "data-text-light" : "data-text-dark");
      if (label) {
        btn.setAttribute("aria-label", label);
      }
      var textEl = btn.querySelector("[data-theme-text]");
      if (textEl && text) {
        textEl.textContent = text;
      }
      var iconEl = btn.querySelector("[data-theme-icon]");
      if (iconEl) {
        iconEl.setAttribute("data-lucide", isDark ? "sun" : "moon");
      }
    });
    initIcons();
  }

  function initThemeToggle() {
    var root = document.documentElement;
    var current = root.getAttribute("data-theme") === "dark" ? "dark" : "light";
    applyTheme(current);

    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var isDark = root.getAttribute("data-theme") === "dark";
        var next = isDark ? "light" : "dark";
        try {
          window.localStorage.setItem(THEME_STORAGE_KEY, next);
        } catch (_err) {
          // Ignore storage denials in strict privacy contexts.
        }
        applyTheme(next);
      });
    });

    if (window.matchMedia) {
      var mq = window.matchMedia("(prefers-color-scheme: dark)");
      var onChange = function (event) {
        var stored = null;
        try {
          stored = window.localStorage.getItem(THEME_STORAGE_KEY);
        } catch (_err) {
          stored = null;
        }
        var mode = root.getAttribute("data-theme-mode") || "auto";
        if (stored !== "light" && stored !== "dark" && mode === "auto") {
          applyTheme(event.matches ? "dark" : "light");
        }
      };
      if (typeof mq.addEventListener === "function") {
        mq.addEventListener("change", onChange);
      }
    }
  }

  function initMermaid() {
    const diagrams = document.querySelectorAll(".mermaid");
    if (!diagrams.length || !window.mermaid) {
      return;
    }
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: isDark ? "dark" : "neutral",
    });
    window.mermaid.run({ nodes: diagrams });
  }

  function initCopyButtons() {
    document.querySelectorAll("[data-copy-target], .polymd-copy-btn").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        let text = btn.getAttribute("data-copy-text") || "";
        const targetId = btn.getAttribute("data-copy-target");
        if (!text && targetId) {
          const el = document.getElementById(targetId);
          text = el ? el.textContent || "" : "";
        }
        if (!text) {
          const wrapper = btn.closest(".polymd-code-block");
          const codeEl = wrapper ? wrapper.querySelector("pre code, pre") : null;
          text = codeEl ? codeEl.textContent || "" : "";
        }
        if (!text || !navigator.clipboard) {
          return;
        }
        try {
          await navigator.clipboard.writeText(text);
          const original = btn.textContent;
          const copiedLabel = btn.getAttribute("data-copied-label");
          if (copiedLabel) {
            btn.textContent = copiedLabel;
          }
          btn.setAttribute("aria-live", "polite");
          window.setTimeout(function () {
            btn.textContent = original;
          }, 1500);
        } catch (_err) {
          // Ignore clipboard permission denials in headless browsers.
        }
      });
    });
  }

  function initAccessibleTabs() {
    document.querySelectorAll('[role="tablist"]').forEach(function (tablist) {
      const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
      if (!tabs.length) {
        return;
      }
      tablist.addEventListener("keydown", function (event) {
        const currentIndex = tabs.indexOf(document.activeElement);
        if (currentIndex === -1) {
          return;
        }
        let nextIndex = -1;
        if (event.key === "ArrowRight") {
          nextIndex = (currentIndex + 1) % tabs.length;
        } else if (event.key === "ArrowLeft") {
          nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
        } else if (event.key === "Home") {
          nextIndex = 0;
        } else if (event.key === "End") {
          nextIndex = tabs.length - 1;
        }
        if (nextIndex !== -1) {
          event.preventDefault();
          tabs[nextIndex].focus();
        }
      });
    });
  }

  function initReadingProgressAndToc() {
    const bar = document.getElementById("polymd-reading-progress-fill");
    const progressEl = bar ? bar.closest('[role="progressbar"]') : null;
    const progressTextEls = Array.from(document.querySelectorAll("[data-reading-progress-text]"));
    const progressBarEls = Array.from(document.querySelectorAll("[data-reading-progress-bar]"));
    const article = document.querySelector("[data-reading-article]");
    const tocLinks = Array.from(document.querySelectorAll("[data-toc-link]"));

    if ((bar || progressBarEls.length || progressTextEls.length) && article) {
      const updateProgress = function () {
        const rect = article.getBoundingClientRect();
        const total = Math.max(1, article.offsetHeight - window.innerHeight * 0.5);
        const scrolled = Math.min(total, Math.max(0, -rect.top));
        const pct = Math.round((scrolled / total) * 100);
        if (bar) {
          bar.style.width = pct + "%";
        }
        if (progressEl) {
          progressEl.setAttribute("aria-valuenow", String(pct));
        }
        progressBarEls.forEach(function (el) {
          el.style.width = pct + "%";
        });
        progressTextEls.forEach(function (el) {
          el.textContent = pct + "%";
        });
      };
      window.addEventListener("scroll", updateProgress, { passive: true });
      updateProgress();
    }

    if (tocLinks.length && "IntersectionObserver" in window) {
      const linkById = new Map();
      const headings = [];
      tocLinks.forEach(function (link) {
        const id = link.getAttribute("data-toc-link");
        const heading = id ? document.getElementById(id) : null;
        if (id && heading) {
          linkById.set(id, link);
          headings.push(heading);
        }
      });

      const observer = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            if (!entry.isIntersecting) {
              return;
            }
            tocLinks.forEach(function (l) {
              l.classList.remove("polymd-toc-active", "is-active");
              l.removeAttribute("aria-current");
            });
            const active = linkById.get(entry.target.id);
            if (active) {
              active.classList.add("polymd-toc-active", "is-active");
              active.setAttribute("aria-current", "true");
            }
          });
        },
        { rootMargin: "-80px 0px -70% 0px", threshold: 0 }
      );
      headings.forEach(function (h) {
        observer.observe(h);
      });
    }
  }

  function formatLabel(template, params) {
    return Object.keys(params).reduce(function (acc, key) {
      return acc.replace("{" + key + "}", String(params[key]));
    }, template || "");
  }

  function renderQuizError(container, message) {
    container.textContent = "";
    container.hidden = false;
    container.setAttribute("role", "alert");
    const box = document.createElement("div");
    box.className = "polymd-alert polymd-alert-caution";
    box.textContent = message;
    container.appendChild(box);
  }

  function renderQuizSuccess(container, form, data) {
    container.textContent = "";
    container.hidden = false;
    container.setAttribute("role", "status");

    const summary = document.createElement("div");
    summary.className = "polymd-quiz-summary";
    const summaryTitle = document.createElement("h3");
    summaryTitle.className = "polymd-quiz-summary-title";
    summaryTitle.textContent = form.getAttribute("data-label-result-heading") || "Your score";
    const summaryScore = document.createElement("p");
    summaryScore.className = "polymd-quiz-summary-score";
    summaryScore.textContent = formatLabel(
      form.getAttribute("data-label-result-summary") || "{score} / {total} ({percentage}%)",
      { score: data.score, total: data.total, percentage: data.percentage }
    );
    summary.appendChild(summaryTitle);
    summary.appendChild(summaryScore);
    container.appendChild(summary);

    const results = Array.isArray(data.results) ? data.results : [];
    if (!results.length) {
      return;
    }

    const list = document.createElement("ul");
    list.className = "polymd-quiz-review-list";
    const unansweredLabel = form.getAttribute("data-label-unanswered") || "Unanswered";

    results.forEach(function (item) {
      const li = document.createElement("li");
      li.className =
        "polymd-quiz-review-item " +
        (item.is_correct ? "polymd-quiz-review-correct" : "polymd-quiz-review-incorrect");

      const header = document.createElement("div");
      header.className = "polymd-quiz-review-header";
      const qLabel = document.createElement("span");
      const baseTitle = formatLabel(
        form.getAttribute("data-label-question") || "Question {number}",
        { number: item.number }
      );
      qLabel.textContent = item.title ? baseTitle + " — " + item.title : baseTitle;
      header.appendChild(qLabel);

      const badge = document.createElement("span");
      badge.className = "polymd-quiz-review-badge";
      badge.textContent = item.is_correct
        ? form.getAttribute("data-label-correct") || "Correct"
        : form.getAttribute("data-label-incorrect") || "Incorrect";
      header.appendChild(badge);

      if (item.is_bonus) {
        const bonus = document.createElement("span");
        bonus.className = "polymd-badge polymd-badge-bonus";
        bonus.textContent = form.getAttribute("data-label-bonus") || "Bonus";
        header.appendChild(bonus);
      }
      li.appendChild(header);

      const meta = document.createElement("p");
      meta.className = "polymd-quiz-review-meta";
      const yoursText = formatLabel(
        form.getAttribute("data-label-yours") || "Your answer: {answer}",
        { answer: item.selected_answer || unansweredLabel }
      );
      const expectedText = formatLabel(
        form.getAttribute("data-label-expected") || "Expected answer: {answer}",
        { answer: item.correct_answer }
      );
      meta.textContent = yoursText + " • " + expectedText;
      li.appendChild(meta);

      if (item.explanation) {
        const expl = document.createElement("p");
        expl.className = "polymd-quiz-review-explanation";
        const explPrefix = form.getAttribute("data-label-explanation") || "Explanation";
        expl.textContent = explPrefix + ": " + item.explanation;
        li.appendChild(expl);
      }

      list.appendChild(li);
    });

    container.appendChild(list);
  }

  function initQuizForms() {
    document.querySelectorAll("form[data-quiz-form]").forEach(function (form) {
      form.addEventListener("submit", async function (event) {
        event.preventDefault();
        const card = form.closest(".polymd-quiz-card");
        const feedback = card ? card.querySelector("[data-quiz-feedback]") : null;
        const submitBtn = form.querySelector("[data-quiz-submit]");
        const nameInput = form.querySelector('input[name="student_name"]');
        const studentName = nameInput ? nameInput.value.trim() : "";

        if (!studentName) {
          if (feedback) {
            renderQuizError(
              feedback,
              form.getAttribute("data-error-invalid-name") || "Invalid full name."
            );
          }
          if (nameInput) {
            nameInput.focus();
          }
          return;
        }

        const answers = {};
        form.querySelectorAll('input[type="radio"]:checked').forEach(function (input) {
          const qNum = input.getAttribute("data-question-number");
          if (qNum) {
            answers[qNum] = input.value;
          }
        });

        const payload = { student_name: studentName, answers: answers };
        const sessionId = form.getAttribute("data-quiz-session-id");
        if (sessionId) {
          payload.session_id = sessionId;
        }

        const defaultLabel = form.getAttribute("data-label-submit") || "Submit answers";
        const submittingLabel = form.getAttribute("data-label-submitting") || "Grading...";
        if (submitBtn) {
          submitBtn.disabled = true;
          submitBtn.textContent = submittingLabel;
        }

        try {
          const response = await fetch(form.getAttribute("action") || "", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          const data = await response.json().catch(function () {
            return {};
          });
          if (!response.ok) {
            if (feedback) {
              const fallback =
                form.getAttribute("data-error-generic") || "Could not submit your quiz.";
              const detail = typeof data.detail === "string" ? data.detail : fallback;
              renderQuizError(feedback, detail);
            }
            return;
          }
          if (feedback) {
            renderQuizSuccess(feedback, form, data);
          }
        } catch (_err) {
          if (feedback) {
            renderQuizError(
              feedback,
              form.getAttribute("data-error-generic") || "Could not submit your quiz."
            );
          }
        } finally {
          if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.textContent = defaultLabel;
          }
        }
      });
    });
  }

  function showAdminFeedback(targetId, message, isError) {
    const el = targetId ? document.getElementById(targetId) : null;
    if (!el) {
      return;
    }
    el.textContent = "";
    el.hidden = false;
    el.setAttribute("role", isError ? "alert" : "status");
    const box = document.createElement("div");
    box.className = "polymd-alert " + (isError ? "polymd-alert-caution" : "polymd-alert-tip");
    box.textContent = message;
    el.appendChild(box);
  }

  function updateDripSummary(summary) {
    if (!summary || typeof summary !== "object") {
      return;
    }
    const summaryEl = document.querySelector("[data-drip-summary-text]");
    if (!summaryEl) {
      return;
    }
    const template = summaryEl.getAttribute("data-summary-template");
    if (!template) {
      return;
    }
    summaryEl.textContent = formatLabel(template, {
      unlocked: summary.unlocked,
      total: summary.total,
      percentage: summary.percentage,
    });
  }

  function applyDripMatrixToDom(matrix) {
    if (!matrix || typeof matrix !== "object") {
      return;
    }
    document.querySelectorAll("[data-drip-toggle]").forEach(function (input) {
      const sid = input.getAttribute("data-session-id");
      const ct = input.getAttribute("data-content-type");
      if (sid && ct && matrix[sid] && typeof matrix[sid][ct] === "boolean") {
        input.checked = matrix[sid][ct];
      }
    });
  }

  function initAdminControls() {
    document.querySelectorAll("[data-sync-trigger]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const url = btn.getAttribute("data-sync-url") || "";
        const slug = btn.getAttribute("data-sync-slug") || "";
        const feedbackId = btn.getAttribute("data-feedback-target") || "";
        const defaultLabel = btn.getAttribute("data-label-default") || "Sync now";
        const busyLabel = btn.getAttribute("data-label-busy") || "Syncing...";
        const okTpl = btn.getAttribute("data-label-success") || "Sync completed ({status}).";
        const errTpl = btn.getAttribute("data-label-error") || "Sync failed: {error}";
        btn.disabled = true;
        btn.textContent = busyLabel;
        try {
          const resp = await fetch(url, { method: "POST" });
          const data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            showAdminFeedback(
              feedbackId,
              formatLabel(errTpl, { error: data.detail || resp.status }),
              true
            );
            return;
          }
          const statusEl = slug
            ? document.querySelector('[data-sync-status="' + slug + '"]')
            : null;
          if (statusEl && data.status) {
            let localizedStatus = String(data.status);
            const rawLabels = statusEl.getAttribute("data-status-labels");
            if (rawLabels) {
              try {
                const statusMap = JSON.parse(rawLabels);
                if (statusMap && typeof statusMap[data.status] === "string") {
                  localizedStatus = statusMap[data.status];
                }
              } catch (_err) {
                // Keep raw status value if labels JSON is malformed.
              }
            }
            statusEl.textContent = localizedStatus;
            statusEl.className = "polymd-badge polymd-status-" + String(data.status);
          }
          const commitEl = slug
            ? document.querySelector('[data-sync-commit="' + slug + '"]')
            : null;
          if (commitEl) {
            commitEl.textContent = data.commit_sha ? String(data.commit_sha).slice(0, 7) : "—";
          }
          const timeEl = slug
            ? document.querySelector('[data-sync-time="' + slug + '"]')
            : null;
          if (timeEl && data.synced_at) {
            timeEl.textContent = String(data.synced_at).slice(0, 19).replace("T", " ");
          }
          const isErr = data.status === "error";
          showAdminFeedback(
            feedbackId,
            isErr
              ? formatLabel(errTpl, { error: data.last_error || "error" })
              : formatLabel(okTpl, { status: data.status || "ok" }),
            isErr
          );
        } catch (_err) {
          showAdminFeedback(feedbackId, formatLabel(errTpl, { error: "network" }), true);
        } finally {
          btn.disabled = false;
          btn.textContent = defaultLabel;
        }
      });
    });

    document.querySelectorAll("[data-drip-toggle]").forEach(function (input) {
      input.addEventListener("change", async function () {
        const url = input.getAttribute("data-toggle-url") || "";
        const sid = input.getAttribute("data-session-id") || "";
        const ct = input.getAttribute("data-content-type") || "";
        const feedbackId = input.getAttribute("data-feedback-target") || "";
        const okLabel = input.getAttribute("data-label-success") || "Visibility updated.";
        const errLabel = input.getAttribute("data-label-error") || "Update failed.";
        const desired = input.checked;
        input.disabled = true;
        try {
          const resp = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sid, content_type: ct, is_visible: desired }),
          });
          const data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            input.checked = !desired;
            showAdminFeedback(feedbackId, errLabel, true);
            return;
          }
          updateDripSummary(data.summary);
          showAdminFeedback(feedbackId, okLabel, false);
        } catch (_err) {
          input.checked = !desired;
          showAdminFeedback(feedbackId, errLabel, true);
        } finally {
          input.disabled = false;
        }
      });
    });

    document.querySelectorAll("[data-drip-bulk]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const url = btn.getAttribute("data-drip-bulk") || "";
        const feedbackId = btn.getAttribute("data-feedback-target") || "";
        const okLabel = btn.getAttribute("data-label-success") || "Visibility updated.";
        const errLabel = btn.getAttribute("data-label-error") || "Update failed.";
        btn.disabled = true;
        try {
          const resp = await fetch(url, { method: "POST" });
          const data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            showAdminFeedback(feedbackId, data.detail || errLabel, true);
            return;
          }
          applyDripMatrixToDom(data.matrix);
          updateDripSummary(data.summary);
          showAdminFeedback(feedbackId, okLabel, false);
        } catch (_err) {
          showAdminFeedback(feedbackId, errLabel, true);
        } finally {
          btn.disabled = false;
        }
      });
    });

    document.querySelectorAll("form[data-drip-import-form]").forEach(function (form) {
      form.addEventListener("submit", async function (event) {
        event.preventDefault();
        const feedbackId = form.getAttribute("data-feedback-target") || "";
        const okLabel = form.getAttribute("data-label-success") || "Imported.";
        const errLabel = form.getAttribute("data-label-error") || "Invalid JSON payload.";
        const textarea = form.querySelector('textarea[name="matrix_json"]');
        let parsed;
        try {
          parsed = JSON.parse(textarea ? textarea.value : "");
        } catch (_err) {
          showAdminFeedback(feedbackId, errLabel, true);
          return;
        }
        try {
          const resp = await fetch(form.getAttribute("action") || "", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(parsed),
          });
          const data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            showAdminFeedback(feedbackId, data.detail || errLabel, true);
            return;
          }
          applyDripMatrixToDom(data.matrix);
          updateDripSummary(data.summary);
          showAdminFeedback(feedbackId, okLabel, false);
        } catch (_err) {
          showAdminFeedback(feedbackId, errLabel, true);
        }
      });
    });
  }

  function foldText(raw) {
    return String(raw || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();
  }

  function highlightContainerText(container, query) {
    if (!container) {
      return 0;
    }
    const tokens = foldText(query)
      .trim()
      .split(/\s+/)
      .filter(Boolean);
    if (!tokens.length) {
      return 0;
    }
    const uniqueTokens = Array.from(new Set(tokens)).sort(function (a, b) {
      return b.length - a.length;
    });

    const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT, {
      acceptNode: function (node) {
        if (!node.nodeValue || !node.nodeValue.trim()) {
          return NodeFilter.FILTER_REJECT;
        }
        const parent = node.parentElement;
        if (parent && (parent.tagName === "SCRIPT" || parent.tagName === "STYLE" || parent.tagName === "MARK")) {
          return NodeFilter.FILTER_REJECT;
        }
        return NodeFilter.FILTER_ACCEPT;
      },
    });

    const textNodes = [];
    let current = walker.nextNode();
    while (current) {
      textNodes.push(current);
      current = walker.nextNode();
    }

    let matchCount = 0;
    textNodes.forEach(function (node) {
      const original = node.nodeValue || "";
      const folded = foldText(original);
      const ranges = [];
      uniqueTokens.forEach(function (tok) {
        let start = 0;
        while (start < folded.length) {
          const idx = folded.indexOf(tok, start);
          if (idx === -1) {
            break;
          }
          ranges.push([idx, idx + tok.length]);
          start = idx + tok.length;
        }
      });
      if (!ranges.length) {
        return;
      }
      ranges.sort(function (a, b) {
        return a[0] - b[0] || b[1] - a[1];
      });
      const merged = [];
      ranges.forEach(function (r) {
        const last = merged[merged.length - 1];
        if (last && r[0] <= last[1]) {
          last[1] = Math.max(last[1], r[1]);
        } else {
          merged.push([r[0], r[1]]);
        }
      });

      const frag = document.createDocumentFragment();
      let cursor = 0;
      merged.forEach(function (r) {
        if (r[0] > cursor) {
          frag.appendChild(document.createTextNode(original.slice(cursor, r[0])));
        }
        const mark = document.createElement("mark");
        mark.className = "hl";
        mark.textContent = original.slice(r[0], r[1]);
        frag.appendChild(mark);
        matchCount += 1;
        cursor = r[1];
      });
      if (cursor < original.length) {
        frag.appendChild(document.createTextNode(original.slice(cursor)));
      }
      if (node.parentNode) {
        node.parentNode.replaceChild(frag, node);
      }
    });
    return matchCount;
  }

  function renderCollectionPreview(explorer, item, query) {
    const preview = explorer.querySelector("[data-collection-preview]");
    if (!preview) {
      return;
    }
    const hlBadge = preview.querySelector("[data-collection-hl-count]");
    if (!item) {
      if (hlBadge) {
        hlBadge.hidden = true;
      }
      return;
    }
    const fileEl = preview.querySelector("[data-preview-file]");
    if (fileEl) {
      fileEl.textContent = item.rel_path || (item.id || "") + ".md";
    }
    const dlEl = preview.querySelector("[data-collection-preview-download]");
    if (dlEl && item.download_url) {
      dlEl.setAttribute("href", item.download_url);
    }
    const titleEl = preview.querySelector("[data-preview-title]");
    if (titleEl) {
      titleEl.textContent = item.title || "";
    }
    const badgesEl = preview.querySelector("[data-preview-badges]");
    if (badgesEl) {
      badgesEl.textContent = "";
      const idBadge = document.createElement("span");
      idBadge.className = "badge polymd-mono";
      idBadge.textContent = item.id || "";
      badgesEl.appendChild(idBadge);
      if (item.category) {
        const catBadge = document.createElement("span");
        catBadge.className = "badge badge-accent";
        catBadge.textContent = item.category;
        badgesEl.appendChild(catBadge);
      }
      if (item.metadata && typeof item.metadata === "object") {
        Object.entries(item.metadata).forEach(function (pair) {
          const metaBadge = document.createElement("span");
          metaBadge.className = "badge";
          metaBadge.textContent = String(pair[0]) + ": " + String(pair[1]);
          badgesEl.appendChild(metaBadge);
        });
      }
      if (Array.isArray(item.tags)) {
        item.tags.forEach(function (tg) {
          const tagBadge = document.createElement("span");
          tagBadge.className = "badge";
          tagBadge.textContent = "#" + String(tg);
          badgesEl.appendChild(tagBadge);
        });
      }
    }
    let summaryEl = preview.querySelector("[data-preview-summary]");
    const bodyWrap = preview.querySelector("[data-preview-body]");
    if (item.summary) {
      if (!summaryEl && bodyWrap) {
        summaryEl = document.createElement("p");
        summaryEl.className = "studio-coll-preview-summary";
        summaryEl.setAttribute("data-preview-summary", "");
        const htmlWrap = preview.querySelector("[data-preview-html]");
        bodyWrap.insertBefore(summaryEl, htmlWrap || null);
      }
      if (summaryEl) {
        summaryEl.textContent = "";
        const strong = document.createElement("strong");
        strong.textContent = (explorer.getAttribute("data-label-summary") || "Summary") + ": ";
        summaryEl.appendChild(strong);
        summaryEl.appendChild(document.createTextNode(item.summary));
        summaryEl.hidden = false;
      }
    } else if (summaryEl) {
      summaryEl.textContent = "";
      summaryEl.hidden = true;
    }

    const htmlEl = preview.querySelector("[data-preview-html]");
    if (htmlEl) {
      if (typeof item.html === "string") {
        htmlEl.innerHTML = item.html;
      } else {
        const tpl = explorer.querySelector('template[data-collection-item-tpl="' + CSS.escape(item.id || "") + '"]');
        htmlEl.innerHTML = tpl ? tpl.innerHTML : "";
      }
    }

    const count =
      highlightContainerText(summaryEl, query) + highlightContainerText(htmlEl, query);
    if (hlBadge) {
      if (count > 0) {
        hlBadge.textContent =
          count === 1
            ? explorer.getAttribute("data-label-hl-one") || "1 match"
            : formatLabel(explorer.getAttribute("data-label-hl-many") || "{count} matches", {
                count: count,
              });
        hlBadge.hidden = false;
      } else {
        hlBadge.textContent = "";
        hlBadge.hidden = true;
      }
    }
    initIcons();
  }

  function itemFromTemplate(explorer, itemId) {
    const tpl = Array.from(explorer.querySelectorAll("template[data-collection-item-tpl]")).find(
      function (el) {
        return el.getAttribute("data-collection-item-tpl") === itemId;
      }
    );
    if (!tpl) {
      return null;
    }
    const rawTags = tpl.getAttribute("data-item-tags") || "";
    return {
      id: itemId,
      rel_path: tpl.getAttribute("data-item-rel-path") || itemId + ".md",
      title: tpl.getAttribute("data-item-title") || "",
      category: tpl.getAttribute("data-item-category") || "",
      summary: tpl.getAttribute("data-item-summary") || "",
      download_url: tpl.getAttribute("data-item-download-url") || "#",
      tags: rawTags ? rawTags.split(",").filter(Boolean) : [],
      metadata: {},
      html: tpl.innerHTML,
    };
  }

  function renderCollectionItems(explorer, items, selectedId, onSelect) {
    const list = explorer.querySelector("[data-collection-results]");
    const countEl = explorer.querySelector("[data-collection-count]");
    if (countEl) {
      if (items.length === 1) {
        countEl.textContent = explorer.getAttribute("data-label-count-one") || "1 item found";
      } else {
        countEl.textContent = formatLabel(
          explorer.getAttribute("data-label-count-many") || "{count} items found",
          { count: items.length }
        );
      }
    }
    if (!list) {
      return;
    }
    list.textContent = "";
    if (!items.length) {
      const empty = document.createElement("p");
      empty.className = "studio-muted studio-empty-state";
      empty.textContent = explorer.getAttribute("data-label-no-results") || "No matching items found.";
      list.appendChild(empty);
      return;
    }

    items.forEach(function (item) {
      const isActive = item.id === selectedId;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "collection-item" + (isActive ? " is-active" : "");
      btn.setAttribute("data-collection-item", "");
      btn.setAttribute("data-item-id", item.id || "");
      btn.setAttribute("aria-pressed", isActive ? "true" : "false");

      const top = document.createElement("div");
      top.className = "studio-coll-item-top";
      const idBadge = document.createElement("span");
      idBadge.className = "badge polymd-mono";
      idBadge.textContent = item.id || "";
      top.appendChild(idBadge);
      if (item.category) {
        const catBadge = document.createElement("span");
        catBadge.className = "badge badge-accent";
        catBadge.textContent = item.category;
        top.appendChild(catBadge);
      }
      btn.appendChild(top);

      const title = document.createElement("div");
      title.className = "studio-coll-item-title";
      title.textContent = item.title || "";
      btn.appendChild(title);

      if (item.metadata && typeof item.metadata === "object") {
        const entries = Object.entries(item.metadata);
        if (entries.length) {
          const metaWrap = document.createElement("div");
          metaWrap.className = "studio-coll-item-meta";
          entries.forEach(function (pair) {
            const span = document.createElement("span");
            span.className = "studio-meta-text";
            span.textContent = String(pair[0]) + ": " + String(pair[1]);
            metaWrap.appendChild(span);
          });
          btn.appendChild(metaWrap);
        }
      }

      btn.addEventListener("click", function () {
        onSelect(item);
      });
      list.appendChild(btn);
    });
  }

  function initCollectionExplorers() {
    document.querySelectorAll("[data-collection-explorer]").forEach(function (explorer) {
      const form = explorer.querySelector("[data-collection-form]");
      const searchUrl = explorer.getAttribute("data-search-url");
      if (!form || !searchUrl) {
        return;
      }
      const queryInput = form.querySelector("[data-collection-query]");
      const catPills = Array.from(form.querySelectorAll("[data-collection-cat-pill]"));
      const tagPills = Array.from(form.querySelectorAll("[data-collection-tag-pill]"));
      let activeCategory = "";
      let activeTag = "";
      let activeItems = [];
      let activeItemId = "";
      let timerId = null;

      const initialActive = explorer.querySelector("[data-collection-item].is-active");
      if (initialActive) {
        activeItemId = initialActive.getAttribute("data-item-id") || "";
      }

      const markActiveListButton = function (itemId) {
        explorer.querySelectorAll("[data-collection-item]").forEach(function (btn) {
          const isMatch = btn.getAttribute("data-item-id") === itemId;
          btn.classList.toggle("is-active", isMatch);
          btn.setAttribute("aria-pressed", isMatch ? "true" : "false");
        });
      };

      const selectItem = function (item) {
        if (!item) {
          return;
        }
        activeItemId = item.id || "";
        markActiveListButton(activeItemId);
        renderCollectionPreview(explorer, item, queryInput ? queryInput.value : "");
      };

      // Bind initial server-rendered list buttons for instant offline switching.
      explorer.querySelectorAll("[data-collection-item]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          const itemId = btn.getAttribute("data-item-id") || "";
          const cached = activeItems.find(function (it) {
            return it.id === itemId;
          });
          selectItem(cached || itemFromTemplate(explorer, itemId));
        });
      });

      const syncPillState = function () {
        catPills.forEach(function (pill) {
          const val = pill.getAttribute("data-collection-cat-pill") || "";
          const active = val === activeCategory;
          pill.classList.toggle("btn-dark", active);
          pill.setAttribute("aria-pressed", active ? "true" : "false");
        });
        tagPills.forEach(function (pill) {
          const val = pill.getAttribute("data-collection-tag-pill") || "";
          const active = val === activeTag;
          pill.classList.toggle("badge-accent", active);
          pill.setAttribute("aria-pressed", active ? "true" : "false");
        });
      };

      const runSearch = async function () {
        const params = new URLSearchParams();
        const query = queryInput ? queryInput.value.trim() : "";
        if (query) {
          params.set("q", query);
        }
        if (activeCategory) {
          params.set("category", activeCategory);
        }
        if (activeTag) {
          params.set("tag", activeTag);
        }
        const qs = params.toString();
        const url = qs ? searchUrl + "?" + qs : searchUrl;
        try {
          const response = await fetch(url, { headers: { Accept: "application/json" } });
          if (!response.ok) {
            return;
          }
          const data = await response.json();
          if (Array.isArray(data.items)) {
            activeItems = data.items;
            const keepCurrent = activeItems.find(function (it) {
              return it.id === activeItemId;
            });
            const nextSelected = keepCurrent || activeItems[0] || null;
            activeItemId = nextSelected ? nextSelected.id : "";
            renderCollectionItems(explorer, activeItems, activeItemId, selectItem);
            renderCollectionPreview(explorer, nextSelected, query);
          }
        } catch (_err) {
          // Keep current server-rendered list on transient network failure.
        }
      };

      const scheduleSearch = function () {
        if (timerId !== null) {
          window.clearTimeout(timerId);
        }
        timerId = window.setTimeout(runSearch, 180);
      };

      catPills.forEach(function (pill) {
        pill.addEventListener("click", function () {
          activeCategory = pill.getAttribute("data-collection-cat-pill") || "";
          syncPillState();
          runSearch();
        });
      });

      tagPills.forEach(function (pill) {
        pill.addEventListener("click", function () {
          activeTag = pill.getAttribute("data-collection-tag-pill") || "";
          syncPillState();
          runSearch();
        });
      });

      if (queryInput) {
        queryInput.addEventListener("input", scheduleSearch);
      }
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        runSearch();
      });
      form.addEventListener("reset", function () {
        activeCategory = "";
        activeTag = "";
        syncPillState();
        window.setTimeout(runSearch, 0);
      });
    });
  }

  function initClientTabGroups() {
    document.querySelectorAll("[data-client-tabs]").forEach(function (group) {
      const tabs = Array.from(group.querySelectorAll("[data-client-tab]"));
      const panels = Array.from(group.querySelectorAll("[data-client-panel]"));
      if (!tabs.length) {
        return;
      }
      const activate = function (key) {
        tabs.forEach(function (tab) {
          const active = tab.getAttribute("data-client-tab") === key;
          tab.classList.toggle("is-active", active);
          tab.setAttribute("aria-selected", active ? "true" : "false");
          tab.setAttribute("tabindex", active ? "0" : "-1");
        });
        panels.forEach(function (panel) {
          panel.hidden = panel.getAttribute("data-client-panel") !== key;
        });
      };
      tabs.forEach(function (tab) {
        tab.addEventListener("click", function () {
          const key = tab.getAttribute("data-client-tab");
          if (key) {
            activate(key);
          }
        });
      });
    });
  }

  function initCohortExplorers() {
    document.querySelectorAll("[data-cohort-explorer]").forEach(function (explorer) {
      const buttons = Array.from(explorer.querySelectorAll("[data-cohort-view-btn]"));
      const panes = Array.from(explorer.querySelectorAll("[data-cohort-pane]"));
      if (!buttons.length || !panes.length) {
        return;
      }
      const activate = function (viewId) {
        buttons.forEach(function (btn) {
          const key = btn.getAttribute("data-cohort-view-btn");
          const active = key === viewId;
          btn.setAttribute("aria-pressed", active ? "true" : "false");
          if (key === "overview") {
            btn.classList.toggle("btn-dark", active);
          } else {
            btn.classList.toggle("btn-accent", active);
          }
        });
        panes.forEach(function (pane) {
          pane.hidden = pane.getAttribute("data-cohort-pane") !== viewId;
        });
      };
      buttons.forEach(function (btn) {
        btn.addEventListener("click", function () {
          const viewId = btn.getAttribute("data-cohort-view-btn");
          if (viewId) {
            activate(viewId);
          }
        });
      });
      explorer.querySelectorAll("[data-cohort-jump]").forEach(function (trigger) {
        trigger.addEventListener("click", function (event) {
          const targetId = trigger.getAttribute("data-cohort-jump");
          if (targetId) {
            event.preventDefault();
            activate(targetId);
          }
        });
      });
    });
  }

  function initSessionsViewSwitcher() {
    document.querySelectorAll("[data-sessions-view-switcher]").forEach(function (switcher) {
      const container = document.querySelector("[data-sessions-container]");
      if (!container) {
        return;
      }
      const buttons = Array.from(switcher.querySelectorAll("[data-sessions-view-btn]"));
      buttons.forEach(function (btn) {
        btn.addEventListener("click", function () {
          const nextView = btn.getAttribute("data-sessions-view-btn");
          if (!nextView) {
            return;
          }
          container.setAttribute("data-sessions-view", nextView);
          buttons.forEach(function (other) {
            const active = other === btn;
            other.classList.toggle("btn-dark", active);
            other.setAttribute("aria-pressed", active ? "true" : "false");
          });
        });
      });
    });
  }

  function initQuickSessionSelect() {
    document.querySelectorAll("[data-quick-session-select]").forEach(function (select) {
      select.addEventListener("change", function () {
        const target = select.value;
        if (target && target.startsWith("/")) {
          window.location.href = target;
        }
      });
    });
    document.querySelectorAll("[data-scroll-top]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initThemeToggle();
    initIcons();
    initKatex();
    initMermaid();
    initCopyButtons();
    initAccessibleTabs();
    initReadingProgressAndToc();
    initQuizForms();
    initAdminControls();
    initCollectionExplorers();
    initClientTabGroups();
    initCohortExplorers();
    initSessionsViewSwitcher();
    initQuickSessionSelect();
  });
})();
