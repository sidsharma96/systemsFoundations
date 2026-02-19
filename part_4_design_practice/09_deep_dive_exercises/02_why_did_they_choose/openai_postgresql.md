# Why Did They Choose: OpenAI Stayed on Unsharded PostgreSQL

## The Question

"OpenAI serves 800 million users on ChatGPT using unsharded PostgreSQL. The conventional wisdom says you must shard at this scale. Why didn't they? What patterns make this work?"

## Why This Is Asked

This question challenges the default systems design interview assumption that hundreds of millions of users automatically require a sharded database. Interviewers want to hear you reason from workload characteristics rather than user count.

A staff engineer should be able to explain that the decision to shard depends on write throughput, not the number of users — and that the operational complexity of sharding is so severe that avoiding it is almost always the right choice if your workload permits.

This question also tests whether you understand the full stack of PostgreSQL scaling techniques: connection pooling, read replicas, cache locking, workload isolation, and schema governance. These are practical, operational skills that separate engineers who have run databases at scale from those who have only studied them.

## Context

As of 2024-2025, OpenAI runs ChatGPT's primary datastore on a single PostgreSQL cluster: one primary (writer) with 50+ streaming read replicas. No application-level sharding. No Citus. No CockroachDB. Just PostgreSQL with standard streaming replication.

This challenges the pervasive assumption in systems design interviews that any system serving hundreds of millions of users needs a sharded database. ChatGPT serves 800 million users. It handles hundreds of millions of conversations. And the entire thing runs on a single-writer PostgreSQL topology.

The key insight is that the decision to shard depends on the WORKLOAD, not the user count. OpenAI's engineers shared details about this architecture at PGConf and in engineering discussions, revealing a set of techniques — connection pooling, cache locking, workload isolation, strict schema governance — that make unsharded PostgreSQL viable at a scale most engineers assume requires distributed databases.

## How to Approach

- **Start with the workload analysis** — characterize ChatGPT as read-heavy and explain why this matters for the single-writer model
- **Walk through each scaling technique** — connection pooling, read replicas, cache locking, workload isolation
- **Explain what they avoid by not sharding** — cross-shard queries, distributed transactions, resharding
- **Cover the operational discipline** — schema governance, ORM pitfalls, MVCC management
- **Identify the actual scaling limit** — WAL replication fan-out, not query processing

## Key Points to Cover

### 1. The Architecture

Single PostgreSQL primary (writer) with 50+ streaming read replicas. All writes go to one node. Reads are distributed across replicas via a load-balanced connection string or proxy layer.

This is a classic leader-follower topology, but at extreme scale on the read side. The primary ships WAL (Write-Ahead Log) records to all replicas via streaming replication. Replicas apply WAL records in real-time, maintaining a near-identical copy of the primary's data. Each replica can independently serve read queries.

The architecture is conceptually simple: one node accepts writes, many nodes serve reads. There is no partitioning of data across nodes — every replica has a complete copy of all data.

This simplicity is a feature, not a limitation:

- Every query can access all data without cross-shard coordination
- No distributed transactions needed — the single primary provides full ACID
- No scatter-gather for queries that span multiple data domains
- A join between user data, conversation data, and subscription data is a single SQL statement on any replica
- Schema changes apply to one database, not dozens of shards

### 2. Why It Works: Read-Heavy Workload

ChatGPT is overwhelmingly read-heavy. The dominant operations are:

- Loading conversation history (user opens the app, scrolls through past chats)
- Fetching model outputs (rendering the AI's response)
- Browsing shared conversations (public links to ChatGPT conversations)
- Loading user settings and preferences
- Checking subscription status and rate limits

Writes are comparatively infrequent:

- Creating a new conversation
- Saving a new message (user prompt + model response — typically 1-2 writes per user interaction)
- Updating user settings (rare — most users rarely change settings)
- Subscription changes (very rare — monthly at most)

For a workload that is 95%+ reads, read replicas scale linearly. Need more read throughput? Add another replica. Each replica serves reads independently with no coordination overhead.

The single writer is NOT the bottleneck because the write volume — while substantial in absolute terms — is well within what a single modern PostgreSQL instance can handle. A well-tuned PostgreSQL primary on high-end hardware (96+ cores, 512GB+ RAM, NVMe storage) can handle 30,000-50,000 write transactions per second.

This is the critical insight that many engineers miss: **user count does not determine whether you need to shard. Write throughput does.** 800 million users generating read-heavy traffic is a very different problem from 800 million users generating write-heavy traffic (like a social media platform where every like, comment, and post is a write).

### 3. Connection Pooling (50ms to 5ms)

PostgreSQL uses a process-per-connection model. Each client connection forks a dedicated backend process on the server, consuming approximately 5-10MB of memory. With 50+ replicas and potentially thousands of application server instances, naive connection management creates an explosion of connections.

The problem manifests as connection overhead:

| Phase | Approximate Time |
|-------|-----------------|
| TCP handshake | ~1ms (same region) |
| TLS negotiation | ~5-10ms |
| PostgreSQL authentication | ~5ms |
| Backend process fork | ~30ms |
| **Total per new connection** | **~50ms** |

If every query opens a new connection, 50ms of overhead dwarfs the actual query execution time for simple lookups (often 1-5ms).

OpenAI uses aggressive connection pooling (PgBouncer or an equivalent) in **transaction-mode pooling**: connections are shared between transactions. A connection is assigned to a client only for the duration of a single transaction, then returned to the pool for reuse.

This reduces per-query overhead from 50ms to approximately 5ms — a 10x improvement that is often the single most impactful optimization for PostgreSQL at scale.

Without connection pooling, the 50ms overhead per query would be the dominant latency component, making the database appear slow when the actual problem is connection management. This is a common misdiagnosis: engineers blame PostgreSQL's query performance when the real bottleneck is connection overhead.

**Session-mode vs. transaction-mode pooling**: Session-mode assigns a connection to a client for the entire session (preserving session state like prepared statements and SET variables). Transaction-mode shares connections between transactions (higher pooling efficiency, but session state is lost between transactions). At this scale, transaction-mode is essential — session-mode would require too many connections.

### 4. Cache Locking

Cache stampede (also called thundering herd) is the worst failure mode of a caching layer. When a popular cache key expires or is invalidated, many concurrent requests simultaneously discover the cache miss and all hit the database at the same time.

For a popular key — say, a viral shared conversation viewed by millions of people — this can mean thousands of identical database queries arriving at the primary within milliseconds.

OpenAI implements **cache locking** to prevent this. When a cache miss occurs:

1. The first request acquires a lock for that cache key
2. All subsequent requests for the same key discover the lock and WAIT (they do not query the database)
3. The first request fetches the data from the database, populates the cache, and releases the lock
4. All waiting requests read from the now-populated cache

Only ONE database query is executed per cache miss per key, regardless of how many concurrent requests arrive.

Without cache locking, a cache miss on a key requested by 1,000 concurrent users becomes 1,000 identical database queries — effectively a self-inflicted DDoS on the primary. With cache locking, it becomes 1 database query and 999 cache reads.

The implementation can be:

- **In-process** (a local mutex per key) — simplest, but only works within a single application instance. Effective when combined with consistent routing (all requests for the same key go to the same instance).
- **Distributed** (a Redis lock per key) — works across instances, adds Redis as a dependency. More complex but handles the case where requests scatter across instances.
- **Probabilistic** (early expiration with jitter) — cache entries refresh before they expire, with randomization to prevent coordinated expiration. No locks needed, but some redundant database queries during the refresh window.

The specific mechanism matters less than ensuring that stampedes cannot reach the database.

### 5. Workload Isolation

Not all reads are equal. A user loading their chat history needs sub-10ms latency. An analytics query computing daily active users needs to scan millions of rows but can tolerate seconds of latency. A batch export job extracting training data can run for minutes.

If these workloads share the same replicas, the analytics query's full table scan evicts hot data from the buffer pool (PostgreSQL's shared memory cache), causing latency spikes for the user-facing read that follows. This is cache pollution — a single heavy query degrades performance for all subsequent queries on that replica.

OpenAI isolates workloads by routing them to dedicated replica sets:

- **User-facing API reads**: Low-latency replicas tuned for fast point lookups. Buffer pool is warm with hot data (recent conversations, popular shared chats). Strict `statement_timeout` (e.g., 100ms) prevents runaway queries from blocking the replica.

- **Analytics and reporting**: Separate replicas where full table scans and heavy aggregations run without affecting user-facing latency. Higher `work_mem` and `maintenance_work_mem` for efficient sorting and hashing of large result sets.

- **Batch jobs**: Data exports, ML training data extraction, and backfill operations run on yet another set of replicas. Configured with generous timeouts and higher resource limits for long-running operations. These replicas may tolerate higher replication lag since batch jobs do not need real-time data.

This is workload isolation at the replica level — a simpler and more effective approach than trying to tune a single set of replicas for all workload types. Each replica set is configured (memory allocation, connection limits, query timeouts, `max_parallel_workers_per_gather`) for its specific workload profile.

### 6. Strict Schema Governance

At scale, an unreviewed schema change can cause a production outage. PostgreSQL schema operations that seem harmless can take dangerous locks:

- `ALTER TABLE ... ADD COLUMN ... NOT NULL DEFAULT ...` (before PostgreSQL 11: rewrites the entire table with an `ACCESS EXCLUSIVE` lock, blocking ALL reads and writes)
- `CREATE INDEX ...` (without `CONCURRENTLY`: takes a `SHARE` lock, blocking writes for the duration of index creation — which can be hours on a large table)
- `ALTER TABLE ... ADD CONSTRAINT ... FOREIGN KEY ...` (requires scanning the entire table to validate the constraint, holding a `SHARE ROW EXCLUSIVE` lock)
- `ALTER TABLE ... ALTER COLUMN ... TYPE ...` (rewrites the entire table if the type change requires it)

On a table with hundreds of millions of rows, these operations can take minutes to hours, during which the table is partially or fully locked. A locked table causes connection pile-up as queries queue, which can cascade into connection pool exhaustion and service-wide degradation.

OpenAI enforces strict schema governance:

- Every schema change is reviewed for lock behavior and performance impact
- Changes are tested on staging environments with production-like data volumes (not empty tables)
- Safe migration patterns are enforced:
  - `CREATE INDEX CONCURRENTLY` — builds the index without blocking writes (takes longer, runs in two passes)
  - `pg_repack` — reorganizes tables and rebuilds indexes without an exclusive lock
  - Column additions: add nullable column first, backfill data in batches, then add the constraint with `NOT VALID` and validate separately
  - Lock timeouts: `SET lock_timeout = '5s'` before DDL to fail fast if the lock cannot be acquired
- Schema changes during low-traffic windows when lock duration has minimal impact

### 7. ORM Pitfalls

OpenAI discovered an ORM-generated query that **joined 12 tables** — a catastrophically slow operation that appeared in a hot code path.

The ORM naively traversed relationships between models (User -> Conversation -> Message -> Attachment -> ...) generating a single SQL query with 12 JOIN clauses. The query planner produced a plan that was technically correct but involved nested loop joins across large tables, resulting in query times measured in seconds rather than milliseconds.

The fix was pragmatic: **manual query optimization for hot paths, ORM for cold paths**.

- **Hot paths** (conversation loading, message fetching, user authentication): Hand-written SQL or carefully constrained ORM queries with explicit `select_related` / `prefetch_related` calls. Query count monitoring per endpoint (alerting if an endpoint exceeds N queries per request).

- **Cold paths** (admin dashboards, internal tools, debugging interfaces): ORM used freely because performance is less critical and developer velocity matters more.

This is a universal lesson: ORMs generate correct SQL but often terrible SQL. They optimize for developer productivity, not query performance. At scale:

- The N+1 query problem: loading a list of conversations, then loading messages for each conversation in a separate query. 100 conversations = 101 queries.
- Eager loading gone wrong: the ORM loads every related object transitively, producing multi-table JOINs that the query planner cannot optimize efficiently.
- Invisible query volume: a single line of ORM code can generate dozens of SQL queries.

Instrumenting query counts and execution times per endpoint is essential for catching these issues before they reach production.

### 8. MVCC Write Amplification

PostgreSQL's MVCC (Multi-Version Concurrency Control) creates a new tuple version for every UPDATE. The old version remains in the heap until VACUUM removes it. For tables with frequent updates — session state, user preferences, subscription status, last-active timestamps — dead tuples accumulate faster than autovacuum can remove them.

The consequences of tuple bloat:

- **Table size grows**: The physical table file contains live tuples interleaved with dead tuples, wasting disk space and buffer pool memory
- **Index bloat**: Indexes point to dead tuples that must be skipped during index scans, increasing I/O per query
- **Sequential scan degradation**: A full table scan reads dead tuples along with live ones, wasting I/O bandwidth
- **Autovacuum contention**: Aggressive vacuum competes with user queries for I/O, potentially causing latency spikes

OpenAI manages this with aggressive autovacuum tuning for hot tables:

- `autovacuum_vacuum_scale_factor` lowered from the default 0.2 to 0.01 — trigger vacuum when 1% of rows are dead, not 20%
- `autovacuum_vacuum_cost_delay` reduced to allow vacuum to consume more I/O per cycle
- Monitoring dead tuple count via `pg_stat_user_tables.n_dead_tup` with alerts when dead tuple ratio exceeds thresholds
- Periodic `pg_repack` for severely bloated tables — rewrites the table without an exclusive lock, reclaiming all dead tuple space

For extremely high-update tables, the alternative is INSERT-only patterns: append new rows with a timestamp, query with `ORDER BY created_at DESC LIMIT 1`. This converts updates into inserts, avoiding dead tuple creation entirely. The trade-off is increased storage and slightly more complex queries, but it eliminates the MVCC bloat problem for that table.

### 9. WAL Replication Bottleneck

The actual scaling limit of this architecture is not query processing or storage capacity — it is WAL (Write-Ahead Log) replication fan-out.

Every write on the primary generates WAL records that must be shipped to ALL 50+ replicas. The WAL stream represents the primary's complete write activity: every INSERT, UPDATE, DELETE, index modification, and vacuum operation produces WAL.

The constraints:

- **Network bandwidth**: Shipping WAL to 50+ replicas requires 50x the network bandwidth of the WAL generation rate. If the primary generates 100MB/s of WAL, it must ship an aggregate 5GB/s to all replicas. This requires substantial network provisioning.

- **Replication lag**: If a replica cannot apply WAL as fast as the primary generates it, the replica falls behind. Lagging replicas serve stale data, which may be acceptable for analytics workloads but not for user-facing reads where users expect to see their own recent writes (read-after-write consistency).

- **WAL volume spikes**: Bulk operations (large UPDATE batches, data migrations, index rebuilds) temporarily spike WAL generation, potentially causing ALL replicas to lag simultaneously. A spike to 10x normal WAL volume means 10x the replication bandwidth is needed.

- **WAL archiving overhead**: If WAL is also archived to object storage (for point-in-time recovery), the archival process adds additional I/O load on the primary.

Managed by:

- Minimizing unnecessary writes (avoid UPDATE when data has not changed)
- Monitoring WAL generation rate via `pg_stat_wal` and `pg_stat_replication`
- Ensuring network bandwidth to replicas is provisioned for peak WAL volume, not average
- Configuring `max_wal_senders` appropriately (at least one per replica plus headroom)
- Using synchronous replication only for the minimum number of replicas needed for durability

This is the bottleneck that would force OpenAI to shard if their write volume increased significantly. A shift from read-heavy to write-heavy (e.g., real-time streaming of model outputs to persistent storage, high-frequency fine-tuning data ingestion, or adding social features like likes and comments) would increase WAL volume and could overwhelm the replication fan-out.

## The Counter-Argument

You WOULD need to shard when:

- **Write-heavy workloads**: Social media platforms (Twitter, Instagram) where every like, comment, retweet, and post is a write. A single PostgreSQL primary cannot handle millions of writes per second.

- **Data sovereignty requirements**: GDPR mandates that EU user data stays in the EU. US user data stays in the US. Regional sharding is a regulatory requirement, not a performance optimization.

- **Multi-tenant isolation**: SaaS platforms where tenant A's heavy analytical query must not cause latency spikes for tenant B. Shard per tenant (or tenant group) for workload isolation at the data level.

- **Storage capacity**: Data volume exceeds a single machine's practical storage capacity. Modern NVMe arrays hold 100+ TB, but some workloads (genomics, telemetry, historical analytics) exceed this.

- **MVCC write amplification**: If your workload is heavily UPDATE-oriented (not INSERT-append), MVCC dead tuple bloat on a single primary becomes a severe operational burden that sharding can alleviate by distributing the update load across multiple primaries.

The broader lesson: sharding adds massive operational complexity that is almost always underestimated. Cross-shard queries require scatter-gather. Distributed transactions require two-phase commit or saga patterns. Resharding when data outgrows the current shard count is a multi-month engineering project. Foreign keys cannot span shards. Every query in the application must be shard-aware. If your workload does not demand sharding, the complexity cost is not worth paying.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Read replicas scale reads linearly — if your workload is 95% reads, you may NEVER need to shard**: User count is a misleading metric for database scaling decisions. What matters is write throughput: how many writes per second does the primary need to handle? For a read-heavy workload like ChatGPT, 50+ read replicas provide enormous read capacity while the single primary comfortably handles the relatively modest write volume. The default interview assumption that "millions of users = must shard" is wrong.

2. **Connection pooling (50ms to 5ms) is often the first bottleneck you hit**: Before blaming the database for slow queries, check if you are wasting 50ms per query on connection overhead. Transaction-mode connection pooling via PgBouncer is often the single most impactful optimization for PostgreSQL at scale. Engineers frequently skip this and jump to "we need to shard" when the real problem is connection management.

3. **Cache locking prevents the worst failure mode of caching — stampede**: Without cache locking, a cache miss on a popular key becomes a self-inflicted DDoS. Thousands of concurrent requests discover the cache miss simultaneously and all hit the database. Cache locking ensures only one request fetches from the database; all others wait for the cache to be populated. This is a mandatory pattern for any caching layer in front of a database serving high-concurrency traffic.

4. **Sharding adds MASSIVE operational complexity that is almost always underestimated**: Cross-shard queries, distributed transactions, resharding, shard-aware application logic, shard key selection, data migration, uneven shard growth, hotspot management — the operational burden of sharding is enormous and ongoing. Engineers who recommend sharding in design interviews without exhausting simpler alternatives (read replicas, caching, connection pooling, query optimization) are demonstrating junior-level thinking.

5. **The ORM 12-table join is a universal warning**: The database is fine, but the application layer can make it look broken. ORMs generate correct but often terrible SQL — traversing relationships across models, generating N+1 queries, and producing multi-table JOINs that the query planner cannot optimize efficiently. Profile your queries. Instrument query counts per endpoint. Use hand-written SQL for hot paths and reserve the ORM for low-traffic code.

6. **WAL replication fan-out to 50+ replicas is the actual scaling limit**: Not query processing, not storage capacity, but the bandwidth and latency of shipping WAL records to all replicas. Every write on the primary must be replicated to every replica. This is the bottleneck that would force OpenAI to shard if writes increased significantly — a shift from read-heavy to write-heavy workload would overwhelm the replication fan-out before any other component fails.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]], [[../../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]], [[../../../part_1_foundations/03_databases/04_recovery/recovery|Recovery]], [[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]], [[../../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]], [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]], [[../../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]]
- **Related deep-dives**: [[cassandra_vs_postgres|Cassandra vs PostgreSQL]], [[../01_what_happens_when/postgres_insert|What Happens When: PostgreSQL INSERT]], [[../03_your_system_is_broken/slow_query|Your System Is Broken: Slow Query]]
- **Design exercises**: [[../../08_high_level_design/04_twitter_timeline|Twitter Timeline]], [[../../08_high_level_design/17_payment_processing|Payment Processing]]
