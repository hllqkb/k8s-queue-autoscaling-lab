"""往队列里灌一批任务。先清掉上一轮的结果，方便对比。"""

from __future__ import annotations

import argparse
import json
import os
import time
from typing import Any

import redis

from worker import QUEUE, RESULTS


def enqueue(client: Any, count: int, seconds: float, now: float) -> int:
    tasks = [json.dumps({"id": f"t{i:04d}", "seconds": seconds, "enqueued_at": now}) for i in range(count)]
    with client.pipeline(transaction=True) as pipe:
        pipe.delete(QUEUE, RESULTS)
        pipe.rpush(QUEUE, *tasks)
        pipe.execute()
    return len(tasks)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seconds", type=float, default=5.0)
    args = parser.parse_args()
    client = redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
    print(f"灌了 {enqueue(client, args.count, args.seconds, time.time())} 个任务")


if __name__ == "__main__":
    main()
