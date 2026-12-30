(function () {
  "use strict";

  const HUD_HIDE_DELAY_MS = 2800;

  function initSlidePresenter() {
    const root = document.querySelector("[data-slide-presenter]");
    if (!root) {
      return;
    }

    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }

    const stateApi = window.PolyMDSlidePresenterState;
    if (!stateApi) {
      return;
    }

    const iframe = root.querySelector("[data-presenter-iframe]");
    if (!iframe) {
      return;
    }

    const hud = root.querySelector("[data-presenter-hud]");
    const prevBtn = root.querySelector("[data-presenter-prev]");
    const nextBtn = root.querySelector("[data-presenter-next]");
    const counterEl = root.querySelector("[data-presenter-counter]");
    const pinBtn = root.querySelector("[data-presenter-pin]");
    const fsBtn = root.querySelector("[data-presenter-fullscreen]");
    const overviewEl = root.querySelector("[data-presenter-overview]");
    const overviewToggle = root.querySelector("[data-presenter-overview-toggle]");
    const overviewClose = root.querySelector("[data-presenter-overview-close]");
    const overviewList = root.querySelector("[data-presenter-overview-list]");
    const liveEl = root.querySelector("[data-presenter-live]");

    const counterTemplate = root.getAttribute("data-label-counter") || "Slide {current} of {total}";
    const slidePrefix = root.getAttribute("data-label-slide-prefix") || "Slide";
    const labelEnterFs = root.getAttribute("data-label-enter-fs") || "Enter fullscreen";
    const labelExitFs = root.getAttribute("data-label-exit-fs") || "Exit fullscreen";
    const labelPinHud = root.getAttribute("data-label-pin-hud") || "Pin toolbar";
    const labelUnpinHud = root.getAttribute("data-label-unpin-hud") || "Auto-hide toolbar";
    const labelOverviewEmpty = root.getAttribute("data-label-overview-empty") || "No slides detected.";

    let state = stateApi.createPresenterState({
      index: 0,
      total: 0,
      hudVisible: true,
      hudPinned: false,
      overviewOpen: false,
      isFullscreen: Boolean(document.fullscreenElement),
    });

    let hideTimer = null;
    let deckAdapter = null;
    let slidesMeta = [];
    let listeners = [];
    let iframeKeyListenerCleanup = null;
    let activeObserver = null;

    function notifySubscribers() {
      const snapshot = Object.assign({}, state);
      listeners.forEach(function (fn) {
        try {
          fn(snapshot, slidesMeta);
        } catch (_err) {
          // Keep presenter responsive if an extension listener fails.
        }
      });
    }

    function announceSlide() {
      if (!liveEl || state.total <= 0) {
        return;
      }
      const msg = counterTemplate
        .replace("{current}", String(state.index + 1))
        .replace("{total}", String(state.total));
      liveEl.textContent = msg;
    }

    function renderOverviewList() {
      if (!overviewList) {
        return;
      }
      while (overviewList.firstChild) {
        overviewList.removeChild(overviewList.firstChild);
      }
      if (!slidesMeta.length) {
        const empty = document.createElement("li");
        empty.className = "sp-overview-empty";
        empty.textContent = labelOverviewEmpty;
        overviewList.appendChild(empty);
        return;
      }
      slidesMeta.forEach(function (item) {
        const li = document.createElement("li");
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "sp-overview-item-btn";
        if (item.index === state.index) {
          btn.setAttribute("aria-current", "true");
        }
        const numSpan = document.createElement("span");
        numSpan.className = "sp-overview-num";
        numSpan.textContent = String(item.number);
        const titleSpan = document.createElement("span");
        titleSpan.textContent = item.title;
        btn.appendChild(numSpan);
        btn.appendChild(titleSpan);
        btn.addEventListener("click", function () {
          goTo(item.index);
          setOverviewOpen(false);
        });
        li.appendChild(btn);
        overviewList.appendChild(li);
      });
    }

    function render() {
      root.setAttribute("data-hud-visible", state.hudVisible ? "true" : "false");
      root.setAttribute("data-hud-pinned", state.hudPinned ? "true" : "false");

      if (counterEl) {
        counterEl.textContent = stateApi.formatSlideCounter(state.index, state.total);
      }
      if (prevBtn) {
        prevBtn.disabled = state.total <= 1 || state.index <= 0;
      }
      if (nextBtn) {
        nextBtn.disabled = state.total <= 1 || state.index >= state.total - 1;
      }
      if (pinBtn) {
        pinBtn.setAttribute("aria-pressed", state.hudPinned ? "true" : "false");
        const pinLabel = state.hudPinned ? labelUnpinHud : labelPinHud;
        pinBtn.setAttribute("aria-label", pinLabel);
        pinBtn.setAttribute("title", pinLabel);
      }
      if (fsBtn) {
        fsBtn.setAttribute("aria-pressed", state.isFullscreen ? "true" : "false");
        const fsLabel = state.isFullscreen ? labelExitFs : labelEnterFs;
        fsBtn.setAttribute("aria-label", fsLabel);
        fsBtn.setAttribute("title", fsLabel + " (F)");
      }
      if (overviewToggle) {
        overviewToggle.setAttribute("aria-expanded", state.overviewOpen ? "true" : "false");
      }
      if (overviewEl) {
        overviewEl.hidden = !state.overviewOpen;
        if (state.overviewOpen) {
          renderOverviewList();
        }
      }
    }

    function scheduleHudHide() {
      if (hideTimer !== null) {
        window.clearTimeout(hideTimer);
        hideTimer = null;
      }
      if (state.hudPinned || state.overviewOpen) {
        return;
      }
      hideTimer = window.setTimeout(function () {
        if (hud && hud.matches(":hover")) {
          scheduleHudHide();
          return;
        }
        state = stateApi.setHudVisible(state, false);
        render();
      }, HUD_HIDE_DELAY_MS);
    }

    function revealHud() {
      if (!state.hudVisible) {
        state = stateApi.setHudVisible(state, true);
        render();
      }
      scheduleHudHide();
    }

    function setOverviewOpen(open) {
      state = stateApi.setOverviewOpen(state, open);
      render();
      if (!open) {
        scheduleHudHide();
      }
    }

    function goTo(index) {
      const target = stateApi.clampSlideIndex(index, state.total);
      if (deckAdapter) {
        deckAdapter.goTo(target);
      }
      if (target !== state.index) {
        state = stateApi.goToSlide(state, target);
        render();
        announceSlide();
        notifySubscribers();
      }
    }

    function nextSlide() {
      goTo(stateApi.nextSlideIndex(state.index, state.total));
    }

    function prevSlide() {
      goTo(stateApi.prevSlideIndex(state.index, state.total));
    }

    function toggleFullscreen() {
      if (document.fullscreenElement) {
        if (document.exitFullscreen) {
          document.exitFullscreen().catch(function () {});
        }
      } else if (root.requestFullscreen) {
        root.requestFullscreen().catch(function () {});
      }
    }

    function handleKeydown(event) {
      const target = event.target;
      const action = stateApi.parseSlideKeyAction({
        key: event.key,
        ctrlKey: event.ctrlKey,
        metaKey: event.metaKey,
        altKey: event.altKey,
        shiftKey: event.shiftKey,
        targetTagName: target && target.tagName ? target.tagName : "",
        isContentEditable: Boolean(target && target.isContentEditable),
      });
      if (!action) {
        return;
      }
      if (action === "escape") {
        if (state.overviewOpen) {
          event.preventDefault();
          setOverviewOpen(false);
        }
        return;
      }
      if (action === "fullscreen") {
        event.preventDefault();
        toggleFullscreen();
        revealHud();
        return;
      }
      event.preventDefault();
      if (action === "next") {
        nextSlide();
      } else if (action === "prev") {
        prevSlide();
      } else if (action === "first") {
        goTo(0);
      } else if (action === "last") {
        goTo(state.total - 1);
      }
      revealHud();
    }

    function extractTitleFromElement(el) {
      if (!el) {
        return "";
      }
      const heading = el.querySelector("h1, h2, h3");
      if (heading && heading.textContent) {
        return heading.textContent.trim().replace(/\s+/g, " ");
      }
      return "";
    }

    function injectStyleIfMissing(doc, attrName, attrValue, cssText) {
      if (!doc || !doc.head) {
        return;
      }
      const selector = `style[${attrName}="${attrValue}"]`;
      if (doc.querySelector(selector)) {
        return;
      }
      const style = doc.createElement("style");
      style.setAttribute(attrName, attrValue);
      style.textContent = cssText;
      doc.head.appendChild(style);
    }

    function extractMarpNotes(doc, slideCount) {
      const notes = new Array(slideCount).fill("");
      const noteNodes = doc.querySelectorAll(".bespoke-marp-note");
      noteNodes.forEach(function (node, idx) {
        const rawIndex = node.getAttribute("data-index");
        const parsedIndex = rawIndex !== null ? Number.parseInt(rawIndex, 10) : idx;
        if (Number.isFinite(parsedIndex) && parsedIndex >= 0 && parsedIndex < slideCount) {
          const text = (node.textContent || "").trim();
          if (text) {
            notes[parsedIndex] = notes[parsedIndex] ? `${notes[parsedIndex]}\n\n${text}` : text;
          }
        }
      });
      return notes;
    }

    function buildMarpAdapter(doc, win) {
      injectStyleIfMissing(
        doc,
        "data-polymd-slide-embed",
        "presenter",
        ".bespoke-marp-osc { display: none !important; }"
      );

      let slideSections = Array.from(doc.querySelectorAll("svg[data-marpit-svg] > foreignObject > section"));
      let slideContainers = Array.from(doc.querySelectorAll("svg[data-marpit-svg]"));

      if (slideSections.length === 0) {
        slideSections = Array.from(doc.querySelectorAll(".bespoke-marp-slide > section, section.bespoke-marp-slide"));
        slideContainers = slideSections;
      }
      if (slideSections.length === 0) {
        slideSections = Array.from(doc.querySelectorAll("section"));
        slideContainers = slideSections;
      }

      const notes = extractMarpNotes(doc, slideSections.length);
      const rawMeta = slideSections.map(function (sec, idx) {
        return {
          index: idx,
          title: extractTitleFromElement(sec),
          note: notes[idx] || "",
        };
      });

      function readCurrentIndex() {
        for (let i = 0; i < slideContainers.length; i += 1) {
          const node = slideContainers[i];
          if (node.classList.contains("bespoke-marp-active") || (node.parentElement && node.parentElement.classList.contains("bespoke-marp-active"))) {
            return i;
          }
        }
        for (let i = 0; i < slideSections.length; i += 1) {
          if (slideSections[i].classList.contains("bespoke-marp-active")) {
            return i;
          }
        }
        if (win && win.location && win.location.hash) {
          const hashMatch = /^#(\d+)$/.exec(win.location.hash.trim());
          if (hashMatch) {
            return stateApi.clampSlideIndex(Number.parseInt(hashMatch[1], 10) - 1, slideSections.length);
          }
        }
        return 0;
      }

      function goToMarp(targetIdx) {
        const clamped = stateApi.clampSlideIndex(targetIdx, slideSections.length);
        if (win && win.location) {
          win.location.hash = `#${clamped + 1}`;
        }
      }

      return {
        kind: "marp",
        count: slideSections.length,
        meta: stateApi.buildSlideOverviewItems(rawMeta, slidePrefix),
        getIndex: readCurrentIndex,
        goTo: goToMarp,
      };
    }

    function buildStaticAdapter(doc) {
      let sections = Array.from(doc.querySelectorAll("section.slide"));
      if (sections.length === 0) {
        sections = Array.from(doc.querySelectorAll("section"));
      }

      injectStyleIfMissing(
        doc,
        "data-polymd-static-deck",
        "true",
        [
          "html, body { margin: 0 !important; padding: 0 !important; width: 100% !important; height: 100% !important; overflow: hidden !important; background: #000 !important; }",
          ".deck { display: block !important; max-width: none !important; padding: 0 !important; margin: 0 !important; width: 100% !important; height: 100% !important; position: relative !important; }",
          "section.slide, section { display: none !important; }",
          "section.polymd-slide-active { display: flex !important; width: 100% !important; height: 100% !important; max-width: none !important; max-height: none !important; border-radius: 0 !important; box-shadow: none !important; margin: 0 !important; aspect-ratio: auto !important; }",
        ].join("\n")
      );

      let currentIndex = 0;
      const rawMeta = sections.map(function (sec, idx) {
        return {
          index: idx,
          title: extractTitleFromElement(sec),
          note: "",
        };
      });

      function showStatic(targetIdx) {
        currentIndex = stateApi.clampSlideIndex(targetIdx, sections.length);
        sections.forEach(function (sec, idx) {
          sec.classList.toggle("polymd-slide-active", idx === currentIndex);
        });
      }

      if (sections.length > 0) {
        showStatic(0);
      }

      return {
        kind: "static",
        count: sections.length,
        meta: stateApi.buildSlideOverviewItems(rawMeta, slidePrefix),
        getIndex: function () {
          return currentIndex;
        },
        goTo: showStatic,
      };
    }

    function connectIframe() {
      if (iframeKeyListenerCleanup) {
        iframeKeyListenerCleanup();
        iframeKeyListenerCleanup = null;
      }
      if (activeObserver) {
        activeObserver.disconnect();
        activeObserver = null;
      }

      let doc;
      let win;
      try {
        doc = iframe.contentDocument;
        win = iframe.contentWindow;
      } catch (_err) {
        return;
      }
      if (!doc || !win) {
        return;
      }

      const isMarp = Boolean(
        doc.querySelector(".bespoke-marp-parent, .bespoke-marp-osc, .bespoke-marp-active, svg[data-marpit-svg]")
      );
      deckAdapter = isMarp ? buildMarpAdapter(doc, win) : buildStaticAdapter(doc);
      slidesMeta = deckAdapter.meta;
      state = stateApi.setTotalSlides(state, deckAdapter.count);
      state = stateApi.goToSlide(state, deckAdapter.getIndex());
      render();
      notifySubscribers();

      const onIframeKey = function (ev) {
        handleKeydown(ev);
      };
      const onIframePointer = function () {
        revealHud();
      };
      const onHashChange = function () {
        if (!deckAdapter || deckAdapter.kind !== "marp") {
          return;
        }
        const nextIdx = deckAdapter.getIndex();
        if (nextIdx !== state.index) {
          state = stateApi.goToSlide(state, nextIdx);
          render();
          announceSlide();
          notifySubscribers();
        }
      };

      win.addEventListener("keydown", onIframeKey);
      doc.addEventListener("pointermove", onIframePointer, { passive: true });
      doc.addEventListener("mousemove", onIframePointer, { passive: true });
      win.addEventListener("hashchange", onHashChange);

      if (isMarp && typeof MutationObserver === "function" && doc.body) {
        activeObserver = new MutationObserver(function () {
          if (!deckAdapter) {
            return;
          }
          const idx = deckAdapter.getIndex();
          if (idx !== state.index) {
            state = stateApi.goToSlide(state, idx);
            render();
            announceSlide();
            notifySubscribers();
          }
        });
        activeObserver.observe(doc.body, {
          attributes: true,
          subtree: true,
          attributeFilter: ["class"],
        });
      }

      iframeKeyListenerCleanup = function () {
        try {
          win.removeEventListener("keydown", onIframeKey);
          doc.removeEventListener("pointermove", onIframePointer);
          doc.removeEventListener("mousemove", onIframePointer);
          win.removeEventListener("hashchange", onHashChange);
        } catch (_err) {
          // Frame may already be unloaded.
        }
      };
    }

    if (prevBtn) {
      prevBtn.addEventListener("click", function () {
        prevSlide();
        revealHud();
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", function () {
        nextSlide();
        revealHud();
      });
    }
    if (pinBtn) {
      pinBtn.addEventListener("click", function () {
        state = stateApi.toggleHudPinned(state);
        render();
        if (!state.hudPinned) {
          scheduleHudHide();
        }
      });
    }
    if (fsBtn) {
      fsBtn.addEventListener("click", function () {
        toggleFullscreen();
        revealHud();
      });
    }
    if (overviewToggle) {
      overviewToggle.addEventListener("click", function () {
        setOverviewOpen(!state.overviewOpen);
      });
    }
    if (overviewClose) {
      overviewClose.addEventListener("click", function () {
        setOverviewOpen(false);
      });
    }

    document.addEventListener("click", function (ev) {
      if (!state.overviewOpen || !overviewEl) {
        return;
      }
      if (
        !overviewEl.contains(ev.target) &&
        (!overviewToggle || !overviewToggle.contains(ev.target))
      ) {
        setOverviewOpen(false);
      }
    });

    window.addEventListener("keydown", handleKeydown);
    document.addEventListener("pointermove", revealHud, { passive: true });
    document.addEventListener("mousemove", revealHud, { passive: true });
    document.addEventListener("focusin", revealHud);
    document.addEventListener("fullscreenchange", function () {
      state = stateApi.setFullscreen(state, Boolean(document.fullscreenElement));
      render();
    });

    iframe.addEventListener("load", connectIframe);
    if (iframe.contentDocument && iframe.contentDocument.readyState === "complete") {
      connectIframe();
    }

    render();
    scheduleHudHide();

    // Public controller bridge for classroom tools and dual-screen presenter integrations.
    window.PolyMDSlidePresenter = {
      goTo: goTo,
      next: nextSlide,
      prev: prevSlide,
      getState: function () {
        return Object.assign({}, state);
      },
      getSlides: function () {
        return slidesMeta.slice();
      },
      getNotes: function (index) {
        const target = typeof index === "number" ? stateApi.clampSlideIndex(index, slidesMeta.length) : state.index;
        const item = slidesMeta[target];
        return item ? item.note : "";
      },
      subscribe: function (fn) {
        if (typeof fn !== "function") {
          return function () {};
        }
        listeners.push(fn);
        return function () {
          listeners = listeners.filter(function (item) {
            return item !== fn;
          });
        };
      },
      getIframe: function () {
        return iframe;
      },
      getRoot: function () {
        return root;
      },
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initSlidePresenter);
  } else {
    initSlidePresenter();
  }
})();
