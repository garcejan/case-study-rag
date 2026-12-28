#!/usr/bin/env bash
# Deploy an image that is already in the local Docker to the kind cluster.
#   deploy/deploy.sh IMAGE [local|ci]
set -euo pipefail

image=${1:?usage: deploy/deploy.sh IMAGE [local|ci]}
overlay=${2:-local}
cluster=o2-stores
here=$(cd "$(dirname "$0")" && pwd)
kubectl=(kubectl --context "kind-$cluster") # never another cluster by mistake

kind load docker-image "$image" --name "$cluster"

manifests=$(kubectl kustomize "$here/overlays/$overlay")
"${kubectl[@]}" apply -f - <<<"${manifests//o2-store-assistant:SET_BY_DEPLOY/$image}"

for name in stores web; do
  if ! "${kubectl[@]}" -n o2-assistant rollout status "deployment/$name" --timeout=120s; then
    "${kubectl[@]}" -n o2-assistant get pods -o wide
    "${kubectl[@]}" -n o2-assistant describe pods -l "app=$name" | tail -40
    "${kubectl[@]}" -n o2-assistant logs -l "app=$name" --tail=40 --prefix || true
    exit 1
  fi
done
"${kubectl[@]}" -n o2-assistant get pods -o wide
