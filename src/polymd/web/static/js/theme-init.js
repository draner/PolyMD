/* Synchronous no-flash theme initializer (offline, CSP-friendly, zero inline scripts). */
(function () {
  "use strict";
  var mode = document.documentElement.getAttribute("data-theme-mode") || "auto";
  var stored = null;
  try {
    stored = window.localStorage.getItem("polymd-theme");
  } catch (_e) {
    stored = null;
  }
  var prefersDark = false;
  try {
    prefersDark = !!(
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches
    );
  } catch (_e) {
    prefersDark = false;
  }
  var resolved =
    stored === "light" || stored === "dark"
      ? stored
      : mode === "light" || mode === "dark"
        ? mode
        : prefersDark
          ? "dark"
          : "light";
  document.documentElement.setAttribute("data-theme", resolved);
})();
