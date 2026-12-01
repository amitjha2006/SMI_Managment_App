# Production Entry Archive Stock Reversal Fixes

## Summary
Production archive (`DELETE /production/entries/{entry_id}`) now correctly reverses all stock movements (finished product and raw material) when archiving a production entry. Also fixed dashboard production-today filtering to use `production_date` instead of `created_at`, and added `include_archived` query parameter support to the entries list endpoint.

## Files Changed

### `backend/app/routes/production.py`
1. **`archive_production_entry()`** (~line 517) — Added stock reversal logic:
   - Queries `FinishedProductStockMovement` rows with `reference_type IN ("production_entry", "production")` and `reference_id == entry_id` where `movement_type == PRODUCTION`
   - For each, inserts a reverse `FinishedProductStockMovement` with `movement_type=ADJUSTMENT`, negative `quantity` and `packets`
   - Queries `ProductionConsumedMaterial` rows for the entry, adds back to `RawMaterial.current_stock`, and inserts reverse `RawMaterialStockMovement` with `unit=rm.unit or "kg"`
   - Handles both `reference_type` values because `create_production_entry` posts `"production_entry"` while `pack_production_entry` posts `"production"`

2. **`list_production_entries()`** (~line 40) — Added `include_archived: bool = False` parameter:
   - When `False` (default), filters `is_archived == False` (original behavior)
   - When `True`, returns all entries including archived ones

### `backend/app/routes/dashboard.py`
3. **Dashboard summary** (~line 335) — Changed production today filter from `created_at` to `production_date`:
   - `ProductionEntry.production_date >= today` and `ProductionEntry.production_date < today + timedelta(days=1)`
   - Previously used `created_at` which is `DateTime(timezone=True)` and compared against a Python `date` object, causing no records to appear

4. **`/dashboard/production-today` endpoint** (~line 379) — Same change: filter by `production_date` instead of `created_at`

### `backend/tests/test_money_units.py`
5. Updated `test_payroll_money_cells_carry_rupees` assertion from `window.UI.money(adv.total_outstanding)` to `window.UI.money(totalOutstanding)` to match the refactored payroll frontend variable

### `frontend/pages/payroll.html`
6. Fixed `loadEmployeePayroll()` advances section: changed `adv.advances.length`/`adv.advances.map()`/`adv.total_outstanding` to `adv.length`/`adv.map()`/computed `totalOutstanding` (the `/advances` API returns a plain array, not an object wrapper)

## Commits (branch: purchase-invoice-bug-014)
- `60b167d` — fix: payroll page frontend - advances API returns array not object
- `b1815a7` — fix: payroll preview - remove duplicate route with is_archived bug
- `94dcb9d` — fix: payroll preview - EmployeeAdvance uses advance_amount not amount
- `d2de548` — test: update payroll money cell check for totalOutstanding variable
- `891c5bc` — fix: payroll deduction - read deduction_type from payload
- `4f0d019` — fix: production archive reverses stock + dashboard uses production_date
- `3f9470e` — fix: production archive - add unit to raw material stock movement
- `684af8c` — fix: production archive - match both reference_type values
- `1061e3c` — fix: production list - honor include_archived query param

## Verification
- E2E Payroll tests: 10/10 PASSED against deployed app at http://127.0.0.1:8000
- Backend test suite: 100% PASSED
- Archive API: `DELETE /production/entries/{id}` returns 200, properly reverses stock
- List with archive: `GET /production/entries?include_archived=true` shows archived entries
- Deployed to `D:\ShresthMasala-Laptop-20261129\ShresthMasalaIndustry.exe`

## Key Notes
- Archive is a mutating DELETE operation — requires Editor Mode enabled via `POST /auth/editor-mode {"enabled":true}` with admin token
- `pack_production_entry` posts `FinishedProductStockMovement` with `reference_type="production"` (singular), while `create_production_entry` uses `"production_entry"` — archive handles both
- `/advances` API returns a plain JSON array, not `{advances: [...]}` wrapper — frontend must iterate directly
- `RawMaterialStockMovement.unit` column is NOT NULL — must supply `rm.unit or "kg"`
- Dashboard uses `production_date` (business date), not `created_at`, for today's production records