"""从 Redis 列表取任务的 worker：不丢任务、能优雅退出、崩了有人接手。

用到的键：
  tasks                 待处理队列（KEDA 看的就是它的长度）
  processing:<worker>   这个 worker 手上正在做的任务
  lease:<worker>        租约，带过期时间；过期说明 worker 已经死了
  results               哈希表，任务 id 到结果，用 HSETNX 写，重复执行也只留一份
"""

from __future__ import annotations

import json
import os
import signal
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import redis

QUEUE = "tasks"
RESULTS = "results"
PROCESSING_PREFIX = "processing:"
LEASE_PREFIX = "lease:"


@dataclass(frozen=True)
class Config:
    redis_url: str
    worker_id: str
    block_seconds: float = 2.0
    lease_seconds: int = 20

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            redis_url=os.environ.get("REDIS_URL", "redis://redis:6379/0"),
            worker_id=os.environ.get("POD_NAME", socket.gethostname()),
            block_seconds=float(os.environ.get("BLOCK_SECONDS", "2")),
            lease_seconds=int(os.environ.get("LEASE_SECONDS", "20")),
        )


class Worker:
    """单线程 worker，一次只做一个任务。"""

    def __init__(
        self,
        client: Any,
        config: Config,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.client = client
        self.config = config
        self.sleep = sleep
        self.clock = clock
        self.stopping = False
        self.processing_key = PROCESSING_PREFIX + config.worker_id
        self.lease_key = LEASE_PREFIX + config.worker_id

    def request_stop(self, *_: object) -> None:
        """SIGTERM 的处理函数：只打标记，手上的任务做完再退。"""
        self.stopping = True

    def renew_lease(self) -> None:
        self.client.set(self.lease_key, "1", ex=self.config.lease_seconds)

    def run_once(self) -> bool:
        """取一个任务做完；队列空返回 False。"""
        self.renew_lease()
        # BLMOVE 是原子的：任务要么在 tasks，要么在 processing，不会凭空消失。
        raw = self.client.blmove(QUEUE, self.processing_key, self.config.block_seconds, "LEFT", "RIGHT")
        if raw is None:
            return False
        self.renew_lease()
        task = json.loads(raw)
        started = self.clock()
        self.sleep(float(task["seconds"]))
        result = {
            "id": task["id"],
            "enqueued_at": task["enqueued_at"],
            "started_at": started,
            "finished_at": self.clock(),
            "worker": self.config.worker_id,
        }
        with self.client.pipeline(transaction=True) as pipe:
            pipe.hsetnx(RESULTS, task["id"], json.dumps(result))
            pipe.lrem(self.processing_key, 1, raw)
            pipe.execute()
        return True

    def reap_orphans(self) -> int:
        """把租约已过期的 worker 手上的任务放回队头，返回放回的条数。"""
        moved = 0
        for key in self.client.scan_iter(match=PROCESSING_PREFIX + "*"):
            name = key.decode() if isinstance(key, bytes) else key
            owner = name.removeprefix(PROCESSING_PREFIX)
            if owner == self.config.worker_id or self.client.exists(LEASE_PREFIX + owner):
                continue
            while self.client.lmove(name, QUEUE, "RIGHT", "LEFT") is not None:
                moved += 1
        return moved

    def run(self) -> None:
        while not self.stopping:
            if not self.run_once() and not self.stopping:
                moved = self.reap_orphans()
                if moved:
                    print(f"接手了 {moved} 个孤儿任务", flush=True)
        self.client.delete(self.lease_key)
        print("收到停止信号，手上的任务已做完，退出", flush=True)


def main() -> None:
    config = Config.from_env()
    # 套接字超时要比 BLMOVE 的阻塞时间长，否则空闲时会误报超时。
    client = redis.Redis.from_url(config.redis_url, socket_timeout=config.block_seconds + 10)
    worker = Worker(client, config)
    signal.signal(signal.SIGTERM, worker.request_stop)
    signal.signal(signal.SIGINT, worker.request_stop)
    print(f"worker {config.worker_id} 启动", flush=True)
    worker.run()


if __name__ == "__main__":
    main()
