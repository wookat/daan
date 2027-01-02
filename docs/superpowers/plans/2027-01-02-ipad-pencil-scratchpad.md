# iPad / 平板手写笔草稿本升级 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade 答岸's H5 scratchpad (`q-scratchpad`) to full iPad Apple Pencil & tablet stylus quality with pen-vs-touch separation, palm rejection, wake-on-pen, dual-anchor scroll tracking (question card + sticky material card), per-point pressure/velocity ink, highlighter, and stroke eraser across both `practice.vue` and `exam.vue`.

**Architecture:** Extract two zero-dependency pure modules — `scratchpad-input.js` (input classification, Safari `stylus` / Chromium `pen` scroll lock, UI exclusion, pre-mount wake handoff) and `scratchpad-ink.js` (`getCoalescedEvents`, EMA pressure + velocity ribbon outline, highlighter tilt width, dual-anchor coordinate transform & stroke hit-test) — extend `scratchpad.js` (unified batch-undo store & dual-anchor/highlighter/outline renderer while keeping all existing exports backward-compatible), then wire into `q-scratchpad.vue`, `practice.vue`, and `exam.vue`.

**Tech Stack:** Vue 3 (`uni-app` H5, `#ifdef H5`), HTML5 2D Canvas (viewport-sized + offscreen backing cache), W3C Pointer Events + iPadOS Safari `Touch.touchType`, Vitest 4, ESLint, `tools/design-tokens/lint-pages.mjs --strict`.

**Spec:** `docs/superpowers/specs/2027-01-02-ipad-pencil-scratchpad-design.md`

## Global Constraints

- Zero third-party drawing libraries; all geometry/ink/input logic in zero-dependency pure ESM under `frontend-uni/src/utils/`.
- Viewport-sized `<canvas>` only (`window.innerWidth × window.innerHeight × min(dpr, 3)`); NEVER size canvas to document `scrollHeight`.
- Backward-compatible `scratchpad.js` exports (`SCRATCH_COLORS`, `SCRATCH_WIDTHS`, `ERASER_WIDTH`, `resolveInkColor`, `createScratchStore`, `loadPersistedScratch`, `savePersistedScratch`, `clearPersistedScratch`, `renderStroke`, `renderAllStrokes`, `pressureWidth`) and legacy v1 persisted strokes (without `space`/`anchor`/`id`).
- Design tokens strict gate (`npm run lint` / `lint-pages.mjs --strict`): zero bare `#hex` / `rgb()` / `rgba()`, zero bare motion durations/easings, `font-weight <= 600`, `/* kg-allow */` on floating `box-shadow`, every static `<l-icon name="...">` present in `frontend-uni/src/components/l-icon/paths.js`.
- Existing source-lock tests MUST remain green untouched: `tests/scratchpad-and-sso.test.js` (`穿透答题`, `background: transparent`, `if (this.scratchOpen) return;`), `tests/swipe-nav.test.js`, `tests/perf-and-ui-fixes.test.js` (`scratchEverOpen`), `tests/shortcuts.test.js`, `tests/r564-resume-sheet.test.js`, `tests/icon-paths-coverage.test.js`.
- Commit ONLY files belonging to this feature; leave unrelated dirty working-tree files untouched.

## Review Focus

1. **Palm/finger touch during active Apple Pencil stroke**: a `touch` `pointerdown`/`touchstart` landing while a `pen` stroke is in progress MUST NOT steal `_activePointerId`, draw a mark, or leave `_activePenDown` stuck after `pointercancel` (pinned in Task 1).
2. **Stylus tapping excluded UI chrome or open overlays**: tapping `.qsp-bar`, `.kg-abar`, `.topbar`, `.side-ai-card`, `.acard-grid`, `button`, or anywhere while `blocked=true` with `pointerType='pen'` MUST NOT wake scratchpad, call `preventDefault()`, or ink (pinned in Task 1 & Task 3).
3. **Legacy v1 `sessionStorage` strokes mixed with new dual-anchor strokes**: persisted strokes lacking `id`/`space`/`anchor` MUST render in viewport space alongside new `main`/`aside` strokes, remain erasable by stroke-eraser, and restore cleanly on Undo (pinned in Task 2).
4. **Multi-stroke drag erase atomic undo & eraser-stroke immunity**: dragging stroke-eraser across 3 strokes in one swipe MUST restore all 3 in original z-order with a single `undo()`, and `hitTestStroke` MUST ignore `tool: 'eraser'` strokes (pinned in Task 2).
5. **Pre-mount wake-on-pen handoff & mid-stroke abort**: on `practice.vue` before `scratchEverOpen`, a fast pen stroke whose `pointerup` fires before `$nextTick` mount MUST still commit its buffered points via `adoptWakeStroke`, and switching questions or triggering `pointercancel` mid-stroke MUST reset active pen guard state so finger scrolling never locks up (pinned in Task 3 & Task 4).

---

### Task 1: Input Classification, Cross-Platform Scroll Lock & Pre-Mount Wake Helper

**Files:**
- Create: `frontend-uni/src/utils/scratchpad-input.js`
- Create: `frontend-uni/tests/scratchpad-pencil.test.js`

**Interfaces:**
- Consumes: none (pure DOM-optional JS; accepts optional `storage` / `win` / `target` handles for Vitest).
- Produces (named exports from `frontend-uni/src/utils/scratchpad-input.js`):
  - `SCRATCH_PREF_KEYS`: `{ seenPen: 'kgScratchSeenPen', inputMode: 'kgScratchInputMode', wakePen: 'kgScratchWakePen' }`
  - `EXCLUDED_TARGET_SELECTOR`: string matching `.qsp-bar, .qsp-badge, .kg-abar, .kg-sheet, .wd-popup, .wd-overlay, .mask, uni-modal, uni-actionsheet, [role="dialog"], .topbar, uni-page-head, .modechips, .side-ai-card, .sai-sel-pill, .acard-grid, .autonext-row, input, textarea, select, button, a, .kg-btn, .kg-sw`
  - `isExcludedTarget(target) -> boolean`
  - `isTailEraserEvent(e) -> boolean` (true when `e.pointerType === 'pen'` and `(e.button === 5 || ((e.buttons || 0) & 32) !== 0)`)
  - `hasStylusTouch(touchEvent) -> boolean` (true if any entry in `touches` or `changedTouches` has `touchType === 'stylus'`)
  - `resolveInitialInputMode({ seenPen, savedMode }) -> 'pen' | 'all'`
  - `shouldAcceptPointerDown({ pointerType, button, buttons, target, open, passthrough, inputMode, wakeOnPen, blocked }) -> { accept: boolean, wake: boolean, tempEraser: boolean }`
  - `shouldPreventTouchScroll({ touches, changedTouches, target, open, passthrough, inputMode, wakeOnPen, blocked, activePenDown }) -> boolean`
  - `readScratchPrefs(storage) -> { seenPen: boolean, savedMode: '' | 'pen' | 'all', wakeOnPen: boolean }`
  - `writeScratchPref(storage, key, value) -> void`
  - `installWakeOnPen({ win, isBlocked, isWakeEnabled, onWakeStroke }) -> () => void` (buffers `downEvent`, `moves`, `finished`, `cancelled`, `anchorTarget` until `onWakeStroke(buf)` runs; resets `_activePenDown` on `pointerup`/`pointercancel`)

- [ ] **Step 1: Write failing tests for input classification, Safari/Chromium touch lock, UI exclusions, palm rejection & `installWakeOnPen` handoff**

Add `describe('scratchpad-input.js: 笔手分流、防误触与提笔即写', ...)` to `frontend-uni/tests/scratchpad-pencil.test.js` asserting:
- `resolveInitialInputMode`: saved `'pen'`/`'all'` wins; otherwise `seenPen: true -> 'pen'`, `false -> 'all'`.
- `shouldAcceptPointerDown`:
  - `inputMode='pen'`, `open=true`, `passthrough=false`: `'pen'` -> `{ accept: true, wake: false, tempEraser: false }`; `'touch'` and `'mouse'` -> `{ accept: false, wake: false, tempEraser: false }`.
  - `open=false`, `wakeOnPen=true`, `blocked=false`: `'pen'` on `.kg-q` -> `{ accept: true, wake: true, tempEraser: false }`; `'touch'` -> `accept: false`; `'pen'` when `wakeOnPen=false` or `blocked=true` -> `accept: false`.
  - `isTailEraserEvent`: `'pen'` with `button=5` or `buttons=32` -> `tempEraser: true` (and `accept: true` despite `button=5`).
  - `isExcludedTarget`: targets whose `.closest(EXCLUDED_TARGET_SELECTOR)` matches `.qsp-bar`, `.kg-abar`, `.side-ai-card`, `.acard-grid`, `button`, `.wd-popup` return `accept: false, wake: false`.
- `shouldPreventTouchScroll`:
  - iPadOS Safari: `changedTouches: [{ touchType: 'stylus' }]` on `.kg-q` -> `true`; `touches: [{ touchType: 'direct' }]` in `'pen'` mode with `activePenDown=false` -> `false` (finger scroll unblocked!).
  - Chromium Android: `touches: [{ touchType: undefined }]` with `activePenDown=true` -> `true`; with `activePenDown=false` -> `false`.
  - Excluded target or `blocked=true` or `passthrough=true` -> always `false` (even for `stylus`).
- `installWakeOnPen`:
  - Dispatches `pointerdown(pen)` + `pointermove(pen)` + stray palm `pointerdown(touch)` + `pointerup(pen)` on a mock `win` EventTarget: verifies `onWakeStroke` fires once on `pointerdown`, buffered stroke contains pen points only (palm touch ignored), `buf.finished === true` if `pointerup` happened before adoption, `touchstart(direct)` does NOT call `preventDefault()` while `touchstart(stylus)` DOES, and `pointercancel` clears `activePenDown` so subsequent `touchstart` is never blocked.

- [ ] **Step 2: Run test to verify it fails (RED)**

Run: `Set-Location frontend-uni; npx vitest run tests/scratchpad-pencil.test.js`
Expected: FAIL (`Cannot find module '../src/utils/scratchpad-input.js'`).

- [ ] **Step 3: Implement `frontend-uni/src/utils/scratchpad-input.js`**

Implement all exported symbols cleanly per Interfaces above. In `installWakeOnPen`, attach capture-phase `pointerdown`, `pointermove`, `pointerup`, `pointercancel`, `touchstart`, `touchmove` on `win`, track `activePenDown` + `activePointerId` + `buf`, ignore non-matching `pointerId`s (palm rejection), and remove all 6 listeners in the returned teardown function.

- [ ] **Step 4: Run test to verify it passes (GREEN)**

Run: `Set-Location frontend-uni; npx vitest run tests/scratchpad-pencil.test.js`
Expected: PASS (all Task 1 tests green).

- [ ] **Step 5: Commit**

```powershell
git add frontend-uni/src/utils/scratchpad-input.js frontend-uni/tests/scratchpad-pencil.test.js
git commit -m "feat(scratchpad): add pen/touch input classifier, scroll lock, and wake-on-pen helper"
```

---

### Task 2: High-Rate Ink Geometry, Dual-Anchor Transforms, Highlighter & Batch-Undo Store

**Files:**
- Create: `frontend-uni/src/utils/scratchpad-ink.js`
- Modify: `frontend-uni/src/utils/scratchpad.js`
- Modify: `frontend-uni/tests/scratchpad-pencil.test.js`

**Interfaces:**
- Consumes: `resolveInkColor`, `SCRATCH_WIDTHS`, `ERASER_WIDTH` from `scratchpad.js` (or `scratchpad.js` imports from `scratchpad-ink.js` — keep DAG acyclic: **`scratchpad-ink.js` is leaf with zero imports**, and `scratchpad.js` imports from `scratchpad-ink.js`!).
- Produces (named exports from `frontend-uni/src/utils/scratchpad-ink.js`):
  - `HIGHLIGHTER_WIDTHS`: `{ thin: 14, thick: 22 }`
  - `HIGHLIGHTER_COLORS`: `['warn', 'brand', 'bad']`
  - `HIGHLIGHTER_ALPHA`: `{ light: 0.28, dark: 0.24 }`
  - `extractCoalescedEvents(e) -> Array`
  - `smoothPressure(prevP, rawP, alpha = 0.35) -> number`
  - `computePointRadius(baseWidth, pt, prevPt, pointerType, isLast) -> number`
  - `highlighterWidth(baseWidth, tiltX, tiltY, pointerType) -> number`
  - `buildStrokeOutline(points, baseWidth, pointerType) -> { left: Array<{x,y}>, right: Array<{x,y}>, radii: number[] }`
  - `pointToSegmentDist(px, py, ax, ay, bx, by) -> number`
  - `resolveMainAnchorOrigin(el, win) -> { originX: number, originY: number, clipRect: null }` (walks `offsetParent` chain minus `win.scrollX/scrollY`, ignoring CSS transforms)
  - `resolveAsideAnchorOrigin(el) -> { originX: number, originY: number, clipRect: { x, y, w, h } } | null` (`rect.left - scrollLeft`, `rect.top - scrollTop`, plus visible `clipRect`)
  - `toAnchorPoint(clientX, clientY, anchorKey, anchors) -> { x: number, y: number }`
  - `hitTestStroke(stroke, ptViewport, radius, anchors) -> boolean` (returns `false` for `stroke.tool === 'eraser'`; converts `ptViewport` using `stroke.space === 'anchor'` & `stroke.anchor || 'main'`, AABB reject + `pointToSegmentDist <= radius + width/2`)
- Produces (extended exports from `frontend-uni/src/utils/scratchpad.js`, preserving all existing exports):
  - `createScratchStore(maxQuestions = 80, maxStrokes = 120)` gains `eraseStrokes(raw, ids) -> number` (removes strokes matching `ids` in one atomic batch, records undo entry so one `undo(raw)` restores them in original indices) and keeps `getStrokes / hasStrokes / canUndo / pushStroke / undo / clear / resetAll / keysWithStrokes / exportStrokes / importStrokes` 100% compatible.
  - `renderStroke(ctx, stroke, palette, opts = {})` & `renderAllStrokes(ctx, width, height, strokes, palette, opts = {})` accept `opts = { anchors, isDark }`, support `anchor: 'main' | 'aside'` with `clipRect`, legacy viewport strokes (no `space`), unified-alpha `highlighter`, variable-width `pen` outline (when `pointerType === 'pen' && points.length >= 2 && typeof ctx.closePath === 'function'`), and `destination-out` pixel `eraser`.

- [ ] **Step 1: Write failing tests for ink geometry, dual-anchor math, highlighter, batch stroke-erase undo & legacy stroke compatibility**

Append `describe('scratchpad-ink.js & scratchpad.js: 压感轮廓、荧光笔、双锚点与整笔撤销', ...)` to `frontend-uni/tests/scratchpad-pencil.test.js` asserting:
- `extractCoalescedEvents` returns coalesced list when present and falls back to `[e]` when missing or empty.
- `computePointRadius` scales up with higher pen pressure and narrows slightly at high velocity; `highlighterWidth` widens for `tilt > 25°` capped at `1.35×`.
- `buildStrokeOutline` returns symmetric `left`/`right` arrays matching point count with distinct widths for light-start → heavy-mid → light-end pen stroke.
- `resolveMainAnchorOrigin` uses `offsetLeft/offsetTop` chain minus scroll (ignoring CSS transform), and `resolveAsideAnchorOrigin` subtracts `el.scrollLeft/scrollTop` and returns `clipRect`.
- `hitTestStroke`:
  - Hits a `'main'` anchored stroke using viewport coordinates translated via `anchors.main`.
  - Hits an `'aside'` anchored stroke accounting for `.side-mat-body` internal `scrollTop`, and rejects points outside `anchors.aside.clipRect`.
  - Hits legacy viewport stroke (no `space`/`id`).
  - Always returns `false` for `tool: 'eraser'` strokes.
- `createScratchStore.eraseStrokes`:
  - Erasing 3 of 4 strokes in one call removes all 3; **one single `undo()`** restores all 3 in their original z-order (`[s1, s2, s3, s4]`).
  - Works on legacy strokes without `.id` (auto-assigned on `importStrokes`/`pushStroke`).
- `renderAllStrokes`:
  - Renders `highlighter` stroke with `globalAlpha = 0.28` (light) / `0.24` (dark) in ONE `stroke()` call (no per-segment double-darkening).
  - Applies `translate(originX, originY)` for `space: 'anchor'` strokes, `rect + clip` for `anchor: 'aside'`, and `(0, 0)` for legacy strokes.
  - Draws `pen` variable-width outline via `fill()` when `pointerType === 'pen'` and `points.length >= 2` and `ctx.closePath` exists.

- [ ] **Step 2: Run tests to verify failure (RED)**

Run: `Set-Location frontend-uni; npx vitest run tests/scratchpad-pencil.test.js`
Expected: FAIL (`Cannot find module '../src/utils/scratchpad-ink.js'`).

- [ ] **Step 3: Implement `frontend-uni/src/utils/scratchpad-ink.js` and upgrade `frontend-uni/src/utils/scratchpad.js`**

Write `scratchpad-ink.js` with clean pure functions. Update `scratchpad.js` to import from `scratchpad-ink.js`, add `warn: '#d97706'` to `DEFAULT_PALETTE`, upgrade `createScratchStore` with unified `undoStack` (`push` / `clear` / `eraseBatch`), auto-ensure stable `id` on stored strokes, and upgrade `renderStroke` / `renderAllStrokes`.

- [ ] **Step 4: Run both new and legacy scratchpad tests (GREEN)**

Run: `Set-Location frontend-uni; npx vitest run tests/scratchpad-pencil.test.js tests/scratchpad-and-sso.test.js`
Expected: PASS (both test suites 100% green).

- [ ] **Step 5: Commit**

```powershell
git add frontend-uni/src/utils/scratchpad-ink.js frontend-uni/src/utils/scratchpad.js frontend-uni/tests/scratchpad-pencil.test.js
git commit -m "feat(scratchpad): add variable-width ink engine, highlighter, dual anchors, and batch stroke-erase undo"
```

---

### Task 3: Upgrade `q-scratchpad.vue` & Add Lucide `highlighter` Icon

**Files:**
- Modify: `frontend-uni/src/components/l-icon/paths.js`
- Modify: `frontend-uni/src/components/q-scratchpad/q-scratchpad.vue`
- Modify: `frontend-uni/tests/scratchpad-pencil.test.js`

**Interfaces:**
- Consumes: all exports from `scratchpad.js`, `scratchpad-ink.js`, `scratchpad-input.js`; `<l-icon name="highlighter" />`.
- Produces (`q-scratchpad.vue` component API):
  - Props (all backward-compatible):
    - `modelValue: Boolean`
    - `questionKey: [String, Number]`
    - `storageKey: String` (`'kgScratchpad'`)
    - `blocked: { type: Boolean, default: false }` (pauses wake-on-pen & window capture when any modal/sheet is open)
    - `anchorSelector: { type: String, default: '.kg-q' }`
    - `asideAnchorSelector: { type: String, default: '.side-mat-body, .side-mat' }`
  - Exposed method:
    - `adoptWakeStroke(buf)` — called by `practice.vue` after deferred mount to commit/continue a pre-mount wake-on-pen stroke without losing point 0.
    - Existing exposed methods preserved: `hasStrokesFor(key)`, `resetAll()`.
  - Emits: `update:modelValue`, `stroke-change`.

- [ ] **Step 1: Write failing tests for `q-scratchpad.vue` & `highlighter` icon contracts**

Append `describe('q-scratchpad.vue: 双层缓存、荧光笔、整笔擦、提笔即写与无泄漏清理', ...)` to `frontend-uni/tests/scratchpad-pencil.test.js` asserting:
- `l-icon/paths.js` exports `"highlighter"`.
- `q-scratchpad.vue` defines props `blocked`, `anchorSelector`, `asideAnchorSelector` and method `adoptWakeStroke`.
- `q-scratchpad.vue` integrates `shouldAcceptPointerDown`, `shouldPreventTouchScroll`, `extractCoalescedEvents`, `hitTestStroke`, `_backingCanvas`, capture-phase `scroll` listener, `requestAnimationFrame` coalesced redraw, hover ring preview, tail eraser revert, `仅笔` toggle, `整笔` / `局部` eraser toggle, `提笔即写` badge toggle, and still contains `穿透答题` and `background: transparent`.
- Mid-stroke abort contract: `finishPointer()` and `questionKey` watcher reset `_activePenDown = false` and `_tempEraser = false` so a cancelled stroke or question switch never leaves finger scroll locked.

- [ ] **Step 2: Run test to verify failure (RED)**

Run: `Set-Location frontend-uni; npx vitest run tests/scratchpad-pencil.test.js`
Expected: FAIL on missing `highlighter` icon and `q-scratchpad.vue` assertions.

- [ ] **Step 3: Add `"highlighter"` to `paths.js` and implement upgraded `q-scratchpad.vue`**

- Add Lucide v0.525.0 `"highlighter"` SVG path to `frontend-uni/src/components/l-icon/paths.js`.
- Upgrade `frontend-uni/src/components/q-scratchpad/q-scratchpad.vue`:
  - Keep lightweight `window` capture wake/pen listeners bound on H5 `mounted()` (and torn down cleanly in `beforeUnmount()`); allocate DOM `<canvas>` + offscreen `_backingCanvas` ONLY when `modelValue === true`.
  - When `inputMode === 'pen'` or `passthrough === true`, `.qsp-layer`, `.qsp-host`, and `<canvas>` have `pointer-events: none` (only `.qsp-bar` and `.qsp-badge` keep `pointer-events: auto`).
  - Support `adoptWakeStroke(buf)`: forces `inputMode = 'pen'`, `passthrough = false`, records `seenPen`, replays buffered points (committing immediately if `buf.finished`, or continuing live if pen is still down!).
  - Independent `penColorKey` (`'brand'`) and `hlColorKey` (`'warn'`), `eraserMode` (`'stroke'` | `'pixel'`), `penTailEraser` auto-revert on `pointerup`, hover ring preview on pen hover (`buttons === 0`), capture-phase `scroll` + `ResizeObserver` + `rAF` redraw, and strict token-only CSS (`lint-pages --strict` clean).

- [ ] **Step 4: Run tests and lint (GREEN)**

Run: `Set-Location frontend-uni; npx vitest run tests/scratchpad-pencil.test.js tests/scratchpad-and-sso.test.js tests/icon-paths-coverage.test.js; if ($LASTEXITCODE -eq 0) { npm run lint }`
Expected: All 3 test files PASS and `npm run lint` exits 0 with 0 errors.

- [ ] **Step 5: Commit**

```powershell
git add frontend-uni/src/components/l-icon/paths.js frontend-uni/src/components/q-scratchpad/q-scratchpad.vue frontend-uni/tests/scratchpad-pencil.test.js
git commit -m "feat(scratchpad): upgrade q-scratchpad with pen/touch separation, dual-anchor scroll, highlighter, and stroke eraser"
```

---

### Task 4: Wire `practice.vue` & `exam.vue` (`:blocked` + Pre-Mount Wake Handoff) & Full Verification

**Files:**
- Modify: `frontend-uni/src/pages/practice/practice.vue`
- Modify: `frontend-uni/src/pkgA/exam/exam.vue`
- Modify: `frontend-uni/tests/scratchpad-pencil.test.js`

**Interfaces:**
- Consumes: `installWakeOnPen`, `readScratchPrefs` from `scratchpad-input.js`; `q-scratchpad` `:blocked` prop and `adoptWakeStroke(buf)` method.
- Produces:
  - `practice.vue`: computed `scratchBlocked` (`!!(this.cardOpen || this.toolsOpen || this.quitOpen || this.resumeOpen || this.reportOpen || this.sideAiOpen || this.kbdOpen)`), keeps `v-if="session && cur && (scratchOpen || scratchEverOpen)"` intact, attaches `installWakeOnPen` while `!scratchEverOpen` (cleaned up on mount of `q-scratchpad` and `onUnload`), hands off buffered stroke to `this.$refs.scratchpad.adoptWakeStroke(buf)`.
  - `exam.vue`: computed `scratchBlocked` (`!!(this.cardOpen || this.resumeOpen || this.submitConfirmOpen || this.kbdOpen || this.terminalErrMsg)`), passes `:blocked="scratchBlocked"` to `<q-scratchpad>`.

- [ ] **Step 1: Write failing integration tests for `practice.vue` and `exam.vue` wiring**

Append `describe('practice.vue & exam.vue: 提笔即写接力与弹层 blocked 守卫', ...)` to `frontend-uni/tests/scratchpad-pencil.test.js` asserting:
- `practice.vue` preserves `v-if="session && cur && (scratchOpen || scratchEverOpen)"`, passes `:blocked="scratchBlocked"`, defines `scratchBlocked` covering all 7 sheets (`cardOpen`, `toolsOpen`, `quitOpen`, `resumeOpen`, `reportOpen`, `sideAiOpen`, `kbdOpen`), calls `installWakeOnPen` and `adoptWakeStroke`, and tears down the pre-mount listener in `onUnload`.
- `exam.vue` passes `:blocked="scratchBlocked"`, defines `scratchBlocked` covering `cardOpen`, `resumeOpen`, `submitConfirmOpen`, `kbdOpen`, `terminalErrMsg`, and preserves `if (this.scratchOpen) return;`.

- [ ] **Step 2: Run test to verify failure (RED)**

Run: `Set-Location frontend-uni; npx vitest run tests/scratchpad-pencil.test.js`
Expected: FAIL on missing `:blocked="scratchBlocked"` and `installWakeOnPen` wiring.

- [ ] **Step 3: Wire `practice.vue` and `exam.vue`**

- Update `frontend-uni/src/pages/practice/practice.vue` (keep existing `watch.items`, `methods` order, `scratchEverOpen`, and `onPKeydown` contracts intact!).
- Update `frontend-uni/src/pkgA/exam/exam.vue` to pass `:blocked="scratchBlocked"`.

- [ ] **Step 4: Run full frontend test suite, full lint, and H5 production build (GREEN)**

Run: `Set-Location frontend-uni; npm run test; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; npm run lint; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; npx uni build`
Expected: All test files PASS (0 failed), `npm run lint` exits 0 (0 errors, 0 warnings), `npx uni build` outputs `DONE Build complete.`

- [ ] **Step 5: Commit & Run Live Browser Verification**

```powershell
git add frontend-uni/src/pages/practice/practice.vue frontend-uni/src/pkgA/exam/exam.vue frontend-uni/tests/scratchpad-pencil.test.js
git commit -m "feat(practice,exam): wire wake-on-pen handoff and overlay blocking for tablet stylus scratchpad"
```

Then verify live in the browser at `http://127.0.0.1:18432/app/#/pages/practice/practice?module=changshi` (desktop `1440x900` + iPad `820x1180` / `1024x768`):
- Wake-on-pen with synthetic `PointerEvent({ pointerType: 'pen', pressure: 0.6 })` wakes scratchpad on Q1 without clicking toolbar first, draws visible ink, while `touch`/`mouse` clicks still select options & interact with AI 助教 natively.
- Scrolling Q2 (资料分析 with `.side-mat`) keeps both main-column ink and `.side-mat` ink aligned cleanly.
- Highlighter, stroke-eraser single-undo restore, `仅笔` ⇄ `手笔同画`, and `提笔即写` toggle all work with 0 console errors.
