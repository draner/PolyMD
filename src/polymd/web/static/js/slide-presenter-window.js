(function () {
  "use strict";

  function generateSenderId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return `pw-${window.crypto.randomUUID()}`;
    }
    return `pw-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }

  function injectStyleIfMissing(doc, attrName, attrValue, cssText) {
    if (!doc || !doc.head) {
      return;
    }
    if (doc.querySelector(`style[${attrName}="${attrValue}"]`)) {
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

  function buildAdapter(iframe, stateApi, collectNotes) {
    let doc;
    let win;
    try {
      doc = iframe.contentDocument;
      win = iframe.contentWindow;
    } catch (_err) {
      return null;
    }
    if (!doc || !win) {
      return null;
    }

    const isMarp = Boolean(
      doc.querySelector(".bespoke-marp-parent, .bespoke-marp-osc, .bespoke-marp-active, svg[data-marpit-svg]")
    );

    if (isMarp) {
      injectStyleIfMissing(
        doc,
        "data-polymd-slide-embed",
        "presenter",
        ".bespoke-marp-osc { display: none !important; }"
      );

      let slideSections = Array.from(doc.querySelectorAll("svg[data-marpit-svg] > foreignObject > section"));
      if (slideSections.length === 0) {
        slideSections = Array.from(doc.querySelectorAll(".bespoke-marp-slide > section, section.bespoke-marp-slide"));
      }
      if (slideSections.length === 0) {
        slideSections = Array.from(doc.querySelectorAll("section"));
      }

      const count = slideSections.length;
      const notes = collectNotes ? extractMarpNotes(doc, count) : [];

      return {
        kind: "marp",
        count: count,
        notes: notes,
        doc: doc,
        win: win,
        goTo: function (targetIdx) {
          const clamped = stateApi.clampSlideIndex(targetIdx, count);
          if (win.location) {
            win.location.hash = `#${clamped + 1}`;
          }
        },
      };
    }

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

    const count = sections.length;
    return {
      kind: "static",
      count: count,
      notes: collectNotes ? new Array(count).fill("") : [],
      doc: doc,
      win: win,
      goTo: function (targetIdx) {
        const clamped = stateApi.clampSlideIndex(targetIdx, count);
        sections.forEach(function (sec, idx) {
          sec.classList.toggle("polymd-slide-active", idx === clamped);
        });
      },
    };
  }

  function initPresenterWindow() {
    const root = document.querySelector("[data-presenter-window]");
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

    const currentIframe = root.querySelector("[data-pw-current-iframe]");
    const nextIframe = root.querySelector("[data-pw-next-iframe]");
    const endOverlay = root.querySelector("[data-pw-end-overlay]");
    const counterEl = root.querySelector("[data-pw-counter]");
    const nextCounterEl = root.querySelector("[data-pw-next-counter]");
    const syncStatusEl = root.querySelector("[data-pw-sync-status]");
    const syncTextEl = root.querySelector("[data-pw-sync-text]");
    const liveEl = root.querySelector("[data-pw-live]");

    const curtainOverlay = root.querySelector("[data-pw-curtain-overlay]");
    const curtainBadge = root.querySelector("[data-pw-curtain-badge]");
    const curtainBadgeBlack = root.querySelector("[data-pw-curtain-badge-black]");
    const curtainBadgeWhite = root.querySelector("[data-pw-curtain-badge-white]");

    const notesContentEl = root.querySelector("[data-pw-notes-content]");
    const notesEmptyEl = root.querySelector("[data-pw-notes-empty]");
    const notesDecBtn = root.querySelector("[data-pw-notes-dec]");
    const notesIncBtn = root.querySelector("[data-pw-notes-inc]");
    const notesScaleLabelEl = root.querySelector("[data-pw-notes-scale-label]");

    const prevBtn = root.querySelector("[data-pw-prev]");
    const nextBtn = root.querySelector("[data-pw-next]");
    const blackoutBtn = root.querySelector("[data-pw-blackout]");
    const whiteoutBtn = root.querySelector("[data-pw-whiteout]");
    const timerDisplayEl = root.querySelector("[data-pw-timer-display]");
    const timerToggleBtn = root.querySelector("[data-pw-timer-toggle]");
    const timerResetBtn = root.querySelector("[data-pw-timer-reset]");
    const timerIconPlay = root.querySelector("[data-pw-timer-icon-play]");
    const timerIconPause = root.querySelector("[data-pw-timer-icon-pause]");
    const clockEl = root.querySelector("[data-pw-clock]");

    const counterTemplate = root.getAttribute("data-label-counter") || "Slide {current} of {total}";
    const labelTimerStart = root.getAttribute("data-label-timer-start") || "Start timer";
    const labelTimerPause = root.getAttribute("data-label-timer-pause") || "Pause timer";
    const labelSyncWaiting = root.getAttribute("data-label-sync-waiting") || "Waiting for stage…";
    const labelSyncConnected = root.getAttribute("data-label-sync-connected") || "Synced with stage";
    const labelBlackoutOn = root.getAttribute("data-label-blackout-on") || "Blackout active.";
    const labelWhiteoutOn = root.getAttribute("data-label-whiteout-on") || "Whiteout active.";
    const labelCurtainOff = root.getAttribute("data-label-curtain-off") || "Slide restored.";

    const courseSlug = root.getAttribute("data-course-slug") || "";
    const sessionId = root.getAttribute("data-session-id") || "";
    const senderId = generateSenderId();

    let state = {
      index: 0,
      total: 0,
      curtain: "none",
      timer: stateApi.createTimerState(),
      notesScale: stateApi.DEFAULT_NOTES_SCALE,
      synced: false,
    };

    let currentAdapter = null;
    let nextAdapter = null;
    let notesList = [];
    let timerIntervalId = null;
    let clockIntervalId = null;
    let iframeKeyCleanups = [];

    const channel = typeof window.BroadcastChannel === "function"
      ? new window.BroadcastChannel(stateApi.buildPresenterChannelName(courseSlug, sessionId))
      : null;

    function postSync(type, payload) {
      if (!channel) {
        return;
      }
      const msg = stateApi.createSyncMessage(type, payload, senderId);
      if (msg) {
        try {
          channel.postMessage(msg);
        } catch (_err) {
          // Ignore closed channel errors during teardown.
        }
      }
    }

    function announce(message) {
      if (liveEl && message) {
        liveEl.textContent = message;
      }
    }

    function updateTimerDisplay() {
      if (!timerDisplayEl) {
        return;
      }
      timerDisplayEl.textContent = stateApi.formatElapsed(
        stateApi.getElapsedMs(state.timer, Date.now())
      );
    }

    function stopTimerInterval() {
      if (timerIntervalId !== null) {
        window.clearInterval(timerIntervalId);
        timerIntervalId = null;
      }
    }

    function syncTimerInterval() {
      if (state.timer.running) {
        if (timerIntervalId === null) {
          timerIntervalId = window.setInterval(updateTimerDisplay, 250);
        }
      } else {
        stopTimerInterval();
      }
      updateTimerDisplay();
    }

    function updateWallClock() {
      if (clockEl) {
        clockEl.textContent = stateApi.formatWallClock(new Date());
      }
    }

    function syncPreviewIframes() {
      if (currentAdapter) {
        currentAdapter.goTo(state.index);
      }
      if (nextAdapter) {
        const isLast = state.total <= 1 || state.index >= state.total - 1;
        const nextIdx = isLast ? state.index : state.index + 1;
        nextAdapter.goTo(nextIdx);
      }
    }

    function renderNotes() {
      const text = notesList[state.index] || "";
      if (notesContentEl && notesEmptyEl) {
        if (text) {
          notesContentEl.textContent = text;
          notesContentEl.hidden = false;
          notesEmptyEl.hidden = true;
        } else {
          notesContentEl.textContent = "";
          notesContentEl.hidden = true;
          notesEmptyEl.hidden = false;
        }
      }
      root.setAttribute("data-notes-scale", String(state.notesScale));
      if (notesScaleLabelEl) {
        notesScaleLabelEl.textContent = `${state.notesScale}%`;
      }
      if (notesDecBtn) {
        notesDecBtn.disabled = state.notesScale <= stateApi.MIN_NOTES_SCALE;
      }
      if (notesIncBtn) {
        notesIncBtn.disabled = state.notesScale >= stateApi.MAX_NOTES_SCALE;
      }
    }

    function render() {
      root.setAttribute("data-curtain", state.curtain);

      if (counterEl) {
        counterEl.textContent = stateApi.formatSlideCounter(state.index, state.total);
      }
      const isLast = state.total <= 1 || state.index >= state.total - 1;
      if (endOverlay) {
        endOverlay.hidden = !isLast;
      }
      if (nextCounterEl) {
        nextCounterEl.textContent = isLast || state.total === 0
          ? ""
          : stateApi.formatSlideCounter(state.index + 1, state.total);
      }
      if (prevBtn) {
        prevBtn.disabled = state.total <= 1 || state.index <= 0;
      }
      if (nextBtn) {
        nextBtn.disabled = state.total <= 1 || state.index >= state.total - 1;
      }

      if (syncStatusEl) {
        syncStatusEl.setAttribute("data-synced", state.synced ? "true" : "false");
      }
      if (syncTextEl) {
        syncTextEl.textContent = state.synced ? labelSyncConnected : labelSyncWaiting;
      }

      if (curtainOverlay) {
        curtainOverlay.setAttribute("data-curtain", state.curtain);
        curtainOverlay.hidden = state.curtain === "none";
      }
      if (curtainBadge) {
        curtainBadge.hidden = state.curtain === "none";
      }
      if (curtainBadgeBlack) {
        curtainBadgeBlack.hidden = state.curtain !== "black";
      }
      if (curtainBadgeWhite) {
        curtainBadgeWhite.hidden = state.curtain !== "white";
      }
      if (blackoutBtn) {
        blackoutBtn.setAttribute("aria-pressed", state.curtain === "black" ? "true" : "false");
      }
      if (whiteoutBtn) {
        whiteoutBtn.setAttribute("aria-pressed", state.curtain === "white" ? "true" : "false");
      }

      if (timerToggleBtn) {
        timerToggleBtn.setAttribute("aria-pressed", state.timer.running ? "true" : "false");
        const tLabel = state.timer.running ? labelTimerPause : labelTimerStart;
        timerToggleBtn.setAttribute("aria-label", tLabel);
        timerToggleBtn.setAttribute("title", tLabel);
      }
      if (timerIconPlay) {
        timerIconPlay.hidden = state.timer.running;
      }
      if (timerIconPause) {
        timerIconPause.hidden = !state.timer.running;
      }

      renderNotes();
      syncPreviewIframes();
    }

    function applyIndex(target, broadcast) {
      const clamped = stateApi.clampSlideIndex(target, state.total);
      if (clamped === state.index && broadcast) {
        return;
      }
      state.index = clamped;
      render();
      if (state.total > 0) {
        announce(
          counterTemplate
            .replace("{current}", String(state.index + 1))
            .replace("{total}", String(state.total))
        );
      }
      if (broadcast) {
        postSync("navigate", { index: state.index, total: state.total });
      }
    }

    function applyCurtain(mode, broadcast) {
      const next = mode === "black" || mode === "white" ? mode : "none";
      if (next === state.curtain) {
        return;
      }
      state.curtain = next;
      render();
      if (next === "black") {
        announce(labelBlackoutOn);
      } else if (next === "white") {
        announce(labelWhiteoutOn);
      } else {
        announce(labelCurtainOff);
      }
      if (broadcast) {
        postSync("curtain", { curtain: state.curtain });
      }
    }

    function handleTimerToggle() {
      state.timer = stateApi.toggleTimer(state.timer, Date.now());
      syncTimerInterval();
      render();
      postSync("timer", state.timer);
    }

    function handleTimerReset() {
      state.timer = stateApi.resetTimer();
      stopTimerInterval();
      updateTimerDisplay();
      render();
      postSync("timer", state.timer);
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
        if (state.curtain !== "none") {
          event.preventDefault();
          applyCurtain("none", true);
        }
        return;
      }
      if (action === "blackout") {
        event.preventDefault();
        applyCurtain(stateApi.toggleCurtain(state.curtain, "black"), true);
        return;
      }
      if (action === "whiteout") {
        event.preventDefault();
        applyCurtain(stateApi.toggleCurtain(state.curtain, "white"), true);
        return;
      }
      if (action === "next") {
        event.preventDefault();
        applyIndex(stateApi.nextSlideIndex(state.index, state.total), true);
      } else if (action === "prev") {
        event.preventDefault();
        applyIndex(stateApi.prevSlideIndex(state.index, state.total), true);
      } else if (action === "first") {
        event.preventDefault();
        applyIndex(0, true);
      } else if (action === "last") {
        event.preventDefault();
        applyIndex(state.total - 1, true);
      }
    }

    function bindIframeKeys(win) {
      const onKey = function (ev) {
        handleKeydown(ev);
      };
      win.addEventListener("keydown", onKey);
      iframeKeyCleanups.push(function () {
        try {
          win.removeEventListener("keydown", onKey);
        } catch (_err) {
          // Frame may already be unloaded.
        }
      });
    }

    function connectCurrentIframe() {
      if (!currentIframe) {
        return;
      }
      const adapter = buildAdapter(currentIframe, stateApi, true);
      if (!adapter) {
        return;
      }
      currentAdapter = adapter;
      notesList = adapter.notes;
      state.total = adapter.count;
      state.index = stateApi.clampSlideIndex(state.index, state.total);
      bindIframeKeys(adapter.win);
      render();
      postSync("hello", {});
    }

    function connectNextIframe() {
      if (!nextIframe) {
        return;
      }
      const adapter = buildAdapter(nextIframe, stateApi, false);
      if (!adapter) {
        return;
      }
      nextAdapter = adapter;
      if (state.total === 0) {
        state.total = adapter.count;
      }
      render();
    }

    function handleSyncMessage(event) {
      const msg = stateApi.normalizeSyncMessage(event && event.data);
      if (!msg || stateApi.shouldIgnoreSyncMessage(msg, senderId)) {
        return;
      }
      state.synced = true;
      if (msg.type === "hello") {
        postSync("state", {
          index: state.index,
          total: state.total,
          curtain: state.curtain,
          timer: state.timer,
        });
        render();
        return;
      }
      if (msg.type === "state") {
        if (msg.payload.total > 0) {
          state.total = msg.payload.total;
        }
        state.index = stateApi.clampSlideIndex(msg.payload.index, state.total);
        state.curtain = msg.payload.curtain;
        state.timer = stateApi.createTimerState(msg.payload.timer);
        syncTimerInterval();
        render();
        return;
      }
      if (msg.type === "navigate") {
        if (typeof msg.payload.total === "number" && msg.payload.total > 0) {
          state.total = msg.payload.total;
        }
        applyIndex(msg.payload.index, false);
        return;
      }
      if (msg.type === "curtain") {
        applyCurtain(msg.payload.curtain, false);
        return;
      }
      if (msg.type === "timer") {
        state.timer = stateApi.createTimerState(msg.payload);
        syncTimerInterval();
        render();
      }
    }

    if (prevBtn) {
      prevBtn.addEventListener("click", function () {
        applyIndex(stateApi.prevSlideIndex(state.index, state.total), true);
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", function () {
        applyIndex(stateApi.nextSlideIndex(state.index, state.total), true);
      });
    }
    if (blackoutBtn) {
      blackoutBtn.addEventListener("click", function () {
        applyCurtain(stateApi.toggleCurtain(state.curtain, "black"), true);
      });
    }
    if (whiteoutBtn) {
      whiteoutBtn.addEventListener("click", function () {
        applyCurtain(stateApi.toggleCurtain(state.curtain, "white"), true);
      });
    }
    if (curtainOverlay) {
      curtainOverlay.addEventListener("click", function () {
        applyCurtain("none", true);
      });
    }
    if (timerToggleBtn) {
      timerToggleBtn.addEventListener("click", handleTimerToggle);
    }
    if (timerResetBtn) {
      timerResetBtn.addEventListener("click", handleTimerReset);
    }
    if (notesDecBtn) {
      notesDecBtn.addEventListener("click", function () {
        state.notesScale = stateApi.stepNotesFontScale(state.notesScale, -1);
        renderNotes();
      });
    }
    if (notesIncBtn) {
      notesIncBtn.addEventListener("click", function () {
        state.notesScale = stateApi.stepNotesFontScale(state.notesScale, 1);
        renderNotes();
      });
    }

    window.addEventListener("keydown", handleKeydown);

    if (currentIframe) {
      currentIframe.addEventListener("load", connectCurrentIframe);
      if (currentIframe.contentDocument && currentIframe.contentDocument.readyState === "complete") {
        connectCurrentIframe();
      }
    }
    if (nextIframe) {
      nextIframe.addEventListener("load", connectNextIframe);
      if (nextIframe.contentDocument && nextIframe.contentDocument.readyState === "complete") {
        connectNextIframe();
      }
    }

    if (channel) {
      channel.addEventListener("message", handleSyncMessage);
      postSync("hello", {});
    }

    function teardown() {
      stopTimerInterval();
      if (clockIntervalId !== null) {
        window.clearInterval(clockIntervalId);
        clockIntervalId = null;
      }
      iframeKeyCleanups.forEach(function (cleanup) {
        cleanup();
      });
      iframeKeyCleanups = [];
      if (channel) {
        try {
          channel.close();
        } catch (_err) {
          // Ignore double-close errors.
        }
      }
    }

    window.addEventListener("beforeunload", teardown);
    window.addEventListener("pagehide", teardown);

    updateWallClock();
    clockIntervalId = window.setInterval(updateWallClock, 1000);
    syncTimerInterval();
    render();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initPresenterWindow);
  } else {
    initPresenterWindow();
  }
})();
