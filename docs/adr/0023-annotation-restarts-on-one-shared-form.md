# ADR-0023 — Annotation restarts from zero, on one shared form

**Status:** Accepted · **Date:** 2026-12-27 · **Decided in:** maintainer decision
**Refines** ADR-0016 §4 (blinding) · **Supersedes** ADR-0017 for the shared form (no collector)

## Context

The first annotation pass was reported at question 40 of 50 on 2026-09-25. No export reached the
repo, and no agreement figure was computed from it. The three annotators now work on one computer,
the maintainer's, so one file per person no longer fits.

## Decision

1. **The first pass is discarded in full.** All three annotators start again at question 1. No label
   from it was read or scored, so the restart is not a selection on the result.
2. **A new seed, `ANNOTATION_SEED = 20261227`.** It gives a new question order, new unit ids and a
   new order hash (`7d4481042b70`). A label from the first pass cannot join the new keyfile.
3. **One shared form, `annotate.html`.** It asks who is labelling, then loads that person's pass
   only. Each pass has its own storage key, and changing the person reloads the page. The start
   screen shows names and the number of completed questions, never a label.
4. **50 questions, 526 claims.** This is the first half of the shared order, so ADR-0016 §2 holds.
   The Gate G4 bar of 250 claims is passed at question 25 (270 claims).
5. **`annotation_sheet.md` is a reading copy** with the same content as the form. Both are built from
   the same tasks and the same strings, and a test compares them. Labels are recorded in the form only.
6. **No LLM pre-labelling.** ADR-0006 stands.

## Weaknesses

1. **Blinding between annotators is now a convention.** Anyone at the computer can open another
   person's pass. ADR-0017 accepted the same weakness for the collector.
2. **One browser profile holds all three passes.** The start screen says when answers have not been
   downloaded. That download is the only backup.
3. **The annotators may remember claims from September.** The questions are partly the same. The
   order is new and three months have passed, but the paper must state the restart.
4. **Fewer questions than ADR-0016 planned** (50, not about 62), so the interval on α is wider.
