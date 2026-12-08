# Design: Cash Denominations Tracking (option B)

**Date:** 2026-12-08  
**Status:** Draft — awaiting your approval  
**Related:** Cash Collections feature (committed f62d0b0)

## Intent and why

You receive cash each day in Indian rupee notes (500, 200, 100, 50, 20, 10, 5) plus online amounts. Today's Cash Collections feature stores one aggregate row per collection (`amount`, `mode`, `collector_name`, `payer_name`). You want to record **which note denomination you received on which day**, and view it per day — e.g. "on 29.11.26 I received 10 × ₹500 and 5 × ₹100". This reconciles the Google Sheets denominations columns (500/200/100/50/20/10/5) with what's actually banked.

## Goals

1. Add a new `cash_denominations` table: `id`, `date`, `denomination`, `count`, `amount` (count × denomination).
2. One or more denomination rows per day (e.g. a single day can have separate rows for ₹500, ₹100, ₹50…).
3. Entry form to add/edit/delete denomination rows for a given date.
4. View: per-day breakdown listing each denomination with count and amount, plus a day total.
5. Link denominations to cash collections: each denomination row references a `cash_collections.id` (the collection it was part of), so totals stay consistent with the Cash Collections page.
6. Soft-archive support (`is_archived`, `archived_at`, `archived_by`) matching the rest of the app.
7. IST dates everywhere (`_ist_wall`).
8. Money rounded at flush via the existing `before_flush` hook (scale 2).
9. Editor claim + change reason (≥5 chars) on all mutating denomination endpoints (money endpoint rule).

## Non-goals

- Auto-computing denominations from the Google Sheets `Amount`/`online` columns during import (the import stays aggregate-only; denominations are entered manually).
- Denomination-level archive/restore beyond the standard `is_archived` soft-delete.
- Integrating denominations into the existing dashboard stats or reports.

## Constraints

- Follow existing project patterns exactly: SQLAlchemy models in `backend/app/models/`, schemas in `backend/app/schemas/__init__.py`, routes in `backend/app/routes/*.py` registered via `include_router` in `backend/main.py`, route order matters (static before parameterized).
- Register `cash_denomination` model import in `database.py` `init_db()` so `create_all` builds the table on startup (and existing deployed DBs get it via `_ensure_columns` — actually a new table, so `create_all` handles it).
- Reuse `CashCollection` as the parent: denomination rows `collection_id` FK → `cash_collections.id`. Denying denomination rows for an archived collection (soft-archive respect).
- Reuse `window.UI.api`, `window.UI.money`, `window.UI.dateWithTime`, `window.UI.tsKey`, `window.UI.renderTable`, `window.UI.saveFilterState`/`loadFilterState` from `components.js`.
- No new dependencies. Pure stdlib + FastAPI/SQLAlchemy already in the project.
- PowerShell 5.1 shell — no `&&`, no `grep -E`; use `;` chaining and `Select-String`.
- Tests must never touch `data/masala_factory.db` (use in-memory `db`/`make_db` fixtures).

## Approaches considered

| Approach | Description | Trade-off | Picked? |
|---|---|---|---|
| A | Extend `cash_collections` with 7 denomination count columns | Wide, sparse table; one row per collection can't express multiple collections same day; couples denomination to collection schema | No |
| B | New `cash_denominations` table (`id`, `date`, `denomination`, `count`, `amount`, `collection_id` FK, `notes`, `created_at`, `updated_at`, `is_archived`…) | Normalized; one day can have many denomination rows; clean FK to `cash_collections` | **Yes — picked** |

## The how (as decided)

### Database
New table `cash_denominations`:
- `id` INTEGER PK, index
- `date` DateTime(indexed, not null) — collection date (IST)
- `denomination` INTEGER not null — note value (500/200/100/50/20/10/5)
- `count` INTEGER not null — number of notes
- `amount` Numeric(15,2) not null — count × denomination (money scale 2, rounded at flush)
- `collection_id` INTEGER FK → cash_collections.id, nullable — which collection this denomination belongs to
- `notes` TEXT nullable
- `created_at`, `updated_at` DateTime default `_ist_wall`
- `is_archived` BOOLEAN default 0 not null, `archived_at`, `archived_by`

New model file: `backend/app/models/cash_denomination.py` (class `CashDenomination`). Registered in `models/__init__.py` import + `__all__`. Registered in `database.py` `init_db()` imports.

### Backend routes
New file `backend/app/routes/cash_denominations.py`, router `cash_denominations`:
- `GET /cash-denominations?date=YYYY-MM-DD&from=…&to=…` — list denomination rows (filtered by date/range, exclude archived unless `include_archived=true`)
- `POST /cash-denominations` — create (editor claim + change reason required; body: date, denomination, count, collection_id?, notes)
- `PUT /cash-denominations/{id}` — update (editor claim + change reason; reject if archived)
- `DELETE /cash-denominations/{id}` — archive (editor claim + change reason)
- `POST /cash-denominations/{id}/restore` — restore (editor claim + change reason)

Registered in `backend/main.py` import tuple + `app.include_router(cash_denominations.router)` after cash_collections.

Schemas: `CashDenominationBase`, `CashDenominationCreate`, `CashDenominationSchema` added to `schemas/__init__.py` + `__all__`.

### Frontend
New page `frontend/pages/cash-denominations.html` + inline `<script>`:
- Reachable from nav: Operations → "Cash Denominations" (new link after Cash Collections)
- Route `/cash-denominations` added to `frontend/js/app.js` routes
- Date picker (default today), denomination picker (500/200/100/50/20/10/5), count input, amount auto-computed (count × denomination), collection picker (dropdown of non-archived cash collections for that date), notes
- Table: per-day rows with denomination, count, amount, collection, actions (edit/archive/restore)
- Day total shown
- Date range filter (from/to), search, CSV export, print
- Money endpoint guard: change reason input (≥5 chars) on save/archive/restore

### Import
Denominations are NOT auto-imported from the Google Sheets CSV (aggregate-only import already done). Manual entry only. No import script changes needed.

## What's left to the builder

- Write `backend/app/models/cash_denomination.py`
- Register it in `models/__init__.py` and `database.py` `init_db()`
- Add schemas to `schemas/__init__.py`
- Write `backend/app/routes/cash_denominations.py`
- Register route in `backend/main.py`
- Create `frontend/pages/cash-denominations.html`
- Add route + nav link in `frontend/js/app.js` and `frontend/index.html`
- Rebuild via `python scripts/build.py`, deploy to a new `D:\ShresthMasala-Laptop-*` folder, verify clean startup
- Commit (excluding `add_bugs_api.py`, `backend/main.py.bak`)

## Questions for you (only if anything here would change the build)

1. Denominations list: should it be fixed to Indian notes {500, 200, 100, 50, 20, 10, 5} or free-text with a suggested list?
2. Should a denomination row require a `collection_id` (must belong to a cash collection), or can it stand alone per date?
3. Is "per day" view grouped only by date, or also by collector?

---

**Your approval covers this approach and design.** Reply "approved" (or with corrections) and I'll write the plan and implement. Nothing is built yet.
