# Module 09: Deep-Dive Exercises

Deep-dive exercises test the depth and precision of your systems knowledge in ways that high-level design exercises don't. Where Module 08 asks "design Twitter's timeline," these exercises ask "walk me through exactly what happens when a tweet is written to disk" or "your Kafka consumers are lagging — debug it."

These exercises are organized into four categories, each targeting a different dimension of staff-level systems thinking.

## Categories

### 1. What Happens When...

Trace the full journey of a request, packet, or operation through every layer of the stack. These exercises test whether you truly understand the systems you use daily — not just the API, but the machinery underneath.

| Exercise | Focus |
|----------|-------|
| [[01_what_happens_when/url_to_page\|URL → Rendered Page]] | DNS, TCP, TLS, HTTP/1.1→HTTP/2→HTTP/3, server processing, browser rendering |
| [[01_what_happens_when/postgres_insert\|PostgreSQL INSERT]] | Parse → plan → WAL → heap → indexes → commit |
| [[01_what_happens_when/kafka_produce\|Kafka Produce]] | Producer → broker → partition → replication → consumer |
| [[01_what_happens_when/k8s_deployment\|Kubernetes Deployment]] | kubectl → API server → etcd → scheduler → kubelet → container runtime |

### 2. Why Did They Choose...

Analyze real architecture decisions made by specific companies. These exercises test whether you can reason about trade-offs at scale — not just recite the "right" answer, but explain *why* the answer was right *for that context*.

| Exercise | Focus |
|----------|-------|
| [[02_why_did_they_choose/cassandra_vs_postgres\|Cassandra vs PostgreSQL]] | When eventual consistency is worth it |
| [[02_why_did_they_choose/redis_single_thread\|Redis Single-Threaded]] | When a single thread beats multithreading |
| [[02_why_did_they_choose/bigtable_design\|Bigtable's Design]] | The LSM tree + tablet architecture |
| [[02_why_did_they_choose/kafka_append_log\|Kafka's Append-Only Log]] | Why an append-only log beats a traditional message queue |
| [[02_why_did_they_choose/discord_db_migrations\|Discord's Database Migrations]] | MongoDB → Cassandra → ScyllaDB at trillion-message scale |
| [[02_why_did_they_choose/openai_postgresql\|OpenAI Stayed on PostgreSQL]] | Why unsharded PostgreSQL serves 800M users |

### 3. Your System Is Broken

Debug production incidents using real monitoring data. Each scenario includes specific Grafana/Datadog-style dashboards, traces, and log snippets. These exercises test your systematic debugging ability — forming hypotheses, reading metrics, and narrowing down root causes under pressure.

| Exercise | Focus |
|----------|-------|
| [[03_your_system_is_broken/latency_spike\|Latency Spike]] | p99 at 2.1s, CPU normal — where's the bottleneck? |
| [[03_your_system_is_broken/slow_query\|Slow Query]] | Query went from 5ms to 8 seconds after schema change |
| [[03_your_system_is_broken/partial_failure\|Partial Failure]] | 5% of requests failing, 95% succeeding — cascading failure |
| [[03_your_system_is_broken/kafka_consumer_lag\|Kafka Consumer Lag]] | Consumer group falling behind by millions of messages |
| [[03_your_system_is_broken/memory_leak\|Memory Leak]] | RSS growing 50MB/day, OOM kills every 10 days |

### 4. Cross-Domain Synthesis

Connect concepts across operating systems, databases, networking, and distributed systems. These exercises test whether you see the *patterns* that repeat across domains — the same fundamental ideas wearing different hats.

| Exercise | Focus |
|----------|-------|
| [[04_cross_domain_synthesis/virtual_memory_everywhere\|Virtual Memory Everywhere]] | Page tables → buffer pools → KV-cache → block mapping |
| [[04_cross_domain_synthesis/consistency_tradeoffs\|Consistency Trade-offs]] | Linearizability → serializability → eventual consistency across domains |
| [[04_cross_domain_synthesis/backpressure_patterns\|Backpressure Patterns]] | TCP flow control → Kafka → bounded buffers → load shedding |

## How to Use These Exercises

1. **Read the question** and think for 5-10 minutes before looking at any hints
2. **Talk through your answer** out loud or write it down — staff interviews are verbal
3. **Check the Key Points** section to see what areas you missed
4. **Study the Key Insights** to understand what separates senior from staff-level answers
5. **Follow the Connections** to deepen your understanding of underlying concepts

## Connections

- **Prerequisite**: [[../../part_1_foundations/overview|Part 1: Theory Foundations]] — you need the theory before these exercises make sense
- **Complementary**: [[../08_high_level_design/high_level_design|Module 08: High-Level Design]] — breadth-first design, while these are depth-first
- **Complementary**: [[../10_low_level_design/low_level_design|Module 10: Low-Level Design]] — component-level design that bridges depth exercises and full system design
- **Reference**: [[../../part_3_building_blocks/07_building_blocks/building_blocks|Module 07: Building Blocks]] — the components referenced throughout these exercises
