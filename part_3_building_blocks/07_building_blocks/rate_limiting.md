# Rate Limiting

Rate limiting controls how many requests a client can make in a given time period. Essential for protecting services from abuse, ensuring fair usage, and maintaining stability.

## Why Rate Limit?

1. **Prevent abuse:** Stop malicious users from overwhelming your service
2. **Ensure fairness:** Prevent one user from consuming all resources
3. **Control costs:** Limit expensive operations
4. **Maintain stability:** Protect against accidental traffic spikes

## Rate Limiting Algorithms

### Token Bucket

Each user has a bucket with tokens. Tokens are consumed per request and refilled at a steady rate.

```
Bucket: [●●●●●] (5 tokens max, refills 1 token/second)

Request 1: [●●●●○] (consume 1 token)
Request 2: [●●●○○] (consume 1 token)
...
Request 6: [○○○○○] REJECTED (no tokens)

Wait 3 seconds: [●●●○○] (3 tokens refilled)
```

**Parameters:**
- Bucket size: Maximum burst capacity
- Refill rate: Sustained request rate

```python
class TokenBucket:
    def __init__(self, capacity, refill_rate):
        self.capacity = capacity
        self.tokens = capacity
        self.refill_rate = refill_rate  # tokens per second
        self.last_refill = time.time()

    def allow_request(self):
        self._refill()
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False

    def _refill(self):
        now = time.time()
        elapsed = now - self.last_refill
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
        self.last_refill = now
```

**Pros:** Allows bursts, smooth rate limiting
**Cons:** Slightly more complex to implement

**Used by:** AWS API Gateway, Stripe

### Leaky Bucket

Requests enter a queue (bucket) and are processed at a constant rate. Bucket overflow = rejected.

```
Incoming requests → [Queue ●●●●●] → Process at 1 req/sec
                        ↓
                    Overflow rejected
```

**Pros:** Perfectly smooth output rate
**Cons:** Doesn't allow bursts, even legitimate ones

### Fixed Window

Count requests in fixed time windows.

```
Window: 1 minute, Limit: 100 requests

[0:00 - 1:00] Request count: 100 ✓
[1:00 - 2:00] Request count: 0 (window resets)
```

```python
class FixedWindow:
    def __init__(self, limit, window_size):
        self.limit = limit
        self.window_size = window_size  # seconds
        self.window_start = int(time.time() / window_size)
        self.count = 0

    def allow_request(self):
        current_window = int(time.time() / self.window_size)
        if current_window != self.window_start:
            self.window_start = current_window
            self.count = 0

        if self.count < self.limit:
            self.count += 1
            return True
        return False
```

**Pros:** Simple, memory efficient
**Cons:** Burst at window boundaries (2x limit possible!)

```
Window 1: [...100 requests at 0:59]
Window 2: [100 requests at 1:00...]

Result: 200 requests in 2 seconds!
```

### Sliding Window Log

Track timestamp of each request. Count requests in rolling window.

```
Window: 1 minute, Limit: 100

Requests: [0:30, 0:31, 0:45, 0:50, 0:55, 1:00, 1:05]
At 1:30: Count requests after 0:30
         [0:30, 0:31, 0:45, 0:50, 0:55, 1:00, 1:05] = 7 requests
```

```python
class SlidingWindowLog:
    def __init__(self, limit, window_size):
        self.limit = limit
        self.window_size = window_size
        self.requests = []

    def allow_request(self):
        now = time.time()
        cutoff = now - self.window_size

        # Remove old requests
        self.requests = [t for t in self.requests if t > cutoff]

        if len(self.requests) < self.limit:
            self.requests.append(now)
            return True
        return False
```

**Pros:** Accurate, no boundary issues
**Cons:** Memory intensive (stores all timestamps)

### Sliding Window Counter

Hybrid: Weighted average of current and previous window counts.

```
Previous window count: 80
Current window count: 20
Current position: 30% into window

Estimated count = 80 * 0.7 + 20 = 76
```

**Pros:** Memory efficient, smoother than fixed window
**Cons:** Approximate, not exact

## Rate Limiting Strategies

### User-Based

Limit per user/API key.

```yaml
rate_limits:
  free_tier:
    requests_per_minute: 100
  pro_tier:
    requests_per_minute: 1000
  enterprise:
    requests_per_minute: 10000
```

### IP-Based

Limit per IP address.

```python
def get_rate_limit_key(request):
    return f"rate_limit:ip:{request.client_ip}"
```

**Caution:** NAT can put many users behind one IP

### Endpoint-Based

Different limits for different endpoints.

```yaml
endpoints:
  /api/search:
    limit: 10/minute  # Expensive
  /api/users:
    limit: 100/minute
  /api/health:
    limit: 1000/minute  # Cheap
```

### Combined

Use multiple dimensions.

```python
def check_rate_limit(user, ip, endpoint):
    # All must pass
    return (
        check_user_limit(user) and
        check_ip_limit(ip) and
        check_endpoint_limit(endpoint)
    )
```

## Load Shedding

When system is overloaded, drop low-priority requests to protect high-priority ones.

### Stripe's Approach

**Request Priority Tiers:**
1. Critical (create charges)
2. POSTs (mutations)
3. GETs (reads)
4. Test mode traffic

**Under load:** Shed from bottom up.

```python
def should_process(request, system_load):
    priority = get_priority(request)

    if system_load < 0.7:
        return True  # Accept all
    elif system_load < 0.85:
        return priority >= 2  # Reject test mode
    elif system_load < 0.95:
        return priority >= 3  # Also reject GETs
    else:
        return priority >= 4  # Only critical requests
```

## Distributed Rate Limiting

### Local Rate Limiting

Each server tracks its own limits.

```
[Server A] - 100/min limit
[Server B] - 100/min limit
[Server C] - 100/min limit

Total effective limit: 300/min (inconsistent!)
```

**Problem:** User can exceed limit by hitting different servers.

### Centralized Rate Limiting

All servers check against central store (Redis).

```
[Server A] ─┐
[Server B] ─┼→ [Redis] ← Shared rate limit state
[Server C] ─┘
```

```python
def check_rate_limit(user_id):
    key = f"rate_limit:{user_id}"
    current = redis.incr(key)
    if current == 1:
        redis.expire(key, 60)  # 1 minute window
    return current <= 100
```

**Problem:** Redis becomes bottleneck/SPOF

### Hybrid Approach

Local limits with periodic sync to central store.

```
Local quota: 10 requests
Sync every 10 seconds to get new quota from central store
```

**Used by:** Google, Facebook for global rate limiting

## Response Headers

Standard headers to communicate rate limit status:

```http
HTTP/1.1 200 OK
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 45
X-RateLimit-Reset: 1640000000
Retry-After: 30
```

### When Rate Limited

```http
HTTP/1.1 429 Too Many Requests
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1640000000
Retry-After: 30
Content-Type: application/json

{
  "error": "rate_limit_exceeded",
  "message": "Too many requests. Please retry after 30 seconds."
}
```

## Client-Side Best Practices

### Exponential Backoff

```python
def make_request_with_retry():
    delay = 1  # Start with 1 second
    max_delay = 60

    while True:
        response = make_request()
        if response.status != 429:
            return response

        # Rate limited - back off
        jitter = random.uniform(0, 0.5)  # Add randomness
        time.sleep(delay + jitter)
        delay = min(delay * 2, max_delay)  # Double, up to max
```

### Request Batching

Instead of N requests, batch into fewer.

```python
# Bad: 100 individual requests
for user_id in user_ids:
    get_user(user_id)

# Good: 1 batched request
get_users(user_ids)
```

## Real-World Implementations

### GitHub API

```
- 5000 requests/hour for authenticated
- 60 requests/hour for unauthenticated
- Based on OAuth token or IP
```

### Twitter API

```
- Different limits per endpoint
- 15-minute windows
- Both user and app rate limits
```

### Stripe

```
- Token bucket (allows bursts)
- Per-API-key limits
- Different limits for live vs test mode
```

## Monitoring

Track:
- Rate limit hit rate
- 429 response rate
- Requests by priority tier
- Queue depths (for load shedding)

Alert on:
- Unusual spike in rate-limited requests
- Specific user consuming quota rapidly
- Load shedding activating frequently

## References

- "Rate Limiting Strategies" - Stripe Engineering Blog
- "How We Built Rate Limiting" - Figma Engineering
- "Scaling API with Rate Limiters" - Cloudflare Blog
