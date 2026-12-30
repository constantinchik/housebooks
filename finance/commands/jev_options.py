"""Flags of commands that may ask Jev. No network unless --live."""
import os
from pathlib import Path
import tempfile
from finance.services.jev import JevClient
from finance.ledger.storage import read_json


def evaluation_flags(parser):
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Call Jev; sends supplied evidence to TypeSafe")
    mode.add_argument("--responses", type=Path, help="Offline JSON object: input ID -> complete TypeSafe response")
    parser.add_argument("--cache-dir", type=Path, default=Path(os.environ.get("FINANCE_PRIVATE_DIR") or tempfile.gettempdir()) / "Uploads" / "jev-cache")
    parser.add_argument("--workers", type=int, default=2, choices=range(1, 9))
    parser.add_argument("--prompt-dir", type=Path, help="Editable question directory (default: repo prompts/)")


def evaluation_options(args):
    return {"client": JevClient(args.cache_dir) if args.live else None,
            "responses": read_json(args.responses) if args.responses else None, "workers": args.workers}
