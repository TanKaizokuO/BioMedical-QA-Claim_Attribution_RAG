"""Annotation task construction and the offline labelling form (ADR-0016, ADR-0006).

Three annotators independently label the full gold set. This module owes them exactly two
things that ADR-0016 made load-bearing, and nothing else:

1. **One seeded question order, shared by all three** (§2). Any common prefix of the three
   passes is then an unbiased random subsample of the gold set, whatever point anyone stops
   at. `question_order()` is a pure function of the question ids and the seed, so the three
   task files are generated from the same call and are checked byte-identical in their order.
2. **Blinding** (§4). The annotator's file carries the question, the claim and the cited
   spans. System, model and run identity live in a separate keyfile, joined at scoring time.
   The primary annotator is the author; without this, α measures the author's memory.

Everything else is deliberately absent. `render_form()` emits one self-contained HTML file, for
one annotator or shared by all three (ADR-0023), that stores progress in `localStorage` and
downloads JSONL; it needs no server to be usable. `render_markdown()` emits the same content as a
Markdown sheet. ADR-0016 says a static form suffices and that this is "not a licence to build a tool";
a *dashboard* would let one annotator see another's judgements before finishing, which §4 forbids.

What the form does have, when `collector_url` is passed, is a **write-mostly sidecar**: every save
is also POSTed to a LAN collector (`scripts/annotation_collect.py`) so a cleared cache or a dead
laptop is recoverable and the maintainer can count progress without asking. It is strictly
additive — the form keeps `localStorage` as the primary store and keeps working when the collector
is down. Each form carries only its own annotator's token, so no form can read another's state,
and the keyfile never goes near the collector.

Claims with no citations (every `VANILLA` claim, by definition) carry no attribution judgement
and are not annotation units. They are dropped here, not silently labelled `NOT_SUPPORTED`.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from .config import canonical_hash
from .schema import Claim, HumanLabel, QueryRecord, SupportLabel

# The date the annotation restart was drawn (ADR-0023). Seeds in this repo record *when* a draw
# became immutable, the same convention as `data.SPLIT_SEED`. The first pass used 20260907; a new
# seed gives new unit ids and a new order hash, so a label from the discarded pass cannot join.
ANNOTATION_SEED = 20261227

TEMPLATE_PATH = Path(__file__).resolve().parent / "annotate.html"

# ---- What the annotator reads -----------------------------------------------------------------
# One source for the form and for the Markdown sheet, so the two cannot say different things.
# These strings are embedded in the blinded payload: they must not name a system or a run.

LABEL_DEFINITIONS: tuple[tuple[str, str], ...] = (
    ("SUPPORTED", "The evidence says the whole claim."),
    ("PARTIAL", "It says only part of the claim, or says it more weakly or more narrowly."),
    ("NOT_SUPPORTED", "It does not address the claim."),
    ("CONTRADICTED", "It says the opposite of the claim."),
)

VALIDITY_OPTIONS: tuple[tuple[str, str], ...] = (
    ("Well-formed", "A complete statement that can be checked on its own."),
    ("Not well-formed", "A fragment, a question, two claims in one, or an unclear \u201cit\u201d or \u201cthis\u201d."),
)

PROMPTS: dict[str, str] = {
    "validity": "Is the claim well-formed?",
    "span": "Does the highlighted text support the claim?",
    "union": "All the evidence together",
    "union_hint": "Read every highlight as one piece of evidence, then judge the claim again.",
    "union_single": "There is only one piece of evidence, so this follows your answer above. Change it if you need to.",
    "notes": "Notes (optional)",
    "empty_claim": "(This claim is empty.)",
}

GUIDE: tuple[dict[str, Any], ...] = (
    {
        "title": "The one rule",
        "text": [
            "Judge what the highlighted text says, not what is true. Use no outside knowledge.",
            "A claim can be false but SUPPORTED, because the text says it. A claim can be true but "
            "NOT_SUPPORTED, because the text does not say it.",
        ],
    },
    {
        "title": "The four tags",
        "table": {"head": ["Tag", "Meaning"], "rows": [list(row) for row in LABEL_DEFINITIONS]},
        "text": [
            "The hard choice is SUPPORTED or PARTIAL. Use PARTIAL when the text does not carry the "
            "whole claim. If you cannot decide between two tags, pick the weaker one and say why in "
            "the notes.",
        ],
    },
    {
        "title": "Examples",
        "table": {
            "head": ["Claim", "Highlighted text", "Tag", "Why"],
            "rows": [
                ["Metformin reduced HbA1c by 1.2%.", "Metformin reduced HbA1c by 1.2% at 12 weeks.",
                 "SUPPORTED", "The whole claim is there."],
                ["Metformin reduced HbA1c by 1.2%.", "Metformin reduced HbA1c.",
                 "PARTIAL", "The number is missing."],
                ["Metformin reduced HbA1c by 1.2%.", "Metformin reduced HbA1c by 0.4%.",
                 "PARTIAL", "A smaller effect is weaker, not opposite."],
                ["Metformin reduced HbA1c in all adults.", "Metformin reduced HbA1c in adults over 65.",
                 "PARTIAL", "The group is narrower than the claim."],
                ["Metformin reduced HbA1c.", "No effect on weight was observed.",
                 "NOT_SUPPORTED", "It is about a different result."],
                ["Metformin reduced HbA1c.", "Metformin did not reduce HbA1c.",
                 "CONTRADICTED", "It says the opposite."],
            ],
        },
    },
    {
        "title": "Three things to watch for",
        "text": [
            "Numbers: a different dose, duration, percentage or sample size is a different statement.",
            "Groups: \u201cin adults\u201d and \u201cin all patients\u201d are part of the claim.",
            "Strength: \u201cmay reduce\u201d is not \u201creduces\u201d, and \u201cwas associated with\u201d is not \u201ccauses\u201d.",
        ],
    },
    {
        "title": "Well-formed or not",
        "text": [
            "This asks only whether the sentence can be checked on its own. It is not about support. "
            "Always answer the evidence questions as well, even for a claim that is not well-formed.",
            "A claim that says the passages do not answer the question is well-formed.",
        ],
    },
    {
        "title": "All the evidence together",
        "text": [
            "Some claims have two or three pieces of evidence. After you judge each one, read them "
            "as one text and judge the claim again. Two PARTIAL pieces can add up to SUPPORTED: one "
            "gives the dose and the other gives the result.",
        ],
    },
    {
        "title": "Working on a shared computer",
        "text": [
            "Pick only your own name, and use Switch person when you stop. Do not look at another "
            "person\u2019s answers, and do not discuss a claim or its tag until all three of you have "
            "finished. Questions about the rules are welcome.",
            "Work in the order given. Your answers are saved in this browser after every click. "
            "Download a copy at the end of every session, and do not clear the browser data.",
        ],
    },
)

#: Row types in an annotator's exported JSONL. Question rows are what make a partial pass
#: separable from a half-finished question (ADR-0016 §2).
LABEL_ROW = "label"
QUESTION_ROW = "question"


@dataclass(slots=True)
class SpanTask:
    """One cited span, shown as a highlight inside the passage it was taken from."""

    citation_index: int
    passage_text: str
    char_start: int
    char_end: int


@dataclass(slots=True)
class ClaimTask:
    """One annotation unit: a claim and its cited spans, stripped of provenance."""

    unit_id: str
    text: str
    spans: list[SpanTask] = field(default_factory=list)


@dataclass(slots=True)
class QuestionTask:
    """One question's worth of work — the unit of ordering, stopping and completion."""

    question_uid: str
    order_index: int
    question: str
    claims: list[ClaimTask] = field(default_factory=list)


def question_order(question_ids: Iterable[str], *, seed: int = ANNOTATION_SEED) -> list[str]:
    """The one shared randomized question order (ADR-0016 §2).

    Pure in its inputs: the same ids and seed give the same order for every annotator, on every
    machine, on any day. Ids are sorted before the shuffle so that the caller's iteration order
    cannot leak into the result.
    """
    ids = sorted(set(question_ids))
    random.Random(seed).shuffle(ids)
    return ids


def _blind_id(kind: str, *parts: str, seed: int) -> str:
    """An opaque, stable id. Opaque because `joint::12345::c2` would announce the system."""
    return f"{kind}_{canonical_hash([kind, seed, *parts])}"


def build_tasks(
    records: Sequence[QueryRecord], *, seed: int = ANNOTATION_SEED
) -> tuple[list[QuestionTask], list[dict]]:
    """Blinded task list in the shared order, plus the keyfile that undoes the blinding.

    Claims for one question are pooled across systems and shuffled together, so consecutive
    units are not one system's output in a block (ADR-0016 §4). The returned keyfile maps each
    `unit_id` back to `(system, run_id, query_id, claim_id)` and must be written somewhere the
    annotators do not read.
    """
    by_question: dict[str, list[tuple[QueryRecord, Claim]]] = {}
    for record in records:
        for claim in record.claims:
            if not claim.citations:
                continue  # no cited span, no attribution judgement — see the module docstring
            by_question.setdefault(record.query_id, []).append((record, claim))

    order = question_order(by_question, seed=seed)
    tasks: list[QuestionTask] = []
    keyfile: list[dict] = []

    for index, query_id in enumerate(order):
        # Sorted into a canonical order first, so the caller's record order cannot survive the
        # shuffle; the key must be total, for the same reason `unit_id` is built from all of it.
        pairs = sorted(
            by_question[query_id],
            key=lambda p: (p[0].run_id, p[0].system.value, p[0].seed, p[1].claim_id),
        )
        random.Random(canonical_hash([seed, query_id])).shuffle(pairs)

        question_uid = _blind_id("q", query_id, seed=seed)
        claims: list[ClaimTask] = []
        for record, claim in pairs:
            # `claim_id` is only unique inside its record — the same question under two systems
            # both produce `c1`. The unit key is the whole provenance tuple, hashed.
            unit_id = _blind_id(
                "u",
                record.run_id,
                record.system.value,
                record.query_id,
                str(record.seed),
                claim.claim_id,
                seed=seed,
            )
            passages = {p.passage_id: p.text for p in record.retrieved}
            spans = [
                SpanTask(
                    citation_index=i,
                    # A citation whose passage text did not survive the run still has its quoted
                    # span; show that alone rather than dropping the unit.
                    passage_text=passages.get(c.passage_id) or (c.quoted_text or ""),
                    char_start=c.char_start if passages.get(c.passage_id) else 0,
                    char_end=c.char_end if passages.get(c.passage_id) else len(c.quoted_text or ""),
                )
                for i, c in enumerate(claim.citations)
            ]
            claims.append(ClaimTask(unit_id=unit_id, text=claim.text, spans=spans))
            keyfile.append(
                {
                    "unit_id": unit_id,
                    "question_uid": question_uid,
                    "order_index": index,
                    "claim_id": claim.claim_id,
                    "query_id": record.query_id,
                    "run_id": record.run_id,
                    "system": record.system.value,
                    "seed": record.seed,
                }
            )

        tasks.append(
            QuestionTask(
                question_uid=question_uid,
                order_index=index,
                question=pairs[0][0].question,
                claims=claims,
            )
        )

    units = [row["unit_id"] for row in keyfile]
    if len(set(units)) != len(units):
        raise ValueError(
            "unit_id collision: two claims share one annotation unit, which would silently make "
            "them one label in the form and one row in the keyfile"
        )

    return tasks, keyfile


def collector_token(annotator_id: str, *, seed: int = ANNOTATION_SEED) -> str:
    """The one secret in an annotator's form: it authorises writes and reads for *that* id only.

    Derived, not random, so `annotation_collect.py` and `annotation_status.py` can recompute it
    from the seed instead of carrying a secrets file around. It is a LAN convenience, not a lock:
    anyone who can read the collector's snapshot directory can read every annotator's labels.
    """
    return canonical_hash(["collector_token", seed, annotator_id])


def snapshot_summary(state: dict, total_questions: int) -> dict:
    """Progress counts for one saved state — the whole of what the maintainer gets to see.

    Deliberately not a per-label view: the point of the collector is a burn-down, and reading
    one annotator's judgements while another is still labelling is what ADR-0016 §4 forbids.
    """
    questions = state.get("questions") or {}
    answers = state.get("answers") or {}
    complete = sum(1 for q in questions.values() if q.get("completed_at"))
    active_s = sum(float(q.get("active_s") or 0.0) for q in questions.values())
    claims = sum(1 for a in answers.values() if a.get("validity") is not None and a.get("union"))
    per_question = active_s / complete if complete else 0.0
    return {
        "questions_started": len(questions),
        "questions_complete": complete,
        "questions_total": total_questions,
        "claims_labeled": claims,
        "active_s": round(active_s, 1),
        "projected_h": round(per_question * total_questions / 3600.0, 2),
    }


def tasks_to_payload(
    tasks: Sequence[QuestionTask],
    annotator_id: str | Sequence[str],
    *,
    seed: int,
    collector_url: str | None = None,
) -> dict:
    """The JSON the form is built around. Contains no system, model or run identity.

    One id gives a form for that annotator only. A sequence of ids gives the shared form
    (ADR-0023): the annotator is chosen when the form opens, and each pass is stored under its
    own key. A shared form cannot mirror to the collector, because it would have to carry every
    annotator's token (ADR-0017 §3).
    """
    shared = None if isinstance(annotator_id, str) else list(annotator_id)
    if shared is not None and collector_url:
        raise ValueError("a shared form cannot use a collector: it would carry every token")
    if shared is not None and (not shared or len(set(shared)) != len(shared)):
        raise ValueError(f"a shared form needs distinct annotator ids, got {shared}")
    return {
        "annotator_id": annotator_id if shared is None else None,
        "annotators": shared,
        "labels": [list(row) for row in LABEL_DEFINITIONS],
        "validity": [list(row) for row in VALIDITY_OPTIONS],
        "prompts": PROMPTS,
        "guide": list(GUIDE),
        "seed": seed,
        "order_hash": canonical_hash([t.question_uid for t in tasks]),
        # Only this annotator's token, so one form can never read another's state (§4).
        "collector": (
            None
            if not collector_url
            else {
                "url": collector_url.rstrip("/"),
                "token": collector_token(annotator_id, seed=seed),
            }
        ),
        "questions": [
            {
                "question_uid": t.question_uid,
                "order_index": t.order_index,
                "question": t.question,
                "claims": [
                    {
                        "unit_id": c.unit_id,
                        "text": c.text,
                        "spans": [
                            {
                                "citation_index": s.citation_index,
                                "passage_text": s.passage_text,
                                "char_start": s.char_start,
                                "char_end": s.char_end,
                            }
                            for s in c.spans
                        ],
                    }
                    for c in t.claims
                ],
            }
            for t in tasks
        ],
    }


def render_form(
    tasks: Sequence[QuestionTask],
    annotator_id: str | Sequence[str],
    *,
    seed: int = ANNOTATION_SEED,
    collector_url: str | None = None,
) -> str:
    """One self-contained HTML file: open it, label, download JSONL.

    Usable with no network at all. With `collector_url`, saves are additionally mirrored to the
    LAN collector and the form grows a Restore control; a failed mirror is reported in the header
    and never blocks labelling.
    """
    payload = tasks_to_payload(tasks, annotator_id, seed=seed, collector_url=collector_url)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    # `</script` inside a string literal would close the tag early; nothing else can escape it.
    blob = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return template.replace("__TASKS_JSON__", blob)


_MD_SPECIAL = re.compile(r"([\\`*_<\[\]~$&|])")
_MD_LINE_START = re.compile(r"^(\s*)([#>+-]|\d+[.)])", re.MULTILINE)


def _md(text: str) -> str:
    """Escape corpus text so Markdown shows it exactly as the form does."""
    return _MD_SPECIAL.sub(r"\\\1", text)


def _md_block(text: str) -> str:
    """The same, for text that starts a line, where `-` or `1.` would open a list."""

    def guard(m: re.Match[str]) -> str:
        lead, token = m.groups()
        return f"{lead}{token[:-1]}\\{token[-1]}"

    return _MD_LINE_START.sub(guard, _md(text))


def _md_options(options: Sequence[Sequence[str]]) -> list[str]:
    return [f"- [ ] **{_md(name)}**: {_md(meaning)}" for name, meaning in options]


def render_markdown(tasks: Sequence[QuestionTask]) -> str:
    """The form's content as one Markdown sheet: guide, questions, claims, evidence and tags.

    Built from the same tasks and the same strings as the form. Labels come back from the form or from a
    completed sheet (`read_markdown_sheet`). Blinded like the form, so it is safe to show an annotator.
    """
    out: list[str] = ["# Claim labelling sheet", ""]
    claims = sum(len(t.claims) for t in tasks)
    out += [f"{len(tasks)} questions, {claims} claims.", "", "## Guide", ""]
    for section in GUIDE:
        out += [f"### {_md(section['title'])}", ""]
        if table := section.get("table"):
            out.append("| " + " | ".join(_md(c) for c in table["head"]) + " |")
            out.append("|" + "---|" * len(table["head"]))
            out += ["| " + " | ".join(_md(c) for c in row) + " |" for row in table["rows"]]
            out.append("")
        for paragraph in section.get("text", ()):
            out += [_md_block(paragraph), ""]

    for t in tasks:
        out += ["---", "", f"## Question {t.order_index + 1} of {len(tasks)}", ""]
        out += [_md_block(t.question), ""]
        for ci, claim in enumerate(t.claims, start=1):
            out += [f"### Question {t.order_index + 1}, claim {ci} of {len(t.claims)}", ""]
            out += [f"**Claim:** {_md(claim.text.strip() or PROMPTS['empty_claim'])}", ""]
            out += [f"**{PROMPTS['validity']}**", "", *_md_options(VALIDITY_OPTIONS), ""]
            for si, span in enumerate(claim.spans, start=1):
                text = span.passage_text
                a = max(0, min(span.char_start, len(text)))
                b = max(a, min(span.char_end, len(text)))
                body = _md_block(text[:a]) if a else ""
                body += f"<mark><b>{_md(text[a:b])}</b></mark>{_md(text[b:])}"
                out += [f"**Evidence {si} of {len(claim.spans)}**", ""]
                out += ["\n".join(f"> {line}" for line in body.split("\n")), ""]
                out += [f"**{PROMPTS['span']}**", "", *_md_options(LABEL_DEFINITIONS), ""]
            hint = PROMPTS["union_single"] if len(claim.spans) == 1 else PROMPTS["union_hint"]
            out += [f"**{PROMPTS['union']}**", "", _md(hint), "", *_md_options(LABEL_DEFINITIONS), ""]
            out += [f"**{PROMPTS['notes']}:**", ""]
    return "\n".join(out)


_TICKED = re.compile(r"^- \[[xX]\] ")
_SHEET_CLAIM = re.compile(r"^### Question (\d+), claim (\d+) of \d+$")
_SHEET_EVIDENCE = re.compile(r"^\*\*Evidence (\d+) of \d+\*\*$")
_SHEET_ANNOTATOR = re.compile(r"^\*\*Annotator:\*\* (\S+)$")


def read_markdown_sheet(text: str, tasks: Sequence[QuestionTask]) -> tuple[list[dict], list[int]]:
    """Label rows from one completed `render_markdown()` sheet, in the form's export format.

    The sheet must be the rendered sheet with only boxes ticked, notes written, and an
    `**Annotator:** <id>` line under the title. Every line is compared with a fresh render, so a
    tick cannot be read against a claim or a passage that somebody edited. Returns the rows and the
    1-based numbers of any reworded prompt headings, which are harmless but must be reported.

    There are no question rows: a sheet records no times, and none are invented here.
    """
    want = render_markdown(tasks).split("\n")
    got = text.replace("\r\n", "\n").split("\n")
    who = _SHEET_ANNOTATOR.match(got[2]) if len(got) > 2 else None
    if not who:
        raise ValueError("line 3 of the sheet must be '**Annotator:** <id>'")
    annotator_id = who[1]
    got = got[:2] + got[4:]
    if len(got) != len(want):
        raise ValueError(f"{annotator_id}: the sheet has {len(got)} lines, the render has {len(want)}")

    option_value = {_md(name): name for name, _ in LABEL_DEFINITIONS}
    option_value |= {_md(name): i == 0 for i, (name, _) in enumerate(VALIDITY_OPTIONS)}
    prompts = {f"**{PROMPTS[k]}**" for k in ("validity", "span", "union")}
    notes_head = f"**{PROMPTS['notes']}:**"

    answers: dict[tuple[int, int, str | int], Any] = {}
    notes: dict[tuple[int, int], str] = {}
    reworded: list[int] = []
    q = c = 0
    part: str | int = ""
    for i, (w, g) in enumerate(zip(want, got)):
        number = i + 1 if i < 2 else i + 3  # the annotator block adds two lines after the title
        if m := _SHEET_CLAIM.match(w):
            q, c, part = int(m[1]) - 1, int(m[2]) - 1, ""
        elif m := _SHEET_EVIDENCE.match(w):
            part = int(m[1]) - 1
        elif w == f"**{PROMPTS['validity']}**":
            part = "validity"
        elif w == f"**{PROMPTS['union']}**":
            part = "union"

        if w == notes_head and g.startswith(notes_head):
            notes[q, c] = g[len(notes_head) :].strip()
            continue
        ticked = w.startswith("- [ ] ") and _TICKED.match(g)
        if (_TICKED.sub("- [ ] ", g) if ticked else g) != w:
            if w not in prompts:
                raise ValueError(f"{annotator_id}: line {number} differs from the render: {g[:80]!r}")
            reworded.append(number)
        if ticked:
            key = (q, c, part)
            if key in answers:
                raise ValueError(f"{annotator_id}: two answers at question {q + 1}, claim {c + 1}, {part}")
            answers[key] = option_value[w[len("- [ ] **") :].split("**", 1)[0]]

    rows: list[dict] = []
    for qi, t in enumerate(tasks):
        for ci, claim in enumerate(t.claims):
            parts: list[tuple[str | int, int | None]] = [("union", None)]
            parts += [(si, s.citation_index) for si, s in enumerate(claim.spans)]
            for part, _ in [("validity", None), *parts]:
                if (qi, ci, part) not in answers:
                    raise ValueError(f"{annotator_id}: no answer at question {qi + 1}, claim {ci + 1}, {part}")
            rows += [
                {
                    "type": LABEL_ROW,
                    "annotator_id": annotator_id,
                    "unit_id": claim.unit_id,
                    "question_uid": t.question_uid,
                    "citation_index": citation_index,
                    "support_label": answers[qi, ci, part],
                    "claim_validity": answers[qi, ci, "validity"],
                    "notes": notes.get((qi, ci)) or None,
                }
                for part, citation_index in parts
            ]
    return rows, reworded


def read_labels(path) -> tuple[list[dict], list[dict]]:
    """Split one annotator's exported JSONL into label rows and question-completion rows."""
    labels: list[dict] = []
    questions: list[dict] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            (questions if row.get("type") == QUESTION_ROW else labels).append(row)
    return labels, questions


def human_labels(rows: Sequence[dict]) -> dict[str, list[HumanLabel]]:
    """Label rows → `HumanLabel`s keyed by `unit_id`, ready to join through the keyfile.

    `citation_index is None` is the per-claim union judgement (`CONTEXT.md`, *Annotation
    record*), which is the quantity citation recall is scored on.
    """
    out: dict[str, list[HumanLabel]] = {}
    for row in rows:
        out.setdefault(row["unit_id"], []).append(
            HumanLabel(
                annotator_id=row["annotator_id"],
                support_label=SupportLabel(row["support_label"]),
                claim_validity=bool(row["claim_validity"]),
                citation_index=row.get("citation_index"),
                notes=row.get("notes") or None,
            )
        )
    return out


def common_prefix(*passes: Sequence[dict]) -> list[str]:
    """The triple-labeled common prefix — G4's population, and the Sep 20 tripwire (ADR-0016).

    Takes each annotator's *question* rows. A question counts only if that annotator marked it
    complete, so a half-finished question never enters the prefix. The prefix stops at the first
    `order_index` any annotator has not completed; it is a prefix of the shared order, never the
    set intersection, because only a prefix is a random subsample of questions.
    """
    if not passes:
        return []
    done = [
        {r["order_index"]: r["question_uid"] for r in rows if r.get("completed_at")}
        for rows in passes
    ]
    prefix: list[str] = []
    index = 0
    while all(index in d for d in done):
        uids = {d[index] for d in done}
        if len(uids) != 1:
            raise ValueError(
                f"order_index {index} names different questions across annotators ({sorted(uids)}) "
                "— the shared order was violated and ADR-0016 §2 does not hold"
            )
        prefix.append(uids.pop())
        index += 1
    return prefix


def split_by_annotator(rows: Iterable[dict]) -> dict[str, list[dict]]:
    """One pass per annotator, from the shared form's combined export (ADR-0023)."""
    out: dict[str, list[dict]] = {}
    for row in rows:
        out.setdefault(row["annotator_id"], []).append(row)
    return out


def ingest_annotations(
    label_files: Sequence[Path | str | list[dict]] | Path | str | list[dict],
    keyfile: Sequence[dict] | Path | str,
    records: Sequence[QueryRecord] | None = None,
) -> list[dict[str, Any]]:
    """Ingest, validate, and join human annotation JSONL exports against the blinding keyfile.

    Accepts existing annotation format exports (LABEL_ROW/QUESTION_ROW). Enforces uniqueness on
    (annotator_id, unit_id, citation_index), validates all labels against SupportLabel, joins
    metadata via unit_id, and preserves provenance (annotator_id, run_id, system, seed).

    If `records` is provided, validated HumanLabels are also appended to matching Claim.human_labels.
    """
    if isinstance(keyfile, (str, Path)):
        kp = Path(keyfile)
        if not kp.exists():
            raise ValueError(f"Keyfile not found: {kp}")
        keyfile_rows = [
            json.loads(line)
            for line in kp.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    elif isinstance(keyfile, Sequence):
        keyfile_rows = list(keyfile)
    else:
        raise ValueError("keyfile must be a Path, path string, or sequence of dicts")

    keyfile_map: dict[str, dict] = {}
    for row in keyfile_rows:
        unit_id = row.get("unit_id")
        if not unit_id:
            raise ValueError("Keyfile row missing required field 'unit_id'")
        if unit_id in keyfile_map:
            raise ValueError(f"Duplicate unit_id in keyfile: {unit_id!r}")
        keyfile_map[unit_id] = row

    inputs: list[Path | str | list[dict]]
    if isinstance(label_files, (str, Path)):
        inputs = [label_files]
    elif isinstance(label_files, list) and label_files and isinstance(label_files[0], dict):
        inputs = [label_files]
    elif isinstance(label_files, Sequence):
        inputs = list(label_files)
    else:
        raise ValueError("label_files must be a Path, path string, or sequence of sources")

    all_label_rows: list[dict] = []
    for item in inputs:
        if isinstance(item, (str, Path)):
            p = Path(item)
            if not p.exists():
                raise ValueError(f"Label file not found: {p}")
            l_rows, _ = read_labels(p)
            all_label_rows.extend(l_rows)
        elif isinstance(item, list):
            l_rows = [r for r in item if r.get("type") == LABEL_ROW or "support_label" in r]
            all_label_rows.extend(l_rows)
        else:
            raise ValueError(f"Invalid label_files item type: {type(item)}")

    seen_keys: set[tuple[str, str, int | None]] = set()
    ingested: list[dict[str, Any]] = []

    for row in all_label_rows:
        annotator_id = row.get("annotator_id")
        unit_id = row.get("unit_id")
        citation_index = row.get("citation_index")
        support_label_str = row.get("support_label")
        claim_validity = row.get("claim_validity")

        if (
            not annotator_id
            or not unit_id
            or support_label_str is None
            or claim_validity is None
        ):
            raise ValueError(f"Malformed label row missing required fields: {row}")

        dup_key = (str(annotator_id), str(unit_id), citation_index)
        if dup_key in seen_keys:
            raise ValueError(
                f"Duplicate label for (annotator_id={annotator_id!r}, unit_id={unit_id!r}, citation_index={citation_index})"
            )
        seen_keys.add(dup_key)

        try:
            sl = SupportLabel(support_label_str)
        except ValueError:
            raise ValueError(
                f"Invalid SupportLabel value {support_label_str!r} for unit_id={unit_id!r}"
            )

        if not isinstance(claim_validity, bool):
            raise ValueError(
                f"claim_validity must be bool, got {type(claim_validity)}: {claim_validity!r}"
            )

        if unit_id not in keyfile_map:
            raise ValueError(f"Unrecognized unit_id {unit_id!r} not found in keyfile")

        meta = keyfile_map[unit_id]
        ingested_row = {
            "annotator_id": annotator_id,
            "unit_id": unit_id,
            "query_id": meta["query_id"],
            "claim_id": meta["claim_id"],
            "citation_index": citation_index,
            "support_label": sl,
            "is_supporting": sl.is_supporting,
            "claim_validity": claim_validity,
            "run_id": meta["run_id"],
            "system": meta["system"],
            "seed": meta["seed"],
            "notes": row.get("notes") or None,
        }
        ingested.append(ingested_row)

    # Deterministic output order
    ingested.sort(
        key=lambda x: (
            str(x["query_id"]),
            str(x["claim_id"]),
            x["citation_index"] if x["citation_index"] is not None else -1,
            str(x["annotator_id"]),
        )
    )

    if records is not None:
        rec_map = {
            (
                r.query_id,
                r.run_id,
                r.system.value if hasattr(r.system, "value") else str(r.system),
                r.seed,
            ): r
            for r in records
        }
        for item in ingested:
            key = (item["query_id"], item["run_id"], item["system"], item["seed"])
            if key in rec_map:
                rec = rec_map[key]
                for claim in rec.claims:
                    if claim.claim_id == item["claim_id"]:
                        existing = [
                            h
                            for h in claim.human_labels
                            if h.annotator_id == item["annotator_id"]
                            and h.citation_index == item["citation_index"]
                        ]
                        if not existing:
                            claim.human_labels.append(
                                HumanLabel(
                                    annotator_id=item["annotator_id"],
                                    support_label=item["support_label"],
                                    claim_validity=item["claim_validity"],
                                    citation_index=item["citation_index"],
                                    notes=item["notes"],
                                )
                            )

    return ingested
