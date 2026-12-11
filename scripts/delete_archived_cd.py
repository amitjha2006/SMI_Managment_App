#!/usr/bin/env python3
"""Permanently delete archived cash_denominations rows from the live DB.

Dry-run by default: prints what would be deleted, makes no changes.
Use --apply --backup to actually delete (backup is mandatory).

Safety: never modifies the live D:\...data\masala_factory.db directly.
Copy it to a temp path first, run --apply on the copy, verify, then swap.
"""
import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

DB_PATH = Path(r"D:\ShresthMasala-Laptop-20261209c\data\masala_factory.db")


def main():
    parser = argparse.ArgumentParser(description="Delete archived cash_denominations rows")
    parser.add_argument("--apply", action="store_true", help="Actually delete rows (requires --backup)")
    parser.add_argument("--backup", action="store_true", help="Create a backup copy before applying")
    parser.add_argument("--db", default=str(DB_PATH), help="Path to the DB file (copy)")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"DB not found: {db_path}")
        sys.exit(1)

    con = sqlite3.connect(str(db_path))
    cur = con.cursor()

    cur.execute("SELECT COUNT(*) FROM cash_denominations WHERE is_archived = 1")
    archived_count = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM cash_denominations WHERE is_archived = 0")
    active_count = cur.fetchone()[0]

    print(f"DB: {db_path}")
    print(f"Archived cash_denominations rows: {archived_count}")
    print(f"Active cash_denominations rows:   {active_count}")

    if archived_count == 0:
        print("Nothing to delete.")
        con.close()
        return

    if not args.apply:
        print("\nDRY-RUN: no changes made. Re-run with --apply --backup to delete.")
        con.close()
        return

    if not args.backup:
        print("\nERROR: --apply requires --backup. Refusing to modify without a backup.")
        con.close()
        sys.exit(1)

    # Create backup
    backup_path = db_path.with_suffix(db_path.suffix + ".cd-archive-delete.bak")
    shutil.copy2(str(db_path), str(backup_path))
    print(f"Backup created: {backup_path}")

    cur.execute("DELETE FROM cash_denominations WHERE is_archived = 1")
    deleted = cur.rowcount
    con.commit()

    cur.execute("SELECT COUNT(*) FROM cash_denominations WHERE is_archived = 1")
    remaining_archived = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM cash_denominations WHERE is_archived = 0")
    remaining_active = cur.fetchone()[0]

    con.close()
    print(f"Deleted {deleted} archived row(s).")
    print(f"Remaining archived: {remaining_archived}, active: {remaining_active}")
    print("Done.")


if __name__ == "__main__":
    main()
