/* PolyMD progressive enhancement helpers (offline, zero external dependencies). */

(function () {
  "use strict";

  function initIcons() {
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  function initKatex() {
    if (typeof window.renderMathInElement === "function") {
      const target = document.getElementById("main-content");
      if (!target) {
        return;
      }
      window.renderMathInElement(target, {
        delimiters: [
          { left: "$$", right: "$$", display: true },
          { left: "\\[", right: "\\]", display: true },
          { left: "$", right: "$", display: false },
          { left: "\\(", right: "\\)", display: false },
        ],
        throwOnError: false,
      });
    }
  }

  function initMermaid() {
    const diagrams = document.querySelectorAll(".mermaid");
    if (!diagrams.length || !window.mermaid) {
      return;
    }
    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: "neutral",
    });
    window.mermaid.run({ nodes: diagrams });
  }

  function initCopyButtons() {
    document.querySelectorAll("[data-copy-target], .polymd-copy-btn").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        let text = btn.getAttribute("data-copy-text") || "";
        const targetId = btn.getAttribute("data-copy-target");
        if (!text && targetId) {
          const el = document.getElementById(targetId);
          text = el ? el.textContent || "" : "";
        }
        if (!text) {
          const wrapper = btn.closest(".polymd-code-block");
          const codeEl = wrapper ? wrapper.querySelector("pre code, pre") : null;
          text = codeEl ? codeEl.textContent || "" : "";
        }
        if (!text || !navigator.clipboard) {
          return;
        }
        try {
          await navigator.clipboard.writeText(text);
          const original = btn.textContent;
          btn.textContent = btn.getAttribute("data-copied-label") || "Copied";
          btn.setAttribute("aria-live", "polite");
          window.setTimeout(function () {
            btn.textContent = original;
          }, 1500);
        } catch (_err) {
          // Ignore clipboard permission denials in headless browsers.
        }
      });
    });
  }

  function initAccessibleTabs() {
    document.querySelectorAll('[role="tablist"]').forEach(function (tablist) {
      const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
      if (!tabs.length) {
        return;
      }
      tablist.addEventListener("keydown", function (event) {
        const currentIndex = tabs.indexOf(document.activeElement);
        if (currentIndex === -1) {
          return;
        }
        let nextIndex = -1;
        if (event.key === "ArrowRight") {
          nextIndex = (currentIndex + 1) % tabs.length;
        } else if (event.key === "ArrowLeft") {
          nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
        } else if (event.key === "Home") {
          nextIndex = 0;
        } else if (event.key === "End") {
          nextIndex = tabs.length - 1;
        }
        if (nextIndex !== -1) {
          event.preventDefault();
          tabs[nextIndex].focus();
        }
      });
    });
  }

  function initReadingProgressAndToc() {
    const bar = document.getElementById("polymd-reading-progress-fill");
    const progressEl = bar ? bar.closest('[role="progressbar"]') : null;
    const article = document.querySelector("[data-reading-article]");
    const tocLinks = Array.from(document.querySelectorAll("[data-toc-link]"));

    if (bar && article) {
      const updateProgress = function () {
        const rect = article.getBoundingClientRect();
        const total = Math.max(1, article.offsetHeight - window.innerHeight * 0.5);
        const scrolled = Math.min(total, Math.max(0, -rect.top));
        const pct = Math.round((scrolled / total) * 100);
        bar.style.width = pct + "%";
        if (progressEl) {
          progressEl.setAttribute("aria-valuenow", String(pct));
        }
      };
      window.addEventListener("scroll", updateProgress, { passive: true });
      updateProgress();
    }

    if (tocLinks.length && "IntersectionObserver" in window) {
      const linkById = new Map();
      const headings = [];
      tocLinks.forEach(function (link) {
        const id = link.getAttribute("data-toc-link");
        const heading = id ? document.getElementById(id) : null;
        if (id && heading) {
          linkById.set(id, link);
          headings.push(heading);
        }
      });

      const observer = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            if (!entry.isIntersecting) {
              return;
            }
            tocLinks.forEach(function (l) {
              l.classList.remove("polymd-toc-active");
              l.removeAttribute("aria-current");
            });
            const active = linkById.get(entry.target.id);
            if (active) {
              active.classList.add("polymd-toc-active");
              active.setAttribute("aria-current", "true");
            }
          });
        },
        { rootMargin: "-80px 0px -70% 0px", threshold: 0 }
      );
      headings.forEach(function (h) {
        observer.observe(h);
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    initIcons();
    initKatex();
    initMermaid();
    initCopyButtons();
    initAccessibleTabs();
    initReadingProgressAndToc();
  });
})();
