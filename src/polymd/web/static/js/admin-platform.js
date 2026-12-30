/* PolyMD Swiss Academic Studio — Platform Admin Controller (offline, zero deps). */

(function () {
  "use strict";

  var STATUS_BADGE_CLASSES = {
    ok: "sas-badge sas-badge-success",
    local: "sas-badge sas-badge-info",
    error: "sas-badge sas-badge-danger",
    never: "sas-badge",
  };

  function fmt(template, params) {
    return Object.keys(params || {}).reduce(function (acc, key) {
      return acc.replace(new RegExp("\\{" + key + "\\}", "g"), String(params[key]));
    }, template || "");
  }

  function getDismissLabel(container) {
    var region = container || document.getElementById("sas-toast-region") || document.getElementById("sas-alert-region");
    if (region && typeof region.getAttribute === "function") {
      return region.getAttribute("data-label-dismiss") || undefined;
    }
    return undefined;
  }

  function showToast(message, type) {
    if (window.PolyMDFeedback && typeof window.PolyMDFeedback.toast === "function") {
      window.PolyMDFeedback.toast(message, {
        type: type || "success",
        dismissLabel: getDismissLabel(document.getElementById("sas-toast-region")),
      });
      return;
    }
    var fallback = document.getElementById("platform-admin-feedback");
    if (fallback) {
      fallback.hidden = false;
      fallback.setAttribute("role", "status");
      fallback.textContent = message;
    }
  }

  function showAlert(message, type, container) {
    if (window.PolyMDFeedback && typeof window.PolyMDFeedback.alert === "function") {
      window.PolyMDFeedback.alert(message, {
        type: type || "error",
        container: container || null,
        dismissLabel: getDismissLabel(container || document.getElementById("sas-alert-region")),
      });
      return;
    }
    var fallback = container || document.getElementById("platform-admin-feedback");
    if (fallback) {
      fallback.hidden = false;
      fallback.setAttribute("role", "alert");
      fallback.textContent = message;
    }
  }

  function updateSyncRowUi(slug, data) {
    var statusBadge = document.querySelector('[data-sync-status="' + slug + '"]');
    if (statusBadge && data.status) {
      var labels = {};
      try {
        labels = JSON.parse(statusBadge.getAttribute("data-status-labels") || "{}") || {};
      } catch (_err) {
        labels = {};
      }
      statusBadge.className = STATUS_BADGE_CLASSES[data.status] || "sas-badge";
      statusBadge.textContent = labels[data.status] || data.status;
    }

    var commitEl = document.querySelector('[data-sync-commit="' + slug + '"]');
    if (commitEl) {
      commitEl.textContent = data.commit_sha ? String(data.commit_sha).slice(0, 7) : "—";
    }

    var timeEl = document.querySelector('[data-sync-time="' + slug + '"]');
    if (timeEl) {
      timeEl.textContent = data.synced_at
        ? String(data.synced_at).slice(0, 19).replace("T", " ")
        : "—";
    }

    var rowErrEl = document.querySelector('[data-sync-error="' + slug + '"]');
    if (rowErrEl) {
      if (data.last_error) {
        rowErrEl.textContent = data.last_error;
        rowErrEl.hidden = false;
      } else {
        rowErrEl.textContent = "";
        rowErrEl.hidden = true;
      }
    }
  }

  function initSyncButtons() {
    var buttons = document.querySelectorAll("[data-sync-trigger]");
    var alertContainer = document.getElementById("sas-alert-region");
    Array.prototype.forEach.call(buttons, function (btn) {
      btn.addEventListener("click", async function () {
        var url = btn.getAttribute("data-sync-url") || "";
        var slug = btn.getAttribute("data-sync-slug") || "";
        var labelDefault = btn.getAttribute("data-label-default") || btn.textContent;
        var labelBusy = btn.getAttribute("data-label-busy") || "Syncing...";
        var labelSuccess = btn.getAttribute("data-label-success") || "Sync completed ({status}).";
        var labelError = btn.getAttribute("data-label-error") || "Sync failed: {error}";
        if (!url) {
          return;
        }
        btn.disabled = true;
        btn.setAttribute("aria-busy", "true");
        var labelSpan = btn.querySelector("[data-sync-btn-label]");
        if (labelSpan) {
          labelSpan.textContent = labelBusy;
        } else {
          btn.textContent = labelBusy;
        }
        try {
          var resp = await fetch(url, {
            method: "POST",
            headers: { Accept: "application/json" },
          });
          var data = await resp.json().catch(function () {
            return {};
          });
          if (!resp.ok) {
            var errMsg = data.detail || resp.statusText || "HTTP " + resp.status;
            showAlert(fmt(labelError, { error: errMsg }), "error", alertContainer);
            return;
          }
          updateSyncRowUi(slug, data);
          if (data.status === "error" || data.last_error) {
            showAlert(
              fmt(labelError, { error: data.last_error || data.status }),
              "error",
              alertContainer
            );
          } else {
            showToast(fmt(labelSuccess, { status: data.status }), "success");
          }
        } catch (err) {
          var msg = err && err.message ? err.message : "Network error";
          showAlert(fmt(labelError, { error: msg }), "error", alertContainer);
        } finally {
          btn.disabled = false;
          btn.removeAttribute("aria-busy");
          if (labelSpan) {
            labelSpan.textContent = labelDefault;
          } else {
            btn.textContent = labelDefault;
          }
        }
      });
    });
  }

  document.addEventListener("DOMContentLoaded", initSyncButtons);
})();
