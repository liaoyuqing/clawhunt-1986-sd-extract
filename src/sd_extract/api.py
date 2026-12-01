"""FastAPI surface for the extraction service."""

from __future__ import annotations

import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import Settings
from .db import build_engine, build_session_factory
from .service import ServiceContext, extract_item, extract_text
from .stubs.gateway import GatewayStub
from .stubs.review_queue import ReviewQueueStub
from .stubs.taxonomy import SuggestionPoolStub, TaxonomyStub


class ExtractResponse(BaseModel):
    model_config = {"protected_namespaces": ()}

    ok: bool
    preview: bool = False
    extract_id: str | None = None
    status: str | None = None
    attempts: int = 0
    payload: dict | None = None
    dropped: list = Field(default_factory=list)
    needs_confirm: list = Field(default_factory=list)
    confidence: dict = Field(default_factory=dict)
    model_name: str | None = None
    prompt_version: str | None = None
    review_record_id: str | None = None
    error: str | None = None


class TextExtractRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


def create_app(
    *,
    settings: Settings | None = None,
    gateway=None,
    taxonomy: TaxonomyStub | None = None,
    suggestions: SuggestionPoolStub | None = None,
    review_queue: ReviewQueueStub | None = None,
) -> FastAPI:
    """Build the app; tests inject stubs and an in-process database."""
    settings = settings or Settings.from_env()
    app = FastAPI(title="sd-extract", version="0.1.0")
    engine = build_engine(settings.database_url)
    factory = build_session_factory(engine)
    app.state.ctx = ServiceContext(
        session_factory=factory,
        gateway=gateway or GatewayStub(),
        taxonomy=taxonomy or TaxonomyStub(),
        suggestions=suggestions or SuggestionPoolStub(),
        review_queue=review_queue or ReviewQueueStub(),
        min_conf=settings.min_conf,
        prompt_version=settings.prompt_version,
        org_id=uuid.UUID(int=0),
        site_id=uuid.UUID(int=0),
        created_by="service",
    )

    def ctx() -> ServiceContext:
        return app.state.ctx

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "prompt_version": settings.prompt_version}

    @app.post("/api/sd/items/{item_id}/extract", response_model=ExtractResponse)
    def post_extract(item_id: str) -> dict:
        try:
            return extract_item(ctx(), item_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sd/extract/prefill", response_model=ExtractResponse)
    def post_prefill(body: TextExtractRequest) -> dict:
        return extract_text(ctx(), body.text, item_id=None)

    return app