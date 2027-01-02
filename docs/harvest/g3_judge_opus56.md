# G3 — MiniCheck against the Opus 5.6 judge on the gold set

**2027-01-02** · 50 questions, 637 (claim, cited span) pairs, label = majority of three annotators ·
`scripts/run_judge_cli.py`, `scripts/g3_judge_report.py` · judge decision: ADR-0024

| Scorer | AUROC | 95% CI (question-clustered, 50 clusters) |
|---|---|---|
| MiniCheck-Flan-T5-Large | 0.882 | [0.850, 0.913] |
| Claude Opus 5.6 | 0.989 | [0.983, 0.995] |
| MiniCheck − judge | **−0.107** | [−0.139, −0.078] |

- **MiniCheck meets the G3 AUROC bar (0.75) but does not match the judge.** The gap excludes zero, so
  the claim "the cheap verifier matches the expensive judge" (C4) cannot be made in that form.
- **Judge cost:** $0.5706 at list price for 637 pairs, $0.000896 per pair (mean 208 input tokens, 3
  output tokens; 2 of 637 calls used thinking tokens). Nothing was billed: the run used a subscription.
- **Break-even for the 10× bar:** MiniCheck must cost at most $0.0000896 per pair. That is 1.29 s per
  pair at $0.25 per GPU-hour, 0.64 s at $0.50, 0.32 s at $1.00.
- **Not measured:** MiniCheck's time per pair. Neither A4000 box was reachable on 2027-01-02, so G3
  has no cost ratio and stays open.

The judge was compared with the annotators as a check. Each annotator matches the other two, where
those two agree, on 94.1%, 96.8% and 98.5% of pairs. The judge does so on 95% to 96% (cut 0.3, chosen
after the fact, so descriptive only).
