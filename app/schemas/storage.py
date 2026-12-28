from __future__ import annotations

from pydantic import BaseModel


class StorageHealth(BaseModel):
    status: str
    backend: str
    root: str | None = None
    endpoint: str | None = None
    bucket: str | None = None
    secure: bool | None = None
