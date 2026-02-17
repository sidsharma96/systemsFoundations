# Your System Is Broken: Kafka Consumer Lag

## The Scenario

You are the on-call engineer for a mid-size e-commerce platform. Your order processing pipeline reads from a Kafka topic `orders.created` (12 partitions, replication factor 3). The consumer group `order-processor` processes each order in a synchronous pipeline: validates inventory against the warehouse service, charges the customer via the payment service, and sends a confirmation email through a third-party SMTP relay. Each step must succeed before the next begins, and the offset is committed only after the email is sent.

At 9:15 AM on a regular Tuesday morning, your PagerDuty fires: "Consumer group `order-processor` lag exceeding threshold (>500K messages)." You pull up the dashboards. Production rate looks normal. But consumption has cratered, and the lag counter is climbing fast. Customers are placing orders but not receiving confirmations. Support tickets are already coming in.

## The Monitoring Data

### Grafana Dashboard

**Consumer Group Overview (last 1 hour)**

| Metric | Value | Baseline |
|---|---|---|
| Total consumer lag | 2.4M messages at 09:15, growing ~50K/min | < 5K |
| Topic production rate | 8,500 msg/sec | 8,000-9,000 msg/sec (normal Tuesday) |
| Consumer group consumption rate | 3,200 msg/sec | 9,000 msg/sec |
| Consumer group member count | 12 consumers | 12 (one per partition) |
| Last rebalance | 3 days ago | - |

**Per-Partition Lag Breakdown (09:15 AM)**

| Partition | Lag | Processing p50 | Processing p99 |
|---|---|---|---|
| 0 | 48,231 | 45ms | 118ms |
| 1 | 52,109 | 44ms | 122ms |
| 2 | 49,877 | 46ms | 115ms |
| 3 | 51,443 | 43ms | 119ms |
| 4 | 47,998 | 47ms | 121ms |
| 5 | 50,612 | 44ms | 116ms |
| 6 | 53,001 | 45ms | 120ms |
| 7 | 48,744 | 46ms | 117ms |
| 8 | 51,228 | 44ms | 123ms |
| 9 | 49,556 | 45ms | 118ms |
| 10 | 50,891 | 43ms | 114ms |
| **11** | **1,852,310** | **2,400ms** | **8,100ms** |

**External Service Latency (from consumer pods)**

| Service | Partitions 0-10 p50 | Partition 11 p50 | Baseline |
|---|---|---|---|
| Inventory service | 12ms | 12ms | 10-15ms |
| Payment service | 15ms | 14ms | 12-18ms |
| Email service (smtp-relay.provider.com) | 18ms | 2,300ms | 15-25ms |

### Datadog Traces

**Trace from partition 11 consumer (09:15:03 AM)**

```
order-processor [partition=11] ─── 2,391ms total
├── validate_inventory ─── 12ms
│   └── HTTP GET warehouse-svc:8080/inventory/check ─── 11ms (200 OK)
├── charge_payment ─── 15ms
│   └── HTTP POST payment-svc:8080/charge ─── 14ms (200 OK)
└── send_confirmation_email ─── 2,350ms
    ├── dns_resolve smtp-relay.provider.com ─── 2,102ms  ◄── ANOMALY
    ├── tcp_connect 198.51.100.42:587 ─── 8ms
    ├── tls_handshake ─── 31ms
    └── smtp_send ─── 12ms
```

**Trace from partition 3 consumer (same time, for comparison)**

```
order-processor [partition=3] ─── 47ms total
├── validate_inventory ─── 12ms
├── charge_payment ─── 16ms
└── send_confirmation_email ─── 18ms
    ├── dns_resolve smtp-relay.provider.com ─── 2ms
    ├── tcp_connect 198.51.100.42:587 ─── 6ms
    ├── tls_handshake ─── 4ms
    └── smtp_send ─── 5ms
```

### Log Snippets

```
09:14:52.331 INFO  [consumer-11] Processing order ORD-8829471 from partition 11 offset 44829103
09:14:52.343 INFO  [consumer-11] Inventory validated for ORD-8829471 (12ms)
09:14:52.357 INFO  [consumer-11] Payment charged for ORD-8829471: $127.49 (14ms)
09:14:54.704 WARN  [consumer-11] Email service slow: smtp-relay.provider.com resolve took 2102ms, total send 2347ms
09:14:54.719 INFO  [consumer-11] Order ORD-8829471 processed successfully (2391ms)
09:15:01.002 INFO  [consumer-11] Processing order ORD-8829472 from partition 11 offset 44829104
09:15:01.013 INFO  [consumer-11] Inventory validated for ORD-8829472 (11ms)
09:15:01.029 INFO  [consumer-11] Payment charged for ORD-8829472: $43.21 (16ms)
09:15:03.227 WARN  [consumer-11] Email service slow: smtp-relay.provider.com resolve took 2098ms, total send 2198ms
09:15:03.241 INFO  [consumer-11] Order ORD-8829472 processed successfully (2239ms)
09:15:10.118 INFO  [consumer-11] Processing order ORD-8829473 from partition 11 offset 44829105
09:18:44.891 WARN  [consumer-11] Consumer heartbeat delayed: last heartbeat 32s ago (session.timeout.ms=45000)
09:18:44.892 WARN  [consumer-11] Risk of rebalance if heartbeat exceeds 45s threshold
09:19:12.004 INFO  [consumer-03] Processing order ORD-7741002 from partition 3 offset 44831847
09:19:12.049 INFO  [consumer-03] Order ORD-7741002 processed successfully (47ms)
```

**Consumer JVM Metrics (partition 11 consumer pod)**

| Metric | Value | Baseline |
|---|---|---|
| JVM heap used | 380 MB | 350 MB |
| GC pause time | 12ms | 10ms |
| Thread count | 48 | 48 |
| Open file descriptors | 112 | 110 |
| Network TX/RX | Normal | Normal |

No resource exhaustion on the consumer pod itself. CPU, memory, GC, and threads are all within normal ranges. The consumer is not overloaded -- it is simply waiting.

**Kubernetes events (from `kubectl get events`)**

```
09:02:11 Normal  Scheduled  pod/coredns-7d89d9b4c8-k2x7p  Successfully assigned kube-system/coredns on node-18
09:02:14 Warning BackOff    pod/coredns-7d89d9b4c8-k2x7p  Back-off restarting failed container (node-18)
09:03:22 Warning BackOff    pod/coredns-7d89d9b4c8-k2x7p  Back-off restarting failed container (node-18)
09:05:41 Warning BackOff    pod/coredns-7d89d9b4c8-k2x7p  Back-off restarting failed container (node-18)
09:08:14 Warning BackOff    pod/coredns-7d89d9b4c8-k2x7p  Back-off restarting failed container (node-18)
```

**DNS resolution test from consumer pods (manual verification)**

```
# From consumer-11 pod (node-18):
$ dig smtp-relay.provider.com +stats | grep "Query time"
;; Query time: 2103 msec

# From consumer-03 pod (node-07):
$ dig smtp-relay.provider.com +stats | grep "Query time"
;; Query time: 3 msec

# From consumer-11 pod, resolving a different hostname:
$ dig warehouse-svc.default.svc.cluster.local +stats | grep "Query time"
;; Query time: 2098 msec
```

All DNS queries from node-18 are slow -- not just the SMTP relay. The internal service names also take 2+ seconds. The reason inventory and payment calls are still fast for partition 11 is that those services use HTTP connection pooling with keep-alive -- the DNS lookup only happens on the first connection, which was established before the CoreDNS failure began.

## Why This Is Asked

This scenario tests several dimensions of staff-level systems thinking:

- **Systematic diagnosis under pressure**: Can you isolate a single partition from aggregate metrics, or do you panic at "2.4M lag" and start scaling consumers?
- **Cross-layer reasoning**: The root cause spans Kafka (partition assignment), Kubernetes (pod scheduling), and DNS infrastructure (CoreDNS). Most engineers stop at "the email service is slow" without going deeper.
- **Understanding of Kafka's parallelism model**: Knowing that consumer count = partition count and that one slow consumer blocks exactly one partition, not the whole group.
- **Architectural critique**: Recognizing that a synchronous email send on the critical order path is an anti-pattern, regardless of the DNS issue.

## How to Approach

- **Start with the aggregate, then decompose**: Total lag is growing, but is it all partitions or a subset? Per-partition lag is the first question.
- **Classify the bottleneck**: Is the consumer slow (processing time), or is the topic overwhelmed (production rate spike)? Check both.
- **Compare the slow consumer to healthy ones**: Same code, same config, different behavior means the difference is environmental (the pod, the node, the network).
- **Trace the slow path end-to-end**: Which step in the processing pipeline is slow? Don't assume; look at the trace breakdown.
- **Go below the application layer**: If the application-level call is slow but the remote service is healthy, the issue is in the network path between them (DNS, routing, TLS, connection pooling).
- **Assess blast radius and urgency**: Is this getting worse? Could it trigger a rebalance? What happens to orders if the consumer is kicked from the group?

## Investigation Path

### Step 1: Quantify the Problem

Consumer lag is 2.4M and growing at ~50K messages/minute. At this rate, the backlog will hit 5M within an hour. But the production rate (8,500 msg/sec) is normal. The consumption rate dropped from 9,000 to 3,200 msg/sec -- a 65% drop. Something is making consumers slower, not producers faster.

**Key question**: Are all consumers slow, or just some?

### Step 2: Decompose by Partition

The per-partition lag breakdown reveals the answer immediately: partitions 0-10 have moderate lag (~50K each, slowly recovering), but partition 11 holds 1.85M messages of lag -- 77% of the total. One partition is the bottleneck.

**Hypothesis**: The consumer assigned to partition 11 is processing messages much more slowly than the others.

**Confirmation**: Processing time on partition 11 is p50=2,400ms vs p50=45ms on all other partitions. That is a 53x slowdown.

### Step 3: Identify the Slow Step

Looking at the Datadog trace for partition 11's consumer, the processing pipeline breaks down as:
- Inventory validation: 12ms (normal)
- Payment charge: 15ms (normal)
- Email send: 2,350ms (the bottleneck)

The email step is consuming 98% of the total processing time on partition 11.

**Hypothesis**: The email service or SMTP relay is having an outage.

**But wait**: On partitions 0-10, the same email service responds in 18ms. If the service were globally degraded, all consumers would be slow. Only partition 11 is affected. This rules out a global email service issue.

### Step 4: Investigate the Email Call from Partition 11's Pod

The detailed trace shows the email call breakdown:
- DNS resolve `smtp-relay.provider.com`: 2,102ms
- TCP connect: 8ms
- TLS handshake: 31ms
- SMTP send: 12ms

DNS resolution is taking 2.1 seconds. Once DNS resolves and the connection is established, the actual email send is fast (12ms). The SMTP relay is fine. The problem is getting to it.

**Revised hypothesis**: The pod running consumer-11 has a DNS resolution problem.

### Step 5: Confirm DNS Is Pod-Specific

Run `dig smtp-relay.provider.com` from consumer-11's pod: response time is 2,100ms. Run the same command from any other consumer pod: response time is 3ms. The DNS issue is isolated to this one pod.

In Kubernetes, pods resolve DNS through CoreDNS pods running as a DaemonSet (one per node) or as a Deployment. The consumer-11 pod is scheduled on `node-18`. Check CoreDNS on that node.

### Step 6: Check CoreDNS on node-18

The Kubernetes events show the CoreDNS pod on `node-18` is in `CrashLoopBackOff`. It has been crash-looping since at least 09:02 AM. When the local CoreDNS pod is unavailable, DNS queries fall through to the node's upstream resolver (typically configured in `/etc/resolv.conf` on the node). This upstream resolver has a 2-second timeout on its first attempt before falling back to a secondary, adding 2+ seconds to every DNS resolution.

**Root cause confirmed**: CoreDNS on node-18 is unhealthy. Consumer-11's pod runs on node-18. Every email send requires DNS resolution of `smtp-relay.provider.com`, and each resolution takes 2+ seconds because it falls back to a slow upstream resolver after the local CoreDNS times out.

### Step 7: Assess Cascading Risk

The consumer heartbeat log shows the last heartbeat was 32 seconds ago, with a `session.timeout.ms` of 45 seconds. If a single message takes more than 45 seconds to process (unlikely at 2.4s/message, but possible if DNS degrades further or if multiple retries stack up), the consumer will be evicted from the group. This triggers a **consumer group rebalance**, which temporarily stops ALL 12 consumers while partition reassignment occurs. The lag growth would accelerate from 50K/min to the full production rate of 510K/min during the rebalance window.

Additionally, `max.poll.interval.ms` (default 5 minutes) is another eviction trigger. If the slow processing causes the consumer to exceed this interval between `poll()` calls, eviction and rebalance follow.

### Back-of-Envelope Math

This is worth doing during the incident to validate your diagnosis:

- **Baseline throughput per consumer**: 1 message / 45ms = ~22 messages/sec
- **Partition 11 throughput**: 1 message / 2,400ms = ~0.42 messages/sec
- **Throughput deficit on partition 11**: 22 - 0.42 = ~21.6 messages/sec
- **Expected lag growth on partition 11**: Production rate per partition is ~8,500/12 = ~708 messages/sec. Consumption rate is 0.42 messages/sec. Net lag growth = 708 - 0.42 = ~707 messages/sec = ~42,400 messages/min.
- **Observed lag growth**: ~50K/min total, of which ~42K/min is partition 11. The numbers match.
- **Time to 10M lag (if unchecked)**: (10M - 2.4M) / 42,400 per min = ~179 minutes = ~3 hours.
- **Time to heartbeat eviction (worst case)**: If a single message's DNS resolution times out at the full 5s timeout (rather than the current 2.1s), and `session.timeout.ms=45s`, the consumer could process ~9 messages before missing a heartbeat cycle. Not imminent but dangerously close if DNS degrades further.

These calculations confirm the diagnosis and help you communicate severity and urgency to the incident response team.

## Root Cause

<details>
<summary>Click to reveal after attempting</summary>

The consumer assigned to partition 11 runs on a Kubernetes pod scheduled on `node-18`. The CoreDNS pod on that node is in `CrashLoopBackOff`, causing DNS queries from all pods on that node to fall back to the upstream resolver configured in the node's `/etc/resolv.conf`. This upstream resolver has a 2-second timeout on its first nameserver entry before trying the next, adding 2+ seconds to every DNS resolution.

Every order processed by consumer-11 requires resolving `smtp-relay.provider.com` to send the confirmation email. This DNS lookup takes 2,100ms instead of the normal 2-3ms (served from CoreDNS cache on healthy nodes). Since the order processing pipeline is synchronous -- inventory check, then payment, then email send, then offset commit -- the 2.1-second DNS penalty applies to every single message.

At 2.4 seconds per message, the consumer can process roughly 0.4 messages/second instead of the baseline ~22 messages/second (at 45ms/message). The consumption shortfall is approximately 750 messages/second on that single partition, which matches the observed lag growth rate on partition 11.

The other 11 consumers are unaffected because their pods run on nodes with healthy CoreDNS instances. They show slightly elevated lag (~50K each) likely due to a small traffic spike earlier in the morning but are otherwise healthy and recovering.

</details>

## Mitigation and Fix

<details>
<summary>Click to reveal after attempting</summary>

**Immediate mitigation (minutes)**:
1. **Restart the CoreDNS pod on node-18**: `kubectl delete pod coredns-7d89d9b4c8-k2x7p -n kube-system`. If it keeps crash-looping, cordon node-18 and let the consumer pod reschedule to a healthy node: `kubectl cordon node-18` followed by `kubectl delete pod order-processor-partition-11-pod`.
2. **If lag is critical and orders are time-sensitive**: Temporarily increase `max.poll.records` on healthy consumers to burn through the backlog faster once the root cause is resolved. But do NOT add more consumers -- Kafka limits consumer parallelism per group to the number of partitions (12), and all 12 slots are already filled.

**Permanent fix (days)**:
1. **Decouple email from the order processing critical path**: After inventory validation and payment charge succeed, publish a message to a separate `order.notifications` topic. A separate consumer group processes emails asynchronously. If the email send fails or is slow, the order is still successfully processed. Retry logic on the email consumer handles transient failures without blocking order throughput.
2. **Add DNS resolution timeout to the email client**: Configure the HTTP/SMTP client with a DNS resolution timeout of 500ms. If DNS takes longer, fail fast and retry with exponential backoff rather than blocking for 2+ seconds.
3. **Cache DNS results at the application level**: Use a local DNS cache (e.g., `nscd` or a sidecar like `dnsmasq`) to reduce dependence on CoreDNS for repeated lookups of the same hostname.

**Monitoring improvements**:
- Alert on per-partition consumer lag, not just aggregate lag. Threshold: any single partition with lag > 100K.
- Alert on CoreDNS pod restarts and CrashLoopBackOff events cluster-wide.
- Add DNS resolution time as a metric on all service calls and alert when p50 exceeds 100ms.
- Monitor consumer heartbeat timing and alert when any consumer's heartbeat gap exceeds 50% of `session.timeout.ms`.
- Track per-partition processing time p99 and alert on divergence from the group median.

</details>

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Per-partition lag is essential -- aggregate consumer lag hides the real story**: Total lag of 2.4M looks like a systemic crisis, but decomposing by partition immediately reveals that one partition holds 77% of the lag. Aggregate metrics are for dashboards; per-partition metrics are for debugging. Always decompose before acting.

2. **Kafka's partition model is both isolation and blast radius**: One slow consumer blocks exactly one partition while others continue unimpeded. This is a feature -- the failure is contained. But it also means that one bad partition can accumulate unbounded lag while the system appears "mostly healthy." The risk is that the slow consumer eventually triggers a rebalance, which briefly stops ALL consumers and spreads the damage.

3. **DNS failures are invisible at the application layer**: The Datadog trace shows "email service call took 2,350ms," and the natural conclusion is "the email service is slow." But the email service is fine -- it responds in 12ms. The 2,100ms is DNS resolution, which happens before the TCP connection is even established. Always instrument DNS resolution time separately from service call time. Most APM tools bury DNS in the "connect" phase.

4. **The consumer heartbeat is a ticking time bomb**: At 2.4 seconds per message with `session.timeout.ms=45s`, the consumer sends heartbeats between polls. But if processing time grows further (DNS timeout increases, retries stack up), the consumer could miss its heartbeat deadline and be evicted. This triggers a full group rebalance that stops all 12 consumers for 10-30 seconds. In the worst case, the rebalance itself is slow (reassigning 12 partitions), and the lag growth rate temporarily equals the full production rate: 8,500 msg/sec = 510K messages per minute.

5. **Adding more consumers will not fix this**: Kafka's maximum parallelism for a consumer group is the partition count. With 12 partitions and 12 consumers, every consumer is already assigned one partition. Adding a 13th consumer does nothing -- it will sit idle. The only way to increase parallelism is to increase the partition count, which is a heavy operation with ordering implications. The correct fix is to solve the root cause (DNS) and decouple the architecture (async email).

6. **Non-essential operations must not block the critical path**: Sending a confirmation email is important but not essential to order correctness. If the email fails, the order should still be recorded, inventory reserved, and payment charged. The current architecture -- synchronous email send with offset commit gated on email success -- means a slow SMTP relay (or in this case, slow DNS to the SMTP relay) directly reduces order processing throughput. The architectural fix is to separate the "order committed" event from the "notification sent" event using a second topic or an async outbox pattern.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]], [[../../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]], [[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]], [[../../../part_1_foundations/02_networking/01_fundamentals/fundamentals|Network Fundamentals (DNS)]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]], [[../../../part_3_building_blocks/07_building_blocks/10_service_mesh|Service Mesh (DNS/Service Discovery)]]
- **Related deep-dives**: [[../01_what_happens_when/kafka_produce|What Happens When: Kafka Produce]], [[../02_why_did_they_choose/kafka_append_log|Why Did They Choose: Kafka's Append-Only Log]], [[memory_leak|Your System Is Broken: Memory Leak]]
- **Design exercises**: [[../../08_high_level_design/17_payment_processing|Payment Processing]], [[../../08_high_level_design/10_distributed_task_queue|Distributed Task Queue]], [[../../08_high_level_design/05_notification_system|Notification System]]
