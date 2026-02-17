# Design: Circuit Breaker

## Brief

A circuit breaker prevents a service from repeatedly calling a failing dependency, giving the dependency time to recover while the caller fails fast. It's a state machine with three states --- **Closed** (normal, requests pass through), **Open** (tripped, requests fail immediately), and **Half-Open** (probing, allowing limited requests to test recovery). Netflix's Hystrix popularized the pattern; today it's built into Envoy, Istio, resilience4j, and most service mesh implementations.

## Requirements

### Functional

1. Wrap calls to an external dependency (HTTP, gRPC, database)
2. Track failure rate over a sliding time window
3. Trip to Open state when failure rate exceeds threshold
4. Automatically transition to Half-Open after a configurable timeout
5. Reset to Closed if probe requests succeed; re-trip if they fail
6. Support per-endpoint circuit breakers (not just per-service)
7. Report state transitions (for alerting/dashboards)

### Non-Functional

- **Near-zero overhead** in Closed state (hot path)
- **Fast rejection** in Open state (<0.1ms)
- **Thread-safe**: concurrent requests may trigger state transitions
- **Configurable thresholds**: `failure_rate_threshold`, `window_size`, `timeout_duration`, `probe_count`
- **No external dependencies** (in-process component)

## API Design

Think about: What interface would consumers of this component use?

- What does the primary method look like? `execute(fn)` that wraps the call? A decorator/middleware? A check-then-call pattern?
- What error types distinguish "dependency failed" from "circuit is open"?
- How does the caller configure the breaker? (Builder pattern? Config object?)
- Should the breaker be generic (wraps any callable) or typed (knows about HTTP status codes)?
- How does the caller query the breaker's current state?

**Interviewer follow-up**: "How would you implement different failure classification? A 500 is a failure, a 400 is not, a timeout is a failure, a connection refused is a failure. Who decides?"

## Data Model

Think about: What internal state does this component maintain?

- What does the state machine look like? What triggers each transition?
- How do you track failures in a sliding window? (Ring buffer? Bucket-based? Count-based?)
- What metadata does the breaker store? (Last failure time? Consecutive failures? Success/failure counts per bucket?)
- How do you handle the Half-Open state? (How many probe requests? What succeeds/fails the probe?)

**Interviewer follow-up**: "A count-based sliding window (last N requests) vs a time-based sliding window (last N seconds) --- what's the behavioral difference during traffic spikes and lulls?"

## Key Algorithms

Think about: What are the core operations?

- **Record outcome**: After each call, update the sliding window. Check if failure rate exceeds threshold.
- **State transition**: Closed->Open when failure rate > threshold. Open->Half-Open after timeout. Half-Open->Closed on probe success. Half-Open->Open on probe failure.
- **Sliding window**: Time-based window divided into buckets (e.g., 10 buckets of 1 second each for a 10-second window). Oldest bucket rotates out. How do you handle the race between checking and rotating?
- **Half-Open probing**: Allow exactly N requests through. If all succeed, close. If any fail, re-open. How do you select which N requests to allow?

**Interviewer follow-up**: "Your circuit breaker has a 10-second window with 50% failure threshold. At T=0, you get 100 failures in a burst, then traffic stops. At T=5, new traffic arrives and all requests succeed. Does the breaker trip? Should it?"

## Failure Scenarios

Think about: What can go wrong?

1. **Slow requests (not failures)**: The dependency doesn't fail, it hangs. A timeout of 30s means 30s of blocked threads before the breaker even registers a failure. How do you handle this?
2. **Partial failures**: Some endpoints fail, others are healthy. A single breaker trips for all endpoints. How do you add granularity?
3. **Cascading breakers**: Service A's breaker for B opens. Now B receives no traffic and appears "recovered." A's breaker goes half-open, floods B with probes, B fails again. Oscillation.
4. **False positives**: A brief network blip trips the breaker for 60 seconds. All requests fail fast even though the dependency recovered in 2 seconds.
5. **Thundering herd on close**: Breaker transitions Closed, all queued requests flood the dependency simultaneously.

**Interviewer follow-up**: "How does Envoy's outlier detection differ from an application-level circuit breaker? When would you use one vs the other?"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The circuit breaker is a state machine, not a counter**: The common mistake is to think of it as "if errors > threshold, stop." The three states (Closed, Open, Half-Open) create fundamentally different behaviors. In Closed, you're monitoring. In Open, you're rejecting. In Half-Open, you're probing. Each state has different entry conditions, exit conditions, and allowed operations. Getting the state transitions right --- especially the race conditions during transitions --- is the core design challenge.

2. **Sliding windows must handle time and concurrency**: A naive "count failures in last 10 seconds" requires a lock on every request. The bucket-based approach (resilience4j uses a ring buffer of count-based or time-based buckets) amortizes this --- you only need to update the current bucket and rotate old ones. The rotation itself must be atomic to avoid inconsistencies during state transition checks.

3. **Timeouts are more dangerous than failures**: A dependency that returns 500 in 5ms is less harmful than one that hangs for 30 seconds. The hanging request ties up a thread, a connection pool slot, and downstream resources for the entire timeout duration. Circuit breakers must include timeout-based tripping, not just error-rate-based. This is why Hystrix emphasized thread pool isolation --- a hanging dependency can't exhaust the caller's thread pool.

4. **Half-Open is the hardest state**: How many probe requests do you allow? If you allow one and it's an outlier success, you close prematurely. If you allow 10 and the dependency is still struggling, you've sent 10 requests that will fail. resilience4j's approach --- configurable probe count with a success threshold percentage --- is a good middle ground. The key insight is that Half-Open should use a very small traffic sample to avoid overwhelming a recovering service.

5. **Circuit breakers and retries are complementary, not redundant**: Retries handle transient failures (a single 503). Circuit breakers handle sustained failures (the dependency is down for minutes). Without a circuit breaker, retries amplify the problem --- 3 retries x 1000 requests/sec = 3000 requests/sec hitting a failing service. The breaker stops the bleeding while the retry gives individual requests a second chance during normal operation.

6. **In practice, service meshes have replaced application-level breakers**: Envoy's outlier detection (part of Istio) implements circuit breaking at the proxy level, outside your application code. It detects failing endpoints (not just services) and ejects them from the load balancing pool. This is more granular (per-endpoint, per-instance) and doesn't require library integration. Application-level breakers (resilience4j) still matter for non-mesh environments and for protecting against slow calls (which mesh-level detection handles less well).

</details>

## Connections

- **Theory**: [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] --- state machine transitions under concurrent access
- **Theory**: [[../../part_1_foundations/04_distributed_systems/distributed_systems|Distributed Systems]] --- failure detection, partial failures
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/10_service_mesh|Service Mesh]] --- Envoy/Istio circuit breaking at the mesh level
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] --- health checks and endpoint ejection complement circuit breakers
- **Operations**: [[../../part_2_modern_systems/06_observability_operations/03_operational_patterns/operational_patterns|Operational Patterns]] --- circuit breaker as a resilience pattern
- **Design exercise**: [[../08_high_level_design/05_notification_system|Notification System]] --- circuit breakers protect delivery channels (APNS, email, SMS)
- **Related**: [[01_connection_pool|Connection Pool]] --- pools need circuit breakers to stop creating connections to failing backends
- **Related**: [[10_webhook_delivery|Webhook Delivery]] --- webhook systems use circuit breakers per destination endpoint
