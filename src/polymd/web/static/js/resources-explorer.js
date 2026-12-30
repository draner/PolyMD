/* PolyMD Swiss Academic Studio — Deep-linked Resources & Collection Explorer.
 * Synchronizes active tab and selected Collection item with URL (?tab=...&item=...),
 * History API (pushState/replaceState/popstate), and mobile master-to-detail navigation.
 */

(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PolyMDResourcesExplorer = api;
  }
})(typeof window !== "undefined" ? window : null, function () {
  "use strict";

  var MOBILE_BREAKPOINT_PX = 1024;

  function parseResourcesUrlState(search) {
    var params = new URLSearchParams(String(search || ""));
    return {
      tab: (params.get("tab") || "").trim(),
      item: (params.get("item") || "").trim(),
    };
  }

  function buildResourcesUrlSearch(currentSearch, nextState) {
    var params = new URLSearchParams(String(currentSearch || ""));
    var tab = nextState && nextState.tab ? String(nextState.tab).trim() : "";
    var item = nextState && nextState.item ? String(nextState.item).trim() : "";
    if (tab) {
      params.set("tab", tab);
    } else {
      params.delete("tab");
    }
    if (item) {
      params.set("item", item);
    } else {
      params.delete("item");
    }
    var encoded = params.toString();
    return encoded ? "?" + encoded : "";
  }

  function resolveActiveTabKey(requestedTab, validTabs) {
    var tabs = Array.isArray(validTabs) ? validTabs : [];
    if (!tabs.length) {
      return "";
    }
    if (requestedTab && tabs.indexOf(requestedTab) !== -1) {
      return requestedTab;
    }
    return tabs[0];
  }

  function resolveSelectedItemId(requestedItem, availableIds) {
    var ids = Array.isArray(availableIds) ? availableIds : [];
    if (!ids.length) {
      return "";
    }
    if (requestedItem && ids.indexOf(requestedItem) !== -1) {
      return requestedItem;
    }
    return ids[0];
  }

  function resolveMobilePaneState(hasSelection, isMobile) {
    if (!isMobile) {
      return "split";
    }
    return hasSelection ? "detail" : "master";
  }

  function formatLabel(template, vars) {
    var out = String(template || "");
    Object.keys(vars || {}).forEach(function (key) {
      out = out.replace("{" + key + "}", String(vars[key]));
    });
    return out;
  }

  function foldForMatch(text) {
    var raw = String(text || "");
    var folded = "";
    var offsets = [];
    for (var i = 0; i < raw.length; i += 1) {
      var ch = raw.charAt(i);
      var decomposed = typeof ch.normalize === "function" ? ch.normalize("NFKD") : ch;
      for (var j = 0; j < decomposed.length; j += 1) {
        var part = decomposed.charAt(j);
        if (/[\u0300-\u036f]/.test(part)) {
          continue;
        }
        var lower = part.toLowerCase();
        for (var k = 0; k < lower.length; k += 1) {
          folded += lower.charAt(k);
          offsets.push(i);
        }
      }
    }
    return { folded: folded, offsets: offsets };
  }

  function highlightContainerText(container, query) {
    if (!container) {
      return 0;
    }
    var trimmed = String(query || "").trim();
    if (!trimmed) {
      return 0;
    }
    var searchApi =
      typeof window !== "undefined" && window.PolyMDCourseSearch
        ? window.PolyMDCourseSearch
        : null;
    var tokens = searchApi
      ? searchApi.tokenizeQuery(trimmed)
      : trimmed
          .toLowerCase()
          .split(/\s+/)
          .filter(Boolean);
    if (!tokens.length) {
      return 0;
    }

    var walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT, null);
    var nodes = [];
    var node;
    while ((node = walker.nextNode())) {
      if (!node.parentElement) {
        continue;
      }
      var tag = node.parentElement.tagName;
      if (tag === "SCRIPT" || tag === "STYLE" || tag === "MARK" || tag === "CODE" || tag === "PRE") {
        continue;
      }
      if (node.nodeValue && node.nodeValue.trim()) {
        nodes.push(node);
      }
    }

    var hits = 0;
    nodes.forEach(function (textNode) {
      var text = textNode.nodeValue || "";
      var mapped = foldForMatch(text);
      var ranges = [];
      tokens.forEach(function (token) {
        var from = 0;
        while (from < mapped.folded.length) {
          var idx = mapped.folded.indexOf(token, from);
          if (idx === -1) {
            break;
          }
          ranges.push([mapped.offsets[idx], mapped.offsets[idx + token.length - 1] + 1]);
          from = idx + token.length;
        }
      });
      if (!ranges.length) {
        return;
      }
      ranges.sort(function (a, b) {
        return a[0] - b[0] || a[1] - b[1];
      });
      var merged = [ranges[0].slice()];
      for (var i = 1; i < ranges.length; i += 1) {
        var prev = merged[merged.length - 1];
        if (ranges[i][0] <= prev[1]) {
          prev[1] = Math.max(prev[1], ranges[i][1]);
        } else {
          merged.push(ranges[i].slice());
        }
      }

      var frag = document.createDocumentFragment();
      var cursor = 0;
      merged.forEach(function (range) {
        if (range[0] > cursor) {
          frag.appendChild(document.createTextNode(text.slice(cursor, range[0])));
        }
        var mark = document.createElement("mark");
        mark.className = "sas-search-mark";
        mark.textContent = text.slice(range[0], range[1]);
        frag.appendChild(mark);
        hits += 1;
        cursor = range[1];
      });
      if (cursor < text.length) {
        frag.appendChild(document.createTextNode(text.slice(cursor)));
      }
      textNode.parentNode.replaceChild(frag, textNode);
    });
    return hits;
  }

  var mermaidThemeObserver = null;
  var lastMermaidTheme = null;

  function renderMermaidNodes(nodes) {
    if (!nodes || !nodes.length || typeof window === "undefined" || !window.mermaid) {
      return;
    }
    try {
      var isDark = document.documentElement.getAttribute("data-theme") === "dark";
      var nextTheme = isDark ? "dark" : "neutral";
      Array.prototype.forEach.call(nodes, function (el) {
        if (!el.hasAttribute("data-mermaid-source")) {
          el.setAttribute("data-mermaid-source", el.textContent || "");
        } else if (lastMermaidTheme !== nextTheme) {
          el.removeAttribute("data-processed");
          el.textContent = el.getAttribute("data-mermaid-source") || "";
        }
      });
      window.mermaid.initialize({
        startOnLoad: false,
        securityLevel: "strict",
        theme: nextTheme,
      });
      lastMermaidTheme = nextTheme;
      window.mermaid.run({ nodes: nodes });
    } catch (_err) {
      // Ignore Mermaid render errors inside preview pane.
    }
  }

  function ensureMermaidThemeObserver() {
    if (mermaidThemeObserver || typeof MutationObserver !== "function" || typeof document === "undefined") {
      return;
    }
    mermaidThemeObserver = new MutationObserver(function (mutations) {
      for (var i = 0; i < mutations.length; i += 1) {
        if (mutations[i].attributeName === "data-theme") {
          var allNodes = document.querySelectorAll("[data-resources-explorer] .mermaid");
          if (allNodes.length) {
            renderMermaidNodes(allNodes);
          }
          break;
        }
      }
    });
    mermaidThemeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
  }

  function enhanceRichContent(container) {
    if (!container || typeof window === "undefined") {
      return;
    }
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
    if (typeof window.renderMathInElement === "function") {
      try {
        window.renderMathInElement(container, {
          delimiters: [
            { left: "$$", right: "$$", display: true },
            { left: "\\[", right: "\\]", display: true },
            { left: "$", right: "$", display: false },
            { left: "\\(", right: "\\)", display: false },
          ],
          throwOnError: false,
        });
      } catch (_err) {
        // Ignore KaTeX render errors inside preview pane.
      }
    }
    if (window.mermaid && typeof window.mermaid.run === "function") {
      var nodes = container.querySelectorAll(".mermaid");
      if (nodes.length) {
        renderMermaidNodes(nodes);
        ensureMermaidThemeObserver();
      }
    }
  }

  function initRichContentOnLoad() {
    var rootEl = document.querySelector("[data-resources-explorer]");
    if (rootEl) {
      enhanceRichContent(rootEl);
    }
  }

  function itemFromTemplate(explorer, itemId) {
    var templates = Array.prototype.slice.call(
      explorer.querySelectorAll("template[data-collection-item-tpl]")
    );
    var tpl = templates.find(function (el) {
      return el.getAttribute("data-collection-item-tpl") === itemId;
    });
    if (!tpl) {
      return null;
    }
    var rawTags = tpl.getAttribute("data-item-tags") || "";
    var metadata = {};
    var rawMetadata = tpl.getAttribute("data-item-metadata");
    if (rawMetadata) {
      try {
        var parsed = JSON.parse(rawMetadata);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          metadata = parsed;
        }
      } catch (_err) {
        metadata = {};
      }
    }
    return {
      id: itemId,
      rel_path: tpl.getAttribute("data-item-rel-path") || itemId + ".md",
      title: tpl.getAttribute("data-item-title") || "",
      category: tpl.getAttribute("data-item-category") || "",
      summary: tpl.getAttribute("data-item-summary") || "",
      download_url: tpl.getAttribute("data-item-download-url") || "#",
      tags: rawTags ? rawTags.split(",").filter(Boolean) : [],
      metadata: metadata,
      html: tpl.innerHTML,
    };
  }

  function renderPreview(explorer, item, query) {
    var preview = explorer.querySelector("[data-collection-preview]");
    if (!preview) {
      return;
    }
    var hlBadge = preview.querySelector("[data-collection-hl-count]");
    if (!item) {
      if (hlBadge) {
        hlBadge.hidden = true;
        hlBadge.textContent = "";
      }
      var titleEmpty = preview.querySelector("[data-preview-title]");
      if (titleEmpty) {
        titleEmpty.textContent = "";
      }
      var htmlEmpty = preview.querySelector("[data-preview-html]");
      if (htmlEmpty) {
        htmlEmpty.textContent = explorer.getAttribute("data-label-no-results") || "No matching items found.";
      }
      return;
    }

    var fileEl = preview.querySelector("[data-preview-file]");
    if (fileEl) {
      fileEl.textContent = item.rel_path || item.id + ".md";
    }
    var dlEl = preview.querySelector("[data-collection-preview-download]");
    if (dlEl && item.download_url) {
      dlEl.setAttribute("href", item.download_url);
    }
    var titleEl = preview.querySelector("[data-preview-title]");
    if (titleEl) {
      titleEl.textContent = item.title || "";
    }
    var badgesEl = preview.querySelector("[data-preview-badges]");
    if (badgesEl) {
      badgesEl.textContent = "";
      var idBadge = document.createElement("span");
      idBadge.className = "sas-badge sas-mono";
      idBadge.textContent = item.id || "";
      badgesEl.appendChild(idBadge);
      if (item.category) {
        var catBadge = document.createElement("span");
        catBadge.className = "sas-badge sas-badge-info";
        catBadge.textContent = item.category;
        badgesEl.appendChild(catBadge);
      }
      if (item.metadata && typeof item.metadata === "object") {
        Object.keys(item.metadata).forEach(function (k) {
          var metaBadge = document.createElement("span");
          metaBadge.className = "sas-badge";
          metaBadge.textContent = String(k) + ": " + String(item.metadata[k]);
          badgesEl.appendChild(metaBadge);
        });
      }
      if (Array.isArray(item.tags)) {
        item.tags.forEach(function (tg) {
          var tagBadge = document.createElement("span");
          tagBadge.className = "sas-badge";
          tagBadge.textContent = "#" + String(tg);
          badgesEl.appendChild(tagBadge);
        });
      }
    }

    var summaryEl = preview.querySelector("[data-preview-summary]");
    var bodyWrap = preview.querySelector("[data-preview-body]");
    if (item.summary) {
      if (!summaryEl && bodyWrap) {
        summaryEl = document.createElement("p");
        summaryEl.className = "sas-coll-preview-summary";
        summaryEl.setAttribute("data-preview-summary", "");
        bodyWrap.insertBefore(summaryEl, preview.querySelector("[data-preview-html]") || null);
      }
      if (summaryEl) {
        summaryEl.textContent = "";
        var strong = document.createElement("strong");
        strong.textContent = (explorer.getAttribute("data-label-summary") || "Summary") + ": ";
        summaryEl.appendChild(strong);
        summaryEl.appendChild(document.createTextNode(item.summary));
        summaryEl.hidden = false;
      }
    } else if (summaryEl) {
      summaryEl.textContent = "";
      summaryEl.hidden = true;
    }

    var htmlEl = preview.querySelector("[data-preview-html]");
    if (htmlEl) {
      if (typeof item.html === "string") {
        htmlEl.innerHTML = item.html;
      } else {
        var fallback = itemFromTemplate(explorer, item.id);
        htmlEl.innerHTML = fallback ? fallback.html : "";
      }
    }

    var count = highlightContainerText(summaryEl, query) + highlightContainerText(htmlEl, query);
    if (hlBadge) {
      if (count > 0) {
        hlBadge.textContent =
          count === 1
            ? explorer.getAttribute("data-label-hl-one") || "1 match"
            : formatLabel(explorer.getAttribute("data-label-hl-many") || "{count} matches", {
                count: count,
              });
        hlBadge.hidden = false;
      } else {
        hlBadge.textContent = "";
        hlBadge.hidden = true;
      }
    }
    enhanceRichContent(preview);
  }

  function renderList(explorer, items, selectedId, onSelect) {
    var list = explorer.querySelector("[data-collection-results]");
    var countEl = explorer.querySelector("[data-collection-count]");
    if (countEl) {
      countEl.textContent =
        items.length === 1
          ? explorer.getAttribute("data-label-count-one") || "1 item found"
          : formatLabel(explorer.getAttribute("data-label-count-many") || "{count} items found", {
              count: items.length,
            });
    }
    if (!list) {
      return;
    }
    list.textContent = "";
    if (!items.length) {
      var empty = document.createElement("p");
      empty.className = "sas-coll-empty";
      empty.textContent = explorer.getAttribute("data-label-no-results") || "No matching items found.";
      list.appendChild(empty);
      return;
    }

    items.forEach(function (item) {
      var isActive = item.id === selectedId;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sas-coll-item" + (isActive ? " is-active" : "");
      btn.setAttribute("data-collection-item", "");
      btn.setAttribute("data-item-id", item.id || "");
      btn.setAttribute("aria-pressed", isActive ? "true" : "false");

      var top = document.createElement("div");
      top.className = "sas-coll-item-top";
      var idBadge = document.createElement("span");
      idBadge.className = "sas-badge sas-mono";
      idBadge.textContent = item.id || "";
      top.appendChild(idBadge);
      if (item.category) {
        var catBadge = document.createElement("span");
        catBadge.className = "sas-badge sas-badge-info";
        catBadge.textContent = item.category;
        top.appendChild(catBadge);
      }
      btn.appendChild(top);

      var title = document.createElement("div");
      title.className = "sas-coll-item-title";
      title.textContent = item.title || "";
      btn.appendChild(title);

      if (item.metadata && typeof item.metadata === "object") {
        var keys = Object.keys(item.metadata);
        if (keys.length) {
          var metaWrap = document.createElement("div");
          metaWrap.className = "sas-coll-item-meta";
          keys.forEach(function (k) {
            var span = document.createElement("span");
            span.className = "sas-coll-meta-text";
            span.textContent = String(k) + ": " + String(item.metadata[k]);
            metaWrap.appendChild(span);
          });
          btn.appendChild(metaWrap);
        }
      }

      btn.addEventListener("click", function () {
        onSelect(item, true);
      });
      list.appendChild(btn);
    });
  }

  function initResourcesExplorer() {
    var rootEl = document.querySelector("[data-resources-explorer]");
    if (!rootEl) {
      return;
    }

    var tabs = Array.prototype.slice.call(rootEl.querySelectorAll("[data-res-tab]"));
    var panels = Array.prototype.slice.call(rootEl.querySelectorAll("[data-res-panel]"));
    var validTabs = tabs.length
      ? tabs.map(function (t) {
          return t.getAttribute("data-res-tab") || "";
        })
      : panels.map(function (p) {
          return p.getAttribute("data-res-panel") || "";
        });

    var currentTab = validTabs[0] || "";
    var explorersByTab = {};

    var pushUrlState = function (nextTab, nextItem, replace) {
      var nextSearch = buildResourcesUrlSearch(window.location.search, {
        tab: nextTab,
        item: nextItem,
      });
      var nextUrl = window.location.pathname + nextSearch + window.location.hash;
      if (nextUrl === window.location.pathname + window.location.search + window.location.hash) {
        return;
      }
      if (replace) {
        window.history.replaceState({ tab: nextTab, item: nextItem }, "", nextUrl);
      } else {
        window.history.pushState({ tab: nextTab, item: nextItem }, "", nextUrl);
      }
    };

    var isMobileViewport = function () {
      return typeof window !== "undefined" && window.innerWidth < MOBILE_BREAKPOINT_PX;
    };

    var setActiveTab = function (tabKey, options) {
      var opts = options || {};
      var resolved = resolveActiveTabKey(tabKey, validTabs);
      if (!resolved) {
        return;
      }
      currentTab = resolved;
      tabs.forEach(function (tab) {
        var active = tab.getAttribute("data-res-tab") === resolved;
        tab.classList.toggle("is-active", active);
        tab.setAttribute("aria-selected", active ? "true" : "false");
        tab.setAttribute("tabindex", active ? "0" : "-1");
      });
      panels.forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-res-panel") !== resolved;
      });
      if (opts.updateUrl !== false) {
        var ctrl = explorersByTab[resolved];
        var activeItem = opts.item !== undefined ? opts.item : ctrl ? ctrl.getSelectedItemId() : "";
        pushUrlState(resolved, activeItem, Boolean(opts.replaceUrl));
      }
      var activePanel = panels.find(function (p) {
        return p.getAttribute("data-res-panel") === resolved;
      });
      if (activePanel) {
        enhanceRichContent(activePanel);
      }
    };

    tabs.forEach(function (tab, index) {
      tab.addEventListener("click", function () {
        var key = tab.getAttribute("data-res-tab") || "";
        var ctrl = explorersByTab[key];
        setActiveTab(key, {
          updateUrl: true,
          item: ctrl && ctrl.getHasExplicitSelection() ? ctrl.getSelectedItemId() : "",
        });
      });

      tab.addEventListener("keydown", function (event) {
        var nextIdx = -1;
        if (event.key === "ArrowRight") {
          nextIdx = (index + 1) % tabs.length;
        } else if (event.key === "ArrowLeft") {
          nextIdx = (index - 1 + tabs.length) % tabs.length;
        } else if (event.key === "Home") {
          nextIdx = 0;
        } else if (event.key === "End") {
          nextIdx = tabs.length - 1;
        }
        if (nextIdx !== -1 && tabs[nextIdx]) {
          event.preventDefault();
          tabs[nextIdx].focus();
          tabs[nextIdx].click();
        }
      });
    });

    // Initialize every collection explorer.
    Array.prototype.slice
      .call(rootEl.querySelectorAll("[data-collection-explorer]"))
      .forEach(function (explorer) {
        var panel = explorer.closest("[data-res-panel]");
        var tabKey = panel ? panel.getAttribute("data-res-panel") || "" : "";
        var form = explorer.querySelector("[data-collection-form]");
        var searchUrl = explorer.getAttribute("data-search-url") || "";
        var queryInput = form ? form.querySelector("[data-collection-query]") : null;
        var catPills = form
          ? Array.prototype.slice.call(form.querySelectorAll("[data-collection-cat-pill]"))
          : [];
        var tagPills = form
          ? Array.prototype.slice.call(form.querySelectorAll("[data-collection-tag-pill]"))
          : [];
        var backBtn = explorer.querySelector("[data-collection-back]");
        var preview = explorer.querySelector("[data-collection-preview]");

        var activeCategory = "";
        var activeTag = "";
        var activeItems = [];
        var timerId = null;

        var initialBtns = Array.prototype.slice.call(explorer.querySelectorAll("[data-collection-item]"));
        var availableInitialIds = initialBtns.map(function (b) {
          return b.getAttribute("data-item-id") || "";
        });
        var activeItemEl = explorer.querySelector("[data-collection-item].is-active");
        var activeItemId = activeItemEl ? activeItemEl.getAttribute("data-item-id") || "" : availableInitialIds[0] || "";
        var hasExplicitSelection = explorer.getAttribute("data-mobile-pane") === "detail";

        var applyMobilePane = function (showDetail) {
          var pane = resolveMobilePaneState(showDetail, isMobileViewport());
          explorer.setAttribute("data-mobile-pane", pane);
        };

        var markActiveButton = function (itemId) {
          explorer.querySelectorAll("[data-collection-item]").forEach(function (btn) {
            var isMatch = btn.getAttribute("data-item-id") === itemId;
            btn.classList.toggle("is-active", isMatch);
            btn.setAttribute("aria-pressed", isMatch ? "true" : "false");
          });
        };

        var selectItem = function (item, fromUser) {
          if (!item) {
            return;
          }
          activeItemId = item.id || "";
          hasExplicitSelection = Boolean(fromUser) || hasExplicitSelection;
          markActiveButton(activeItemId);
          renderPreview(explorer, item, queryInput ? queryInput.value : "");
          if (fromUser) {
            applyMobilePane(true);
            pushUrlState(tabKey || currentTab, activeItemId, false);
            if (isMobileViewport() && backBtn) {
              backBtn.focus();
            }
          }
        };

        var selectById = function (itemId, showDetail, updateHistory) {
          var pool = activeItems.length
            ? activeItems.map(function (it) {
                return it.id;
              })
            : availableInitialIds;
          var resolvedId = resolveSelectedItemId(itemId, pool);
          var cached = activeItems.find(function (it) {
            return it.id === resolvedId;
          });
          var item = cached || itemFromTemplate(explorer, resolvedId);
          hasExplicitSelection = Boolean(showDetail);
          if (item) {
            activeItemId = item.id;
            markActiveButton(activeItemId);
            renderPreview(explorer, item, queryInput ? queryInput.value : "");
          }
          applyMobilePane(Boolean(showDetail && item));
          if (updateHistory) {
            pushUrlState(tabKey || currentTab, showDetail ? activeItemId : "", false);
          }
        };

        initialBtns.forEach(function (btn) {
          btn.addEventListener("click", function () {
            var itemId = btn.getAttribute("data-item-id") || "";
            var cached = activeItems.find(function (it) {
              return it.id === itemId;
            });
            selectItem(cached || itemFromTemplate(explorer, itemId), true);
          });
        });

        if (backBtn) {
          backBtn.addEventListener("click", function () {
            hasExplicitSelection = false;
            applyMobilePane(false);
            pushUrlState(tabKey || currentTab, "", false);
            var activeBtn = explorer.querySelector("[data-collection-item].is-active");
            if (activeBtn && typeof activeBtn.focus === "function") {
              activeBtn.focus();
            } else if (queryInput) {
              queryInput.focus();
            }
          });
        }

        var syncPills = function () {
          catPills.forEach(function (pill) {
            var val = pill.getAttribute("data-collection-cat-pill") || "";
            var active = val === activeCategory;
            pill.classList.toggle("sas-btn-primary", active);
            pill.setAttribute("aria-pressed", active ? "true" : "false");
          });
          tagPills.forEach(function (pill) {
            var val = pill.getAttribute("data-collection-tag-pill") || "";
            var active = val === activeTag;
            pill.classList.toggle("sas-badge-info", active);
            pill.setAttribute("aria-pressed", active ? "true" : "false");
          });
        };

        var runSearch = function () {
          if (!searchUrl) {
            return;
          }
          var params = new URLSearchParams();
          var query = queryInput ? queryInput.value.trim() : "";
          if (query) {
            params.set("q", query);
          }
          if (activeCategory) {
            params.set("category", activeCategory);
          }
          if (activeTag) {
            params.set("tag", activeTag);
          }
          var qs = params.toString();
          var url = qs ? searchUrl + "?" + qs : searchUrl;
          fetch(url, { headers: { Accept: "application/json" } })
            .then(function (resp) {
              if (!resp.ok) {
                return null;
              }
              return resp.json();
            })
            .then(function (data) {
              if (!data || !Array.isArray(data.items)) {
                return;
              }
              activeItems = data.items;
              var keep = activeItems.find(function (it) {
                return it.id === activeItemId;
              });
              var next = keep || activeItems[0] || null;
              activeItemId = next ? next.id : "";
              renderList(explorer, activeItems, activeItemId, selectItem);
              renderPreview(explorer, next, query);
              if (!keep) {
                pushUrlState(tabKey || currentTab, activeItemId, true);
              }
            })
            .catch(function () {
              // Preserve current server-rendered state on transient failure.
            });
        };

        var scheduleSearch = function () {
          if (timerId !== null) {
            window.clearTimeout(timerId);
          }
          timerId = window.setTimeout(runSearch, 180);
        };

        catPills.forEach(function (pill) {
          pill.addEventListener("click", function () {
            activeCategory = pill.getAttribute("data-collection-cat-pill") || "";
            syncPills();
            runSearch();
          });
        });

        tagPills.forEach(function (pill) {
          pill.addEventListener("click", function () {
            activeTag = pill.getAttribute("data-collection-tag-pill") || "";
            syncPills();
            runSearch();
          });
        });

        if (form) {
          if (queryInput) {
            queryInput.addEventListener("input", scheduleSearch);
          }
          form.addEventListener("submit", function (event) {
            event.preventDefault();
            runSearch();
          });
          form.addEventListener("reset", function () {
            activeCategory = "";
            activeTag = "";
            syncPills();
            window.setTimeout(runSearch, 0);
          });
        }

        if (preview) {
          applyMobilePane(hasExplicitSelection);
        }

        if (tabKey) {
          explorersByTab[tabKey] = {
            getSelectedItemId: function () {
              return activeItemId;
            },
            getHasExplicitSelection: function () {
              return hasExplicitSelection;
            },
            selectById: selectById,
            applyMobilePane: applyMobilePane,
          };
        }
      });

    var applyFromLocation = function () {
      var urlState = parseResourcesUrlState(window.location.search);
      var targetTab = resolveActiveTabKey(urlState.tab, validTabs);
      setActiveTab(targetTab, { updateUrl: false });
      var ctrl = explorersByTab[targetTab];
      if (ctrl) {
        if (urlState.item) {
          ctrl.selectById(urlState.item, true, false);
        } else {
          ctrl.applyMobilePane(false);
        }
      }
    };

    window.addEventListener("popstate", applyFromLocation);
    window.addEventListener("resize", function () {
      var ctrl = explorersByTab[currentTab];
      if (ctrl) {
        ctrl.applyMobilePane(ctrl.getHasExplicitSelection());
      }
    });

    // Normalize initial history entry state without duplicating history stack.
    var initialUrlState = parseResourcesUrlState(window.location.search);
    if (initialUrlState.tab || initialUrlState.item) {
      applyFromLocation();
    } else if (currentTab) {
      window.history.replaceState({ tab: currentTab, item: "" }, "", window.location.href);
    }

    initRichContentOnLoad();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initResourcesExplorer);
    } else {
      initResourcesExplorer();
    }
  }

  return {
    parseResourcesUrlState: parseResourcesUrlState,
    buildResourcesUrlSearch: buildResourcesUrlSearch,
    resolveActiveTabKey: resolveActiveTabKey,
    resolveSelectedItemId: resolveSelectedItemId,
    resolveMobilePaneState: resolveMobilePaneState,
    initResourcesExplorer: initResourcesExplorer,
  };
});
