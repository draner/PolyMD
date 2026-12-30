"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

const {
  formatProgressLabel,
  resolveNextTabIndex,
  resolveCopyFeedback,
  shouldSmoothScroll,
  syncTocLinks,
  initCopyButtons,
} = require("../../src/polymd/web/static/js/session-reader.js");

test("formatProgressLabel clamps and formats integer percentages", () => {
  assert.equal(formatProgressLabel(0), "0%");
  assert.equal(formatProgressLabel(42.6), "43%");
  assert.equal(formatProgressLabel(100), "100%");
  assert.equal(formatProgressLabel(-12), "0%");
  assert.equal(formatProgressLabel(145), "100%");
  assert.equal(formatProgressLabel(Number.NaN), "0%");
});

test("resolveNextTabIndex wraps cleanly for ArrowRight, ArrowLeft, Home, and End", () => {
  assert.equal(resolveNextTabIndex(0, 4, "ArrowRight"), 1);
  assert.equal(resolveNextTabIndex(3, 4, "ArrowRight"), 0);
  assert.equal(resolveNextTabIndex(0, 4, "ArrowLeft"), 3);
  assert.equal(resolveNextTabIndex(2, 4, "ArrowLeft"), 1);
  assert.equal(resolveNextTabIndex(2, 4, "Home"), 0);
  assert.equal(resolveNextTabIndex(1, 4, "End"), 3);
  assert.equal(resolveNextTabIndex(1, 4, "Enter"), -1);
  assert.equal(resolveNextTabIndex(-1, 4, "ArrowRight"), -1);
  assert.equal(resolveNextTabIndex(0, 0, "ArrowRight"), -1);
});

test("resolveCopyFeedback formats localized button label and live announcement", () => {
  const feedback = resolveCopyFeedback("Copied", "Copied: {label}", "Run tests");
  assert.equal(feedback.buttonLabel, "Copied");
  assert.equal(feedback.announcement, "Copied: Run tests");

  const fallback = resolveCopyFeedback("", "", "Build");
  assert.equal(fallback.buttonLabel, "Copied");
  assert.equal(fallback.announcement, "Copied");
});

test("shouldSmoothScroll respects prefers-reduced-motion", () => {
  assert.equal(shouldSmoothScroll(true), false);
  assert.equal(shouldSmoothScroll(false), true);
  assert.equal(shouldSmoothScroll(undefined), true);
});

test("syncTocLinks updates active class and aria-current across desktop and mobile links", () => {
  function makeLink(id) {
    const attrs = {};
    const classes = new Set();
    return {
      getAttribute: (name) => (name === "data-toc-link" ? id : attrs[name] || null),
      setAttribute: (name, value) => {
        attrs[name] = value;
      },
      removeAttribute: (name) => {
        delete attrs[name];
      },
      classList: {
        toggle: (cls, force) => {
          if (force) {
            classes.add(cls);
          } else {
            classes.delete(cls);
          }
        },
        contains: (cls) => classes.has(cls),
      },
    };
  }

  const desktopIntro = makeLink("intro");
  const desktopSetup = makeLink("setup");
  const mobileIntro = makeLink("intro");
  const mobileSetup = makeLink("setup");
  const links = [desktopIntro, desktopSetup, mobileIntro, mobileSetup];

  syncTocLinks(links, "setup");

  assert.equal(desktopIntro.classList.contains("is-active"), false);
  assert.equal(desktopIntro.getAttribute("aria-current"), null);
  assert.equal(desktopSetup.classList.contains("is-active"), true);
  assert.equal(desktopSetup.getAttribute("aria-current"), "location");
  assert.equal(mobileIntro.classList.contains("is-active"), false);
  assert.equal(mobileSetup.classList.contains("is-active"), true);
  assert.equal(mobileSetup.getAttribute("aria-current"), "location");
});

test("initCopyButtons copies target text, updates live region, notifies toast, and degrades safely", async () => {
  const listeners = {};
  const btnClasses = new Set();
  const btnAttrs = {
    "data-copy-target": "lab-cmd-0",
    "data-copied-label": "Copied!",
    "data-copied-toast": "Copied command: Run pytest",
  };
  const labelSpan = { textContent: "Copy" };
  const btn = {
    textContent: "Copy",
    getAttribute: (name) => btnAttrs[name] || null,
    setAttribute: (name, value) => {
      btnAttrs[name] = value;
    },
    querySelector: (sel) => (sel === "[data-copy-label]" ? labelSpan : null),
    closest: () => null,
    classList: {
      add: (cls) => btnClasses.add(cls),
      remove: (cls) => btnClasses.delete(cls),
      contains: (cls) => btnClasses.has(cls),
    },
    addEventListener: (type, handler) => {
      listeners[type] = handler;
    },
  };

  const liveRegion = { textContent: "" };
  const targetCode = { textContent: "uv run pytest -v" };
  const doc = {
    querySelectorAll: (sel) => (sel === "[data-copy-target], .polymd-copy-btn" ? [btn] : []),
    querySelector: (sel) => (sel === "[data-copy-live]" ? liveRegion : null),
    getElementById: (id) => (id === "lab-cmd-0" ? targetCode : null),
  };

  const copiedTexts = [];
  const toasts = [];
  const scheduled = [];
  const feedbackApi = {
    toast: (msg, opts) => {
      toasts.push({ msg, opts });
    },
  };

  initCopyButtons({
    doc,
    clipboard: {
      writeText: async (text) => {
        copiedTexts.push(text);
      },
    },
    feedbackApi,
    setTimeoutFn: (fn, ms) => {
      scheduled.push({ fn, ms });
      return 1;
    },
  });

  await listeners.click();

  assert.deepEqual(copiedTexts, ["uv run pytest -v"]);
  assert.equal(labelSpan.textContent, "Copied!");
  assert.equal(btnClasses.has("is-copied"), true);
  // Single polite announcement via toast when PolyMDFeedback.toast is available.
  assert.equal(liveRegion.textContent, "");
  assert.equal(toasts.length, 1);
  assert.equal(toasts[0].msg, "Copied command: Run pytest");
  assert.equal(toasts[0].opts.type, "success");

  // Running the reset callback restores original label and state
  assert.equal(scheduled.length, 1);
  scheduled[0].fn();
  assert.equal(labelSpan.textContent, "Copy");
  assert.equal(btnClasses.has("is-copied"), false);
});

test("initCopyButtons falls back to [data-copy-live] when feedbackApi.toast is unavailable", async () => {
  const listeners = {};
  const btnAttrs = {
    "data-copy-target": "lab-cmd-1",
    "data-copied-label": "Copié",
    "data-copied-toast": "Commande copiée : Lancer pytest",
  };
  const labelSpan = { textContent: "Copier" };
  const btn = {
    textContent: "Copier",
    getAttribute: (name) => btnAttrs[name] || null,
    setAttribute: (name, value) => {
      btnAttrs[name] = value;
    },
    querySelector: (sel) => (sel === "[data-copy-label]" ? labelSpan : null),
    closest: () => null,
    classList: {
      add: () => {},
      remove: () => {},
    },
    addEventListener: (type, handler) => {
      listeners[type] = handler;
    },
  };
  const liveRegion = { textContent: "" };
  const targetCode = { textContent: "pytest" };
  const doc = {
    querySelectorAll: (sel) => (sel === "[data-copy-target], .polymd-copy-btn" ? [btn] : []),
    querySelector: (sel) => (sel === "[data-copy-live]" ? liveRegion : null),
    getElementById: (id) => (id === "lab-cmd-1" ? targetCode : null),
  };

  initCopyButtons({
    doc,
    clipboard: { writeText: async () => {} },
    feedbackApi: null,
    setTimeoutFn: () => 1,
  });

  await listeners.click();
  assert.equal(liveRegion.textContent, "Commande copiée : Lancer pytest");
});
