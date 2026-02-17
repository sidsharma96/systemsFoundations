# Design: Real-Time Analytics Dashboard

## Brief

Design a real-time analytics pipeline that ingests millions of events and metrics per second, stores them in a time-series database, and serves live dashboard queries with sub-second latency. Think Datadog's metrics backend, Grafana's unified data source, or Amplitude's event analytics — systems where an engineer pushes a deploy and watches error rates on a dashboard within seconds.

## Before You Begin

Spend 5 minutes thinking about:
- How is time-series data fundamentally different from relational data? Why can't you just use PostgreSQL for metrics?
- What happens when a dashboard query spans 30 days of data at 1-second resolution? How many data points is that, and how long would the query take?
- Why do systems like Prometheus and InfluxDB use custom storage engines instead of general-purpose databases?
- What's the difference between a "push" model (agents send metrics) and a "pull" model (the system scrapes endpoints)? When does each break down?
- If you have 100,000 unique metric names, each with 10 tag dimensions averaging 100 unique values, how many distinct time series could exist? (This is the cardinality explosion problem.)

## Requirements

### Functional Requirements
1. Ingest structured events and numeric metrics from agents, SDKs, and APIs via push (and optionally pull/scrape)
2. Store metrics with arbitrary key-value dimensions (tags/labels) — e.g., `http_requests_total{service="api", region="us-east-1", status="500"}`
3. Query metrics by time range with aggregation functions (sum, avg, p50, p99, rate, count) grouped by dimensions
4. Support real-time dashboards that auto-refresh with <5 second end-to-end latency from event emission to dashboard display
5. Pre-aggregate raw data into rollups at multiple resolutions (1min, 5min, 1hr, 1day) for efficient historical queries
6. Alert evaluation: continuously evaluate alert rules against incoming data streams (threshold, anomaly, composite alerts)
7. Multi-tenant isolation: each customer's data is logically separated with per-tenant query and ingest limits
8. Retention policies: configurable per-tenant retention (e.g., 15 days raw, 13 months at 1-minute rollup, 3 years at 1-hour rollup)

### Non-Functional Requirements
- **Ingest throughput**: 10M+ data points per second aggregate across all tenants
- **Query latency**: <500ms for dashboard queries over recent data (last 1 hour), <3s for historical queries (last 30 days)
- **End-to-end latency**: <5 seconds from metric emission at the source to visibility on the dashboard
- **Availability**: 99.95% for reads (dashboards must always load), 99.9% for writes (short ingest gaps are tolerable)
- **Durability**: No data loss for ingested metrics after acknowledgment
- **Scalability**: Linear horizontal scaling — doubling ingest nodes doubles throughput

### Out of Scope
- Log aggregation and full-text search (related but different system — see Exercise 14)
- Distributed tracing (span collection, trace assembly, flame graphs)
- Dashboard UI rendering and visualization logic
- Anomaly detection ML model training (assume pre-trained models)
- Billing and usage metering

## Scale Parameters

- **Ingest rate**: ~10M data points/second (Datadog reports billions of data points per day)
- **Unique time series (active)**: ~500M (each unique metric name + tag combination is a series)
- **Events per day**: ~1 trillion raw data points
- **Average metric payload**: ~100 bytes (timestamp + value + 3-5 tags)
- **Raw data volume per day**: ~100TB uncompressed, ~10TB compressed (10x compression via delta-of-delta + gorilla encoding)
- **Query rate**: ~50K dashboard queries/second at peak (thousands of dashboards auto-refreshing every 10-30s)
- **Tenants**: ~10,000 organizations, top 100 tenants generate 80% of ingest volume
- **Retention**: 15 days raw, 13 months at 1-min rollup, 3 years at 1-hour rollup
- **Number of dashboards**: ~5M total, ~200K concurrently open at peak
- **Rollup storage**: 1-min rollups are ~1/60th the raw volume; 1-hour rollups are ~1/3600th

## Design Sections

### 1. Event Ingestion Pipeline

Think about: The write path must absorb 10M data points per second, validate and tag-enrich each point, and land it in storage — all while providing back-pressure when downstream systems are overwhelmed. This is a classic high-throughput streaming ingestion problem.

Consider:
- Ingest API: stateless HTTP/gRPC endpoints that accept batched metric payloads (agents typically batch 100-1000 points per request)
- Kafka (or Kafka-compatible) as the ingestion buffer: decouple ingest API from storage writes. Partition by metric name hash or tenant ID for parallelism.
- Schema validation and tag enrichment at ingest time (add `environment`, `datacenter` tags from agent metadata)
- Back-pressure mechanisms: when Kafka consumer lag grows, rate-limit ingest API per tenant, reject lowest-priority traffic first
- Idempotency: agents may retry on timeout — data points with the same (metric, tags, timestamp) should be deduplicated or be idempotent (last-write-wins for the same timestamp)

**Interviewer follow-up**: "A single tenant suddenly starts sending 5x their normal volume due to a cardinality explosion (a developer added `request_id` as a tag, creating millions of unique series). This threatens to overwhelm your ingest pipeline for all tenants. How do you detect and mitigate this without dropping data from other tenants?"

**Interviewer follow-up**: "Your Kafka cluster has a 30-second replication lag during a broker failure. Agents are retrying timed-out writes. How do you prevent duplicate data points from inflating metric values (e.g., a counter being double-counted)?"

### 2. Time-Series Storage Engine

Think about: General-purpose databases are not designed for time-series workloads — the write pattern (append-only, time-ordered), read pattern (range scans over time), and data lifecycle (old data is less valuable) demand a specialized storage engine.

Consider:
- LSM-tree based storage (like Prometheus TSDB, InfluxDB IOx): writes go to an in-memory buffer (memtable), then flush to immutable sorted files (SSTables) organized by time blocks
- Time-partitioned storage: data is organized into time blocks (e.g., 2-hour blocks in Prometheus). Each block contains all series data for that time range. Old blocks are compacted and eventually deleted when retention expires.
- Column-oriented storage: within each time block, store timestamps and values in separate columns. Enables compression (delta-of-delta for timestamps, XOR/gorilla encoding for float values — achieving 1.37 bytes/point as in Facebook's Gorilla paper)
- Inverted index for dimensions: to answer "give me `http_requests{region="us-east-1"}`", you need an inverted index mapping tag values to series IDs (like Prometheus's postings list)
- Compaction strategy: merge small time blocks into larger ones in the background. Balance write amplification (more compaction = more I/O) vs. read amplification (fewer files = faster queries)

**Interviewer follow-up**: "Your storage engine uses 2-hour time blocks. A dashboard query asks for the last 24 hours of data — that's 12 blocks to scan. Each block has its own inverted index. How do you efficiently merge results from 12 independent block queries? What's the I/O cost?"

**Interviewer follow-up**: "You're storing 500M active time series. The inverted index (tag → series ID mapping) must fit in memory for fast lookups. At 500M series with an average of 5 tags each, how large is this index? What happens when it exceeds available RAM?"

### 3. Pre-Aggregation and Rollup Strategy

Think about: A dashboard showing "average CPU utilization over the last 30 days" at 1-second raw resolution would scan ~2.6M data points per series. At 1-minute rollups, that's only ~43K points. At 1-hour rollups, it's ~720. Pre-aggregation is what makes historical queries fast — raw data is for drill-down only.

Consider:
- Rollup pipeline: a streaming job (Flink, Kafka Streams, or custom) that reads raw data and produces aggregated data at each resolution tier: raw -> 1min -> 5min -> 1hr -> 1day
- What aggregates to store per rollup interval: min, max, sum, count (from which you can derive avg, rate). For percentiles, store t-digests or DDSketches (approximate quantile data structures that are mergeable).
- Rollup timing: when do you compute the 1-minute rollup? At the end of the minute? What about late-arriving data? (Grace period: wait 30 seconds after the minute boundary before finalizing the rollup.)
- Query engine must transparently select the appropriate resolution: last-1-hour queries use raw data, last-24-hour queries use 1-minute rollups, last-30-day queries use 1-hour rollups
- Downsampling old data: after 15 days, delete raw data but keep 1-minute rollups. After 13 months, delete 1-minute rollups but keep 1-hour rollups.

**Interviewer follow-up**: "A user queries p99 latency over the last 7 days. You have 1-minute rollups, but p99 is not a simple aggregate — you can't average percentiles. How do you compute accurate percentiles from rollup data? What's the accuracy trade-off?"

**Interviewer follow-up**: "Late-arriving data: a metric from 10 minutes ago arrives now (agent was buffering during a network partition). Your 1-minute rollup for that window was already computed and written. How do you handle this? Recompute the rollup? Store a correction?"

### 4. Query Engine

Think about: Dashboard queries must return in <500ms for recent data. The query engine must efficiently resolve tag filters, scan the right time blocks, apply aggregation functions, and return results — all while handling 50K queries/second.

Consider:
- Query path: parse query -> resolve tag filters via inverted index -> identify relevant time blocks -> scan series data -> aggregate -> return
- Two query paths: "hot path" for recent data (last few hours, data likely in memory/page cache) and "cold path" for historical data (days/weeks ago, data on disk, use rollups)
- Parallel query execution: scatter a query across multiple storage nodes (each owns a subset of series via consistent hashing), gather and merge results
- Query result caching: identical dashboard queries repeat every 10-30 seconds. Cache results with short TTL (5-10 seconds) to avoid redundant computation. Invalidate when new data arrives for the queried range.
- GROUP BY dimension queries (e.g., "error rate BY service") are expensive because they fan out across many series. Pre-aggregate popular GROUP BY dimensions.

**Interviewer follow-up**: "A dashboard has 20 panels, each with a different query over the same time range. When the user opens the dashboard, all 20 queries fire simultaneously. How do you optimize this? Can you batch or share work across queries with overlapping time ranges and tag filters?"

**Interviewer follow-up**: "A user writes a query that matches 1 million time series (e.g., `SELECT avg(cpu) GROUP BY container_id` across a Kubernetes cluster with 1M containers). This query is extremely expensive. How do you protect the system from queries that fan out too widely?"

### 5. Dashboard Push Model

Think about: Traditional dashboards poll for new data every N seconds. But for real-time monitoring, you want data to appear on the dashboard the moment it's ingested — a push model. This is the "last mile" problem: getting data from ingestion to the user's screen in <5 seconds.

Consider:
- WebSocket connections from the browser to a query gateway. Each open dashboard panel registers a "query subscription" — the system re-evaluates the query whenever new matching data arrives.
- Differential updates: don't re-send the entire query result every time. Send only the new data points since the last update (append-only for time series).
- Fan-out problem: 200K concurrent dashboards, each with 10-20 query subscriptions. That's 2-4M active subscriptions. Each ingest event might match thousands of subscriptions.
- Streaming pipeline: ingest -> Kafka -> stream processor that evaluates active query subscriptions -> WebSocket push to matched dashboards
- Fallback to polling: if the streaming pipeline has lag, clients fall back to periodic polling (every 10s) to avoid stale dashboards

**Interviewer follow-up**: "You have 2 million active query subscriptions. A new metric data point arrives that matches the tag filter `region=us-east-1`. Potentially 500K subscriptions include this tag. How do you efficiently determine which subscriptions match each incoming data point without evaluating all 2M subscriptions?"

**Interviewer follow-up**: "A user opens a dashboard for the first time. They need the historical data (last 1 hour) plus a live subscription for new data. There's a gap risk: the historical query returns data up to T=now, but the live subscription started at T=now+1s, and data arrived during that 1-second gap is lost. How do you handle the handoff between historical backfill and live streaming?"

### 6. Multi-Tenancy and Scale Isolation

Think about: In a SaaS analytics platform, one tenant's burst should not degrade another tenant's experience. This is the "noisy neighbor" problem — and at 10,000 tenants with 80/20 volume distribution, it's a constant operational challenge.

Consider:
- Ingest rate limiting: per-tenant quotas on data points/second and active series count. Enforce at the ingest API layer with token buckets.
- Query rate limiting: per-tenant concurrent query limits and query cost budgets (a query scanning 1M series costs more than one scanning 100 series)
- Storage isolation: logical separation (tenant ID in partition key) vs. physical separation (dedicated storage clusters for large tenants). Most tenants share infrastructure; top 10 tenants get dedicated clusters.
- Resource accounting: track per-tenant CPU, memory, and I/O usage for queries. Kill queries that exceed cost thresholds.
- Cardinality limits: enforce a maximum number of active series per tenant. The #1 operational problem in metrics systems is cardinality explosion — a single bad tag can create millions of series.

**Interviewer follow-up**: "Your largest tenant ingests 2M data points/second — 20% of your total capacity. They're on a shared cluster. During their peak hours, query latency for smaller tenants on the same cluster degrades. How do you provide performance isolation without dedicating hardware to every tenant?"

**Interviewer follow-up**: "A tenant has a cardinality limit of 1M active series. They hit the limit. New metrics with new tag combinations are being dropped. But some of these dropped metrics are critical alerts. How do you handle the cardinality limit gracefully — which series do you drop, and how do you communicate this to the tenant?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Push ingest vs. pull/scrape model** — Push (agents send metrics to the platform) scales better for cloud-native environments with dynamic infrastructure and is the model used by Datadog and most SaaS platforms. Pull/scrape (the platform periodically fetches metrics from endpoints, like Prometheus) is simpler for service discovery in static environments and guarantees the collection interval. Prometheus chose pull; Datadog chose push. Many production systems support both, with push as the primary path.

2. **Custom TSDB engine vs. existing database with time-series extensions** — Building a custom engine (like Prometheus TSDB, InfluxDB IOx, or Datadog's proprietary store) gives maximum control over compression, compaction, and query optimization for time-series access patterns. Using an existing database with time-series extensions (like TimescaleDB on PostgreSQL or ClickHouse) provides SQL compatibility and ecosystem benefits at the cost of some performance overhead. Startups often choose TimescaleDB/ClickHouse; at Datadog's scale, custom storage is necessary.

3. **Pre-aggregation at ingest time vs. at query time** — Pre-aggregating rollups as data arrives (stream processing) makes queries fast but commits to specific aggregation granularities upfront. Aggregating at query time (scan raw data) provides maximum flexibility but is slow for large time ranges. The production answer is both: pre-aggregate common rollups in the streaming pipeline, fall back to raw data for ad-hoc or fine-grained queries.

4. **Approximate vs. exact quantiles in rollups** — Exact percentiles (p50, p99) require storing all raw values or sorted arrays, which don't compress or merge well. Approximate structures (t-digests, DDSketches) are mergeable across time windows and series, compact in storage, but introduce ~1-3% error. For monitoring dashboards, approximate is universally accepted. For SLA reporting and billing, exactness may be required over smaller windows.

5. **Streaming push to dashboards vs. smart polling** — WebSocket push delivers data to dashboards instantly but requires maintaining millions of active subscriptions and a real-time matching engine. Smart polling (clients poll every 5-10 seconds with If-Modified-Since semantics) is simpler and more resilient but adds latency. Most production systems use a hybrid: WebSocket push when available, with polling fallback. Grafana uses polling; Datadog uses push for live dashboards.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs the ingest pipeline with Kafka as a buffer, addressing back-pressure and tenant-level rate limiting
- [ ] Explains time-series storage using LSM trees and time-partitioned blocks (not just "store in a database")
- [ ] Discusses compression techniques specific to time-series data (delta-of-delta, gorilla/XOR encoding)
- [ ] Designs a multi-resolution rollup strategy with specific tier definitions (raw, 1min, 1hr, 1day)
- [ ] Addresses the cardinality explosion problem with concrete mitigation strategies
- [ ] Separates hot (recent, in-memory) and cold (historical, on-disk rollup) query paths
- [ ] Designs a mechanism for real-time dashboard updates (WebSocket push or streaming, not just polling)
- [ ] Handles the late-arriving data problem for rollup accuracy
- [ ] Implements multi-tenant isolation at both the ingest and query layers
- [ ] Discusses inverted indexes for dimension-based tag filtering on time-series data

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Time-partitioned storage + LSM trees are the foundation of every production TSDB — and understanding why requires understanding the write pattern.** Metrics data is append-only and time-ordered. LSM trees handle high write throughput by buffering in memory and flushing sequentially. Time partitioning (2-hour blocks in Prometheus, variable blocks in InfluxDB IOx) means that deleting old data is a simple file deletion (drop the block), not an expensive compaction. Prometheus TSDB, InfluxDB IOx (built on Apache Arrow/Parquet), TimescaleDB (hypertables partitioned by time), and ClickHouse (MergeTree with partition by date) all use this fundamental architecture. Column-oriented layout within each block enables gorilla compression: delta-of-delta encoding for timestamps (most timestamps are evenly spaced, so double-delta is often 0) and XOR encoding for values (successive float values are often similar, so XOR yields mostly zeros). Facebook's Gorilla paper demonstrated 1.37 bytes per data point with this approach.
   - *Pattern Tags*: [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines (LSM trees, compaction)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (TSDB)]], Scaling Writes

2. **Pre-aggregation is the key to fast dashboard queries — raw data is for drill-down only.** A 30-day dashboard query at 1-second resolution scans ~2.6M points per series. At 1-hour rollups, that's 720 points — a 3,600x reduction. The rollup pipeline (typically Flink or Kafka Streams) continuously computes min/max/sum/count per interval, storing mergeable sketches (t-digests) for percentiles. The query engine transparently selects resolution based on the query's time range — the user never thinks about rollups. This is exactly how Datadog, Grafana Mimir, and Cortex work: the ingest path writes raw data, a background pipeline produces rollups, and the query engine routes to the appropriate resolution. The trade-off is that rollups commit to specific aggregation dimensions at write time — if you later need a GROUP BY on a dimension not included in the rollup, you fall back to scanning raw data.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (windowed aggregation)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (materialized views)]], Scaling Reads

3. **Cardinality explosion (high-cardinality dimensions) is the #1 operational problem in metrics systems — it's what pages on-call engineers at Datadog, Prometheus, and every monitoring vendor.** Every unique combination of (metric name + tag key-value pairs) creates a distinct time series. A metric with tags `{service, endpoint, status_code, region}` might have 10 x 500 x 5 x 4 = 100,000 series — manageable. Add `user_id` (1M values) and you now have 100 billion potential series. The inverted index explodes, memory usage spikes, and queries that GROUP BY the high-cardinality dimension become unbounded scans. Mitigations: enforce per-tenant series limits, block known high-cardinality tags at ingest, use probabilistic cardinality estimation (HyperLogLog) to detect explosions early, and provide cardinality analysis tooling so developers can identify problematic tags before they hit production.
   - *Pattern Tags*: [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing (inverted index, cardinality)]], [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (cardinality limits)]], Scaling Writes

4. **Separation of write path and read path enables independent scaling — this is CQRS applied to time-series data.** The write path (ingest API -> Kafka -> storage writer) is optimized for throughput: batch writes, sequential I/O, no indexes updated synchronously. The read path (query API -> inverted index -> block scanner -> aggregator) is optimized for latency: cached indexes, parallel scatter-gather, pre-computed rollups. These two paths can scale independently: if ingest load doubles, add more Kafka consumers and storage writers without touching the query layer. If query load spikes (100 engineers open dashboards during an incident), add more query nodes without affecting ingest. Cortex/Mimir (Grafana's backend), Thanos, and Datadog all use this separation. The cost is eventual consistency between write and read — a data point written to the write path takes 2-5 seconds to become queryable on the read path.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning (write/read path separation)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (Kafka as buffer)]], Scaling Writes, Scaling Reads

5. **Downsampling and rollups trade precision for query speed and storage cost — and the retention policy is the business decision that drives the architecture.** Storing 1-second raw data for 3 years at 10M points/second would require ~36PB compressed. Instead: keep raw data for 15 days (~150TB), 1-minute rollups for 13 months (~2.5TB/month), and 1-hour rollups for 3 years (~40GB/month). The query engine must seamlessly stitch across resolutions when a query spans retention boundaries (e.g., "last 6 months" uses 1-hour rollups for months 2-6 and 1-minute rollups for the most recent month). This tiered retention is how Prometheus (with Thanos/Cortex for long-term storage), Datadog, and New Relic manage costs. The key insight: 90-day-old data at 1-hour resolution answers 99% of questions — the 1% that need second-level precision require re-ingestion from logs or raw event archives.
   - *Pattern Tags*: [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines (compaction, tiered storage)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (retention policies)]], Scaling Reads

6. **The "last mile" problem: getting data from ingestion to dashboard in <5 seconds requires a streaming pipeline, not batch processing.** If the rollup pipeline runs as a batch job every minute, the minimum latency is 60 seconds plus processing time. For <5 second end-to-end latency, you need a streaming architecture: ingest -> Kafka -> stream processor (continuous, not micro-batch) -> write to queryable storage -> push notification to dashboard subscriptions. Each stage adds latency: Kafka produce/consume (~50ms), stream processing (~100ms), storage write (~200ms), query/push (~500ms). The total budget is tight. Datadog achieves ~3-5 second end-to-end latency with a fully streaming pipeline. The fallback is smart polling: even without push, a dashboard polling every 5 seconds with a 5-second data pipeline achieves ~10 second end-to-end — acceptable for most monitoring use cases. True real-time push matters most for live incident response and automated alerting.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (end-to-end latency)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (WebSockets, push model)]], Scaling Reads

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]] — LSM trees, compaction strategies, column-oriented storage — the foundation of every TSDB
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — windowed aggregation for rollups, streaming ingest pipeline, exactly-once semantics
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — time-based partitioning for TSDB blocks, hash partitioning for series distribution across nodes
  - [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] — inverted indexes for tag/label lookups, posting lists for series ID resolution
  - [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing]] — historical rollup recomputation, backfill jobs for late-arriving data
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — TSDB patterns, sharding strategies for time-series workloads, retention management
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — Kafka as the ingestion buffer and event bus for the streaming pipeline
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — query result caching for dashboard queries, in-memory block caching for hot time ranges
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — per-tenant ingest and query rate limiting, cardinality enforcement
- **Related exercises**:
  - [[14_log_aggregation|Design: Log Aggregation Pipeline]] — similar ingestion pipeline challenges, different storage and query optimization
  - [[05_notification_system|Design: Notification System]] — event-driven architecture, fan-out to subscribers, real-time delivery
  - [[10_distributed_task_queue|Design: Distributed Task Queue]] — background job processing for rollup computation and compaction
  - [[19_ad_click_aggregator|Design: Ad Click Aggregator]] — same TSDB + stream processing pipeline applied to ad event analytics
- **systems-forge modules**:
  - Hash maps — inverted index implementation, tag-to-series-ID lookups
  - Skip lists — in-memory memtable data structure for write buffering (used in LSM trees)
  - Merge sort — k-way merge during compaction of time blocks (merge multiple sorted SSTable runs)
  - Probabilistic data structures — HyperLogLog for cardinality estimation, t-digests for approximate percentiles
