"""Create versioned workbook(s); never replace existing user documents."""
import argparse
import json
from pathlib import Path
from finance.ledger.workbook import export
from finance.ledger.storage import read_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path, nargs="?", help="Legacy JSON interchange input")
    parser.add_argument("--db", nargs="?", const="default", help="Use the ledger database (alone: FINANCE_DATABASE_URL; or a URL); persisted IDs are never renumbered")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--existing", type=Path, help="Backup an existing workbook into the sidecar dir (never overwrite the source)")
    parser.add_argument("--numbers-path", type=Path, help="Exact destination for the canonical .numbers document. Sidecars go to <parent>/sidecar/<timestamp>/ unless --sidecar-dir is set.")
    parser.add_argument("--sidecar-dir", type=Path, help="Override where tables.json, manifest.json, .xlsx and backups are written.")
    parser.add_argument("--numbers-python", type=Path, help="Separate venv Python with optional numbers-parser")
    args = parser.parse_args()
    if bool(args.db)==bool(args.ledger):
        parser.error("Choose --db (preferred) or a legacy ledger path")
    if args.db:
        from finance.ledger.database import LedgerDB
        with LedgerDB(args.db,create=False) as db:
            with db.atomic():
                ledger=db.ledger()
    else:
        ledger=read_json(args.ledger)
    print(json.dumps(export(ledger, args.output_dir, numbers_python=args.numbers_python, existing=args.existing, numbers_path=args.numbers_path, sidecar_dir=args.sidecar_dir, preserve_ids=bool(args.db)), indent=2))
