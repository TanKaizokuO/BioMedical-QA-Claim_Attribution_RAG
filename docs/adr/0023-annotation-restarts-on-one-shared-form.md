# ADR-0023 — Annotation restarts from zero, on one shared form

**Status:** Accepted, **amended 2027-01-02** (decisions 1 and 5, see the end) · **Date:** 2026-12-27 · **Decided in:** maintainer decision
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

---

## Amendment 1, 2027-01-02 — earlier labels are carried over, and the sheet is a label source

**Decided in:** maintainer decision, after the three completed sheets arrived.

### What changes

1. **Decision 1 no longer discards all earlier labels.** The annotators re-annotated from
   **2026-09-29**. Labels from that work, for claims that are also in the new set, are carried over.
   They were copied into the sheets by hand, because the old form has different unit ids. The
   remaining claims were labelled on 2027-01-02.
2. **Decision 5 no longer makes the sheet reading-only.** The three completed sheets are the source
   of the gold labels. `scripts/import_annotation_sheets.py` checks each sheet line by line against a
   fresh render and writes `docs/harvest/annotation/labels_{a1,a2,a3}.jsonl`.
3. **Decision 6 stands: no LLM pre-labelling.** The maintainer states that humans made every tag and
   that AI assistance was used only to write the free-text notes. No reported number uses the notes.

Decisions 2, 3 and 4 do not change. All three sheets are complete for the same 50 questions of the new
order (`7d4481042b70`), so the set is still a prefix of a seeded order (ADR-0016 §2).

### What was known when this was decided

**α had already been read.** It was computed on the three sheets (0.859 on the binary collapse, over
637 claim-span pairs) before this amendment was written. The original argument, that the restart is
not a selection on the result, therefore does not cover the decision to keep the earlier labels. No
label was changed or dropped after α was read.

### What the paper must state

- Annotation ran from 2026-09-29 to 2027-01-02, in two sittings on two forms, and part of it was
  copied by hand.
- The notes were written with AI assistance, and the tags were not.

### Limits of the evidence

1. **The dates, the split and the AI statement are maintainer reports.** No export from the September
   form is in the repo, so no per-question time supports them. The maintainer puts the carried-over
   share at about 60%. The repo bounds it: 288 of the 526 claims (55%) are in the first 50 questions
   of the old order.
2. **The last part was fast.** The blank sheets were created at 11:48 on 2027-01-02 and the completed
   files are dated 14:05. That allows about 35 seconds for each of the other 238 claims, against the
   2.5 to 4 minutes that ADR-0016 §1 implies.
3. **α does not differ much between the parts:** 0.879 on the 288 claims, 0.829 on the 238.
4. **No export of the September form can be made.** The maintainer reports that all of its data is
   deleted (2027-01-02), so item 1 cannot be settled and the paper must state it as a limitation.
