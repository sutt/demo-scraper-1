#!/bin/bash
set -e

echo "Building Docker image..."
docker build -t scraper-1:latest .

echo "Docker built; now building Nitro enclave..."
sudo nitro-cli build-enclave \
  --docker-uri scraper-1:latest \
  --output-file scraper-1.eif

echo ""
echo "Build complete!"
echo ""
echo "Next steps:"
echo "  ./start-all.sh    # Start all services (proxy, enclave, HTTP server)"
echo "  ./test-scraper.sh # Run automated tests"
