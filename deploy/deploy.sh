#!/usr/bin/env bash
# Deploy an image to the kind cluster or, with "aks", to the cluster on Azure.
#   deploy/deploy.sh IMAGE [local|ci|aks]
# For kind the image must be in the local Docker, for AKS in a public registry.
set -euo pipefail

image=${1:?usage: deploy/deploy.sh IMAGE [local|ci|aks]}
overlay=${2:-local}
cluster=o2-stores
here=$(cd "$(dirname "$0")" && pwd)
# Always name the cluster, so that it is never another one by mistake.
if [[ $overlay == aks ]]; then
  kubectl=(kubectl --context "$cluster")
  deployments=(stores web https)
else
  kubectl=(kubectl --context "kind-$cluster")
  deployments=(stores web)
  kind load docker-image "$image" --name "$cluster"
fi

manifests=$(kubectl kustomize "$here/overlays/$overlay")
"${kubectl[@]}" apply -f - <<<"${manifests//o2-store-assistant:SET_BY_DEPLOY/$image}"

for name in "${deployments[@]}"; do
  if ! "${kubectl[@]}" -n o2-assistant rollout status "deployment/$name" --timeout=120s; then
    "${kubectl[@]}" -n o2-assistant get pods -o wide
    "${kubectl[@]}" -n o2-assistant describe pods -l "app=$name" | tail -40
    "${kubectl[@]}" -n o2-assistant logs -l "app=$name" --tail=40 --prefix || true
    exit 1
  fi
done
"${kubectl[@]}" -n o2-assistant get pods -o wide
