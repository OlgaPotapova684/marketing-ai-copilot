from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models import ProductTask
from app.services.llm_client import LLMClient, LLMResult, parse_strict_json


SYSTEM_PROMPT = """\
Ты — AI‑копилот отдела маркетинга B2C интернет‑магазина БАДов.

Ключевое:
- Никаких медицинских обещаний (нельзя: "лечит", "излечивает", "гарантирует", "снимает диагноз", "профилактика заболеваний", "вылечит", "устранит болезнь" и т.п.).
- Нельзя придумывать дозировки/способ применения/противопоказания/исследования. Если данных нет — явно укажи, что это нужно проверить человеком.
- Тон: нейтрально‑маркетинговый, без агрессивных гарантий.
- Выход строго в JSON. Никакого текста вокруг.
"""


@dataclass(frozen=True)
class ProductDraft:
    category: str
    subcategory: str
    seo_description: str
    bullets: list[str]
    faq: list[dict[str, str]]  # [{"q": "...", "a": "..."}]
    warnings: list[str]


def _user_prompt(task: ProductTask) -> str:
    competitor_lines = [ln.strip() for ln in (task.competitor_links or "").splitlines() if ln.strip()]
    competitor_part = "\n".join(f"- {ln}" for ln in competitor_lines) if competitor_lines else "(нет)"

    return f"""\
Сгенерируй черновик контента для карточки товара БАД (SKU).

Входные данные (как есть, из брифа):
- SKU: {task.sku}
- Название: {task.title}
- Бренд/линейка: {task.brand or "(не указано)"}
- Форма выпуска: {task.form or "(не указано)"}
- Состав (из брифа): {task.ingredients or "(не указано)"}
- Ссылки конкурентов (опционально):\n{competitor_part}

Требования к JSON (строго):
{{
  "category": "строка (внутренняя категория)",
  "subcategory": "строка (подкатегория)",
  "seo_description": "строка 900-1200 знаков, без мед. обещаний",
  "bullets": ["4-6 буллетов, каждый 1 строка, без мед. обещаний"],
  "faq": [
    {{"q": "вопрос", "a": "ответ без выдуманных дозировок/исследований"}}
  ],
  "warnings": ["что проверить человеку (состав/дозировки/claims/источники)"]
}}

Правила:
- Если нет данных по дозировкам/применению — не придумывай. В FAQ/Warnings скажи "уточнить по этикетке/источнику".
- Избегай слов и формулировок медицинских claims.
- Верни ТОЛЬКО JSON.
"""


def generate_product_draft(task: ProductTask) -> tuple[ProductDraft, LLMResult, Any]:
    """
    Returns:
    - parsed ProductDraft
    - raw LLMResult (content + usage)
    - parsed_json (for debugging/tests)
    """
    client = LLMClient()
    result = client.chat_json(system=SYSTEM_PROMPT, user=_user_prompt(task))
    parsed = parse_strict_json(result.content)

    draft = ProductDraft(
        category=str(parsed.get("category", "")).strip(),
        subcategory=str(parsed.get("subcategory", "")).strip(),
        seo_description=str(parsed.get("seo_description", "")).strip(),
        bullets=[str(x).strip() for x in (parsed.get("bullets") or []) if str(x).strip()],
        faq=[
            {"q": str(it.get("q", "")).strip(), "a": str(it.get("a", "")).strip()}
            for it in (parsed.get("faq") or [])
            if isinstance(it, dict)
        ],
        warnings=[str(x).strip() for x in (parsed.get("warnings") or []) if str(x).strip()],
    )
    return draft, result, parsed

