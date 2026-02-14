# Building Block 08: Rate Limiting and Load Shedding

## What It Is

Rate limiting controls how many requests a client, user, or IP can make in a given time period. It protects services from abuse, ensures fair resource allocation, and maintains system stability under load. **Load shedding** is the closely related concept of dropping requests when the SYSTEM is overloaded (not just a single client). Together, rate limiting + load shedding form the **immune system** of your infrastructure.

Rate limiting answers: "Is this specific client sending too much traffic?" Load shedding answers: "Is the system as a whole receiving too much traffic?" Both result in rejected requests, but the trigger and the policy are fundamentally different. A well-designed system needs both.

The key insight is that rate limiting is **proactive** (enforces pre-defined limits regardless of system health) while load shedding is **reactive** (activates when the system detects it is degrading). A service operating at 30% capacity still enforces rate limits on abusive clients. A service at 99% capacity sheds low-priority traffic even from well-behaved clients.

---

## When to Use It

| Scenario | Why It Helps | Example |
|----------|-------------|---------|
| Public APIs | Prevent abuse, enforce tier-based limits | Stripe: 100 req/s for standard, 200 req/s for enterprise |
| Shared infrastructure | Prevent one tenant from starving others | Multi-tenant SaaS where one customer runs a bulk import |
| Expensive operations | Protect limited compute resources | ML inference endpoints, report generation, search queries |
| DDoS protection | Drop malicious traffic before it reaches backends | Cloudflare rate limiting rules at the edge |
| Graceful degradation | Serve important requests, shed the rest | Stripe shedding test-mode traffic before shedding payments |
| Compliance and fairness | Meet contractual SLAs across tenants | Cloud providers throttling burst beyond provisioned capacity |

### When NOT to Rate Limit

- **Internal service-to-service communication**: Use circuit breakers and backpressure instead. Rate limiting assumes untrusted or semi-trusted callers. Internal services should cooperate, not compete.
- **Already-queued work**: If requests are in a message queue, the queue itself provides backpressure. Rate limiting on top adds latency without benefit.
- **Idempotent retry-safe endpoints at low scale**: At small scale, retries with exponential backoff are sufficient. Rate limiting adds complexity before it is needed.

---

## How It Works

### Algorithm Deep-Dive

#### Token Bucket

The most widely used algorithm in production. A bucket holds tokens that are refilled at a steady rate. Each request consumes one token. When the bucket is empty, requests are rejected (or queued).

```
Bucket capacity: 10 tokens
Refill rate: 2 tokens/second

t=0:  [●●●●●●●●●●] 10 tokens (full)
      3 requests arrive → consume 3 tokens
t=0:  [●●●●●●●○○○] 7 tokens remaining

t=1:  [●●●●●●●●●○] 9 tokens (+2 refill, capped at capacity)
      5 requests arrive → consume 5
t=1:  [●●●●○○○○○○] 4 tokens remaining

t=2:  [●●●●●●○○○○] 6 tokens (+2 refill)
      8 requests arrive → serve 6, REJECT 2
t=2:  [○○○○○○○○○○] 0 tokens remaining

t=3:  [●●○○○○○○○○] 2 tokens (+2 refill)
```

**Key property**: Allows **bursts** up to bucket capacity while maintaining a long-term average rate equal to the refill rate. This is exactly what most APIs want -- tolerate short spikes, enforce sustained limits.

**Two parameters to tune**:
- **Capacity** (burst size): How many requests can arrive simultaneously before any are rejected
- **Refill rate** (sustained rate): The long-term average requests per second allowed

**Used by**: AWS API Gateway, Stripe, NGINX (`limit_req` with `burst`), most production rate limiters.

```mermaid
flowchart TD
    A[Request arrives] --> B{Tokens available?}
    B -->|Yes| C[Consume 1 token]
    C --> D[Process request]
    B -->|No| E[Reject with 429]
    F[Background: refill tokens at steady rate] -.-> B
```

#### Leaky Bucket

Requests enter a FIFO queue (the bucket) and are processed at a **constant** output rate. If the queue is full, new arrivals are rejected. Think of it as a network shaper -- it produces perfectly smooth output regardless of bursty input.

```
Input (bursty):    ████  █  ████████    ██
                   ↓↓↓↓  ↓  ↓↓↓↓↓↓↓↓    ↓↓
Queue:            [████████████████████████]  ← fixed size
                   ↓  ↓  ↓  ↓  ↓  ↓  ↓  ↓
Output (smooth):   █  █  █  █  █  █  █  █
```

**Difference from token bucket**: Leaky bucket does NOT allow bursts. Output rate is always constant. Token bucket allows bursts up to capacity, then enforces the sustained rate. In practice, token bucket is preferred because bursts are normal in real traffic patterns.

**Used by**: Traffic shaping in network devices, ATM networks (historical).

#### Fixed Window Counter

Count requests in fixed time windows (e.g., per minute). Reset the counter at each window boundary.

```
Window 1 (0:00-0:59)         Window 2 (1:00-1:59)
Limit: 100 requests/minute

[...........████████████]    [████████████...........]
             ↑ 100 reqs       ↑ 100 reqs
             at 0:50           at 1:00

Result: 200 requests in 10 seconds! (limit was 100/minute)
```

**The boundary burst problem**: A client sends 100 requests at 0:59 and 100 more at 1:00. They have technically stayed within the per-window limit, but the system experienced 200 requests in 2 seconds. This 2x burst at window boundaries makes fixed windows unsuitable for strict rate enforcement.

**Pros**: Simple to implement (single counter + TTL in Redis), O(1) memory per key.
**Cons**: Boundary burst allows up to 2x the intended rate.

#### Sliding Window Log

Store the **timestamp** of every request in a sorted set. To check the limit, count entries within the last N seconds.

```python
def check_rate_limit(user_id, limit, window_seconds):
    now = time.time()
    window_start = now - window_seconds
    key = f"rate_limit:{user_id}"

    # Remove entries outside the window
    redis.zremrangebyscore(key, 0, window_start)

    # Count entries in window
    count = redis.zcard(key)

    if count < limit:
        redis.zadd(key, {str(now): now})
        redis.expire(key, window_seconds)
        return True  # allowed
    return False  # rate limited
```

**Pros**: Perfectly accurate -- no boundary burst problem.
**Cons**: Memory-intensive. Storing every timestamp for every user. At 1000 req/min per user with 10M users, that is 10 billion timestamps. Not practical at scale.

#### Sliding Window Counter (Best Balance)

Combines the memory efficiency of fixed windows with the accuracy of sliding windows. Uses a **weighted average** of the current and previous window counts.

```
Previous window count: 80
Current window count: 30
Current position: 40% into current window
Limit: 100 requests/window

Estimated rate = previous × (1 - position) + current
               = 80 × (1 - 0.4) + 30
               = 80 × 0.6 + 30
               = 48 + 30
               = 78

78 < 100 → ALLOW
```

```
Timeline:
├── Previous Window ──┤── Current Window ──┤
│   count: 80         │   count: 30        │
│                     │ ▲ 40% in           │
│     [●●●●●●●●●●]   │ [●●●○○○○○○○]       │
│                     │                    │
│◄─── 60% weight ───►│                    │
│     = 48            │    + 30 = 78       │
```

**Pros**: Only two counters per key (O(1) memory). Smooths out boundary bursts. Accuracy within 0.003% of sliding window log in Cloudflare's benchmarks.
**Cons**: Approximate (not exact). Good enough for virtually all production use cases.

**Used by**: Cloudflare, Redis rate limiting modules, most modern rate limiters.

---

### Rate Limiting Dimensions

A production rate limiter enforces limits across **multiple dimensions simultaneously**. A request that passes one dimension check can still be rejected by another.

```
Request arrives with:
  - API key: sk_live_abc123
  - IP: 203.0.113.42
  - Endpoint: POST /v1/charges
  - Tenant: org_stripe_acme

Check ALL dimensions:
  ┌─────────────────────┬────────┬────────┐
  │ Dimension           │ Limit  │ Current│
  ├─────────────────────┼────────┼────────┤
  │ Per API key         │ 100/s  │ 45     │ ✓
  │ Per IP              │ 50/s   │ 12     │ ✓
  │ Per endpoint        │ 25/s   │ 24     │ ✓ (close!)
  │ Per tenant (global) │ 500/s  │ 310    │ ✓
  │ System-wide         │ 10K/s  │ 8,200  │ ✓
  └─────────────────────┴────────┴────────┘

  ALL pass → request is allowed
  ANY fails → request is rejected (429)
```

| Dimension | Use Case | Gotchas |
|-----------|----------|---------|
| **Per user / API key** | Most common. Tier-based (free: 100/min, pro: 1000/min) | Key rotation, multiple keys per user |
| **Per IP** | Fallback when no authentication available | NAT puts thousands of users behind one IP. Mobile carriers, corporate firewalls, university networks |
| **Per endpoint** | Expensive endpoints get lower limits | Must define per-route, adds configuration burden |
| **Per tenant** | Multi-tenant: limit total usage per organization | All users in an org share the quota |
| **Global** | System-wide limit to protect infrastructure | Blunt instrument -- no fairness between clients |
| **Composite** | Multiple dimensions simultaneously | Complex to configure, debug, and communicate to users |

---

### Load Shedding

When the **system** is overloaded -- not just one client exceeding their limit -- load shedding drops requests to prevent cascading failure. The system protects itself by deliberately failing some requests so the rest can succeed.

#### Priority-Based Shedding (Stripe's Approach)

Stripe assigns every request a priority class and sheds from the bottom up:

```
Priority Levels (shed from bottom first):

  ┌──────────────────────────────────┐
  │ 1. CRITICAL: payment creation     │ ← always serve
  │    (revenue-generating)           │
  ├──────────────────────────────────┤
  │ 2. POST: mutations                │ ← serve if possible
  │    (create customer, update sub)  │
  ├──────────────────────────────────┤
  │ 3. GET: reads                     │ ← shed early
  │    (list charges, fetch balance)  │
  ├──────────────────────────────────┤
  │ 4. TEST MODE: test traffic        │ ← shed immediately
  │    (test API keys)                │
  └──────────────────────────────────┘

Normal load:   serve all 4 levels
High load:     shed level 4 (test mode)
Critical load: shed levels 3+4 (reads + test)
Emergency:     shed levels 2+3+4 (only payments)
```

This ensures that even under extreme load, the most important operations (revenue-generating payments) continue to work.

#### CoDel-Inspired Shedding

Borrowed from network congestion control (Controlled Delay). Measure how long requests wait in the queue. If wait time exceeds a threshold, start shedding new arrivals -- they would be slow anyway (their latency budget is already consumed by queuing).

```
Queue wait time monitoring:

Normal:    Req waits 2ms  → process normally
Degraded:  Req waits 50ms → process (warn in metrics)
Overload:  Req waits 200ms → SHED (client timeout is 500ms,
                              by the time we finish processing
                              the client has already given up)
```

**Key insight**: A request that has already waited 200ms in a queue for a service with a 500ms SLA has only 300ms left for actual processing. If processing typically takes 400ms, this request will fail anyway. Shedding it immediately frees resources for requests that can still succeed.

#### Adaptive Concurrency Limits

Instead of static thresholds, dynamically adjust the maximum number of concurrent requests based on observed latency (Netflix's approach):

```
┌─────────────────────────────────────────────┐
│  Adaptive Concurrency Limit                  │
│                                              │
│  Observe: P99 latency rising                 │
│  Action:  Reduce concurrency limit           │
│                                              │
│  Observe: P99 latency stable/falling         │
│  Action:  Slowly increase concurrency limit  │
│                                              │
│  limit = limit × (1 - gradient)              │
│  where gradient = (newRTT - minRTT) / newRTT │
│                                              │
│  Libraries: Netflix/concurrency-limits       │
└─────────────────────────────────────────────┘
```

---

### Bloom Filters for Space-Efficient Tracking

In rate limiting systems that need to track unique events (unique visitors, unique IPs, unique API keys hitting an endpoint), storing every identifier exactly is expensive at scale.

**Bloom filters** provide space-efficient probabilistic membership testing:

```
Insert "192.168.1.1" into Bloom filter:
  hash1("192.168.1.1") = 3   → set bit 3
  hash2("192.168.1.1") = 7   → set bit 7
  hash3("192.168.1.1") = 12  → set bit 12

Bit array: [0 0 0 1 0 0 0 1 0 0 0 0 1 0 0 0]
                  ↑           ↑             ↑

Check "10.0.0.1":
  hash1("10.0.0.1") = 3   → bit 3 = 1 ✓
  hash2("10.0.0.1") = 5   → bit 5 = 0 ✗ → DEFINITELY NOT IN SET

Check "192.168.1.1":
  hash1 = 3 → 1 ✓
  hash2 = 7 → 1 ✓
  hash3 = 12 → 1 ✓ → PROBABLY IN SET (could be false positive)
```

| Property | Value |
|----------|-------|
| Lookup time | O(k) where k = number of hash functions (typically 3-7) |
| False positives | Possible (rate an allowed request as over-limit) |
| False negatives | Impossible (never miss a true over-limit client) |
| Space for 1M items at 1% FP rate | ~1.2 MB |
| Space for 1M items at 0.1% FP rate | ~1.8 MB |

**Use case in rate limiting**: Track unique IPs hitting an endpoint in a time window without storing every IP. When the Bloom filter says "not seen," it is definitely a new IP. When it says "seen," it is probably a repeat (with a small false positive rate).

**Counting Bloom filters** extend the basic Bloom filter to support decrement operations, enabling sliding window tracking where entries can be removed when they age out.

Cross-reference: [[03_databases/databases|Module 03]] for Bloom filter theory, [[03_databases/02_indexing/indexing|Module 03.02]] for how LSM-trees use Bloom filters to avoid unnecessary disk reads.

---

### Distributed Rate Limiting Architecture

When rate limiting spans multiple service instances, you need a strategy for sharing state. Three architectures exist, each with different accuracy/latency trade-offs:

```
Architecture 1: Centralized (Redis)          Architecture 2: Hybrid (Local + Sync)
┌──────┐  ┌──────┐  ┌──────┐               ┌──────┐  ┌──────┐  ┌──────┐
│Inst 1│  │Inst 2│  │Inst 3│               │Inst 1│  │Inst 2│  │Inst 3│
│check │  │check │  │check │               │local │  │local │  │local │
│every │  │every │  │every │               │count │  │count │  │count │
│  req │  │  req │  │  req │               │+sync │  │+sync │  │+sync │
└──┬───┘  └──┬───┘  └──┬───┘               └──┬───┘  └──┬───┘  └──┬───┘
   │         │         │                       │    every    │
   └─────────┼─────────┘                       │    500ms    │
             ▼                                 └──────┼──────┘
        ┌─────────┐                                   ▼
        │  Redis  │                              ┌─────────┐
        │ (exact  │                              │  Redis   │
        │  count) │                              │ (lagging │
        └─────────┘                              │   count) │
                                                 └─────────┘
Accuracy: Exact                              Accuracy: ±10-20%
Latency:  +0.5-2ms per request               Latency:  ~0ms (local check)
Scale:    ≤10K RPS                           Scale:    10K-500K RPS

Architecture 3: Fully Local (Sampling)
┌──────┐  ┌──────┐  ┌──────┐
│Inst 1│  │Inst 2│  │Inst 3│
│local │  │local │  │local │
│limit │  │limit │  │limit │
│= N/3 │  │= N/3 │  │= N/3 │
└──────┘  └──────┘  └──────┘
  No shared state — each instance
  gets 1/instance_count of the quota

Accuracy: ±30-50% (depends on traffic distribution)
Latency:  ~0ms
Scale:    500K+ RPS
```

**Choosing the right architecture**: Start with Architecture 1. Move to Architecture 2 when Redis latency becomes a concern (>10K RPS or strict latency budget). Move to Architecture 3 only for extreme scale or when availability of the rate limiter itself matters more than accuracy.

---

### Response Headers

Standard headers to communicate rate limit status to clients. These headers are critical for building well-behaved API clients that respect limits and back off gracefully.

**Successful request (within limits)**:

```http
HTTP/1.1 200 OK
X-RateLimit-Limit: 1000
X-RateLimit-Remaining: 847
X-RateLimit-Reset: 1640000060
```

**Rate-limited request**:

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 30
X-RateLimit-Limit: 1000
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1640000060
Content-Type: application/json

{
  "error": {
    "type": "rate_limit_error",
    "message": "Too many requests. Please retry after 30 seconds.",
    "retry_after": 30
  }
}
```

| Header | Meaning | Notes |
|--------|---------|-------|
| `X-RateLimit-Limit` | Maximum requests allowed in the window | Per the active dimension that triggered the limit |
| `X-RateLimit-Remaining` | Requests remaining in the current window | Helps clients pace themselves |
| `X-RateLimit-Reset` | Unix timestamp when the window resets | Clients know exactly when to retry |
| `Retry-After` | Seconds to wait before retrying | Standard HTTP header (RFC 7231) |

**IETF draft standard**: The `RateLimit` header field (RFC draft) proposes standardizing these as `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset` (without the `X-` prefix). Adoption is growing.

---

## Implementation Patterns

### Redis-Based Distributed Rate Limiter

The most common production pattern. Uses Redis for shared state across all service instances.

**Fixed window with INCR + EXPIRE** (simplest):

```python
def check_rate_limit(user_id: str, limit: int, window_seconds: int) -> bool:
    """Returns True if request is allowed, False if rate limited."""
    window = int(time.time() / window_seconds)
    key = f"rate_limit:{user_id}:{window}"

    # INCR is atomic: creates key with value 1 if not exists
    current = redis.incr(key)

    if current == 1:
        # First request in this window — set expiry
        redis.expire(key, window_seconds)

    return current <= limit
```

**Race condition warning**: The `INCR` and `EXPIRE` are two separate commands. If the process crashes between them, the key persists without a TTL (memory leak). Use a Lua script for atomicity:

```lua
-- Atomic fixed window rate limiter (Lua script in Redis)
local key = KEYS[1]
local limit = tonumber(ARGV[1])
local window = tonumber(ARGV[2])

local current = redis.call('INCR', key)
if current == 1 then
    redis.call('EXPIRE', key, window)
end

if current > limit then
    return 0  -- rejected
else
    return 1  -- allowed
end
```

**Token bucket with Lua** (for burst support):

```lua
-- Token bucket rate limiter (Lua script in Redis)
local key = KEYS[1]
local capacity = tonumber(ARGV[1])     -- max tokens
local refill_rate = tonumber(ARGV[2])  -- tokens per second
local now = tonumber(ARGV[3])          -- current timestamp

local bucket = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens = tonumber(bucket[1]) or capacity
local last_refill = tonumber(bucket[2]) or now

-- Calculate tokens to add since last refill
local elapsed = now - last_refill
local new_tokens = math.min(capacity, tokens + (elapsed * refill_rate))

if new_tokens >= 1 then
    new_tokens = new_tokens - 1
    redis.call('HMSET', key, 'tokens', new_tokens, 'last_refill', now)
    redis.call('EXPIRE', key, math.ceil(capacity / refill_rate) * 2)
    return 1  -- allowed
else
    redis.call('HMSET', key, 'tokens', new_tokens, 'last_refill', now)
    redis.call('EXPIRE', key, math.ceil(capacity / refill_rate) * 2)
    return 0  -- rejected
end
```

### Local + Distributed Hybrid

At high scale, checking Redis on every request adds unacceptable latency. The hybrid approach splits rate limiting between local (in-process) and distributed (Redis) layers.

```
┌─────────────────────────────────────────────────────────┐
│                  Service Instance A                      │
│                                                          │
│  ┌──────────────────────────────────┐                    │
│  │  Local Rate Limiter               │                    │
│  │  - Allocated quota: 250 req/s     │                    │
│  │  - Token bucket in memory         │                    │
│  │  - NO network hop                 │                    │
│  │  - Checks every request           │                    │
│  └──────────┬───────────────────────┘                    │
│             │ periodic sync (every 1-5s)                 │
│             ▼                                            │
│  ┌──────────────────────────────────┐                    │
│  │  Redis (Central)                  │                    │
│  │  - Global limit: 1000 req/s       │                    │
│  │  - Allocates quotas to instances  │                    │
│  │  - Reconciles actual usage        │                    │
│  └──────────────────────────────────┘                    │
│                                                          │
│  If Redis is down: use local limits only                 │
│  (over-allow rather than over-restrict)                  │
└─────────────────────────────────────────────────────────┘
```

**How quota allocation works**:

1. Global limit is 1000 req/s. There are 4 service instances.
2. Each instance gets 1000/4 = 250 req/s local quota.
3. Every 1-5 seconds, each instance reports actual usage to Redis.
4. Redis rebalances quotas: if Instance A used only 50, and Instance B used 400, shift quota from A to B.

**Failure mode**: If Redis goes down, each instance continues with its last-known quota. The system may slightly over-allow (4 instances each allowing 250 = 1000 total) but never completely stops rate limiting. This is the correct trade-off: over-allowing is preferable to blocking all traffic because the rate limiter is broken.

**Used by**: Google, Meta, Lyft (Envoy proxy's rate limiting service).

### API Gateway Integration

Rate limiting at the gateway layer (before requests reach your application):

```mermaid
flowchart LR
    A[Client] --> B[API Gateway]
    B -->|Rate limit check| C{Within limits?}
    C -->|Yes| D[Backend Service]
    C -->|No| E[429 Too Many Requests]

    style B fill:#f9f,stroke:#333
    style E fill:#f66,stroke:#333
```

| Gateway | Rate Limiting Features |
|---------|----------------------|
| **AWS API Gateway** | Token bucket per API key, per-stage, per-method. Burst + sustained rate. |
| **Kong** | Plugin-based: fixed window, sliding window, Redis-backed for distributed. |
| **NGINX** | `limit_req` directive: leaky bucket with configurable burst. `limit_conn` for concurrent connections. |
| **Envoy** | Local and global rate limiting. Global uses external rate limit service (gRPC). |
| **Cloudflare** | Per-zone rules at the edge. Match on URI, IP, headers. Configurable action (block, challenge, log). |

**Advantage of gateway-level**: Application code has no rate limiting logic. Configuration-driven. Malicious traffic is rejected before consuming backend resources.

**Disadvantage**: Less context-aware. The gateway may not know the user's subscription tier, the cost of the specific operation, or the current system load. Complex policies often require application-level rate limiting in addition to gateway-level.

### Adaptive Rate Limiting

Instead of static limits, dynamically adjust based on system health:

```
┌──────────────────────────────────────────────────────┐
│              Feedback Loop                             │
│                                                       │
│  System Metrics ──→ Controller ──→ Rate Limit Config  │
│                                                       │
│  Inputs:                    Outputs:                  │
│  - CPU utilization          - Per-client limits        │
│  - P99 latency              - Global limits            │
│  - Error rate (5xx)         - Load shed threshold      │
│  - Queue depth                                        │
│  - Memory pressure                                    │
│                                                       │
│  Rules:                                               │
│  CPU > 80%       → reduce limits by 20%               │
│  Error rate > 5% → reduce limits by 50%               │
│  All healthy     → slowly increase limits (+5%/min)   │
└──────────────────────────────────────────────────────┘
```

**Implementation considerations**:
- Increase limits slowly (avoid oscillation)
- Decrease limits quickly (react fast to overload)
- Use hysteresis: do not increase limits until the system has been healthy for N seconds
- Bound the adjustment range: never go below 10% or above 200% of the baseline limit

**Used by**: Netflix (concurrency-limits library), AWS (adaptive throttling in SDKs).

---

## Scale Characteristics

| Scale | Architecture | What Works | What Breaks |
|-------|-------------|-----------|-------------|
| **10 RPS** | In-process counter, no external state | `dict` with timestamps | Nothing |
| **1K RPS** | Single Redis instance for rate limit state | Redis handles 100K+ ops/s easily | Nothing |
| **10K RPS** | Redis with Lua scripts for atomicity | Atomic check-and-increment | Redis latency (0.5-1ms) adds to every request path |
| **100K RPS** | Local rate limiter + periodic Redis sync | Hybrid reduces Redis load 10-50x | Accuracy degrades (local counts lag behind global state by sync interval) |
| **1M RPS** | Fully local rate limiting, sampling-based, Bloom filters for unique tracking | Each instance enforces independently | Cannot maintain exact global counts. Accept approximate enforcement (within 10-20% of true limit) |

### What Happens at Each Breakpoint

**10K RPS breakpoint**: Every request incurs a Redis round-trip (~0.5ms). At P99, this might be 2-5ms. If your latency budget is 50ms, spending 5ms on rate limiting is 10% overhead. Start caching rate limit decisions locally for short intervals (100-500ms).

**100K RPS breakpoint**: Redis is no longer checked per-request. Each instance gets a local quota and syncs periodically. The trade-off: a user sending requests to multiple instances may slightly exceed their limit during the sync interval. For most use cases, exceeding by 10-20% for a few seconds is acceptable.

**1M RPS breakpoint**: Centralized state of any kind becomes a bottleneck. Rate limiting is fully local, with sampling to estimate global rates. Bloom filters track unique clients without storing every identifier. Exact enforcement is impossible at this scale -- and that is fine. The goal is not perfect enforcement but preventing abuse and protecting infrastructure.

---

## Trade-offs and Anti-patterns

### Trade-offs

| Decision | Option A | Option B | When to Choose A | When to Choose B |
|----------|----------|----------|-----------------|-----------------|
| Algorithm | Token bucket | Sliding window counter | Need to allow bursts (APIs) | Need smooth rate enforcement (background jobs) |
| Enforcement location | API gateway | Application code | Simple per-route limits | Context-dependent limits (user tier, operation cost) |
| State storage | Centralized (Redis) | Distributed (local + sync) | Need exact enforcement (<10K RPS) | Need low latency (>10K RPS) |
| Rejection behavior | Hard reject (429) | Queuing with backpressure | Stateless APIs | Streaming or async workloads |
| Failure mode | Fail open (allow all) | Fail closed (reject all) | Prefer availability (public API) | Prefer safety (payment processing) |

### Anti-patterns

**Rate limiting at the wrong layer**: Rate limiting in the application but not at the load balancer means malicious traffic still consumes LB connections, TLS termination, and network bandwidth. Always rate limit as early as possible (edge > gateway > application).

**Exact enforcement at extreme scale**: At 1M+ RPS, requiring every request to check a centralized store (Redis) adds 0.5-2ms to every request and creates a single point of failure. Accept approximate enforcement. A user exceeding their limit by 5% for a few seconds is not a crisis.

**Rate limiting by IP only**: NAT puts thousands of legitimate users behind one IP address. Corporate firewalls, mobile carriers (CGNAT), university networks, and VPNs all share IPs. Rate limiting by IP alone will block legitimate users while determined attackers rotate IPs. Use API keys when possible, IP as a fallback.

**No `Retry-After` header**: Returning 429 without `Retry-After` forces clients to guess when to retry. This causes retry storms (all clients retry simultaneously) or excessive backoff (clients wait too long). Always include `Retry-After` with a concrete value.

**Rate limiting internal services**: Internal services should use circuit breakers ([[07_building_blocks/07_circuit_breakers|Building Block 07]]) and backpressure, not rate limiting. Rate limiting assumes untrusted callers who might not cooperate. Internal services can implement cooperative flow control (gRPC flow control, TCP backpressure, message queue consumer throttling).

**Load shedding without priority**: Shedding requests randomly is better than nothing but wastes valuable requests. A random shed might drop a payment creation request while allowing a test-mode list request. Always assign priority to request types and shed from the lowest priority up.

**Static limits that never change**: Setting a rate limit once and forgetting about it. Traffic patterns change (new features, viral events, customer growth). Limits should be reviewed periodically and ideally adjusted automatically based on system health (see Adaptive Rate Limiting).

**Not exempting health checks and internal probes**: If your rate limiter blocks health check endpoints, the load balancer removes the instance from rotation, reducing capacity, which increases load on remaining instances, which triggers more rate limiting. Health checks, readiness probes, and internal metrics endpoints should always be exempt.

**Ignoring clock skew in distributed rate limiting**: When rate limit counters span multiple instances with unsynchronized clocks, window boundaries diverge. Instance A thinks the 1-minute window resets at :00.000, instance B at :00.150 (150ms skew). During the overlap, a user gets double their allowed rate. At scale, NTP clock skew (typically 1-10ms, but up to 100ms+ under load) means sliding window counters across instances will never perfectly agree. Mitigation: use server-side timestamps from the Redis instance (not local clocks) for window calculations, or accept that distributed rate limiting is inherently approximate and size limits with a safety margin (set limit to 90% of true capacity).

**Distributed counting inaccuracy without acknowledgment**: Running local counters with periodic sync to Redis creates a window where the global count is stale. With 10 instances syncing every 500ms, a user could send 10x their limit in the first 500ms (one full allowance per instance) before the counters converge. This is acceptable for most APIs but dangerous for resource-intensive operations. For critical limits (payment processing, expensive GPU operations), always check centralized state synchronously.

---

## Real-World Examples

### Stripe

The canonical example of production rate limiting done well.

- **Algorithm**: Token bucket, per API key
- **Limits**: 100 requests/second (standard), higher for enterprise
- **Load shedding**: Priority-based (Critical > POST > GET > Test mode). During incidents, test-mode traffic is shed first, then reads, then writes, then never critical payments.
- **Implementation**: Custom middleware that classifies every request by priority at entry. Shed decisions are made at the load balancer layer based on system health metrics.
- **Headers**: Standard `X-RateLimit-*` headers on every response
- **Published**: "Rate Limiting, Subtleties and Gotchas" (Stripe blog), "Designing Robust Rate Limiting at Scale" (Stripe engineering talk)

### GitHub

- **Limits**: 5,000 requests/hour per authenticated user. 60/hour for unauthenticated (by IP).
- **GraphQL**: Separate point-based system. Each query has a "cost" based on the nodes it requests. Budget: 5,000 points/hour.
- **Search API**: Stricter limits (30 requests/minute) because search is expensive.
- **Abuse detection**: Beyond simple rate limiting, GitHub detects abuse patterns (scraping, credential stuffing) and applies progressive restrictions.
- **Headers**: Full `X-RateLimit-*` suite. `X-RateLimit-Resource` indicates which rate limit pool the request counted against.

### Cloudflare

- **Edge rate limiting**: Rules evaluated at 300+ PoPs worldwide, before traffic reaches the customer's origin server.
- **Configurable matching**: Rate limit by URL path, HTTP method, request headers, source IP, ASN.
- **Actions**: Block (429), JS challenge, managed challenge, log only.
- **Scale**: Processes millions of rate limit rule evaluations per second across their edge network.
- **Advanced**: Rate limiting tied to Bot Management scores. Known bots get different limits than verified humans.

### Discord

- **Per-route buckets**: Each API endpoint has its own rate limit bucket. A separate bucket for `POST /channels/{id}/messages` vs `GET /users/@me`.
- **Headers**: Returns `X-RateLimit-Bucket` (opaque bucket identifier) so clients can track limits per endpoint group.
- **Global limit**: 50 requests/second across all endpoints, per bot token.
- **Interaction limits**: Webhook and interaction endpoints have separate, more generous limits.
- **Client behavior**: Official Discord libraries implement client-side rate limit tracking to avoid ever hitting server-side limits.

### Twitter/X

- **Window-based**: Rate limits per endpoint per 15-minute window.
- **Context-dependent**: Different limits for app-only auth (higher) vs user-context auth (lower).
- **Tiered access**: Free, Basic, Pro, Enterprise tiers with different rate limits per endpoint.
- **Search**: Particularly strict limits (180 requests/15 min) due to computational cost.
- **Rate limit response**: Returns detailed JSON body explaining which limit was hit and when it resets.

### Google Cloud / AWS

- **Per-project quotas**: Each GCP project / AWS account has default quotas per API. Can request increases.
- **Per-region**: Quotas are often per-region, not global. Spreading traffic across regions gives higher aggregate limits.
- **Burst vs sustained**: AWS distinguishes between burst rate (short-term, token bucket) and sustained rate (long-term average). API Gateway: 10,000 req/s burst, 5,000 req/s sustained (default).
- **Retry behavior**: AWS SDKs implement exponential backoff with jitter automatically when they receive 429 or 503.

---

## Named Design Patterns

This building block enables several of the named patterns in [[07_building_blocks/building_blocks|Module 07]]:

### Scaling Writes

Load shedding protects the write path from overload. When write volume exceeds what the database can handle, shedding low-priority writes (analytics events, audit logs) preserves capacity for critical writes (transactions, user actions). This is distinct from backpressure -- load shedding drops requests entirely, while backpressure slows the sender.

### Dealing with Contention

Rate limiting reduces contention by limiting the number of concurrent requests competing for the same resource. If 10,000 users try to buy the last concert ticket simultaneously, rate limiting ensures only a manageable number of requests reach the inventory service at once. The rest receive 429 and can retry (with jitter), spreading the contention over time.

### Scaling Reads

Rate limiting protects read infrastructure from abuse. A single user querying an analytics dashboard 1,000 times per second can overwhelm read replicas and caches. Per-user read rate limits ensure fair access to shared read infrastructure, especially for expensive queries (search, aggregation, reporting).

### Managing Long-Running Tasks

Job submission rate limits prevent queue overload. Without rate limiting on task submission, a single client can flood the task queue (e.g., triggering 100,000 video transcoding jobs simultaneously), starving other users. Rate limiting job submission by user/tenant ensures fair resource allocation across the worker pool.

### Graceful Degradation (Implementation of Multiple Patterns)

Rate limiting and load shedding are primary mechanisms for graceful degradation, which crosscuts several of the named patterns. Instead of the entire system crashing under load, the system deliberately rejects some requests while continuing to serve others. Combined with priority classification, the system degrades from "full service" through "reduced service" to "critical-only service" — never reaching "no service." This enables both **Scaling Writes** (shed low-priority writes to protect the write path) and **Dealing with Contention** (limit concurrent requests competing for the same resource).

---

## Appears In Design Exercises

| Exercise | How Rate Limiting / Load Shedding Is Used |
|----------|------------------------------------------|
| [[08_high_level_design/04_twitter_timeline\|04: Twitter Timeline]] | Tweet submission rate limits (prevent spam), API rate limiting per consumer tier, fan-out rate limiting for celebrity tweets |
| [[08_high_level_design/05_notification_system\|05: Notification System]] | Per-user notification rate limits (prevent notification fatigue/spam), per-channel limits (email: lower, push: higher), global send rate limits to protect downstream providers |
| [[08_high_level_design/07_llm_inference_platform\|07: LLM Inference Platform]] | Token-based rate limiting (tokens/minute, not just requests/minute), per-model limits (GPT-4 stricter than GPT-3.5), priority-based load shedding (paid > free tier) |
| [[08_high_level_design/11_feature_flag_system\|11: Feature Flags]] | SDK polling rate limits (prevent thundering herd on flag changes), management API rate limits, webhook delivery rate limiting |
| [[08_high_level_design/12_cdn_design\|12: CDN Design]] | Origin rate limiting (protect customer origins from cache miss storms), per-zone rate limit rules, edge-based DDoS mitigation |
| [[08_high_level_design/17_payment_processing\|17: Payment Processing]] | Load shedding under peak (protect payment processing pipeline), priority: payment creation > refunds > reporting, fail-closed rate limiting (reject unknown traffic) |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | Order submission rate limits (prevent market manipulation, comply with exchange rules), market data API rate limits, circuit breakers triggered by rate limit violations |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | Edit rate limits per user per document (prevent accidental flooding from buggy clients), API rate limits for import/export operations |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery Platform]] | Order submission rate limits per customer, restaurant API rate limits (menu updates, order confirmations), courier location update rate capping |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking System]] | Purchase rate limits during high-demand on-sales (fairness enforcement), search rate limits to protect against bots/scalpers, queue-based admission control with rate-limited dequeue |

---

## Connections

### Theory Modules

- **[[01_operating_systems/03_concurrency/concurrency|Module 01.03 (Concurrency)]]**: Semaphores are a form of rate limiting -- they control how many threads can access a resource concurrently. A semaphore with count N is functionally equivalent to a local rate limiter allowing N concurrent requests. The same fairness and starvation concerns apply.
- **[[03_databases/02_indexing/indexing|Module 03.02 (Indexing)]]**: Bloom filters for space-efficient tracking of unique clients. LSM-trees use Bloom filters to avoid unnecessary disk reads -- the same data structure serves different purposes across different system layers.
- **[[04_distributed_systems/06_stream_processing/stream_processing|Module 04.06 (Stream Processing)]]**: Windowed counting in stream processing (tumbling windows, sliding windows, session windows) is the same algorithmic problem as rate limiting window calculation. Kafka Streams' windowed aggregations implement the same logic used in sliding window rate limiters.
- **[[04_distributed_systems/03_partitioning/partitioning|Module 04.03 (Partitioning)]]**: Distributed rate limiting across multiple instances uses the same consistent hashing concepts as data partitioning. Assigning rate limit keys to Redis shards is a partitioning problem.

### Building Blocks

- **[[07_building_blocks/01_load_balancing|01: Load Balancing]]**: Rate limiting is often implemented at the load balancer / API gateway layer. NGINX `limit_req`, Envoy rate limiting service, AWS ALB connection limits. Rate limiting and load balancing are complementary: the LB distributes traffic, the rate limiter caps it.
- **[[07_building_blocks/02_caching|02: Caching]]**: Rate limit state (counters, token buckets) is typically stored in Redis -- the same infrastructure used for caching. Cache rate limit decisions locally for a short period to reduce Redis load. Caching reduces load (fewer requests reach backends), rate limiting caps load (no client can send too many).
- **[[07_building_blocks/05_api_design|05: API Design]]**: Rate limit headers (`X-RateLimit-*`, `Retry-After`) are part of API design. Error response format for 429 responses. Rate limit documentation is a critical part of API documentation. Tier-based rate limits tied to API key/subscription level.
- **[[07_building_blocks/03_message_queues|03: Message Queues]]**: Message queues provide natural backpressure as an alternative to rate limiting for async workloads. Consumer rate limiting (controlling how fast consumers pull from the queue) shapes processing throughput.

### Textbook References

- **DDIA Chapter 8 (The Trouble with Distributed Systems)**: Discusses overload, timeouts, and the challenge of distributed rate limiting when clocks are not perfectly synchronized.
- **"Rate Limiting Strategies and Techniques" (Stripe blog)**: Practical production guide covering token bucket implementation, priority-based load shedding, and client communication.
- **"Scaling Memcache at Facebook" (NSDI 2013)**: While primarily about caching, discusses thundering herd prevention (leases) which is closely related to rate limiting patterns.
- **"How We Built Rate Limiting Capable of Scaling to Millions of Domains" (Cloudflare blog)**: Edge rate limiting architecture at global scale.
- **"An Alternative Approach to Rate Limiting" (Figma blog)**: Sliding window counter implementation with Redis, including the weighted average formula and accuracy analysis.
- **"Performance Under Load" (Netflix blog)**: Adaptive concurrency limits, CoDel-inspired load shedding, and the concurrency-limits library.
