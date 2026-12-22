"""worker 的单元测试。用 fakeredis，不需要真的 Redis 和集群。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import fakeredis
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "app")]

from enqueue import enqueue  # noqa: E402
from report import percentile, replica_seconds, summarize  # noqa: E402
from simulate import Scenario, simulate  # noqa: E402
from worker import LEASE_PREFIX, PROCESSING_PREFIX, QUEUE, RESULTS, Config, Worker  # noqa: E402


@pytest.fixture
def client() -> fakeredis.FakeRedis:
    return fakeredis.FakeRedis()


def make_worker(client: fakeredis.FakeRedis, name: str = "w1", sleep=lambda _: None) -> Worker:
    config = Config(redis_url="", worker_id=name, block_seconds=0.01, lease_seconds=20)
    return Worker(client, config, sleep=sleep, clock=lambda: 100.0)


def test_processes_every_task_once(client: fakeredis.FakeRedis) -> None:
    enqueue(client, 3, 5, now=90.0)
    worker = make_worker(client)
    assert [worker.run_once() for _ in range(4)] == [True, True, True, False]
    assert client.llen(QUEUE) == 0
    assert client.llen(PROCESSING_PREFIX + "w1") == 0
    first = json.loads(client.hget(RESULTS, "t0000"))
    assert first["started_at"] - first["enqueued_at"] == 10.0


def test_task_is_visible_while_running(client: fakeredis.FakeRedis) -> None:
    enqueue(client, 1, 5, now=0.0)
    seen: list[tuple[int, int]] = []
    worker = make_worker(
        client, sleep=lambda _: seen.append((client.llen(QUEUE), client.llen(PROCESSING_PREFIX + "w1")))
    )
    worker.run_once()
    assert seen == [(0, 1)]


def test_sigterm_finishes_current_task_then_stops(client: fakeredis.FakeRedis) -> None:
    enqueue(client, 3, 5, now=0.0)
    worker = make_worker(client)
    worker.sleep = lambda _: worker.request_stop()
    worker.run()
    assert client.hlen(RESULTS) == 1
    assert client.llen(QUEUE) == 2
    assert client.llen(PROCESSING_PREFIX + "w1") == 0
    assert not client.exists(LEASE_PREFIX + "w1")


def test_crashed_worker_task_is_taken_over(client: fakeredis.FakeRedis) -> None:
    enqueue(client, 1, 5, now=0.0)

    def crash(_: float) -> None:
        raise RuntimeError("被 SIGKILL")

    with pytest.raises(RuntimeError):
        make_worker(client, "dead", sleep=crash).run_once()
    survivor = make_worker(client, "alive")
    assert survivor.reap_orphans() == 0, "租约没过期，不能抢"
    client.delete(LEASE_PREFIX + "dead")
    assert survivor.reap_orphans() == 1
    assert survivor.run_once()
    assert json.loads(client.hget(RESULTS, "t0000"))["worker"] == "alive"


def test_duplicate_execution_keeps_first_result(client: fakeredis.FakeRedis) -> None:
    enqueue(client, 1, 5, now=0.0)
    raw = client.lindex(QUEUE, 0)
    client.rpush(QUEUE, raw)
    make_worker(client, "a").run_once()
    make_worker(client, "b").run_once()
    assert client.hlen(RESULTS) == 1
    assert json.loads(client.hget(RESULTS, "t0000"))["worker"] == "a"


def test_report_numbers() -> None:
    assert percentile([1, 2, 3, 4], 50) == 2
    assert percentile([1, 2, 3, 4], 95) == 4
    timeline = [
        {"elapsed": 0, "queue": 2, "desired": 0, "ready": 0, "done": 0},
        {"elapsed": 5, "queue": 1, "desired": 2, "ready": 2, "done": 0},
        {"elapsed": 15, "queue": 0, "desired": 0, "ready": 0, "done": 2},
    ]
    assert replica_seconds(timeline) == 20
    results = [{"id": "a", "enqueued_at": 0, "started_at": 5, "finished_at": 10, "worker": "w1"}]
    summary = summarize(results, timeline, expected=2)
    assert summary["丢失数"] == 1
    assert summary["干过活的 worker 数"] == 1


def test_simulation_fixed_replicas_matches_hand_math() -> None:
    one = simulate(Scenario("one", fixed_replicas=1))
    five = simulate(Scenario("five", fixed_replicas=5))
    assert one.makespan == 60 * 5
    assert five.makespan == 60 * 5 / 5
    assert simulate(Scenario("keda")).peak <= 10
