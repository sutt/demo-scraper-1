"""
Custom HTTP adapter for requests library that routes through vsock-proxy.

The vsock-proxy runs on the parent instance and forwards traffic to external hosts.
From the enclave's perspective, we connect to the parent (CID 3) on the proxy port,
and the proxy handles the actual TCP connection to the target.
"""

import socket
import ssl
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool
from urllib3.poolmanager import PoolManager
from requests.adapters import HTTPAdapter

# Parent instance CID (always 3)
PARENT_CID = 3
# Vsock port where proxy listens
VSOCK_PROXY_PORT = 8001


class VsockHTTPSConnection(HTTPSConnection):
    """
    HTTPS connection that routes through vsock-proxy.
    """

    def __init__(self, host, port=443, **kwargs):
        self._real_host = host
        self._real_port = port or 443
        # Don't pass host/port to parent - we'll override connect()
        super().__init__(host, port, **kwargs)

    def connect(self):
        """
        Connect to vsock-proxy instead of directly to host.
        The proxy will forward our request to the actual destination.
        """
        # Create vsock connection to parent's proxy
        sock = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
        sock.connect((PARENT_CID, VSOCK_PROXY_PORT))

        # Wrap with SSL - the proxy forwards raw TCP, so we do TLS here
        context = ssl.create_default_context()
        self.sock = context.wrap_socket(sock, server_hostname=self._real_host)


class VsockHTTPSConnectionPool(HTTPSConnectionPool):
    """
    Connection pool using VsockHTTPSConnection.
    """
    ConnectionCls = VsockHTTPSConnection


class VsockPoolManager(PoolManager):
    """
    Pool manager that uses vsock connections.
    """

    def _new_pool(self, scheme, host, port, request_context=None):
        if scheme == 'https':
            return VsockHTTPSConnectionPool(host, port)
        raise ValueError(f"Unsupported scheme: {scheme}")


class VsockAdapter(HTTPAdapter):
    """
    Requests adapter that routes HTTPS through vsock-proxy.

    Usage:
        session = requests.Session()
        session.mount('https://', VsockAdapter())
        response = session.get('https://example.com')
    """

    def init_poolmanager(self, connections, maxsize, block=False, **kwargs):
        self.poolmanager = VsockPoolManager(
            num_pools=connections,
            maxsize=maxsize,
            block=block
        )
