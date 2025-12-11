#!/bin/bash
# Start all services: vsock-proxy, enclave, HTTP server

set -e

# Parse arguments
DEBUG_MODE="--debug-mode"
for arg in "$@"; do
    case $arg in
        --debug-off)
            DEBUG_MODE=""
            ;;
    esac
done

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

log() {
    echo -e "${YELLOW}[start-all]${NC} $1"
}

success() {
    echo -e "${GREEN}[OK]${NC} $1"
}

error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Cleanup function
cleanup() {
    log "Cleaning up..."
    # Kill background processes
    if [ ! -z "$PROXY_PID" ]; then
        kill $PROXY_PID 2>/dev/null || true
    fi
    if [ ! -z "$HTTP_PID" ]; then
        kill $HTTP_PID 2>/dev/null || true
    fi
    sudo nitro-cli terminate-enclave --all 2>/dev/null || true
}

trap cleanup EXIT

echo "=========================================="
echo "  Hacker News Scraper - Start All"
echo "=========================================="
echo ""

# Step 1: Terminate existing enclaves
log "Cleaning up existing enclaves..."
sudo nitro-cli terminate-enclave --all 2>/dev/null || true
sleep 1

# Step 2: Start vsock-proxy in background
log "Starting vsock-proxy..."
./start-proxy.sh &
PROXY_PID=$!
sleep 2

# Check if proxy started
if ! kill -0 $PROXY_PID 2>/dev/null; then
    error "vsock-proxy failed to start"
    exit 1
fi
success "vsock-proxy running (PID: $PROXY_PID)"

# Step 3: Start enclave
if [ -n "$DEBUG_MODE" ]; then
    log "Starting enclave (debug mode)..."
else
    log "Starting enclave (PRODUCTION mode - PCRs will be populated)..."
fi
ENCLAVE_OUTPUT=$(sudo nitro-cli run-enclave \
  --eif-path scraper-1.eif \
  --cpu-count 2 \
  --memory 512 \
  $DEBUG_MODE)

echo "$ENCLAVE_OUTPUT"

# Extract CID
CID=$(echo "$ENCLAVE_OUTPUT" | grep -o '"EnclaveCID": [0-9]*' | grep -o '[0-9]*')

if [ -z "$CID" ]; then
    error "Could not extract enclave CID"
    exit 1
fi
success "Enclave running (CID: $CID)"

# Wait for enclave server to start
log "Waiting for enclave server to initialize..."
sleep 3

# Step 4: Start HTTP server
log "Starting HTTP server on port 8080..."
python3 http_server.py $CID &
HTTP_PID=$!
sleep 2

# Check if HTTP server started
if ! kill -0 $HTTP_PID 2>/dev/null; then
    error "HTTP server failed to start"
    exit 1
fi
success "HTTP server running (PID: $HTTP_PID)"

echo ""
echo "=========================================="
echo "  All Services Running"
echo "=========================================="
echo ""
echo "  vsock-proxy:  PID $PROXY_PID (port 8001)"
echo "  Enclave:      CID $CID"
echo "  HTTP server:  PID $HTTP_PID (port 8080)"
echo ""
echo "Test with:"
echo "  curl 'http://localhost:8080/scrape?slug=/active&index=0'"
echo "  curl 'http://localhost:8080/health'"
echo "  curl 'http://localhost:8080/info'"
echo ""
echo "Press Ctrl+C to stop all services"
echo ""

# Wait for HTTP server (keeps script running)
wait $HTTP_PID
