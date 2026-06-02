from __future__ import annotations

import json
from datetime import datetime
import csv
from pathlib import Path

from fastapi import FastAPI, Request, Form, Depends, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select, desc, func
from sqlalchemy.orm import Session

from app.config import ROOT_DIR, DATA_DIR, UPLOADS_DIR
from app.db import Base, get_engine, get_db
from app.models import ProductTask, AuditLog, ReviewBatch
from app.services.product_content import generate_product_draft
from app.services.compliance import find_compliance_hits
from app.services.review_insights import analyze_reviews


def create_app() -> FastAPI:
    app = FastAPI(title="marketing-ai-copilot")

    # Workaround for a Jinja2 caching issue on newer Python/Jinja combos:
    # disable template cache to avoid unhashable cache keys.
    templates_dir = str(ROOT_DIR / "app" / "templates")
    env = Environment(
        loader=FileSystemLoader(templates_dir),
        autoescape=select_autoescape(["html", "xml"]),
        cache_size=0,
    )
    templates = Jinja2Templates(env=env)

    static_dir = ROOT_DIR / "app" / "static"
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.on_event("startup")
    def _startup() -> None:
        engine = get_engine()
        Base.metadata.create_all(bind=engine)

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return templates.TemplateResponse(
            request,
            "home.html",
            {"request": request},
        )

    @app.get("/products", response_class=HTMLResponse)
    def products_list(request: Request, db: Session = Depends(get_db)):
        items = db.execute(select(ProductTask).order_by(ProductTask.created_at.desc())).scalars().all()
        return templates.TemplateResponse(
            request,
            "products_list.html",
            {"request": request, "items": items},
        )

    @app.get("/stats", response_class=HTMLResponse)
    def stats(request: Request, db: Session = Depends(get_db)):
        # status counts
        rows = db.execute(select(ProductTask.status, func.count()).group_by(ProductTask.status)).all()
        status_counts = {status: int(cnt) for status, cnt in rows}

        def _median_minutes(values: list[float]) -> float | None:
            if not values:
                return None
            s = sorted(values)
            mid = len(s) // 2
            if len(s) % 2:
                return s[mid]
            return (s[mid - 1] + s[mid]) / 2.0

        # Review time: generated -> approved (audit), closer to active human-in-the-loop work
        approved_ids = (
            db.execute(select(ProductTask.id).where(ProductTask.approved_at.is_not(None))).scalars().all()
        )
        review_minutes: list[float] = []
        e2e_minutes: list[float] = []
        for task_id in approved_ids:
            task = db.get(ProductTask, task_id)
            if task is None or task.approved_at is None:
                continue
            e2e_minutes.append((task.approved_at - task.created_at).total_seconds() / 60.0)

            logs = (
                db.execute(
                    select(AuditLog.action, AuditLog.created_at)
                    .where(AuditLog.entity_type == "product_task", AuditLog.entity_id == task_id)
                    .order_by(AuditLog.created_at)
                )
                .all()
            )
            generated_at = None
            approved_at = None
            for action, at in logs:
                if action == "generated":
                    generated_at = at
                elif action == "approved":
                    approved_at = at
            if generated_at and approved_at and approved_at >= generated_at:
                review_minutes.append((approved_at - generated_at).total_seconds() / 60.0)

        avg_review_minutes = (sum(review_minutes) / len(review_minutes)) if review_minutes else None
        median_review_minutes = _median_minutes(review_minutes)
        avg_e2e_minutes = (sum(e2e_minutes) / len(e2e_minutes)) if e2e_minutes else None

        # avg violations_count and avg total_tokens over tasks with generated content (total_tokens>0)
        gen_rows = db.execute(select(ProductTask.violations_count, ProductTask.total_tokens).where(ProductTask.total_tokens > 0)).all()
        avg_violations = None
        avg_tokens = None
        if gen_rows:
            avg_violations = sum(int(v or 0) for v, _t in gen_rows) / len(gen_rows)
            avg_tokens = sum(int(t or 0) for _v, t in gen_rows) / len(gen_rows)

        return templates.TemplateResponse(
            request,
            "stats.html",
            {
                "request": request,
                "status_counts": status_counts,
                "avg_review_minutes": avg_review_minutes,
                "median_review_minutes": median_review_minutes,
                "avg_e2e_minutes": avg_e2e_minutes,
                "avg_violations": avg_violations,
                "avg_tokens": avg_tokens,
                "generated_count": len(gen_rows),
                "review_sample_count": len(review_minutes),
                "approved_count": len(e2e_minutes),
            },
        )

    @app.get("/reviews", response_class=HTMLResponse)
    def reviews_list(request: Request, db: Session = Depends(get_db)):
        items = db.execute(select(ReviewBatch).order_by(ReviewBatch.created_at.desc())).scalars().all()
        return templates.TemplateResponse(
            request,
            "reviews_list.html",
            {"request": request, "items": items},
        )

    @app.get("/reviews/{batch_id}", response_class=HTMLResponse)
    def review_detail(batch_id: int, request: Request, db: Session = Depends(get_db)):
        item = db.get(ReviewBatch, batch_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Review batch not found")
        audit = (
            db.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "review_batch", AuditLog.entity_id == batch_id)
                .order_by(desc(AuditLog.created_at))
                .limit(20)
            )
            .scalars()
            .all()
        )
        return templates.TemplateResponse(
            request,
            "review_detail.html",
            {"request": request, "item": item, "audit": audit},
        )

    @app.post("/reviews/{batch_id}/analyze")
    def review_analyze(batch_id: int, db: Session = Depends(get_db)):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="review_batch",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        item = db.get(ReviewBatch, batch_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Review batch not found")

        csv_path = UPLOADS_DIR / item.source_filename
        if not csv_path.exists():
            write_audit("analyze_failed", batch_id, {"error": "file_missing", "path": str(csv_path)})
            db.commit()
            return RedirectResponse(url=f"/reviews/{batch_id}?analyze_error=1", status_code=303)

        try:
            insights, result, parsed, report_md = analyze_reviews(item, csv_path)
        except Exception as e:
            write_audit("analyze_failed", batch_id, {"error": repr(e)})
            db.commit()
            return RedirectResponse(url=f"/reviews/{batch_id}?analyze_error=1", status_code=303)

        item.insights_json = json.dumps(parsed, ensure_ascii=False)
        item.report_md = report_md
        item.prompt_tokens = result.usage.prompt_tokens
        item.completion_tokens = result.usage.completion_tokens
        item.total_tokens = result.usage.total_tokens
        item.status = "analyzed"

        write_audit(
            "analyzed",
            batch_id,
            {
                "prompt_tokens": item.prompt_tokens,
                "completion_tokens": item.completion_tokens,
                "total_tokens": item.total_tokens,
            },
        )
        db.add(item)
        db.commit()
        return RedirectResponse(url=f"/reviews/{batch_id}?analyzed=1", status_code=303)

    @app.post("/reviews/{batch_id}/export")
    def review_export(batch_id: int, db: Session = Depends(get_db)):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="review_batch",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        item = db.get(ReviewBatch, batch_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Review batch not found")
        if not item.report_md.strip() or not item.insights_json.strip():
            write_audit("export_blocked", batch_id, {"reason": "not_analyzed"})
            db.commit()
            return RedirectResponse(url=f"/reviews/{batch_id}?export_error=1", status_code=303)

        md_path = DATA_DIR / "weekly_insights.md"
        json_path = DATA_DIR / "weekly_insights.json"
        md_path.write_text(item.report_md, encoding="utf-8")
        json_path.write_text(item.insights_json, encoding="utf-8")

        item.status = "published"
        item.published_at = datetime.utcnow()
        write_audit("published", batch_id, {"published_at": item.published_at.isoformat()})
        db.add(item)
        db.commit()
        return RedirectResponse(url=f"/reviews/{batch_id}?exported=1", status_code=303)

    @app.get("/reviews/new", response_class=HTMLResponse)
    def reviews_new(request: Request):
        return templates.TemplateResponse(
            request,
            "reviews_new.html",
            {"request": request},
        )

    @app.post("/reviews/new")
    async def reviews_create(
        file: UploadFile = File(...),
        sku: str = Form(""),
        db: Session = Depends(get_db),
    ):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="review_batch",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        if not file.filename:
            raise HTTPException(status_code=400, detail="No file uploaded")

        safe_name = Path(file.filename).name
        stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        saved_name = f"{stamp}__{safe_name}"
        dest_path = UPLOADS_DIR / saved_name

        content = await file.read()
        dest_path.write_bytes(content)

        # Count CSV rows (excluding header if present)
        rows_count = 0
        try:
            text = content.decode("utf-8-sig", errors="replace")
            reader = csv.DictReader(text.splitlines())
            for _ in reader:
                rows_count += 1
        except Exception:
            # fall back: count lines minus header
            lines = content.splitlines()
            rows_count = max(0, len(lines) - 1)

        batch = ReviewBatch(
            status="uploaded",
            source_filename=saved_name,
            sku=sku.strip(),
            rows_count=rows_count,
        )
        db.add(batch)
        db.flush()
        write_audit(
            "uploaded",
            batch.id,
            {"filename": saved_name, "rows_count": rows_count, "sku": batch.sku},
        )
        db.commit()

        return RedirectResponse(url="/reviews?uploaded=1", status_code=303)

    @app.post("/products/export")
    def products_export(db: Session = Depends(get_db)):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="product_task",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        approved = (
            db.execute(select(ProductTask).where(ProductTask.status == "approved").order_by(ProductTask.approved_at.desc()))
            .scalars()
            .all()
        )

        csv_path = DATA_DIR / "approved_products.csv"
        json_path = DATA_DIR / "approved_products.json"

        rows: list[dict] = []
        for it in approved:
            row = {
                "id": it.id,
                "title": it.title,
                "category": it.category,
                "description": it.seo_description,
                "bullets": it.bullets,
                "faq": it.faq_json,
                "ingredients": it.ingredients,
                "form": it.form,
                "brand": it.brand,
                "approved_at": it.approved_at.isoformat() if it.approved_at else "",
            }
            rows.append(row)

        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "id",
                    "title",
                    "category",
                    "description",
                    "bullets",
                    "faq",
                    "ingredients",
                    "form",
                    "brand",
                    "approved_at",
                ],
            )
            writer.writeheader()
            writer.writerows(rows)

        json_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

        now = datetime.utcnow()
        for it in approved:
            it.status = "exported"
            it.exported_at = now
            write_audit("exported", it.id, {"exported_at": now.isoformat()})
            db.add(it)
        db.commit()

        return RedirectResponse(url="/products?exported=1", status_code=303)

    @app.get("/products/new", response_class=HTMLResponse)
    def products_new(request: Request):
        return templates.TemplateResponse(
            request,
            "products_new.html",
            {"request": request},
        )

    @app.post("/products/new")
    def products_create(
        sku: str = Form(...),
        title: str = Form(...),
        brand: str = Form(""),
        form: str = Form(""),
        ingredients: str = Form(""),
        competitor_links: str = Form(""),
        db: Session = Depends(get_db),
    ):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="product_task",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        task = ProductTask(
            sku=sku.strip(),
            title=title.strip(),
            brand=brand.strip(),
            form=form.strip(),
            ingredients=ingredients.strip(),
            competitor_links=competitor_links.strip(),
        )
        db.add(task)
        db.flush()  # populate task.id
        write_audit(
            action="created",
            entity_id=task.id,
            details={"sku": task.sku, "title": task.title},
        )
        db.commit()
        return RedirectResponse(url="/products", status_code=303)

    @app.get("/products/{product_id}", response_class=HTMLResponse)
    def product_detail(product_id: int, request: Request, db: Session = Depends(get_db)):
        item = db.get(ProductTask, product_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Product task not found")
        audit = (
            db.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "product_task", AuditLog.entity_id == product_id)
                .order_by(desc(AuditLog.created_at))
                .limit(20)
            )
            .scalars()
            .all()
        )

        compliance_text = "\n\n".join(
            [
                item.seo_description or "",
                item.bullets or "",
                item.faq_json or "",
                item.model_warnings or "",
            ]
        ).strip()
        hits = find_compliance_hits(compliance_text) if compliance_text else []

        checklist_ok = all(
            [
                item.compliance_no_med_claims,
                item.compliance_ingredients_verified,
                item.compliance_no_fake_dosage,
                item.compliance_no_fake_studies,
            ]
        )
        content_ready = bool(item.seo_description.strip()) and bool(item.bullets.strip())
        can_approve = checklist_ok and (len(hits) == 0) and content_ready
        return templates.TemplateResponse(
            request,
            "product_detail.html",
            {
                "request": request,
                "item": item,
                "audit": audit,
                "compliance_hits": hits,
                "can_approve": can_approve,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/products/{product_id}/generate")
    def product_generate(product_id: int, db: Session = Depends(get_db)):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="product_task",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        item = db.get(ProductTask, product_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Product task not found")

        try:
            draft, result, parsed = generate_product_draft(item)
        except Exception as e:
            write_audit("generate_failed", product_id, {"error": repr(e)})
            db.commit()
            return RedirectResponse(url=f"/products/{product_id}?gen_error=1", status_code=303)

        item.category = draft.category
        item.subcategory = draft.subcategory
        item.seo_description = draft.seo_description
        item.bullets = "\n".join(draft.bullets)
        item.faq_json = json.dumps(draft.faq, ensure_ascii=False)
        item.model_warnings = "\n".join(draft.warnings)

        compliance_text = "\n\n".join(
            [item.seo_description or "", item.bullets or "", item.faq_json or "", item.model_warnings or ""]
        ).strip()
        item.violations_count = len(find_compliance_hits(compliance_text)) if compliance_text else 0

        item.prompt_tokens = result.usage.prompt_tokens
        item.completion_tokens = result.usage.completion_tokens
        item.total_tokens = result.usage.total_tokens

        write_audit(
            "generated",
            product_id,
            {
                "prompt_tokens": item.prompt_tokens,
                "completion_tokens": item.completion_tokens,
                "total_tokens": item.total_tokens,
            },
        )
        db.add(item)
        db.commit()

        return RedirectResponse(url=f"/products/{product_id}?generated=1", status_code=303)

    @app.post("/products/{product_id}/compliance")
    def product_compliance_update(
        product_id: int,
        compliance_no_med_claims: str | None = Form(None),
        compliance_ingredients_verified: str | None = Form(None),
        compliance_no_fake_dosage: str | None = Form(None),
        compliance_no_fake_studies: str | None = Form(None),
        db: Session = Depends(get_db),
    ):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="product_task",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        item = db.get(ProductTask, product_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Product task not found")

        item.compliance_no_med_claims = compliance_no_med_claims is not None
        item.compliance_ingredients_verified = compliance_ingredients_verified is not None
        item.compliance_no_fake_dosage = compliance_no_fake_dosage is not None
        item.compliance_no_fake_studies = compliance_no_fake_studies is not None

        write_audit(
            "compliance_checked",
            product_id,
            {
                "no_med_claims": item.compliance_no_med_claims,
                "ingredients_verified": item.compliance_ingredients_verified,
                "no_fake_dosage": item.compliance_no_fake_dosage,
                "no_fake_studies": item.compliance_no_fake_studies,
            },
        )
        db.add(item)
        db.commit()
        return RedirectResponse(url=f"/products/{product_id}?compliance_saved=1", status_code=303)

    @app.post("/products/{product_id}/approve")
    def product_approve(product_id: int, db: Session = Depends(get_db)):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="product_task",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        item = db.get(ProductTask, product_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Product task not found")

        compliance_text = "\n\n".join(
            [item.seo_description or "", item.bullets or "", item.faq_json or "", item.model_warnings or ""]
        ).strip()
        hits = find_compliance_hits(compliance_text) if compliance_text else []
        item.violations_count = len(hits)

        checklist_ok = all(
            [
                item.compliance_no_med_claims,
                item.compliance_ingredients_verified,
                item.compliance_no_fake_dosage,
                item.compliance_no_fake_studies,
            ]
        )
        content_ready = bool(item.seo_description.strip()) and bool(item.bullets.strip())

        if not checklist_ok or len(hits) > 0 or not content_ready:
            write_audit(
                "approve_blocked",
                product_id,
                {
                    "checklist_ok": checklist_ok,
                    "violations_count": len(hits),
                    "content_ready": content_ready,
                },
            )
            db.add(item)
            db.commit()
            return RedirectResponse(url=f"/products/{product_id}?approve_error=1", status_code=303)

        item.status = "approved"
        item.approved_at = datetime.utcnow()
        write_audit("approved", product_id, {"approved_at": item.approved_at.isoformat()})
        db.add(item)
        db.commit()
        return RedirectResponse(url=f"/products/{product_id}?approved=1", status_code=303)

    @app.post("/products/{product_id}/edit")
    def product_edit(
        product_id: int,
        title: str = Form(...),
        brand: str = Form(""),
        form: str = Form(""),
        ingredients: str = Form(""),
        competitor_links: str = Form(""),
        db: Session = Depends(get_db),
    ):
        def write_audit(action: str, entity_id: int, details: dict) -> None:
            db.add(
                AuditLog(
                    actor="local_user",
                    entity_type="product_task",
                    entity_id=entity_id,
                    action=action,
                    details_json=json.dumps(details, ensure_ascii=False),
                )
            )

        item = db.get(ProductTask, product_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Product task not found")

        before = {
            "title": item.title,
            "brand": item.brand,
            "form": item.form,
            "ingredients": item.ingredients,
            "competitor_links": item.competitor_links,
        }

        item.title = title.strip()
        item.brand = brand.strip()
        item.form = form.strip()
        item.ingredients = ingredients.strip()
        item.competitor_links = competitor_links.strip()
        db.add(item)
        db.flush()
        compliance_text = "\n\n".join(
            [item.seo_description or "", item.bullets or "", item.faq_json or "", item.model_warnings or ""]
        ).strip()
        item.violations_count = len(find_compliance_hits(compliance_text)) if compliance_text else 0
        after = {
            "title": item.title,
            "brand": item.brand,
            "form": item.form,
            "ingredients": item.ingredients,
            "competitor_links": item.competitor_links,
        }
        changed = [k for k in after.keys() if after[k] != before[k]]
        write_audit(
            action="edited",
            entity_id=item.id,
            details={"changed_fields": changed},
        )
        db.commit()

        return RedirectResponse(url=f"/products/{product_id}?saved=1", status_code=303)

    return app


app = create_app()

