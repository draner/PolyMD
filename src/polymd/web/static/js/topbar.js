/* PolyMD Swiss Academic Studio — Topbar, Theme Sync, Course Switcher,
 * Catalog Filter, and Login Form Enhancements (UMD, offline).
 */

(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDTopbar = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var THEME_STORAGE_KEY = "polymd-theme";

  function foldText(input) {
    var text = String(input || "").trim().toLowerCase();
    if (!text) {
      return "";
    }
    if (typeof text.normalize === "function") {
      text = text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
    }
    return text.replace(/\s+/g, " ");
  }

  function filterCatalogItems(items, query) {
    var foldedQuery = foldText(query);
    var tokens = foldedQuery ? foldedQuery.split(" ").filter(Boolean) : [];
    return items.map(function (item) {
      if (!tokens.length) {
        return { item: item, visible: true };
      }
      var haystack = foldText(item && item.searchText);
      var visible = tokens.every(function (token) {
        return haystack.indexOf(token) !== -1;
      });
      return { item: item, visible: visible };
    });
  }

  function formatCatalogCount(count, labels) {
    var safe = labels || {};
    if (count === 0 && safe.zero) {
      return String(safe.zero);
    }
    if (count === 1 && safe.one) {
      return String(safe.one);
    }
    return String(safe.many || "{count}").replace("{count}", String(count));
  }

  function resolveNextPasswordState(currentType, labels) {
    var safe = labels || {};
    var showing = currentType === "password";
    return {
      type: showing ? "text" : "password",
      pressed: showing ? "true" : "false",
      label: showing ? String(safe.hide || "Hide password") : String(safe.show || "Show password"),
      icon: showing ? "eye-off" : "eye",
    };
  }

  function initIcons() {
    if (typeof window !== "undefined" && window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  function applyTheme(nextTheme) {
    var docRoot = document.documentElement;
    docRoot.setAttribute("data-theme", nextTheme);
    var isDark = nextTheme === "dark";
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", isDark ? "true" : "false");
      var label = btn.getAttribute(isDark ? "data-label-light" : "data-label-dark");
      var text = btn.getAttribute(isDark ? "data-text-light" : "data-text-dark");
      if (label) {
        btn.setAttribute("aria-label", label);
      }
      var textEl = btn.querySelector("[data-theme-text]");
      if (textEl && text) {
        textEl.textContent = text;
      }
      var iconEl = btn.querySelector("[data-theme-icon]");
      if (iconEl) {
        iconEl.setAttribute("data-lucide", isDark ? "sun" : "moon");
      }
    });
    initIcons();
  }

  function initThemeToggle() {
    var docRoot = document.documentElement;
    var current = docRoot.getAttribute("data-theme") === "dark" ? "dark" : "light";
    applyTheme(current);

    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var next = docRoot.getAttribute("data-theme") === "dark" ? "light" : "dark";
        try {
          window.localStorage.setItem(THEME_STORAGE_KEY, next);
        } catch (_err) {
          // Ignore storage denials in strict privacy modes.
        }
        applyTheme(next);
      });
    });

    if (typeof window !== "undefined" && window.matchMedia) {
      var mq = window.matchMedia("(prefers-color-scheme: dark)");
      var onChange = function (event) {
        var stored = null;
        try {
          stored = window.localStorage.getItem(THEME_STORAGE_KEY);
        } catch (_err) {
          stored = null;
        }
        var mode = docRoot.getAttribute("data-theme-mode") || "auto";
        if (stored !== "light" && stored !== "dark" && mode === "auto") {
          applyTheme(event.matches ? "dark" : "light");
        }
      };
      if (typeof mq.addEventListener === "function") {
        mq.addEventListener("change", onChange);
      }
    }
  }

  function initCourseSwitchers() {
    document.querySelectorAll("[data-course-switcher]").forEach(function (wrapper) {
      var trigger = wrapper.querySelector("[data-switcher-trigger]");
      var menu = wrapper.querySelector("[data-switcher-menu]");
      if (!trigger || !menu) {
        return;
      }
      var links = Array.prototype.slice.call(menu.querySelectorAll("a"));

      var closeMenu = function (returnFocus) {
        menu.hidden = true;
        trigger.setAttribute("aria-expanded", "false");
        if (returnFocus) {
          trigger.focus();
        }
      };

      var openMenu = function () {
        menu.hidden = false;
        trigger.setAttribute("aria-expanded", "true");
      };

      trigger.addEventListener("click", function () {
        if (menu.hidden) {
          openMenu();
        } else {
          closeMenu(false);
        }
      });

      trigger.addEventListener("keydown", function (event) {
        if (event.key === "ArrowDown") {
          event.preventDefault();
          openMenu();
          if (links.length) {
            links[0].focus();
          }
        } else if (event.key === "Escape" && !menu.hidden) {
          event.preventDefault();
          closeMenu(true);
        }
      });

      menu.addEventListener("keydown", function (event) {
        var currentIndex = links.indexOf(document.activeElement);
        if (event.key === "Escape") {
          event.preventDefault();
          closeMenu(true);
        } else if (event.key === "ArrowDown" && links.length) {
          event.preventDefault();
          links[(currentIndex + 1) % links.length].focus();
        } else if (event.key === "ArrowUp" && links.length) {
          event.preventDefault();
          links[(currentIndex - 1 + links.length) % links.length].focus();
        } else if (event.key === "Home" && links.length) {
          event.preventDefault();
          links[0].focus();
        } else if (event.key === "End" && links.length) {
          event.preventDefault();
          links[links.length - 1].focus();
        }
      });

      document.addEventListener("click", function (event) {
        if (!menu.hidden && !wrapper.contains(event.target)) {
          closeMenu(false);
        }
      });
    });
  }

  function initCatalogFilter() {
    var input = document.querySelector("[data-catalog-filter]");
    if (!input) {
      return;
    }
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-catalog-item]")).map(function (el) {
      return {
        el: el,
        searchText: el.getAttribute("data-search-text") || el.textContent || "",
      };
    });
    var countEl = document.querySelector("[data-catalog-count]");
    var emptyEl = document.querySelector("[data-catalog-empty]");
    var labels = {
      zero: countEl ? countEl.getAttribute("data-label-zero") : "",
      one: countEl ? countEl.getAttribute("data-label-one") : "",
      many: countEl ? countEl.getAttribute("data-label-many") : "",
    };

    var apply = function () {
      var results = filterCatalogItems(cards, input.value);
      var visibleCount = 0;
      results.forEach(function (res) {
        res.item.el.hidden = !res.visible;
        if (res.visible) {
          visibleCount += 1;
        }
      });
      if (countEl) {
        countEl.textContent = formatCatalogCount(visibleCount, labels);
      }
      if (emptyEl) {
        emptyEl.hidden = visibleCount > 0;
      }
    };

    input.addEventListener("input", apply);
    input.addEventListener("search", apply);
  }

  function initLoginForms() {
    document.querySelectorAll("[data-password-toggle]").forEach(function (btn) {
      var targetId = btn.getAttribute("data-target");
      var input = targetId ? document.getElementById(targetId) : null;
      if (!input) {
        return;
      }
      btn.addEventListener("click", function () {
        var next = resolveNextPasswordState(input.type, {
          show: btn.getAttribute("data-label-show") || "Show password",
          hide: btn.getAttribute("data-label-hide") || "Hide password",
        });
        input.type = next.type;
        btn.setAttribute("aria-pressed", next.pressed);
        btn.setAttribute("aria-label", next.label);
        var icon = btn.querySelector("[data-password-icon]");
        if (icon) {
          icon.setAttribute("data-lucide", next.icon);
          initIcons();
        }
      });
    });

    document.querySelectorAll("form[data-login-form]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (form.getAttribute("data-submitting") === "true") {
          event.preventDefault();
          return;
        }
        form.setAttribute("data-submitting", "true");
        var submitBtn = form.querySelector('button[type="submit"]');
        if (!submitBtn) {
          return;
        }
        submitBtn.setAttribute("aria-busy", "true");
        var busyLabel = submitBtn.getAttribute("data-busy-label");
        if (busyLabel) {
          submitBtn.textContent = "";
          var spinner = document.createElement("span");
          spinner.className = "sas-spinner";
          spinner.setAttribute("aria-hidden", "true");
          submitBtn.appendChild(spinner);
          var textNode = document.createElement("span");
          textNode.textContent = busyLabel;
          submitBtn.appendChild(textNode);
        }
      });
    });
  }

  function init() {
    initIcons();
    initThemeToggle();
    initCourseSwitchers();
    initCatalogFilter();
    initLoginForms();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init);
    } else {
      init();
    }
  }

  return {
    foldText: foldText,
    filterCatalogItems: filterCatalogItems,
    formatCatalogCount: formatCatalogCount,
    resolveNextPasswordState: resolveNextPasswordState,
    initThemeToggle: initThemeToggle,
    initCourseSwitchers: initCourseSwitchers,
    initCatalogFilter: initCatalogFilter,
    initLoginForms: initLoginForms,
  };
});
