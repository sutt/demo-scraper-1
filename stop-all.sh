#!/bin/bash
# Stop all scraper services

echo "Stopping all scraper services..."

# Terminate enclaves
echo "Terminating enclaves..."
sudo nitro-cli terminate-enclave --all 2>/dev/null || true

# Kill vsock-proxy
echo "Killing vsock-proxy..."
pkill -f "vsock-proxy" 2>/dev/null || true

# Kill HTTP server
echo "Killing HTTP server..."
pkill -f "http_server.py" 2>/dev/null || true

echo "Done."
