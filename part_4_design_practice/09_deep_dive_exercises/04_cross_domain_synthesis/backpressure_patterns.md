# Cross-Domain Synthesis: Backpressure Patterns

## The Question

TCP flow control, Kafka consumer backpressure, bounded buffers, circuit breakers, and load shedding are all implementations of the same fundamental pattern. What is that pattern? Trace it across networking, messaging, concurrency, and distributed systems. Why does every system need some form of backpressure?

## Why This Is Asked

Backpressure failures are the leading cause of cascading outages in production distributed systems. A service without backpressure that receives 10x normal traffic will queue requests without bound, consume all available memory, and crash --- often taking downstream dependencies with it in a cascading failure that can bring down an entire service mesh. This question tests whether a candidate can:

- Identify the universal pattern: when a producer exceeds a consumer's capacity, the system must buffer, slow the producer, or drop work
- Trace the pattern across networking, messaging, concurrency, and distributed services
- Reason about the trade-offs between different backpressure strategies (pause vs. reject vs. drop)
- Design systems where backpressure propagates end-to-end, not just at a single layer

Staff engineers encounter backpressure decisions constantly: sizing thread pool queues, configuring Kafka producer buffers, implementing circuit breakers, setting database connection pool limits. Every one of these is a backpressure mechanism, and getting any of them wrong can cause a production outage.

## How to Approach

- Start with the fundamental constraint: producers and consumers operate at different rates, and the difference must go somewhere
- Identify the three possible responses: buffer the excess, slow the producer, or drop the work --- there is no fourth option
- For each domain, identify: what signals overload, what the response is, how recovery works, and what happens when the mechanism fails
- Build the mapping table to show the structural similarity across all domains
- Highlight the critical insight: backpressure must propagate end-to-end, or overload simply shifts to the weakest link in the chain

## The Pattern Across Domains

### Domain 1: Networking --- TCP Flow Control and Congestion Control

TCP implements **two separate** backpressure mechanisms in the same protocol, each protecting a different resource.

**Flow control (receiver-side backpressure):**

The receiver advertises a **window size** (`rwnd`) in every ACK segment: the number of bytes it is willing and able to accept. The sender must not have more than `rwnd` unacknowledged bytes in flight at any time.

The mechanism step by step:
1. Receiver's application reads slowly from the socket buffer
2. Socket receive buffer fills up
3. Receiver advertises a smaller window in subsequent ACKs
4. Eventually the window reaches zero --- the **zero-window** condition
5. Sender pauses all data transmission
6. Sender periodically sends **window probes** (1-byte segments) to check if the window has reopened
7. When the application reads data, buffer space frees up, and the receiver advertises a non-zero window
8. Sender resumes transmission

This is pure backpressure: a slow consumer (the receiving application) causes the producer (the sending application) to pause. No data is lost. The sender simply waits. The mechanism is mandatory --- the sender MUST respect the advertised window; violating it is a protocol error.

**Congestion control (network-side backpressure):**

The sender independently limits its rate based on inferred network conditions. This protects the **network** (routers, switches) rather than the receiver.

Key algorithms:
- **Slow start**: begin with a small congestion window (typically 10 segments = ~14KB), double it every RTT until loss or a threshold (`ssthresh`)
- **AIMD (Additive Increase, Multiplicative Decrease)**: after slow start, increase `cwnd` by 1 MSS per RTT; on packet loss, halve `cwnd`. Used by Reno, CUBIC.
- **BBR (Bottleneck Bandwidth and RTT)**: Google's algorithm. Models the bottleneck link's bandwidth and minimum RTT to compute the optimal sending rate. Does not require loss as a congestion signal --- instead uses RTT increases to detect bufferbloat.

The effective sending window is `min(cwnd, rwnd)` --- the smaller of the congestion window and the receiver's advertised window. This means TCP has two independent throttles operating simultaneously.

**When it fails:** Van Jacobson's 1988 paper described "congestion collapse" --- the early internet without congestion control. Senders transmitted at full speed, routers dropped packets, senders retransmitted, creating more congestion. Useful throughput dropped to a fraction of link capacity. Congestion control solved this by making each sender respond to congestion signals. Without it, shared networks are unstable.

### Domain 2: Messaging --- Kafka Producer/Consumer Backpressure

Kafka's architecture creates multiple backpressure points along the data pipeline.

**Producer-side backpressure (broker to producer):**

The Kafka producer accumulates records in an in-memory buffer before sending them in batches.

Key configuration:
- `buffer.memory` (default 32MB): total memory available for buffering unsent records
- `max.block.ms` (default 60,000ms): how long `send()` blocks when the buffer is full
- `max.in.flight.requests.per.connection` (default 5): limits concurrent unacknowledged requests per broker connection

When the buffer fills because the broker is slow to acknowledge:
1. `send()` blocks the calling thread
2. If the buffer does not drain within `max.block.ms`, a `TimeoutException` is thrown
3. The application must handle this --- either dropping the record, retrying, or failing the operation

This is backpressure propagating from the broker, through the producer's buffer, to the producing application. The buffer absorbs short bursts; sustained overload surfaces as exceptions.

**Consumer-side backpressure (consumer-controlled):**

Kafka consumers **pull** messages via `poll()`. If the consumer processes slowly, it simply calls `poll()` less frequently, and consumer lag grows. The broker does not push data --- the consumer entirely controls its own pace.

But there are backstops:

- **Retention-based eviction**: if consumer lag exceeds the topic's retention period (default 7 days or configurable byte limit), unprocessed messages are deleted. The consumer's committed offset becomes invalid. This is the harshest form of backpressure: "you were too slow, and we deleted your data."
- **`max.poll.interval.ms`** (default 5 minutes): if the consumer does not call `poll()` within this interval, Kafka considers it dead and triggers a rebalance --- reassigning its partitions to other consumers in the group. Backpressure manifests as membership revocation.
- **`max.poll.records`** (default 500): limits how many records a single `poll()` returns. This lets the consumer self-regulate its batch size.

**The key design decision:** Kafka chose a pull-based consumer model specifically because it makes backpressure natural. Consumers process at their own rate. The alternative (push-based, like RabbitMQ's default mode) requires explicit prefetch limits (`basic.qos`) to prevent the broker from overwhelming slow consumers.

### Domain 3: Concurrency --- Bounded Buffers and Thread Pools

Within a single process, backpressure is implemented through bounded data structures and concurrency limits.

**Bounded buffer (producer-consumer pattern):**

The simplest and most fundamental backpressure mechanism.

Implementations:
- Java: `ArrayBlockingQueue(capacity)`, `LinkedBlockingQueue(capacity)`
- Go: `make(chan T, capacity)` (buffered channel)
- Python: `queue.Queue(maxsize=N)`
- C: ring buffer with semaphores or condition variables

When the buffer is full, the producer blocks (or gets an error in non-blocking mode). When the buffer is empty, the consumer blocks. The buffer size determines the "window" --- how much burst the system absorbs before the producer must slow down.

**Buffer sizing is a critical trade-off:**
- Too small: producers block frequently during normal bursts, reducing throughput and causing unnecessary latency spikes
- Too large: during sustained overload, the buffer fills with requests that accumulate queuing time. A request that waited 30 seconds in a queue will likely time out at the client before the response arrives. The server does the work, but the result is useless. This is **bufferbloat** --- the same phenomenon that plagues network routers, applied to application queues.

The rule of thumb: buffer size should be enough to absorb **seconds** of burst, not **minutes** of sustained overload. Little's Law guides sizing: `average_queue_depth = arrival_rate * average_processing_time`.

**Thread pool with bounded work queue:**

Java's `ThreadPoolExecutor` combines a thread pool with a work queue. Configuration: core pool size, maximum pool size, queue capacity, and rejection policy.

When all threads are busy AND the queue is full, new task submissions trigger the rejection policy:
- `AbortPolicy`: throw `RejectedExecutionException` (fail fast --- tell the caller immediately)
- `CallerRunsPolicy`: execute the task in the **submitting** thread. This is particularly elegant: it naturally slows the producer by making it do work instead of queuing it. The more overloaded the pool, the more the caller is slowed.
- `DiscardPolicy`: silently drop the task (dangerous --- silent data loss)
- `DiscardOldestPolicy`: drop the oldest queued task and resubmit the new one (reasonable when newer data supersedes older data)

**Semaphores as resource-level backpressure:**

`Semaphore(permits)` limits concurrent access to a shared resource. When all permits are acquired, new requesters block until a permit is released.

Common uses:
- Limiting concurrent database connections from within the application
- Limiting concurrent file descriptor usage
- Limiting concurrent GPU kernel launches

This is backpressure at the resource level: "only N concurrent operations on this constrained resource."

### Domain 4: Distributed Systems --- Circuit Breakers and Load Shedding

In microservice architectures, backpressure takes several distinct forms, each protecting different parts of the system graph.

**Circuit breaker (protects the CALLER):**

Inspired by electrical circuit breakers that prevent overloaded circuits from causing fires. Software circuit breakers prevent a failing dependency from cascading failure to callers.

State machine:
- **Closed** (normal operation): requests flow through to the downstream service. The circuit breaker counts failures in a sliding window (e.g., last 10 seconds).
- **Open** (tripped): when the failure rate exceeds a threshold (e.g., >50% errors, or >10 consecutive failures), the circuit opens. All requests fail **immediately** with a fallback response (cached data, default value, or error). No requests reach the downstream service. This saves the caller from wasting threads, connections, and time on a service that is not responding.
- **Half-open** (probing): after a configurable timeout (e.g., 30 seconds), one request is allowed through as a probe. If it succeeds, the circuit closes and normal traffic resumes. If it fails, the circuit reopens for another timeout period.

Libraries: Hystrix (Netflix, now in maintenance), resilience4j (Java), Polly (.NET), gobreaker (Go).

The critical insight: circuit breakers protect the **caller**, not the callee. This is the opposite direction from every other backpressure mechanism. Flow control protects the receiver. Load shedding protects the server. Circuit breakers protect the client.

**Load shedding (protects the SERVICE):**

When a service detects that it is overloaded, it proactively rejects requests to preserve the ability to serve the remaining traffic successfully.

Signals of overload:
- CPU utilization > threshold (e.g., 80%)
- Request queue depth exceeding a bound
- p99 latency exceeding SLO
- In-flight request count exceeding capacity estimate

Response: reject with HTTP 503 Service Unavailable + `Retry-After` header.

Sophisticated implementations use **priority-based shedding**:
1. Shed non-critical, retryable requests first (analytics events, prefetches, health check probes from non-critical monitors)
2. Shed authenticated but low-priority requests next (activity feeds, recommendations)
3. Protect critical operations until the very end (payments, authentication, data writes)

Google's approach from the SRE book: each server independently tracks `requests_in_progress` and `estimated_capacity`. When `requests > K * capacity` (K is a tuning parameter, typically 2), the server rejects requests probabilistically, with rejection probability increasing linearly as the ratio grows. This avoids a hard cutoff that could cause oscillation.

**Rate limiting (preventive backpressure):**

Applied **before** overload occurs, based on policy rather than observed system state.

Algorithms:
- **Token bucket**: tokens accumulate at a fixed rate; each request consumes a token. Permits bursts up to bucket capacity.
- **Leaky bucket**: requests enter a FIFO queue that drains at a fixed rate. Smooths bursts completely.
- **Sliding window log/counter**: tracks requests in a rolling time window. Rejects when the count exceeds the limit.

Rate limiting is the only backpressure mechanism that is **preventive** rather than **reactive**. It activates based on configuration, not on observed resource exhaustion. This makes it predictable but also rigid --- it cannot adapt to actual system capacity, which varies with request complexity, background tasks, and infrastructure conditions.

**Autoscaling is not backpressure --- it is backpressure avoidance:**

Kubernetes HPA scales pods based on CPU/memory metrics. This adds capacity to avoid needing backpressure. But autoscaling has inherent latency:
- Metrics collection: 15--30 seconds
- Scale-up decision: 15--30 seconds
- Pod scheduling + pulling image + readiness probe: 30--120 seconds
- Total: 1--3 minutes minimum

During those minutes, the system needs load shedding. And capacity has a ceiling (max replicas, cluster resources, budget). When scaling cannot keep up, backpressure is the last line of defense.

### Domain 5: Databases --- Connection Limits and Query Queuing

Databases implement backpressure at multiple granularities: connections, queries, and transactions.

**max_connections (PostgreSQL):**

PostgreSQL defaults to 100 maximum connections. Each connection consumes memory:
- `work_mem` (default 4MB, per sort/hash operation)
- `temp_buffers` (default 8MB, per session)
- Overhead for connection state, plan caches: ~5--10MB per connection

When all connections are in use: `FATAL: too many connections for role "app"`. This is hard backpressure --- the database refuses additional work entirely.

**Connection pooling (PgBouncer):**

PgBouncer sits between the application and PostgreSQL, multiplexing many client connections onto a small number of server connections (e.g., 500 clients -> 20 server connections in transaction mode).

When all server connections are in use, client queries are queued inside PgBouncer. Queue behavior:
- `query_wait_timeout` (default 120s): maximum time a client query waits for a server connection. Exceeded: query is aborted.
- Queue too deep: requests accumulate latency. A query that waited 60 seconds in the queue may succeed at the database but arrive after the HTTP client timed out at 30 seconds.
- Queue too shallow: queries rejected unnecessarily during brief spikes that the database could have handled.

This is the same buffer-sizing trade-off seen in thread pools and Kafka producer buffers.

**Lock wait timeout and statement timeout:**

- `lock_timeout`: aborts a query that waits too long for a row or table lock. Prevents long lock chains from blocking the entire system.
- `deadlock_timeout` (default 1s): triggers deadlock detection. If a deadlock is found, one transaction is aborted to break the cycle.
- `statement_timeout`: kills queries exceeding a time limit. Prevents runaway queries (e.g., missing WHERE clause causing a full table scan) from consuming resources indefinitely.

Each of these is backpressure at a different granularity: connection-level, queue-level, lock-level, and query-level.

## The Mapping Table

| Concept | TCP Flow Control | Kafka | Bounded Buffer | Circuit Breaker | DB Connection Pool |
|---|---|---|---|---|---|
| Overload signal | Window size = 0 | `buffer.memory` full | Queue at capacity | Error rate > threshold | `max_connections` reached |
| Response | Sender pauses | `send()` blocks / throws | Producer blocks or error | Requests fail fast (503) | Connection rejected / queued |
| Recovery | Window reopens via ACK | Buffer drains as broker ACKs | Consumer reads from queue | Half-open probe succeeds | Connection returned to pool |
| Drop behavior | RST after timeout | Retention-based eviction | Configurable rejection policy | Fallback response returned | Query timeout / abort |
| Who decides | Receiver (via window ad) | Broker + producer jointly | Buffer implementation | Caller (client-side) | Database server / pooler |
| Direction | Receiver to sender | Broker to producer | Consumer to producer | Downstream to caller | Database to application |
| Data preserved? | Yes (sender retransmits) | Yes (persisted on broker) | Depends on policy | No (request fails) | No (query not executed) |
| Buffer involved? | Yes (socket buffers) | Yes (producer buffer) | Yes (the queue itself) | No (immediate rejection) | Yes (PgBouncer queue) |

## Where the Analogy Breaks Down

**Cooperative vs. unilateral mechanisms.**
TCP flow control is cooperative: the receiver signals capacity via the window advertisement, and the sender MUST respect it --- violating the protocol. Load shedding is unilateral: the server rejects requests without the client's agreement or cooperation. Circuit breakers are unilateral in the other direction: the client stops calling without the server's knowledge. The "social contract" between producer and consumer varies fundamentally.

**Voluntary vs. mandatory compliance.**
Kafka consumers control their own fetch rate entirely voluntarily --- nothing in the protocol forces a slow consumer to speed up or stop. TCP senders must respect the receiver window; it is a protocol invariant. HTTP 503 + Retry-After is advisory --- the client may ignore it and retry immediately, potentially worsening the overload. The enforcement strength ranges from protocol-mandated to purely advisory.

**Direction of protection is inverted for circuit breakers.**
Flow control, load shedding, bounded buffers, connection limits --- all protect the **receiver/consumer** from being overwhelmed by an aggressive producer. Circuit breakers are the sole exception: they protect the **caller/producer** from wasting resources on a broken downstream. This directional inversion is why circuit breakers live in the client library (Hystrix, resilience4j), not in the server. A service needs both: load shedding to protect itself, and circuit breakers to protect itself from broken dependencies.

**Cost of activation ranges from pause to permanent data loss.**
TCP flow control: sender pauses, no data lost, transmission resumes when window opens. Bounded buffer with CallerRunsPolicy: producer slows, no data lost. Load shedding: request rejected, client may retry if the operation is idempotent. Kafka retention eviction: messages permanently deleted, data irrecoverably lost. The severity spectrum --- pause, slow, reject, drop --- must match the data's importance and replayability.

**Buffered vs. non-buffered mechanisms serve different purposes.**
TCP, Kafka, bounded queues, and connection pools all use buffers as shock absorbers for short bursts. Circuit breakers and rate limiters reject immediately without buffering. Buffered mechanisms tolerate bursts but risk bufferbloat during sustained overload. Non-buffered mechanisms avoid latency accumulation but cannot absorb any burst at all. Most production systems layer both: buffers for burst absorption, immediate rejection as the backstop.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The core pattern is: when a producer exceeds a consumer's capacity, the system must buffer, slow the producer, or drop work**: there is no fourth option. Every system in every domain must choose one of these three responses (or a combination). Buffer: TCP socket buffers, Kafka producer buffer.memory, thread pool work queues, PgBouncer connection queues. Slow the producer: TCP zero-window, Java BlockingQueue, CallerRunsPolicy. Drop work: load shedding (503), circuit breaker (fail fast), Kafka retention eviction. Understanding this trichotomy lets you classify any backpressure mechanism instantly and identify when a system is missing one.

2. **Without backpressure, the failure mode is unbounded queue growth leading to OOM and cascading collapse**: this is the single most common root cause of cascading failures in microservice architectures. The sequence is predictable: traffic spike arrives, service has no load shedding, request queue grows without bound, memory is exhausted, the process is OOM-killed, upstream services see errors and retry (amplifying the load), the cascade propagates. Every service in a dependency chain needs its own backpressure mechanism. Relying on a single control point (an API gateway rate limiter, for example) is insufficient because internal services can still overwhelm each other.

3. **The buffer is the universal shock absorber, but buffer sizing is the universal hard problem**: too small and you reject requests during normal bursts, wasting capacity that could have served those requests. Too large and during sustained overload, requests accumulate minutes of queuing time --- they time out at the client before being processed, meaning the server expends CPU and I/O on work whose result will be discarded. Little's Law provides the framework: `queue_depth = arrival_rate * processing_time`. If processing time doubles under load (due to GC pressure, lock contention, or resource exhaustion), the queue needed to avoid rejection also doubles. Dynamic buffer sizing based on observed latency is the advanced approach.

4. **Backpressure must propagate end-to-end for the system to survive sustained overload**: if only the API gateway implements rate limiting but internal services have no backpressure, a burst that passes the gateway can still cascade-fail internal services. If only the database has connection limits but the application has no circuit breaker on database calls, application threads block waiting for connections, the thread pool fills, and the application stops serving even requests that do not need the database. Every hop in the request path needs its own mechanism. This is why Netflix built Hystrix (circuit breakers at every service boundary) and why Envoy proxy implements both rate limiting and circuit breaking as first-class features.

5. **Circuit breakers are the only backpressure mechanism that protects the caller rather than the receiver**: flow control protects the receiver from a fast sender. Load shedding protects the server from excessive clients. Bounded buffers protect the consumer from a fast producer. Connection limits protect the database from too many clients. All of these protect downstream. Circuit breakers uniquely protect upstream --- they stop the caller from wasting threads, connections, and latency budget on a downstream that is not functioning. In microservice architectures, a service must BOTH shed its own load (self-protection) AND circuit-break its dependencies (protection from others). These two mechanisms are complementary, not redundant.

6. **The choice between "pause," "reject," and "drop" depends on whether the work can be replayed**: TCP can pause the sender because the sender retains data in its send buffer and will retransmit when the window opens. Kafka can rely on slow consumers because messages are persisted on the broker and can be re-fetched. But a real-time audio stream in a voice AI system cannot pause --- frames are time-sensitive and must be dropped if the consumer falls behind, because playing them later is meaningless. A payment processing system must never silently drop transactions --- it must reject with a clear error so the client can retry with appropriate idempotency keys. The backpressure strategy must match the data's replayability and the operation's time-sensitivity.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/02_networking/02_transport/transport|Transport Layer]], [[../../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]], [[../../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]], [[../../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]], [[../../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]]
- **Related deep-dives**: [[../03_your_system_is_broken/kafka_consumer_lag|Your System Is Broken: Kafka Consumer Lag]], [[../03_your_system_is_broken/partial_failure|Your System Is Broken: Partial Failure]]
- **Design exercises**: [[../../08_high_level_design/09_realtime_voice_ai|Real-Time Voice AI]], [[../../08_high_level_design/10_distributed_task_queue|Distributed Task Queue]]
