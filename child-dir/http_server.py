#!/usr/bin/env python3
"""
HTTP server running on parent EC2 instance.
Listens on port 8080, forwards requests to enclave via vsock.
"""

import socket
import json
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from datetime import datetime

# Import attestation verifier
from attestation_verifier import verify_attestation, check_dependencies, get_pcr_descriptions

# Configuration
HTTP_PORT = 8080
VSOCK_PORT = 5000
ENCLAVE_CID = None  # Set at startup

def log(msg):
    """Print timestamped log message."""
    timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[{timestamp}] {msg}", flush=True)


def send_to_enclave(request_data):
    """
    Send request to enclave via vsock and return response.
    Returns (response_dict, None) on success or (None, error_message) on failure.
    """
    if ENCLAVE_CID is None:
        return None, "Enclave CID not configured"

    try:
        sock = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
        sock.settimeout(60)  # 60 second timeout for scraping

        log(f"Connecting to enclave CID {ENCLAVE_CID}, port {VSOCK_PORT}")
        sock.connect((ENCLAVE_CID, VSOCK_PORT))

        # Send request
        request_json = json.dumps(request_data)
        sock.sendall(request_json.encode())
        sock.shutdown(socket.SHUT_WR)

        # Receive response
        data = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk

        sock.close()

        if not data:
            return None, "Empty response from enclave"

        return json.loads(data.decode()), None

    except socket.timeout:
        return None, "Enclave request timed out"
    except ConnectionRefusedError:
        return None, "Enclave connection refused - is the enclave running?"
    except Exception as e:
        return None, f"Enclave communication error: {str(e)}"


class ScraperHandler(BaseHTTPRequestHandler):
    """HTTP request handler for scraper API."""

    def log_message(self, format, *args):
        """Override to use our logging format."""
        log(f"HTTP: {args[0]}")

    def send_json_response(self, data, status_code=200):
        """Send JSON response."""
        response_body = json.dumps(data, indent=2).encode()
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', len(response_body))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(response_body)

    def do_GET(self):
        """Handle GET requests."""
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == '/scrape':
            self.handle_scrape(query)
        elif path == '/health':
            self.handle_health()
        elif path == '/info':
            self.handle_info()
        elif path == '/attest':
            self.handle_attest(query)
        elif path == '/':
            self.handle_root()
        else:
            self.send_json_response({
                "status": "error",
                "error": f"Unknown endpoint: {path}",
                "available_endpoints": ["/", "/scrape", "/health", "/info", "/attest"]
            }, 404)

    def handle_root(self):
        """Handle root endpoint - show API info."""
        self.send_json_response({
            "service": "hacker-news-scraper",
            "endpoints": {
                "/scrape": {
                    "method": "GET",
                    "params": {
                        "slug": "Page slug: '', '/best', '/active', '/newest' (default: '/active')",
                        "index": "Story index, 0-based (default: 0)"
                    },
                    "example": "/scrape?slug=/best&index=0"
                },
                "/attest": {
                    "method": "GET",
                    "params": {
                        "nonce": "Optional client nonce for freshness verification"
                    },
                    "example": "/attest?nonce=abc123"
                },
                "/health": "Health check",
                "/info": "Service info from enclave"
            }
        })

    def handle_health(self):
        """Handle health check."""
        # Try to ping enclave
        response, error = send_to_enclave({"action": "ping"})
        if error:
            self.send_json_response({
                "status": "unhealthy",
                "error": error,
                "enclave_cid": ENCLAVE_CID
            }, 503)
        else:
            self.send_json_response({
                "status": "healthy",
                "enclave": "connected",
                "enclave_cid": ENCLAVE_CID
            })

    def handle_info(self):
        """Get info from enclave."""
        response, error = send_to_enclave({"action": "info"})
        if error:
            self.send_json_response({
                "status": "error",
                "error": error
            }, 503)
        else:
            self.send_json_response(response)

    def handle_scrape(self, query):
        """Handle scrape request."""
        # Get parameters
        slug = query.get('slug', ['/active'])[0]
        try:
            index = int(query.get('index', ['0'])[0])
        except ValueError:
            self.send_json_response({
                "status": "error",
                "error": "Invalid index parameter - must be an integer"
            }, 400)
            return

        log(f"Scrape request: slug={slug}, index={index}")

        # Send to enclave
        response, error = send_to_enclave({
            "action": "scrape",
            "slug": slug,
            "index": index
        })

        if error:
            self.send_json_response({
                "status": "error",
                "error": error
            }, 503)
        elif response.get("status") == "error":
            self.send_json_response(response, 400)
        else:
            self.send_json_response(response)

    def handle_attest(self, query):
        """Handle attestation request."""
        # Check if verification dependencies are available
        missing_deps = check_dependencies()
        if missing_deps:
            self.send_json_response({
                "status": "error",
                "error": f"Missing verification dependencies: {', '.join(missing_deps)}",
                "install": f"pip install {' '.join(missing_deps)}"
            }, 503)
            return

        # Get optional nonce from query
        nonce = query.get('nonce', [None])[0]

        log(f"Attestation request (nonce={nonce is not None})")

        # Request attestation document from enclave
        response, error = send_to_enclave({
            "action": "attest",
            "nonce": nonce
        })

        if error:
            self.send_json_response({
                "status": "error",
                "error": f"Failed to get attestation from enclave: {error}"
            }, 503)
            return

        if response.get("status") == "error":
            self.send_json_response(response, 500)
            return

        # Get the attestation document
        attestation_doc = response.get("attestation_document")
        if not attestation_doc:
            self.send_json_response({
                "status": "error",
                "error": "No attestation document in enclave response"
            }, 500)
            return

        # Verify the attestation document
        verification_result = verify_attestation(attestation_doc, expected_nonce=nonce)

        # Add PCR descriptions to help users understand the values
        if verification_result.get("status") == "ok":
            verification_result["pcr_descriptions"] = get_pcr_descriptions()

        # Return verification result
        if verification_result.get("status") == "error":
            self.send_json_response(verification_result, 400)
        else:
            self.send_json_response(verification_result)


def get_enclave_cid():
    """
    Get enclave CID from nitro-cli describe-enclaves.
    Returns CID or None if not found.
    """
    import subprocess
    try:
        result = subprocess.run(
            ["nitro-cli", "describe-enclaves"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            import re
            match = re.search(r'"EnclaveCID":\s*(\d+)', result.stdout)
            if match:
                return int(match.group(1))
    except Exception as e:
        log(f"Warning: Could not get enclave CID: {e}")
    return None


def main():
    global ENCLAVE_CID

    # Get enclave CID from command line or auto-detect
    if len(sys.argv) > 1:
        ENCLAVE_CID = int(sys.argv[1])
        log(f"Using enclave CID from argument: {ENCLAVE_CID}")
    else:
        ENCLAVE_CID = get_enclave_cid()
        if ENCLAVE_CID:
            log(f"Auto-detected enclave CID: {ENCLAVE_CID}")
        else:
            log("WARNING: Could not detect enclave CID")
            log("Usage: python3 http_server.py <enclave_cid>")
            log("Continuing anyway - will fail on requests")

    log(f"Starting HTTP server on port {HTTP_PORT}")
    log(f"Enclave CID: {ENCLAVE_CID}")

    server = HTTPServer(('0.0.0.0', HTTP_PORT), ScraperHandler)
    log(f"Server ready at http://0.0.0.0:{HTTP_PORT}")
    log("Endpoints: /scrape, /health, /info")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("Shutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
