#!/bin/bash
# End-to-end test for the Hacker News scraper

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
echo "  Hacker News Scraper - Tests"
echo "=========================================="
echo ""

# Test 1: Health check
log "Test 1: Health check"
RESPONSE=$(curl -s "$BASE_URL/health")
if echo "$RESPONSE" | grep -q '"status": "healthy"'; then
    success "Health check passed"
else
    fail "Health check failed: $RESPONSE"
fi
echo ""

# Test 2: Info endpoint
log "Test 2: Info endpoint"
RESPONSE=$(curl -s "$BASE_URL/info")
if echo "$RESPONSE" | grep -q '"service": "hacker-news-scraper"'; then
    success "Info endpoint passed"
else
    fail "Info endpoint failed: $RESPONSE"
fi
echo ""

# Test 3: Scrape /active (default)
log "Test 3: Scrape /active (default)"
RESPONSE=$(curl -s "$BASE_URL/scrape")
if echo "$RESPONSE" | grep -q '"status": "ok"' && echo "$RESPONSE" | grep -q '"title":'; then
    TITLE=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['story']['title'][:50])" 2>/dev/null || echo "?")
    success "Scrape default passed: '$TITLE...'"
else
    fail "Scrape default failed: $RESPONSE"
fi
echo ""

# Test 4: Scrape /best
log "Test 4: Scrape /best"
RESPONSE=$(curl -s "$BASE_URL/scrape?slug=/best&index=0")
if echo "$RESPONSE" | grep -q '"status": "ok"'; then
    TITLE=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['story']['title'][:50])" 2>/dev/null || echo "?")
    success "Scrape /best passed: '$TITLE...'"
else
    fail "Scrape /best failed: $RESPONSE"
fi
echo ""

# Test 5: Scrape /newest
log "Test 5: Scrape /newest"
RESPONSE=$(curl -s "$BASE_URL/scrape?slug=/newest&index=2")
if echo "$RESPONSE" | grep -q '"status": "ok"'; then
    TITLE=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['story']['title'][:50])" 2>/dev/null || echo "?")
    success "Scrape /newest (index 2) passed: '$TITLE...'"
else
    fail "Scrape /newest failed: $RESPONSE"
fi
echo ""

# Test 6: Scrape front page (empty slug)
log "Test 6: Scrape front page (empty slug)"
RESPONSE=$(curl -s "$BASE_URL/scrape?slug=&index=0")
if echo "$RESPONSE" | grep -q '"status": "ok"'; then
    success "Scrape front page passed"
else
    fail "Scrape front page failed: $RESPONSE"
fi
echo ""

# Test 7: Invalid slug (should return error)
log "Test 7: Invalid slug (expect error)"
RESPONSE=$(curl -s "$BASE_URL/scrape?slug=/invalid")
if echo "$RESPONSE" | grep -q '"status": "error"'; then
    success "Invalid slug correctly rejected"
else
    fail "Invalid slug not rejected: $RESPONSE"
fi
echo ""

# Test 8: Index out of range (should return error)
log "Test 8: Index out of range (expect error)"
RESPONSE=$(curl -s "$BASE_URL/scrape?slug=/active&index=999")
if echo "$RESPONSE" | grep -q '"status": "error"' && echo "$RESPONSE" | grep -q "out of range"; then
    success "Out of range index correctly rejected"
else
    fail "Out of range not handled: $RESPONSE"
fi
echo ""

# Test 9: Verify response format
log "Test 9: Verify response format"
RESPONSE=$(curl -s "$BASE_URL/scrape?slug=/active&index=0")
HAS_TITLE=$(echo "$RESPONSE" | grep -c '"title":' || true)
HAS_LINK=$(echo "$RESPONSE" | grep -c '"link":' || true)
HAS_POINTS=$(echo "$RESPONSE" | grep -c '"points":' || true)
HAS_COMMENTS=$(echo "$RESPONSE" | grep -c '"comments":' || true)

if [ "$HAS_TITLE" -ge 1 ] && [ "$HAS_LINK" -ge 1 ] && [ "$HAS_POINTS" -ge 1 ] && [ "$HAS_COMMENTS" -ge 1 ]; then
    success "Response has all required fields"
else
    fail "Response missing fields: title=$HAS_TITLE link=$HAS_LINK points=$HAS_POINTS comments=$HAS_COMMENTS"
fi
echo ""

echo "=========================================="
echo "  Tests Complete"
echo "=========================================="
