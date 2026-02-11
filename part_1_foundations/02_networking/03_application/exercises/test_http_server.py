"""
Tests for http_server.py — HTTP/1.1 Server exercise.

These tests verify HTTP request parsing, response building, routing,
and server functionality (concurrent connections, keep-alive).

The tests are structured in layers:
  1. Unit tests for parsing and response building (no sockets)
  2. Router tests (no sockets)
  3. Integration tests with a real TCP server

Run:
    pytest test_http_server.py -v
"""

from __future__ import annotations

import socket
import threading
import time

import pytest

from http_server import (
    HTTPRequest,
    HTTPResponse,
    HTTPServer,
    Router,
    build_response,
    parse_request,
)


# ===========================================================================
# Helper Functions
# ===========================================================================


def _send_raw_request(host: str, port: int, raw: bytes, timeout: float = 2.0) -> bytes:
    """Send raw bytes to a server and return the response."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect((host, port))
        s.sendall(raw)
        chunks = []
        try:
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                chunks.append(chunk)
        except socket.timeout:
            pass
        return b"".join(chunks)


def _send_http_request(
    host: str,
    port: int,
    method: str = "GET",
    path: str = "/",
    headers: dict[str, str] | None = None,
    body: bytes = b"",
    keep_alive: bool = False,
    timeout: float = 2.0,
) -> bytes:
    """Send a well-formed HTTP request and return the raw response."""
    hdrs = headers or {}
    hdrs.setdefault("Host", f"{host}:{port}")
    if body:
        hdrs["Content-Length"] = str(len(body))
    if not keep_alive:
        hdrs["Connection"] = "close"

    lines = [f"{method} {path} HTTP/1.1"]
    for name, value in hdrs.items():
        lines.append(f"{name}: {value}")
    raw = ("\r\n".join(lines) + "\r\n\r\n").encode() + body
    return _send_raw_request(host, port, raw, timeout=timeout)


def _parse_raw_response(raw: bytes) -> tuple[int, dict[str, str], bytes]:
    """Parse a raw HTTP response into status code, headers, and body."""
    header_end = raw.find(b"\r\n\r\n")
    if header_end == -1:
        raise ValueError("No header terminator found")

    header_section = raw[:header_end].decode()
    body = raw[header_end + 4:]

    lines = header_section.split("\r\n")
    status_line = lines[0]
    parts = status_line.split(" ", 2)
    status_code = int(parts[1])

    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ": " in line:
            name, value = line.split(": ", 1)
            headers[name.lower()] = value

    return status_code, headers, body


# ===========================================================================
# Request Parsing Tests
# ===========================================================================


class TestParseRequest:
    """Tests for HTTP request parsing."""

    def test_simple_get(self) -> None:
        raw = b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n"
        req = parse_request(raw)
        assert req.method == "GET"
        assert req.path == "/"
        assert req.version == "HTTP/1.1"
        assert req.headers.get("host") == "localhost"
        assert req.body == b""

    def test_get_with_path(self) -> None:
        raw = b"GET /api/users HTTP/1.1\r\nHost: localhost\r\n\r\n"
        req = parse_request(raw)
        assert req.path == "/api/users"

    def test_get_with_query_string(self) -> None:
        raw = b"GET /search?q=hello&page=1 HTTP/1.1\r\nHost: localhost\r\n\r\n"
        req = parse_request(raw)
        assert req.path == "/search"
        assert req.query_string == "q=hello&page=1"

    def test_post_with_body(self) -> None:
        body = b'{"name": "Alice"}'
        raw = (
            b"POST /api/users HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\n"
            b"\r\n"
            + body
        )
        req = parse_request(raw)
        assert req.method == "POST"
        assert req.path == "/api/users"
        assert req.body == body
        assert req.headers.get("content-type") == "application/json"

    def test_put_request(self) -> None:
        body = b'{"name": "Bob"}'
        raw = (
            b"PUT /api/users/123 HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\n"
            b"\r\n"
            + body
        )
        req = parse_request(raw)
        assert req.method == "PUT"
        assert req.path == "/api/users/123"
        assert req.body == body

    def test_delete_request(self) -> None:
        raw = b"DELETE /api/users/123 HTTP/1.1\r\nHost: localhost\r\n\r\n"
        req = parse_request(raw)
        assert req.method == "DELETE"
        assert req.path == "/api/users/123"

    def test_multiple_headers(self) -> None:
        raw = (
            b"GET / HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Accept: text/html\r\n"
            b"User-Agent: TestBot/1.0\r\n"
            b"Authorization: Bearer token123\r\n"
            b"\r\n"
        )
        req = parse_request(raw)
        assert req.headers.get("host") == "localhost"
        assert req.headers.get("accept") == "text/html"
        assert req.headers.get("user-agent") == "TestBot/1.0"
        assert req.headers.get("authorization") == "Bearer token123"

    def test_headers_case_insensitive(self) -> None:
        raw = b"GET / HTTP/1.1\r\nContent-Type: text/html\r\nCONTENT-LENGTH: 0\r\n\r\n"
        req = parse_request(raw)
        assert "content-type" in req.headers
        assert "content-length" in req.headers

    def test_empty_body_get(self) -> None:
        raw = b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n"
        req = parse_request(raw)
        assert req.body == b""

    def test_malformed_request_raises(self) -> None:
        with pytest.raises(ValueError):
            parse_request(b"NOT_HTTP")

    def test_path_without_query(self) -> None:
        raw = b"GET /about HTTP/1.1\r\nHost: localhost\r\n\r\n"
        req = parse_request(raw)
        assert req.path == "/about"
        assert req.query_string == ""


# ===========================================================================
# Response Building Tests
# ===========================================================================


class TestBuildResponse:
    """Tests for HTTP response serialization."""

    def test_simple_200(self) -> None:
        resp = HTTPResponse(
            status_code=200,
            reason="OK",
            body=b"Hello, World!",
        )
        raw = build_response(resp)
        assert raw.startswith(b"HTTP/1.1 200 OK\r\n")
        assert b"\r\n\r\nHello, World!" in raw

    def test_content_length_auto_added(self) -> None:
        resp = HTTPResponse(
            status_code=200,
            reason="OK",
            body=b"Hello",
        )
        raw = build_response(resp)
        assert b"Content-Length: 5\r\n" in raw

    def test_content_length_not_overwritten(self) -> None:
        resp = HTTPResponse(
            status_code=200,
            reason="OK",
            headers={"Content-Length": "5"},
            body=b"Hello",
        )
        raw = build_response(resp)
        # Should have exactly one Content-Length header
        assert raw.count(b"Content-Length") == 1

    def test_404_response(self) -> None:
        resp = HTTPResponse(
            status_code=404,
            reason="Not Found",
            body=b"Page not found",
        )
        raw = build_response(resp)
        assert b"HTTP/1.1 404 Not Found\r\n" in raw

    def test_empty_body(self) -> None:
        resp = HTTPResponse(
            status_code=204,
            reason="No Content",
        )
        raw = build_response(resp)
        assert raw.endswith(b"\r\n\r\n")

    def test_custom_headers(self) -> None:
        resp = HTTPResponse(
            status_code=200,
            reason="OK",
            headers={"X-Custom": "value", "Content-Type": "application/json"},
            body=b'{"ok": true}',
        )
        raw = build_response(resp)
        assert b"X-Custom: value\r\n" in raw
        assert b"Content-Type: application/json\r\n" in raw

    def test_response_is_bytes(self) -> None:
        resp = HTTPResponse(status_code=200, reason="OK", body=b"test")
        raw = build_response(resp)
        assert isinstance(raw, bytes)


# ===========================================================================
# Router Tests
# ===========================================================================


class TestRouter:
    """Tests for request routing."""

    def test_get_route(self) -> None:
        router = Router()
        router.add_route("GET", "/", lambda req: HTTPResponse(body=b"Home"))
        request = HTTPRequest(method="GET", path="/")
        response = router.handle(request)
        assert response.status_code == 200
        assert response.body == b"Home"

    def test_post_route(self) -> None:
        router = Router()
        router.add_route(
            "POST",
            "/api/users",
            lambda req: HTTPResponse(status_code=201, reason="Created", body=b"Created"),
        )
        request = HTTPRequest(method="POST", path="/api/users")
        response = router.handle(request)
        assert response.status_code == 201

    def test_404_for_unknown_path(self) -> None:
        router = Router()
        router.add_route("GET", "/", lambda req: HTTPResponse(body=b"Home"))
        request = HTTPRequest(method="GET", path="/unknown")
        response = router.handle(request)
        assert response.status_code == 404

    def test_405_for_wrong_method(self) -> None:
        router = Router()
        router.add_route("GET", "/api/users", lambda req: HTTPResponse(body=b"Users"))
        request = HTTPRequest(method="DELETE", path="/api/users")
        response = router.handle(request)
        assert response.status_code == 405

    def test_multiple_methods_same_path(self) -> None:
        router = Router()
        router.add_route("GET", "/api/users", lambda req: HTTPResponse(body=b"List"))
        router.add_route("POST", "/api/users", lambda req: HTTPResponse(body=b"Create"))

        get_resp = router.handle(HTTPRequest(method="GET", path="/api/users"))
        post_resp = router.handle(HTTPRequest(method="POST", path="/api/users"))

        assert get_resp.body == b"List"
        assert post_resp.body == b"Create"

    def test_handler_receives_request(self) -> None:
        received: list[HTTPRequest] = []

        def handler(req: HTTPRequest) -> HTTPResponse:
            received.append(req)
            return HTTPResponse(body=b"OK")

        router = Router()
        router.add_route("POST", "/echo", handler)
        request = HTTPRequest(
            method="POST",
            path="/echo",
            body=b"test body",
            headers={"content-type": "text/plain"},
        )
        router.handle(request)

        assert len(received) == 1
        assert received[0].body == b"test body"

    def test_multiple_paths(self) -> None:
        router = Router()
        router.add_route("GET", "/a", lambda req: HTTPResponse(body=b"A"))
        router.add_route("GET", "/b", lambda req: HTTPResponse(body=b"B"))
        router.add_route("GET", "/c", lambda req: HTTPResponse(body=b"C"))

        assert router.handle(HTTPRequest(method="GET", path="/a")).body == b"A"
        assert router.handle(HTTPRequest(method="GET", path="/b")).body == b"B"
        assert router.handle(HTTPRequest(method="GET", path="/c")).body == b"C"


# ===========================================================================
# Integration Tests (actual TCP server)
# ===========================================================================


@pytest.fixture()
def server():
    """Create and start an HTTP server, yield it, then stop."""
    router = Router()
    router.add_route(
        "GET",
        "/",
        lambda req: HTTPResponse(body=b"Hello, World!"),
    )
    router.add_route(
        "GET",
        "/json",
        lambda req: HTTPResponse(
            headers={"Content-Type": "application/json"},
            body=b'{"message": "hello"}',
        ),
    )
    router.add_route(
        "POST",
        "/echo",
        lambda req: HTTPResponse(body=req.body),
    )
    router.add_route(
        "GET",
        "/headers",
        lambda req: HTTPResponse(
            body=req.headers.get("x-test-header", "missing").encode(),
        ),
    )
    router.add_route(
        "DELETE",
        "/api/items/1",
        lambda req: HTTPResponse(status_code=204, reason="No Content"),
    )

    srv = HTTPServer(host="127.0.0.1", port=0, router=router, keep_alive_timeout=1.0)
    srv.start()
    time.sleep(0.1)  # Allow server to bind
    yield srv
    srv.stop()


class TestHTTPServerIntegration:
    """Integration tests using a real TCP connection."""

    def test_simple_get(self, server: HTTPServer) -> None:
        raw = _send_http_request("127.0.0.1", server.port, "GET", "/")
        status, headers, body = _parse_raw_response(raw)
        assert status == 200
        assert body == b"Hello, World!"

    def test_json_response(self, server: HTTPServer) -> None:
        raw = _send_http_request("127.0.0.1", server.port, "GET", "/json")
        status, headers, body = _parse_raw_response(raw)
        assert status == 200
        assert headers.get("content-type") == "application/json"
        assert body == b'{"message": "hello"}'

    def test_post_echo(self, server: HTTPServer) -> None:
        body_data = b"Echo this back"
        raw = _send_http_request(
            "127.0.0.1",
            server.port,
            "POST",
            "/echo",
            headers={"Content-Type": "text/plain"},
            body=body_data,
        )
        status, headers, body = _parse_raw_response(raw)
        assert status == 200
        assert body == body_data

    def test_404_for_unknown_path(self, server: HTTPServer) -> None:
        raw = _send_http_request("127.0.0.1", server.port, "GET", "/nonexistent")
        status, headers, body = _parse_raw_response(raw)
        assert status == 404

    def test_custom_header_forwarded(self, server: HTTPServer) -> None:
        raw = _send_http_request(
            "127.0.0.1",
            server.port,
            "GET",
            "/headers",
            headers={"X-Test-Header": "my-value"},
        )
        status, headers, body = _parse_raw_response(raw)
        assert status == 200
        assert body == b"my-value"

    def test_delete_returns_204(self, server: HTTPServer) -> None:
        raw = _send_http_request("127.0.0.1", server.port, "DELETE", "/api/items/1")
        status, headers, body = _parse_raw_response(raw)
        assert status == 204

    def test_concurrent_requests(self, server: HTTPServer) -> None:
        """Multiple clients should be handled concurrently."""
        results: list[bytes] = [b""] * 5
        errors: list[Exception | None] = [None] * 5

        def make_request(idx: int) -> None:
            try:
                results[idx] = _send_http_request(
                    "127.0.0.1", server.port, "GET", "/"
                )
            except Exception as e:
                errors[idx] = e

        threads = [threading.Thread(target=make_request, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)

        for i, err in enumerate(errors):
            assert err is None, f"Request {i} failed: {err}"

        for i, raw in enumerate(results):
            status, _, body = _parse_raw_response(raw)
            assert status == 200
            assert body == b"Hello, World!"

    def test_content_length_in_response(self, server: HTTPServer) -> None:
        raw = _send_http_request("127.0.0.1", server.port, "GET", "/")
        status, headers, body = _parse_raw_response(raw)
        assert "content-length" in headers
        assert int(headers["content-length"]) == len(body)
