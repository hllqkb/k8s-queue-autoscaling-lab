# 每开一个终端先 source 一次：source env.sh
# 独立的 kubeconfig，加上写死 context，保证命令只会打到练习集群，打不到别的集群。
if [ "$(uname -s)" = "Darwin" ]; then
  echo "这套脚本只在 Linux 上用，请到 Codespaces 或 GitHub Actions 里跑。" >&2
  return 1 2>/dev/null || exit 1
fi
export KUBECONFIG="$HOME/.kube/infra-lab.config"
export PATH="$HOME/.local/bin:$PATH"
k() { kubectl --context kind-infra-lab "$@"; }
