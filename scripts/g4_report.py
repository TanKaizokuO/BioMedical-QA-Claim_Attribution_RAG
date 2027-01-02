#!/usr/bin/env python3
"""Gate G4 verdict: claim count and Krippendorff's α over the triple-labelled set (ADR-0016 §3).

    uv run python scripts/g4_report.py --annotations docs/harvest/annotation/labels_a1.jsonl docs/harvest/annotation/labels_a2.jsonl docs/harvest/annotation/labels_a3.jsonl --keyfile annotation/keyfile.jsonl --out docs/harvest/g4_verdict.json

The gate population is the (claim, cited span) pair. α on the union judgement, the agreement on
well-formedness, and the decomposition-error rate by system are reported beside it and gate nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))

from biomedqa.annotate import ingest_annotations  # noqa: E402
from biomedqa.schema import HumanLabel  # noqa: E402
from biomedqa.scoring.agreement import gate_g4  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--annotations", type=Path, nargs="+", required=True)
    ap.add_argument("--keyfile", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    rows = ingest_annotations(args.annotations, args.keyfile)
    annotators = sorted({r["annotator_id"] for r in rows})
    units: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        units[r["unit_id"], r["citation_index"]].append(r)
    if short := [k for k, v in units.items() if len(v) != len(annotators)]:
        print(f"{len(short)} units lack a label from every annotator, e.g. {short[0]}", file=sys.stderr)
        return 1

    def gate(keys: list[tuple]) -> dict:
        labels = [
            [HumanLabel(r["annotator_id"], r["support_label"], r["claim_validity"], r["citation_index"]) for r in units[k]]
            for k in keys
        ]
        n_claims = len({k[0] for k in keys})
        return gate_g4(labels, n_claims=n_claims, clusters=[units[k][0]["query_id"] for k in keys])

    union = [k for k in units if k[1] is None]
    by_system: dict[str, dict] = {}
    for system in sorted({units[k][0]["system"] for k in union}):
        votes = [[r["claim_validity"] for r in units[k]] for k in union if units[k][0]["system"] == system]
        bad = sum(sum(v) * 2 < len(v) for v in votes)
        by_system[system] = {"claims": len(votes), "majority_not_well_formed": bad, "rate": bad / len(votes)}

    report = {
        "annotators": annotators,
        "gate": gate([k for k in units if k[1] is not None]),
        "union_judgement": gate(union),
        "well_formed_unanimous": sum(len({r["claim_validity"] for r in units[k]}) == 1 for k in union) / len(union),
        "decomposition_error": by_system,
    }
    report["union_judgement"].pop("passes", None)  # not the gate population
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    g = report["gate"]
    print(f"claims {g['n_claims']}  units {g['n_units']}  alpha {g['alpha_binary']:.4f}  G4 PASSES: {str(g['passes']).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
