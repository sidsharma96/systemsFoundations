# Module 07: Building Blocks

## Overview

Every large-scale system is assembled from a small set of recurring components. This module covers the **10 building blocks** that appear in virtually every system design interview and production architecture. The goal is not to memorize definitions — it's to understand *when* to reach for each block, *what breaks* at scale, and *how* they compose together.

Each building block connects backward to theory (Modules 01-06) and forward to design practice (Module 08). When you design a system, you're selecting, configuring, and wiring these blocks together.

## Building Blocks Index

| # | Building Block | Primary Problem Solved | Key Technology Examples |
|---|---------------|----------------------|------------------------|
| [[07_building_blocks/01_load_balancing\|01]] | Load Balancing | Distribute traffic, eliminate SPOFs | Nginx, HAProxy, Envoy, AWS ALB/NLB |
| [[07_building_blocks/02_caching\|02]] | Caching | Reduce latency, reduce DB load | Redis, Memcached, CDN, browser cache |
| [[07_building_blocks/03_message_queues\|03]] | Message Queues | Decouple services, absorb spikes | Kafka, RabbitMQ, SQS, Pulsar |
| [[07_building_blocks/04_databases_at_scale\|04]] | Databases at Scale | Persist data beyond single-node limits | PostgreSQL+PgBouncer, CockroachDB, Vitess |
| [[07_building_blocks/05_api_design\|05]] | API Design | Define service contracts | REST, gRPC, GraphQL, WebSocket, SSE |
| [[07_building_blocks/06_cdns_edge\|06]] | CDNs & Edge | Serve content close to users | Cloudflare, CloudFront, Fastly, Vercel Edge |
| [[07_building_blocks/07_search_systems\|07]] | Search Systems | Full-text search, analytics | Elasticsearch, OpenSearch, Typesense |
| [[07_building_blocks/08_rate_limiting\|08]] | Rate Limiting | Protect services, ensure fairness | Token bucket, sliding window, Redis-based |
| [[07_building_blocks/09_blob_storage\|09]] | Blob Storage | Store/serve large unstructured data | S3, GCS, Azure Blob, MinIO |
| [[07_building_blocks/10_service_mesh\|10]] | Service Mesh | Service-to-service communication | Envoy, Istio, Linkerd, Consul Connect |

## When to Use What — Decision Matrix

Use this matrix when you're in a design interview and need to decide which building blocks to reach for.

### "I need to..." Decision Table

| Problem | Primary Block | Supporting Blocks | Watch Out For |
|---------|--------------|-------------------|---------------|
| Handle 10x traffic spike | Load Balancer + Auto-scaling | Cache, Rate Limiter | Cold start latency, connection draining |
| Reduce read latency from 50ms to 5ms | Cache (Redis/Memcached) | CDN (for static), Read replicas | Cache invalidation, thundering herd |
| Decouple a slow downstream service | Message Queue | Dead letter queue, Rate limiter | Ordering guarantees, consumer lag |
| Scale writes beyond single DB | Database sharding OR write queue | Message queue, Cache | Shard key selection, cross-shard queries |
| Serve static assets globally | CDN | Blob storage, Load balancer | Cache invalidation, origin shield |
| Add full-text search | Search system (Elasticsearch) | Cache, Message queue (for indexing) | Index lag, relevance tuning |
| Protect API from abuse | Rate limiter | Load balancer, Cache | Distributed state, false positives |
| Store/serve large files (images, video) | Blob storage + CDN | Presigned URLs, Message queue (processing) | Multipart upload, cost management |
| Enable real-time updates | WebSocket/SSE + Pub/Sub | Load balancer (sticky sessions), Cache | Connection state, fan-out at scale |
| Coordinate microservices | Service mesh | Load balancer, Message queue | Operational complexity, latency overhead |
| Process data asynchronously | Message queue + Workers | Rate limiter, Dead letter queue | Exactly-once semantics, poison messages |
| Handle payments reliably | Idempotency + WAL/Event log | Message queue, Database (strong consistency) | Double-charge prevention, reconciliation |

### Technology Selection Quick Reference

```
Need simple caching?
├── Single service → Local in-memory (LRU map)
├── Multiple services, <100GB → Redis
├── Multiple services, >100GB → Redis Cluster or Memcached
└── Static content → CDN

Need a message queue?
├── High throughput, replay needed → Kafka
├── Complex routing, low volume → RabbitMQ
├── Serverless / managed → SQS + SNS
└── Exactly-once with workflows → Temporal

Need a database?
├── Relational, <1TB, complex queries → PostgreSQL
├── Relational, >1TB, need sharding → Vitess or CockroachDB
├── Key-value, ultra-low latency → Redis or DynamoDB
├── Time-series → ClickHouse or TimescaleDB
├── Document, flexible schema → MongoDB
└── Graph relationships → Neo4j or Neptune

Need an API protocol?
├── Public API, broad compatibility → REST + JSON
├── Internal microservices → gRPC
├── Client-driven queries → GraphQL
├── Real-time bidirectional → WebSocket
└── Real-time server push → SSE
```

## Named Design Patterns

These **7 recurring patterns** appear across multiple design exercises in [[08_high_level_design/high_level_design|Module 08]]. Each design exercise tags which patterns it uses — recognizing these patterns is what lets you transfer knowledge from one exercise to another.

> This pattern-linking approach is inspired by HelloInterview's methodology: instead of treating each design as isolated, you learn to see the shared architectural DNA across systems.

### Pattern 1: Real-Time Updates

**The problem**: Users need to see changes made by others without refreshing.

**Core techniques**:
- **WebSocket / SSE** for push-based delivery to clients
- **Fan-out**: When a write happens, who needs to be notified? Fan-out-on-write (push to all subscribers at write time) vs fan-out-on-read (pull when client asks)
- **Snapshot + delta**: Send full state once (snapshot), then stream incremental changes (deltas). Handles late joiners and reconnection gracefully.
- **Presence**: Lightweight heartbeat to show who's online / what they're doing (cursors, selections)

**Appears in**: [[08_high_level_design/01_figma_multiplayer|Figma Multiplayer]], [[08_high_level_design/02_notion_realtime_editor|Notion Editor]], [[08_high_level_design/03_collaborative_code_editor|Code Editor]], [[08_high_level_design/04_twitter_timeline|Twitter Timeline]], [[08_high_level_design/11_feature_flag_system|Feature Flags]] (flag updates via SSE), [[08_high_level_design/19_stock_trading|Stock Trading]] (market data streaming)

**Key building blocks**: [[07_building_blocks/05_api_design|API Design]] (WebSocket/SSE), [[07_building_blocks/03_message_queues|Message Queues]] (pub/sub fan-out), [[07_building_blocks/02_caching|Caching]] (snapshot state)

---

### Pattern 2: Dealing with Contention

**The problem**: Multiple actors trying to modify the same resource simultaneously.

**Core techniques**:
- **Pessimistic locking**: Acquire lock before modifying. Simple but limits throughput. (Database `SELECT FOR UPDATE`)
- **Optimistic concurrency control (OCC)**: Read version, attempt write with version check, retry on conflict. Better for low-contention workloads.
- **Distributed locks**: Redis-based (Redlock), ZooKeeper, etcd. Use when contention spans multiple services.
- **Queue serialization**: Route all operations for the same entity to the same queue/partition. Eliminates contention by serializing access.

**Appears in**: [[08_high_level_design/17_payment_processing|Payment Processing]] (prevent double charge), [[08_high_level_design/18_ride_matching|Ride Matching]] (driver assignment), [[08_high_level_design/01_figma_multiplayer|Figma Multiplayer]] (conflict resolution), [[08_high_level_design/19_stock_trading|Stock Trading]] (order matching), [[08_high_level_design/22_ticket_booking|Ticket Booking]] (seat reservation)

**Key building blocks**: [[07_building_blocks/04_databases_at_scale|Databases at Scale]] (locking, transactions), [[07_building_blocks/03_message_queues|Message Queues]] (partition-based serialization)

---

### Pattern 3: Scaling Reads

**The problem**: Read traffic vastly exceeds write traffic and a single node can't keep up.

**Core techniques**:
- **Read replicas**: Route reads to replicas of the primary database. Accept staleness or route recent writes to primary.
- **Caching layers**: Multi-tier (browser → CDN → application cache → DB cache). Each layer absorbs a fraction of traffic.
- **CDN**: For static and semi-static content, move data to the edge.
- **Denormalization**: Pre-compute and store query results. Trade write complexity for read speed.

**Appears in**: [[08_high_level_design/04_twitter_timeline|Twitter Timeline]] (timeline reads), [[08_high_level_design/06_social_graph|Social Graph]] (friend lists), [[08_high_level_design/12_cdn_design|CDN Design]], [[08_high_level_design/13_realtime_analytics|Analytics Dashboard]] (dashboard queries), [[08_high_level_design/19_stock_trading|Stock Trading]] (market data reads)

**Key building blocks**: [[07_building_blocks/02_caching|Caching]], [[07_building_blocks/06_cdns_edge|CDNs & Edge]], [[07_building_blocks/04_databases_at_scale|Databases at Scale]] (replicas)

---

### Pattern 4: Scaling Writes

**The problem**: Write volume exceeds what a single node or partition can handle.

**Core techniques**:
- **Sharding**: Distribute writes across partitions by key. Choose shard key to balance load and keep related data together.
- **Batching**: Accumulate writes and flush in batches. Amortize per-write overhead (fsync, network round trip).
- **Write queues**: Buffer writes in a durable queue (Kafka), drain to storage asynchronously. Decouples write acceptance from write processing.
- **Load shedding**: When write capacity is saturated, reject lower-priority writes gracefully rather than degrading for everyone.

**Appears in**: [[08_high_level_design/13_realtime_analytics|Analytics Dashboard]] (metric ingestion), [[08_high_level_design/14_log_aggregation|Log Aggregation]] (log ingestion), [[08_high_level_design/04_twitter_timeline|Twitter Timeline]] (tweet writes + fan-out), [[08_high_level_design/17_payment_processing|Payment Processing]] (transaction ledger), [[08_high_level_design/19_stock_trading|Stock Trading]] (order book updates)

**Key building blocks**: [[07_building_blocks/04_databases_at_scale|Databases at Scale]] (sharding), [[07_building_blocks/03_message_queues|Message Queues]] (write queues), [[07_building_blocks/08_rate_limiting|Rate Limiting]] (load shedding)

---

### Pattern 5: Handling Large Blobs

**The problem**: Uploading, storing, and serving large files (images, video, documents) efficiently.

**Core techniques**:
- **Presigned URLs**: Client uploads directly to blob storage (S3) using a time-limited, pre-authenticated URL. Your API server never touches the bytes — it just generates the URL.
- **Chunked/multipart upload**: Split large files into parts, upload in parallel, resume on failure. S3 multipart upload handles files up to 5TB.
- **CDN delivery**: Serve blobs from edge locations. Use cache-busting (content hash in URL) for immutable assets.
- **Processing pipelines**: After upload, trigger async processing (transcoding, thumbnail generation, virus scanning) via message queue.

**Appears in**: [[08_high_level_design/16_video_transcoding|Video Transcoding]], [[08_high_level_design/12_cdn_design|CDN Design]], [[08_high_level_design/08_rag_enterprise_search|RAG Enterprise Search]] (document ingestion), [[08_high_level_design/02_notion_realtime_editor|Notion Editor]] (embedded media)

**Key building blocks**: [[07_building_blocks/09_blob_storage|Blob Storage]], [[07_building_blocks/06_cdns_edge|CDNs & Edge]], [[07_building_blocks/03_message_queues|Message Queues]] (processing triggers)

---

### Pattern 6: Multi-Step Processes

**The problem**: An operation spans multiple services and any step can fail. You need the whole thing to succeed or fail gracefully — but distributed transactions (2PC) are too slow and fragile.

**Core techniques**:
- **Sagas**: A sequence of local transactions, each with a compensating action that undoes it on failure. Choreography (event-driven) vs orchestration (central coordinator).
- **Compensation**: The "undo" for each step. Not always a true inverse — sometimes it's "refund" instead of "un-charge."
- **Durable execution**: Frameworks like Temporal/Inngest that persist workflow state and resume after crashes. The workflow code is deterministic and re-executable.
- **Outbox pattern**: Write the event AND the database change in a single local transaction. A separate process reads the outbox table and publishes events. Guarantees at-least-once event delivery without distributed transactions.

**Appears in**: [[08_high_level_design/17_payment_processing|Payment Processing]] (charge → capture → settle), [[08_high_level_design/18_ride_matching|Ride Matching]] (match → dispatch → pickup → complete), [[08_high_level_design/10_distributed_task_queue|Distributed Task Queue]] (workflow orchestration), [[08_high_level_design/16_video_transcoding|Video Transcoding]] (upload → transcode → publish)

**Key building blocks**: [[07_building_blocks/03_message_queues|Message Queues]] (event delivery), [[07_building_blocks/04_databases_at_scale|Databases at Scale]] (outbox table), [[07_building_blocks/05_api_design|API Design]] (idempotency keys)

---

### Pattern 7: Managing Long-Running Tasks

**The problem**: Some operations take seconds, minutes, or hours. You can't hold an HTTP connection open that long, and you need visibility into progress.

**Core techniques**:
- **Worker pools**: Dedicated processes that pull work from a queue. Scale horizontally by adding workers.
- **Job queues**: Persistent queues with priority, retry, and scheduling. The job is the unit of work with metadata (attempts, created_at, deadline).
- **Dead letter queues (DLQ)**: Jobs that fail repeatedly are moved to a DLQ for manual inspection rather than blocking the queue.
- **Progress tracking**: Store job status (pending → running → completed/failed) in a database. Expose via polling API or push via WebSocket/SSE.

**Appears in**: [[08_high_level_design/10_distributed_task_queue|Distributed Task Queue]], [[08_high_level_design/16_video_transcoding|Video Transcoding]] (encoding jobs), [[08_high_level_design/07_llm_inference_platform|LLM Inference Platform]] (long-running generation), [[08_high_level_design/14_log_aggregation|Log Aggregation]] (batch processing jobs), [[08_high_level_design/05_notification_system|Notification System]] (delivery jobs)

**Key building blocks**: [[07_building_blocks/03_message_queues|Message Queues]], [[07_building_blocks/01_load_balancing|Load Balancing]] (worker routing), [[07_building_blocks/04_databases_at_scale|Databases at Scale]] (job state)

---

## How Patterns Compose

Real systems use multiple patterns simultaneously. Here's how they typically layer:

```
┌─────────────────────────────────────────────────────┐
│                   Client Layer                       │
│  Real-time Updates (WebSocket/SSE)                  │
│  + Rate Limiting (protect API)                      │
├─────────────────────────────────────────────────────┤
│                   API Layer                          │
│  API Design (REST/gRPC contracts)                   │
│  + Load Balancing (distribute traffic)              │
│  + Scaling Reads (CDN + Cache)                      │
├─────────────────────────────────────────────────────┤
│                Processing Layer                      │
│  Multi-Step Processes (sagas/outbox)                │
│  + Managing Long-Running Tasks (worker queues)      │
│  + Dealing with Contention (locks/OCC)              │
├─────────────────────────────────────────────────────┤
│                 Data Layer                           │
│  Scaling Writes (sharding + batching)               │
│  + Handling Large Blobs (presigned URLs + CDN)      │
│  + Databases at Scale (replication + partitioning)  │
└─────────────────────────────────────────────────────┘
```

## Pattern-to-Exercise Matrix

| Exercise | Real-Time Updates | Contention | Scaling Reads | Scaling Writes | Large Blobs | Multi-Step | Long-Running Tasks |
|----------|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| 01 Figma Multiplayer | ● | ● | | | | | |
| 02 Notion Editor | ● | ● | | | ● | | |
| 03 Code Editor | ● | ● | | | | | |
| 04 Twitter Timeline | ● | | ● | ● | | | |
| 05 Notification System | ● | | | ● | | ● | ● |
| 06 Social Graph | | | ● | | | | |
| 07 LLM Inference | | ● | | | | | ● |
| 08 RAG Enterprise Search | | | ● | | ● | | ● |
| 09 Real-Time Voice AI | ● | | | | ● | | |
| 10 Distributed Task Queue | | ● | | | | ● | ● |
| 11 Feature Flags | ● | | ● | | | | |
| 12 CDN Design | | | ● | | ● | | |
| 13 Analytics Dashboard | ● | | ● | ● | | | |
| 14 Log Aggregation | | | | ● | ● | | ● |
| 15 A/B Testing | | | ● | ● | | | |
| 16 Video Transcoding | | | | | ● | ● | ● |
| 17 Payment Processing | | ● | | ● | | ● | |
| 18 Ride Matching | ● | ● | | | | ● | |
| 19 Stock Trading | ● | ● | ● | ● | | | |
| 20 Collaborative Spreadsheet | ● | ● | | | | | |
| 21 Food Delivery Platform | ● | ● | | | | ● | ● |
| 22 Ticket Booking System | | ● | ● | ● | | ● | |

## Connections to Other Modules

### Backward References (Theory → Building Blocks)

- **[[01_operating_systems/operating_systems|Module 01: Operating Systems]]** → Load balancing algorithms are scheduling algorithms applied to network requests. Process supervision concepts underpin service mesh health checking.
- **[[02_networking/networking|Module 02: Networking]]** → L4 vs L7 load balancing, TCP connection pooling, WebSocket protocol for real-time updates, CDN edge networking, HTTP/2 multiplexing for gRPC.
- **[[03_databases/databases|Module 03: Databases]]** → Database internals (B-trees, LSM trees, MVCC, WAL) are the foundation for Databases at Scale. Caching strategies mirror buffer pool management. Bloom filters enable efficient rate limiting.
- **[[04_distributed_systems/distributed_systems|Module 04: Distributed Systems]]** → Replication, partitioning, and consensus underpin every building block at scale. Message queues are distributed logs. Consistent hashing appears in load balancing, caching, and sharding.
- **[[05_ai_ml_systems/ai_ml_systems|Module 05: AI/ML Systems]]** → GPU-aware load balancing, KV-cache-aware routing, model serving infrastructure. Inference platforms compose multiple building blocks.
- **[[06_observability_operations/observability_operations|Module 06: Observability]]** → Every building block needs monitoring. Rate limiting needs metrics. Service mesh provides observability. CDN needs cache hit rate tracking.

### Forward References (Building Blocks → Design Practice)

- **[[08_high_level_design/high_level_design|Module 08: High-Level Design]]** → Every design exercise uses 3-7 building blocks. The Named Design Patterns above map directly to exercise solutions.
- **[[09_deep_dive_exercises/deep_dive_exercises|Module 09: Deep-Dive Exercises]]** → "What happens when" exercises trace through building block internals. "Why did they choose" exercises analyze building block selection decisions.
- **[[10_low_level_design/low_level_design|Module 10: Low-Level Design]]** → LLD exercises implement specific building block components (connection pool, circuit breaker, rate limiter, cache, pub/sub).

## How to Study This Module

1. **First pass**: Read each building block's "What It Is" and "When to Use It" sections. Build a mental index.
2. **Second pass**: Study "How It Works" and "Scale Characteristics." Understand what breaks and why.
3. **Practice**: For each Module 08 design exercise, identify which building blocks you'd use and which named patterns apply *before* reading the exercise's design sections.
4. **Go deep**: When a building block appears in a design exercise you struggle with, return here and study "Implementation Patterns" and "Trade-offs."

## Textbook References

- **DDIA** (Designing Data-Intensive Applications): Chapters 5-12 cover the distributed systems theory behind most building blocks
- **System Design Interview** (Alex Xu): Chapters on each building block provide interview-oriented framing
- **The Art of Scalability**: Scale cube framework for understanding when to reach for each block
- **Site Reliability Engineering** (Google SRE Book): Chapters on load balancing, cascading failures, and operational patterns
