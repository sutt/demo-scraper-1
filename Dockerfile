FROM python:3.11-alpine

# Install dependencies for scraper and attestation
# cbor2 is used for NSM ioctl communication
RUN pip install --no-cache-dir \
    requests \
    beautifulsoup4 \
    cbor2

WORKDIR /app

# Copy application files
COPY scraper.py .
COPY vsock_adapter.py .
COPY enclave_server.py .
COPY nsm_util.py .

# Run Python in unbuffered mode (-u) to ensure immediate output
# Use full paths for Nitro enclave compatibility (WORKDIR may not work as expected)
CMD ["/usr/local/bin/python3", "-u", "/app/enclave_server.py"]
