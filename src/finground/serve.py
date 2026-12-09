"""FastAPI service exposing the cited-answering pipeline.

    POST /query {question, model?, top_k?} -> {answer, citations[], abstained, ...}
    GET  /dashboard -> observability report over traces/ + results/

Also serves the static demo page at ``/``. Every /query is traced (see
``tracing.py``); the trace id is returned in the ``X-Trace-Id`` header so a
user-reported bad answer can be looked up in the dashboard.
"""

from __future__ import annotations

import hmac
import os
from pathlib import Path

from fastapi import FastAPI, Header
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from . import tracing
from .answer import answer_question
from .config import CONFIG
from .llm import LLMUnavailable, available_providers

app = FastAPI(title="FinGround", version="0.1.0")

_DEMO_DIR = CONFIG.paths.root / "demo"


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=3)
    model: str | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "providers": sorted(available_providers()),
        "default_model": CONFIG.models.answer,
        "indexes_present": CONFIG.paths.bm25_index.exists() and CONFIG.paths.dense_index.exists(),
    }


def _api_key() -> str:
    """Shared secret for /query and /dashboard; empty means no check (local use)."""
    return os.environ.get("FINGROUND_API_KEY", "")


def _authorised(sent: str | None) -> bool:
    key = _api_key()
    return not key or hmac.compare_digest(sent or "", key)


def allowed_models() -> set[str]:
    """Models a caller may request: the default, plus FINGROUND_ALLOWED_MODELS.

    Without this a caller could name any provider's most expensive model and
    spend the operator's key on it.
    """
    extra = os.environ.get("FINGROUND_ALLOWED_MODELS", "")
    return {CONFIG.models.answer, *(m.strip() for m in extra.split(",") if m.strip())}


_UNAUTHORISED = JSONResponse(
    status_code=401, content={"error": "Missing or wrong X-API-Key header."}
)


@app.post("/query")
def query(req: QueryRequest, x_api_key: str | None = Header(default=None)) -> JSONResponse:
    if not _authorised(x_api_key):
        return _UNAUTHORISED
    if req.model and req.model not in allowed_models():
        return JSONResponse(
            status_code=400,
            content={
                "error": f"Model {req.model!r} is not allowed here. "
                f"Allowed: {sorted(allowed_models())} (set FINGROUND_ALLOWED_MODELS to add more)."
            },
        )
    model = req.model or CONFIG.models.answer
    with tracing.trace("query", source="api", question=req.question, model=model) as tr:
        headers = {"X-Trace-Id": tr.trace_id} if tr is not None else None
        try:
            ans = answer_question(req.question, model=req.model, top_k=req.top_k)
        except FileNotFoundError as exc:
            tracing.record_error(exc)
            return JSONResponse(status_code=503, content={"error": str(exc)}, headers=headers)
        except LLMUnavailable as exc:
            tracing.record_error(exc)
            return JSONResponse(
                status_code=503,
                content={
                    "error": f"LLM provider unavailable: {exc}. Set a key or pick another model."
                },
                headers=headers,
            )
        tracing.record_answer(ans)
        return JSONResponse(content=ans.to_json(), headers=headers)


@app.get("/dashboard", response_model=None)
def dashboard(x_api_key: str | None = Header(default=None)) -> HTMLResponse | JSONResponse:
    """Observability report, rebuilt from traces/ and results/ on each request.

    It lists every traced question, so it sits behind the same key as /query.
    """
    if not _authorised(x_api_key):
        return _UNAUTHORISED
    from .dashboard import build_dashboard

    return HTMLResponse(build_dashboard())


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(_DEMO_DIR / "index.html"))


def demo_path() -> Path:
    return _DEMO_DIR / "index.html"
