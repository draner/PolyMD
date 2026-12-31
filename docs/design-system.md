# Swiss Academic Studio Design System

Canonical design specification for PolyMD's offline-first web interface. Recorded architecturally in [ADR-0011](adr/0011-swiss-academic-studio-design-system.md) and enforced automatically by `tests/test_design_system.py`.

---

## 1. Principles

- **Offline-first**: Zero external CDNs, zero runtime Google Fonts, zero Node.js frontend build pipeline.
- **Swiss hairline precision**: Calm editorial hierarchy driven by `1px solid var(--border)` hairlines, generous whitespace, and clear typographic scale over heavy drop shadows.
- **Pure layered CSS**: All views load modular stylesheets using CSS cascade layers (`@layer tokens, base, layout, components, prose, admin;`) with zero hardcoded hex colors outside `tokens.css`. Legacy monolithic CSS, vendored Tailwind CSS, and unused Alpine.js have been removed.
- **WCAG 2.1/2.2 AA baseline**: Every text/surface token pair passes `>= 4.5:1` contrast in both light and dark modes (verified directly from `src/polymd/web/static/css/tokens.css`).

---

## 2. Offline Variable Typography

All fonts are vendored as genuine OFL-1.1 variable WOFF2 files (Latin + Latin-ext, normal + italic) under `src/polymd/web/static/fonts/` with accompanying licenses (`OFL-newsreader.txt`, `OFL-inter.txt`, `OFL-jetbrains-mono.txt`) and declared with `font-display: swap` in `src/polymd/web/static/css/fonts.css`.

| Token | Family | Package / License | Weight Range | Usage |
|---|---|---|---|---|
| `--font-serif` | `Newsreader` | `@fontsource-variable/newsreader@6.0.3` (OFL-1.1) | `200 800` | Editorial headings (`editorial` / `serif` presets) |
| `--font-sans` | `Inter` | `@fontsource-variable/inter@6.0.2` (OFL-1.1) | `100 900` | UI chrome, navigation, body prose |
| `--font-mono` | `JetBrains Mono` | `@fontsource-variable/jetbrains-mono@6.0.2` (OFL-1.1) | `100 800` | Code, course codes, badges, tabular metrics |

### Type Scale

| Token | Value | Usage |
|---|---|---|
| `--text-xs` | `0.75rem` (12px) | Badges, metadata, code headers (minimum floor) |
| `--text-sm` | `0.875rem` (14px) | Secondary UI, buttons, nav links, tables |
| `--text-base` | `1rem` (16px) | Body prose & form inputs (prevents iOS auto-zoom) |
| `--text-lg` | `1.125rem` (18px) | Subtitles, card prompts |
| `--text-xl` | `1.25rem` (20px) | Card titles, prose `h3` |
| `--text-2xl` | `1.5rem` (24px) | Auth/error titles, prose `h2` |
| `--text-3xl` | `clamp(1.625rem, 2.6vw, 2rem)` | Course & session headings, KPI values |
| `--text-4xl` | `clamp(2rem, 3.6vw, 2.75rem)` | Catalog display heading |

Apply `font-variant-numeric: tabular-nums` on counters, KPI values, scores, timers, and data tables.

---

## 3. Verified Semantic Color Tokens (`tokens.css`)

### Light Mode (`:root`)

| Role | Token | Value | Contrast vs Surface |
|---|---|---|---|
| Page background | `--bg-page` | `#fbfaf8` | — |
| Card surface | `--bg-card` | `#ffffff` | — |
| Subtle surface | `--bg-subtle` | `#f7f5f0` | — |
| Secondary paper | `--bg-paper-2` | `#f1eee7` | — |
| Hover surface | `--bg-hover` | `#ebe7de` | — |
| Primary ink | `--ink` | `#1c1917` | `16.77:1` on `--bg-page`, `17.49:1` on `--bg-card` |
| Body ink | `--ink-body` | `#3f3a36` | `10.77:1` on `--bg-page`, `11.23:1` on `--bg-card` |
| Muted ink | `--ink-muted` | `#57534e` | `7.31:1` on `--bg-page`, `7.63:1` on `--bg-card` |
| Soft ink | `--ink-soft` | `#645f59` | `6.06:1` on `--bg-page`, `5.45:1` on `--bg-paper-2` |
| Faint ink (accessible text) | `--ink-faint` | `#69635d` | `5.68:1` on `--bg-page`, `5.11:1` on `--bg-paper-2` |
| Default accent | `--accent` | `#1e3a8a` | `9.93:1` on `--bg-page`, `10.36:1` on `--bg-card` |
| Success | `--green` / `--green-bg` | `#2d5a3f` / `#f2f7f4` | `7.33:1` |
| Warning (ochre) | `--ochre` / `--ochre-bg` | `#854d0e` / `#f6f0e4` | `6.04:1` |
| Warning (amber text) | `--amber-text` / `--amber-bg` | `#92400e` / `#fefce8` | `6.85:1` |
| Info | `--info` / `--info-bg` | `#1e40af` / `#eff6ff` | `8.01:1` |
| Danger / Solution | `--crimson` / `--crimson-bg` | `#991b1b` / `#fdf2f8` | `7.61:1` |
| Topbar | `--topbar-ink` / `--topbar-bg` | `#f8fafc` / `#0f172a` | `17.06:1` |
| Code blocks | `--code-ink` / `--code-bg` | `#f4f4f5` / `#18181b` | `16.12:1` |

### Dark Mode (`[data-theme="dark"]`)

| Role | Token | Value | Contrast vs Surface |
|---|---|---|---|
| Page background | `--bg-page` | `#141311` | — |
| Card surface | `--bg-card` | `#1c1b18` | — |
| Subtle surface | `--bg-subtle` | `#21201c` | — |
| Secondary paper | `--bg-paper-2` | `#24221e` | — |
| Hover surface | `--bg-hover` | `#292722` | — |
| Primary ink | `--ink` | `#f5f3ef` | `16.75:1` on `--bg-page`, `15.54:1` on `--bg-card` |
| Body ink | `--ink-body` | `#e2ddd4` | `13.73:1` on `--bg-page`, `12.73:1` on `--bg-card` |
| Muted ink | `--ink-muted` | `#c9c3b8` | `10.59:1` on `--bg-page`, `9.83:1` on `--bg-card` |
| Soft ink | `--ink-soft` | `#b8b2a8` | `8.82:1` on `--bg-page`, `7.54:1` on `--bg-paper-2` |
| Faint ink (accessible text) | `--ink-faint` | `#9c968b` | `6.32:1` on `--bg-page`, `5.08:1` on `--bg-hover` |
| Default dark accent | `--accent-dark` | `#93c5fd` | `10.30:1` on `--bg-page`, `9.55:1` on `--bg-card` |
| Success | `--green` | `#6ee7b7` | `9.17:1` on composited `--green-bg` |
| Warning (ochre) | `--ochre` | `#fcd34d` | `10.19:1` on composited `--ochre-bg` |
| Warning (amber text) | `--amber-text` | `#fbbf24` | `8.91:1` on composited `--amber-bg` |
| Info | `--info` | `#93c5fd` | `8.26:1` on composited `--info-bg` |
| Danger / Solution | `--crimson` | `#fda4af` | `8.36:1` on composited `--crimson-bg` |
| Topbar | `--topbar-ink` / `--topbar-bg` | `#f5f3ef` / `#090b10` | `17.76:1` |
| Code blocks | `--code-ink` / `--code-bg` | `#f4f4f5` / `#0f0f11` | `17.42:1` |

---

## 4. Spacing, Radii, Elevation, Z-Index, Motion & Target Sizes

- **4/8px Spacing Scale**: `--space-0` (`0`), `--space-1` (`4px`), `--space-2` (`8px`), `--space-3` (`12px`), `--space-4` (`16px`), `--space-5` (`20px`), `--space-6` (`24px`), `--space-8` (`32px`), `--space-10` (`40px`), `--space-12` (`48px`), `--space-16` (`64px`).
- **Radii**: `--radius-xs` (`4px`), `--radius-sm` (`6px`), `--radius-md` (`10px`), `--radius-lg` (`14px`), `--radius-pill` (`9999px`).
- **Elevation**: `--shadow-none`, `--shadow-xs`, `--shadow-sm`, `--shadow-lg` (tuned separately for light and dark).
- **Z-Index Scale**: `--z-base` (`0`), `--z-sticky` (`20`), `--z-topbar` (`40`), `--z-sidebar` (`50`), `--z-backdrop` (`90`), `--z-modal` (`100`), `--z-toast` (`120`).
- **Motion Curves**: `--ease-out: cubic-bezier(0.16, 1, 0.3, 1)`, `--ease-in: cubic-bezier(0.4, 0, 1, 1)`, durations `--dur-fast: 120ms`, `--dur-base: 180ms`, `--dur-enter: 240ms`, `--dur-exit: 150ms`. Under `@media (prefers-reduced-motion: reduce)`, durations collapse to `0.01ms` and smooth scrolling is disabled.
- **Interactive Target Sizes**: Minimum `36px` (`--target-desktop: 2.25rem`) on fine pointers and `44×44px` (`--target-touch: 2.75rem`) under `@media (pointer: coarse)`. All interactive controls apply `touch-action: manipulation`.
- **Focus Not Obscured (WCAG 2.2 AA)**: Global `html { scroll-padding-top: calc(var(--topbar-height) + var(--space-5)); }` plus heading `scroll-margin-top` offsets ensure keyboard focus is never hidden behind the sticky `56px` (`3.5rem`) topbar.

---

## 5. Component Accessibility Contracts

| Component | Semantics & Keyboard | Live / State Contract |
|---|---|---|
| **Single Compact Topbar (`.sas-topbar`)** | Sticky `56px` `<header>`, full-width bar, brand link, course switcher dropdown (shows the active course code), breadcrumb slot (shown from `1536px`), search slot, role badge, theme toggle, account action | Skip-link targets `#main-content` (`tabindex="-1"`) |
| **Course Switcher Dropdown (`[data-course-switcher]`)** | Button toggles `#sas-course-switcher-menu`; `ArrowDown`/`ArrowUp`/`Home`/`End` navigate; `Escape` closes and returns focus to trigger | `aria-expanded="true\|false"`, `aria-controls`, `aria-current="true"` on active course |
| **Course Card (`.sas-card-interactive`)** | Accessible full-card stretched link (`.sas-card-stretched-link::after`) with inset `:focus-visible` outline | Access Mode conveyed via icon + text label (never color alone) |
| **Catalog Filter (`[data-catalog-filter]`)** | Rendered automatically when `>= 4` listed Courses exist; accent-folded multi-token client filter | Live count region (`aria-live="polite" aria-atomic="true"`) updates full phrase |
| **Login Form (`[data-login-form]`)** | Visible `<label for>`, `autocomplete="current-password"`, unrestricted pasting, show/hide password toggle (`[data-password-toggle]`) | Validation errors render in `role="alert"` bound via `aria-describedby` + `aria-invalid="true"`; busy state sets `aria-busy="true"` |
| **Interactive Quiz (`[data-quiz-form]`, `quiz-engine.js`)** | Sticky `role="progressbar"` with `tabular-nums`, remembered student name (`localStorage`, editable, paste enabled), `sessionStorage` draft autosave keyed by `(course_slug, quiz_id)`, `beforeunload` dirty guard, focusable top error summary (`role="alert"`, `tabindex="-1"`, jump links), single-attempt confirmation modal (`role="dialog"`, `aria-modal="true"`, Tab trap, `Escape`, focus restore) | Inline errors bound via `aria-describedby` + `aria-invalid="true"` (preserving input); post-submit score summary card + inline per-question status badge, expected answer, and explanation (zero answer leakage pre-submit); degrades safely when `ui-feedback.js` is absent |
| **Course Sidebar / Mobile Drawer (`[data-course-shell]`, `course-shell.js`)** | Desktop `<aside>` rail with collapse toggle (`aria-expanded`, `aria-controls="sas-course-sidebar"`, persisted in `localStorage["polymd-sidebar-collapsed"]` defaulting to `layout.sidebar_collapsed`); below `1024px`, slide-over drawer with backdrop, body scroll lock, Tab focus trap, `Escape` close, and focus restore to trigger | `aria-current="page"` on active route; open/locked Session state conveyed with icon + screen-reader text (`data-sidebar-session-state`), synced live on Course Admin Drip updates |
| **Course Search Palette (`[data-course-search-modal]`, `course-search.js`)** | Trigger opens focus-trapped modal (`Ctrl+K` / `Cmd+K`); combobox input (`role="combobox"`, `aria-autocomplete="list"`, `aria-controls`, accurate `aria-expanded`) drives `role="listbox"` with `aria-labelledby` on each `role="group"`; `ArrowDown`/`ArrowUp`/`Home`/`End` navigate, `Enter` opens, `Escape` closes and restores focus | Polite `role="status"` (`aria-live="polite" aria-atomic="true"`) announces loading, result counts, empty state, and errors; strict Drip gating and localized `Esc` / `Échap` keycaps |
| **Resources Explorer (`[data-resources-explorer]`, `resources-explorer.js`)** | Pill `role="tablist"` with roving `tabindex` (`ArrowLeft`/`ArrowRight`/`Home`/`End`); `5/7` master-detail Collection split with mobile **Back to list** button returning focus to active item; Resource `page` respects `layout.content_width`; Mermaid rendered with `securityLevel: "strict"` and theme `MutationObserver` | URL `?tab=...&item=...` synced via History API (including `replaceState` fallback when filtering changes active item); polite live item count and highlight match badge |
| **Assessments & Cohort Reports (`[data-assessments-root]`, `assessments-ui.js`)** | Pill `role="tablist"` deep-linked via `?view=...&team=...`; single sortable leaderboard (`th[aria-sort]`, `<button>` sort triggers); team detail view with Back to overview, team `<select>`, and Previous/Next team controls | Polite `role="status"` announces sorted column and direction; progress bars carry accessible labels and `aria-valuenow`/`aria-valuemax` |
| **Course Admin (`[data-course-admin]`, `admin-course.js`)** | Three URL-synced `role="tablist"` sections (`drip`, `analytics`, `sync`) plus analytics sub-tabs; semantic quiz picker `<button>` elements; sortable Gradebook headers preserve keyboard focus on the activated button; focus-trapped single-submission deletion modal filters hidden nodes | Polite `role="status"` announces Gradebook sort column and direction; Drip toggles update matrix pills, KPIs, and left Course sidebar links; two-tier feedback uses localized `data-label-dismiss` |
| **Two-Tier Feedback (`ui-feedback.js`)** | Tier 1: auto-dismissing bottom-right toasts (4s, non-focus-stealing); Tier 2: persistent dismissible alerts; dismiss button `aria-label` reads localized `data-label-dismiss` from `#sas-toast-region` / `#sas-alert-region` | Toasts use `aria-live="polite"` + `role="status"`; errors use `role="alert"` |
| **Python Notebook Workbench (`notebook-workbench.js`, `partials/notebook.html`)** | Sticky toolbar (`.sas-notebook-toolbar`, `scroll-margin-top` offsets on notebook headings and cells so anchors/focus clear it) with *Clear outputs* (`data-notebook-clear-outputs`), widened notebook container (`--notebook-container-max`, collapsible TOC below `1600px`), conditionally loaded CodeMirror 6 Python editors (`Escape` focus exit per WCAG 2.1.2, `Shift+Enter` run), protected `editable: false` / `deletable: false` lock indicators, `>= 36px` desktop / `>= 44px` touch toolbar controls, native `<dialog>` reset confirmation | Polite `aria-live="polite"` runtime/output announcements; non-destructive Git sync-conflict banner (**Export my draft (`.ipynb`)** / **Load new version**); read-only fallback in `disabled` mode |
| **Icons (Lucide)** | Decorative beside text: `aria-hidden="true"`; icon-only buttons carry localized `aria-label` | Consistent stroke width, `flex-shrink: 0` |
