#!/bin/bash
# Deploy script for inner_service Docker image
# Builds and pushes to Docker Hub

set -e

REPO="kartikpandeykp/inner_service"
TAG="${1:-latest}"

echo "========================================"
echo "  Deploying inner_service"
echo "  Repository: $REPO"
echo "  Tag: $TAG"
echo "========================================"
echo ""

# Check if logged in to Docker Hub
if ! docker info 2>/dev/null | grep -q "Username"; then
    echo "⚠️  Not logged in to Docker Hub"
    echo "   Run: docker login"
    echo ""
    read -p "Continue anyway? (y/n) " -n 1 -r
    echo ""
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

# Build the image
echo "📦 Building Docker image..."
docker build -t "$REPO:$TAG" .

# Also tag as latest if a specific version was provided
if [ "$TAG" != "latest" ]; then
    echo "🏷️  Tagging as latest..."
    docker tag "$REPO:$TAG" "$REPO:latest"
fi

# Push to Docker Hub
echo "🚀 Pushing to Docker Hub..."
docker push "$REPO:$TAG"

if [ "$TAG" != "latest" ]; then
    docker push "$REPO:latest"
fi

echo ""
echo "✅ Done! Image pushed to:"
echo "   docker pull $REPO:$TAG"
if [ "$TAG" != "latest" ]; then
    echo "   docker pull $REPO:latest"
fi
