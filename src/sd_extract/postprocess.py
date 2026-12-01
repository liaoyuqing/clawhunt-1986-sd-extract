"""Post-processing rules for raw model output (S3-MATCH-004).

Rules, applied per field in this order:

1. Evidence grounding comes first: a field whose ``evidence`` is not a substring
   of the item's own text is cleared **as a whole** -- both ``value`` and
   ``evidence`` are blanked -- and the original evidence is copied into
   ``needs_confirm`` so the audit trail survives outside the cleared field.
   Grounding precedes the empty-value short-circuit on purpose: a field that
   arrives with an empty value but fabricated evidence must still be cleared
   instead of passing through. A code whose evidence is not grounded is dropped.
2. Amounts are never computed by AI: any ``amount_fen`` the model returns is
   blanked and marked as needing finance confirmation instead.
3. A field whose confidence is below ``SD_MIN_CONF`` is blanked and marked
   pending confirmation; a code below the threshold is dropped and marked.
4. Codes absent from the currently effective S2-TAX dictionary are removed and
   recorded in ``ai_extract.dropped`` together with the raw value and a reason,
   so the decision is auditable later. Dictionary-external phrasings are pushed
   to the S2-TAX new-label suggestion pool (stub). Rule 4 is a separate action
   from the dictionary drop: a code can be dropped *and* its phrasing still worth
   proposing as a new label.

Confidence values are parsed defensively: a non-numeric, boolean, NaN or infinite
value is treated as ``0.0`` and recorded as ``confidence_not_numeric`` instead of
raising, so a malformed model answer can never turn an extraction into a 500.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from .stubs.taxonomy import SuggestionPoolStub, TaxonomyStub

FIELD_KEYS = ("sd_type", "title", "summary", "label_phrase", "amount_fen")
MONEY_FIELDS = ("amount_fen",)
WHITESPACE = re.compile(r"\s+")


def normalize_for_match(text: str) -> str:
    """Compare-only normalization: NFKC folding plus removal of all whitespace.

    The stored evidence string is never rewritten. This helper exists only to
    decide whether evidence occurs in the item text, so that a full-width space
    (U+3000), a doubled space, or a line break inserted by the model does not
    masquerade as a mismatch. Removing whitespace entirely is deliberate: for
    Chinese item text a space is layout noise, and keeping it would reject
    evidence that a human reader considers identical. The trade-off is that an
    evidence string differing only by whitespace counts as grounded.
    """
    if not text:
        return ""
    folded = unicodedata.normalize("NFKC", text)
    return WHITESPACE.sub("", folded)


def is_grounded(evidence: str | None, source_text: str) -> bool:
    """True when evidence occurs in the item text, ignoring width and spacing noise."""
    needle = normalize_for_match(evidence or "")
    if not needle:
        return False
    return needle in normalize_for_match(source_text)


def _blank(value: Any) -> Any:
    return "" if isinstance(value, str) else None


def _coerce_confidence(raw: Any) -> tuple[float, bool]:
    """Parse a model-supplied confidence without ever raising.

    Returns ``(value, ok)``. Booleans, ``None``, non-numeric strings, NaN and
    infinities all yield ``(0.0, False)`` so the caller can record
    ``confidence_not_numeric`` instead of letting a ``TypeError``/``ValueError``
    bubble up into a 500. A well-formed number in [0, 1] yields ``(v, True)``.
    """
    if isinstance(raw, bool) or raw is None:
        return 0.0, False
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.0, False
    if not math.isfinite(value):
        return 0.0, False
    if value < 0.0 or value > 1.0:
        return 0.0, False
    return value, True


@dataclass
class PostprocessResult:
    """Cleaned payload plus every audit trail the caller must persist."""

    payload: dict[str, Any] = field(default_factory=dict)
    dropped: list[dict] = field(default_factory=list)
    needs_confirm: list[dict] = field(default_factory=list)
    confidence: dict[str, float] = field(default_factory=dict)
    suggestions: list[dict] = field(default_factory=list)


def postprocess(
    payload: dict[str, Any],
    *,
    source_text: str,
    taxonomy: TaxonomyStub,
    suggestions: SuggestionPoolStub,
    min_conf: float,
    item_id: str | None = None,
) -> PostprocessResult:
    """Apply the four rules to one schema-valid payload."""
    result = PostprocessResult()
    cleaned: dict[str, Any] = {"codes": []}

    for key in FIELD_KEYS:
        node = payload.get(key)
        if node is None:
            cleaned[key] = None
            continue
        value = node.get("value")
        evidence = node.get("evidence")
        confidence, conf_ok = _coerce_confidence(node.get("confidence"))
        result.confidence[key] = confidence
        if not conf_ok:
            result.needs_confirm.append({"field": key, "reason": "confidence_not_numeric"})

        # Grounding first: fabricated evidence clears the whole field (value and
        # evidence alike) and the original evidence moves to the audit list.
        if not is_grounded(evidence, source_text):
            result.needs_confirm.append(
                {"field": key, "reason": "evidence_not_substring", "evidence": evidence}
            )
            result.confidence[key] = 0.0
            cleaned[key] = {
                **node,
                "value": _blank(value),
                "evidence": _blank(evidence),
                "confidence": 0.0,
            }
            continue

        if key in MONEY_FIELDS and value not in (None, ""):
            result.needs_confirm.append({"field": key, "reason": "amount_requires_finance"})
            # 金额必须财务确认：值清空的同时把置信度归零，避免「空值 + 高置信度」自相矛盾
            result.confidence[key] = 0.0
            cleaned[key] = {**node, "value": _blank(value), "confidence": 0.0}
            continue

        if value in (None, ""):
            cleaned[key] = dict(node)
            continue

        if confidence < min_conf:
            result.needs_confirm.append({"field": key, "reason": "low_confidence"})
            result.confidence[key] = 0.0
            cleaned[key] = {**node, "value": _blank(value), "confidence": 0.0}
            continue

        cleaned[key] = dict(node)

    for entry in payload.get("codes") or []:
        code = str(entry.get("code", ""))
        evidence = entry.get("evidence", "")
        confidence, conf_ok = _coerce_confidence(entry.get("confidence"))
        if not taxonomy.is_valid_code(code):
            result.dropped.append(
                {
                    "code": code,
                    "reason": "code_not_in_dictionary",
                    "evidence": evidence,
                    "confidence": confidence,
                }
            )
            result.suggestions.append(
                suggestions.submit(
                    phrase=evidence or code,
                    raw_code=code,
                    item_id=item_id,
                    reason="code_not_in_dictionary",
                )
            )
            continue
        if not is_grounded(evidence, source_text):
            result.dropped.append(
                {
                    "code": code,
                    "reason": "evidence_not_substring",
                    "evidence": evidence,
                    "confidence": confidence,
                }
            )
            continue
        if not conf_ok:
            result.dropped.append(
                {
                    "code": code,
                    "reason": "confidence_not_numeric",
                    "evidence": evidence,
                    "confidence": confidence,
                }
            )
            result.needs_confirm.append(
                {"field": "codes", "code": code, "reason": "confidence_not_numeric"}
            )
            continue
        if confidence < min_conf:
            result.dropped.append(
                {
                    "code": code,
                    "reason": "low_confidence",
                    "evidence": evidence,
                    "confidence": confidence,
                }
            )
            result.needs_confirm.append({"field": "codes", "code": code, "reason": "low_confidence"})
            continue
        cleaned["codes"].append(dict(entry))

    phrase_node = payload.get("label_phrase") or {}
    phrase = (phrase_node.get("value") or "")
    if isinstance(phrase, str) and phrase.strip() and not taxonomy.knows_label(phrase):
        result.suggestions.append(
            suggestions.submit(
                phrase=phrase.strip(),
                item_id=item_id,
                reason="phrase_not_in_dictionary",
            )
        )

    cleaned.setdefault("label_phrase", None)
    result.payload = cleaned
    return result