# Design: Log Aggregation Pipeline

## Brief

Design a centralized log aggregation system — like the ELK Stack (Elasticsearch, Logstash, Kibana), Datadog Logs, Splunk, or Grafana Loki — that collects logs from thousands of services, indexes them for fast search, and enables real-time alerting and historical analysis. The system ingests terabytes of log data daily and lets engineers grep through it in seconds.

## Before You Begin

Spend 5 minutes thinking about:
- What's the difference between searching logs (full-text search for "NullPointerException") and querying metrics (average CPU over the last hour)? Why do they need different storage engines?
- What does it mean to index "everything" vs. indexing only a few labels? How does this affect ingestion cost vs. query speed?
- How does Elasticsearch's inverted index differ from a database's B-tree index? Why is the inverted index better for text search?
- If you have 100,000 servers each producing 50MB of logs per day, that's 5TB/day. How do you store and search this cost-effectively?
- What's the three pillars of observability (logs, metrics, traces) and why are logs the most expensive pillar?

## Requirements

### Functional Requirements
1. Collect logs from agents running on every server (physical, VM, container) in the infrastructure
2. Support structured (JSON) and unstructured (free-text) log formats with parsing and normalization
3. Full-text search: find all logs containing a keyword, phrase, or regex pattern within a time range
4. Field-level filtering: query by structured fields — `service:payments AND level:error AND status_code:500`
5. Real-time alerting: detect patterns in log streams (error rate spike, specific exception, absence of expected log) and trigger notifications
6. Retention policies: configurable per-team or per-service (e.g., production error logs for 90 days, debug logs for 7 days)
7. Dashboards and visualizations: log volume over time, error rate by service, top error messages
8. Log correlation: link logs to distributed traces and metrics via trace_id and request_id

### Non-Functional Requirements
- **Ingestion throughput**: Sustain 5 TB/day of raw logs (~60 GB/hour, ~1 GB/min)
- **Ingestion latency**: Logs searchable within 30 seconds of generation (near real-time)
- **Query latency**: <2 seconds for queries over the last 24 hours; <10 seconds for queries over the last 30 days
- **Availability**: 99.9% for ingestion (log loss is unacceptable during incidents); 99.5% for query path
- **Retention**: 7 days hot (fast search), 30 days warm (slower search), 1 year cold (archive, batch query only)
- **Durability**: No log loss once acknowledged by the ingestion pipeline

### Out of Scope
- Metrics collection and time-series databases (Prometheus, Datadog metrics)
- Distributed tracing storage and query (Jaeger, Tempo) — though we correlate with trace IDs
- Application Performance Monitoring (APM) instrumentation
- Log generation / client-side logging libraries
- Compliance-specific features (GDPR redaction, audit log tamper-proofing)

## Scale Parameters

- **Log-producing servers**: ~100,000 across all environments
- **Distinct services**: ~2,000 microservices
- **Raw log volume**: ~5 TB/day (~60 GB/hour)
- **Log events per second** (peak): ~2M events/sec
- **Average log line size**: ~500 bytes (structured JSON)
- **Compression ratio**: ~10:1 (raw to compressed on disk)
- **Hot storage** (SSD, last 7 days): ~35 TB raw / ~3.5 TB compressed
- **Warm storage** (HDD, 8-30 days): ~110 TB raw / ~11 TB compressed
- **Cold storage** (object storage, 31-365 days): ~1.5 PB raw / ~150 TB compressed
- **Concurrent query users**: ~500 engineers on dashboards during an incident
- **Unique field cardinality**: ~50K distinct field keys; some fields (trace_id) have billions of unique values

## Design Sections

### 1. Log Collection and Shipping

Think about: Every server runs a log shipping agent that reads log files or receives structured log events, buffers them locally, and ships them to the ingestion pipeline. The agent must be lightweight (it runs on every server) and resilient (it must not lose logs when the network is unreliable).

Consider:
- Agent architecture: Fluentd (Ruby, plugin-rich), Vector (Rust, high performance), Filebeat (Go, Elastic ecosystem). Each watches log files via tail or receives logs via a local socket/HTTP endpoint.
- Local buffering: agent buffers logs on disk when the downstream pipeline is unavailable. How large should the local buffer be? (Too small: logs lost during outages. Too large: fills the server's disk.)
- Delivery guarantees: at-least-once (agent retries until acknowledged) vs. at-most-once (fire and forget). At-least-once requires deduplication downstream.
- Structured logging at the source: if the application emits JSON logs (`{"level":"error","service":"payments","msg":"timeout","trace_id":"abc123"}`), the pipeline can skip expensive regex parsing. Unstructured logs (`2024-01-15 ERROR payments: timeout connecting to DB`) require Grok patterns or regex to extract fields.
- Backpressure: when the pipeline is overwhelmed, do agents slow down application logging (dangerous), drop low-priority logs (acceptable), or buffer indefinitely (risky for disk)?

**Interviewer follow-up**: "Your agent is shipping logs over the network using TCP. During a network partition lasting 10 minutes, the agent buffers logs locally. When the partition heals, the agent has 600MB of buffered logs. If it flushes them all at once, it creates a burst that overwhelms the ingestion pipeline. How do you handle the recovery burst?"

**Interviewer follow-up**: "You have 100,000 servers each running a log agent. How do you roll out agent configuration changes (new parsing rules, new destination endpoint) without restarting agents or risking log loss? What about agent version upgrades?"

### 2. Ingestion Pipeline (Parsing, Enrichment, Normalization)

Think about: Raw logs arrive in heterogeneous formats from thousands of services. The ingestion pipeline must parse, enrich, and normalize them into a consistent schema before storage. This is where you choose schema-on-read vs. schema-on-write.

Consider:
- Schema-on-write (Elasticsearch model): parse and index all fields at ingestion time. Queries are fast (fields are pre-indexed) but ingestion is expensive (every field gets an inverted index entry). Schema changes require re-indexing.
- Schema-on-read (Loki model): store logs as compressed chunks with only label-based indexing (service, level, environment). Full-text search scans the compressed chunks at query time. Ingestion is cheap but queries over non-labeled fields are slower.
- Parsing: Grok patterns for unstructured logs, JSON parsing for structured logs. Multi-line log handling (Java stack traces span multiple lines).
- Enrichment: add Kubernetes pod metadata, AWS region, deployment version, team ownership. This requires lookups against a metadata service during ingestion.
- Normalization: different services log timestamps in different formats (ISO 8601, Unix epoch, custom). Normalize to a single format. Map varying log levels (WARN vs. WARNING, FATAL vs. CRITICAL).
- Kafka as the ingestion buffer: agents ship to Kafka topics, and downstream consumers (indexers) read from Kafka at their own pace. Kafka absorbs traffic spikes and decouples agents from indexers.

**Interviewer follow-up**: "You're using schema-on-write with Elasticsearch. A team deploys a new service that logs 200 unique JSON fields per event. Each field creates an inverted index entry. Your cluster's mapping count explodes, and indexing slows to a crawl. This is the 'mapping explosion' problem. How do you prevent it?"

**Interviewer follow-up**: "Your ingestion pipeline enriches logs with Kubernetes metadata (pod name, node, namespace). But the metadata service has a 50ms latency per lookup. At 2M events/sec, that's 2M lookups/sec. How do you make enrichment fast enough?"

### 3. Storage Engine Design

Think about: The storage engine must handle 5 TB/day of writes, support fast full-text search over recent data, and gracefully age data through hot/warm/cold tiers. This is where inverted indexes, columnar storage, and object storage each play a role.

Consider:
- Inverted indexes (Elasticsearch): for each unique term in the log, maintain a posting list of document IDs that contain it. Searching "timeout" finds all logs containing that word in milliseconds. But building inverted indexes is CPU-intensive and storage-heavy (~30-50% overhead).
- Label-based indexing (Loki): index only a small set of labels (service, level, environment). Store log lines as compressed chunks keyed by label set + time range. Full-text search requires scanning chunks — slower per query but vastly cheaper to store and ingest.
- Time-based partitioning: partition data by time (hourly or daily indexes/chunks). Queries always include a time range, so the engine only scans relevant partitions. Old partitions can be moved to cheaper storage.
- Hot-warm-cold tiering: hot tier (SSD, last 7 days) for fast queries on recent data. Warm tier (HDD, 8-30 days) for slower but still searchable data. Cold tier (S3/GCS, 31-365 days) for archived logs that require batch scan to query.
- Compression: logs are highly compressible (repetitive structure, common keywords). Zstd or LZ4 compression achieves 10:1 ratios. Compression reduces storage cost and I/O, at the expense of CPU during read.
- Retention and deletion: dropping old data must be cheap. Time-based partitions make this easy — delete the entire partition (drop an index, delete a chunk) rather than scanning and deleting individual records.

**Interviewer follow-up**: "Your Elasticsearch cluster has 7 days of hot data: 35 TB raw, stored in inverted indexes. Each day, you create a new index and delete the 8-day-old index. But creating a new index while deleting an old one causes a performance dip — the cluster is doing heavy I/O for both. How do you smooth this out?"

**Interviewer follow-up**: "A user queries for a specific trace_id across the last 30 days. In the hot tier (Elasticsearch), this is fast — the inverted index finds it immediately. In the cold tier (S3), this requires scanning compressed chunks. How do you make cross-tier queries seamless to the user?"

### 4. Query and Search Engine

Think about: Engineers need to search 10 TB of logs quickly. Queries range from simple (show me all ERROR logs from the payments service in the last hour) to complex (find all logs containing "timeout" where latency > 500ms, grouped by service, over the last 7 days). The query engine must distribute execution across shards and merge results.

Consider:
- Full-text search: inverted indexes map terms to documents. Boolean queries (`"timeout" AND service:payments AND NOT level:debug`) combine posting lists with set intersection/union.
- Field-level filtering: structured fields (service, level, trace_id) are indexed as keyword fields for exact matching. Numeric fields (latency, status_code) support range queries.
- Time-range filtering: the most important optimization. Every query has a time range. The engine skips all partitions outside the range, reducing the search space by orders of magnitude.
- Distributed query execution (scatter-gather): data is sharded across nodes. The query coordinator sends the query to all relevant shards, each shard executes locally, and the coordinator merges results. Elasticsearch does this with its coordinating node pattern.
- Aggregations: "count of errors per service per minute for the last 6 hours" requires scanning and grouping across shards. Heavy aggregations can overwhelm the cluster.
- Query cost estimation: some queries are cheap (filter by trace_id with an inverted index hit) and some are catastrophic (regex scan across 30 days of unindexed data). How do you protect the cluster from expensive queries?

**Interviewer follow-up**: "A user runs a wildcard query across all logs from the last 30 days. This bypasses the inverted index and requires a full scan of every log line. It will consume enormous I/O and CPU. How do you handle queries that could take down the cluster?"

**Interviewer follow-up**: "During a production incident, 500 engineers simultaneously open the log dashboard and run queries against the last 15 minutes of data. How do you handle this query thundering herd without degrading ingestion performance?"

### 5. Real-Time Alerting and Streaming

Think about: Beyond search, the system must detect patterns in log streams as they arrive — before they are indexed. An error rate spike in the payments service should trigger an alert within seconds, not minutes.

Consider:
- Stream processing on the ingestion path: tap the Kafka ingestion stream and run pattern detectors in parallel with indexing. Alert evaluation happens on the live stream, not by querying stored data.
- Alert types: threshold (error count > 100 in 5 minutes), anomaly detection (error rate 3x above baseline), pattern match (log contains "OOMKilled"), absence detection (no heartbeat log from service X in 10 minutes)
- Windowed aggregation: count errors per service in tumbling or sliding windows. Requires stateful stream processing (Kafka Streams, Flink, or custom).
- Alert deduplication: the same root cause produces thousands of matching log lines. Without deduplication, the on-call engineer receives 1,000 alerts. Group related alerts by service + error pattern + time window.
- Notification routing: route alerts to the right team via PagerDuty, Slack, email based on service ownership. Escalation policies for unacknowledged alerts.
- Alert fatigue: too many alerts and teams ignore them all. Allow teams to set their own alert thresholds and silence rules.

**Interviewer follow-up**: "Your alerting system detects a spike in errors from the payments service and fires an alert. But the spike was caused by a 30-second blip in a downstream dependency that self-resolved. This is a false alarm. How do you reduce false positives without increasing alert latency?"

**Interviewer follow-up**: "You run alert evaluation on the Kafka stream. But Kafka consumers can lag — if the alerting consumer falls 5 minutes behind, alerts are delayed by 5 minutes. During an incident, this is unacceptable. How do you ensure alert freshness?"

### 6. Multi-Tenancy and Cost Control

Think about: In a large organization, hundreds of teams share the log aggregation platform. Some teams generate 100x more logs than others. Without controls, one noisy team can consume all the storage budget and degrade query performance for everyone.

Consider:
- Per-team quotas: limit ingestion rate (GB/day) and storage (retained days) per team or service. What happens when a team exceeds their quota — drop logs, sample, or alert the team?
- Log sampling: not every log needs to be indexed. Head sampling: keep 100% of ERROR/WARN, 10% of INFO, 1% of DEBUG at ingestion time. Tail sampling: keep all logs from requests that failed or exceeded latency thresholds (requires buffering until request completion is known).
- Storage tiering by importance: ERROR logs go to hot tier for 30 days. DEBUG logs go directly to cold tier (or are dropped after 3 days). This reduces hot storage cost by 60-70%.
- Chargeback: show each team their storage and compute usage. Teams that see their costs are motivated to adopt structured logging, reduce debug verbosity, and fix noisy services.
- Index-time vs. query-time cost allocation: with schema-on-write, ingestion is expensive (CPU for indexing). With schema-on-read, queries are expensive (CPU for scanning). Different cost models incentivize different behaviors.
- Data isolation: in a multi-tenant cluster, can Team A's heavy query affect Team B's query performance? Resource isolation via dedicated query pools, or fair-share scheduling.

**Interviewer follow-up**: "A team deploys a bug that causes their service to log 10x more than normal — they go from 50 GB/day to 500 GB/day overnight. This overwhelms their quota and starts affecting cluster performance. How do you detect and mitigate this automatically?"

**Interviewer follow-up**: "You implement tail sampling: keep all logs from failed requests. But to determine if a request failed, you need to wait for the final log line (which contains the status code). This means you buffer all logs for a request until it completes. Some requests take 30 seconds. How much memory does this buffering require at 2M events/sec?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Schema-on-write (Elasticsearch) vs. schema-on-read (Loki)** — Schema-on-write pre-indexes all fields at ingestion, making queries fast but ingestion CPU-heavy and storage-expensive (inverted indexes add 30-50% overhead). Schema-on-read stores compressed log chunks with minimal indexing, making ingestion cheap and storage efficient, but full-text queries require scanning compressed data. Elasticsearch excels when you need fast ad-hoc queries over arbitrary fields. Loki excels when you have well-defined labels and care about cost at scale. Most large deployments use both: Elasticsearch for critical production logs, Loki for high-volume debug/access logs.

2. **Full-text indexing vs. label-based indexing** — Inverted indexes let you search for any term in any field instantly, but they are expensive to build (CPU at ingestion) and store (posting lists, term dictionaries). Label-based indexing (Loki's approach) indexes only a handful of labels (service, level, namespace) and stores everything else as compressed text. Searching a non-label field requires scanning chunks. The sweet spot: index high-cardinality fields you query frequently (trace_id, request_id) and leave the rest for scan-based search.

3. **Centralized Kafka buffer vs. direct agent-to-indexer shipping** — Kafka between agents and indexers decouples ingestion from indexing: agents write to Kafka at whatever rate they produce, indexers consume at their own pace. This absorbs traffic spikes and allows indexer maintenance without log loss. The trade-off: Kafka adds latency (milliseconds to seconds), operational complexity (another cluster to manage), and cost. For smaller deployments (<1 TB/day), direct shipping from agents to indexers with local disk buffering at the agent may suffice.

4. **Hot-warm-cold tiering vs. single-tier with compaction** — Tiering optimizes cost by matching storage medium to access pattern: recent data on SSD, older data on HDD, archival on object storage. But tiering adds operational complexity: data migration jobs, cross-tier query routing, different performance characteristics per tier. An alternative: a single tier with aggressive compaction and compression, accepting that query performance degrades gradually with age. Loki uses this simpler model; Elasticsearch typically requires explicit tiering at scale.

5. **Alerting on the stream vs. alerting by polling stored data** — Stream-based alerting (evaluate patterns on the Kafka stream) detects issues within seconds. Poll-based alerting (run queries against the index every N minutes) is simpler to implement but has higher latency (the polling interval). Stream-based alerting requires stateful stream processing and can miss events if the consumer lags. Poll-based alerting benefits from the full power of the query engine (aggregations, joins). Most production systems use stream-based for latency-sensitive alerts and poll-based for complex analytical alerts.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs the log shipping agent with local buffering, at-least-once delivery, and backpressure handling
- [ ] Chooses between schema-on-write and schema-on-read with clear justification and trade-off analysis
- [ ] Uses Kafka (or equivalent) as an ingestion buffer to decouple collection from indexing
- [ ] Designs the storage engine with time-based partitioning and hot-warm-cold tiering
- [ ] Explains inverted indexes for full-text search and their cost implications
- [ ] Addresses distributed query execution with scatter-gather across shards and time-range pruning
- [ ] Designs real-time alerting on the ingestion stream with windowed aggregation and alert deduplication
- [ ] Handles multi-tenancy with per-team quotas, log sampling strategies, and cost visibility
- [ ] Protects the cluster from expensive queries (wildcard scans, unbounded time ranges) with query guards
- [ ] Considers operational concerns: agent fleet management, index lifecycle, cross-tier query routing, capacity planning

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Schema-on-read (Loki) vs. schema-on-write (Elasticsearch) is the fundamental architectural fork — each optimizes for a different cost/performance trade-off.** Elasticsearch pre-builds inverted indexes at ingestion time: every field value is tokenized, analyzed, and added to posting lists. This makes queries like `"NullPointerException" AND service:payments` resolve in milliseconds via index intersection. But building these indexes costs 2-4x the raw data in CPU and 1.3-1.5x in storage. Loki skips full-text indexing entirely: it stores compressed log chunks keyed by label combinations (service + level + namespace) and a time range. A query for "NullPointerException" requires decompressing and scanning all chunks matching the label filter in the time range. Loki ingestion is 5-10x cheaper, storage is 3-5x cheaper, but non-label queries are 10-100x slower. The lesson: if your logs are well-structured with consistent labels, Loki's model dominates on cost. If your engineers need ad-hoc grep-like search over arbitrary fields, Elasticsearch's upfront investment pays off in query speed.
   - *Pattern Tags*: [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines (LSM trees, inverted indexes)]], [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems (full-text indexing)]], Scaling Writes, Scaling Reads

2. **Inverted indexes provide fast full-text search but are expensive to build and store — understanding their mechanics is essential to log system design.** An inverted index maps every unique term to a sorted list of document IDs (posting list). Searching for "timeout" returns the posting list for that term — a sorted integer array that can be intersected with other posting lists using merge algorithms. Elasticsearch builds inverted indexes per Lucene segment (immutable, periodically merged via compaction). The cost: for 5 TB/day of logs, the inverted index adds 1.5-2.5 TB/day of index data. High-cardinality fields (trace_id with billions of unique values) create enormous term dictionaries and posting lists. Loki's insight: skip the inverted index for log content, index only low-cardinality labels (~50K unique label combinations), and accept slower queries. This is the same trade-off as column-store indexes vs. full table scans in analytical databases.
   - *Pattern Tags*: [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing (inverted indexes, B-trees)]], [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems (posting lists, term dictionaries)]], Scaling Reads

3. **Hot-warm-cold storage tiering matches data access patterns to storage cost — recent logs on SSD, older logs on HDD, archived to object storage.** The insight: 95% of log queries target the last 24 hours, and 99% target the last 7 days. By placing the last 7 days on SSDs (~$0.10/GB/month), days 8-30 on HDDs (~$0.03/GB/month), and 31-365 days on S3 (~$0.023/GB/month), you reduce storage cost by 60-70% compared to all-SSD. Elasticsearch implements this with Index Lifecycle Management (ILM): new indexes land on hot nodes, age into warm nodes (force-merge to reduce segments, shrink replicas), and eventually freeze on cold nodes backed by searchable snapshots on S3. The operational challenge: cross-tier queries must be transparent to users. A query spanning "last 30 days" hits hot + warm + cold tiers. The query engine must parallelize across tiers and merge results, hiding the performance difference.
   - *Pattern Tags*: [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines (tiered storage, compaction)]], [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage (cold tier archival)]], Scaling Reads

4. **Log sampling is not optional at scale — not every debug log needs to be indexed, and the sampling strategy determines your cost/observability trade-off.** Head sampling decides at ingestion time: keep 100% of ERROR, 10% of INFO, 1% of DEBUG. Simple, cheap, but you lose 99% of debug context for incidents that are discovered after the fact. Tail sampling waits until a request completes: if the request failed or was slow, keep all its logs (all levels); if it succeeded normally, keep only ERROR/WARN. Tail sampling preserves debug context for the requests you care about but requires buffering all logs for every in-flight request until it completes (at 2M events/sec with 5-second average request duration, that's ~10M buffered events, ~5 GB in memory). Datadog uses a combination: head sampling at the agent for volume reduction, tail sampling at the backend for high-value request preservation. The key decision: sample at the agent (reduces network bandwidth) or at the pipeline (more context for tail sampling but higher bandwidth).
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (ingestion throttling)]], [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (windowed buffering)]], Scaling Writes

5. **Structured logging (JSON) vs. unstructured logging (free text) determines your entire downstream pipeline cost and query capability.** With structured logs (`{"level":"error","service":"payments","latency_ms":523,"trace_id":"abc"}`), the ingestion pipeline can directly extract fields without regex parsing, field-level indexes are built automatically, and queries like `service:payments AND latency_ms:>500` execute via index lookups. With unstructured logs (`2024-01-15 12:03:45 ERROR payments - request timeout after 523ms`), the pipeline must apply Grok patterns or regex to extract fields (CPU-expensive, brittle, requires per-service maintenance), full-text search is the only query mechanism, and field-level filtering is impossible without parsing. At scale, the cost difference is stark: structured log ingestion can be 3-5x faster because parsing is trivial. The migration path: enforce structured logging for new services via a logging SDK, convert legacy unstructured logs at the agent level using a parsing sidecar, and accept that some services will always produce unstructured logs.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (schema enforcement)]], [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems (field-level indexing)]], Scaling Writes

6. **The "grep at scale" problem: searching 10 TB of logs in real-time requires distributed query execution with scatter-gather across shards, and time-range pruning is the single most important optimization.** When a user searches for "OOMKilled" across 7 days of data (35 TB raw), the query engine must: (a) determine which shards/partitions overlap the time range, (b) fan out the query to those shards in parallel (scatter), (c) each shard searches its local inverted index or scans its local chunks, (d) the coordinator merges results from all shards (gather), applying sorting and pagination. Without time-range pruning, a query touches all data. With hourly partitions, a "last 1 hour" query touches 1/168th of the 7-day hot data. Elasticsearch implements this with time-based indices (one index per hour or day) and the coordinating node skips indices outside the query's time range entirely. The scatter-gather pattern is the same one used by Google's Dremel (BigQuery) and every distributed analytical database — the innovation in log systems is making it work with sub-second latency on semi-structured text data.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning (time-based sharding)]], [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing (scatter-gather)]], Scaling Reads

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]] — LSM trees (Elasticsearch's Lucene segments), inverted indexes, compaction strategies
  - [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] — inverted indexes, B-trees for field-level indexes, term dictionaries and posting lists
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — time-based partitioning for log indexes, tenant-based sharding for multi-tenancy
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — real-time alert evaluation on log streams, windowed aggregations
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — sharding log indexes across nodes, replication for durability
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — Kafka as the ingestion buffer between agents and indexers
  - [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems]] — Elasticsearch internals, inverted index construction, distributed search
  - [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage]] — S3/GCS as the cold tier for archived logs
- **Related exercises**:
  - [[13_realtime_analytics|Design: Real-Time Analytics Dashboard]] — similar ingestion pipeline challenges, different storage and query optimization
  - [[10_distributed_task_queue|Design: Distributed Task Queue]] — log-driven debugging of failed tasks, log correlation with task execution
  - [[05_notification_system|Design: Notification System]] — alert notification routing and delivery shares patterns with log alerting
- **systems-forge modules**:
  - Inverted indexes — the core data structure for full-text log search
  - Hash maps — label-to-chunk mapping, field value lookups, agent routing tables
  - Tries — prefix matching for log field autocomplete and wildcard query optimization
  - Skip lists — efficient sorted iteration over posting lists during query execution
