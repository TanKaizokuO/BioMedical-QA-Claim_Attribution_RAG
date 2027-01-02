# C2 with the Opus 5.6 judge as φ — plan and result

## Plan (committed 2027-01-02, before any judge score outside the gold spans existed)

**Why.** MiniCheck at 0.5 inflates the joint-vs-post-hoc gap (`gold_tables.md`), and the human labels
cover only 50 questions. The judge agrees with humans almost as well as humans agree with each other
(α 0.850 against 0.860), so it is the better automatic φ for this contrast.

- **Records:** `generate_fp05_n100_guided_v4`, the 99 paired dev questions of the G2 result.
- **φ:** `claude-opus-5-6`, same prompt as G3, *supported* if the score is ≥ **0.15**. That cutoff has
  the highest F1 against the human majority on the 637 gold spans, and it does not change after this.
- **Primary number:** the joint − post-hoc citation F1 gap on all 99 questions, 95% question-clustered
  bootstrap, 10,000 draws. C2 is supported on dev if the interval excludes zero.
- **Secondary:** (a) the 50 questions without labels, which did not help to set the cutoff; (b) the gap
  on the gold questions against the human gap, which shows any bias of the judge; (c) a corrected
  estimate: the judge gap on 99, plus the human gap minus the judge gap on the gold questions; (d) the
  gap at other cutoffs.
- **Every one of these is reported, whatever it shows.** What was already known: the human gap on 50
  questions, +0.057 [−0.008, +0.122].
- **Pairing:** G2 dropped question 25982163 (no joint claims), and it is a gold question, so 49 gold
  questions are in this comparison. The human gap is computed again on those 49.
- **Calls:** 1,558 pairs, of which 617 were scored for G3 and are reused; 941 are new.
- **Limits:** dev questions, one seed, and prompts that were developed on them. This is not the test
  split.

## Result

Run 2027-01-02 after the plan commit (`452caa7`): 941 new calls, 3 of which used thinking tokens.
Full output: `c2_judge_opus56.json`; raw replies: `c2_judge_opus56.calls.jsonl`.

| Population | Joint P / R / F1 | Post-hoc P / R / F1 | Gap | 95% CI |
|---|---|---|---|---|
| **All 99 (primary)** | 0.919 / 0.776 / **0.841** | 0.940 / 0.648 / **0.767** | **+0.074** | **[+0.029, +0.122]** |
| 50 without labels | 0.910 / 0.756 / 0.826 | 0.952 / 0.613 / 0.746 | +0.081 | [+0.015, +0.150] |
| 49 gold | 0.928 / 0.794 / 0.856 | 0.929 / 0.680 / 0.785 | +0.071 | [+0.007, +0.134] |
| Corrected with the human labels | | | +0.066 | [+0.015, +0.116] |

- **C2 is supported on dev:** the primary interval excludes zero, and so does every secondary one. The
  50 questions that played no part in the cutoff give the same answer.
- **The gap is about half of the G2 value** (+0.140 with MiniCheck at 0.5). Quote +0.074.
- **No bias of the judge is detectable:** on the 49 gold questions its gap exceeds the human gap
  (+0.063) by +0.008 [−0.012, +0.031].
- **Cutoff:** the gap is positive at all seven cutoffs, from +0.070 at 0.05 to +0.097 at 0.5 and +0.132
  at 0.7. 0.15 is at the low end, so the choice did not favour C2.
- The whole advantage is recall (+0.128). Joint's precision is 0.021 lower.
- **Run selection is not removed.** `v4` has the largest MiniCheck gap of the nine dev runs (README), so
  its gap can be optimistic under any φ. Only the test split settles that.
- The intervals do not include the uncertainty of the cutoff itself. The human labels alone still
  include zero (`gold_tables.md`).
