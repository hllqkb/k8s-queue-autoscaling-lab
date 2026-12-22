"""跑集群之前先算一遍：按 HPA 和 KEDA 文档里的规则推一条时间线，跑完拿来对比。

这是推算，不是实测。简化：忽略容忍度、指标延迟和节点资源，pod 启动时间是假设值。
用法：python3 simulate.py
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from report import percentile


@dataclass(frozen=True)
class Scenario:
    name: str
    tasks: int = 60
    task_seconds: int = 5
    fixed_replicas: int | None = None
    max_replicas: int = 10
    target_per_pod: int = 5
    keda_poll: int = 5
    hpa_sync: int = 15
    pod_start: int = 3  # 假设值：镜像已在节点上，从创建到开始干活


@dataclass
class Outcome:
    waits: list[float] = field(default_factory=list)
    makespan: int = 0
    peak: int = 0


def scale_up_limit(current: int) -> int:
    """HPA 默认扩容策略：每 15 秒最多翻倍或加 4 个，取大的。"""
    return max(current * 2, current + 4)


def simulate(s: Scenario) -> Outcome:
    """每秒走一步。worker 用「什么时候空闲」表示，任务都在第 0 秒入队。"""
    out = Outcome()
    queue = s.tasks
    free_at = [0] * (s.fixed_replicas or 0)
    for now in range(3600):
        if s.fixed_replicas is None and queue:
            if not free_at:
                if now % s.keda_poll == 0 and now > 0:
                    free_at.append(now + s.pod_start)  # KEDA 负责 0 到 1
            elif now % s.hpa_sync == 0:
                wanted = math.ceil(queue / s.target_per_pod)
                wanted = min(wanted, s.max_replicas, scale_up_limit(len(free_at)))
                free_at += [now + s.pod_start] * max(0, wanted - len(free_at))
        for i, t in enumerate(free_at):
            if t <= now and queue:
                queue -= 1
                out.waits.append(now)
                free_at[i] = now + s.task_seconds
                out.makespan = max(out.makespan, free_at[i])
        out.peak = max(out.peak, len(free_at))
        if not queue:
            break
    return out


def main() -> None:
    print("| 场景 | 排队 P50 秒 | 排队 P95 秒 | 全部做完 秒 | 最多副本 |")
    print("|---|---|---|---|---|")
    for s in (Scenario("固定 1 个", fixed_replicas=1), Scenario("固定 5 个", fixed_replicas=5), Scenario("KEDA 0 到 10")):
        o = simulate(s)
        print(f"| {s.name} | {percentile(o.waits, 50):.0f} | {percentile(o.waits, 95):.0f} | {o.makespan} | {o.peak} |")


if __name__ == "__main__":
    main()
