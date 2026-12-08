"""Import old cash collection data from Google Sheets CSV into cash_collections table.

CSV structure (from https://docs.google.com/spreadsheets/d/1NzEzTbrAl6Zt_C9roi-zlJp49KveM4Mg/edit?gid=707000961):
  Row 0: title "Deposited amount by Dileep"
  Row 2: month header "Mar-25"
  Row 4: column headers: Date, 500, 200, 100, 50, 20, 10, 5, Amount, online, Total Amount, Cum. Freq.
  Row 6+: data rows (Date = DD.MM.YY)
  Blank rows and repeated month/header blocks interspersed.

Mapping:
  date        -> Date parsed as IST (DD.MM.YY)
  amount      -> Total Amount (cash+online)
  mode        -> Cash / Online / Mixed (based on online vs cash subtotal)
  collector_name -> 'Dileep'
  payer_name  -> ''
  notes       -> 'Imported from Google Sheets (row N, date DD.MM.YY)'
  created_at/updated_at -> import timestamp IST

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
from backend.app.models import CashCollection
from backend.app.core.database import Base
from backend.app.core.config import settings
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _ist_wall():
    return datetime.now(IST).replace(tzinfo=None)


_DATE_RE = re.compile(r"^\d{2}\.\d{2}\.\d{2}$")


def _parse_date_ddmmyy(s):
    """Parse DD.MM.YY into a naive IST datetime."""
    s = (s or "").strip()
    if not _DATE_RE.match(s):
        return None
    return datetime.strptime(s, "%d.%m.%y")


def _mode_for(cash_subtotal, online):
    """Determine mode from cash subtotal and online amount."""
    try:
        amt = float(cash_subtotal or 0)
        onl = float(online or 0)
    except (TypeError, ValueError):
        return "Cash"
    if onl <= 0:
        return "Cash"
    if amt <= 0:
        return "Online"
    return "Mixed"


def fetch_csv(url):
    """Fetch CSV text from a URL (Google Sheets export)."""
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    return data.decode("utf-8-sig")


def iter_data_rows(text):
    """Yield (row_index, row_list) for data rows only.

    A data row has column 0 matching DD.MM.YY and column 11 (Total Amount)
    present. Header/month/title rows are skipped.
    """
    reader = csv.reader(io.StringIO(text))
    for idx, row in enumerate(reader, start=1):
        if not row:
            continue
        date_cell = (row[0] or "").strip() if len(row) > 0 else ""
        if not _DATE_RE.match(date_cell):
            continue
        if len(row) < 11:
            continue
        yield idx, row


def import_rows(rows, db, dry_run=True):
    imported = 0
    skipped = 0
    errors = []
    for idx, row in rows:
        try:
            date_str = row[0].strip()
            cash_subtotal = row[8] if len(row) > 8 else ""     # Amount column
            online = row[9] if len(row) > 9 else ""             # online column
            total_amount = row[10] if len(row) > 10 else ""     # Total Amount column

            dt = _parse_date_ddmmyy(date_str)
            if dt is None:
                skipped += 1
                continue

            amt = float(total_amount or 0)
            mode = _mode_for(cash_subtotal, online)

            if dry_run:
                print(f"  [dry] row {idx}: {dt.date()} | {amt} | {mode} | Dileep | notes='imported {date_str}'")
                imported += 1
                continue

            cc = CashCollection(
                date=dt,
                amount=amt,
                mode=mode,
                collector_name="Dileep",
                payer_name="",
                notes=f"Imported from Google Sheets (row {idx}, date {date_str})",
                created_at=_ist_wall(),
                updated_at=_ist_wall(),
            )
            db.add(cc)
            imported += 1
        except Exception as e:
            errors.append((idx, str(e)))
            skipped += 1
    if not dry_run:
        db.commit()
    return imported, skipped, errors


def main():
    ap = argparse.ArgumentParser(description="Import cash collections from Google Sheets CSV")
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

    # Resolve the target database. When --db is given, point the app's
    # settings at that file and rebuild the engine/session so the import
    # lands in the right deployment DB instead of the repo dev DB.
    if args.db:
        import pathlib
        db_path = pathlib.Path(args.db).resolve()
        settings.DB_PATH = db_path
        settings.DATABASE_URL = f"sqlite:///{db_path}"
        engine = create_engine(settings.DATABASE_URL, connect_args={"check_same_thread": False})
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        print(f"Target DB: {db_path}")

    # Ensure table exists
    Base.metadata.create_all(bind=engine)

    # Get CSV text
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
        imported, skipped, errors = import_rows(rows, db, dry_run=dry_run)
        print(f"\n{'DRY RUN - ' if dry_run else ''}Import: {imported} rows, Skipped: {skipped}")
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
