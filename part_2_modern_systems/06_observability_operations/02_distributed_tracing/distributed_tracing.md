# Distributed Tracing

## What Is It?

In a monolithic application, debugging a slow request is straightforward: attach a profiler, look at the stack trace, find the bottleneck. In a microservices architecture, a single user request might touch 10, 20, or 50 services. The request hits the API gateway, which calls the auth service, which calls the user service, which queries PostgreSQL, which returns, and then the gateway calls the order service, which calls the inventory service and the payment service in parallel, and the payment service calls Stripe's API externally. When that request takes 3 seconds instead of 300 milliseconds, which service is responsible? Which call added the latency? Was it a sequential dependency that could be parallelized, or an N+1 query pattern hiding inside a fan-out?

Distributed tracing solves this by assigning a unique **trace ID** to every request at the edge and propagating it through every service the request touches. Each service records a **span** — a named, timed operation with metadata — and reports it to a tracing backend. The backend reconstructs the full request path from the collected spans, producing a **trace**: a directed acyclic graph of causally related operations that shows exactly what happened, in what order, for how long, and where errors occurred.

The concept originated at Google in the **Dapper** paper (2010), which established that tracing must be always-on, low-overhead (<0.1% performance impact), and application-transparent. Twitter built **Zipkin** as an open-source implementation. Uber built **Jaeger** to trace across 4000+ microservices. Today, **OpenTelemetry** has emerged as the vendor-neutral standard for instrumentation, and understanding it is a baseline expectation for any staff-level backend engineer.

Distributed tracing is the bridge between "we know something is slow" (metrics) and "we know exactly why it's slow" (debugging). It directly connects to [[../01_monitoring_metrics/monitoring_metrics|monitoring]] (the RED method's Duration dimension is where tracing shines), [[../04_production_debugging/production_debugging|production debugging]] (traces are the primary tool for diagnosing distributed latency), and every design exercise in [[../../part_4_design_practice/08_high_level_design/high_level_design|Module 08]] (every distributed system needs tracing).

## How It Works

### Trace, Span, and Context Propagation

A **trace** represents the entire journey of a single request through a distributed system. It is identified by a globally unique **trace ID** (typically a 128-bit random value). Within a trace, each operation is represented by a **span**. Spans have their own **span ID** and reference their **parent span ID** to form a tree.

```
Trace Structure (Conceptual):

Trace ID: 4bf92f3577b34da6a3ce929d0e0e4736

   Span A (API Gateway)          span_id: a1b2c3
   ├── Span B (Auth Service)     span_id: d4e5f6   parent: a1b2c3
   │   └── Span C (Redis Lookup) span_id: 789abc   parent: d4e5f6
   ├── Span D (Order Service)    span_id: def012   parent: a1b2c3
   │   ├── Span E (Inventory)    span_id: 345678   parent: def012
   │   └── Span F (Payment)      span_id: 9abcde   parent: def012
   │       └── Span G (Stripe)   span_id: f01234   parent: 9abcde
   └── Span H (Response Build)   span_id: 567890   parent: a1b2c3
```

Context propagation is how the trace ID and parent span ID travel from one service to the next. The two dominant standards are:

**W3C Trace Context** (current standard):
```
HTTP Headers:
  traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
               ^^  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^  ^^^^^^^^^^^^^^^^  ^^
               |            trace-id                     parent-id    flags
            version                                                (sampled=01)

  tracestate: congo=t61rcWkgMzE,rojo=00f067aa0ba902b7
              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
              vendor-specific key=value pairs
              (allows multi-vendor propagation)
```

**B3 Format** (Zipkin legacy, still widely used):
```
HTTP Headers:
  X-B3-TraceId:      4bf92f3577b34da6a3ce929d0e0e4736
  X-B3-SpanId:       00f067aa0ba902b7
  X-B3-ParentSpanId: d4e5f6abcdef0123
  X-B3-Sampled:      1
  X-B3-Flags:        0

  Or single-header format:
  b3: 4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-1-d4e5f6abcdef0123
```

**gRPC metadata** propagation works the same way but uses gRPC metadata fields instead of HTTP headers. The `grpc-trace-bin` header carries binary-encoded trace context.

When a service receives an incoming request, the tracing SDK:
1. Extracts the trace context from incoming headers
2. Creates a new span with the extracted trace ID and sets the incoming span ID as the parent
3. When making outgoing calls, injects the trace context (with the new span ID as parent) into outgoing headers
4. Reports the completed span to the tracing backend

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
sequenceDiagram
    participant Client
    participant Gateway as API Gateway
    participant Auth as Auth Service
    participant Order as Order Service
    participant DB as PostgreSQL

    Client->>Gateway: GET /orders/123
    Note over Gateway: Generate trace_id=abc123<br/>Create span_id=s1

    Gateway->>Auth: GET /verify<br/>traceparent: 00-abc123-s1-01
    Note over Auth: Extract trace_id=abc123<br/>Create span_id=s2, parent=s1

    Auth-->>Gateway: 200 OK (verified)
    Note over Auth: Report span s2 to collector

    Gateway->>Order: GET /orders/123<br/>traceparent: 00-abc123-s1-01
    Note over Order: Extract trace_id=abc123<br/>Create span_id=s3, parent=s1

    Order->>DB: SELECT * FROM orders<br/>traceparent: 00-abc123-s3-01
    Note over DB: Create span_id=s4, parent=s3

    DB-->>Order: Row data
    Order-->>Gateway: 200 OK (order data)
    Gateway-->>Client: 200 OK

    Note over Gateway: Report span s1 to collector
    Note over Order: Report span s3 to collector
```

### Span Anatomy

A span is the fundamental unit of work in a trace. Here is the complete anatomy:

```
Span:
┌───────────────────────────────────────────────────────────────┐
│  Trace ID:     4bf92f3577b34da6a3ce929d0e0e4736              │
│  Span ID:      00f067aa0ba902b7                               │
│  Parent Span:  d4e5f6abcdef0123                               │
│  Operation:    "GET /api/v2/orders/{id}"                      │
│  Service:      "order-service"                                │
│  Start Time:   2025-03-15T14:22:03.847Z                      │
│  End Time:     2025-03-15T14:22:03.982Z                      │
│  Duration:     135ms                                          │
│  Status:       OK                                             │
│                                                               │
│  Attributes (key-value metadata):                             │
│  ├── http.method       = "GET"                                │
│  ├── http.url          = "/api/v2/orders/ord_91827"           │
│  ├── http.status_code  = 200                                  │
│  ├── http.route        = "/api/v2/orders/{id}"                │
│  ├── net.peer.name     = "order-service.prod.svc.cluster"     │
│  ├── net.peer.port     = 8080                                 │
│  ├── db.system         = "postgresql"                         │
│  ├── db.statement      = "SELECT * FROM orders WHERE id=$1"   │
│  ├── db.name           = "orders_production"                  │
│  ├── enduser.id        = "user_44821"                         │
│  └── deployment.env    = "production"                         │
│                                                               │
│  Events (timestamped logs within the span):                   │
│  ├── [T+0ms]   "Received request"                             │
│  ├── [T+12ms]  "Cache miss for order ord_91827"               │
│  ├── [T+15ms]  "Executing database query"                     │
│  ├── [T+89ms]  "Database returned 1 row"                      │
│  └── [T+133ms] "Serialized response (2.1 KB)"                 │
│                                                               │
│  Links (connections to other traces):                         │
│  └── linked_trace: 7a8b9c0d... (batch job that created order) │
│                                                               │
│  Resource (process-level metadata):                           │
│  ├── service.name     = "order-service"                       │
│  ├── service.version  = "v2.14.3"                             │
│  ├── host.name        = "ip-10-0-42-17"                       │
│  ├── k8s.pod.name     = "order-service-7b9f4d-x2kp1"         │
│  └── k8s.namespace    = "production"                          │
└───────────────────────────────────────────────────────────────┘
```

**Semantic conventions** are standardized attribute names defined by OpenTelemetry. Using `http.method` instead of `httpMethod` or `method` enables cross-service analysis. Key conventions:

| Domain | Key Attributes |
|--------|---------------|
| **HTTP** | `http.method`, `http.status_code`, `http.route`, `http.url` |
| **Database** | `db.system`, `db.statement`, `db.name`, `db.operation` |
| **RPC/gRPC** | `rpc.system`, `rpc.method`, `rpc.service` |
| **Messaging** | `messaging.system`, `messaging.destination`, `messaging.operation` |
| **Exception** | `exception.type`, `exception.message`, `exception.stacktrace` |

### How Traces Are Constructed

In a distributed system, spans arrive at the tracing backend out of order and from different services. The backend reconstructs the trace by joining spans on the trace ID and building the parent-child tree using span IDs.

```
How a Trace Is Assembled:

1. Spans arrive independently from each service:

  From API Gateway:    {trace: abc, span: s1, parent: -,  op: "GET /orders"}
  From Auth Service:   {trace: abc, span: s2, parent: s1, op: "verify_token"}
  From Order Service:  {trace: abc, span: s3, parent: s1, op: "get_order"}
  From Redis:          {trace: abc, span: s4, parent: s2, op: "GET auth:tok_x"}
  From PostgreSQL:     {trace: abc, span: s5, parent: s3, op: "SELECT orders"}
  From Cache:          {trace: abc, span: s6, parent: s3, op: "GET order:123"}

2. Backend groups by trace_id, builds tree from parent references:

  s1 (GET /orders)
  ├── s2 (verify_token)
  │   └── s4 (GET auth:tok_x)
  └── s3 (get_order)
      ├── s6 (GET order:123)  <-- cache check first
      └── s5 (SELECT orders)  <-- cache miss, query DB

3. Backend computes timeline from start/end timestamps:

  Time ──────────────────────────────────────────────>
  0ms                                              250ms

  s1 |================================================|  250ms
  s2 |==========|                                        45ms
  s4    |=====|                                          22ms
  s3              |==================================|   195ms
  s6              |===|                                  12ms
  s5                   |=========================|       168ms
```

**Incomplete traces** are common in production. Spans can be lost due to:
- Sampling decisions (a child service decided not to sample)
- Network failures (span couldn't be reported)
- Service crashes (span never completed)
- Clock skew (parent appears to end before child starts)

The tracing backend must handle all of these gracefully. Jaeger and Tempo show incomplete traces with visual indicators for missing spans.

### Sampling Strategies

Storing every span for every request is prohibitively expensive at scale. A service handling 100,000 requests per second, generating 10 spans per request, at 1 KB per span, produces **1 GB/s** of trace data. That is 86 TB per day. Sampling is the solution.

```
Sampling Decision Point Comparison:

HEAD-BASED SAMPLING (decide at entry point):

  Request arrives ─── Flip coin (1%) ─── Sample? ───┬── YES: propagate sampled=1
                                                     │        all downstream spans collected
                                                     └── NO:  propagate sampled=0
                                                              no spans collected anywhere

  Pros: Simple, consistent, zero buffering cost
  Cons: Misses interesting traces (errors, slow requests)
        A 1% sample rate means you lose 99% of error traces

────────────────────────────────────────────────────────────────

TAIL-BASED SAMPLING (decide after trace completes):

  Request arrives ─── Collect ALL spans ─── Trace complete? ───┐
                                                                │
                      ┌─────────────────────────────────────────┘
                      │
                      v
              Evaluate trace: ─── Error?   ──── YES: KEEP
                              ├── Slow?    ──── YES: KEEP
                              ├── Outlier? ──── YES: KEEP
                              └── Normal?  ──── Sample at 1%

  Pros: Captures ALL errors, ALL slow traces, ALL outliers
  Cons: Must buffer ALL spans until trace completes
        Requires a collector layer (memory + processing cost)
        Trace "completion" detection is non-trivial

────────────────────────────────────────────────────────────────

ADAPTIVE / ERROR-BASED SAMPLING:

  Rules engine:
    - status=ERROR           → 100% capture
    - duration > p99         → 100% capture
    - user.tier=premium      → 10% capture
    - endpoint=/health       → 0.01% capture
    - everything else        → 1% capture

  Pros: Best signal-to-noise ratio
  Cons: Complex configuration, requires knowing your traffic patterns
        Different rules per service/endpoint
```

**Storage cost comparison at 100K req/s, 10 spans/req:**

| Strategy | Spans Stored/s | Daily Storage | Monthly Cost (est.) |
|----------|---------------|---------------|-------------------|
| 100% (no sampling) | 1,000,000 | ~86 TB | $50,000+ |
| Head-based 1% | 10,000 | ~860 GB | $500 |
| Tail-based (errors + 1% normal) | ~25,000 | ~2.1 TB | $1,200 |
| Adaptive | ~30,000 | ~2.6 TB | $1,500 |

### OpenTelemetry Architecture

OpenTelemetry (OTel) is the vendor-neutral, open-source observability framework that has become the de facto standard for instrumentation. It is the second most active CNCF project after Kubernetes, with contributions from Datadog, Honeycomb, Lightstep, Google, Microsoft, and dozens of other organizations.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Application (Your Code)"
        API["OTel API<br/>(stable interfaces)"]
        SDK["OTel SDK<br/>(implementation)"]
        AUTO["Auto-Instrumentation<br/>(HTTP, gRPC, DB drivers)"]
        MANUAL["Manual Spans<br/>(business logic)"]

        AUTO --> SDK
        MANUAL --> API
        API --> SDK
    end

    subgraph "SDK Internals"
        SP["Span Processor<br/>(batch, simple)"]
        SAMP["Sampler<br/>(head-based)"]
        EXP["Exporter<br/>(OTLP, Jaeger, Zipkin)"]

        SDK --> SP
        SDK --> SAMP
        SP --> EXP
    end

    subgraph "OTel Collector"
        REC["Receivers<br/>(OTLP, Jaeger,<br/>Zipkin, Prometheus)"]
        PROC["Processors<br/>(batch, filter,<br/>tail sampling,<br/>attribute enrichment)"]
        EXPRT["Exporters<br/>(OTLP, Jaeger,<br/>Tempo, vendor)"]

        REC --> PROC
        PROC --> EXPRT
    end

    EXP -->|"OTLP<br/>(gRPC/HTTP)"| REC

    subgraph "Backends"
        JAEG["Jaeger"]
        TEMPO["Grafana Tempo"]
        DD["Datadog"]
        HC["Honeycomb"]
        XRAY["AWS X-Ray"]
    end

    EXPRT --> JAEG
    EXPRT --> TEMPO
    EXPRT --> DD
    EXPRT --> HC
    EXPRT --> XRAY
```

**The four OTel components:**

| Component | What It Does | Stability |
|-----------|-------------|-----------|
| **API** | Provides stable interfaces for creating spans, recording metrics, emitting logs. Your instrumentation code depends ONLY on this. | Stable |
| **SDK** | Implements the API. Configures samplers, span processors, and exporters. This is what you configure at startup. | Stable (traces), Stable (metrics) |
| **Collector** | Standalone process that receives, processes, and exports telemetry. Can run as a sidecar (per-pod) or gateway (per-cluster). | Stable |
| **OTLP** | The wire protocol for transmitting telemetry data. Supports gRPC and HTTP/protobuf. All major vendors accept OTLP. | Stable |

**Auto-instrumentation vs manual spans:**

```python
# Auto-instrumentation: zero code changes
# The OTel SDK automatically wraps HTTP clients, DB drivers, gRPC channels
# You get spans for every outgoing HTTP call, every DB query, every gRPC call
# Example: Flask auto-instrumentation adds spans for every route handler

# pip install opentelemetry-instrumentation-flask
# opentelemetry-instrument python app.py
# That's it. Every Flask route now generates spans.

# ───────────────────────────────────────────────────

# Manual instrumentation: for business logic spans
from opentelemetry import trace

tracer = trace.get_tracer("order-service")

def process_order(order_id: str) -> Order:
    with tracer.start_as_current_span("process_order") as span:
        span.set_attribute("order.id", order_id)

        # Validate order
        with tracer.start_as_current_span("validate_order"):
            order = validate(order_id)
            span.set_attribute("order.total_cents", order.total)

        # Check inventory (this becomes a child span)
        with tracer.start_as_current_span("check_inventory"):
            available = check_stock(order.items)
            if not available:
                span.set_status(StatusCode.ERROR, "Out of stock")
                span.record_exception(OutOfStockError(order_id))
                raise OutOfStockError(order_id)

        # Charge payment
        with tracer.start_as_current_span("charge_payment") as pay_span:
            pay_span.set_attribute("payment.provider", "stripe")
            charge(order)

        return order
```

**The key advantage of OTel**: instrument your code once, then change backends by swapping the exporter configuration. Moving from Jaeger to Datadog or from Datadog to Honeycomb requires zero code changes to your application -- only a configuration change in the Collector or SDK exporter.

### How to Read a Trace Waterfall

Reading a trace waterfall is a **critical practical skill** that interviewers test directly. A waterfall diagram shows every span in a trace laid out on a timeline, with nesting indicating parent-child relationships. Here is how to read one.

**Example scenario**: A user calls `GET /api/v2/feed` to load their social media feed. The request is slow (1200ms instead of the expected 200ms). The trace waterfall shows:

```
Trace: GET /api/v2/feed     Trace ID: 7a8b9c0d1e2f...     Duration: 1247ms
User: user_44821             Service: api-gateway            Status: OK (200)

Service            Operation                Start   Duration  Status
──────────────────────────────────────────────────────────────────────────

api-gateway        GET /api/v2/feed          0ms    1247ms    OK
│
├─ auth-service    POST /verify              3ms      47ms    OK
│  │
│  └─ redis        GET session:tok_abc       8ms      18ms    OK
│
├─ user-service    GET /users/44821         55ms      89ms    OK
│  │
│  └─ postgresql   SELECT * FROM users      62ms      71ms    OK
│                  WHERE id = 44821
│
├─ feed-service    GET /feed/44821         148ms    1062ms    OK     <<<
│  │
│  ├─ redis        GET feed:44821          155ms      11ms    OK     (cache miss)
│  │
│  ├─ postgresql   SELECT p.*, u.name      172ms     203ms    OK
│  │               FROM posts p
│  │               JOIN users u ON ...
│  │               WHERE p.user_id IN (
│  │                 SELECT followed_id
│  │                 FROM follows
│  │                 WHERE follower_id=44821
│  │               ) ORDER BY p.created_at
│  │               LIMIT 50
│  │
│  ├─ media-svc    GET /media/batch         380ms    412ms    OK     <<<
│  │  │
│  │  ├─ s3        GetObject img_001.jpg    388ms     45ms    OK
│  │  ├─ s3        GetObject img_002.jpg    390ms     52ms    OK
│  │  ├─ s3        GetObject img_003.jpg    389ms     48ms    OK
│  │  │  ... (47 more S3 calls) ...
│  │  └─ s3        GetObject img_050.jpg    392ms     41ms    OK
│  │
│  ├─ enrich-svc   POST /enrich            798ms    389ms    OK     <<<
│  │  │
│  │  ├─ postgresql SELECT * FROM likes     805ms     32ms    OK
│  │  │             WHERE post_id = 'p_001'
│  │  ├─ postgresql SELECT * FROM likes     840ms     29ms    OK
│  │  │             WHERE post_id = 'p_002'
│  │  ├─ postgresql SELECT * FROM likes     872ms     31ms    OK
│  │  │             WHERE post_id = 'p_003'
│  │  │  ... (47 more individual queries) ...                        <<<
│  │  └─ postgresql SELECT * FROM likes    1150ms     34ms    OK
│  │               WHERE post_id = 'p_050'
│  │
│  └─ redis        SET feed:44821          1195ms     12ms    OK     (cache set)
│
└─ analytics       POST /events            1210ms     30ms    OK     (async, fire-and-forget)


Time ────────────────────────────────────────────────────────────────────>
0ms    100    200    300    400    500    600    700    800    900   1000  1100  1200
│       │      │      │      │      │      │      │      │      │     │     │     │
|=======|=======|======|======|======|======|======|======|======|=====|=====|=====|
|AUTH   |                                                                          |
|███|   |                                                                          |
|  USER |                                                                          |
|  |████|                                                                          |
|       |  FEED SERVICE                                                            |
|       |  |███████████████████████████████████████████████████████████████████|    |
|       |  |CACHE|                                                            |    |
|       |  |█|   |                                                            |    |
|       |  |  DB QUERY (feed posts)                                           |    |
|       |  |  |████████████|                                                  |    |
|       |  |              MEDIA SERVICE (S3 fan-out)                           |    |
|       |  |              |██████████████████████████|                         |    |
|       |  |                                         ENRICH (N+1 queries!)    |    |
|       |  |                                         |████████████████████|   |    |
|       |  |                                                              |SET|    |
|       |  |                                                                  |EVT |
```

**Step-by-step analysis of this trace:**

**1. Identify the critical path.**
The critical path is the longest chain of sequential dependencies. Here:
- `api-gateway` (1247ms total)
  - `auth-service` (47ms) -- **sequential, must complete before feed**
  - `user-service` (89ms) -- **sequential, must complete before feed**
  - `feed-service` (1062ms) -- **this is the bottleneck** (85% of total time)
  - `analytics` (30ms) -- **async, not on critical path**

**2. Spot sequential vs parallel calls.**
`auth-service` and `user-service` are called sequentially (user-service starts at 55ms, after auth completes at 50ms). Could these be parallelized? Auth check and user profile fetch are independent. Parallelizing them would save ~45ms.

**3. Find unexpected latency.**
The `feed-service` at 1062ms is the dominant cost. Breaking it down:
- Cache check: 11ms (fast, but it's a miss)
- DB query: 203ms (the `IN (SELECT ...)` subquery is expensive -- consider denormalization)
- Media service: 412ms (S3 fan-out for 50 images)
- Enrich service: 389ms (loading likes for each post)
- Cache set: 12ms

**4. Identify the N+1 query pattern.**
The `enrich-svc` makes **50 individual database queries** (one per post) to load like counts. Each query takes ~30ms, but they execute sequentially, totaling 389ms. This is a classic **N+1 query** problem. The fix: batch the query into `SELECT post_id, COUNT(*) FROM likes WHERE post_id IN ($1, $2, ..., $50) GROUP BY post_id` -- a single query that takes ~35ms instead of 50 queries taking 389ms.

**5. Understand fan-out and fan-in.**
The `media-svc` fans out to 50 S3 GetObject calls. These run in parallel (they all start within 4ms of each other), but the span still takes 412ms because it must wait for the slowest S3 response. The question to ask: do we need all 50 images resolved before returning? Could we return URLs and let the client fetch images lazily?

**6. Calculate the improvement.**
After fixing N+1 queries and parallelizing auth/user:
- Auth + User: 89ms (parallel) instead of 136ms (sequential). Saves ~47ms.
- Enrich: ~35ms (batched) instead of 389ms. Saves ~354ms.
- New total: ~1247 - 47 - 354 = ~846ms
- Further: if media URLs are returned instead of fetched, save another ~400ms.
- Optimized total: ~446ms (64% improvement)

**Common patterns to look for in trace waterfalls:**

```
PATTERN 1: Sequential calls that should be parallel

  Bad:  |████|         (service A)
              |████|   (service B, waits for A)
                    |████| (service C, waits for B)
        Total: 3x

  Good: |████|         (service A)
        |████|         (service B, parallel)
        |████|         (service C, parallel)
        Total: 1x

────────────────────────────────────────────────────

PATTERN 2: N+1 queries

  Bad:  |█|            (query 1)
          |█|          (query 2)
            |█|        (query 3)
              ...      (N more queries)
        Total: N * single_query_time

  Good: |████|         (single batch query)
        Total: ~1 * single_query_time

────────────────────────────────────────────────────

PATTERN 3: Fan-out amplification

  Bad:  |█████████████████████████████████|  (wait for slowest of 100 calls)
        └── 100 downstream calls, p99 tail latency dominates

  Fix:  Set aggressive timeouts, return partial results,
        or cap fan-out width (paginate)

────────────────────────────────────────────────────

PATTERN 4: Unnecessary synchronous calls

  Bad:  |████████████████████|  (main request, includes logging call)
        |  |████|              (sync call to audit-service)

  Good: |██████████████|       (main request, audit is async)
        |              └── async fire-and-forget to audit-service

────────────────────────────────────────────────────

PATTERN 5: Missing cache — cold start

  First request:  |██████████████████████████████|  (DB query: 200ms)
  Second request: |████|                            (cache hit: 15ms)
  After TTL:      |██████████████████████████████|  (cache expired, DB again)

  Fix: Cache warming, stale-while-revalidate pattern

────────────────────────────────────────────────────

PATTERN 6: Retry storms

  |██ FAIL|                          (first attempt, service returns 500)
          |██ FAIL|                  (retry 1)
                  |██ FAIL|          (retry 2)
                          |████ OK|  (retry 3, succeeds)
  Total: 4x single call latency

  Fix: Exponential backoff, circuit breakers, retry budgets
```

### Trace Data Flow Architecture

In production, trace data flows through multiple stages from generation to query:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Application Layer"
        APP1["Service A<br/>(OTel SDK)"]
        APP2["Service B<br/>(OTel SDK)"]
        APP3["Service C<br/>(OTel SDK)"]
    end

    subgraph "Collection Layer"
        AGENT1["OTel Collector<br/>(sidecar / DaemonSet)"]
        AGENT2["OTel Collector<br/>(sidecar / DaemonSet)"]
        GW["OTel Collector<br/>(Gateway Mode)<br/>Tail sampling, enrichment"]
    end

    subgraph "Transport Layer"
        KAFKA["Kafka<br/>Topic: spans-raw"]
    end

    subgraph "Storage Layer"
        IDX["Index<br/>(Elasticsearch / Cassandra)<br/>trace_id, service, operation,<br/>tags, duration"]
        OBJ["Object Storage<br/>(S3 / GCS)<br/>Full span data,<br/>columnar format"]
    end

    subgraph "Query Layer"
        QRY["Query Service<br/>(Jaeger Query / Tempo)"]
        UI["Trace UI<br/>(Jaeger UI / Grafana)"]
    end

    APP1 --> AGENT1
    APP2 --> AGENT1
    APP3 --> AGENT2

    AGENT1 --> GW
    AGENT2 --> GW

    GW -->|"tail-sampled spans"| KAFKA

    KAFKA --> IDX
    KAFKA --> OBJ

    IDX --> QRY
    OBJ --> QRY
    QRY --> UI
```

**The two-tier storage pattern** (used by Jaeger and Tempo): an index tier (Elasticsearch or Cassandra) stores span metadata for fast lookup by trace ID, service name, operation, tags, and duration range. An object storage tier (S3, GCS) stores the full span data in a columnar format for cost efficiency. Grafana Tempo takes this further by using only object storage with a lightweight index, reducing cost at the expense of query flexibility.

## Production Reality

### Uber Jaeger

Jaeger was built at Uber starting in 2015 to trace requests across 4000+ microservices. It became a CNCF graduated project in 2019. Uber processes **billions of spans per day** through Jaeger.

**Architecture decisions that matter:**
- **Pull-based agent model**: Each host runs a Jaeger agent that receives spans over UDP from applications and batches them to the collector. UDP is chosen because it is fire-and-forget -- a slow or unavailable collector does not block application requests.
- **Adaptive sampling**: Jaeger implements rate-limiting sampling per service per endpoint. Instead of "sample 1% of everything," it guarantees a minimum number of traces per endpoint per time window, ensuring low-traffic endpoints are still represented.
- **Cassandra and Elasticsearch backends**: Jaeger supports both. Cassandra is chosen for write-heavy workloads (Uber's scale). Elasticsearch is chosen for richer query capabilities (search by tag values). At Uber, the Cassandra cluster for traces is one of their largest.
- **Spark-based dependency analysis**: Jaeger runs Spark jobs over stored traces to build service dependency graphs. This is how Uber visualizes which services depend on which other services -- a critical operational tool when you have 4000+ services.

**Key lesson from Uber**: Tracing is not just a debugging tool. It is a **service dependency mapping tool**, a **capacity planning tool**, and a **migration safety tool** (verify that the new service handles the same traffic patterns as the old one).

### Google Dapper

The 2010 Dapper paper established the foundational concepts of distributed tracing and set the design constraints that every subsequent system has followed:

- **Always-on, low-overhead**: Dapper had to run on every Google service with less than 0.1% performance overhead. This ruled out approaches that required significant per-request computation. The result: lightweight context propagation through thread-local storage and asynchronous span reporting.
- **Application-transparent**: Developers should not need to modify their code to get basic tracing. Dapper achieved this by instrumenting Google's common RPC framework (Stubby, the predecessor to gRPC) and storage libraries. When your service makes an RPC call, the trace context is automatically propagated.
- **Trace-span-parentSpan model**: Dapper introduced the three-ID model (trace ID, span ID, parent span ID) that every tracing system still uses. Annotations (arbitrary key-value data on spans) were also introduced here.
- **Sampling**: Dapper sampled 1 in 1024 requests at Google's scale, which was sufficient to capture representative traces while keeping storage costs manageable. The paper noted that adaptive sampling (higher rates for rare or error traces) would be beneficial but was left as future work.

**Dapper's direct descendants:**
- **Zipkin** (Twitter, 2012): Open-source, Java-based, introduced the B3 propagation format
- **Jaeger** (Uber, 2015): Open-source, Go-based, introduced adaptive sampling
- **OpenTelemetry** (CNCF, 2019): Merged OpenTracing + OpenCensus, standardized the API

### Netflix Edgar

Netflix's Edgar is built on top of their Atlas telemetry platform and represents a different philosophy: the value of tracing is not in storing spans, it is in **making traces useful for debugging**.

**Edgar's key innovations:**
- **Customer-centric tracing**: Edgar links traces to specific Netflix customer sessions. When a customer reports "the show wouldn't play," an engineer can look up that customer's traces and see exactly which microservice call failed, what error code was returned, and what the network conditions were.
- **Play-specific trace aggregation**: Netflix traces every "play" event (user presses play on a title). Edgar aggregates these traces to show: device type, CDN edge, DRM check, manifest fetch, first-byte time. When a new device launch causes play failures, Edgar shows the pattern immediately.
- **Selective deep tracing**: Instead of sampling all traces uniformly, Edgar can enable "deep tracing" for specific customer segments, device types, or geographic regions. Investigating a problem with Samsung TVs in Brazil? Enable deep tracing for that segment.

**Key lesson from Netflix**: The hardest part of tracing is not collecting spans. It is building the query and visualization layer that lets engineers actually find the trace they need and understand it quickly. Netflix invests heavily in the "last mile" of trace usability.

### AWS X-Ray and Google Cloud Trace

Cloud provider tracing services lower the barrier to entry dramatically:

**AWS X-Ray:**
- Auto-instruments Lambda functions, API Gateway, DynamoDB, SQS, SNS, and other AWS services
- No code changes needed for AWS-to-AWS calls
- The `X-Amzn-Trace-Id` header propagates automatically through AWS services
- **Limitation**: X-Ray's query language is limited compared to Jaeger or Honeycomb. Finding traces by arbitrary tag values requires additional indexing. Vendor lock-in is the primary risk.

**Google Cloud Trace:**
- Auto-instruments App Engine, Cloud Functions, Cloud Run
- Integrates with Google's SRE tooling (Error Reporting, Cloud Logging)
- Supports OpenTelemetry OTLP ingestion natively
- **Limitation**: Same vendor lock-in concern. If you move off GCP, your tracing instrumentation needs to change.

**The pragmatic approach**: Use OpenTelemetry for instrumentation (vendor-neutral), then export to your cloud provider's tracing service. If you migrate clouds later, you swap the exporter, not the instrumentation.

### The Sampling Debate

This is one of the most actively debated topics in the observability community:

**The "sample everything" camp (Honeycomb, Charity Majors):**
- Argument: You cannot know in advance which trace will be interesting. The trace you did not sample is the one that would have explained the outage.
- Honeycomb's approach: Store 100% of traces but use **dynamic sampling** -- send all events, but enrich high-value events with more detail. Use columnar storage (like ClickHouse-inspired engines) to make querying over the full dataset fast.
- Cost: Significantly more expensive, but Honeycomb argues the debugging time saved pays for it.

**The "smart sampling" camp (Jaeger, Tempo, most large orgs):**
- Argument: At Uber's scale (billions of spans/day), storing everything is not economically feasible. Smart sampling (tail-based, error-biased, adaptive) captures the traces that matter.
- Grafana Tempo's approach: Use object storage (S3) for trace data, keep only a minimal index. Storage is cheap; the expensive part is indexing. Tail-based sampling in the OTel Collector buffers traces and only forwards interesting ones.
- Jaeger's approach: Adaptive rate-limiting per service per endpoint. Guarantee N traces/minute for every endpoint, even low-traffic ones.

**The practical reality at most companies:**
- Startups (< 100 services): Store 100% with Honeycomb or Datadog. The cost is manageable and the debugging value is high.
- Mid-size (100-1000 services): Tail-based sampling at 5-10% with 100% error capture. Use Tempo or Jaeger with Kafka as the transport.
- Hyperscale (1000+ services): Adaptive sampling with per-endpoint rate limits. Uber, Google, and Meta all sample aggressively and rely on aggregated metrics for the "big picture," using traces for drill-down only.

### OpenTelemetry Adoption

OpenTelemetry has won the instrumentation standardization war. The trajectory:

```
2010: Google Dapper paper
2012: Twitter open-sources Zipkin
2015: Uber open-sources Jaeger
2016: CNCF creates OpenTracing (standard API, multiple implementations)
2018: Google creates OpenCensus (standard API + SDK, auto-instrumentation)
2019: OpenTracing + OpenCensus merge into OpenTelemetry
2021: OTel Tracing reaches stable (GA) status
2023: OTel Metrics reaches stable status
2024: OTel Logs reaches stable status
2025: OTel Profiling in development
```

**Why OTel won:**
- **Vendor neutrality**: Instrument once, export to any backend (Jaeger, Tempo, Datadog, Honeycomb, New Relic, Dynatrace)
- **Auto-instrumentation**: For most languages, add a dependency and a few lines of config. HTTP clients, database drivers, gRPC channels, message queue clients -- all instrumented automatically.
- **Unified telemetry**: Traces, metrics, and logs with the same SDK, same context propagation, same semantic conventions. Correlating a trace with the metrics and logs from the same request is built-in.
- **Industry backing**: Every major observability vendor supports OTLP ingestion. Kubernetes, Envoy, and most CNCF projects ship with OTel instrumentation.

**The practical migration path** for teams currently using vendor-specific SDKs (Datadog's `dd-trace`, New Relic's agent):
1. Add OTel SDK alongside existing instrumentation (dual-emit)
2. Validate that OTel spans match vendor spans
3. Switch to OTel SDK as primary, remove vendor SDK
4. Now you can switch backends without code changes

### Context Propagation Challenges

Context propagation is straightforward for synchronous HTTP/gRPC calls. It becomes significantly harder in these real-world scenarios:

**Cross-language propagation:**
A request flows Go (API gateway) -> Python (ML inference) -> Java (data service) -> Rust (cache layer). Each language has its own OTel SDK with its own span lifecycle management. The W3C `traceparent` header standardizes the wire format, but each SDK implements context extraction and injection differently. Bug class: a Python service running an older OTel SDK version generates 64-bit trace IDs while the Go service expects 128-bit. The trace breaks.

**Async message queues (Kafka, SQS, RabbitMQ):**
When Service A publishes a message to Kafka and Service B consumes it 30 seconds later, how do you propagate the trace context? The answer: inject the trace context into message headers (Kafka supports headers since 0.11). But now the trace has a 30-second gap, and the consumer creates a new span that is a child of the producer's span. The trace waterfall shows a gap, which is correct but confusing. OTel recommends using **span links** instead of parent-child for async messaging: the consumer span links to the producer span rather than being a child of it.

```
Synchronous trace (HTTP):

  Producer Span  |████████████████████|
  Consumer Span       |█████████|          (child, overlapping)

Asynchronous trace (Kafka):

  Producer Span  |████|
                      ... 30 seconds pass (message in Kafka) ...
  Consumer Span                              |█████████|
                                             (linked, not child)
```

**Batch processing:**
A Spark job processes 1 million records from a Kafka topic. What does a "trace" mean? You cannot create one trace per record (1M traces per batch). The practical approach:
- One trace per batch job execution
- Spans for each stage (read, transform, write)
- Sample individual record-level spans (e.g., trace 0.01% of records through the full pipeline)
- Use **span links** to connect batch job traces to the original request traces that produced the records

**Serverless functions (AWS Lambda, Cloud Functions):**
Cold starts create artificial latency in traces. The function init (loading dependencies, connecting to databases) is not part of the business logic but shows up as span duration. OTel's Lambda layer handles this by separating the init span from the handler span.

## Complexity / Performance Summary

| Metric | Value | Notes |
|--------|-------|-------|
| **Span creation overhead** | 1-5 microseconds | OTel SDK, thread-local context |
| **Context propagation overhead** | < 1 microsecond | Header injection/extraction |
| **Span export overhead (async batch)** | ~0 on request path | Batched, exported async via gRPC |
| **Span size (storage)** | 500 bytes - 5 KB | Depends on attributes and events |
| **Typical head-based sampling rate** | 0.1% - 10% | Depends on traffic volume |
| **Tail-based collector memory** | 1-10 GB per collector | Must buffer all spans for pending traces |
| **Trace lookup latency (Jaeger/Tempo)** | 50-500ms | By trace ID, indexed |
| **Trace search latency (by tags)** | 1-30 seconds | Full index scan on Elasticsearch |
| **Storage cost at 100K spans/s** | ~8.6 TB/day (unsampled) | ~$500-5000/month with sampling |
| **Trace completeness SLO** | 95-99% | Some spans always lost (UDP, crashes) |
| **Maximum practical trace depth** | 50-100 spans | Deeper traces are hard to visualize |
| **Context propagation formats** | W3C Trace Context (standard), B3 (Zipkin legacy) | W3C is the future |

**Performance impact by language:**

| Language | Auto-instrumentation Overhead | Manual Span Overhead |
|----------|-------------------------------|---------------------|
| Java (OTel Java Agent) | 1-3% latency increase | < 1% |
| Go | < 1% (no agent, compile-time) | < 1% |
| Python | 2-5% (interpreter overhead) | 1-2% |
| Node.js | 1-3% (async hooks overhead) | < 1% |
| Rust | < 0.5% (zero-cost abstractions) | < 0.5% |

## Connections to Other Modules

| Module | Connection |
|--------|-----------|
| [[../../part_1_foundations/02_networking/03_application/application\|02. Application Layer Networking]] | Trace context propagates via HTTP headers (W3C `traceparent`) and gRPC metadata. Understanding HTTP header mechanics is prerequisite for understanding context propagation. |
| [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing\|04. Stream Processing]] | Trace data itself is a stream. At Uber's scale, spans are published to Kafka topics, consumed by indexing and storage pipelines. Kafka is the transport layer for trace data in many architectures. Context propagation through Kafka messages is a key challenge. |
| [[../01_monitoring_metrics/monitoring_metrics\|06.01 Monitoring & Metrics]] | Traces and metrics are complementary. The RED method's Duration is where tracing shines -- metrics tell you p99 latency increased, traces tell you which span in which service caused it. OTel unifies traces and metrics with the same SDK and context. Exemplars link a metric data point to a specific trace ID. |
| [[../04_production_debugging/production_debugging\|06.04 Production Debugging]] | Traces are the primary debugging tool for distributed latency issues. The debugging framework's "gather data" step relies heavily on trace analysis. Every debugging scenario in Module 06.04 uses traces. |
| [[../03_operational_patterns/operational_patterns\|06.03 Operational Patterns]] | Circuit breaker behavior shows up clearly in traces (repeated failures, fallback paths). Canary deployments use trace-level metrics to compare canary vs baseline behavior. Feature flag decisions can be recorded as span attributes. |
| [[../../part_2_modern_systems/07_building_blocks/building_blocks\|07. Building Blocks — Service Mesh]] | Envoy and Istio service meshes auto-inject trace headers at the proxy layer, providing tracing without application code changes. The service mesh is the ideal place for transparent context propagation. |
| [[../../part_4_design_practice/08_high_level_design/high_level_design\|08. Design Exercises]] | Every distributed system design benefits from tracing. In design interviews, describing your tracing strategy (what you instrument, how you sample, how you debug latency) demonstrates operational maturity. |
| [[../../part_2_modern_systems/10_low_level_design/low_level_design\|10. Low-Level Design — Circuit Breaker]] | A circuit breaker's state transitions (closed -> open -> half-open) create distinctive trace patterns. Traces show the moment a circuit opens (requests start failing fast) and when it recovers. |

## Deep-Dive Questions

These questions require synthesis across domains. Use them for self-study or mock interview practice.

### 1. Head-Based vs Tail-Based Sampling: When Would You Choose Each?

Your company runs 500 microservices handling 200K requests/second. You need to implement tracing sampling. Compare head-based and tail-based sampling. Under what circumstances would you choose each? What infrastructure is required for tail-based sampling?

> **Strong answer touches on:**
> - Head-based is simpler (no buffering, no collector layer) but misses interesting traces. At 1% sampling, you lose 99% of error traces -- unacceptable for debugging.
> - Tail-based requires an OTel Collector layer that buffers ALL spans for a configurable window (e.g., 30 seconds). Memory requirements: at 200K req/s * 10 spans/req * 1KB/span, that is 2 GB/s flowing through collectors. You need a horizontally scaled collector fleet.
> - Tail-based needs a "trace completeness" heuristic: how long do you wait before deciding a trace is complete? Too short and you miss late-arriving spans. Too long and you use too much memory.
> - Practical hybrid: head-based sampling at 1% for normal traces PLUS tail-based 100% capture for errors and slow traces. This gives you representative baseline traces and guaranteed error traces.
> - The OTel Collector's `tail_sampling` processor supports this pattern with configurable policies.
> - Cost: mention that the collector fleet itself has non-trivial infrastructure cost. At 200K req/s, you might need 20-50 collector instances.

### 2. Propagating Trace Context Through Kafka

Your architecture uses Kafka as an async boundary between services. Service A publishes an event to Kafka, and Service B consumes it seconds or minutes later. How do you maintain trace continuity? What does the trace waterfall look like for async flows?

> **Strong answer touches on:**
> - Inject trace context into Kafka message headers (Kafka supports headers since 0.11). OTel's Kafka instrumentation does this automatically.
> - The consumer should NOT create a child span of the producer. Instead, use a **span link** -- the consumer's span references the producer's trace but starts a new trace (or continues the trace with a large time gap). This correctly represents the causal relationship without implying synchronous execution.
> - For exactly-once patterns: if the consumer fails and reprocesses, the same message gets multiple consumer spans linked to the same producer span. The tracing backend must handle this.
> - For fan-out (one message consumed by multiple consumer groups): each consumer group creates its own span linked to the producer span. The trace branches.
> - Mention the partition-ordering challenge: Kafka guarantees order within a partition. If tracing spans arrive out of partition order, the trace timeline looks wrong. Use event timestamps (from the span), not ingestion timestamps.
> - The trace waterfall for async flows has visible gaps. This is correct behavior, not a bug.

### 3. Storage Challenge: Tracing at High-Traffic Scale

You are designing the storage backend for a tracing system that must handle 1 million spans per second with a 7-day retention policy. What storage architecture would you use? How would you handle indexing, querying, and cost?

> **Strong answer touches on:**
> - At 1M spans/s * 1KB/span = 1 GB/s = 86 TB/day = 600 TB/week. This rules out naive approaches.
> - Two-tier storage: hot tier (Elasticsearch or Cassandra) for the index (trace ID, service, operation, duration, error status, key tags) and cold tier (S3/GCS) for full span data in columnar format (Parquet).
> - Grafana Tempo's approach: skip the hot index entirely, use only object storage with a minimal bloom filter index. Trade query flexibility for massive cost savings.
> - Compaction: spans for the same trace arrive over a time window. The storage engine must compact them into a single trace block for efficient retrieval.
> - Partition by time AND by service. Queries are almost always filtered by time range and service name.
> - Consider trace-level aggregation: instead of storing every span, store pre-aggregated trace summaries (root span, total duration, error status, service count) for fast dashboard queries, with full spans available for drill-down.
> - Cost optimization: tiered retention (full spans for 24h, summaries for 7d, aggregates for 30d).

### 4. Using Traces to Identify N+1 Query Patterns

A team reports that their service's p95 latency has grown from 100ms to 800ms over the past month, correlating with growth in their database. How would you use distributed tracing to identify and confirm an N+1 query pattern? What trace characteristics would you look for?

> **Strong answer touches on:**
> - Search for traces in the high-latency bucket (>500ms) for this service.
> - In the trace waterfall, look for a repeated pattern: a parent span that makes N sequential child spans to the same database, each with similar duration and similar query structure differing only in a parameter value.
> - The N in the N+1 correlates with a data dimension that is growing (e.g., number of items in an order, number of followers). As the data grows, N grows, and latency grows linearly.
> - Confirm by comparing traces from 1 month ago (smaller N, lower latency) with current traces (larger N, higher latency).
> - The fix: batch the queries (WHERE id IN (...)), use a DataLoader pattern, or denormalize the data.
> - Mention that some tracing backends (Honeycomb, Lightstep) can automatically detect this pattern by analyzing span repetition within traces.
> - A strong candidate would also mention that the `db.statement` span attribute (from OTel semantic conventions) contains the actual SQL, making it possible to group repeated queries and identify the pattern programmatically.

### 5. Designing a Tracing System for a Microservices Architecture

You are asked to design a distributed tracing system from scratch for an organization with 200 microservices, handling 50K requests/second. Walk through the architecture: instrumentation, collection, storage, querying. What are the key design decisions?

> **Strong answer touches on:**
> - **Instrumentation**: Use OpenTelemetry SDK with auto-instrumentation for HTTP/gRPC/DB. Add manual spans for business logic. Choose W3C Trace Context for propagation.
> - **Collection**: OTel Collector deployed as a DaemonSet (one per node) receiving spans over OTLP/gRPC. A second layer of Collectors in gateway mode for tail-based sampling, enrichment (add k8s metadata), and batching.
> - **Transport**: Kafka for decoupling collection from storage. Topic: `spans-sampled` for tail-sampled spans. This provides backpressure protection -- if the storage backend is slow, Kafka buffers.
> - **Storage**: Elasticsearch for the index (trace ID, service, operation, tags). S3 for full span data. Alternatively, Grafana Tempo with S3-only storage for lower cost.
> - **Query**: Jaeger Query service (or Tempo query frontend) that reads from both the index and object storage. Grafana for the UI.
> - **Sampling**: Tail-based sampling in the gateway collectors. Policies: 100% for errors, 100% for duration > p99, 5% for normal traces. Adaptive per-endpoint rate limiting.
> - **Scale math**: 50K req/s * 10 spans/req = 500K spans/s. After sampling (~5% + errors), ~30K spans/s stored. At 1KB/span = 30 MB/s = 2.6 TB/day. Manageable with Elasticsearch + S3.
> - **Operational concerns**: Collector health monitoring (meta-observability), span drop rate alerting, storage capacity planning, retention policies.

### 6. OpenTelemetry vs Vendor-Specific Instrumentation

Your team currently uses Datadog's `dd-trace` library for tracing. A principal engineer proposes migrating to OpenTelemetry. What are the trade-offs? How would you execute the migration without losing trace continuity?

> **Strong answer touches on:**
> - **OTel advantages**: Vendor neutrality (can switch backends), unified API for traces/metrics/logs, broader community support, no vendor lock-in for instrumentation.
> - **Vendor SDK advantages**: Deeper integration with the vendor's UI and features (Datadog's Continuous Profiler links profiles to traces, their auto-instrumentation may cover more libraries, their SDK may have lower overhead for their specific backend).
> - **Migration strategy**: Dual-emit during transition. Run both SDKs simultaneously, sending spans to Datadog from both. Compare trace completeness and latency overhead. Gradually shift traffic to OTel SDK service by service.
> - **Context propagation compatibility**: During migration, some services run `dd-trace` (which uses Datadog's proprietary `x-datadog-*` headers) and some run OTel (which uses W3C `traceparent`). The OTel Collector can translate between formats, but you need to configure propagation for both formats during the transition.
> - **Risk**: Trace breaks at the boundary between dd-trace and OTel services if propagation is not configured correctly. Test thoroughly in staging.
> - **Timeline**: Expect 3-6 months for a 200-service migration. Prioritize high-traffic critical-path services first.

### 7. Tracing in a Service Mesh Environment

Your organization runs Istio service mesh with Envoy sidecars. How does the service mesh interact with application-level tracing? What do you get "for free" and what still requires application instrumentation?

> **Strong answer touches on:**
> - Envoy sidecars automatically generate spans for every inter-service HTTP/gRPC call. You get network-level tracing (which service called which, latency, status codes) without any application code changes.
> - **What you get for free**: Service-to-service call graphs, network latency between services, retry behavior, circuit breaker activations, mTLS handshake timing.
> - **What you do NOT get**: Intra-service spans (database queries, cache lookups, business logic). The mesh sees the request enter and leave the service but cannot see what happens inside.
> - **The propagation requirement**: Even with mesh tracing, the application MUST propagate trace headers through its request handling. Envoy generates spans at the proxy, but if the application does not forward `traceparent` from incoming to outgoing requests, the trace breaks. This is the most common mistake.
> - **Header propagation, not generation**: Envoy generates trace context if none exists (at the edge). For internal services, it expects the application to propagate the existing context. Applications must be "trace-context-aware" even if they do not create their own spans.
> - A strong answer mentions that Istio's `meshConfig.enableTracing` and `meshConfig.defaultConfig.tracing` settings control this behavior, and that the Envoy access log can be correlated with traces via the `x-request-id` header.

## Textbook References

### Primary Sources

- **"Dapper, a Large-Scale Distributed Systems Tracing Infrastructure"** -- Sigelman et al., Google (2010)
  - The foundational paper. Read for: the design constraints (always-on, low-overhead), the trace-span-parentSpan model, the sampling approach, and the annotation mechanism. Available free at research.google.com.

- **"Site Reliability Engineering"** -- Beyer, Jones, Petoff, Murphy (Google)
  - **Chapter 6: Monitoring Distributed Systems** -- Discusses the role of tracing alongside metrics and logs. The four golden signals (latency, traffic, errors, saturation) and how tracing provides the "why" behind latency signals.
  - **Chapter 10: Practical Alerting from Time-Series Data** -- Context for how traces complement alert-driven workflows.

- **"Designing Data-Intensive Applications"** -- Kleppmann
  - **Chapter 1: Reliable, Scalable, and Maintainable Applications** -- Percentile thinking, SLAs, and the role of tracing in diagnosing tail latency.
  - **Chapter 4: Encoding and Evolution** -- Relevant to span serialization formats (Protobuf for OTLP, Thrift for Jaeger legacy).
  - **Chapter 11: Stream Processing** -- Relevant to trace data pipelines (spans as events, Kafka as span transport).

### Recommended Reading

- **OpenTelemetry Documentation** -- opentelemetry.io/docs
  - Concepts, SDK guides, Collector configuration, semantic conventions. The primary reference for modern tracing implementation.

- **Jaeger Documentation** -- jaegertracing.io/docs
  - Architecture overview, deployment strategies, sampling configuration. Essential if you are implementing or operating a tracing backend.

- **"Distributed Systems Observability"** -- Cindy Sridharan (O'Reilly, free)
  - Comprehensive overview of tracing, metrics, and logging. Good chapter on the three pillars of observability and how they complement each other.

- **"Observability Engineering"** -- Charity Majors, Liz Fong-Jones, George Miranda (O'Reilly)
  - Modern observability philosophy from the Honeycomb perspective. Strong arguments for high-cardinality, high-dimensionality trace data and against traditional metrics-only approaches.

- **Honeycomb Blog: "Observability is a Many-Splendored Thing"** -- Charity Majors
  - The case for storing 100% of traces and using dynamic sampling. Read for the counterargument to aggressive sampling.

## Exercises

No implementation exercises -- tracing concepts are applied in the debugging scenarios in [[../04_production_debugging/production_debugging|04. Production Debugging]] and are a key skill for Module 09's debugging deep-dives.

Specifically:
- The **p99 latency spike** debugging scenario requires reading a trace waterfall to identify the slow span
- The **intermittent 503s** scenario requires tracing request flow through a service mesh to identify the failing downstream
- The **Kafka consumer lag** scenario involves understanding how trace context propagates through async message queues
- Every **Module 08 design exercise** has an implicit "how would you add observability?" dimension where tracing is a core component

The practical skill of **reading trace waterfalls** -- identifying critical paths, N+1 patterns, sequential-vs-parallel calls, fan-out amplification, and retry storms -- is best practiced by studying real traces in Jaeger or Grafana Tempo. If your organization does not use distributed tracing yet, Jaeger's HotROD demo application (github.com/jaegertracing/jaeger/tree/main/examples/hotrod) generates realistic multi-service traces that you can explore locally with Docker.
