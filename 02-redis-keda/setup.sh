#!/usr/bin/env bash
# README 第 1 到 3 步的合集：建集群、打镜像、装 KEDA、起 redis 和 worker。重复跑也没事。
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=/dev/null
source ../env.sh
KEDA_VERSION=2.21.2

kind get clusters | grep -qx infra-lab || kind create cluster --config ../kind-cluster.yaml --wait 180s
k get nodes

docker build -t queue-worker:dev app
kind load docker-image queue-worker:dev --name infra-lab

helm repo add kedacore https://kedacore.github.io/charts --force-update
helm --kube-context kind-infra-lab upgrade --install keda kedacore/keda \
  --version "$KEDA_VERSION" --namespace keda --create-namespace --wait --timeout 5m

k apply -f manifests/01-redis.yaml
k -n queue rollout status deploy/redis --timeout=180s
k apply -f manifests/02-worker.yaml
k -n queue rollout status deploy/worker --timeout=120s
