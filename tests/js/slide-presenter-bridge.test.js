"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");

const stateModule = require("../../src/polymd/web/static/js/slide-presenter-state.js");
const bridgeModule = require("../../src/polymd/web/static/js/slide-presenter-bridge.js");
const guardModule = require("../../src/polymd/web/static/js/slide-embed-guard.js");

function createFakeWindow() {
  const listeners = [];
  return {
    listeners,
    addEventListener(type, fn, capture) {
      listeners.push({ type, fn, capture: Boolean(capture) });
    },
    removeEventListener(type, fn, capture) {
      for (let i = listeners.length - 1; i >= 0; i -= 1) {
        const entry = listeners[i];
        if (entry.type === type && entry.fn === fn && entry.capture === Boolean(capture)) {
          listeners.splice(i, 1);
        }
      }
    },
  };
}

function createFakeEvent(overrides) {
  const calls = { preventDefault: 0, stopPropagation: 0, stopImmediatePropagation: 0 };
  return Object.assign(
    {
      key: "",
      ctrlKey: false,
      metaKey: false,
      altKey: false,
      shiftKey: false,
      target: { tagName: "BODY", isContentEditable: false },
      preventDefault() {
        calls.preventDefault += 1;
      },
      stopPropagation() {
        calls.stopPropagation += 1;
      },
      stopImmediatePropagation() {
        calls.stopImmediatePropagation += 1;
      },
      _calls: calls,
    },
    overrides
  );
}

describe("PolyMDSlidePresenterBridge", () => {
  it("generates prefixed unique sender IDs", () => {
    const a = bridgeModule.generateSenderId("stage");
    const b = bridgeModule.generateSenderId("pw");
    assert.ok(a.startsWith("stage-"));
    assert.ok(b.startsWith("pw-"));
    assert.notEqual(a, b);
  });

  it("attaches iframe keydown in capture phase, stops propagation on handled keys and Marp o/F11", () => {
    const fakeWin = createFakeWindow();
    const handledKeys = [];

    const cleanup = bridgeModule.bindCaptureKeydown(fakeWin, (ev) => {
      if (ev.key === "ArrowRight" || ev.key === "p") {
        handledKeys.push(ev.key);
        return true;
      }
      return false;
    });

    assert.equal(fakeWin.listeners.length, 1);
    assert.equal(fakeWin.listeners[0].type, "keydown");
    assert.equal(fakeWin.listeners[0].capture, true);

    const listener = fakeWin.listeners[0].fn;

    // Handled key: stops Marp Bespoke bubble listeners immediately.
    const arrowEv = createFakeEvent({ key: "ArrowRight" });
    listener(arrowEv);
    assert.deepEqual(handledKeys, ["ArrowRight"]);
    assert.equal(arrowEv._calls.preventDefault, 1);
    assert.equal(arrowEv._calls.stopPropagation, 1);
    assert.equal(arrowEv._calls.stopImmediatePropagation, 1);

    // Marp native overview ('o'/'O') and F11 blocked even when presenter handler returns false.
    const oEv = createFakeEvent({ key: "o" });
    listener(oEv);
    assert.equal(oEv._calls.preventDefault, 1);
    assert.equal(oEv._calls.stopPropagation, 1);
    assert.equal(oEv._calls.stopImmediatePropagation, 1);

    const upperOEv = createFakeEvent({ key: "O" });
    listener(upperOEv);
    assert.equal(upperOEv._calls.stopImmediatePropagation, 1);

    const f11Ev = createFakeEvent({ key: "F11" });
    listener(f11Ev);
    assert.equal(f11Ev._calls.stopImmediatePropagation, 1);

    // Ctrl+O is NOT blocked (standard browser Open dialog).
    const ctrlOEv = createFakeEvent({ key: "o", ctrlKey: true });
    listener(ctrlOEv);
    assert.equal(ctrlOEv._calls.preventDefault, 0);
    assert.equal(ctrlOEv._calls.stopImmediatePropagation, 0);

    // Unhandled neutral key is left alone.
    const xEv = createFakeEvent({ key: "x" });
    listener(xEv);
    assert.equal(xEv._calls.preventDefault, 0);
    assert.equal(xEv._calls.stopImmediatePropagation, 0);

    // Cleanup removes listener with capture=true.
    cleanup();
    assert.equal(fakeWin.listeners.length, 0);
  });

  it("identifies Marp native hotkeys for presenter-owned shortcut guard", () => {
    assert.equal(bridgeModule.isBlockedMarpNativeKey(createFakeEvent({ key: "o" })), true);
    assert.equal(bridgeModule.isBlockedMarpNativeKey(createFakeEvent({ key: "O" })), true);
    assert.equal(bridgeModule.isBlockedMarpNativeKey(createFakeEvent({ key: "F11" })), true);
    assert.equal(bridgeModule.isBlockedMarpNativeKey(createFakeEvent({ key: "o", ctrlKey: true })), false);
    assert.equal(bridgeModule.isBlockedMarpNativeKey(createFakeEvent({ key: "o", altKey: true })), false);
    assert.equal(bridgeModule.isBlockedMarpNativeKey(createFakeEvent({ key: "o", target: { tagName: "INPUT" } })), false);
    assert.equal(bridgeModule.isBlockedMarpNativeKey(createFakeEvent({ key: "a" })), false);
  });

  it("applies dynamic aspect ratio styling for non-standard deck ratios only", () => {
    const classSet = new Set(["sp-aspect-16x9"]);
    const el = {
      style: {},
      classList: {
        remove(name) {
          classSet.delete(name);
        },
      },
    };
    const appliedStandard = bridgeModule.applyDynamicAspectRatio(el, "16:9", stateModule, {
      mode: "stage",
      fallbackClasses: ["sp-aspect-16x9", "sp-aspect-4x3", "sp-aspect-16x10"],
    });
    assert.equal(appliedStandard, false);
    assert.equal(el.style.aspectRatio, undefined);

    const appliedCustom = bridgeModule.applyDynamicAspectRatio(el, "21:9", stateModule, {
      mode: "stage",
      fallbackClasses: ["sp-aspect-16x9", "sp-aspect-4x3", "sp-aspect-16x10"],
    });
    assert.equal(appliedCustom, true);
    assert.equal(el.style.aspectRatio, "21 / 9");
    assert.equal(el.style.width, "min(100vw, calc(100dvh * 21 / 9))");
    assert.equal(el.style.height, "min(100dvh, calc(100vw * 9 / 21))");
    assert.equal(classSet.has("sp-aspect-16x9"), false);

    const previewEl = { style: {}, classList: { remove() {} } };
    const appliedPreview = bridgeModule.applyDynamicAspectRatio(previewEl, "3:2", stateModule, {
      mode: "preview",
      fallbackClasses: ["sp-pw-aspect-16x9"],
    });
    assert.equal(appliedPreview, true);
    assert.equal(previewEl.style.aspectRatio, "3 / 2");
    assert.equal(previewEl.style.width, undefined);
  });
});

describe("PolyMDSlideEmbedGuard", () => {
  it("blocks p/P, f/F, F11, and o/O in capture phase while allowing modified browser shortcuts", () => {
    const fakeWin = createFakeWindow();
    const cleanup = guardModule.installEmbedGuard(fakeWin);
    assert.equal(fakeWin.listeners.length, 1);
    assert.equal(fakeWin.listeners[0].capture, true);

    const listener = fakeWin.listeners[0].fn;
    for (const key of ["p", "P", "f", "F", "F11", "o", "O"]) {
      const ev = createFakeEvent({ key });
      listener(ev);
      assert.equal(ev._calls.preventDefault, 1, `Expected preventDefault for ${key}`);
      assert.equal(ev._calls.stopPropagation, 1, `Expected stopPropagation for ${key}`);
      assert.equal(ev._calls.stopImmediatePropagation, 1, `Expected stopImmediatePropagation for ${key}`);
    }

    for (const ev of [
      createFakeEvent({ key: "p", ctrlKey: true }),
      createFakeEvent({ key: "f", metaKey: true }),
      createFakeEvent({ key: "o", altKey: true }),
      createFakeEvent({ key: "p", target: { tagName: "INPUT" } }),
      createFakeEvent({ key: "ArrowRight" }),
    ]) {
      listener(ev);
      assert.equal(ev._calls.preventDefault, 0);
      assert.equal(ev._calls.stopImmediatePropagation, 0);
    }

    cleanup();
    assert.equal(fakeWin.listeners.length, 0);
  });
});
