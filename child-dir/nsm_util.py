#!/usr/bin/env python3
"""
NSM (Nitro Secure Module) utility for attestation.
This module runs inside the Nitro Enclave and interfaces with /dev/nsm.

Direct ioctl implementation to avoid library compatibility issues.
"""

import base64
import ctypes
import fcntl
import os
from datetime import datetime

# Try to import cbor2 for encoding requests
try:
    import cbor2
    CBOR_AVAILABLE = True
except ImportError:
    CBOR_AVAILABLE = False

# NSM device path
NSM_DEV_FILE = "/dev/nsm"

# ioctl command for NSM (from linux/uapi/linux/nsm.h)
# NSM_MAGIC = 0x0A
# struct nsm_iovec { __u64 addr; __u64 len; }  -- 16 bytes
# struct nsm_raw { nsm_iovec request; nsm_iovec response; }  -- 32 bytes
# NSM_IOCTL_RAW = _IOWR(NSM_MAGIC, 0x0, struct nsm_raw)
# For x86_64: _IOWR = direction(3) << 30 | size << 16 | type << 8 | nr
# direction: 3 = read+write, size = 32 (0x20), type = 0x0A, nr = 0
NSM_IOCTL_RAW = 0xC0200A00  # _IOWR(0x0A, 0, 32)


class NsmIovec(ctypes.Structure):
    """NSM iovec structure - matches struct nsm_iovec."""
    _fields_ = [
        ("addr", ctypes.c_uint64),   # Virtual address of target buffer
        ("len", ctypes.c_uint64),    # Length of target buffer
    ]


class NsmRaw(ctypes.Structure):
    """NSM raw message structure - matches struct nsm_raw."""
    _fields_ = [
        ("request", NsmIovec),   # Request from user
        ("response", NsmIovec),  # Response to user
    ]


def log(msg):
    """Print timestamped log message with flush for immediate output."""
    timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[{timestamp}] [NSM] {msg}", flush=True)


def is_nsm_available():
    """Check if NSM is available (running inside enclave)."""
    return os.path.exists(NSM_DEV_FILE) and CBOR_AVAILABLE


def _nsm_request(request_data):
    """
    Send a request to /dev/nsm and return the response.

    Args:
        request_data: CBOR-encoded request bytes

    Returns:
        CBOR-decoded response dict or raises exception
    """
    # Allocate request buffer
    request_buf = ctypes.create_string_buffer(request_data)

    # Allocate response buffer (NSM_RESPONSE_MAX_SIZE = 0x3000 = 12288)
    response_size = 0x3000
    response_buf = ctypes.create_string_buffer(response_size)

    # Create NSM raw message structure
    msg = NsmRaw()
    msg.request.addr = ctypes.addressof(request_buf)
    msg.request.len = len(request_data)
    msg.response.addr = ctypes.addressof(response_buf)
    msg.response.len = response_size

    # Open device and send ioctl
    fd = os.open(NSM_DEV_FILE, os.O_RDWR)
    try:
        fcntl.ioctl(fd, NSM_IOCTL_RAW, msg)
    finally:
        os.close(fd)

    # Extract response (msg.response.len now contains actual response size)
    actual_response_size = msg.response.len
    response_bytes = response_buf.raw[:actual_response_size]

    # Decode CBOR response
    return cbor2.loads(response_bytes)


def get_attestation_document(nonce=None, user_data=None, public_key=None):
    """
    Get attestation document from NSM.

    Args:
        nonce: Optional bytes - client-provided nonce for freshness
        user_data: Optional bytes - up to 512 bytes of user data to include
        public_key: Optional bytes - DER-encoded public key for key exchange

    Returns:
        dict with:
            - document: base64-encoded attestation document
            - error: None on success, error message on failure
    """
    if not CBOR_AVAILABLE:
        return {
            "document": None,
            "error": "cbor2 library not available"
        }

    if not os.path.exists(NSM_DEV_FILE):
        return {
            "document": None,
            "error": f"{NSM_DEV_FILE} not found - not running in Nitro Enclave"
        }

    try:
        log("Preparing attestation request...")

        # Build request parameters - must match Rust struct field names exactly
        # Rust struct: Attestation { user_data: Option<ByteBuf>, nonce: Option<ByteBuf>, public_key: Option<ByteBuf> }
        # serde_cbor serializes as: {"Attestation": {"user_data": null, "nonce": bytes, "public_key": null}}
        params = {
            'user_data': None,
            'nonce': None,
            'public_key': None,
        }
        if nonce is not None:
            if isinstance(nonce, str):
                nonce = nonce.encode('utf-8')
            params['nonce'] = nonce
        if user_data is not None:
            if isinstance(user_data, str):
                user_data = user_data.encode('utf-8')
            params['user_data'] = user_data
        if public_key is not None:
            params['public_key'] = public_key

        # Build CBOR request - always use map format to match Rust serde_cbor enum serialization
        request = {'Attestation': params}

        request_bytes = cbor2.dumps(request)
        log(f"Sending attestation request ({len(request_bytes)} bytes)")

        # Send request to NSM
        response = _nsm_request(request_bytes)
        log(f"Got response: {type(response)}")

        # Parse response
        if isinstance(response, dict):
            if 'Attestation' in response:
                att_response = response['Attestation']
                if 'document' in att_response:
                    doc_bytes = att_response['document']
                    doc_b64 = base64.b64encode(doc_bytes).decode('utf-8')
                    log(f"Got attestation document ({len(doc_bytes)} bytes)")
                    return {
                        "document": doc_b64,
                        "error": None
                    }
            elif 'Error' in response:
                return {
                    "document": None,
                    "error": f"NSM error: {response['Error']}"
                }

        return {
            "document": None,
            "error": f"Unexpected NSM response format: {response}"
        }

    except FileNotFoundError:
        return {
            "document": None,
            "error": f"{NSM_DEV_FILE} not found - not running in Nitro Enclave"
        }
    except PermissionError:
        return {
            "document": None,
            "error": f"Permission denied accessing {NSM_DEV_FILE}"
        }
    except Exception as e:
        log(f"NSM error: {type(e).__name__}: {e}")
        return {
            "document": None,
            "error": f"NSM error: {type(e).__name__}: {str(e)}"
        }


def get_random(num_bytes):
    """
    Get random bytes from NSM.

    Args:
        num_bytes: Number of random bytes to generate

    Returns:
        dict with:
            - random: base64-encoded random bytes
            - error: None on success, error message on failure
    """
    if not CBOR_AVAILABLE:
        return {
            "random": None,
            "error": "cbor2 library not available"
        }

    if not os.path.exists(NSM_DEV_FILE):
        return {
            "random": None,
            "error": f"{NSM_DEV_FILE} not found"
        }

    try:
        request = 'GetRandom'
        request_bytes = cbor2.dumps(request)

        response = _nsm_request(request_bytes)

        if isinstance(response, dict) and 'GetRandom' in response:
            random_bytes = response['GetRandom'].get('random', b'')
            # Truncate to requested size
            random_bytes = random_bytes[:num_bytes]
            random_b64 = base64.b64encode(random_bytes).decode('utf-8')
            return {
                "random": random_b64,
                "error": None
            }

        return {
            "random": None,
            "error": f"Unexpected NSM response: {response}"
        }

    except Exception as e:
        return {
            "random": None,
            "error": f"NSM error: {str(e)}"
        }


if __name__ == "__main__":
    # Test NSM availability
    print(f"NSM available: {is_nsm_available()}")
    print(f"CBOR available: {CBOR_AVAILABLE}")
    print(f"/dev/nsm exists: {os.path.exists(NSM_DEV_FILE)}")

    if is_nsm_available():
        # Try to get attestation
        result = get_attestation_document(nonce=b"test-nonce")
        if result["error"]:
            print(f"Error: {result['error']}")
        else:
            print(f"Attestation document: {result['document'][:100]}...")
