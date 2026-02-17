# Design: Ad Click Aggregator

## Brief

Design the backend system that ingests billions of ad click and impression events per day, aggregates them in near-real-time, and serves analytics queries to advertisers. Think Google Analytics for ads, Meta Ads Manager, or Twitter's ad analytics — systems where an advertiser publishes a campaign at 9 AM and checks their dashboard at 9:05 AM to see click-through rates, cost-per-click, and conversion counts updating in real-time.

## Before You Begin

Spend 5 minutes thinking about:
- At 200 billion events per day (~2.3M events/second), what happens if you try to write every event to a relational database? Why do you need a different approach?
- What's the difference between "exact" and "approximate" counting at this scale? When is approximate good enough, and when must you be exact (hint: billing)?
- A single viral ad campaign might generate 10M clicks per minute. How is this different from a steady stream of 2.3M diverse events/second? (This is the hot shard problem.)
- What's the relationship between freshness and accuracy? Can you show advertisers slightly stale but accurate data, or do they need slightly inaccurate but fresh data?
- Why do ad analytics systems pre-aggregate into minute-level buckets instead of storing raw events for real-time queries?

## Requirements

### Functional Requirements
1. Ingest click, impression, and conversion events from ad-serving infrastructure across web and mobile surfaces
2. Deduplicate events — the same click must not be counted twice even if the client retries
3. Aggregate events into time-bucketed counters (per-minute, per-hour, per-day) grouped by dimensions: campaign_id, ad_group_id, ad_id, geo, device_type, placement
4. Serve advertiser dashboard queries with <30 second data freshness (event occurs → visible on dashboard)
5. Support ad-hoc analytics queries: "show me CTR by geo for campaign X over the last 7 days"
6. Provide billing-grade exact counts for cost computation (advertisers are charged per click/impression)
7. Detect and filter invalid clicks (bots, click fraud) before counting toward billing

### Non-Functional Requirements
- **Throughput**: 200B+ events/day (~2.3M events/second sustained, 5M/sec peak)
- **Freshness**: <30 seconds from event occurrence to dashboard visibility for pre-aggregated metrics
- **Accuracy**: Exact counting for billing; approximate counting (±1%) acceptable for real-time dashboard display
- **Availability**: 99.95% for the ingestion pipeline (dropped events = lost revenue data), 99.9% for the query API
- **Durability**: Zero event loss after acknowledgment — every billable event must be counted
- **Query latency**: <2 seconds for dashboard queries over recent data, <10 seconds for 30-day historical queries

### Out of Scope
- Ad serving and targeting (the system that decides which ad to show)
- Creative asset management
- Campaign management UI
- Attribution modeling (multi-touch attribution, view-through conversions)
- Real-time bidding (RTB) infrastructure

## Scale Parameters

- **Events per day**: ~200B (impressions dominate; clicks are ~1-3% of impressions; conversions are ~0.1% of clicks)
- **Events per second**: ~2.3M sustained, ~5M at peak (morning hours in major markets)
- **Unique campaigns**: ~10M active campaigns
- **Unique ad creatives**: ~50M
- **Dimensions per event**: ~15 key-value pairs (campaign_id, ad_id, geo, device, OS, browser, placement, publisher, format, etc.)
- **Unique dimension combinations (cardinality)**: ~1B+ (this is why you can't use a simple counter per combination)
- **Active advertisers querying dashboards**: ~500K DAU, generating ~5M queries/day
- **Raw event size**: ~500 bytes (JSON with all dimensions, timestamp, user signals)
- **Raw daily data volume**: ~100TB uncompressed, ~10TB compressed
- **Hot campaigns**: Top 1,000 campaigns generate ~30% of all events (hot shard problem)

## Design Sections

### 1. Event Ingestion Pipeline

Think about: At 2.3M events/second, the ingestion layer must absorb massive write throughput, provide back-pressure during spikes, and guarantee no event loss. This is a classic high-throughput streaming ingestion problem — but with the additional constraint that every event has financial implications (advertisers are billed per click).

Consider:
- Stateless ingest API servers behind a load balancer. Events arrive as HTTP POST batches (ad SDKs batch 50-200 events per request) or as Kafka-compatible streams from internal ad-serving infrastructure.
- Kafka as the durable ingestion buffer: partition by `ad_id` or `campaign_id` to co-locate related events for downstream aggregation. How many partitions? (At 2.3M events/sec with ~50K events/sec per partition, you need ~50-100 partitions minimum.)
- Event schema validation and enrichment at ingest: add server-side timestamp, resolve geo from IP, normalize device/browser strings, attach metadata from the campaign configuration cache.
- Back-pressure: when Kafka consumer lag exceeds thresholds, rate-limit the ingest API. Which traffic do you shed first? (Impression events before click events — clicks have higher billing value.)
- Deduplication: the same event may be sent multiple times due to client retries or network duplicates. Each event carries an `event_id` (UUID). Deduplicate using a Bloom filter or a sliding-window dedup set in the stream processor.

**Interviewer follow-up**: "A major advertiser launches a Super Bowl ad. In the 30 seconds after the ad airs, your system receives 50M impression events — a 20x spike. Your Kafka cluster is sized for 5M events/second peak. How do you handle this burst without dropping events?"

**Interviewer follow-up**: "Your deduplication uses a Bloom filter with a 1-hour window. An event arrives 2 hours after the original (the client was offline and buffered). The Bloom filter has rotated — the duplicate passes through. How do you handle late duplicates without keeping an unbounded dedup set?"

### 2. Stream Processing and Real-Time Aggregation

Think about: Raw events are too voluminous to query directly. The core of the system is a stream processing layer (Flink, Kafka Streams, or Spark Streaming) that aggregates raw events into pre-computed counters in near-real-time. This is where the 30-second freshness SLA is met or missed.

Consider:
- Tumbling windows: aggregate events into 1-minute buckets. For each (campaign_id, ad_id, geo, device_type, minute) combination, maintain counters: impression_count, click_count, conversion_count, total_spend.
- Watermarks and late data: events arrive out of order. A watermark tracks "all events up to timestamp T have arrived." Events arriving after the watermark (late events) must either update existing aggregates or be buffered for the next window. How much lateness do you tolerate before dropping?
- Exactly-once semantics: Flink provides exactly-once via checkpointing (Chandy-Lamport snapshots). The sink (database write) must be idempotent — writing the same aggregate twice for the same (dimensions, minute) should produce the same result (use upsert/merge semantics, not blind insert).
- Hot key handling: a viral campaign generates disproportionate event volume, creating a hot partition in Kafka and a hot key in the stream processor. Split the hot key across multiple sub-partitions (add a random salt to the key), aggregate per sub-partition, then merge in a second stage.
- Checkpoint interval vs. recovery time: Flink checkpoints every 30 seconds. On failure, replay from the last checkpoint. More frequent checkpoints reduce data replayed but increase I/O overhead.

**Interviewer follow-up**: "Your Flink job aggregates by (campaign_id, minute). One campaign generates 10M events/minute — 10x more than any other. This single key causes one Flink subtask to use 10x the memory and CPU of others, creating a straggler. How do you handle this hot key without changing your partitioning scheme?"

**Interviewer follow-up**: "An event arrives with a timestamp 5 minutes in the past (the user's device clock was wrong, or network buffering). The 1-minute window for that timestamp was already closed, aggregated, and written to the OLAP database. How do you incorporate this late event without recomputing the entire window?"

### 3. OLAP Storage and Query Engine

Think about: Aggregated data lands in an OLAP database optimized for analytical queries — fast scans over time ranges with GROUP BY on dimensions. This is where advertiser dashboard queries are served. The choice of OLAP engine (ClickHouse, Apache Druid, Apache Pinot, Google BigQuery) defines query performance.

Consider:
- Schema design: a pre-aggregated table with columns `(minute_bucket, campaign_id, ad_id, geo, device_type, impressions, clicks, conversions, spend)`. Each row is an aggregate for one dimension combination per minute.
- Column-oriented storage: OLAP queries scan few columns (e.g., just `clicks` and `impressions` to compute CTR) across many rows. Column stores compress well and avoid reading unused columns.
- Partitioning: partition by time (day or hour) and sort by campaign_id within each partition. This makes advertiser queries ("my campaign, last 7 days") efficient — they scan only relevant partitions and use sorted access within them.
- Rollup strategy: 1-minute granularity for the last 24 hours, 1-hour granularity for the last 30 days, 1-day granularity for historical data (13 months). A background job computes hourly and daily rollups from minute-level data.
- Materialized views: for the most common query patterns (campaign-level daily summary, ad-group-level hourly breakdown), pre-compute materialized views that avoid scanning the full minute-level table.
- Query federation: recent data (<24h) is queried from the real-time OLAP store; historical data (>24h) may be queried from a cheaper cold store (Parquet files on S3, queried via Presto/Trino).

**Interviewer follow-up**: "An advertiser queries 'show me hourly click counts for all 500 ads in campaign X over the last 30 days.' That's 500 ads × 720 hours = 360,000 data points. What's the query plan, and how do you serve this in under 2 seconds?"

**Interviewer follow-up**: "Your 1-minute aggregation has 1B+ unique dimension combinations. Even with column storage and compression, the minute-level table is massive. How do you decide which dimension combinations to pre-aggregate versus which to compute on-the-fly from raw data?"

### 4. Exactly-Once Counting and Billing Pipeline

Think about: Advertisers are charged per click (CPC) or per thousand impressions (CPM). The billing pipeline must produce exact counts — approximate counting that works for dashboards is unacceptable for invoicing. A 0.1% error on $1B in ad spend is $1M in revenue discrepancy.

Consider:
- Two parallel paths: a "fast path" for real-time dashboards (approximate, <30s freshness) and a "slow path" for billing (exact, reconciled daily). The fast path uses stream processing with at-least-once semantics and approximate deduplication. The slow path uses batch processing (Spark) with full deduplication and reconciliation.
- Event deduplication for billing: the batch pipeline reads the full event log from Kafka (or the archived raw events in S3), sorts by event_id, and removes exact duplicates. This is the authoritative count.
- Reconciliation: compare the real-time aggregated counts against the batch-computed counts. Discrepancies above a threshold trigger alerts. Common causes: late-arriving events, deduplication differences, clock skew.
- Invalid click filtering: bot detection, click fraud detection, and invalid traffic (IVT) filtering happen before billing counts are finalized. The IVT filter runs as a batch job that analyzes click patterns (IP frequency, user-agent anomalies, click timing distributions) and marks fraudulent events.
- Ledger: the billing ledger records exact counts per campaign per day, the CPC/CPM rate, and the computed charge. Like payment systems, the ledger is append-only and immutable.

**Interviewer follow-up**: "Your real-time pipeline shows 1,000,000 clicks for a campaign today. The batch reconciliation pipeline runs at midnight and computes 998,500 clicks (after deduplication and IVT filtering). You've already shown the advertiser 1,000,000 on their dashboard. How do you handle the correction?"

**Interviewer follow-up**: "A sophisticated click fraud ring generates clicks from residential IPs with realistic user-agent strings and human-like click timing. Your automated IVT filter doesn't catch them. The advertiser disputes $50K in charges. What data do you provide the investigation team to analyze the dispute?"

### 5. Hot Shard Problem and Skew Mitigation

Think about: A small number of campaigns (Super Bowl ads, major product launches, viral content) generate a disproportionate share of events. When your stream processor partitions by campaign_id, these hot campaigns create data skew — one partition processes 100x the volume of others, creating a bottleneck.

Consider:
- Detection: monitor per-partition event rates in real-time. A partition exceeding 5x the median rate is "hot."
- Splitting hot keys: when a campaign is detected as hot, temporarily split its events across N sub-partitions by appending a random salt (0-9) to the campaign_id. Each sub-partition aggregates independently. A second-stage aggregator merges the N sub-aggregates per minute bucket.
- Pre-splitting known hot keys: for predictable hot events (Super Bowl, Black Friday), pre-configure hot campaigns to use split partitions before the event starts.
- Adaptive parallelism: dynamically increase the number of Flink subtasks for hot partitions without restarting the entire job (Flink's rescaling capability).
- Count-Min Sketch for approximate Top-K: maintain a Count-Min Sketch (a probabilistic data structure) over the event stream to identify the top-K hottest campaigns in real-time. Use this to trigger automatic hot-key splitting.

**Interviewer follow-up**: "You split hot campaign X across 10 sub-partitions. An advertiser queries 'clicks for campaign X in the last 5 minutes.' The data is spread across 10 sub-aggregates in the OLAP store. How does the query engine know to merge these sub-aggregates transparently?"

**Interviewer follow-up**: "Your Count-Min Sketch identifies that campaign Z is hot (5M events/min). You split it across 10 sub-partitions. Two minutes later, the spike ends and campaign Z returns to normal volume (50K events/min). How do you un-split without losing or double-counting events during the transition?"

### 6. Advertiser Query Interface and Freshness Guarantees

Think about: Advertisers expect a dashboard that shows campaign performance updating in near-real-time. The query API must handle diverse queries — from simple "total clicks today" to complex "CTR by geo and device type for the last 7 days" — all within latency budgets. The freshness SLA (<30 seconds) means the query result must reflect events that occurred no more than 30 seconds ago.

Consider:
- Query API: RESTful API for dashboard queries. Common patterns: time-range aggregation, GROUP BY on 1-3 dimensions, filtering by campaign/ad/geo, comparison across time periods.
- Freshness tracking: each query response includes a `data_freshness_timestamp` indicating the latest event timestamp reflected in the results. If the stream processing pipeline has lag, the freshness timestamp falls behind, and the dashboard shows a "data delayed" indicator.
- Caching strategy: advertiser dashboards auto-refresh every 30-60 seconds. Cache query results with a 15-second TTL to avoid redundant OLAP queries for the same dashboard panel. Invalidate when new minute-bucket data arrives.
- Pre-computed dashboard views: for the default dashboard view (campaign-level daily summary), maintain a continuously updated materialized view. Ad-hoc queries (custom dimension breakdowns) hit the full OLAP table.
- Rate limiting: per-advertiser query rate limits to prevent large advertisers with automated reporting tools from overwhelming the query engine.
- Stitching fresh and historical data: a query spanning "last 7 days" reads 6 days from hourly rollups and the current day from minute-level data. The query engine must transparently stitch these two sources.

**Interviewer follow-up**: "Your stream processing pipeline has 2 minutes of lag due to a Kafka broker failure. Advertisers see dashboards with data that's 2 minutes stale instead of the normal 30 seconds. How do you communicate this to advertisers, and what's your recovery strategy to burn down the lag?"

**Interviewer follow-up**: "An advertiser runs an automated reporting tool that queries your API 10,000 times per hour for granular per-ad breakdowns. This single advertiser consumes 20% of your query cluster's capacity. How do you handle this without degrading performance for other advertisers?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Pre-aggregation vs. raw event queries** — Pre-aggregating into minute-level buckets during stream processing makes dashboard queries fast (scan pre-computed counters, not billions of raw events) but commits to specific dimension combinations at processing time. If an advertiser later wants a breakdown by a dimension that wasn't pre-aggregated (e.g., browser version), you must fall back to scanning raw events. The production answer: pre-aggregate the top 10-15 most common dimension combinations, store raw events in cheap object storage (S3/GCS) for ad-hoc queries via Presto/Spark.

2. **Exact counting vs. approximate counting for dashboards** — Exact counting requires full deduplication, which is expensive at 2.3M events/second (maintaining a dedup set of all event_ids seen in the last hour is ~1TB of state). Approximate counting with Bloom filter-based dedup (0.1% false positive rate) is dramatically cheaper and provides 99.9% accuracy — more than sufficient for a real-time dashboard. The billing pipeline uses exact counting via batch reconciliation. This "two-path" architecture (fast+approximate for display, slow+exact for billing) is how Google and Meta operate.

3. **Stream processing framework: Flink vs. Kafka Streams vs. Spark Structured Streaming** — Flink provides true streaming with event-time semantics, exactly-once via Chandy-Lamport checkpoints, and mature watermark handling — ideal for this use case. Kafka Streams is lighter-weight and embedded (no separate cluster) but lacks Flink's advanced windowing and state management. Spark Structured Streaming is batch-oriented (micro-batching), which struggles to meet the 30-second freshness SLA. At Google/Meta scale, custom in-house stream processors (MillWheel, Stylus) are used, but Flink is the production standard for everyone else.

4. **OLAP database choice: ClickHouse vs. Druid vs. Pinot** — ClickHouse offers the fastest single-node query performance with excellent compression and is the most developer-friendly. Druid excels at real-time data ingestion with low-latency queries and is designed for the exact "real-time analytics" use case. Pinot (developed at LinkedIn, used at Uber) offers similar capabilities to Druid with better upsert support. All three work; the choice often depends on operational expertise and cloud vs. self-hosted preference.

5. **Hot shard mitigation: reactive splitting vs. pre-provisioned capacity** — Reactive splitting (detect hot key, split on the fly) adapts to unpredictable spikes but adds complexity (transition logic, merge queries). Pre-provisioned over-partitioning (always use 100 sub-partitions per campaign) wastes resources for the 99.9% of campaigns that don't need it. The hybrid: pre-split the top 1,000 campaigns (known heavy hitters), reactively split when unknown campaigns spike.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs a Kafka-based ingestion pipeline with specific partition count, replication, and back-pressure strategy
- [ ] Uses a stream processing framework (Flink) with tumbling windows for minute-level pre-aggregation
- [ ] Explains exactly-once semantics: idempotent sinks + Flink checkpointing, not just "Kafka guarantees it"
- [ ] Addresses the hot shard problem with a concrete mitigation strategy (key splitting, two-stage aggregation)
- [ ] Separates the fast path (real-time, approximate) from the slow path (batch, exact for billing)
- [ ] Chooses an OLAP database with justification (column-oriented, time-partitioned, high scan throughput)
- [ ] Designs a rollup strategy (1-min → 1-hour → 1-day) with specific retention periods
- [ ] Handles late-arriving events with watermarks and a grace period, not just dropping them
- [ ] Addresses event deduplication with a specific mechanism (Bloom filter, sliding window dedup set)
- [ ] Discusses the freshness SLA and how each pipeline stage contributes to end-to-end latency

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The system has two fundamentally different accuracy requirements — dashboard display and billing — and the architecture must serve both with separate pipelines.** The real-time dashboard path uses stream processing (Flink) with at-least-once delivery and approximate deduplication (Bloom filters) to achieve <30-second freshness. It shows advertisers a number that's ~99.9% accurate. The billing path uses a nightly batch job (Spark) that reads the full event log from object storage, performs exact deduplication (sort by event_id, remove duplicates), applies invalid traffic filtering, and computes authoritative counts. The nightly batch is the "source of truth" for invoicing. Any discrepancy between real-time and batch is corrected in the billing system. This dual-path architecture is exactly how Google Ads, Meta Ads, and Amazon Advertising operate — no one trusts stream-processed counts for financial reconciliation.
   - *Pattern Tags*: Scaling Writes, Multi-Step Processes, [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (exactly-once)]], [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing (reconciliation)]]

2. **The hot shard problem is the single biggest operational challenge in ad click aggregation — and the solution is two-stage aggregation with key salting.** When a Super Bowl ad generates 10M clicks/minute, a stream processor partitioned by campaign_id sends all 10M events to one subtask. That subtask's memory and CPU spike while others sit idle. The fix: append a random salt (0-N) to the campaign_id before partitioning, so events for the hot campaign spread across N subtasks. Each subtask produces a partial aggregate. A second-stage processor groups by the original (unsalted) campaign_id and merges the partial aggregates. This is the same "combiner" pattern used in MapReduce — partial aggregation before shuffle. The salt factor N can be static (pre-configured for known hot campaigns) or dynamic (detected by a Count-Min Sketch monitoring per-key event rates). Flink's `rebalance()` and custom partitioners support this pattern natively.
   - *Pattern Tags*: Scaling Writes, [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning (skew handling)]], [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (key salting)]]

3. **Pre-aggregation into minute-level time buckets is the bridge between raw event volume and query performance — and the minute boundary creates a natural exactly-once write point.** At 2.3M events/second, storing raw events and querying them directly is infeasible for real-time dashboards. Instead, the stream processor aggregates events into (campaign_id, ad_id, geo, device, minute_bucket) → (impressions, clicks, conversions, spend) counters. A minute-bucket has ~138M events compressed into ~10M aggregate rows (assuming 10M unique dimension combinations per minute). The OLAP database scans these aggregate rows, not raw events. The minute boundary also provides a natural exactly-once checkpoint: when the stream processor finalizes a minute bucket, it writes it to the OLAP database with upsert semantics (INSERT ON CONFLICT UPDATE). If the write is replayed after a failure, the upsert produces the same result — idempotent by construction.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (OLAP, time-bucketing)]], [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines (TSDB concepts)]], Scaling Reads

4. **Count-Min Sketch enables approximate Top-K detection for hot campaigns without maintaining exact per-campaign counters.** A Count-Min Sketch is a probabilistic data structure (a 2D array of counters with d hash functions) that answers "how many events has campaign X generated?" with bounded overcount (never undercount). It uses O(d × w) space regardless of the number of distinct campaigns — typically a few MB for millions of campaigns. Running a Count-Min Sketch in the stream processor detects hot campaigns within seconds (query the sketch for any campaign to get an approximate count). When a campaign exceeds the hot threshold, trigger automatic key salting. The alternative — maintaining exact per-campaign counters — requires O(N) space (N = number of campaigns = 10M) and is slower to query. HyperLogLog is the related structure for cardinality estimation (counting unique users per campaign).
   - *Pattern Tags*: [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing (probabilistic data structures)]], [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (approximate algorithms)]], Scaling Writes

5. **The rollup hierarchy (1-min → 1-hour → 1-day) with tiered retention is the same pattern as time-series databases — and understanding it unlocks both cost efficiency and query performance.** Store 1-minute granularity for 48 hours (~20B rows/day at 10M unique dimension combos per minute × 1440 minutes). Roll up to 1-hour for 30 days (reduce by 60x). Roll up to 1-day for 13 months (reduce by 24x further). Total storage: ~50TB for minute data (rolling 48h), ~25TB for hourly (rolling 30d), ~1TB for daily (13 months). The query engine selects the appropriate granularity based on the query time range: last-hour queries use minute data, last-week queries use hourly data, last-quarter queries use daily data. This is architecturally identical to Prometheus TSDB's compaction tiers and Datadog's rollup strategy — the same TSDB concepts from Module 03 applied to ad analytics.
   - *Pattern Tags*: [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines (compaction, tiered storage)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (rollup strategies)]], Scaling Reads

6. **Event-time processing with watermarks is what makes the 30-second freshness SLA achievable despite out-of-order events — and it's the key differentiator between stream processing and micro-batching.** Events arrive out of order: a click at T=10:00:00 might arrive at the stream processor at T=10:00:05 due to network latency. Flink's watermark mechanism declares "all events with timestamp ≤ W have been seen" and triggers window computation when the watermark passes the window boundary. The watermark is typically set to `max_event_time - allowed_lateness` (e.g., 10 seconds of allowed lateness). Events arriving after the watermark either update a previously emitted result (allowed updates) or are dropped and routed to a "late events" side output for batch reconciliation. The total pipeline latency budget: event emission (0ms) → network to ingest API (~50ms) → Kafka produce/consume (~100ms) → Flink processing + watermark delay (~10-15s) → OLAP write (~200ms) → query availability (~1-2s). Total: ~15-20 seconds, within the 30-second SLA with margin.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (watermarks, event-time)]], [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order (event time vs. processing time)]], Scaling Writes

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — Flink windowed aggregation, watermarks, exactly-once semantics, checkpointing
  - [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing]] — nightly reconciliation pipeline for billing-grade exact counts
  - [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]] — TSDB-style time-partitioned storage, column-oriented compression, LSM trees in OLAP engines
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — Kafka topic partitioning by campaign_id, hot key splitting, OLAP time-based partitioning
  - [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] — inverted indexes in OLAP engines, probabilistic data structures (Count-Min Sketch, Bloom filters)
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — Kafka as the durable ingestion buffer and event log for replay
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — OLAP storage (ClickHouse/Druid/Pinot), rollup strategies, time-partitioned tables
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — per-advertiser query rate limits, ingestion back-pressure
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — query result caching for dashboard auto-refresh, campaign config cache for event enrichment
- **Related exercises**:
  - [[13_realtime_analytics|Design: Real-Time Analytics Dashboard]] — same TSDB + stream processing pipeline, different domain (infrastructure metrics vs. ad events)
  - [[14_log_aggregation|Design: Log Aggregation Pipeline]] — similar high-throughput ingestion, different query patterns (full-text search vs. aggregation)
  - [[15_ab_testing_platform|Design: A/B Testing Platform]] — ad experiments use the same event pipeline for metric computation
  - [[10_distributed_task_queue|Design: Distributed Task Queue]] — batch reconciliation and rollup jobs as scheduled tasks
- **systems-forge modules**:
  - Hash maps — Bloom filter and Count-Min Sketch implementations, deduplication sets
  - Probabilistic data structures — Count-Min Sketch for Top-K, Bloom filters for deduplication, HyperLogLog for unique user counting
  - Merge sort — k-way merge in rollup compaction and batch deduplication
