"""Transport regressions using fake DNS/sockets; no network or API credentials."""

import importlib.util
import io
from pathlib import Path
import socket
import ssl
import unittest
from unittest.mock import patch
import urllib.request


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agnes_api.py"
SPEC = importlib.util.spec_from_file_location("agnes_network_api", SCRIPT)
api = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(api)


class FakeSocket:
    def __init__(self, owner, family):
        self.owner = owner
        self.family = family
        self.closed = False
        self.timeout = None

    def settimeout(self, timeout):
        self.timeout = timeout

    def setsockopt(self, *_args):
        pass

    def bind(self, address):
        self.source_address = address

    def connect(self, address):
        self.owner.connections.append((self.family, address))
        if address[0] in self.owner.failed_addresses:
            raise OSError("offline connection failure")

    def sendall(self, data):
        self.owner.sent.append(data)

    def makefile(self, *_args, **_kwargs):
        return io.BytesIO(self.owner.response)

    def close(self):
        self.closed = True


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.connections = []
        self.resolutions = []
        self.sent = []
        self.sockets = []
        self.tls = []
        self.failed_addresses = set()
        self.ipv4_addresses = ["192.0.2.10"]
        self.set_response(200, b'{"ok": true}')

        def resolve(host, port, family=0, type=0, proto=0, flags=0):
            self.resolutions.append((host, port, family))
            ipv4 = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))
                    for address in self.ipv4_addresses]
            if family == socket.AF_INET:
                return ipv4
            return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::10", port, 0, 0)), *ipv4]

        def new_socket(family=socket.AF_INET, *_args, **_kwargs):
            sock = FakeSocket(self, family)
            self.sockets.append(sock)
            return sock

        owner = self

        def wrap_socket(context, sock, *, server_hostname=None, **_kwargs):
            owner.tls.append((server_hostname, context.check_hostname, context.verify_mode))
            return sock

        patches = [
            patch.dict("os.environ", {"AGNES_FORCE_IPV4": "1", "NO_PROXY": "*", "no_proxy": "*"}),
            patch.object(api, "get_api_key", return_value="offline-test-key"),
            patch.object(urllib.request, "_opener", None),
            patch.object(socket, "getaddrinfo", side_effect=resolve),
            patch.object(socket, "socket", side_effect=new_socket),
            patch.object(ssl.SSLContext, "wrap_socket", new=wrap_socket),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def set_response(self, status, body):
        self.response = (
            f"HTTP/1.1 {status} Test\r\nContent-Length: {len(body)}\r\n"
            "Content-Type: application/json\r\nConnection: close\r\n\r\n"
        ).encode() + body

    def test_opt_in_uses_only_ipv4_for_both_request_functions(self):
        for request in (api.request_json, api.request_text):
            with self.subTest(request=request.__name__):
                self.connections.clear()
                self.resolutions.clear()
                result = request("POST", "/v1/test", {"prompt": "test"})
                self.assertTrue(result)
                self.assertEqual(self.connections, [(socket.AF_INET, ("192.0.2.10", 443))])
                self.assertTrue(self.resolutions)
                self.assertTrue(all(item[2] == socket.AF_INET for item in self.resolutions))

    def test_opt_in_keeps_original_tls_hostname_and_certificate_checks(self):
        api.request_json("POST", "/v1/test", {"prompt": "test"})
        self.assertEqual(self.tls, [("apihub.agnes-ai.com", True, ssl.CERT_REQUIRED)])
        wire = b"".join(self.sent)
        self.assertIn(b"POST /v1/test HTTP/1.1\r\n", wire)
        self.assertIn(b"Host: apihub.agnes-ai.com\r\n", wire)
        self.assertIn(b"Authorization: Bearer offline-test-key\r\n", wire)
        self.assertTrue(all(sock.timeout == 120 for sock in self.sockets))

    def test_without_exact_opt_in_retains_default_address_selection(self):
        for value in ("", "0", "true"):
            with self.subTest(value=value), patch.dict("os.environ", {"AGNES_FORCE_IPV4": value}):
                self.connections.clear()
                api.request_text("GET", "/v1/test")
                self.assertEqual(self.connections[0][0], socket.AF_INET6)

    def test_opt_in_preserves_http_error_status_and_body(self):
        self.set_response(403, b'{"error": "model access denied"}')
        for request in (api.request_json, api.request_text):
            with self.subTest(request=request.__name__):
                with self.assertRaises(SystemExit) as caught:
                    request("GET", "/v1/test")
                self.assertIn("HTTP 403", str(caught.exception))
                self.assertIn("model access denied", str(caught.exception))

    def test_opt_in_tries_next_ipv4_address_and_closes_failed_socket(self):
        self.ipv4_addresses = ["192.0.2.10", "192.0.2.11"]
        self.failed_addresses = {"192.0.2.10"}
        self.assertEqual(api.request_json("GET", "/v1/test"), {"ok": True})
        self.assertEqual(self.connections, [
            (socket.AF_INET, ("192.0.2.10", 443)),
            (socket.AF_INET, ("192.0.2.11", 443)),
        ])
        self.assertTrue(self.sockets[0].closed)

    def test_opt_in_connection_failures_remain_visible_without_sending_request(self):
        self.failed_addresses = {"192.0.2.10"}
        for request in (api.request_json, api.request_text):
            with self.subTest(request=request.__name__):
                with self.assertRaises(SystemExit) as caught:
                    request("POST", "/v1/test", {"prompt": "test"})
                self.assertIn("Request failed", str(caught.exception))
                self.assertIn("offline connection failure", str(caught.exception))
        self.assertEqual(self.sent, [])
        self.assertTrue(all(sock.closed for sock in self.sockets))

    def test_opt_in_does_not_replace_global_dns_or_connection_functions(self):
        resolver = socket.getaddrinfo
        connector = socket.create_connection
        api.request_json("GET", "/v1/test")
        self.assertIs(socket.getaddrinfo, resolver)
        self.assertIs(socket.create_connection, connector)


if __name__ == "__main__":
    unittest.main()
