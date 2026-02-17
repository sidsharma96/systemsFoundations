# Why Did They Choose: Discord's Database Migrations

## The Question

"Discord migrated from MongoDB to Cassandra in 2017, then from Cassandra to ScyllaDB in 2023. Why did each migration happen? What broke at each stage?"

## Why This Is Asked

This question tests whether you can reason about database selection as an evolving decision driven by concrete, measurable pain points — not theoretical preferences. Interviewers want to hear you explain how workload growth exposes different bottlenecks at different scales, how infrastructure layers (not just the database itself) determine system performance, and how migration execution is as important as target selection.

A staff engineer should recognize that the data services layer Discord built was arguably more impactful than either database migration. Candidates who jump straight to "Cassandra was slow so they moved to ScyllaDB" miss the most important part of the story.

## Context

Discord stores trillions of messages across billions of channels. Their user base grew from tens of millions to over 200 million monthly active users between 2017 and 2023. Messages are read-heavy (users open channels and scroll through history) but write-intensive at peak (popular servers with millions of members generate bursts of messages, reactions, and presence updates).

By 2017, their MongoDB deployment could not handle the message read/write patterns at scale. Single-primary writes bottlenecked, and MongoDB sharding at the time was operationally painful.

By 2022, their Cassandra cluster had grown to 177 nodes storing trillions of messages, with increasing operational pain from JVM garbage collection pauses, compaction storms, and hot partitions from channels in popular servers with millions of members.

Discord's engineering team published detailed blog posts about both migrations, providing unusually specific technical details about what broke and how they fixed it. These blog posts are among the best public case studies of database migration at scale.

## How to Approach

- **Walk through each migration chronologically** — describe the specific pain point that triggered each move, not a generic comparison
- **Emphasize the data services layer** — this is the most important piece, and many candidates skip it
- **Include specific numbers** — migration speed, latency improvements, cluster sizes
- **Explain WHY ScyllaDB fixes Cassandra's problems** — at the architecture level (shard-per-core, no GC), not just "it's faster"
- **Connect the data model to the access patterns** — partition key = channel_id, clustering key = message_id

## Key Points to Cover

### 1. MongoDB to Cassandra (2017)

Discord initially stored messages in MongoDB, a document database with a single-primary replication model. As message volume grew, MongoDB's limitations became acute:

**Single-primary write bottleneck**: All writes go to one node. MongoDB's replication model (one primary, multiple secondaries) means write throughput is bounded by a single machine's capacity. For a messaging platform where every sent message, edit, reaction, and deletion is a write, this ceiling is reached quickly.

**Sharding pain**: MongoDB sharding in 2016-2017 was operationally complex. The specific difficulties included:

- Choosing a shard key that balances writes without creating hot shards
- Managing chunk migrations (background process that moves data between shards for rebalancing)
- Handling jumbo chunks — chunks that exceeded the maximum size and could not be split, causing imbalanced shards
- Performance degradation during rebalancing as chunk migrations compete with user traffic for I/O

**Cassandra's appeal for this workload**: Cassandra offered three critical properties:

- Masterless writes — no single bottleneck, any node accepts writes for any partition via the coordinator pattern
- Linear horizontal scaling — add nodes to increase throughput proportionally, with automatic data redistribution via consistent hashing
- Tunable consistency — write at `LOCAL_QUORUM` for durability, read at `ONE` for speed on non-critical paths

**Data model**: Discord modeled messages with **partition key = channel_id** and **clustering key = message_id** (a Snowflake ID — a 64-bit integer encoding timestamp, worker ID, and sequence number, making it time-sortable).

This gives chronological message ordering within a channel for free: reading messages in a channel is a single-partition range scan ordered by the clustering key. The query "give me the last 50 messages in channel X" is:

```sql
SELECT * FROM messages
WHERE channel_id = ?
ORDER BY message_id DESC
LIMIT 50;
```

This is a single-partition range query — the ideal Cassandra access pattern. No scatter-gather, no cross-node coordination.

### 2. Cassandra Pain Points (2020-2022)

As Discord's Cassandra cluster grew to 177 nodes storing trillions of messages, several problems compounded:

**JVM garbage collection pauses**: Cassandra runs on the JVM. Stop-the-world GC pauses (CMS or G1 collector) caused latency spikes of 500ms to 2 seconds. These were unpredictable — a node might serve requests at sub-millisecond latency for minutes, then freeze for a full second during a GC pause.

The pauses got worse as heap size grew (more objects to scan), creating a fundamental tension:

- Larger heaps = more data cached in memory = fewer disk reads = better average performance
- Larger heaps = longer GC pauses = worse tail latency = unpredictable user experience

Tuning GC parameters (switching from CMS to G1, adjusting heap regions, tuning pause time targets, configuring concurrent GC threads) provided temporary relief but never eliminated the problem. The JVM's garbage collector is fundamentally incompatible with latency-sensitive workloads at large heap sizes.

**Compaction storms**: Cassandra's SizeTieredCompactionStrategy (STCS) merges SSTables when enough same-sized tables accumulate. During compaction:

- The node temporarily needs storage for both the input SSTables and the output SSTable — up to 2x the data size
- Disk I/O is consumed by compaction reads and writes, competing with user-facing reads
- CPU is consumed by merge-sorting and decompressing/recompressing data

This I/O storm degraded read performance because compaction and user reads compete for disk bandwidth with no prioritization in Cassandra. LeveledCompactionStrategy (LCS) reduces space amplification but increases write amplification, creating a different set of problems for Discord's write-intensive workload.

**Hot partitions**: Popular Discord channels — servers with millions of members like those for major games, streamers, or communities — created massive partitions. This caused two problems:

- Reading recent messages in a large partition requires checking many SSTables (bloom filter check, index lookup, data read — per SSTable)
- Hot partitions receive disproportionate write traffic, creating skewed load distribution. One node handling a viral channel could be at 95% utilization while neighboring nodes sit at 10%

**Read latency tail**: Before compaction merges SSTables, reads for a given partition must check multiple SSTables. The p99 read latency was unpredictable, spiking during compaction or after periods of heavy writes that created many small, uncompacted SSTables. Users experienced this as intermittent slowness when scrolling through message history.

### 3. The Data Services Layer

Before migrating databases, Discord built a **Rust-based data services layer** communicating via gRPC. This was arguably more impactful than the database migration itself.

**Request coalescing**: When hundreds or thousands of users open the same popular channel simultaneously, the naive approach sends hundreds of identical database queries. The data service coalesces them:

1. The first request for `channel_id=12345` triggers a database query
2. All subsequent requests for the same `channel_id` arriving while the query is in-flight register as waiters on a shared future
3. When the database returns the result, it is fanned out to ALL waiting requests
4. Only ONE database query is executed regardless of how many users opened the channel simultaneously

This reduced database load by orders of magnitude for popular channels. Consider a server with 500,000 concurrent users all opening the same announcements channel. Without coalescing: 500,000 database queries. With coalescing: 1 database query. The database sees a 500,000x reduction in load for that specific access pattern.

**Consistent hash routing by channel_id**: All gRPC requests for a given `channel_id` are routed to the same data service instance (via consistent hashing on the channel_id). This is critical because it enables:

- **Effective per-instance caching** — the same instance always handles the same channels, so its in-memory cache has high hit rates. A cache on a random instance would have poor hit rates because requests for the same channel scatter across instances.
- **Request coalescing correctness** — coalescing only works if concurrent requests for the same data arrive at the same instance. Without consistent routing, two requests for the same channel could arrive at different instances, each triggering a separate database query.
- **Predictable memory usage** — each instance caches a deterministic subset of channels. Memory usage per instance is proportional to the number of channels it owns, not the total number of channels.

**Read-through caching**: The data service caches hot channel data in memory. On a cache miss, it fetches from the database, caches the result, and serves subsequent reads from cache. Cache invalidation on writes ensures consistency — when a message is sent to a channel, the owning data service instance invalidates its cache for that channel.

Critically, this layer **decoupled the API from the database**. The API talks to the data service via gRPC. The data service talks to the database. When the time came to migrate from Cassandra to ScyllaDB, the API layer required zero changes. The database swap happened entirely behind the data service abstraction.

### 4. Why Not Just Fix Cassandra?

Before committing to a migration, it is worth asking: could Discord have fixed Cassandra's problems without switching databases?

**GC tuning**: Discord tried multiple GC configurations — CMS, G1, adjusting heap sizes, tuning GC thread counts and pause targets. Each configuration traded one problem for another. Larger young generation reduced minor GC frequency but increased major GC pause duration. The fundamental issue is that JVM garbage collection introduces unpredictable latency pauses that cannot be fully eliminated, only shifted.

**Compaction strategy changes**: Switching from STCS to LCS would reduce read amplification but increase write amplification — problematic for Discord's write-heavy messaging workload. TimeWindowCompactionStrategy (TWCS) works well for pure time-series data but does not fit well for message data that gets edited and deleted.

**Cassandra version upgrades**: Newer Cassandra versions (4.0+) improved compaction and GC behavior incrementally, but the fundamental JVM-based architecture remained the same. No Cassandra version eliminates GC pauses.

The conclusion: the problems were architectural (JVM runtime, thread contention model), not configuration issues. A different engine with the same data model was the right solution.

### 5. Cassandra to ScyllaDB (2023)


ScyllaDB is a **C++ rewrite of Cassandra** that is wire-protocol compatible — same CQL query language, same drivers, same data model. But the runtime architecture is fundamentally different:

**No JVM = no GC pauses**: ScyllaDB is written in C++ using the Seastar framework. Memory management is explicit, not garbage-collected. This single difference eliminated Cassandra's most painful operational problem. Latency became predictable — no more random 500ms-2s freezes during stop-the-world collection.

**Shard-per-core architecture**: Each CPU core owns a dedicated shard of data with its own:

- Memory allocator (no cross-core lock contention on malloc/free)
- I/O scheduler (each core manages its own disk I/O queue)
- Task scheduler (cooperative multitasking within a core, no OS thread preemption)
- Network connections (each core handles its own set of client connections)

Cores communicate via explicit message passing, never shared memory or locks. This eliminates cross-thread contention that plagued Cassandra, where multiple threads compete for locks on shared data structures (memtables, caches, compaction queues). In Cassandra, a compaction thread holding a lock can stall a request-serving thread. In ScyllaDB, each core's shard is fully independent.

**I/O scheduler**: ScyllaDB's I/O scheduler controls disk access patterns, assigning priorities to different I/O classes. User-facing reads get higher priority than background compaction I/O. In Cassandra, compaction and user reads compete for disk bandwidth with no differentiation, causing the compaction storms that degraded Discord's read latency.

**Results**: Discord saw p99 latency drop dramatically and become stable. The latency distribution tightened: p50 and p99 converged, indicating consistent performance rather than the bimodal distribution caused by GC pauses. Predictable latency is often more valuable than lower average latency.

### 5. Migration Execution

The migration from Cassandra to ScyllaDB was executed with remarkable speed and precision:

| Metric | Value |
|--------|-------|
| Duration | 9 days |
| Throughput | 3.2 million records per second |
| Total data | Trillions of messages |
| Tooling | Rust-based Spark migrator on ScyllaDB's Spark Migrator framework |

**Dual-write strategy**: During migration, all new writes went to BOTH Cassandra and ScyllaDB simultaneously. This ensured:

- No data was lost during the transition window
- Both databases had identical recent data for validation
- The team could cut back to Cassandra instantly if ScyllaDB showed problems

**Validation**: Read results were compared from both databases to verify consistency before the final cutover. Any discrepancies were investigated and resolved before cutting production traffic to ScyllaDB.

The data services layer made this migration dramatically simpler. Because the API layer was decoupled from the database by the gRPC data service, the migration was invisible to the rest of the application. Only the data service layer needed changes — swapping its database client from Cassandra to ScyllaDB drivers (which are wire-compatible, so even the driver change was minimal).

The 9-day timeline is notable. A migration that takes months creates a long window of dual-system complexity: both databases must be operated, monitored, and maintained simultaneously. Discord's investment in fast, parallel migration tooling (written in Rust for performance) minimized this window.

### 6. Superdisk Topology

Discord's ScyllaDB nodes use a hybrid storage topology they call "Superdisk," designed to optimize both the write and read paths separately:

**Local NVMe SSDs for the commit log** (write path):

- The commit log is a sequential append-only file that records every write before it reaches the memtable
- Local NVMe SSDs provide sub-100-microsecond latency for these sequential writes
- Local SSDs are physically attached to the compute instance — no network hop, no shared storage contention
- This minimizes write latency, which directly impacts user-perceived message send time

**Persistent disks for SSTables** (read path):

- SSTable data files are stored on Google Cloud Persistent Disks
- Persistent disks survive instance termination or failure — data is durable even if the VM dies unexpectedly
- High capacity (terabytes per volume) accommodates the large SSTable files that result from compaction
- Sufficient sequential read throughput for SSTable access patterns (SSTables are read sequentially during range scans)

**RAID1 configuration**: Persistent disks are mirrored in RAID1 for redundancy at the storage level, in addition to Cassandra/ScyllaDB's replication factor across nodes. This provides defense-in-depth:

- Individual disk failure: survived by RAID1 mirror
- Entire node failure: survived by replication factor (data exists on other nodes)
- Availability zone failure: survived by rack-aware replica placement

This hybrid approach optimizes for the distinct I/O characteristics of each path. The commit log needs low-latency sequential writes (NVMe delivers this). SSTables need durable, high-capacity storage with good sequential read throughput (persistent disks deliver this). The Superdisk topology provides both without compromise — you do not have to choose between performance and durability.

### 7. Lessons in Migration Strategy

Discord's two migrations illustrate several universal principles for staff-level engineers:

**Build the abstraction layer first**: The data services layer was built before the ScyllaDB migration, which made the migration tractable. Without it, swapping databases would have required changes across every service that accessed messages — a far larger and riskier project. The abstraction layer is the enabler of future flexibility.

**Dual-write for safety**: Writing to both old and new databases during migration ensures you can cut back to the old database instantly if problems arise. The cost is temporary write amplification and the complexity of maintaining consistency between two systems. But the safety guarantee is worth it for a migration of this scale.

**Migrate for specific, measurable pain**: MongoDB was replaced because of write scalability bottlenecks (measurable: write latency p99, write queue depth). Cassandra was replaced because of GC pauses and compaction storms (measurable: latency p99 spikes, compaction pending tasks). Neither migration was driven by theoretical preferences or conference hype — both were driven by metrics that were actively hurting users.

**Wire-protocol compatibility reduces risk**: ScyllaDB's CQL compatibility with Cassandra meant the data model, query language, and drivers were identical. This dramatically reduced migration risk compared to a migration that also requires remodeling data, rewriting queries, or rebuilding operational tooling. When choosing a migration target, compatibility with your existing system reduces the blast radius.

## The Counter-Argument

If your data fits in a single PostgreSQL instance — or even a modestly scaled one with read replicas — use that. Each of Discord's migrations cost months of engineering effort from senior engineers. The operational complexity of running a 177-node Cassandra cluster (or a large ScyllaDB cluster) is enormous compared to a managed PostgreSQL instance.

The Rust data services layer was the real hero of this story. Request coalescing and consistent hash routing would have significantly improved Cassandra's performance on their own, potentially deferring or eliminating the need for the ScyllaDB migration. If Discord had built the data services layer earlier, they might have tolerated Cassandra's limitations for much longer.

The lesson: before migrating your database, optimize the layer above it. Caching, request coalescing, connection pooling, and query optimization often deliver more impact than a database swap — with far less risk and engineering cost.

Also worth noting: ScyllaDB's wire-protocol compatibility with Cassandra made this migration unusually clean. Most database migrations require rewriting queries, changing data models, and rebuilding operational tooling. Discord's migration was simpler specifically because ScyllaDB is API-compatible with Cassandra. This is not the general case — migrating from PostgreSQL to DynamoDB, for example, requires a complete rewrite of the data access layer and data model.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The Rust data services layer was more impactful than the database change itself**: Request coalescing (merging hundreds of identical queries into one) and consistent hash routing (ensuring cache locality per channel) reduced database load by orders of magnitude. This architectural pattern — a stateful, intelligent proxy between application and database — is widely applicable and often more effective than optimizing the database itself.

2. **ScyllaDB's shard-per-core architecture eliminates the JVM's biggest weakness**: Garbage collection pauses are the number one operational pain point for Cassandra at scale, and no amount of GC tuning (CMS, G1, ZGC, Shenandoah) fully eliminates them. ScyllaDB's C++ implementation with explicit memory management and per-core isolation removes this entire category of problems. The lesson: runtime characteristics (GC behavior, thread contention patterns) matter as much as the data model.

3. **Migration speed matters — 9 days at 3.2M records/second**: Having the right migration tooling (Rust + Spark framework) is as important as choosing the right target database. A migration that takes months creates a long window of dual-system complexity, increased operational risk, and engineering distraction. Discord's investment in fast, reliable migration tooling paid off by minimizing this window.

4. **The Superdisk topology is creative infrastructure engineering**: Combining persistent disks for durability with NVMe SSDs for performance optimizes for the distinct requirements of the write path (commit log needs low-latency sequential writes) and read path (SSTables need durable, high-capacity storage). This is the kind of infrastructure-level thinking that distinguishes staff engineers — understanding that different I/O paths have different requirements and engineering the storage topology accordingly.

5. **Discord's Cassandra data model was correct — the engine was the bottleneck**: Partition key = channel_id, clustering key = message_id is a textbook-perfect Cassandra data model for a messaging workload. The problems were not in the data model but in the runtime: JVM GC pauses, compaction I/O storms, and cross-thread contention. This is an important distinction — sometimes you need a different engine for the same data model, not a different data model.

6. **Every migration was driven by a specific, measurable pain point — not theoretical concerns**: MongoDB was replaced because single-primary writes bottlenecked. Cassandra was replaced because GC pauses caused p99 latency spikes and compaction storms degraded read performance. If you cannot point to a specific metric that is actively broken, do not migrate. The engineering cost of a database migration (months of work, dual-system operational complexity, risk of data loss or inconsistency) is only justified by concrete, measurable problems.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]], [[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]], [[../../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]], [[../../../part_1_foundations/03_databases/04_recovery/recovery|Recovery]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]], [[../../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]], [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]]
- **Related deep-dives**: [[cassandra_vs_postgres|Cassandra vs PostgreSQL]], [[../01_what_happens_when/postgres_insert|What Happens When: PostgreSQL INSERT]]
- **Design exercises**: [[../../08_high_level_design/04_twitter_timeline|Twitter Timeline]], [[../../08_high_level_design/06_social_graph_service|Social Graph Service]]
