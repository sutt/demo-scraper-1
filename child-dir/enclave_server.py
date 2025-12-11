#!/usr/bin/env python3
"""
Vsock server running inside Nitro Enclave.
Receives scrape requests, fetches Hacker News via vsock-proxy, parses with BeautifulSoup.
Long-running server - processes unlimited requests.
"""

import socket
import json
import sys
import requests
from datetime import datetime

# Import our modules
from scraper import get_story_at_index
from vsock_adapter import VsockAdapter
from nsm_util import get_attestation_document, is_nsm_available

# Configuration
VSOCK_PORT = 5000
HN_BASE_URL = "https://news.ycombinator.com"
VALID_SLUGS = ["", "/best", "/active", "/newest", "/ask", "/show", "/jobs"]

# Create session with vsock adapter for outbound HTTPS
http_session = requests.Session()
http_session.mount('https://', VsockAdapter())


def log(msg):
    """Print timestamped log message with flush for immediate output."""
    timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[{timestamp}] {msg}", flush=True)


def fetch_page(slug=""):
    """
    Fetch Hacker News page via vsock-proxy.
    Returns (html, None) on success or (None, error_dict) on failure.
    """
    url = f"{HN_BASE_URL}{slug}"
    log(f"Fetching: {url}")

    try:
        response = http_session.get(url, timeout=30)
        response.raise_for_status()
        log(f"Fetched {len(response.text)} bytes")
        return response.text, None

    except requests.exceptions.Timeout:
        return None, {
            "error": "Connection timeout",
            "url": url,
            "exception": "requests.exceptions.Timeout"
        }
    except requests.exceptions.ConnectionError as e:
        return None, {
            "error": f"Connection failed: {str(e)}",
            "url": url,
            "exception": "requests.exceptions.ConnectionError"
        }
    except requests.exceptions.HTTPError as e:
        return None, {
            "error": f"HTTP error: {e.response.status_code}",
            "url": url,
            "exception": "requests.exceptions.HTTPError"
        }
    except Exception as e:
        return None, {
            "error": f"Unexpected error: {str(e)}",
            "url": url,
            "exception": type(e).__name__
        }


def handle_scrape(slug, index):
    """
    Handle a scrape request.
    Returns response dict.
    """
    # Validate slug
    if slug not in VALID_SLUGS:
        return {
            "status": "error",
            "error": f"Invalid slug: {slug}",
            "details": {"valid_slugs": VALID_SLUGS}
        }

    # Fetch page
    html, error = fetch_page(slug)
    if error:
        return {
            "status": "error",
            "error": error["error"],
            "details": error
        }

    # Parse story
    story, parse_error = get_story_at_index(html, index)
    if parse_error:
        return {
            "status": "error",
            "error": parse_error,
            "details": {
                "url": f"{HN_BASE_URL}{slug}",
                "index": index
            }
        }

    return {
        "status": "ok",
        "story": story,
        "source": {
            "url": f"{HN_BASE_URL}{slug}",
            "index": index
        }
    }


def handle_request(data):
    """Process a JSON request and return a response dict."""
    try:
        request = json.loads(data)
    except json.JSONDecodeError as e:
        return {"status": "error", "error": f"Invalid JSON: {e}"}

    action = request.get("action", "")

    if action == "scrape":
        slug = request.get("slug", "/active")
        index = request.get("index", 0)

        # Normalize slug
        if slug and not slug.startswith("/"):
            slug = f"/{slug}"

        try:
            index = int(index)
        except (ValueError, TypeError):
            return {"status": "error", "error": f"Invalid index: {index}"}

        return handle_scrape(slug, index)

    elif action == "ping":
        return {"status": "ok", "result": "pong"}

    elif action == "info":
        return {
            "status": "ok",
            "result": {
                "service": "hacker-news-scraper",
                "version": "1.0",
                "valid_slugs": VALID_SLUGS,
                "nsm_available": is_nsm_available()
            }
        }

    elif action == "attest":
        # Get attestation document from NSM
        nonce = request.get("nonce")
        user_data = request.get("user_data")

        log(f"Attestation request (nonce={nonce is not None})")

        result = get_attestation_document(
            nonce=nonce,
            user_data=user_data
        )

        if result["error"]:
            return {
                "status": "error",
                "error": result["error"]
            }
        else:
            return {
                "status": "ok",
                "attestation_document": result["document"],
                "nonce_included": nonce is not None
            }

    else:
        return {"status": "error", "error": f"Unknown action: {action}"}


def main():
    # Force unbuffered output
    sys.stdout.flush()
    sys.stderr.flush()

    log("Enclave scraper server starting...")
    log(f"Listening on vsock port {VSOCK_PORT}")
    log("This is a long-running server - will process unlimited requests")

    # Create vsock socket
    sock = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    # Bind to any CID on our port
    sock.bind((socket.VMADDR_CID_ANY, VSOCK_PORT))
    sock.listen(5)

    log("Server ready, waiting for connections...")

    request_count = 0

    while True:
        try:
            conn, (remote_cid, remote_port) = sock.accept()
            request_count += 1
            log(f"[#{request_count}] Connection from CID {remote_cid}")

            # Receive data
            data = b""
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
                # Try to parse JSON - if successful, we have complete message
                try:
                    json.loads(data.decode())
                    break
                except:
                    continue

            if data:
                log(f"[#{request_count}] Request: {data.decode()[:100]}...")

                # Process request
                response = handle_request(data.decode())

                # Send response
                response_json = json.dumps(response)
                log(f"[#{request_count}] Response status: {response.get('status')}")
                conn.sendall(response_json.encode())

            conn.close()

        except Exception as e:
            log(f"Error handling request: {e}")
            try:
                conn.close()
            except:
                pass
            continue


if __name__ == "__main__":
    main()
