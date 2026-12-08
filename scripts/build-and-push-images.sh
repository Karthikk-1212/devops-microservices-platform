#!/usr/bin/env bash
set -euo pipefail

AWS_REGION="ap-south-1"
AWS_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
ECR_REPOSITORY="project-devops-assignment"
ECR_REGISTRY="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
IMAGE_TAG="$(git rev-parse --short=12 HEAD)"

SERVICES=(
  api-gateway
  order-service
  payment-service
  inventory-service
  notification-service
)

echo "Logging in to ECR..."
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$ECR_REGISTRY"

for SERVICE in "${SERVICES[@]}"; do
  echo
  echo "Building and pushing: $SERVICE"

  IMAGE="${ECR_REGISTRY}/${ECR_REPOSITORY}:${SERVICE}-${IMAGE_TAG}"

  docker build --pull \
    -t "$IMAGE" \
    "services/$SERVICE"

  docker push "$IMAGE"

  echo "SUCCESS: $IMAGE"
done

echo
echo "All five service images pushed."
echo "Commit tag: $IMAGE_TAG"
