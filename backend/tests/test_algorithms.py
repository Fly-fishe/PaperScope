"""Unit tests for the algorithm modules."""

import numpy as np

from app.algorithms import chunking, metrics, query, stance, topics
from app.algorithms.text import normalize, sentences

PAGE_RAW = """Abstract
We study retrieval. Dense retrievers encode passages with BERT. They are trained with negatives.
1 Introduction
Open-domain question answering needs a retriever. Table 1: Results on NQ.
References
A. Author. 2020. Some paper title. In Proceedings."""


def test_normalize_matches_prototype():
    assert normalize("retrie-\nval  works­") == "retrieval works"


def test_sentence_spans_slice_back():
    text = normalize(PAGE_RAW)
    for start, end, sentence in sentences(text):
        assert text[start:end] == sentence


def test_chunks_are_exact_slices_and_sections_detected():
    text = normalize(PAGE_RAW)
    structural = chunking.structural_chunks([PAGE_RAW], [text], min_words=3)
    fixed = chunking.fixed_chunks([text], size=10, overlap=2)
    for chunk in structural + fixed:
        assert text[chunk.char_start:chunk.char_end] == chunk.text
    assert {c.section for c in structural} >= {"abstract", "introduction", "references"}
    assert any(c.text.startswith("Table 1") for c in structural)


def test_query_classification_and_alpha():
    assert query.classify("Compare DPR and ColBERTv2") == "comparative"
    assert query.classify("Does retrieval always help?") == "controversial"
    assert query.classify("What approaches exist for query expansion?") == "survey"
    assert query.classify("How does FLARE trigger retrieval?") == "factual"
    technical = query.plan("BM25 vs DPR on NQ-320k with T5-XXL")
    natural = query.plan("what are the main ways people make search engines understand meaning")
    assert technical.alpha < natural.alpha


def test_ranking_metrics():
    ranked = ["a", "b", "c"]
    assert metrics.recall_at(ranked, {"b": 2, "z": 1}, 2) == 0.5
    assert metrics.mrr(ranked, {"c": 1}) == 1 / 3
    assert metrics.ndcg_at(["a"], {"a": 2}, 10) == 1.0
    report = metrics.macro_f1(["support", "refute"], ["support", "support"], stance.LABELS)
    assert report["accuracy"] == 0.5


def test_stance_rules_and_grading():
    claim = "Dense retrievers outperform BM25."
    assert stance.classify(claim, "Our dense retriever outperforms BM25 by a large margin.", 0.8)["label"] == "support"
    assert stance.classify(claim, "Dense retrievers fail and are worse than BM25 on new domains.", 0.8)["label"] in {"refute", "conditional_refute"}
    assert stance.classify(claim, "Unrelated text.", 0.1)["label"] == "insufficient"
    one_sided = stance.grade([{"label": "support", "strength": 0.8, "relevance": 0.8, "quality": 1.0}] * 3)
    assert one_sided["level"] == "none"
    split = stance.grade([{"label": "support", "strength": 0.8, "relevance": 0.8, "quality": 1.0},
                          {"label": "refute", "strength": 0.8, "relevance": 0.8, "quality": 1.0}])
    assert split["level"] == "high"
    assert stance.grade([{"label": "insufficient", "strength": 0, "relevance": 0, "quality": 1}])["level"] == "insufficient"


def test_time_weighting_and_trend():
    vectors = np.array([[1, 0], [1, 0.1], [0, 1], [0.1, 1]], dtype=float)
    years = [2020, 2024, 2020, 2024]
    assert topics.agglomerative(topics.similarity_matrix(vectors, years, 0.0, 2.0), 2) == [0, 0, 1, 1]
    assert topics.agglomerative(topics.similarity_matrix(vectors, years, 0.9, 1.0), 2) == [0, 1, 0, 1]
    rising = topics.trend({2022: 1, 2023: 2, 2024: 3}, {2022: 3, 2023: 3, 2024: 3})
    assert rising["status"] == "emerging"
    assert topics.trend({2024: 1}, {2022: 3, 2023: 3, 2024: 3})["status"] == "insufficient"


def test_reversed_comparison_is_opposition():
    claim = "Dense retrievers outperform BM25."
    assert stance.reversed_comparison(claim, "In zero-shot settings BM25 often outperforms dense retrievers.")
    assert not stance.reversed_comparison(claim, "Our dense retriever outperforms BM25.")
    label = stance.classify(claim, "In zero-shot settings BM25 often outperforms dense retrievers.", 0.8)["label"]
    assert label in {"refute", "conditional_refute"}
