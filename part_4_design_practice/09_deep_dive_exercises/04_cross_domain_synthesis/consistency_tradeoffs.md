# Cross-Domain Synthesis: Consistency Trade-offs

## The Question

Linearizability, serializability, snapshot isolation, causal consistency, eventual consistency --- these concepts appear in databases, distributed systems, caches, and even CPU architectures. Map the consistency spectrum across these domains. Where do real systems actually land on this spectrum, and why?

## Why This Is Asked

Consistency is the single most misunderstood concept in systems engineering. Engineers routinely conflate serializability (a database isolation level) with linearizability (a distributed systems property), or say "consistent" when they mean "not stale." This question tests whether a candidate can:

- Distinguish between isolation levels and consistency models --- related but fundamentally distinct concepts
- Place real production systems on the spectrum and explain **why** they chose their default
- Reason about the cost of stronger consistency in each domain
- Recognize that the trade-off is fundamentally the same everywhere: coordination cost vs. freshness guarantee

Staff engineers must make consistency choices weekly: choosing a database isolation level, configuring cache TTLs, deciding between synchronous and asynchronous replication. Getting this wrong causes data corruption (too weak) or performance collapse (too strong).

## How to Approach

- Define the consistency spectrum precisely in each domain, from strongest to weakest
- For each level, name a real system that defaults to it and explain the performance cost of going stronger
- Build the mapping table to show that each domain has an equivalent spectrum
- Identify where real systems actually land (spoiler: almost never at the strongest level)
- Explain where the cross-domain analogy breaks --- CPU consistency is not the same problem as distributed consistency, even though the trade-off shape is remarkably similar

## The Pattern Across Domains

### Domain 1: CPU/Hardware --- Memory Consistency Models

Modern CPUs reorder memory operations for performance. The memory consistency model defines what reorderings are visible to other cores.

**Sequential Consistency (SC):**

The strongest model. All cores observe memory operations in a single total order that is consistent with each core's program order. Lamport (1979) defined this as: "the result of any execution is the same as if the operations of all processors were executed in some sequential order, and the operations of each individual processor appear in this sequence in the order specified by its program."

Simple to reason about, but requires stalling the CPU pipeline on every shared-memory access to ensure global ordering. No modern general-purpose CPU defaults to sequential consistency because the performance cost is prohibitive.

**Total Store Order (TSO --- x86/x86-64):**

Stores are buffered in a per-core store buffer. A core can see its own stores immediately (store-buffer forwarding), but other cores see them only when they drain to the cache coherence layer (MESI/MOESI protocol).

The key reorderings allowed under TSO:

- A later load can appear to execute before an earlier store to a **different** address
- Loads are NOT reordered with respect to other loads
- Stores are NOT reordered with respect to other stores

Most multithreaded programs work correctly under TSO without explicit barriers. This is why x86 is considered "developer-friendly" for concurrent programming --- the store buffer is the only source of visible reordering, and it rarely manifests as bugs in practice.

The practical implication: lock-free algorithms on x86 "just work" for many patterns that would require explicit memory barriers on weaker architectures.

**Relaxed Ordering (ARM, RISC-V):**

Almost no ordering guarantees without explicit fence instructions. Permitted reorderings include:

- Loads reordered with loads
- Stores reordered with stores
- Loads reordered with stores (and vice versa)
- Even dependent loads can be reordered on some implementations (Alpha, historically)

Maximum performance: the CPU pipeline never stalls for memory ordering. But programmers must insert memory barriers at every synchronization point:

- ARM: `dmb` (data memory barrier), `dsb` (data synchronization barrier), `isb` (instruction synchronization barrier)
- RISC-V: `fence` instruction with configurable ordering constraints
- C/C++: `std::atomic` with `memory_order_acquire`, `memory_order_release`, `memory_order_seq_cst`

This is why lock-free algorithms that work on x86 can silently produce wrong results on ARM --- the stronger x86 model masked ordering bugs that ARM's weaker model exposes. The transition from x86 to ARM servers (AWS Graviton, Apple Silicon) has made this a practical concern for server-side engineers, not just embedded developers.

**The trade-off in numbers:** sequential consistency would require draining the store buffer on every store (tens of nanoseconds penalty per operation). TSO only requires draining on special instructions (`mfence`, `lock` prefix). Relaxed ordering never drains unless explicitly told to. The performance difference between SC and relaxed can be 2--5x for memory-intensive workloads.

### Domain 2: Databases --- Transaction Isolation Levels

SQL defines four isolation levels. Real databases implement variants with important deviations from the standard.

**Serializable:**

Transactions appear to execute one at a time in some serial order. The strongest isolation level.

Implementation approaches:

- PostgreSQL: **Serializable Snapshot Isolation (SSI)** --- tracks read/write dependencies using a serialization graph. When the graph detects a "dangerous structure" (two consecutive rw-dependency edges forming a potential cycle), one transaction is aborted. Optimistic: no locking overhead on reads, but abort rates increase under contention. Introduced in PostgreSQL 9.1 based on Cahill et al.'s research.
- InnoDB: **Gap locks and next-key locks** --- prevents phantom reads by locking not just existing rows but ranges (gaps between index entries). Pessimistic: lower concurrency because locks are held for the duration of the transaction, blocking other transactions from inserting into locked ranges.

The cost: PostgreSQL SSI can increase abort rates to 5--20% under high contention workloads. InnoDB gap locks can reduce throughput by 30--50% compared to Read Committed for write-heavy workloads. This is why almost no production system defaults to Serializable.

**Snapshot Isolation / Repeatable Read:**

Each transaction sees a consistent snapshot of the database as of its start time (PostgreSQL) or first read (MySQL). Write-write conflicts are detected: if two concurrent transactions modify the same row, the second to commit is aborted (first-committer-wins rule).

Critical subtlety: PostgreSQL's `REPEATABLE READ` is actually snapshot isolation, not the SQL standard's definition of Repeatable Read. The difference matters because snapshot isolation allows **write skew** --- a class of anomaly the SQL standard's Repeatable Read was intended to prevent.

Write skew example:

```
-- Two on-call doctors, each in their own transaction
-- Transaction T1:
SELECT count(*) FROM oncall WHERE active = true;  -- returns 2
UPDATE oncall SET active = false WHERE doctor_id = 'alice';

-- Transaction T2 (concurrent):
SELECT count(*) FROM oncall WHERE active = true;  -- returns 2 (snapshot!)
UPDATE oncall SET active = false WHERE doctor_id = 'bob';

-- Both commit successfully. Result: zero doctors on call.
-- No serial execution (T1;T2 or T2;T1) produces this outcome.
```

Neither transaction wrote to the same row, so no write-write conflict was detected. Each transaction's read was valid at snapshot time. But the combined effect violates the application invariant ("at least one doctor must be on call").

**Read Committed:**

Each **statement** (not transaction) sees the latest committed data at the time that statement begins executing. Between statements within the same transaction, the visible data can change if other transactions commit.

This is the default for:

- PostgreSQL (explicitly)
- Oracle Database (explicitly)
- SQL Server (with READ_COMMITTED_SNAPSHOT off)

It allows:

- Non-repeatable reads: read the same row twice within a transaction, get different values
- Phantom reads: re-execute a range query within a transaction, get a different set of rows

Read Committed provides good throughput because row-level locks are released at statement end, not transaction end. For the vast majority of web application request patterns (single-statement queries within short transactions), this is indistinguishable from Serializable.

**Read Uncommitted:**

Can see uncommitted data from other transactions (dirty reads). Almost never used in production. Even MySQL InnoDB internally treats Read Uncommitted as Read Committed for most operations. PostgreSQL does not implement it at all --- requesting Read Uncommitted silently gives you Read Committed.

### Domain 3: Distributed Systems --- Consistency Models

Distributed consistency is about what values replicas return when read, and in what order operations appear across nodes separated by an unreliable network.

**Linearizability:**

Every operation appears to take effect atomically at some point between its invocation and response. If operation A completes before operation B starts (in wall-clock time), then A's effect is visible to B. This is the "recency guarantee" --- you always read the most recent write.

Requirements for implementation:

- A consensus protocol (Paxos, Multi-Paxos, Raft) or a single leader that handles all reads and writes
- Writes require acknowledgment from a majority of replicas
- Reads must either go to the leader, use read leases, or read from a majority

Latency cost: dominated by the slowest replica in the majority quorum. For cross-datacenter deployments, every linearizable write takes at least one cross-datacenter round-trip (50--200ms depending on geography). This is a fundamental physics constraint --- the speed of light limits how fast consensus can complete across distance.

**Sequential Consistency:**

All operations appear in some total order consistent with each client's program order. Unlike linearizability, there is no real-time constraint --- the total order can lag behind wall-clock time arbitrarily.

Rarely implemented as a standalone guarantee in production systems. The distinction from linearizability is subtle enough that most systems either provide full linearizability (etcd, ZooKeeper for reads to the leader) or skip to something weaker (causal or eventual consistency).

**Causal Consistency:**

If operation A causally precedes B (A happened-before B via message passing, same-client ordering, or transitivity), then every node sees A before B. Operations that are concurrent (neither caused the other) may be seen in different orders by different nodes.

Implementation mechanisms:

- **Vector clocks**: O(n) space per operation where n is the number of nodes. Precisely tracks causality but metadata grows with cluster size.
- **Version vectors**: track per-replica version numbers. More compact for tracking data item versions.
- **Hybrid Logical Clocks (HLC)**: combine physical timestamps with logical counters. Compact (single 64-bit value), causal, and close to wall-clock time. Used by CockroachDB and MongoDB.

Causal consistency is attractive because it provides meaningful ordering guarantees (a reply always appears after the post it replies to) without requiring global coordination. Systems implementing variants: COPS (research), Eiger (research), MongoDB (with read concern "majority" and causal sessions enabled).

**Eventual Consistency:**

Given no new updates, all replicas will eventually converge to the same value. No ordering guarantees during the convergence window. The fastest and most available option.

Real examples with their actual convergence characteristics:

- **Cassandra at CL=ONE**: write to one replica, read from one replica. Convergence via anti-entropy: read repair (on read), hinted handoff (during temporary failures), Merkle tree sync (periodic full comparison). Convergence time: typically milliseconds in a healthy cluster.
- **DynamoDB default reads**: eventually consistent reads may return data that is up to a few hundred milliseconds stale. Strongly consistent reads available at 2x RCU cost.
- **DNS propagation**: TTL-based convergence. When a DNS record changes, cached entries at resolvers worldwide expire independently based on their TTL. Full convergence: minutes to hours depending on TTL settings.

### Domain 4: Caching --- Cache Consistency

Caches introduce a copy of data that can diverge from the source of truth. The consistency question becomes: how stale can the cache be, and what are the consequences?

**Write-through:**

Every write updates both the cache and the backing store synchronously. The cache is always consistent with the backing store (modulo the propagation latency of the write itself).

Cost: every write incurs the latency of the slowest path (the backing store). This limits write throughput to the backing store's capacity.

Used when read-after-write consistency is critical and write volume is low relative to read volume.

**Write-behind / Write-back:**

Writes go to the cache immediately. The backing store is updated asynchronously (after a delay, or in batches).

The cache may contain data that is not yet durable in the backing store. Risk: if the cache node fails before the async flush completes, data is permanently lost. This is eventual consistency for writes --- the backing store "eventually" receives the update.

Real examples:

- CPU L1/L2/L3 caches: write-back by default (writes go to cache; cache line is written back to main memory when evicted or on explicit flush)
- Redis with AOF `everysec`: writes go to memory immediately, AOF is fsynced every second. Up to 1 second of data loss on crash.
- Database buffer pools: dirty pages are written to data files at checkpoint time, not immediately. WAL provides durability in the interim.

**Cache-aside (application-managed):**

The most common pattern in web application architectures. The application explicitly manages the cache.

Read path:
1. Check cache for the key
2. On miss: read from database
3. Populate cache with the database result

Write path:
1. Write to database
2. Invalidate (delete) the cache entry

Race condition: between step 1 (DB write) and step 2 (cache invalidation), a concurrent reader may:
1. Miss the cache (entry was just invalidated by another write, or hasn't been invalidated yet)
2. Read the OLD value from the database (if the concurrent write hasn't committed yet)
3. Populate the cache with the stale old value

This stale entry persists until the next write invalidation or TTL expiry. Mitigations:

- Short TTLs (5--30 seconds) limit staleness duration
- Request coalescing on cache miss prevents thundering herd
- Write-through for data where staleness is unacceptable (account balances)

**CDN caching:**

TTL-based eventual consistency at global scale. After content is updated at the origin, edge nodes continue serving the stale version until:

- The TTL expires and the next request triggers a fresh fetch from origin
- An explicit purge propagates to all edge nodes worldwide

Purge latency:
- Fastly: sub-second (150ms globally, using Varnish instant purge)
- CloudFront: typically 1--5 minutes for invalidation to propagate to all edge locations
- Traditional CDNs: up to 15--30 minutes

During the propagation window, users at different geographic locations see different versions of the same content. For most static assets (images, CSS, JS) this is acceptable. For dynamic content (pricing, inventory), it may not be.

### Domain 5: Where Real Systems Actually Land

| System | Default Consistency | Why This Choice |
|---|---|---|
| PostgreSQL | Read Committed | Best throughput for typical OLTP. Most web apps tolerate non-repeatable reads because individual HTTP requests rarely span multiple SQL statements reading the same data. |
| MySQL/InnoDB | Repeatable Read (SI) | Historical default. Transaction-level snapshots without serializable overhead. Write skew risk is accepted as uncommon in typical workloads. |
| Cassandra | Tunable (ONE to ALL) | Per-query flexibility. User profile reads: ONE. Financial writes: QUORUM. This lets developers choose based on each operation's specific requirements. |
| DynamoDB | Eventually consistent | Lowest latency, lowest cost. Strongly consistent reads available at 2x RCU cost. Most DynamoDB use cases tolerate ms-level staleness. |
| Redis | Linearizable (single-key) | Single-threaded execution serializes all operations naturally. No cross-key transactions. Linearizability is a free side effect of the architecture. |
| Google Spanner | External consistency | TrueTime (GPS + atomic clocks) bounds clock uncertainty to ~7ms. Globally meaningful commit timestamps without cross-DC coordination for reads. Only feasible because Google controls the physical infrastructure. |
| CockroachDB | Serializable (default) | Targets Spanner-like semantics on commodity hardware. HLC + configurable clock-skew bounds (default 500ms). Trades some latency for hardware independence. |
| Figma multiplayer | Linearizable per-doc | Single server per document makes linearizability trivial. No replication during active editing. Trade-off: if the document server fails, editing pauses until failover. |

## The Mapping Table

| Concept | CPU Architecture | Database Isolation | Distributed Systems | Caching |
|---|---|---|---|---|
| Strongest | Sequential Consistency | Serializable | Linearizability | Write-through |
| Strong | TSO (x86 default) | Snapshot Isolation | Sequential Consistency | Cache-aside + short TTL |
| Medium | --- | Read Committed (Pg default) | Causal Consistency | Cache-aside + moderate TTL |
| Weak | Relaxed (ARM default) | Read Uncommitted | Eventual Consistency | Write-behind / long TTL |
| Coordination cost | Memory barriers / fences | Locks / SSI / abort-and-retry | Consensus rounds (Raft, Paxos) | Invalidation broadcast / purge |
| What breaks at strong | CPU pipeline stalls, 2--5x slower | Throughput drops 20--50%, abort storms | Latency up, availability lost in partitions | Write latency = backing-store latency |
| What breaks at weak | Subtle reordering bugs (ARM) | Write skew, phantom reads | Stale reads, conflicting concurrent updates | Users see stale / inconsistent content |

## Where the Analogy Breaks Down

**CPU consistency is single-machine; distributed consistency spans networks.**

CPU memory consistency deals with instruction reordering within a machine that has shared memory and a coherent cache hierarchy (MESI/MOESI protocol). Network partitions do not exist --- cores cannot become "unreachable." The "consistency cost" is pipeline stalls measured in nanoseconds. Distributed consistency deals with replicas separated by networks where messages can be lost, delayed, duplicated, or arbitrarily reordered. The cost is measured in milliseconds to seconds, and network partitions are a fundamental physical reality that cannot be engineered away.

**Database isolation vs. distributed consistency: related but orthogonal.**

Serializability asks: "do these concurrent transactions produce a result equivalent to some serial execution?" Linearizability asks: "do all clients see operations in an order consistent with real time?" These are independent properties:

- A single-node PostgreSQL with snapshot isolation provides something close to serializability but is not linearizable in the distributed sense (no real-time ordering guarantee visible to external observers)
- A linearizable single-key store like etcd provides linearizability but has no concept of multi-key serializable transactions
- Spanner provides both simultaneously: external consistency = linearizable + serializable. This combination is rare, expensive, and requires solving the global clock synchronization problem.

**Cache consistency has a fundamentally different failure mode.**

When a cache is stale, the source of truth (the database) is still correct and authoritative. The problem is temporary and self-correcting (TTL expiry or explicit invalidation). In distributed systems with eventual consistency during a partition, there may be **no single source of truth** --- multiple replicas hold divergent states, and reconciliation requires application-level conflict resolution (last-writer-wins, CRDTs, vector clock comparison, or manual human intervention).

**The "cost" of consistency is qualitatively different in each domain.**

- In CPUs: nanoseconds of pipeline stalls per memory operation
- In databases: transaction aborts, retries, reduced concurrency, higher tail latency
- In distributed systems: availability loss during partitions, mandatory cross-datacenter round-trips
- In caching: write latency increase, operational complexity of invalidation pipelines

The trade-off has the same **shape** (stronger = more coordination = higher cost) but the units, mechanisms, failure modes, and consequences are entirely different.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Every consistency trade-off is fundamentally "coordination cost vs. freshness guarantee"**: more consistency requires more coordination --- memory barriers on CPUs, locks or abort-and-retry in databases, consensus rounds in distributed systems, invalidation broadcasts in caches. This coordination always costs latency and throughput. The entire spectrum exists because different applications need different points on the cost-freshness curve. There is no universally "correct" consistency level --- only the right level for a given operation's requirements.

2. **Most production systems choose a mid-spectrum default, not the strongest available**: x86 uses TSO (not sequential consistency). PostgreSQL defaults to Read Committed (not Serializable). Cassandra defaults to ONE (not QUORUM). DynamoDB defaults to eventually consistent reads (not strongly consistent). The strongest level exists in every system but is almost never the default, because the performance cost is too high for the majority of use cases. Engineers who accept the default without understanding it are making an implicit consistency choice they may not realize --- and that choice has correctness implications.

3. **The consistency spectrum is a continuum with at least five distinct levels, not a binary**: saying a system is "consistent" or "inconsistent" is nearly meaningless without specifying the level. There are at least five well-defined levels in each domain, each with different costs, guarantees, and failure modes. Staff engineers must reason with precision: "we need linearizable reads for balance checks, snapshot isolation for reporting queries, and eventual consistency for the activity feed." This per-operation specificity is what distinguishes staff-level system design from "just make it consistent."

4. **Spanner's TrueTime is the only production system that achieves linearizable + serializable at global scale**: it requires GPS receivers and atomic clocks in every datacenter to bound clock uncertainty to approximately 7ms. Spanner waits out this uncertainty interval (the "commit wait") before reporting a transaction as committed, ensuring that commit timestamps reflect real-time ordering. CockroachDB approximates this with hybrid logical clocks and a configurable clock-skew bound (default 500ms), accepting larger uncertainty windows in exchange for commodity hardware. The lesson: global strong consistency is a clock synchronization problem, and the solution is either specialized hardware or accepting larger uncertainty windows.

5. **"Eventual consistency" means wildly different things depending on context**: in Cassandra with well-connected datacenters, "eventual" means replicas converge within single-digit milliseconds. In CDN caching, it means edge nodes converge within the TTL duration (seconds to minutes). In DNS propagation, it means resolvers worldwide converge within hours. The word "eventual" hides convergence times that differ by six orders of magnitude. A meaningful statement is "eventual consistency with p99 convergence under 50ms." The unqualified phrase "eventual consistency" tells you almost nothing about the user experience.

6. **The right consistency level depends on the operation, not the system**: mature architectures make consistency tunable per-operation, not per-system. Cassandra supports per-query consistency levels (ONE for user profile reads, QUORUM for payment writes). DynamoDB offers strongly consistent reads alongside the default eventual reads at 2x cost. PostgreSQL allows per-transaction isolation levels. A single application typically needs multiple consistency levels for different data paths: strong consistency for financial operations, causal consistency for social feeds, eventual consistency for analytics pipelines. Designing the system to support this heterogeneity --- and educating the team on which level to use where --- is the staff-level engineering challenge.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]], [[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]], [[../../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]], [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]]
- **Related deep-dives**: [[../02_why_did_they_choose/cassandra_vs_postgres|Why Did They Choose: Cassandra vs PostgreSQL]], [[./virtual_memory_everywhere|Virtual Memory Everywhere]]
- **Design exercises**: [[../../08_high_level_design/01_figma_multiplayer|Figma Multiplayer]], [[../../08_high_level_design/17_payment_processing|Payment Processing]]
