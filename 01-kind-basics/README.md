# 练习一：kind 搭 K8s，六个小实验

**没有实际跑过集群，预期输出是按官方文档推的。** 先做完上一层 README 的「怎么跑」。

## 第 0 步：起集群

```bash
kind create cluster --config ../kind-cluster.yaml --wait 180s
k get nodes
```

预期：3 行，`infra-lab-control-plane`、`infra-lab-worker`、`infra-lab-worker2`，STATUS 都是 Ready，VERSION 是 v1.36.4。

## 第 1 步：Deployment、Service、ConfigMap

```bash
k apply -f 01-web.yaml
k -n lab rollout status deploy/web
k -n lab get deploy,rs,pod,svc,endpointslice -o wide
k -n lab run probe --image=busybox:1.37 --restart=Never -- \
  sh -c 'while true; do wget -qO- -T 2 http://web || echo FAIL; sleep 0.2; done'
k -n lab logs probe --tail=3
```

预期：3 个 web pod 都 Running，日志是 `hello from v1`。

**看懂这件事**：Deployment 建 ReplicaSet，ReplicaSet 建 Pod。`k -n lab get pod -o yaml | grep -A6 ownerReferences` 能看到这条链。

## 第 2 步：滚动更新时请求断不断

```bash
k -n lab set env deploy/web V=2
k -n lab get pod -l app=web -w      # 看几秒，Ctrl+C 退出
k -n lab rollout status deploy/web
k -n lab logs probe | grep -c FAIL
```

预期：一次多起 1 个新的，就绪后才停 1 个旧的（`maxSurge: 1`、`maxUnavailable: 0`）；最后一条是 `0`。

**再试一次对照**：删掉 `01-web.yaml` 里的 `preStop` 和 `readinessProbe`，重新 apply，重复上面的步骤，看 FAIL 会不会变多。结果不一定，每次都记下来。

**顺手验证一个坑**：改 ConfigMap 不会触发滚动更新，pod 不会重建。

## 第 3 步：Pending 怎么查

```bash
k apply -f 02-pending.yaml
k -n lab get pod too-big
k -n lab describe pod too-big | sed -n '/Events/,$p'
k -n lab delete pod too-big
```

预期：STATUS 是 Pending，事件里有 `FailedScheduling` 和 `Insufficient cpu`。

**看懂这件事**：调度器看的是 requests 和节点的 allocatable，不看实际用了多少。节点很闲照样可能放不下。

## 第 4 步：污点和容忍，圈出一个「GPU 池」

```bash
k label node infra-lab-worker2 pool=gpu
k taint node infra-lab-worker2 pool=gpu:NoSchedule
k apply -f 03-taint.yaml
k -n lab get pod no-toleration with-toleration -o wide
```

预期：`no-toleration` 一直 Pending，`describe` 里提到 untolerated taint；`with-toleration` 跑在 worker2 上。

收尾，不做会影响下一步：

```bash
k -n lab delete -f 03-taint.yaml
k taint node infra-lab-worker2 pool=gpu:NoSchedule-
```

## 第 5 步：没有卡也能练 GPU 调度，先看碎片

真 GPU 是设备插件上报的，在调度器眼里只是节点上的一个整数。所以手工登记一个假的，调度行为是一样的（[官方做法](https://kubernetes.io/docs/tasks/administer-cluster/extended-resource-node/)）。

```bash
for n in infra-lab-worker infra-lab-worker2; do
  k patch node "$n" --subresource=status --type=json \
    -p '[{"op":"add","path":"/status/capacity/example.com~1gpu","value":"4"}]'
done
sleep 15
k get node -o custom-columns='NODE:.metadata.name,GPU:.status.allocatable.example\.com/gpu'
k apply -f 04-fake-gpu.yaml
k -n lab rollout status deploy/train-low
k apply -f 05-frag.yaml
k -n lab get pod -o wide
```

预期：两台工作节点 GPU 列都是 4。两个 `train-low` 各占一台的 3 张；`frag` 要 2 张，Pending，事件是 `Insufficient example.com/gpu`。

**看懂这件事**：总空闲是 2 张，够；但一台只剩 1 张，不够。集群利用率 75%，任务还在排队，这就是碎片。

## 第 6 步：抢占

```bash
k apply -f 06-preempt.yaml
k -n lab get pod -o wide -w         # 看到稳定后 Ctrl+C
k -n lab get events --sort-by=.lastTimestamp | grep -i preempt
```

预期：一个 `train-low` 被驱逐，`serve-high` 跑起来。腾出来的 4 张里 `serve-high` 用 2 张，剩 2 张正好让 `frag` 也跑起来；被挤掉的 `train-low` 重建后要 3 张，Pending。

**看懂这件事**：抢占发生在过滤之后、没有节点可用的时候。被抢的 pod 有优雅退出时间，所以高优先级不是立刻就能跑。

## 清理

```bash
k delete namespace lab
k delete priorityclass lab-low lab-high
kind delete cluster --name infra-lab     # 接着做练习二就先别删
```

## 验收

- [ ] 第 2 步的 FAIL 次数记下来了，有对照
- [ ] 第 3、4、5 步三种 Pending，能只看 `describe` 的事件说出各是什么原因
- [ ] 第 6 步能画出两台节点上抢占前后各放了什么
- [ ] 合上文档，自己写得出一个带 requests、探针的 Deployment
