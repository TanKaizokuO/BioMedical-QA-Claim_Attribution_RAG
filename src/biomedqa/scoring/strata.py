"""Stratified error analysis — **Table 5**: negation, numerics, scope/population.

A lexical rule assigns the strata, so the table can be recomputed and no annotator is needed. The
rules come from the taxonomy in `notebooks/06_5_negation_numbers_scope.ipynb` and were fixed on
2027-01-02 before any per-stratum result was read:

    negation   the claim carries a negation cue (the notebook's list, plus contractions)
    numerics   the claim states a free-standing number; "IL-6", "CD4" and "type 2" do not count
    scope      the cited text restricts a population with a term that the claim does not repeat
    remainder  none of the above

A claim can be in more than one stratum, so the counts do not sum to the number of claims. `scope` is
the weakest rule: it finds a *possible* dropped qualifier, and most such claims are faithful.

`CONTRADICTED` is reported apart from `NOT_SUPPORTED`: in these strata a span can assert the opposite
of the claim instead of merely failing to support it (`CONTEXT.md`).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from ..schema import Claim, HumanLabel, QueryRecord, SupportLabel
from .citation import _concat, _spans

STRATA = ("negation", "numerics", "scope")
REMAINDER = "remainder"

_NEGATION = re.compile(
    r"\b(?:no|not|none|never|without|denies|absent|negative for|failed to|cannot|neither|nor)\b|n['’]t\b", re.I
)
_NUMBER = re.compile(r"(?<![\w.-])(?<!type )(?<!grade )(?<!stage )(?<!phase )\d+(?:[.,]\d+)*(?![\w-]*[A-Za-z]\d)", re.I)
_SCOPE = re.compile(
    r"\b(?:only|subgroup|subset|aged|elderly|older|younger|women|men|female|male|children|infants?|neonat\w+"
    r"|adolescents?|adults?|pregnan\w+|postmenopausal|premenopausal)\b",
    re.I,
)


def claim_strata(claim: str, evidence: str) -> tuple[str, ...]:
    """The strata of one claim, or `("remainder",)`."""
    found = []
    if _NEGATION.search(claim):
        found.append("negation")
    if _NUMBER.search(claim):
        found.append("numerics")
    if {m.lower() for m in _SCOPE.findall(evidence)} - {m.lower() for m in _SCOPE.findall(claim)}:
        found.append("scope")
    return tuple(found) or (REMAINDER,)


def majority_label(labels: Iterable[HumanLabel]) -> SupportLabel | None:
    """The four-way label that more than half of the raters chose, or `None`."""
    counts = Counter(h.support_label for h in labels)
    label, n = counts.most_common(1)[0]
    return label if 2 * n > sum(counts.values()) else None


def stratify(records: Iterable[QueryRecord]) -> dict[str, list[tuple[QueryRecord, Claim]]]:
    """Every cited claim that has a union judgement, under each stratum it belongs to."""
    out: dict[str, list[tuple[QueryRecord, Claim]]] = {s: [] for s in (*STRATA, REMAINDER)}
    for record in records:
        passages = {p.passage_id: p.text for p in record.retrieved if p.text is not None}
        for claim in record.claims:
            if claim.citations and any(h.citation_index is None for h in claim.human_labels):
                for stratum in claim_strata(claim.text, _concat(_spans(claim, passages))):
                    out[stratum].append((record, claim))
    return out


def error_rates_by_stratum(records: Iterable[QueryRecord]) -> dict[str, dict]:
    """Share of each majority label on the union judgement, per stratum.

    `no_majority` is its own column: three raters who chose three labels are not any one of them.
    """
    out = {}
    for stratum, members in stratify(records).items():
        counts = Counter(majority_label(h for h in c.human_labels if h.citation_index is None) for _, c in members)
        n = len(members)
        out[stratum] = {"n_claims": n, "n_questions": len({r.query_id for r, _ in members})}
        for label in SupportLabel:
            out[stratum][label.value.lower()] = counts[label] / n if n else None
        out[stratum]["no_majority"] = counts[None] / n if n else None
    return out
