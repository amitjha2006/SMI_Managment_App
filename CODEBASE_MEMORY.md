# Shresth Masala Industry Management System - Codebase Memory

**Last Updated:** 2026-12-11  
**Project:** Offline-first desktop app for a masala factory  
**Stack:** Python 3.10+ | FastAPI | Uvicorn | PyWebView | SQLite/SQLAlchemy | PyInstaller

---

## 🏗️ Architecture Overview

### Tech Stack
- **Runtime:** Python 3.10+ | FastAPI ≥0.109 | Uvicorn ≥0.27 | PyWebView ≥4.4
- **Database:** SQLite with SQLAlchemy 2.0+ ORM (FK enforcement: `PRAGMA foreign_keys=ON`)
- **Frontend:** Static HTML/JS (32 pages, 6 modules) served at `/frontend` - no bundler
- **Packaging:** PyInstaller onedir → `ShresthMasalaIndustry.exe` (~16MB)
- **Testing:** pytest (469 tests) | in-memory DB fixtures | tripwire against live DB
- **Linting:** Ruff (informational in CI) | deprecation warnings as errors
- **Timezone:** India (IST) everywhere - `_ist_wall()` for persistence, naive datetimes

### Key Directories
```
C:\Shresth_Masala_Application_New\
├── backend/
│   ├── app/
│   │   ├── routes/          # 21 route modules (auth, sales, purchase, etc.)
│   │   ├── models/          # 18 SQLAlchemy models
│   │   ├── schemas/         # Pydantic v2 schemas
│   │   ├── services/        # Business logic (PDF, Excel, stock, payroll)
│   │   ├── core/            # config, database, security, shared, permissions
│   │   └── api/             # Empty - do not add routers here
├── frontend/
│   ├── pages/               # 32 static HTML pages
│   ├── js/                  # 6 JS modules (components, auth, app, etc.)
├── scripts/                 # Build, repair, import scripts
├── tests/                   # pytest suite (469 tests)
└── dist/                    # PyInstaller output
```

---

## 🔑 Core Architectural Patterns

### 1. Route Registration Order Matters
Static paths MUST be declared before parameterized ones:
```python
# /import/undo before /import/{import_type}
# In routes/__init__.py: reports before sales (circular import fix)
```

### 2. RBAC via Middleware (`rbac_guard` in `main.py`)
Roles: `admin`, `manager`, `data_entry`, `viewer`, `challan_entry`, `hr`
- Fixed role floors in middleware (not decorators)
- Admin-only prefixes: `/users`, `/backup`, `/settings`, `/bug-fixes`
- Permissions catalog: `backend/app/core/permissions.py` (seeded by `init_db()`)

### 3. Editor Mode Gate
- PUT/PATCH/DELETE require `editor` JWT claim
- Plain login: editor mode OFF → enable via `POST /auth/editor-mode {"enabled":true}`
- Exempt paths: `_EDITOR_MODE_EXEMPT` / `_EDITOR_MODE_EXEMPT_PREFIX` in `shared.py`

### 4. Soft Delete Pattern
- Masters: `is_active` (boolean)
- Documents: `is_archived` (boolean) + `archived_at`, `archived_by`
- **Archiving does NOT reverse stock/receivable effects**
- Only hard delete: clean DRAFT challan

### 5. Schema Changes - Hand-Rolled
- No `alembic/` directory (Alembic is dev dep but unused)
- Add columns to `pending` list in `_ensure_columns()` in `database.py`
- `init_db()` applies idempotently on every start

### 6. Money Rounding
- `before_flush` hook quantizes every `Numeric(_, 2)` column HALF_UP
- Scale-3 quantities deliberately untouched
- Choose column scale deliberately; don't hand-round values

### 7. Date Rule (Pinned by Tests)
1. **IST everywhere** - Backend writes `_ist_wall()` (naive IST); frontend parses naive as IST
2. **Full timestamps** - `created_at` defaults `_ist_wall()` at insert, never reassigned; `updated_at` tracks edits
3. **Ordering** - `date.desc(), id.desc()` (newest-first, ties by time then id)

### 8. Change Reason Rule
- `_change_reason(request, payload)` requires ≥5 chars from `payload.reason` or `?reason=`
- **Mandatory only on money endpoints:**
  - Customer/supplier payments (PUT archive/restore, DELETE archive, PUT update)
  - Payroll (DELETE archive)
  - Expenses (PUT update, POST finalize, DELETE archive, POST restore)
  - Cash denominations (POST create, DELETE archive, POST restore)
  - Cash collections (DELETE archive, POST restore)
  - Purchase invoices (DELETE archive)
- Non-money edits (products, customers, employees, etc.) do NOT require it

### 9. Route Handler Params
- **Must use `*Create` input schemas, never `*Schema` response schemas**
- Example: `create_purchase_invoice` uses `PurchaseInvoiceCreate` (not `PurchaseInvoiceSchema`)
- Response schemas require server-generated fields (`id`, `total_amount`, `created_at`, `is_confirmed`)

---

## 🧪 Test Architecture
- **In-memory fixtures** (`db`/`make_db`) - schema built once in `conftest.py`
- `copy_of_real_db` for schema/upgrade tests
- **Autouse tripwire** fails any test modifying `data/masala_factory.db`
- Tests call route functions directly: `main.<handler>(db)` - no `TestClient`
- Config in `pyproject.toml`: `testpaths = ["backend/tests"]`, strict markers/config

---

## 🏗️ Build & Deploy

### Build
```powershell
python scripts/build.py
# → dist/ShresthMasalaIndustry/ShresthMasalaIndustry.exe
```
- **Close running app first** - build stashes `dist/.../data` before wiping `dist/`
- `data/` never bundled (created fresh next to exe); only `frontend/` ships as data
- **Never exclude PIL** from PyInstaller - `reportlab.lib.utils` does `from PIL import Image`

### Deploy
- Targets are **deployment folders, not `dist/`**:
  - `C:\Shresth_Masala_Application_New\ShresthMasala-Laptop`
  - `D:\ShresthMasala-Laptop*` (removable drive, user renames to dated names)
- **Swap:** `exe` + `_internal\` + `run-*.bat` + `HELP.txt`
- **Frontend** inside `_internal\frontend\` (verify by grepping that path)
- **Never copy `dist/` itself** - never touch `data\` inside deployment folder

### Deploy Playbook
1. Close app: `Get-Process ShresthMasalaIndustry*` → must be empty
2. Rebuild: `python scripts/build.py` from repo root
3. Swap: copy `exe`, `_internal\`, `run-*.bat`, `HELP.txt` to each deployment folder
4. Restart: Launch from deployment folder
5. Verify: `components.js?v=N` matches, `app.log` clean, `data\` timestamps untouched

---

## 🌿 Git Workflow
- **Branch naming:** `feat/`, `fix/`, `chore/`
- **Conventional commits:** `fix:`, `feat:`, `chore:`
- **Main branch:** `master`
- **Flow:** Feature branch → verify → merge → delete branch
- **CI:** GitHub Actions (windows-latest, Python 3.12, pytest gate, Ruff informational)
- **Contributors:** OpenCode (418 commits)

---

## ⚠️ Pain Points & Gotchas

| Issue | Details |
|-------|---------|
| **Circular imports** | `routes/__init__.py` import order: `reports` before `sales` |
| **Merge conflicts** | Stashed changes in `sales.py` and `settings.py` need manual resolution |
| **Live DB tripwire** | Tests fail if they touch `data/masala_factory.db` |
| **PIL exclusion** | Never exclude PIL from PyInstaller (reportlab needs it) |
| **Logo path resolution** | `_logo_path()`: explicit → `data/logos/` → bundled asset → dev layout |
| **Footer handling** | `footer_id` on challan/invoice; body frozen at creation via `challan_snapshot.py` |
| **Route handler params** | Must use `*Create` input schemas, never `*Schema` response schemas |

---

## 📋 Key Files Reference

### Backend Core
- `backend/main.py` - App assembly, middleware, route registration, test aliases
- `backend/app/core/shared.py` - Shared utilities (audit, archive, change_reason, RBAC helpers)
- `backend/app/core/permissions.py` - Permission catalogue & resolver (Spec 3)
- `backend/app/core/database.py` - `_ensure_columns()`, `init_db()`, `_ist_wall()`
- `backend/app/services/pdf_export.py` - PDF rendering (ReportLab + HarfBuzz for Devanagari)
- `backend/app/services/challan_snapshot.py` - Company profile freezing at challan creation

### Frontend
- `frontend/pages/challans.html` - Challan CRUD, print challan, print invoice, footer/logo
- `frontend/pages/settings.html` - Company profile, print footers, email, backup
- `frontend/js/components.js` - UI utilities, authenticated download, table rendering
- `frontend/index.html` - Entry point, cache-buster `components.js?v=N`

### Models
- `backend/app/models/sales.py` - `SalesChallan`, `SalesChallanItem`, `SalesInvoice`, `SalesInvoiceItem`
- `backend/app/models/print_footer.py` - `PrintFooter` (name, body, is_active, footer_id on challan)
- `backend/app/models/user.py` - `User`, `Role`, `Permission`, `RolePermission`, `UserRole`

---

## 🔧 Commands Reference

```powershell
# Run dev server
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# Run desktop app
python main_window.py

# Run tests
python -m pytest                          # all 469 tests
python -m pytest backend/tests/test_x.py  # one file
python -m pytest backend/tests/ -k "test_name"  # one test

# Build
python scripts/build.py

# Lint
python -m ruff check . --statistics

# Deploy (from repo root)
# 1. Close app
Get-Process ShresthMasalaIndustry* | Stop-Process -Force
# 2. Build
python scripts/build.py
# 3. Swap to deployment folders
Copy-Item "dist\ShresthMasalaIndustry\*" "D:\ShresthMasala_YYYYMMDD_HHMMSS\" -Recurse -Force
```

---

## 📝 Notes for Future Sessions

1. **Always check `routes/__init__.py` import order** when adding new routes
2. **Use `*Create` schemas** for route handler parameters
3. **Test against a copy** of the DB - never the live `data/masala_factory.db`
4. **Close app before building** - build script stashes `data/` but fails if locked
5. **Logo upload** via `/settings/company/logo` (POST multipart) - served at same endpoint
6. **Footers** managed at `/print-footers` - frozen into `company_terms` at challan creation
7. **Editor mode** required for all mutating operations (PUT/PATCH/DELETE)

---

*Generated: 2026-12-11 | Deep research completed | 469 tests passing | v1.0.268 deployed*