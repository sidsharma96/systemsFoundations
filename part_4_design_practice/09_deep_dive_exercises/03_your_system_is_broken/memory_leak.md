# Your System Is Broken: The Memory Leak

## The Scenario

You are the platform team lead for a mid-size SaaS company. Your API gateway service, written in Go 1.21, runs as 8 pods in Kubernetes. It handles authentication (JWT validation), rate limiting, and request routing for all backend microservices -- approximately 28,000 requests per second across the fleet. The service also maintains persistent WebSocket connections to each backend service for real-time health status streaming, updating an in-memory service registry used for intelligent routing.

The gateway has been running stably since its last deploy 3 weeks ago. No code changes, no config changes. This morning, an ops engineer notices a pattern in the pod restart history: pods are being OOM-killed every 10-12 days, and Kubernetes restarts them automatically. When a pod restarts, it works perfectly for another 10-12 days before being OOM-killed again. Nobody filed a ticket until the third occurrence because the restarts are seamless -- traffic shifts to other pods during the restart, and the fresh pod is healthy within seconds. But today, two pods happened to OOM within 20 minutes of each other, causing a brief capacity drop that triggered a latency alert.

## The Monitoring Data

### Grafana Dashboard

**Pod Memory (30-day view, single pod `gateway-5b8f9d-x7k2p`)**

```
RSS Memory (MB)
1024 |                                          *OOM
     |                                       ***
 900 |                                    ***
     |                                 ***
 800 |                              ***
     |                           ***
 700 |                        ***
     |                     ***
 600 |                  ***
     |               ***
 500 |  *         ***
     |  |*     ***
 450 |  | *****
     |  |
     +--+--+--+--+--+--+--+--+--+--+--+--+--→ days
        0  1  2  3  4  5  6  7  8  9  10 11 12
```

Pattern repeats identically across all 8 pods, offset by their individual start times.

**Key Metrics Over Time (single pod)**

| Metric | Day 0 | Day 3 | Day 7 | Day 10 | Day 11 |
|---|---|---|---|---|---|
| RSS memory | 450 MB | 592 MB | 781 MB | 948 MB | 1,001 MB |
| Heap in-use | 412 MB | 548 MB | 730 MB | 901 MB | 958 MB |
| Goroutine count | 204 | 3,812 | 8,641 | 12,249 | 13,891 |
| CPU usage | 24% | 25% | 25% | 26% | 27% |
| Request rate | 3,500 req/s | 3,500 req/s | 3,500 req/s | 3,500 req/s | 3,500 req/s |
| Request latency p50 | 8ms | 8ms | 9ms | 12ms | 18ms |
| Request latency p99 | 45ms | 48ms | 62ms | 900ms | 1,500ms |
| GC pause time p99 | 2ms | 8ms | 22ms | 95ms | 178ms |
| GC frequency | 4/min | 6/min | 9/min | 14/min | 18/min |

**Backend Service Pod Restart Count (cluster-wide, per day)**

| Day | Backend pod restarts |
|---|---|
| Typical | 80-120 (rolling deploys, spot instance preemptions, health check failures) |

### Datadog Traces

**Request trace (day 1, normal)**

```
gateway [request_id=abc123] ─── 9ms total
├── jwt_validate ─── 1ms
├── rate_limit_check ─── 1ms
├── route_lookup ─── 0.3ms
└── proxy_to_backend ─── 6ms
```

**Request trace (day 11, during GC pause)**

```
gateway [request_id=def456] ─── 1,247ms total
├── jwt_validate ─── 1ms
├── [GC STW pause] ─── 1,198ms  ◄── ANOMALY
├── rate_limit_check ─── 1ms
├── route_lookup ─── 0.4ms
└── proxy_to_backend ─── 7ms
```

**No individual backend service call is slow. The delay is entirely within the gateway process.**

### pprof Heap Profile (taken on day 10 via `/debug/pprof/heap`)

```
Top allocations by cumulative size:

      flat  flat%   cum%
   680.2MB 68.12%  68.12%  runtime.malg (goroutine stacks)
   150.4MB 15.07%  83.19%  net/http.(*Server).Serve
    85.1MB  8.52%  91.71%  encoding/json.Marshal
    42.3MB  4.24%  95.95%  crypto/tls.(*Conn).readHandshake
    28.7MB  2.88%  98.83%  github.com/company/gateway/middleware.RequestLogger
    11.2MB  1.12%  99.95%  github.com/company/gateway/routing.UpdateRegistry
```

### pprof Goroutine Profile (taken on day 10)

```
goroutine profile: total 12249

8923 @ 0x43e1a6 0x44f8b3 0x44f89c 0x472e85 0x4a3fc1
#	0x472e84	github.com/company/gateway/health.(*Monitor).streamStatus+0x184
#	  → select {} at health/monitor.go:147

 204 @ 0x43e1a6 0x406ec1 0x406e91 0x406b45
#	0x406e90	net/http.(*conn).serve+0x6f1

  98 @ 0x43e1a6 0x44f8b3 0x44f89c 0x473a12 0x4a4102
#	0x473a11	github.com/company/gateway/health.(*Monitor).reconnect+0x191

 ... (remaining goroutines are standard runtime goroutines)
```

**Key finding**: 8,923 goroutines (73% of total) are stuck in `select {}` at `health/monitor.go:147` in the `streamStatus` function. These goroutines are not doing any work -- they are blocked forever.

### Log Snippets

```
Day 1  06:00:01 INFO  [gateway] Started. Pod: gateway-5b8f9d-x7k2p. Goroutines: 204, Heap: 448MB
Day 1  06:00:01 INFO  [gateway] Registered 43 backend services for health streaming
Day 1  06:00:01 INFO  [gateway] WebSocket connections established: 43
Day 1  14:22:17 WARN  [gateway] WebSocket to user-svc-7f8b2d-abc12 closed: read tcp 10.0.41.7:39822->10.0.33.15:8443: connection reset by peer
Day 1  14:22:17 INFO  [gateway] Reconnecting health stream to user-svc (new pod: user-svc-7f8b2d-def34)
Day 3  09:15:44 INFO  [gateway] Health check. Goroutines: 3812, Heap: 592MB, GC pause p99: 8ms
Day 3  09:15:44 DEBUG [gateway] Active WebSocket connections: 43, Goroutines in streamStatus: 3855
Day 7  09:15:22 INFO  [gateway] Health check. Goroutines: 8641, Heap: 781MB, GC pause p99: 22ms
Day 7  09:15:22 DEBUG [gateway] Active WebSocket connections: 43, Goroutines in streamStatus: 8680
Day 10 09:15:18 WARN  [gateway] High memory utilization. Goroutines: 12249, Heap: 948MB, GC pause p99: 95ms
Day 10 09:15:18 DEBUG [gateway] Active WebSocket connections: 43, Goroutines in streamStatus: 12288
Day 11 02:41:03 WARN  [gateway] GC pressure critical. Pause: 178ms, Goroutines: 13891, Heap: 1001MB
Day 11 02:41:03 WARN  [gateway] Request latency p99 has exceeded 1s threshold: 1487ms
Day 12 04:18:47 FATAL [gateway] runtime: out of memory (limit 1073741824 bytes)
Day 12 04:18:49 INFO  [gateway] Started. Pod: gateway-5b8f9d-x7k2p. Goroutines: 204, Heap: 448MB
```

## Why This Is Asked

This scenario tests staff-level proficiency in several areas:

- **Recognizing a memory leak from its signature**: The sawtooth RSS pattern (linear growth + crash + restart) is the classic fingerprint. Can you identify it immediately, or do you chase red herrings?
- **Go-specific profiling expertise**: Using pprof to distinguish goroutine leaks from data leaks. Knowing that `runtime.malg` = goroutine stacks and that 8,923 goroutines stuck in `select {}` is the smoking gun.
- **Understanding resource lifecycle in long-running services**: The leak is tied to external events (backend pod restarts), not traffic volume. This makes it invisible to load-based analysis.
- **Connecting GC behavior to user-facing impact**: The real user impact is not the OOM kill (Kubernetes handles that) but the growing GC pause times that degrade p99 latency for days before the OOM.
- **Systems thinking about Kubernetes's role**: Kubernetes auto-restart masks the leak, which is why it went undetected for 3 weeks. Resilience mechanisms can hide bugs.

## How to Approach

- **Identify the pattern first**: Linear memory growth + periodic OOM restarts = memory leak. The sawtooth graph is diagnostic.
- **Calculate the leak rate**: (1024MB - 450MB) / 12 days = ~48MB/day. This immediately tells you the leak is slow and deterministic.
- **Use pprof, not guesswork**: The heap profile tells you WHERE memory is allocated. The goroutine profile tells you if goroutines are leaking.
- **Correlate goroutine count with memory growth**: If they grow together, goroutines are the likely source -- each goroutine consumes stack memory plus whatever objects it references.
- **Look for goroutines stuck in blocking operations**: A healthy goroutine eventually completes. A goroutine blocked in `select {}` with no way to exit is leaked forever.
- **Ask: what creates new goroutines, and what should destroy them?** Follow the lifecycle. In this case, every backend reconnection spawns a new goroutine, but the old one is never cleaned up.

## Investigation Path

### Step 1: Recognize the Leak Signature

The 30-day memory graph shows a textbook sawtooth pattern: each pod starts at ~450MB, grows linearly at ~50MB/day, and gets OOM-killed at the 1024MB memory limit. The growth is perfectly linear and independent of traffic volume (request rate is stable at 3,500 req/sec throughout). This rules out traffic-proportional causes like response caching or request buffering.

**Calculation**: (1024MB - 450MB) / 50MB per day = 11.5 days. This matches the observed 10-12 day OOM cycle.

### Step 2: Check What Is Growing

Two metrics are growing in lockstep with memory: goroutine count and heap size. CPU is flat. Request rate is flat. The growing goroutine count (204 on day 0, 13,891 on day 11) is a strong signal -- each goroutine consumes memory (stack + referenced objects).

**Growth rate**: ~1,200 goroutines/day. Over 11 days, that is ~13,200 leaked goroutines, matching the observed count of ~13,700 (minus the ~200 baseline goroutines).

### Step 3: Examine the pprof Heap Profile

The heap profile taken on day 10 shows:
- **68%**: `runtime.malg` -- goroutine stack allocations. This is the dominant consumer.
- **15%**: `net/http.(*Server).Serve` -- normal HTTP server allocations.
- **4.2%**: `crypto/tls.(*Conn).readHandshake` -- TLS state held by goroutines.

The goroutine stacks and their referenced objects (TLS connections, buffers) account for over 70% of heap usage. This is not a data structure leak (no unbounded map or slice). It is a goroutine leak.

### Step 4: Examine the pprof Goroutine Profile

The goroutine profile is the smoking gun: **8,923 goroutines** are blocked at the same location -- `health/monitor.go:147`, inside a `select {}` block in the `streamStatus` function. These goroutines are doing nothing. They are waiting on a channel or condition that will never be satisfied.

Only 204 goroutines are in the normal HTTP serving path, and 98 are in reconnection logic. The rest are leaked.

### Step 5: Trace the Goroutine Lifecycle

The `streamStatus` function is spawned as a goroutine for each WebSocket connection to a backend service. Its job is to read health status updates from the WebSocket and update the service registry. The goroutine has a `done` channel that signals it to exit:

```go
func (m *Monitor) streamStatus(conn *websocket.Conn, svc string, done chan struct{}) {
    for {
        select {
        case <-done:
            return
        default:
            _, msg, err := conn.ReadMessage()
            if err != nil {
                // read error path: close done channel, goroutine exits
                close(done)
                return
            }
            m.registry.Update(svc, msg)
        }
    }
}
```

Separately, the `keepAlive` function runs in its own goroutine and periodically sends ping frames:

```go
func (m *Monitor) keepAlive(conn *websocket.Conn, svc string, done chan struct{}) {
    ticker := time.NewTicker(30 * time.Second)
    defer ticker.Stop()
    for {
        select {
        case <-done:
            return
        case <-ticker.C:
            if err := conn.WriteMessage(websocket.PingMessage, nil); err != nil {
                // write error path: initiate reconnection but DO NOT close done
                m.reconnect(svc)  // spawns new streamStatus + keepAlive goroutines
                return            // keepAlive exits, but streamStatus is still alive
            }
        }
    }
}
```

The bug is here: when the remote side disconnects and the next ping write fails, `keepAlive` calls `m.reconnect(svc)` which creates a new connection with new goroutines. But it does NOT close the `done` channel. The old `streamStatus` goroutine is still alive, blocked in `conn.ReadMessage()`. On some platforms, `ReadMessage()` on a connection whose remote side has reset will eventually return an error (when TCP keepalive detects the dead connection, typically after 2+ hours). On others, especially when the connection is in a half-open state, the read can block indefinitely.

The result: the old `streamStatus` goroutine enters the `select {}` path and stays there forever. The `done` channel was never signaled. The goroutine and all its referenced objects (TLS state, buffers, the connection itself) are leaked.

### Step 6: Correlate with Backend Pod Restarts

The cluster has ~80-120 backend pod restarts per day (rolling deploys, spot preemptions, health check failures). Each restart causes a WebSocket disconnection from the gateway. If the disconnection is detected via the write path (which happens when the gateway tries to send a ping to a pod that no longer exists), a new goroutine is created without cleaning up the old one.

**Leak rate**: ~100 goroutines/day matches the backend pod restart rate. Each leaked goroutine holds ~8KB of stack (growing to ~50KB for goroutines that did work before getting stuck) plus references to the TLS connection state, HTTP buffers, and request context. Total per goroutine: ~50KB stack + ~330KB referenced objects = ~380KB. At 100 goroutines/day: ~38MB/day in goroutine overhead + ~12MB/day in other associated allocations = ~50MB/day. This matches the observed growth rate.

### Step 7: Confirm the GC Impact

As heap size grows, the Go garbage collector must scan more objects more frequently. GC pause time grows from 2ms (day 0) to 178ms (day 11). This directly impacts request latency: the p99 jumps from 45ms to 1,500ms because some requests are paused during a GC cycle. The user-facing degradation begins around day 8-9, days before the actual OOM kill.

This means the memory leak has two impacts: (1) eventual OOM crash, and (2) progressive latency degradation from GC pressure starting well before the crash.

## Root Cause

<details>
<summary>Click to reveal after attempting</summary>

The API gateway spawns a goroutine (`streamStatus`) for each WebSocket connection to a backend service. The goroutine reads health status updates and updates the service registry. When a backend pod restarts or is preempted, the WebSocket connection breaks. If the disconnection is detected via a **read error** (the common case when the remote side sends a TCP RST), the goroutine detects the error, closes the `done` channel, and exits cleanly.

However, when the disconnection is detected via a **write error** -- which happens when the gateway attempts to send a keepalive ping to a pod that has already terminated -- the reconnection logic in a separate function creates a new WebSocket connection and spawns a new `streamStatus` goroutine, but it does NOT close the `done` channel on the old goroutine. The old goroutine remains blocked in `select {}`:

- The `done` channel is never closed (the write error handler does not close it).
- The `conn.ReadMessage()` call is blocked because the connection is in a half-open state -- the remote side has reset, but the local read is waiting for data that will never arrive (the TCP keepalive timeout has not yet fired, or the connection object is not properly closed).

The result: every write-path disconnection leaks one goroutine permanently. With ~100 backend pod restarts per day causing write-path disconnections, ~100 goroutines leak per day. Each goroutine holds its stack (~50KB) plus references to the TLS state, connection buffers, and the original context -- approximately 380KB total per leaked goroutine. At 100 goroutines/day, that is ~50MB/day of leaked memory, matching the observed growth rate.

The fix is a one-line change: close the `done` channel in the write error handler (or use `context.WithCancel` to propagate cancellation across both the read and write paths).

</details>

## Mitigation and Fix

<details>
<summary>Click to reveal after attempting</summary>

**Immediate mitigation (minutes)**:
1. **Increase the memory limit** from 1024MB to 2048MB to buy time. This extends the OOM cycle from ~12 days to ~32 days but does not fix the leak.
2. **Schedule rolling restarts** every 7 days via a CronJob or a pod disruption budget that forces restarts before memory pressure causes latency degradation. This limits the worst-case goroutine count to ~700 (7 days x 100/day), keeping heap size under 700MB and GC pause times under 25ms.
3. **Add a `/debug/pprof/goroutine` endpoint** to the readiness check that fails when goroutine count exceeds a threshold (e.g., 5,000), triggering an automatic restart before GC degradation begins.

**Permanent fix (hours to days)**:
1. **Close the `done` channel on write errors**: In the write error handler, call `close(done)` before initiating reconnection. This signals the `streamStatus` goroutine to exit.
2. **Better approach -- use `context.Context`**: Replace the `done` channel with a `context.WithCancel`. Pass the context to both the read goroutine and the write goroutine. When either detects a disconnection, call `cancel()`, which propagates to all goroutines sharing that context. This is the idiomatic Go pattern for goroutine lifecycle management.
3. **Set a read deadline on the WebSocket connection**: Call `conn.SetReadDeadline(time.Now().Add(60 * time.Second))` before each `ReadMessage()`. If no data arrives within 60 seconds, the read returns an error, and the goroutine exits even if the `done` channel was never closed. This acts as a safety net against any future leak paths.
4. **Add a goroutine leak detector**: Use a background goroutine that periodically compares the number of active WebSocket connections (should be ~43) against the number of `streamStatus` goroutines. If the goroutine count exceeds 2x the connection count, log a warning and forcibly cancel all orphaned contexts.

**Monitoring improvements**:
- Alert on goroutine count growth rate (not just absolute value). If goroutines increase by more than 500/day, something is leaking.
- Alert on GC pause time p99 exceeding 50ms. This catches the latency impact days before OOM.
- Alert on memory growth rate: if RSS increases by more than 20MB/day consistently for 3 days, investigate.
- Dashboard showing goroutine count broken down by function (using pprof labels) to immediately identify which function is leaking.
- Track "goroutine age" -- if any goroutine has been alive for more than 24 hours in a stateless request-handling service, it is likely leaked.

</details>

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Goroutine leaks are Go's most common memory leak pattern**: Unlike threads (which are expensive to create and hard to forget about), goroutines are so cheap that developers spawn them freely without tracking their lifecycle. Every `go func()` must have a guaranteed exit path. The idiomatic solution is `context.WithCancel`: create a context, pass it to the goroutine, cancel it when the goroutine should stop. Bare channels work but are error-prone when multiple code paths need to signal shutdown (as this scenario demonstrates -- the read path closes `done`, but the write path does not).

2. **The sawtooth pattern is the universal fingerprint of a resource leak**: Linear growth + crash + restart = leak. This applies to memory, goroutines, file descriptors, database connections, and any bounded resource. When you see a sawtooth in any metric, calculate the leak rate (slope) and the time-to-crash ((limit - baseline) / rate). These two numbers tell you the urgency and the search space -- a leak of 50MB/day is a different bug than a leak of 50MB/minute.

3. **pprof is the definitive diagnostic tool for Go memory issues**: The heap profile immediately reveals that 68% of allocations are goroutine stacks (`runtime.malg`), not application data. The goroutine profile shows 8,923 goroutines stuck at the same line of code. Without pprof, you would be guessing. Always expose `/debug/pprof/` in non-production or behind authentication -- it is the single most valuable operational endpoint in a Go service.

4. **Kubernetes auto-restart masks bugs by turning crashes into "self-healing"**: The gateway OOM-killed and restarted 5 times over 8 weeks before anyone noticed. Each restart looked like "self-healing infrastructure working as designed." This is a fundamental tension: Kubernetes restarts make services more available, but they also hide problems that would be immediately obvious if a process stayed dead. Alert on pod restart count and investigate any pod that restarts more than once in a 30-day window.

5. **The leak rate correlates with external events, not traffic volume**: Request rate is stable at 3,500 req/sec throughout the leak period. The leak is proportional to backend pod restarts (~100/day), which is an operational metric, not a traffic metric. If you only look at traffic graphs when investigating memory growth, you will find nothing. Correlate memory growth with deployment events, pod lifecycle events, and connection churn -- not just request volume.

6. **GC pressure is the user-facing symptom; OOM is just the final act**: The p99 latency degrades from 45ms to 1,500ms between day 7 and day 11 -- a 33x increase that directly impacts user experience. By the time the pod is OOM-killed on day 12, users have been experiencing degraded latency for 4-5 days. The OOM kill is actually a mercy -- it resets latency to normal. Alerting on GC pause time or p99 latency would catch the problem days before the OOM, at a stage where the impact is still moderate. Memory limits are the last line of defense, not the first line of detection.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/01_operating_systems/02_memory/memory|Memory Management]], [[../../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency (Goroutines and Threads)]], [[../../../part_1_foundations/01_operating_systems/04_persistence/persistence|Persistence (Resource Lifecycle)]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/10_service_mesh|Service Mesh (Health Checking)]], [[../../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (Pod Restart Impact)]]
- **Related deep-dives**: [[kafka_consumer_lag|Your System Is Broken: Kafka Consumer Lag]], [[../01_what_happens_when/k8s_deployment|What Happens When: Kubernetes Deployment]]
- **Design exercises**: [[../../08_high_level_design/11_feature_flag_system|Feature Flag System (SDK Memory Management)]], [[../../08_high_level_design/10_distributed_task_queue|Distributed Task Queue]]
- **Observability**: [[../../../part_2_modern_systems/06_observability_operations/04_production_debugging/production_debugging|Production Debugging]], [[../../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Monitoring and Metrics]]
