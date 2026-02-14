# Module 06: Observability & Operations

## Why Observability & Operations?

You can design the most elegant distributed system in the world, but if you can't observe it running, debug it when it breaks, and operate it safely under change — it's worthless. Observability and operations are the difference between a system that works in a design diagram and a system that works at 3 AM on a Friday when traffic spikes 10x and your primary database replica is lagging.

Every design interview eventually arrives at: "How would you monitor this?" "What happens when this component fails?" "How would you deploy this safely?" "Your p99 latency just spiked — walk me through your debugging approach." These are not afterthought questions. They separate engineers who have built and operated real systems from those who have only designed theoretical ones.

| Observability Concept | What It Does | Where It Reappears |
|---|---|---|
| **Monitoring & Metrics** | Measure system behavior numerically over time | Every design exercise ("how would you monitor this?"), capacity planning, SLO definition |
| **Distributed Tracing** | Follow a single request across services | Debugging latency, understanding service dependencies, identifying bottlenecks |
| **Operational Patterns** | Deploy, protect, and degrade systems safely | Deployment strategy questions, failure handling, chaos engineering |
| **Production Debugging** | Systematically diagnose production issues | "Your system is broken" deep-dive exercises, incident response |

This module is uniquely practical. Modules 01-05 teach you how systems work. This module teaches you how to know when they're *not* working, how to figure out *why*, and how to change them *safely*. It's the operational muscle that turns theoretical knowledge into production competence.

The module draws heavily on the monitoring and operations practices of companies that operate at extreme scale: Netflix (chaos engineering, Atlas telemetry, Kayenta canary analysis), Google (SRE practices, SLO-based alerting), Meta (Scuba real-time analytics), Uber (Jaeger tracing), and Datadog/Honeycomb (modern observability platforms). These are the companies whose operational practices set the standard — and whose interview questions test for this knowledge.

## Module Map

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Module 06: Observability & Operations"
        MON[01 Monitoring & Metrics<br/>RED/USE methods, time-series DBs,<br/>percentiles, alerting, SLOs]
        TRACE[02 Distributed Tracing<br/>Trace propagation, sampling,<br/>OpenTelemetry, reading waterfalls]
        OPS[03 Operational Patterns<br/>Deployment strategies, feature flags,<br/>circuit breakers, chaos engineering]
        DEBUG[04 Production Debugging<br/>Systematic framework, latency,<br/>memory, DB, distributed debugging]
    end

    MON -->|"metrics feed"| OPS
    MON -->|"metrics inform"| DEBUG
    TRACE -->|"traces inform"| DEBUG
    OPS -->|"patterns prevent<br/>issues found by"| DEBUG
    MON -->|"alert on anomalies<br/>detected in"| TRACE

    subgraph "Builds On"
        OS_PROC[Module 01: Processes<br/>CPU utilization, scheduling]
        OS_MEM[Module 01: Memory<br/>RSS, heap, page faults]
        NET[Module 02: Networking<br/>HTTP headers, gRPC metadata]
        DB[Module 03: Databases<br/>EXPLAIN, slow queries,<br/>TSDB storage engines]
        DS[Module 04: Distributed Systems<br/>Partial failures, consensus,<br/>replication lag]
        AI[Module 05: AI/ML Systems<br/>GPU utilization, model metrics,<br/>inference latency]
    end

    subgraph "Feeds Into"
        BB[Module 07: Building Blocks<br/>Service mesh observability,<br/>rate limiting, load balancing]
        HLD[Module 08: Design Exercises<br/>Every design needs monitoring,<br/>deployment, failure handling]
        DD[Module 09: Deep-Dive Exercises<br/>"Your system is broken"<br/>debugging scenarios]
        LLD[Module 10: Low-Level Design<br/>Circuit breaker, connection pool<br/>health checks]
    end

    OS_PROC -.->|"CPU metrics,<br/>process monitoring"| MON
    OS_MEM -.->|"memory metrics,<br/>heap analysis"| DEBUG
    NET -.->|"header propagation<br/>for tracing"| TRACE
    DB -.->|"TSDB storage engines,<br/>query debugging"| MON
    DS -.->|"partial failure<br/>patterns"| OPS
    AI -.->|"GPU metrics,<br/>model monitoring"| MON

    MON -.->|"metrics for<br/>all building blocks"| BB
    OPS -.->|"deployment & failure<br/>in every design"| HLD
    DEBUG -.->|"debugging scenarios"| DD
    OPS -.->|"circuit breaker,<br/>health checks"| LLD
```

## How the Four Subtopics Connect

The four subtopics form a cycle: **monitor** your system, **trace** individual requests through it, apply **operational patterns** to keep it healthy, and **debug** when something goes wrong — which feeds back into better monitoring.

### Monitoring & Metrics → Everything Else
Monitoring is the foundation. You can't trace what you don't instrument, you can't deploy safely without metrics to watch, and you can't debug without data. The RED method (Rate, Errors, Duration) and USE method (Utilization, Saturation, Errors) give you the vocabulary for reasoning about any system's health. Time-series databases — which are themselves built on the LSM-tree storage engines from [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03]] — store and query these metrics. SLO-based alerting tells you when to page someone versus when to let automation handle it.

### Distributed Tracing → Production Debugging
When a request is slow, metrics tell you *that* something is slow, but traces tell you *where* and *why*. A trace waterfall diagram shows you exactly which service added latency, whether calls were sequential or parallel, and where errors occurred. OpenTelemetry is the emerging standard for instrumentation — understanding it is essential for any modern backend engineer. Traces are the primary tool for debugging distributed systems, which is why this subtopic directly feeds into the debugging framework.

### Operational Patterns → Preventing Incidents
The best debugging is the debugging you never have to do. Canary deployments catch bad code before it hits 100% of users. Circuit breakers prevent cascading failures. Load shedding keeps your system alive under overload. Feature flags let you kill problematic features without redeploying. Netflix's evolution from Chaos Monkey to ChAP (Chaos Automation Platform) represents the state of the art in proactive reliability engineering — and is a frequent interview topic at Netflix, AWS, and infrastructure companies.

### Production Debugging → Better Monitoring
Every incident reveals gaps in your observability. The systematic debugging framework (define → gather → hypothesize → test → iterate) works only if you have the data to gather. Post-incident, the feedback loop is: "What metric or trace would have caught this sooner?" — which feeds back into better monitoring and instrumentation.

## What's in Each Subtopic

### [[01_monitoring_metrics/monitoring_metrics|01. Monitoring & Metrics]]
The three pillars of observability: metrics, logs, traces. The RED method for services (Rate, Errors, Duration) and USE method for resources (Utilization, Saturation, Errors). Why percentiles (p50, p95, p99) matter more than averages — and why you can't average percentiles. Time-series database architecture — and the explicit connection to [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03's storage engines]] (Prometheus and InfluxDB use LSM-tree-inspired storage). Netflix's Atlas dimensional telemetry and Kayenta automated canary analysis. Alerting philosophy: alert on symptoms, not causes; burn rate alerts for SLOs; avoiding alert fatigue. **No exercises** — monitoring concepts are exercised through the debugging scenarios in 04 and through every design exercise in Module 08.

### [[02_distributed_tracing/distributed_tracing|02. Distributed Tracing]]
Trace propagation mechanics: trace ID + span ID + parent span ID, propagated via HTTP headers (W3C Trace Context, B3) or gRPC metadata. Span anatomy: operation name, start/end time, tags, logs, status. Sampling strategies: head-based (decide at trace start, misses interesting traces), tail-based (decide after completion, captures errors and slow traces), error-based (always capture failures). OpenTelemetry as the emerging standard. How to read a trace waterfall: identifying bottlenecks, parallelism, sequential dependencies, fan-out patterns. **No exercises** — tracing concepts are applied in the debugging scenarios.

### [[03_operational_patterns/operational_patterns|03. Operational Patterns]]
Deployment strategies: rolling, blue-green, canary, cell-based. Netflix's Kayenta for automated canary analysis — statistically comparing canary vs baseline metrics. Feature flags: runtime configuration for feature toggling, targeting rules, flag lifecycle. Circuit breaker pattern: closed → open → half-open state machine, failure detection, recovery. Load shedding: priority-based rejection under overload. Graceful degradation: serving partial results, cached data, disabling non-essential features. Netflix's chaos engineering evolution: Chaos Monkey (2010) → Simian Army → FIT (Failure Injection Testing) → ChAP (Chaos Automation Platform). Incident response lifecycle: detection → triage → mitigation → resolution → postmortem. **No exercises** — operational patterns appear in every design exercise's "operational concerns" section.

### [[04_production_debugging/production_debugging|04. Production Debugging]]
A systematic debugging framework: define the problem precisely → gather data (metrics, logs, traces) → form hypothesis → test hypothesis → iterate. Four debugging domains: **latency debugging** (CPU-bound, I/O-bound, network-bound, lock-contention-bound — flame graphs, trace analysis, connection pool metrics), **memory debugging** (heap dumps, allocation profiling, RSS vs VSS, leak patterns), **database debugging** (EXPLAIN ANALYZE, slow query logs, connection pool exhaustion, lock contention, missing indexes), **distributed debugging** (partial failures, cascading failures, split brain).

**Exercise:**
- `debugging_scenarios.md` — 5 structured debugging scenarios. Each gives you the symptom and monitoring data, asks you to walk through your debugging approach, and provides key insights. Scenarios: p99 latency spike, slow database query after schema change, intermittent 503s from a downstream service, growing Kafka consumer lag, memory leak over weeks. **System design connection**: "These are the exact scenarios from Module 09's 'Your System Is Broken' category. Practicing these builds the diagnostic muscle you'll need in every on-call rotation and debugging interview."

## How Observability Concepts Underpin Design Exercises

Every design exercise in Module 08 has an implicit "operational concerns" dimension. This module gives you the vocabulary and frameworks to address it:

| Design Exercise | Observability Concepts in Action |
|---|---|
| **Design: Real-Time Analytics Dashboard** | Metric ingestion at scale, time-series storage, alerting pipelines — this exercise IS about building monitoring infrastructure |
| **Design: Log Aggregation Pipeline** | Log collection, transport, indexing, search — the logs pillar of observability at scale |
| **Design: LLM Inference Platform** | GPU utilization metrics, latency SLOs (TTFT, inter-token), model quality monitoring, canary deployments for model versions |
| **Design: Feature Flag System** | Feature flag lifecycle, targeting rules, the operational pattern of runtime configuration |
| **Design: Payment Processing** | Circuit breakers to payment providers, idempotency monitoring, reconciliation — operational patterns for critical paths |
| **Design: Twitter Timeline** | RED metrics on timeline API, cache hit rate monitoring, fanout performance tracing |

## Time Estimate

| Activity | Hours |
|----------|-------|
| Reading (READMEs + recommended blog posts) | 10-14 |
| Debugging scenarios exercise | 4-6 |
| Deep-dive questions (self-study) | 3-4 |
| **Total** | **17-24** |

## Prerequisites

- [[../../part_1_foundations/01_operating_systems/01_processes/processes|Module 01 — Processes]]: CPU utilization, process states, scheduling — the foundation for resource monitoring
- [[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01 — Memory]]: RSS, virtual memory, heap — required for memory debugging
- [[../../part_1_foundations/02_networking/03_application/application|Module 02 — Application Layer]]: HTTP headers, gRPC — trace context propagation mechanisms
- [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]]: LSM trees, time-series data — monitoring systems ARE databases (Prometheus stores time-series data using LSM-tree-inspired write-ahead + compaction)
- [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Module 04 — Replication]]: Partial failures, replication lag — the failure modes you'll monitor and debug
- Familiarity with basic command-line tools (top, ps, strace, tcpdump) is helpful but not required

## References

### Primary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 1: Reliability, Scalability, Maintainability (SLAs, SLOs, percentile thinking)
  - Chapter 9: Consistency and Consensus (failure modes you monitor for)
- **Site Reliability Engineering** — Beyer, Jones, Petoff, Murphy (Google, free online)
  - Chapter 6: Monitoring Distributed Systems (the gold standard for monitoring philosophy)
  - Chapter 10: Practical Alerting (symptom-based alerting, alert design)
  - Chapter 17: Testing for Reliability (chaos engineering philosophy)
- **Database Internals** — Petrov
  - Chapter 1: Storage Engines (time-series database internals — TSDB storage)

### Recommended Blog Posts
- **Netflix Tech Blog** — "Lessons from Building Observability Tools at Netflix" (Atlas, Edgar, Kayenta)
- **Netflix Tech Blog** — "ChAP: Chaos Automation Platform" (latest chaos engineering evolution)
- **Charity Majors (Honeycomb)** — "Observability is a Many-Splendored Thing" (modern observability philosophy)
- **Google SRE Book Chapter 6** — "Monitoring Distributed Systems" (free online, foundational)
- **Cindy Sridharan** — "Distributed Systems Observability" (O'Reilly free ebook, comprehensive overview)
- **Jaeger Documentation** — "Architecture Overview" (distributed tracing implementation)
- **OpenTelemetry Documentation** — "Concepts" (the emerging standard for instrumentation)
