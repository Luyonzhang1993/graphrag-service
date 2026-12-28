from __future__ import annotations

from typing import Any


class AppError(Exception):
    """业务异常，统一转换为 ``{"error": {...}}`` 响应。"""

    def __init__(self, status_code: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def bad_request(message: str, *, code: str = "bad_request", details: Any = None) -> AppError:
    return AppError(400, code, message, details)


def unauthorized(message: str = "缺少或无效的 API Key", *, code: str = "unauthorized") -> AppError:
    return AppError(401, code, message)


def forbidden(message: str, *, code: str = "forbidden") -> AppError:
    return AppError(403, code, message)


def not_found(message: str, *, code: str = "not_found", details: Any = None) -> AppError:
    return AppError(404, code, message, details)


def conflict(message: str, *, code: str = "conflict", details: Any = None) -> AppError:
    return AppError(409, code, message, details)


def payload_too_large(message: str, *, code: str = "payload_too_large") -> AppError:
    return AppError(413, code, message)


def unsupported_media(
    message: str,
    *,
    code: str = "unsupported_media_type",
    details: Any = None,
) -> AppError:
    return AppError(415, code, message, details)


def service_unavailable(message: str, *, code: str = "service_unavailable") -> AppError:
    return AppError(503, code, message)
