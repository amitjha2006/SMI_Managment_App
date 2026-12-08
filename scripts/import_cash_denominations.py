"""Import per-day denomination amounts from Google Sheets CSV into cash_denominations table.

CSV structure (from https://docs.google.com/spreadsheets/d/1NzEzTbrAl6Zt_C9roi-zlJp49KveM4Mg/edit?gid=707000961):
  Row 0: title "Deposited amount by Dileep"
  Row 2: month header "Mar-25"
  Row 4: column headers: Date, 500, 200, 100, 50, 20, 10, 5, Amount, online, Total Amount, Cum. Freq.
  Row 6+: data rows (Date = DD.MM.YY)
  Blank rows and repeated month/header blocks interspersed.

Mapping:
  date        -> Date parsed as IST (DD.MM.YY)
  collection_id -> FK to cash_collections.id matched by date + collector_name='Dileep'
  denomination -> one of 500/200/100/50/20/10/5 (the column header)
  count        -> note count DERIVED from column value ÷ denomination (column holds TOTAL AMOUNT for that denomination)
  amount       -> equals the column value (money scale 2)
  notes        -> 'Imported from Google Sheets (row N, date DD.MM.YY)'
  created_at/updated_at -> import timestamp IST

Only rows where a matching cash_collections record exists by date are imported;
rows with no matching collection are skipped (collection import must run first).

Dry-run by default; pass --apply to write. --apply requires --backup.
"""
import csv
import io
import sys
import re
import argparse
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

sys.path.insert(0, ".")
from backend.app.core.database import SessionLocal, engine
from backend.app.models import CashCollection, CashDenomination
from backend.app.core.database import Base
from backend.app.core.config import settings
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _ist_wall():
    return datetime.now(IST).replace(tzinfo=None)


_DATE_RE = re.compile(r"^\d{2}\.\d{2}\.\d{2}$")

# Column index -> denomination value (per CSV header: Date, 500, 200, 100, 50, 20, 10, 5, ...)
_DENOM_COLUMNS = {1: 500, 2: 200, 3: 100, 4: 50, 5: 20, 6: 10, 7: 5}


def _parse_date_ddmmyy(s):
    """Parse DD.MM.YY into a naive IST datetime."""
    s = (s or "").strip()
    if not _DATE_RE.match(s):
        return None
    return datetime.strptime(s, "%d.%m.%y")


def fetch_csv(url):
    """Fetch CSV text from a URL (Google Sheets export)."""
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    return data.decode("utf-8-sig")


def iter_data_rows(text):
    """Yield (row_index, row_list) for data rows only.

    A data row has column 0 matching DD.MM.YY and at least 8 columns.
    Header/month/title rows are skipped.
    """
    reader = csv.reader(io.StringIO(text))
    for idx, row in enumerate(reader, start=1):
        if not row:
            continue
        date_cell = (row[0] or "").strip() if len(row) > 0 else ""
        if not _DATE_RE.match(date_cell):
            continue
        if len(row) < 8:
            continue
        yield idx, row


def load_collections_by_date(db):
    """Build a map: date (YYYY-MM-DD) -> list of CashCollection ids for collector 'Dileep'."""
    rows = db.query(CashCollection).filter(
        CashCollection.collector_name == "Dileep"
    ).all()
    result = {}
    for cc in rows:
        key = cc.date.date().isoformat() if hasattr(cc.date, "date") else str(cc.date)[:10]
        result.setdefault(key, []).append(cc)
    return result


def import_rows(rows, collections_by_date, db, dry_run=True):
    imported = 0
    skipped = 0
    errors = []
    no_collection = 0

    for idx, row in rows:
        try:
            date_str = row[0].strip()
            dt = _parse_date_ddmmyy(date_str)
            if dt is None:
                skipped += 1
                continue

            date_key = dt.date().isoformat()
            collections = collections_by_date.get(date_key)
            if not collections:
                no_collection += 1
                continue

            # If multiple collections same day, use the first one (or largest amount).
            cc = collections[0]
            cc_id = cc.id

            # Online amount is per-day (column index 9), not per-denomination.
            # Store it on the first denomination row created for this date so
            # the per-date pivot sums it correctly (once per date).
            online_amount = 0.0
            if len(row) > 9:
                try:
                    online_amount = float((row[9] or "").strip() or 0)
                except (TypeError, ValueError):
                    online_amount = 0.0

            online_assigned = False
            for col_idx, denomination in _DENOM_COLUMNS.items():
                if col_idx >= len(row):
                    continue
                amount_raw = (row[col_idx] or "").strip()
                if not amount_raw:
                    continue
                try:
                    amount = float(amount_raw)
                except (TypeError, ValueError):
                    continue
                if amount <= 0:
                    continue

                # Column holds TOTAL AMOUNT for this denomination, so count = amount ÷ denomination
                count = int(round(amount / denomination))

                # Assign online amount to the first denomination row of this date only.
                row_online = online_amount if not online_assigned else 0.0
                if row_online > 0:
                    online_assigned = True

                if dry_run:
                    print(f"  [dry] row {idx}: {dt.date()} | Rs {denomination} x {count} = Rs {amount} | online={row_online} | coll={cc_id}")
                    imported += 1
                    continue

                denom = CashDenomination(
                    date=dt,
                    denomination=denomination,
                    count=count,
                    amount=amount,
                    collection_id=cc_id,
                    notes=f"Imported from Google Sheets (row {idx}, date {date_str})",
                    online_amount=row_online,
                    created_at=_ist_wall(),
                    updated_at=_ist_wall(),
                )
                db.add(denom)
                imported += 1
        except Exception as e:
            errors.append((idx, str(e)))
            skipped += 1

    if not dry_run:
        db.commit()
    return imported, skipped, errors, no_collection


def main():
    ap = argparse.ArgumentParser(description="Import cash denominations from Google Sheets CSV")
    ap.add_argument("--url", default="https://docs.google.com/spreadsheets/d/1NzEzTbrAl6Zt_C9roi-zlJp49KveM4Mg/export?format=csv&gid=707000961",
                    help="CSV export URL")
    ap.add_argument("--file", help="Local CSV file path (alternative to --url)")
    ap.add_argument("--dry-run", action="store_true", default=True, help="Preview only (default)")
    ap.add_argument("--apply", action="store_true", help="Actually write to DB (requires --backup)")
    ap.add_argument("--backup", action="store_true", help="Confirm backup was made (required with --apply)")
    ap.add_argument("--db", help="Target SQLite DB file path (overrides the app's default live DB)")
    args = ap.parse_args()

    if args.apply and not args.backup:
        print("--apply requires --backup (confirm you backed up the DB first). Aborting.")
        sys.exit(1)

    dry_run = not args.apply

    if args.db:
        import pathlib
        db_path = pathlib.Path(args.db).resolve()
        settings.DB_PATH = db_path
        settings.DATABASE_URL = f"sqlite:///{db_path}"
        engine = create_engine(settings.DATABASE_URL, connect_args={"check_same_thread": False})
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        print(f"Target DB: {db_path}")

    Base.metadata.create_all(bind=engine)

    if args.file:
        with open(args.file, "r", encoding="utf-8-sig") as f:
            text = f.read()
    else:
        print(f"Fetching CSV from {args.url} ...")
        text = fetch_csv(args.url)

    rows = list(iter_data_rows(text))
    print(f"Found {len(rows)} data rows in CSV.")

    db = SessionLocal()
    try:
        collections_by_date = load_collections_by_date(db)
        print(f"Found {sum(len(v) for v in collections_by_date.values())} collection row(s) across {len(collections_by_date)} distinct date(s) for collector 'Dileep'.")

        imported, skipped, errors, no_collection = import_rows(rows, collections_by_date, db, dry_run=dry_run)
        print(f"\n{'DRY RUN - ' if dry_run else ''}Import: {imported} denomination row(s), Skipped: {skipped}, No matching collection: {no_collection}")
        if errors:
            print("Errors:")
            for idx, msg in errors[:20]:
                print(f"  row {idx}: {msg}")
            if len(errors) > 20:
                print(f"  ...and {len(errors) - 20} more")
        if dry_run:
            print("\nThis was a dry run. Re-run with --apply --backup to write.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
