# Replication

## What Is It?

Replication is the process of maintaining copies of the same data on multiple machines connected via a network. It's the technique that makes distributed systems *distributed* -- without replication, every piece of data lives on one machine, and that machine is a single point of failure. Every production database you've used in anger -- PostgreSQL with streaming replication, MySQL with read replicas, Cassandra with its ring of peers -- uses replication as the foundation for fault tolerance, availability, latency reduction, and read throughput scaling.

But replication introduces the hardest problem in distributed systems: **keeping replicas consistent**. The moment data exists in more than one place, you must decide what happens when the copies diverge. This decision defines your system's consistency model, and it cascades into every aspect of your architecture. PostgreSQL's single-leader streaming replication gives you strong-ish consistency but limits write throughput to one machine. Cassandra's leaderless quorum model gives you tunable consistency and write scalability but forces you to handle conflicts. CockroachDB's multi-leader (via Raft per range) gives you linearizability across a distributed SQL database but costs latency. There is no free lunch.

Understanding replication at the implementation level -- WAL shipping, oplog tailing, quorum arithmetic, conflict resolution strategies -- transforms you from someone who configures `synchronous_commit = on` into someone who can reason about *why* a user sees stale data after updating their profile, *why* a Redis failover lost 3 seconds of writes, and *how* Notion ensures you see your own edits immediately.

## How It Works

### Why Replicate?

There are exactly four reasons to replicate data, and every production system cites some combination of them:

| Reason | What It Solves | Example |
|--------|---------------|---------|
| **Fault tolerance** | Data survives machine failures | PostgreSQL standby: primary dies, standby promotes |
| **Availability** | System serves requests even during failures | Cassandra RF=3: 1 node down, reads/writes continue |
| **Latency** | Serve reads from geographically closer replicas | CDN edge caches, multi-region DynamoDB global tables |
| **Read throughput** | Distribute read load across replicas | OpenAI: 50+ PostgreSQL read replicas for 800M ChatGPT users |

### Single-Leader Replication

The most common replication topology. All writes go to one node (the leader); followers receive a replication stream and apply changes.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    C1[Client Write] --> L[Leader]
    C2[Client Write] --> L
    L -->|"replication stream<br/>(WAL, binlog, oplog)"| F1[Follower 1]
    L -->|"replication stream"| F2[Follower 2]
    L -->|"replication stream"| F3[Follower 3]
    C3[Client Read] --> F1
    C4[Client Read] --> F2
    C5[Client Read] --> F3
    C6[Client Read] --> L
```

```
Single-Leader Write Path:

  Client                Leader                    Follower
    │                     │                          │
    │── INSERT INTO ──>   │                          │
    │                     │── append to WAL ──>      │
    │                     │── update buffer pool     │
    │                     │── fsync WAL              │
    │                     │                          │
    │<── ACK (sync) ──────│── stream WAL record ──>  │
    │                     │                          │── apply WAL record
    │                     │                          │── update buffer pool
    │                     │                          │
    │<── ACK (async) ─────│   (for async mode,       │
    │    (client gets     │    ACK was sent before   │
    │     ACK before      │    follower received     │
    │     follower gets   │    the record)           │
    │     the data)       │                          │
```

#### Synchronous vs Asynchronous vs Semi-Synchronous

The choice of sync mode is the most consequential replication decision you'll make:

```
Synchronous Replication:
  Client ──> Leader ──> WAL append ──> Stream to Follower ──> Follower ACK
                                                                   │
  Client <── ACK <─────────────────────────────────────────────────┘

  Durability: ZERO data loss on leader failure
  Latency:    Higher (network round-trip to follower added)
  Availability: Leader blocked if follower is down or slow
  Used by:    PostgreSQL synchronous_commit = on + synchronous_standby_names

─────────────────────────────────────────────────────────────────

Asynchronous Replication:
  Client ──> Leader ──> WAL append ──> fsync ──> ACK to Client
                                         │
                                    (background)
                                         │
                                    Stream to Follower (eventually)

  Durability: Can lose committed writes on leader failure
              (everything not yet shipped to follower)
  Latency:    Lowest (no waiting for follower)
  Availability: Leader never blocked by follower
  Used by:    PostgreSQL default, Redis default, MySQL default

─────────────────────────────────────────────────────────────────

Semi-Synchronous Replication:
  Leader streams to N followers.
  Waits for ACK from AT LEAST 1 follower before confirming to client.
  If the synchronous follower is slow/down, promotes another follower
  to be the synchronous one.

  Durability: Zero data loss (at least 1 follower has the data)
  Latency:    Moderate (wait for fastest follower)
  Availability: Only blocked if ALL followers are down
  Used by:    PostgreSQL synchronous_commit = on with multiple standbys
              MySQL semi-synchronous replication (rpl_semi_sync_master)
```

### Replication Lag and Its Effects

With asynchronous replication, followers are always some amount of time behind the leader. This creates observable anomalies for users.

```
Timeline of a Replication Lag Anomaly:

  Time (ms)    Leader State     Follower State     User Experience
  ─────────    ────────────     ──────────────     ───────────────
  0            name = "Alice"   name = "Alice"
  10           UPDATE name      name = "Alice"     User submits form
               = "Bob"                             (write hits leader)
  20           name = "Bob"     name = "Alice"     ← 10ms lag
  30           name = "Bob"     name = "Alice"     User refreshes page
                                                   (read hits follower)
                                                   → sees "Alice"!
                                                   "Where's my update?!"
  50           name = "Bob"     name = "Bob"       Follower catches up
  60           name = "Bob"     name = "Bob"       User refreshes again
                                                   → sees "Bob" ✓
```

Three critical consistency guarantees address replication lag:

#### 1. Read-Your-Writes (Read-After-Write Consistency)

A user who makes a write should always see that write in subsequent reads, even if the read goes to a different replica.

```
WITHOUT Read-Your-Writes:
  User ──write──> Leader (name = "Bob")
  User ──read───> Follower (still "Alice")  ← VIOLATION

WITH Read-Your-Writes:
  Strategy A: Route to leader for recently-modified data
    User ──write──> Leader (name = "Bob")
    User ──read───> Leader (name = "Bob")  ✓ (read goes to leader)

  Strategy B: Track write timestamp, only read from caught-up replicas
    User ──write──> Leader (name = "Bob") [timestamp T=10]
    User ──read───> Follower (last_applied = T=12 >= T=10)  ✓

  Strategy C: Client supplies last-write-token with reads
    User ──write──> Leader → response includes token: T=10
    User ──read(token=10)──> Follower checks: am I past T=10?
      Yes → serve read  ✓
      No  → wait or redirect to leader
```

#### 2. Monotonic Reads

A user who has seen data at time T should never subsequently see data from before T. No "going back in time."

```
WITHOUT Monotonic Reads:
  User ──read──> Follower A (sees version 5)
  User ──read──> Follower B (sees version 3)  ← went backward!

WITH Monotonic Reads:
  Strategy: Session stickiness — always route same user to same replica
  User ──read──> Follower A (sees version 5)
  User ──read──> Follower A (sees version 5 or higher)  ✓

  Implementation: hash(user_id) % num_replicas → consistent follower
```

#### 3. Consistent Prefix Reads

If a sequence of writes occurs in a certain order, anyone reading those writes should see them in the same order.

```
WITHOUT Consistent Prefix Reads:
  Partition 1:  Q: "What's the score?"  (written at T=1)
  Partition 2:  A: "2-0"               (written at T=2, causally after Q)

  Observer reads Partition 2 first (lower lag): sees "2-0"
  Observer reads Partition 1 second (higher lag): sees "What's the score?"

  Result: "2-0" appears BEFORE the question!

WITH Consistent Prefix Reads:
  Strategy: Write causally related data to the same partition
  OR: Use causal ordering (vector clocks, HLC) to enforce order at read time
```

### Multi-Leader Replication

Multiple nodes accept writes independently. Each leader replicates its writes to all other leaders.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Datacenter US-East"
        L1[Leader 1]
        F1a[Follower 1a]
        F1b[Follower 1b]
        L1 --> F1a
        L1 --> F1b
    end

    subgraph "Datacenter EU-West"
        L2[Leader 2]
        F2a[Follower 2a]
        F2b[Follower 2b]
        L2 --> F2a
        L2 --> F2b
    end

    subgraph "Datacenter AP-South"
        L3[Leader 3]
        F3a[Follower 3a]
        L3 --> F3a
    end

    L1 <-->|"async cross-DC<br/>replication"| L2
    L2 <-->|"async cross-DC<br/>replication"| L3
    L1 <-->|"async cross-DC<br/>replication"| L3
```

**Use cases:**
- **Multi-datacenter operation**: Each datacenter has a leader. Writes are local (low latency). Cross-DC replication is async. If one DC goes down, others continue independently.
- **Offline-capable applications**: Each device is a "leader" with a local database (CouchDB, PouchDB). When connectivity returns, changes sync and conflicts are resolved.
- **Collaborative editing**: Google Docs, Figma, Notion — each user's edits are "writes" that must be merged. CRDTs or OT (Operational Transformation) handle conflict resolution.

#### Conflict Handling

When two leaders concurrently modify the same data, you have a conflict:

```
Multi-Leader Conflict:

  Leader A (US):     UPDATE users SET name = "Robert"  WHERE id = 1
  Leader B (EU):     UPDATE users SET name = "Roberto" WHERE id = 1

  Both succeed locally. When replicated to each other → CONFLICT.

─────────────────────────────────────────────────────────────────

Resolution Strategies:

1. Last-Write-Wins (LWW):
   Use timestamps. Higher timestamp wins.
   Leader A: (name="Robert",  T=1000)
   Leader B: (name="Roberto", T=1001)  ← wins

   Problem: Clock skew means "last" might not be actually last.
   Problem: Silently drops one write. Data loss by design.
   Used by: Cassandra (default), DynamoDB

2. Merge values:
   Combine both: name = "Robert/Roberto" or name = ["Robert", "Roberto"]
   Application-specific. Works for some data types (sets, counters).

3. Keep both, let application resolve:
   Store both conflicting versions (siblings in Riak).
   Application code resolves on next read.
   Most flexible, most complex for developers.

4. CRDTs (Conflict-Free Replicated Data Types):
   Data structures designed so concurrent updates always converge.

   G-Counter:
     Node A: {A: 5, B: 3}   (A incremented 5 times, saw B's 3)
     Node B: {A: 4, B: 7}   (B incremented 7 times, saw A's 4)
     Merge:  {A: 5, B: 7}   (take component-wise max)
     Total:  12              (always correct, no conflict)

   Used by: Redis CRDBs, Riak, Automerge (for collaborative editing)
```

### Leaderless Replication

Any node can accept reads and writes. No single leader — clients write to and read from multiple nodes simultaneously.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    C[Client] -->|"write x=42"| N1[Node 1 ✓]
    C -->|"write x=42"| N2[Node 2 ✓]
    C -->|"write x=42"| N3["Node 3 ✗ (down)"]

    C2[Client] -->|"read x"| N1
    C2 -->|"read x"| N3

    N1 -->|"x=42"| C2
    N3 -->|"x=OLD"| C2

    C2 -->|"return x=42<br/>(latest version wins)"| Result[Result: x=42]
```

#### Quorum Reads and Writes

```
Quorum Arithmetic:

  n = total replicas
  w = write quorum (minimum nodes that must acknowledge a write)
  r = read quorum  (minimum nodes that must respond to a read)

  RULE: If w + r > n, then at least one node in the read set
        has the latest write → reads see the latest value.

  ┌──────────────────────────────────────────────────────────┐
  │ Example: n=3, w=2, r=2                                   │
  │                                                          │
  │ Write x=42 to nodes {A, B}  (w=2 ✓)                     │
  │ Node C is stale (has old value)                          │
  │                                                          │
  │ Read from nodes {B, C}  (r=2 ✓)                          │
  │   B returns x=42 (current)                               │
  │   C returns x=OLD (stale)                                │
  │   Client picks highest version → x=42  ✓                 │
  │                                                          │
  │ Overlap: {A,B} ∩ {B,C} = {B} — at least 1 fresh node   │
  └──────────────────────────────────────────────────────────┘

  Common configurations:
  ┌──────────┬───┬───┬──────────────────────────────────────┐
  │ Config   │ w │ r │ Trade-off                            │
  ├──────────┼───┼───┼──────────────────────────────────────┤
  │ n=3,w=2, │ 2 │ 2 │ Balanced: tolerate 1 failure for    │
  │ r=2      │   │   │ both reads and writes                │
  ├──────────┼───┼───┼──────────────────────────────────────┤
  │ n=3,w=3, │ 3 │ 1 │ Write-heavy: every write hits all   │
  │ r=1      │   │   │ nodes, reads are fast (any 1 node)  │
  ├──────────┼───┼───┼──────────────────────────────────────┤
  │ n=3,w=1, │ 1 │ 3 │ Read-heavy: writes are fast (any 1  │
  │ r=3      │   │   │ node), reads query all nodes         │
  ├──────────┼───┼───┼──────────────────────────────────────┤
  │ n=5,w=3, │ 3 │ 3 │ Higher availability: tolerate 2     │
  │ r=3      │   │   │ failures                             │
  └──────────┴───┴───┴──────────────────────────────────────┘
```

#### Sloppy Quorum and Hinted Handoff

```
Strict Quorum (standard):
  Write to w of n HOME nodes for this key.
  If fewer than w home nodes are reachable → write FAILS.

Sloppy Quorum (Dynamo-style):
  Write to w of ANY reachable nodes (even non-home nodes).
  Non-home nodes store a "hint" — once the home node recovers,
  the hinted data is sent to the home node (hinted handoff).

  ┌──────────────────────────────────────────────────────┐
  │ Key K homes: {Node 1, Node 2, Node 3}               │
  │ Node 3 is down.                                      │
  │                                                      │
  │ Strict quorum:  Write to {Node 1, Node 2} ✓ (w=2)   │
  │                 If Node 1 also down → write FAILS    │
  │                                                      │
  │ Sloppy quorum:  Write to {Node 1, Node 2} ✓ (w=2)   │
  │                 If Node 1 also down:                  │
  │                 Write to {Node 2, Node 4}  (Node 4   │
  │                 is NOT a home node for K, but accepts │
  │                 the write with a hint)                │
  │                                                      │
  │ When Node 3 recovers:                                │
  │   Node 4 sends hinted data to Node 3 (handoff)      │
  │   Node 4 deletes its temporary copy                  │
  └──────────────────────────────────────────────────────┘

  Sloppy quorum improves write AVAILABILITY
  but weakens read CONSISTENCY — reads from home nodes
  may miss data temporarily stored on non-home nodes.
```

### Consistency Models

Consistency models define the contract between a replicated system and its clients. From strongest to weakest:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    LIN[Linearizability<br/>Behaves like a single copy.<br/>Operations take effect at a<br/>single instant between<br/>invocation and response.]
    SEQ[Sequential Consistency<br/>All operations appear in SOME<br/>total order. Each process's ops<br/>appear in program order.]
    CAU[Causal Consistency<br/>Causally related operations<br/>appear in order. Concurrent<br/>operations may appear in<br/>different orders.]
    EVT[Eventual Consistency<br/>Given no new writes, all<br/>replicas eventually converge.<br/>No ordering guarantee during<br/>convergence.]

    LIN -->|"weaker"| SEQ
    SEQ -->|"weaker"| CAU
    CAU -->|"weaker"| EVT

    style LIN fill:#ff6666,color:#000
    style SEQ fill:#ff9966,color:#000
    style CAU fill:#ffcc66,color:#000
    style EVT fill:#99cc66,color:#000
```

```
Linearizability — the strongest guarantee:

  If operation A completes before operation B begins,
  then B must see A's effect.

  Real-time ordering. Looks like a single copy of the data.

  Timeline:
  Client 1:  |---write(x=1)---|
  Client 2:                        |---read(x)---| → must return 1
                                   ↑
                                   Because Client 1's write completed
                                   before Client 2's read started.

  Who provides it:
  - Single-node databases (trivially)
  - Raft/Paxos-based systems (etcd, ZooKeeper, CockroachDB)
  - Google Spanner (via TrueTime — globally!)

  Cost:
  - Higher latency (must coordinate with leader/quorum)
  - Lower availability during partitions (CAP: choose C over A)
  - Cannot use stale replicas for reads

─────────────────────────────────────────────────────────────────

Causal Consistency:

  If operation A causally precedes B (A "happened before" B),
  then every node sees A before B.
  Concurrent operations (no causal link) may be seen in any order.

  Example:
  User A: POST "I got the job!"          (event 1)
  User B: COMMENT "Congratulations!"     (event 2, caused by event 1)

  Causal consistency guarantees: everyone sees event 1 before event 2.
  It does NOT guarantee when they see event 3 (an unrelated post).

  Who provides it:
  - MongoDB causal sessions
  - CockroachDB (via HLC — stronger than causal, actually linearizable)

  Cost:
  - Must track causality (vector clocks, HLC, dependency tracking)
  - Less coordination than linearizability → lower latency

─────────────────────────────────────────────────────────────────

Eventual Consistency:

  Given sufficient time without new writes, all replicas converge
  to the same value. No ordering guarantees during convergence.

  Who provides it:
  - Cassandra (default, tunable to stronger)
  - DynamoDB (default reads; optional strongly consistent reads)
  - DNS, CDN caches, Redis async replication

  Cost:
  - Very low latency, very high availability
  - Applications must tolerate stale reads
  - Conflict resolution may be needed
```

### Chain Replication

An alternative to leader-follower where writes go to the head of a chain and reads come from the tail:

```
Chain Replication:

  Client Write ──> [Head] ──> [Middle] ──> [Tail] ──> ACK to Client
                                                          │
  Client Read  ──────────────────────────────────────> [Tail] ──> Response

  Write path:  Head → Middle → ... → Tail (sequential propagation)
  Read path:   Always from Tail (which has the latest committed data)

  ┌──────────────────────────────────────────────────────────┐
  │ Key Properties:                                           │
  │                                                          │
  │ 1. Strong consistency: Reads always from tail, which     │
  │    only has committed (fully replicated) data.           │
  │                                                          │
  │ 2. Read throughput: ALL reads go to tail (no leader      │
  │    bottleneck for reads). Can shard across chains.       │
  │                                                          │
  │ 3. Write latency: Higher than leader-follower (must      │
  │    traverse entire chain sequentially).                  │
  │                                                          │
  │ 4. Failover:                                             │
  │    - Head fails → next node becomes head                 │
  │    - Tail fails → previous node becomes tail             │
  │    - Middle fails → stitch neighbors together            │
  │    Simpler than leader election (no voting needed).      │
  │                                                          │
  │ 5. Write throughput: Same as leader-follower (every      │
  │    write touches every node).                            │
  └──────────────────────────────────────────────────────────┘
```

```
Chain Replication vs Leader-Follower:

                    Leader-Follower           Chain Replication
                    ───────────────           ─────────────────
  Write latency     1 round-trip              N-1 sequential hops
                    (parallel fan-out)        (slower)

  Read throughput   Reads from any follower   Reads from tail only
                    (N read endpoints)        (1 read endpoint per chain)
                                              BUT: shard data across
                                              chains for parallelism

  Read consistency  Stale reads possible      Always strong consistency
                    (followers lag)           (tail has committed data)

  Failover          Leader election needed    Simple chain repair
                    (Raft/Paxos)             (no voting)

  Network load on   Leader sends to ALL       Each node sends to ONE
  leader/head       followers (fan-out)       next node
```

**Who uses chain replication:**
- **HDFS**: DataNodes form a pipeline for block replication. Client writes to first DataNode, which forwards to second, which forwards to third.
- **Azure Storage**: Uses chain replication within a storage stamp for intra-datacenter replication. Strong consistency within a stamp, eventual consistency across stamps.
- **CRAQ (Chain Replication with Apportioned Queries)**: Extension that allows reads from any node in the chain (not just tail) while maintaining strong consistency via version checks.

## Production Reality

### PostgreSQL Streaming Replication

PostgreSQL's replication is WAL-based: the primary writes WAL (Write-Ahead Log) records, and standbys receive and replay those same WAL records. This is physical replication -- the standby applies the exact same page-level modifications as the primary.

```
PostgreSQL Streaming Replication Architecture:

  Primary                                        Standby
  ┌─────────────────────┐                       ┌─────────────────────┐
  │ WAL Writer          │                       │ WAL Receiver        │
  │ (appends WAL        │──WAL stream (TCP)───> │ (receives WAL       │
  │  records to disk)   │                       │  records)           │
  │                     │                       │                     │
  │ WAL Sender          │                       │ Startup Process     │
  │ (reads WAL,         │                       │ (replays WAL        │
  │  streams to standby)│                       │  records, applies   │
  │                     │                       │  to data pages)     │
  └──────┬──────────────┘                       └──────┬──────────────┘
         │                                             │
  ┌──────v──────────────┐                       ┌──────v──────────────┐
  │ Data Pages          │                       │ Data Pages          │
  │ (heap, indexes)     │                       │ (identical copy)    │
  └─────────────────────┘                       └─────────────────────┘
```

**Setup** is done via `pg_basebackup`, which takes a consistent snapshot of the primary's data directory while streaming WAL concurrently. The standby starts replaying WAL from the snapshot's checkpoint.

**Synchronous vs Asynchronous modes** are controlled per-transaction:
- `synchronous_commit = off` -- Don't even wait for local WAL fsync. Fastest, can lose last ~600ms of data on crash.
- `synchronous_commit = local` -- Wait for local WAL fsync only. Standard async replication.
- `synchronous_commit = on` (with `synchronous_standby_names`) -- Wait for standby to confirm WAL receipt. Zero data loss on failover.
- `synchronous_commit = remote_apply` -- Wait for standby to actually apply the WAL record (not just receive it). Ensures reads from standby are consistent with writes on primary.

**Replication slots** prevent the primary from discarding WAL segments that the standby hasn't consumed yet. Without slots, a slow standby can fall so far behind that the primary deletes WAL it needed, forcing a full re-sync (`pg_basebackup` from scratch). The downside: if a standby is permanently disconnected and its slot is not dropped, WAL accumulates on the primary until the disk fills. This has caused production outages at multiple companies.

**Cascading replication** for 50+ replicas: Instead of streaming WAL from the primary to all 50+ standbys (which consumes massive network bandwidth on the primary), standbys can replicate from other standbys:

```
Cascading Replication (OpenAI pattern for 50+ replicas):

  Primary ──WAL──> Standby A ──WAL──> Standby D
     │                 │                Standby E
     │                 └──WAL──> Standby F
     │
     └──WAL──> Standby B ──WAL──> Standby G
     │                              Standby H
     │
     └──WAL──> Standby C ──WAL──> Standby I
                                    Standby J
                                    ... (up to 50+)

  Primary network cost: 3 WAL streams (not 50+)
  Trade-off: Cascaded standbys have higher replication lag
  (lag of parent + their own lag)
```

This is the pattern OpenAI uses to serve 800M ChatGPT users with 50+ PostgreSQL read replicas, as described in their January 2026 engineering blog post.

### MySQL Group Replication

MySQL Group Replication is a fundamentally different approach from PostgreSQL's streaming replication. Instead of a single leader shipping a log, it uses a **Paxos-based consensus protocol** (Group Communication System) for automatic failover and conflict detection.

```
MySQL Group Replication (Single-Primary Mode):

  ┌─────────────────────────────────────────────────┐
  │              Group Communication Layer           │
  │                  (Paxos consensus)               │
  │                                                  │
  │  ┌─────────┐   ┌─────────┐   ┌─────────┐       │
  │  │ Primary  │   │Secondary│   │Secondary│       │
  │  │ (writes) │   │ (reads) │   │ (reads) │       │
  │  └────┬─────┘   └────┬────┘   └────┬────┘       │
  │       │              │              │            │
  │       │── certify ──>│── certify ──>│            │
  │       │  (write set  │              │            │
  │       │   via Paxos) │              │            │
  └───────┼──────────────┼──────────────┼────────────┘
          │              │              │
   ┌──────v──────┐ ┌─────v─────┐ ┌─────v─────┐
   │ InnoDB      │ │ InnoDB    │ │ InnoDB    │
   │ (local)     │ │ (local)   │ │ (local)   │
   └─────────────┘ └───────────┘ └───────────┘
```

**Conflict detection via write sets**: When a transaction commits, MySQL extracts its "write set" (the set of rows it modified, identified by primary key hashes). This write set is broadcast via Paxos. Every node runs a **certification** step: if two concurrent transactions have overlapping write sets, one is rolled back. This is similar to optimistic concurrency control -- transactions execute locally, conflicts are detected at commit time.

**Automatic failover**: If the primary fails, the group automatically elects a new primary from the surviving secondaries. No external orchestrator needed (unlike PostgreSQL, which typically relies on Patroni or similar tools).

**Multi-primary mode**: MySQL Group Replication also supports multi-primary mode, where any node can accept writes. Conflicts are resolved via write set certification. In practice, multi-primary mode is rarely used because the conflict rate in write-heavy workloads makes it impractical.

### Cassandra: Tunable Consistency

Cassandra is the canonical example of leaderless replication with tunable consistency. It implements the Dynamo architecture: consistent hashing for partitioning, quorum reads/writes for consistency, and gossip protocol for cluster membership.

```
Cassandra Write with Consistency Level QUORUM (n=3, w=2):

  Client                 Coordinator             Replicas
    │                       │                   ┌─────────┐
    │── INSERT ──────────>  │                   │ Node A   │
    │                       │── write ────────> │ (✓ ACK)  │
    │                       │                   └─────────┘
    │                       │                   ┌─────────┐
    │                       │── write ────────> │ Node B   │
    │                       │                   │ (✓ ACK)  │
    │                       │                   └─────────┘
    │                       │                   ┌─────────┐
    │                       │── write ────────> │ Node C   │
    │                       │                   │ (timeout)│
    │                       │                   └─────────┘
    │                       │                      │
    │   ACK (2/3 = QUORUM) │<── 2 ACKs received   │
    │<──────────────────────│                      │
    │                       │                      │
    │                       │   Hinted handoff:    │
    │                       │   Coordinator stores │
    │                       │   hint for Node C.   │
    │                       │   When C recovers,   │
    │                       │   hint is replayed.  │
```

**Consistency levels** are per-query:

| Level | Reads | Writes | Guarantee |
|-------|-------|--------|-----------|
| `ONE` | 1 replica | 1 replica | Fastest. Can read stale data. |
| `QUORUM` | floor(n/2)+1 | floor(n/2)+1 | Balanced. w+r > n ensures latest read. |
| `ALL` | All n replicas | All n replicas | Strongest. Blocked if ANY replica is down. |
| `LOCAL_QUORUM` | Quorum within local DC | Quorum within local DC | Multi-DC: strong in local DC, eventual across DCs. |
| `EACH_QUORUM` | Quorum in EACH DC | Quorum in EACH DC | Multi-DC: strong everywhere. Highest latency. |

**Anti-entropy mechanisms** keep replicas converged:

```
Cassandra Anti-Entropy:

1. Read Repair (synchronous):
   Client reads from 3 replicas. Coordinator detects Node C
   has stale data → sends update to Node C in background.
   Triggered on every read at QUORUM or higher.

2. Hinted Handoff (asynchronous):
   When a write can't reach a replica (node down), the
   coordinator stores a "hint." When the node recovers,
   the hint is replayed. Hints expire after hint_window
   (default: 3 hours).

3. Anti-entropy Repair (periodic, Merkle trees):
   Nodes build Merkle trees over their data ranges.
   Compare trees between replicas.
   Only exchange data that differs.

   Merkle Tree Comparison:

   Node A tree:        Node B tree:
       [H1234]             [H1234']  ← root hashes differ
      /       \            /       \
   [H12]    [H34]      [H12]    [H34']  ← right subtree differs
   /    \   /    \      /    \   /    \
  [1]  [2] [3]  [4]   [1]  [2] [3'] [4]  ← key 3 differs!

   Only key 3's data is exchanged. Efficient for large datasets.
```

### Read-Your-Writes in Production

This is one of the most commonly encountered consistency problems in real applications. Here is how production systems solve it:

**Notion**: After a user makes an edit (write to leader), subsequent reads from that user are routed to the leader for a short window (a few seconds). Other users' reads go to replicas. This is implemented at the application layer with user-session tracking. The cost: the leader handles more read traffic from recently-active users, reducing the read-scaling benefit of replicas.

**Facebook/Meta**: The classic "post and immediately see your post" problem. Meta's TAO system uses a per-user write timestamp. After a user writes, their profile page reads include a `min_timestamp` parameter. The read request is routed to a replica that has applied at least up to that timestamp. If no replica is current enough, the read goes to the leader. This avoids always routing to the leader while guaranteeing read-your-writes.

**General patterns:**

```
Read-Your-Writes Implementations:

Strategy 1: Route recent writers to leader
  ┌──────────────────────────────────────────────────┐
  │ After write: set session flag "wrote_recently"    │
  │ For next N seconds: route reads to leader         │
  │ After N seconds: route reads to any replica       │
  │                                                   │
  │ Pros: Simple. Guaranteed consistency.             │
  │ Cons: Leader gets more load from active users.    │
  │       "N seconds" is a guess — lag may be longer. │
  └──────────────────────────────────────────────────┘

Strategy 2: Track write position, read from caught-up replica
  ┌──────────────────────────────────────────────────┐
  │ Write returns a position token (e.g., WAL LSN).   │
  │ Read request carries token.                       │
  │ Load balancer routes to replica where             │
  │ replay_position >= token.                         │
  │                                                   │
  │ Pros: Precise. No unnecessary leader reads.       │
  │ Cons: Requires replica position tracking.         │
  │       All replicas may be behind → falls back to  │
  │       leader.                                     │
  └──────────────────────────────────────────────────┘

Strategy 3: Client-side write-through
  ┌──────────────────────────────────────────────────┐
  │ After write: update local client cache            │
  │ Reads: merge local cache with server response     │
  │ Local cache entry expires after configured TTL    │
  │                                                   │
  │ Pros: Zero extra server load. Instant feedback.   │
  │ Cons: Client cache can diverge from truth.        │
  │       Complex merge logic.                        │
  │ Used by: Figma (optimistic updates + sync)        │
  └──────────────────────────────────────────────────┘
```

### Redis Replication

Redis uses **asynchronous replication by default**. This is a deliberate design choice for performance, but it means Redis can lose data during failover.

```
Redis Replication Architecture:

  Client ──> [Primary] ──async──> [Replica 1]
                │                  [Replica 2]
                │                  [Replica 3]
                │
                │  Full sync (initial or after disconnect):
                │  1. Primary forks, creates RDB snapshot
                │  2. Sends RDB to replica
                │  3. Streams buffered writes during snapshot
                │
                │  Ongoing replication:
                │  Primary streams every write command to replicas
                │  (in Redis protocol format)
```

**The WAIT command**: Redis provides `WAIT <num_replicas> <timeout_ms>` to block until a write has been replicated to at least N replicas. This is the closest Redis gets to synchronous replication:
```
SET user:1:name "Alice"
WAIT 2 5000
# Blocks until 2 replicas have received the SET, or 5 seconds elapse
# Returns the number of replicas that ACKed
```
`WAIT` does not guarantee the replicas have applied the write, only that they received it. And it doesn't prevent the primary from acknowledging subsequent writes — it's per-command, not a global mode.

**Redis Sentinel** manages automatic failover:
```
Redis Sentinel Failover:

  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
  │ Sentinel 1   │   │ Sentinel 2   │   │ Sentinel 3   │
  └──────┬───────┘   └──────┬───────┘   └──────┬───────┘
         │                  │                   │
         │ Monitor (PING)   │                   │
         v                  v                   v
  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
  │ Redis Primary│   │ Redis Repl 1 │   │ Redis Repl 2 │
  └──────────────┘   └──────────────┘   └──────────────┘

  Failover process:
  1. Sentinels detect primary is unreachable (SDOWN → ODOWN)
     SDOWN: One sentinel thinks primary is down (subjective)
     ODOWN: Quorum of sentinels agree primary is down (objective)

  2. One sentinel is elected leader (Raft-like algorithm)
  3. Leader sentinel promotes a replica to primary
  4. Other replicas reconfigured to follow new primary
  5. Clients notified of new primary address
```

**Split-brain risk**: During a network partition, the old primary may still accept writes from clients on its side of the partition while a new primary is elected on the other side. When the partition heals, the old primary becomes a replica and **discards all writes** it received during the partition. This is data loss.

```
Redis Split-Brain:

  Network partition:
  ┌─────────────────────┐    ┌─────────────────────┐
  │ Partition A          │    │ Partition B          │
  │                     │    │                     │
  │ [Old Primary]       │    │ [Replica 1]         │
  │ [Some Clients]      │    │ [Replica 2]         │
  │                     │    │ [Sentinels majority] │
  │ Old primary still   │    │ Elect Replica 1 as  │
  │ accepts writes!     │    │ new primary          │
  └─────────────────────┘    └─────────────────────┘

  Partition heals:
  Old primary discovers new primary exists.
  Old primary demotes itself to replica.
  ALL WRITES to old primary during partition → LOST.

  Mitigation:
  min-replicas-to-write = 1 (primary refuses writes if 0 replicas connected)
  min-replicas-max-lag = 10 (primary refuses writes if all replicas lag >10s)

  These settings make the old primary refuse writes during partition,
  preventing split-brain data loss at the cost of reduced availability.
```

### MongoDB Replica Sets

MongoDB uses **oplog-based replication**. The oplog (operations log) is a capped collection on the primary that records every write operation. Secondaries tail the oplog and apply operations to their own data.

```
MongoDB Replica Set:

  ┌──────────────────────────────────────────────────┐
  │                  Replica Set                      │
  │                                                  │
  │  ┌──────────┐   ┌──────────┐   ┌──────────┐    │
  │  │ Primary  │   │Secondary │   │Secondary │    │
  │  │          │   │          │   │          │    │
  │  │ oplog────┼──>│ oplog    │   │ oplog    │    │
  │  │          │   │ (tails   │   │ (tails   │    │
  │  │          │──>│  primary)│──>│  primary)│    │
  │  └──────────┘   └──────────┘   └──────────┘    │
  │       ↑                                         │
  │       │ Heartbeats (every 2 seconds)            │
  │       │ Election timeout: 10 seconds            │
  └───────┼─────────────────────────────────────────┘
          │
      [Application]
```

**Automatic elections**: When the primary is unreachable for 10 seconds (default `electionTimeoutMillis`), secondaries call an election using a Raft-like protocol. The secondary with the most recent oplog entry wins. Elections typically complete in ~12 seconds.

**Read preference settings** allow fine-grained control over which nodes serve reads:

| Read Preference | Where Reads Go | Use Case |
|----------------|---------------|----------|
| `primary` | Always primary | Default. Strongest consistency. |
| `primaryPreferred` | Primary, fallback to secondary | Consistency with high availability. |
| `secondary` | Only secondaries | Offload reads from primary. Accept staleness. |
| `secondaryPreferred` | Secondaries, fallback to primary | Read scaling with primary as backstop. |
| `nearest` | Lowest-latency node (primary or secondary) | Multi-region deployments. Minimize latency. |

**The oplog** is a capped collection in the `local` database. It stores idempotent operations (so replaying is safe even if applied twice). The oplog size determines how far behind a secondary can fall before needing a full resync. Default oplog size: 5% of free disk space (minimum 990 MB, maximum 50 GB). For high-write workloads, increasing the oplog size (`replSetResizeOplog`) is critical to avoid expensive full resyncs.

## Complexity / Performance Summary

| Metric | Single-Leader (sync) | Single-Leader (async) | Leaderless (quorum) | Multi-Leader |
|--------|---------------------|----------------------|-------------------|-------------|
| Write latency | High (network RT to follower) | Low (local WAL only) | Medium (w replicas) | Low (local write) |
| Read latency | Low (any follower) | Low (any follower, but stale) | Medium (r replicas) | Low (any leader) |
| Write throughput | Limited by leader + sync follower | Limited by leader | Higher (write to any w nodes) | Highest (any leader) |
| Read throughput | Scales with followers | Scales with followers | Scales with n | Scales with leaders + followers |
| Data loss on leader failure | Zero (sync) | Up to lag window | Zero (w > 1) | Zero per DC (up to cross-DC lag) |
| Consistency | Strong (sync) or eventual (async) | Eventual | Tunable (quorum) | Eventual + conflicts |
| Conflict handling | None (single writer) | None (single writer) | Version vectors / LWW | LWW / CRDTs / app logic |
| Failover complexity | Moderate (election needed) | Moderate (election + data loss) | None (no single leader) | Per-DC leader election |

**Replication lag in practice:**
- PostgreSQL async replication: typically 1-100ms within same DC, 50-500ms cross-DC
- Cassandra with QUORUM: effectively zero lag for reads (quorum overlap guarantees freshness)
- Redis async: 0.1-10ms within DC; can spike to seconds under load
- MongoDB: typically 1-100ms within DC; election causes 10-12 second write unavailability

## Connections to Other Modules

- **[[../01_time_and_order/time_and_order|01. Time and Order]]**: Causality detection (vector clocks, HLC) is needed for causal consistency. LWW conflict resolution in multi-leader/leaderless systems depends on timestamps -- which clock? Lamport? Physical? HLC? The choice determines whether LWW silently loses data.
- **[[../04_consensus/consensus|04. Consensus]]**: Leader election for single-leader replication requires consensus (Raft, Paxos). PostgreSQL relies on external tools (Patroni using etcd/Raft). MongoDB has built-in Raft-like elections. MySQL Group Replication uses Paxos. Without consensus, you get split-brain.
- **[[../03_partitioning/partitioning|03. Partitioning]]**: In production, each partition is independently replicated. Cassandra with RF=3 replicates each partition's data to 3 nodes. DynamoDB, CockroachDB, and Kafka all combine partitioning + replication. The partition key determines *where* data goes; replication determines *how many copies* exist.
- **[[../../03_databases/04_recovery/recovery|Module 03 Recovery]]**: PostgreSQL's replication IS the WAL. The same WAL used for crash recovery is streamed to standbys. Understanding WAL record format, LSN ordering, and checkpoint mechanics is essential for reasoning about replication lag and failover.
- **[[../../03_databases/03_transactions/transactions|Module 03 Transactions]]**: Distributed transactions across replicas (2PC, Raft-based commit) extend single-node transaction concepts. CockroachDB uses a distributed MVCC that builds on the single-node MVCC from Module 03. Saga patterns are an alternative when cross-replica 2PC is too expensive.
- **[[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale.md|Building Blocks: Databases at Scale]]**: Read replicas, connection pooling (PgBouncer), and read/write splitting are the practical application of replication concepts. The OpenAI pattern (50+ read replicas, PgBouncer, cache locking) is replication at scale.
- **Design: Twitter Timeline**: Replication lag directly affects timeline freshness. If a user posts a tweet, how quickly do followers see it? The answer depends on the replication architecture (fan-out-on-write vs fan-out-on-read) and the lag of the timeline service's data source.

## Deep-Dive Questions

### 1. "PostgreSQL uses WAL-based replication. When a replica falls behind by 30 seconds, what consistency anomalies can users observe? How does read-your-writes solve this, and what's the cost?"

**A strong answer touches on:**
- With 30 seconds of lag, any write within the last 30 seconds is invisible on replicas. A user who updates their profile and refreshes sees the old profile (no read-your-writes). A user who posts a comment and navigates to the thread doesn't see their comment.
- Monotonic read violations: if a user's request goes to Follower A (20s behind) then Follower B (35s behind), they see data "go backward."
- Read-your-writes solution: route the writing user's subsequent reads to the primary (or to a replica known to be caught up past the write's LSN). This requires tracking the write LSN per user session.
- The cost: the primary now handles read traffic from recently-active users, reducing the read-scaling benefit of replicas. For a system like ChatGPT where most users write (sending messages), this could route a significant fraction of reads to the primary.
- Alternative: use `synchronous_commit = remote_apply` so the standby applies WAL before the client gets a write ACK. This eliminates the lag window but adds latency to every write (the time for the standby to apply the WAL record, not just receive it).

### 2. "Cassandra uses tunable quorum consistency. Explain what happens with N=3, W=2, R=1 during a network partition. Can you get stale reads? What about W=1, R=1?"

**A strong answer touches on:**
- N=3, W=2, R=1: Writes require 2 of 3 nodes. Reads require 1 of 3 nodes. Since W+R = 3 = N (not > N, but = N), you CAN get stale reads in the presence of failures. If the one node you read from is the one that didn't get the latest write, you see stale data. However, under normal operation (all 3 nodes healthy), W+R = N means you *might* read from a stale node.
- Wait -- actually W+R must be *strictly greater than* N for overlap guarantee. W=2, R=1 gives W+R=3=N, which means there's no guarantee of overlap. If you wrote to {A,B} and read from {C}, you get stale data.
- During a partition where Node C is isolated: writes to {A,B} succeed (W=2). Reads from C give stale data. Reads from A or B give fresh data. No strong consistency guarantee.
- W=1, R=1: Even weaker. No overlap guarantee at all. A write to {A} and a read from {B} gives stale data trivially. This is eventual consistency. Used for maximum performance/availability when staleness is acceptable (e.g., view counters, analytics).
- The practical consideration: Cassandra's `LOCAL_QUORUM` is the most common production setting for multi-DC deployments. It provides strong consistency within a datacenter while allowing eventual consistency across DCs.

### 3. "Multi-leader replication is needed for multi-datacenter operation. How do CockroachDB and Spanner handle this differently from Cassandra?"

**A strong answer touches on:**
- Cassandra: True multi-leader, leaderless within each DC. Any node can accept writes. Conflicts resolved by LWW (timestamps). Eventually consistent across DCs. No global transactions. Simple, fast, but weak consistency.
- CockroachDB: Not truly multi-leader. Each range (partition) has a single Raft leader. Leaders can be in different DCs for different ranges, giving the appearance of multi-leader. But each write goes through Raft consensus. Global transactions via 2PC across ranges. Consistency: serializable isolation, close to linearizable (via HLC). Cost: cross-DC writes have high latency (Raft requires quorum across DCs unless using locality-aware leases).
- Spanner: Similar to CockroachDB but uses TrueTime (GPS + atomic clocks) instead of HLC. This gives true external consistency (linearizability) without the uncertainty window of HLC. Paxos per shard for replication. 2PC for cross-shard transactions. The hardware cost of TrueTime is only practical for Google.
- The fundamental trade-off: Cassandra trades consistency for latency and simplicity. CockroachDB and Spanner trade latency for consistency. CockroachDB uses HLC (software, bounded uncertainty ~150ms). Spanner uses TrueTime (hardware, bounded uncertainty ~7ms).
- For multi-datacenter operation: Cassandra is ideal when eventual consistency is acceptable (social media, IoT, metrics). CockroachDB/Spanner are needed when strong consistency is required (financial systems, inventory management).

### 4. "Redis uses asynchronous replication by default. What data can you lose during a failover? How does Redis Sentinel detect failures, and what's the split-brain risk?"

**A strong answer touches on:**
- Data loss: Every write that the primary accepted but hadn't yet streamed to replicas. In practice, this is the replication lag window -- typically 0.1-10ms within a datacenter, but can spike to seconds under load or during network issues.
- Sentinel failure detection: Sentinels send PING to the primary every second (`down-after-milliseconds`, default 30s). If a Sentinel doesn't get a response, it marks the primary as SDOWN (subjectively down). If a quorum of Sentinels agree (ODOWN, objectively down), failover begins.
- Split-brain: During a network partition, the old primary can continue accepting writes on its side while Sentinels on the other side elect a new primary. When the partition heals, the old primary becomes a replica of the new one and discards ALL writes it received during the split.
- Mitigation: `min-replicas-to-write` and `min-replicas-max-lag` make the primary refuse writes when it can't reach enough replicas. This trades availability for safety -- the primary becomes read-only during a partition rather than accepting writes that will be lost.
- The WAIT command provides per-key synchronous replication but is not a complete solution -- it doesn't prevent split-brain, only reduces the window for data loss on a clean failover.

### 5. "Explain chain replication and why Azure Storage uses it. How does it compare to leader-follower in terms of read throughput and failover?"

**A strong answer touches on:**
- Chain replication: Writes enter at the head, propagate sequentially through the chain, and are committed at the tail. Reads are served only from the tail. This gives strong consistency because the tail always has the latest committed data.
- Azure Storage uses chain replication within a storage stamp (a single datacenter unit of ~10-20 racks). The strong consistency guarantee simplifies the storage API -- clients never see stale data. The sequential propagation distributes network load evenly (each node sends to one next node, unlike leader-follower where the leader sends to all followers).
- Read throughput comparison: In vanilla chain replication, all reads go to the tail (1 read endpoint). In leader-follower, reads can go to any follower (N read endpoints). However, CRAQ (Chain Replication with Apportioned Queries) extends this by allowing reads from any node in the chain -- nodes check with the tail if their version is current.
- Failover comparison: Chain replication failover is simpler -- head failure: promote next node. Tail failure: promote previous node. Middle failure: stitch neighbors. No voting or election protocol needed (just a configuration manager that detects failures). Leader-follower requires consensus-based election (Raft/Paxos).
- Write latency comparison: Chain replication has higher write latency (sequential propagation through N-1 nodes). Leader-follower can replicate in parallel (leader sends to all followers simultaneously, waits for first/quorum ACK).
- HDFS uses a similar pipeline: client writes to first DataNode, which forwards to second, which forwards to third. This is chain replication for blocks.

### 6. "Why is linearizability expensive? A team wants linearizable reads for a user-facing feature. What alternatives would you propose, and when is linearizability actually necessary?"

**A strong answer touches on:**
- Linearizability requires coordination: every read must check with the leader (or achieve quorum) to ensure it returns the latest value. This adds network latency (round-trip to leader) and reduces throughput (leader becomes a bottleneck for reads).
- During network partitions, linearizable systems must choose consistency over availability (CAP theorem). Nodes on the minority side of a partition cannot serve reads because they might return stale data.
- Alternatives: (1) Read-your-writes: much cheaper, satisfies the most common user expectation. Only the writing user's reads need to go to the leader. (2) Causal consistency: preserves cause-and-effect ordering without requiring global coordination. Cheaper than linearizability, stronger than eventual. (3) Bounded staleness: tolerate up to N seconds of staleness (e.g., Spanner's stale reads, DynamoDB eventually consistent reads). Much higher read throughput.
- When linearizability IS necessary: distributed locks (if two nodes both think they hold the lock, bad things happen), leader election (must agree on exactly one leader), uniqueness constraints (e.g., username registration -- two users must not get the same username), financial transactions where the balance must be globally consistent.
- The key insight: most user-facing features don't need linearizability. A user seeing a slightly stale follower count on Twitter is fine. A user seeing a slightly stale bank balance is not.

### 7. "Quorum systems guarantee consistency when W+R > N. Under what conditions can a quorum system still return stale data despite satisfying this condition?"

**A strong answer touches on:**
- Sloppy quorum: If the system uses sloppy quorum (Dynamo-style), writes may go to non-home nodes (hinted handoff). The W nodes that acknowledged the write might not overlap with the R home nodes you read from.
- Concurrent writes: If two writes happen concurrently and LWW is used, the "latest" write depends on clock accuracy. Clock skew can cause the logically-earlier write to have a later timestamp and win.
- Read repair race: After a write, if a read happens before read-repair or anti-entropy has fixed a stale replica, and the read quorum happens to hit only stale replicas (possible during brief windows even with W+R > N).
- Partial failures during writes: If a write reaches W nodes but one of them crashes before persisting, you effectively have W-1 durable copies. A subsequent read might not overlap.
- Network partitions: During a partition, the quorum might be satisfied on both sides if nodes are split in a way that allows W writes on one side and R reads on the other without overlap.
- The takeaway: quorum guarantees are probabilistic in practice, not absolute. They depend on assumptions about failure modes, clock accuracy, and network behavior.

## Textbook References

| Topic | DDIA | Database Internals | Other |
|-------|------|-------------------|-------|
| Replication overview | Ch. 5: Replication (primary reference) | Part II: Distributed Systems | — |
| Leader-follower replication | Ch. 5 (Leaders and Followers) | Ch. 11: Replication | PostgreSQL docs: Streaming Replication |
| Multi-leader replication | Ch. 5 (Multi-Leader) | — | — |
| Leaderless / quorum | Ch. 5 (Leaderless) | Ch. 12: Anti-Entropy and Dissemination | Dynamo paper (DeCandia et al., 2007) |
| Consistency models | Ch. 9: Consistency and Consensus | Ch. 11 (Consistency Models) | Herlihy & Wing, "Linearizability" (1990) |
| Linearizability | Ch. 9 (Linearizability) | — | Jepsen.io (consistency testing) |
| Chain replication | — | — | van Renesse & Schneider, "Chain Replication for Supporting High Throughput and Availability" (2004) |
| CRDTs | Ch. 5 (brief mention) | — | Shapiro et al., "A Comprehensive Study of CRDTs" (2011) |

### Key Papers
- **"Dynamo: Amazon's Highly Available Key-Value Store"** -- DeCandia et al. (2007). The paper that defined leaderless replication, quorum consistency, sloppy quorum, hinted handoff, and vector clocks for conflict detection. Cassandra, Riak, and Voldemort are all Dynamo-style systems.
- **"Chain Replication for Supporting High Throughput and Availability"** -- van Renesse and Schneider (2004). Foundational paper on chain replication, used by HDFS and Azure Storage.
- **"Object Stores on CRAQ"** -- Terrace and Freedman (2009). Extension of chain replication allowing reads from any node while preserving strong consistency.

### Recommended Blog Posts
- **"Scaling ChatGPT's PostgreSQL to 800M Users"** -- OpenAI Engineering Blog (January 2026). Cascading replication, read-your-writes in practice.
- **"How Notion Keeps Your Data Consistent"** -- Read-your-writes routing at scale.
- **"Under the Hood: Redis Replication"** -- Redis documentation on async replication, WAIT, Sentinel.

## Exercises

### 1. Replication Simulator (`exercises/replication_sim.py`)

Build a simulation of single-leader replication with configurable replication lag. The system has one leader and N followers, each with a local key-value store. Writes always go to the leader. Reads can go to any node.

**What to implement:**
- `Leader` and `Follower` classes with local key-value stores
- Configurable replication delay (simulated, in logical time steps)
- A replication log that the leader produces and followers consume with delay
- `ReadYourWritesPolicy`: tracks per-client write timestamps, routes reads to leader or caught-up follower
- `MonotonicReadsPolicy`: tracks per-client last-read timestamp, ensures reads never go backward
- Test scenarios that demonstrate:
  - Stale reads without consistency policies
  - Read-your-writes guarantee working correctly
  - Monotonic reads guarantee working correctly
  - Behavior when replication lag varies across followers

**System design connection**: This is exactly what happens inside services like Notion and Figma. When a user edits a document (write to leader) and immediately views it (read from follower), the read-your-writes policy determines whether they see their edit. In a system design interview, explaining this mechanism — and its cost (increased leader load) — demonstrates deep understanding of replication trade-offs.
