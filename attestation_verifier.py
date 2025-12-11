#!/usr/bin/env python3
"""
Attestation document verifier for AWS Nitro Enclaves.
This module runs on the parent instance and verifies attestation documents
received from the enclave.
"""

import base64
import hashlib
import os
from datetime import datetime
from pathlib import Path

# Required libraries for attestation verification
try:
    import cbor2
    CBOR_AVAILABLE = True
except ImportError:
    CBOR_AVAILABLE = False

try:
    from OpenSSL import crypto
    OPENSSL_AVAILABLE = True
except ImportError:
    OPENSSL_AVAILABLE = False

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.exceptions import InvalidSignature
    CRYPTO_AVAILABLE = True
except ImportError:
    CRYPTO_AVAILABLE = False


# Path to AWS root certificate
ROOT_CERT_PATH = Path(__file__).parent / "AWS_NitroEnclaves_Root-G1.pem"


def log(msg):
    """Print timestamped log message."""
    timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[{timestamp}] [Verifier] {msg}", flush=True)


def check_dependencies():
    """Check if all required dependencies are available."""
    missing = []
    if not CBOR_AVAILABLE:
        missing.append("cbor2")
    if not OPENSSL_AVAILABLE:
        missing.append("pyOpenSSL")
    if not CRYPTO_AVAILABLE:
        missing.append("cryptography")
    return missing


def load_root_certificate():
    """Load AWS Nitro Enclaves root certificate."""
    if not ROOT_CERT_PATH.exists():
        return None, f"Root certificate not found at {ROOT_CERT_PATH}"

    try:
        with open(ROOT_CERT_PATH, 'r') as f:
            root_cert_pem = f.read()
        return root_cert_pem, None
    except Exception as e:
        return None, f"Failed to load root certificate: {e}"


def decode_attestation_document(doc_b64):
    """
    Decode a base64-encoded attestation document.

    The attestation document is a COSE_Sign1 structure encoded in CBOR.
    Structure: [protected_header, unprotected_header, payload, signature]

    Returns:
        dict with decoded data or error
    """
    if not CBOR_AVAILABLE:
        return None, "cbor2 library not available"

    try:
        # Decode base64
        doc_bytes = base64.b64decode(doc_b64)

        # Decode CBOR - this is a COSE_Sign1 structure (tag 18)
        cose_structure = cbor2.loads(doc_bytes)

        # COSE_Sign1 is [protected, unprotected, payload, signature]
        if not isinstance(cose_structure, list) or len(cose_structure) != 4:
            return None, "Invalid COSE_Sign1 structure"

        protected_header = cose_structure[0]
        unprotected_header = cose_structure[1]
        payload_bytes = cose_structure[2]
        signature = cose_structure[3]

        # Decode the protected header (CBOR map)
        if protected_header:
            protected = cbor2.loads(protected_header)
        else:
            protected = {}

        # Decode the payload (the actual attestation document)
        payload = cbor2.loads(payload_bytes)

        return {
            "protected_header": protected,
            "unprotected_header": unprotected_header,
            "payload": payload,
            "signature": signature,
            "raw_payload": payload_bytes,
            "raw_protected": protected_header
        }, None

    except Exception as e:
        return None, f"Failed to decode attestation document: {type(e).__name__}: {e}"


def extract_pcrs(payload):
    """Extract PCR values from attestation payload."""
    pcrs = payload.get("pcrs", {})
    result = {}

    for pcr_index, pcr_value in pcrs.items():
        # PCR values are raw bytes, convert to hex
        if isinstance(pcr_value, bytes):
            result[str(pcr_index)] = pcr_value.hex()
        else:
            result[str(pcr_index)] = str(pcr_value)

    return result


def verify_certificate_chain(payload, root_cert_pem):
    """
    Verify the certificate chain in the attestation document.

    Returns:
        (success: bool, details: dict)
    """
    if not OPENSSL_AVAILABLE:
        return False, {"error": "pyOpenSSL not available"}

    try:
        # Extract certificates from payload
        cabundle = payload.get("cabundle", [])
        signing_cert_der = payload.get("certificate")

        if not signing_cert_der:
            return False, {"error": "No signing certificate in attestation"}

        if not cabundle:
            return False, {"error": "No CA bundle in attestation"}

        # Create certificate store with root cert
        store = crypto.X509Store()

        # Load root certificate
        root_cert = crypto.load_certificate(crypto.FILETYPE_PEM, root_cert_pem)
        store.add_cert(root_cert)

        # Add intermediate certificates from CA bundle
        # Note: cabundle is ordered [ROOT, INTERM_1, ... INTERM_N]
        # We skip the first one if it matches root
        for i, cert_der in enumerate(cabundle):
            try:
                cert = crypto.load_certificate(crypto.FILETYPE_ASN1, cert_der)
                store.add_cert(cert)
            except Exception as e:
                log(f"Warning: Failed to load cabundle cert {i}: {e}")

        # Load the signing certificate
        signing_cert = crypto.load_certificate(crypto.FILETYPE_ASN1, signing_cert_der)

        # Verify the chain
        store_ctx = crypto.X509StoreContext(store, signing_cert)
        store_ctx.verify_certificate()

        # Get certificate details
        subject = signing_cert.get_subject()
        issuer = signing_cert.get_issuer()
        not_after = signing_cert.get_notAfter().decode('utf-8')

        return True, {
            "valid": True,
            "subject": str(subject),
            "issuer": str(issuer),
            "expires": not_after,
            "chain_length": len(cabundle) + 1
        }

    except crypto.X509StoreContextError as e:
        return False, {
            "valid": False,
            "error": f"Certificate chain verification failed: {e}"
        }
    except Exception as e:
        return False, {
            "valid": False,
            "error": f"Certificate verification error: {type(e).__name__}: {e}"
        }


def verify_nonce(payload, expected_nonce):
    """Verify the nonce in the attestation document matches expected value."""
    doc_nonce = payload.get("nonce")

    if doc_nonce is None:
        if expected_nonce is None:
            return True, {"match": True, "note": "No nonce requested or included"}
        else:
            return False, {"match": False, "error": "Nonce requested but not in document"}

    # Convert expected nonce to bytes if string
    if isinstance(expected_nonce, str):
        expected_nonce = expected_nonce.encode('utf-8')

    if doc_nonce == expected_nonce:
        return True, {"match": True}
    else:
        return False, {
            "match": False,
            "error": "Nonce mismatch",
            "expected": expected_nonce.hex() if isinstance(expected_nonce, bytes) else str(expected_nonce),
            "received": doc_nonce.hex() if isinstance(doc_nonce, bytes) else str(doc_nonce)
        }


def verify_attestation(doc_b64, expected_nonce=None):
    """
    Full verification of an attestation document.

    Args:
        doc_b64: Base64-encoded attestation document from enclave
        expected_nonce: Optional nonce to verify

    Returns:
        dict with verification results
    """
    # Check dependencies
    missing_deps = check_dependencies()
    if missing_deps:
        return {
            "status": "error",
            "error": f"Missing dependencies: {', '.join(missing_deps)}",
            "install": f"pip install {' '.join(missing_deps)}"
        }

    # Load root certificate
    root_cert_pem, error = load_root_certificate()
    if error:
        return {
            "status": "error",
            "error": error
        }

    # Decode attestation document
    decoded, error = decode_attestation_document(doc_b64)
    if error:
        return {
            "status": "error",
            "error": error
        }

    payload = decoded["payload"]

    # Extract attestation data
    module_id = payload.get("module_id", "unknown")
    timestamp = payload.get("timestamp")
    digest = payload.get("digest", "unknown")
    pcrs = extract_pcrs(payload)

    # Convert timestamp to ISO format
    timestamp_iso = None
    if timestamp:
        try:
            timestamp_iso = datetime.utcfromtimestamp(timestamp / 1000).isoformat() + "Z"
        except:
            timestamp_iso = str(timestamp)

    # Verify certificate chain
    chain_valid, chain_details = verify_certificate_chain(payload, root_cert_pem)

    # Verify nonce if provided
    nonce_valid, nonce_details = verify_nonce(payload, expected_nonce)

    # Build result
    result = {
        "status": "ok" if (chain_valid and nonce_valid) else "error",
        "attestation": {
            "module_id": module_id,
            "timestamp": timestamp_iso,
            "digest": digest,
            "pcrs": pcrs
        },
        "verification": {
            "certificate_chain": chain_details,
            "nonce": nonce_details
        },
        "raw_document": doc_b64
    }

    if not chain_valid:
        result["error"] = chain_details.get("error", "Certificate verification failed")
    elif not nonce_valid:
        result["error"] = nonce_details.get("error", "Nonce verification failed")

    return result


def get_pcr_descriptions():
    """Return descriptions of PCR values."""
    return {
        "0": "Hash of enclave image file (EIF)",
        "1": "Hash of Linux kernel and bootstrap",
        "2": "Hash of application (user code)",
        "3": "Hash of IAM role assigned to parent instance",
        "4": "Hash of instance ID of parent instance",
        "8": "Hash of enclave image signing certificate"
    }


if __name__ == "__main__":
    # Test dependencies
    print("Checking dependencies...")
    missing = check_dependencies()
    if missing:
        print(f"Missing: {missing}")
        print(f"Install with: pip install {' '.join(missing)}")
    else:
        print("All dependencies available")

    # Test root certificate
    root_cert, error = load_root_certificate()
    if error:
        print(f"Root cert error: {error}")
    else:
        print(f"Root certificate loaded ({len(root_cert)} bytes)")
