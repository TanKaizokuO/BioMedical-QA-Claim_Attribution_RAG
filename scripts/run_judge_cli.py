#!/usr/bin/env python3
"""Score the gold (claim, cited span) pairs with the frontier judge through the Claude Code CLI.

    uv run python scripts/run_judge_cli.py --records docs/harvest/generate_fp05_n100_guided_v4.records.jsonl --annotations docs/harvest/annotation/labels_a1.jsonl docs/harvest/annotation/labels_a2.jsonl docs/harvest/annotation/labels_a3.jsonl --keyfile annotation/keyfile.jsonl --out docs/harvest/g3_judge_opus56

The CLI uses the operator's Claude subscription, so nothing is billed per call and no API key is
read. Writes `<out>.calls.jsonl` (one raw row per call, append-only, so an interrupted run resumes)
and `<out>.costs.jsonl` (`component="judge"` rows for `g3_report.py --costs`).

Two differences from `JudgeVerifier`, both forced by the CLI: it adds its own environment text
before the prompt, and it cannot cap the reply at 8 tokens. The prompt and the parser are the same.
Thinking is turned off and checked per call. The added text is measured with a one-token message and **excluded** from the priced
input tokens: an API caller would not pay for it, and counting it would inflate the judge's cost and
so flatter the verifier's cost ratio.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))

from biomedqa.annotate import ingest_annotations  # noqa: E402
from biomedqa.backends import _anthropic_usd  # noqa: E402
from biomedqa.config import VerifierConfig  # noqa: E402
from biomedqa.schema import CostRecord, read_query_records, write_jsonl  # noqa: E402
from biomedqa.scoring.citation import _span_text  # noqa: E402
from biomedqa.verify import JUDGE_TEMPLATE, parse_judge_score  # noqa: E402

SYSTEM_PROMPT = "Follow the instructions in the message."
CALIBRATION_MESSAGE = "x"  # one token
#: `MAX_THINKING_TOKENS=0` alone did not stop Opus 5.6 from thinking (~90 tokens on hard pairs, for a
#: one-integer reply); with low effort it did. `thinking_tokens` is stored per call as the check.
EFFORT = "low"


def ask(prompt: str, model: str, cwd: str) -> dict:
    """One stateless call: no tools, no customisations, thinking off, subscription login only."""
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    env["MAX_THINKING_TOKENS"] = "0"
    cmd = ["claude", "-p", prompt, "--model", model, "--system-prompt", SYSTEM_PROMPT, "--tools", "",
           "--safe-mode", "--no-session-persistence", "--output-format", "json", "--effort", EFFORT]
    done = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=cwd,
                          stdin=subprocess.DEVNULL, timeout=120)
    try:
        reply = json.loads(done.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"claude exited {done.returncode}: {(done.stdout or done.stderr)[:300]}") from None
    if reply["is_error"]:
        raise RuntimeError(f"claude reported an error: {str(reply.get('result'))[:300]}")
    if set(reply["modelUsage"]) != {model}:
        raise RuntimeError(f"asked for {model}, served by {sorted(reply['modelUsage'])}")
    u = reply["usage"]
    return {
        "reply": reply["result"],
        "total_input_tokens": u["input_tokens"] + u["cache_creation_input_tokens"] + u["cache_read_input_tokens"],
        "output_tokens": u["output_tokens"],
        "thinking_tokens": u["output_tokens_details"]["thinking_tokens"],
        "wall_s": reply["duration_api_ms"] / 1000,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", type=Path, required=True)
    ap.add_argument("--annotations", type=Path, nargs="+", required=True)
    ap.add_argument("--keyfile", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True, help="output path prefix")
    ap.add_argument("--model", default=VerifierConfig().judge_model)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=None, help="score only the first N missing pairs")
    args = ap.parse_args()

    gold = {r["query_id"] for r in ingest_annotations(args.annotations, args.keyfile)}
    units = []
    for record in read_query_records(args.records):
        if record.query_id not in gold:
            continue
        passages = {p.passage_id: p.text for p in record.retrieved if p.text is not None}
        for claim in record.claims:
            for i, citation in enumerate(claim.citations):
                key = {"run_id": record.run_id, "query_id": record.query_id, "system": record.system.value,
                       "seed": record.seed, "claim_id": claim.claim_id, "citation_index": i}
                units.append((key, JUDGE_TEMPLATE.format(premise=_span_text(citation, passages), hypothesis=claim.text)))

    calls_path = Path(f"{args.out}.calls.jsonl")
    ident = ("run_id", "query_id", "system", "seed", "claim_id", "citation_index")
    done: dict[tuple, dict] = {}
    if calls_path.exists():
        for line in calls_path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["model"] != args.model:
                print(f"{calls_path} holds calls to {row['model']}, not {args.model}", file=sys.stderr)
                return 1
            done[tuple(row[k] for k in ident)] = row
    todo = [u for u in units if tuple(u[0][k] for k in ident) not in done][: args.limit]
    print(f"gold questions {len(gold)}  pairs {len(units)}  done {len(done)}  to do {len(todo)}", flush=True)

    lock, stop, t0 = threading.Lock(), threading.Event(), time.time()
    with tempfile.TemporaryDirectory(prefix="judge-") as cwd:  # no project path in the added text
        overhead = ask(CALIBRATION_MESSAGE, args.model, cwd)["total_input_tokens"] - 1 if todo else 0

        def score(unit: tuple[dict, str]) -> None:
            if stop.is_set():
                return
            key, prompt = unit
            try:
                got = ask(prompt, args.model, cwd)
                row = {**key, "model": args.model, "effort": EFFORT, **got, "cli_overhead_tokens": overhead,
                       "score": parse_judge_score(got["reply"])}
            except Exception as err:  # a limit or a bad reply stops the run; the rest resumes later
                stop.set()
                print(f"STOPPED at {key}: {err}", file=sys.stderr, flush=True)
                return
            with lock, open(calls_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                done[tuple(row[k] for k in ident)] = row
                if len(done) % 50 == 0:
                    print(f"{len(done)}/{len(units)}  {time.time() - t0:.0f}s", flush=True)

        with ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(score, todo))

    if len(done) < len(units):
        print(f"incomplete: {len(done)}/{len(units)}; run again to resume", file=sys.stderr)
        return 1
    costs = []
    for key, _ in units:
        row = done[tuple(key[k] for k in ident)]
        tokens = row["total_input_tokens"] - row["cli_overhead_tokens"]
        costs.append(CostRecord(run_id=row["run_id"], query_id=row["query_id"], component="judge",
                                backend=f"anthropic:{args.model}", input_tokens=tokens,
                                output_tokens=row["output_tokens"],
                                usd=_anthropic_usd(args.model, tokens, row["output_tokens"]), wall_s=row["wall_s"]))
    write_jsonl(Path(f"{args.out}.costs.jsonl"), costs)
    usd = sum(c.usd for c in costs)
    thought = sum(r["thinking_tokens"] > 0 for r in done.values())
    print(f"calls that used thinking tokens: {thought}")
    print(f"complete: {len(costs)} pairs, ${usd:.4f} at list price, ${usd / len(costs):.6f} per pair")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
