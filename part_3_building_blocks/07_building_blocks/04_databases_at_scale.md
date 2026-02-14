# Building Block 04: Databases at Scale

## What It Is

This building block covers the techniques for operating databases beyond single-node capacity: **read replicas**, **connection pooling**, **sharding**, and the **SQL vs NoSQL vs NewSQL** landscape.

The key insight: scaling a database is not just about picking the right technology — it's about understanding your access patterns and choosing the **simplest approach that handles your load**. Most teams shard too early. Most teams pick NoSQL for the wrong reasons. The staff-level answer is almost always: "Start with PostgreSQL, scale vertically, add read replicas and caching, and only shard when you have concrete evidence that single-node write throughput is the bottleneck."

Every system design interview eventually comes down to a data storage decision. This building block gives you the vocabulary and decision framework to make that decision confidently — and, more importantly, to explain *why* you're delaying complexity.

---

## When to Use It

| Situation | Technique | Why |
|-----------|-----------|-----|
| Read latency is too high | Indexes, then read replicas, then caching | Most "slow database" problems are missing indexes |
| Too many database connections | Connection pooling (PgBouncer, ProxySQL) | Each connection costs ~10MB RAM; pooling multiplexes thousands of app connections onto dozens of DB connections |
| Read traffic exceeds single-node capacity | Read replicas + load balancing | Separate read and write paths |
| Write traffic exceeds single-node capacity | Sharding (only after exhausting batching, async writes, partitioning) | Distribute writes across multiple nodes |
| Need flexible schema with rapid iteration | Document store (MongoDB) | Schema changes without migrations |
| Need ultra-low-latency key-value lookups | DynamoDB or Redis | Single-digit millisecond reads at any scale |
| Need full ACID across distributed nodes | NewSQL (CockroachDB, Spanner, TiDB) | SQL semantics with automatic sharding |
| Data must reside in specific regions | Geo-sharding or Spanner | Regulatory compliance, latency requirements |
| Time-series data at high volume | TimescaleDB, ClickHouse, or Cassandra | Optimized for append-heavy, time-range queries |

**The decision cascade:**

```
Is your database slow?
├── Are you missing indexes? → Add indexes (EXPLAIN ANALYZE)
├── Are you running N+1 queries? → Fix application code
├── Are reads the bottleneck?
│   ├── Can you cache results? → Add Redis / application cache
│   ├── Can you tolerate staleness? → Add read replicas
│   └── Is data static/semi-static? → CDN or materialized views
├── Are writes the bottleneck?
│   ├── Can you batch writes? → Batch inserts, group commits
│   ├── Can you write async? → Queue writes, drain to DB
│   ├── Do you have unnecessary indexes? → Remove write-path indexes
│   └── Single table too large? → Native table partitioning
├── Are connections the bottleneck?
│   └── Always → PgBouncer / ProxySQL
└── Nothing above works?
    └── NOW consider sharding
```

---

## How It Works

### Read Replicas

The most common first step in scaling a database. The leader (primary) handles all writes. One or more replicas (followers) receive a copy of every write via replication and handle read traffic.

```mermaid
graph TD
    subgraph Application
        W[Write Requests]
        R[Read Requests]
    end

    subgraph Database Cluster
        L[Leader / Primary]
        R1[Replica 1]
        R2[Replica 2]
        R3[Replica 3]
    end

    W -->|All writes| L
    L -->|Async replication| R1
    L -->|Async replication| R2
    L -->|Async replication| R3
    R -->|Load balanced| R1
    R -->|Load balanced| R2
    R -->|Load balanced| R3
```

**Replication modes:**

| Mode | Consistency | Write Latency | Durability |
|------|------------|---------------|------------|
| **Asynchronous** | Eventually consistent reads | Low (leader doesn't wait) | Risk of data loss on leader failure |
| **Synchronous** | Strong consistency on synced replica | High (leader waits for ACK) | No data loss if synced replica survives |
| **Semi-synchronous** | One replica is synchronous, rest are async | Medium | Compromise: one guaranteed copy |

**Replication lag and its consequences:**

Async replication means replicas may be seconds behind the leader. This causes real bugs:

- User writes a comment, refreshes, and doesn't see their own comment (read hit a stale replica)
- User updates their profile, another page shows old data
- An analytics query on a replica misses recent data

**Read-your-writes consistency:** Route reads from the same user who just performed a write to the leader (or to a replica known to be caught up). Implementation:

```
After write:
  1. Record (user_id, write_timestamp) in session or cache
  2. On subsequent read from same user:
     - If (now - write_timestamp) < staleness_threshold:
         Route to leader
     - Else:
         Route to any replica
```

**Failover — promoting a replica to leader:**

When the leader fails, a replica must be promoted. This is the most dangerous moment in database operations:

```
Normal operation:
  Leader ──write──> Replica A (in sync)
                ──> Replica B (2 seconds behind)

Leader fails:
  Promote Replica A to new leader
  Replica B now follows Replica A

  RISK: Replica B may have transactions that Replica A doesn't
        (if B received a write that A hadn't replicated yet)
  RISK: Split-brain if old leader comes back online
        and both think they're the leader
```

Split-brain prevention: Use a consensus mechanism (etcd, ZooKeeper) or a cloud-managed failover (AWS RDS Multi-AZ) to ensure exactly one leader at all times.

---

### Connection Pooling

Databases have limited connections. PostgreSQL's default is 100 concurrent connections. Each connection costs approximately 10MB of RAM (process fork, buffers, catalog cache). At microservices scale, this becomes a hard wall:

```
100 services × 10 instances each × 2 connections per instance = 2,000 connection attempts
PostgreSQL max_connections = 100

Result: Connection refused errors, cascading failures
```

**PgBouncer** (the standard for PostgreSQL):

PgBouncer sits between your application and PostgreSQL, multiplexing many client connections onto a small pool of server connections.

```
┌─────────────┐     ┌──────────────┐     ┌────────────────┐
│ Service A    │────>│              │     │                │
│ (50 conns)   │     │              │     │                │
├─────────────┤     │  PgBouncer   │────>│  PostgreSQL    │
│ Service B    │────>│              │     │  (30 server    │
│ (50 conns)   │     │  (100 client │     │   connections) │
├─────────────┤     │   connections│     │                │
│ Service C    │────>│   pooled to  │     │                │
│ (50 conns)   │     │   30 server) │     │                │
└─────────────┘     └──────────────┘     └────────────────┘

150 application connections → 30 database connections
```

**Pooling modes:**

| Mode | Behavior | Throughput | Limitations |
|------|----------|-----------|-------------|
| **Transaction** | Connection returned to pool after each transaction completes | Best throughput — connection idle time is minimized | Cannot use session-level features (SET, prepared statements across transactions) |
| **Session** | Connection held for the entire client session | Lower throughput but full feature compatibility | Not much better than no pooling if sessions are long |
| **Statement** | Connection returned after each SQL statement | Most aggressive multiplexing | Breaks multi-statement transactions, prepared statements |

**Transaction pooling** is the default and correct choice for 95% of applications. Use session pooling only if you rely on PostgreSQL session variables or temp tables.

**ProxySQL** (the standard for MySQL):

ProxySQL provides the same connection multiplexing plus additional features:

- **Read/write splitting**: Automatically routes SELECT to replicas, writes to the leader
- **Query caching**: Cache query results inside the proxy
- **Query rewriting**: Rewrite slow queries at the proxy layer
- **Connection multiplexing**: Same as PgBouncer but for MySQL

---

### Sharding (Partitioning)

Sharding distributes data across multiple database instances (shards). Each shard holds a subset of the total data. This is the nuclear option — it adds enormous complexity but is the only way to scale writes beyond a single node.

#### Hash-Based Sharding

The simplest approach: hash the shard key and use modulo to pick a shard.

```
shard_id = hash(shard_key) % num_shards
```

```
                    hash(user_id) % 4

User 101 ──hash──> 2  ──> Shard 2
User 202 ──hash──> 0  ──> Shard 0
User 303 ──hash──> 1  ──> Shard 1
User 404 ──hash──> 3  ──> Shard 3
User 505 ──hash──> 2  ──> Shard 2

┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
│ Shard 0  │  │ Shard 1  │  │ Shard 2  │  │ Shard 3  │
│          │  │          │  │          │  │          │
│ User 202 │  │ User 303 │  │ User 101 │  │ User 404 │
│ ...      │  │ ...      │  │ User 505 │  │ ...      │
│          │  │          │  │ ...      │  │          │
└──────────┘  └──────────┘  └──────────┘  └──────────┘
```

**Pros:**
- Uniform distribution of data (assuming a good hash function)
- Simple to implement

**Cons:**
- Range queries require scatter-gather across ALL shards (e.g., "all users created between Jan 1 and Jan 31" must hit every shard)
- Resharding is catastrophic: changing `num_shards` from 4 to 5 means almost every key maps to a different shard — all data must move

#### Range-Based Sharding

Assign contiguous ranges of the shard key to each shard.

```
Shard 1: user_id    1 - 1,000,000
Shard 2: user_id    1,000,001 - 2,000,000
Shard 3: user_id    2,000,001 - 3,000,000
Shard 4: user_id    3,000,001+

┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
│   Shard 1    │  │   Shard 2    │  │   Shard 3    │  │   Shard 4    │
│  1 - 1M      │  │  1M - 2M     │  │  2M - 3M     │  │  3M+         │
│              │  │              │  │              │  │              │
│ Efficient    │  │ Efficient    │  │              │  │ HOT SHARD    │
│ range scans  │  │ range scans  │  │              │  │ (newest      │
│ within shard │  │ within shard │  │              │  │  users here) │
└──────────────┘  └──────────────┘  └──────────────┘  └──────────────┘
```

**Pros:**
- Range queries within a shard are efficient (date ranges, alphabetical ordering)
- Easy to understand and debug

**Cons:**
- Hotspot risk: if the shard key has temporal locality (e.g., auto-incrementing IDs), the most recent shard receives all writes
- Uneven shard sizes if data distribution is skewed

#### Consistent Hashing

Solves the resharding problem. Nodes and keys are mapped onto a ring. Each key belongs to the first node clockwise from its position.

```
          Node A
         /      \
        /        \
   Node D         Node B
        \        /
         \      /
          Node C

Adding Node E between A and B:
  - Only keys between A and E need to move
  - All other keys stay put

Without consistent hashing (hash % N):
  - Changing N from 4 to 5 moves ~80% of keys

With consistent hashing:
  - Adding 1 node moves ~1/N of keys (~20%)
```

**Virtual nodes** improve balance: each physical node owns multiple positions on the ring. A node with 2x capacity gets 2x virtual nodes.

#### Shard Key Selection

**THE most important decision in sharding.** Get it wrong and you're stuck with cross-shard queries, hot shards, and an eventual painful re-sharding.

**A good shard key must:**
1. **Distribute data evenly** across shards (no hot shards)
2. **Distribute traffic evenly** across shards (no hot shards by access pattern)
3. **Support your most common queries** without cross-shard joins
4. **Be immutable** — changing a row's shard key means moving it between shards

**Shard key examples by domain:**

| System | Shard Key | Why |
|--------|-----------|-----|
| Social network | `user_id` | All of a user's data on one shard — posts, friends, settings |
| Multi-tenant SaaS | `tenant_id` | Tenant isolation, all tenant data co-located |
| E-commerce orders | `customer_id` | Customer's order history on one shard |
| Chat application | `channel_id` or `conversation_id` | All messages in a conversation together |
| Time-series metrics | `entity_id + time_bucket` | Compound key: entity for co-location, time for partitioning |
| Ride-sharing | `city_id` | Geographic locality, no cross-city queries |

**Anti-pattern — bad shard keys:**
- `order_id`: Every "show me my orders" query becomes a scatter-gather across all shards
- `timestamp`: All writes go to the most recent shard (massive hotspot)
- `email`: Uneven distribution (some letter frequencies are higher), and emails can change

---

### SQL vs NoSQL Selection

Choosing the right database type is not about scale — it's about **access patterns** and **consistency requirements**.

| Dimension | SQL (PostgreSQL) | Document (MongoDB) | Wide-Column (Cassandra) | Key-Value (DynamoDB) |
|-----------|-----------------|-------------------|----------------------|---------------------|
| **Schema** | Strict, enforced at write time | Flexible, schema-on-read | Column families, wide rows | Key-value pairs, schemaless |
| **Transactions** | Full ACID, multi-row, multi-table | Single-document ACID (multi-doc since 4.0) | No multi-partition transactions | Single-item transactions |
| **Joins** | Full SQL joins, subqueries | Limited (`$lookup`, slow) | None — denormalize at write time | None — denormalize at write time |
| **Scaling model** | Vertical + read replicas (shard manually) | Built-in sharding (mongos router) | Built-in, masterless ring topology | Fully managed, auto-scaling |
| **Consistency** | Strong (serializable available) | Strong per-document, eventual across shards | Tunable (ONE, QUORUM, ALL) | Strong or eventual (per-request) |
| **Best for** | Complex queries, joins, strong consistency | Flexible schemas, nested documents, rapid iteration | Write-heavy, time-series, wide-row data | Simple lookups, ultra-low latency, serverless |
| **Worst for** | Ultra-high write throughput without sharding | Complex transactions across documents | Ad-hoc queries, joins | Any query beyond key lookup |

**Decision framework:**

```
Do you need joins across entities?
├── Yes → SQL (PostgreSQL, MySQL)
│   └── Do you need distributed transactions?
│       ├── Yes → NewSQL (CockroachDB, Spanner)
│       └── No → Single-node SQL + read replicas
├── No → Consider NoSQL
│   ├── Is your access pattern key → value?
│   │   ├── Yes → DynamoDB or Redis
│   │   └── No, I query by multiple fields
│   │       ├── Mostly time-range queries → Cassandra or TimescaleDB
│   │       ├── Flexible, nested documents → MongoDB
│   │       └── Full-text search → Elasticsearch
│   └── Actually, I'm not sure → Start with PostgreSQL
└── "I want NoSQL because it scales better"
    └── Stop. PostgreSQL + proper scaling handles most workloads.
       Revisit this decision with concrete performance data.
```

### NewSQL: The "Best of Both Worlds"

CockroachDB, TiDB, Google Spanner: SQL semantics with automatic sharding and distributed transactions.

**How they work:**
- Data is automatically split into ranges (CockroachDB) or regions (Spanner)
- Each range is replicated via Raft (CockroachDB/TiDB) or Paxos (Spanner)
- Distributed transactions use two-phase commit across ranges
- SQL query optimizer understands data distribution and pushes computation to the right nodes

**The trade-off:**
- You get SQL + auto-sharding + distributed ACID
- You pay with: higher per-query latency (cross-node coordination), operational complexity, cost
- Spanner requires TrueTime (atomic clocks + GPS) for global consistency — not available outside Google Cloud

**When NewSQL makes sense:**
- You genuinely need ACID transactions across a sharded dataset
- Your team doesn't have the expertise to build and operate custom sharding
- You can tolerate 2-10ms per transaction instead of <1ms on a single node

---

## The "Don't Shard" Case Study: Lessons from Production

One of the most powerful insights for staff-level engineers: **the default answer should be "don't shard."** Several high-profile engineering organizations have demonstrated that PostgreSQL can scale far beyond what most teams assume.

**Context:** Multiple companies — including OpenAI (via Azure Cosmos DB for PostgreSQL / Citus), Figma, and Notion — have pushed PostgreSQL to remarkable scale before sharding. The recurring lessons:

### 1. Vertical Scaling First

Modern hardware is extraordinarily powerful. A single PostgreSQL instance with:
- 96+ cores
- 768GB+ RAM
- NVMe SSDs with 500K+ IOPS

...can handle far more traffic than most engineers expect. Before adding distributed systems complexity, ask: **have you actually maxed out a single beefy node?**

### 2. Connection Pooling Solves the Connection Problem

Many "we need to scale" situations are actually "we have too many connections" situations. PgBouncer in transaction mode multiplexes thousands of application connections onto a small pool of database connections. This alone can turn a "we need to shard" conversation into "actually, we're fine."

### 3. Read Replicas Before Sharding

Many "we need to shard" situations are actually "we need to scale reads" situations. If your workload is 95% reads and 5% writes (common for web applications), adding read replicas handles the read load without any of the distributed systems complexity.

### 4. Native Partitioning Is Not Sharding

PostgreSQL's built-in table partitioning (by range, list, or hash) gives you many benefits of sharding without the distributed systems overhead:

```sql
-- Range partitioning by date (common for time-series or event data)
CREATE TABLE events (
    id          BIGSERIAL,
    created_at  TIMESTAMPTZ NOT NULL,
    event_type  TEXT,
    payload     JSONB
) PARTITION BY RANGE (created_at);

CREATE TABLE events_2024_01 PARTITION OF events
    FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');
CREATE TABLE events_2024_02 PARTITION OF events
    FOR VALUES FROM ('2024-02-01') TO ('2024-03-01');

-- Benefits:
-- • Smaller indexes per partition (faster lookups)
-- • Partition pruning (query only touches relevant partitions)
-- • Easy data lifecycle (DROP old partitions instead of DELETE)
-- • All data still on one node — no distributed query overhead
```

### 5. When You Actually Must Shard

Only shard when:
- **Write throughput** exceeds what a single node can handle (typically >50K sustained writes/sec)
- **Data volume** exceeds single-node storage (>10TB practical limit for PostgreSQL)
- **Data locality** requirements mandate data in specific geographic regions
- **Multi-tenant isolation** requires tenant data on separate infrastructure

**The staff-level lesson:** Sharding adds enormous complexity — cross-shard queries, distributed transactions, rebalancing, operational burden. The right answer in most interviews is: *"I would delay sharding as long as possible by scaling vertically, adding connection pooling, read replicas, caching, and native partitioning. Here's where the boundary is where I'd actually need to shard..."*

---

## Implementation Patterns

### The Read Scaling Playbook (in order of complexity)

Execute these in order. Stop as soon as your performance is acceptable.

```
Step 1: Add indexes
  └── Run EXPLAIN ANALYZE on slow queries
  └── Add composite indexes for multi-column WHERE clauses
  └── Add covering indexes (INCLUDE) for common SELECT columns
  └── Impact: 10x-1000x improvement on specific queries

Step 2: Optimize queries
  └── Fix N+1 query patterns (add JOINs or batch loading)
  └── Replace SELECT * with specific columns
  └── Add LIMIT to unbounded queries
  └── Use EXISTS instead of COUNT(*) for existence checks
  └── Impact: 2x-100x improvement

Step 3: Add application-level caching (Redis)
  └── Cache frequently-read, rarely-changing data
  └── Cache computed results (aggregations, rankings)
  └── Use read-through or cache-aside pattern
  └── Impact: 10x-100x reduction in DB load for cached queries

Step 4: Add read replicas
  └── Route read-heavy queries to replicas
  └── Implement read-your-writes consistency for user-facing reads
  └── Use 2-5 replicas depending on read:write ratio
  └── Impact: Linear scaling of read capacity

Step 5: Add CDN for static/semi-static content
  └── API responses that change infrequently
  └── User profile images, static assets
  └── Impact: Removes entire classes of requests from your backend

Step 6: Denormalization / materialized views
  └── Pre-compute expensive joins into materialized views
  └── Refresh on schedule or via triggers
  └── Trade write-time computation for read-time speed
  └── Impact: 10x-100x for complex aggregation queries

Step 7: Shard (last resort)
  └── Only when read replicas are saturated AND you can't cache more
```

### The Write Scaling Playbook (in order of complexity)

```
Step 1: Batch writes
  └── Group individual inserts into batch inserts
  └── Use COPY instead of INSERT for bulk loading (PostgreSQL)
  └── Batch commit: group multiple transactions
  └── Impact: 10x-50x improvement in write throughput

Step 2: Async writes
  └── Write to a message queue (Kafka, SQS)
  └── Background workers drain queue to database
  └── Smooths write spikes, decouples producers from DB
  └── Impact: Absorbs 10x-100x traffic spikes

Step 3: Optimize indexes
  └── Every index slows down writes (index maintenance on INSERT/UPDATE)
  └── Remove unused indexes (pg_stat_user_indexes)
  └── Replace multiple single-column indexes with one composite index
  └── Impact: 2x-5x improvement per unnecessary index removed

Step 4: Native table partitioning
  └── Partition large tables by range (date) or hash
  └── Smaller indexes per partition → faster writes
  └── Old partitions can be moved to slower storage or dropped
  └── Impact: 2x-10x for time-series or append-heavy tables

Step 5: Shard
  └── Distribute writes across multiple database instances
  └── Choose shard key carefully (see Shard Key Selection above)
  └── Plan for resharding from day one
  └── Impact: Linear scaling of write capacity (with complexity cost)
```

### Vitess (YouTube / Slack's Approach)

MySQL-compatible sharding middleware that sits between your application and MySQL.

```
┌──────────────┐
│  Application │
│  (uses MySQL │
│   protocol)  │
└──────┬───────┘
       │
┌──────▼───────┐
│    VTGate    │  ← Query routing, aggregation, connection pooling
└──────┬───────┘
       │
┌──────▼───────────────────────────────────┐
│              VTTablet (per shard)          │
├──────────┬───────────┬───────────────────┤
│ Shard -80│ Shard 80- │  (range-based     │
│ (MySQL)  │ (MySQL)   │   sharding by     │
│          │           │   keyspace ID)    │
└──────────┴───────────┴───────────────────┘
```

**What Vitess handles:**
- **Automatic resharding**: Split a shard into two when it gets too large (online, no downtime)
- **Online schema changes**: Apply DDL across all shards safely
- **Query routing**: Parse SQL, determine which shard(s) to query, aggregate results
- **Connection pooling**: Built-in, reduces MySQL connection count

**Used by:** YouTube (origin), Slack, GitHub, Square, HubSpot

### CockroachDB / TiDB Pattern

Automatic range-based sharding with Raft consensus per range.

```
Data: [key1...key100] automatically split into ranges

  Range 1: key1-key33    → Node A (leader), Node B, Node C
  Range 2: key34-key66   → Node B (leader), Node C, Node A
  Range 3: key67-key100  → Node C (leader), Node A, Node B

Write to key50:
  1. Router determines: key50 is in Range 2
  2. Forward to Node B (leader of Range 2)
  3. Node B proposes write via Raft
  4. Majority (2 of 3) ACK → write committed
  5. Response to client

Distributed transaction (key20 + key50):
  1. Begin transaction
  2. Write key20 → Range 1 (Node A)
  3. Write key50 → Range 2 (Node B)
  4. Two-phase commit across Range 1 and Range 2
  5. Both commit or both abort
```

### The Outbox Pattern (Database + Events)

When you need to update the database AND publish an event atomically (e.g., "create an order AND send an OrderCreated event"), you can't use a distributed transaction across the database and the message queue.

**Solution:** Write both the business data and the event into the database in a single local transaction. A separate process reads the outbox and publishes events.

```
┌───────────────────────────────────────────────┐
│  Single Database Transaction                   │
│                                                │
│  1. INSERT INTO orders (...) VALUES (...)      │
│  2. INSERT INTO outbox (event_type, payload)   │
│     VALUES ('OrderCreated', '{...}')           │
│                                                │
│  COMMIT                                        │
└───────────────────────────────────────────────┘
                    │
                    ▼
┌───────────────────────────────────────────────┐
│  Outbox Poller (separate process)              │
│                                                │
│  1. SELECT * FROM outbox WHERE published = f   │
│  2. Publish to Kafka                           │
│  3. UPDATE outbox SET published = true         │
│                                                │
│  (or use CDC / Debezium to tail the WAL)       │
└───────────────────────────────────────────────┘
```

This guarantees at-least-once event delivery without distributed transactions. The consumer must be idempotent.

---

## Scale Characteristics

| Scale | Architecture | What Works | What Breaks |
|-------|-------------|------------|-------------|
| **10 QPS** | Single PostgreSQL, no pooling | Everything is simple. Direct connections. | Nothing — enjoy the simplicity. |
| **100 QPS** | Single PostgreSQL + proper indexes | Add EXPLAIN ANALYZE to your workflow. | Missing indexes cause visible latency. |
| **1K QPS** | PostgreSQL + PgBouncer + indexes | Connection pooling handles microservice connection explosion. | Slow queries from missing indexes, N+1 patterns. Lock contention on hot rows. |
| **10K QPS** | PostgreSQL + PgBouncer + read replicas + Redis cache | Read replicas handle read scale. Cache absorbs repeated queries. | Replication lag causes stale reads. Cache invalidation complexity. Connection limits on replicas. |
| **100K QPS** | Sharded PostgreSQL (Citus/Vitess) OR CockroachDB | Writes distributed across shards. Each shard is a manageable size. | Cross-shard queries become scatter-gather. Resharding operations. Schema changes across shards. Operational complexity 10x. |
| **1M QPS** | Custom sharding + heavy caching + read replicas per shard + CDN | You've built a distributed database. | Everything. At this point you're running a distributed database team — not an application team. Network partitions, shard rebalancing, global consistency, and a 24/7 on-call rotation. |

**Latency expectations by architecture:**

```
Single PostgreSQL (indexed query):     1-5ms
PostgreSQL + PgBouncer:                1-5ms (pooling adds <0.1ms)
Read replica (async):                  1-5ms read + 0-5s staleness
Redis cache hit:                       <1ms
CockroachDB (same-region):             5-15ms (Raft consensus)
CockroachDB (cross-region):            50-200ms (cross-region Raft)
Spanner (global):                      10-50ms (TrueTime)
Cross-shard scatter-gather:            50-200ms (depends on shard count)
```

---

## Trade-offs and Anti-patterns

### Anti-pattern 1: Premature Sharding

**The most common database scaling mistake.** Teams shard before exhausting vertical scaling, indexing, caching, and read replicas.

**Why it's harmful:**
- Sharding adds permanent architectural complexity
- Cross-shard queries are slow and hard to optimize
- Distributed transactions are fragile
- Schema migrations become multi-step operations
- Operational burden (monitoring, backup, restore) multiplies per shard

**The fix:** Follow the scaling playbooks above in order. Track the specific bottleneck (CPU, memory, IOPS, connections) before reaching for sharding.

### Anti-pattern 2: Wrong Shard Key

Choosing a shard key that creates hot spots or makes common queries cross-shard. Almost impossible to change after data is distributed.

**Example:** An e-commerce platform shards orders by `order_id`. Now every "show me my orders" query for a customer must scatter-gather across ALL shards. Should have sharded by `customer_id`.

**The fix:** Before choosing a shard key, list your top 10 queries by frequency. The shard key must support the top 3-5 queries without cross-shard access.

### Anti-pattern 3: Cross-Shard Joins

If your queries regularly need data from multiple shards, your sharding strategy is fundamentally wrong.

**Symptoms:**
- Query latency increases linearly with shard count
- Scatter-gather queries consume resources on every shard
- Fan-out amplification during traffic spikes

**The fix:** Re-evaluate your shard key. Co-locate data that's queried together. If joins are unavoidable, denormalize or use a separate aggregation layer.

### Anti-pattern 4: "NoSQL Because It Scales"

Many teams choose NoSQL for scalability, then discover they needed transactions, joins, or complex queries — and spend months building application-level workarounds for what PostgreSQL gives you for free.

**The reality:**
- MongoDB: Added multi-document transactions in 4.0 because customers needed them
- Cassandra: No joins means massive denormalization and data duplication
- DynamoDB: Single-table design is powerful but has a steep learning curve

**The fix:** Start with PostgreSQL unless you have a specific access pattern that demands NoSQL. "It scales" is not a specific access pattern.

### Anti-pattern 5: Ignoring Connection Pooling

Running out of database connections at 50 QPS because each microservice instance holds a pool of connections.

**The math:**
- 20 microservices × 5 instances × 10 connections per pool = 1,000 connections
- PostgreSQL `max_connections = 100` (default)
- Result: connection errors, cascading failures, 3am pages

**The fix:** Deploy PgBouncer (PostgreSQL) or ProxySQL (MySQL) from day one in any microservices architecture. It's trivial to set up and prevents an entire class of outages.

### Anti-pattern 6: Not Planning for Resharding

Deploying sharding with a fixed number of shards and no plan for splitting or rebalancing.

**What happens:**
- Data grows unevenly — one shard has 80% of the data
- You need to add shards — but your `hash % N` scheme moves most of the data
- Resharding requires downtime or a complex dual-write migration

**The fix:** Use consistent hashing or a sharding framework (Vitess, Citus) that supports online resharding from day one.

---

## Real-World Examples

### OpenAI
PostgreSQL with aggressive vertical scaling, PgBouncer for connection pooling, and native table partitioning. Delays sharding in favor of simpler scaling techniques. Demonstrates that even AI-scale workloads can run on PostgreSQL longer than most engineers expect.

### Notion
PostgreSQL sharded by `workspace_id` using custom middleware. Each workspace's data is co-located on a single shard, meaning most queries (loading a page, searching within a workspace) are single-shard. Cross-workspace queries (rare) use scatter-gather.

### Figma
PostgreSQL with PgBouncer. Vertically scaled a single PostgreSQL instance for years before sharding. Their engineering blog documents the deliberate decision to delay sharding — every month they didn't shard was a month they didn't pay the complexity tax.

### Uber
Moved from PostgreSQL to MySQL + Schemaless (a custom sharding layer). Later adopted CockroachDB for some workloads requiring distributed ACID. The migration from PostgreSQL was driven by specific replication and MVCC challenges at Uber's scale — not a general indictment of PostgreSQL.

### Slack
Uses Vitess for MySQL sharding. Migrated from a single MySQL instance as channel and message counts grew. Vitess handles automatic shard splitting and online schema changes across thousands of shards.

### Meta (Facebook)
MySQL sharded by `user_id` with a custom TAO cache layer in front. Thousands of MySQL shards, each relatively small. TAO provides a graph-aware caching layer that understands relationships (friends, likes, comments) and handles cache invalidation. This is one of the most sophisticated database scaling architectures in the world.

### Google Spanner
TrueTime-based globally distributed SQL database. Uses atomic clocks and GPS receivers in every data center to provide globally consistent timestamps. This enables serializable distributed transactions across continents. The gold standard for global consistency — but requires Google-scale infrastructure (literal atomic clocks in your data centers).

### Discord
Originally PostgreSQL, then migrated hot data (messages) to Cassandra for write-heavy, time-series access patterns. Messages are naturally partitioned by `channel_id + time_bucket`. Metadata and non-time-series data remained on PostgreSQL. Later migrated from Cassandra to ScyllaDB for better tail latency.

---

## Named Design Patterns

This building block participates in these [[07_building_blocks/building_blocks#Named Design Patterns|recurring patterns]]:

### Scaling Reads
Read replicas, caching integration, materialized views, CDN for static data. The core read scaling toolkit.
- **How databases enable it:** Read replicas distribute read load. Connection pooling prevents connection exhaustion. Query optimization reduces per-query cost.
- **Key technique:** Read-your-writes consistency — route the user who just wrote to the leader, everyone else to replicas.

### Scaling Writes
Sharding, batching, async writes, native partitioning. The core write scaling toolkit.
- **How databases enable it:** Sharding distributes write load across nodes. Partitioning distributes writes within a single node. Async writes via queue absorb spikes.
- **Key technique:** Shard key selection — the single most important decision in a sharded architecture.

### Dealing with Contention
Transactions, locking, optimistic concurrency control. Managing concurrent access to shared data.
- **How databases enable it:** `SELECT FOR UPDATE` for pessimistic locking. Version columns for optimistic concurrency. Serializable isolation for strongest guarantees.
- **Key technique:** Queue serialization — route all operations for the same entity to the same partition to eliminate contention at the application level.

### Multi-Step Processes
Outbox pattern — write business data and event in one database transaction. The bridge between databases and event-driven architectures.
- **How databases enable it:** Local ACID transaction guarantees that both the business write and the outbox entry succeed or fail together.
- **Key technique:** CDC (Change Data Capture) — instead of polling the outbox table, use Debezium to tail the WAL and publish changes to Kafka.

---

## Appears In Design Exercises

| Exercise | How Databases at Scale Is Used |
|----------|-------------------------------|
| [[08_high_level_design/04_twitter_timeline\|04: Twitter Timeline]] | Fan-out storage: tweet table sharded by `user_id`. Timeline materialization using pre-computed fan-out (write path) vs read-time assembly (read path). Read replicas for timeline reads. |
| [[08_high_level_design/06_social_graph\|06: Social Graph]] | Adjacency list storage for follower/following relationships. Graph queries at scale — "friends of friends" requires careful shard key selection to avoid cross-shard explosion. |
| [[08_high_level_design/13_realtime_analytics\|13: Analytics Dashboard]] | Time-series database for metric storage (TimescaleDB, ClickHouse). Pre-aggregation tables with materialized views. Partitioning by time range for efficient queries and data lifecycle management. |
| [[08_high_level_design/17_payment_processing\|17: Payment Processing]] | Strong consistency for the ledger — no eventual consistency acceptable for financial data. Outbox pattern for publishing payment events. Idempotency keys stored in the database to prevent double charges. |
| [[08_high_level_design/18_ride_matching\|18: Ride Matching]] | Geospatial queries (PostGIS) for finding nearby drivers. Driver and rider state storage with frequent updates. Sharding by `city_id` for geographic locality. |
| [[08_high_level_design/15_ab_testing\|15: A/B Testing]] | Experiment assignment storage — must be consistent (user always sees the same variant). Metric aggregation tables for experiment results. Read replicas for dashboard queries. |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | Order book storage requiring ultra-low-latency reads and writes. Trade ledger with strong consistency. Time-series storage for price history. Sharding by `symbol` for order book isolation. |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | Document storage with concurrent writes — CRDT or OT operations stored as append-only log. Snapshot compaction to prevent unbounded growth. Read replicas for viewing. |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery Platform]] | Multi-entity data model (restaurants, menus, orders, couriers, customers). Geospatial queries for courier-to-restaurant matching. Sharding by `city_id` for geographic locality. Read replicas for menu browsing. |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking]] | Seat inventory with high contention — hundreds of users trying to book the same seat. `SELECT FOR UPDATE` or optimistic locking for reservation. Sharding by `event_id` to isolate contention per event. |

---

## Connections

### Theory Foundations
- **[[03_databases/databases\|Module 03: Databases]]** — Storage engines (B-trees, LSM trees), indexing (the foundation for "add indexes first"), transactions (ACID guarantees that sharding complicates), recovery (WAL, the basis for replication)
- **[[04_distributed_systems/03_partitioning/partitioning\|Module 04.03: Partitioning]]** — The theory behind hash-based, range-based, and consistent hashing strategies covered in this building block
- **[[04_distributed_systems/02_replication/replication\|Module 04.02: Replication]]** — Leader-follower, multi-leader, and leaderless replication — the theory behind read replicas and failover
- **[[04_distributed_systems/04_consensus/consensus\|Module 04.04: Consensus]]** — Raft and Paxos — the algorithms that CockroachDB, TiDB, and Spanner use for distributed consistency

### Related Building Blocks
- **[[07_building_blocks/02_caching\|02: Caching]]** — Reduce database load by caching frequently-read data. The first line of defense before scaling the database itself.
- **[[07_building_blocks/03_message_queues\|03: Message Queues]]** — Enable the outbox pattern, async writes, and event-driven architectures that decouple write acceptance from write processing.
- **[[07_building_blocks/07_search_systems\|07: Search Systems]]** — Offload full-text search from the database to Elasticsearch/OpenSearch. Databases are bad at full-text search; don't try to make them do it.
- **[[07_building_blocks/01_load_balancing\|01: Load Balancing]]** — Distribute read traffic across replicas. Read/write splitting at the load balancer or proxy layer.
- **[[07_building_blocks/08_rate_limiting\|08: Rate Limiting]]** — Protect the database from traffic spikes. A rate limiter in front of the database prevents connection exhaustion.

### Textbook References
- **DDIA** Ch. 5: Replication — leader-follower, multi-leader, leaderless replication models
- **DDIA** Ch. 6: Partitioning — hash-based, range-based, and secondary index partitioning strategies
- **DDIA** Ch. 7: Transactions — ACID guarantees and how they're affected by distribution
- **Database Internals** Ch. 13-14: Distributed transactions, anti-entropy, and gossip protocols
- **OpenAI Engineering Blog**: PostgreSQL scaling approaches and operational lessons
- **Figma Engineering Blog**: "How Figma's databases team lived to tell the scale" — the case for delaying sharding
- **Vitess documentation**: Architecture overview and resharding mechanics
