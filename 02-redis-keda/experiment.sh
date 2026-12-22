#!/usr/bin/env bash
# 跑一轮实验并记录时间线。用法：./experiment.sh fixed1|fixed5|keda
# 前提：已经 source ../env.sh，集群、镜像、redis、worker 都就绪（见 README 第 1 到 3 步）。
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=/dev/null
source ../env.sh
mode="${1:?用法：./experiment.sh fixed1|fixed5|keda}"
out="out/$mode"
total=60
deadline_seconds=900
mkdir -p "$out"
r() { k -n queue exec deploy/redis -- redis-cli "$@"; }

k -n queue delete scaledobject worker --ignore-not-found --wait=true
case "$mode" in
  fixed1) want=1 ;;
  fixed5) want=5 ;;
  keda)   want=0 ;;
  *) echo "不认识的模式：$mode"; exit 1 ;;
esac
# 先清到 0，等旧 pod 真的退完再开始。正在退出的 worker 还会取任务，会把上一轮的人手算进这一轮。
k -n queue scale deploy/worker --replicas=0
for _ in $(seq 1 60); do
  left="$(k -n queue get pod -l app=worker -o name)"
  [ -z "$left" ] && break
  sleep 1
done
[ -z "$left" ] || { echo "旧的 worker 60 秒还没退完：$left"; exit 1; }
k -n queue scale deploy/worker --replicas="$want"
k -n queue rollout status deploy/worker --timeout=120s
if [ "$mode" = keda ]; then
  k apply -f manifests/03-scaledobject.yaml
  k -n queue wait --for=condition=Ready scaledobject/worker --timeout=120s
fi

job="$(k create -f manifests/04-enqueue-job.yaml -o name)"
k -n queue wait --for=condition=Complete "$job" --timeout=60s
start="$(date +%s)"
echo "elapsed,queue,desired,ready,done" > "$out/timeline.csv"
while :; do
  elapsed=$(( $(date +%s) - start ))
  queue="$(r LLEN tasks)"
  finished="$(r HLEN results)"
  desired="$(k -n queue get deploy worker -o jsonpath='{.spec.replicas}')"
  ready="$(k -n queue get deploy worker -o jsonpath='{.status.readyReplicas}')"
  echo "$elapsed,$queue,$desired,${ready:-0},$finished" | tee -a "$out/timeline.csv"
  if [ "$finished" -ge "$total" ] && { [ "$mode" != keda ] || [ "$desired" -eq 0 ]; }; then break; fi
  if [ "$elapsed" -gt "$deadline_seconds" ]; then echo "超过 ${deadline_seconds} 秒还没结束，停"; break; fi
  sleep 2
done
r HVALS results > "$out/results.jsonl"
k -n queue get events --sort-by=.lastTimestamp > "$out/events.txt"
k -n queue get hpa -o yaml > "$out/hpa.yaml" || true
python3 report.py "$out" --expected "$total"
