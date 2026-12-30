# ADR-0010: Slide Presenter Role Boundary and Marp Bridge

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

PolyMD serves precompiled Marp slide decks (`.html` and `.pdf`) generated offline or via CI workflows ([ADR-0003](0003-precompiled-marp-slides-with-ci-workflows.md)). Previously, `GET /c/{slug}/slides/{session_id}` embedded the deck inside the full site layout (header, subbar, breadcrumb, footer) and allowed `student`, `demo`, and anonymous visitors on unlocked sessions to launch it. Classroom presentation requires a distraction-free, full-viewport **Slide Presenter** stage restricted to instructors, without replacing Marp or introducing server-side Node.js/Chromium compilation.

## Decision

1. **Teacher-only Role boundary on the Slide Presenter while keeping `/raw` readable for unlocked inline previews**:
   - `GET /c/{slug}/slides/{session_id}` enforces Course **Access Mode** first (`303` redirect to `/c/{slug}/login?next=...` when unauthenticated on `password` **Courses**) and then requires `can_manage_course` (`teacher` or `super-admin`). `student`, `demo`, and anonymous visitors receive `403 Forbidden`, and **Slide Presenter** launch links are omitted from **Course** home and **Session** pages for non-managers. Authorized managers may present even drip-locked slides (with a subtle indicator noting the deck is hidden from students).
   - `GET /c/{slug}/slides/{session_id}/raw` and `/assets/{asset_path:path}` remain governed by Course **Access Mode**, **Drip Content** (`can_bypass_drip` for `demo`/`teacher`/`super-admin`), and strict path confinement so unlocked students keep a clean, responsive `16:9` inline preview on the **Session** `Slides` tab alongside PDF downloads. For non-managers (`student`, `demo`, anonymous), `/raw` rejects `?view=presenter` with `403 Forbidden` and strips `.bespoke-marp-note` speaker-note `<div>` elements server-side via stdlib `HTMLParser`.
   - An optional `?embed=preview|presenter` query parameter injects targeted CSS hiding Marp's native fullscreen/presenter buttons in inline previews (`embed=preview`, plus the external capture-phase hotkey blocker `/static/js/slide-embed-guard.js`) or suppressing `.bespoke-marp-osc` entirely inside the **Slide Presenter** (`embed=presenter`). The bare `/raw` route remains unchanged so `<base href="...">` resolution and direct inspection stay intact.
2. **Same-origin bridge over precompiled Marp Bespoke and static fallback decks (extends ADR-0003)**:
   - PolyMD stays Python-only with zero runtime Marp compilation. Both `slides_viewer.html` and `slides_presenter.html` load `/static/js/slide-presenter-state.js` (pure UMD state/key-action module testable with `node --test`) and the shared `/static/js/slide-presenter-bridge.js` (Marp/static iframe adapter, `.bespoke-marp-note` extraction, dynamic aspect-ratio handling, sender ID helper, and capture-phase `keydown` listener calling `preventDefault`/`stopPropagation`/`stopImmediatePropagation` so Marp Bespoke shortcuts never collide).
   - The bridge detects both real Marp CLI Bespoke decks (`svg[data-marpit-svg]`, `.bespoke-marp-*`, including `.bespoke-marp-note` speaker notes) and plain static `<section class="slide">` / `<section>` fallback decks, providing unified navigation, forwarded keyboard shortcuts across iframe focus, a slide jump/overview popover, native Fullscreen (`F`), and an auto-hiding floating HUD with extension slots (`data-presenter-tools`, `data-presenter-canvas`) for client-only classroom overlays.
3. **Dual-screen Presenter Window via course+session-scoped `BroadcastChannel`**:
   - `GET /c/{slug}/slides/{session_id}/presenter` shares the exact same `_build_presenter_context` authorization boundary (`303` login redirect on `password` **Courses**, `403` for `student`/`demo`/anonymous, drip-lock indicator for managers).
   - It synchronizes slide index, blackout/whiteout curtain state, and elapsed timer state bidirectionally with the main **Slide Presenter** stage (`P` shortcut / HUD button) over a same-origin `BroadcastChannel` named `polymd:slides:<slug>:<session>`, carrying zero server state, zero `localStorage`, and zero mirrored annotation canvas.

## Considered Options

- **Gating `/raw` behind `can_manage_course`**: Rejected because students still need unlocked inline slide previews inside the **Session** `Slides` tab.
- **Allowing `demo` users into the Slide Presenter**: Rejected because `demo` is a read-only reviewer role (`can_bypass_drip=True`, `can_manage_course=False`), whereas **Slide Presenter** and its upcoming classroom tools belong exclusively to instructors.
- **Replacing Marp with a custom HTML slide compiler or server-side Node.js runtime**: Rejected to preserve [ADR-0003](0003-precompiled-marp-slides-with-ci-workflows.md) lightweight Python-only containers and author portability.

## Consequences

- **Positive**: Instructors gain a distraction-free, keyboard-driven **Slide Presenter** with clean extension seams for client-only classroom overlays and dual-screen notes while keeping container images small and offline-first. Students see a polished `16:9` preview with zero broken or privileged presenter controls.
- **Negative**: Because the deck stays inside a same-origin `<iframe>`, slide decks containing custom `<base>` tags or scripts that bypass Bespoke hash navigation may need graceful fallback handling; the static `<section>` adapter and uncompiled `.md`-only fallback ensure degraded states never return `500`.
