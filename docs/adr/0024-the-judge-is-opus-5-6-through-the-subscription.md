# ADR-0024 — The judge is Claude Opus 5.6, called through the subscription

**Status:** Accepted · **Date:** 2027-01-02 · **Decided in:** maintainer decision
**Supersedes** ADR-0004 decision 1 (the judge model) · **Refines** the G3 judge run specification

## Context

ADR-0004 named Claude Opus 5 because it was the strongest model available in July 2026. Opus 5.5 and
5.6 now exist. C5 is a comparison with an expensive frontier judge, so an outdated judge would weaken
it. The maintainer also decided that the judge runs on the Claude subscription, not on a paid API key.

## Decision

1. **The judge is `claude-opus-5-6`.** The G3 thresholds do not change: AUROC ≥ 0.75, cost ratio ≥ 10×.
2. **It is called through the Claude Code CLI** by `scripts/run_judge_cli.py`, with the same prompt and
   parser as `JudgeVerifier`.
3. **The population is the gold set:** 50 questions, 637 (claim, cited span) pairs, not the 1,257 pairs
   of the full dev run. Only the gold set has human labels.
4. **Cost is the list price, not money spent:** $4 / $20 per million input / output tokens, which the
   CLI reports for this model. Opus 5 was $5 / $25, so the newer judge makes the 10× bar *harder*.

## What was known when this was decided

The human labels, α and the MiniCheck AUROC (0.882) had been read. **No Opus 5 judge score on the gold
set existed**, so the model was not chosen by comparing judge results.

## Weaknesses

1. **The CLI adds its own text before the prompt** (about 610 tokens: environment notes, no project
   content). It is excluded from the priced tokens, which is the conservative direction, but the
   judge did read it.
2. **The reply is not capped at 8 tokens.** Thinking is suppressed with `--effort low`, and the
   thinking tokens of every call are recorded.
3. **Judge wall-clock is not comparable with MiniCheck's.** ADR-0004 already reports the judge in
   tokens and dollars only.
4. **A closed model can change or be withdrawn.** The raw replies are committed for that reason.
