"""Small text helpers shared by API responses and rendered documents."""

from __future__ import annotations

import re

_REF = re.compile(r"\s*\[(?:[0-9a-f]{32})(?:\s*,\s*[0-9a-f]{32})*\]")


def strip_refs(text: str | None) -> str | None:
    """Remove internal finding-id citations such as "[3f2a...]" from client-facing text."""
    if not text:
        return text
    return re.sub(r"\s+([.,;:])", r"\1", _REF.sub("", text)).strip()
