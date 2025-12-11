# Hacker News Scraper in Nitro Enclave

Web scraper running inside a Nitro Enclave that fetches and parses Hacker News.
Includes cryptographic attestation for verifying enclave identity.

## Architecture

```
[External Client] --HTTP:8080--> [Parent HTTP Server] --vsock:5000--> [Enclave Scraper]
                                                                            |
                                 [vsock-proxy:8001] <--vsock:8001-----------+
                                        |
                                        v
                                [news.ycombinator.com:443]
```

**Components:**
- **Enclave scraper** - BeautifulSoup parser running inside Nitro Enclave
- **vsock-proxy** - Forwards HTTPS traffic from enclave to internet
- **HTTP server** - Public API on port 8080

## Quick Start

```bash
# 1. Build the enclave
./build.sh

# 2. Start all services
./start-all.sh

# 3. Test
curl 'http://localhost:8080/scrape?slug=/active&index=0'
```

## API

### GET /scrape

Fetch a story from Hacker News.

**Parameters:**
- `slug` - Page to scrape (default: `/active`)
  - `` (empty) - Front page
  - `/best` - Best stories
  - `/active` - Most active discussions
  - `/newest` - Newest submissions
  - `/ask` - Ask HN
  - `/show` - Show HN
  - `/jobs` - Jobs
- `index` - Story index, 0-based (default: `0`)

**Example:**
```bash
curl 'http://localhost:8080/scrape?slug=/best&index=0'
```

**Response:**
```json
{
  "status": "ok",
  "story": {
    "title": "Show HN: I built something cool",
    "link": "https://example.com/cool",
    "points": 142,
    "comments": 57
  },
  "source": {
    "url": "https://news.ycombinator.com/best",
    "index": 0
  }
}
```

### GET /health

Health check - verifies enclave connectivity.

### GET /info

Get service information from enclave.

### GET /attest

Request cryptographic attestation from the enclave. Returns a verified attestation
document proving the enclave's identity and code integrity.

**Parameters:**
- `nonce` - Optional client nonce for freshness verification

**Example:**
```bash
# Basic attestation
curl 'http://localhost:8080/attest'

# Attestation with nonce for freshness
curl 'http://localhost:8080/attest?nonce=my-random-nonce-123'
```

**Response:**
```json
{
  "status": "ok",
  "attestation": {
    "module_id": "i-0abc123...-enc0abc123...",
    "timestamp": "2024-12-03T15:30:00Z",
    "digest": "SHA384",
    "pcrs": {
      "0": "abc123...",
      "1": "def456...",
      "2": "ghi789..."
    }
  },
  "verification": {
    "certificate_chain": {
      "valid": true,
      "subject": "...",
      "issuer": "..."
    },
    "nonce": {
      "match": true
    }
  },
  "pcr_descriptions": {
    "0": "Hash of enclave image file (EIF)",
    "1": "Hash of Linux kernel and bootstrap",
    "2": "Hash of application (user code)"
  },
  "raw_document": "base64-encoded-attestation-document..."
}
```

**PCR Values:**
| PCR | Description |
|-----|-------------|
| 0 | Hash of enclave image file (EIF) |
| 1 | Hash of Linux kernel and bootstrap |
| 2 | Hash of application (user code) |
| 3 | Hash of IAM role assigned to parent instance |
| 4 | Hash of instance ID of parent instance |
| 8 | Hash of enclave image signing certificate |

## Manual Operation

### Start individual components

```bash
# Terminal 1: Start vsock-proxy
./start-proxy.sh

# Terminal 2: Start enclave with console
./start.sh

# Terminal 3: Start HTTP server (get CID from enclave output)
python3 http_server.py <CID>
```

### Stop all services

```bash
./stop-all.sh
```

## Troubleshooting

### "vsock-proxy not found"

Install the Nitro CLI package:
```bash
sudo yum install aws-nitro-enclaves-cli
```

### "Connection refused" from enclave

- Check enclave is running: `sudo nitro-cli describe-enclaves`
- Check vsock-proxy is running: `pgrep vsock-proxy`

### "Timeout" errors

- The enclave may need more time to fetch the page
- Check if news.ycombinator.com is accessible from parent: `curl -I https://news.ycombinator.com`

### View enclave logs

```bash
# If running with start.sh (attached console), logs appear in terminal
# If running with start-all.sh, check:
sudo nitro-cli console --enclave-id $(sudo nitro-cli describe-enclaves | grep EnclaveID | head -1 | grep -o '"i-[^"]*"')
```

## Attestation Setup

### Parent Instance Requirements

Install verification dependencies on the parent instance:
```bash
pip install -r requirements-parent.txt
```

The AWS Nitro root certificate (`AWS_NitroEnclaves_Root-G1.pem`) is included
and used to verify the certificate chain in attestation documents.

### What Attestation Proves

1. **Code identity**: PCR0/PCR2 prove the exact code running in enclave
2. **Freshness**: Client nonce proves the attestation is recent
3. **AWS backing**: Certificate chain proves AWS hypervisor generated this

### What Attestation Does NOT Prove

1. **Parent trustworthiness**: Parent instance can still manipulate I/O
2. **Network security**: Traffic between client and parent is not protected
3. **Data confidentiality**: Attestation doesn't encrypt data

### Recommended Security Enhancements

1. **TLS for HTTP server**: Protect client-to-parent traffic
2. **Key exchange via attestation**: Use `public_key` field to establish encrypted channel
3. **PCR pinning**: Clients should verify PCR values match expected enclave image
4. **Timestamp validation**: Reject attestations older than threshold

## Files

```
scraper-1/
├── Dockerfile                      # Enclave container
├── build.sh                        # Build Docker + EIF
├── start.sh                        # Start enclave with console
├── start-proxy.sh                  # Start vsock-proxy
├── start-all.sh                    # Start all services
├── stop-all.sh                     # Stop all services
├── scraper.py                      # BeautifulSoup parser
├── vsock_adapter.py                # Custom requests adapter
├── enclave_server.py               # Vsock server in enclave
├── nsm_util.py                     # NSM interface for attestation
├── http_server.py                  # Parent HTTP server
├── attestation_verifier.py         # Attestation verification logic
├── AWS_NitroEnclaves_Root-G1.pem   # AWS root certificate
├── requirements-parent.txt         # Parent instance dependencies
├── vsock-proxy.yaml                # Proxy allowlist
├── test-scraper.sh                 # Scraper tests
├── test-attestation.sh             # Attestation tests
└── README.md                       # This file
```
