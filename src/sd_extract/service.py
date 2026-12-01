"""Extraction pipeline: gateway call, schema validation, one retry, postprocess, persist, L1 queue."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from .models import AiExtract, ReviewL1, SdItem
from .postprocess import postprocess
from .schema import SchemaViolation, validate_payload

STATUS_READY = "ready_for_review"
STATUS_FAILED = "extract_failed"


@dataclass
class ServiceContext:
    """Everything the pipeline needs, injected so the test suite stays offline."""

    session_factory: Any
    gateway: Any
    taxonomy: Any
    suggestions: Any
    review_queue: Any
    min_conf: float
    prompt_version: str
    org_id: uuid.UUID
    site_id: uuid.UUID
    created_by: str


def build_prompt(text: str, prompt_version: str, error_hint: str | None = None) -> str:
    """Prompt shell handed to S3-MATCH-003; the prompt body itself is owned there."""
    lines = [
        f"[prompt_version={prompt_version}]",
        "Extract supply/demand fields as JSON. Every evidence value must be copied",
        "verbatim from the item text. Never compute or infer an amount.",
        "--- item text ---",
        text,
    ]
    if error_hint:
        lines += [
            "--- previous answer was rejected by JSON Schema ---",
            error_hint,
            "Return a corrected JSON object only.",
        ]
    return "\n".join(lines)


def run_completion(ctx: ServiceContext, text: str) -> tuple[dict[str, Any] | None, int, str | None]:
    """Call the gateway, validate, and retry exactly once with the validator error.

    Returns ``(payload, attempts, error)``. ``payload`` is ``None`` when the first
    answer and the single retry both fail validation; the caller then persists an
    ``extract_failed`` row so an employee can fill the item in by hand.
    """
    attempts = 0
    error: str | None = None
    hint: str | None = None
    prompt = build_prompt(text, ctx.prompt_version)
    for _ in range(2):
        attempts += 1
        raw = ctx.gateway.complete(prompt, prompt_version=ctx.prompt_version, error_hint=hint)
        try:
            return validate_payload(raw), attempts, None
        except SchemaViolation as exc:
            error = str(exc)
            hint = "\n".join(exc.errors)
    return None, attempts, error

def persist_extract(
    ctx: ServiceContext,
    *,
    item: SdItem,
    payload: dict[str, Any] | None,
    attempts: int,
    error: str | None,
) -> tuple[AiExtract, dict]:
    """Write one ai_extract row and enqueue exactly one L1 review record."""
    session = ctx.session_factory()
    try:
        if payload is None:
            extract = AiExtract(
                org_id=ctx.org_id,
                site_id=ctx.site_id,
                created_by=ctx.created_by,
                item_id=item.id,
                status=STATUS_FAILED,
                payload={},
                dropped=[],
                confidence={},
                needs_confirm=[],
                model_name=ctx.gateway.model_name,
                prompt_version=ctx.prompt_version,
                attempts=attempts,
                error=error,
            )
            session.add(extract)
            session.flush()
            record = ctx.review_queue.enqueue_l1(
                extract_id=str(extract.id),
                item_id=str(item.id),
                model_name=ctx.gateway.model_name,
                prompt_version=ctx.prompt_version,
                status="pending_manual_fill",
                needs_manual_fill=True,
            )
            review = ReviewL1(
                org_id=ctx.org_id,
                site_id=ctx.site_id,
                created_by=ctx.created_by,
                extract_id=extract.id,
                item_id=item.id,
                level="L1",
                status="pending_manual_fill",
                source="ai_extract",
            )
            session.add(review)
            extract.record_id = uuid.UUID(record["id"])
            session.commit()
            return extract, record

        result = postprocess(
            payload,
            source_text=item.body_text,
            taxonomy=ctx.taxonomy,
            suggestions=ctx.suggestions,
            min_conf=ctx.min_conf,
            item_id=str(item.id),
        )
        extract = AiExtract(
            org_id=ctx.org_id,
            site_id=ctx.site_id,
            created_by=ctx.created_by,
            item_id=item.id,
            status=STATUS_READY,
            payload=result.payload,
            dropped=result.dropped,
            confidence=result.confidence,
            needs_confirm=result.needs_confirm,
            model_name=ctx.gateway.model_name,
            prompt_version=ctx.prompt_version,
            attempts=attempts,
            error=None,
        )
        session.add(extract)
        session.flush()
        record = ctx.review_queue.enqueue_l1(
            extract_id=str(extract.id),
            item_id=str(item.id),
            model_name=ctx.gateway.model_name,
            prompt_version=ctx.prompt_version,
            status="pending",
            needs_manual_fill=False,
        )
        review = ReviewL1(
            org_id=ctx.org_id,
            site_id=ctx.site_id,
            created_by=ctx.created_by,
            extract_id=extract.id,
            item_id=item.id,
            level="L1",
            status="pending",
            source="ai_extract",
        )
        session.add(review)
        extract.record_id = uuid.UUID(record["id"])
        session.commit()
        return extract, record
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

def extract_item(ctx: ServiceContext, item_id: str | uuid.UUID) -> dict[str, Any]:
    """Extract one stored supply/demand item by id; this backs the HTTP route."""
    session = ctx.session_factory()
    try:
        item = session.get(SdItem, uuid.UUID(str(item_id)))
        if item is None or item.deleted_at is not None:
            raise LookupError(f"item not found: {item_id}")
        payload, attempts, error = run_completion(ctx, item.body_text)
        extract, record = persist_extract(ctx, item=item, payload=payload, attempts=attempts, error=error)
        return _result(extract, record, preview=False)
    finally:
        session.close()


def extract_text(ctx: ServiceContext, text: str, *, item_id: str | None = None) -> dict[str, Any]:
    """Extract from raw text; used by the mini-program publish page for prefill.

    With ``item_id`` the run is persisted and enqueued exactly like
    :func:`extract_item`. Without it the call is a side-effect-free preview:
    nothing is written to ``ai_extract`` and no L1 record is created, because
    there is no supply/demand item for a reviewer to approve against.
    """
    payload, attempts, error = run_completion(ctx, text)
    if item_id is None:
        preview = None
        if payload is not None:
            preview = postprocess(
                payload,
                source_text=text,
                taxonomy=ctx.taxonomy,
                suggestions=ctx.suggestions,
                min_conf=ctx.min_conf,
                item_id=None,
            ).payload
        return {
            "ok": payload is not None,
            "preview": True,
            "extract_id": None,
            "status": None,
            "attempts": attempts,
            "payload": preview,
            "dropped": [],
            "needs_confirm": [],
            "confidence": {},
            "model_name": ctx.gateway.model_name,
            "prompt_version": ctx.prompt_version,
            "review_record_id": None,
            "error": error,
        }
    session = ctx.session_factory()
    try:
        item = session.get(SdItem, uuid.UUID(str(item_id)))
        if item is None or item.deleted_at is not None:
            raise LookupError(f"item not found: {item_id}")
        extract, record = persist_extract(ctx, item=item, payload=payload, attempts=attempts, error=error)
        return _result(extract, record, preview=False)
    finally:
        session.close()


def _result(extract: AiExtract, record: dict, *, preview: bool) -> dict[str, Any]:
    return {
        "ok": extract.status == STATUS_READY,
        "preview": preview,
        "extract_id": str(extract.id),
        "status": extract.status,
        "attempts": extract.attempts,
        "payload": extract.payload,
        "dropped": extract.dropped,
        "needs_confirm": extract.needs_confirm,
        "confidence": extract.confidence,
        "model_name": extract.model_name,
        "prompt_version": extract.prompt_version,
        "review_record_id": record["id"],
        "error": extract.error,
    }


def extract_for_prefill(ctx: ServiceContext, text: str) -> dict[str, Any]:
    """Public export for S3-MINI: prefill a publish form from raw text, no writes."""
    return extract_text(ctx, text, item_id=None)