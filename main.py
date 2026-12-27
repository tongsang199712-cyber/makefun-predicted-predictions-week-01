"""Sandbox entrypoint for predicted-predictions-week-01.

Program/v1, Python 3.13, standard library only, no network. Copies the
bind receipt PREDICTED.json from the repository root (/bot) to
/output/PREDICTED.json, byte for byte, so grading is deterministic.
The live trading bot lives in python/main.py and runs on the entrant's
own machine; nothing here trades or reads secrets.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path


def copy_receipt(bot_dir: Path, output_dir: Path) -> Path:
    """Validate the bind receipt, then copy it byte for byte to output_dir."""
    source = bot_dir / "PREDICTED.json"
    doc = json.loads(source.read_text(encoding="utf-8"))
    receipt = doc.get("receipt") if isinstance(doc, dict) else None
    if not doc.get("handle") or not isinstance(receipt, dict) \
            or not receipt.get("signature"):
        raise ValueError("PREDICTED.json lacks handle or signed receipt")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "PREDICTED.json"
    shutil.copyfile(source, target)
    return target


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    try:
        copy_receipt(bot_dir, output_dir)
    except (OSError, ValueError) as exc:
        print(f"PREDICTED.json could not be copied from {bot_dir}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# Authored for the predicted-predictions-week-01 race entry.
# race entry v2.
# race entry v3.
