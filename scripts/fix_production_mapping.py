"""Backfill raw_materials.related_product_id so production auto-picks a product.

When exactly one material row is selected on the Production page,
autoPickProductFromMaterial() reads material.related_product_id and auto-fills
the Product field at the top. Every raw material currently has a NULL
related_product_id, so the auto-pick never fires and the user must pick the
product by hand.

This script maps raw materials to their linked product (per the factory's
material→product mapping) and writes related_product_id on raw_materials.

Safety rules (see AGENTS.md):
- Refuses the repo's live database path outright.
- Refuses to write unless --apply is given (default is a dry-run report).
- Refuses --apply without a backup (pass --backup to make one).
- Idempotent: a row already at its target is reported and skipped.
- Unlisted materials are left exactly as they are.

Run (from the repo root, laptop app CLOSED):
    python scripts/fix_production_mapping.py --db <path>                    # dry run
    python scripts/fix_production_mapping.py --db <path> --apply --backup
"""

import argparse
import contextlib
import os
import shutil
import sys
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from backend.app import models  # noqa: E402

REPO_LIVE_DB = os.path.join(ROOT, "data", "masala_factory.db")

# material_name_keywords -> product_name. Match is case-insensitive on the
# raw material name's English portion (text before " ("), and on the product
# name's English portion. All matching materials get the same product.
MAPPING = [
    # Chana family -> Gram Flour (id varies by install, matched by name)
    (["chana", "चना"], "Gram Flour"),
    (["coriander seed", "साबुत धनिया"], "Coriander Powder"),
    (["cumin seed", "cumin powder"], "Cumin Powder"),
    (["शाही जीरा"], "Cumin Powder"),
    (["red chili", "लाल मिर्च", "kashmiri chili", "कश्मीरी मिर्च"], "Red Chili Powder"),
    (["turmeric", "हल्दी"], "Turmeric Powder"),
    (["black pepper", "काली मिर्च"], "Black Pepper Powder"),
]


def eng(name):
    """English portion of a bilingual name, whitespace-collapsed, e.g.
    'Coriander  Seed (साबुत धनिया)' -> 'coriander seed'."""
    if not name:
        return ""
    return " ".join(name.split("(")[0].strip().casefold().split())


def validate(args, db_path):
    errors = []
    if not os.path.exists(db_path):
        errors.append(f"database not found: {db_path}")
    if os.path.abspath(REPO_LIVE_DB) == os.path.abspath(db_path):
        errors.append(
            "refusing the repo's live data/masala_factory.db - run this "
            "against the laptop database (or a copy of it)."
        )
    if args.apply and not args.backup:
        errors.append(
            "--apply without --backup is refused; copy the database yourself "
            "or pass --backup to have the script do it."
        )
    return errors


def collect(db):
    """(rows to change, already correct, not covered)."""
    products = db.query(models.Product).all()
    prod_by_eng = {}
    for p in products:
        prod_by_eng.setdefault(eng(p.name), p.id)

    mats = db.query(models.RawMaterial).order_by(models.RawMaterial.id).all()
    todo = []
    ok = 0
    uncovered = []
    for m in mats:
        me = eng(m.name)
        target_pid = None
        for keywords, pname in MAPPING:
            if any(k.casefold() and me.startswith(k.casefold()) for k in keywords):
                target_pid = prod_by_eng.get(eng(pname))
                break
        if target_pid is None:
            uncovered.append(m)
            continue
        if m.related_product_id == target_pid:
            ok += 1
            continue
        todo.append((m, m.related_product_id, target_pid,
                     f"{m.id:>4}  {m.name:<40} -> product {target_pid}"))
    return todo, ok, uncovered


def report(todo, ok, uncovered):
    print(f"{'id':>4}  {'raw material':<42} {'now' :>6} -> {'target':>6}")
    print("-" * 70)
    for m, now, target, label in todo:
        now_s = str(now) if now is not None else "NULL"
        print(f"{label}  {now_s:>6} -> {target}")
    print("-" * 70)
    print(f"rows to change : {len(todo)}")
    print(f"already correct: {ok}")
    if uncovered:
        print(f"not in mapping   : {len(uncovered)} (left untouched)")
        for m in uncovered:
            print(f"    {m.id:>4}  {m.name}")


def apply_changes(db, todo):
    for m, _now, target, _label in todo:
        m.related_product_id = target
    db.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Path to the database file to repair.")
    parser.add_argument("--apply", action="store_true",
                        help="Write the changes. Without this the script only reports.")
    parser.add_argument("--backup", action="store_true",
                        help="Copy the database to <db>.fix_production_mapping_bak before writing.")
    args = parser.parse_args()

    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError):
            stream.reconfigure(encoding="utf-8", errors="replace")

    db_path = os.path.abspath(args.db)
    errors = validate(args, db_path)
    if errors:
        for err in errors:
            print(f"ERROR: {err}")
        return 2

    engine = create_engine(f"sqlite:///{db_path}")
    db = sessionmaker(bind=engine)()
    try:
        todo, ok, uncovered = collect(db)
        report(todo, ok, uncovered)
        if not todo:
            print("nothing to do.")
            return 0
        if not args.apply:
            print("dry run - nothing written. Re-run with --apply (and --backup) to write.")
            return 0
        if args.backup:
            bak = f"{db_path}.fix_production_mapping_bak"
            shutil.copy2(db_path, bak)
            print(f"backup written: {bak}")
        apply_changes(db, todo)
        print(f"written: {len(todo)} raw materials updated.")
        return 0
    finally:
        db.close()
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
