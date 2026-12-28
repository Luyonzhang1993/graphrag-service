from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import mimetypes
import os
import tempfile
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from fastapi import UploadFile
from minio import Minio

from app.config import Settings
from app.core.errors import bad_request, payload_too_large

logger = logging.getLogger(__name__)


class StorageError(RuntimeError):
    """对象存储连接或读写失败。"""


@dataclass(slots=True)
class StoredFile:
    uri: str
    size: int
    sha256: str


class StorageBackend:
    async def startup(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def health(self) -> dict[str, Any]:
        return {"status": "ok"}

    async def save_upload(
        self,
        kb_id: str,
        document_id: str,
        upload: UploadFile,
        filename: str,
    ) -> StoredFile:
        raise NotImplementedError

    async def save_bytes(
        self,
        kb_id: str,
        document_id: str,
        filename: str,
        content: bytes,
    ) -> StoredFile:
        raise NotImplementedError

    async def delete(self, uri: str) -> None:
        raise NotImplementedError

    def materialize(self, uri: str) -> AbstractAsyncContextManager[Path]:
        raise NotImplementedError


class LocalStorage(StorageBackend):
    """本地文件系统存储，URI 形如 ``file:///abs/path``。"""

    def __init__(self, settings: Settings) -> None:
        self._root = settings.upload_dir
        self._max_bytes = settings.upload_max_bytes

    async def startup(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    async def health(self) -> dict[str, Any]:
        return {"status": "ok", "backend": "local", "root": str(self._root)}

    async def save_upload(
        self,
        kb_id: str,
        document_id: str,
        upload: UploadFile,
        filename: str,
    ) -> StoredFile:
        directory = self._root / kb_id
        directory.mkdir(parents=True, exist_ok=True)
        suffix = Path(filename).suffix.lower()
        final_path = directory / f"{document_id}{suffix}"
        temp_path = directory / f".{document_id}.part"

        digest = hashlib.sha256()
        size = 0
        try:
            with temp_path.open("wb") as handle:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > self._max_bytes:
                        raise payload_too_large(
                            f"文件超过大小限制（{self._max_bytes} 字节）",
                            code="file_too_large",
                        )
                    digest.update(chunk)
                    handle.write(chunk)
            if size == 0:
                raise bad_request("上传文件为空", code="empty_file")
            temp_path.replace(final_path)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

        return StoredFile(uri=final_path.as_uri(), size=size, sha256=digest.hexdigest())

    async def save_bytes(
        self,
        kb_id: str,
        document_id: str,
        filename: str,
        content: bytes,
    ) -> StoredFile:
        if len(content) > self._max_bytes:
            raise payload_too_large(
                f"内容超过大小限制（{self._max_bytes} 字节）",
                code="file_too_large",
            )
        if not content:
            raise bad_request("内容不能为空", code="empty_file")

        directory = self._root / kb_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{document_id}{Path(filename).suffix.lower()}"
        path.write_bytes(content)
        return StoredFile(
            uri=path.as_uri(),
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        )

    async def delete(self, uri: str) -> None:
        self._resolve_path(uri).unlink(missing_ok=True)

    @asynccontextmanager
    async def materialize(self, uri: str) -> AsyncIterator[Path]:
        yield self._resolve_path(uri)

    @staticmethod
    def _resolve_path(uri: str) -> Path:
        if uri.startswith("file://"):
            parsed = urlparse(uri)
            return Path(unquote(parsed.path))
        # 兼容历史数据中直接保存的绝对路径
        return Path(uri)


class MinioStorage(StorageBackend):
    """MinIO / S3 兼容对象存储，URI 形如 ``minio://bucket/key``。"""

    def __init__(self, settings: Settings) -> None:
        raw_endpoint = settings.minio_endpoint.strip()
        if not raw_endpoint:
            raise ValueError("MinIO endpoint 不能为空")

        secure = settings.minio_secure
        endpoint = raw_endpoint
        if "://" in endpoint:
            scheme, endpoint = endpoint.split("://", 1)
            secure = scheme.lower() == "https"
        self._endpoint = endpoint.rstrip("/")
        self._access_key = settings.minio_access_key
        self._secret_key = settings.minio_secret_key
        self._secure = secure
        self._region = settings.minio_region
        self._bucket = settings.minio_bucket
        self._max_bytes = settings.upload_max_bytes
        self._tmp_dir = settings.tmp_dir
        self._client: Minio | None = None

    async def startup(self) -> None:
        self._tmp_dir.mkdir(parents=True, exist_ok=True)
        self._client = Minio(
            self._endpoint,
            access_key=self._access_key,
            secret_key=self._secret_key,
            secure=self._secure,
            region=self._region,
        )
        try:
            await asyncio.to_thread(self._ensure_bucket)
        except Exception as exc:  # noqa: BLE001
            self._client = None
            logger.error("MinIO 初始化失败: %s", exc)
            raise StorageError(f"无法连接 MinIO（{self._endpoint}），请检查容器与访问密钥") from exc
        logger.info(
            "MinIO 已连接: endpoint=%s bucket=%s",
            self._endpoint,
            self._bucket,
        )

    async def close(self) -> None:
        self._client = None

    async def health(self) -> dict[str, Any]:
        client = self._client_required()
        try:
            exists = await asyncio.to_thread(client.bucket_exists, self._bucket)
        except Exception as exc:  # noqa: BLE001
            raise StorageError("读取 MinIO 状态失败") from exc
        return {
            "status": "ok" if exists else "degraded",
            "backend": "minio",
            "endpoint": self._endpoint,
            "bucket": self._bucket,
            "secure": self._secure,
        }

    def _client_required(self) -> Minio:
        if self._client is None:
            raise StorageError("MinIO 客户端尚未初始化")
        return self._client

    def _ensure_bucket(self) -> None:
        client = self._client_required()
        if not client.bucket_exists(self._bucket):
            client.make_bucket(self._bucket)

    async def save_upload(
        self,
        kb_id: str,
        document_id: str,
        upload: UploadFile,
        filename: str,
    ) -> StoredFile:
        digest = hashlib.sha256()
        content = bytearray()
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            if len(content) + len(chunk) > self._max_bytes:
                raise payload_too_large(
                    f"文件超过大小限制（{self._max_bytes} 字节）",
                    code="file_too_large",
                )
            content.extend(chunk)
            digest.update(chunk)
        if not content:
            raise bad_request("上传文件为空", code="empty_file")

        key = self._object_key(kb_id, document_id, filename)
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        await asyncio.to_thread(self._put_bytes, key, bytes(content), content_type)
        return StoredFile(
            uri=self._uri(key),
            size=len(content),
            sha256=digest.hexdigest(),
        )

    async def save_bytes(
        self,
        kb_id: str,
        document_id: str,
        filename: str,
        content: bytes,
    ) -> StoredFile:
        if len(content) > self._max_bytes:
            raise payload_too_large(
                f"内容超过大小限制（{self._max_bytes} 字节）",
                code="file_too_large",
            )
        if not content:
            raise bad_request("内容不能为空", code="empty_file")

        key = self._object_key(kb_id, document_id, filename)
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        await asyncio.to_thread(self._put_bytes, key, content, content_type)
        return StoredFile(
            uri=self._uri(key),
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        )

    def _put_bytes(self, key: str, content: bytes, content_type: str) -> None:
        client = self._client_required()
        try:
            client.put_object(
                self._bucket,
                key,
                io.BytesIO(content),
                length=len(content),
                content_type=content_type,
            )
        except Exception as exc:  # noqa: BLE001
            raise StorageError("写入 MinIO 失败") from exc

    async def delete(self, uri: str) -> None:
        bucket, key = self._parse_uri(uri)
        try:
            await asyncio.to_thread(self._client_required().remove_object, bucket, key)
        except StorageError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise StorageError("删除 MinIO 对象失败") from exc

    @asynccontextmanager
    async def materialize(self, uri: str) -> AsyncIterator[Path]:
        bucket, key = self._parse_uri(uri)
        path = await asyncio.to_thread(self._download_to_temp, bucket, key)
        try:
            yield path
        finally:
            path.unlink(missing_ok=True)

    def _download_to_temp(self, bucket: str, key: str) -> Path:
        self._tmp_dir.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(
            prefix="rag-",
            suffix=Path(key).suffix,
            dir=str(self._tmp_dir),
        )
        os.close(descriptor)
        path = Path(name)
        try:
            response = self._client_required().get_object(bucket, key)
            try:
                with path.open("wb") as handle:
                    for chunk in response.stream(1024 * 1024):
                        handle.write(chunk)
            finally:
                response.close()
                response.release_conn()
        except Exception as exc:
            path.unlink(missing_ok=True)
            if isinstance(exc, StorageError):
                raise
            raise StorageError("读取 MinIO 对象失败") from exc
        return path

    def _object_key(self, kb_id: str, document_id: str, filename: str) -> str:
        return f"kb/{kb_id}/{document_id}{Path(filename).suffix.lower()}"

    def _uri(self, key: str) -> str:
        return f"minio://{self._bucket}/{key}"

    @staticmethod
    def _parse_uri(uri: str) -> tuple[str, str]:
        parsed = urlparse(uri)
        if parsed.scheme != "minio":
            raise StorageError(f"不是 MinIO 存储 URI: {uri}")
        bucket = parsed.netloc
        key = unquote(parsed.path).lstrip("/")
        if not bucket or not key:
            raise StorageError(f"MinIO URI 缺少 bucket/key: {uri}")
        return bucket, key


class StorageManager(StorageBackend):
    """按配置选择写入后端；读取/删除时按 URI 协议兼容历史本地文件。"""

    def __init__(self, settings: Settings) -> None:
        backend = (settings.storage_backend or "local").strip().lower()
        if backend not in {"local", "minio"}:
            raise ValueError(f"不支持的 RAG_STORAGE_BACKEND: {backend}")
        self.backend = backend
        self._local = LocalStorage(settings)
        self._minio = MinioStorage(settings) if backend == "minio" else None

    async def startup(self) -> None:
        await self._local.startup()
        if self._minio is not None:
            await self._minio.startup()

    async def close(self) -> None:
        await self._local.close()
        if self._minio is not None:
            await self._minio.close()

    async def health(self) -> dict[str, Any]:
        return await self._primary().health()

    def _primary(self) -> StorageBackend:
        return self._minio if self._minio is not None else self._local

    async def save_upload(
        self,
        kb_id: str,
        document_id: str,
        upload: UploadFile,
        filename: str,
    ) -> StoredFile:
        return await self._primary().save_upload(kb_id, document_id, upload, filename)

    async def save_bytes(
        self,
        kb_id: str,
        document_id: str,
        filename: str,
        content: bytes,
    ) -> StoredFile:
        return await self._primary().save_bytes(kb_id, document_id, filename, content)

    async def delete(self, uri: str) -> None:
        if uri.startswith("minio://"):
            if self._minio is None:
                raise StorageError("文档存储在 MinIO，但当前 RAG_STORAGE_BACKEND=local")
            await self._minio.delete(uri)
            return
        await self._local.delete(uri)

    @asynccontextmanager
    async def materialize(self, uri: str) -> AsyncIterator[Path]:
        if uri.startswith("minio://"):
            if self._minio is None:
                raise StorageError("文档存储在 MinIO，但当前 RAG_STORAGE_BACKEND=local")
            async with self._minio.materialize(uri) as path:
                yield path
            return
        async with self._local.materialize(uri) as path:
            yield path


def build_storage(settings: Settings) -> StorageManager:
    return StorageManager(settings)
