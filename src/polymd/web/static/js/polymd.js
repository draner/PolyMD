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

  function initMermaid() {
    const diagrams = document.querySelectorAll(".mermaid");
    if (!diagrams.length || !window.mermaid) {
      return;
    }
    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: "neutral",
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
          btn.textContent = btn.getAttribute("data-copied-label") || "Copied";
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
    const article = document.querySelector("[data-reading-article]");
    const tocLinks = Array.from(document.querySelectorAll("[data-toc-link]"));

    if (bar && article) {
      const updateProgress = function () {
        const rect = article.getBoundingClientRect();
        const total = Math.max(1, article.offsetHeight - window.innerHeight * 0.5);
        const scrolled = Math.min(total, Math.max(0, -rect.top));
        const pct = Math.round((scrolled / total) * 100);
        bar.style.width = pct + "%";
        if (progressEl) {
          progressEl.setAttribute("aria-valuenow", String(pct));
        }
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
              l.classList.remove("polymd-toc-active");
              l.removeAttribute("aria-current");
            });
            const active = linkById.get(entry.target.id);
            if (active) {
              active.classList.add("polymd-toc-active");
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

  function renderCollectionItems(explorer, items) {
    const grid = explorer.querySelector("[data-collection-results]");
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
    if (!grid) {
      return;
    }
    grid.textContent = "";
    if (!items.length) {
      const empty = document.createElement("p");
      empty.className = "polymd-collection-empty";
      empty.textContent = explorer.getAttribute("data-label-no-results") || "No matching items found.";
      grid.appendChild(empty);
      return;
    }

    const downloadLabel = explorer.getAttribute("data-label-download") || "Download Markdown";
    items.forEach(function (item) {
      const card = document.createElement("article");
      card.className = "polymd-collection-item";

      const top = document.createElement("div");
      top.className = "polymd-collection-item-top";
      const idBadge = document.createElement("span");
      idBadge.className = "polymd-badge polymd-badge-muted";
      idBadge.textContent = item.id || "";
      top.appendChild(idBadge);
      if (item.category) {
        const catBadge = document.createElement("span");
        catBadge.className = "polymd-badge polymd-badge-accent";
        catBadge.textContent = item.category;
        top.appendChild(catBadge);
      }
      card.appendChild(top);

      const title = document.createElement("h4");
      title.className = "polymd-collection-item-title";
      title.textContent = item.title || "";
      card.appendChild(title);

      if (item.summary) {
        const summary = document.createElement("p");
        summary.className = "polymd-collection-item-summary";
        summary.textContent = item.summary;
        card.appendChild(summary);
      }

      if (item.metadata && typeof item.metadata === "object") {
        const entries = Object.entries(item.metadata);
        if (entries.length) {
          const dl = document.createElement("dl");
          dl.className = "polymd-collection-meta";
          entries.forEach(function (pair) {
            const wrap = document.createElement("div");
            wrap.className = "polymd-collection-meta-pair";
            const dt = document.createElement("dt");
            dt.textContent = String(pair[0]);
            const dd = document.createElement("dd");
            dd.textContent = String(pair[1]);
            wrap.appendChild(dt);
            wrap.appendChild(dd);
            dl.appendChild(wrap);
          });
          card.appendChild(dl);
        }
      }

      if (Array.isArray(item.tags) && item.tags.length) {
        const ul = document.createElement("ul");
        ul.className = "polymd-tag-list";
        item.tags.forEach(function (tg) {
          const li = document.createElement("li");
          li.className = "polymd-tag";
          li.textContent = String(tg);
          ul.appendChild(li);
        });
        card.appendChild(ul);
      }

      const actions = document.createElement("div");
      actions.className = "polymd-collection-item-actions";
      const link = document.createElement("a");
      link.href = item.download_url || "#";
      link.className = "polymd-btn polymd-btn-secondary";
      link.textContent = downloadLabel;
      actions.appendChild(link);
      card.appendChild(actions);

      grid.appendChild(card);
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
      const categorySelect = form.querySelector("[data-collection-category]");
      const tagSelect = form.querySelector("[data-collection-tag]");
      let timerId = null;

      const runSearch = async function () {
        const params = new URLSearchParams();
        if (queryInput && queryInput.value.trim()) {
          params.set("q", queryInput.value.trim());
        }
        if (categorySelect && categorySelect.value) {
          params.set("category", categorySelect.value);
        }
        if (tagSelect && tagSelect.value) {
          params.set("tag", tagSelect.value);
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
            renderCollectionItems(explorer, data.items);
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

      if (queryInput) {
        queryInput.addEventListener("input", scheduleSearch);
      }
      if (categorySelect) {
        categorySelect.addEventListener("change", runSearch);
      }
      if (tagSelect) {
        tagSelect.addEventListener("change", runSearch);
      }
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        runSearch();
      });
      form.addEventListener("reset", function () {
        window.setTimeout(runSearch, 0);
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initIcons();
    initKatex();
    initMermaid();
    initCopyButtons();
    initAccessibleTabs();
    initReadingProgressAndToc();
    initQuizForms();
    initCollectionExplorers();
  });
})();
