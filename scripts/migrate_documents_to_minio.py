"""把数据库中仍指向本地文件的文档迁移到 MinIO。

用法：
    python -m scripts.migrate_documents_to_minio
    python -m scripts.migrate_documents_to_minio --dry-run
    python -m scripts.migrate_documents_to_minio --keep-local
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
from dataclasses import dataclass

from sqlalchemy import select

from app.config import Settings
from app.db.models import Document
from app.db.session import Database
from app.storage.files import build_storage

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class MigrationSummary:
    migrated: int = 0
    skipped: int = 0
    failed: int = 0
    dry_run: int = 0


async def migrate_documents(
    settings: Settings,
    *,
    keep_local: bool = False,
    dry_run: bool = False,
) -> MigrationSummary:
    if (settings.storage_backend or "").strip().lower() != "minio":
        raise ValueError("迁移要求 RAG_STORAGE_BACKEND=minio")

    database = Database(settings)
    storage = build_storage(settings)
    summary = MigrationSummary()
    await database.create_all()
    await storage.startup()

    try:
        async with database.session_factory() as session:
            documents = list((await session.scalars(select(Document).order_by(Document.created_at))).all())
            for document in documents:
                old_uri = document.storage_path
                if old_uri.startswith("minio://"):
                    summary.skipped += 1
                    continue

                try:
                    async with storage.materialize(old_uri) as path:
                        content = await asyncio.to_thread(path.read_bytes)

                    if len(content) != document.size_bytes:
                        raise ValueError(f"大小不一致: db={document.size_bytes}, file={len(content)}")
                    digest = hashlib.sha256(content).hexdigest()
                    if digest != document.sha256:
                        raise ValueError("SHA-256 与数据库记录不一致")

                    if dry_run:
                        summary.dry_run += 1
                        print(f"[dry-run] {document.id} {document.filename} -> {old_uri}")
                        continue

                    stored = await storage.save_bytes(
                        document.kb_id,
                        document.id,
                        document.filename,
                        content,
                    )
                    if stored.sha256 != document.sha256:
                        raise ValueError("上传 MinIO 后 SHA-256 不一致")

                    document.storage_path = stored.uri
                    await session.commit()

                    if not keep_local:
                        try:
                            await storage.delete(old_uri)
                        except Exception as exc:  # noqa: BLE001
                            logger.warning("迁移成功但删除本地文件失败 %s: %s", old_uri, exc)

                    summary.migrated += 1
                    print(f"[migrated] {document.id} {document.filename} -> {stored.uri}")
                except Exception as exc:  # noqa: BLE001
                    await session.rollback()
                    summary.failed += 1
                    print(f"[failed] {document.id} {document.filename}: {exc}")

        print(
            "完成: "
            f"migrated={summary.migrated}, skipped={summary.skipped}, "
            f"failed={summary.failed}, dry_run={summary.dry_run}"
        )
        return summary
    finally:
        await storage.close()
        await database.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="迁移本地文档到 MinIO")
    parser.add_argument("--keep-local", action="store_true", help="迁移后保留本地文件")
    parser.add_argument("--dry-run", action="store_true", help="只检查，不写入 MinIO/数据库")
    arguments = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        summary = asyncio.run(
            migrate_documents(
                Settings(),
                keep_local=arguments.keep_local,
                dry_run=arguments.dry_run,
            )
        )
    except Exception as exc:  # noqa: BLE001
        print(f"迁移启动失败: {exc}")
        raise SystemExit(1) from exc
    if summary.failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
