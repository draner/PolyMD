/* PolyMD Swiss Academic Studio — Two-Tier Feedback System (UMD, offline).
 * Tier 1: Auto-dismissing polite toasts (bottom-right, aria-live="polite", non-focus-stealing).
 * Tier 2: Persistent dismissible alerts (role="alert" for errors/critical status).
 */

(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDFeedback = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var DEFAULT_TOAST_DURATION_MS = 4000;
  var EXIT_ANIMATION_MS = 160;

  function resolveDoc(opts) {
    if (opts && opts.doc) {
      return opts.doc;
    }
    return typeof document !== "undefined" ? document : null;
  }

  function ensureToastRegion(doc) {
    var existing = doc.getElementById("sas-toast-region");
    if (existing) {
      return existing;
    }
    var region = doc.createElement("div");
    region.id = "sas-toast-region";
    region.className = "sas-toast-region";
    region.setAttribute("aria-live", "polite");
    region.setAttribute("aria-atomic", "true");
    doc.body.appendChild(region);
    return region;
  }

  function ensureAlertRegion(doc, explicitContainer) {
    if (explicitContainer) {
      return explicitContainer;
    }
    var existing = doc.getElementById("sas-alert-region");
    if (existing) {
      return existing;
    }
    var region = doc.createElement("div");
    region.id = "sas-alert-region";
    region.className = "sas-alert-region";
    doc.body.appendChild(region);
    return region;
  }

  function resolveDismissLabel(opts, doc, region) {
    if (opts && opts.dismissLabel) {
      return String(opts.dismissLabel);
    }
    if (region && typeof region.getAttribute === "function") {
      var fromRegion = region.getAttribute("data-label-dismiss");
      if (fromRegion) {
        return fromRegion;
      }
    }
    if (doc && typeof doc.getElementById === "function") {
      var fallbackRegion = doc.getElementById("sas-toast-region") || doc.getElementById("sas-alert-region");
      if (fallbackRegion && typeof fallbackRegion.getAttribute === "function") {
        var fromFallback = fallbackRegion.getAttribute("data-label-dismiss");
        if (fromFallback) {
          return fromFallback;
        }
      }
    }
    return "Dismiss";
  }

  function createDismissButton(doc, label, onDismiss) {
    var btn = doc.createElement("button");
    btn.type = "button";
    btn.className = "sas-alert-dismiss";
    btn.setAttribute("aria-label", label || "Dismiss");
    btn.textContent = "×";
    btn.addEventListener("click", onDismiss);
    return btn;
  }

  function normalizeType(type, fallback) {
    var allowed = { success: true, info: true, warning: true, error: true };
    return allowed[type] ? type : fallback;
  }

  function toast(message, options) {
    var opts = options || {};
    var doc = resolveDoc(opts);
    if (!doc) {
      return null;
    }
    var region = ensureToastRegion(doc);
    var type = normalizeType(opts.type, "info");
    var duration =
      typeof opts.duration === "number" ? opts.duration : DEFAULT_TOAST_DURATION_MS;
    var setTimeoutFn =
      typeof opts.setTimeoutFn === "function" ? opts.setTimeoutFn : setTimeout;
    var clearTimeoutFn =
      typeof opts.clearTimeoutFn === "function" ? opts.clearTimeoutFn : clearTimeout;

    var toastEl = doc.createElement("div");
    toastEl.className = "sas-toast sas-toast-" + type;
    toastEl.setAttribute("role", "status");

    var textEl = doc.createElement("span");
    textEl.textContent = String(message || "");
    toastEl.appendChild(textEl);

    var dismissed = false;
    var timerId = null;

    var removeNow = function () {
      if (dismissed) {
        return;
      }
      dismissed = true;
      if (timerId !== null) {
        clearTimeoutFn(timerId);
        timerId = null;
      }
      toastEl.remove();
    };

    var dismissBtn = createDismissButton(doc, resolveDismissLabel(opts, doc, region), removeNow);
    toastEl.appendChild(dismissBtn);
    region.appendChild(toastEl);

    if (duration > 0) {
      timerId = setTimeoutFn(function () {
        if (dismissed) {
          return;
        }
        toastEl.classList.add("sas-toast-leaving");
        setTimeoutFn(removeNow, EXIT_ANIMATION_MS);
      }, duration);
    }

    return toastEl;
  }

  function alert(message, options) {
    var opts = options || {};
    var doc = resolveDoc(opts);
    if (!doc) {
      return null;
    }
    var container = ensureAlertRegion(doc, opts.container || null);
    var type = normalizeType(opts.type, "error");

    var alertEl = doc.createElement("div");
    alertEl.className = "sas-alert sas-alert-" + type;
    alertEl.setAttribute("role", "alert");

    var contentEl = doc.createElement("div");
    contentEl.className = "sas-alert-content";
    var textEl = doc.createElement("span");
    textEl.textContent = String(message || "");
    contentEl.appendChild(textEl);
    alertEl.appendChild(contentEl);

    if (opts.dismissible !== false) {
      var dismissBtn = createDismissButton(doc, resolveDismissLabel(opts, doc, container), function () {
        alertEl.remove();
      });
      alertEl.appendChild(dismissBtn);
    }

    container.appendChild(alertEl);
    return alertEl;
  }

  function initServerAlerts(doc) {
    var targetDoc = doc || (typeof document !== "undefined" ? document : null);
    if (!targetDoc) {
      return;
    }
    var buttons = targetDoc.querySelectorAll("[data-alert-dismiss]");
    Array.prototype.forEach.call(buttons, function (btn) {
      btn.addEventListener("click", function () {
        var alertEl = btn.closest(".sas-alert");
        if (alertEl) {
          alertEl.remove();
        }
      });
    });
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", function () {
        initServerAlerts(document);
      });
    } else {
      initServerAlerts(document);
    }
  }

  return {
    DEFAULT_TOAST_DURATION_MS: DEFAULT_TOAST_DURATION_MS,
    toast: toast,
    alert: alert,
    initServerAlerts: initServerAlerts,
  };
});
