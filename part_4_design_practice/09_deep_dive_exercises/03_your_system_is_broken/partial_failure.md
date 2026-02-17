# Your System Is Broken: The Partial Failure

## The Scenario

Your team operates a checkout service for an e-commerce platform. The service is written in Go, runs on 12 Kubernetes pods behind an Envoy sidecar proxy (service mesh), and handles approximately 400 checkout requests per second during peak hours. The checkout flow calls three downstream services: inventory-service (reserve items), payment-service (charge card), and order-service (create order record). The system has been stable for months with a 99.97% success rate.

At 10:30 AM on Monday, you notice the success rate dashboard has started to drop. It is not a full outage --- the vast majority of requests succeed --- but the failure rate is growing steadily and customer complaints are appearing in the support queue. By 11:00 AM, nearly 13% of checkout attempts are failing.

## The Monitoring Data

### Grafana Dashboard

**Checkout Success Rate Panel** (time range: 10:00 AM - 11:15 AM):

| Time | Success Rate | Trend |
|---|---|---|
| 10:00 AM | 99.97% | Normal baseline |
| 10:15 AM | 99.91% | Slight dip (within noise) |
| 10:30 AM | 94.8% | **Alert threshold crossed** |
| 10:45 AM | 91.2% | Declining |
| 11:00 AM | 87.3% | Accelerating decline |

Error rate is growing approximately 2-3% every 15 minutes. All failures return **HTTP 503** (Service Unavailable).

**Aggregate Infrastructure Metrics** (all 12 pods):

| Metric | Current | Baseline |
|---|---|---|
| Overall CPU | 38% | 35% |
| Overall memory | 61% | 58% |
| Request rate | 410 req/sec | 400 req/sec |
| Network I/O | Normal | Normal |

Everything looks normal in aggregate. But breaking it down per pod tells a different story.

**Per-Pod Breakdown** (10:45 AM):

| Pod | Error Rate | CPU | Memory | GC Pause (avg) | Heap Usage |
|---|---|---|---|---|---|
| checkout-7b9f4-ab1mn | 0.02% | 32% | 55% | 15ms / 30s | 1.8GB / 4GB |
| checkout-7b9f4-cd3op | 0.02% | 31% | 54% | 14ms / 30s | 1.7GB / 4GB |
| checkout-7b9f4-ef5qr | 0.01% | 33% | 56% | 16ms / 30s | 1.9GB / 4GB |
| checkout-7b9f4-gh7st | 0.02% | 30% | 53% | 15ms / 30s | 1.7GB / 4GB |
| checkout-7b9f4-ij9uv | 0.01% | 34% | 57% | 14ms / 30s | 1.8GB / 4GB |
| checkout-7b9f4-kl1wx | 0.02% | 31% | 54% | 15ms / 30s | 1.8GB / 4GB |
| checkout-7b9f4-mn3yz | 0.01% | 32% | 55% | 16ms / 30s | 1.9GB / 4GB |
| checkout-7b9f4-op5ab | 0.02% | 33% | 56% | 15ms / 30s | 1.8GB / 4GB |
| checkout-7b9f4-qr7cd | 0.01% | 31% | 54% | 14ms / 30s | 1.7GB / 4GB |
| checkout-7b9f4-st9ef | 0.02% | 32% | 55% | 15ms / 30s | 1.8GB / 4GB |
| checkout-7b9f4-uv1gh | 0.01% | 34% | 57% | 16ms / 30s | 1.9GB / 4GB |
| **checkout-7b9f4-xk2np** | **62%** | **98%** | **94%** | **850ms / 3s** | **3.6GB / 4GB** |

One pod is responsible for virtually all failures. The other 11 pods are healthy.

**Failing Pod Detail** (`checkout-7b9f4-xk2np`):
- GC pause time: 850ms every 3 seconds (baseline: 15ms every 30 seconds)
- Heap usage: 3.6GB / 4GB limit (baseline: 1.8GB / 4GB)
- GC CPU overhead: 68% of CPU time spent in GC (baseline: 2%)
- Goroutine count: 4,218 (baseline: ~200) --- goroutines are piling up, blocked on I/O during GC pauses

**Load Balancer Distribution**:
- Envoy round-robin: each pod receives ~8.3% of traffic (1/12)
- The failing pod receives the same traffic share as healthy pods
- No circuit breaking or outlier detection configured

### Datadog Traces

**From a healthy pod** (checkout-7b9f4-ab1mn):
```
[142ms total]
  └─ Checkout handler (2ms)
     └─ Inventory service: POST /reserve (12ms, 200 OK)
     └─ Payment service: POST /charge (85ms, 200 OK)
     └─ Order service: POST /create (38ms, 201 Created)
     └─ Return 200 (1ms)
```

**From the failing pod** (checkout-7b9f4-xk2np), failure case:
```
[10,247ms total]
  └─ Checkout handler (2ms)
     └─ Payment service: POST /charge (45ms, 200 OK)
     └─ Inventory service: POST /reserve → TIMEOUT after 5,000ms
     └─ Retry: Inventory service: POST /reserve → TIMEOUT after 5,000ms
     └─ Return 503 Service Unavailable (1ms)
```

**From the failing pod** (checkout-7b9f4-xk2np), success case:
```
[312ms total]
  └─ Checkout handler (2ms)
     └─ Inventory service: POST /reserve (12ms, 200 OK)
     └─ Payment service: POST /charge (92ms, 200 OK)     ← slightly slower
     └─ Order service: POST /create (41ms, 201 Created)
     └─ Return 200 (1ms)
```

Critical observation: The inventory service itself is healthy --- when called from healthy pods, it responds in 12ms. The timeouts only occur when called from the sick pod.

### Log Snippets

**From the failing pod** (`checkout-7b9f4-xk2np`):
```
10:28:14 INFO  [gc] GC pause: 847ms (heap: 3.6GB/4GB, allocated objects: 48.2M)
10:28:17 INFO  [gc] GC pause: 912ms (heap: 3.7GB/4GB, allocated objects: 49.1M)
10:28:19 WARN  [http-client] Connection to inventory-service timed out after 5000ms
10:28:20 INFO  [gc] GC pause: 1102ms (heap: 3.8GB/4GB, allocated objects: 50.3M)
10:28:22 WARN  [http-client] Connection to inventory-service timed out after 5000ms
10:28:25 INFO  [gc] GC pause: 1247ms (heap: 3.8GB/4GB, allocated objects: 51.0M)
10:28:28 WARN  [cache] Product cache size: 2,847,291 entries (expected max: 500,000)
10:28:31 WARN  [http-client] 3 consecutive failures to inventory-service, circuit breaker NOT configured
10:28:33 INFO  [gc] GC pause: 1389ms (heap: 3.9GB/4GB, allocated objects: 52.1M)
10:28:38 WARN  [http-client] Connection to inventory-service timed out after 5000ms
10:28:41 INFO  [gc] GC pause: 1502ms (heap: 3.9GB/4GB, allocated objects: 53.2M)
```

**From the Envoy sidecar** (failing pod):
```
10:28:20 DEBUG [envoy.upstream] health_check: host=checkout-7b9f4-xk2np:8080, result=OK, latency=3ms
10:28:30 DEBUG [envoy.upstream] health_check: host=checkout-7b9f4-xk2np:8080, result=OK, latency=2ms
10:28:40 DEBUG [envoy.upstream] health_check: host=checkout-7b9f4-xk2np:8080, result=OK, latency=847ms
10:28:50 DEBUG [envoy.upstream] health_check: host=checkout-7b9f4-xk2np:8080, result=OK, latency=3ms
```

The health check passes even at 10:28:40 (during a GC pause, but the check happened to land in a gap between pauses). Health check interval is 10 seconds --- it frequently catches the pod in a "good" moment.

## Why This Is Asked

This scenario tests whether a candidate can:

- **Look beyond aggregate metrics**: The aggregate view shows "5% error rate" --- but that is useless for diagnosis. Per-pod metrics reveal the root cause immediately.
- **Understand GC death spirals**: As heap fills, GC runs more frequently and for longer, consuming more CPU, creating more garbage from interrupted work, triggering more GC. This positive feedback loop is a classic failure mode in garbage-collected runtimes.
- **Reason about health check limitations**: The health check reports the pod as healthy, but the pod fails most real requests. Understanding why --- the temporal gap between health checks and the intermittent nature of GC pauses --- is critical.
- **Recognize that the "broken" dependency is actually fine**: The inventory service looks flaky from one angle, but it is only flaky when called from one specific caller. Correlation by caller, not just by callee, is essential.
- **Understand load balancing limitations**: Round-robin does not account for pod health. A sick pod receives the same traffic as a healthy pod, wasting 8.3% of total capacity.

## How to Approach

- **Break aggregate metrics into per-instance views** --- check if the error rate is uniformly distributed or concentrated on specific pods
- **Compare the failing instance to healthy instances** --- what is different about its CPU, memory, GC behavior?
- **Trace failures to their source** --- is the downstream dependency actually broken, or is the caller broken?
- **Check health check configuration** --- is the load balancer aware of the pod's degraded state?
- **Look for the root cause of resource exhaustion** --- why is memory growing? What is consuming the heap?
- **Consider the feedback loop** --- is the failure mode self-reinforcing?

## Investigation Path

### Step 1: Break Down by Pod

Aggregate metrics show 38% CPU and 61% memory --- everything looks normal. But switching to per-pod view immediately reveals the anomaly: one pod (`checkout-7b9f4-xk2np`) has 98% CPU, 94% memory, and a 62% error rate. The other 11 pods are healthy.

**What this tells you**: The problem is localized to a single pod. This rules out systemic issues (bad deployment, downstream outage, traffic spike) and points to something specific to this pod's state.

### Step 2: Analyze the Failing Pod's Resource Profile

The failing pod's heap usage is 3.6GB out of a 4GB limit (90% utilization). GC pauses are 850ms every 3 seconds --- the garbage collector is running almost continuously and taking nearly a second each time. In comparison, healthy pods have 1.8GB heap usage and 15ms GC pauses every 30 seconds.

**What this tells you**: The pod is in a GC death spiral. The GC is consuming 68% of CPU time, leaving only 32% for actual request processing. During each 850ms+ GC pause, the pod is completely frozen --- no goroutines can execute, no network I/O can complete, no responses can be sent.

### Step 3: Understand Why Requests Fail During GC Pauses

When the Go runtime enters a stop-the-world GC pause, all goroutines are suspended. Any in-flight HTTP requests to downstream services cannot read responses from the network socket. If a GC pause lasts 850ms-1.5s and the HTTP client has a 5-second timeout, the effective time available for the actual network call is reduced to 3.5-4.15 seconds. But the problem compounds: if a GC pause starts in the middle of an HTTP request, the TCP connection may be in a half-read state. The downstream service sends the response, but the pod cannot acknowledge it. After the pause, the client may find a stale or timed-out connection.

The inventory service is not slow --- it responds in 12ms from healthy pods. The timeouts occur because the calling pod is frozen during GC and cannot process the response.

### Step 4: Determine Why the Load Balancer Keeps Sending Traffic

Envoy's health check is configured with a 10-second interval, hitting `GET /health` on port 8080. The health endpoint returns 200 if the HTTP server can respond. The GC pause lasts 850ms-1.5s, and GC runs every ~3 seconds. This means the pod is "alive" for ~1.5-2.2 seconds out of every 3-second cycle. The 10-second health check often lands in the alive window, so the pod appears healthy.

Even when a health check lands during a GC pause (like at 10:28:40, which took 847ms), it still returns 200 because the pause ended before the health check timeout. The pod is "intermittently healthy" from the load balancer's perspective.

### Step 5: Identify the Memory Leak

The log line `[cache] Product cache size: 2,847,291 entries (expected max: 500,000)` is the smoking gun. The in-memory product cache has 2.8 million entries, nearly 6x the expected maximum of 500,000. The LRU eviction is not working correctly.

Examining the cache implementation (or logs from pod startup): the LRU cache uses a hash map with string keys. The eviction logic checks `len(cache) > maxSize` after each insert. However, product keys with certain patterns (e.g., keys containing URL-encoded characters like `product:%2F1234%2Fvariant`) hash differently but are logically equivalent, causing duplicate entries that bypass the deduplication check. Each entry is ~1.2KB (serialized product data), so 2.8 million entries consume approximately 3.4GB --- matching the observed heap usage.

### Step 6: Understand the Cascade Timeline

The memory leak is gradual. The pod started 12 days ago with 1.8GB heap usage. The leak rate is approximately 150MB/day (growing as more unique URL-encoded keys appear). At 10:00 AM Monday, heap usage crossed ~3.4GB, and GC pauses began exceeding 500ms. The positive feedback loop accelerated from there:

1. Heap fills up -> GC runs more frequently
2. Longer GC pauses -> goroutines pile up (4,218 vs. baseline 200)
3. Piled-up goroutines allocate more memory when they resume -> heap fills faster
4. More garbage to collect -> longer GC pauses

This is a classic **GC death spiral**: the system that is supposed to free memory (GC) is itself consuming the resources needed to function.

### Step 7: Calculate the Blast Radius

The failing pod handles 8.3% of traffic (1/12 round-robin). Its error rate is 62% and climbing. Overall impact: 8.3% x 62% = ~5.1% error rate at 10:45 AM. As the failing pod approaches 100% error rate, the ceiling is 8.3% of all traffic --- matching the observed trajectory toward ~13% (some requests from healthy pods also fail due to connection pool contention from retries hitting the sick pod).

## Root Cause

<details>
<summary>Click to reveal after attempting</summary>

A single pod (`checkout-7b9f4-xk2np`) has a **memory leak** caused by a bug in the in-memory LRU product cache. The cache is configured with a maximum of 500,000 entries, but product keys containing URL-encoded characters (e.g., `product:%2F1234%2Fvariant`) bypass the deduplication logic in the eviction path. The cache treats `product:/1234/variant` and `product:%2F1234%2Fvariant` as different keys (they hash differently), so both are stored. Over 12 days of operation, the cache has grown to 2,847,291 entries consuming approximately 3.4GB of heap memory.

With heap usage at 3.6GB of a 4GB limit, the Go runtime's garbage collector enters a **death spiral**:
- GC runs every ~3 seconds with stop-the-world pauses of 850ms-1.5s
- During each pause, all goroutines are frozen --- no HTTP requests can be processed or completed
- Outgoing HTTP calls to the inventory service time out because the pod cannot read the response during GC pauses
- Timed-out requests retry, consuming more resources and creating more garbage
- Goroutines pile up (4,218 vs. baseline 200), each holding stack memory and references that increase GC work
- GC pauses grow longer, causing more timeouts, creating more retries --- a positive feedback loop

The load balancer continues sending traffic to the sick pod because:
1. Envoy health checks (10-second interval) frequently catch the pod between GC pauses, when it can respond to `GET /health` in 2-3ms
2. No outlier detection is configured --- Envoy does not track the pod's actual request success rate
3. Round-robin load balancing distributes traffic uniformly regardless of pod health

The result: 8.3% of all checkout traffic is routed to a pod that fails 62% (and growing) of requests, producing an overall 5-8% error rate that climbs over time as the GC death spiral worsens. Without intervention, the pod will eventually be OOM-killed by the Kubernetes kubelet when memory exceeds the 4GB limit.

</details>

## Mitigation and Fix

<details>
<summary>Click to reveal after attempting</summary>

**Immediate mitigation**:
- **Kill the failing pod**: `kubectl delete pod checkout-7b9f4-xk2np`. Kubernetes will restart it with a fresh heap and empty cache. The error rate will drop to baseline within seconds. This is the correct first response --- do not spend time debugging the pod while it is actively failing 62% of requests.
- **Verify recovery**: After the replacement pod is running, confirm the overall checkout success rate returns to 99.97%.
- **Check other pods**: Run `kubectl top pods` and check cache size metrics on all remaining pods. If any other pod shows elevated heap usage, preemptively restart it.

**Permanent fix**:
- **Fix the cache deduplication bug**: Normalize cache keys by URL-decoding before hashing. `product:%2F1234%2Fvariant` and `product:/1234/variant` must resolve to the same cache key. Add unit tests with URL-encoded key variants.
- **Add a hard cache size limit**: The current implementation checks `len(cache) > maxSize`, but this check is bypassed when duplicate keys are present. Add a secondary check based on estimated memory usage: if `estimatedMemory > maxMemoryBytes`, evict aggressively regardless of entry count.
- **Configure Envoy outlier detection**: Add outlier detection to the Envoy configuration:
  ```yaml
  outlier_detection:
    consecutive_5xx: 5
    interval: 10s
    base_ejection_time: 30s
    max_ejection_percent: 33
    enforcing_consecutive_5xx: 100
    success_rate_minimum_hosts: 3
    success_rate_request_volume: 100
    success_rate_stdev_factor: 1900
  ```
  This ejects pods that return 5+ consecutive 5xx errors, routing traffic to healthy pods automatically.
- **Add a pod-level memory limit with a safety margin**: Set the Go runtime's `GOMEMLIMIT` environment variable to 3.5GB (below the 4GB container limit) so that GC becomes more aggressive before the container is OOM-killed. This gives the GC a chance to recover instead of spiraling.

**Monitoring improvement**:
- **Per-pod error rate alert**: Alert when any single pod's error rate exceeds 5% for more than 2 minutes. The aggregate 99.97% success rate masked the single-pod failure for at least 15 minutes.
- **Per-pod GC pause duration alert**: Alert when any pod's GC pause exceeds 200ms. The baseline is 15ms; 200ms indicates the early stages of heap pressure.
- **Cache size metric and alert**: Export the cache entry count as a Prometheus metric. Alert when any pod's cache size exceeds 110% of the configured maximum (550,000 entries for a 500,000 max).
- **Heap usage trend alert**: Alert when any pod's heap usage exceeds 80% of its limit for more than 5 minutes. This catches the leak before GC pauses become critical.
- **Goroutine count alert**: Alert when goroutine count exceeds 2x baseline (400 goroutines for a 200 baseline). Goroutine pileup is an early indicator of I/O blocking.

</details>

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Per-pod metrics are essential --- aggregate metrics mask single-instance failures**: The aggregate dashboard showed 38% CPU, 61% memory, and a 5% error rate. This looks like a minor, distributed issue. The per-pod view immediately reveals that one pod is at 98% CPU, 94% memory, and 62% error rate while the other 11 are perfectly healthy. Any monitoring system that only shows aggregates is fundamentally incomplete for microservices architectures. You need per-instance dashboards as a standard part of your observability stack.

2. **GC death spirals are a positive feedback loop with a predictable trajectory**: As heap usage approaches the limit, GC runs more frequently and for longer. Longer pauses cause goroutines to pile up, holding references that create more garbage. More garbage requires more GC work. The trajectory is: gradual heap growth (days/weeks) -> increasing GC pauses (hours) -> timeout cascade (minutes) -> total failure or OOM kill. The key intervention point is the "increasing GC pauses" phase, which is why GC pause duration should be a first-class alert.

3. **Health checks that only test the endpoint miss intermittent failures**: A pod in a GC death spiral passes health checks between pauses but fails most actual requests. The health check tests "can the HTTP server respond to a simple GET?" --- not "is this pod successfully processing real traffic?" The solution is not better health checks (though those help), but **outlier detection** based on actual request success rates. Envoy's outlier detection can automatically eject pods with high error rates, removing the sick pod from the load balancer pool without human intervention.

4. **The "broken" dependency is often not broken at all --- check correlation by caller**: From the aggregate trace view, it appears that the inventory service is unreliable --- it times out on ~5% of calls. But segmenting by calling pod reveals that the inventory service responds in 12ms from all 11 healthy pods and times out only from the sick pod. The problem is the caller, not the callee. Always check: "Is this dependency slow for everyone, or just for one caller?" This is the difference between a downstream outage and a local problem.

5. **Round-robin load balancing has no concept of pod health**: A sick pod receives the same traffic share as a healthy pod. In this case, 8.3% of all checkout traffic is routed to a pod that fails 62% of requests. Least-connections balancing would partially help (the sick pod accumulates connections due to slow responses), but the real fix is outlier ejection: automatically removing pods that exceed an error rate threshold. This is a standard Envoy/Istio feature that is often not configured because it is not in the default template.

6. **Memory leaks manifest slowly, then catastrophically**: The cache grew by ~150MB/day for 12 days before causing problems. For the first 11 days, everything appeared healthy. On day 12, heap usage crossed the threshold where GC pauses became disruptive, and the failure mode accelerated from "barely noticeable" to "62% error rate" within 30 minutes. This slow-then-fast pattern is why trend-based alerting (heap usage growing linearly, projected to hit limit in N hours) is more valuable than threshold-based alerting (heap usage > 90%) for memory issues. By the time you breach the threshold, the death spiral has already begun.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/01_operating_systems/02_memory/memory|Memory Management]] (heap allocation, garbage collection mechanics), [[../../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] (goroutine scheduling, stop-the-world pauses), [[../../../part_1_foundations/01_operating_systems/01_processes/processes|Processes]] (resource limits, OOM killing)
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] (round-robin limitations, health checking, outlier detection), [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] (LRU eviction, cache sizing, memory bounds), [[../../../part_3_building_blocks/07_building_blocks/10_service_mesh|Service Mesh]] (Envoy outlier detection, circuit breaking)
- **Observability**: [[../../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Monitoring and Metrics]] (per-instance vs. aggregate metrics), [[../../../part_2_modern_systems/06_observability_operations/02_distributed_tracing/distributed_tracing|Distributed Tracing]] (correlating failures by caller), [[../../../part_2_modern_systems/06_observability_operations/04_production_debugging/production_debugging|Production Debugging]]
- **Related deep-dives**: [[latency_spike|The Latency Spike]] (similar cascading pattern from a single bottleneck), [[slow_query|The Slow Query]] (connection exhaustion as a cascade mechanism)
- **Design exercises**: [[../../08_high_level_design/10_distributed_task_queue|Distributed Task Queue]] (worker health management, dead worker detection), [[../../08_high_level_design/17_payment_processing|Payment Processing]] (checkout failure handling, idempotency under retries)
