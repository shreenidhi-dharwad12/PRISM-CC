#!/usr/bin/env bash
# Build all workload images.
#   ./build-images.sh                 build only
#   PUSH=1 ./build-images.sh          build and push to $PRISM_REGISTRY
#   KIND=1 ./build-images.sh          build and load into the kind cluster "prism-lab"
set -euo pipefail
cd "$(dirname "$0")"

REGISTRY="${PRISM_REGISTRY:-$(awk '/^registry:/ {print $2}' catalog.yaml)}"
TAG="${PRISM_TAG:-0.1}"

for img in probe-app ml-infer loadgen stress numpy-batch; do
  ref="$REGISTRY/$img:$TAG"
  echo "==> $ref"
  docker build -t "$ref" "$img"
  if [ "${PUSH:-0}" = "1" ]; then docker push "$ref"; fi
  if [ "${KIND:-0}" = "1" ]; then kind load docker-image "$ref" --name prism-lab; fi
done
