#!/usr/bin/env python3
"""Tables 2, 3 and 5 on the human gold set — 50 questions, three annotators, majority vote.

    uv run python scripts/gold_tables.py --records docs/harvest/generate_fp05_n100_guided_v4.verifier_scored.records.jsonl --annotations docs/harvest/annotation/labels_a1.jsonl docs/harvest/annotation/labels_a2.jsonl docs/harvest/annotation/labels_a3.jsonl --keyfile annotation/keyfile.jsonl --judge docs/harvest/g3_judge_opus56.calls.jsonl --minicheck-pairs docs/harvest/gold_minicheck_pairs.jsonl --out docs/harvest/gold_tables.json

* **Table 2** — joint against post-hoc citation F1 with the annotators as φ, and with MiniCheck as φ on
  the same questions. The second needs MiniCheck on concatenated spans, which the cached run does not
  hold; `--score-missing` scores those pairs on this machine and appends them to `--minicheck-pairs`.
* **Table 3** — verifier quality. The tuned threshold is chosen leave-one-question-out, so no claim is
  scored at a threshold its own label helped to pick.
* **Table 5** — error rates by stratum (`scoring/strata.py`).
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))

from biomedqa.annotate import ingest_annotations  # noqa: E402
from biomedqa.schema import HumanLabel, SupportLabel, System, VerifierScore, read_query_records  # noqa: E402
from biomedqa.scoring.agreement import krippendorff_alpha_binary  # noqa: E402
from biomedqa.scoring.calibration import (  # noqa: E402
    auroc,
    bootstrap_ci,
    ece,
    join_scores_and_labels,
    threshold_sweep,
)
from biomedqa.scoring.citation import _spans, citation_f1, human_phi, pooled_citation_f1  # noqa: E402
from biomedqa.scoring.strata import error_rates_by_stratum, stratify  # noqa: E402
from biomedqa.verify import MINICHECK_DEFAULT_THRESHOLD, phi_from_scores  # noqa: E402

MINICHECK = "lytang/MiniCheck-Flan-T5-Large"
ARMS = (System.JOINT, System.POST_HOC)
#: MiniCheck cutoffs for the gap-against-humans read: its default, and points down to the tuned range.
SWEEP = (0.05, 0.1, 0.25, 0.5, 0.75)
#: Spans with a cached score that are scored again here, to show that this machine agrees.
N_PARITY = 24


def contrast(rows: dict[System, dict[str, dict]], n_boot: int) -> dict:
    """P/R/F1 per arm and the paired F1 gap, resampling questions."""
    qids = sorted(rows[System.JOINT])
    f1 = lambda arm, drawn: pooled_citation_f1(rows[arm][q] for q in drawn)["f1"]  # noqa: E731
    boot = lambda stat: bootstrap_ci(qids, stat, clusters=qids, n_boot=n_boot)  # noqa: E731
    out = {a.value: {**pooled_citation_f1(rows[a].values()), "f1_ci": boot(lambda d, a=a: f1(a, d))} for a in ARMS}
    out["joint_minus_post_hoc"] = boot(lambda d: f1(System.JOINT, d) - f1(System.POST_HOC, d))
    return out


def excess_gap(model: dict, human: dict, n_boot: int) -> dict:
    """The F1 gap under a model φ, and how far it exceeds the gap under human φ, paired by question."""
    qids = sorted(human[System.JOINT])

    def gap(rows, drawn) -> float:
        joint, post_hoc = (pooled_citation_f1(rows[a][q] for q in drawn)["f1"] for a in ARMS)
        return joint - post_hoc

    return {"gap": bootstrap_ci(qids, lambda d: gap(model, d), clusters=qids, n_boot=n_boot),
            "minus_human_gap": bootstrap_ci(qids, lambda d: gap(model, d) - gap(human, d), clusters=qids, n_boot=n_boot)}


def prf(pairs) -> dict[str, float]:
    """P/R/F1 of `(predicted, truth)` pairs, with *supported* as the positive class."""
    tp = sum(p and t for p, t in pairs)
    precision, recall = tp / max(1, sum(p for p, _ in pairs)), tp / max(1, sum(t for _, t in pairs))
    return {"precision": precision, "recall": recall, "f1": 2 * precision * recall / max(1e-12, precision + recall),
            "accuracy": sum(p == t for p, t in pairs) / len(pairs)}


def alpha(a: list[bool], b: list[bool]) -> float:
    """Krippendorff's α between two binary raters, through the same code as G4."""
    def label(who: str, x: bool) -> HumanLabel:
        return HumanLabel(who, SupportLabel.SUPPORTED if x else SupportLabel.NOT_SUPPORTED, True)
    return krippendorff_alpha_binary([[label("x", x), label("y", y)] for x, y in zip(a, b, strict=True)])


def verifier_row(joined, n_boot: int) -> dict:
    scores, truth = [j.score for j in joined], [j.is_supporting for j in joined]
    qids = [j.question_id for j in joined]
    chosen = {}
    for q in set(qids):
        rest = [(s, t) for s, t, k in zip(scores, truth, qids, strict=True) if k != q]
        chosen[q] = max(threshold_sweep(*map(list, zip(*rest))), key=lambda r: r["f1"])["threshold"]
    tuned = [s >= chosen[q] for s, q in zip(scores, qids, strict=True)]
    fixed = [s >= MINICHECK_DEFAULT_THRESHOLD for s in scores]
    raters = {h.annotator_id: [] for h in joined[0].raw_labels}
    for j in joined:
        for h in j.raw_labels:
            raters[h.annotator_id].append(h.support_label.is_supporting)
    units = list(zip(scores, truth, tuned, *raters.values(), strict=True))
    pairs = list(itertools.combinations(range(3, 3 + len(raters)), 2))
    col = lambda us, i: [u[i] for u in us]  # noqa: E731

    def versus_humans(us) -> float:
        return sum(alpha(col(us, 2), col(us, i)) for i in range(3, 3 + len(raters))) / len(raters)

    def among_humans(us) -> float:
        return sum(alpha(col(us, i), col(us, k)) for i, k in pairs) / len(pairs)

    boot = lambda stat, n: bootstrap_ci(units, stat, clusters=qids, n_boot=n)  # noqa: E731
    return {
        "n_pairs": len(units),
        "auroc": boot(lambda us: auroc(col(us, 0), col(us, 1)), n_boot),
        "ece": ece(scores, truth)["ece"],
        "at_0.5": {**prf(list(zip(fixed, truth))), "alpha_vs_majority": alpha(fixed, truth)},
        "tuned_leave_one_question_out": {**prf(list(zip(tuned, truth))), "alpha_vs_majority": alpha(tuned, truth),
                                         "thresholds": [min(chosen.values()), max(chosen.values())]},
        "alpha_vs_each_human_mean": boot(versus_humans, 1000),
        "alpha_human_human_mean": boot(among_humans, 1000),
        "alpha_gap": boot(lambda us: versus_humans(us) - among_humans(us), 1000),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("records", "keyfile", "judge", "minicheck-pairs", "out"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    ap.add_argument("--annotations", type=Path, nargs="+", required=True)
    ap.add_argument("--score-missing", action="store_true")
    ap.add_argument("--n-boot", type=int, default=10_000)
    args = ap.parse_args()

    records = list(read_query_records(args.records))
    gold = {r["query_id"] for r in ingest_annotations(args.annotations, args.keyfile, records)}
    records = [r for r in records if r.query_id in gold and r.system in ARMS]
    calls = [json.loads(line) for line in args.judge.read_text(encoding="utf-8").splitlines()]
    (model,) = {c["model"] for c in calls}
    judged = {(c["query_id"], c["system"], c["claim_id"], c["citation_index"]): c["score"] for c in calls}

    # MiniCheck φ: cached single spans, plus the concatenations scored on this machine.
    scores: dict[tuple[str, str], float] = {}
    needed: dict[tuple[str, str], None] = {}
    for r in records:
        passages = {p.passage_id: p.text for p in r.retrieved if p.text is not None}
        for claim in r.claims:
            cached = [v.score for v in claim.verifier_scores if v.name == MINICHECK]
            scores.update({(s, claim.text): v for s, v in zip(_spans(claim, passages), cached, strict=True)})
            claim.verifier_scores += [VerifierScore(f"judge:{model}", judged[r.query_id, r.system.value, claim.claim_id, i])
                                      for i in range(len(claim.citations))]
    single = list(scores)
    if args.minicheck_pairs.exists():
        for line in args.minicheck_pairs.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if not row["parity_check"]:
                scores[row["premise"], row["hypothesis"]] = row["score"]

    def ask_all(premise: str, hypothesis: str) -> bool:
        needed.setdefault((premise, hypothesis))
        return False

    citation_f1(records, ask_all)
    missing = [p for p in needed if p not in scores]
    if missing and args.score_missing:
        from biomedqa.verify import MiniCheckVerifier, score_map

        check = single[:: max(1, len(single) // N_PARITY)][:N_PARITY]
        got = score_map(missing + check, MiniCheckVerifier(batch_size=8))
        with open(args.minicheck_pairs, "a", encoding="utf-8") as fh:
            for group, parity in ((missing, False), (check, True)):
                for p in group:
                    row = {"premise": p[0], "hypothesis": p[1], "score": got[p], "parity_check": parity,
                           **({"cached_score": scores[p]} if parity else {})}
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print("largest difference from the cached score:", max(abs(got[p] - scores[p]) for p in check))
        scores.update({p: got[p] for p in missing})
        missing = []

    def rows(phi_of) -> dict[System, dict[str, dict]]:
        return {a: {r.query_id: citation_f1([r], phi_of(r)) for r in records if r.system is a} for a in ARMS}

    table2 = {
        "human": contrast(rows(lambda r: human_phi(r, unjudged=False)), args.n_boot),
        "human_if_every_unjudged_pair_suffices": contrast(rows(lambda r: human_phi(r, unjudged=True)), args.n_boot),
        "minicheck_at_0.5": None if missing else contrast(
            rows(lambda r: phi_from_scores(scores, MINICHECK_DEFAULT_THRESHOLD)), args.n_boot),
    }
    sweep = {} if missing else {
        str(t): excess_gap(rows(lambda r, t=t: phi_from_scores(scores, t)),
                           rows(lambda r: human_phi(r, unjudged=False)), min(args.n_boot, 3000)) for t in SWEEP}
    table3 = {name: verifier_row(join_scores_and_labels(records, verifier_name=name), args.n_boot)
              for name in (MINICHECK, f"judge:{model}")}

    table5 = error_rates_by_stratum(records)
    for stratum, members in stratify(records).items():
        inside = {(r.query_id, r.system, c.claim_id) for r, c in members}
        for name in table3:
            joined = []
            for r in records:
                kept = [c for c in r.claims if (r.query_id, r.system, c.claim_id) in inside]
                if kept:
                    sub = type(r)(run_id=r.run_id, query_id=r.query_id, question=r.question, system=r.system, seed=r.seed, claims=kept)
                    joined += join_scores_and_labels([sub], verifier_name=name)
            labels = [j.is_supporting for j in joined]
            key = "auroc_minicheck" if name == MINICHECK else "auroc_judge"
            table5[stratum]["n_pairs"] = len(joined)
            table5[stratum][key] = (
                bootstrap_ci([(j.score, j.is_supporting) for j in joined], lambda u: auroc([a for a, _ in u], [b for _, b in u]),
                             clusters=[j.question_id for j in joined], n_boot=1000)
                if 5 <= sum(labels) <= len(labels) - 5 else None)

    out = {"n_questions": len(gold), "table2": table2, "minicheck_gap_by_threshold": sweep, "table3": table3, "table5": table5,
           "minicheck_pairs_missing": len(missing)}
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    ci = lambda c: f"{c['point']:+.3f} [{c['lower']:+.3f}, {c['upper']:+.3f}]"  # noqa: E731
    for name, t in table2.items():
        if t:
            for a in ARMS:
                v = t[a.value]
                print(f"T2 {name:40} {a.value:9} P {v['precision']:.3f} R {v['recall']:.3f} F1 {ci(v['f1_ci'])}")
            print(f"T2 {name:40} gap       {ci(t['joint_minus_post_hoc'])}")
    for t, v in sweep.items():
        print(f"T2 MiniCheck at {t}: gap {ci(v['gap'])}  minus human gap {ci(v['minus_human_gap'])}")
    for name, v in table3.items():
        print(f"T3 {name}: AUROC {ci(v['auroc'])} ECE {v['ece']:.3f}")
        for k in ("at_0.5", "tuned_leave_one_question_out"):
            print("   ", k, {m: x if isinstance(x, list) else round(x, 3) for m, x in v[k].items()})
        for k in ("alpha_vs_each_human_mean", "alpha_human_human_mean", "alpha_gap"):
            print("   ", k, ci(v[k]))
    for s, v in table5.items():
        print("T5", s, {k: (ci(x) if isinstance(x, dict) else round(x, 3) if isinstance(x, float) else x) for k, x in v.items()})
    print("MiniCheck pairs not scored:", len(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
