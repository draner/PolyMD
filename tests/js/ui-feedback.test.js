"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

function makeFakeElement(tag) {
  const attrs = new Map();
  const listeners = new Map();
  const classes = new Set();
  const children = [];
  const el = {
    tagName: String(tag || "div").toUpperCase(),
    textContent: "",
    id: "",
    parentNode: null,
    children,
    classList: {
      add: (...names) => names.forEach((n) => classes.add(n)),
      remove: (...names) => names.forEach((n) => classes.delete(n)),
      contains: (name) => classes.has(name),
    },
    get className() {
      return Array.from(classes).join(" ");
    },
    set className(val) {
      classes.clear();
      String(val || "")
        .split(/\s+/)
        .filter(Boolean)
        .forEach((n) => classes.add(n));
    },
    setAttribute(name, value) {
      attrs.set(name, String(value));
      if (name === "id") {
        this.id = String(value);
      }
    },
    getAttribute(name) {
      return attrs.has(name) ? attrs.get(name) : null;
    },
    hasAttribute(name) {
      return attrs.has(name);
    },
    removeAttribute(name) {
      attrs.delete(name);
    },
    appendChild(child) {
      child.parentNode = this;
      children.push(child);
      return child;
    },
    remove() {
      if (this.parentNode) {
        const idx = this.parentNode.children.indexOf(this);
        if (idx >= 0) {
          this.parentNode.children.splice(idx, 1);
        }
        this.parentNode = null;
      }
    },
    addEventListener(type, fn) {
      const list = listeners.get(type) || [];
      list.push(fn);
      listeners.set(type, list);
    },
    dispatchEvent(type) {
      const list = listeners.get(type) || [];
      list.forEach((fn) => fn({ type, target: this }));
    },
    querySelector(selector) {
      if (selector === ".sas-alert-dismiss" || selector === ".sas-toast-dismiss") {
        return children.find((c) => c.className.includes("dismiss")) || null;
      }
      return null;
    },
  };
  return el;
}

function makeFakeDocument() {
  const byId = new Map();
  const body = makeFakeElement("body");
  return {
    body,
    byId,
    createElement(tag) {
      return makeFakeElement(tag);
    },
    getElementById(id) {
      return byId.get(id) || null;
    },
    registerElement(id, el) {
      el.id = id;
      byId.set(id, el);
      body.appendChild(el);
      return el;
    },
  };
}

const feedback = require("../../src/polymd/web/static/js/ui-feedback.js");

test("toast creates polite non-focus-stealing notification and auto-dismisses", () => {
  const doc = makeFakeDocument();
  const region = doc.registerElement("sas-toast-region", makeFakeElement("div"));
  region.setAttribute("aria-live", "polite");
  region.setAttribute("aria-atomic", "true");

  const scheduled = [];
  const toastEl = feedback.toast("Saved changes", {
    type: "success",
    duration: 4000,
    dismissLabel: "Dismiss",
    doc,
    setTimeoutFn: (fn, ms) => {
      scheduled.push({ fn, ms });
      return scheduled.length;
    },
    clearTimeoutFn: () => {},
  });

  assert.equal(region.children.length, 1);
  assert.equal(toastEl.getAttribute("role"), "status");
  assert.equal(toastEl.classList.contains("sas-toast-success"), true);
  assert.equal(toastEl.getAttribute("tabindex"), null);
  assert.equal(scheduled.length, 1);
  assert.equal(scheduled[0].ms, 4000);

  // Trigger auto-dismiss timer + exit animation timer.
  scheduled[0].fn();
  assert.equal(toastEl.classList.contains("sas-toast-leaving"), true);
  if (scheduled.length > 1) {
    scheduled[1].fn();
  }
  assert.equal(region.children.length, 0);
});

test("toast dismiss button removes toast immediately", () => {
  const doc = makeFakeDocument();
  const region = doc.registerElement("sas-toast-region", makeFakeElement("div"));
  let cleared = false;

  const toastEl = feedback.toast("Copied link", {
    doc,
    setTimeoutFn: () => 42,
    clearTimeoutFn: (id) => {
      if (id === 42) {
        cleared = true;
      }
    },
  });

  const btn = toastEl.children.find((c) => c.tagName === "BUTTON");
  assert.ok(btn, "Expected dismiss button inside toast");
  btn.dispatchEvent("click");
  assert.equal(cleared, true);
  assert.equal(region.children.length, 0);
});

test("alert creates persistent role=alert element that only closes on dismiss", () => {
  const doc = makeFakeDocument();
  const container = doc.registerElement("sas-alert-region", makeFakeElement("div"));

  const alertEl = feedback.alert("Network timeout", {
    type: "error",
    dismissLabel: "Close alert",
    doc,
    container,
  });

  assert.equal(container.children.length, 1);
  assert.equal(alertEl.getAttribute("role"), "alert");
  assert.equal(alertEl.classList.contains("sas-alert-error"), true);

  const dismissBtn = alertEl.children.find((c) => c.tagName === "BUTTON");
  assert.ok(dismissBtn);
  assert.equal(dismissBtn.getAttribute("aria-label"), "Close alert");
  dismissBtn.dispatchEvent("click");
  assert.equal(container.children.length, 0);
});

test("toast and alert read localized data-label-dismiss from regions when dismissLabel is omitted", () => {
  const doc = makeFakeDocument();
  const toastRegion = doc.registerElement("sas-toast-region", makeFakeElement("div"));
  toastRegion.setAttribute("data-label-dismiss", "Fermer");
  const alertRegion = doc.registerElement("sas-alert-region", makeFakeElement("div"));
  alertRegion.setAttribute("data-label-dismiss", "Fermer");

  const toastEl = feedback.toast("Enregistré", {
    doc,
    duration: 0,
  });
  const toastBtn = toastEl.children.find((c) => c.tagName === "BUTTON");
  assert.equal(toastBtn.getAttribute("aria-label"), "Fermer");

  const alertEl = feedback.alert("Erreur réseau", {
    doc,
    container: alertRegion,
  });
  const alertBtn = alertEl.children.find((c) => c.tagName === "BUTTON");
  assert.equal(alertBtn.getAttribute("aria-label"), "Fermer");
});
