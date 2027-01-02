#!/usr/bin/env python3
"""Completed Markdown sheets → label JSONL, the format the form exports (ADR-0023, amendment 1).

    uv run python scripts/import_annotation_sheets.py --records docs/harvest/generate_fp05_n100_guided_v4.records.jsonl --sheets s1.md s2.md s3.md

Writes `labels_<annotator>.jsonl` per sheet and `import_manifest.json` to `docs/harvest/annotation/`.
The rows are blinded: they carry `unit_id`, never a system. Each sheet is checked line by line
against a fresh render, and an incomplete, doubly answered or edited sheet is refused.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))

from biomedqa.annotate import (  # noqa: E402
    ANNOTATION_SEED,
    build_tasks,
    read_markdown_sheet,
    tasks_to_payload,
)
from biomedqa.schema import read_query_records  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", type=Path, required=True, help="the records JSONL the sheet was built from")
    ap.add_argument("--sheets", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, default=_REPO / "docs/harvest/annotation")
    ap.add_argument("--seed", type=int, default=ANNOTATION_SEED)
    args = ap.parse_args()

    all_tasks, _ = build_tasks(list(read_query_records(args.records)), seed=args.seed)
    passes: dict[str, list[dict]] = {}
    manifest: dict = {"records": str(args.records), "seed": args.seed, "sheets": []}
    for path in args.sheets:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        size = re.search(r"^(\d+) questions, \d+ claims\.$", text, re.MULTILINE)
        if not size:
            print(f"{path.name}: no '<N> questions, <M> claims.' line", file=sys.stderr)
            return 1
        tasks = all_tasks[: int(size[1])]
        try:
            rows, reworded = read_markdown_sheet(text, tasks)
        except ValueError as err:
            print(f"{path.name}: {err}", file=sys.stderr)
            return 1
        who = rows[0]["annotator_id"]
        if who in passes:
            print(f"{path.name}: a second sheet for annotator {who}", file=sys.stderr)
            return 1
        passes[who] = rows
        manifest["sheets"].append(
            {
                "annotator_id": who,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "questions": len(tasks),
                "claims": sum(len(t.claims) for t in tasks),
                "label_rows": len(rows),
                "order_hash": tasks_to_payload(tasks, "-", seed=args.seed)["order_hash"],
                "reworded_prompt_lines": reworded,
            }
        )

    args.out.mkdir(parents=True, exist_ok=True)
    for who, rows in passes.items():
        out = args.out / f"labels_{who}.jsonl"
        out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{out}  {len(rows)} rows")
    (args.out / "import_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
