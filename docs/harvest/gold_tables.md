# Tables 2, 3 and 5 on the human gold set

**2027-01-02** · `generate_fp05_n100_guided_v4`, 50 dev questions, 526 cited claims, 637 claim-span
pairs, majority of three annotators · `scripts/gold_tables.py` → `gold_tables.json` · intervals
resample questions (10,000 draws; 1,000 for α and for Table 5)

## Table 2 — the headline contrast with humans as φ

| System | Citation P | Citation R | Citation F1 | 95% CI |
|---|---|---|---|---|
| Joint | 0.919 | 0.761 | **0.833** | [0.780, 0.877] |
| Post-hoc | 0.948 | 0.657 | **0.776** | [0.719, 0.824] |
| Joint − post-hoc | −0.028 | +0.104 | **+0.057** | **[−0.008, +0.122]** |

**With human labels the joint advantage is smaller and its interval includes zero.** The direction is
the same as in the G2 result (MiniCheck φ, 99 questions: +0.140 [+0.075, +0.207]), but the gold set
alone does not establish C2.

- All of the advantage is in recall. Joint's precision is slightly lower.
- **Power.** The half-width is 0.065 on 50 questions. If the true gap is 0.057, about 65 questions
  would put its expected interval just above zero, and about 130 would give 80% power. The gold set was
  sized for the verifier (G3, G4), not for this contrast.
- **Exploratory, chosen after the result was seen:** if only `SUPPORTED` counts, and `PARTIAL` does
  not, the gap is +0.129 [+0.017, +0.234] (joint 0.611, post-hoc 0.482). The frozen rule in
  `CONTEXT.md` counts `PARTIAL` as supporting, and the frozen rule stays the reported one.
- Claims with three citations need a judgement on pairs of spans that the form did not ask for. Both
  extreme assumptions give the same table, so this gap in the form has no effect.
- A separate script that reads the label files directly gives the same point values.

### MiniCheck inflates the gap

MiniCheck as φ on the **same 50 questions**, so the question sample is not a factor:

| MiniCheck cutoff | Joint F1 | Post-hoc F1 | Gap | Gap minus the human gap (paired) |
|---|---|---|---|---|
| 0.5 (default, used for G2) | 0.688 | 0.543 | +0.145 [+0.064, +0.227] | **+0.088 [+0.024, +0.146]** |
| 0.25 | 0.728 | 0.588 | +0.140 [+0.059, +0.224] | +0.083 [+0.021, +0.141] |
| 0.1 | 0.777 | 0.669 | +0.109 [+0.034, +0.185] | +0.052 [+0.001, +0.101] |
| 0.05 | 0.825 | 0.753 | +0.072 [+0.008, +0.135] | +0.015 [−0.036, +0.065] |

- The 50 questions are typical: MiniCheck gives +0.145 here and +0.140 on the 99.
- At its default cutoff MiniCheck rejects more of post-hoc's good claims than of joint's, and that makes
  the gap about 2.5 times the human one. **The +0.140 headline is biased upward by the verifier.**
- Near the cutoff that best fits the human labels (0.04 to 0.07, Table 3) the bias is not detectable.
  That cutoff was fitted on these labels, so a result at 0.05 on these questions is not independent
  evidence for C2. Used on other questions, such as the test split, it would be.
- The 157 pairs on concatenated spans were scored on a CPU. 24 cached pairs scored again there agree to
  within 3e-7.

## Table 3 — verifier quality (637 pairs)

| | AUROC | ECE | P / R / F1 at 0.5 | P / R / F1, tuned* | α vs. human majority* | mean α vs. each human* |
|---|---|---|---|---|---|---|
| MiniCheck | 0.882 [0.850, 0.913] | 0.239 | 0.961 / 0.568 / 0.714 | 0.843 / 0.824 / 0.833 | 0.576 | 0.566 [0.491, 0.642] |
| Opus 5.6 | 0.989 [0.983, 0.995] | 0.109 | 0.986 / 0.870 / 0.924 | 0.932 / 0.982 / 0.956 | 0.882 | 0.850 [0.811, 0.887] |
| Human–human | — | — | — | — | — | 0.860 [0.821, 0.896] |

\* Threshold chosen leave-one-question-out (MiniCheck 0.04 to 0.07, Opus 0.15 to 0.22).

- **C4 fails for MiniCheck:** its α against humans is 0.294 lower than human–human α [−0.370, −0.221].
  It holds for the judge: −0.010 [−0.041, +0.016].
- **MiniCheck is badly calibrated at its default 0.5.** It rejects 43% of the pairs that humans accept.
  The G2 recall values (0.510 and 0.362) use that cut, so they understate recall in both arms.

## Table 5 — error rates by stratum (union judgement)

| Stratum | claims | % SUPPORTED | % PARTIAL | % NOT_SUPPORTED | % CONTRADICTED | MiniCheck AUROC | Judge AUROC |
|---|---|---|---|---|---|---|---|
| Negation | 113 | 34.5 | 31.0 | 31.9 | 2.7 | 0.881 [0.819, 0.944] | 0.982 |
| Numerics | 73 | 32.9 | 42.5 | 20.5 | 4.1 | 0.859 [0.768, 0.937] | 1.000 |
| Scope | 38 | 23.7 | 44.7 | 31.6 | 0.0 | 0.903 [0.803, 0.973] | 0.989 |
| Remainder | 321 | 40.8 | 31.2 | 26.2 | 0.9 | 0.884 [0.849, 0.915] | 0.991 |

- **C9 is not supported by verifier quality:** MiniCheck's AUROC is about the same in every stratum, and
  the intervals overlap.
- `CONTRADICTED` is rare everywhere (3 negation claims, 3 numerics claims), so its rates are anecdotes.
- The strata come from lexical rules fixed before these numbers were read, and nobody has checked the
  rules by hand. Strata overlap, so the counts sum to more than 526.
