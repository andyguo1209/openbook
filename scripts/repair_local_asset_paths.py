#!/usr/bin/env python3
"""Repair moved local source files after relocating an Open Notebook checkout.

The command is a dry run unless ``--apply`` is passed. It only rewrites missing
absolute paths when exactly one matching file exists under the current data/
directory.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Any

from open_notebook.database.repository import ensure_record_id, repo_query

PROJECT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_DIR / "data"


def replacement_for(value: str) -> str | None:
    path = Path(value).expanduser()
    if not path.is_absolute() or path.exists():
        return None

    parts = path.parts
    if "data" in parts:
        data_index = len(parts) - 1 - list(reversed(parts)).index("data")
        candidate = DATA_DIR.joinpath(*parts[data_index + 1 :])
        if candidate.is_file():
            return str(candidate)

    matches = list(DATA_DIR.rglob(path.name)) if path.name else []
    return str(matches[0]) if len(matches) == 1 else None


def repair_value(value: Any) -> tuple[Any, int]:
    if isinstance(value, str):
        replacement = replacement_for(value)
        return (replacement, 1) if replacement else (value, 0)
    if isinstance(value, list):
        repaired = [repair_value(item) for item in value]
        return [item[0] for item in repaired], sum(item[1] for item in repaired)
    if isinstance(value, dict):
        repaired = {key: repair_value(item) for key, item in value.items()}
        return (
            {key: item[0] for key, item in repaired.items()},
            sum(item[1] for item in repaired.values()),
        )
    return value, 0


async def run(apply: bool) -> int:
    rows = await repo_query("SELECT id, asset FROM source WHERE asset != NONE")
    repaired_records = 0
    for row in rows:
        repaired_asset, changes = repair_value(row.get("asset"))
        if not changes:
            continue
        repaired_records += 1
        action = "Updating" if apply else "Would update"
        print(f"{action} {row['id']} ({changes} path(s))")
        if apply:
            await repo_query(
                "UPDATE $source_record SET asset = $asset, updated = time::now()",
                {
                    "source_record": ensure_record_id(str(row["id"])),
                    "asset": repaired_asset,
                },
            )
    print(f"{'Updated' if apply else 'Found'} {repaired_records} source record(s).")
    return repaired_records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Persist safe path replacements"
    )
    args = parser.parse_args()
    asyncio.run(run(args.apply))


if __name__ == "__main__":
    main()
