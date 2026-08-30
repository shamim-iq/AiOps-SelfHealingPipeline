#!/bin/bash
set -euxo pipefail

REGION="us-east-1"
ACCOUNT_ID="447182646004"
REPOSITORY="self-healing-weather"
IMAGE_TAG="local"
CONTAINER_NAME="self-healing-weather"
HOST_PORT="80"
CONTAINER_PORT="8000"
IMAGE_URI="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com/${REPOSITORY}:${IMAGE_TAG}"

dnf update -y
dnf install -y awscli docker
systemctl enable --now docker

aws ecr get-login-password --region "${REGION}" \
  | docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"

docker pull "${IMAGE_URI}"
docker rm -f "${CONTAINER_NAME}" || true
docker run -d \
  --name "${CONTAINER_NAME}" \
  --restart unless-stopped \
  -p "${HOST_PORT}:${CONTAINER_PORT}" \
  "${IMAGE_URI}"
