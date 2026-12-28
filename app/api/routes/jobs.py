from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.errors import not_found
from app.db.models import Job
from app.schemas.common import Page
from app.schemas.job import JobOut

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=Page[JobOut])
async def list_jobs(
    session: SessionDep,
    kb_id: str | None = Query(default=None),
    job_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> Page[JobOut]:
    conditions = []
    if kb_id:
        conditions.append(Job.kb_id == kb_id)
    if job_status:
        conditions.append(Job.status == job_status)

    total = await session.scalar(select(func.count()).select_from(Job).where(*conditions)) or 0
    rows = list(
        (
            await session.scalars(
                select(Job).where(*conditions).order_by(Job.created_at.desc()).limit(limit).offset(offset)
            )
        ).all()
    )
    return Page[JobOut](
        items=[JobOut.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: str, session: SessionDep) -> JobOut:
    job = await session.get(Job, job_id)
    if job is None:
        raise not_found("任务不存在", code="job_not_found", details={"job_id": job_id})
    return JobOut.model_validate(job)
