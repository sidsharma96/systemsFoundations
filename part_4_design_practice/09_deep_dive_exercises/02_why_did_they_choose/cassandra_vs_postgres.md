# Why Did They Choose: Cassandra vs PostgreSQL

## The Question

"Companies like Discord, Instagram, and Netflix use Cassandra for some workloads while keeping PostgreSQL for others. What drives this decision? When is eventual consistency worth it?"

## Why This Is Asked

This question tests whether you can reason about polyglot persistence — selecting the right database for each workload rather than forcing one database to serve all needs. Interviewers want to hear you reason about data models, consistency trade-offs, write scalability, and operational costs in the context of specific workload characteristics. A staff engineer should be able to explain not just *what* differs between the two databases, but *why those differences matter* for a given use case.

## Context

Cassandra is a wide-column, masterless distributed database originally developed at Facebook and open-sourced in 2008. It combines ideas from Amazon's Dynamo paper (masterless architecture, consistent hashing, tunable consistency) with Google's Bigtable paper (SSTable storage engine, memtable, compaction). It is optimized for write-heavy, partition-key-access workloads with tunable consistency. A Cassandra cluster can ingest millions of writes per second across commodity nodes with linear horizontal scaling.

PostgreSQL is a single-leader relational database with full ACID transactions, rich query capabilities (joins, aggregations, window functions, CTEs), and strong consistency guarantees. It supports multiple index types (B-tree, GIN, GiST, BRIN, hash), sophisticated query planning, and decades of production tooling. PostgreSQL has been in continuous development since 1996 and is widely considered the most feature-rich open-source relational database.

Most large-scale companies — Instagram, Discord, Netflix, Apple, Uber — use BOTH databases in their infrastructure. The engineering decision is not "which one is better" but "which workload goes where." Instagram stores user account data and relationships in PostgreSQL (strong consistency, flexible queries) while storing feed and timeline data in Cassandra (write-heavy, partition-by-user, eventual consistency acceptable). Discord stored billions of messages in Cassandra (partition by channel, ordered by timestamp) before migrating to ScyllaDB (a C++ Cassandra-compatible database) in 2022 due to compaction and GC issues at their scale.

## How to Approach

- **Start with the workload** — what is the read/write ratio? What are the access patterns? Can you define partition keys upfront?
- **Evaluate consistency needs** — does the business logic require ACID transactions, or is eventual consistency acceptable for this specific data?
- **Consider the data model** — does the data naturally fit a relational model (normalized, many relationships) or a denormalized, partition-key-oriented model?
- **Assess the scale** — can a single PostgreSQL primary handle the write throughput, or do you need horizontal write scaling?
- **Factor in operational cost** — what is the team's expertise? Cassandra demands specialized operational knowledge that PostgreSQL does not.

## Key Points to Cover

### 1. Data Model Differences

PostgreSQL uses a relational model: normalized tables, foreign keys, flexible queries with arbitrary WHERE clauses, and JOINs across tables. You design your schema around the data relationships, and the query planner figures out how to execute any query efficiently (given the right indexes).

The power of the relational model is flexibility. You normalize your data once — users in one table, orders in another, order_items in a third — and the database handles any query pattern you throw at it. Need to find all orders for a user? JOIN users and orders. Need to find the top 10 products by revenue? JOIN orders and order_items with GROUP BY and ORDER BY. Need a new report next quarter? Write a new query; no schema changes needed.

Cassandra uses a wide-column model that requires **query-first design** — you design your tables around your query patterns, not your data relationships. Each table is optimized for a single query pattern. There are no JOINs. If you need the same data accessed by two different patterns (e.g., messages by channel and messages by user), you create two tables with the same data organized differently.

This means Cassandra requires significant upfront design work and data duplication. A single logical entity might exist in 3-5 Cassandra tables, each keyed differently. For example, a messaging system might have:
- `messages_by_channel` — partition key: channel_id, clustering: message_id
- `messages_by_user` — partition key: user_id, clustering: timestamp
- `message_counts_by_channel` — partition key: channel_id, counter column

The trade-off is that every query hits exactly one partition and returns in predictable single-digit millisecond latency. There is no query planner to make bad decisions, no JOINs to unexpectedly produce cartesian products, and no slow queries from missing indexes. The query is either supported by a table or it is not.

In PostgreSQL, you normalize the data once and write flexible queries. Adding a new access pattern means adding an index, not a new table. But at scale, complex queries with multiple JOINs can become unpredictable in latency, and index bloat on write-heavy tables is a real operational concern.

### 2. Consistency Model

PostgreSQL provides full ACID transactions with isolation levels ranging from Read Committed (default) to Serializable. You can wrap multiple operations across multiple tables in a single transaction with rollback guarantees. If any part fails, nothing is committed. This is essential for:
- Financial data — transferring money between accounts
- Inventory management — decrementing stock and creating an order atomically
- User account mutations — changing email, password, and notification preferences together
- Any operation where partial completion leaves the system in an inconsistent state

Cassandra offers **tunable consistency** per query. You specify consistency levels on each read and write independently:

- `ONE` — fastest, write acknowledged by one replica, eventual consistency
- `QUORUM` — majority of replicas must acknowledge, strong consistency when combined (write QUORUM + read QUORUM guarantees reading the latest write)
- `ALL` — all replicas must acknowledge, strongest but slowest, blocks if any replica is down
- `LOCAL_QUORUM` — quorum within the local datacenter, used for multi-DC deployments
- `EACH_QUORUM` — quorum in each datacenter, for cross-DC strong consistency

The critical distinction: even at QUORUM, Cassandra provides strong consistency for a **single partition key** only. There are no cross-partition transactions. Lightweight transactions (LWT) exist using Paxos consensus, but they are 4-10x slower than regular writes and limited to single-partition compare-and-set operations. If your operation needs to atomically update data across two different partition keys, Cassandra cannot guarantee this.

When is eventual consistency acceptable? Activity feeds (a missing like for 500ms is invisible to the user), timelines (slight delay in new posts appearing is tolerable), metrics and sensor data (collecting approximations is fine), logging (eventual delivery is acceptable), and read-heavy content delivery (a slightly stale product description causes no harm).

When is it not acceptable? Financial transactions (double-spending is catastrophic), inventory counts (overselling is a business problem), user authentication state (stale password hashes are a security risk), billing (charging the wrong amount has legal implications), and anything where "stale reads" have measurable business consequences.

### 3. Write Scalability

This is often the deciding factor that pushes teams toward Cassandra.

PostgreSQL uses single-leader replication: one primary node accepts all writes, replicates via WAL (Write-Ahead Log) to read replicas. The write throughput of the entire system is bounded by the throughput of one machine. For most workloads this is sufficient — a well-tuned PostgreSQL primary on modern hardware (NVMe SSDs, 64+ cores, 256GB+ RAM) handles 10K-50K write transactions per second.

But there is a hard ceiling. When your write rate exceeds what a single machine can process — accounting for WAL writes, index updates, MVCC version management, checkpoint I/O, and autovacuum overhead — you must shard. PostgreSQL sharding (via Citus, application-level partitioning, or migration to CockroachDB) is a major architectural change.

Cassandra is masterless — **every node accepts writes for any partition**. The client (or a coordinator node) determines which replicas own a given partition key (via consistent hashing on the token ring) and writes to them in parallel. Each write follows a fast path:
1. Append to commit log (sequential write — fast on any storage)
2. Insert into memtable (in-memory sorted structure — microseconds)
3. Return acknowledgment to client
4. Periodically flush memtable to SSTable on disk (background process)

Adding nodes to the cluster linearly increases write throughput. 10 nodes each handling 50K writes/sec = 500K aggregate writes/sec. 100 nodes = 5M writes/sec. This linearity is the fundamental scaling property that makes Cassandra attractive.

For workloads ingesting millions of events per second — clickstream data, IoT sensor readings, message storage, activity feeds — PostgreSQL's single-primary model simply cannot keep up. This is where Cassandra's architecture becomes necessary.

### 4. Read Patterns

PostgreSQL excels at flexible reads. A single table can serve dozens of different query patterns using different indexes:
- B-tree indexes for equality and range queries (WHERE created_at > '2024-01-01')
- GIN indexes for full-text search and JSONB containment (WHERE metadata @> '{"type": "alert"}')
- GiST indexes for geospatial queries (WHERE ST_DWithin(location, point, 1000))
- BRIN indexes for naturally ordered data (created_at on append-only tables)
- Partial indexes for filtered subsets (WHERE status = 'active')

The query planner chooses the optimal execution strategy — index scans, sequential scans, bitmap scans, hash joins, merge joins, or nested loop joins — based on table statistics maintained by ANALYZE. This is enormously powerful for analytical workloads and ad-hoc querying.

Cassandra is efficient **only** for primary key lookups and range scans within a single partition. The primary key consists of the partition key (determines which node stores the data via consistent hashing) and clustering columns (determines sort order within the partition).

A query that specifies the full partition key is a single-node lookup — predictable, fast, scalable. A query that does not specify the partition key requires a scatter-gather across ALL nodes in the cluster — this is catastrophically expensive and gets worse as you add nodes.

Secondary indexes in Cassandra exist but are a trap at scale. They create a local index on each node, meaning a secondary index query still requires contacting every node (scatter-gather). SASI indexes (SSTable-Attached Secondary Indexes) offer some improvement but are not recommended for production. Materialized views provide another alternative but add write amplification and have known consistency bugs.

If your access patterns are unpredictable or require ad-hoc queries, Cassandra is the wrong choice. If your access patterns are well-defined, stable, and partition-key-oriented, Cassandra provides predictable single-digit millisecond latency at any scale.

### 5. Operational Complexity

PostgreSQL is operationally simple for a single node. Backups (pg_dump, pg_basebackup, WAL archiving with pgBackRest), monitoring (pg_stat_statements, pg_stat_user_tables, pg_stat_activity), vacuuming (autovacuum handles most cases with tuning), and replication setup (streaming replication, logical replication) — all well-documented with decades of community knowledge and battle-tested tooling.

The complexity increases significantly when you need to shard PostgreSQL across multiple machines. Options include the Citus extension (distributed tables with a coordinator), application-level sharding (complex application logic, cross-shard queries become your problem), or moving to a distributed SQL database like CockroachDB or YugabyteDB.

Cassandra is operationally demanding from day one:

- **Compaction tuning** — choosing between Size-Tiered (STCS, good for write-heavy workloads), Leveled (LCS, good for read-heavy workloads with predictable latency), and Time-Window (TWCS, good for time-series data with TTLs) compaction strategies. Wrong choice = massive read latency or disk space amplification.
- **Repair** — anti-entropy repair must run regularly (at least once per gc_grace_seconds, default 10 days) to fix inconsistencies between replicas. Missed repairs lead to data resurrection — tombstones expire before all replicas learn about the delete, causing "zombie data" to reappear.
- **Tombstone management** — deletes create tombstones (markers that suppress deleted data) that accumulate and slow reads until compaction removes them. A table with frequent deletes can accumulate millions of tombstones, causing read timeouts and OOM errors.
- **JVM tuning** — Cassandra runs on the JVM. GC pauses (especially with G1GC on large heaps) cause latency spikes and can trigger false failure detection by the gossip protocol. This is why Discord ultimately moved to ScyllaDB (C++, no GC).
- **Monitoring** — compaction pending tasks, read/write latencies per table (p50/p99/p999), tombstone scans per read, heap usage and GC frequency, thread pool queue depths, dropped mutations, hint replay status.

A team of 2-3 engineers can operate a large PostgreSQL deployment. A Cassandra cluster of similar importance may require dedicated database engineers with specialized knowledge of the internal storage engine.

### 6. Scaling Characteristics

PostgreSQL scales vertically (bigger machine) and with read replicas:

- Single-node data: ~1-5 TB before performance degrades noticeably (vacuum takes longer, index maintenance slows, backup times increase)
- Write throughput: 10K-50K TPS on modern hardware
- Read replicas: 5-10 replicas before replication lag becomes problematic under write-heavy load
- Connection limits: ~500-1000 connections per instance (use PgBouncer for connection pooling)
- Beyond this: shard manually, use Citus, or adopt a distributed SQL database

Cassandra scales horizontally by adding nodes:

- Data per node: 1-2 TB recommended (more is possible but repair duration grows linearly with data volume)
- Cluster size: 10 to 1000+ nodes in production clusters at companies like Netflix and Apple
- Write throughput: linear with nodes — 10 nodes at 50K writes/sec each = 500K writes/sec cluster-wide
- Read throughput: also linear, assuming queries hit partition keys (no scatter-gather)
- Multi-datacenter: built-in replication across datacenters with configurable replication factors per DC, enabling active-active writes globally

### 7. Real-World Usage Patterns

**Instagram**: PostgreSQL for user accounts, relationships (followers/following graph), and authentication. These require strong consistency (you cannot follow someone twice), flexible queries (find mutual friends, suggest connections), and transactional integrity (account deletion must cascade correctly). Cassandra for the activity feed — write-heavy workload where every like, comment, and follow generates feed entries for potentially millions of followers. Feeds tolerate eventual consistency (seeing a like 500ms late is imperceptible) and have a simple access pattern (get feed for user X, ordered by time).

**Discord**: Cassandra for message storage — billions of messages partitioned by channel_id, clustered by message_id (Snowflake timestamp, which encodes creation time). Reads are always "messages in channel X, ordered by time" — a perfect Cassandra partition-key access pattern. They eventually migrated to ScyllaDB due to Cassandra's JVM GC pauses and compaction issues at their scale of approximately 200 billion messages. The data model did not change — ScyllaDB is wire-compatible with Cassandra — only the runtime changed (from JVM to C++).

**Netflix**: Cassandra is the default persistence layer for most microservices. The masterless architecture naturally survives availability zone failures without failover coordination — if one AZ goes down, the remaining AZs continue serving reads and writes at the configured consistency level. Netflix values availability over consistency following the CAP theorem reasoning: a slightly stale movie catalog is acceptable, but an unavailable service means lost subscribers.

**Apple**: Operates one of the largest known Cassandra deployments (reported at 100,000+ nodes) for iCloud services including Messages and other user-facing features.

**Uber**: Uses both PostgreSQL (via Schemaless, a sharded MySQL/PostgreSQL layer) and Cassandra for different workloads. Trip data, rider/driver matching state, and pricing use PostgreSQL-based systems requiring strong consistency. Real-time location tracking and city-level analytics use Cassandra for write throughput. Uber's engineering blog has documented multiple cases where choosing the wrong database for a workload led to incidents requiring architectural changes.

**Spotify**: Uses Cassandra for user listening history and recommendations (write-heavy, partition-by-user) and PostgreSQL for playlist metadata and user account management (needs transactions for collaborative playlist edits).

### 8. Migration Patterns and Hybrid Architectures

In practice, the decision between Cassandra and PostgreSQL is rarely binary. Most organizations start with PostgreSQL (familiar, flexible, operationally simple) and introduce Cassandra for specific workloads when PostgreSQL hits its scaling limits.

**Common migration patterns:**

**Fan-out writes to Cassandra, source of truth in PostgreSQL**: The application writes user-facing mutations (create account, update profile) to PostgreSQL. A change data capture (CDC) pipeline or application-level event publishes these changes to a Kafka topic. A consumer writes denormalized views into Cassandra tables optimized for read-heavy access patterns (timelines, activity feeds). PostgreSQL remains the source of truth; Cassandra is a materialized read cache.

**Cassandra for hot path, PostgreSQL for analytics**: Real-time writes (messages, clicks, events) go to Cassandra for low-latency serving. A batch or streaming ETL job periodically exports data from Cassandra to PostgreSQL (or a data warehouse) for analytical queries, reporting, and ad-hoc exploration. This separates the OLTP hot path from the OLAP analytical workload.

**Dual writes with eventual reconciliation**: The application writes to both PostgreSQL and Cassandra simultaneously. PostgreSQL serves queries requiring joins and transactions; Cassandra serves high-throughput partition-key reads. A reconciliation job periodically checks for inconsistencies between the two stores. This pattern is operationally fragile (dual writes without distributed transactions can diverge) but is common during migration periods.

**The Citus alternative**: Before introducing Cassandra, consider whether Citus (distributed PostgreSQL extension) can handle your write throughput. Citus distributes tables across multiple PostgreSQL nodes with hash or range partitioning. You keep the SQL query language, ACID transactions (within a single shard), and PostgreSQL tooling. The trade-off is that cross-shard queries are slower and some PostgreSQL features (certain JOIN types, foreign keys across shards) are limited.

## The Counter-Argument

**Use PostgreSQL when:**
- Data fits on one machine (or a small Citus cluster)
- You need JOINs, flexible ad-hoc queries, or complex aggregations
- Strong consistency and ACID transactions are required
- Your team is small and cannot dedicate engineers to Cassandra operations
- Write throughput is under 50K TPS
- Access patterns are not yet well-defined and may evolve

**Use Cassandra when:**
- Write throughput exceeds what a single machine can handle
- Access patterns are well-defined, stable, and partition-key-oriented
- Eventual consistency is acceptable for the specific workload
- Multi-datacenter replication with active-active writes is needed
- Data volume is in the hundreds of terabytes to petabytes
- High availability is prioritized over strong consistency

The strongest counter-argument to Cassandra is: **if a single PostgreSQL primary can handle your write throughput, use PostgreSQL.** The operational simplicity, query flexibility, and strong consistency guarantees of PostgreSQL are enormous advantages that you should not give up unless scale forces you to. Many teams adopt Cassandra prematurely, before they have the write throughput or data volume that justifies the operational cost.

There is also the "third option" to consider: **distributed SQL databases** (CockroachDB, YugabyteDB, TiDB) that provide horizontal write scaling with SQL semantics and strong consistency. These systems are more complex to operate than single-node PostgreSQL but less operationally demanding than Cassandra, and they avoid the data model constraints of wide-column stores. The trade-off is higher per-operation latency (due to distributed consensus on every write) and less mature ecosystems compared to either PostgreSQL or Cassandra.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Polyglot persistence is the real answer**: Most companies at scale need BOTH a relational database and a distributed NoSQL store. Picking the right database per workload — not picking one database for everything — is the staff-level skill being tested. The question is never "which database is best" but "which database is best for THIS workload."

2. **Query-first design inverts the relational model**: In Cassandra, you design tables around your queries and duplicate data freely across multiple tables. This feels wrong to engineers trained on normalization, but it is the only way to get predictable performance at scale. The cost is paid in write amplification (writing the same data to multiple tables), application-level consistency management, and upfront design effort.

3. **Tunable consistency is not a silver bullet**: Writing at QUORUM and reading at QUORUM gives you strong consistency for single-partition operations. But you still cannot do cross-partition transactions, multi-table JOINs, or globally consistent reads across the cluster. The "tunable" part gives you a dial between availability and consistency, not a way to get both.

4. **Instagram's architecture is the canonical polyglot example**: Cassandra for the write-heavy, eventually-consistent feed; PostgreSQL for the strongly-consistent, flexibly-queried user accounts. When the interviewer asks about this split, they want to hear you identify the specific workload characteristics that drove each choice — not just recite the architecture.

5. **Operational complexity is the hidden cost that kills teams**: Cassandra's compaction tuning, repair scheduling, tombstone management, and JVM GC tuning require deep expertise. Discord's migration from Cassandra to ScyllaDB was driven primarily by operational pain (GC pauses, compaction stalls), not by a fundamental flaw in the data model. The best technology is one your team can operate reliably at 3 AM when the pager fires.

6. **The write pattern is usually the deciding factor**: If a single PostgreSQL primary handles your write throughput with headroom, there is no reason to accept Cassandra's operational complexity and query limitations. The moment your write throughput exceeds one machine, you are forced into distributed writes — and Cassandra's masterless architecture handles this more gracefully than most alternatives.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]], [[../../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]], [[../../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]], [[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]], [[../../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]]
- **Related deep-dives**: [[discord_db_migrations|Discord DB Migrations]], [[openai_postgresql|OpenAI PostgreSQL]], [[../01_what_happens_when/postgres_insert|What Happens When: PostgreSQL INSERT]]
- **Design exercises**: [[../../08_high_level_design/04_twitter_timeline|Twitter Timeline]], [[../../08_high_level_design/06_social_graph_service|Social Graph Service]]
