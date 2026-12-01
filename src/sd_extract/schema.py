"""JSON Schema for the S3-MATCH-003 payload returned through S5-GW."""

from __future__ import annotations

import json
from typing import Any

FIELD = {
    "type": "object",
    "required": ["value", "evidence", "confidence"],
    "additionalProperties": False,
    "properties": {
        "value": {"type": ["string", "number", "null"], "maxLength": 400},
        "evidence": {"type": "string", "minLength": 1, "maxLength": 400},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
}

EXTRACT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["sd_type", "title", "summary", "codes"],
    "additionalProperties": False,
    "properties": {
        "sd_type": {"$ref": "#/$defs/field"},
        "title": {"$ref": "#/$defs/field"},
        "summary": {"$ref": "#/$defs/field"},
        "label_phrase": {"anyOf": [{"$ref": "#/$defs/field"}, {"type": "null"}]},
        "amount_fen": {"anyOf": [{"$ref": "#/$defs/field"}, {"type": "null"}]},
        "codes": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "required": ["code", "evidence", "confidence"],
                "additionalProperties": False,
                "properties": {
                    "code": {"type": "string", "minLength": 1, "maxLength": 64},
                    "evidence": {"type": "string", "minLength": 1, "maxLength": 400},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        },
    },
    "$defs": {"field": FIELD},
}


class SchemaViolation(Exception):
    """Raised when a model answer does not satisfy EXTRACT_SCHEMA."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors) or "schema violation")
        self.errors = errors


def validate_payload(raw: str, schema: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse and validate one model answer; raise SchemaViolation for the retry hint."""
    import jsonschema

    schema = schema or EXTRACT_SCHEMA
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SchemaViolation([f"not json: {exc.msg} at char {exc.pos}"]) from exc
    if not isinstance(payload, dict):
        raise SchemaViolation([f"<root>: expected object, got {type(payload).__name__}"])
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda e: list(map(str, e.absolute_path)))
    if errors:
        raise SchemaViolation(
            [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in errors]
        )
    return payload