# Monitoring & Metrics

## What Is It?

Monitoring is the practice of collecting, aggregating, and acting on numerical measurements of a system's behavior over time. Metrics are the numbers themselves: request rates, error counts, latency percentiles, CPU utilization, disk IOPS, queue depths, cache hit ratios. Together, they answer the most fundamental question in production engineering: **"Is my system healthy right now, and will it still be healthy in five minutes?"**

Every design interview arrives at monitoring. "How would you know if this system is degraded?" "Walk me through your alerting strategy." "Your p99 latency just doubled — what do you look at first?" These are not optional questions. They separate engineers who have operated real systems from those who have only designed them on whiteboards. If you cannot explain how you would detect, diagnose, and respond to a production anomaly, your design is incomplete.

Monitoring sits at the intersection of databases, distributed systems, and operational practice. The system that stores your metrics is itself a database — a time-series database whose storage engine uses the same LSM-tree and compaction techniques you studied in [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]]. The system that collects your metrics runs as a distributed system with its own consistency, availability, and partition tolerance trade-offs. And the system that alerts on your metrics is only as good as the operational philosophy behind it: alert on symptoms (not causes), define SLOs (not arbitrary thresholds), and respect error budgets (not every anomaly deserves a page).

This module gives you the vocabulary and mental models to reason about monitoring in any system. RED (Rate, Errors, Duration) for services. USE (Utilization, Saturation, Errors) for resources. Percentiles for latency. Burn rate alerts for SLOs. These are the frameworks that experienced engineers apply instinctively.

---

## How It Works

### The Three Pillars of Observability

Observability is the ability to understand a system's internal state from its external outputs. The three pillars are complementary — each answers a different question.

```
┌─────────────────────────────────────────────────────────────────┐
│                   THE THREE PILLARS                              │
│                                                                  │
│  ┌──────────────┐  ┌──────────────────┐  ┌────────────────────┐ │
│  │   METRICS     │  │     LOGS          │  │     TRACES         │ │
│  │               │  │                   │  │                    │ │
│  │  "What is     │  │  "What happened?" │  │  "Where did the   │ │
│  │   happening?" │  │                   │  │   time go?"        │ │
│  │               │  │  Discrete events  │  │                    │ │
│  │  Aggregated   │  │  with structured  │  │  Request-scoped    │ │
│  │  numerical    │  │  or unstructured  │  │  causally-linked   │ │
│  │  time-series  │  │  context          │  │  spans across      │ │
│  │               │  │                   │  │  services          │ │
│  │  Examples:    │  │  Examples:        │  │                    │ │
│  │  - req/sec    │  │  - Error stack    │  │  Examples:         │ │
│  │  - p99 lat    │  │    traces         │  │  - Trace waterfall │ │
│  │  - CPU util   │  │  - Audit logs     │  │  - Span durations  │ │
│  │  - Queue      │  │  - Access logs    │  │  - Cross-service   │ │
│  │    depth      │  │  - Debug output   │  │    dependencies    │ │
│  │               │  │                   │  │                    │ │
│  │  Storage:     │  │  Storage:         │  │  Storage:          │ │
│  │  TSDB         │  │  Elasticsearch    │  │  Jaeger, Tempo,    │ │
│  │  (Prometheus, │  │  Loki, Splunk,    │  │  Zipkin, Datadog   │ │
│  │   InfluxDB)   │  │  Datadog Logs     │  │  APM               │ │
│  └──────────────┘  └──────────────────┘  └────────────────────┘ │
│                                                                  │
│  Metrics tell you THAT something is wrong.                       │
│  Logs tell you WHAT went wrong.                                  │
│  Traces tell you WHERE (across services) it went wrong.          │
└─────────────────────────────────────────────────────────────────┘
```

**Key insight**: Metrics are cheap to store and fast to query (numerical aggregations), but lose detail. Logs have full detail but are expensive to store and slow to query at scale. Traces bridge the gap for request-level debugging but require instrumentation and sampling. A mature observability stack uses all three, connected by correlation IDs (a trace ID appears in logs and is derivable from metric labels).

### RED Method (for Services)

The RED method, coined by Tom Wilkie (Grafana), gives you three numbers to monitor for every microservice:

```
RED Method — Monitor Every Service With Three Numbers:

┌─────────────────────────────────────────────────────────┐
│                                                          │
│  R — Rate        How many requests per second?           │
│                  ─────────────────────────────            │
│                  http_requests_total (counter)            │
│                  rate(http_requests_total[5m])            │
│                                                          │
│  E — Errors      What fraction of requests fail?         │
│                  ─────────────────────────────            │
│                  http_errors_total (counter)              │
│                  rate(http_errors_total[5m]) /            │
│                  rate(http_requests_total[5m])            │
│                                                          │
│  D — Duration    How long do requests take?              │
│                  ─────────────────────────────            │
│                  http_request_duration_seconds            │
│                  (histogram — gives p50, p95, p99)        │
│                                                          │
└─────────────────────────────────────────────────────────┘

Usage: Apply RED to every service boundary in your design.

  API Gateway    →  R: 50K req/s    E: 0.1%    D: p99 = 200ms
  Auth Service   →  R: 10K req/s    E: 0.01%   D: p99 = 50ms
  User Service   →  R: 30K req/s    E: 0.5%    D: p99 = 100ms
  DB (queries)   →  R: 100K qps     E: 0.001%  D: p99 = 15ms
```

RED works because services are request-driven. If you know the rate, error fraction, and duration distribution, you know whether the service is healthy. If rate drops, either traffic decreased or upstream services stopped calling you. If errors spike, something is failing. If duration increases, something is slow.

### USE Method (for Resources)

The USE method, created by Brendan Gregg (Netflix), gives you three numbers for every hardware resource:

```
USE Method — Monitor Every Resource With Three Numbers:

┌─────────────────────────────────────────────────────────┐
│                                                          │
│  U — Utilization   What fraction of capacity is used?    │
│                    ─────────────────────────────          │
│                    CPU: 72% utilized                      │
│                    Disk: 85% capacity                     │
│                    Network: 40% bandwidth                 │
│                                                          │
│  S — Saturation    How much work is queued/waiting?      │
│                    ─────────────────────────────          │
│                    CPU: run queue length = 8              │
│                    Disk: I/O queue depth = 32             │
│                    Network: TCP retransmits = 150/sec     │
│                                                          │
│  E — Errors        How many error events occurred?       │
│                    ─────────────────────────────          │
│                    Disk: I/O errors = 3                   │
│                    Network: packet drops = 12/sec         │
│                    Memory: OOM kills = 1                  │
│                                                          │
└─────────────────────────────────────────────────────────┘

Apply to every resource in your system:

  Resource        Utilization     Saturation        Errors
  ─────────────   ────────────    ───────────────   ──────────
  CPU             % busy          run queue len     -
  Memory          % used          swap usage        OOM kills
  Disk I/O        % busy          I/O queue depth   I/O errors
  Disk space      % capacity      -                 FS errors
  Network         bandwidth %     TCP retransmits   drops, CRC
  GPU             SM occupancy    pending kernels   ECC errors
  Conn pool       % in use        pending waiters   timeouts
```

**The difference**: RED monitors the work (requests). USE monitors the resources (CPU, memory, disk, network). A healthy system has low USE numbers (resources not saturated) and stable RED numbers (services responding normally). When RED degrades, USE tells you which resource is the bottleneck.

**Interview tip**: When asked "How would you monitor this system?", start with RED for each service and USE for each resource. This alone covers 80% of what an interviewer wants to hear.

### Metric Types

Prometheus defines four metric types. Understanding them is essential for writing correct queries.

```
Four Prometheus Metric Types:

1. COUNTER — monotonically increasing
   ──────────────────────────────────
   Examples: http_requests_total, errors_total, bytes_sent
   Operations: rate(), increase()
   NEVER: Read the raw value (it resets on restart)

   Value
   ▲
   │            ┌── restart (counter resets to 0)
   │           │
   │      ╱╱╱╱╱│
   │    ╱╱     │╱╱╱╱╱╱
   │  ╱╱       │     ╱╱
   │╱╱         │   ╱╱
   └───────────┼──────────► Time
               │
   rate() handles resets automatically.

2. GAUGE — can go up or down
   ──────────────────────────
   Examples: temperature, queue_depth, active_connections, memory_usage
   Operations: Direct value, max_over_time(), min_over_time()

   Value
   ▲
   │    ╱╲      ╱╲
   │   ╱  ╲    ╱  ╲  ╱╲
   │  ╱    ╲  ╱    ╲╱  ╲
   │ ╱      ╲╱          ╲
   │╱                    ╲
   └───────────────────────► Time

3. HISTOGRAM — counts observations in configurable buckets
   ─────────────────────────────────────────────────────────
   Examples: http_request_duration_seconds
   Stores: cumulative bucket counts + sum + count
   Operations: histogram_quantile()

   Buckets for request duration:
   ┌─────┬─────┬─────┬─────┬─────┬─────┐
   │≤10ms│≤25ms│≤50ms│≤100m│≤250m│≤500m│ ≤1s  │ +Inf
   │ 120 │ 450 │ 890 │ 970 │ 995 │ 999 │ 1000 │ 1000
   └─────┴─────┴─────┴─────┴─────┴─────┘
   (cumulative — each bucket includes all smaller buckets)

4. SUMMARY — calculates streaming quantiles client-side
   ─────────────────────────────────────────────────────
   Examples: rpc_duration_seconds{quantile="0.99"}
   Pre-computed quantiles — cannot be aggregated across instances!
   (This is why histograms are preferred for most use cases.)
```

### Percentiles: Why p50/p95/p99 Matter More Than Averages

Averages hide the experience of your worst-affected users. A service with average latency of 50ms might have a p99 of 2 seconds — meaning 1 in 100 requests waits 40x longer.

```
Why Averages Lie — A Real Example:

Service A: Average latency = 100ms

  Request Latency Distribution:
  ▲ Count
  │
  │ ████
  │ ████████
  │ ████████████
  │ ████████████████
  │ ████████████████████                                   ██
  └──────────────────────────────────────────────────────────► ms
   0   25   50   75  100  125  150  200  500  1000  5000

  p50  =   45ms   ← Half of users experience this
  p95  =  180ms   ← 1 in 20 users experience this
  p99  =  950ms   ← 1 in 100 users experience this
  p99.9 = 4800ms  ← 1 in 1000 users experience this
  avg  =  100ms   ← Nobody actually experiences this

  At 10K requests/second:
  - 100 requests per second hit the p99 (950ms)
  - 10 requests per second hit the p99.9 (4800ms)
  - Those users have the most items in their cart (heavy queries),
    are your most valuable customers, and are most likely to churn.
```

**How percentiles are calculated in practice**:

```
Three Approaches to Percentile Calculation:

1. HISTOGRAM BUCKETS (Prometheus)
   ────────────────────────────────
   Pre-define buckets: [10ms, 25ms, 50ms, 100ms, 250ms, 500ms, 1s]
   Count observations falling into each bucket.
   Compute percentile via interpolation between bucket boundaries.

   Pros: Aggregatable (can sum bucket counts across instances)
   Cons: Accuracy depends on bucket boundaries — bad buckets = bad percentiles
   Used by: Prometheus, OpenTelemetry

2. T-DIGEST (streaming quantile sketch)
   ────────────────────────────────────────
   Maintains a set of "centroids" (mean + count) that compress the
   distribution, keeping more precision at the tails (p1, p99).

   ┌────┬──────────┬──────────────────────┬──────────┬────┐
   │tiny│  small   │        large          │  small   │tiny│
   │    │ centroids│      centroids        │centroids │    │
   └────┴──────────┴──────────────────────┴──────────┴────┘
    p1                    p50                          p99
    ← High precision at tails, lower in middle →

   Pros: Accurate tails, mergeable across nodes, fixed memory
   Cons: More complex than histograms
   Used by: Elasticsearch, Datadog, Druid

3. HDR HISTOGRAM (High Dynamic Range)
   ──────────────────────────────────────
   Fixed-memory histogram with logarithmic bucket spacing.
   Records values from 1 to max with configurable significant digits.
   Provides exact counts (no interpolation) within the configured
   precision.

   Pros: Exact answers, fixed memory, no bucket configuration needed
   Cons: Higher memory per histogram, not natively in Prometheus
   Used by: Java ecosystem (Coda Hale metrics), internal systems
```

**CRITICAL: You cannot average percentiles across services.** This is a common interview question and a common production mistake.

```
Why You Cannot Average Percentiles:

Service A (high traffic):  10,000 req/s, p99 = 100ms
Service B (low traffic):      100 req/s, p99 = 500ms

Naive average of p99: (100 + 500) / 2 = 300ms   ← WRONG

Reality: 10,100 total requests.
  - 10,000 from A, 100 of those (1%) exceed 100ms
  - 100 from B, 1 of those (1%) exceeds 500ms
  - The true combined p99 is somewhere near 100ms
    (because 99% of traffic is from Service A)

  The "average" of 300ms doesn't represent ANY user's experience.

How to aggregate percentiles correctly:
  1. Merge histograms (sum bucket counts), then compute percentile
  2. Merge t-digests, then compute percentile
  3. Store raw observations and compute globally (expensive)

This is why Prometheus histograms store bucket counts (aggregatable)
rather than pre-computed percentiles (not aggregatable).
```

### Alerting Philosophy

The difference between a well-monitored system and a nightmare on-call rotation is not the number of alerts — it is the philosophy behind them.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Alerting Anti-Pattern: Alert on Causes"
        CPU["CPU > 90%<br/>ALERT!"]
        DISK["Disk > 80%<br/>ALERT!"]
        MEM["Memory > 85%<br/>ALERT!"]
        GC["GC pause > 200ms<br/>ALERT!"]
    end

    subgraph "Alerting Best Practice: Alert on Symptoms"
        SLO["Error budget burn rate<br/>exceeds threshold"]
        ERR["Error rate > SLO<br/>for 5 minutes"]
        LAT["p99 latency > SLO<br/>for 10 minutes"]
    end

    CPU -.->|"noisy, often<br/>not actionable"| IGNORE["Alert Fatigue<br/>On-call ignores pages"]
    SLO -->|"actionable,<br/>user-impacting"| ACT["Investigate &<br/>Mitigate"]

    style CPU fill:#bf616a,color:#eceff4
    style DISK fill:#bf616a,color:#eceff4
    style MEM fill:#bf616a,color:#eceff4
    style GC fill:#bf616a,color:#eceff4
    style SLO fill:#a3be8c,color:#2e3440
    style ERR fill:#a3be8c,color:#2e3440
    style LAT fill:#a3be8c,color:#2e3440
    style IGNORE fill:#bf616a,color:#eceff4
    style ACT fill:#a3be8c,color:#2e3440
```

**Three principles from Google's SRE book (Chapter 6)**:

1. **Alert on symptoms, not causes.** "Error rate > 1%" is a symptom. "CPU > 90%" is a cause. The symptom matters because it directly measures user impact. The cause might or might not affect users (CPU can run at 95% with no user-visible impact if all requests complete within SLO).

2. **Every alert must be actionable.** If an engineer receives a page and the correct response is "do nothing and wait for it to resolve," that alert should not exist. Non-actionable alerts erode trust in the alerting system — the next real alert gets ignored.

3. **Alert fatigue kills.** If an on-call engineer receives more than a few pages per shift, they will start ignoring pages. The correct number of pages per on-call shift is close to zero. Most anomalies should be handled by automation or deferred to business hours.

**SLO-Based Alerting and Burn Rate**:

```
SLO-Based Alerting With Error Budget Burn Rate:

SLO: 99.9% availability over a 30-day window
Error Budget: 0.1% of requests can fail = 43.2 minutes of downtime

  Error Budget Remaining Over 30-Day Window:
  ▲ Budget
  │ ████████████████████████████████████████████  100%
  │ ████████████████████████████████████
  │ ████████████████████████████                   Normal
  │ ████████████████████                           consumption
  │ ████████████████
  │ ████████████                                   ← Day 15
  │ ████████
  │ ██████
  │ █████
  │ ████
  │ ██                                             ← Day 28
  │ █
  └────────────────────────────────────────────► Days
   0         5         10        15        20        30

  Burn Rate = (actual error rate) / (SLO-allowed error rate)

  Burn Rate = 1.0  → Consuming budget at exactly the expected rate
  Burn Rate = 2.0  → Budget will be exhausted in 15 days (half window)
  Burn Rate = 10.0 → Budget will be exhausted in 3 days
  Burn Rate = 100  → Budget will be exhausted in 7.2 hours

  Multi-Window Burn Rate Alerts (Google SRE Workbook):
  ┌──────────────┬─────────────┬───────────────────────────┐
  │ Burn Rate    │ Long Window │ Short Window   │ Severity │
  ├──────────────┼─────────────┼───────────────┼──────────┤
  │ 14.4x        │ 1 hour      │ 5 minutes     │ PAGE     │
  │ 6x           │ 6 hours     │ 30 minutes    │ PAGE     │
  │ 3x           │ 1 day       │ 2 hours       │ TICKET   │
  │ 1x           │ 3 days      │ 6 hours       │ TICKET   │
  └──────────────┴─────────────┴───────────────┴──────────┘

  The long window catches sustained problems.
  The short window ensures the problem is still happening
  (prevents alerting on a spike that already resolved).
```

**Why multi-window?** A 1-hour spike that consumes 10% of the monthly error budget should page immediately — but only if it is still ongoing. The short window confirms the issue persists. A burst that lasted 30 seconds and resolved should generate a ticket, not a 3 AM page.

### Prometheus and Grafana Architecture

Prometheus is the de facto open-source monitoring system. Understanding its architecture is essential for design interviews.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Targets (Instrumented Services)"
        SVC1["Service A<br/>/metrics endpoint"]
        SVC2["Service B<br/>/metrics endpoint"]
        SVC3["Service C<br/>/metrics endpoint"]
        NODE["Node Exporter<br/>CPU, memory, disk"]
    end

    subgraph "Service Discovery"
        SD["Kubernetes API<br/>Consul / EC2 API<br/>DNS / File SD"]
    end

    subgraph "Prometheus Server"
        SCRAPE["Scraper<br/>(pulls every 15-60s)"]
        TSDB_P["TSDB Storage<br/>(local disk)"]
        RULES["Recording Rules<br/>+ Alert Rules"]
        QUERY["PromQL Engine"]
    end

    subgraph "Alerting"
        AM["Alertmanager<br/>Dedup, group,<br/>silence, route"]
        PD["PagerDuty"]
        SLACK["Slack"]
        EMAIL["Email"]
    end

    subgraph "Visualization"
        GRAFANA["Grafana<br/>Dashboards"]
    end

    SD -->|"discover targets"| SCRAPE
    SCRAPE -->|"HTTP GET /metrics"| SVC1
    SCRAPE -->|"HTTP GET /metrics"| SVC2
    SCRAPE -->|"HTTP GET /metrics"| SVC3
    SCRAPE -->|"HTTP GET /metrics"| NODE
    SCRAPE -->|"store samples"| TSDB_P
    TSDB_P --> QUERY
    RULES -->|"evaluate"| QUERY
    RULES -->|"fire alerts"| AM
    AM --> PD
    AM --> SLACK
    AM --> EMAIL
    GRAFANA -->|"PromQL queries"| QUERY

    style SCRAPE fill:#88c0d0,color:#2e3440
    style TSDB_P fill:#a3be8c,color:#2e3440
    style QUERY fill:#ebcb8b,color:#2e3440
    style AM fill:#d08770,color:#2e3440
```

**Prometheus pull model**: Prometheus **scrapes** metrics from targets by sending HTTP GET requests to `/metrics` endpoints at regular intervals (typically every 15-60 seconds). This is fundamentally different from a push model (StatsD, Datadog Agent) where services push metrics to a collector.

```
Pull vs Push Model:

PULL (Prometheus):
  Prometheus ──GET /metrics──> Service A  (every 15s)
  Prometheus ──GET /metrics──> Service B  (every 15s)
  Prometheus ──GET /metrics──> Service C  (every 15s)

  Advantages:
  - Prometheus controls scrape rate (no stampede)
  - If a target is down, Prometheus detects it (scrape fails)
  - Easy to add targets via service discovery
  - Targets expose current state — no stateful metric client needed

  Disadvantages:
  - Doesn't work across firewalls/NAT without Pushgateway
  - Short-lived jobs may disappear between scrapes
  - Scrape interval limits time resolution (usually 15s)

PUSH (StatsD / Datadog Agent):
  Service A ──metrics──> Collector/Agent
  Service B ──metrics──> Collector/Agent
  Service C ──metrics──> Collector/Agent

  Advantages:
  - Works across network boundaries
  - Better for short-lived batch jobs
  - Higher time resolution (can push every event)

  Disadvantages:
  - If the collector is down, metrics are lost
  - Services must know where to push
  - Risk of overwhelming the collector under high load
```

**PromQL examples** (every backend engineer should know these):

```
Common PromQL Queries:

# Request rate over 5 minutes
rate(http_requests_total[5m])

# Error rate as a fraction
rate(http_requests_total{status=~"5.."}[5m])
  / rate(http_requests_total[5m])

# p99 latency from a histogram
histogram_quantile(0.99,
  rate(http_request_duration_seconds_bucket[5m]))

# CPU utilization by instance
1 - rate(node_cpu_seconds_total{mode="idle"}[5m])

# Memory usage percentage
(node_memory_MemTotal_bytes - node_memory_MemAvailable_bytes)
  / node_memory_MemTotal_bytes * 100

# Top 5 services by error rate
topk(5,
  rate(http_requests_total{status=~"5.."}[5m])
    / rate(http_requests_total[5m]))

# SLO burn rate (actual error rate / allowed error rate)
(
  rate(http_requests_total{status=~"5.."}[1h])
  / rate(http_requests_total[1h])
) / 0.001   # If SLO = 99.9% → allowed error rate = 0.001
```

### Time-Series Database Architecture

**This is the critical connection to [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]].** Monitoring systems ARE time-series databases. Every metric sample — `{metric_name, labels, timestamp, value}` — is a point in a time-series. Prometheus, InfluxDB, VictoriaMetrics, and Datadog all must solve the same storage engine problem: how to ingest millions of time-series data points per second, store them efficiently, and query them over arbitrary time ranges.

The answer, overwhelmingly, is **LSM-tree-inspired storage**. The append-mostly write pattern of time-series data (you are always writing "now") is a natural fit for LSM trees, which convert random writes to sequential writes.

```
Prometheus TSDB Storage Architecture:

Write Path (LSM-tree-inspired):

  Metric sample arrives: cpu_usage{instance="web-1"} 0.72 @ t=1705000000

  1. Write to WAL (append-only, durability)
  2. Write to in-memory "Head" block (analogous to LSM memtable)

  ┌──────────────────────────────────────────────────────────┐
  │  HEAD BLOCK (in memory, current 2-hour window)           │
  │                                                          │
  │  Series 1: cpu_usage{instance="web-1"}                   │
  │    timestamps: [t0, t0+15s, t0+30s, t0+45s, ...]        │
  │    values:     [0.72, 0.68, 0.74, 0.71, ...]             │
  │                                                          │
  │  Series 2: http_requests_total{method="GET"}             │
  │    timestamps: [t0, t0+15s, t0+30s, ...]                 │
  │    values:     [15420, 15445, 15478, ...]                 │
  │                                                          │
  │  (Gorilla-style compression: delta-of-delta for          │
  │   timestamps, XOR for float values)                      │
  └──────────────────────────────────────────────────────────┘
              │
              │ Every 2 hours: "cut" the Head block
              │ (analogous to LSM memtable flush)
              v
  ┌──────────────────────────────────────────────────────────┐
  │  PERSISTENT BLOCK (on disk, immutable)                   │
  │                                                          │
  │  Block 001 (12:00 - 14:00)                               │
  │  ├── chunks/                                             │
  │  │   ├── 000001  (compressed time-series chunks)         │
  │  │   └── 000002                                          │
  │  ├── index    (inverted index: label → series IDs)       │
  │  ├── meta.json (time range, series count, stats)         │
  │  └── tombstones (deleted series markers)                 │
  │                                                          │
  │  Block 002 (14:00 - 16:00)                               │
  │  Block 003 (16:00 - 18:00)                               │
  └──────────────────────────────────────────────────────────┘
              │
              │ Compaction: merge adjacent blocks
              │ (analogous to LSM compaction)
              v
  ┌──────────────────────────────────────────────────────────┐
  │  COMPACTED BLOCK (on disk, larger time range)            │
  │                                                          │
  │  Block 010 (12:00 - 18:00, 6-hour range)                │
  │  Merged from blocks 001 + 002 + 003                     │
  │  Drops deleted series, deduplicates                      │
  └──────────────────────────────────────────────────────────┘
```

**InfluxDB's TSM (Time-Structured Merge tree)** is a custom variant of the LSM tree optimized for time-series:

```
InfluxDB TSM Architecture:

                    ┌───────────────────┐
  Write ──────────> │ WAL               │
                    │ (append-only log)  │
                    └───────┬───────────┘
                            │
                    ┌───────v───────────┐
                    │ In-Memory Cache    │
                    │ (sorted by series  │
                    │  + timestamp)      │
                    └───────┬───────────┘
                            │ snapshot + flush
                    ┌───────v───────────┐
                    │ TSM Files          │
                    │ (sorted, immutable │
                    │  columnar blocks)  │
                    │                    │
                    │ Each TSM file:     │
                    │ ┌────────────────┐ │
                    │ │ Series Block 1 │ │  ← All points for one series,
                    │ │ Series Block 2 │ │    compressed together
                    │ │ ...            │ │
                    │ ├────────────────┤ │
                    │ │ Index Block    │ │  ← Series key → offset
                    │ ├────────────────┤ │
                    │ │ Footer         │ │
                    │ └────────────────┘ │
                    └───────┬───────────┘
                            │ compaction
                    ┌───────v───────────┐
                    │ Larger TSM Files   │
                    │ (merged, sorted)   │
                    └───────────────────┘

  Key difference from Prometheus:
  - InfluxDB is column-oriented within each series
  - Timestamps and values stored in separate compressed columns
  - Uses Snappy compression for timestamps, various codecs for values
```

**The connection to Module 03 is direct**: Prometheus's storage engine is an LSM tree with a WAL, in-memory buffer (Head block), flush to immutable on-disk blocks, and compaction — exactly the same architecture as RocksDB/LevelDB, adapted for time-series data. InfluxDB's TSM tree is similarly an LSM variant. Understanding [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03's LSM-tree section]] gives you the foundation to reason about any TSDB's storage internals.

**Time-series compression (Gorilla codec)**:

```
Gorilla Compression (Facebook, 2015):

Timestamps — Delta-of-Delta encoding:
  Raw:    [1705000000, 1705000015, 1705000030, 1705000045]
  Deltas: [15, 15, 15]
  Delta-of-deltas: [0, 0, 0]
  → Store the first timestamp, then encode delta-of-deltas
  → Regular scrape intervals compress to nearly zero bits per point

Values — XOR encoding:
  Consecutive float64 values from the same metric tend to be similar.
  XOR of consecutive values has many leading/trailing zeros.
  Encode only the significant bits.

  0.72 XOR 0.68 = small number of differing bits
  → Store only the position and length of differing bits

  Result: ~1.37 bytes per data point (vs 16 bytes uncompressed)
  → 12x compression ratio for typical metrics data
```

### Cardinality: The Silent Killer of Monitoring Systems

**Cardinality** is the number of unique time-series in your monitoring system. Each unique combination of metric name and label values creates a new time-series.

```
Cardinality Explosion Example:

  Metric: http_request_duration_seconds

  Labels:
    method:   [GET, POST, PUT, DELETE]           = 4
    endpoint: [/api/users, /api/orders, ...]     = 200
    status:   [200, 201, 400, 404, 500]          = 5
    instance: [web-01, web-02, ..., web-50]      = 50

  Histogram buckets: 10

  Total series = 4 × 200 × 5 × 50 × 10 = 2,000,000 series
                                            from ONE metric!

  Now add:
    user_id as a label?  × 10,000,000 users = ♾️ explosion
    request_id?          × infinity          = system dies

  ┌────────────────────────────────────────────────────────┐
  │  RULE: Never use unbounded values as metric labels.    │
  │                                                        │
  │  Good labels: method, status_code, service, region     │
  │  Bad labels:  user_id, request_id, email, IP address   │
  │                                                        │
  │  For high-cardinality exploration (user_id-level),     │
  │  use traces or events (Honeycomb), not metrics.        │
  └────────────────────────────────────────────────────────┘
```

---

## Production Reality

### Netflix Atlas

Netflix's **Atlas** is a dimensional time-series telemetry system — a custom TSDB built in-house that handles **2+ billion time-series** across Netflix's microservice fleet.

Atlas uses a **dimensional data model**: every metric has typed key-value tags (dimensions), and queries filter and aggregate across these dimensions. This is conceptually similar to Prometheus labels, but Atlas was designed from the start for the cardinality and scale that Prometheus struggles with.

```
Atlas Dimensional Model:

  Sample:
    name:        server.requestCount
    tags:
      nf.app:    api-gateway
      nf.cluster: api-gateway-v042
      nf.region:  us-east-1
      status:     200
      method:     GET
    timestamp:   1705000000
    value:       42

  Query (Atlas Stack Language — a postfix stack-based DSL):
    name,server.requestCount,:eq,
    status,5,:re,:and,           # status starts with "5" (5xx)
    nf.app,:has,                  # must have nf.app tag
    :sum,                         # aggregate across all matching
    (,nf.app,),:by               # group by application

  Why not PromQL? Atlas predates Prometheus by several years.
  Netflix needed a query language that could operate on billions
  of series with sub-second latency — PromQL was designed for
  a single-server system.
```

**Why Netflix built Atlas instead of using Prometheus**:

| Concern | Prometheus | Atlas |
|---------|-----------|-------|
| Scale | Single server, millions of series | Distributed, billions of series |
| Storage | Local disk (hours to weeks) | In-memory (real-time) + rolled up to long-term (S3/Cassandra) |
| Cardinality | Struggles above ~10M active series | Designed for high cardinality from the start |
| Query | PromQL (pull-based, scrape-interval resolution) | Stack Language (streaming, sub-second) |
| Architecture | Monolithic server | Distributed: ingest nodes, storage nodes, query nodes |
| Clustering | None native (needs Thanos/Mimir) | Native horizontal scaling |

**Atlas architecture**: Atlas uses **in-memory storage** for the most recent data (last few hours) — all queries for "right now" dashboards hit memory, never disk. Older data is **rolled up** (downsampled from per-second to per-minute to per-hour resolution) and written to long-term storage (historically Cassandra, now object storage). This two-tier architecture means Netflix pays the cost of high-resolution storage only for recent data, while keeping years of rolled-up data for capacity planning.

**Key lesson**: Prometheus is an excellent tool for small-to-medium deployments (thousands of services, millions of series). Netflix's scale — tens of thousands of microservice instances, billions of unique time-series — requires purpose-built infrastructure. The trade-off is operational complexity: Netflix employs a dedicated team to build and maintain Atlas. Most companies should start with Prometheus.

### Netflix Kayenta: Automated Canary Analysis

Netflix's **Kayenta** is an automated canary analysis platform that statistically compares canary vs baseline metrics to determine whether a new deployment is safe. It eliminates human judgment from canary decisions.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Spinnaker Deployment Pipeline"
        DEPLOY["Deploy Canary<br/>(5% traffic)"]
        BASELINE["Baseline<br/>(existing version<br/>same traffic %)"]
    end

    subgraph "Kayenta Analysis"
        COLLECT["Collect Metrics<br/>for both groups<br/>(Atlas / Prometheus)"]
        COMPARE["Statistical<br/>Comparison<br/>(Mann-Whitney U)"]
        SCORE["Canary Score<br/>0-100"]
    end

    subgraph "Decision"
        PASS["Score > 95<br/>→ PROMOTE"]
        MARGINAL["Score 75-95<br/>→ EXTEND"]
        FAIL["Score < 75<br/>→ ROLLBACK"]
    end

    DEPLOY -->|"metrics"| COLLECT
    BASELINE -->|"metrics"| COLLECT
    COLLECT --> COMPARE
    COMPARE --> SCORE
    SCORE --> PASS
    SCORE --> MARGINAL
    SCORE --> FAIL

    style PASS fill:#a3be8c,color:#2e3440
    style MARGINAL fill:#ebcb8b,color:#2e3440
    style FAIL fill:#bf616a,color:#eceff4
```

**How Kayenta works**:

1. **Deploy canary and baseline side-by-side.** The canary runs the new code. The baseline runs the old code on equivalent infrastructure (same instance type, same region). This isolates the variable: the only difference is the code version.

2. **Collect key metrics from both groups.** Kayenta pulls time-series data from Atlas (or Prometheus, Datadog, etc.) for predefined metric sets: latency percentiles, error rates, CPU usage, memory usage, custom business metrics.

3. **Statistically compare each metric.** Kayenta uses the **Mann-Whitney U test** (a non-parametric statistical test) to determine whether the canary's metric distribution is significantly different from the baseline's. Non-parametric tests are essential because metric distributions are rarely normal — latency has a long tail.

4. **Score the canary.** Each metric comparison gets a pass/marginal/fail classification. The overall canary score (0-100) is a weighted aggregate. A score above 95 means the canary is statistically indistinguishable from baseline. Below 75 triggers automatic rollback.

**Why this matters**: Human engineers are terrible at eyeballing dashboards during canary deployments. "Does this latency graph look worse?" is subjective, inconsistent, and doesn't scale. Kayenta makes the decision objective, consistent, and automated. It directly connects to [[../03_operational_patterns/operational_patterns|03. Operational Patterns]] where deployment strategies are covered in depth.

### Datadog, New Relic, and Honeycomb: Commercial Observability

The three dominant commercial observability platforms represent fundamentally different philosophies:

```
Commercial Observability Platform Comparison:

┌──────────────┬─────────────────┬─────────────────┬─────────────────┐
│              │ Datadog          │ New Relic        │ Honeycomb       │
├──────────────┼─────────────────┼─────────────────┼─────────────────┤
│ Philosophy   │ Metrics-first   │ Full-stack APM   │ Events-first    │
│              │ + traces + logs │ integrated       │ High-cardinality│
│              │                 │                  │ exploration     │
├──────────────┼─────────────────┼─────────────────┼─────────────────┤
│ Collection   │ Agent-based     │ Agent-based      │ SDK / OTel      │
│              │ (dd-agent on    │ (APM agent in    │ (send structured│
│              │  every host)    │  each service)   │  events)        │
├──────────────┼─────────────────┼─────────────────┼─────────────────┤
│ Query Model  │ Tag-based       │ NRQL (SQL-like   │ BubbleUp        │
│              │ metric queries  │  query language)  │ (visual outlier │
│              │ + trace search  │                  │  detection)     │
├──────────────┼─────────────────┼─────────────────┼─────────────────┤
│ Strength     │ Infrastructure  │ One-stop-shop    │ Debugging novel │
│              │ monitoring,     │ for smaller      │ problems in     │
│              │ 700+ integ.     │ teams            │ production      │
├──────────────┼─────────────────┼─────────────────┼─────────────────┤
│ Weakness     │ Cost at scale   │ Alert noise      │ Not a metrics   │
│              │ (per-host       │ from broad       │ system — bad    │
│              │  pricing)       │ default alerts   │ for dashboards  │
├──────────────┼─────────────────┼─────────────────┼─────────────────┤
│ TSDB         │ Custom in-house │ NRDB (custom     │ Column store    │
│              │ TSDB (not open  │  telemetry DB)   │ (optimized for  │
│              │  source)        │                  │  high-cardinality│
│              │                 │                  │  ad-hoc queries) │
├──────────────┼─────────────────┼─────────────────┼─────────────────┤
│ Used By      │ Airbnb, Samsung │ GitHub, Toyota   │ Slack, Vanguard │
│              │ Peloton, Nvidia │ Domino's         │ HelloFresh      │
└──────────────┴─────────────────┴─────────────────┴─────────────────┘
```

**Honeycomb's argument against metrics** (Charity Majors, Honeycomb co-founder):

Charity Majors argues that traditional metrics (counters, gauges, histograms) are fundamentally insufficient for debugging modern distributed systems. The problem is **low cardinality**: metrics aggregate away the detail you need for debugging. When p99 latency spikes, metrics tell you "p99 is high" — but not *which users*, *which endpoints*, *which database shards*, or *which combination of features* caused it.

Honeycomb's approach: store **wide structured events** (each event has hundreds of fields — user ID, request ID, feature flags, database shard, cache hit/miss, queue depth, etc.) and use a column-oriented query engine to slice and dice at query time. This lets you ask "show me all requests where user_tier=premium AND cache_hit=false AND db_shard=7 AND p99 > 500ms" — a query impossible with pre-aggregated metrics.

**The trade-off**: Events/traces are 100-1000x more expensive to store than aggregated metrics. Most companies use metrics for dashboards and alerting (cheap, fast), and events/traces for debugging (expensive, detailed). Honeycomb's bet is that the debugging use case is valuable enough to justify the storage cost.

### Prometheus at Scale: Thanos, Cortex/Mimir, VictoriaMetrics

Prometheus is a single-server system. It stores data on local disk, has no native clustering, and cannot query across multiple Prometheus instances. For a team with a handful of services, this is fine. For organizations with thousands of services across multiple clusters and regions, it breaks down.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Cluster A (us-east-1)"
        PA["Prometheus A"]
        SIDE_A["Thanos Sidecar"]
        PA --- SIDE_A
    end

    subgraph "Cluster B (eu-west-1)"
        PB["Prometheus B"]
        SIDE_B["Thanos Sidecar"]
        PB --- SIDE_B
    end

    subgraph "Cluster C (ap-south-1)"
        PC["Prometheus C"]
        SIDE_C["Thanos Sidecar"]
        PC --- SIDE_C
    end

    subgraph "Thanos Global Layer"
        TQ["Thanos Query<br/>(global PromQL)"]
        TC["Thanos Compactor<br/>(downsampling)"]
        TS["Thanos Store<br/>(object store gateway)"]
    end

    S3["Object Store<br/>(S3 / GCS / MinIO)<br/>Long-term storage"]

    SIDE_A -->|"upload blocks"| S3
    SIDE_B -->|"upload blocks"| S3
    SIDE_C -->|"upload blocks"| S3

    TQ -->|"query recent"| SIDE_A
    TQ -->|"query recent"| SIDE_B
    TQ -->|"query recent"| SIDE_C
    TQ -->|"query historical"| TS
    TS --> S3
    TC --> S3

    GRAFANA_G["Grafana"] --> TQ

    style S3 fill:#a3be8c,color:#2e3440
    style TQ fill:#88c0d0,color:#2e3440
```

| Solution | Architecture | Trade-offs |
|----------|-------------|-----------|
| **Thanos** | Sidecar per Prometheus, global query layer, S3 for long-term | Simple to adopt (add sidecars to existing Prometheus). Query latency for historical data depends on S3 speed. No write-path scaling — each Prometheus still limited by single-server ingestion. |
| **Cortex/Mimir** (Grafana) | Horizontally scalable Prometheus-compatible TSDB. Services push metrics to a distributed ingestion layer. | Full write-path scaling. More complex to operate (many microservices: distributor, ingester, compactor, store-gateway, querier). Used by Grafana Cloud. |
| **VictoriaMetrics** | High-performance, single-binary or clustered Prometheus alternative. Accepts Prometheus remote-write. | Lower resource usage than Prometheus (better compression, less memory). Drop-in replacement. Growing adoption at companies like Adidas, Wix, CERN. |

**Interview relevance**: If asked to design a monitoring pipeline, start with single Prometheus. When the interviewer pushes on "what happens at 50 services across 3 regions?", pivot to Thanos for multi-cluster view, or Mimir for write-path scaling. This shows you understand the scale progression.

### Google's Borgmon and Monarch

Prometheus was directly inspired by **Borgmon**, Google's internal monitoring system from the 2000s. Borgmon pioneered the pull-based scraping model, label-based metrics, and algebraic query language that Prometheus adopted.

**Monarch** is Google's current production monitoring system, Borgmon's successor:

- Handles **trillions of time-series data points per second** internally
- Global deployment across all Google data centers
- In-memory storage for recent data, zoned storage for historical data
- Used to monitor every Google service: Search, YouTube, Gmail, Cloud Platform
- Custom columnar storage engine optimized for time-series queries
- Strict ingestion quotas per team to prevent cardinality explosions (a lesson learned the hard way)

The lineage is clear: **Borgmon (Google, 2003)** --> **Prometheus (ex-Googlers at SoundCloud, 2012)** --> **Thanos/Mimir (community, 2017+)**. Understanding this history helps you appreciate why Prometheus works the way it does — and where its single-server limitations come from (Borgmon ran in Google's Borg cluster manager; Prometheus inherited the model without Google's infrastructure).

### SLO Culture at Google and Spotify

Mature engineering organizations do not alert on arbitrary thresholds ("CPU > 90%"). They define **SLOs** (Service Level Objectives), measure **SLIs** (Service Level Indicators), and alert on **error budget** consumption.

```
SLI / SLO / SLA Hierarchy:

  SLI (Service Level Indicator)
  ─────────────────────────────
  A quantitative measurement of a specific aspect of service health.
  Examples:
    - Availability SLI: fraction of successful requests
    - Latency SLI: fraction of requests faster than threshold
    - Correctness SLI: fraction of requests returning correct data

  SLO (Service Level Objective)
  ─────────────────────────────
  A target value for an SLI over a time window.
  Examples:
    - "99.9% of requests succeed over a 30-day window"
    - "95% of requests complete in < 200ms over a 7-day window"
    - "99.99% of data mutations are correctly persisted"

  SLA (Service Level Agreement)
  ─────────────────────────────
  A business contract with consequences for missing the SLO.
  "If availability drops below 99.9%, customer gets service credits."
  SLAs are typically less ambitious than internal SLOs
  (you want to catch problems before they breach the SLA).

  Error Budget
  ────────────
  The amount of unreliability you can tolerate.
  SLO = 99.9% → Error budget = 0.1% = 43.2 minutes/month

  Error budget is NOT wasted budget. It is the budget for:
    - Deploying new features (some deployments cause brief errors)
    - Running chaos experiments
    - Performing maintenance (database migrations, infra upgrades)
    - Accepting known risks to move faster

  When error budget is exhausted:
    - Freeze deployments until the budget refreshes
    - Shift engineering effort from features to reliability
    - This creates a natural negotiation between SRE and product teams
```

**Spotify's SLO implementation**:

Spotify defines SLOs per "golden path" — the critical user journeys (play a song, search for an artist, browse a playlist). Each golden path has:
- An availability SLO (fraction of requests that succeed)
- A latency SLO (fraction of requests within target duration)
- An error budget tracked in real-time dashboards
- Automated burn-rate alerts (not threshold alerts)

When a golden path's error budget burns too fast, the responsible team pauses feature work and focuses on reliability. This is enforced culturally, not technically — but the metric-driven framing makes the conversation objective rather than political.

**Google's approach** (documented in the SRE book, Chapters 4-5):
- Every service must have defined SLOs before it is allowed to have an on-call rotation
- SLOs are reviewed quarterly and adjusted based on actual user impact
- Error budgets are published on internal dashboards visible to leadership
- Teams that consistently exhaust error budgets receive additional SRE support (not punishment)
- The 99.99% trap: going from 99.9% to 99.99% typically costs 10x in engineering effort but provides minimal user-visible improvement. Google explicitly asks "is the next nine worth it?"

---

## Complexity / Performance Summary

| System | Ingestion Rate | Active Series | Query Latency (simple) | Retention | Compression |
|--------|---------------|--------------|----------------------|-----------|-------------|
| **Prometheus** (single) | ~1M samples/s | ~10M series | 10-100ms | Days to weeks (local disk) | ~1.3 bytes/sample |
| **Thanos** (Prometheus + S3) | Per-Prometheus limits | Unbounded (multi-instance) | 100ms-seconds (S3 queries) | Years (object store) | Same as Prometheus + downsampling |
| **Mimir** (Grafana) | 10M+ samples/s (distributed) | 100M+ series | 50-200ms | Years (object store) | ~1.3 bytes/sample |
| **VictoriaMetrics** | 2M+ samples/s (single), scales with cluster | 50M+ series | 10-50ms | Months to years | ~0.7 bytes/sample (better than Prom) |
| **Netflix Atlas** | Billions of samples/s | 2B+ series | Sub-second | Hours (memory) + years (rolled up) | In-memory, uncompressed for speed |
| **InfluxDB** (OSS) | ~500K writes/s | Millions | 10-100ms | Configurable | TSM compression (~2 bytes/sample) |
| **Datadog** | Managed (unlimited) | Unlimited (pay per series) | 100ms-1s | 15 months | Proprietary |
| **Google Monarch** | Trillions/s | Trillions | Sub-second | Years | Custom columnar |

**Cardinality limits** (the practical constraint):

| System | Recommended Max Active Series | What Happens Beyond |
|--------|------------------------------|-------------------|
| Prometheus | ~5-10M per instance | OOM, slow queries, high memory |
| Thanos | Per-Prometheus limit, but query-time fan-out | Query timeouts on high-cardinality queries |
| Mimir | 100M+ (configurable per-tenant limits) | Ingestion rate limiting, 429 errors |
| VictoriaMetrics | 50M+ (single), more in cluster | Graceful degradation, slower queries |
| Datadog | Unlimited (but billing per custom metric) | Cost explosion ($5-8/metric/month at scale) |

**Rule of thumb**: If your monitoring bill exceeds your infrastructure bill, you have a cardinality problem. Audit labels, drop high-cardinality dimensions, and use recording rules to pre-aggregate expensive queries.

---

## Connections to Other Modules

- **[[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]]**: Time-series databases ARE storage engines. Prometheus uses an LSM-tree-inspired architecture (WAL + memtable flush + compaction). InfluxDB uses a TSM tree (Time-Structured Merge tree). Understanding B-tree vs LSM-tree trade-offs from Module 03 directly explains why TSDBs favor LSM: time-series writes are append-mostly, making sequential write optimization essential.

- **[[../../part_1_foundations/03_databases/02_indexing/indexing|Module 03 — Indexing]]**: Prometheus uses an inverted index (label name/value pairs mapped to series IDs) to find matching time-series — the same inverted index concept used by search engines and covered in Module 03's indexing section. Bloom filters on TSDB blocks are the same probabilistic data structure used in LSM-tree SSTables.

- **[[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Module 04 — Stream Processing]]**: Real-time metric aggregation is a stream processing problem. Kafka Streams or Flink can pre-aggregate metrics before they reach the TSDB, reducing cardinality and ingestion cost. Netflix Atlas integrates with a streaming pipeline for real-time rollups.

- **[[../../part_2_modern_systems/05_ai_ml_systems/ai_ml_systems|Module 05 — AI/ML Systems]]**: GPU monitoring (SM occupancy, memory bandwidth utilization, tensor core utilization) is critical for inference serving. Model monitoring (data drift, prediction quality) extends beyond infrastructure metrics into ML-specific observability. See [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|03. Inference Serving]] for inference latency metrics (TTFT, inter-token latency, throughput).

- **[[../02_distributed_tracing/distributed_tracing|06.02 — Distributed Tracing]]**: Traces complement metrics. Metrics tell you THAT something is slow; traces tell you WHERE the time went. Trace-derived metrics (RED metrics computed from spans) are an increasingly common pattern — OpenTelemetry supports generating metrics from trace data, giving you both views from a single instrumentation.

- **[[../03_operational_patterns/operational_patterns|06.03 — Operational Patterns]]**: Metrics drive deployment decisions. Canary analysis (Kayenta) compares canary vs baseline metrics. Circuit breakers trip based on error rate metrics. Load shedding activates based on saturation metrics. Every operational pattern depends on the monitoring layer.

- **[[../04_production_debugging/production_debugging|06.04 — Production Debugging]]**: Metrics are the first data source in any debugging workflow. The systematic framework (define problem --> gather data --> hypothesize --> test) begins with "what do the metrics show?" Dashboards with RED/USE metrics are the starting point for every production incident.

- **Building Blocks (Module 07)**: Service meshes (Istio, Linkerd) automatically generate RED metrics for every service-to-service call without application-level instrumentation. Rate limiters expose utilization and rejection metrics. Load balancers expose backend health metrics. Every building block has an observability dimension.

- **[[../../../part_5_estimation/11_estimation/estimation|Module 11 — Estimation]]**: Back-of-envelope reference numbers directly inform alert thresholds and SLO definitions. The availability math from Module 11 (99.9% = 43.2 min/month, 99.99% = 4.32 min/month) is the foundation for error budget calculation and burn rate alerting. Latency reference numbers (L1 cache: 1ns, SSD read: 100μs, network round-trip: 500μs, disk seek: 10ms) help you recognize anomalous values in dashboards — if your in-memory cache is returning in 10ms instead of microseconds, something is wrong. Throughput estimates help set capacity alerts before saturation occurs.

- **Design Exercises (Module 08)**: The [[../../part_4_design_practice/08_high_level_design/13_realtime_analytics.md|Real-Time Analytics Dashboard]] design exercise is fundamentally a "build a monitoring system" problem — it requires time-series ingestion, storage, querying, and visualization. The A/B Testing Platform exercise requires statistical comparison of metrics between control and experiment groups — the same Mann-Whitney U test that Kayenta uses for canary analysis.

---

## Deep-Dive Questions

### 1. "Your team has a dashboard showing 'average p99 latency across all services.' Why is this metric meaningless, and what would you display instead?"

**A strong answer touches on:**
- p99 is a quantile — you cannot average quantiles and get a meaningful number. An "average of p99s" is not any real percentile of the combined distribution.
- The combined p99 is dominated by the high-traffic services (a service handling 10K rps contributes 100x more to the real p99 than one handling 100 rps), but a naive average gives them equal weight.
- The correct approach: merge the underlying histograms (sum the bucket counts across all services), then compute the global p99 from the merged histogram. Prometheus histograms support this natively via `histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket[5m])) by (le))`.
- Alternatively, display p99 per-service as individual lines on the same graph — this preserves the per-service signal that the average destroys.
- Connect to the t-digest data structure: t-digests are mergeable, which is why Elasticsearch and Datadog use them for global percentile calculation.

### 2. "Your Prometheus instance is running out of memory and queries are timing out. Investigation shows you have 15 million active time-series. Walk through how you would diagnose and fix the cardinality explosion."

**A strong answer touches on:**
- **Diagnosis**: Use `prometheus_tsdb_head_series` metric to see total series. Use the TSDB status page (`/tsdb-status`) to see top label names/values by cardinality. The Prometheus API endpoint `/api/v1/label/__name__/values` lists all metric names — look for metrics with unusually many series.
- **Common culprits**: HTTP path labels with path parameters (e.g., `/users/12345` creates a new series for every user ID). Request ID or trace ID as labels. Pod name labels in Kubernetes (each pod restart creates new series).
- **Fixes**: Use `metric_relabel_configs` in Prometheus config to drop high-cardinality labels at scrape time. Use recording rules to pre-aggregate common queries (compute the rate once, store as a new low-cardinality metric). Drop unused metrics entirely via `metric_relabel_configs` with `action: drop`.
- **Structural fix**: Enforce label cardinality guidelines across teams. Instrumentation libraries should validate labels. Build dashboards showing per-team cardinality contribution.
- **Scaling fix**: If legitimate cardinality exceeds single Prometheus capacity, use Mimir/Cortex (horizontally scalable) or VictoriaMetrics (better memory efficiency per series).

### 3. "Design an alerting system for a payment processing service that avoids alert fatigue. The service has an SLO of 99.99% successful transactions over a 30-day window."

**A strong answer touches on:**
- 99.99% SLO = 0.01% error budget = 4.32 minutes of total errors per month. This is extremely tight — alert design must be precise.
- **Multi-window burn rate alerts**: Use Google's burn rate approach. A 14.4x burn rate sustained for 1 hour (with a 5-minute short window) pages immediately. A 3x burn rate over 1 day generates a ticket. This catches both acute outages and slow degradation.
- **Symptom-based**: Alert on "payment success rate < SLO" (the symptom), not "database latency > 100ms" (a potential cause). The database might be slow but payments still succeeding via fallback.
- **Tiered severity**: Page (wake someone up) only for user-impacting issues burning the error budget fast. Ticket for slow burns. Slack notification for informational anomalies.
- **Deduplication and grouping**: Alertmanager groups related alerts (all payment errors in us-east-1) into a single notification. Silencing during planned maintenance.
- **Runbook links**: Every alert includes a link to a runbook with diagnostic steps. The on-call engineer should not have to figure out what to do from scratch at 3 AM.
- Connect to [[../03_operational_patterns/operational_patterns|Operational Patterns]]: circuit breakers to payment providers auto-trip before the error budget is consumed. Automated rollback via Kayenta-style canary analysis prevents bad deployments from burning budget.

### 4. "Compare Netflix Atlas and Prometheus for a company running 5,000 microservice instances across 3 regions. When would you choose each?"

**A strong answer touches on:**
- **Prometheus** for most companies at this scale. 5,000 instances is well within Prometheus's capacity if you run one Prometheus per region (or per Kubernetes cluster) and federate with Thanos for global view. Prometheus is open-source, well-documented, has a massive ecosystem, and any engineer can operate it.
- **Atlas-style architecture** only makes sense if: (a) cardinality exceeds 100M+ active series, (b) you need sub-second query latency on real-time data, (c) you have a dedicated observability engineering team to build and maintain it. Netflix has ~50 engineers working on observability infrastructure. Most companies do not.
- The middle ground: **Grafana Mimir** gives you horizontally scalable Prometheus without building from scratch. It is essentially "Atlas architecture with Prometheus API compatibility."
- Atlas's in-memory storage for real-time queries is faster but far more expensive than Prometheus's disk-based TSDB. The cost trade-off favors Prometheus for all but the largest deployments.
- Atlas's dimensional model (typed key-value tags) vs Prometheus labels is a design philosophy difference, not a fundamental capability difference. Both support label-based querying.

### 5. "You are deploying a new version of a critical service. How would you use metrics to determine if the deployment is safe? Walk through the monitoring strategy from pre-deployment to full rollout."

**A strong answer touches on:**
- **Pre-deployment baseline**: Record current RED metrics (rate, error rate, p50/p95/p99 latency) and USE metrics (CPU, memory, connection pool) for the existing version. This is the baseline for comparison.
- **Canary deployment**: Route 1-5% of traffic to the new version. Run both canary and a baseline (same old version, same traffic percentage) side by side. Same infrastructure configuration to isolate the code change.
- **Automated canary analysis** (Kayenta pattern): For each key metric, compare canary vs baseline distributions using a statistical test (Mann-Whitney U). Set a canary score threshold (e.g., 95/100). If any critical metric (error rate, latency) shows statistically significant degradation, automatically roll back.
- **Gradual rollout**: If canary passes, increase traffic: 5% --> 25% --> 50% --> 100%. At each stage, monitor for regression. Some bugs only manifest at higher traffic (concurrency issues, resource contention, cache ratio changes).
- **Post-deployment soak**: After 100% rollout, monitor for 24-48 hours. Some issues (memory leaks, connection pool exhaustion, growing queue depth) only appear over time.
- **Dashboards**: Pre-build a deployment dashboard showing canary vs baseline for all RED/USE metrics. The on-call engineer should be able to see at a glance whether the deployment is safe.
- Connect to [[../03_operational_patterns/operational_patterns|Operational Patterns]] for deployment strategies and [[../04_production_debugging/production_debugging|Production Debugging]] for what to do when the canary fails.

### 6. "Why do time-series databases use LSM-tree-inspired storage engines instead of B-trees? What specific characteristics of time-series workloads drive this choice?"

**A strong answer touches on:**
- Time-series writes are **append-mostly**: you are always writing "now." Data is never updated in place — once a metric sample is recorded, it is immutable. This perfectly matches LSM trees, which buffer writes in memory and flush sorted runs to disk, converting random writes to sequential writes.
- **Write amplification trade-off**: LSM trees have higher write amplification (data moves through compaction levels), but the writes are sequential. B-trees have lower write amplification but require random I/O to update individual pages. For SSDs, the sequential vs random distinction is less dramatic, but the buffering advantage remains — LSM trees can saturate disk write bandwidth more efficiently.
- **Time-partitioning aligns with LSM compaction**: TSDB data naturally partitions by time (2-hour blocks in Prometheus, configurable chunks in InfluxDB). Old blocks are immutable and can be compacted (merged, downsampled) without affecting current writes. This is analogous to LSM-tree level compaction.
- **Compression**: Time-series data compresses exceptionally well within sorted blocks. Delta-of-delta encoding for timestamps (regular scrape intervals compress to near-zero), XOR encoding for float values (consecutive values are similar). LSM-tree SSTables, being sorted and immutable, are ideal for block compression. B-tree pages, being mutable and partially filled, compress less effectively.
- **Read pattern**: TSDB queries are overwhelmingly time-range scans ("show me CPU usage from 2 PM to 3 PM"), not point lookups. LSM trees with time-partitioned blocks efficiently answer range queries by scanning only the relevant time blocks.
- Connect to [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]] for the general LSM-tree architecture and the amplification trade-off framework.

### 7. "Honeycomb's Charity Majors argues that metrics are insufficient for debugging modern distributed systems. Make the case for and against this position."

**A strong answer touches on:**
- **The case for (Honeycomb's position)**: Metrics aggregate away detail. When p99 spikes, you know it spiked — but you cannot drill into which users, which code paths, which feature flag combinations, which database shards were responsible. This requires high-cardinality, high-dimensionality event data (structured logs or traces with rich attributes). "Observability" in this view means the ability to ask arbitrary questions of your production data without pre-defining dashboards.
- **The case against**: Metrics are 100-1000x cheaper to store and query. A single Prometheus instance monitors thousands of services for pennies per sample. Storing every request as a structured event at 100K rps generates terabytes per day. For known failure modes (error rate, latency, saturation), metrics are sufficient and more efficient. Most production incidents are detected by metrics (SLO burn rate alerts) and resolved by traces — not by ad-hoc event exploration.
- **The synthesis**: Both are right for different phases. **Detection** (is something wrong?) is best served by metrics — cheap, fast, well-understood. **Diagnosis** (what exactly is wrong and why?) is best served by traces and events — detailed, queryable, high-cardinality. **Resolution** (how do I fix it?) often requires logs for the specific error context. The three pillars are complementary, not competing.
- Practical implication: Instrument with OpenTelemetry (which generates metrics, traces, and logs from a single integration). Use metrics for dashboards and alerting. Use traces for debugging. Use Honeycomb-style event exploration when the problem is truly novel and doesn't fit predefined dashboards.

---

## Textbook References

| Topic | Source | Chapter / Section |
|-------|--------|------------------|
| Monitoring philosophy | **Site Reliability Engineering** (Google SRE Book) | Ch. 6: Monitoring Distributed Systems |
| Practical alerting | **Site Reliability Engineering** (Google SRE Book) | Ch. 10: Practical Alerting from Time-Series Data |
| SLOs and error budgets | **The Site Reliability Workbook** (Google) | Ch. 2: Implementing SLOs |
| Burn rate alerts | **The Site Reliability Workbook** (Google) | Ch. 5: Alerting on SLOs |
| Percentiles and latency | **DDIA** (Kleppmann) | Ch. 1: Reliability, Scalability, Maintainability (Describing Performance) |
| Time-series storage engines | **Database Internals** (Petrov) | Ch. 1: Introduction and Overview (storage engine taxonomy) |
| LSM-tree architecture | **DDIA** (Kleppmann) | Ch. 3: Storage and Retrieval (SSTables and LSM-Trees) |
| Gorilla compression | Facebook Gorilla Paper | "Gorilla: A Fast, Scalable, In-Memory Time Series Database" (VLDB 2015) |
| USE method | Brendan Gregg | "The USE Method" (brendangregg.com) |
| Observability philosophy | Cindy Sridharan | "Distributed Systems Observability" (O'Reilly, free ebook) |
| Honeycomb approach | Charity Majors | "Observability Engineering" (O'Reilly, 2022) |

---

## Exercises

No implementation exercises for this module. Monitoring concepts are not well-served by isolated coding exercises — they require the context of a running system.

Instead, monitoring and metrics knowledge is exercised through:

- **[[../04_production_debugging/production_debugging|04. Production Debugging]]**: The debugging scenarios require you to read metrics dashboards, interpret latency distributions, identify saturation, and reason about SLO burn rates. Every debugging scenario begins with "here are the metrics — what do they tell you?"

- **Every design exercise in Module 08**: Every system design includes an implicit "how would you monitor this?" dimension. The [[../../part_4_design_practice/08_high_level_design/13_realtime_analytics.md|Real-Time Analytics Dashboard]] exercise is literally "design a monitoring system." The A/B Testing Platform exercise requires statistical comparison of metrics (the same techniques Kayenta uses). Payment processing requires SLO definition and error budget alerting. The monitoring vocabulary from this module (RED, USE, percentiles, SLOs, burn rates) should appear in every design you produce.
