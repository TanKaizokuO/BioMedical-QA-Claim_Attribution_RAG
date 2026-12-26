#!/usr/bin/env python3
"""Build the labelling form, its Markdown copy, and the keyfile that de-blinds them.

One records JSONL in. Out: `annotate.html`, one self-contained form that all three annotators use
on one computer (ADR-0023); `annotation_sheet.md`, the same content as Markdown; and
`keyfile.jsonl`. The form and the sheet contain no system, model or run identity (ADR-0016 §4).
The keyfile is what joins a `unit_id` back to `(system, run_id, query_id, claim_id)`, and it stays
with the maintainer.

    uv run python scripts/build_annotation_ui.py --records docs/harvest/generate_fp05_n100_guided_v4.records.jsonl --questions 50

`--questions N` keeps the first N questions of the shared seeded order, which is an unbiased random
subsample (ADR-0016 §2). `--separate` builds one form per annotator instead, for people on
different computers; that is the only mode that can use `--collector-url` (ADR-0017).

Overwriting forms after annotation has begun is refused: a rebuilt form with a different order
silently invalidates §2, and `localStorage` progress is keyed by the order hash. Pass
`--force` only when nobody has started.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))

from biomedqa.annotate import (  # noqa: E402
    ANNOTATION_SEED,
    build_tasks,
    render_form,
    render_markdown,
    tasks_to_payload,
)
from biomedqa.schema import read_query_records  # noqa: E402

ANNOTATORS = ("a1", "a2", "a3")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", type=Path, required=True, help="records JSONL to draw claims from")
    ap.add_argument("--out", type=Path, default=_REPO / "annotation", help="output directory")
    ap.add_argument("--annotators", nargs="+", default=list(ANNOTATORS))
    ap.add_argument("--seed", type=int, default=ANNOTATION_SEED)
    ap.add_argument("--questions", type=int, default=None, help="keep only the first N questions of the order")
    ap.add_argument("--separate", action="store_true", help="one form per annotator, not one shared form")
    ap.add_argument(
        "--collector-url",
        default=None,
        help="LAN backup collector, e.g. http://a4000.local:8811 (needs --separate)",
    )
    ap.add_argument("--force", action="store_true", help="overwrite existing forms")
    args = ap.parse_args()
    if args.collector_url and not args.separate:
        ap.error("--collector-url needs --separate: a shared form would carry every annotator's token")
    if args.questions is not None and args.questions < 1:
        ap.error("--questions must be at least 1")

    records = list(read_query_records(args.records))
    tasks, keyfile = build_tasks(records, seed=args.seed)
    if args.questions is not None:
        tasks = tasks[: args.questions]
        keyfile = [row for row in keyfile if row["order_index"] < args.questions]
    if not tasks:
        print("no claims with citations in this records file — nothing to annotate", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    forms: dict[Path, str | list[str]] = (
        {args.out / f"annotate_{a}.html": a for a in args.annotators}
        if args.separate
        else {args.out / "annotate.html": list(args.annotators)}
    )
    existing = [p for p in forms if p.exists()]
    if existing and not args.force:
        print(f"refusing to overwrite {len(existing)} existing form(s); pass --force", file=sys.stderr)
        return 1

    order_hash = tasks_to_payload(tasks, "-", seed=args.seed)["order_hash"]
    for path, who in forms.items():
        html = render_form(tasks, who, seed=args.seed, collector_url=args.collector_url)
        if order_hash not in html:
            raise SystemExit(f"{path.name} does not carry the shared order hash")
        path.write_text(html, encoding="utf-8")

    sheet_path = args.out / "annotation_sheet.md"
    sheet_path.write_text(render_markdown(tasks), encoding="utf-8")

    key_path = args.out / "keyfile.jsonl"
    with open(key_path, "w", encoding="utf-8") as fh:
        for row in keyfile:
            fh.write(json.dumps(row, sort_keys=True) + "\n")

    claims = sum(len(t.claims) for t in tasks)
    spans = sum(len(c.spans) for t in tasks for c in t.claims)
    print(f"questions     {len(tasks)}")
    print(f"claims        {claims}  ({claims / len(tasks):.2f} per question)")
    print(f"span labels   {spans}  + {claims} union judgements, per annotator")
    print(f"order hash    {order_hash}")
    for path, who in forms.items():
        print(f"form          {path}  ({who if isinstance(who, str) else ', '.join(who)})")
    print(f"sheet         {sheet_path}")
    print(f"keyfile       {key_path}  — do not show this to annotators")
    print(f"collector     {args.collector_url or '(none — forms are offline-only)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
