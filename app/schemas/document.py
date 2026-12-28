from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.job import JobOut


class DocumentOut(BaseModel):
    id: str
    kb_id: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    status: str
    error: str | None = None
    chunk_count: int
    entity_count: int
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(BaseModel):
    document: DocumentOut
    job: JobOut


class TextDocumentCreate(BaseModel):
    title: str = Field(default="untitled.txt", min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=5_000_000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentPreview(BaseModel):
    document_id: str
    filename: str
    content_type: str
    kind: Literal["text", "pdf", "unsupported"]
    text: str | None = None
    truncated: bool = False
    content_url: str | None = None
    download_url: str
    message: str | None = None
