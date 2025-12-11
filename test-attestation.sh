#!/bin/bash
# End-to-end test for attestation functionality

set -e

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

log() {
    echo -e "${YELLOW}[test]${NC} $1"
}

success() {
    echo -e "${GREEN}[PASS]${NC} $1"
}

fail() {
    echo -e "${RED}[FAIL]${NC} $1"
}

BASE_URL="http://localhost:8080"

echo "=========================================="
echo "  Attestation Tests"
echo "=========================================="
echo ""

# Test 1: Check /info shows nsm_available
log "Test 1: Check NSM availability in /info"
RESPONSE=$(curl -s "$BASE_URL/info")
if echo "$RESPONSE" | grep -q '"nsm_available"'; then
    NSM_STATUS=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['result'].get('nsm_available', 'unknown'))" 2>/dev/null || echo "?")
    success "Info shows nsm_available: $NSM_STATUS"
else
    fail "Info doesn't show nsm_available: $RESPONSE"
fi
echo ""

# Test 2: Basic attestation (no nonce)
log "Test 2: Basic attestation request (no nonce)"
RESPONSE=$(curl -s "$BASE_URL/attest")
if echo "$RESPONSE" | grep -q '"status": "ok"'; then
    success "Basic attestation succeeded"
    # Show PCR0 if available
    PCR0=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['attestation']['pcrs'].get('0', 'N/A')[:32])" 2>/dev/null || echo "?")
    echo "       PCR0: ${PCR0}..."
elif echo "$RESPONSE" | grep -q '"status": "error"'; then
    ERROR=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin).get('error', 'unknown'))" 2>/dev/null || echo "?")
    fail "Attestation failed: $ERROR"
else
    fail "Unexpected response: $RESPONSE"
fi
echo ""

# Test 3: Attestation with nonce
log "Test 3: Attestation with nonce"
NONCE="test-nonce-$(date +%s)"
RESPONSE=$(curl -s "$BASE_URL/attest?nonce=$NONCE")
if echo "$RESPONSE" | grep -q '"status": "ok"'; then
    NONCE_VALID=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['verification']['nonce'].get('match', False))" 2>/dev/null || echo "?")
    if [ "$NONCE_VALID" = "True" ]; then
        success "Attestation with nonce succeeded and verified"
    else
        fail "Nonce verification failed"
    fi
elif echo "$RESPONSE" | grep -q '"status": "error"'; then
    ERROR=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin).get('error', 'unknown'))" 2>/dev/null || echo "?")
    fail "Attestation failed: $ERROR"
else
    fail "Unexpected response: $RESPONSE"
fi
echo ""

# Test 4: Verify certificate chain validation
log "Test 4: Certificate chain validation"
RESPONSE=$(curl -s "$BASE_URL/attest")
if echo "$RESPONSE" | grep -q '"status": "ok"'; then
    CERT_VALID=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['verification']['certificate_chain'].get('valid', False))" 2>/dev/null || echo "?")
    if [ "$CERT_VALID" = "True" ]; then
        success "Certificate chain validated against AWS root"
    else
        fail "Certificate chain validation failed"
    fi
else
    fail "Could not check certificate chain - attestation failed"
fi
echo ""

# Test 5: Verify PCR values are returned
log "Test 5: PCR values presence"
RESPONSE=$(curl -s "$BASE_URL/attest")
if echo "$RESPONSE" | grep -q '"status": "ok"'; then
    HAS_PCR0=$(echo "$RESPONSE" | grep -c '"0":' || true)
    HAS_PCR1=$(echo "$RESPONSE" | grep -c '"1":' || true)
    HAS_PCR2=$(echo "$RESPONSE" | grep -c '"2":' || true)

    if [ "$HAS_PCR0" -ge 1 ] && [ "$HAS_PCR1" -ge 1 ] && [ "$HAS_PCR2" -ge 1 ]; then
        success "PCR values 0, 1, 2 present in response"
    else
        fail "Missing PCR values"
    fi
else
    fail "Could not check PCRs - attestation failed"
fi
echo ""

# Test 6: Verify timestamp is returned
log "Test 6: Timestamp presence"
RESPONSE=$(curl -s "$BASE_URL/attest")
if echo "$RESPONSE" | grep -q '"timestamp":'; then
    TIMESTAMP=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['attestation'].get('timestamp', 'N/A'))" 2>/dev/null || echo "?")
    success "Timestamp present: $TIMESTAMP"
else
    fail "Timestamp not found in response"
fi
echo ""

# Test 7: Verify module_id is returned
log "Test 7: Module ID presence"
RESPONSE=$(curl -s "$BASE_URL/attest")
if echo "$RESPONSE" | grep -q '"module_id":'; then
    MODULE_ID=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['attestation'].get('module_id', 'N/A')[:40])" 2>/dev/null || echo "?")
    success "Module ID present: ${MODULE_ID}..."
else
    fail "Module ID not found in response"
fi
echo ""

# Test 8: Scraper still works after attestation
log "Test 8: Scraper functionality still works"
RESPONSE=$(curl -s "$BASE_URL/scrape?slug=/active&index=0")
if echo "$RESPONSE" | grep -q '"status": "ok"' && echo "$RESPONSE" | grep -q '"title":'; then
    success "Scraper still functional"
else
    fail "Scraper broken: $RESPONSE"
fi
echo ""

echo "=========================================="
echo "  Attestation Tests Complete"
echo "=========================================="
