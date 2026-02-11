"""
HTTP Server — Build a simple HTTP/1.1 server from TCP sockets.

Implement a basic HTTP/1.1 server that handles:
  1. Request parsing: parse the request line, headers, and body from raw bytes
  2. Request routing: map URL paths to handler functions
  3. Response building: construct valid HTTP responses with status, headers, body
  4. Concurrent connections: handle multiple clients simultaneously
  5. Keep-alive: reuse connections for multiple requests (HTTP/1.1 default)

System design connection:
    This is what Nginx does, orders of magnitude faster and with decades of
    optimization. Building an HTTP server from scratch gives you deep
    understanding of how request parsing, connection management, and
    keep-alive interact. When debugging production HTTP issues — "Why is
    Nginx returning 502?", "Why are connections timing out?", "Why doesn't
    keep-alive work through my proxy?" — you'll understand exactly what's
    happening at the protocol level.

Run tests:
    pytest test_http_server.py -v
"""

from __future__ import annotations

import socket
import threading
from dataclasses import dataclass, field
from typing import Callable


# ---------------------------------------------------------------------------
# HTTP Data Structures
# ---------------------------------------------------------------------------


@dataclass
class HTTPRequest:
    """A parsed HTTP request.

    Attributes:
        method: HTTP method (GET, POST, PUT, DELETE, etc.).
        path: Request path (e.g., "/api/users").
        version: HTTP version string (e.g., "HTTP/1.1").
        headers: Dictionary of header name → value (names are case-insensitive,
            stored lowercase).
        body: Request body as bytes (empty for GET/HEAD/DELETE).
        query_string: Query string portion of the URL (after '?'), or empty string.
    """

    method: str = ""
    path: str = ""
    version: str = "HTTP/1.1"
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    query_string: str = ""


@dataclass
class HTTPResponse:
    """An HTTP response to be sent to the client.

    Attributes:
        status_code: HTTP status code (e.g., 200, 404, 500).
        reason: HTTP reason phrase (e.g., "OK", "Not Found").
        headers: Dictionary of response header name → value.
        body: Response body as bytes.
    """

    status_code: int = 200
    reason: str = "OK"
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""


# Type alias for route handler functions
RouteHandler = Callable[[HTTPRequest], HTTPResponse]

# Standard HTTP reason phrases
STATUS_REASONS: dict[int, str] = {
    200: "OK",
    201: "Created",
    204: "No Content",
    301: "Moved Permanently",
    304: "Not Modified",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
}


# ---------------------------------------------------------------------------
# HTTP Parsing
# ---------------------------------------------------------------------------


def parse_request(raw: bytes) -> HTTPRequest:
    """Parse raw bytes into an HTTPRequest.

    Parses the request line, headers, and body from a complete HTTP request.

    The HTTP/1.1 request format:
        METHOD /path?query HTTP/1.1\\r\\n
        Header-Name: header-value\\r\\n
        Header-Name: header-value\\r\\n
        \\r\\n
        [body bytes, length determined by Content-Length header]

    Args:
        raw: Raw bytes containing a complete HTTP request (headers at minimum).

    Returns:
        An HTTPRequest with all fields populated.

    Raises:
        ValueError: If the request is malformed (no request line, invalid format).

    HINT: Split on b'\\r\\n\\r\\n' to separate headers from body.
    The first line is the request line: split by spaces to get method, path, version.
    Parse the path to separate the URL path from the query string (split on '?').
    Each subsequent header line is 'Name: Value' — store names in lowercase
    for case-insensitive lookup.
    The body length is determined by the Content-Length header.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def build_response(response: HTTPResponse) -> bytes:
    """Serialize an HTTPResponse to raw bytes for sending over TCP.

    The HTTP/1.1 response format:
        HTTP/1.1 <status_code> <reason>\\r\\n
        Header-Name: header-value\\r\\n
        \\r\\n
        [body bytes]

    Automatically adds Content-Length header if a body is present and
    the header is not already set.

    Args:
        response: The HTTPResponse to serialize.

    Returns:
        Raw bytes ready to send on a TCP socket.

    HINT: Build the status line, then headers (one per line, each ending
    with \\r\\n), then an empty line (\\r\\n), then the body.
    If body is non-empty and Content-Length is not set, add it.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


# ---------------------------------------------------------------------------
# HTTP Router
# ---------------------------------------------------------------------------


class Router:
    """Routes HTTP requests to handler functions based on method and path.

    Supports exact path matching with per-method handlers.
    Returns 404 if no matching route, 405 if route exists but method doesn't match.

    Example usage:
        router = Router()
        router.add_route("GET", "/", home_handler)
        router.add_route("POST", "/api/users", create_user_handler)
        response = router.handle(request)
    """

    def __init__(self) -> None:
        self._routes: dict[str, dict[str, RouteHandler]] = {}

    def add_route(self, method: str, path: str, handler: RouteHandler) -> None:
        """Register a handler for a specific HTTP method and path.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE, etc.).
            path: URL path to match (exact match, e.g., "/api/users").
            handler: Function that takes an HTTPRequest and returns HTTPResponse.

        HINT: Use a nested dict: path → {method → handler}.
        Store method in uppercase for case-insensitive matching.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def handle(self, request: HTTPRequest) -> HTTPResponse:
        """Route a request to the appropriate handler.

        Args:
            request: The parsed HTTP request to handle.

        Returns:
            HTTPResponse from the handler, or:
            - 404 if no route matches the path
            - 405 if the path exists but not for this method

        HINT: Look up request.path in routes. If not found, return 404.
        If found but method not registered, return 405 with an Allow header
        listing the supported methods.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


# ---------------------------------------------------------------------------
# HTTP Server
# ---------------------------------------------------------------------------


class HTTPServer:
    """A simple HTTP/1.1 server supporting concurrent connections and keep-alive.

    Binds to a port, accepts TCP connections, and dispatches requests to
    the router. Supports HTTP/1.1 keep-alive (persistent connections).

    Args:
        host: Bind address (default "127.0.0.1").
        port: Bind port (default 0 for OS-assigned port).
        router: Router instance for request dispatching.
        keep_alive_timeout: Seconds to wait for next request on keep-alive
            connection before closing (default 5.0).
        max_request_size: Maximum request size in bytes (default 1MB).
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        router: Router | None = None,
        keep_alive_timeout: float = 5.0,
        max_request_size: int = 1_048_576,
    ) -> None:
        self._host = host
        self._port = port
        self._router = router or Router()
        self._keep_alive_timeout = keep_alive_timeout
        self._max_request_size = max_request_size
        self._socket: socket.socket | None = None
        self._running = False
        self._thread: threading.Thread | None = None
        self._connections: list[threading.Thread] = []

    @property
    def port(self) -> int:
        """The actual port the server is listening on (useful when port=0)."""
        if self._socket is not None:
            return self._socket.getsockname()[1]
        return self._port

    @property
    def router(self) -> Router:
        return self._router

    def start(self) -> None:
        """Start the server in a background thread.

        Creates a TCP socket, binds to host:port, and starts listening.
        Accepts connections in a loop, spawning a new thread for each.

        HINT: Create a socket (socket.AF_INET, socket.SOCK_STREAM).
        Set SO_REUSEADDR. Bind and listen. Set a timeout on the socket
        so the accept loop can check self._running periodically.
        Start a thread that runs the accept loop.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def stop(self) -> None:
        """Stop the server and close all connections.

        Sets running to False, waits for the accept thread to finish,
        and closes the server socket.

        HINT: Set self._running = False. Join the accept thread.
        Close the server socket. Wait for connection threads to finish.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _accept_loop(self) -> None:
        """Accept incoming connections in a loop.

        For each accepted connection, spawn a thread to handle it.

        HINT: Loop while self._running. Call accept() (with timeout).
        On timeout, continue the loop (check _running). On accept,
        start a new thread calling _handle_connection.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _handle_connection(self, client_socket: socket.socket, addr: tuple) -> None:
        """Handle a single client connection (potentially multiple requests).

        Implements HTTP/1.1 keep-alive: after handling a request, check
        the Connection header. If "close", close the connection. If
        "keep-alive" (default for HTTP/1.1), wait for another request
        up to keep_alive_timeout seconds.

        Args:
            client_socket: The accepted TCP socket for this client.
            addr: Client address tuple (ip, port).

        HINT: Loop to handle multiple requests on the same connection.
        Read data from the socket (use recv with a buffer size like 4096).
        Parse the request with parse_request(). Route it with the router.
        Build the response with build_response() and send it.
        Check the Connection header to decide whether to keep the
        connection open. Set socket timeout for keep-alive waiting.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _read_request(self, client_socket: socket.socket) -> bytes | None:
        """Read a complete HTTP request from the socket.

        Reads until the header section is complete (\\r\\n\\r\\n found),
        then reads the body based on Content-Length.

        Args:
            client_socket: The TCP socket to read from.

        Returns:
            Raw request bytes, or None if the connection was closed.

        HINT: Read in a loop, accumulating bytes. Look for b'\\r\\n\\r\\n'
        to find the end of headers. Then parse Content-Length from the
        headers to determine how many more bytes to read for the body.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")
