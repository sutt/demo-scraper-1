#!/bin/bash
# Start vsock-proxy to forward enclave HTTPS requests to Hacker News

set -e

PROXY_PORT=8001
TARGET_HOST="news.ycombinator.com"
TARGET_PORT=443
CONFIG_FILE="./vsock-proxy.yaml"

echo "Starting vsock-proxy..."
echo "  Listening on vsock port: $PROXY_PORT"
echo "  Forwarding to: $TARGET_HOST:$TARGET_PORT"

# Check if vsock-proxy is available
if ! command -v vsock-proxy &> /dev/null; then
    echo "ERROR: vsock-proxy not found!"
    echo ""
    echo "Install with: sudo yum install aws-nitro-enclaves-cli"
    echo "Or it may be at: /usr/bin/vsock-proxy"
    exit 1
fi

# Run vsock-proxy
# --config restricts which destinations are allowed
exec vsock-proxy $PROXY_PORT $TARGET_HOST $TARGET_PORT --config "$CONFIG_FILE"
