from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.deps import require_api_key
from app.api.routes import (
    documents,
    engines,
    graph,
    graph_store,
    health,
    jobs,
    knowledge_bases,
    query,
)
from app.api.routes import storage as storage_routes
from app.config import Settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import Database
from app.graph.age import AgeGraphStore
from app.rag.registry import EngineManager
from app.services.ingest import IngestService
from app.storage.files import StorageError, build_storage
from app.worker.queue import JobQueue

logger = logging.getLogger(__name__)


def _error_content(
    request: Request,
    code: str,
    message: str,
    details: object = None,
) -> dict[str, object]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": jsonable_encoder(details),
        },
        "request_id": getattr(request.state, "request_id", None),
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_directories()
    configure_logging(settings.debug)

    database = Database(settings)
    storage = build_storage(settings)
    age_store = AgeGraphStore.from_settings(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        manager = EngineManager(settings, database.session_factory, age_store)
        ingest_service = IngestService(settings, database.session_factory, manager, storage)
        queue = JobQueue(ingest_service.process, concurrency=settings.ingest_concurrency)

        app.state.engine_manager = manager
        app.state.ingest_service = ingest_service
        app.state.queue = queue

        try:
            await database.create_all()
            await storage.startup()
            if age_store is not None:
                await age_store.startup()

            # 提前初始化默认引擎，配置错误时快速失败
            await manager.get(settings.default_engine)
            queue.start()
            await ingest_service.recover(queue.submit)
            yield
        finally:
            await queue.stop()
            await manager.close()
            if age_store is not None:
                await age_store.close()
            await storage.close()
            await database.dispose()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="FileZ知识引擎 · 文档导入与知识库检索服务",
        debug=settings.debug,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.db = database
    app.state.storage = storage
    app.state.age_graph = age_store

    app.add_middleware(RequestContextMiddleware)
    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["X-Request-ID"],
        )

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_content(request, exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        details = [{key: value for key, value in error.items() if key not in {"ctx", "url"}} for error in exc.errors()]
        return JSONResponse(
            status_code=422,
            content=_error_content(request, "validation_error", "请求参数校验失败", details),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        code = "http_error" if exc.status_code >= 500 else f"http_{exc.status_code}"
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_content(request, code, str(exc.detail)),
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理异常: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content=_error_content(request, "internal_error", "服务内部错误"),
        )

    @app.exception_handler(StorageError)
    async def handle_storage_error(request: Request, exc: StorageError) -> JSONResponse:
        logger.error("对象存储异常: %s", exc)
        return JSONResponse(
            status_code=503,
            content=_error_content(request, "storage_unavailable", "对象存储暂时不可用"),
        )

    app.include_router(health.router)

    api_router = APIRouter()
    api_router.include_router(knowledge_bases.router)
    api_router.include_router(documents.router)
    api_router.include_router(jobs.router)
    api_router.include_router(query.router)
    api_router.include_router(graph.router)
    api_router.include_router(graph_store.router)
    api_router.include_router(engines.router)
    api_router.include_router(storage_routes.router)
    app.include_router(
        api_router,
        prefix=settings.api_prefix,
        dependencies=[Depends(require_api_key)],
    )

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {
            "name": settings.app_name,
            "version": __version__,
            "docs": "/docs",
            "api": settings.api_prefix,
        }

    return app


app = create_app()
