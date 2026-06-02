# marketing-ai-copilot

Internal pilot: веб‑инструмент для B2C‑маркетинга БАДов с **human‑in‑the‑loop**, **compliance‑валидатором**, **аудит‑логом**, метриками и экспортом.

## Quickstart (локально)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
mkdir -p data uploads logs

uvicorn app.main:app --reload
```

Открыть: `http://127.0.0.1:8000`

## Демо-данные

- `samples/demo_reviews.csv` — CSV отзывов для сценария Reviews & Insights.

## Экспорт (MVP)

- `data/approved_products.csv` и `data/approved_products.json`
- `data/weekly_insights.md` и `data/weekly_insights.json`

## Тесты

```bash
pytest -q
```

## Screenshots / Metrics

TODO (для публичного GitHub): добавить 3–5 скринов UI и мини‑таблицу замеров “manual vs copilot”.
