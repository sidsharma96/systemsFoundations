# Load Balancing

## What It Is

Load balancers distribute incoming network traffic across multiple servers. They are the front door of every scalable system — eliminating single points of failure, enabling horizontal scaling, and providing a stable endpoint while backends change.

Every production system of any meaningful scale has at least one load balancer. When a user types `google.com`, their request passes through multiple layers of load balancing before reaching a backend server. The load balancer is the **first infrastructure component you add** when a single server can no longer handle your traffic, and the **last component you stop thinking about** because it touches every request forever.

At its core, a load balancer answers one question: **given N healthy backends and an incoming request, which backend should handle it?** The answer depends on whether you care about simplicity, latency, cache locality, session affinity, or fairness — and at staff-level, you need to know when each answer is appropriate.

---

## When to Use It

- **Any service receiving more traffic than a single server can handle** — the most basic reason. A single server maxes out at roughly 10K-50K concurrent connections depending on the workload.
- **Zero-downtime deployments** — rolling updates, blue-green deployments, canary releases all require a load balancer to shift traffic between old and new server pools.
- **Backend heterogeneity** — when servers have different capabilities (GPU vs CPU, different model versions, different memory configurations), weighted routing distributes traffic proportionally.
- **TLS termination at the edge** — offload CPU-intensive TLS handshakes to the load balancer so backends handle plaintext HTTP internally.
- **Geographic distribution** — route users to the nearest datacenter via GSLB (Global Server Load Balancing).
- **Fault isolation** — automatically remove unhealthy backends from rotation and redistribute their traffic.
- **Rate limiting and DDoS protection** — the load balancer is the natural place to enforce rate limits, since it sees all incoming traffic before backends do.

---

## How It Works

### Layer 4 vs Layer 7

The most fundamental architectural decision: **at what network layer does the load balancer operate?**

**Layer 4 (Transport — TCP/UDP):**
- Operates on IP addresses and port numbers
- Does not inspect packet contents
- Extremely fast — can be implemented in kernel space or even hardware
- Cannot make routing decisions based on HTTP paths, headers, or cookies
- Ideal for raw throughput, non-HTTP protocols, and the outer tier of a two-tier architecture

**Layer 7 (Application — HTTP/gRPC/WebSocket):**
- Fully understands the application protocol
- Can route based on URL path, HTTP headers, cookies, query parameters, request body
- Can modify requests (add headers, rewrite URLs, inject tracing IDs)
- Can terminate TLS and handle HTTP/2 → HTTP/1.1 translation
- Higher CPU cost per request due to protocol parsing
- Ideal for content-based routing, A/B testing, canary deployments

```mermaid
flowchart TD
    Client[Client Request] --> Decision{Need content-based<br/>routing?}
    Decision -->|No| L4[L4 Load Balancer<br/>TCP/UDP level]
    Decision -->|Yes| L7[L7 Load Balancer<br/>HTTP level]
    L4 -->|"Routes by IP:port<br/>~10M pps"| Backend1[Backend Pool]
    L7 -->|"Routes by URL, headers<br/>~100K RPS"| PathRouting{Path-based<br/>Routing}
    PathRouting --> API["/api/* → API Servers"]
    PathRouting --> Static["/static/* → CDN Origin"]
    PathRouting --> WS["/ws/* → WebSocket Servers"]
```

**When to use which:**

| Criterion | L4 | L7 |
|-----------|----|----|
| Throughput | Higher (no parsing) | Lower (parses HTTP) |
| Routing intelligence | IP + port only | Full HTTP awareness |
| TLS termination | Pass-through or terminate | Always terminates |
| WebSocket support | Works transparently | Explicit upgrade handling |
| Cost per request | ~1 microsecond | ~100 microseconds |
| Protocol support | Any TCP/UDP protocol | HTTP, gRPC, WebSocket |

---

### Algorithms

#### Round Robin

The simplest algorithm. Requests are distributed to servers in sequential order.

```
Server pool: [A, B, C]

Request 1 → A
Request 2 → B
Request 3 → C
Request 4 → A  (wraps around)
Request 5 → B
Request 6 → C
```

**Weighted Round Robin** assigns different weights to servers based on capacity:

```
Weights: A=5, B=3, C=2  (total weight = 10)

Over 10 requests:
  A handles 5 requests  (50%)
  B handles 3 requests  (30%)
  C handles 2 requests  (20%)

Smooth distribution (not all 5 to A first):
  Request 1  → A (A: 5/5)
  Request 2  → A (A: 4/5)
  Request 3  → B (B: 3/3)
  Request 4  → A (A: 3/5)
  Request 5  → B (B: 2/3)
  Request 6  → A (A: 2/5)
  Request 7  → C (C: 2/2)
  Request 8  → A (A: 1/5)
  Request 9  → B (B: 1/3)
  Request 10 → C (C: 1/2)
```

**When it works:** Homogeneous servers, roughly equal request durations.
**When it fails:** If some requests take 10ms and others take 10s, round robin creates hot spots on unlucky servers.

---

#### Least Connections

Route to the server with the fewest active (in-flight) connections. Naturally adapts to servers with different speeds — faster servers complete requests sooner, lowering their connection count, and receive more traffic.

```
Server states:
  A: 12 active connections
  B:  3 active connections  ← new request goes here
  C:  8 active connections

After routing:
  A: 12 active connections
  B:  4 active connections
  C:  8 active connections
```

**Weighted Least Connections** divides the connection count by the server weight:

```
Weights: A=4, B=2, C=1

Effective load = active_connections / weight
  A: 12 / 4 = 3.0
  B:  3 / 2 = 1.5  ← lowest effective load, gets the request
  C:  8 / 1 = 8.0
```

**When it works:** Mixed-duration workloads (some requests are fast, some are slow). Database connection pooling. Long-polling or WebSocket servers.
**When it fails:** Requires the LB to track connection state, which adds overhead and complicates horizontal scaling of the LB itself.

---

#### Consistent Hashing

Maps both servers and request keys onto a hash ring. Each request is routed to the first server clockwise from its hash position. When a server is added or removed, only `K/N` keys are remapped (where K is total keys and N is total servers), rather than reshuffling everything.

```
Hash Ring (0 to 2^32):

        0
        |
   S3 --|---------- S1
        |          /
        |         /
        |        /
        |       /
   -----.------S2-----
        |
        |

Request "user:123" hashes to position X:
  → Walk clockwise → hit S2 → route to S2

If S2 fails:
  → Walk clockwise → hit S1 → route to S1
  (Only S2's keys move to S1. S3 is unaffected.)
```

**Virtual nodes** solve the balance problem. Without them, physical nodes are unevenly spaced on the ring. With virtual nodes, each physical server gets 100-200 positions on the ring:

```
Physical servers: A, B, C
Virtual nodes (3 per server for illustration):

Ring positions:
  A1 -- B1 -- C1 -- A2 -- B2 -- C2 -- A3 -- B3 -- C3

With virtual nodes, even if one physical server is removed,
load redistributes evenly across remaining servers.
```

**When it works:** Cache servers (memcached, Redis cluster). Stateful services where you want requests for the same key to hit the same server. Sharded databases.
**When it fails:** Does not account for server load — a hot key will always go to the same server regardless of how overloaded it is.

---

#### Least Response Time

Combines connection count with measured response latency. The LB tracks the average response time from each backend and routes to the server with the lowest combination of `active_connections * avg_response_time`.

```
Server metrics:
  A: 10 connections, avg 50ms  → score: 500
  B:  5 connections, avg 80ms  → score: 400  ← best score
  C:  8 connections, avg 60ms  → score: 480
```

This naturally penalizes slow servers and adapts to degradation in real time.

---

#### Power of Two Random Choices (P2C)

Based on Michael Mitzenmacher's research (Harvard, 2001). Instead of checking all servers (expensive at scale), pick **two random servers** and send the request to the one with lower load. This seemingly naive approach provides **exponentially better load distribution** than picking one random server.

```
Pool of 100 servers. New request arrives.

Random choice of 1:
  Pick server #47 → send request
  Expected max load: O(log n / log log n)

Power of Two Random Choices:
  Pick server #47 (load: 12) and server #83 (load: 4)
  → Send to #83 (lower load)
  Expected max load: O(log log n)  ← EXPONENTIALLY better

The math is remarkable:
  1 choice  → max load ~ ln(n)/ln(ln(n))
  2 choices → max load ~ ln(ln(n))
  3 choices → marginally better than 2 (diminishing returns)
```

**Why it matters:** P2C is used in production at Google (gRPC), Envoy proxy, and Netflix. It achieves near-optimal load distribution with O(1) decision cost — no need to track global state across all servers.

---

### Health Checks

A load balancer is only useful if it knows which backends are healthy. Two approaches:

#### Active Health Checks

The LB periodically probes each backend with a synthetic request:

```
                    ┌──────────────┐
                    │ Load Balancer │
                    └──────┬───────┘
                           │
              ┌────────────┼────────────┐
              │            │            │
         GET /health  GET /health  GET /health
         every 5s     every 5s     every 5s
              │            │            │
              ▼            ▼            ▼
         ┌────────┐  ┌────────┐  ┌────────┐
         │Server A│  │Server B│  │Server C│
         │  200   │  │  200   │  │  503   │
         │HEALTHY │  │HEALTHY │  │UNHEALTHY│
         └────────┘  └────────┘  └────────┘
```

Typical health check configuration (Nginx-style):

```nginx
upstream backend {
    server 10.0.1.1:8080 max_fails=3 fail_timeout=30s;
    server 10.0.1.2:8080 max_fails=3 fail_timeout=30s;
    server 10.0.1.3:8080 max_fails=3 fail_timeout=30s;
}

# Active health check (Nginx Plus / OpenResty)
health_check interval=5s fails=3 passes=2 uri=/health;
```

Key parameters:
- **Interval**: How often to check (5-30 seconds)
- **Timeout**: How long to wait for a response (2-5 seconds)
- **Unhealthy threshold**: How many consecutive failures before marking unhealthy (2-3)
- **Healthy threshold**: How many consecutive successes before marking healthy again (2)

#### Passive Health Checks

Monitor real traffic responses instead of sending probes:

```
Real request → Server B → 503 error
  LB notes failure for Server B
  After 3 consecutive failures → mark Server B unhealthy
  After 30 seconds → try sending a real request again
  If it succeeds → mark Server B healthy
```

**Active vs Passive trade-offs:**

| Aspect | Active | Passive |
|--------|--------|---------|
| Detection speed | Fixed interval (seconds) | Immediate (on failure) |
| Network overhead | Extra probe traffic | Zero overhead |
| Can detect partial failures | Only if /health checks dependencies | Yes (real requests fail) |
| Works with zero traffic | Yes | No (needs real requests) |

**Best practice: use both.** Active checks for baseline, passive checks for fast detection.

#### Graceful Drain

Before shutting down a server (deployment, maintenance), you need to **drain** it:

```
1. Mark server as "draining" in LB
   → LB stops sending NEW requests to this server
   → Existing in-flight requests continue to completion

2. Wait for drain timeout (30-60 seconds)
   → All in-flight requests complete or timeout

3. Shut down server safely
   → Zero dropped requests
```

```mermaid
sequenceDiagram
    participant LB as Load Balancer
    participant S as Server (draining)
    participant New as New Requests

    Note over S: Server signals drain
    S->>LB: SIGTERM / deregister
    LB->>LB: Mark server as draining

    Note over LB,New: New requests go elsewhere
    New->>LB: Request
    LB->>LB: Route to other servers

    Note over LB,S: In-flight requests complete
    S->>LB: Response (in-flight)

    Note over S: Drain timeout reached
    S->>S: Shutdown
```

---

### Global Server Load Balancing (GSLB)

GSLB distributes traffic across **datacenters**, not just servers within a datacenter. It operates at the DNS layer.

```
User in Tokyo queries: api.example.com

DNS resolution path:
  1. User's resolver → authoritative DNS
  2. Authoritative DNS checks:
     - User's IP geolocation → Asia
     - Tokyo DC health → healthy
     - Tokyo DC load → 60% capacity
  3. Returns: 103.21.44.x (Tokyo DC IP)

If Tokyo DC is down:
  3. Returns: 52.78.123.x (Singapore DC IP)
```

```mermaid
flowchart TD
    User[User in Tokyo] -->|DNS query| DNS[Authoritative DNS<br/>GSLB Controller]

    DNS -->|Check| Geo[GeoIP: Asia-Pacific]
    DNS -->|Check| Health[DC Health Status]
    DNS -->|Check| Load[DC Load Metrics]

    DNS -->|"Healthy + closest"| Tokyo[Tokyo DC<br/>103.21.44.x]
    DNS -->|"Failover"| Singapore[Singapore DC<br/>52.78.123.x]
    DNS -->|"Failover"| Oregon[Oregon DC<br/>34.102.55.x]

    Tokyo --> LB1[Local L4/L7 LB]
    Singapore --> LB2[Local L4/L7 LB]
    Oregon --> LB3[Local L4/L7 LB]
```

**GSLB strategies:**
- **GeoDNS**: Route to geographically closest DC. Simple but ignores network topology.
- **Latency-based**: Route to DC with lowest measured latency from the user's region. Better than GeoDNS but requires probing infrastructure.
- **Health-based failover**: Route to primary DC; fail over to secondary if primary is unhealthy.
- **Weighted**: Split traffic across DCs by percentage (useful for gradual migrations).

**Anycast** is an alternative to DNS-based GSLB. Multiple DCs advertise the same IP address via BGP. The network itself routes packets to the nearest DC. Used by Cloudflare, Google, and most CDNs. Advantage: no DNS TTL delays for failover. Disadvantage: BGP convergence can take minutes.

---

### Two-Tier Architecture

At hyperscale, a single LB tier cannot handle both raw throughput AND intelligent routing. The solution is two tiers:

```
                    Internet
                       │
            ┌──────────┴──────────┐
            │   L4 Load Balancers  │
            │   (ECMP / DSR)       │
            │   ~10M packets/sec   │
            └──────────┬──────────┘
                       │
         ┌─────────────┼─────────────┐
         │             │             │
    ┌────┴────┐  ┌────┴────┐  ┌────┴────┐
    │  L7 LB  │  │  L7 LB  │  │  L7 LB  │
    │ (Envoy) │  │ (Envoy) │  │ (Envoy) │
    │ ~100K   │  │ ~100K   │  │ ~100K   │
    │  RPS    │  │  RPS    │  │  RPS    │
    └────┬────┘  └────┬────┘  └────┬────┘
         │             │             │
    ┌────┴─────────────┴─────────────┴────┐
    │          Backend Server Pool          │
    └──────────────────────────────────────┘
```

**Why two tiers?**
- **L4 tier**: Handles raw packet throughput. Stateless (ECMP distributes across L4 nodes). Can use Direct Server Return (DSR) so response packets bypass the LB.
- **L7 tier**: Handles content-aware routing, TLS termination, header injection. Horizontally scalable because L4 distributes across L7 nodes.

This is the architecture used by Meta (Shiv → Proxygen), Google (Maglev → GFE), and Netflix (edge proxy tier → Zuul).

---

## AI-Specific Load Balancing Patterns

Modern inference serving introduces fundamentally new routing constraints. Traditional load balancers optimize for request-level metrics (latency, connections). AI load balancers must optimize for **GPU state** — which is orders of magnitude more expensive to reconstruct than CPU state.

### KV-Cache-Aware Routing

When serving LLM inference, the model computes **key-value attention states** for every token in the conversation history. These KV-cache entries are stored in GPU VRAM on the specific replica that processed the request. For a conversation with 4,000 tokens of history, the KV-cache might consume 1-2 GB of VRAM.

**The problem:** If a multi-turn conversation's follow-up request goes to a **different** replica, the KV-cache must be recomputed from scratch. This means re-running the prefill computation for all previous tokens — adding seconds of GPU time and latency.

```
Turn 1: "Explain quantum computing"
  → Routed to Replica A
  → KV-cache for 500 tokens stored on Replica A's GPU

Turn 2: "Give me a simpler explanation"

  WITHOUT KV-cache-aware routing:
    → Routed to Replica B (least loaded)
    → Must recompute KV-cache for Turn 1's 500 tokens
    → TTFT (time to first token): ~2.5 seconds

  WITH KV-cache-aware routing:
    → Routed to Replica A (has warm cache)
    → KV-cache already available
    → TTFT: ~0.3 seconds (8x faster)
```

**How it works:**

```mermaid
flowchart TD
    Req[Incoming Request<br/>session_id: abc123] --> Router[KV-Cache-Aware Router]
    Router --> Lookup{Session → Replica<br/>mapping exists?}

    Lookup -->|"First request<br/>(no mapping)"| LeastLoad[Route to<br/>Least-Loaded Replica]
    Lookup -->|"Follow-up<br/>(mapping exists)"| CheckHealth{Target replica<br/>healthy + capacity?}

    CheckHealth -->|Yes| WarmHit[Route to Cached Replica<br/>KV-cache HIT]
    CheckHealth -->|"No (overloaded/down)"| Fallback[Fallback to<br/>Least-Loaded Replica<br/>KV-cache MISS]

    LeastLoad --> Store[Store session_id → replica_id]
    WarmHit --> Serve[Serve with warm cache<br/>Fast TTFT]
    Fallback --> Update[Update mapping to<br/>new replica]
```

**Router state management:**

```
Session Mapping Table:
┌──────────────┬────────────┬─────────────┬──────────┐
│  session_id  │ replica_id │ last_access  │ kv_size  │
├──────────────┼────────────┼─────────────┼──────────┤
│ abc123       │ replica-2  │ 10:23:45    │ 1.2 GB   │
│ def456       │ replica-0  │ 10:23:40    │ 0.8 GB   │
│ ghi789       │ replica-2  │ 10:23:38    │ 2.1 GB   │
└──────────────┴────────────┴─────────────┴──────────┘

Replica Load Table:
┌────────────┬──────────┬───────────┬──────────────┐
│ replica_id │ in_flight│ vram_free │ kv_sessions  │
├────────────┼──────────┼───────────┼──────────────┤
│ replica-0  │ 3        │ 12 GB     │ 8            │
│ replica-1  │ 1        │ 18 GB     │ 3            │
│ replica-2  │ 5        │  6 GB     │ 14           │
└────────────┴──────────┴───────────┴──────────────┘
```

**Trade-off:** This is the same tension as sticky sessions in traditional web applications, but with much higher stakes. Losing stickiness in a web app means a Redis lookup for session data (~1ms). Losing stickiness for KV-cache means seconds of GPU recomputation. This makes the router's fallback decisions critical — you need clear overflow policies.

Cross-reference: [[05_ai_ml_systems/03_inference_serving/inference_serving|Module 05.03: Inference Serving]] for KV-cache mechanics, PagedAttention, and continuous batching.

---

### LoRA-Aware Routing

LoRA (Low-Rank Adaptation) enables multiple fine-tuned model variants to share a single base model. Each LoRA adapter is a small set of weight matrices (~50-200 MB) loaded alongside the base model weights. Different customers or use cases may require different LoRA adapters.

**The problem:** Loading a new LoRA adapter onto a GPU takes 0.5-2 seconds. If the router sends a request to a replica that doesn't have the required adapter loaded, the user waits for the adapter swap. GPU VRAM is limited, so each replica can only hold a finite number of adapters simultaneously.

```
Replica VRAM layout:
┌──────────────────────────────────────────────┐
│                  GPU VRAM (80 GB)              │
├──────────────────────────────────────────────┤
│  Base Model Weights          │    40 GB       │
├──────────────────────────────┤               │
│  LoRA Adapter: customer-A    │   150 MB       │
│  LoRA Adapter: customer-B    │   150 MB       │
│  LoRA Adapter: customer-D    │   200 MB       │
├──────────────────────────────┤               │
│  KV-Cache Pool               │    30 GB       │
├──────────────────────────────┤               │
│  Free VRAM                   │     9.5 GB     │
└──────────────────────────────────────────────┘

Request arrives for customer-C's adapter:
  → Not loaded on this replica
  → Must evict an adapter (LRU) and load customer-C's
  → 0.5-2 seconds of loading time
```

**How the router works:**

```
Adapter Registry (maintained by router):
┌────────────┬────────────────────────────────────┐
│ replica_id │ loaded_adapters                     │
├────────────┼────────────────────────────────────┤
│ replica-0  │ [customer-A, customer-B, customer-D]│
│ replica-1  │ [customer-A, customer-C, customer-E]│
│ replica-2  │ [customer-B, customer-C, customer-F]│
└────────────┴────────────────────────────────────┘

Routing decision for request with adapter=customer-C:
  1. Find replicas with customer-C loaded: [replica-1, replica-2]
  2. Among those, pick least-loaded: replica-1
  3. If none have it: pick replica with most free VRAM (fastest load)
```

**Eviction policy:** LRU (Least Recently Used) for adapters, since VRAM is the scarce resource. The router should track adapter access frequency across replicas to make smarter placement decisions — popular adapters should be loaded on more replicas.

---

### Geo-Aware GPU Routing

GPUs are expensive and not uniformly distributed across regions. Unlike CPU servers (which are relatively fungible), GPU clusters vary in:
- **Hardware generation**: H100 vs A100 vs L4 (10x performance difference)
- **Availability**: Some regions have months-long GPU waitlists
- **Cost**: Spot GPU pricing varies 3-5x across regions
- **Network characteristics**: Streaming token-by-token responses is latency-sensitive

```mermaid
flowchart TD
    User[User Request<br/>Location: Frankfurt] --> GSLB[Geo-Aware<br/>GPU Router]

    GSLB --> Evaluate{Evaluate Regions}

    Evaluate --> EU["EU-West (Frankfurt)<br/>H100 cluster<br/>Latency: 5ms<br/>Load: 85%<br/>Cost: $3.50/hr"]

    Evaluate --> US["US-East (Virginia)<br/>A100 cluster<br/>Latency: 90ms<br/>Load: 40%<br/>Cost: $2.10/hr"]

    Evaluate --> AP["AP-South (Mumbai)<br/>H100 cluster<br/>Latency: 120ms<br/>Load: 30%<br/>Cost: $2.80/hr"]

    EU -->|"Data residency: EU required<br/>+ lowest latency"| Winner[Route to EU-West]
```

**Decision factors (in priority order):**
1. **Data residency** — regulatory requirements may mandate processing in specific regions (GDPR)
2. **Latency for streaming** — token-by-token output means sustained latency matters, not just TTFB
3. **GPU availability** — route around regions with no capacity
4. **Hardware capability** — large models may require H100s; smaller models can run on A100s
5. **Cost optimization** — if latency requirements are loose, route to cheaper regions

---

## Implementation Patterns

### Software Load Balancers

| Tool | Layer | Strengths | Used By |
|------|-------|-----------|---------|
| **Nginx** | L7 | Battle-tested, huge ecosystem, simple config | Dropbox, WordPress, Airbnb |
| **HAProxy** | L4/L7 | Extremely high performance, detailed stats | GitHub, Reddit, Stack Overflow |
| **Envoy** | L7 | Modern, gRPC-native, xDS dynamic config, observability | Lyft, Slack, Stripe (via Istio) |
| **Traefik** | L7 | Kubernetes-native, auto-discovery, Let's Encrypt | Kubernetes-heavy shops |
| **Caddy** | L7 | Automatic HTTPS, simple config | Smaller deployments |

### Cloud Load Balancers

| Service | Layer | Key Feature |
|---------|-------|-------------|
| **AWS ALB** | L7 | Path/host-based routing, WAF integration, gRPC support |
| **AWS NLB** | L4 | Static IPs, ultra-low latency, ~100ns added latency |
| **GCP Cloud LB** | L4/L7 | Global anycast, premium tier networking, auto-scaling backend |
| **Azure Front Door** | L7 | Global HTTP LB, WAF, CDN integrated |

### DNS-Based

- **AWS Route 53**: Weighted, latency-based, geolocation, failover routing policies
- **Cloudflare DNS**: Integrated with CDN/WAF, extremely fast resolution (~11ms global)
- **NS1**: Advanced traffic management, filter chains, real-time telemetry

### Client-Side Load Balancing

In microservice architectures, the client itself can load-balance:

```
┌─────────────────────────────┐
│         Service A           │
│  ┌───────────────────────┐  │
│  │   gRPC Client Library │  │
│  │  ┌─────────────────┐  │  │
│  │  │ Service Registry │  │  │
│  │  │ (list of B addrs)│  │  │
│  │  └────────┬────────┘  │  │
│  │           │ P2C        │  │
│  │  ┌────┬──┴──┬────┐   │  │
│  │  │B:1 │B:2  │B:3 │   │  │
│  │  └────┴─────┴────┘   │  │
│  └───────────────────────┘  │
└─────────────────────────────┘
```

- **gRPC client-side LB**: Built-in support for round-robin, pick-first, and custom policies. Works with service registries like Consul, etcd, or xDS.
- **Service mesh sidecar (Envoy)**: Each service instance gets a local Envoy proxy that handles LB, retries, circuit breaking. The application code is unaware of load balancing.

### Connection Draining for Graceful Shutdown

```python
# Pseudo-code for graceful shutdown
import signal
import time

def graceful_shutdown(signum, frame):
    # 1. Deregister from service registry / LB
    service_registry.deregister(my_instance_id)

    # 2. Stop accepting new connections
    server.stop_accepting()

    # 3. Wait for in-flight requests (with timeout)
    deadline = time.time() + 30  # 30 second drain
    while server.active_connections > 0 and time.time() < deadline:
        time.sleep(0.1)

    # 4. Force close remaining connections
    server.force_close_all()

    # 5. Exit
    sys.exit(0)

signal.signal(signal.SIGTERM, graceful_shutdown)
```

**Kubernetes integration:** The `preStop` hook and `terminationGracePeriodSeconds` handle this automatically. When a pod is terminating, Kubernetes removes it from the Service endpoints (step 1), then sends SIGTERM (steps 2-4), then waits for the grace period before SIGKILL.

---

## Scale Characteristics

| Scale | Architecture | What Works | What Breaks |
|-------|-------------|------------|-------------|
| **10 RPS** | Single Nginx, round-robin | Any configuration works. Even a poorly-tuned LB handles this trivially. | Nothing. Over-engineering at this scale is the anti-pattern. |
| **1K RPS** | Single L7 LB (Nginx/HAProxy) | Standard config, basic health checks. SSL/TLS termination is fine with modern CPUs. | TLS handshake CPU starts to matter. Enable session resumption and TLS 1.3 0-RTT. |
| **10K RPS** | L4 in front of L7 pool, or managed cloud LB | Two-tier architecture begins to pay off. Connection pooling to backends is critical. | Health check storms — if you have 50 LB instances checking 200 backends every 5s, that's 2,000 health checks/second. Connection table limits on L4 (default Linux: 65K ports per IP). |
| **100K RPS** | Two-tier (L4 → L7 pool), multiple LB instances, ECMP | L4 tier distributes via ECMP across L7 pool. DSR reduces L4 bandwidth requirements. | State synchronization across LBs — session affinity tables, rate limit counters. Consistent hashing ring must converge across LB instances. TCP TIME_WAIT accumulation. |
| **1M+ RPS** | ECMP at router level, anycast, DSR, kernel-bypass (DPDK/XDP) | Maglev-style consistent hashing (no per-connection state). Kernel-bypass for packet processing. | DNS propagation delays during failover (TTL tradeoff). Global consistency of health state — a backend marked unhealthy in one DC may still receive traffic from another for seconds. BGP convergence for anycast. |

### Key Scaling Inflection Points

**Connection table exhaustion (~65K connections per IP):**
```
Each TCP connection = (src_ip, src_port, dst_ip, dst_port)
Source ports: 1024-65535 = ~64K ports
Solution: Multiple LB IPs, SO_REUSEPORT, or L4 with DSR
```

**SSL/TLS CPU saturation (~5K TLS handshakes/sec/core):**
```
TLS 1.2 RSA handshake: ~1ms per core
TLS 1.3 ECDHE: ~0.3ms per core
Solutions: Session resumption, 0-RTT, hardware SSL offload
```

**Health check amplification:**
```
LB instances (N) × backends (M) × check frequency (F) = checks/sec
50 LBs × 200 backends × 0.2/sec = 2,000 checks/sec
Solution: Centralized health checker, gossip protocol for health state
```

---

## Trade-offs and Anti-patterns

### Sticky Sessions vs Stateless Backends

**The temptation:** Use sticky sessions (route all requests from a user to the same backend). Simple, no shared state needed.

**The reality:** Sticky sessions create hot spots, complicate scaling, and break during failover. When the "sticky" server goes down, the session is lost.

**The solution:** Push session state to an external store (Redis, DynamoDB) and keep backends fully stateless. The LB becomes a pure traffic distributor.

```
ANTI-PATTERN:                    CORRECT PATTERN:
LB (sticky) → Server A          LB (stateless) → Any Server
  Session in Server A memory       Session in Redis
  If A dies: session lost          If any server dies: session preserved
  Can't scale A independently      All servers are interchangeable
```

**Exception:** WebSocket connections are inherently stateful and require connection affinity (not session affinity). This is a valid use of "stickiness" at the connection level.

### Health Check Thundering Herd

When you have many LB instances each independently health-checking backends, the combined probe traffic can overwhelm backends:

```
ANTI-PATTERN:
  100 LB instances × 500 backends × every 2 seconds
  = 25,000 health checks/second hitting your backends

SOLUTION:
  Centralized health checker (e.g., Consul)
  → Checks each backend once
  → Publishes health state to all LBs via gossip/subscription
  → 500 health checks/second (50x reduction)
```

### Single Load Balancer as SPOF

A load balancer that is itself a single point of failure defeats the purpose:

```
ANTI-PATTERN:              CORRECT PATTERN:
  Internet                   Internet
     │                          │
  ┌──┴──┐                 ┌────┴────┐
  │ LB  │ (SPOF!)         │  VRRP   │
  └──┬──┘                 │  Pair   │
     │                    ├────┬────┤
  Backends                │ LB │ LB │ (active/standby)
                          │  A │  B │
                          └────┴────┘
                               │
                           Backends
```

Use VRRP/keepalived for on-prem, or cloud-managed LBs (which are inherently HA).

### Over-relying on LB for Reliability

The LB can route traffic away from unhealthy servers, but it **cannot fix a bad deployment**. If you deploy broken code to all backends, the LB has nowhere to route.

**Solution:** Combine load balancing with:
- **Canary deployments** — route 1% of traffic to new version first
- **Circuit breakers** — stop sending traffic to failing endpoints entirely
- **Rollback automation** — detect elevated error rates and auto-rollback

### Ignoring Connection Limits

Each TCP connection consumes kernel memory for socket buffers, file descriptors, and connection tracking entries:

```
Per TCP connection:
  - Socket buffers: ~8 KB (default) to ~256 KB
  - File descriptor: 1 (default ulimit: 1024, production: 65536+)
  - Conntrack entry: ~350 bytes (Linux netfilter)

At 100K connections:
  - Socket buffers: 800 MB - 25 GB
  - File descriptors: 100K (increase ulimit)
  - Conntrack: 35 MB (increase nf_conntrack_max)

At 1M connections:
  - You need: SO_REUSEPORT, kernel tuning, possibly DPDK/XDP
```

---

## Real-World Examples

### Meta: Shiv + Proxygen

Meta's two-tier architecture handles billions of requests per day:

- **Shiv (L4)**: Custom ECMP-based L4 load balancer running on commodity hardware at the edge. Distributes TCP connections across Proxygen instances. Uses consistent hashing to maintain connection affinity across Shiv restarts.
- **Proxygen (L7)**: Facebook's C++ HTTP framework that acts as the L7 load balancer. Handles TLS termination, HTTP/2 multiplexing, routing to backend services, and implements advanced load shedding during overload.
- **Key insight**: Shiv is stateless — it uses ECMP hashing at the network layer, so any Shiv instance can be replaced without disrupting connections.

### Google: Maglev

Maglev is Google's network load balancer, described in the 2016 SIGCOMM paper:

- Handles Google's entire edge traffic (Search, YouTube, Gmail, Cloud)
- **No per-connection state**: Uses a custom consistent hashing algorithm (Maglev hashing) that produces uniform distribution without storing connection tables
- Runs on commodity Linux servers (not specialized hardware)
- Implements ECMP at the router level — each router hash-distributes packets across Maglev instances
- **Connection draining**: When a Maglev instance is removed, its consistent hash entries are redistributed to other instances with minimal disruption
- Achieves ~10M packets per second per instance using kernel-bypass (custom packet processing)

### Netflix: Zuul

Netflix Zuul is an L7 API gateway and load balancer:

- Handles all Netflix API traffic (~2B+ API requests per day)
- **Dynamic routing rules**: Routes can be changed at runtime without restart (A/B tests, canary deploys)
- **Load shedding**: Under overload, Zuul adaptively drops low-priority requests to protect the system
- **Request passport**: Each request gets a "passport" tracking which filters and routes it passed through (critical for debugging)
- **Canary support**: Zuul natively supports routing a percentage of traffic to canary instances and comparing error rates

### Cloudflare: Unimog

Cloudflare's Unimog handles L4 load balancing across Cloudflare's global network:

- **Anycast-based**: All Cloudflare edge nodes advertise the same IP addresses via BGP. The internet itself routes users to the nearest node.
- **DDoS absorption**: Because traffic is distributed globally by anycast, volumetric DDoS attacks are absorbed across the entire network rather than hitting a single point.
- **No DNS dependency**: Unlike traditional GSLB, anycast routing does not depend on DNS TTLs. Failover happens at the BGP level (seconds to minutes).

### Baseten: AI-Native Load Balancing

Baseten implements KV-cache-aware and LoRA-aware routing for their inference platform:

- **KV-cache routing**: Router tracks session-to-replica mappings and routes multi-turn conversations to the replica holding the warm KV-cache. Reduces TTFT by 5-10x for follow-up turns.
- **LoRA routing**: Router tracks which LoRA adapters are loaded on which replicas. Avoids adapter swap latency (0.5-2 seconds per swap).
- **Autoscaling-aware**: When new replicas are added (autoscale up), they start with empty KV-cache and no LoRA adapters. The router gradually warms them by sending new sessions (not migrating existing ones).

### Uber: Ringpop + Peloton

- **Ringpop**: Uber's consistent hashing library for routing requests to stateful services. Uses SWIM gossip protocol for membership and consistent hash ring for routing. Ensures requests for the same entity (rider, driver, trip) go to the same worker.
- **Peloton**: Uber's internal resource manager that handles load balancing for compute workloads across their fleet. Implements priority-based scheduling and preemption.

---

## Named Design Patterns

This building block primarily enables the following architectural patterns:

### Scaling Reads
Distribute read traffic across read replicas. The load balancer sits between application servers and the database read replicas, routing queries to the least-loaded replica.

```
App Server → LB (read) → Read Replica 1
                       → Read Replica 2
                       → Read Replica 3
          → Primary    → (writes go directly)
```

### Scaling Writes
Route write traffic to the correct shard. The load balancer (or routing layer) uses consistent hashing on the shard key to direct writes to the owning shard.

```
App Server → Router (hash on user_id) → Shard 1 (users A-H)
                                       → Shard 2 (users I-P)
                                       → Shard 3 (users Q-Z)
```

### Managing Long-Running Tasks
Route task submissions to workers with available capacity. Critical for inference platforms where some tasks take milliseconds (short prompts) and others take minutes (long document processing).

```
Task Queue → LB (least connections) → Worker 1 (2 active tasks)
                                    → Worker 2 (0 active tasks) ← next task
                                    → Worker 3 (5 active tasks)
```

### Real-Time Updates
WebSocket connections require connection-level affinity. The load balancer must maintain the connection to the same backend for the lifetime of the WebSocket. Presence state and pub/sub routing depend on knowing which server holds which connections.

```
Client WebSocket → LB (connection affinity) → WS Server 1
  "Which server has user X?"
  → Presence service → "WS Server 1"
  → Route message to WS Server 1 → push to client
```

---

## Appears In Design Exercises

| Exercise | How Load Balancing Is Used |
|----------|--------------------------|
| [[08_high_level_design/01_figma_multiplayer\|01: Figma Multiplayer]] | WebSocket connection affinity for collaboration sessions, presence server routing to track which users are in which documents |
| [[08_high_level_design/04_twitter_timeline\|04: Twitter Timeline]] | Fan-out routing for timeline construction, separate read/write load balancer pools, weighted routing for read replicas |
| [[08_high_level_design/07_llm_inference_platform\|07: LLM Inference Platform]] | KV-cache-aware routing for multi-turn conversations, GPU-aware scheduling, LoRA-aware routing for multi-tenant serving |
| [[08_high_level_design/09_realtime_voice_ai\|09: Real-Time Voice AI]] | Geo-aware GPU routing for low-latency streaming, session affinity for audio processing pipeline |
| [[08_high_level_design/10_distributed_task_queue\|10: Distributed Task Queue]] | Worker pool load distribution with heterogeneous workers, priority-based routing, dead letter handling |
| [[08_high_level_design/12_cdn_design\|12: CDN Design]] | Anycast for edge routing, GSLB for origin selection, consistent hashing for cache distribution |
| [[08_high_level_design/17_payment_processing\|17: Payment Processing]] | Consistent hashing for idempotent routing (same payment ID always hits same processor), HA pair for zero-downtime |
| [[08_high_level_design/18_ride_matching\|18: Ride Matching]] | Geo-partitioned routing for driver/rider matching within geographic cells |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | Ultra-low-latency L4 routing, connection affinity for market data streams, kernel-bypass for order routing |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | WebSocket connection affinity for editing sessions, connection draining during deploys, presence routing for cursor sharing |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery Platform]] | Geo-based routing for regional dispatch services, weighted routing between courier pools, separate LB tiers for customer/restaurant/courier APIs |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking System]] | Burst traffic handling during on-sale events (10x-100x normal), queue-based admission control, consistent hashing for seat-lock routing |

---

## Connections

- **Theory foundations**:
  - [[01_operating_systems/01_processes/processes|Module 01.01: Processes]] — OS scheduling algorithms (round-robin, priority, multilevel feedback queue) directly parallel LB algorithms. Understanding CPU scheduling helps you reason about request scheduling.
  - [[02_networking/02_transport/transport|Module 02.02: Transport]] — TCP connection mechanics, HTTP/2 multiplexing, connection pooling. The LB's behavior is fundamentally shaped by transport-layer semantics.
  - [[04_distributed_systems/03_partitioning/partitioning|Module 04.03: Partitioning]] — Consistent hashing originated in partitioning theory. The same hash ring used for data partitioning is used for load balancer routing.

- **Building blocks**:
  - [[07_building_blocks/10_service_mesh|10: Service Mesh]] — Service meshes implement client-side load balancing via sidecar proxies (Envoy). The mesh control plane distributes routing rules; the data plane (sidecar) executes them.
  - [[07_building_blocks/06_cdns_edge|06: CDNs and Edge]] — CDNs are fundamentally load-balanced systems. Edge routing, anycast, and GSLB are shared infrastructure between CDNs and load balancers.
  - [[07_building_blocks/08_rate_limiting|08: Rate Limiting]] — Rate limiters are often colocated with load balancers since both operate on the request path. The LB enforces routing; the rate limiter enforces quotas.
  - [[07_building_blocks/02_caching|02: Caching]] — Consistent hashing in the LB determines which cache node holds a given key. Cache-aware routing is a form of load balancing.

- **Textbook references**:
  - *Designing Data-Intensive Applications* (Kleppmann), Ch. 6: Partitioning — consistent hashing, rebalancing
  - *The Google SRE Book*, Ch. 20: Load Balancing at the Frontend, Ch. 21: Handling Overload
  - "Maglev: A Fast and Reliable Software Network Load Balancer" (Eisenbud et al., 2016) — Google's L4 LB paper
  - "The Power of Two Random Choices" (Mitzenmacher, 2001) — the theoretical foundation for P2C
  - *TCP/IP Illustrated* (Stevens), Vol. 1 — TCP connection mechanics relevant to L4 load balancing
