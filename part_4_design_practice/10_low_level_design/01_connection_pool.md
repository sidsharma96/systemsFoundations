# Design: Connection Pool

## Brief

A connection pool manages a bounded set of reusable connections to an external resource (database, cache, HTTP service). It amortizes the cost of connection establishment, enforces concurrency limits, and handles connection lifecycle (health checking, eviction, reconnection). Every production service uses one --- PgBouncer, HikariCP, Go's `database/sql`, Python's psycopg pool, node-postgres pool.

## Requirements

### Functional

1. Acquire a connection from the pool (blocking if none available, with timeout)
2. Release a connection back to the pool
3. Create new connections on demand up to a configured maximum
4. Destroy unhealthy connections and replace them
5. Close all connections on shutdown (graceful drain)
6. Support idle connection eviction (connections unused for N seconds)

### Non-Functional

- **Thread-safe**: multiple goroutines/threads acquire and release concurrently
- **Acquire latency**: <1ms when pool has idle connections
- **Connection creation**: amortized (lazy init, not all at startup)
- **Bounded memory**: max pool size enforced
- **Observable**: expose pool size, active count, wait count, wait duration metrics

## API Design

Think about: What interface would consumers of this component use?

- What does `acquire()` return? A raw connection? A wrapper? A context manager?
- How does the caller signal they're done? Explicit `release()`? Auto-release on scope exit? Both?
- What configuration is needed? (`min_size`, `max_size`, `max_idle_time`, `connection_timeout`, `health_check_interval`)
- What happens when `acquire()` times out? Exception? `None`/null? Result type?
- Is the pool thread-safe by default, or must the caller synchronize? What does the API contract promise about concurrent `acquire()`/`release()` calls from different threads?
- How does health checking surface in the API? Configure-time parameter (`health_check_interval`, `health_check_query`)? A pluggable `HealthChecker` strategy?
- How do you expose metrics? Callback? Polling? Push to metrics system?

**Interviewer follow-up**: "How would you add connection affinity --- routing repeated calls from the same logical session to the same connection? When would you want this?"

## Data Model

Think about: What internal state does this component maintain?

- How do you track which connections are idle vs active?
- What data structure holds the idle connections? (Queue? Stack? Does it matter for connection reuse freshness?)
- How do you enforce `max_size` without a race condition between checking and creating?
- What metadata do you store per connection? (Creation time? Last used time? Health status? Borrow count?)

**Interviewer follow-up**: "LIFO (stack) vs FIFO (queue) for idle connections --- what's the difference in behavior? Which does HikariCP use and why?"

## Key Algorithms

Think about: What are the core operations?

- **Acquire**: Check for idle connection -> validate -> return. If none: check if under max -> create new -> return. If at max: enqueue waiter with timeout.
- **Release**: Mark connection idle -> notify oldest waiter (if any) -> or return to idle pool. If connection unhealthy, destroy and optionally replace.
- **Health check**: Background sweep of idle connections. How often? What check? (Ping? Query? TCP keepalive?)
- **Idle eviction**: Connections unused for > `max_idle_time` are closed. How do you avoid evicting all connections during a quiet period? (`min_idle`)

**Interviewer follow-up**: "Your pool has `max_size=20` and all 20 connections are checked out. 50 more requests arrive. Walk me through exactly what happens."

## Failure Scenarios

Think about: What can go wrong?

1. **Connection creation fails** (database down): How does the pool behave? Does it retry? How does it avoid thundering herd on recovery?
2. **Connection becomes stale** (TCP reset, server-side timeout): How do you detect this? Before returning to caller or after?
3. **Caller never releases** (leak): How do you detect and recover? (Timeout? Stack trace? Forcible reclaim?)
4. **Slow connection creation** under burst: If creating a connection takes 500ms and 50 requests arrive simultaneously, how many concurrent creation attempts happen?
5. **Graceful shutdown**: Connections are in use. How do you drain? Timeout? Force close? Signal callers?

**Interviewer follow-up**: "How does PgBouncer handle the connection leak problem differently than an in-process pool?"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **LIFO beats FIFO for idle connections**: HikariCP uses a stack (LIFO). The most recently used connection is most likely to still be healthy (TCP keepalive hasn't expired, server hasn't timed it out). LIFO also allows bottom-of-stack connections to age out, naturally shrinking the pool during low traffic.

2. **The semaphore is the pool**: The `max_size` is fundamentally a semaphore. Acquire decrements, release increments. All the complexity around creating, validating, and evicting connections is secondary to this core concurrency control. HikariCP's `ConcurrentBag` + semaphore design reflects this insight.

3. **Validate on borrow, not on return**: Validating connections when they're returned to the pool is wasted work --- the connection might sit idle and become stale before the next borrow. Validate on borrow (or use a background health check) to ensure the caller always gets a working connection. But validation adds latency, so many pools use a "test-on-borrow if idle > N seconds" heuristic.

4. **Connection creation must be serialized under pressure**: If the pool is empty and 50 requests arrive, you don't want 50 concurrent connection attempts. Use a creation semaphore or single-creator thread. HikariCP limits concurrent connection creation to prevent overwhelming the database during traffic spikes.

5. **The pool is a microcosm of distributed systems**: Connection pools face the same problems as distributed systems --- resource scarcity (bounded capacity), health checking (failure detection), graceful degradation (timeout and rejection), and lifecycle management (creation, reuse, eviction, shutdown). Understanding pools deeply prepares you for understanding load balancers, thread pools, and connection-oriented protocols.

6. **PgBouncer vs in-process pools solve different problems**: An in-process pool (HikariCP) limits connections per application instance. PgBouncer (or ProxySQL) sits between all application instances and the database, enforcing a global connection limit. With 100 application pods each having `max_size=20`, the database sees 2,000 connections without PgBouncer but could see only 100 with it. This is why PgBouncer exists --- PostgreSQL performance degrades above ~300-500 connections.

</details>

## Connections

- **Theory**: [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] --- mutexes, semaphores, condition variables power the pool internals
- **Theory**: [[../../part_1_foundations/02_networking/02_transport/transport|Transport]] --- TCP connection establishment, keepalive, half-open connections
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] --- connection pooling as a scaling strategy
- **Design exercise**: [[../08_high_level_design/10_distributed_task_queue|Distributed Task Queue]] --- task workers need connection pools to databases and message brokers
- **Deep dive**: [[../09_deep_dive_exercises/03_your_system_is_broken/latency_spike|Latency Spike]] --- connection pool exhaustion is a common root cause of latency spikes
- **Related**: [[02_circuit_breaker|Circuit Breaker]] --- circuit breakers protect connection pools from overwhelming failing backends
