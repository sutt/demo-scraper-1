#!/bin/bash
set -e

# Parse arguments
DEBUG_MODE="--debug-mode"
for arg in "$@"; do
    case $arg in
        --debug-off)
            DEBUG_MODE=""
            echo "Running in PRODUCTION mode (debug off, no console output)"
            ;;
    esac
done

echo "Cleaning up any existing enclaves..."
sudo nitro-cli terminate-enclave --all 2>/dev/null || true

echo "Starting enclave with console attached..."
echo "(Press Ctrl+C to detach from console)"
echo ""

# Use --attach-console to see server output immediately
# For production, use start-all.sh which runs without console
# Note: --attach-console requires --debug-mode, so we omit it in production
if [ -n "$DEBUG_MODE" ]; then
    sudo nitro-cli run-enclave \
      --eif-path scraper-1.eif \
      --cpu-count 2 \
      --memory 512 \
      --debug-mode \
      --attach-console
else
    sudo nitro-cli run-enclave \
      --eif-path scraper-1.eif \
      --cpu-count 2 \
      --memory 512
fi
