"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {
  STUDENT_NAME_STORAGE_KEY,
  getDraftStorageKey,
  loadStudentName,
  saveStudentName,
  loadDraft,
  saveDraft,
  clearDraft,
  computeProgress,
  isDirty,
  validateStudentNameClient,
  buildValidationErrors,
  buildErrorSummaryModel,
  shouldConfirmSubmission,
  buildConfirmationModel,
  normalizeReviewItem,
  initQuizForm,
} = require("../../src/polymd/web/static/js/quiz-engine.js");

function createMemoryStorage(initial) {
  const store = new Map(Object.entries(initial || {}));
  return {
    getItem(key) {
      return store.has(key) ? store.get(key) : null;
    },
    setItem(key, value) {
      store.set(key, String(value));
    },
    removeItem(key) {
      store.delete(key);
    },
  };
}

function createThrowingStorage() {
  return {
    getItem() {
      throw new Error("storage blocked");
    },
    setItem() {
      throw new Error("storage blocked");
    },
    removeItem() {
      throw new Error("storage blocked");
    },
  };
}

test("student name storage remembers, trims, and degrades safely when blocked", () => {
  const storage = createMemoryStorage();
  assert.equal(STUDENT_NAME_STORAGE_KEY, "polymd-student-name");
  assert.equal(loadStudentName(storage), "");

  saveStudentName(storage, "  Alice Martin  ");
  assert.equal(loadStudentName(storage), "Alice Martin");

  // Blank values do not overwrite a remembered name
  saveStudentName(storage, "   ");
  assert.equal(loadStudentName(storage), "Alice Martin");

  // Throwing / unavailable storage does not throw
  assert.equal(loadStudentName(createThrowingStorage()), "");
  assert.doesNotThrow(() => saveStudentName(createThrowingStorage(), "Bob Lee"));
  assert.equal(loadStudentName(null), "");
});

test("draft autosave keys by (course_slug, quiz_id), restores, validates JSON, and clears", () => {
  const storage = createMemoryStorage();
  assert.equal(getDraftStorageKey("web-101", "s1"), "polymd-quiz-draft:web-101:s1");
  assert.equal(getDraftStorageKey("web-101", "final_exam"), "polymd-quiz-draft:web-101:final_exam");
  assert.notEqual(
    getDraftStorageKey("course-a", "s1"),
    getDraftStorageKey("course-b", "s1")
  );

  saveDraft(storage, "web-101", "s1", { 1: "B", 2: "A", 3: "" });
  saveDraft(storage, "other-course", "s1", { 1: "C" });

  assert.deepEqual(loadDraft(storage, "web-101", "s1"), { 1: "B", 2: "A" });
  assert.deepEqual(loadDraft(storage, "other-course", "s1"), { 1: "C" });

  // Corrupt JSON degrades to empty draft
  storage.setItem(getDraftStorageKey("web-101", "bad"), "{not-json");
  assert.deepEqual(loadDraft(storage, "web-101", "bad"), {});
  storage.setItem(getDraftStorageKey("web-101", "arr"), JSON.stringify(["A"]));
  assert.deepEqual(loadDraft(storage, "web-101", "arr"), {});

  // Saving empty answers clears the key
  saveDraft(storage, "other-course", "s1", {});
  assert.equal(storage.getItem(getDraftStorageKey("other-course", "s1")), null);

  clearDraft(storage, "web-101", "s1");
  assert.deepEqual(loadDraft(storage, "web-101", "s1"), {});
  assert.deepEqual(loadDraft(createThrowingStorage(), "web-101", "s1"), {});
});

test("computeProgress and isDirty track answered questions accurately", () => {
  assert.deepEqual(computeProgress(4, {}), { answered: 0, total: 4, percentage: 0 });
  assert.deepEqual(computeProgress(4, { 1: "A", 2: "B", 3: " " }), {
    answered: 2,
    total: 4,
    percentage: 50,
  });
  assert.deepEqual(computeProgress(3, { 1: "A", 2: "B", 3: "C" }), {
    answered: 3,
    total: 3,
    percentage: 100,
  });
  // Clamps answered at total if draft contains stale question numbers
  assert.deepEqual(computeProgress(2, { 1: "A", 2: "B", 99: "C" }), {
    answered: 2,
    total: 2,
    percentage: 100,
  });
  assert.deepEqual(computeProgress(0, {}), { answered: 0, total: 0, percentage: 0 });

  assert.equal(isDirty({}), false);
  assert.equal(isDirty({ 1: "" }), false);
  assert.equal(isDirty({ 1: "A" }), true);
});

test("validateStudentNameClient mirrors server Unicode name rules", () => {
  assert.equal(validateStudentNameClient("Alice Martin"), true);
  assert.equal(validateStudentNameClient("Élodie Saint-Pierre"), true);
  assert.equal(validateStudentNameClient("Jean D'Arc"), true);
  assert.equal(validateStudentNameClient("Claire O’Connor"), true);
  assert.equal(validateStudentNameClient("  Alice   Martin  "), true);

  assert.equal(validateStudentNameClient(""), false);
  assert.equal(validateStudentNameClient("Alice"), false);
  assert.equal(validateStudentNameClient("ELODIE-MARTIN"), false);
  assert.equal(validateStudentNameClient("Alice123 Martin"), false);
  assert.equal(validateStudentNameClient("A B"), true);
  assert.equal(validateStudentNameClient("A "), false);
  assert.equal(validateStudentNameClient("Alice\u0000 Martin"), false);
  assert.equal(validateStudentNameClient("Alice " + "a".repeat(100)), false);
});

test("buildValidationErrors and buildErrorSummaryModel produce focusable jump-link errors", () => {
  const errors = buildValidationErrors(
    {
      studentName: "Alice",
      nameFieldId: "quiz-student-name-s1",
    },
    {
      invalidName: "Please enter a valid full name (at least first and last name).",
    }
  );
  assert.deepEqual(errors, [
    {
      fieldId: "quiz-student-name-s1",
      message: "Please enter a valid full name (at least first and last name).",
    },
  ]);

  const summary = buildErrorSummaryModel(errors, "Please fix the following problem:");
  assert.deepEqual(summary, {
    heading: "Please fix the following problem:",
    items: errors,
  });

  assert.deepEqual(
    buildValidationErrors(
      { studentName: "Alice Martin", nameFieldId: "quiz-student-name-s1" },
      { invalidName: "Invalid" }
    ),
    []
  );
});

test("single-attempt confirmation only gates single_attempt quizzes and summarizes counts", () => {
  assert.equal(shouldConfirmSubmission(true), true);
  assert.equal(shouldConfirmSubmission(false), false);
  assert.equal(shouldConfirmSubmission("true"), true);
  assert.equal(shouldConfirmSubmission("false"), false);

  const partial = buildConfirmationModel({
    answered: 2,
    total: 5,
    labels: {
      summary: "You have answered {answered} of {total} questions.",
      unansweredWarning: "{unanswered} question(s) are still unanswered.",
      allAnswered: "All questions are answered.",
    },
  });
  assert.equal(partial.answered, 2);
  assert.equal(partial.total, 5);
  assert.equal(partial.unanswered, 3);
  assert.equal(partial.hasUnanswered, true);
  assert.equal(partial.summaryText, "You have answered 2 of 5 questions.");
  assert.equal(partial.unansweredText, "3 question(s) are still unanswered.");

  const complete = buildConfirmationModel({
    answered: 5,
    total: 5,
    labels: {
      summary: "You have answered {answered} of {total} questions.",
      unansweredWarning: "{unanswered} question(s) are still unanswered.",
      allAnswered: "All questions are answered.",
    },
  });
  assert.equal(complete.unanswered, 0);
  assert.equal(complete.hasUnanswered, false);
  assert.equal(complete.unansweredText, "All questions are answered.");
});

test("normalizeReviewItem formats inline per-question grading review cleanly", () => {
  const item = normalizeReviewItem(
    {
      number: 2,
      title: "Idempotency",
      selected_answer: null,
      correct_answer: "B",
      is_correct: false,
      is_bonus: true,
      explanation: "GET retrieves data without side effects.",
    },
    {
      question: "Question {number}",
      correct: "Correct",
      incorrect: "Incorrect",
      yours: "Your answer: {answer}",
      expected: "Expected answer: {answer}",
      unanswered: "Unanswered",
      explanation: "Explanation",
      bonus: "Bonus",
    }
  );
  assert.deepEqual(item, {
    number: 2,
    headingText: "Question 2 — Idempotency",
    isCorrect: false,
    isBonus: true,
    badgeText: "Incorrect",
    bonusText: "Bonus",
    yoursText: "Your answer: Unanswered",
    expectedText: "Expected answer: B",
    explanationLabel: "Explanation",
    explanationText: "GET retrieves data without side effects.",
  });
});

function createFakeEl(tag, attrs, initial) {
  const map = new Map(Object.entries(attrs || {}));
  const listeners = new Map();
  const classes = new Set();
  const children = [];
  let docRef = null;
  const el = {
    tagName: String(tag || "div").toUpperCase(),
    id: (attrs && attrs.id) || "",
    type: (attrs && attrs.type) || "",
    value: (initial && initial.value) || "",
    checked: Boolean(initial && initial.checked),
    hidden: Boolean(initial && initial.hidden),
    disabled: false,
    textContent: "",
    offsetParent: {},
    style: {},
    children,
    focusedCount: 0,
    classList: {
      add: (...ns) => ns.forEach((n) => classes.add(n)),
      remove: (...ns) => ns.forEach((n) => classes.delete(n)),
      contains: (n) => classes.has(n),
      toggle: (n, force) => {
        if (force === true) { classes.add(n); return true; }
        if (force === false) { classes.delete(n); return false; }
        if (classes.has(n)) { classes.delete(n); return false; }
        classes.add(n);
        return true;
      },
    },
    get className() { return Array.from(classes).join(" "); },
    set className(v) {
      classes.clear();
      String(v || "").split(/\s+/).filter(Boolean).forEach((n) => classes.add(n));
    },
    setAttribute(k, v) {
      map.set(k, String(v));
      if (k === "id") el.id = String(v);
    },
    getAttribute(k) { return map.has(k) ? map.get(k) : null; },
    removeAttribute(k) { map.delete(k); },
    appendChild(child) { children.push(child); return child; },
    addEventListener(type, fn) {
      const list = listeners.get(type) || [];
      list.push(fn);
      listeners.set(type, list);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter((x) => x !== fn));
    },
    dispatch(type, event) {
      const ev = Object.assign({ type, target: el, preventDefault() { this.defaultPrevented = true; } }, event);
      (listeners.get(type) || []).slice().forEach((fn) => fn(ev));
      return ev;
    },
    focus() {
      el.focusedCount += 1;
      if (docRef) docRef.activeElement = el;
    },
    setDoc(d) { docRef = d; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    closest() { return null; },
  };
  return el;
}

function buildQuizHarness({ singleAttempt, localInit, sessionInit }) {
  const docListeners = new Map();
  const doc = {
    activeElement: null,
    createElement: (tag) => {
      const el = createFakeEl(tag);
      el.setDoc(doc);
      return el;
    },
    createTextNode: (text) => ({ nodeType: 3, textContent: String(text) }),
    getElementById: (id) => (id === "quiz-student-name-s1" ? nameInput : null),
    addEventListener: (t, fn) => docListeners.set(t, (docListeners.get(t) || []).concat(fn)),
    removeEventListener: (t, fn) => docListeners.set(t, (docListeners.get(t) || []).filter((x) => x !== fn)),
    dispatchKeydown: (key, shiftKey) => {
      const ev = { key, shiftKey: Boolean(shiftKey), preventDefault() { this.defaultPrevented = true; } };
      (docListeners.get("keydown") || []).slice().forEach((fn) => fn(ev));
      return ev;
    },
  };

  const nameInput = createFakeEl("input", { id: "quiz-student-name-s1", name: "student_name", "aria-describedby": "quiz-student-hint-s1" });
  const nameError = createFakeEl("p", { id: "quiz-student-name-error-s1", "data-quiz-name-error": "" }, { hidden: true });
  const errorSummary = createFakeEl("div", { "data-quiz-error-summary": "", role: "alert", tabindex: "-1" }, { hidden: true });
  const submitBtn = createFakeEl("button", { type: "submit", "data-quiz-submit": "" });
  const progressRoot = createFakeEl("div", { "data-quiz-progress": "", role: "progressbar" });
  const progressFill = createFakeEl("div", { "data-quiz-progress-fill": "" });
  const progressText = createFakeEl("span", { "data-quiz-progress-text": "" });
  const draftNotice = createFakeEl("div", { "data-quiz-draft-notice": "" }, { hidden: true });
  const feedback = createFakeEl("div", { "data-quiz-feedback": "" }, { hidden: true });

  const r1a = createFakeEl("input", { type: "radio", "data-question-number": "1" }, { value: "A" });
  const r1b = createFakeEl("input", { type: "radio", "data-question-number": "1" }, { value: "B" });
  const r2a = createFakeEl("input", { type: "radio", "data-question-number": "2" }, { value: "A" });
  const radios = [r1a, r1b, r2a];

  const review1 = createFakeEl("div", { "data-quiz-inline-review": "1" }, { hidden: true });
  const review2 = createFakeEl("div", { "data-quiz-inline-review": "2" }, { hidden: true });
  const q1 = createFakeEl("fieldset", { "data-quiz-question": "1" });
  q1.querySelector = (sel) => (sel === "[data-quiz-inline-review]" ? review1 : null);
  const q2 = createFakeEl("fieldset", { "data-quiz-question": "2" });
  q2.querySelector = (sel) => (sel === "[data-quiz-inline-review]" ? review2 : null);

  const modalCancel = createFakeEl("button", { type: "button", "data-quiz-modal-cancel": "" });
  const modalConfirm = createFakeEl("button", { type: "button", "data-quiz-modal-confirm": "" });
  const modalSummary = createFakeEl("p", { "data-quiz-modal-summary": "" });
  const modalUnanswered = createFakeEl("p", { "data-quiz-modal-unanswered": "" });
  const modal = singleAttempt ? createFakeEl("div", { "data-quiz-confirm-modal": "", role: "dialog", "aria-modal": "true" }, { hidden: true }) : null;
  if (modal) {
    modal.querySelectorAll = (sel) => {
      if (sel === "[data-quiz-modal-cancel]") return [modalCancel];
      return [modalCancel, modalConfirm];
    };
    modal.querySelector = (sel) => {
      if (sel === "[data-quiz-modal-confirm]") return modalConfirm;
      if (sel === "[data-quiz-modal-summary]") return modalSummary;
      if (sel === "[data-quiz-modal-unanswered]") return modalUnanswered;
      return null;
    };
  }

  const card = createFakeEl("section", { "data-quiz-card": "" });
  card.querySelector = (sel) => {
    if (sel === "[data-quiz-progress]") return progressRoot;
    if (sel === "[data-quiz-progress-fill]") return progressFill;
    if (sel === "[data-quiz-progress-text]") return progressText;
    if (sel === "[data-quiz-draft-notice]") return draftNotice;
    if (sel === "[data-quiz-feedback]") return feedback;
    if (sel === "[data-quiz-confirm-modal]") return modal;
    return null;
  };

  const form = createFakeEl("form", {
    "data-quiz-form": "",
    "data-course-slug": "demo",
    "data-quiz-id": "s1",
    "data-quiz-session-id": "s1",
    "data-single-attempt": singleAttempt ? "true" : "false",
    action: "/api/c/demo/quiz/submit",
  });
  form.closest = () => card;
  form.querySelector = (sel) => {
    if (sel === 'input[name="student_name"]') return nameInput;
    if (sel === "[data-quiz-name-error]") return nameError;
    if (sel === "[data-quiz-error-summary]") return errorSummary;
    if (sel === "[data-quiz-submit]") return submitBtn;
    return null;
  };
  form.querySelectorAll = (sel) => {
    if (sel === "[data-quiz-question]") return [q1, q2];
    if (sel === 'input[type="radio"]') return radios;
    if (sel === 'input[type="radio"]:checked') return radios.filter((r) => r.checked);
    return [];
  };

  [nameInput, nameError, errorSummary, submitBtn, modalCancel, modalConfirm, form].forEach((el) => el.setDoc(doc));
  const localStore = createMemoryStorage(localInit);
  const sessionStore = createMemoryStorage(sessionInit);

  return {
    doc,
    form,
    nameInput,
    nameError,
    errorSummary,
    submitBtn,
    progressRoot,
    progressFill,
    progressText,
    draftNotice,
    feedback,
    radios: { r1a, r1b, r2a },
    questions: { q1, q2, review1, review2 },
    modal: { el: modal, cancel: modalCancel, confirm: modalConfirm, summary: modalSummary, unanswered: modalUnanswered },
    localStore,
    sessionStore,
  };
}

test("initQuizForm restores name/draft safely, validates with error summary, confirms single-attempt, and renders inline review", async () => {
  const fetchCalls = [];
  const h = buildQuizHarness({
    singleAttempt: true,
    localInit: { [STUDENT_NAME_STORAGE_KEY]: "Alice Martin" },
    sessionInit: {
      [getDraftStorageKey("demo", "s1")]: JSON.stringify({
        1: "B",
        '2"]bad': "X", // tampered selector key must not throw
      }),
    },
  });

  const controller = initQuizForm(h.form, {
    doc: h.doc,
    localStorage: h.localStore,
    sessionStorage: h.sessionStore,
    fetchFn: async (url, opts) => {
      fetchCalls.push({ url, body: JSON.parse(opts.body) });
      return {
        ok: true,
        status: 200,
        json: async () => ({
          score: 1,
          total: 2,
          percentage: 50,
          results: [
            { number: 1, title: "Q1", selected_answer: "B", correct_answer: "B", is_correct: true, is_bonus: false, explanation: "Correct!" },
            { number: 2, title: "Q2", selected_answer: null, correct_answer: "A", is_correct: false, is_bonus: false, explanation: "Review Q2." },
          ],
        }),
      };
    },
  });

  assert.ok(controller);
  // Restored remembered name + valid draft selection (1/2 = 50%)
  assert.equal(h.nameInput.value, "Alice Martin");
  assert.equal(h.radios.r1b.checked, true);
  assert.equal(h.draftNotice.hidden, false);
  assert.equal(h.progressRoot.getAttribute("aria-valuenow"), "1");
  assert.equal(h.progressFill.style.width, "50%");

  // Validation error focuses top summary, keeps radio selections, sets aria-invalid
  h.nameInput.value = "Alice";
  h.form.dispatch("submit");
  assert.equal(h.errorSummary.hidden, false);
  assert.equal(h.errorSummary.focusedCount, 1);
  assert.equal(h.nameInput.getAttribute("aria-invalid"), "true");
  assert.ok(h.nameInput.getAttribute("aria-describedby").includes("quiz-student-name-error-s1"));
  assert.equal(h.radios.r1b.checked, true);
  assert.equal(fetchCalls.length, 0);

  // Valid single-attempt submit opens modal; Escape closes and restores focus
  h.nameInput.value = "Alice Martin";
  h.form.dispatch("submit");
  assert.equal(h.modal.el.hidden, false);
  assert.equal(h.modal.summary.textContent, "You have answered 1 of 2 questions.");
  assert.equal(h.modal.unanswered.textContent, "1 question(s) are still unanswered.");
  assert.equal(fetchCalls.length, 0);

  h.doc.dispatchKeydown("Escape");
  assert.equal(h.modal.el.hidden, true);
  assert.equal(h.submitBtn.focusedCount, 1);

  // Re-open and confirm -> POST sent, draft cleared, inline review populated
  h.form.dispatch("submit");
  h.modal.confirm.dispatch("click");
  await new Promise((resolve) => setImmediate(resolve));

  assert.equal(fetchCalls.length, 1);
  assert.equal(fetchCalls[0].url, "/api/c/demo/quiz/submit");
  assert.deepEqual(fetchCalls[0].body, {
    session_id: "s1",
    student_name: "Alice Martin",
    answers: { 1: "B" },
  });
  assert.deepEqual(loadDraft(h.sessionStore, "demo", "s1"), {});
  assert.equal(h.feedback.hidden, false);
  assert.equal(h.questions.q1.classList.contains("is-correct"), true);
  assert.equal(h.questions.q2.classList.contains("is-incorrect"), true);
  assert.equal(h.questions.review1.hidden, false);
  assert.equal(h.questions.review2.hidden, false);
});

test("initQuizForm submits multi-attempt quizzes directly without modal confirmation", async () => {
  const fetchCalls = [];
  const h = buildQuizHarness({ singleAttempt: false });
  h.nameInput.value = "Bob Lee";
  h.radios.r1a.checked = true;

  initQuizForm(h.form, {
    doc: h.doc,
    localStorage: h.localStore,
    sessionStorage: h.sessionStore,
    fetchFn: async (url) => {
      fetchCalls.push(url);
      return {
        ok: true,
        status: 200,
        json: async () => ({ score: 1, total: 2, percentage: 50, results: [] }),
      };
    },
  });

  h.form.dispatch("submit");
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(fetchCalls.length, 1);
  assert.equal(h.localStore.getItem(STUDENT_NAME_STORAGE_KEY), "Bob Lee");
});

test("initQuizForm does not fire auto-dismissing error toast on HTTP or network failure", async () => {
  const toasts = [];
  const prevFeedback = globalThis.PolyMDFeedback;
  globalThis.PolyMDFeedback = {
    toast: (msg, opts) => {
      toasts.push({ msg, opts });
    },
  };
  try {
    const h = buildQuizHarness({ singleAttempt: false });
    h.nameInput.value = "Bob Lee";
    initQuizForm(h.form, {
      doc: h.doc,
      localStorage: h.localStore,
      sessionStorage: h.sessionStore,
      fetchFn: async () => ({
        ok: false,
        status: 500,
        json: async () => ({ detail: "Server error" }),
      }),
    });
    h.form.dispatch("submit");
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(h.errorSummary.hidden, false);
    assert.equal(toasts.filter((t) => t.opts && t.opts.type === "error").length, 0);
  } finally {
    globalThis.PolyMDFeedback = prevFeedback;
  }
});
