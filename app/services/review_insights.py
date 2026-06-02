from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.models import ReviewBatch
from app.services.llm_client import LLMClient, LLMResult, parse_strict_json


SYSTEM_PROMPT = """\
Ты — AI‑аналитик маркетинга для B2C интернет‑магазина БАДов.

Задача: по CSV отзывов дать краткий, практичный отчёт для улучшения карточки товара и креативов.

Ограничения:
- Не делай медицинских обещаний и не интерпретируй отзывы как медицинские факты.
- Если в отзывах есть медицинские утверждения — пометь это как риск/комплаенс.
- Выход строго в JSON. Никакого текста вокруг.
"""


@dataclass(frozen=True)
class ReviewsInsights:
    summary: str
    benefits: list[str]
    pains: list[str]
    objections: list[str]
    quotes: list[str]
    recommendations: list[str]
    tone: str
    themes: list[str]
    compliance_flags: list[str]


def _read_reviews_csv(path: Path, limit: int = 200) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    reader = csv.DictReader(text.splitlines())
    rows: list[dict[str, str]] = []
    for i, row in enumerate(reader):
        if i >= limit:
            break
        # normalize keys
        norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        rows.append(norm)
    return rows


def _user_prompt(batch: ReviewBatch, reviews: list[dict[str, str]]) -> str:
    return f"""\
Дай инсайты по отзывам (CSV), SKU: {batch.sku or "(unknown)"}.

Вот записи (массив объектов, ключи могут быть: text, rating, date, sku):
{json.dumps(reviews, ensure_ascii=False)}

Верни строго JSON по схеме:
{{
  "summary": "1-2 абзаца",
  "benefits": ["5-10 пунктов"],
  "pains": ["5-10 пунктов"],
  "objections": ["5-10 пунктов"],
  "quotes": ["3-5 коротких цитат из отзывов (без выдумывания)"],
  "recommendations": ["что улучшить в карточке/креативах (5-10)"],
  "tone": "общая тональность одним словом/короткой фразой",
  "themes": ["темы/топики (5-10)"],
  "compliance_flags": ["потенциальные мед. claims/риски (0-5)"]
}}

Правила:
- Quotes должны быть дословными фрагментами из text.
- Не придумывай то, чего нет в данных.
- Верни ТОЛЬКО JSON.
"""


def analyze_reviews(batch: ReviewBatch, csv_path: Path) -> tuple[ReviewsInsights, LLMResult, Any, str]:
    """
    Returns:
    - parsed ReviewsInsights
    - raw LLMResult (content + usage)
    - parsed_json (for debugging/tests)
    - report_md (simple markdown for export)
    """
    reviews = _read_reviews_csv(csv_path)
    client = LLMClient()
    result = client.chat_json(system=SYSTEM_PROMPT, user=_user_prompt(batch, reviews))
    parsed = parse_strict_json(result.content)

    insights = ReviewsInsights(
        summary=str(parsed.get("summary", "")).strip(),
        benefits=[str(x).strip() for x in (parsed.get("benefits") or []) if str(x).strip()],
        pains=[str(x).strip() for x in (parsed.get("pains") or []) if str(x).strip()],
        objections=[str(x).strip() for x in (parsed.get("objections") or []) if str(x).strip()],
        quotes=[str(x).strip() for x in (parsed.get("quotes") or []) if str(x).strip()],
        recommendations=[str(x).strip() for x in (parsed.get("recommendations") or []) if str(x).strip()],
        tone=str(parsed.get("tone", "")).strip(),
        themes=[str(x).strip() for x in (parsed.get("themes") or []) if str(x).strip()],
        compliance_flags=[str(x).strip() for x in (parsed.get("compliance_flags") or []) if str(x).strip()],
    )

    report_md = "\n".join(
        [
            f"# Weekly insights — {batch.sku or 'all'}",
            "",
            "## Summary",
            insights.summary or "—",
            "",
            "## Benefits",
            *(f"- {x}" for x in insights.benefits[:10]),
            "",
            "## Pains",
            *(f"- {x}" for x in insights.pains[:10]),
            "",
            "## Objections",
            *(f"- {x}" for x in insights.objections[:10]),
            "",
            "## Quotes",
            *(f"> {x}" for x in insights.quotes[:5]),
            "",
            "## Recommendations",
            *(f"- {x}" for x in insights.recommendations[:10]),
            "",
            "## Tone & Themes",
            f"- Tone: {insights.tone or '—'}",
            *(f"- {x}" for x in insights.themes[:10]),
            "",
            "## Compliance flags",
            *(f"- {x}" for x in insights.compliance_flags[:5]),
            "",
        ]
    )

    return insights, result, parsed, report_md

