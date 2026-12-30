(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.PolyMDSlideEmbedGuard = api;
    api.installEmbedGuard(root);
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const IGNORED_TAGS = new Set(["INPUT", "TEXTAREA", "SELECT"]);
  const BLOCKED_KEYS = new Set(["p", "P", "f", "F", "F11", "o", "O"]);

  function shouldBlockEmbedKey(event) {
    if (!event || typeof event.key !== "string") {
      return false;
    }
    if (event.ctrlKey || event.metaKey || event.altKey) {
      return false;
    }
    const target = event.target;
    if (target) {
      if (target.isContentEditable) {
        return false;
      }
      const tag = typeof target.tagName === "string" ? target.tagName.toUpperCase() : "";
      if (IGNORED_TAGS.has(tag)) {
        return false;
      }
    }
    return BLOCKED_KEYS.has(event.key);
  }

  function installEmbedGuard(win) {
    if (!win || typeof win.addEventListener !== "function") {
      return function () {};
    }
    const onKeydown = function (event) {
      if (!shouldBlockEmbedKey(event)) {
        return;
      }
      if (typeof event.preventDefault === "function") {
        event.preventDefault();
      }
      if (typeof event.stopPropagation === "function") {
        event.stopPropagation();
      }
      if (typeof event.stopImmediatePropagation === "function") {
        event.stopImmediatePropagation();
      }
    };
    win.addEventListener("keydown", onKeydown, true);
    return function () {
      try {
        win.removeEventListener("keydown", onKeydown, true);
      } catch (_err) {
        // Ignore teardown errors on unloaded frames.
      }
    };
  }

  return {
    shouldBlockEmbedKey: shouldBlockEmbedKey,
    installEmbedGuard: installEmbedGuard,
  };
});
