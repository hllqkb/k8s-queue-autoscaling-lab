#!/usr/bin/env bash
# 在 Linux 容器或虚拟机里装 kind、kubectl、helm，只写 ~/.local/bin，不用 sudo。
set -euo pipefail
[ "$(uname -s)" = "Linux" ] || { echo "只在 Linux 上用"; exit 1; }
KIND_VERSION=v0.33.0
KUBECTL_VERSION=v1.36.8
HELM_VERSION=v3.22.2
case "$(uname -m)" in
  x86_64) arch=amd64 ;;
  aarch64|arm64) arch=arm64 ;;
  *) echo "没准备这个架构：$(uname -m)"; exit 1 ;;
esac
bin="$HOME/.local/bin"
mkdir -p "$bin" "$HOME/.kube"
tmp="$(mktemp -d)"
curl -fsSLo "$bin/kind" "https://kind.sigs.k8s.io/dl/${KIND_VERSION}/kind-linux-${arch}"
curl -fsSLo "$bin/kubectl" "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${arch}/kubectl"
curl -fsSL "https://get.helm.sh/helm-${HELM_VERSION}-linux-${arch}.tar.gz" | tar -xz -C "$tmp"
mv "$tmp/linux-${arch}/helm" "$bin/helm"
chmod +x "$bin/kind" "$bin/kubectl" "$bin/helm"
"$bin/kind" version
"$bin/kubectl" version --client
"$bin/helm" version --short
