#!/usr/bin/env python3
"""Joint against post-hoc citation F1 with the Opus 5.6 judge as φ, on every paired dev question.

    uv run python scripts/judge_citation_f1.py --records docs/harvest/generate_fp05_n100_guided_v4.verifier_scored.records.jsonl --annotations docs/harvest/annotation/labels_a1.jsonl docs/harvest/annotation/labels_a2.jsonl docs/harvest/annotation/labels_a3.jsonl --keyfile annotation/keyfile.jsonl --gold-calls docs/harvest/g3_judge_opus56.calls.jsonl --out docs/harvest/c2_judge_opus56

The plan, with its cutoff, was committed before any score outside the gold spans existed:
`docs/harvest/c2_judge_opus56.md`. Calls go through the subscription (`run_judge_cli.ask`), and
`<out>.calls.jsonl` is append-only, so an interrupted run resumes. Gold spans already scored for G3
are reused. `--dry-run` prints the number of calls and the cutoff, and calls nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_REPO / "src"), str(_REPO / "scripts")]

from citation_contrast import pair_queries  # noqa: E402
from run_judge_cli import CALIBRATION_MESSAGE, EFFORT, ask  # noqa: E402

from biomedqa.annotate import ingest_annotations  # noqa: E402
from biomedqa.config import VerifierConfig  # noqa: E402
from biomedqa.schema import System, read_query_records  # noqa: E402
from biomedqa.scoring.calibration import bootstrap_ci  # noqa: E402
from biomedqa.scoring.citation import _spans, citation_f1, human_phi, pooled_citation_f1  # noqa: E402
from biomedqa.verify import JUDGE_TEMPLATE, parse_judge_score, phi_from_scores  # noqa: E402

ARMS = (System.JOINT, System.POST_HOC)
#: The cutoff with the highest F1 against the human majority on the 637 gold spans (G3 calls).
CUTOFF = 0.15
SWEEP = (0.05, 0.1, 0.15, 0.2, 0.3, 0.5, 0.7)


def key_of(pair: tuple[str, str]) -> str:
    return hashlib.sha256(json.dumps(pair, ensure_ascii=False).encode()).hexdigest()[:24]


def run_calls(todo: list[tuple[str, str]], path: Path, model: str, workers: int) -> bool:
    """Score `todo`, one appended row per call. `False` if a limit or a bad reply stopped the run."""
    lock, stop, t0, n = threading.Lock(), threading.Event(), time.time(), 0
    with tempfile.TemporaryDirectory(prefix="judge-") as cwd:
        overhead = ask(CALIBRATION_MESSAGE, model, cwd)["total_input_tokens"] - 1

        def score(pair: tuple[str, str]) -> None:
            nonlocal n
            if stop.is_set():
                return
            try:
                got = ask(JUDGE_TEMPLATE.format(premise=pair[0], hypothesis=pair[1]), model, cwd)
                row = {"pair": key_of(pair), "model": model, "effort": EFFORT, **got,
                       "cli_overhead_tokens": overhead, "score": parse_judge_score(got["reply"])}
            except Exception as err:
                stop.set()
                print(f"STOPPED: {err}", file=sys.stderr, flush=True)
                return
            with lock, open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                n += 1
                if n % 100 == 0:
                    print(f"{n}/{len(todo)}  {time.time() - t0:.0f}s", flush=True)

        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(score, todo))
    return not stop.is_set()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("records", "keyfile", "gold-calls", "out"):
        ap.add_argument(f"--{name}", type=Path, required=True)
    ap.add_argument("--annotations", type=Path, nargs="+", required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--n-boot", type=int, default=10_000)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    model = VerifierConfig().judge_model

    records = list(read_query_records(args.records))
    gold = {r["query_id"] for r in ingest_annotations(args.annotations, args.keyfile, records)}
    paired, dropped = pair_queries(records)
    arms = {System.JOINT: {j.query_id: j for j, _ in paired}, System.POST_HOC: {p.query_id: p for _, p in paired}}
    everyone = sorted(arms[System.JOINT])

    needed: dict[tuple[str, str], None] = {}

    def ask_all(premise: str, hypothesis: str) -> bool:
        needed.setdefault((premise, hypothesis))
        return False

    citation_f1([r for a in ARMS for r in arms[a].values()], ask_all)

    scores: dict[tuple[str, str], float] = {}
    spans = {}
    for r in records:
        passages = {p.passage_id: p.text for p in r.retrieved if p.text is not None}
        for c in r.claims:
            spans[r.query_id, r.system.value, c.claim_id] = (c.text, _spans(c, passages))
    for line in args.gold_calls.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        text, cited = spans[row["query_id"], row["system"], row["claim_id"]]
        scores[cited[row["citation_index"]], text] = row["score"]
    reused = sum(p in scores for p in needed)

    calls_path = Path(f"{args.out}.calls.jsonl")
    by_key = {key_of(p): p for p in needed}
    calls = [json.loads(x) for x in calls_path.read_text(encoding="utf-8").splitlines()] if calls_path.exists() else []
    if any(c["model"] != model for c in calls):
        raise SystemExit(f"{calls_path} holds calls to another model")
    scores.update({by_key[c["pair"]]: c["score"] for c in calls})
    todo = [p for p in needed if p not in scores]
    print(f"questions {len(everyone)} (gold {len(gold & set(everyone))}), dropped {dropped}; "
          f"pairs {len(needed)}, reused {reused}, to call {len(todo)}; cutoff {CUTOFF}", flush=True)
    if args.dry_run:
        return 0
    if todo:
        if not run_calls(todo, calls_path, model, args.workers):
            return 1
        calls = [json.loads(x) for x in calls_path.read_text(encoding="utf-8").splitlines()]
        scores.update({by_key[c["pair"]]: c["score"] for c in calls})

    def rows(phi_of) -> dict:
        return {a: {q: citation_f1([r], phi_of(r)) for q, r in arms[a].items()} for a in ARMS}

    def gap(table: dict, drawn) -> float:
        joint, post_hoc = (pooled_citation_f1(table[a][q] for q in drawn)["f1"] for a in ARMS)
        return joint - post_hoc

    def boot(qids, stat) -> dict:
        return bootstrap_ci(qids, stat, clusters=qids, n_boot=args.n_boot)

    judge = rows(lambda r: phi_from_scores(scores, CUTOFF))
    labelled = [q for q in everyone if q in gold]
    unlabelled = [q for q in everyone if q not in gold]
    human = {a: {q: citation_f1([arms[a][q]], human_phi(arms[a][q], unjudged=False)) for q in labelled} for a in ARMS}

    def corrected(drawn) -> float:
        inside = [q for q in drawn if q in gold]
        return gap(judge, drawn) + gap(human, inside) - gap(judge, inside)

    def view(qids) -> dict:
        return {"n_questions": len(qids), **{a.value: pooled_citation_f1(judge[a][q] for q in qids) for a in ARMS},
                "gap": boot(qids, lambda d: gap(judge, d))}

    report = {
        "judge": model, "cutoff": CUTOFF, "n_calls": len(calls), "n_reused": reused,
        "calls_with_thinking": sum(c["thinking_tokens"] > 0 for c in calls),
        "primary_all": view(everyone),
        "unlabelled_only": view(unlabelled),
        "gold_only": {**view(labelled), "human_gap": gap(human, labelled),
                      "judge_minus_human_gap": boot(labelled, lambda d: gap(judge, d) - gap(human, d))},
        "human_corrected_all": boot(everyone, corrected),
        "sweep": {str(t): gap(rows(lambda r, t=t: phi_from_scores(scores, t)), everyone) for t in SWEEP},
    }
    Path(f"{args.out}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
