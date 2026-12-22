# K8s 队列自动扩缩练习

用 kind 在一台机器上搭 K8s，练两件事：

1. [01-kind-basics](01-kind-basics/README.md)：滚动更新、Pending 排查、污点、假 GPU 的碎片和抢占，六个小实验。
2. [02-redis-keda](02-redis-keda/README.md)：Redis 队列加 worker，用 KEDA 按队列长度扩缩，和固定副本数对比。

不需要 GPU，也不需要云服务器。

## 怎么跑

**GitHub Actions**：在 Actions 页面点 kind-lab、Run workflow，跑完下载三个 `kind-lab-out-` 开头的包，里面是三种开法的表和图。只跑第二个练习。

**Codespaces 或 Linux 机器**（要有 Docker）：

```bash
./install-tools.sh     # 装 kind 0.33.0、kubectl 1.36.8、helm 3.22.2 到 ~/.local/bin
source env.sh          # 每个终端都要 source 一次
```

`env.sh` 定义了 `k`，等于 `kubectl --context kind-infra-lab`，并用单独的 kubeconfig。全程用 `k`，命令只会打到练习集群。

## 为什么固定 K8s 1.36.4

kind 0.33.0 默认起 1.37，但 KEDA 2.21 官方测过的范围是 [1.34 到 1.36](https://keda.sh/docs/latest/operate/cluster/)，所以固定版本。
