"""Table 5 strata and the human-label φ — `scoring/strata.py`, `scoring/citation.py::human_phi`."""

from __future__ import annotations

import pytest

from biomedqa.schema import Citation, Claim, HumanLabel, QueryRecord, SupportLabel, System
from biomedqa.scoring.citation import citation_f1, human_phi, pooled_citation_f1
from biomedqa.scoring.strata import claim_strata, error_rates_by_stratum

S, N, C = SupportLabel.SUPPORTED, SupportLabel.NOT_SUPPORTED, SupportLabel.CONTRADICTED


def _claim(text, union, *spans, cid="c"):
    """`spans` is (quote, label) per citation; three annotators who agree."""
    cites = [Citation(passage_id="p", char_start=0, char_end=0, quoted_text=q) for q, _ in spans]
    labels = [HumanLabel(annotator_id=a, support_label=lab, claim_validity=True, citation_index=i)
              for a in ("a1", "a2", "a3") for i, lab in [(None, union), *enumerate(lab for _, lab in spans)]]
    return Claim(claim_id=cid, text=text, citations=cites, human_labels=labels)


def _record(*claims, qid="q"):
    return QueryRecord(run_id="r", query_id=qid, question="?", system=System.JOINT, seed=0, claims=list(claims))


@pytest.mark.parametrize("claim, evidence, expected", [
    ("The drug did not reduce mortality.", "", ("negation",)),
    ("Mortality fell by 12.5%.", "", ("numerics",)),
    ("IL-6 and CD4 rose in type 2 diabetes.", "", ("remainder",)),
    ("Screening reduced mortality.", "Screening reduced mortality in women aged over 50 only.", ("scope",)),
    ("Screening reduced mortality in women.", "Screening reduced mortality in women.", ("remainder",)),
    ("No effect was seen in 40 patients.", "", ("negation", "numerics")),
])
def test_claim_strata(claim, evidence, expected):
    assert claim_strata(claim, evidence) == expected


def test_contradicted_stays_apart_from_not_supported():
    rates = error_rates_by_stratum([_record(_claim("It did not work.", C, ("x", C)), _claim("It did not help.", N, ("y", N), cid="d"))])
    assert rates["negation"]["n_claims"] == 2
    assert rates["negation"]["contradicted"] == rates["negation"]["not_supported"] == 0.5


def test_an_irrelevant_span_costs_precision_under_human_labels():
    record = _record(_claim("t", S, ("good", S), ("bad", N)))
    got = citation_f1([record], human_phi(record, unjudged=False))
    assert (got["precision"], got["recall"]) == (0.5, 1.0)


def test_the_unjudged_pair_bounds_precision():
    # No span suffices alone and the union does, so nobody knows whether a pair would.
    record = _record(_claim("t", S, ("a", N), ("b", N), ("c", N)))
    assert citation_f1([record], human_phi(record, unjudged=False))["precision"] == 1.0
    assert citation_f1([record], human_phi(record, unjudged=True))["precision"] == 0.0


def test_pooled_rows_equal_the_corpus_computation():
    records = [_record(_claim("t", S, ("good", S), ("bad", N)), qid="q1"), _record(_claim("u", N, ("z", N)), Claim(claim_id="d", text="uncited"), qid="q2")]
    rows = [citation_f1([r], human_phi(r, unjudged=False)) for r in records]
    pooled = pooled_citation_f1(rows)
    assert (pooled["precision"], pooled["recall"]) == (pytest.approx(2 / 3), pytest.approx(1 / 3))
