# 练习二：Redis 队列 worker 加 KEDA 扩缩

先做完上一层 README 的「怎么跑」。第 1 到 3 步和第 5 步在 GitHub Actions 上跑过；第 6 步的强杀只有单元测试，没在集群里跑过。

## 要回答的问题

同一批 60 个任务、每个 5 秒，三种开法各排多久的队、各占多少 pod：

| 场景 | 说明 |
|---|---|
| fixed1 | 固定 1 个 worker |
| fixed5 | 固定 5 个 worker |
| keda | 平时 0 个，按队列长度扩，最多 10 个 |

worker 用 sleep 代替推理：等 GPU 出结果时 CPU 本来就是闲的，所以按 CPU 扩缩在这里不会动，按队列才有意义。

## 实测结果

2026-12-22 在 GitHub Actions（ubuntu-24.04）上跑了两遍，每种开法单独一台机器。两遍都是 60 个任务全部做完，丢失 0。

| 场景 | 排队 P50 秒 | 排队 P95 秒 | 全部做完 秒 | 最多副本 | pod 秒数 |
|---|---|---|---|---|---|
| 固定 1 个 | 145.0 / 145.0 | 280.1 / 280.1 | 300.1 / 300.1 | 1 / 1 | 299 / 298 |
| 固定 5 个 | 25.0 / 25.0 | 55.0 / 55.0 | 60.0 / 60.0 | 5 / 5 | 295 / 285 |
| KEDA 0 到 10 | 35.2 / 35.3 | 50.2 / 50.3 | 55.3 / 55.3 | 9 / 9 | 451 / 443 |

斜杠前后是第一遍和第二遍。第一遍的表、图和时间线在 [results](results)。

![KEDA 那轮的队列和副本数](results/keda/timeline.svg)

- **KEDA 没有更省，单看一批反而更贵**：pod 秒数约 447，固定 5 个约 290。多出来的是扩到 9 个之后慢慢缩回 0 的尾巴。
- **省在闲时**：固定 5 个每闲一秒就多 5 个 pod 秒。按这组数算，两批任务隔 90 秒以上，KEDA 才开始划算。这是推算，没有实测多批任务。
- **P50 比固定 5 个差 10 秒**：从 0 起步，前 13 秒左右只有 1 个 worker 在干活。
- **和推算比**：固定副本的两组几乎一样；KEDA 的 P50 推算 38，实测 35，P95 推算 53，实测 50。推算假设 HPA 从第 15 秒开始扩，实测 11 到 13 秒就扩了。

踩过一个坑：最早那次三轮在同一个集群里接着跑，上一轮的 5 个 worker 还没退完，帮 KEDA 那轮做了 5 个任务，P50 变成偏好看的 30.4。现在每轮开始前先等旧 pod 退完，并在表里记下干过活的 worker 数，和最多副本数对得上才算数。

## 第 0 步：先推算，再跑

```bash
python3 simulate.py
```

这是按 HPA 和 KEDA 文档规则**算出来的，不是实测**：

| 场景 | 排队 P50 秒 | 排队 P95 秒 | 全部做完 秒 | 最多副本 |
|---|---|---|---|---|
| 固定 1 个 | 145 | 280 | 300 | 1 |
| 固定 5 个 | 25 | 55 | 60 | 5 |
| KEDA 0 到 10 | 38 | 53 | 58 | 9 |

留意第三行：P50 比固定 5 个**更差**，因为要从 0 起步。弹性换来的是闲时不占副本，不是更快。

## 第 1 到 3 步：环境

```bash
./setup.sh
k -n keda get pod
k -n queue get pod
```

它做了：建集群、构建 `queue-worker:dev` 并用 `kind load` 送进节点、用 helm 装 KEDA 2.21.2、起 redis 和 worker。

预期：keda 命名空间有 operator、metrics-apiserver、admission-webhooks 三个 pod 在跑；queue 里 redis 和 1 个 worker 在跑。

worker 起不来先查：`ImagePullBackOff` 多半是忘了 `kind load`；`CrashLoopBackOff` 看 `k -n queue logs deploy/worker --previous`。

## 第 4 步：手动看一次 KEDA 做了什么

```bash
k apply -f manifests/03-scaledobject.yaml
k -n queue get scaledobject,hpa
k -n queue get deploy worker -w          # 另开一个终端灌任务
k create -f manifests/04-enqueue-job.yaml
```

预期：多出一个 `keda-hpa-worker`，这是 KEDA 替你建的。队列空时 worker 缩到 0；灌任务后先到 1，再一档一档往上。

**两段接力**：0 和 1 之间归 KEDA，每 5 秒看一次队列；1 到 N 归 HPA，默认 15 秒算一次。HPA 默认每 15 秒最多翻倍或加 4 个，取大的，所以是 1、5、10 这样爬，不会一下到位。

## 第 5 步：跑三轮

```bash
./experiment.sh fixed1
./experiment.sh fixed5
./experiment.sh keda
```

每轮在 `out/<场景>/` 留下 `summary.md`（表）、`timeline.svg`（图）、`timeline.csv`、`results.jsonl`、`events.txt`。keda 那轮会多等一会儿，直到缩回 0。

`pod 秒数` 是副本数对时间的积分，可以当成本看。keda 那轮包含缩回 0 之前的尾巴，这是真实成本，别删。

## 第 6 步：弄坏它

**缩容时丢不丢任务。** keda 那轮的 `丢失数` 应该是 0。缩容发 SIGTERM，worker 做完手上这个再退。想看反例，把 `terminationGracePeriodSeconds` 改成 1 再跑一遍，被杀的任务会等租约过期后由别的 worker 重做，丢失数仍该是 0，但排队时间会变长。

**直接杀掉一个。**

```bash
k -n queue delete scaledobject worker --ignore-not-found
k -n queue scale deploy/worker --replicas=3
k create -f manifests/04-enqueue-job.yaml
sleep 5
pod="$(k -n queue get pod -l app=worker -o jsonpath='{.items[0].metadata.name}')"
k -n queue delete pod "$pod" --grace-period=0 --force
k -n queue logs -l app=worker --tail=50 | grep 孤儿      # 队列空了之后再看
k -n queue exec deploy/redis -- redis-cli HLEN results
```

预期：队列空后有一行「接手了 1 个孤儿任务」，最后 HLEN 是 60。

## 已知的一个洞

KEDA 只看 `tasks` 的长度，看不见 `processing` 里的。最后一个 worker 被强杀，且队列已空时，那个任务会留在 `processing` 里没人管，直到下次有新任务把 worker 唤醒。补法有两个：加一个定时任务专门回收；或者加第二个触发器看正在处理的数量。

## 清理

```bash
kind delete cluster --name infra-lab
```

## 验收

- [ ] 三轮的丢失数都是 0
- [ ] 有一张自己跑出来的 `timeline.svg`，能指着图说清 0 到 1、1 到 N、缩回 0 各是谁在管
- [ ] 实测和推算差在哪、为什么，写了三五句
- [ ] 强杀那步看到了「接手」

## 文件

| 文件 | 作用 |
|---|---|
| `app/worker.py` | 取任务、租约、优雅退出、回收孤儿 |
| `app/enqueue.py` | 灌任务 |
| `manifests/` | redis、worker、ScaledObject、灌任务的 Job |
| `experiment.sh`、`report.py` | 跑一轮、记时间线、算数、画图 |
| `simulate.py` | 跑之前的推算 |
| `tests/` | 单元测试：`uv run --no-project --with redis==8.2.1 --with fakeredis --with pytest python -m pytest tests` |

参数出处：[Redis 列表触发器](https://keda.sh/docs/latest/scalers/redis-lists/)、[ScaledObject 字段](https://keda.sh/docs/latest/reference/scaledobject-spec/)、[HPA](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)。核对日期 2026-12-22。
