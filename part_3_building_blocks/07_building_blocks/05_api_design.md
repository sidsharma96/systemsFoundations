# Building Block 05: API Design

## What It Is

API design defines the **contract** between services (service-to-service) and between services and clients (service-to-consumer). A well-designed API enables independent team velocity, backward compatibility, and clear system boundaries. At the staff level, API design is as important as system architecture -- a bad API constrains every team that depends on it for years.

An API is not just "REST endpoints." It encompasses:

- **Protocol selection** (REST, gRPC, GraphQL, WebSocket, SSE)
- **Contract evolution** (versioning, backward compatibility, deprecation)
- **Error semantics** (status codes, error bodies, retry guidance)
- **Pagination and filtering** (offset, cursor, keyset)
- **Idempotency** (safe retries for mutating operations)
- **Authentication and authorization** (API keys, OAuth, JWT)
- **Rate limiting and quotas** (per-client fairness)

The distinction between a junior and staff-level API design: a junior defines endpoints that work today. A staff engineer defines contracts that can evolve for years without breaking consumers.

---

## When to Use It

| Scenario | Protocol | Why |
|----------|----------|-----|
| Public-facing API consumed by third parties | REST + JSON | Broadest compatibility, cacheable, self-documenting |
| Internal microservice communication | gRPC | Typed contracts, binary serialization, streaming, deadline propagation |
| Mobile/web clients with varied data needs | GraphQL | Client specifies exactly what it needs, eliminates overfetching |
| Real-time bidirectional (chat, collaboration, gaming) | WebSocket | Full-duplex persistent connection, low latency |
| Real-time server push (notifications, live feeds) | SSE | Simpler than WebSocket, works with HTTP/2, auto-reconnect |
| File upload/download | REST + presigned URLs | Offload bytes to blob storage, API handles metadata only |
| Streaming LLM token generation | SSE | Unidirectional server push, progressive rendering |

### Protocol Selection Flowchart

```
Is the communication bidirectional?
├── Yes → Do both sides send frequently?
│         ├── Yes → WebSocket
│         └── No (mostly server → client) → SSE
└── No (request-response) →
    ├── Public API? → REST + JSON
    ├── Internal service? → gRPC
    └── Client needs flexible queries? → GraphQL
```

---

## How It Works

### REST (Representational State Transfer)

Resource-oriented design where URLs represent nouns and HTTP methods represent verbs.

**Core principles**:

- **Stateless**: Each request contains all information needed to process it
- **Uniform interface**: Standard HTTP methods map to operations
- **Content negotiation**: `Accept` and `Content-Type` headers specify format

**HTTP method semantics**:

```
GET    /users/123          → Read user 123 (safe, idempotent)
POST   /users              → Create a new user (not idempotent)
PUT    /users/123          → Replace user 123 entirely (idempotent)
PATCH  /users/123          → Partial update user 123 (idempotent)
DELETE /users/123          → Delete user 123 (idempotent)
```

**Standard HTTP status codes**:

| Code | Meaning | When to Use |
|------|---------|-------------|
| 200 | OK | Successful read or update |
| 201 | Created | Successful resource creation (include `Location` header) |
| 204 | No Content | Successful delete |
| 400 | Bad Request | Client sent invalid data |
| 401 | Unauthorized | Missing or invalid authentication |
| 403 | Forbidden | Authenticated but not authorized |
| 404 | Not Found | Resource does not exist |
| 409 | Conflict | Optimistic concurrency violation (ETag mismatch) |
| 429 | Too Many Requests | Rate limited (include `Retry-After` header) |
| 500 | Internal Server Error | Server-side failure |
| 502 | Bad Gateway | Upstream service failure |
| 503 | Service Unavailable | Overloaded, try again later |

---

### gRPC

High-performance RPC framework using Protocol Buffers for serialization over HTTP/2.

**Key characteristics**:

- **Protocol Buffers**: Binary, typed, compact serialization. `.proto` files define the contract and generate client/server code in any language.
- **HTTP/2 transport**: Multiplexed streams over a single TCP connection, header compression (HPACK), flow control.
- **Deadline propagation**: Client sets a deadline; it propagates through the entire call chain. If the deadline expires, all downstream calls are cancelled.
- **Interceptors**: Middleware for logging, auth, metrics, retry -- similar to HTTP middleware.

**Four communication patterns**:

```
┌──────────────────────────────────────────────────────┐
│                 gRPC Patterns                         │
├──────────────────────────────────────────────────────┤
│                                                      │
│  1. Unary (standard request-response)                │
│     Client ──req──→ Server ──resp──→ Client          │
│                                                      │
│  2. Server streaming                                 │
│     Client ──req──→ Server ──resp1──→                │
│                            ──resp2──→                │
│                            ──resp3──→ Client         │
│                                                      │
│  3. Client streaming                                 │
│     Client ──req1──→                                 │
│            ──req2──→                                 │
│            ──req3──→ Server ──resp──→ Client         │
│                                                      │
│  4. Bidirectional streaming                          │
│     Client ←──────→ Server                           │
│     (both sides send independently)                  │
│                                                      │
└──────────────────────────────────────────────────────┘
```

**Example `.proto` definition**:

```protobuf
service OrderService {
  // Unary: place an order
  rpc PlaceOrder(PlaceOrderRequest) returns (PlaceOrderResponse);

  // Server streaming: stream order status updates
  rpc WatchOrder(WatchOrderRequest) returns (stream OrderStatus);

  // Client streaming: batch upload line items
  rpc UploadLineItems(stream LineItem) returns (UploadSummary);

  // Bidirectional: real-time auction bidding
  rpc AuctionBid(stream Bid) returns (stream BidUpdate);
}
```

---

### GraphQL

A query language where the client specifies exactly what data it needs.

**Core concepts**:

- **Single endpoint**: Usually `POST /graphql`
- **Schema as contract**: Strongly typed, introspectable
- **Resolvers**: Each field in the schema has a resolver function that fetches the data
- **Subscriptions**: Real-time updates via WebSocket

```graphql
# Client requests exactly what it needs
query {
  user(id: "123") {
    name
    email
    posts(first: 5) {
      title
      commentCount
    }
  }
}
```

**The N+1 problem**: A naive resolver for `posts` fires one query per user. At scale, a single GraphQL query can trigger hundreds of database queries. Solution: **DataLoader** (batches and deduplicates within a single request).

---

### WebSocket

Full-duplex, persistent connection over TCP.

```
┌────────┐                      ┌────────┐
│ Client │──HTTP GET (Upgrade)─→│ Server │
│        │←─101 Switching──────│        │
│        │                      │        │
│        │←─────frames────────→│        │
│        │  (bidirectional,     │        │
│        │   full-duplex)       │        │
│        │                      │        │
│        │──close frame───────→│        │
│        │←─close frame────────│        │
└────────┘                      └────────┘
```

**Challenges at scale**:

- **Sticky sessions**: Once a WebSocket connection is established, all messages must go to the same server. Load balancers need session affinity.
- **Connection state**: Each server holds state for its connected clients. Server restarts require reconnection and state recovery.
- **Fan-out**: Broadcasting to many connections requires pub/sub infrastructure (Redis Pub/Sub, Kafka) behind the WebSocket servers.
- **Health checking**: TCP keepalive is not enough; application-level ping/pong frames detect dead connections.

---

### Server-Sent Events (SSE)

Unidirectional server-to-client stream over standard HTTP.

```
Client ──GET /events──→ Server
         Accept: text/event-stream

Server ──────────────→ Client
  data: {"type": "update", "id": 1}

  data: {"type": "update", "id": 2}

  event: heartbeat
  data: {}

  (connection stays open, server pushes)
```

**Advantages over WebSocket**:

- Works natively with HTTP/2 (multiplexed with other requests)
- Automatic reconnection with `Last-Event-ID` header
- Works through HTTP proxies and CDNs without special configuration
- Simpler server implementation (just write to the response stream)

**When to prefer SSE over WebSocket**:

- Notifications, live feeds, feature flag updates, LLM token streaming
- Any case where the client rarely or never sends data back to the server

---

### Protocol Selection Guide

```
Request-response, public API   → REST
Inter-service, typed contracts  → gRPC
Client-driven data needs        → GraphQL
Real-time bidirectional         → WebSocket
Real-time server push           → SSE
```

Most production systems use **multiple protocols**. Slack uses REST for its public API, WebSocket for real-time events, and gRPC internally. This is normal and expected.

---

### Pagination

Three strategies with fundamentally different trade-offs:

**Offset-based**: `GET /posts?page=3&limit=20`

```
SELECT * FROM posts ORDER BY created_at DESC LIMIT 20 OFFSET 40;

Pros: Simple, client can jump to any page
Cons: O(n) scan for deep offsets, inconsistent during concurrent writes
      (items shift as new data is inserted)
```

**Cursor-based**: `GET /posts?cursor=eyJpZCI6MTAwMH0=&limit=20`

```
-- Cursor decodes to {"id": 1000}
SELECT * FROM posts WHERE id < 1000 ORDER BY id DESC LIMIT 20;

Pros: Consistent (no skipping/duplication), O(1) with index
Cons: Can't jump to page N, cursor is opaque to client
```

**Keyset-based**: `GET /posts?after_id=1000&limit=20`

```
SELECT * FROM posts WHERE id < 1000 ORDER BY id DESC LIMIT 20;

Pros: Same as cursor but with transparent keys, index-friendly
Cons: Requires a unique, ordered column; can't jump to page N
```

**Decision guide**:

```
Admin dashboard with page numbers  → Offset
Infinite scroll feed               → Cursor
API with stable, ordered keys      → Keyset
```

---

### Idempotency

Critical for payment systems and any operation that must not happen twice.

```
┌────────┐                           ┌────────┐
│ Client │──POST /charges            │ Server │
│        │  Idempotency-Key: abc123  │        │
│        │  Amount: $50.00           │        │
│        │─────────────────────────→ │        │
│        │                           │        │──→ Check: seen abc123?
│        │                           │        │    No → process charge
│        │                           │        │    Store result for abc123
│        │ ←── 200 OK, charge_id:42  │        │
│        │                           │        │
│ (network timeout, client retries)  │        │
│        │                           │        │
│        │──POST /charges            │        │
│        │  Idempotency-Key: abc123  │        │
│        │  Amount: $50.00           │        │
│        │─────────────────────────→ │        │
│        │                           │        │──→ Check: seen abc123?
│        │                           │        │    Yes → return stored result
│        │ ←── 200 OK, charge_id:42  │        │
│        │   (same result, no        │        │
│        │    second charge)         │        │
└────────┘                           └────────┘
```

**Implementation rules**:

- Key is **client-generated** (UUID or deterministic hash of operation parameters)
- Server stores the result keyed by `(client_id, idempotency_key)` with a TTL (typically 24-48 hours)
- Retries with the same key return the stored result **without re-executing the operation**
- Different request body with the same key should return 422 (conflict)
- Storage: Redis with TTL, or a database table with periodic cleanup

**Which HTTP methods are naturally idempotent?**

```
GET     → Yes (safe, read-only)
PUT     → Yes (same input produces same state)
DELETE  → Yes (deleting twice = same result)
PATCH   → Depends (increment operations are NOT idempotent)
POST    → No (requires explicit idempotency key)
```

---

## Stripe's API Versioning Pattern

> This is **the** industry gold standard for API versioning. It comes up explicitly in Stripe system design interviews and is fundamentally different from URL-prefix versioning.

### The Problem with URL-Prefix Versioning

The naive approach -- `/v1/charges`, `/v2/charges` -- has serious problems at scale:

- Each new version **duplicates the entire API surface**
- Bug fixes must be applied to **all supported versions**
- Internal services must pick a version (which one?)
- Encourages "big bang" migrations that never complete
- Teams end up maintaining 3-5 parallel implementations of the same API

### Stripe's Approach: Version Change Modules

**Core idea**: There is ONE current version of each API internally. API versions are implemented as a series of **version change modules** that transform the current response into the shape expected by older API versions.

```mermaid
flowchart TD
    REQ["Incoming Request<br/>API-Version: 2023-01-01"]
    CURRENT["Internal Handler<br/>(always latest version)"]

    REQ --> TRANSFORM_REQ["Transform Request<br/>2023-01-01 → current"]
    TRANSFORM_REQ --> CURRENT
    CURRENT --> RESP["Current Response"]
    RESP --> VC3["Version Change Module<br/>2024-12-01<br/>(no-op, already current)"]
    VC3 --> VC2["Version Change Module<br/>2024-06-01<br/>Rename payment_method → source"]
    VC2 --> VC1["Version Change Module<br/>2023-06-01<br/>Remove metadata.internal field"]
    VC1 --> FINAL["Final Response<br/>shaped for 2023-01-01"]

    style REQ fill:#e1f5fe
    style CURRENT fill:#c8e6c9
    style FINAL fill:#fff9c4
    style VC1 fill:#f3e5f5
    style VC2 fill:#f3e5f5
    style VC3 fill:#f3e5f5
```

**How version change modules work**:

1. Each "version change" is a small, isolated module that describes **ONE API change**
2. Modules are applied in **reverse chronological order** to transform the modern response into the older API shape
3. Each module has:
   - A description of the change
   - A `request` transformation (convert old request format to new)
   - A `response` transformation (convert new response format to old)
   - A `has_side_effects` annotation for changes that cannot be cleanly encapsulated

### Version Change Module Example

```python
# Version change: 2024-06-01
# Change: Renamed 'source' to 'payment_method' in Charge object

class RenameSourceToPaymentMethod:
    version = "2024-06-01"
    description = "Renamed 'source' to 'payment_method' in Charge responses"
    has_side_effects = False

    def transform_response(self, response):
        # For clients on versions BEFORE 2024-06-01,
        # transform the modern response to include the old field name
        if 'payment_method' in response:
            response['source'] = response.pop('payment_method')
        return response

    def transform_request(self, request):
        # For clients sending the old field name,
        # transform to the modern field name before processing
        if 'source' in request:
            request['payment_method'] = request.pop('source')
        return request
```

### The Version Transform Pipeline

When a request arrives with `API-Version: 2023-01-01`:

```
Request path (old → new):
  Client sends old format
    → Apply 2023-06-01 request transform
    → Apply 2024-06-01 request transform
    → Apply 2024-12-01 request transform
    → Internal handler processes (always latest)

Response path (new → old):
  Handler returns current format
    → Apply 2024-12-01 response transform (most recent first)
    → Apply 2024-06-01 response transform
    → Apply 2023-06-01 response transform
    → Client receives old format
```

### The `has_side_effects` Annotation

Some changes cannot be cleanly encapsulated in a request/response transform:

- **Changed validation rules**: Old version accepted a value, new version rejects it
- **Changed behavior**: Old version sent one webhook, new version sends two
- **Changed semantics**: Old version treated `null` as "use default," new version treats `null` as "explicitly unset"

These are flagged `has_side_effects = True` and require careful review. They represent the small percentage of changes where the version transform layer needs special handling in the business logic itself.

### API Review Process

Before any external API change ships at Stripe:

1. Engineer writes a version change module
2. Posts to an internal mailing list for review
3. Any engineer across the company can raise concerns
4. Change is lightweight but ensures no accidental breaking changes

### Why This Pattern Is Brilliant

| Property | URL Prefix (`/v1`, `/v2`) | Stripe Version Changes |
|----------|--------------------------|----------------------|
| Internal code versions | One per API version | ONE (always latest) |
| Bug fix propagation | Must patch all versions | Automatic (fix once, transforms adapt) |
| Cost of new version | Duplicate entire API | Add one small module |
| Migration pressure | Big bang (never completes) | Gradual (old versions sunset over time) |
| Testing burden | Test every version independently | Test latest + transform chain |

**Source**: Stripe Engineering -- "APIs as Infrastructure: Future-proofing with Versioning"

---

## Implementation Patterns

### Error Response Format

Use a consistent, machine-readable error format across all endpoints. Stripe's format is the gold standard:

```json
{
  "error": {
    "type": "card_error",
    "code": "insufficient_funds",
    "message": "Your card has insufficient funds.",
    "param": "amount",
    "request_id": "req_abc123",
    "doc_url": "https://docs.example.com/errors/insufficient_funds"
  }
}
```

**Error response rules**:

- Always include a **machine-readable error code** (for client logic)
- Always include a **human-readable message** (for developer debugging)
- Always include a **request ID** (for support and tracing)
- Include **param** when the error relates to a specific field
- Include **doc_url** linking to documentation for the error

### Rate Limiting Headers

Every response should include rate limit information:

```
X-RateLimit-Limit: 1000        # Max requests per window
X-RateLimit-Remaining: 847     # Requests remaining
X-RateLimit-Reset: 1672531200  # Unix timestamp when window resets
Retry-After: 30                # Seconds to wait (on 429 responses)
```

Clients use these headers to implement backoff without guessing. Well-behaved clients throttle themselves before hitting the limit.

### Optimistic Concurrency with ETags

Prevent lost updates when multiple clients edit the same resource:

```
1. Client A: GET /documents/42
   Response: ETag: "v7"
   Body: { "title": "Draft" }

2. Client B: GET /documents/42
   Response: ETag: "v7"
   Body: { "title": "Draft" }

3. Client A: PUT /documents/42
   If-Match: "v7"
   Body: { "title": "Final" }
   Response: 200 OK, ETag: "v8"

4. Client B: PUT /documents/42
   If-Match: "v7"          ← stale!
   Body: { "title": "Review" }
   Response: 409 Conflict   ← must re-fetch and retry
```

### Backward Compatibility Rules

These rules determine what constitutes a "breaking change":

```
Always Safe (non-breaking):
  ✓ Adding a new field to a response
  ✓ Adding a new optional request parameter
  ✓ Adding a new endpoint
  ✓ Adding a new optional header

Always Breaking:
  ✗ Removing a response field
  ✗ Changing a field's type (string → int)
  ✗ Making an optional parameter required
  ✗ Changing the URL structure
  ✗ Adding a new required header
  ✗ Changing error codes

Subtly Breaking (often missed):
  ✗ Adding a new enum value (typed clients may not handle it)
  ✗ Changing the default value of an optional parameter
  ✗ Changing validation rules (accepting less than before)
  ✗ Changing the semantics of an existing field
  ✗ Changing sort order of list responses
```

### API Gateway Pattern

A central entry point that handles cross-cutting concerns:

```
┌─────────────────────────────────────────────────────┐
│                    API Gateway                       │
│                                                      │
│  ┌──────────┐ ┌───────────┐ ┌────────────────────┐ │
│  │  Auth &   │ │   Rate    │ │  Request Routing   │ │
│  │  AuthZ    │ │  Limiting │ │  & Load Balancing  │ │
│  └──────────┘ └───────────┘ └────────────────────┘ │
│  ┌──────────┐ ┌───────────┐ ┌────────────────────┐ │
│  │ Request  │ │  Response  │ │  Logging &         │ │
│  │Transform │ │  Caching   │ │  Metrics           │ │
│  └──────────┘ └───────────┘ └────────────────────┘ │
│  ┌──────────┐ ┌───────────┐ ┌────────────────────┐ │
│  │ Version  │ │  Circuit   │ │  Request ID        │ │
│  │ Routing  │ │  Breaking  │ │  Injection         │ │
│  └──────────┘ └───────────┘ └────────────────────┘ │
└─────────┬───────────┬───────────┬───────────────────┘
          │           │           │
          ▼           ▼           ▼
    ┌──────────┐ ┌──────────┐ ┌──────────┐
    │ Service  │ │ Service  │ │ Service  │
    │    A     │ │    B     │ │    C     │
    └──────────┘ └──────────┘ └──────────┘
```

**Technology choices**: Kong, AWS API Gateway, Envoy, custom Nginx/OpenResty, Cloudflare API Shield.

### Request/Response Transformation

The gateway can transform requests between protocols:

```
External Client (REST/JSON)
        │
        ▼
   API Gateway ──→ transform ──→ Internal Service (gRPC/Protobuf)
        │
        ▼
   API Gateway ←── transform ←── Internal Service (gRPC/Protobuf)
        │
        ▼
External Client (REST/JSON)
```

This pattern lets you use gRPC internally for performance while exposing REST externally for compatibility. Google Cloud APIs use this extensively -- their public REST APIs are auto-generated from internal `.proto` definitions via gRPC-JSON transcoding.

### Webhook Design

For event-driven integrations where the server pushes events to the client:

```
┌──────────┐         ┌──────────┐         ┌──────────┐
│  Your    │──event──│ Webhook  │──POST──→│ Client's │
│  System  │         │ Delivery │         │ Endpoint │
│          │         │ Service  │         │          │
│          │         │          │←─200───│          │
│          │         │          │         │          │
│          │         │ (if fail,│         │          │
│          │         │  retry   │         │          │
│          │         │  w/ exp. │         │          │
│          │         │  backoff)│         │          │
└──────────┘         └──────────┘         └──────────┘
```

**Webhook best practices**:

- Sign payloads with HMAC (Stripe uses `Stripe-Signature` header)
- Include event type and timestamp in the payload
- Retry with exponential backoff (1s, 5s, 30s, 5m, 1h)
- Provide a webhook testing/replay tool in the developer dashboard
- Guarantee at-least-once delivery; clients must handle duplicates
- Include the full resource state in the event (not just the ID) to avoid thundering herds of GET requests

---

## Scale Characteristics

| Scale | Architecture | What Breaks |
|-------|-------------|-------------|
| **10 RPS** | Single service, REST, no versioning, no gateway | Nothing. Keep it simple. |
| **100 RPS** | Add API gateway for auth/rate limiting. REST or gRPC. | Nothing yet, but start thinking about pagination. |
| **1K RPS** | API gateway + load balancer, connection pooling | Still fine. Ensure idempotency for mutating operations. |
| **10K RPS** | Multiple API gateway instances, horizontal scaling | Long-lived connections (WebSocket) need sticky sessions. GraphQL N+1 queries start hurting. |
| **100K RPS** | Separate read/write API paths, aggressive caching, gRPC for internal | Serialization cost becomes visible. API versioning transform overhead matters. JSON parsing is measurable. |
| **1M RPS** | Protocol-specific optimizations, edge-computed responses, connection multiplexing | Connection management dominates. Payload size directly impacts bandwidth cost. Every header byte matters. |

### What Changes at Each Scale Threshold

**10 RPS to 1K RPS** -- Add fundamentals:

- API gateway for centralized auth and rate limiting
- Structured error responses with request IDs
- Idempotency keys for all POST endpoints
- Cursor-based pagination (stop using offset before you need to)

**1K RPS to 10K RPS** -- Optimize connections:

- Connection pooling between gateway and services
- HTTP/2 to multiplex requests over fewer TCP connections
- WebSocket connection management becomes a distinct problem (sticky sessions, reconnection protocol, heartbeats)
- GraphQL requires DataLoader to batch resolver queries

**10K RPS to 100K RPS** -- Separate read and write paths:

- Read APIs served from cache or read replicas
- Write APIs go through the full consistency path
- Consider gRPC for internal calls (binary protobuf is 3-10x smaller than JSON)
- API version transform chain adds measurable latency (cache transformed responses)
- Response compression (gzip/brotli) becomes mandatory

**100K RPS to 1M RPS** -- Protocol-level optimization:

- gRPC multiplexing: hundreds of concurrent RPCs over a single HTTP/2 connection
- Edge-computed responses: API responses generated at CDN edge for cacheable queries
- Connection management dominates: each TCP connection costs memory. At 1M concurrent WebSocket connections, you need dedicated connection-tier servers.
- Consider binary formats even for public APIs (Protocol Buffers, FlatBuffers, MessagePack)
- Every byte in response headers and body costs bandwidth at scale

---

## Trade-offs and Anti-patterns

### Protocol Trade-offs

| Decision | Option A | Option B | Guidance |
|----------|----------|----------|----------|
| REST vs gRPC | REST: broad compatibility, cacheable, human-readable | gRPC: typed, fast, streaming | Use REST for public, gRPC for internal. Many companies use both. |
| GraphQL vs REST | GraphQL: no overfetching, single endpoint | REST: simpler caching, no query complexity risk | GraphQL for client-facing with varied UIs; REST for well-defined, stable APIs |
| WebSocket vs SSE | WebSocket: bidirectional, lower overhead per message | SSE: simpler, auto-reconnect, HTTP/2 compatible | SSE unless you need client-to-server streaming. SSE is almost always sufficient. |
| JSON vs Protobuf | JSON: human-readable, universal support | Protobuf: 3-10x smaller, typed, faster parse | JSON for public APIs, Protobuf for internal. Measure before switching. |

### Versioning Trade-offs

| Strategy | Pros | Cons | Best For |
|----------|------|------|----------|
| Stripe-style transforms | One internal version, automatic bug fix propagation | Requires discipline, transform chain can grow | Public APIs with many consumers |
| URL prefix (`/v1`, `/v2`) | Simple to understand and implement | Duplicates API surface, bug fixes must be ported | Internal APIs with few consumers |
| Header-based (`API-Version: 2024-01-01`) | Clean URLs, version in metadata | Easy to forget, harder to test | Public APIs (alternative to Stripe style) |
| No versioning (additive only) | Simplest, no version management | Limits what changes you can make | Internal APIs under single team control |

### Pagination Trade-offs

| Strategy | Consistency | Performance | Jumpable | Best For |
|----------|-------------|-------------|----------|----------|
| Offset | Inconsistent during writes | O(n) for deep pages | Yes | Admin dashboards, small datasets |
| Cursor | Consistent | O(1) with index | No | Infinite scroll, feeds, timelines |
| Keyset | Consistent | O(1) with index | No | APIs with natural ordering (timestamps, IDs) |

### Common Anti-patterns

**1. RPC-style REST endpoints**

```
# Anti-pattern: verbs in URLs
POST /createUser
POST /deleteUser/123
POST /getUserById/123

# Correct: resource-oriented
POST   /users
DELETE /users/123
GET    /users/123
```

**2. Ignoring idempotency**

```
# Anti-pattern: POST without idempotency key
POST /charges  { "amount": 5000 }
# Network timeout → client retries → double charge

# Correct: require idempotency key for mutations
POST /charges
Idempotency-Key: idem_abc123
{ "amount": 5000 }
```

**3. Leaking internal implementation**

```json
// Anti-pattern: exposing database schema
{
  "user_id": 12345,
  "_id": "ObjectId(507f1f77bcf86cd799439011)",
  "password_hash": "bcrypt$...",
  "internal_flags": 0x0F
}

// Correct: curated response
{
  "id": "usr_abc123",
  "name": "Alice",
  "email": "alice@example.com"
}
```

**4. Using HTTP 200 for errors**

```json
// Anti-pattern
HTTP 200 OK
{ "success": false, "error": "User not found" }

// Correct
HTTP 404 Not Found
{ "error": { "code": "user_not_found", "message": "User not found" } }
```

**5. Chatty APIs (the N+1 client problem)**

```
# Anti-pattern: client makes N+1 requests
GET /orders/123                     → { items: [1, 2, 3] }
GET /items/1                        → { name: "Widget" }
GET /items/2                        → { name: "Gadget" }
GET /items/3                        → { name: "Doohickey" }

# Correct: embed related resources or support compound documents
GET /orders/123?include=items       → { items: [{ id: 1, name: "Widget" }, ...] }
```

**6. Breaking changes without versioning**

Renaming a field, changing a type, removing a field -- all without a version change. This breaks every consumer silently. The Stripe versioning pattern exists specifically to prevent this.

**7. Offset pagination on large, frequently-updated datasets**

At 10M rows, `OFFSET 9999980 LIMIT 20` scans 10M rows. Use cursor-based pagination from the start for any dataset that will grow unboundedly.

---

## Real-World Examples

### Stripe

- **Versioning**: Version change modules pattern (detailed above). The gold standard for API evolution.
- **Protocol**: REST + JSON for all public APIs. Exceptional documentation with runnable examples.
- **Idempotency**: `Idempotency-Key` header required for all POST requests. Keys are scoped to API key and expire after 24 hours.
- **Error handling**: Structured error objects with `type`, `code`, `message`, `param`, and `request_id`. Error types: `api_error`, `card_error`, `invalid_request_error`, `authentication_error`.
- **Pagination**: Cursor-based with `starting_after` and `ending_before` parameters.
- **Webhooks**: HMAC-signed payloads, retry with exponential backoff, event replay dashboard.

### Google

- **Internal**: gRPC for virtually all inter-service communication. Protocol Buffers as the universal serialization format.
- **Public**: REST APIs auto-generated from `.proto` files via gRPC-JSON transcoding. Published a comprehensive [API Design Guide](https://cloud.google.com/apis/design) that many companies adopt.
- **Versioning**: Major versions in URL path (`/v1/`, `/v2/`), minor changes are additive.
- **Long-running operations**: `operations.get` polling pattern for async tasks (e.g., training an ML model).

### GitHub

- **REST API** (v3): Traditional resource-oriented REST. Extensive use of hypermedia links (`_links`).
- **GraphQL API** (v4): Introduced to solve overfetching. Complex UI queries (showing a PR with comments, reviews, checks, and participants) went from 5-10 REST calls to a single GraphQL query.
- **Webhooks**: Event-driven integrations for CI/CD, bots, and automation. Signed with HMAC-SHA256.
- **Rate limiting**: 5,000 requests/hour for authenticated users, 60 for unauthenticated. GraphQL has a separate point-based cost system.

### Slack

- **Public API**: REST for workspace management, user operations, messaging.
- **Real-time**: WebSocket (via Socket Mode or RTM) for receiving events in real-time.
- **Internal**: gRPC for service-to-service communication.
- **Events API**: Webhook-based push of events to registered endpoints (alternative to WebSocket for server-side integrations).

### Figma

- **REST**: Standard CRUD for files, projects, teams.
- **WebSocket**: Real-time multiplayer collaboration -- cursor positions, selection state, design changes.
- **Plugin API**: Sandboxed JavaScript API for extending Figma. Shows how API design applies beyond HTTP.

### Twitter/X

- **Streaming API**: Real-time tweet delivery for filtered streams (originally long-polling HTTP, now SSE).
- **API v2**: Moved from REST to a more GraphQL-like "fields" and "expansions" model to reduce overfetching without full GraphQL.
- **Rate limiting**: Tiered rate limits (app-level and user-level), with detailed headers.

---

## Named Design Patterns

This building block is a core enabler for several [[07_building_blocks/building_blocks#Named Design Patterns|named design patterns]]:

### Real-Time Updates

API design determines how real-time data reaches clients. The choice between WebSocket and SSE shapes connection management, load balancing, and failure recovery. See [[07_building_blocks/building_blocks#Pattern 1 Real-Time Updates|Pattern 1]].

- **WebSocket**: For bidirectional real-time (collaborative editing, chat, gaming)
- **SSE**: For server-push real-time (notifications, live feeds, LLM streaming)
- **Snapshot + delta**: Initial state via REST, incremental updates via WebSocket/SSE

### Multi-Step Processes

Idempotency keys are the safety net that makes multi-step processes retryable. Without idempotency, a payment saga that fails midway cannot be safely retried. See [[07_building_blocks/building_blocks#Pattern 6 Multi-Step Processes|Pattern 6]].

- **Idempotency keys** on every mutating API call
- **Webhook delivery** for async step completion notifications
- **Correlation IDs** propagated through API calls for tracing

### Dealing with Contention

API-level optimistic concurrency control (ETags, version headers) prevents lost updates without database-level locking. See [[07_building_blocks/building_blocks#Pattern 2 Dealing with Contention|Pattern 2]].

- **ETag / If-Match** headers for optimistic concurrency
- **409 Conflict** response when version mismatch detected
- **Last-Writer-Wins** as the fallback when contention is rare

---

## Appears In Design Exercises

| Exercise | How API Design Is Used |
|----------|------------------------|
| [[08_high_level_design/01_figma_multiplayer\|01: Figma Multiplayer]] | WebSocket for real-time collaboration (cursor positions, design changes), REST for file CRUD operations |
| [[08_high_level_design/05_notification_system\|05: Notification System]] | SSE for live notification delivery, REST for notification preferences and history |
| [[08_high_level_design/07_llm_inference_platform\|07: LLM Inference Platform]] | SSE for streaming token generation, REST for model management and job submission |
| [[08_high_level_design/08_rag_enterprise_search\|08: RAG Enterprise Search]] | SSE for progressive/streaming search results, REST for document ingestion and index management |
| [[08_high_level_design/11_feature_flag_system\|11: Feature Flag System]] | SSE for real-time flag update propagation, REST for flag CRUD and targeting rules |
| [[08_high_level_design/17_payment_processing\|17: Payment Processing]] | Idempotency keys for charge safety, Stripe-style versioning, webhook design for async payment events |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | WebSocket for market data streaming and order book updates, REST for order placement and account management |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | WebSocket for real-time cell updates and cursor sharing, REST for document CRUD, OT/CRDT operation serialization format |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery Platform]] | Multi-role API surface (customer, restaurant, courier), real-time order tracking via SSE/WebSocket, idempotent order placement |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking System]] | Idempotent booking API (prevent double-purchase), ETag-based seat availability, rate-limited purchase endpoints during high-demand events |

---

## Connections

### Theory Modules

- **[[02_networking/03_application/application\|Module 02.03: Application Layer]]** -- HTTP protocol mechanics (methods, status codes, headers, content negotiation), TLS for API security, HTTP/2 features that enable gRPC and SSE
- **[[02_networking/02_transport/transport\|Module 02.02: Transport Layer]]** -- TCP connection lifecycle (relevant to WebSocket upgrade and connection pooling), HTTP/2 multiplexing (foundation for gRPC), flow control
- **[[04_distributed_systems/01_time_and_order/time_and_order\|Module 04.01: Time and Order]]** -- Ordering guarantees in event streams, idempotency key deduplication windows, version vectors for conflict detection

### Building Blocks

- **[[07_building_blocks/01_load_balancing\|01: Load Balancing]]** -- API gateway as the load balancing entry point, sticky sessions for WebSocket, L7 routing based on API path/version
- **[[07_building_blocks/02_caching\|02: Caching]]** -- HTTP cache headers (`Cache-Control`, `ETag`, `Last-Modified`), CDN caching of API responses, response caching at the gateway layer
- **[[07_building_blocks/03_message_queues\|03: Message Queues]]** -- Webhook delivery via queues, event-driven API patterns, fan-out for real-time updates behind WebSocket servers
- **[[07_building_blocks/08_rate_limiting\|08: Rate Limiting]]** -- API protection via rate limiting headers, per-client quotas, distributed rate limiting at the gateway
- **[[07_building_blocks/10_service_mesh\|10: Service Mesh]]** -- Inter-service API communication (gRPC), automatic retries, deadline propagation, mutual TLS

### Textbook References

- **"APIs as Infrastructure: Future-proofing with Versioning"** (Stripe Engineering Blog) -- The definitive source on Stripe's versioning pattern
- **Google API Design Guide** (cloud.google.com/apis/design) -- Comprehensive guide to resource-oriented API design, adopted widely across the industry
- **DDIA Ch. 4: Encoding and Evolution** -- Schema evolution, backward/forward compatibility, Protocol Buffers encoding
- **DDIA Ch. 11: Stream Processing** -- Event-driven architectures that depend on well-designed APIs for event delivery
- **TCP/IP Illustrated Vol. 1** -- HTTP protocol details, WebSocket upgrade mechanism, connection management
