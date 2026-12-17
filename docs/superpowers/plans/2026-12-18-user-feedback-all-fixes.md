# User Feedback Full Remediation Implementation Plan

> **For agentic workers:** Executing inline step-by-step with TDD, strict design-token compliance, and full verification before each commit. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve all user-reported bugs, UX feature requests, and systemic question-bank data defects surfaced across the 2026-12 user emails and 89 open website `question_reports` + `question_comments`.

**Architecture:** Six cleanly decoupled tracks: (1) Wrong-book review image rendering, list image clipping/preview, review prev/next navigation, and logical-fill blank rendering; (2) Zalize SSO 5xx upstream error separation; (3) Shared customizable keyboard shortcut service & UI across practice/exam/review; (4) Unified mobile/tablet horizontal swipe navigation with scratchpad/horizontal-scroll guards; (5) Persistent per-user excluded ("已会/排除") question table integrated with all 4 draw paths + `merge_anon` + undo bar + management sheet; (6) Idempotent, backup-first question-bank audit & cleanup script covering `xt-20261117`/`szt` dirty data and all 89 open reports.

**Tech Stack:** FastAPI + SQLite (`backend/app`), uni-app Vue 3 H5 (`frontend-uni/src`), Vitest (`frontend-uni/tests`), Pytest (`backend/tests`), ESLint + Design Token Linter (`npm run lint`).

## Global Constraints

- Design tokens mandatory: all new/edited Vue styles MUST use `var(--sp-*)`, `var(--fs-*)`, `var(--ink*)`, `var(--brand*)`, `var(--r-*)`, etc., and pass `npm run lint` (`lint:tokens` + `eslint` + `lint:edge`).
- Icons MUST exist in `frontend-uni/src/components/l-icon/paths.js` (e.g., `eye-off`, `chevron-left`, `chevron-right`, `sliders-horizontal`, `undo-2`, `trash-2`, `circle-check`, `pen-line`).
- Any new SQLite table with a `uid` column MUST have a `db._ensure_<name>(conn)` function re-exported on `app.db` so `test_w11_merge_anon_coverage.py` introspection passes.
- Any new `/api/track` event name MUST be added to the whitelist in `backend/app/services/team.py` and pass `test_track_whitelist_sync.py`.
- Page-level `keydown` listeners MUST respect `e.defaultPrevented`, modifier keys (`metaKey/ctrlKey/altKey`), editable elements (`INPUT/TEXTAREA/SELECT/isContentEditable`), and open modal sheets.
- Production database cleanup MUST default to `--dry-run`, create a backup table before `--apply`, and verify exact before/after counts.

## Review Focus

1. **Image-only options in wrong-book review:** Questions where `options = {A:"", B:"", C:"", D:""}` and images live in `option_imgs` must render option images in review mode instead of collapsing to bare A/B/C/D buttons.
2. **Swipe vs. scratchpad & scrollable tables:** Swiping horizontally while the transparent scratchpad is open, during pinch-zoom (multi-touch), inside horizontally scrollable markdown tables, or when selecting text must NOT trigger question navigation.
3. **Custom shortcut conflicts & iPad portrait external keyboards:** Rebinding a key already assigned to another action must cleanly swap/clear the old binding; shortcuts must work regardless of `window.innerWidth` (no `< 1024` block that breaks iPad portrait/split-screen keyboards), while never firing inside inputs or when modals/sheets are open.
4. **Excluded questions never re-appear on fallback draw:** Even when a user has answered every non-excluded question in a small pool and `random_questions()` falls back to allowing `done` repeats, explicitly excluded questions MUST stay excluded.
5. **Zalize SSO 5xx never loops:** When `account.zalize.com/api/auth/token` or JWKS returns 5xx/network error, backend returns `502` (not `401`) and frontend displays a clear fallback prompt instead of redirect-looping to `account.zalize.com`.

---

### Task 1: Fix Wrong-Book Review Images, List Image Clipping/Preview, Review Prev/Next Navigation & Single-Space Blank Fallback

**Files:**
- Modify: `frontend-uni/src/review/review-opts.js`
- Modify: `frontend-uni/src/pages/book/review-ops.js`
- Modify: `frontend-uni/src/pages/book/book.vue`
- Modify: `frontend-uni/src/components/kg-fit-img/kg-fit-img.vue`
- Modify: `frontend-uni/src/components/kg-collapse/kg-collapse.vue`
- Modify: `frontend-uni/src/components/kg-question-card/kg-question-card.vue`
- Test: `frontend-uni/tests/user-feedback-book-images-nav.test.js`

**Interfaces:**
- Produces:
  - `reviewOptions(cur)` → `Array<{ k: string, t: string, imgs: string[] }>`
  - `reviewOptionsFull(opts)` → `boolean`
  - `book.vue` review methods: `gotoReview(idx, dir)`, `prevReview()`, `nextReview()`, `previewImg(src)`

- [ ] **Step 1:** Write failing unit tests in `frontend-uni/tests/user-feedback-book-images-nav.test.js` covering:
  - `reviewOptions` with text options, image-only options (`option_imgs`), and mixed options;
  - `gotoReview` / `prevReview` / `nextReview` restoring `_picked`/`_answered`/`_res` when navigating back and resetting on unanswered items;
  - `book.vue` review template rendering `cur.image` and `o.imgs` + click preview;
  - `kg-question-card.vue` rendering single-space blanks in `yanyu` logical fill questions (`心智， 先贤的思想` → `心智， ____ 先贤的思想`).
- [ ] **Step 2:** Run `npx vitest run tests/user-feedback-book-images-nav.test.js` → verify FAIL.
- [ ] **Step 3:** Implement updates in `review-opts.js`, `review-ops.js`, `book.vue`, `kg-fit-img.vue`, `kg-collapse.vue`, `kg-question-card.vue`.
- [ ] **Step 4:** Run `npx vitest run tests/user-feedback-book-images-nav.test.js` and existing book/review tests → verify PASS.
- [ ] **Step 5:** Commit Task 1.

---

### Task 2: Harden Zalize SSO Upstream 5xx Error Separation

**Files:**
- Modify: `backend/app/api/zalize_sso.py`
- Modify: `frontend-uni/src/api/sso-client.js`
- Modify: `frontend-uni/src/pkgA/user/login.vue`
- Test: `backend/tests/test_user_feedback_sso_ai_speed.py`
- Test: `frontend-uni/tests/sso-client.test.js`

**Interfaces:**
- Produces:
  - `_central_identity` raises `HTTPException(502, ...)` when upstream `/api/auth/token` returns `>= 500` or JWKS fetch fails with upstream network/5xx error; raises `HTTPException(401, "未登录 Zalize 统一账号")` only when upstream explicitly returns 401/403 or missing cookie.
  - `fetchCentralSsoTokenDetailed(timeoutMs)` returning `{ status: 'ok'|'unauth'|'error', token?: string, httpStatus?: number }` (while keeping `fetchCentralSsoToken` backwards-compatible).

- [ ] **Step 1:** Add failing tests in `backend/tests/test_user_feedback_sso_ai_speed.py` (500/503 upstream → 502, 401 upstream → 401, JWKS connection error → 502) and `frontend-uni/tests/sso-client.test.js`.
- [ ] **Step 2:** Run pytest + vitest → verify FAIL.
- [ ] **Step 3:** Implement fixes in `zalize_sso.py`, `sso-client.js`, and `login.vue`.
- [ ] **Step 4:** Run pytest + vitest → verify PASS.
- [ ] **Step 5:** Commit Task 2.

---

### Task 3: Customizable Keyboard Shortcut System (Practice, Exam & Review)

**Files:**
- Create: `frontend-uni/src/services/shortcuts.js`
- Create: `frontend-uni/src/components/kg-shortcut-sheet/kg-shortcut-sheet.vue`
- Modify: `frontend-uni/src/pages/practice/practice.vue`
- Modify: `frontend-uni/src/pages/book/book.vue`
- Modify: `frontend-uni/src/pkgA/exam/exam.vue`
- Test: `frontend-uni/tests/shortcuts.test.js`

**Interfaces:**
- Produces (`frontend-uni/src/services/shortcuts.js`):
  - `SHORTCUT_PRESETS`: `{ default, leftHand, numpad }` (`leftHand` binds `1/2/3/4` → `optA/B/C/D`, `a/d` → `prev/next`, `Enter` → `confirm`, `w` → `scratch`, `e` → `exclude`)
  - `loadShortcuts()` → normalized keymap object
  - `saveShortcuts(map)` → persists to `uni.setStorageSync('kgShortcuts', ...)`
  - `bindShortcutKey(map, action, rawKey)` → returns `{ ok, map, conflictAction? }` (rejects reserved keys `Escape`/`Tab`/`Meta`/`Control`/`Alt`/`Shift`, swaps/clears conflict cleanly)
  - `matchShortcut(event, map)` → `'optA'|'optB'|'optC'|'optD'|'prev'|'next'|'confirm'|'scratch'|'exclude'|null`
  - `formatKeyLabel(k)` → human label (`ArrowLeft` → `←`, `' '` → `Space`, `'a'` → `A`)

- [ ] **Step 1:** Write failing tests in `frontend-uni/tests/shortcuts.test.js`.
- [ ] **Step 2:** Run vitest → verify FAIL.
- [ ] **Step 3:** Implement `shortcuts.js` and `kg-shortcut-sheet.vue`, then wire into `practice.vue`, `book.vue`, and `exam.vue` (removing `< 1024` viewport lockout while preserving modal/input/`defaultPrevented` guards).
- [ ] **Step 4:** Run vitest (`shortcuts.test.js` + existing kbd/modal/a11y tests) → verify PASS.
- [ ] **Step 5:** Commit Task 3.

---

### Task 4: Mobile & Tablet Touch Swipe Navigation (Practice & Review + Unified with Exam)

**Files:**
- Create: `frontend-uni/src/utils/swipe-nav.js`
- Modify: `frontend-uni/src/pages/practice/practice.vue`
- Modify: `frontend-uni/src/pages/book/book.vue`
- Modify: `frontend-uni/src/pkgA/exam/exam.vue`
- Test: `frontend-uni/tests/swipe-nav.test.js`

**Interfaces:**
- Produces (`frontend-uni/src/utils/swipe-nav.js`):
  - `createSwipeTracker(opts?)` → `{ start(e, disabled?), end(e, disabled?): 'next' | 'prev' | null }`
  - `isInHorizontalScroller(target)` → `boolean` (guards scrollable tables/chip rows)

- [ ] **Step 1:** Write failing tests in `frontend-uni/tests/swipe-nav.test.js` (horizontal swipe thresholds, vertical scroll rejection, multi-touch rejection, disabled/scratchpad guard, horizontal-scroller guard).
- [ ] **Step 2:** Run vitest → verify FAIL.
- [ ] **Step 3:** Implement `swipe-nav.js` and integrate into `practice.vue`, `book.vue` (review mode), and `exam.vue`.
- [ ] **Step 4:** Run vitest → verify PASS.
- [ ] **Step 5:** Commit Task 4.

---

### Task 5: Practice "Already Mastered / Exclude Question" Full Flow

**Files:**
- Modify: `backend/app/db/qbank.py`
- Modify: `backend/app/db/__init__.py`
- Modify: `backend/app/db/mastery.py`
- Modify: `backend/app/db/review.py`
- Modify: `backend/app/api/study.py`
- Modify: `frontend-uni/src/api/play.js`
- Modify: `frontend-uni/src/api/api.js`
- Modify: `frontend-uni/src/pages/practice/practice.vue`
- Modify: `frontend-uni/src/pages/profile/profile.vue`
- Test: `backend/tests/test_excluded_questions.py`
- Test: `frontend-uni/tests/practice-exclude.test.js`

**Interfaces:**
- Produces (Backend):
  - Table `user_excluded_questions (uid TEXT NOT NULL, question_id INTEGER NOT NULL, created_at REAL NOT NULL, PRIMARY KEY (uid, question_id))`
  - `db._ensure_excluded_questions(conn)` (exported on `app.db`)
  - `db.exclude_question(uid, qid)`, `db.unexclude_question(uid, qid)`, `db.list_excluded_questions(uid, limit=100)`, `db.excluded_question_ids(conn, uid)`
  - Endpoints: `POST /api/questions/{qid}/exclude`, `DELETE /api/questions/{qid}/exclude`, `GET /api/excluded_questions`
- Produces (Frontend):
  - `excludeQuestion(qid, uid)`, `unexcludeQuestion(qid, uid)`, `fetchExcludedQuestions(uid, limit)`
  - Practice UI action ("已会/排除") with `kg-undo-bar` undo + Profile management sheet ("已排除题目") to restore excluded questions.

- [ ] **Step 1:** Write failing backend tests `backend/tests/test_excluded_questions.py` and frontend tests `frontend-uni/tests/practice-exclude.test.js`.
- [ ] **Step 2:** Run pytest + vitest → verify FAIL.
- [ ] **Step 3:** Implement backend DB helpers, filter integration across `random_questions`/`grouped_ziliao_questions`/`reinforce_questions`/`due_mix_questions`, API endpoints, and frontend practice + profile UI.
- [ ] **Step 4:** Run `test_excluded_questions.py`, `test_w11_merge_anon_coverage.py`, `test_track_whitelist_sync.py`, and vitest → verify PASS.
- [ ] **Step 5:** Commit Task 5.

---

### Task 6: Systemic Question-Bank Data Governance & 89 Open Reports Resolution

**Files:**
- Create: `backend/scripts/audit_and_clean_qbank.py`
- Test: `backend/tests/test_audit_clean_qbank.py`

**Interfaces:**
- Produces (`backend/scripts/audit_and_clean_qbank.py`):
  - Pure classifiers: `is_ziliao_missing_pct(q)`, `is_ziliao_missing_material(q, img)`, `classify_changshi_defect(q, expl)`, `restore_logic_arrows_in_explanation(expl)`
  - CLI: `--db <path> [--dry-run | --apply] [--resolve-reports]`
  - Backup table `qbank_fix_backup_20261218` created before any `--apply` mutation.

- [ ] **Step 1:** Write failing unit tests `backend/tests/test_audit_clean_qbank.py` verifying zero false positives on clean `ziliao`/`changshi` samples and accurate detection on known defective samples (`#6601659`, `#6592807`, `#6593235`, `#6603962`, `#6547852`), plus backup & idempotency.
- [ ] **Step 2:** Run pytest → verify FAIL.
- [ ] **Step 3:** Implement `backend/scripts/audit_and_clean_qbank.py`.
- [ ] **Step 4:** Run pytest → verify PASS.
- [ ] **Step 5:** Run `--dry-run` against production DB (read-only) via SSH, inspect random samples of every flagged bucket to confirm precision, then run backup + `--apply` on production DB and verify open reports & active counts.
- [ ] **Step 6:** Commit Task 6.

---

### Final Verification Gate

- [ ] Run full backend test suite (`cd backend && python -m pytest -q`)
- [ ] Run full frontend test suite (`cd frontend-uni && npm test`)
- [ ] Run frontend lint (`cd frontend-uni && npm run lint`)
- [ ] Run frontend H5 production build (`cd frontend-uni && npm run build:h5`)
- [ ] Check `git status` and commit history; report complete verification evidence to user.
