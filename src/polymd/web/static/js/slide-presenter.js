(function () {
  "use strict";

  const HUD_HIDE_DELAY_MS = 2800;
  const LASER_TRAIL_MS = 450;
  const ERASER_TOLERANCE = 0.028;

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

    const stageEl = root.querySelector("[data-presenter-stage]");
    const canvasSlot = root.querySelector("[data-presenter-canvas]");
    const annotationCanvas = root.querySelector("[data-presenter-annotation-canvas]");
    const laserCanvas = root.querySelector("[data-presenter-laser-canvas]");
    const paletteEl = root.querySelector("[data-presenter-palette]");
    const toolButtons = Array.from(root.querySelectorAll("[data-presenter-tool]"));
    const colorButtons = Array.from(root.querySelectorAll("[data-presenter-color]"));
    const widthButtons = Array.from(root.querySelectorAll("[data-presenter-width]"));
    const undoBtn = root.querySelector("[data-presenter-undo]");
    const redoBtn = root.querySelector("[data-presenter-redo]");
    const clearSlideBtn = root.querySelector("[data-presenter-clear-slide]");
    const clearAllBtn = root.querySelector("[data-presenter-clear-all]");
    const curtainEl = root.querySelector("[data-presenter-curtain]");
    const blackoutBtn = root.querySelector("[data-presenter-blackout]");
    const whiteoutBtn = root.querySelector("[data-presenter-whiteout]");
    const timerDisplayEl = root.querySelector("[data-presenter-timer-display]");
    const timerToggleBtn = root.querySelector("[data-presenter-timer-toggle]");
    const timerResetBtn = root.querySelector("[data-presenter-timer-reset]");
    const timerIconPlay = root.querySelector("[data-timer-icon-play]");
    const timerIconPause = root.querySelector("[data-timer-icon-pause]");
    const shortcutsEl = root.querySelector("[data-presenter-shortcuts]");
    const shortcutsToggleBtn = root.querySelector("[data-presenter-shortcuts-toggle]");
    const shortcutsCloseBtn = root.querySelector("[data-presenter-shortcuts-close]");
    const openWindowLink = root.querySelector("[data-presenter-open-window]");
    const courseSlug = root.getAttribute("data-course-slug") || "";
    const sessionId = root.getAttribute("data-session-id") || "";
    const senderId = (window.crypto && typeof window.crypto.randomUUID === "function")
      ? `stage-${window.crypto.randomUUID()}`
      : `stage-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    const syncChannel = typeof window.BroadcastChannel === "function"
      ? new window.BroadcastChannel(stateApi.buildPresenterChannelName(courseSlug, sessionId))
      : null;
    let presenterWindowRef = null;
    let applyingRemoteSync = false;

    function postSync(type, payload) {
      if (!syncChannel || applyingRemoteSync) {
        return;
      }
      const msg = stateApi.createSyncMessage(type, payload, senderId);
      if (msg) {
        try {
          syncChannel.postMessage(msg);
        } catch (_err) {
          // Ignore closed channel errors during teardown.
        }
      }
    }

    function broadcastFullState() {
      postSync("state", {
        index: state.index,
        total: state.total,
        curtain: state.curtain,
        timer: state.timer,
      });
    }

    function openPresenterWindow() {
      const targetUrl = openWindowLink
        ? openWindowLink.getAttribute("href")
        : `/c/${encodeURIComponent(courseSlug)}/slides/${encodeURIComponent(sessionId)}/presenter`;
      if (!targetUrl) {
        return;
      }
      const windowName = `polymd_presenter_${courseSlug}_${sessionId}`;
      try {
        if (presenterWindowRef && !presenterWindowRef.closed) {
          presenterWindowRef.focus();
          return;
        }
        const popup = window.open(
          targetUrl,
          windowName,
          "popup=yes,width=1280,height=760,resizable=yes,scrollbars=no"
        );
        if (popup) {
          presenterWindowRef = popup;
          if (typeof popup.focus === "function") {
            popup.focus();
          }
        }
      } catch (_err) {
        // Fallback to default anchor navigation if popup blocked or unavailable.
      }
    }

    const counterTemplate = root.getAttribute("data-label-counter") || "Slide {current} of {total}";
    const slidePrefix = root.getAttribute("data-label-slide-prefix") || "Slide";
    const labelEnterFs = root.getAttribute("data-label-enter-fs") || "Enter fullscreen";
    const labelExitFs = root.getAttribute("data-label-exit-fs") || "Exit fullscreen";
    const labelPinHud = root.getAttribute("data-label-pin-hud") || "Pin toolbar";
    const labelUnpinHud = root.getAttribute("data-label-unpin-hud") || "Auto-hide toolbar";
    const labelOverviewEmpty = root.getAttribute("data-label-overview-empty") || "No slides detected.";
    const labelToolActiveTpl = root.getAttribute("data-label-tool-active") || "{tool} tool active.";
    const labelClearedSlide = root.getAttribute("data-label-cleared-slide") || "Slide annotations cleared.";
    const labelClearedAll = root.getAttribute("data-label-cleared-all") || "All slide annotations cleared.";
    const labelBlackoutOn = root.getAttribute("data-label-blackout-on") || "Blackout active. Press B or Escape to restore.";
    const labelWhiteoutOn = root.getAttribute("data-label-whiteout-on") || "Whiteout active. Press W or Escape to restore.";
    const labelCurtainOff = root.getAttribute("data-label-curtain-off") || "Slide restored.";
    const labelTimerStart = root.getAttribute("data-label-timer-start") || "Start timer";
    const labelTimerPause = root.getAttribute("data-label-timer-pause") || "Pause timer";
    const toolLabels = {
      cursor: root.getAttribute("data-label-tool-cursor") || "Cursor",
      pen: root.getAttribute("data-label-tool-pen") || "Pen",
      highlighter: root.getAttribute("data-label-tool-highlighter") || "Highlighter",
      arrow: root.getAttribute("data-label-tool-arrow") || "Arrow",
      eraser: root.getAttribute("data-label-tool-eraser") || "Eraser",
      laser: root.getAttribute("data-label-tool-laser") || "Laser pointer",
    };

    const reducedMotionQuery = typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-reduced-motion: reduce)")
      : null;

    let state = stateApi.createPresenterState({
      index: 0,
      total: 0,
      hudVisible: true,
      hudPinned: false,
      overviewOpen: false,
      shortcutsOpen: false,
      activeTool: "cursor",
      curtain: "none",
      isFullscreen: Boolean(document.fullscreenElement),
    });

    // Ephemeral in-memory annotations only — zero localStorage, zero server calls.
    let annotations = stateApi.createAnnotationState();
    let activeStroke = null;
    let activePointerId = null;
    let isErasing = false;
    let laserTrail = [];
    let laserPoint = null;
    let laserRafId = null;
    let timerIntervalId = null;
    let stageWidth = 0;
    let stageHeight = 0;
    let stageResizeObserver = null;
    let lastShortcutsTrigger = null;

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

    function announce(message) {
      if (!liveEl || !message) {
        return;
      }
      liveEl.textContent = message;
    }

    function announceSlide() {
      if (state.total <= 0) {
        return;
      }
      const msg = counterTemplate
        .replace("{current}", String(state.index + 1))
        .replace("{total}", String(state.total));
      announce(msg);
    }

    function drawArrowHead(ctx, fromX, fromY, toX, toY, width) {
      const dx = toX - fromX;
      const dy = toY - fromY;
      const len = Math.hypot(dx, dy);
      if (len < 1) {
        return;
      }
      const angle = Math.atan2(dy, dx);
      const headLen = Math.max(10, width * 3.5);
      const spread = Math.PI / 6;
      ctx.beginPath();
      ctx.moveTo(toX, toY);
      ctx.lineTo(
        toX - headLen * Math.cos(angle - spread),
        toY - headLen * Math.sin(angle - spread)
      );
      ctx.lineTo(
        toX - headLen * Math.cos(angle + spread),
        toY - headLen * Math.sin(angle + spread)
      );
      ctx.closePath();
      ctx.fillStyle = ctx.strokeStyle;
      ctx.fill();
    }

    function drawStroke(ctx, stroke, widthPx, heightPx) {
      if (!stroke || !Array.isArray(stroke.points) || stroke.points.length === 0) {
        return;
      }
      const rect = { width: widthPx, height: heightPx };
      ctx.save();
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.strokeStyle = stroke.color;
      ctx.fillStyle = stroke.color;

      if (stroke.tool === "highlighter") {
        ctx.globalAlpha = 0.35;
        ctx.lineWidth = stroke.width * 3.5;
      } else {
        ctx.globalAlpha = 1;
        ctx.lineWidth = stroke.width;
      }

      const first = stateApi.denormalizePoint(stroke.points[0], rect);
      if (stroke.points.length === 1) {
        ctx.beginPath();
        ctx.arc(first.x, first.y, ctx.lineWidth / 2, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
        return;
      }

      if (stroke.tool === "arrow") {
        const last = stateApi.denormalizePoint(stroke.points[stroke.points.length - 1], rect);
        ctx.beginPath();
        ctx.moveTo(first.x, first.y);
        ctx.lineTo(last.x, last.y);
        ctx.stroke();
        drawArrowHead(ctx, first.x, first.y, last.x, last.y, stroke.width);
        ctx.restore();
        return;
      }

      ctx.beginPath();
      ctx.moveTo(first.x, first.y);
      for (let i = 1; i < stroke.points.length; i += 1) {
        const pt = stateApi.denormalizePoint(stroke.points[i], rect);
        ctx.lineTo(pt.x, pt.y);
      }
      ctx.stroke();
      ctx.restore();
    }

    function renderAnnotations() {
      if (!annotationCanvas) {
        return;
      }
      const ctx = annotationCanvas.getContext("2d");
      if (!ctx) {
        return;
      }
      ctx.clearRect(0, 0, stageWidth, stageHeight);
      if (stageWidth <= 0 || stageHeight <= 0) {
        return;
      }
      const committed = stateApi.getSlideStrokes(annotations, state.index);
      for (let i = 0; i < committed.length; i += 1) {
        drawStroke(ctx, committed[i], stageWidth, stageHeight);
      }
      if (activeStroke) {
        drawStroke(ctx, activeStroke, stageWidth, stageHeight);
      }
    }

    function clearLaser() {
      laserTrail = [];
      laserPoint = null;
      if (laserRafId !== null) {
        window.cancelAnimationFrame(laserRafId);
        laserRafId = null;
      }
      if (laserCanvas) {
        const ctx = laserCanvas.getContext("2d");
        if (ctx) {
          ctx.clearRect(0, 0, stageWidth, stageHeight);
        }
      }
    }

    function renderLaserFrame() {
      laserRafId = null;
      if (!laserCanvas) {
        return;
      }
      const ctx = laserCanvas.getContext("2d");
      if (!ctx) {
        return;
      }
      ctx.clearRect(0, 0, stageWidth, stageHeight);
      if (state.activeTool !== "laser" || stageWidth <= 0 || stageHeight <= 0) {
        return;
      }
      const now = performance.now();
      const reduceMotion = Boolean(reducedMotionQuery && reducedMotionQuery.matches);
      const rect = { width: stageWidth, height: stageHeight };

      if (!reduceMotion) {
        laserTrail = laserTrail.filter(function (sample) {
          return now - sample.t < LASER_TRAIL_MS;
        });
        for (let i = 1; i < laserTrail.length; i += 1) {
          const prev = stateApi.denormalizePoint(laserTrail[i - 1], rect);
          const curr = stateApi.denormalizePoint(laserTrail[i], rect);
          const age = now - laserTrail[i].t;
          const alpha = Math.max(0, 1 - age / LASER_TRAIL_MS);
          ctx.save();
          ctx.beginPath();
          ctx.moveTo(prev.x, prev.y);
          ctx.lineTo(curr.x, curr.y);
          ctx.strokeStyle = `rgba(239, 68, 68, ${(alpha * 0.65).toFixed(3)})`;
          ctx.lineWidth = 2 + alpha * 4;
          ctx.lineCap = "round";
          ctx.stroke();
          ctx.restore();
        }
      } else {
        laserTrail = [];
      }

      if (laserPoint) {
        const dot = stateApi.denormalizePoint(laserPoint, rect);
        ctx.save();
        ctx.shadowColor = "rgba(239, 68, 68, 0.9)";
        ctx.shadowBlur = reduceMotion ? 6 : 16;
        ctx.beginPath();
        ctx.arc(dot.x, dot.y, 7, 0, Math.PI * 2);
        ctx.fillStyle = "#ef4444";
        ctx.fill();
        ctx.shadowBlur = 0;
        ctx.beginPath();
        ctx.arc(dot.x, dot.y, 3, 0, Math.PI * 2);
        ctx.fillStyle = "#fff1f2";
        ctx.fill();
        ctx.restore();
      }

      if (!reduceMotion && laserTrail.length > 0) {
        laserRafId = window.requestAnimationFrame(renderLaserFrame);
      }
    }

    function scheduleLaserRender() {
      if (laserRafId === null) {
        laserRafId = window.requestAnimationFrame(renderLaserFrame);
      }
    }

    function syncCanvasSizes() {
      if (!stageEl) {
        return;
      }
      const rect = stageEl.getBoundingClientRect();
      const dpr = Math.max(1, window.devicePixelRatio || 1);
      stageWidth = rect.width;
      stageHeight = rect.height;

      [annotationCanvas, laserCanvas].forEach(function (canvas) {
        if (!canvas) {
          return;
        }
        const targetW = Math.max(1, Math.round(stageWidth * dpr));
        const targetH = Math.max(1, Math.round(stageHeight * dpr));
        if (canvas.width !== targetW || canvas.height !== targetH) {
          canvas.width = targetW;
          canvas.height = targetH;
        }
        const ctx = canvas.getContext("2d");
        if (ctx) {
          ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }
      });

      renderAnnotations();
      if (state.activeTool === "laser" && laserPoint) {
        scheduleLaserRender();
      }
    }

    function updateTimerDisplay() {
      if (!timerDisplayEl) {
        return;
      }
      const elapsed = stateApi.getElapsedMs(state.timer, Date.now());
      timerDisplayEl.textContent = stateApi.formatElapsed(elapsed);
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

    function toggleTimer() {
      state = Object.assign({}, state, {
        timer: stateApi.toggleTimer(state.timer, Date.now()),
      });
      syncTimerInterval();
      render();
      postSync("timer", state.timer);
      notifySubscribers();
    }

    function resetTimer() {
      state = Object.assign({}, state, { timer: stateApi.resetTimer() });
      stopTimerInterval();
      updateTimerDisplay();
      render();
      postSync("timer", state.timer);
      notifySubscribers();
    }

    function setActiveTool(tool) {
      const next = stateApi.setActiveTool(state, tool);
      const changed = next.activeTool !== state.activeTool;
      state = next;
      if (state.activeTool !== "laser") {
        clearLaser();
      }
      activeStroke = null;
      isErasing = false;
      render();
      if (changed) {
        const label = toolLabels[state.activeTool] || state.activeTool;
        announce(labelToolActiveTpl.replace("{tool}", label));
        notifySubscribers();
      }
      if (state.activeTool === "cursor") {
        scheduleHudHide();
      }
    }

    function applyCurtain(mode) {
      const prev = state.curtain;
      state = stateApi.setCurtain(state, mode);
      if (state.curtain !== "none") {
        clearLaser();
      }
      render();
      if (state.curtain !== prev) {
        if (state.curtain === "black") {
          announce(labelBlackoutOn);
        } else if (state.curtain === "white") {
          announce(labelWhiteoutOn);
        } else {
          announce(labelCurtainOff);
        }
        postSync("curtain", { curtain: state.curtain });
        notifySubscribers();
      }
    }

    function toggleCurtain(target) {
      applyCurtain(stateApi.toggleCurtain(state.curtain, target));
    }

    function setShortcutsOpen(open, triggerEl) {
      if (open && triggerEl) {
        lastShortcutsTrigger = triggerEl;
      }
      state = stateApi.setShortcutsOpen(state, open);
      render();
      if (open && shortcutsCloseBtn) {
        shortcutsCloseBtn.focus();
      } else if (!open) {
        if (lastShortcutsTrigger && typeof lastShortcutsTrigger.focus === "function") {
          lastShortcutsTrigger.focus();
          lastShortcutsTrigger = null;
        }
        scheduleHudHide();
      }
    }

    function undoStroke() {
      const next = stateApi.undoStroke(annotations, state.index);
      if (next !== annotations) {
        annotations = next;
        renderAnnotations();
        render();
      }
    }

    function redoStroke() {
      const next = stateApi.redoStroke(annotations, state.index);
      if (next !== annotations) {
        annotations = next;
        renderAnnotations();
        render();
      }
    }

    function clearCurrentSlide() {
      annotations = stateApi.clearSlide(annotations, state.index);
      activeStroke = null;
      renderAnnotations();
      render();
      announce(labelClearedSlide);
    }

    function clearAllSlides() {
      annotations = stateApi.clearAll(annotations);
      activeStroke = null;
      renderAnnotations();
      render();
      announce(labelClearedAll);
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
      root.setAttribute("data-active-tool", state.activeTool);
      root.setAttribute("data-curtain", state.curtain);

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
      if (shortcutsToggleBtn) {
        shortcutsToggleBtn.setAttribute("aria-expanded", state.shortcutsOpen ? "true" : "false");
      }
      if (shortcutsEl) {
        shortcutsEl.hidden = !state.shortcutsOpen;
      }
      toolButtons.forEach(function (btn) {
        const tool = btn.getAttribute("data-presenter-tool");
        btn.setAttribute("aria-pressed", tool === state.activeTool ? "true" : "false");
      });
      colorButtons.forEach(function (btn) {
        const color = btn.getAttribute("data-presenter-color");
        btn.setAttribute("aria-pressed", color === state.strokeColor ? "true" : "false");
      });
      widthButtons.forEach(function (btn) {
        const width = Number.parseFloat(btn.getAttribute("data-presenter-width") || "");
        btn.setAttribute("aria-pressed", width === state.strokeWidth ? "true" : "false");
      });
      if (paletteEl) {
        const showPalette =
          state.activeTool === "pen" ||
          state.activeTool === "highlighter" ||
          state.activeTool === "arrow" ||
          state.activeTool === "eraser";
        paletteEl.hidden = !showPalette;
      }
      if (undoBtn) {
        undoBtn.disabled = !stateApi.canUndo(annotations, state.index);
      }
      if (redoBtn) {
        redoBtn.disabled = !stateApi.canRedo(annotations, state.index);
      }
      if (curtainEl) {
        curtainEl.setAttribute("data-curtain", state.curtain);
        curtainEl.hidden = state.curtain === "none";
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
    }

    function scheduleHudHide() {
      if (hideTimer !== null) {
        window.clearTimeout(hideTimer);
        hideTimer = null;
      }
      if (
        state.hudPinned ||
        state.overviewOpen ||
        state.shortcutsOpen ||
        state.activeTool !== "cursor"
      ) {
        return;
      }
      hideTimer = window.setTimeout(function () {
        if ((hud && hud.matches(":hover")) || (paletteEl && !paletteEl.hidden && paletteEl.matches(":hover"))) {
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
        activeStroke = null;
        clearLaser();
        renderAnnotations();
        render();
        announceSlide();
        postSync("navigate", { index: state.index, total: state.total });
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
        if (state.curtain !== "none") {
          event.preventDefault();
          applyCurtain("none");
          return;
        }
        if (state.shortcutsOpen) {
          event.preventDefault();
          setShortcutsOpen(false);
          return;
        }
        if (state.overviewOpen) {
          event.preventDefault();
          setOverviewOpen(false);
          return;
        }
        if (state.activeTool !== "cursor") {
          event.preventDefault();
          setActiveTool("cursor");
        }
        return;
      }
      if (action === "blackout") {
        event.preventDefault();
        toggleCurtain("black");
        return;
      }
      if (action === "whiteout") {
        event.preventDefault();
        toggleCurtain("white");
        return;
      }
      if (action === "shortcuts") {
        event.preventDefault();
        if (state.curtain === "none") {
          setShortcutsOpen(!state.shortcutsOpen, document.activeElement);
        }
        return;
      }
      if (state.curtain !== "none" || state.shortcutsOpen) {
        return;
      }
      if (action === "fullscreen") {
        event.preventDefault();
        toggleFullscreen();
        revealHud();
        return;
      }
      if (action === "presenter_window") {
        event.preventDefault();
        openPresenterWindow();
        revealHud();
        return;
      }
      if (action === "laser") {
        event.preventDefault();
        setActiveTool(state.activeTool === "laser" ? "cursor" : "laser");
        revealHud();
        return;
      }
      if (action === "clear_slide") {
        event.preventDefault();
        clearCurrentSlide();
        revealHud();
        return;
      }
      if (action === "undo") {
        event.preventDefault();
        undoStroke();
        revealHud();
        return;
      }
      if (action === "redo") {
        event.preventDefault();
        redoStroke();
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
      syncCanvasSizes();
      render();
      broadcastFullState();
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
          activeStroke = null;
          clearLaser();
          renderAnnotations();
          render();
          announceSlide();
          postSync("navigate", { index: state.index, total: state.total });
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
            activeStroke = null;
            clearLaser();
            renderAnnotations();
            render();
            announceSlide();
            postSync("navigate", { index: state.index, total: state.total });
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

    toolButtons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const tool = btn.getAttribute("data-presenter-tool") || "cursor";
        setActiveTool(tool === state.activeTool && tool !== "cursor" ? "cursor" : tool);
        revealHud();
      });
    });
    colorButtons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const color = btn.getAttribute("data-presenter-color") || "";
        state = stateApi.setStrokeColor(state, color);
        render();
        revealHud();
      });
    });
    widthButtons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const width = Number.parseFloat(btn.getAttribute("data-presenter-width") || "");
        state = stateApi.setStrokeWidth(state, width);
        render();
        revealHud();
      });
    });
    if (undoBtn) {
      undoBtn.addEventListener("click", function () {
        undoStroke();
        revealHud();
      });
    }
    if (redoBtn) {
      redoBtn.addEventListener("click", function () {
        redoStroke();
        revealHud();
      });
    }
    if (clearSlideBtn) {
      clearSlideBtn.addEventListener("click", function () {
        clearCurrentSlide();
        revealHud();
      });
    }
    if (clearAllBtn) {
      clearAllBtn.addEventListener("click", function () {
        clearAllSlides();
        revealHud();
      });
    }
    if (blackoutBtn) {
      blackoutBtn.addEventListener("click", function () {
        toggleCurtain("black");
      });
    }
    if (whiteoutBtn) {
      whiteoutBtn.addEventListener("click", function () {
        toggleCurtain("white");
      });
    }
    if (curtainEl) {
      curtainEl.addEventListener("click", function () {
        applyCurtain("none");
      });
    }
    if (timerToggleBtn) {
      timerToggleBtn.addEventListener("click", function () {
        toggleTimer();
        revealHud();
      });
    }
    if (timerResetBtn) {
      timerResetBtn.addEventListener("click", function () {
        resetTimer();
        revealHud();
      });
    }
    if (shortcutsToggleBtn) {
      shortcutsToggleBtn.addEventListener("click", function () {
        setShortcutsOpen(!state.shortcutsOpen, shortcutsToggleBtn);
      });
    }
    if (shortcutsCloseBtn) {
      shortcutsCloseBtn.addEventListener("click", function () {
        setShortcutsOpen(false);
      });
    }
    if (shortcutsEl) {
      shortcutsEl.addEventListener("click", function (ev) {
        if (ev.target === shortcutsEl) {
          setShortcutsOpen(false);
        }
      });
    }
    if (openWindowLink) {
      openWindowLink.addEventListener("click", function (ev) {
        ev.preventDefault();
        openPresenterWindow();
        revealHud();
      });
    }

    function handleSyncMessage(event) {
      const msg = stateApi.normalizeSyncMessage(event && event.data);
      if (!msg || stateApi.shouldIgnoreSyncMessage(msg, senderId)) {
        return;
      }
      if (msg.type === "hello") {
        broadcastFullState();
        return;
      }
      applyingRemoteSync = true;
      try {
        if (msg.type === "navigate") {
          goTo(msg.payload.index);
        } else if (msg.type === "curtain") {
          applyCurtain(msg.payload.curtain);
        } else if (msg.type === "timer") {
          state = Object.assign({}, state, {
            timer: stateApi.createTimerState(msg.payload),
          });
          syncTimerInterval();
          render();
          notifySubscribers();
        } else if (msg.type === "state") {
          goTo(msg.payload.index);
          applyCurtain(msg.payload.curtain);
          state = Object.assign({}, state, {
            timer: stateApi.createTimerState(msg.payload.timer),
          });
          syncTimerInterval();
          render();
          notifySubscribers();
        }
      } finally {
        applyingRemoteSync = false;
      }
    }

    if (syncChannel) {
      syncChannel.addEventListener("message", handleSyncMessage);
    }

    if (canvasSlot) {
      function getPointerNormalized(ev) {
        const rect = stageEl ? stageEl.getBoundingClientRect() : canvasSlot.getBoundingClientRect();
        return stateApi.normalizePoint(ev.clientX, ev.clientY, rect);
      }

      canvasSlot.addEventListener("pointerdown", function (ev) {
        if (state.activeTool === "cursor" || state.curtain !== "none") {
          return;
        }
        if (ev.button !== 0 && ev.pointerType === "mouse") {
          return;
        }
        ev.preventDefault();
        if (typeof canvasSlot.setPointerCapture === "function") {
          try {
            canvasSlot.setPointerCapture(ev.pointerId);
          } catch (_err) {
            // Ignore synthetic or unsupported capture errors.
          }
        }
        const pt = getPointerNormalized(ev);
        activePointerId = ev.pointerId;

        if (state.activeTool === "laser") {
          laserPoint = pt;
          laserTrail.push({ x: pt.x, y: pt.y, t: performance.now() });
          scheduleLaserRender();
          return;
        }

        if (state.activeTool === "eraser") {
          isErasing = true;
          const res = stateApi.eraseStrokesAt(annotations, state.index, pt, ERASER_TOLERANCE);
          if (res.removedCount > 0) {
            annotations = res.annotations;
            renderAnnotations();
            render();
          }
          return;
        }

        activeStroke = {
          tool: state.activeTool,
          color: state.strokeColor,
          width: state.strokeWidth,
          points: [pt],
        };
        renderAnnotations();
      });

      canvasSlot.addEventListener("pointermove", function (ev) {
        if (state.activeTool === "cursor" || state.curtain !== "none") {
          return;
        }
        const pt = getPointerNormalized(ev);

        if (state.activeTool === "laser") {
          laserPoint = pt;
          laserTrail.push({ x: pt.x, y: pt.y, t: performance.now() });
          scheduleLaserRender();
          return;
        }

        if (activePointerId !== ev.pointerId) {
          return;
        }
        ev.preventDefault();

        if (isErasing && state.activeTool === "eraser") {
          const res = stateApi.eraseStrokesAt(annotations, state.index, pt, ERASER_TOLERANCE);
          if (res.removedCount > 0) {
            annotations = res.annotations;
            renderAnnotations();
            render();
          }
          return;
        }

        if (activeStroke) {
          if (activeStroke.tool === "arrow") {
            activeStroke.points = [activeStroke.points[0], pt];
          } else {
            activeStroke.points.push(pt);
          }
          renderAnnotations();
        }
      });

      function finishPointer(ev) {
        if (activePointerId !== null && ev.pointerId !== activePointerId) {
          return;
        }
        if (activeStroke) {
          annotations = stateApi.addStroke(annotations, state.index, activeStroke);
          activeStroke = null;
          renderAnnotations();
          render();
        }
        isErasing = false;
        activePointerId = null;
        if (state.activeTool === "laser" && ev.pointerType !== "mouse") {
          laserPoint = null;
          scheduleLaserRender();
        }
        if (typeof canvasSlot.releasePointerCapture === "function") {
          try {
            if (canvasSlot.hasPointerCapture && canvasSlot.hasPointerCapture(ev.pointerId)) {
              canvasSlot.releasePointerCapture(ev.pointerId);
            }
          } catch (_err) {
            // Ignore release errors.
          }
        }
      }

      canvasSlot.addEventListener("pointerup", finishPointer);
      canvasSlot.addEventListener("pointercancel", finishPointer);
      canvasSlot.addEventListener("pointerleave", function () {
        if (state.activeTool === "laser") {
          laserPoint = null;
          scheduleLaserRender();
        }
      });
    }

    if (stageEl && typeof ResizeObserver === "function") {
      stageResizeObserver = new ResizeObserver(function () {
        syncCanvasSizes();
      });
      stageResizeObserver.observe(stageEl);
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

    function teardownPresenter() {
      stopTimerInterval();
      clearLaser();
      if (stageResizeObserver) {
        stageResizeObserver.disconnect();
      }
      if (syncChannel) {
        try {
          syncChannel.close();
        } catch (_err) {
          // Ignore double-close errors.
        }
      }
    }

    window.addEventListener("keydown", handleKeydown);
    window.addEventListener("resize", syncCanvasSizes, { passive: true });
    window.addEventListener("beforeunload", teardownPresenter);
    window.addEventListener("pagehide", teardownPresenter);
    document.addEventListener("pointermove", revealHud, { passive: true });
    document.addEventListener("mousemove", revealHud, { passive: true });
    document.addEventListener("focusin", revealHud);
    document.addEventListener("fullscreenchange", function () {
      state = stateApi.setFullscreen(state, Boolean(document.fullscreenElement));
      syncCanvasSizes();
      render();
    });

    iframe.addEventListener("load", connectIframe);
    if (iframe.contentDocument && iframe.contentDocument.readyState === "complete") {
      connectIframe();
    }

    syncCanvasSizes();
    syncTimerInterval();
    render();
    scheduleHudHide();

    // Public controller bridge for classroom tools and dual-screen presenter integrations.
    window.PolyMDSlidePresenter = {
      goTo: goTo,
      next: nextSlide,
      prev: prevSlide,
      setTool: setActiveTool,
      setCurtain: applyCurtain,
      toggleTimer: toggleTimer,
      resetTimer: resetTimer,
      getTimerElapsedMs: function () {
        return stateApi.getElapsedMs(state.timer, Date.now());
      },
      setShortcutsOpen: setShortcutsOpen,
      clearSlide: clearCurrentSlide,
      clearAll: clearAllSlides,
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
