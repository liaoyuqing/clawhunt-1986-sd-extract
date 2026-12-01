"""S2-TAX dictionary + new-label suggestion pool stubs."""

from __future__ import annotations

from collections.abc import Iterable


class TaxonomyStub:
    """Valid-code set for the currently effective dictionary version."""

    def __init__(self, valid_codes: Iterable[str] = (), version: str = "tax-stub-2026.11") -> None:
        self.valid_codes: set[str] = set(valid_codes)
        self.version = version

    def is_valid_code(self, code: str) -> bool:
        return code in self.valid_codes

    def knows_label(self, phrase: str) -> bool:
        needle = (phrase or "").strip().casefold()
        return any(needle == c.casefold() for c in self.valid_codes)


class SuggestionPoolStub:
    """Records dictionary-external phrasings that should become new S2-TAX labels."""

    def __init__(self) -> None:
        self.suggestions: list[dict] = []

    def submit(
        self,
        phrase: str,
        *,
        raw_code: str | None = None,
        item_id: str | None = None,
        source: str = "ai_extract",
        reason: str = "not_in_dictionary",
    ) -> dict:
        record = {
            "phrase": (phrase or "").strip(),
            "raw_code": raw_code,
            "item_id": item_id,
            "source": source,
            "reason": reason,
        }
        self.suggestions.append(record)
        return record