"""Unit tests for hybrid retrieval + provenance.

These build a tiny in-memory index and stub the query embedder, so they run
without network access or the embedding model download.
"""

from __future__ import annotations

import faiss
import numpy as np
import pytest
from rank_bm25 import BM25Okapi

import finground.retrieve as R
from finground.index import tokenize
from finground.retrieve import RetrievedChunk, best_dense_sim, retrieve


def _chunk(cid, ticker, company, section, text):
    return {
        "chunk_id": cid,
        "doc_id": f"{ticker}-10-K-acc",
        "company": company,
        "ticker": ticker,
        "cik": "0000000000",
        "filing_type": "10-K",
        "filing_date": "2024-01-01",
        "section": section,
        "span": [0, len(text)],
        "text": text,
    }


CHUNKS = [
    _chunk(
        "AAPL-c0",
        "AAPL",
        "Apple Inc.",
        "Item 1A. Risk Factors",
        "supply chain risk apple manufacturing components suppliers",
    ),
    _chunk(
        "NVDA-c0",
        "NVDA",
        "NVIDIA Corporation",
        "Item 7. Management's Discussion and Analysis",
        "data center revenue growth gpus accelerated computing",
    ),
    _chunk(
        "KO-c0",
        "KO",
        "The Coca-Cola Company",
        "Item 1. Business",
        "beverage sales marketing brands bottling partners",
    ),
]

# One orthonormal 4-d vector per chunk (rows aligned to CHUNKS order).
_VECS = np.array(
    [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]],
    dtype="float32",
)


@pytest.fixture
def tiny_index(monkeypatch):
    faiss_index = faiss.IndexFlatIP(4)
    faiss_index.add(_VECS)
    idx = R._Indexes(
        bm25=BM25Okapi([tokenize(c["text"]) for c in CHUNKS]),
        bm25_chunks=CHUNKS,
        faiss_index=faiss_index,
        dense_chunks=CHUNKS,
        model_name="stub",
    )
    monkeypatch.setattr(R, "_CACHE", idx)
    # Query embeds near the Apple vector so dense agrees with BM25.
    monkeypatch.setattr(
        R,
        "embed_queries",
        lambda texts, model_name=None: np.array([[0.95, 0.1, 0.0, 0.0]], dtype="float32"),
    )
    # Stub the cross-encoder: keep incoming order (score by inverse position)
    # so these tests exercise plumbing, not the real model.
    monkeypatch.setattr(R, "rerank", lambda q, cands: [(c, float(-i)) for i, c in enumerate(cands)])
    return idx


def test_retrieve_returns_provenance(tiny_index):
    results = retrieve("apple supply chain risk", top_k=3)
    assert results, "expected results"
    for r in results:
        assert isinstance(r, RetrievedChunk)
        # Every result carries full provenance back to its source filing.
        assert r.chunk_id
        assert r.doc_id
        assert r.ticker in {"AAPL", "NVDA", "KO"}
        assert r.section
        assert r.filing_type == "10-K"
        assert r.filing_date == "2024-01-01"
        assert r.text
        assert r.provenance().startswith(r.ticker)


def test_retrieve_labels_are_sequential(tiny_index):
    results = retrieve("apple supply chain risk", top_k=3)
    assert [r.label for r in results] == ["C1", "C2", "C3"]


def test_retrieve_ranks_relevant_first(tiny_index):
    # Both BM25 (token overlap) and dense (vector proximity) favor Apple.
    results = retrieve("apple supply chain risk manufacturing", top_k=3)
    assert results[0].ticker == "AAPL"
    assert results[0].section == "Item 1A. Risk Factors"


def test_retrieve_scores_present(tiny_index):
    results = retrieve("data center gpu revenue", top_k=3)
    top = results[0]
    assert top.rrf_score > 0
    # Component scores are attached for transparency.
    assert isinstance(top.dense_score, float)
    assert isinstance(top.bm25_score, float)
    assert best_dense_sim(results) == max(r.dense_score for r in results)


def test_retrieve_respects_top_k(tiny_index):
    assert len(retrieve("anything", top_k=1)) == 1
    assert len(retrieve("anything", top_k=2)) == 2


# -- company-aware filtering --------------------------------------------------


def test_detect_tickers_from_names_and_aliases():
    from finground.retrieve import detect_tickers

    assert detect_tickers("What risks does Apple disclose?", CHUNKS) == {"AAPL"}
    assert detect_tickers("nvidia data center revenue", CHUNKS) == {"NVDA"}
    # Leading "The" is stripped from company names ("The Coca-Cola Company").
    assert detect_tickers("How does Coca-Cola describe bottling?", CHUNKS) == {"KO"}
    # No corpus company named -> no filter.
    assert detect_tickers("What is the capital of France?", CHUNKS) == set()


def test_company_filter_excludes_other_tickers(tiny_index, monkeypatch):
    # Force dense to favor the NVDA vector even though the query names Apple:
    # without the filter NVDA would rank high; with it AAPL must come first.
    monkeypatch.setattr(
        R,
        "embed_queries",
        lambda texts, model_name=None: np.array([[0.1, 0.95, 0.0, 0.0]], dtype="float32"),
    )
    results = retrieve("apple risks", top_k=1)
    assert results[0].ticker == "AAPL"


def test_company_filter_fills_back_when_scarce(tiny_index):
    # Only one AAPL chunk exists; asking for 3 must fill with other tickers
    # rather than returning fewer results.
    results = retrieve("apple supply chain", top_k=3)
    assert len(results) == 3
    assert results[0].ticker == "AAPL"


# -- ablation toggles (mode / use_reranker / indexes) --------------------------


def test_single_ranker_modes_follow_that_ranker(tiny_index, monkeypatch):
    # Dense favours NVDA, BM25 favours Apple; no company named -> no filter.
    monkeypatch.setattr(
        R,
        "embed_queries",
        lambda texts, model_name=None: np.array([[0.0, 1.0, 0.0, 0.0]], dtype="float32"),
    )
    q = "supply chain manufacturing components"
    assert retrieve(q, top_k=1, mode="bm25", use_reranker=False)[0].ticker == "AAPL"
    assert retrieve(q, top_k=1, mode="dense", use_reranker=False)[0].ticker == "NVDA"


def test_unknown_mode_rejected(tiny_index):
    with pytest.raises(ValueError):
        retrieve("anything", mode="sparse")


def test_use_reranker_override(tiny_index, monkeypatch):
    calls = []

    def fake_rerank(q, cands):
        calls.append(len(cands))
        return [(c, 0.0) for c in reversed(cands)]

    monkeypatch.setattr(R, "rerank", fake_rerank)
    retrieve("apple supply chain", top_k=3, use_reranker=False)
    assert calls == []
    retrieve("apple supply chain", top_k=3, use_reranker=True)
    assert calls, "reranker should run when explicitly enabled"


def test_explicit_indexes_bypass_disk_cache(tiny_index, monkeypatch):
    # An explicit index wins over the process cache (used for eval fixtures).
    monkeypatch.setattr(R, "_CACHE", None)
    monkeypatch.setattr(R, "load_indexes", lambda force=False: pytest.fail("touched disk"))
    results = retrieve("apple supply chain", top_k=2, indexes=tiny_index)
    assert len(results) == 2


def test_company_word_shared_by_two_filers_selects_neither():
    from finground.retrieve import detect_tickers

    chunks = [
        {"ticker": "AXP", "company": "American Express Co"},
        {"ticker": "AAL", "company": "American Airlines Group Inc."},
        {"ticker": "AAPL", "company": "Apple Inc."},
    ]
    assert detect_tickers("What does American say about fuel costs?", chunks) == set()
    assert detect_tickers("What does AAL say about fuel costs?", chunks) == {"AAL"}
    assert detect_tickers("What does Apple say about tariffs?", chunks) == {"AAPL"}
