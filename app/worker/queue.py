from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


class JobQueueClosed(RuntimeError):
    pass


class JobQueue:
    """基于 asyncio.Queue 的轻量任务队列。

    单进程、任务不跨进程持久化；任务状态本身在数据库里，服务重启时由
    ``IngestService.recover`` 重新入队。生产环境可替换为 Celery / Arq。
    """

    def __init__(
        self,
        handler: Callable[[str], Awaitable[None]],
        concurrency: int = 2,
    ) -> None:
        self._handler = handler
        self._concurrency = max(1, concurrency)
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._workers: list[asyncio.Task[None]] = []
        self._closed = False

    def start(self) -> None:
        if self._workers:
            return
        for index in range(self._concurrency):
            self._workers.append(asyncio.create_task(self._worker(index), name=f"ingest-worker-{index}"))

    async def _worker(self, index: int) -> None:
        while True:
            job_id = await self._queue.get()
            try:
                await self._handler(job_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("worker-%s 处理任务 %s 失败", index, job_id)
            finally:
                self._queue.task_done()

    def submit(self, job_id: str) -> None:
        if self._closed:
            raise JobQueueClosed("任务队列已关闭")
        self._queue.put_nowait(job_id)

    async def stop(self) -> None:
        self._closed = True
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
