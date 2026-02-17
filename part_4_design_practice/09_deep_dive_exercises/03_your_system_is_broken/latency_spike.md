# Your System Is Broken: The Latency Spike

## The Scenario

You are the on-call engineer for a user-facing product catalog API at an e-commerce company. The service is a Java/Spring Boot application running on 12 Kubernetes pods, serving product detail pages and search results. Redis is used as a read-through cache in front of PostgreSQL. The system typically handles Black Friday-level traffic without breaking a sweat.

At 2:14 PM on a Tuesday, PagerDuty fires: **"product-catalog-api p99 latency > 500ms for 5 minutes."** You pull up the dashboards. The service is not down --- most requests are completing normally. But something is deeply wrong with the tail latency, and it is getting worse.

## The Monitoring Data

### Grafana Dashboard

**Service Latency Panel** (time range: 2:00 PM - 2:30 PM):

| Metric | Current (2:15 PM) | Baseline | Change |
|---|---|---|---|
| p50 latency | 12ms | 10ms | +20% (barely moved) |
| p95 latency | 180ms | 45ms | **4x increase** |
| p99 latency | 2,100ms | 50ms | **42x increase** |
| Error rate | 0.3% | 0.01% | 30x (some requests timing out at 5s) |
| Request rate | 1,200 req/sec | 1,100 req/sec | +9% (slight, nothing dramatic) |

**Infrastructure Panel** (all 12 pods aggregated):

| Metric | Current | Baseline |
|---|---|---|
| CPU utilization | 45% | 40% |
| Memory (RSS) | 72% | 68% |
| Pod count | 12 | 12 (no autoscaling events) |
| Network I/O | Normal | Normal |
| Disk I/O | Normal | Normal |
| JVM GC pause time | 22ms (p99) | 20ms (p99) |
| Thread count | 248 | 240 |

**Redis Dashboard Panel** (single Redis 7.2 instance, `r6g.xlarge`):

| Metric | Current | Baseline |
|---|---|---|
| Connected clients | 240 | 240 |
| Commands processed/sec | 18,400 | 22,000 |
| Keyspace hits | 97.2% | 99.1% |
| Memory usage | 4.2GB / 13GB | 4.1GB |
| CPU utilization | 28% | 12% |
| Evictions | 0 | 0 |
| Slowlog entries (last 5 min) | 8 | 0 |

Note the Redis CPU spike from 12% to 28% and the drop in commands/sec from 22,000 to 18,400. Redis is processing fewer commands per second despite the application sending more. The SLOWLOG entries jumping from 0 to 8 in 5 minutes is the critical signal that most engineers miss on first glance.

**Latency distribution histogram**: The graph shows a clear **bimodal distribution** --- a sharp peak at 8-12ms (the majority of requests) and a second, smaller peak at 1,800-2,200ms. There is almost nothing in between. This bimodal shape is the single most important diagnostic signal in the entire dashboard. A uniform shift (everything 4x slower) would indicate a different class of problem entirely.

### Datadog Traces

**Normal request (p50 path)**:
```
[8ms total]
  └─ API handler (2ms)
     └─ Redis GET product:catalog:4412 → HIT (2ms)
     └─ Serialize response (1ms)
```

**Slow request (p99 path)**:
```
[1,850ms total]
  └─ API handler (2ms)
     └─ Redis GET product:catalog:8829 → HIT (1,800ms)  ← extremely slow
     └─ Serialize response (1ms)
```

**Timeout request (error path)**:
```
[5,060ms total]
  └─ API handler (2ms)
     └─ Redis GET product:catalog:8829 → TIMEOUT after 5,000ms
     └─ Fallback to PostgreSQL (35ms)
     └─ Serialize response (1ms)
```

Key observation: The Redis command is the same (`GET product:catalog:{id}`) regardless of whether the request is fast or slow. The key size and value size are identical (~2.4KB serialized product JSON). The difference is purely in Redis response time. There is no pattern based on specific product IDs --- the same product ID returns in 2ms on one request and 1,800ms on the next.

### Log Snippets

```
14:14:02 WARN  [redis-pool] Connection pool exhausted, waiting for connection (pool_size=20, active=20, waiting=47)
14:14:03 ERROR [redis-client] Command timed out after 5000ms: GET product:catalog:8829
14:14:05 WARN  [redis-pool] Connection pool exhausted, waiting for connection (pool_size=20, active=20, waiting=83)
14:14:08 INFO  [fallback] Cache miss fallback to PostgreSQL for product:catalog:8829 (35ms)
14:14:15 WARN  [redis-pool] Connection pool exhausted, waiting for connection (pool_size=20, active=20, waiting=112)
14:14:22 ERROR [redis-client] Command timed out after 5000ms: GET product:catalog:1204
14:14:28 WARN  [redis-pool] Connection pool exhausted, waiting for connection (pool_size=20, active=20, waiting=134)
14:14:35 INFO  [fallback] Cache miss fallback to PostgreSQL for product:catalog:1204 (28ms)
14:14:41 WARN  [redis-pool] Connection pool exhausted, waiting for connection (pool_size=20, active=20, waiting=156)
```

Note the `waiting` count climbing steadily: 47 -> 83 -> 112 -> 134 -> 156. The pool has 20 connections, all active, and the queue of waiters is growing unboundedly. At 1,200 req/sec with each request needing a Redis connection, the queue grows by ~1,200 requests per second of Redis blockage. During a 3-second `SMEMBERS` execution, approximately 3,600 requests queue up.

Also note the timestamps: the pool exhaustion warnings are seconds apart, but individual command timeouts are separated by 5+ seconds (the timeout duration). This means each timed-out request occupied a pool connection for the full 5-second timeout window before releasing it.

## Why This Is Asked

This scenario tests whether a candidate can:

- **Read bimodal latency correctly**: p50 barely moved, p99 exploded. This is the signature of a shared resource bottleneck, not a general compute problem.
- **Avoid red herrings**: CPU, memory, disk, network are all normal. A junior engineer would say "everything looks fine" and be stuck.
- **Understand Redis's single-threaded model**: The trade-off that makes Redis fast (no locking, no context switching) also makes it vulnerable to one slow command blocking everything.
- **Distinguish symptom from cause**: Connection pool exhaustion is a symptom. Increasing the pool size would not fix the problem.
- **Correlate timeline with deployments**: The first instinct of a staff engineer should be "what changed?"

## How to Approach

- **Check aggregate infrastructure metrics first** --- rule out compute, memory, disk, and network as bottlenecks
- **Examine the latency distribution shape** --- bimodal vs. shifted means completely different root causes
- **Trace the slow path** --- which component in the request pipeline is introducing the delay?
- **Inspect the slow component directly** --- go to Redis itself, not just the client-side view
- **Cross-reference the timeline** --- when did it start? What was deployed, scaled, or changed around that time?
- **Think about the concurrency model** --- single-threaded, connection-pooled, event-loop-based? The architecture dictates which failure modes are possible.

## Investigation Path

### Step 1: Check Aggregate Infrastructure Metrics

You look at CPU (45%), memory (72%), disk I/O (normal), network I/O (normal) across all 12 pods. Everything is within normal range. Request rate is 1,200/s, only 9% above baseline --- not a traffic spike.

**What this tells you**: The problem is not compute-bound, memory-bound, or I/O-bound at the application layer. This eliminates a large class of issues (GC storms, OOM pressure, disk saturation, network partition). The cause must be further down the dependency chain or at a specific layer of the stack.

**Common mistake here**: Many engineers stop at this point and say "infrastructure looks fine, not sure what is wrong." The absence of an obvious infrastructure bottleneck is itself diagnostic information --- it tells you the problem is in a dependency, a shared resource, or at a layer that aggregate metrics do not capture.

### Step 2: Analyze Latency Distribution Shape

The p50 is 12ms (barely above the 10ms baseline), but the p99 is 2,100ms (42x the baseline). If this were a general slowdown (e.g., CPU throttling), all percentiles would shift proportionally. Instead, you see a bimodal distribution: most requests are fast, a subset is extremely slow.

**What this tells you**: A shared resource is intermittently blocking a fraction of requests. The requests that arrive while the resource is blocked queue up; those that arrive when it is free complete normally. This is the hallmark of head-of-line blocking.

### Step 3: Trace the Slow Requests

Datadog traces show that slow requests spend 1,800ms inside the Redis `GET` call. The same command, the same key pattern, the same value size --- but response time varies from 2ms to 1,800ms+. Some requests hit the 5,000ms timeout and fall back to PostgreSQL (which responds in 35ms).

**What this tells you**: Redis is the bottleneck. But Redis commands that normally take 2ms are taking 1,800ms --- this is not a slow command; this is a fast command waiting behind something.

### Step 4: Check Redis Directly

SSH into the Redis instance or use the Redis CLI to run `SLOWLOG GET 10`:

```
1) 1) (integer) 142
   2) (integer) 1707926532    # 2:14:12 PM
   3) (integer) 3102451        # 3,102ms
   4) 1) "SMEMBERS"
      2) "analytics:daily_visitors"
2) 1) (integer) 141
   2) (integer) 1707926502    # 2:13:42 PM
   3) (integer) 2987234        # 2,987ms
   4) 1) "SMEMBERS"
      2) "analytics:daily_visitors"
3) 1) (integer) 140
   2) (integer) 1707926472    # 2:13:12 PM
   3) (integer) 3051892        # 3,051ms
   4) 1) "SMEMBERS"
      2) "analytics:daily_visitors"
```

The SLOWLOG reveals repeated `SMEMBERS analytics:daily_visitors` commands executing every ~30 seconds, each taking ~3 seconds. Run `SCARD analytics:daily_visitors` to check the set size: **2,100,000 members**.

### Step 5: Cross-Reference the Timeline

Check the deployment log and cron job history. At 2:12 PM --- two minutes before the alert --- the data team deployed a new batch analytics job via their Airflow DAG. This job runs `SMEMBERS analytics:daily_visitors` every 30 seconds to compute unique visitor counts.

The timing aligns precisely: deploy at 2:12, first SLOWLOG entry at 2:12:42, PagerDuty alert at 2:14.

### Step 6: Confirm the Redis Single-Threaded Bottleneck

Redis processes commands in a single-threaded event loop. When `SMEMBERS` runs on a set with 2.1 million members, it must serialize all members into the response buffer --- an O(N) operation that takes ~3 seconds. During those 3 seconds, **every other Redis command queues behind it**. No command can execute until `SMEMBERS` completes.

With the batch job running every 30 seconds and each `SMEMBERS` taking ~3 seconds, Redis is blocked ~10% of the time. Any product catalog `GET` that arrives during that 3-second window waits. The connection pool (20 connections) fills because all connections are blocked waiting for Redis. Subsequent requests queue behind the pool, creating the exponentially growing wait queue visible in the logs.

### Step 7: Confirm by Killing the Batch Job

Pause the Airflow DAG. Within 30 seconds (one batch cycle), the Redis SLOWLOG stops showing new entries. Connection pool waiting count drops to 0. p99 latency returns to 50ms. Alert resolves.

## Root Cause

<details>
<summary>Click to reveal after attempting</summary>

A batch analytics job, deployed at 2:12 PM by the data team, executes `SMEMBERS analytics:daily_visitors` on a Redis set containing 2.1 million members. This is an O(N) command that takes approximately 3 seconds to complete.

Redis is single-threaded by design --- it processes one command at a time in an event loop. While the 3-second `SMEMBERS` command executes, **every other command queues behind it**, including the sub-millisecond `GET product:catalog:{id}` commands from the product catalog API. The batch job runs this command every 30 seconds, so Redis is blocked for ~3 out of every 30 seconds (10% of the time).

The connection pool exhaustion is a cascading effect: all 20 pool connections are waiting for their Redis commands to complete. New requests from the API cannot acquire a connection and queue behind the pool. The queue grows unboundedly because the arrival rate (~1,200 req/sec) far exceeds the drain rate during the blocked periods.

The bimodal latency pattern is the direct result: requests that arrive when Redis is free complete in 8-12ms (the p50 peak); requests that arrive while `SMEMBERS` is executing wait 0-3 seconds for the command to finish, plus their own command time (the p99 peak at 1,800-2,100ms). Requests that arrive at the start of an `SMEMBERS` execution wait the full 3 seconds, often hitting the 5-second timeout and falling back to PostgreSQL.

</details>

## Mitigation and Fix

<details>
<summary>Click to reveal after attempting</summary>

**Immediate mitigation**:
- Kill the batch analytics Airflow DAG. This immediately stops the `SMEMBERS` commands and restores normal Redis performance.
- If you cannot kill it (the data team needs it), add a `CLIENT PAUSE` for the batch job's client connection as a temporary measure.
- Monitor the connection pool recovery --- the waiting queue should drain within seconds once the blocking commands stop.

**Permanent fix**:
- Replace `SMEMBERS` with `SSCAN` (cursor-based iteration). `SSCAN` processes the set in batches of ~100-300 elements per call, each completing in microseconds. The full iteration takes longer wall-clock time but never blocks Redis for more than a fraction of a millisecond per batch. This is what `SSCAN` was designed for.
- Move batch/analytics workloads to a **separate Redis instance**. User-facing and batch workloads have fundamentally different access patterns and SLA requirements. Mixing them on the same Redis instance violates workload isolation.
- If the analytics use case only needs an approximate count, replace `SMEMBERS` with a **HyperLogLog** (`PFCOUNT`). HyperLogLog provides cardinality estimates with ~0.81% standard error using only 12KB of memory, and `PFCOUNT` is O(1).

**Monitoring improvement**:
- Add a **Redis SLOWLOG alert**: alert when any command exceeds 1,000ms or when SLOWLOG entries appear more frequently than once per minute.
- Add a **connection pool saturation alert**: alert when `waiting > 0` for more than 10 seconds. Pool exhaustion is always a symptom of a downstream bottleneck.
- Add a **Redis command latency histogram** by command type: track `GET`, `SET`, `SMEMBERS`, etc. separately. This makes it trivial to identify which command is slow.
- Implement a **deploy-correlation dashboard**: overlay deployment events (from CI/CD) on latency graphs. This makes timeline correlation visual and immediate.

</details>

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Bimodal latency is the signature of head-of-line blocking**: When p50 barely moves but p99 explodes, it means a shared resource is intermittently unavailable. Not all requests are slow --- only those that queue behind the blocked resource. This pattern appears in single-threaded systems (Redis), lock-contended systems (database row locks), and connection-pooled systems (pool exhaustion). Recognizing the bimodal shape immediately narrows the hypothesis space.

2. **Redis single-threaded design is a trade-off, not a flaw**: The single-threaded event loop eliminates locking, context switching, and race conditions --- which is why Redis can process 100K+ commands per second. The cost is that ONE slow O(N) command blocks ALL other clients. This is an intentional design decision, and understanding it is essential for operating Redis in production. The `KEYS`, `SMEMBERS`, `HGETALL`, and `SORT` commands are the usual suspects.

3. **Connection pool exhaustion is a symptom, never the root cause**: The instinctive reaction is "increase the pool size." This would not fix the problem --- it would just increase the number of connections waiting behind the slow Redis command. Pool exhaustion means something downstream is holding connections longer than expected. Always look through the pool to the dependency behind it.

4. **Normal CPU/memory/disk metrics are the most dangerous dashboard state**: When a system is broken but all infrastructure metrics look green, engineers get stuck. The problem is at a layer that aggregate infrastructure metrics do not cover: dependency latency, lock contention, connection pool dynamics, single-threaded bottlenecks. This is why distributed tracing and dependency-specific metrics are essential for production systems.

5. **The number one cause of production incidents is "someone deployed something"**: Cross-referencing the incident timeline with the deployment log should be the first instinct, not the last. In this case, the batch job deployed at 2:12 PM and the alert fired at 2:14 PM --- the correlation is immediate. Organizations that overlay deploy markers on their monitoring dashboards resolve incidents faster.

6. **Workload isolation is a fundamental production architecture principle**: Batch analytics and user-facing request serving have incompatible access patterns. Batch jobs issue large, infrequent commands; user-facing services issue small, frequent commands. Running both against the same Redis instance means the batch workload's tail latency becomes the user-facing workload's tail latency. Separate instances, separate connection pools, separate failure domains.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] (single-threaded event loops, head-of-line blocking), [[../../../part_1_foundations/01_operating_systems/01_processes/processes|Processes]] (event-driven vs. thread-per-request models), [[../../../part_1_foundations/02_networking/02_transport/transport|Transport]] (TCP connection pooling, timeout behavior)
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] (Redis architecture, cache access patterns), [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] (fallback paths, read replicas)
- **Observability**: [[../../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Monitoring and Metrics]], [[../../../part_2_modern_systems/06_observability_operations/02_distributed_tracing/distributed_tracing|Distributed Tracing]], [[../../../part_2_modern_systems/06_observability_operations/04_production_debugging/production_debugging|Production Debugging]]
- **Related deep-dives**: [[slow_query|The Slow Query]] (similar cascading pattern from a single bottleneck), [[partial_failure|The Partial Failure]] (shared resource masking per-component issues)
- **Design exercises**: [[../../08_high_level_design/04_twitter_timeline|Twitter Timeline]] (cache-heavy read path), [[../../08_high_level_design/13_realtime_analytics|Real-Time Analytics]] (batch vs. streaming trade-offs)
