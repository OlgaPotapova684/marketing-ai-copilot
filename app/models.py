from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.utcnow()


class ProductTask(Base):
    __tablename__ = "product_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)

    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    brand: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    form: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    ingredients: Mapped[str] = mapped_column(Text, default="", nullable=False)
    competitor_links: Mapped[str] = mapped_column(Text, default="", nullable=False)
    label_image_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)

    category: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    subcategory: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    seo_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    bullets: Mapped[str] = mapped_column(Text, default="", nullable=False)  # newline-separated
    faq_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)  # JSON list
    model_warnings: Mapped[str] = mapped_column(Text, default="", nullable=False)

    compliance_no_med_claims: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    compliance_ingredients_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    compliance_no_fake_dosage: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    compliance_no_fake_studies: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    violations_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    exported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ReviewBatch(Base):
    __tablename__ = "review_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    status: Mapped[str] = mapped_column(String(32), default="uploaded", nullable=False)

    source_filename: Mapped[str] = mapped_column(String(256), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    rows_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    insights_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    report_md: Mapped[str] = mapped_column(Text, default="", nullable=False)

    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    actor: Mapped[str] = mapped_column(String(64), default="local_user", nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    details_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

