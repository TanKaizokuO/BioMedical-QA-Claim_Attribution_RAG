#!/usr/bin/env python3
"""MiniCheck against the frontier judge on the gold set — AUROC, their paired gap, and the cost bar.

    uv run python scripts/g3_judge_report.py --records docs/harvest/generate_fp05_n100_guided_v4.verifier_scored.records.jsonl --annotations docs/harvest/annotation/labels_a1.jsonl docs/harvest/annotation/labels_a2.jsonl docs/harvest/annotation/labels_a3.jsonl --keyfile annotation/keyfile.jsonl --judge docs/harvest/g3_judge_opus56.calls.jsonl --costs docs/harvest/g3_judge_opus56.costs.jsonl --out docs/harvest/g3_judge_report.json

MiniCheck has no timing on an A4000 box yet, so there is no cost ratio here. What the judge's cost
does fix is the break-even: the most MiniCheck may cost per pair and still be 10× cheaper.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))

from biomedqa.annotate import ingest_annotations  # noqa: E402
from biomedqa.schema import VerifierScore, read_cost_records, read_query_records  # noqa: E402
from biomedqa.scoring.calibration import (  # noqa: E402
    G3_COST_RATIO_MIN,
    auroc,
    bootstrap_ci,
    join_scores_and_labels,
)

MINICHECK = "lytang/MiniCheck-Flan-T5-Large"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("records", "keyfile", "judge", "costs", "out"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    ap.add_argument("--annotations", type=Path, nargs="+", required=True)
    ap.add_argument("--n-boot", type=int, default=10_000)
    args = ap.parse_args()

    records = list(read_query_records(args.records))
    gold = {r["query_id"] for r in ingest_annotations(args.annotations, args.keyfile, records)}
    records = [r for r in records if r.query_id in gold]

    calls = [json.loads(line) for line in args.judge.read_text(encoding="utf-8").splitlines()]
    (model,) = {c["model"] for c in calls}
    judge = f"judge:{model}"
    by_unit = {(c["run_id"], c["query_id"], c["system"], c["seed"], c["claim_id"], c["citation_index"]): c for c in calls}
    for r in records:
        for claim in r.claims:
            for i in range(len(claim.citations)):
                call = by_unit[r.run_id, r.query_id, r.system.value, r.seed, claim.claim_id, i]
                claim.verifier_scores.append(VerifierScore(name=judge, score=call["score"], latency_s=call["wall_s"]))

    mini = join_scores_and_labels(records, verifier_name=MINICHECK)
    opus = join_scores_and_labels(records, verifier_name=judge)
    rows = [(m.score, o.score, m.is_supporting) for m, o in zip(mini, opus, strict=True)]
    clusters = [m.question_id for m in mini]

    def ci(stat) -> dict:
        return bootstrap_ci(rows, stat, clusters=clusters, n_boot=args.n_boot)

    def of(i: int):
        return lambda s: auroc([x[i] for x in s], [x[2] for x in s])

    costs = list(read_cost_records(args.costs))
    per_pair = sum(c.usd for c in costs) / len(costs)
    report = {
        "judge": model,
        "n_pairs": len(rows),
        "n_questions": len(gold),
        "auroc": {"minicheck": ci(of(0)), "judge": ci(of(1)), "minicheck_minus_judge": ci(lambda s: of(0)(s) - of(1)(s))},
        "judge_usd_total_at_list_price": per_pair * len(costs),
        "judge_usd_per_pair": per_pair,
        "judge_calls_with_thinking": sum(c["thinking_tokens"] > 0 for c in calls),
        "cost_ratio_min": G3_COST_RATIO_MIN,
        "break_even_usd_per_pair": per_pair / G3_COST_RATIO_MIN,
        "break_even_seconds_per_pair": {
            f"${rate:.2f}/GPU-hour": per_pair / G3_COST_RATIO_MIN / rate * 3600 for rate in (0.25, 0.50, 1.00)
        },
        "minicheck_timing": None,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
