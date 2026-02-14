# Partitioning (Sharding)

## What Is It?

Partitioning (also called sharding) splits a dataset across multiple machines so that each machine is responsible for a subset of the data. It's the primary mechanism for scaling writes beyond a single node — once one machine can't handle the write throughput or storage volume, you split the data across multiple machines. Replication gives you copies of the same data; partitioning gives you *different* data on each node.

But partitioning introduces the hardest operational problems in distributed systems: choosing the right partition key (get it wrong and you'll have hot partitions that melt a single node while others sit idle), handling secondary indexes across partition boundaries (scatter-gather queries that touch every partition), rebalancing when nodes join or leave (move terabytes of data without downtime), and routing requests to the correct partition (which requires some form of coordination). These aren't theoretical concerns — DynamoDB customers routinely discover their partition key choice was wrong after scaling to production traffic, MongoDB users find their shard key is immutable after creation, and Kafka operators learn that partition count is a one-way door.

Understanding partitioning at a staff level means reasoning about why a specific key distribution creates hot spots, how consistent hashing avoids the thundering herd of `hash mod N`, when local secondary indexes beat global ones (and vice versa), and how coordination services like ZooKeeper keep partition maps consistent across a cluster. This module connects directly to every database-at-scale design exercise — from Twitter's timeline fan-out across partitions to Kafka's partition-level ordering guarantees.

## How It Works

### Why Partition?

Three forces push you beyond a single node:

1. **Storage capacity**: A single PostgreSQL node tops out at ~10-50 TB before performance degrades. DynamoDB tables can hold petabytes across partitions.
2. **Throughput**: One node can handle maybe 50K-100K writes/sec. Spreading data across 100 partitions gives you 100x write throughput (in theory — hot spots will crush this in practice).
3. **Availability**: Each partition can be independently replicated. A failure in partition 7 doesn't affect partitions 0-6.

```
Single Node (vertical scaling limit):
┌─────────────────────────────────┐
│          ALL DATA               │
│    500 GB, 50K writes/sec       │
│    Single point of failure      │
└─────────────────────────────────┘
              │
              │  "We need more throughput and storage"
              v
Partitioned (horizontal scaling):
┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
│ Part 0   │  │ Part 1   │  │ Part 2   │  │ Part 3   │
│ A-F      │  │ G-M      │  │ N-S      │  │ T-Z      │
│ 125 GB   │  │ 125 GB   │  │ 125 GB   │  │ 125 GB   │
│ ~12K w/s │  │ ~12K w/s │  │ ~12K w/s │  │ ~12K w/s │
└──────────┘  └──────────┘  └──────────┘  └──────────┘
   Node 1        Node 2        Node 3        Node 4

Total: 500 GB storage, ~50K writes/sec, no single point of failure
Each partition is replicated (not shown) for fault tolerance.
```

The goal of partitioning is **even distribution** — every partition should carry roughly the same amount of data and traffic. When partitioning is skewed, you get hot spots:

```
Skewed partitioning (the celebrity problem):
┌──────────┐  ┌──────────┐  ┌──────────────────────────┐
│ Part 0   │  │ Part 1   │  │ Part 2                   │
│ 5%       │  │ 5%       │  │ 90% of traffic           │
│ traffic  │  │ traffic  │  │ (celebrity user here)     │
│ idle     │  │ idle     │  │ CPU 100%, OOM, timeouts   │
└──────────┘  └──────────┘  └──────────────────────────┘
                                       ↑
                              Hot partition — might as well
                              be a single node again
```

### Key Range Partitioning

Assign contiguous ranges of keys to each partition. Think encyclopedia volumes: A-D in volume 1, E-H in volume 2.

```
Key Range Partitioning:

Key space: [A ─────────────────────────────────── Z]

Partition 0:  [A ──── F]
Partition 1:  [G ──── M]
Partition 2:  [N ──── S]
Partition 3:  [T ──── Z]

Lookup key = "Kate":
  → "K" falls in range [G-M] → Partition 1 ✓

Range query "all keys between D and J":
  → Partition 0 (D-F) + Partition 1 (G-J)
  → Only 2 partitions, not all 4 ✓
```

**Advantages:**
- **Range queries are efficient**: Keys within a range are colocated on the same partition. `SELECT * WHERE timestamp BETWEEN '2024-01-01' AND '2024-01-31'` hits one or two partitions, not all of them.
- **Simple to reason about**: Partition boundaries are human-readable.

**Disadvantages — the temporal hot spot problem:**
```
IoT sensor data with timestamp key:
  Key: "2024-01-15T10:30:00"

Partition 0: [2024-01-01 ... 2024-01-08]  ← old, no writes
Partition 1: [2024-01-08 ... 2024-01-15]  ← some writes
Partition 2: [2024-01-15 ... 2024-01-22]  ← ALL current writes go here!
Partition 3: [2024-01-22 ... 2024-01-29]  ← empty, no writes yet

Result: Partition 2 is a write hot spot. You're back to single-node.

Fix: Compound key — prefix with sensor_id:
  Key: "sensor-42_2024-01-15T10:30:00"
  → Writes spread across sensors
  → Range queries still work per-sensor:
    "all readings for sensor-42 in January" → one partition
```

**Used by:** HBase, BigTable, CockroachDB (for range-partitioned tables), MongoDB (with ranged shard keys).

### Hash Partitioning

Hash the key and use the hash value to determine the partition. A good hash function turns even sequential keys into uniformly distributed values.

```
Hash Partitioning:

hash("user_1001")  = 0x3A2F → Partition 0 (range 0x0000-0x3FFF)
hash("user_1002")  = 0xB1C8 → Partition 2 (range 0x8000-0xBFFF)
hash("user_1003")  = 0x7E44 → Partition 1 (range 0x4000-0x7FFF)
hash("user_1004")  = 0xF201 → Partition 3 (range 0xC000-0xFFFF)

Even sequential user IDs land on different partitions → even distribution!
```

**Advantages:**
- **Even distribution**: Hash functions scatter keys uniformly, eliminating hot spots from sequential or temporal key patterns.
- **Good for point lookups**: `GET user_1003` → hash → partition → done.

**Disadvantages:**
- **No range queries**: `user_1001` and `user_1002` are on different partitions. `SELECT * WHERE user_id BETWEEN 1001 AND 2000` must scatter-gather across ALL partitions.

**CRITICAL: Why `hash(key) mod N` is terrible:**
```
hash(key) mod N  (where N = number of nodes)

With 3 nodes:
  hash("alice") = 14 → 14 mod 3 = 2 → Node 2
  hash("bob")   = 7  →  7 mod 3 = 1 → Node 1
  hash("carol") = 22 → 22 mod 3 = 1 → Node 1

Add a 4th node (N = 3 → N = 4):
  hash("alice") = 14 → 14 mod 4 = 2 → Node 2 (same)
  hash("bob")   = 7  →  7 mod 4 = 3 → Node 3 (MOVED!)
  hash("carol") = 22 → 22 mod 4 = 2 → Node 2 (MOVED!)

Result: ~75% of keys move when adding ONE node.
With 100 nodes → adding 1 node moves ~99% of keys.
This is catastrophic for cache invalidation and data migration.
```

### Compound Keys (Cassandra Approach)

The best of both worlds: use one part of the key for hash partitioning and another part for sort ordering within the partition.

```sql
-- Cassandra compound primary key:
CREATE TABLE user_posts (
    user_id    UUID,
    created_at TIMESTAMP,
    post_id    UUID,
    content    TEXT,
    PRIMARY KEY ((user_id), created_at, post_id)
);
--              ^^^^^^^^    ^^^^^^^^^^^^^^^^^^
--              Partition   Clustering columns
--              key         (sorted within partition)

-- hash(user_id) determines the partition
-- created_at + post_id determine sort order WITHIN the partition
```

```
User 42's data on Partition 7 (determined by hash(user_42)):

┌─────────────────────────────────────────────────┐
│ Partition Key: user_42                           │
│                                                  │
│  Clustering Order (sorted by created_at):        │
│  ┌──────────────────────────────────────────┐    │
│  │ 2024-01-01 08:00 | post_a | "Hello..."  │    │
│  │ 2024-01-01 09:15 | post_b | "Update..." │    │
│  │ 2024-01-02 14:30 | post_c | "Photo..."  │    │
│  │ 2024-01-03 11:00 | post_d | "News..."   │    │
│  └──────────────────────────────────────────┘    │
└─────────────────────────────────────────────────┘

Query: "All posts by user_42 in January"
→ Hash user_42 → go to Partition 7
→ Range scan on clustering column created_at
→ Efficient! One partition, sequential read.
```

This is how Cassandra, ScyllaDB, and DynamoDB's sort key work. The partition key provides distribution; the clustering columns provide ordering and efficient range queries within a partition.

### Consistent Hashing

Consistent hashing solves the `hash mod N` problem by arranging the hash space as a ring. When a node is added or removed, only its neighbors are affected — not the entire cluster.

```
Consistent Hashing Ring:

Hash space: 0 ────────────────────────── 2^32
Mapped as a ring:

                    0 / 2^32
                      │
                 ┌────┴────┐
            Node A         Node B
           (pos 50)      (pos 150)
               │              │
               │              │
           ────┘              └────
          /                        \
    ─────                            ─────
   │                                      │
   │                                      │
    ─────                            ─────
          \                        /
           ────┐              ┌────
               │              │
            Node D         Node C
           (pos 850)      (pos 600)
                 └────┬────┘
                      │

Key assignment: Walk clockwise from hash(key) to first node.

  hash("order_123") = 75   → between A(50) and B(150) → Node B
  hash("order_456") = 500  → between B(150) and C(600) → Node C
  hash("order_789") = 900  → between D(850) and A(50)  → Node A

Add Node E at position 400:
  Only keys in range (150, 400] move from Node C to Node E.
  Keys on Nodes A, B, D are UNAFFECTED.
  ~25% of keys move (1/N for N nodes), not 75%+.
```

**The problem with basic consistent hashing — uneven load:**

```
3 nodes on the ring, randomly placed:

       0
       │
  Node A (pos 10)
       │
       │  ← Node A owns TINY range (350 to 10)
       │
       │
       │
       │  ← Node B owns HUGE range (10 to 300)
       │
  Node B (pos 300)
       │
       │  ← Node C owns medium range (300 to 350)
       │
  Node C (pos 350)
       │

Node B has ~80% of the data! Not balanced at all.
```

**Virtual nodes (vnodes) fix this:**

```
Instead of 1 position per physical node, assign MANY positions:

Physical Node A → Virtual positions: 10, 120, 250, 380, 510, 640, 770, 900
Physical Node B → Virtual positions: 45, 175, 305, 435, 565, 695, 825, 955
Physical Node C → Virtual positions: 80, 210, 340, 470, 600, 730, 860, 990

Now the ring has 24 positions (8 per physical node).
Each physical node owns many small ranges instead of one big range.
Result: Much more even distribution.

       0
       ├── A(10)
       ├── B(45)
       ├── C(80)
       ├── A(120)
       ├── B(175)
       ├── C(210)
       ├── A(250)
       ├── B(305)
       ...

Cassandra default: 256 vnodes per physical node.
DynamoDB: partitions act as virtual nodes in the internal ring.
```

### Secondary Indexes on Partitioned Data

Primary key lookups are straightforward — hash or range the key, go to the right partition. But what about queries like `SELECT * WHERE color = 'red'`? The `color` field isn't the partition key, so the data could be on any partition.

Two approaches:

#### Document-Partitioned (Local) Secondary Index

Each partition maintains its own secondary index covering only the documents on that partition.

```
Document-Partitioned (Local) Secondary Indexes:

Partition 0:                           Partition 1:
┌──────────────────────────┐          ┌──────────────────────────┐
│ Data:                    │          │ Data:                    │
│   doc_1: {color: red}   │          │   doc_5: {color: red}   │
│   doc_2: {color: blue}  │          │   doc_6: {color: blue}  │
│   doc_3: {color: red}   │          │   doc_7: {color: green} │
│                          │          │                          │
│ Local Index:             │          │ Local Index:             │
│   red   → [doc_1, doc_3]│          │   red   → [doc_5]       │
│   blue  → [doc_2]       │          │   blue  → [doc_6]       │
│                          │          │   green → [doc_7]       │
└──────────────────────────┘          └──────────────────────────┘

Query "color = red":
  → Must query EVERY partition (scatter/gather)
  → Merge results: [doc_1, doc_3] + [doc_5]
  → Latency = slowest partition (tail latency problem)

Writes are fast: only update the local index on one partition.
Reads on secondary index are slow: fan out to all partitions.
```

**Used by:** MongoDB, Cassandra, Elasticsearch, SolrCloud.

#### Term-Partitioned (Global) Secondary Index

The secondary index itself is partitioned. Each index partition covers all documents, but only for a subset of index terms.

```
Term-Partitioned (Global) Secondary Index:

Data Partitions:
  Part 0: [doc_1(red), doc_2(blue), doc_3(red)]
  Part 1: [doc_5(red), doc_6(blue), doc_7(green)]

Index Partitions (separate from data partitions):
┌────────────────────────────┐  ┌────────────────────────────┐
│ Index Part 0 (terms a-m):  │  │ Index Part 1 (terms n-z):  │
│                            │  │                            │
│  blue  → [doc_2, doc_6]   │  │  red   → [doc_1, doc_3,   │
│  green → [doc_7]          │  │           doc_5]           │
│                            │  │                            │
└────────────────────────────┘  └────────────────────────────┘

Query "color = red":
  → "red" falls in index partition 1
  → Read [doc_1, doc_3, doc_5] from ONE index partition ✓

But writes are slower:
  → INSERT doc_8(blue) on Data Part 1
  → Must ALSO update Index Part 0 (where "blue" lives)
  → Cross-partition write, possibly async (eventually consistent)
```

**Used by:** DynamoDB (Global Secondary Indexes are term-partitioned and eventually consistent — GSI updates can lag behind the base table by milliseconds to seconds).

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Local (Document-Partitioned) Index"
        P0L["Partition 0<br/>Data + Local Index"]
        P1L["Partition 1<br/>Data + Local Index"]
        Q1["Query: color=red"] --> P0L
        Q1 --> P1L
    end

    subgraph "Global (Term-Partitioned) Index"
        P0G["Data Partition 0"]
        P1G["Data Partition 1"]
        I0["Index Partition<br/>terms a-m"]
        I1["Index Partition<br/>terms n-z"]
        Q2["Query: color=red"] --> I1
        I1 -.->|"fetch docs"| P0G
        I1 -.->|"fetch docs"| P1G
    end
```

| | Local (Document-Partitioned) | Global (Term-Partitioned) |
|---|---|---|
| **Write speed** | Fast (local index update) | Slow (cross-partition index update) |
| **Read speed on secondary** | Slow (scatter/gather all partitions) | Fast (single index partition) |
| **Consistency** | Strong (same partition) | Often eventually consistent |
| **Used by** | MongoDB, Cassandra, Elasticsearch | DynamoDB GSI |

### Rebalancing Strategies

When nodes are added or removed, data must be redistributed. The three main strategies:

#### Strategy 1: Fixed Number of Partitions

Create many more partitions than nodes at the start. Move entire partitions between nodes as the cluster grows.

```
Fixed Partitions (e.g., Elasticsearch, Riak, Couchbase):

Start: 2 nodes, 12 partitions:
  Node 1: [P0, P1, P2, P3, P4, P5]
  Node 2: [P6, P7, P8, P9, P10, P11]

Add Node 3:
  Node 1: [P0, P1, P2, P3]
  Node 2: [P6, P7, P8, P9]
  Node 3: [P4, P5, P10, P11]     ← stole 2 partitions from each node

Add Node 4:
  Node 1: [P0, P1, P2]
  Node 2: [P6, P7, P8]
  Node 3: [P4, P5, P10]
  Node 4: [P3, P9, P11]          ← stole 1 from each node

Partition count NEVER changes. Only ownership moves.
```

**Trade-off:** You must choose the partition count at table creation time. Too few → large partitions, slow rebalancing, limited parallelism. Too many → excessive metadata overhead, more coordinator work. Elasticsearch recommends 20-40 GB per shard (partition). Kafka partition count is immutable — you can add partitions but never remove them.

#### Strategy 2: Dynamic Partitioning

Split partitions when they get too large, merge when they get too small. Used by databases with key-range partitioning.

```
Dynamic Partitioning (HBase, DynamoDB):

Initial state (single partition for new table):
  [────────────────── P0 ──────────────────]
                10 GB, growing

P0 exceeds threshold (e.g., 10 GB):
  [──── P0 (5 GB) ────][──── P1 (5 GB) ────]
         split point = median key

Traffic keeps growing, P1 gets hot:
  [── P0 (5 GB) ──][── P1a (5 GB) ──][── P1b (5 GB) ──]

DynamoDB does this AUTOMATICALLY:
  → Detects hot partitions via throughput monitoring
  → Splits hot partitions to distribute load
  → "Adaptive capacity" — borrows unused throughput
    from cold partitions and assigns to hot ones
```

**DynamoDB pre-splitting:** New DynamoDB tables start with a small number of partitions. Under sudden load (e.g., product launch), the table may not have enough partitions to distribute the traffic — causing throttling even if the total provisioned capacity is sufficient. This is why DynamoDB on-demand mode (which aggressively pre-splits) is often preferred for unpredictable workloads.

#### Strategy 3: Proportional to Nodes

Fixed number of partitions per node. When a new node joins, it splits some existing partitions.

```
Proportional to Nodes (Cassandra with vnodes):

256 vnodes per physical node.

3 nodes → 768 total vnodes (virtual partitions)
4 nodes → 1024 total vnodes
10 nodes → 2560 total vnodes

When Node 4 joins a 3-node cluster:
  → Node 4 gets 256 vnodes
  → Each vnode "steals" a portion of the ring from existing nodes
  → Data streams from existing nodes to Node 4
  → ~25% of data moves (1/N), distributed across all existing nodes
```

### Request Routing

After partitioning, how does a client know which node holds the data?

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Approach 1: Any-Node Forwarding"
        C1([Client]) --> N1[Node 1]
        N1 -->|"Not here,<br/>forwarding"| N3[Node 3<br/>has the data]
    end

    subgraph "Approach 2: Routing Tier / Proxy"
        C2([Client]) --> Proxy["Routing Proxy<br/>(partition-aware)"]
        Proxy --> N3b[Node 3<br/>has the data]
    end

    subgraph "Approach 3: Client-Side Routing"
        C3(["Client<br/>(knows partition map)"]) --> N3c[Node 3<br/>has the data]
    end
```

```
Request Routing Approaches:

1. Any-Node Forwarding (Cassandra, Riak):
   ┌────────┐      ┌────────┐      ┌────────┐
   │ Client │─────>│ Node 1 │─────>│ Node 3 │
   │        │      │(coord.)│      │(owns   │
   │        │<─────│        │<─────│ data)  │
   └────────┘      └────────┘      └────────┘
   Client contacts any node. That node acts as coordinator,
   forwards to the correct partition owner, returns result.

2. Routing Tier / Proxy (MongoDB mongos, Redis Cluster proxy):
   ┌────────┐      ┌─────────┐      ┌────────┐
   │ Client │─────>│ mongos  │─────>│ Shard 3│
   │        │      │ (proxy) │      │(owns   │
   │        │<─────│         │<─────│ data)  │
   └────────┘      └─────────┘      └────────┘
   Stateless routing layer knows the partition map.
   Can load balance, retry, and aggregate scatter-gather results.

3. Client-Side Routing (DynamoDB SDK, Kafka producers):
   ┌──────────────────┐      ┌────────┐
   │ Client           │─────>│ Node 3 │
   │ (has partition   │      │(owns   │
   │  map cached)     │<─────│ data)  │
   └──────────────────┘      └────────┘
   Client caches partition map, routes directly.
   Lowest latency (no extra hop), but client must
   refresh map when partitions rebalance.
```

### Coordination Services (ZooKeeper / etcd)

How do routing tiers and clients know which node owns which partition? A coordination service maintains the authoritative partition map.

```
ZooKeeper as Partition Map Authority:

┌──────────────────────────────┐
│         ZooKeeper            │
│                              │
│  /partitions/0 → Node A     │
│  /partitions/1 → Node B     │
│  /partitions/2 → Node C     │
│  /partitions/3 → Node A     │
│                              │
│  Watches: notify subscribers │
│  on any change               │
└──────────┬───────────────────┘
           │ watch notifications
     ┌─────┼─────────────┐
     │     │             │
     v     v             v
  ┌──────┐ ┌──────┐  ┌──────────┐
  │Node A│ │Node B│  │Proxy /   │
  │      │ │      │  │Client SDK│
  └──────┘ └──────┘  └──────────┘

When Node C fails:
  1. ZooKeeper detects failure (heartbeat timeout)
  2. Updates: /partitions/2 → Node B (reassign)
  3. All watchers receive notification
  4. Routing layer immediately routes Part 2 traffic to Node B
```

**Systems using ZooKeeper for partition management:** Kafka (ZooKeeper mode), HBase, SolrCloud. Kafka is migrating to KRaft (self-managed Raft consensus) to eliminate the ZooKeeper dependency. etcd serves the same role in Kubernetes.

### Handling Hot Keys (The Celebrity Problem)

Even with perfect hash partitioning, some keys are inherently hot. When Justin Bieber posts an Instagram photo, the partition holding his user_id receives millions of requests in seconds. Hash partitioning put all of "Justin's" data on one partition — and now that partition is on fire.

```
The Celebrity Problem:

Normal user:     10 reads/sec   → partition handles easily
Celebrity user:  2,000,000 reads/sec → partition melts

Approach 1: Random Suffix (Key Splitting/Salting)
─────────────────────────────────────────────────
  Original key: "celeb_user_42"        → 1 partition

  Salted keys:  "celeb_user_42_00"     → partition A
                "celeb_user_42_01"     → partition B
                "celeb_user_42_02"     → partition C
                ...
                "celeb_user_42_99"     → partition X

  Writes: Append random suffix (0-99) → spread across 100 partitions
  Reads:  Must query ALL 100 salted keys and merge results
          (100x read fan-out, but each partition handles 1/100 of traffic)

  Trade-off: Write distribution improves, read complexity increases.
  Only apply salting to KNOWN hot keys, not all keys.

Approach 2: Application-Level Routing
─────────────────────────────────────
  Application maintains a "hot key list" (e.g., from analytics)
  For hot keys: route to dedicated partition(s) or cache layer
  For normal keys: standard hash partitioning

  Instagram approach:
    Celebrity posts → dedicated cache tier (Memcached)
    Normal posts → standard partition path

Approach 3: Dedicated Partitions
────────────────────────────────
  Some systems assign hot entities to their own partition(s):
    "Taylor Swift's timeline" → dedicated partition with extra replicas
    All other users → standard hash partitioning

  Kafka pattern: Create a separate topic for hot event types
    "clicks_celebrity" topic (high partition count)
    "clicks_normal" topic (standard partition count)
```

## Production Reality

### DynamoDB Partitioning

DynamoDB is the most commercially important partitioned database — it powers Amazon.com's shopping cart, Alexa, and thousands of AWS customer workloads. Its partitioning model teaches critical lessons:

**Partition key choice is everything:**
```
DynamoDB Partition Key Selection:

GOOD partition keys (high cardinality, even distribution):
  ✅ user_id      → millions of distinct values, even distribution
  ✅ order_id     → unique per order, perfect distribution
  ✅ device_id    → IoT scenario, thousands of devices

BAD partition keys (low cardinality or temporal hot spots):
  ❌ date         → all writes for "today" go to ONE partition
  ❌ status       → only 3-5 distinct values (active/inactive/pending)
  ❌ country_code → ~200 values, USA gets 60% of traffic

DynamoDB table with date partition key:
  2024-01-14: 0 requests    (cold partition, wasted capacity)
  2024-01-15: 0 requests    (cold partition)
  2024-01-16: 50,000 req/s  (TODAY — hot partition, throttled!)
```

**Adaptive capacity and burst:**
- DynamoDB automatically detects hot partitions and splits them to redistribute load.
- **Burst capacity**: Each partition accumulates unused throughput (up to 300 seconds worth) that can be consumed in short bursts. This helps absorb traffic spikes but doesn't solve sustained hot partitions.
- **On-demand mode** vs **provisioned mode**: On-demand mode aggressively pre-splits partitions and scales automatically. Provisioned mode requires you to estimate throughput upfront — get it wrong and you get throttled. On-demand costs ~6.5x more per request but eliminates capacity planning.

**Global Secondary Indexes (GSIs):**
- GSIs are *separate DynamoDB tables* under the hood, with their own partitioning.
- GSI partition key can be different from the base table's partition key — enabling queries on different access patterns.
- GSIs are **eventually consistent** — writes to the base table are asynchronously replicated to the GSI. Under heavy write load, GSI lag can reach seconds.
- A GSI with a bad partition key (e.g., `status`) creates its own hot partition problem, independently of the base table.

### Cassandra Virtual Nodes (vnodes)

Cassandra uses consistent hashing with virtual nodes. Understanding vnodes is essential for operating Cassandra at scale.

**Token ring basics:**
```
Cassandra Token Ring:

Hash space: -2^63 to +2^63 (Murmur3 partitioner)

With 3 physical nodes, 256 vnodes each = 768 total tokens:

Physical Node A (rack 1):
  → Owns tokens: t_1, t_4, t_7, t_10, ... (256 tokens scattered on ring)

Physical Node B (rack 2):
  → Owns tokens: t_2, t_5, t_8, t_11, ... (256 tokens scattered on ring)

Physical Node C (rack 3):
  → Owns tokens: t_3, t_6, t_9, t_12, ... (256 tokens scattered on ring)

Ring visualization (simplified):
  t_1(A) ─ t_2(B) ─ t_3(C) ─ t_4(A) ─ t_5(B) ─ t_6(C) ─ ...

Data placement with replication factor 3:
  Key X → hash(X) = t_3 (primary: C)
       → Replicas: walk clockwise → t_4(A), t_5(B)
       → Stored on: C (primary), A (replica), B (replica)
```

**Why vnodes help:**
- **Even distribution**: 256 tokens per node gives much smoother load distribution than 1 token per node.
- **Faster rebalancing**: When a node dies, its 256 token ranges are spread across many surviving nodes. Each survivor takes on a small additional load, rather than one node absorbing everything.
- **Heterogeneous hardware**: A node with 2x the CPU/RAM can be assigned 512 vnodes (2x the tokens), taking on proportionally more data.

**Why some teams reduced vnodes or abandoned them:**
- **Repair complexity**: Cassandra's anti-entropy repair must process each token range independently. 256 vnodes × N nodes = massive repair overhead. Some teams dropped to 16 vnodes to reduce repair time from days to hours.
- **Range query performance**: Range queries across many small vnodes require coordinating with more nodes, increasing latency.
- **Streaming during bootstrap**: A new node joining must stream data from many nodes (one per vnode range it assumes), creating network congestion across the cluster.

**Compound primary keys in Cassandra:**
```sql
PRIMARY KEY ((tenant_id), event_time, event_id)
```
- `tenant_id` is hashed to determine the partition (which vnode / physical node).
- `event_time, event_id` are clustering columns — data within a partition is sorted by these columns on disk (SSTables).
- This enables efficient time-range queries per tenant while distributing tenants across the cluster.

### MongoDB Sharding

MongoDB's sharding architecture uses a separate routing layer and config servers:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    App([Application]) --> M1[mongos Router]
    App --> M2[mongos Router]

    M1 --> S1[Shard 1<br/>Replica Set]
    M1 --> S2[Shard 2<br/>Replica Set]
    M1 --> S3[Shard 3<br/>Replica Set]
    M2 --> S1
    M2 --> S2
    M2 --> S3

    CS[(Config Server<br/>Replica Set<br/>CSRS)] -.->|"shard map"| M1
    CS -.->|"shard map"| M2
```

**Key components:**
- **mongos**: Stateless routing proxy. Caches the shard map from config servers. Routes queries to the correct shard(s). Performs scatter-gather for queries that span shards.
- **Config Servers (CSRS)**: Store the authoritative chunk-to-shard mapping. Run as a replica set for availability. The `balancer` process runs on a config server, moving chunks between shards to maintain even distribution.
- **Shard key**: The field(s) used to partition data. **Immutable after creation** — you cannot change the shard key of a sharded collection without migrating to a new collection. Choose wisely.

**Hashed vs ranged shard keys:**
```
Ranged shard key: { created_at: 1 }
  → Efficient range queries on created_at
  → Hot spot: all new writes go to the "latest" shard
  → Good for: time-range analytics queries

Hashed shard key: { user_id: "hashed" }
  → Even write distribution
  → Cannot do range queries on user_id efficiently
  → Good for: point lookups, write-heavy workloads

Compound shard key: { tenant_id: 1, created_at: 1 }
  → All data for a tenant on the same shard (tenant isolation)
  → Range queries within a tenant are efficient
  → Risk: large tenants create hot shards
```

**Zone sharding for geo-distribution:**
```
Zone Sharding (MongoDB 3.4+):

Zone "US":  Shard 1, Shard 2  (US East data center)
Zone "EU":  Shard 3, Shard 4  (EU West data center)

Shard key: { region: 1, user_id: 1 }

Zone rules:
  region = "us-*" → Zone "US" (Shards 1-2)
  region = "eu-*" → Zone "EU" (Shards 3-4)

Result: US users' data stays in US, EU users' data in EU.
Useful for: GDPR compliance, latency optimization.
```

**The jumbo chunk problem:**
- MongoDB partitions data into "chunks" (64 MB default).
- If a single shard key value has more data than the max chunk size, MongoDB cannot split the chunk further — it becomes a "jumbo chunk."
- Jumbo chunks cannot be moved between shards by the balancer, leading to uneven data distribution.
- Common cause: low-cardinality shard keys (e.g., `{ status: 1 }` where `status = "active"` has 90% of documents).
- Fix: Use a compound shard key with higher cardinality for the first field.

### Hot Partition Problems in the Real World

**The Instagram celebrity problem:**
When a celebrity with 400M followers posts a photo, the fan-out to follower timelines creates an extreme write amplification. But the partition holding the celebrity's post data also becomes a read hot spot — millions of users loading the same post from the same partition. Instagram uses a multi-tier caching strategy (Memcached + TAO) to absorb reads before they hit the database partition.

**DynamoDB burst capacity:**
DynamoDB partitions can burst above their provisioned throughput for up to 300 seconds using accumulated unused capacity. But once burst capacity is exhausted, requests are throttled with `ProvisionedThroughputExceededException`. This catches many teams off guard during product launches — the table works fine under testing load, then throttles under sustained production load when burst capacity runs out.

**Kafka hot partitions:**
```
Kafka Topic: "user_events" (12 partitions)

Partition key: user_id
Normal distribution: each partition gets ~8% of traffic

One viral event: user_42 generates 60% of all events.
hash("user_42") mod 12 = 7

Partition 7: 60% of traffic (consumer falls behind, lag grows)
Partitions 0-6, 8-11: 3-4% each (consumers idle)

Result:
  → Consumer group lag on partition 7 grows to millions of messages
  → End-to-end latency spikes for ALL events on partition 7
  → Other partitions are under-utilized

Fixes:
  1. Sub-partitioning: Produce to "user_42_shard_N" (N = rand(0,11))
     → Requires consumer-side aggregation
  2. Separate topic: Route known hot keys to a dedicated high-partition topic
  3. Pre-aggregation: Aggregate user_42's events before producing to Kafka
```

### Kafka Topic Partitioning

Kafka's partitioning model has unique constraints that every staff engineer must understand:

- **Partition count is a one-way door**: You can add partitions but never remove them. Adding partitions changes the hash-to-partition mapping, which can break key-ordering guarantees for existing keys.
- **Partition = unit of parallelism**: Each partition is consumed by exactly one consumer in a consumer group. 12 partitions = max 12 parallel consumers. More consumers than partitions = idle consumers.
- **Partition = unit of ordering**: Messages with the same partition key are guaranteed to be in the same partition, hence in order. Cross-partition ordering is NOT guaranteed.
- **Consumer group rebalancing**: When a consumer joins or leaves the group, partitions are reassigned. During rebalancing, consumption pauses (stop-the-world). Cooperative rebalancing (Kafka 2.4+) reduces the pause by incrementally reassigning partitions.

```
Kafka Partitioning and Consumer Groups:

Topic: "orders" (6 partitions)

Producer:
  order.user_id = "user_42" → hash("user_42") mod 6 = 3
  All of user_42's orders go to Partition 3 → ordered by offset.

Consumer Group "order-processor" (3 consumers):
  Consumer A: [P0, P1]    → processes partitions 0, 1
  Consumer B: [P2, P3]    → processes partitions 2, 3
  Consumer C: [P4, P5]    → processes partitions 4, 5

Consumer B crashes:
  Rebalance! Partitions redistributed:
  Consumer A: [P0, P1, P2]    → picks up P2
  Consumer C: [P3, P4, P5]    → picks up P3
  → Processing pauses briefly during rebalance
  → P2, P3 resume from last committed offset
```

### Elasticsearch Sharding

Elasticsearch partitions data into primary shards, each replicated as replica shards:

- **Shard count is fixed at index creation** (like Kafka's partition count). Default was 5 primaries in ES 6.x, changed to 1 in ES 7+ (because many users created too many shards for small indices).
- **Routing formula**: `shard = hash(document_id) % number_of_primary_shards`. This is why you can't change shard count after creation — it would change the routing for every document.
- **Recommended shard size**: 20-40 GB per shard. Larger shards slow recovery and rebalancing. Smaller shards waste cluster metadata overhead.
- **Primary and replica shards**: Each primary shard has N replica shards (configurable). Writes go to the primary, then are replicated to replicas. Reads can be served from any replica.

```
Elasticsearch Index "logs-2024-01" (3 primaries, 1 replica):

Node 1:          Node 2:          Node 3:
┌──────────┐    ┌──────────┐    ┌──────────┐
│ P0       │    │ P1       │    │ P2       │
│ (primary)│    │ (primary)│    │ (primary)│
│          │    │          │    │          │
│ R2       │    │ R0       │    │ R1       │
│ (replica │    │ (replica │    │ (replica │
│  of P2)  │    │  of P0)  │    │  of P1)  │
└──────────┘    └──────────┘    └──────────┘

Write doc_123:
  hash("doc_123") % 3 = 1 → Primary P1 (Node 2)
  → Replicated to R1 (Node 3)
  → ACK to client after primary + replica write

Node 2 fails:
  → R0 (on Node 1) promoted to new P0 primary? No —
    P1 was the primary on Node 2. R1 (on Node 3) promoted to P1.
  → Cluster health: YELLOW (all primaries exist, some replicas missing)
  → New R1 replica allocated to Node 1 to restore GREEN health
```

**Split-brain risk:** If a network partition separates the cluster, Elasticsearch's master election can fail, leading to two masters. Elasticsearch mitigates this with `discovery.zen.minimum_master_nodes` (deprecated in 7.0+, replaced by `cluster.initial_master_nodes` and automatic quorum-based election). In modern Elasticsearch, the voting configuration requires a majority of master-eligible nodes.

## Complexity / Performance Summary

| Operation | Key Range | Hash | Consistent Hash + Vnodes |
|-----------|-----------|------|-------------------------|
| Point lookup | O(log N partitions) | O(1) — hash → partition | O(log V) — V = vnodes on ring |
| Range query | Efficient (colocated) | Scatter-gather ALL partitions | Scatter-gather ALL partitions |
| Write (single key) | 1 partition | 1 partition | 1 partition |
| Secondary index query | Depends on index type | Scatter-gather (local) or 1 partition (global) | Same |
| Add node (rebalancing) | Move contiguous range | ~1/N data moves | ~1/N data moves (smooth) |
| Remove node | Merge range into neighbor | ~1/N data redistributes | ~1/N data redistributes |

| Metric | Typical Value | Notes |
|--------|--------------|-------|
| DynamoDB partition throughput | 3,000 RCU / 1,000 WCU per partition | Bursts up to 2x for 300 seconds |
| DynamoDB max item size | 400 KB | Partition key + sort key + attributes |
| Cassandra vnodes default | 256 per node | Some teams reduce to 16-64 for repair performance |
| Cassandra max partition size | ~100 MB recommended | Larger partitions cause read latency spikes and compaction issues |
| MongoDB chunk size | 64 MB default | Jumbo chunks > this can't be split |
| Elasticsearch shard size | 20-40 GB recommended | Larger shards slow recovery; too many small shards waste metadata |
| Kafka max partitions per broker | ~4,000 (recommended) | Each partition has overhead: leader election, replica management |
| ZooKeeper watch latency | <10 ms (same datacenter) | Partition map updates propagate quickly |

## Connections to Other Modules

- **[[../02_replication/replication|02. Replication]]**: Every partition is replicated for fault tolerance. Replication and partitioning are orthogonal — a system can partition without replicating, replicate without partitioning, or (most commonly) do both. In Cassandra, each partition's replicas are placed on different nodes in the ring. In Kafka, each partition has a leader and ISR (in-sync replicas).
- **[[../04_consensus/consensus|04. Consensus]]**: Partition assignment decisions must be consistent across the cluster. ZooKeeper uses ZAB (a Paxos variant), etcd uses Raft. Kafka's KRaft mode uses Raft for partition metadata consensus. When a partition leader fails, a consensus protocol elects a new leader.
- **[[../05_batch_processing/batch_processing|05. Batch Processing]]**: MapReduce partitions intermediate data by key for the reduce phase. Spark's `HashPartitioner` and `RangePartitioner` are the same concepts applied to batch computation.
- **[[../06_stream_processing/stream_processing|06. Stream Processing]]**: Kafka's partitioning directly determines stream processing parallelism. A Flink job with 12 Kafka partitions can have at most 12 parallel subtasks. Partition key choice determines co-partitioning — can two streams be joined without a shuffle?
- **[[../../03_databases/02_indexing/indexing|Module 03 — Indexing]]**: Secondary indexes across partitions create the scatter-gather problem. Document-partitioned (local) indexes require querying all partitions; term-partitioned (global) indexes require cross-partition writes. This is the distributed extension of the indexing trade-offs covered in Module 03.
- **[[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale.md|Building Blocks — Databases at Scale]]**: Sharding strategies (hash, range, compound key), read replicas, connection pooling — partitioning is the foundational concept for scaling databases.
- **[[../../../part_3_building_blocks/07_building_blocks/02_load_balancing.md|Building Blocks — Load Balancing]]**: Consistent hashing appears in both partitioning (DynamoDB, Cassandra) and load balancing (nginx, CDN edge routing). The same ring-based routing algorithm distributes requests across servers and distributes data across partitions.
- **[[../../../part_4_design_practice/08_high_level_design/04_twitter_timeline.md|Design Exercise — Twitter Timeline]]**: Fan-out across partitions is central to timeline delivery. When a user posts a tweet, the fan-out writes to followers' timeline partitions — the partitioning strategy determines write amplification and read latency.

## Deep-Dive Questions

### 1. "DynamoDB requires you to choose a partition key upfront. If you choose 'date' as the partition key for an IoT time-series table, what happens? How would you fix it?"

**A strong answer touches on:**
- All writes for "today" go to a single partition — creating a massive write hot spot. Yesterday's partition goes cold. You're effectively running on a single-node database despite paying for a distributed one.
- DynamoDB partitions have a throughput limit (~3,000 RCU / 1,000 WCU per partition). With all traffic on one partition, you'll hit `ProvisionedThroughputExceededException` even if total table capacity is sufficient.
- Adaptive capacity helps temporarily (borrows from cold partitions) but can't solve sustained skew.
- Fix 1: Use `device_id` as the partition key, `timestamp` as the sort key. Writes spread across devices; range queries work per-device (`WHERE device_id = X AND timestamp BETWEEN A AND B`).
- Fix 2: If you need cross-device time-range queries, use a compound key like `device_id#date_hour` as the partition key and `timestamp` as the sort key. This creates finer-grained partitions while preserving time-range queries within each device-hour.
- Fix 3: Write-sharding — append a random suffix to the date key (e.g., `2024-01-16_shard_42`), spreading writes across N shards. Reads must query all N shards and merge. This is a last resort because it complicates reads significantly.
- Connect to Kafka: The same problem occurs when using a timestamp-based partition key in Kafka — all events land on one partition, destroying parallelism.

### 2. "Cassandra uses virtual nodes (vnodes) — 256 tokens per physical node. What problem do vnodes solve? What new problems do they create? Why did some teams reduce vnodes to 16 or switch back to single tokens?"

**A strong answer touches on:**
- **Problem solved**: Without vnodes, each physical node owns one contiguous range on the token ring. With only 3-5 nodes, the ranges are very uneven (one node might own 40% of the ring by chance). Vnodes create 256 small ranges per node, giving much smoother distribution.
- **Rebalancing benefit**: When a node dies, its 256 token ranges are scattered across many surviving nodes. Each survivor absorbs a small additional load (1/256th per node), versus one node absorbing 100% of the dead node's range.
- **New problem — repair overhead**: Cassandra's anti-entropy repair must build Merkle trees for each token range independently. 256 vnodes × N nodes = thousands of repair tasks. Repair can take days on large clusters, consuming CPU and I/O bandwidth.
- **New problem — streaming complexity**: When a new node bootstraps, it must stream data from up to 256 different token ranges, potentially from 256 different source nodes. This saturates network bandwidth across the cluster.
- **New problem — range query performance**: A sequential scan across a key range may hit dozens of vnodes on different physical nodes, turning a sequential scan into random I/O across the network.
- **Why teams reduced to 16 vnodes**: The repair overhead of 256 vnodes was killing cluster stability. DataStax recommended reducing to 16 vnodes in newer versions. Some teams using `num_tokens: 1` with carefully calculated initial tokens achieve perfectly balanced distribution without any vnode overhead — but lose the automatic rebalancing benefit.
- Connect to DynamoDB: DynamoDB partitions serve a similar role to vnodes but are managed automatically by AWS, hiding this complexity from users.

### 3. "MongoDB's shard key is immutable after creation. You chose `{user_id: 1}` as the shard key for a social media app. A celebrity with 100M followers creates a hot shard. What are your options?"

**A strong answer touches on:**
- **The fundamental problem**: All of the celebrity's data (posts, followers, messages) lands on one shard because `user_id` is the shard key. MongoDB can't split a chunk that has a single shard key value — it becomes a "jumbo chunk."
- **Option 1 — Application-level sharding**: For hot users, the application can split data across multiple synthetic keys (e.g., `user_42_shard_0` through `user_42_shard_99`). The application manages the mapping. This is ugly but effective.
- **Option 2 — Hashed shard key**: If you had used `{user_id: "hashed"}`, the data would still all be on one shard (same hash), but the distribution across the full key space would be more even. This doesn't solve the celebrity problem specifically.
- **Option 3 — Compound shard key**: Migrate to a new collection with shard key `{user_id: 1, post_id: 1}`. Now the celebrity's posts are spread across multiple chunks (different post_ids). But this requires a full data migration and application changes.
- **Option 4 — Caching tier**: Put a cache (Redis, Memcached) in front of the hot shard. The celebrity's read traffic hits cache, not MongoDB. Doesn't solve write hot spots.
- **Option 5 — Separate collection**: Move celebrity data to a dedicated collection with a different shard key (e.g., `{post_id: "hashed"}`). Application routes based on whether the user is in the "celebrity" list.
- **The lesson**: Shard key choice is one of the most consequential decisions in MongoDB. The fact that it's immutable means you must anticipate access patterns at design time — not after production traffic reveals hot spots.
- Connect to DynamoDB: DynamoDB faces the same problem but can sometimes split hot partitions automatically via adaptive capacity. MongoDB has no automatic solution for single-key hot spots.

### 4. "Explain the difference between document-partitioned (local) and term-partitioned (global) secondary indexes. Why does Elasticsearch use local indexes while DynamoDB uses global secondary indexes?"

**A strong answer touches on:**
- **Local indexes (Elasticsearch)**: Each shard maintains a local inverted index covering only its own documents. A search query must scatter to ALL shards (fan-out), each shard returns its top results, and the coordinating node merges them. Write performance is excellent (index update is local). Read latency is bounded by the slowest shard (tail latency).
- **Global indexes (DynamoDB GSI)**: The index itself is partitioned independently from the base table. A query hits only the relevant index partition — no scatter-gather. But writes must update both the base table partition AND the index partition (potentially on a different node), requiring cross-partition coordination. DynamoDB handles this asynchronously — GSIs are eventually consistent.
- **Why Elasticsearch chose local**: Elasticsearch is designed for full-text search where queries typically touch EVERY shard anyway (a text search must check all shards because any shard might have relevant documents). Since scatter-gather is unavoidable for its primary use case, the simplicity and write performance of local indexes is the right trade-off.
- **Why DynamoDB chose global**: DynamoDB's primary use case is key-value lookups and queries on specific attributes. A query on a GSI should be fast and targeted (not scatter-gather). The cost of eventual consistency on the GSI is acceptable because DynamoDB workloads typically tolerate milliseconds of index lag.
- **The hybrid**: MongoDB uses local indexes (scatter-gather for queries) but is exploring partial global indexes for specific query patterns. CockroachDB uses global indexes with distributed transactions to keep them strongly consistent — at the cost of write latency.
- Connect to the index bloat discussion in [[../../03_databases/02_indexing/indexing|Module 03 — Indexing]]: Local index bloat is per-partition; global index bloat is a cross-cluster problem.

### 5. "Your Kafka topic has 12 partitions but one partition receives 60% of the traffic due to a hot key. How do you solve this without changing the partition count?"

**A strong answer touches on:**
- **Diagnose**: Use Kafka metrics (`kafka.server:type=BrokerTopicMetrics,name=MessagesInPerSec` per partition) to confirm the hot partition. Identify the hot key via producer-side logging or Kafka headers.
- **Option 1 — Key-level sub-partitioning**: For the hot key, append a random suffix (0-11) before producing. `user_42` becomes `user_42_shard_3`. This spreads the hot key's messages across all 12 partitions. Consumers must aggregate across sub-keys. **Trade-off**: Messages for `user_42` are no longer ordered within a single partition — if ordering matters, this breaks your guarantee.
- **Option 2 — Separate topic**: Route the hot key to a dedicated topic with higher partition count. Producer checks a "hot key list" and routes accordingly. Consumers subscribe to both topics. More operational complexity but preserves ordering on the original topic.
- **Option 3 — Pre-aggregation**: If the hot key generates many similar events (e.g., click events), aggregate them in the producer (count clicks per second) and produce a single summary message. Reduces message volume by 100-1000x.
- **Option 4 — Custom partitioner**: Implement a custom `Partitioner` in the Kafka producer that spreads hot keys across multiple partitions while routing normal keys normally. The partitioner maintains a hot-key list (loaded from a config service).
- **Why not just add partitions?** Adding partitions to an existing topic changes the hash-to-partition mapping. Keys that were consistently routed to partition 7 may now route to partition 3. This breaks exactly-once semantics for any consumer relying on key-based ordering. For compacted topics, adding partitions can cause data loss (the "add partitions" operation doesn't move existing data).
- Connect to [[../06_stream_processing/stream_processing|Stream Processing]]: Hot partitions in Kafka directly cause consumer lag in stream processing (Flink, Kafka Streams). A hot partition means one parallel subtask processes 60% of the data while 11 subtasks process 40% — the job's throughput is bottlenecked by the hot subtask.

### 6. "Compare consistent hashing with random placement for distributing data across a cluster of 100 nodes. When would you prefer each approach?"

**A strong answer touches on:**
- **Consistent hashing**: Deterministic — `hash(key) → position on ring → assigned node`. The client can compute which node owns a key without contacting any coordinator. Adding/removing a node moves only ~1/N of keys. Used by: DynamoDB, Cassandra, Memcached, CDN edge routing.
- **Random placement**: Each key is placed on a randomly chosen node (or on the node with the most available space). A separate metadata service tracks key-to-node mapping. Used by: HDFS (NameNode tracks block locations), Ceph (CRUSH map — not quite random but not consistent hashing either).
- **When consistent hashing wins**: High key cardinality (billions of keys), frequent node additions/removals (auto-scaling), client-side routing desirable (no metadata service bottleneck). Example: DynamoDB with millions of customers and constantly scaling partitions.
- **When random placement wins**: Variable-size objects (consistent hashing doesn't account for object size — a node might own fewer keys but larger objects), when a metadata service is acceptable (HDFS's NameNode), when you need placement constraints (rack awareness, geographic placement).
- **The virtual node refinement**: Basic consistent hashing creates uneven load on small clusters. Virtual nodes (multiple ring positions per physical node) smooth this out. But vnodes increase metadata size and complicate repair operations (Cassandra's experience).
- **The CRUSH algorithm (Ceph)**: A middle ground — uses a deterministic pseudo-random function that considers the cluster topology (racks, rows, datacenters). Not a hash ring, but still deterministic (no metadata lookup). Better for heterogeneous hardware and placement constraints.
- Connect to [[../../../part_3_building_blocks/07_building_blocks/02_load_balancing.md|Building Blocks — Load Balancing]]: Consistent hashing is used for both data partitioning AND load balancer session affinity — same algorithm, different application.

### 7. "You're designing a multi-tenant SaaS platform with 10,000 tenants. The largest tenant has 1,000x more data than the median tenant. How do you partition the data?"

**A strong answer touches on:**
- **Partition by tenant_id**: Simple and provides strong tenant isolation. But the whale tenant (1,000x median) creates a massive hot partition. Small tenants waste partition resources.
- **Single-tenant sharding for whales**: Dedicate an entire shard (or multiple shards) to the largest tenants. Small tenants share shards (multi-tenant sharding). This is what Salesforce, Slack, and most SaaS databases do.
- **Partition by tenant_id + entity_id**: Compound key where the whale tenant's data is spread across many partitions (different entity_ids). Small tenants fit entirely on one partition.
- **DynamoDB approach**: Use `tenant_id` as partition key. DynamoDB automatically splits hot partitions via adaptive capacity. But each partition has a throughput ceiling — the whale tenant might need hundreds of partitions.
- **The noisy neighbor problem**: Even with good partitioning, a whale tenant's workload can affect co-located small tenants. Solutions: per-tenant rate limiting, workload isolation (dedicated compute for whales), separate physical clusters for the top 10 tenants.
- **Rebalancing challenge**: When a medium tenant grows into a whale, you need to split their data across more partitions. This is operationally complex with MongoDB (immutable shard key) and relatively easy with DynamoDB (automatic splitting) or CockroachDB (automatic range splitting).

## Textbook References

| Topic | DDIA | Database Internals | Other |
|-------|------|-------------------|-------|
| Partitioning strategies (range, hash) | Ch. 6: Partitioning | Ch. 13: Distributed Transactions | — |
| Consistent hashing | Ch. 6 (brief) | — | Karger et al., "Consistent Hashing and Random Trees" (1997) |
| Distributed hash tables | — | — | Stoica et al., "Chord: A Scalable Peer-to-peer Lookup Service" (2001) |
| Secondary indexes on partitions | Ch. 6 (local vs global) | — | — |
| Rebalancing strategies | Ch. 6 (rebalancing) | — | — |
| Request routing | Ch. 6 (request routing) | — | — |
| DynamoDB partitioning | — | — | DeCandia et al., "Dynamo: Amazon's Highly Available Key-Value Store" (2007) |
| Cassandra ring architecture | — | — | Lakshman & Malik, "Cassandra — A Decentralized Structured Storage System" (2010) |

### Primary Reading
- **DDIA Chapter 6: Partitioning** — The essential reference. Covers all partitioning strategies, secondary indexes, rebalancing, and request routing. Read this first.

### Papers
- **"Dynamo: Amazon's Highly Available Key-Value Store"** (DeCandia et al., 2007) — Introduced consistent hashing with virtual nodes for production distributed storage. The intellectual ancestor of DynamoDB, Cassandra, and Riak.
- **"Chord: A Scalable Peer-to-peer Lookup Service for Internet Applications"** (Stoica et al., 2001) — The foundational paper on distributed hash tables. Describes O(log N) lookup in a consistent hashing ring with finger tables.
- **"Consistent Hashing and Random Trees"** (Karger et al., 1997) — The original consistent hashing paper. Proves the theoretical bounds on key movement during rebalancing.

### Recommended Blog Posts
- **"Amazon DynamoDB: A Scalable, Predictably Performant, and Fully Managed NoSQL Database Service"** — Vig et al. (2022, USENIX ATC). How DynamoDB evolved from the original Dynamo paper: adaptive capacity, automatic partition splitting, global tables. The definitive reference on production-grade partitioning.
- **"Scaling Slack's Job Queue"** — Slack Engineering. How Slack re-partitioned their job queue to handle hot partitions from large enterprise customers ("whale tenants"). Practical example of the hot partition problem at scale.
- **"How Discord Stores Trillions of Messages"** — Discord Engineering. How Discord partitions messages by channel and time bucket, handles hot channels (large servers), and uses Cassandra partitioning with ScyllaDB migration.
- **"Under the Hood: Kafka's Partition Assignment Strategies"** — Confluent blog. Kafka's consumer group partition assignment (range, round-robin, sticky, cooperative sticky) — partitioning applied to consumer workload distribution.

## Exercises

### 1. Partitioning Simulator (`exercises/partitioning_sim.py`)

Build a partitioning simulator that implements:
- **Hash partitioning**: Distribute keys across N partitions using a hash function. Measure distribution evenness.
- **Range partitioning**: Distribute keys by key ranges. Show how temporal keys create hot spots.
- **Consistent hashing with virtual nodes**: Implement the hash ring with configurable vnodes per node. Simulate adding/removing nodes and measure how many keys move.
- **Rebalancing simulation**: Start with 3 nodes, add a 4th, then remove one. Track the percentage of keys that move under each strategy (hash mod N vs consistent hashing vs fixed partitions).

Then simulate a hot key scenario: one key receives 100x the traffic of others. Measure the load imbalance across partitions for each strategy. Implement the random suffix (salting) mitigation and measure improvement.

**System design connection**: This is what DynamoDB's partition manager does internally — it monitors partition throughput, detects hot spots, and splits partitions automatically. When you're designing a system that uses DynamoDB or Cassandra in a design interview, you're reasoning about exactly these partition distribution and hot-key trade-offs. Understanding them from implementation helps you articulate why `date` is a terrible DynamoDB partition key and why consistent hashing with vnodes is better than `hash mod N`.
