#!/usr/bin/env bash
set -euo pipefail

REGISTRY_IMAGE="${REGISTRY_IMAGE:-registry.cn-hangzhou.aliyuncs.com/ubikry/crypto-relative-momentum-hedge}"
VERSION="${1:-}"

if [[ -z "${VERSION}" ]]; then
  VERSION="$(date -u +%Y%m%d%H%M%S)"
fi

IMAGE="${REGISTRY_IMAGE}:${VERSION}"
LATEST_IMAGE="${REGISTRY_IMAGE}:latest"

echo "Building ${IMAGE}"
docker build -t "${IMAGE}" -t "${LATEST_IMAGE}" .

echo "Pushing ${IMAGE}"
docker push "${IMAGE}"

echo "Pushing ${LATEST_IMAGE}"
docker push "${LATEST_IMAGE}"

echo "Done"
echo "${IMAGE}"
