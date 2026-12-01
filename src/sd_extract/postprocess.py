"""Post-processing rules for raw model output (S3-MATCH-004).

Four rules, applied in this order:

1. Codes absent from the currently effective S2-TAX dictionary are removed and
   recorded in ``ai_extract.dropped`` together with the raw value and a reason,
   so the decision is auditable later.
2. A field whose ``evidence`` is not a substring of the item's own text has its
   value blanked; a code whose evidence is not grounded is dropped outright.
3. A field whose confidence is below ``SD_MIN_CONF`` is blanked and marked
   pending confirmation; a code below the threshold is dropped and marked.
4. Dictionary-external phrasings are pushed to the S2-TAX new-label suggestion
   pool (stub). Rule 4 is a separate action from rule 1: a code can be dropped
   *and* its phrasing still worth proposing as a new label.

Amounts are never computed by AI: any ``amount_fen`` the model returns is
blanked and marked as needing finance confirmation instead.
"""

from __future__ import annotations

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
        confidence = float(node.get("confidence", 0.0))
        result.confidence[key] = confidence

        if key in MONEY_FIELDS and value not in (None, ""):
            result.needs_confirm.append({"field": key, "reason": "amount_requires_finance"})
            cleaned[key] = {**node, "value": _blank(value)}
            continue

        if value in (None, ""):
            cleaned[key] = dict(node)
            continue

        if not is_grounded(evidence, source_text):
            result.needs_confirm.append({"field": key, "reason": "evidence_not_substring"})
            cleaned[key] = {**node, "value": _blank(value)}
            continue

        if confidence < min_conf:
            result.needs_confirm.append({"field": key, "reason": "low_confidence"})
            cleaned[key] = {**node, "value": _blank(value)}
            continue

        cleaned[key] = dict(node)

    for entry in payload.get("codes") or []:
        code = str(entry.get("code", ""))
        evidence = entry.get("evidence", "")
        confidence = float(entry.get("confidence", 0.0))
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