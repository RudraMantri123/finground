"""API guards: the optional shared key and the model allow-list. No index, no LLM."""

from __future__ import annotations

import pytest

from finground import serve
from finground.answer import Answer
from finground.config import CONFIG

DEFAULT = CONFIG.models.answer


@pytest.fixture
def stub_answer(monkeypatch):
    """Replace the pipeline with a recorder so no index or model is needed."""
    seen: list[dict] = []

    def fake(question, *, model=None, top_k=None):
        seen.append({"question": question, "model": model})
        return Answer(
            question=question,
            answer="Stub [C1].",
            abstained=False,
            citations=[],
            retrieved=[],
            model=model or DEFAULT,
            best_dense_sim=0.7,
        )

    monkeypatch.setattr(serve, "answer_question", fake)
    monkeypatch.setenv("FINGROUND_TRACING", "0")
    return seen


def _query(model=None, key=None):
    return serve.query(serve.QueryRequest(question="What does Apple say?", model=model), key)


def test_default_model_needs_no_key_when_none_is_configured(stub_answer, monkeypatch):
    monkeypatch.delenv("FINGROUND_API_KEY", raising=False)
    assert _query().status_code == 200
    assert stub_answer[-1]["model"] is None


def test_unlisted_model_is_refused_before_any_call(stub_answer, monkeypatch):
    monkeypatch.delenv("FINGROUND_ALLOWED_MODELS", raising=False)
    resp = _query(model="openai:most-expensive-model")
    assert resp.status_code == 400
    assert stub_answer == []


def test_listed_model_is_allowed(stub_answer, monkeypatch):
    monkeypatch.setenv("FINGROUND_ALLOWED_MODELS", "ollama:llama3, mistral:open-mistral-nemo")
    assert _query(model="mistral:open-mistral-nemo").status_code == 200
    assert _query(model=DEFAULT).status_code == 200


def test_key_is_enforced_when_configured(stub_answer, monkeypatch):
    monkeypatch.setenv("FINGROUND_API_KEY", "s3cret-for-test")
    assert _query().status_code == 401
    assert _query(key="wrong").status_code == 401
    assert stub_answer == []
    assert _query(key="s3cret-for-test").status_code == 200


def test_dashboard_sits_behind_the_same_key(monkeypatch):
    monkeypatch.setenv("FINGROUND_API_KEY", "s3cret-for-test")
    assert serve.dashboard(None).status_code == 401
