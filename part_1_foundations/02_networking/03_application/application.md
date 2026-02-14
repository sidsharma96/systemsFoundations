# Application Layer

## What Is It?

The application layer is where networking meets your users. Every API call, every webpage load, every real-time update — all of these are application-layer protocols riding on top of transport connections. HTTP, DNS, TLS, gRPC, and WebSocket are the protocols engineers interact with daily, but understanding how they actually work — the handshake costs, the caching semantics, the load balancing implications — separates engineers who can design systems from those who just use them.

This section covers the HTTP protocol in depth, TLS security and performance, API design patterns, CDN mechanics, and DNS-based service discovery. These are the building blocks of every web-facing and microservice architecture.

## How It Works

### HTTP Request-Response Lifecycle

HTTP is a stateless, request-response protocol. The client sends a request; the server sends a response. Every interaction follows this pattern:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
sequenceDiagram
    participant C as Client
    participant DNS as DNS Resolver
    participant LB as Load Balancer
    participant S as Server

    C->>DNS: Resolve api.example.com
    DNS-->>C: 93.184.216.34

    C->>LB: TCP SYN (3-way handshake)
    LB-->>C: SYN-ACK / ACK

    C->>LB: TLS ClientHello
    LB-->>C: TLS ServerHello + Certificate
    C->>LB: TLS Finished (1 RTT for TLS 1.3)

    C->>LB: GET /api/users HTTP/1.1
    LB->>S: Forward request (internal)
    S-->>LB: HTTP/1.1 200 OK
    LB-->>C: HTTP/1.1 200 OK
```

**Total time for first HTTP response** (cold connection, cross-continent 100ms RTT):
- DNS resolution: 0-200ms (cached: 0ms, uncached: 50-200ms)
- TCP handshake: 1.5 RTT = 150ms
- TLS 1.3: 1 RTT = 100ms
- HTTP request + response: 1 RTT = 100ms
- **Total: 350-550ms** before the first byte of application data

This is why connection reuse (keep-alive, HTTP/2 multiplexing, connection pooling) is critical for performance.

### HTTP Request and Response Format

```
Request:
┌──────────────────────────────────────────────────┐
│ POST /api/users HTTP/1.1                         │ ← Request line
│ Host: api.example.com                            │ ← Headers
│ Content-Type: application/json                   │
│ Authorization: Bearer eyJhbGci...                │
│ Content-Length: 42                                │
│                                                  │ ← Blank line (end of headers)
│ {"name": "Alice", "email": "alice@example.com"}  │ ← Body
└──────────────────────────────────────────────────┘

Response:
┌──────────────────────────────────────────────────┐
│ HTTP/1.1 201 Created                             │ ← Status line
│ Content-Type: application/json                   │ ← Headers
│ Location: /api/users/123                         │
│ Cache-Control: no-store                          │
│ X-Request-Id: abc-123-def                        │
│                                                  │ ← Blank line
│ {"id": 123, "name": "Alice"}                     │ ← Body
└──────────────────────────────────────────────────┘
```

### HTTP Methods and Semantics

| Method | Idempotent | Safe | Body | Purpose |
|--------|-----------|------|------|---------|
| GET | Yes | Yes | No | Retrieve a resource |
| HEAD | Yes | Yes | No | Retrieve headers only (check existence, caching) |
| POST | **No** | No | Yes | Create a resource, trigger an action |
| PUT | Yes | No | Yes | Replace a resource entirely |
| PATCH | **No** | No | Yes | Partial update |
| DELETE | Yes | No | Optional | Remove a resource |
| OPTIONS | Yes | Yes | No | CORS preflight, discover allowed methods |

**Idempotency matters for retries**: If a network error occurs after sending a request but before receiving a response, the client doesn't know if the server processed it. Idempotent methods (GET, PUT, DELETE) are safe to retry. Non-idempotent methods (POST) require an idempotency key to prevent duplicate actions. This is why Stripe requires `Idempotency-Key` headers on POST requests — see [[../../part_4_design_practice/08_high_level_design/17_payment_processing|Design: Payment Processing]].

### HTTP Status Codes

| Range | Category | Key Codes |
|-------|----------|-----------|
| **2xx** | Success | 200 OK, 201 Created, 204 No Content |
| **3xx** | Redirection | 301 Permanent (cached), 302 Temporary, 304 Not Modified |
| **4xx** | Client Error | 400 Bad Request, 401 Unauthorized, 403 Forbidden, 404 Not Found, 429 Too Many Requests |
| **5xx** | Server Error | 500 Internal Server Error, 502 Bad Gateway, 503 Service Unavailable, 504 Gateway Timeout |

**Production-critical codes:**
- **429 Too Many Requests**: Rate limiting. Should include `Retry-After` header. Clients must implement backoff.
- **502 Bad Gateway**: The reverse proxy (Nginx) connected to the upstream server but got an invalid response. Usually means the upstream crashed or returned garbage.
- **503 Service Unavailable**: The service is overloaded or in maintenance. Should include `Retry-After`. Load shedding returns this code to protect the service.
- **504 Gateway Timeout**: The reverse proxy timed out waiting for the upstream. Usually means the upstream is too slow — check database queries, external API calls.

### TLS: Security and Performance

TLS (Transport Layer Security) provides encryption, authentication, and integrity for HTTP (HTTPS), gRPC, and other protocols.

**TLS 1.3 Handshake** (1 RTT):

```
Client                                    Server
  │                                         │
  │── ClientHello ─────────────────────────>│
  │   - Supported cipher suites             │
  │   - Key share (DH public key)           │
  │   - SNI (server name)                   │
  │                                         │
  │<────────────── ServerHello ─────────────│
  │   - Chosen cipher suite                 │
  │   - Key share (DH public key)           │
  │   {Encrypted from here}                 │
  │   - Certificate                         │
  │   - CertificateVerify (signature)       │
  │   - Finished (MAC)                      │
  │                                         │
  │── Finished (MAC) ──────────────────────>│
  │                                         │
  │◄═══ Encrypted application data ════════►│
```

**TLS 1.3 improvements over TLS 1.2:**
- **1 RTT** handshake (vs 2 RTT for TLS 1.2) — saves 100ms on cross-continent connections
- **0-RTT resumption**: Returning clients can send application data in the first flight using a pre-shared key from a previous session
- **Removed insecure algorithms**: No RSA key exchange, no CBC mode, no RC4, no SHA-1. Only forward-secret cipher suites (ECDHE).
- **Simplified cipher suite negotiation**: TLS 1.2 had 300+ cipher suites; TLS 1.3 has 5.

**TLS performance at scale:**

| Operation | CPU Cost | Notes |
|-----------|---------|-------|
| ECDHE key exchange | ~1ms on modern CPU | Per new connection |
| AES-256-GCM encryption | ~0.3 GB/s per core | Hardware AES-NI acceleration |
| Certificate chain verification | ~1-2ms | Includes OCSP stapling |
| TLS session resumption | ~0.1ms | PSK-based, avoids full handshake |

At 10K new TLS connections/second, key exchange consumes ~10ms of CPU per second — negligible on modern hardware. The main cost is latency (1-2 RTT), not CPU.

**Certificate management at scale:**
- **Let's Encrypt**: Free, automated certificates with 90-day rotation. Most services use cert-manager (Kubernetes) or AWS ACM.
- **SNI (Server Name Indication)**: Client sends the requested hostname in the ClientHello. This allows one IP address to serve multiple TLS certificates — critical for shared hosting, CDNs, and cloud load balancers.
- **OCSP stapling**: Server includes a signed timestamp from the CA proving the certificate isn't revoked. Without stapling, the client must contact the CA's OCSP responder — an extra DNS lookup + HTTP request that adds 100-300ms.

### HTTP Caching

HTTP caching is a multi-layer system designed to reduce latency and server load:

```
Request flow through cache layers:

Browser Cache → CDN Edge → Reverse Proxy Cache → Application → Database
     (local)     (global)      (per-region)

Each layer checks: Is a valid cached response available?
If yes: return immediately (cache hit)
If no:  forward request to the next layer (cache miss)
```

**Cache-Control directives:**

| Directive | Meaning | Use Case |
|-----------|---------|----------|
| `max-age=3600` | Cache for 1 hour | Static assets, API responses |
| `no-cache` | Must revalidate with server before using cache | Dynamic content that might change |
| `no-store` | Never cache | Sensitive data (bank balances, auth tokens) |
| `public` | Any cache (CDN, proxy) can store | Static assets |
| `private` | Only browser can cache | User-specific data |
| `s-maxage=600` | Override max-age for shared caches (CDN) | CDN-specific TTL |
| `stale-while-revalidate=30` | Serve stale while fetching fresh in background | Reduces latency spikes |
| `immutable` | Never revalidate (content at this URL will never change) | Versioned assets (`app.abc123.js`) |

**Conditional requests** (revalidation):
```
First request:
GET /api/users/123 HTTP/1.1

Response:
200 OK
ETag: "v42"
Cache-Control: no-cache

Second request (after cache expiry or no-cache):
GET /api/users/123 HTTP/1.1
If-None-Match: "v42"

Response (if unchanged):
304 Not Modified            ← No body! Saves bandwidth.

Response (if changed):
200 OK
ETag: "v43"
{"id": 123, "name": "Bob"} ← New data
```

**Cache invalidation** — the hard problem:

Cache invalidation is one of the two hard problems in computer science (along with naming things and off-by-one errors). In practice:
- **TTL-based**: Set `max-age` and accept eventual consistency. Simple but users may see stale data for up to TTL seconds.
- **Event-based purge**: When data changes, actively purge all caches. CDNs offer purge APIs (Cloudflare purge, Fastly instant purge). Hard to implement correctly — you need to know every cache key affected by a data change.
- **Versioned URLs**: `app.abc123.js` — the URL changes when content changes. Previous URLs remain valid in caches. Best for static assets. Used by every modern frontend build tool (Webpack, Vite).

### DNS in Production

Beyond basic resolution, DNS serves several critical infrastructure functions:

**DNS-based service discovery:**

```
Kubernetes CoreDNS:
  my-service.my-namespace.svc.cluster.local
       │          │         │        │
  Service name  Namespace  SVC    Cluster domain

  Resolves to: ClusterIP (e.g., 10.96.0.100)
  Which is a virtual IP that kube-proxy routes
  to a healthy backend pod.

Consul DNS:
  web.service.dc1.consul
   │      │      │    │
  Service  SRV   DC  Domain

  Resolves to: SRV record with port + A record with IP
  Supports health-checked instances only.
```

**DNS failover patterns:**
- **Active-passive**: Primary region serves traffic. If health check fails, DNS switches to secondary region. Recovery time = TTL (could be 60-300 seconds).
- **Active-active**: Both regions serve traffic via weighted DNS. On failure, remove the failing region's records. Faster recovery but requires both regions to handle full load.
- **Latency-based routing** (AWS Route 53): Return the IP of the region with lowest latency to the requesting resolver. Combined with health checks, this provides automatic failover to the next-best region.

## Production Reality

### Reverse Proxies: Nginx, HAProxy, Envoy

Every production web service sits behind a reverse proxy. The reverse proxy handles concerns that your application shouldn't:

```
Internet → CDN → Load Balancer → Reverse Proxy → Application
                                      │
                            ┌─────────┼─────────┐
                            │         │         │
                        TLS       Rate      Request
                     termination  limiting   routing
                            │         │         │
                        Connection  Access   Health
                        pooling     logging  checking
                            │         │         │
                        Static    Compression  Request
                        files    (gzip/brotli) buffering
```

**Nginx** (most popular):
- Event-driven architecture (single-threaded event loop per worker, like Node.js)
- Handles 10K-100K+ concurrent connections with ~2.5 KB memory per connection
- Configuration-based routing, load balancing, caching, TLS termination
- Used by: Dropbox, Netflix, WordPress.com, Cloudflare (as a component)

**HAProxy** (highest performance L4/L7):
- Extremely high throughput: millions of connections, microsecond latency overhead
- Advanced health checking (HTTP content checks, not just TCP connect)
- Rich load balancing algorithms: round-robin, least-connections, consistent hashing (with bounded load)
- Used by: GitHub, Stack Overflow, Reddit, Airbnb

**Envoy** (modern, cloud-native):
- Designed for microservices (sidecar proxy pattern)
- Native gRPC support: L7 load balancing for HTTP/2 (individual RPC routing, not just connection routing)
- Built-in distributed tracing (injects trace headers), circuit breaking, retries
- Foundation of Istio service mesh
- Used by: Lyft (created it), Airbnb, Stripe, Pinterest

| Feature | Nginx | HAProxy | Envoy |
|---------|-------|---------|-------|
| L4 load balancing | ✓ | ✓ (excellent) | ✓ |
| L7 load balancing | ✓ | ✓ | ✓ (gRPC-aware) |
| gRPC L7 routing | Limited | Limited | Native |
| Config reload | `nginx -s reload` | Runtime API | xDS API (dynamic) |
| Observability | Access logs | Stats page, Prometheus | Rich metrics, tracing |
| Service mesh | — | — | Istio data plane |
| Typical use | Web serving, CDN | High-perf LB | Microservices, sidecar |

### API Design Patterns: REST vs gRPC vs GraphQL

Choosing an API protocol is a networking trade-off decision:

**REST (HTTP/JSON)**:
```
GET /api/users/123 HTTP/1.1
Accept: application/json

200 OK
Content-Type: application/json
{"id": 123, "name": "Alice", "email": "alice@example.com"}
```
- **Pros**: Universal (every language/tool speaks HTTP+JSON), cacheable (GET responses), human-readable, browser-native
- **Cons**: Over-fetching (get entire resource when you need one field), no streaming, no schema enforcement at the protocol level, N+1 request problem
- **Use when**: Public APIs, browser-facing APIs, simple CRUD

**gRPC (HTTP/2 + Protobuf)**:
```protobuf
// user.proto
service UserService {
  rpc GetUser (GetUserRequest) returns (User);
  rpc ListUsers (ListUsersRequest) returns (stream User); // server streaming
}
```
- **Pros**: 5-10× smaller payloads (binary Protobuf), bidirectional streaming, strong schema (proto files generate client/server code), deadlines propagated across services
- **Cons**: Not browser-native (needs gRPC-Web proxy), not human-readable, harder to debug (binary), requires code generation
- **Use when**: Inter-service communication (microservices), high-throughput internal APIs, streaming use cases. Directly relevant to [[../../part_4_design_practice/08_high_level_design/10_distributed_task_queue|Distributed Task Queue]], [[../../part_4_design_practice/08_high_level_design/07_llm_inference_platform|LLM Inference Platform]], and any exercise with internal service-to-service communication.

**GraphQL**:
```graphql
query {
  user(id: 123) {
    name
    posts(last: 5) {
      title
      commentCount
    }
  }
}
```
- **Pros**: Client specifies exactly what data it needs (no over-fetching), single request for complex queries (solves N+1), strong typed schema, self-documenting
- **Cons**: All requests are POST (no HTTP caching), query complexity can cause backend performance issues, N+1 problem moves to the server (dataloader pattern needed), requires rate limiting by query complexity not just request count
- **Use when**: Client-driven data needs (mobile apps with varying screen sizes), complex data graphs, multiple client types consuming the same API

**Server-Sent Events (SSE)**:
```
GET /api/events HTTP/1.1
Accept: text/event-stream

HTTP/1.1 200 OK
Content-Type: text/event-stream

data: {"type": "update", "id": 123}

data: {"type": "delete", "id": 456}
```
- One-directional: server pushes events to client
- Uses standard HTTP (works through proxies, load balancers, CDNs)
- Built-in reconnection and event IDs
- **Use when**: Real-time feeds, notifications, streaming LLM tokens (OpenAI uses SSE for streaming responses)

| Pattern | Transport | Direction | Caching | Browser Support | Schema |
|---------|----------|-----------|---------|-----------------|--------|
| REST | HTTP/1.1 or HTTP/2 | Request-response | Yes (GET) | Native | OpenAPI (optional) |
| gRPC | HTTP/2 | Bi-directional streaming | No | Via proxy | Protobuf (required) |
| GraphQL | HTTP (POST) | Request-response | Custom | Native | GraphQL SDL (required) |
| WebSocket | TCP (upgrade from HTTP) | Bi-directional | No | Native | Custom |
| SSE | HTTP | Server → client | No | Native | Custom |

### CDN Mechanics: Edge Caching at Scale

CDNs (Content Delivery Networks) cache content at edge servers geographically close to users. Understanding CDN architecture is critical for system design:

```
User in Tokyo                        User in London
     │                                     │
     ▼                                     ▼
┌─────────────┐                    ┌─────────────┐
│ Tokyo Edge  │                    │ London Edge │
│ (CDN PoP)   │                    │ (CDN PoP)   │
│ Cache: HIT  │                    │ Cache: MISS │
└─────────────┘                    └──────┬──────┘
     │                                     │
     │ Serve from cache                    │ Forward to origin shield
     │ (< 10ms)                            │
     ▼                                     ▼
  Response                         ┌──────────────┐
                                   │ Origin Shield│
                                   │ (CDN PoP     │
                                   │  near origin)│
                                   │ Cache: MISS  │
                                   └──────┬───────┘
                                          │ Forward to origin
                                          ▼
                                   ┌──────────────┐
                                   │ Origin Server│
                                   │ (us-east-1)  │
                                   └──────────────┘
```

**Cache key**: The unique identifier for a cached object. Typically: `scheme + host + path + query string`. But CDNs allow customizing cache keys:
- **Vary header**: `Vary: Accept-Encoding` means cache different versions for gzip vs brotli clients
- **Custom keys**: Cache per-device type (mobile vs desktop), per-country, per-cookie value
- **Cache key trap**: Including a unique user ID or session token in the cache key means zero cache hits — each user gets their own copy. This is a common CDN misconfiguration.

**Origin shielding**: Without it, a cache miss at each of 300 edge PoPs triggers 300 requests to the origin. With origin shielding, all edge misses go through a single "shield" PoP that caches on behalf of all edges — collapsing 300 origin requests into 1.

**Cache invalidation strategies at CDN scale:**
- **Purge by URL**: `POST /purge/api/users/123` — remove a specific cached object. Cloudflare and Fastly propagate purges globally in < 2 seconds.
- **Purge by tag**: Tag cached objects (`Cache-Tag: user-123, product-456`). Purge all objects with a tag at once. Useful for invalidating all pages that display a specific product.
- **Soft purge** (Fastly): Mark cached content as stale but continue serving it while fetching fresh content in the background. Prevents a cache miss storm.

**CDN providers and their focus:**

| Provider | Focus | Key Feature |
|----------|-------|-------------|
| Cloudflare | Security + performance | Integrated WAF, DDoS protection, Workers (edge compute) |
| Fastly | Real-time purging | Instant purge (< 150ms global), VCL customization |
| Akamai | Enterprise, massive scale | Largest network (4000+ PoPs), legacy enterprise focus |
| AWS CloudFront | AWS integration | Native integration with S3, ALB, Lambda@Edge |
| Vercel Edge | Developer experience | Edge functions, automatic ISR (Incremental Static Regeneration) |

### TLS Performance in Production

TLS adds latency and CPU overhead. Here's how production systems minimize it:

**TLS termination at the load balancer/CDN**: Decrypt TLS at the edge, use plain HTTP internally. This is the standard pattern — internal datacenter traffic is unencrypted (or uses mTLS for zero-trust). Benefits: centralized certificate management, hardware AES-NI acceleration on dedicated LB hardware, reduces CPU load on application servers.

**Session resumption**: After the first TLS handshake, the server issues a session ticket. On reconnection, the client presents the ticket and skips the key exchange. Reduces the handshake from 1 RTT (TLS 1.3) to 0 RTT (TLS 1.3 0-RTT). Caveat: 0-RTT data is replay-vulnerable — only safe for idempotent requests.

**Certificate chain optimization**: A long certificate chain (root → intermediate → intermediate → leaf) adds bytes to the ServerHello. Short chains (root → intermediate → leaf) reduce TLS handshake size. Some CDNs automatically optimize certificate chains.

## Complexity / Performance Summary

| Metric | Value | Notes |
|--------|-------|-------|
| HTTP/1.1 request overhead | 200-800 bytes | Uncompressed headers |
| HTTP/2 request overhead | 20-50 bytes | HPACK compressed headers |
| TLS 1.3 handshake | 1 RTT | ~100ms cross-continent |
| TLS 1.3 0-RTT | 0 RTT | Resumption, replay-vulnerable |
| DNS lookup (uncached) | 50-200ms | Full iterative resolution |
| CDN edge response | 5-30ms | From nearest PoP |
| CDN purge propagation | 1-5 seconds | Global (varies by provider) |
| Nginx throughput | 10K-100K req/sec | Depends on response size |
| HAProxy throughput | 1M+ TCP conn/sec | L4 mode |
| gRPC overhead vs REST | 5-10× smaller payloads | Protobuf vs JSON |
| Brotli compression ratio | 20-30% better than gzip | Higher CPU cost |

## Connections to Other Modules

- **[[../01_operating_systems/01_processes/processes|OS — Processes]]**: Nginx's event-loop architecture is covered in [[../01_operating_systems/03_concurrency/concurrency|OS — Concurrency]]. Reverse proxies are the connection model in action — Nginx (event loop) vs Apache (process/thread-per-connection).
- **[[02_transport/transport|Transport]]**: HTTP rides on TCP (or QUIC). TLS 1.3 handshake latency is a transport concern. gRPC requires HTTP/2 — using it with HTTP/1.1 is not possible.
- **[[01_fundamentals/fundamentals|Fundamentals]]**: DNS resolution is the first step in every HTTP request. CDN routing uses GeoDNS and anycast. API endpoint design interacts with DNS (subdomain-per-service vs path-based routing).
- **[[../../part_1_foundations/03_databases/databases|Databases]]**: REST API design directly maps to database queries. The N+1 query problem in REST is the same N+1 problem in database access. GraphQL's dataloader pattern is batch query loading.
- **[[../../part_1_foundations/04_distributed_systems/distributed_systems|Distributed Systems]]**: API idempotency is essential for reliable distributed communication. gRPC deadlines propagate across service boundaries — this is distributed timeout management.
- **[[../../part_2_modern_systems/06_observability_operations/observability_operations|Observability]]**: HTTP headers carry distributed trace context (W3C Trace Context, B3 propagation). Reverse proxies add request IDs (`X-Request-Id`) for log correlation.
- **[[../../part_3_building_blocks/07_building_blocks/02_caching|Building Blocks — Caching]]**: HTTP caching is one layer of a multi-tier caching strategy (browser → CDN → app cache → DB cache).
- **[[../../part_3_building_blocks/07_building_blocks/05_api_design|Building Blocks — API Design]]**: This module's API patterns (REST, gRPC, GraphQL) are expanded in the API Design building block with pagination, versioning, and error handling.
- **[[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|Building Blocks — CDNs & Edge]]**: CDN mechanics from this module are expanded with cache key design, edge compute, and DDoS protection patterns.
- **[[../../part_4_design_practice/08_high_level_design/12_cdn_design|Design: CDN]]**: The CDN design exercise directly builds on the edge caching, origin shielding, and cache invalidation concepts from this module.
- **[[../../part_4_design_practice/08_high_level_design/10_distributed_task_queue|Design: Distributed Task Queue]]**: gRPC for task submission and status polling, API design for idempotent task creation.
- **[[../../part_4_design_practice/08_high_level_design/11_feature_flag_system|Design: Feature Flag System]]**: gRPC streaming (or SSE) for real-time flag updates to SDKs, REST for management API.
- **[[../../part_4_design_practice/08_high_level_design/07_llm_inference_platform|Design: LLM Inference Platform]]**: gRPC for internal model serving, SSE for streaming token delivery to clients. The REST vs gRPC vs SSE choice is a core design decision.
- **[[../../part_4_design_practice/08_high_level_design/17_payment_processing|Design: Payment Processing]]**: API idempotency (Idempotency-Key headers), webhook delivery with retry, and the importance of HTTP status codes for communicating payment state.
- **[[../../part_4_design_practice/08_high_level_design/04_twitter_timeline|Design: Twitter Timeline]]**: REST API design for feed retrieval, GraphQL for flexible client queries, CDN caching for public content.

## Deep-Dive Questions

### 1. "Walk through what happens when you type a URL into a browser and press Enter. Go as deep as you can at each layer."

**A strong answer touches on:**
- **DNS**: Browser cache → OS cache → recursive resolver → root → TLD → authoritative. Note that modern browsers may use DNS-over-HTTPS (DoH) to encrypted DNS servers.
- **TCP + TLS**: Three-way handshake (1.5 RTT), TLS 1.3 (1 RTT). If HTTP/3, QUIC handshake (1 RTT, TLS integrated). If returning client, 0-RTT possible.
- **HTTP**: Request sent with headers (Host, Accept, Cookie, etc.). Server processes, returns response with status code, headers (Cache-Control, Content-Type, Set-Cookie), and body.
- **Rendering**: Parse HTML → discover CSS/JS/image resources → fetch them (parallel, using same connection for HTTP/2) → CSSOM + DOM tree → layout → paint → composite.
- **Depth differentiators**: Mention HSTS preload (browser knows to use HTTPS without trying HTTP first), OCSP stapling, HTTP/2 server push, resource hints (preload, prefetch), critical rendering path optimization.
- See [[../../part_4_design_practice/09_deep_dive_exercises/01_what_happens_when/url_to_page|Deep Dive: URL to Page]] for the full exercise.

### 2. "Your API serves 10K requests/second. You need to add caching. Walk through the caching layers you'd implement and the trade-offs at each level."

**A strong answer touches on:**
- **Application-level cache** (Redis/Memcached): Cache computed results. Invalidation is straightforward (you control when data changes). Trade-off: cache stampede on popular keys expiring simultaneously — use `stale-while-revalidate` or probabilistic early expiration.
- **Reverse proxy cache** (Nginx, Varnish): Cache full HTTP responses. Configure via `Cache-Control` headers. Trade-off: harder to invalidate (need purge API), but no application code changes needed.
- **CDN edge cache**: Cache at 300+ global PoPs. Lowest latency for users. Trade-off: invalidation propagation takes 1-5 seconds, and you lose per-user customization (unless using `Vary` headers or edge compute).
- **Browser cache**: Zero latency, zero bandwidth. Trade-off: you can't invalidate browser caches — you must wait for TTL expiry or change the URL (versioned assets).
- **Key insight**: Each layer trades control for performance. Application cache gives you fine-grained control but adds latency. CDN cache gives you lowest latency but coarsest invalidation control. Most systems use multiple layers with different TTLs.

### 3. "Compare REST, gRPC, and GraphQL for a new microservice platform. When would you choose each? What are the networking implications of each choice?"

**A strong answer touches on:**
- **REST for external/public APIs**: Universal compatibility, HTTP caching works naturally, browser-friendly. But REST over-fetches (full resources) and under-fetches (N+1 requests for related data).
- **gRPC for internal service-to-service**: Binary encoding (5-10× smaller), bidirectional streaming, strong contracts (proto files), deadline propagation. But requires L7 load balancing for HTTP/2 (Envoy/Istio), not browser-native, harder to debug.
- **GraphQL for client-driven data needs**: Mobile apps with varying screen sizes get exactly the data they need. Single endpoint simplifies client code. But query complexity attacks are a risk, all requests are POST (no HTTP caching), and the N+1 problem moves to the server (need dataloader).
- **Networking implications**: REST allows CDN caching (GET requests). gRPC requires sticky connections or L7 LB that understands HTTP/2 frames. GraphQL needs query cost analysis and rate limiting by complexity, not request count.

### 4. "Explain origin shielding in a CDN. Why is it necessary? What happens without it? Design the cache key strategy for a personalized e-commerce site."

**A strong answer touches on:**
- Without origin shielding: a cache miss at each of 300 edge PoPs sends a request to the origin. For a popular page just after cache expiry, the origin gets 300 concurrent requests for the same content — a "thundering herd" at the origin.
- Origin shield: a single CDN PoP (close to the origin) that acts as a shared cache for all edge PoPs. Edge misses go to the shield first; only shield misses go to the origin. Collapses 300 requests into 1.
- **E-commerce cache key strategy**: Product pages have shared content (product info, images) and personalized content (price, recommendations). Cache the shared content at the CDN with `Cache-Control: public, s-maxage=300`. Fetch personalized content via client-side JavaScript (AJAX) — this request goes to the application server, not the CDN. Result: fast page shell from CDN, personalized data loaded asynchronously.
- Alternative: Edge compute (Cloudflare Workers, Lambda@Edge) — run personalization logic at the edge, combining cached product data with per-user customization without hitting the origin.

### 5. "You're serving an LLM API that streams tokens to clients. Compare SSE, WebSockets, and gRPC streaming for this use case. What would you choose and why?"

**A strong answer touches on:**
- **SSE**: Server-to-client only, built on HTTP, works through proxies and CDNs without special configuration, automatic reconnection with `Last-Event-ID`. OpenAI uses SSE for streaming completions. Pros: simple, cacheable, works everywhere. Cons: server-to-client only (fine for LLM streaming), limited to text (need base64 for binary).
- **WebSockets**: Bidirectional, lower per-message overhead (2-14 bytes vs HTTP headers). Pros: supports client-to-server streaming (useful for real-time audio input). Cons: requires sticky sessions, doesn't work through many corporate proxies, manual reconnection logic.
- **gRPC streaming**: Strong schema (protobuf), bidirectional, native deadline support. Pros: type safety, efficient binary encoding, built-in flow control. Cons: not browser-native (needs gRPC-Web proxy), harder to debug.
- **For LLM token streaming**: SSE is the right choice for public APIs (universally compatible, simple, OpenAI/Anthropic precedent). gRPC streaming is better for internal service-to-service inference (lower overhead, schema enforcement, deadline propagation). WebSocket is best if you need bidirectional communication (e.g., real-time voice AI with audio streaming in both directions).
- Connect to [[../../part_4_design_practice/08_high_level_design/07_llm_inference_platform|Design: LLM Inference Platform]] and [[../../part_4_design_practice/08_high_level_design/09_realtime_voice_ai|Design: Real-Time Voice AI]].

### 6. "TLS adds latency to every new connection. How do production systems minimize TLS overhead? Walk through the optimization techniques from most to least impactful."

**A strong answer touches on:**
- **Connection reuse** (most impactful): HTTP/2 multiplexing over a single TLS connection eliminates repeated handshakes. Connection pooling (PgBouncer, HTTP client pools) amortizes TLS cost.
- **TLS 1.3**: 1 RTT handshake (vs 2 for TLS 1.2). Saves 100ms per new connection cross-continent.
- **TLS session resumption / 0-RTT**: Returning clients skip key exchange entirely. OpenSSL and BoringSSL support this. Caveat: 0-RTT data is replay-vulnerable.
- **TLS termination at the edge**: CDN/LB terminates TLS close to the user, uses plain HTTP or mTLS internally. Reduces TLS latency to edge-to-user RTT (5-20ms) instead of edge-to-origin RTT (100ms+).
- **OCSP stapling**: Server includes certificate status in the handshake, avoiding a separate OCSP check by the client (saves 100-300ms).
- **Smaller certificate chains**: Use short chains (2 certificates instead of 3-4). Each certificate is ~1-2 KB — shorter chains reduce handshake packet size.
- **Hardware acceleration**: AES-NI instructions on modern CPUs make encryption/decryption nearly free. The bottleneck is key exchange (ECDHE), not bulk encryption.

## Recommended Reading

### Blog Posts and Articles
- **"How HTTPS Works" (DNSimple, comic format)** — Visual explanation of TLS handshakes, certificate authorities, and certificate verification. Good for building intuition.
- **"Optimizing NGINX for High Traffic Loads" (Nginx Blog)** — Production tuning: worker processes, keepalive, buffering, caching. Shows how the concepts from this module apply to real configuration.
- **"Building a CDN from Scratch" (Fly.io Blog)** — How Fly.io built their edge network. Covers anycast, TLS termination, cache strategies, and origin shielding from a builder's perspective.
- **"Choosing an HTTP Status Code" (Racksburg)** — Decision flowchart for HTTP status codes. Practical reference for API design.
- **"Why Discord is Switching from Go to Rust" (Discord Blog)** — Discusses WebSocket connection handling at scale, memory overhead per connection, and why language/runtime choice matters for high-connection-count services.

### Textbook References

| Topic | TCP/IP Illustrated | Computer Networking | Other |
|-------|-------------------|--------------------|----|
| HTTP protocol | — | Ch. 2.2: HTTP | — |
| DNS | Ch. 11: DNS | Ch. 2.4: DNS | — |
| TLS / HTTPS | — | Ch. 8.6: TLS | Rescorla, "TLS 1.3" (RFC 8446) |
| CDN architecture | — | Ch. 2.6: CDN | Grigorik, "High Perf Browser Networking" Ch. 15 |
| HTTP caching | — | Ch. 2.2.5: Web Caching | — |
| REST API design | — | — | Fielding dissertation (2000) |
| gRPC | — | — | grpc.io documentation |
| GraphQL | — | — | graphql.org specification |

## Exercises

### 1. HTTP Server (`exercises/http_server.py`)

Build a simple HTTP/1.1 server from raw TCP sockets. Handle connection parsing (request line, headers, body), request routing (map URL paths to handler functions), concurrent connections (using threading or an event loop), and HTTP keep-alive (persistent connections with timeout).

**System design connection**: This is what Nginx does, orders of magnitude faster and with decades of optimization. Building an HTTP server from scratch gives you deep understanding of how request parsing, connection management, and keep-alive interact. When debugging production HTTP issues — "Why is Nginx returning 502?", "Why are connections timing out?", "Why doesn't keep-alive work through my proxy?" — you'll understand exactly what's happening at the protocol level.
