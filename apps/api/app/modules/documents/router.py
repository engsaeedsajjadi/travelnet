"""Legal/verification document uploads for agencies and suppliers (private storage)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core import audit
from app.core.auth import (
    Principal,
    SupplierContext,
    TenantContext,
    require_agency,
    require_platform,
    require_supplier,
)
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import NotFound
from app.core.storage import get_storage, store_upload
from app.modules.agencies.models import AgencyDocument
from app.modules.identity.rbac import P
from app.modules.identity.router import _client
from app.modules.suppliers.models import SupplierDocument

documents_router = APIRouter(tags=["documents"])


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    file_name: str
    content_type: str
    size_bytes: int
    sha256: str
    review_status: str
    created_at: datetime


class ReviewIn(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=2000)


def _read_limited(file: UploadFile) -> bytes:
    # Sync endpoint (runs in the threadpool): read at most limit+1 bytes to detect oversize.
    return file.file.read(get_settings().max_upload_bytes + 1)


def _download(doc: Any) -> Response:
    data = get_storage().get(doc.storage_key)
    return Response(
        data,
        media_type=doc.content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.file_name)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


def _save(db: Session, row: Any) -> None:
    db.add(row)
    try:
        db.flush()
    except Exception:
        get_storage().delete(row.storage_key)
        raise


# ---------------------------------------------------------------- agency


@documents_router.get("/agencies/current/documents", response_model=list[DocumentOut])
def list_agency_documents(
    t: TenantContext = Depends(require_agency(P.AGENCY_DOCUMENTS_MANAGE)),
    db: Session = Depends(get_db),
) -> list[AgencyDocument]:
    return list(
        db.execute(
            select(AgencyDocument)
            .where(AgencyDocument.agency_id == t.agency_id)
            .order_by(AgencyDocument.created_at.desc())
        ).scalars()
    )


@documents_router.post(
    "/agencies/current/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED
)
def upload_agency_document(
    request: Request,
    kind: Literal["license", "registration", "national_card", "other"] = Form(...),
    file: UploadFile = File(...),
    t: TenantContext = Depends(require_agency(P.AGENCY_DOCUMENTS_MANAGE)),
    db: Session = Depends(get_db),
) -> AgencyDocument:
    stored = store_upload(f"agencies/{t.agency_id}", _read_limited(file), file.filename)
    doc = AgencyDocument(
        agency_id=t.agency_id,
        kind=kind,
        storage_key=stored.key,
        file_name=stored.file_name,
        content_type=stored.content_type,
        size_bytes=stored.size,
        sha256=stored.sha256,
        uploaded_by=t.principal.user_id,
    )
    _save(db, doc)
    c = _client(request)
    audit.record(
        db,
        "agency.document.uploaded",
        actor_user_id=t.principal.user_id,
        agency_id=t.agency_id,
        target_type="agency_document",
        target_id=doc.id,
        data={"kind": kind, "sha256": stored.sha256},
        request_id=c.request_id,
        ip=c.ip,
    )
    return doc


@documents_router.get("/agencies/current/documents/{doc_id}/download")
def download_agency_document(
    doc_id: uuid.UUID,
    t: TenantContext = Depends(require_agency(P.AGENCY_DOCUMENTS_MANAGE)),
    db: Session = Depends(get_db),
) -> Response:
    doc = db.execute(
        select(AgencyDocument).where(
            AgencyDocument.id == doc_id, AgencyDocument.agency_id == t.agency_id
        )
    ).scalar_one_or_none()
    if doc is None:
        raise NotFound("Document not found")
    return _download(doc)


# ---------------------------------------------------------------- supplier


@documents_router.get("/suppliers/current/documents", response_model=list[DocumentOut])
def list_supplier_documents(
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_DOCUMENTS_MANAGE)),
    db: Session = Depends(get_db),
) -> list[SupplierDocument]:
    return list(
        db.execute(
            select(SupplierDocument)
            .where(SupplierDocument.supplier_id == ctx.supplier_id)
            .order_by(SupplierDocument.created_at.desc())
        ).scalars()
    )


@documents_router.post(
    "/suppliers/current/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED
)
def upload_supplier_document(
    request: Request,
    kind: Literal["license", "registration", "contract", "national_card", "other"] = Form(...),
    file: UploadFile = File(...),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_DOCUMENTS_MANAGE)),
    db: Session = Depends(get_db),
) -> SupplierDocument:
    stored = store_upload(f"suppliers/{ctx.supplier_id}", _read_limited(file), file.filename)
    doc = SupplierDocument(
        supplier_id=ctx.supplier_id,
        kind=kind,
        storage_key=stored.key,
        file_name=stored.file_name,
        content_type=stored.content_type,
        size_bytes=stored.size,
        sha256=stored.sha256,
        uploaded_by=ctx.principal.user_id,
    )
    _save(db, doc)
    c = _client(request)
    audit.record(
        db,
        "supplier.document.uploaded",
        actor_user_id=ctx.principal.user_id,
        target_type="supplier_document",
        target_id=doc.id,
        data={"supplier_id": str(ctx.supplier_id), "kind": kind, "sha256": stored.sha256},
        request_id=c.request_id,
        ip=c.ip,
    )
    return doc


@documents_router.get("/suppliers/current/documents/{doc_id}/download")
def download_supplier_document(
    doc_id: uuid.UUID,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_DOCUMENTS_MANAGE)),
    db: Session = Depends(get_db),
) -> Response:
    doc = db.execute(
        select(SupplierDocument).where(
            SupplierDocument.id == doc_id, SupplierDocument.supplier_id == ctx.supplier_id
        )
    ).scalar_one_or_none()
    if doc is None:
        raise NotFound("Document not found")
    return _download(doc)


# ---------------------------------------------------------------- platform review


@documents_router.get("/admin/agencies/{agency_id}/documents", response_model=list[DocumentOut])
def admin_agency_documents(
    agency_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_AGENCIES_READ)),
    db: Session = Depends(get_db),
) -> list[AgencyDocument]:
    return list(
        db.execute(
            select(AgencyDocument)
            .where(AgencyDocument.agency_id == agency_id)
            .order_by(AgencyDocument.created_at.desc())
        ).scalars()
    )


@documents_router.get("/admin/agency-documents/{doc_id}/download")
def admin_download_agency_document(
    doc_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_AGENCIES_READ)),
    db: Session = Depends(get_db),
) -> Response:
    doc = db.get(AgencyDocument, doc_id)
    if doc is None:
        raise NotFound("Document not found")
    return _download(doc)


@documents_router.post("/admin/agency-documents/{doc_id}/review", response_model=DocumentOut)
def admin_review_agency_document(
    doc_id: uuid.UUID,
    body: ReviewIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_AGENCIES_VERIFY)),
    db: Session = Depends(get_db),
) -> AgencyDocument:
    doc = db.get(AgencyDocument, doc_id)
    if doc is None:
        raise NotFound("Document not found")
    doc.review_status, doc.reviewed_by = body.decision, p.user_id
    c = _client(request)
    audit.record(
        db,
        f"admin.agency_document.{body.decision}",
        actor_user_id=p.user_id,
        agency_id=doc.agency_id,
        target_type="agency_document",
        target_id=doc.id,
        reason=body.reason,
        category="security",
        request_id=c.request_id,
        ip=c.ip,
    )
    return doc


@documents_router.get("/admin/suppliers/{supplier_id}/documents", response_model=list[DocumentOut])
def admin_supplier_documents(
    supplier_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_SUPPLIERS_READ)),
    db: Session = Depends(get_db),
) -> list[SupplierDocument]:
    return list(
        db.execute(
            select(SupplierDocument)
            .where(SupplierDocument.supplier_id == supplier_id)
            .order_by(SupplierDocument.created_at.desc())
        ).scalars()
    )


@documents_router.get("/admin/supplier-documents/{doc_id}/download")
def admin_download_supplier_document(
    doc_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_SUPPLIERS_READ)),
    db: Session = Depends(get_db),
) -> Response:
    doc = db.get(SupplierDocument, doc_id)
    if doc is None:
        raise NotFound("Document not found")
    return _download(doc)


@documents_router.post("/admin/supplier-documents/{doc_id}/review", response_model=DocumentOut)
def admin_review_supplier_document(
    doc_id: uuid.UUID,
    body: ReviewIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_SUPPLIERS_VERIFY)),
    db: Session = Depends(get_db),
) -> SupplierDocument:
    doc = db.get(SupplierDocument, doc_id)
    if doc is None:
        raise NotFound("Document not found")
    doc.review_status = body.decision
    c = _client(request)
    audit.record(
        db,
        f"admin.supplier_document.{body.decision}",
        actor_user_id=p.user_id,
        target_type="supplier_document",
        target_id=doc.id,
        reason=body.reason,
        data={"supplier_id": str(doc.supplier_id)},
        category="security",
        request_id=c.request_id,
        ip=c.ip,
    )
    return doc
