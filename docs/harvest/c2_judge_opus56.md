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

*Not run yet.*
