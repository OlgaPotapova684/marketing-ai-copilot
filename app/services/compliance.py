from __future__ import annotations

import re
from dataclasses import dataclass


DEFAULT_FORBIDDEN_PATTERNS: list[str] = [
    r"\bлечит\b",
    r"\bвылеч(ит|ивает|и)\b",
    r"\bизлеч(ит|ивает|и)\b",
    r"\bгарант(ирует|ия|ируем)\b",
    r"\bснимает диагноз\b",
    r"\bпрофилактик(а|и)\s+заболеван",
    r"\bустраняет\b\s+(болезнь|заболеван)",
    r"\bпредотвращает\b\s+(болезнь|заболеван)",
    r"\bлечени(е|я)\b",
    r"\bтерапи(я|и)\b",
    r"\bдиагноз\b",
]


@dataclass(frozen=True)
class ComplianceHit:
    pattern: str
    match: str
    start: int
    end: int


def find_compliance_hits(text: str, patterns: list[str] | None = None) -> list[ComplianceHit]:
    """
    Find forbidden medical-claims phrases (case-insensitive).
    Returns spans so UI can highlight.
    """
    if not text:
        return []
    pats = patterns or DEFAULT_FORBIDDEN_PATTERNS
    hits: list[ComplianceHit] = []
    for pat in pats:
        rx = re.compile(pat, flags=re.IGNORECASE | re.UNICODE)
        for m in rx.finditer(text):
            hits.append(ComplianceHit(pattern=pat, match=m.group(0), start=m.start(), end=m.end()))
    # stable ordering: by start position then longer match first
    hits.sort(key=lambda h: (h.start, -(h.end - h.start)))
    return hits


def violations_count(text: str) -> int:
    return len(find_compliance_hits(text))

