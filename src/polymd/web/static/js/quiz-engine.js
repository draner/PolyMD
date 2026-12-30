/* PolyMD Swiss Academic Studio — Interactive Quiz Engine (UMD, offline).
 * Features: remembered student name, sessionStorage draft autosave, beforeunload
 * dirty guard, live sticky progress, accessible error summary + inline errors,
 * single-attempt confirmation modal (focus trap / Escape / focus restore), and
 * inline per-question grading review after server-side grading succeeds.
 */

(function (root, factory) {
  "use strict";
  const api = factory(root);
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDQuizEngine = api;
  }
})(typeof window !== "undefined" ? window : globalThis, function (root) {
  "use strict";

  const STUDENT_NAME_STORAGE_KEY = "polymd-student-name";
  const DRAFT_KEY_PREFIX = "polymd-quiz-draft:";
  const MIN_STUDENT_NAME_LENGTH = 3;
  const MAX_STUDENT_NAME_LENGTH = 100;
  const CONTROL_CHAR_RE = /[\u0000-\u001f\u007f-\u009f]/;
  const NAME_TOKEN_RE = /^\p{L}+(?:[-'\u2019]\p{L}+)*$/u;

  function formatLabel(template, params) {
    const map = params || {};
    return Object.keys(map).reduce(function (acc, key) {
      return acc.replace(new RegExp("\\{" + key + "\\}", "g"), String(map[key]));
    }, String(template || ""));
  }

  function safeGetStorage(kind) {
    try {
      if (root && root[kind]) {
        return root[kind];
      }
    } catch (_err) {
      return null;
    }
    return null;
  }

  function getDraftStorageKey(courseSlug, quizId) {
    const slug = String(courseSlug || "default").trim() || "default";
    const id = String(quizId || "quiz").trim() || "quiz";
    return DRAFT_KEY_PREFIX + slug + ":" + id;
  }

  function loadStudentName(storage) {
    if (!storage || typeof storage.getItem !== "function") {
      return "";
    }
    try {
      const raw = storage.getItem(STUDENT_NAME_STORAGE_KEY);
      return typeof raw === "string" ? raw.trim() : "";
    } catch (_err) {
      return "";
    }
  }

  function saveStudentName(storage, rawName) {
    if (!storage || typeof storage.setItem !== "function") {
      return;
    }
    const trimmed = String(rawName || "").trim();
    if (!trimmed) {
      return;
    }
    try {
      storage.setItem(STUDENT_NAME_STORAGE_KEY, trimmed);
    } catch (_err) {
      // Ignore quota / privacy mode errors.
    }
  }

  function sanitizeAnswers(rawAnswers) {
    const cleaned = {};
    if (!rawAnswers || typeof rawAnswers !== "object" || Array.isArray(rawAnswers)) {
      return cleaned;
    }
    Object.keys(rawAnswers).forEach(function (key) {
      const val = rawAnswers[key];
      if (typeof val === "string" && val.trim().length > 0) {
        cleaned[String(key)] = val.trim();
      }
    });
    return cleaned;
  }

  function loadDraft(storage, courseSlug, quizId) {
    if (!storage || typeof storage.getItem !== "function") {
      return {};
    }
    try {
      const raw = storage.getItem(getDraftStorageKey(courseSlug, quizId));
      if (!raw) {
        return {};
      }
      const parsed = JSON.parse(raw);
      return sanitizeAnswers(parsed);
    } catch (_err) {
      return {};
    }
  }

  function clearDraft(storage, courseSlug, quizId) {
    if (!storage || typeof storage.removeItem !== "function") {
      return;
    }
    try {
      storage.removeItem(getDraftStorageKey(courseSlug, quizId));
    } catch (_err) {
      // Ignore storage errors.
    }
  }

  function saveDraft(storage, courseSlug, quizId, answers) {
    if (!storage || typeof storage.setItem !== "function") {
      return;
    }
    const cleaned = sanitizeAnswers(answers);
    if (Object.keys(cleaned).length === 0) {
      clearDraft(storage, courseSlug, quizId);
      return;
    }
    try {
      storage.setItem(getDraftStorageKey(courseSlug, quizId), JSON.stringify(cleaned));
    } catch (_err) {
      // Ignore quota / privacy mode errors.
    }
  }

  function isDirty(answers) {
    return Object.keys(sanitizeAnswers(answers)).length > 0;
  }

  function computeProgress(totalQuestions, answers) {
    const total = Math.max(0, Number.isFinite(Number(totalQuestions)) ? Math.floor(Number(totalQuestions)) : 0);
    if (total === 0) {
      return { answered: 0, total: 0, percentage: 0 };
    }
    const cleaned = sanitizeAnswers(answers);
    const rawCount = Object.keys(cleaned).length;
    const answered = Math.min(total, rawCount);
    const percentage = Math.round((answered / total) * 100);
    return { answered: answered, total: total, percentage: percentage };
  }

  function validateStudentNameClient(rawName) {
    if (typeof rawName !== "string") {
      return false;
    }
    if (CONTROL_CHAR_RE.test(rawName)) {
      return false;
    }
    const normalizedSource = typeof rawName.normalize === "function" ? rawName.normalize("NFC") : rawName;
    const normalized = normalizedSource.trim().split(/\s+/).filter(Boolean).join(" ");
    if (
      normalized.length < MIN_STUDENT_NAME_LENGTH ||
      normalized.length > MAX_STUDENT_NAME_LENGTH
    ) {
      return false;
    }
    const tokens = normalized.split(" ");
    if (tokens.length < 2) {
      return false;
    }
    return tokens.every(function (token) {
      return NAME_TOKEN_RE.test(token);
    });
  }

  function buildValidationErrors(state, labels) {
    const s = state || {};
    const l = labels || {};
    const errors = [];
    if (!validateStudentNameClient(s.studentName || "")) {
      errors.push({
        fieldId: s.nameFieldId || "",
        message: l.invalidName || "Please enter a valid full name (at least first and last name).",
      });
    }
    return errors;
  }

  function buildErrorSummaryModel(errors, heading) {
    return {
      heading: heading || "There is a problem",
      items: Array.isArray(errors) ? errors.slice() : [],
    };
  }

  function shouldConfirmSubmission(isSingleAttempt) {
    return isSingleAttempt === true || isSingleAttempt === "true";
  }

  function buildConfirmationModel(options) {
    const opts = options || {};
    const total = Math.max(0, Number.isFinite(Number(opts.total)) ? Math.floor(Number(opts.total)) : 0);
    const answered = Math.min(
      total,
      Math.max(0, Number.isFinite(Number(opts.answered)) ? Math.floor(Number(opts.answered)) : 0)
    );
    const unanswered = Math.max(0, total - answered);
    const labels = opts.labels || {};
    const hasUnanswered = unanswered > 0;
    return {
      answered: answered,
      total: total,
      unanswered: unanswered,
      hasUnanswered: hasUnanswered,
      summaryText: formatLabel(
        labels.summary || "You have answered {answered} of {total} questions.",
        { answered: answered, total: total }
      ),
      unansweredText: hasUnanswered
        ? formatLabel(
            labels.unansweredWarning || "{unanswered} question(s) are still unanswered.",
            { unanswered: unanswered }
          )
        : String(labels.allAnswered || "All questions are answered."),
    };
  }

  function normalizeReviewItem(item, labels) {
    const data = item || {};
    const l = labels || {};
    const baseTitle = formatLabel(l.question || "Question {number}", {
      number: data.number,
    });
    const headingText = data.title ? baseTitle + " — " + data.title : baseTitle;
    const isCorrect = Boolean(data.is_correct);
    const isBonus = Boolean(data.is_bonus);
    const unansweredLabel = l.unanswered || "Unanswered";
    const selectedLabel = data.selected_answer ? String(data.selected_answer) : unansweredLabel;
    return {
      number: data.number,
      headingText: headingText,
      isCorrect: isCorrect,
      isBonus: isBonus,
      badgeText: isCorrect ? l.correct || "Correct" : l.incorrect || "Incorrect",
      bonusText: l.bonus || "Bonus",
      yoursText: formatLabel(l.yours || "Your answer: {answer}", {
        answer: selectedLabel,
      }),
      expectedText: formatLabel(l.expected || "Expected answer: {answer}", {
        answer: data.correct_answer,
      }),
      explanationLabel: l.explanation || "Explanation",
      explanationText: data.explanation ? String(data.explanation) : "",
    };
  }

  function notifyToast(message, type) {
    if (root && root.PolyMDFeedback && typeof root.PolyMDFeedback.toast === "function") {
      root.PolyMDFeedback.toast(message, { type: type || "info" });
    }
  }

  function getFocusableElements(container) {
    if (!container || typeof container.querySelectorAll !== "function") {
      return [];
    }
    const selector =
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    return Array.prototype.slice.call(container.querySelectorAll(selector)).filter(function (el) {
      return !el.hidden && el.offsetParent !== null;
    });
  }

  function findElementByAttr(container, selector, attrName, attrValue) {
    const target = String(attrValue);
    const list = container.querySelectorAll(selector);
    for (let i = 0; i < list.length; i += 1) {
      if (list[i].getAttribute(attrName) === target) {
        return list[i];
      }
    }
    return null;
  }

  function readAnswersFromForm(form) {
    const answers = {};
    const checked = form.querySelectorAll('input[type="radio"]:checked');
    Array.prototype.forEach.call(checked, function (input) {
      const qNum = input.getAttribute("data-question-number");
      if (qNum && input.value) {
        answers[qNum] = input.value;
      }
    });
    return answers;
  }

  function updateDescribedBy(el, token, include) {
    if (!el || !token) {
      return;
    }
    const existing = (el.getAttribute("aria-describedby") || "")
      .split(/\s+/)
      .filter(Boolean);
    const idx = existing.indexOf(token);
    if (include && idx === -1) {
      existing.push(token);
    } else if (!include && idx !== -1) {
      existing.splice(idx, 1);
    }
    if (existing.length > 0) {
      el.setAttribute("aria-describedby", existing.join(" "));
    } else {
      el.removeAttribute("aria-describedby");
    }
  }

  function renderErrorSummary(doc, summaryEl, model, focusSummary) {
    if (!summaryEl) {
      return;
    }
    summaryEl.textContent = "";
    if (!model || !model.items || model.items.length === 0) {
      summaryEl.hidden = true;
      return;
    }
    const title = doc.createElement("h3");
    title.className = "sas-quiz-error-summary-title polymd-quiz-error-summary-title";
    title.textContent = model.heading;
    summaryEl.appendChild(title);

    const list = doc.createElement("ul");
    list.className = "sas-quiz-error-summary-list polymd-quiz-error-summary-list";
    model.items.forEach(function (err) {
      const li = doc.createElement("li");
      if (err.fieldId) {
        const link = doc.createElement("a");
        link.href = "#" + err.fieldId;
        link.className = "sas-quiz-error-link polymd-quiz-error-link";
        link.textContent = err.message;
        link.addEventListener("click", function (ev) {
          ev.preventDefault();
          const target = doc.getElementById(err.fieldId);
          if (target && typeof target.focus === "function") {
            target.focus();
          }
        });
        li.appendChild(link);
      } else {
        li.textContent = err.message;
      }
      list.appendChild(li);
    });
    summaryEl.appendChild(list);
    summaryEl.hidden = false;
    if (focusSummary && typeof summaryEl.focus === "function") {
      summaryEl.focus();
    }
  }

  function clearInlineFieldError(nameInput, errorEl) {
    if (nameInput) {
      nameInput.removeAttribute("aria-invalid");
      if (errorEl && errorEl.id) {
        updateDescribedBy(nameInput, errorEl.id, false);
      }
    }
    if (errorEl) {
      errorEl.textContent = "";
      errorEl.hidden = true;
    }
  }

  function showInlineFieldError(nameInput, errorEl, message) {
    if (errorEl) {
      errorEl.textContent = message;
      errorEl.hidden = false;
      if (nameInput && errorEl.id) {
        updateDescribedBy(nameInput, errorEl.id, true);
      }
    }
    if (nameInput) {
      nameInput.setAttribute("aria-invalid", "true");
    }
  }

  function renderInlineGradingReview(doc, card, form, data, labels) {
    const feedback = card ? card.querySelector("[data-quiz-feedback]") : null;
    const results = Array.isArray(data && data.results) ? data.results : [];

    // Reset previous review decorations so repeat formative submissions stay clean.
    Array.prototype.forEach.call(
      form.querySelectorAll("[data-quiz-question]"),
      function (fieldset) {
        fieldset.classList.remove("is-correct", "is-incorrect", "sas-quiz-q-correct", "sas-quiz-q-incorrect");
        const slot = fieldset.querySelector("[data-quiz-inline-review]");
        if (slot) {
          slot.textContent = "";
          slot.hidden = true;
        }
      }
    );

    results.forEach(function (rawItem) {
      const normalized = normalizeReviewItem(rawItem, labels);
      const fieldset = findElementByAttr(
        form,
        "[data-quiz-question]",
        "data-quiz-question",
        normalized.number
      );
      if (!fieldset) {
        return;
      }
      fieldset.classList.add(
        normalized.isCorrect ? "is-correct" : "is-incorrect",
        normalized.isCorrect ? "sas-quiz-q-correct" : "sas-quiz-q-incorrect"
      );

      const slot = fieldset.querySelector("[data-quiz-inline-review]");
      if (!slot) {
        return;
      }
      slot.textContent = "";
      const header = doc.createElement("div");
      header.className = "sas-quiz-inline-review-header polymd-quiz-review-header";

      const badge = doc.createElement("span");
      badge.className =
        "sas-quiz-review-badge polymd-quiz-review-badge " +
        (normalized.isCorrect ? "is-correct" : "is-incorrect");
      const glyph = doc.createElement("span");
      glyph.setAttribute("aria-hidden", "true");
      glyph.textContent = normalized.isCorrect ? "✓ " : "✗ ";
      badge.appendChild(glyph);
      badge.appendChild(doc.createTextNode(normalized.badgeText));
      header.appendChild(badge);

      if (normalized.isBonus) {
        const bonus = doc.createElement("span");
        bonus.className = "sas-badge sas-badge-warning polymd-badge polymd-badge-bonus";
        bonus.textContent = normalized.bonusText;
        header.appendChild(bonus);
      }
      slot.appendChild(header);

      const meta = doc.createElement("p");
      meta.className = "sas-quiz-inline-review-meta polymd-quiz-review-meta";
      meta.textContent = normalized.yoursText + " • " + normalized.expectedText;
      slot.appendChild(meta);

      if (normalized.explanationText) {
        const expl = doc.createElement("p");
        expl.className = "sas-quiz-inline-review-explanation polymd-quiz-review-explanation";
        const strong = doc.createElement("strong");
        strong.textContent = normalized.explanationLabel + ": ";
        expl.appendChild(strong);
        expl.appendChild(doc.createTextNode(normalized.explanationText));
        slot.appendChild(expl);
      }
      slot.hidden = false;
    });

    if (feedback) {
      feedback.textContent = "";
      feedback.hidden = false;
      feedback.setAttribute("role", "status");

      const summary = doc.createElement("div");
      summary.className = "sas-quiz-summary polymd-quiz-summary";

      const summaryTitle = doc.createElement("h3");
      summaryTitle.className = "sas-quiz-summary-title polymd-quiz-summary-title";
      summaryTitle.textContent = labels.resultHeading || "Your score";
      summary.appendChild(summaryTitle);

      const summaryScore = doc.createElement("p");
      summaryScore.className = "sas-quiz-summary-score polymd-quiz-summary-score";
      summaryScore.textContent = formatLabel(
        labels.resultSummary || "{score} / {total} ({percentage}%)",
        { score: data.score, total: data.total, percentage: data.percentage }
      );
      summary.appendChild(summaryScore);

      if (results.length > 0) {
        const correctCount = results.filter(function (r) {
          return Boolean(r && r.is_correct);
        }).length;
        const stats = doc.createElement("p");
        stats.className = "sas-quiz-summary-stats polymd-quiz-summary-stats";
        stats.textContent = formatLabel(
          labels.resultBreakdown || "{correct} / {total} correct",
          { correct: correctCount, total: results.length }
        );
        summary.appendChild(stats);
      }

      feedback.appendChild(summary);
      if (typeof feedback.focus === "function") {
        feedback.focus();
      }
    }
  }

  function createModalController(modalEl, doc, onConfirm) {
    if (!modalEl) {
      return null;
    }
    const cancelButtons = modalEl.querySelectorAll("[data-quiz-modal-cancel]");
    const confirmBtn = modalEl.querySelector("[data-quiz-modal-confirm]");
    const summaryEl = modalEl.querySelector("[data-quiz-modal-summary]");
    const unansweredEl = modalEl.querySelector("[data-quiz-modal-unanswered]");
    let openerEl = null;
    let isOpen = false;

    function handleKeydown(event) {
      if (!isOpen) {
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        close();
        return;
      }
      if (event.key === "Tab") {
        const focusables = getFocusableElements(modalEl);
        if (focusables.length === 0) {
          event.preventDefault();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (event.shiftKey && doc.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && doc.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }

    function open(model, triggerEl) {
      openerEl = triggerEl || null;
      if (summaryEl) {
        summaryEl.textContent = model.summaryText;
      }
      if (unansweredEl) {
        unansweredEl.textContent = model.unansweredText;
        unansweredEl.classList.toggle("is-warning", model.hasUnanswered);
      }
      modalEl.hidden = false;
      isOpen = true;
      doc.addEventListener("keydown", handleKeydown);
      const focusTarget =
        (cancelButtons.length > 0 ? cancelButtons[0] : confirmBtn) || modalEl;
      if (focusTarget && typeof focusTarget.focus === "function") {
        focusTarget.focus();
      }
    }

    function close() {
      if (!isOpen) {
        return;
      }
      isOpen = false;
      modalEl.hidden = true;
      doc.removeEventListener("keydown", handleKeydown);
      if (openerEl && typeof openerEl.focus === "function") {
        openerEl.focus();
      }
    }

    Array.prototype.forEach.call(cancelButtons, function (btn) {
      btn.addEventListener("click", close);
    });

    if (confirmBtn) {
      confirmBtn.addEventListener("click", function () {
        close();
        if (typeof onConfirm === "function") {
          onConfirm();
        }
      });
    }

    modalEl.addEventListener("click", function (event) {
      if (event.target === modalEl) {
        close();
      }
    });

    return { open: open, close: close };
  }

  function initQuizForm(form, options) {
    if (!form || form.getAttribute("data-quiz-initialized") === "true") {
      return null;
    }
    form.setAttribute("data-quiz-initialized", "true");

    const opts = options || {};
    const doc = opts.doc || (typeof document !== "undefined" ? document : null);
    if (!doc) {
      return null;
    }
    const localStore = opts.localStorage !== undefined ? opts.localStorage : safeGetStorage("localStorage");
    const sessionStore = opts.sessionStorage !== undefined ? opts.sessionStorage : safeGetStorage("sessionStorage");
    const fetchFn = opts.fetchFn || (root && typeof root.fetch === "function" ? root.fetch.bind(root) : null);

    const card = form.closest("[data-quiz-card], .polymd-quiz-card");
    const courseSlug = form.getAttribute("data-course-slug") || "default";
    const quizId = form.getAttribute("data-quiz-id") || form.getAttribute("data-quiz-session-id") || "quiz";
    const isSingleAttempt = shouldConfirmSubmission(form.getAttribute("data-single-attempt"));
    const nameInput = form.querySelector('input[name="student_name"]');
    const nameErrorEl = form.querySelector("[data-quiz-name-error]");
    const errorSummaryEl = form.querySelector("[data-quiz-error-summary]");
    const submitBtn = form.querySelector("[data-quiz-submit]");
    const progressRoot = card ? card.querySelector("[data-quiz-progress]") : null;
    const progressFill = card ? card.querySelector("[data-quiz-progress-fill]") : null;
    const progressText = card ? card.querySelector("[data-quiz-progress-text]") : null;
    const draftNoticeEl = card ? card.querySelector("[data-quiz-draft-notice]") : null;
    const modalEl = card ? card.querySelector("[data-quiz-confirm-modal]") : null;
    const totalQuestions = form.querySelectorAll("[data-quiz-question]").length;

    const labels = {
      submit: form.getAttribute("data-label-submit") || "Submit answers",
      submitting: form.getAttribute("data-label-submitting") || "Grading...",
      resultHeading: form.getAttribute("data-label-result-heading") || "Your score",
      resultSummary: form.getAttribute("data-label-result-summary") || "{score} / {total} ({percentage}%)",
      resultBreakdown: form.getAttribute("data-label-result-breakdown") || "{correct} / {total} correct",
      correct: form.getAttribute("data-label-correct") || "Correct",
      incorrect: form.getAttribute("data-label-incorrect") || "Incorrect",
      expected: form.getAttribute("data-label-expected") || "Expected answer: {answer}",
      yours: form.getAttribute("data-label-yours") || "Your answer: {answer}",
      explanation: form.getAttribute("data-label-explanation") || "Explanation",
      unanswered: form.getAttribute("data-label-unanswered") || "Unanswered",
      bonus: form.getAttribute("data-label-bonus") || "Bonus",
      question: form.getAttribute("data-label-question") || "Question {number}",
      progress: form.getAttribute("data-label-progress") || "{answered} / {total} answered",
      errorGeneric: form.getAttribute("data-error-generic") || "Could not submit your quiz.",
      invalidName: form.getAttribute("data-error-invalid-name") || "Please enter a valid full name (at least first and last name).",
      errorSummaryHeading: form.getAttribute("data-error-summary-heading") || "There is a problem with your submission",
      confirmSummary: form.getAttribute("data-label-confirm-summary") || "You have answered {answered} of {total} questions.",
      confirmUnanswered: form.getAttribute("data-label-confirm-unanswered") || "{unanswered} question(s) are still unanswered.",
      confirmAllAnswered: form.getAttribute("data-label-confirm-all-answered") || "All questions are answered.",
      submittedToast: form.getAttribute("data-label-submitted-toast") || "Quiz graded.",
      unsavedWarning: form.getAttribute("data-label-unsaved-warning") || "You have unsaved quiz answers.",
    };

    let hasDirtyAnswers = false;
    let isSubmitted = false;
    let nameTouched = false;

    function updateProgressUI(answers) {
      const progress = computeProgress(totalQuestions, answers);
      if (progressRoot) {
        progressRoot.setAttribute("aria-valuemin", "0");
        progressRoot.setAttribute("aria-valuemax", String(progress.total));
        progressRoot.setAttribute("aria-valuenow", String(progress.answered));
      }
      if (progressFill) {
        progressFill.style.width = String(progress.percentage) + "%";
      }
      if (progressText) {
        progressText.textContent = formatLabel(labels.progress, {
          answered: progress.answered,
          total: progress.total,
        });
      }
      return progress;
    }

    // 1. Restore remembered student name (never blocks editing or paste).
    if (nameInput && !nameInput.value.trim()) {
      const remembered = loadStudentName(localStore);
      if (remembered) {
        nameInput.value = remembered;
      }
    }

    // 2. Restore saved draft selections from sessionStorage.
    const savedDraft = loadDraft(sessionStore, courseSlug, quizId);
    let restoredCount = 0;
    const allRadios = form.querySelectorAll('input[type="radio"]');
    Object.keys(savedDraft).forEach(function (qNum) {
      const val = savedDraft[qNum];
      for (let i = 0; i < allRadios.length; i += 1) {
        const radio = allRadios[i];
        if (radio.getAttribute("data-question-number") === String(qNum) && radio.value === val) {
          radio.checked = true;
          restoredCount += 1;
          break;
        }
      }
    });
    const currentAnswers = readAnswersFromForm(form);
    hasDirtyAnswers = isDirty(currentAnswers);
    updateProgressUI(currentAnswers);
    if (restoredCount > 0 && draftNoticeEl) {
      draftNoticeEl.hidden = false;
    }

    // 3. Persist student name & validate on blur only if user actually entered something.
    if (nameInput) {
      nameInput.addEventListener("input", function () {
        if (nameTouched && validateStudentNameClient(nameInput.value)) {
          clearInlineFieldError(nameInput, nameErrorEl);
        }
      });
      nameInput.addEventListener("blur", function () {
        const val = nameInput.value.trim();
        if (!val) {
          return;
        }
        nameTouched = true;
        if (validateStudentNameClient(val)) {
          saveStudentName(localStore, val);
          clearInlineFieldError(nameInput, nameErrorEl);
        } else {
          showInlineFieldError(nameInput, nameErrorEl, labels.invalidName);
        }
      });
    }

    // 4. Draft autosave + live progress updates on radio change.
    form.addEventListener("change", function (event) {
      const target = event.target;
      if (!target || target.type !== "radio") {
        return;
      }
      const answers = readAnswersFromForm(form);
      isSubmitted = false;
      hasDirtyAnswers = isDirty(answers);
      saveDraft(sessionStore, courseSlug, quizId, answers);
      updateProgressUI(answers);
    });

    // 5. Unsaved-changes guard when navigating away with dirty answers.
    function handleBeforeUnload(event) {
      if (hasDirtyAnswers && !isSubmitted) {
        event.preventDefault();
        event.returnValue = labels.unsavedWarning;
        return labels.unsavedWarning;
      }
      return undefined;
    }
    if (root && typeof root.addEventListener === "function") {
      root.addEventListener("beforeunload", handleBeforeUnload);
    }

    async function performSubmit() {
      const studentName = nameInput ? nameInput.value.trim() : "";
      const answers = readAnswersFromForm(form);
      const payload = { student_name: studentName, answers: answers };
      const sessionId = form.getAttribute("data-quiz-session-id");
      if (sessionId) {
        payload.session_id = sessionId;
      }

      if (studentName) {
        saveStudentName(localStore, studentName);
      }

      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.setAttribute("aria-busy", "true");
        submitBtn.textContent = labels.submitting;
      }

      try {
        if (!fetchFn) {
          throw new Error("fetch unavailable");
        }
        const response = await fetchFn(form.getAttribute("action") || "", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await response.json().catch(function () {
          return {};
        });
        if (!response.ok) {
          const detail = typeof data.detail === "string" ? data.detail : labels.errorGeneric;
          const items = [
            {
              fieldId: response.status === 400 && nameInput ? nameInput.id : "",
              message: detail,
            },
          ];
          if (response.status === 400) {
            showInlineFieldError(nameInput, nameErrorEl, detail);
          }
          renderErrorSummary(
            doc,
            errorSummaryEl,
            buildErrorSummaryModel(items, labels.errorSummaryHeading),
            true
          );
          notifyToast(detail, "error");
          return;
        }

        // Success: clear draft, mark submitted (disables beforeunload), render inline review.
        clearDraft(sessionStore, courseSlug, quizId);
        hasDirtyAnswers = false;
        isSubmitted = true;
        if (draftNoticeEl) {
          draftNoticeEl.hidden = true;
        }
        clearInlineFieldError(nameInput, nameErrorEl);
        renderErrorSummary(doc, errorSummaryEl, null, false);
        renderInlineGradingReview(doc, card, form, data, labels);
        notifyToast(labels.submittedToast, "success");
      } catch (_err) {
        renderErrorSummary(
          doc,
          errorSummaryEl,
          buildErrorSummaryModel([{ fieldId: "", message: labels.errorGeneric }], labels.errorSummaryHeading),
          true
        );
        notifyToast(labels.errorGeneric, "error");
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.removeAttribute("aria-busy");
          submitBtn.textContent = labels.submit;
        }
      }
    }

    const modalController = createModalController(modalEl, doc, performSubmit);

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      const studentName = nameInput ? nameInput.value.trim() : "";
      const errors = buildValidationErrors(
        {
          studentName: studentName,
          nameFieldId: nameInput ? nameInput.id : "",
        },
        { invalidName: labels.invalidName }
      );
      if (errors.length > 0) {
        nameTouched = true;
        showInlineFieldError(nameInput, nameErrorEl, errors[0].message);
        renderErrorSummary(
          doc,
          errorSummaryEl,
          buildErrorSummaryModel(errors, labels.errorSummaryHeading),
          true
        );
        return;
      }

      clearInlineFieldError(nameInput, nameErrorEl);
      renderErrorSummary(doc, errorSummaryEl, null, false);
      saveStudentName(localStore, studentName);

      if (isSingleAttempt && modalController) {
        const progress = computeProgress(totalQuestions, readAnswersFromForm(form));
        const model = buildConfirmationModel({
          answered: progress.answered,
          total: progress.total,
          labels: {
            summary: labels.confirmSummary,
            unansweredWarning: labels.confirmUnanswered,
            allAnswered: labels.confirmAllAnswered,
          },
        });
        modalController.open(model, submitBtn);
        return;
      }

      performSubmit();
    });

    return {
      updateProgress: function () {
        return updateProgressUI(readAnswersFromForm(form));
      },
      destroy: function () {
        if (root && typeof root.removeEventListener === "function") {
          root.removeEventListener("beforeunload", handleBeforeUnload);
        }
      },
    };
  }

  function initQuizForms(container) {
    const scope = container || (typeof document !== "undefined" ? document : null);
    if (!scope || typeof scope.querySelectorAll !== "function") {
      return [];
    }
    const forms = scope.querySelectorAll("form[data-quiz-form]");
    const instances = [];
    Array.prototype.forEach.call(forms, function (form) {
      const instance = initQuizForm(form);
      if (instance) {
        instances.push(instance);
      }
    });
    return instances;
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", function () {
        initQuizForms(document);
      });
    } else {
      initQuizForms(document);
    }
  }

  return {
    STUDENT_NAME_STORAGE_KEY: STUDENT_NAME_STORAGE_KEY,
    getDraftStorageKey: getDraftStorageKey,
    loadStudentName: loadStudentName,
    saveStudentName: saveStudentName,
    loadDraft: loadDraft,
    saveDraft: saveDraft,
    clearDraft: clearDraft,
    isDirty: isDirty,
    computeProgress: computeProgress,
    validateStudentNameClient: validateStudentNameClient,
    buildValidationErrors: buildValidationErrors,
    buildErrorSummaryModel: buildErrorSummaryModel,
    shouldConfirmSubmission: shouldConfirmSubmission,
    buildConfirmationModel: buildConfirmationModel,
    normalizeReviewItem: normalizeReviewItem,
    initQuizForm: initQuizForm,
    initQuizForms: initQuizForms,
  };
});
