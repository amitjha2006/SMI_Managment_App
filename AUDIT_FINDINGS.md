Audit findings — Shresth Masala Industry Management System (pywebview + FastAPI + SQLite, vanilla JS SPA).
Scope: repo as inherited. Change no code (audit only). Evidence: file reads + grep + Node syntax check + live API check.

What this repo does:
Offline-first desktop app for a masala factory. Single user per machine, SQLite DB local (data/masala_factory.db). FastAPI backend (backend/app/routes/*.py) served by uvicorn or bundled pywebview .exe on port 8000-8005. Vanilla JS SPA (frontend/pages/*.html + frontend/js/), no bundler. Auth via localStorage token (mf_token/mf_user), rbac_guard middleware. Lifespan starts backup + report scheduler threads.

Must fix:
**1. Users page empty — inline script syntax error, frontend/pages/users.html:96**
- What: `actions` array build ends `}));` (line 96) — one extra `)`; should be `});`.
- Problem: Node --check reports `SyntaxError: Unexpected token ')'`. app.js loadPage() recreates inline scripts and wraps each in try/catch (app.js:364-378), so the whole users.html IIFE (incl. loadUsers() at line 199) is silently dropped. Result: Users table shows 0 rows / "Failed to load." Backend GET /users itself works (returns 7 users, HTTP 200 with valid token).
- Fix: Change `}));` to `});` on users.html:96.
- If skip: Users page stays unusable; admin cannot view/manage users.

Should fix:
**2. Oversized route module, backend/app/routes/reports.py (~2100 lines)**
- What: Single file mixes report endpoints, archived-report export, PDF/HTML rendering, scheduled-report sections. Exceeds the repo's ~800-line file guidance (coding-standards).
- Problem: Hard to navigate/review; higher merge-conflict and regression risk as reports grow.
- Fix: Split into reports.py (endpoints) + reports_export.py / reports_render.py (export + HTML rendering).
- If skip: File keeps growing; reviews get slower and error-prone.

**3. Auth token in localStorage, frontend/js/auth.js:31-33,43-46**
- What: mf_token + mf_user kept in localStorage; all same-origin fetch carries Bearer token (patchFetch auth.js:290-311; UI.api auth headers components.js:80).
- Problem: Any XSS exfiltrates the token. Accepted risk for localhost single-user desktop app (documented AGENTS.md decision), but worth flagging as the highest-severity residual exposure.
- Fix: If ever exposed beyond localhost, move token to HttpOnly cookie or add short expiry + refresh token.
- If skip: Token theft via XSS gives full app access (desktop app, local only).

Nice to have:
**4. Unused Alembic dependency, pyproject.toml dev deps**
- What: alembic listed as dev dep but unused; schema changes are hand-rolled in database.py `_ensure_columns()` / `init_db()` (AGENTS.md).
- Problem: Dead dependency; potential confusion about migration tooling.
- Fix: Remove alembic or wire it in; document the hand-rolled schema approach.
- If skip: Harmless; no functional impact.

Verdict: One confirmed blocking bug (users.html:96 syntax error) makes the Users page show 0 rows. Everything else audited (money endpoints, change_reason, export, archived reports, production auto-pick) is either already fixed in commit eceaece / v1.0.260 or is accepted-by-design. App is running HTTP 200 at http://127.0.0.1:8000/.

Lean: -1 line (remove the extra `)`) fixes the Users page; reports.py split saves ~0 lines but improves maintainability. No dependencies to remove except optional alembic.

Not checked: deep SQL-injection scan across all routes (mostly SQLAlchemy ORM, likely safe), full XSS scan of innerHTML/dangerous innerHTML usage, background scheduler thread safety under concurrent use, export Excel/PDF edge cases beyond the extrasaction fix already applied, E2E for the Users page after fix (Playwright navigation to #/users was flaky on the SPA router — retest after the syntax fix).
