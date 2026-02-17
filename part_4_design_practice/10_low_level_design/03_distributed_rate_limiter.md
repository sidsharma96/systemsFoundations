# Design: Distributed Rate Limiter

## Brief

A distributed rate limiter enforces request quotas across multiple service instances. Unlike a local rate limiter (which only sees one instance's traffic), a distributed rate limiter must coordinate across a cluster --- typically via a shared store like Redis --- to enforce global limits. It's the component behind Stripe's "100 requests per second per API key," Cloudflare's DDoS protection, and every API gateway's throttling logic.

## Requirements

### Functional

1. Check whether a request should be allowed or rejected, given an identifier (API key, user ID, IP)
2. Support multiple rate limit tiers (e.g., free: 10 req/s, paid: 1000 req/s)
3. Support multiple time windows (e.g., 100/second AND 5000/hour for the same key)
4. Return rate limit headers (X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset)
5. Support both fixed window and sliding window algorithms
6. Allow dynamic rule updates without restart (new plans, changed limits)

### Non-Functional

- **Latency**: <5ms for allow/deny decision (including network round-trip to Redis)
- **Accuracy**: Slight over-admission acceptable (a few percent), significant over-rejection is not
- **Availability**: Rate limiter failure should NOT block requests (fail open)
- **Throughput**: Handle 100K+ checks per second across the cluster
- **Consistency**: Eventual consistency acceptable within a window boundary

## API Design

Think about: What interface would consumers of this component use?

- What does the primary method look like? `is_allowed(key, limit, window)` -> bool? Or a richer response with remaining count and reset time?
- Where does it sit in the request pipeline? Middleware? API gateway? Per-handler decoration?
- How do you configure rate limit rules? Per-route? Per-API-key? Per-user-tier? All of the above?
- How does the caller handle a rejection? (HTTP 429 + Retry-After header)
- How do you handle rate limiter failure? (Fail open? Local fallback?)

**Interviewer follow-up**: "Should rate limiting happen at the API gateway, in application middleware, or both? What are the trade-offs?"

## Data Model

Think about: What internal state does this component maintain?

- What does a single rate limit entry look like in Redis? (Key schema, value, TTL)
- How do you represent a fixed window counter? A sliding window counter?
- How do you handle multiple windows (per-second AND per-hour) for the same key?
- What's the Redis key naming convention? (`ratelimit:{key}:{window_start}`?)
- How much memory does each key consume? What's the total for 1M unique API keys?

**Interviewer follow-up**: "With 10 million unique API keys and per-second rate limiting, how many Redis keys exist at any moment? What's the memory footprint?"

## Key Algorithms

Think about: What are the core operations?

1. **Fixed window**: Increment counter for current window. Compare to limit. Simple but allows 2x burst at window boundaries. How do you set the TTL correctly?

2. **Sliding window log**: Store timestamp of every request. Count timestamps in [now - window, now]. Exact but O(n) per check and memory-heavy. When do you prune?

3. **Sliding window counter** (hybrid): Weighted combination of current window count and previous window count. Approximate but O(1) and low memory. What's the formula? How accurate is it?

4. **Token bucket**: Bucket with capacity C, refilled at rate R tokens/second. Each request takes one token. Allows controlled bursting. How do you implement this in Redis without a background refill process? (Hint: calculate tokens at check time based on elapsed time)

**Interviewer follow-up**: "Implement the token bucket in Redis using a single EVAL script. What race conditions exist and how does Lua scripting solve them?"

## Failure Scenarios

Think about: What can go wrong?

1. **Redis is unreachable**: Every rate limit check fails. Do you reject all traffic (safe but kills availability) or allow all traffic (risky but keeps the service up)?
2. **Clock skew between instances**: Two instances disagree on the current second. A request allowed by instance A might be the Nth+1 request from instance B's perspective. How much does this matter?
3. **Hot keys**: A single API key generates 10K req/s. All checks hit the same Redis key. How do you avoid hot-key bottlenecks?
4. **Race condition on check-and-increment**: Two instances read count=99, both increment to 100, both allow. The actual count is 101 (over the limit of 100). How do you make check + increment atomic?
5. **Key expiration storm**: All keys for a popular window expire simultaneously. Redis CPU spikes. How do you mitigate?

**Interviewer follow-up**: "Stripe uses a local counter as a first pass and only calls Redis when the local counter approaches the limit. Explain how this reduces Redis load and what consistency it sacrifices."

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The Lua script is the entire design**: Redis rate limiting must be atomic --- read the counter, check the limit, increment the counter, and set the TTL must happen in a single operation. Redis's EVAL command runs a Lua script atomically. Without atomicity, race conditions between concurrent requests allow over-admission. The Lua script for a token bucket is roughly: calculate tokens_added since last_refill_time, set new balance = min(capacity, old_balance + tokens_added) - 1, update last_refill_time. All in one round-trip.

2. **Sliding window counter is the production sweet spot**: The sliding window log (store every timestamp) is exact but costs O(n) memory and time. The fixed window (one counter per interval) allows 2x bursts at boundaries. The sliding window counter --- `count = prev_window_count * (1 - elapsed/window) + current_window_count` --- is O(1) in time and memory, and the approximation error is at most a few percent. Cloudflare uses this approach.

3. **Fail open, not fail closed**: If Redis is down, the rate limiter must not block all traffic. The standard pattern is fail open with a local fallback --- switch to an in-process token bucket with conservative limits. This means some abuse might slip through during a Redis outage, but the service stays up. Stripe's approach: maintain a local counter that's periodically synced with Redis. If Redis is unreachable, the local counter enforces approximate limits.

4. **Rate limiting is a spectrum, not a binary**: Production systems layer multiple rate limits: per-IP (DDoS protection at the edge/CDN), per-API-key (plan enforcement at the gateway), per-endpoint (protect expensive operations in the application), per-user (fairness in shared resources). Each layer uses different algorithms and different backing stores. The API gateway doesn't need to know about user tiers; the application doesn't need to handle DDoS.

5. **The double-spending problem**: Rate limiting is fundamentally a distributed counting problem, and distributed counting is hard. Two instances checking "is this request within the limit?" simultaneously may both say yes, exceeding the limit. The atomic Lua script solves this for a single Redis instance. For multi-region setups (each region has its own Redis), you accept over-admission proportional to the number of regions and do periodic cross-region synchronization. Exactly accurate global rate limiting at low latency is impossible --- it would require synchronous consensus on every request.

6. **Rate limit headers are part of the API contract**: X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset (Unix timestamp) aren't optional niceties --- they let clients self-throttle, which reduces load more effectively than server-side rejection. A well-behaved client that sees Remaining: 5 will slow down. Without headers, clients discover limits only through 429 errors, which is wasteful for both sides.

</details>

## Connections

- **Theory**: [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] --- clock skew affects window boundaries
- **Theory**: [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] --- atomic check-and-increment, race conditions
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] --- the building block this component implements
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] --- Redis as both cache and rate limit store
- **Design exercise**: [[../08_high_level_design/05_notification_system|Notification System]] --- rate limiting per-user per-channel
- **Design exercise**: [[../08_high_level_design/07_llm_inference_platform|LLM Inference Platform]] --- token-based rate limiting for API access
- **Deep dive**: [[../09_deep_dive_exercises/02_why_did_they_choose/redis_single_thread|Redis Single-Threaded]] --- why Redis's single thread makes Lua scripts atomic
- **Related**: [[06_distributed_lock|Distributed Lock]] --- both use Redis atomics; locks are binary, rate limits are counted
