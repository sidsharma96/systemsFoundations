# What Happens When: You Type a URL and Press Enter

## The Question

"Walk me through everything that happens from the moment a user types `https://www.example.com/dashboard` into their browser's address bar and presses Enter, until the page is fully rendered on screen. Go as deep as you can at every layer."

## Why This Is Asked

This question is the ultimate systems literacy test. It spans seven distinct domains: browser internals, DNS, TCP/IP networking, cryptography (TLS), HTTP protocol evolution, server-side architecture, and browser rendering. A mid-level engineer names the layers ("DNS, then TCP, then HTTP"). A staff-level engineer explains the machinery inside each layer with specific protocols, data structures, system calls, timing, and failure modes.

Interviewers use this question to calibrate:
- **Depth**: Do you understand TLS 1.3's 0-RTT resumption and the replay attack trade-off, or just "it encrypts the connection"?
- **Breadth**: Can you move fluidly from kernel socket buffers to CSS layout algorithms?
- **Production awareness**: Do you know where CDN edge caches, connection pools, and HSTS preload lists fit in?
- **Precision**: Can you distinguish HTTP/2's TCP-level head-of-line blocking from HTTP/1.1's HTTP-level head-of-line blocking, and explain why that distinction motivated HTTP/3?

## How to Approach

1. **Trace chronologically, layer by layer** -- start at the browser and work down, then back up
2. **Name specific protocols, data structures, and system calls** at every step -- not "it connects," but "`connect()` syscall triggers the SYN packet with a random ISN"
3. **State what can go wrong** at each step -- failure modes reveal understanding
4. **Call out performance-relevant details** -- cache hits, connection reuse, 0-RTT
5. **Mention where production infrastructure intercepts** -- CDN, load balancer, reverse proxy
6. **Quantify where possible** -- "DNS TTLs of 60-3600s," "TLS 1.3 saves 1 RTT vs TLS 1.2"

---

## The Walkthrough

### Step 1: URL Parsing and HSTS Check

The browser's URL parser decomposes the input into its constituent parts per RFC 3986:

```
  https://www.example.com:443/dashboard?tab=overview#section-2
  \___/   \_______________/ \_/\_______/ \__________/ \_______/
  scheme       host        port  path     query       fragment
```

- **Scheme**: `https` -- determines the protocol (HTTP over TLS) and default port (443)
- **Host**: `www.example.com` -- will be resolved via DNS
- **Port**: omitted, so the browser uses the default for the scheme (443 for HTTPS, 80 for HTTP)
- **Path**: `/dashboard` -- sent in the HTTP request line
- **Fragment**: `#section-2` -- handled entirely client-side, never sent to the server

Before any network request is made, the browser checks the **HSTS (HTTP Strict Transport Security) preload list**. This is a hardcoded list compiled into the browser (Chrome ships with ~100,000 entries) containing domains that must always be accessed over HTTPS. If `example.com` is on the preload list, any `http://` request is upgraded to `https://` before a single byte hits the network.

If the domain is not on the preload list, the browser checks its local HSTS cache -- previous responses from this domain may have included a `Strict-Transport-Security` header (e.g., `max-age=31536000; includeSubDomains`), which the browser remembers.

The browser also checks if a service worker is registered for this origin. If so, the service worker's `fetch` event handler can intercept the request and serve a cached response without any network activity.

#### What can go wrong
- Malformed URL: browser shows an error or falls back to a search query
- HSTS preload list mismatch after domain transfer: new owner must serve HTTPS or users cannot connect
- Service worker with stale cache serves outdated content indefinitely

---

### Step 2: DNS Resolution

The browser must resolve `www.example.com` to an IP address. This traverses multiple cache layers before reaching the network.

**Cache hierarchy (checked in order):**

1. **Browser DNS cache** -- Chrome maintains its own in-memory DNS cache (viewable at `chrome://net-internals/#dns`). Typical cache size: ~1,000 entries. If the entry exists and the TTL has not expired, resolution completes in <1ms.
2. **OS DNS cache** -- On Linux, `systemd-resolved` or `nscd` (Name Service Cache Daemon) maintains a system-wide DNS cache. On macOS, `mDNSResponder` serves this role. On Windows, the DNS Client service caches results.
3. **`/etc/hosts` file** -- The OS checks this static file for hardcoded name-to-IP mappings. This is how `localhost` resolves to `127.0.0.1` and how developers override DNS for testing.
4. **Recursive resolver query** -- If no cache has the answer, the OS sends a DNS query to its configured recursive resolver (e.g., `8.8.8.8` for Google Public DNS, `1.1.1.1` for Cloudflare, or the ISP's resolver).

**Recursive resolution (when the resolver has no cache):**

The recursive resolver performs iterative queries through the DNS hierarchy:

```
Browser → Recursive Resolver → Root Nameserver (.): "Who handles .com?"
                              → TLD Nameserver (.com, Verisign): "Who handles example.com?"
                              → Authoritative Nameserver (example.com): "What is www.example.com?"
                              → Returns A record: 93.184.216.34
```

- **Root nameservers**: 13 logical root server clusters (A through M), operated by organizations like ICANN, Verisign, NASA, and the US Army. Each cluster uses anycast to operate hundreds of physical servers worldwide (~1,500+ total instances). The recursive resolver typically has root server addresses cached.
- **TLD nameservers**: `.com` is managed by Verisign. They return the NS (nameserver) records for `example.com`.
- **Authoritative nameserver**: Returns the actual DNS records for the domain.

**DNS record types returned:**

| Record | Purpose | Example |
|--------|---------|---------|
| A | IPv4 address | `93.184.216.34` |
| AAAA | IPv6 address | `2606:2800:220:1:248:1893:25c8:1946` |
| CNAME | Alias to another domain | `www.example.com → example.com` |
| NS | Nameserver delegation | `ns1.example.com` |

**TTL (Time to Live)**: Each DNS response includes a TTL value (typically 60s--3600s). CDN providers like Cloudflare use short TTLs (60--300s) to enable rapid traffic shifting between PoPs. Enterprise domains often use longer TTLs (1800--3600s) to reduce DNS query load.

**DNS-based load balancing and GeoDNS**: Services like AWS Route 53 and Cloudflare DNS return different IP addresses based on the client's geographic location. A user in Tokyo receives the IP of an Asian data center; a user in London receives a European IP. Weighted routing distributes traffic across multiple backends by returning different IPs with configured probability ratios.

**Happy Eyeballs (RFC 8305)**: Modern browsers initiate both A (IPv4) and AAAA (IPv6) lookups simultaneously, then race the TCP connections. Whichever address family connects first wins, with a 250ms head start given to IPv6. This avoids the latency penalty of falling back from a broken IPv6 path to IPv4.

#### What can go wrong
- **DNS timeout**: Resolvers typically retry after 1--2s, give up after 5--15s. The browser may try a fallback resolver.
- **NXDOMAIN**: Domain does not exist. Browser shows a DNS error page.
- **Stale cache during DNS propagation**: After a DNS change, caches worldwide serve the old IP until their TTL expires. During migration, some users reach the old server, some reach the new one. This is why DNS migrations use a two-phase approach: lower the TTL days in advance, then change the record.
- **DNS poisoning/spoofing**: Attacker injects false DNS responses. DNSSEC (DNS Security Extensions) provides cryptographic verification but adds 2--3 extra queries for the signature chain.
- **Resolver outage**: If the configured recursive resolver is down, all DNS resolution fails. This is what caused the 2016 Dyn DDoS attack to take down major websites -- they all relied on Dyn as their DNS provider.

---

### Step 3: TCP Connection

With an IP address in hand (`93.184.216.34`), the browser establishes a TCP connection.

**Socket creation**: The browser (or the OS networking stack on its behalf) calls `socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)` to create a TCP socket, which returns a file descriptor. Then `connect(fd, server_addr, addr_len)` initiates the handshake.

**Three-way handshake:**

```
Client                          Server
  |                               |
  |--- SYN (seq=x) ------------->|   Client picks random ISN (Initial Sequence Number)
  |                               |   to prevent sequence prediction attacks
  |<-- SYN-ACK (seq=y, ack=x+1) -|   Server picks its own ISN, acknowledges client's
  |                               |
  |--- ACK (seq=x+1, ack=y+1) -->|   Connection established (ESTABLISHED state)
  |                               |
         ~1 RTT (round-trip time)
```

- **ISN (Initial Sequence Number)**: Each side picks a random 32-bit number using a cryptographically secure PRNG. Randomized ISNs prevent TCP sequence prediction attacks (RFC 6528).
- **MSS (Maximum Segment Size)**: Negotiated via TCP options in the SYN packet. Typically 1460 bytes on Ethernet (1500 byte MTU minus 20-byte IP header minus 20-byte TCP header). The MSS determines how much application data each TCP segment can carry.
- **Window scaling (RFC 7323)**: TCP's 16-bit window field limits the receive window to 64KB. The window scale option (negotiated in the SYN) allows windows up to 1GB (`64KB * 2^14`). This is critical for high-bandwidth, high-latency paths (large BDP -- bandwidth-delay product).
- **Selective Acknowledgment (SACK)**: Also negotiated in the SYN. Allows the receiver to acknowledge non-contiguous blocks of data, so the sender can retransmit only the missing segments rather than everything after the gap.
- **TCP Fast Open (TFO)**: An optimization that allows data to be sent in the SYN packet itself (0-RTT for TCP). The server issues a TFO cookie on the first connection; subsequent connections include the cookie and data in the SYN. Saves 1 RTT on repeat connections. Limited adoption due to middlebox interference.

**Congestion control and slow start**: After the handshake completes, TCP does not immediately send data at full speed. The sender starts with an **initial congestion window (IW)** --- typically 10 segments (~14KB on Ethernet). During **slow start**, the congestion window doubles every RTT (exponential growth) until it reaches `ssthresh` (slow-start threshold), then switches to **congestion avoidance** (linear growth, adding ~1 segment per RTT).

This has a direct impact on page load:

- The server can send only ~14KB of data before waiting for the first ACK
- If the initial HTML response exceeds 14KB, it takes multiple RTTs to deliver
- This is why Google recommends that **critical above-the-fold content fit within 14KB** (compressed) --- to arrive in the first congestion window and enable the browser to start rendering after a single RTT
- On a new connection with 50ms RTT, delivering a 100KB HTML page takes roughly 4 RTTs of slow start growth (14KB -> 28KB -> 56KB -> 100KB = ~200ms) on top of the handshake overhead
- **TCP BBR** (Bottleneck Bandwidth and Round-trip propagation time), developed by Google, is a newer congestion control algorithm that probes for available bandwidth and minimum RTT rather than relying on packet loss as a signal. BBR reaches full throughput faster than traditional loss-based algorithms (CUBIC, Reno) on high-BDP paths.

**Connection reuse**: If the browser already has an open TCP connection to this server (via HTTP keep-alive or HTTP/2 connection pooling), this entire step is skipped. HTTP/2 multiplexes all requests to the same origin over a single TCP connection. The first request to a new host is 5--10x slower than subsequent requests due to handshake overhead. Critically, connection reuse also preserves the **warm congestion window** --- a reused connection has already discovered the path's capacity, so data flows at full speed immediately instead of restarting slow start.

**SYN cookies**: On the server side, a SYN flood attack fills the connection backlog (the kernel's half-open connection table). SYN cookies encode connection state in the ISN of the SYN-ACK, allowing the server to avoid storing state for half-open connections. The server reconstructs the state from the returned ACK's sequence number.

#### What can go wrong
- **Connection refused (RST)**: Server port is not listening. The server kernel sends a TCP RST (reset) packet. Browser shows "connection refused."
- **Timeout**: No SYN-ACK received. The OS retransmits the SYN with exponential backoff (typically 1s, 2s, 4s, 8s, 16s, 32s). After ~75s (Linux default: 6 retries), the connection attempt fails. Firewalls that silently drop packets (instead of sending RST) cause this.
- **SYN flood**: Attacker sends thousands of SYN packets with spoofed source IPs. Server's connection backlog fills up, preventing legitimate connections. Mitigated by SYN cookies and rate limiting.
- **Network path MTU issues**: If an intermediate router has a smaller MTU and ICMP is blocked (preventing Path MTU Discovery), large packets are silently dropped, causing connection stalls.

---

### Step 4: TLS 1.3 Handshake

Since the scheme is `https`, a TLS handshake occurs over the established TCP connection. TLS 1.3 (RFC 8446) completes in **1 RTT** (vs. TLS 1.2's 2 RTT).

**TLS 1.3 full handshake (1-RTT):**

```
Client                                   Server
  |                                        |
  |--- ClientHello ----------------------->|
  |    - Supported cipher suites           |
  |    - Key share (ECDHE public key)      |  Client guesses the key exchange
  |    - SNI (www.example.com)             |  algorithm and sends its key share
  |    - Supported versions (TLS 1.3)      |  immediately (no waiting)
  |                                        |
  |<-- ServerHello + Key Share ------------|  Server picks cipher suite,
  |<-- {EncryptedExtensions} --------------|  sends its key share.
  |<-- {Certificate} ---------------------|  Everything after ServerHello is
  |<-- {CertificateVerify} ---------------|  encrypted with the derived keys.
  |<-- {Finished} ------------------------|
  |                                        |
  |--- {Finished} ----------------------->|  1 RTT total. Application data
  |--- [Application Data] --------------->|  can be sent immediately.
  |                                        |
```

The key insight of TLS 1.3: the client sends its key exchange share in the ClientHello (guessing the algorithm the server will pick). In TLS 1.2, the client had to wait for the server to declare its key exchange preference, adding an extra round trip.

**0-RTT resumption (PSK-based):**

If the client has previously connected to this server, TLS 1.3 supports 0-RTT resumption using a Pre-Shared Key (PSK) derived from the previous session:

```
Client                                   Server
  |                                        |
  |--- ClientHello + PSK + Early Data ---->|  Client sends the HTTP request
  |    (encrypted with PSK)                |  with the FIRST TLS message.
  |                                        |  No round trips before data flows.
  |<-- ServerHello + {Finished} ----------|
  |                                        |
```

**0-RTT trade-off**: 0-RTT data is vulnerable to **replay attacks** -- an attacker who captures the ClientHello can replay it, causing the server to process the request again. Servers must implement anti-replay mechanisms (e.g., strike registers, time-window-based deduplication) or only allow idempotent requests (GET, HEAD) in 0-RTT data. This is a deliberate security-for-performance trade-off that staff engineers must understand fluently.

**Certificate chain verification:**

The server sends its certificate chain, which the browser verifies:

```
Server certificate (www.example.com)
  └── signed by Intermediate CA (Let's Encrypt R3)
       └── signed by Root CA (ISRG Root X1, in browser's trust store)
```

The browser checks: (1) the certificate's subject or SAN (Subject Alternative Name) matches the requested hostname, (2) the certificate has not expired, (3) each certificate in the chain is validly signed by its issuer, (4) the root CA is in the browser's trust store (~150 root CAs).

**OCSP stapling**: Instead of the browser making a separate request to the CA's OCSP responder to check if the certificate has been revoked, the server includes a recent, signed OCSP response in the TLS handshake (the "stapled" response). This avoids an extra network round trip and a privacy leak (the CA would otherwise learn which sites the user visits).

**Session tickets**: After the handshake, the server sends a NewSessionTicket message containing encrypted session state. The client stores this ticket and presents it in future connections for PSK-based resumption. Tickets allow resumption even when the client connects to a different server in a load-balanced pool (if servers share the ticket encryption key).

#### What can go wrong
- **Certificate expired**: Browser shows a full-page warning (ERR_CERT_DATE_INVALID). Users can override but should not.
- **Hostname mismatch**: Certificate is for `example.com` but request is for `www.example.com` and `www` is not in the SAN list. ERR_CERT_COMMON_NAME_INVALID.
- **Weak cipher suite**: If the server only supports deprecated ciphers (RC4, DES), the browser rejects the connection. TLS 1.3 removed all weak ciphers by design -- only AEAD ciphers (AES-GCM, ChaCha20-Poly1305) are allowed.
- **OCSP responder failure**: If OCSP stapling is not used and the CA's OCSP responder is down, browsers soft-fail (accept the certificate anyway) -- a known security weakness.
- **Certificate Transparency (CT) violation**: Modern browsers require certificates to be logged in public CT logs. A certificate missing CT SCTs (Signed Certificate Timestamps) is rejected.

---

### Step 5: HTTP Request and Protocol Evolution

With the encrypted connection established, the browser sends the HTTP request. The protocol version matters enormously for performance.

**The request (simplified):**

```http
GET /dashboard?tab=overview HTTP/2
:authority: www.example.com
:scheme: https
:path: /dashboard?tab=overview
:method: GET
user-agent: Mozilla/5.0 (...)
accept: text/html,application/xhtml+xml
accept-encoding: gzip, deflate, br
accept-language: en-US,en;q=0.9
cookie: session=abc123; _ga=GA1.2.xxx
if-none-match: "etag-value-from-last-visit"
```

**HTTP protocol evolution -- this is critical to understand precisely:**

**HTTP/1.1** (1997): Text-based protocol. Each request-response pair occupies the entire connection -- you cannot send a second request until the first response completes. This is **HTTP-level head-of-line (HOL) blocking**. Browsers work around it by opening 6 parallel TCP connections per origin, but this wastes resources (6 TLS handshakes, 6 congestion windows). Persistent connections (`Connection: keep-alive`) reuse the TCP connection for sequential requests. Pipelining (sending multiple requests without waiting for responses) exists in the spec but is rarely used because servers must respond in order, and buggy proxies break it.

**HTTP/2** (2015): Binary framing layer over TCP. A single TCP connection carries multiple **streams** (concurrent request-response pairs). This is **multiplexing** -- it eliminates HTTP-level HOL blocking. HPACK header compression uses a static table (61 common headers), a dynamic table (per-connection header history), and Huffman encoding to dramatically reduce header overhead. Server push allows the server to proactively send resources the client will need (e.g., push `style.css` when `/dashboard` is requested). **However**: all streams share one TCP byte stream. If a single TCP packet is lost, the kernel buffers all subsequent packets until the lost one is retransmitted. This blocks **ALL** HTTP/2 streams -- **TCP-level HOL blocking**. On lossy networks (mobile, WiFi), HTTP/2 can perform worse than HTTP/1.1's 6 parallel connections.

**HTTP/3 / QUIC** (2022): Built on **UDP** instead of TCP. QUIC implements its own reliable delivery, congestion control, and encryption at the application layer. Each QUIC stream is independently ordered -- a lost packet on stream A does **NOT** block streams B, C, or D. This eliminates TCP HOL blocking entirely. Connection establishment combines the transport and cryptographic handshake into **1 RTT** (0-RTT with resumption). QUIC connections are identified by a **Connection ID** (not the IP:port 4-tuple), enabling **connection migration** -- a phone switching from WiFi to cellular does not break the connection. HTTP/3 exists specifically because HTTP/2's TCP HOL blocking problem cannot be fixed without replacing the transport layer.

| Feature | HTTP/1.1 | HTTP/2 | HTTP/3 |
|---------|----------|--------|--------|
| Transport | TCP | TCP | QUIC (UDP) |
| Multiplexing | No (1 req/conn) | Yes (streams) | Yes (streams) |
| HOL Blocking | HTTP-level | TCP-level | None |
| Header compression | None | HPACK | QPACK |
| Connection setup | TCP + TLS (2--3 RTT) | TCP + TLS (2--3 RTT) | 1 RTT (0-RTT resumption) |
| Connection migration | No | No | Yes (Connection ID) |

#### What can go wrong
- **HTTP/2 stream reset**: Server sends RST_STREAM for one stream (e.g., resource not found), but other streams on the same connection continue unaffected.
- **HTTP/2 GOAWAY**: Server sends GOAWAY to gracefully shut down the connection (e.g., during deployment). Client must open a new connection for pending requests.
- **QUIC blocked by middleboxes**: Some corporate firewalls block UDP. Browsers fall back to HTTP/2 over TCP. Chrome uses QUIC for ~30% of Google traffic; the rest falls back.
- **HTTP/2 flow control deadlock**: Both client and server exhaust their stream-level flow control windows, waiting for the other side to consume data. Requires careful implementation of flow control window updates.

---

### Step 6: Server-Side Processing

The HTTP request travels through multiple infrastructure layers before reaching application code.

**Load balancer (L4/L7)**: The request first hits a load balancer. L4 (TCP-level) load balancers (e.g., AWS NLB, IPVS) distribute connections based on IP and port. L7 (HTTP-level) load balancers (e.g., AWS ALB, HAProxy, Envoy) inspect HTTP headers and route based on path, host, cookies, or custom headers. Sticky sessions use cookies or IP hashing to route a user to the same backend.

**Reverse proxy / web server**: Nginx, Apache, or Envoy terminates the client connection and opens a new connection to the application server (connection pooling). This layer handles: TLS termination (if not done at the LB), static file serving, request buffering, gzip/brotli compression, and rate limiting.

**Application server**: The framework (Django, Express, Spring, Rails) processes the request through a **middleware chain**:

```
Request → Auth middleware (validate session cookie / JWT)
        → Rate limiting middleware (check Redis for request count)
        → Logging middleware (structured log with request ID)
        → Routing (match /dashboard to handler)
        → Controller/Handler logic
        → Response
```

**Application logic for `/dashboard`**:

1. **Session validation**: Look up session token in Redis or a session store. If expired, redirect to `/login` (302).
2. **Database queries**: Fetch user profile, dashboard configuration, recent activity. The ORM generates SQL, which hits the connection pool (PgBouncer for PostgreSQL). Queries may hit the database's buffer pool (shared_buffers) or require disk I/O.
3. **Cache check**: Before querying the database, check Redis/Memcached for cached dashboard data. Cache hit avoids the database round trip entirely.
4. **External service calls**: Fetch data from microservices (notification count, analytics summary) via gRPC or HTTP. These calls add latency -- circuit breakers (Hystrix pattern) prevent cascading failures if a service is slow.
5. **Response generation**: Server-rendered HTML (template engine like Jinja2) or JSON (for SPA/API responses).

#### What can go wrong
- **Backend timeout**: Application takes too long; the reverse proxy returns 502 Bad Gateway or 504 Gateway Timeout.
- **Connection pool exhaustion**: All database connections are in use. New requests queue, causing cascading latency. PgBouncer mitigates this with connection multiplexing.
- **Cache stampede**: A popular cache key expires, and hundreds of requests simultaneously query the database. Mitigated by request coalescing (only one request fetches, others wait) or `stale-while-revalidate`.
- **Cascading failure**: One slow microservice causes thread pool exhaustion in the calling service, which becomes slow, which causes its callers to fail. Circuit breakers and timeouts are essential.

---

### Step 7: HTTP Response

The server sends back the HTTP response:

```http
HTTP/2 200
content-type: text/html; charset=utf-8
content-encoding: br
cache-control: private, no-cache
etag: "a1b2c3d4"
set-cookie: session=abc123; Secure; HttpOnly; SameSite=Lax
x-request-id: req-7f3a2b
content-length: 48230
```

**Key response headers:**

- **`Cache-Control`**: Directs caching behavior. `max-age=3600` caches for 1 hour. `no-cache` requires revalidation on every request (still caches, but checks with the server). `no-store` prohibits caching entirely. `private` prevents CDN/proxy caching (only browser cache). `public` allows shared caches (CDN, proxy). `immutable` tells the browser the content will never change at this URL.
- **`ETag`**: A content hash (e.g., `"a1b2c3d4"`) used for conditional requests. On subsequent requests, the browser sends `If-None-Match: "a1b2c3d4"`. If the content has not changed, the server returns `304 Not Modified` with no body, saving bandwidth.
- **`Content-Encoding: br`**: Response body is compressed with Brotli (typically 15--20% smaller than gzip). Brotli is supported by all modern browsers over HTTPS. The browser decompresses before parsing.
- **Chunked transfer encoding**: For streaming responses (the server does not know the final size), the body is sent in chunks. Each chunk is prefixed with its length. This allows the browser to start processing HTML before the full response arrives.
- **`Set-Cookie`**: `Secure` flag requires HTTPS. `HttpOnly` prevents JavaScript access (XSS mitigation). `SameSite=Lax` prevents cross-site request forgery for unsafe methods.

**Status codes that change the flow:**

- **301/302 Redirect**: Browser follows the `Location` header. 301 is permanent (browser caches it), 302 is temporary.
- **304 Not Modified**: The resource has not changed since the browser's cached copy. No body is transferred.
- **503 Service Unavailable**: Server is overloaded. A `Retry-After` header tells the browser when to retry.

#### What can go wrong
- **Incomplete response**: Connection drops mid-transfer. Browser shows partial content or an error.
- **Decompression failure**: Corrupted gzip/brotli stream causes a rendering error.
- **Cache poisoning**: A CDN caches a personalized response (containing user A's data) and serves it to user B. Caused by missing `Vary` headers or incorrect `Cache-Control`.

---

### Step 8: Browser Rendering Pipeline

The browser has received the HTML. Now it must convert bytes into pixels. This is the **critical rendering path**.

**1. HTML Parsing and DOM Construction:**

The HTML parser (a streaming, incremental tokenizer) builds the **DOM (Document Object Model)** tree. Parsing is incremental -- the browser starts constructing DOM nodes as bytes arrive, before the full HTML is downloaded. Each HTML tag becomes a DOM node; the tree mirrors the nesting structure of the document.

**2. CSS Parsing and CSSOM Construction:**

When the parser encounters a `<link rel="stylesheet">`, the browser fetches the CSS file (a parallel HTTP request) and parses it into the **CSSOM (CSS Object Model)** tree. CSS is **render-blocking** -- the browser cannot construct the render tree until all CSS is parsed because CSS can change the visibility, layout, and styling of any element.

**3. JavaScript Execution (the critical bottleneck):**

When the parser encounters a `<script>` tag, behavior depends on attributes:

- **`<script src="app.js">`**: Parsing **stops**. The browser fetches and executes the script before continuing to parse HTML. This is the default and the most performance-damaging behavior.
- **`<script async src="app.js">`**: The script is fetched in parallel with HTML parsing. It executes as soon as it downloads, **pausing the parser at that point**. Execution order is non-deterministic (whichever downloads first runs first). Use for independent scripts (analytics, ads).
- **`<script defer src="app.js">`**: The script is fetched in parallel with HTML parsing. It executes **after the DOM is fully constructed** but before the `DOMContentLoaded` event. Execution order is preserved (scripts execute in document order). Use for scripts that need the full DOM.

```
             Parsing HTML
                |
<script>     ---|===fetch===execute===|---  (blocks parsing)
<script async>  |---fetch---|         |     (runs whenever ready)
                         |==execute==|
<script defer>  |---fetch------------|     (runs after DOM complete)
                                     |=execute=|
```

**4. Render Tree Construction:**

The browser combines the DOM and CSSOM to create the **render tree** -- a tree of only visible elements with their computed styles. Elements with `display: none` are excluded from the render tree (but `visibility: hidden` elements are included -- they occupy space).

**5. Layout (Reflow):**

The browser traverses the render tree and calculates the exact position and size of every element. This is computationally expensive because layout is interdependent: a parent element's size depends on its children, and children depend on their parent's constraints. Layout produces a **box model** for each element (content + padding + border + margin).

**6. Paint:**

The browser fills in the actual pixels: backgrounds, text, borders, shadows, images. Paint is done in a specific order (background color, background image, border, children, outline) to ensure correct layering. The browser may create multiple **paint layers** for elements that will animate or have `z-index`, `opacity`, `transform`, or `will-change` properties.

**7. Composite:**

Layers are composited (combined) into the final image by the GPU. Transforms, opacity changes, and scroll are handled in the compositor thread without touching the main thread -- this is why CSS `transform` animations are smooth (GPU-accelerated) while animating `width` or `top` triggers layout recalculation and is janky.

**Critical rendering path optimization:**

The minimum chain to render the first pixel: HTML download -> CSS download -> CSSOM construction -> Render tree -> Layout -> Paint. Optimizations:
- **Inline critical CSS**: Embed above-the-fold CSS in `<style>` tags in `<head>` to avoid a blocking CSS fetch
- **Preload key resources**: `<link rel="preload" href="font.woff2" as="font">` fetches resources early
- **Preconnect**: `<link rel="preconnect" href="https://cdn.example.com">` starts DNS + TCP + TLS early for third-party origins
- **DNS prefetch**: `<link rel="dns-prefetch" href="https://analytics.example.com">` resolves DNS in advance
- **Use `defer` for all scripts** that depend on the DOM

#### What can go wrong
- **Render-blocking CSS**: A large CSS file on a slow CDN delays first paint by seconds.
- **JavaScript blocking parsing**: A synchronous script in `<head>` without `defer` or `async` halts all rendering until the script downloads and executes.
- **Layout thrashing**: JavaScript that reads layout properties (e.g., `offsetHeight`) and then writes style changes in a loop forces the browser to recalculate layout synchronously on each read. This is a common performance bug.
- **Flash of unstyled content (FOUC)**: HTML renders before CSS loads, causing a jarring visual shift.
- **Web font blocking**: Custom fonts loaded via `@font-face` can cause a FOIT (flash of invisible text) or FOUT (flash of unstyled text) while the font downloads.

---

## Timing Summary

For a first visit to a new host, typical timing breakdown over broadband (50ms RTT):

| Step | Duration | Cumulative |
|------|----------|------------|
| URL parsing + HSTS check | <1ms | ~0ms |
| DNS resolution (cache miss) | 50--200ms | ~150ms |
| TCP handshake | 50ms (1 RTT) | ~200ms |
| TLS 1.3 handshake | 50ms (1 RTT) | ~250ms |
| HTTP request + server processing | 50--200ms | ~400ms |
| HTML download (first chunk) | 50ms | ~450ms |
| CSS/JS fetch + parse | 100--300ms | ~650ms |
| Render (layout + paint) | 50--100ms | ~750ms |

On a return visit with warm caches: DNS cached, TCP connection reused (HTTP/2), TLS session resumed (0-RTT). Total: ~100--200ms.

---

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **DNS caching has the largest variance in the entire chain**: A DNS cache hit takes <1ms; a full recursive resolution through root, TLD, and authoritative nameservers takes 50--200ms. This single step can dominate total page load time. TTL management, DNS prefetching (`<link rel="dns-prefetch">`), and keeping connections alive (avoiding re-resolution) are high-leverage optimizations. In production, services like Route 53 and Cloudflare DNS use anycast resolvers to minimize this latency globally.

2. **TLS 1.3's 0-RTT is a deliberate security/performance trade-off**: 0-RTT resumption saves an entire round trip (50--100ms on typical connections) but is vulnerable to replay attacks -- an attacker can capture and re-send the ClientHello + early data, causing the server to process a request twice. Servers must implement anti-replay mechanisms (strike registers that track used PSK binders, or time-window-based rejection) or restrict 0-RTT to idempotent requests only. This is the kind of nuanced trade-off discussion that distinguishes a staff engineer from a senior engineer.

3. **HTTP/2's TCP HOL blocking is specifically why HTTP/3 exists**: HTTP/2 solved HTTP-level HOL blocking by multiplexing streams over a single TCP connection. But TCP delivers bytes in strict order -- if one packet is lost, the kernel blocks delivery of all subsequent packets until the retransmission arrives. This means a lost packet on HTTP/2 stream A blocks unrelated streams B, C, and D. On lossy networks (2%+ packet loss, common on mobile), HTTP/2 can be slower than HTTP/1.1 with 6 parallel connections. HTTP/3 uses QUIC (UDP-based) where each stream is independently ordered. The answer to "why HTTP/3?" is not "it is faster" -- it is "HTTP/2 has a specific TCP HOL blocking problem that cannot be fixed without replacing TCP."

4. **The critical rendering path determines perceived load time**: Network transfer might complete in 300ms, but if a 500KB JavaScript bundle in `<head>` blocks parsing for 200ms, the user sees nothing for 500ms. The rendering pipeline -- not the network -- is often the bottleneck for perceived performance. First Contentful Paint (FCP) and Largest Contentful Paint (LCP) are the metrics that matter. Inlining critical CSS, deferring scripts, and preloading key resources are optimizations that target the rendering pipeline, not the network.

5. **Connection reuse eliminates the majority of per-request overhead**: A warm HTTP/2 connection to a server bypasses DNS resolution, TCP handshake, and TLS negotiation entirely. The first request to a new origin costs 3--5 RTTs (150--250ms at 50ms RTT); subsequent requests on the same connection cost ~1 RTT. This is why HTTP/2 connection coalescing (reusing one connection for multiple hostnames that share an IP and certificate), `<link rel="preconnect">`, and connection pooling in backend services are critical production optimizations.

6. **The full stack has 6+ distinct cache layers, each with its own invalidation semantics**: Browser HTTP cache (keyed on URL + headers, controlled by `Cache-Control`) -> browser DNS cache (TTL-based) -> OS DNS cache -> CDN edge cache (Cache-Control + custom rules + purge API) -> reverse proxy cache (Nginx proxy_cache, Varnish) -> application cache (Redis/Memcached, application-managed TTL + explicit invalidation) -> database buffer pool (LRU, managed by the database engine). Understanding which cache layer is serving a given request -- and which layer has stale data -- is a core production debugging skill. A "stale data" bug could be in any of these 6+ layers, and each has a different invalidation mechanism.

</details>

## Connections

- **Theory modules**:
  - [[../../../part_1_foundations/02_networking/01_fundamentals/fundamentals|Networking Fundamentals]] -- DNS resolution, IP routing, anycast
  - [[../../../part_1_foundations/02_networking/02_transport/transport|Transport Layer]] -- TCP handshake, congestion control, QUIC
  - [[../../../part_1_foundations/02_networking/03_application/application|Application Layer]] -- HTTP/1.1, HTTP/2, HTTP/3, TLS, certificates
- **Building blocks**:
  - [[../../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] -- L4/L7 load balancers, geographic routing
  - [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] -- browser cache, CDN cache, Redis, database buffer pool
  - [[../../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs and Edge]] -- edge caching, TLS termination, GeoDNS
- **Design exercises**:
  - [[../../08_high_level_design/12_cdn_design|CDN Design]] -- the CDN layer that sits between user and origin in this walkthrough
- **Related deep-dives**:
  - [[../02_why_did_they_choose/redis_single_thread|Redis Single Thread]] -- why the application cache layer uses a single-threaded model
  - [[../04_cross_domain_synthesis/backpressure_patterns|Backpressure Patterns]] -- TCP flow control, congestion windows, and server-side rate limiting all appear in this walkthrough
