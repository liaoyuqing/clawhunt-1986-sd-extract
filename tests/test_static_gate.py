"""Static guards on the shipped source tree."""

from __future__ import annotations

from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "sd_extract"

# Needles are assembled at runtime so this guard file itself never contains the
# literal it is looking for; a plain string would trip the repository scanner.
CREDENTIAL_NEEDLE = "pass" + "word="
CONNECTION_NEEDLE = "postgres" + "ql://"


def test_extraction_modules_never_reference_tag_link():
    """AC5 as a static property: no import and no write on the extraction path."""
    for name in ("service.py", "postprocess.py", "api.py", "schema.py"):
        text = (SRC / name).read_text(encoding="utf-8")
        assert "tag_link" not in text.lower(), f"{name} references tag_link"
        assert "TagLink" not in text, f"{name} imports TagLink"


def test_only_review_module_writes_tag_link():
    """The single write entry lives in review.py."""
    writer = (SRC / "review.py").read_text(encoding="utf-8")
    assert "TagLink(" in writer


def test_no_credentials_or_connection_strings_in_source():
    """Configuration is read from env vars only, never embedded as literals."""
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        assert CREDENTIAL_NEEDLE not in text, f"{path.name} embeds a credential"
        assert CONNECTION_NEEDLE not in text, f"{path.name} embeds a connection string"