# Partitioning (Sharding)

Partitioning (also called sharding) is the technique of splitting a large dataset across multiple nodes, where each node stores a subset of the data. This enables horizontal scaling of both storage and throughput.

## Learning Objectives

After completing this section, you will understand:

1. Why partitioning is necessary for scaling
2. Key-based partitioning strategies (range vs hash)
3. How to handle secondary indexes in partitioned systems
4. Rebalancing strategies and their tradeoffs
5. Request routing approaches

## Core Concepts

### Why Partition?

```
Single Node:
+-----------------+
|   All Data      |  <- Limited by one machine's capacity
+-----------------+

Partitioned (3 nodes):
+-------+  +-------+  +-------+
| A-H   |  | I-P   |  | Q-Z   |
+-------+  +-------+  +-------+
   ^          ^          ^
   |          |          |
   +----------+----------+
       Parallel access, 3x capacity
```

**Goals of partitioning:**
- Scale beyond single machine storage limits
- Increase throughput (parallel reads/writes)
- Improve availability (partitions can be replicated)

### The Partitioning Problem

**Hot spots**: When partitioning is skewed, one partition gets disproportionate load.

```
Bad: All celebrity posts go to partition 3
+-------+  +-------+  +------------+
| 10%   |  | 10%   |  |    80%     |  <- Hot spot!
+-------+  +-------+  +------------+
```

## Partitioning Strategies

### 1. Key Range Partitioning

Assign continuous ranges of keys to each partition.

```
Partition 1: A-H     (e.g., "Alice", "Bob", "Grace")
Partition 2: I-P     (e.g., "Ivan", "Kate", "Paul")
Partition 3: Q-Z     (e.g., "Quinn", "Sam", "Zoe")
```

**Advantages:**
- Efficient range queries (all keys in range are together)
- Simple to understand and implement

**Disadvantages:**
- Risk of hot spots if keys have temporal patterns
- Example: Timestamp keys put all recent writes on one partition

**Hot Spot Mitigation:**
```
Instead of: 2024-01-15T10:30:00
Use:        sensor-42_2024-01-15T10:30:00

Now writes spread across sensors, range queries still work per-sensor
```

### 2. Hash Partitioning

Hash the key and assign hash ranges to partitions.

```
hash(key) mod N  <- Don't do this! Rebalancing moves all data.

Better: Assign hash ranges
Partition 1: hash 0x0000 - 0x5555
Partition 2: hash 0x5556 - 0xAAAA
Partition 3: hash 0xAAAB - 0xFFFF
```

**Advantages:**
- Evenly distributes data (avoids hot spots from key patterns)
- Good for point lookups

**Disadvantages:**
- Loses ability to do efficient range queries
- Adjacent keys scattered across partitions

### 3. Compound Keys (Cassandra Approach)

Use first part of key for partition, rest for sorting within partition.

```sql
PRIMARY KEY ((user_id), timestamp)
             ^^^^^^^     ^^^^^^^^^
             partition   clustering
             key         column

-- All posts by user on same partition, sorted by time
SELECT * FROM posts
WHERE user_id = 123
AND timestamp > '2024-01-01'  -- Efficient!
```

## Secondary Indexes

Secondary indexes don't map neatly to partitions. Two approaches:

### Document-Partitioned (Local) Index

Each partition maintains its own secondary index covering only its documents.

```
Partition 0:                    Partition 1:
+-------------------+           +-------------------+
| Documents 0-499   |           | Documents 500-999 |
| color:red -> [1,3]|           | color:red -> [523]|
| color:blue -> [7] |           | color:blue -> [601]|
+-------------------+           +-------------------+

Query "color:red" -> Must query ALL partitions (scatter/gather)
```

**Used by:** MongoDB, Cassandra, Elasticsearch, VoltDB

### Term-Partitioned (Global) Index

Index itself is partitioned, covering all documents.

```
Partition 0 (colors a-r):       Partition 1 (colors s-z):
+-------------------+           +-------------------+
| color:red -> [1,3,523] |      | color:white -> [45]|
| color:blue -> [7,601]  |      | color:yellow -> [99]|
+-------------------+           +-------------------+

Query "color:red" -> Only query partition 0!
But writes may touch multiple partitions.
```

## Rebalancing Strategies

When adding/removing nodes, data must be rebalanced.

### Fixed Number of Partitions

Create many more partitions than nodes. Move entire partitions between nodes.

```
Initial (2 nodes, 8 partitions):
Node 1: [P0, P1, P2, P3]
Node 2: [P4, P5, P6, P7]

Add Node 3:
Node 1: [P0, P1, P2]
Node 2: [P4, P5, P6]
Node 3: [P3, P7]      <- Steal partitions from existing nodes
```

**Used by:** Riak, Elasticsearch, Couchbase

### Dynamic Partitioning

Split partitions when they grow too large, merge when too small.

```
Initial:
[--------- P0 ---------]  (large partition)

After split:
[--- P0 ---][--- P1 ---]  (two smaller partitions)
```

**Used by:** HBase, RethinkDB

### Proportional to Nodes

Fixed number of partitions per node. Adding nodes splits existing partitions.

**Used by:** Cassandra

## Request Routing

How does a client know which node has the data?

### Approaches

```
1. Client contacts any node, node forwards if needed:
   Client -> Node 2 -> Node 3 (has data)

2. Routing tier (partition-aware proxy):
   Client -> Proxy -> Node 3 (has data)

3. Client knows partition assignment:
   Client -> Node 3 (has data)
```

### Coordination Services

Many systems use ZooKeeper to track partition assignments:

```
+-------------+
| ZooKeeper   |  <- Maintains authoritative partition map
+------+------+
       |
       | Subscribe to changes
       v
+------+------+------+
| Node | Node | Node |
+------+------+------+
```

## Handling Hot Keys

Even with hash partitioning, some keys can be extremely hot (celebrity users).

### Solutions

1. **Split hot keys**: Append random suffix (0-99) to hot keys
   ```
   celebrity_123 -> celebrity_123_42 (100 variants)

   Reads must aggregate from all 100 keys
   Writes spread across 100 partitions
   ```

2. **Application-level routing**: Handle hot keys specially

3. **In-memory caching**: Cache hot data in front of partitioned storage

## Real-World Systems

| System | Partitioning | Secondary Index | Rebalancing |
|--------|--------------|-----------------|-------------|
| Cassandra | Hash (compound keys) | Local | Proportional to nodes |
| MongoDB | Range or Hash | Local | Dynamic |
| Elasticsearch | Hash | Local | Fixed partitions |
| DynamoDB | Hash | Global | Automatic |
| HBase | Range | N/A | Dynamic |

## References

### Primary Reading
- **DDIA Chapter 6**: Partitioning
- **Database Internals Chapter 13**: Distributed Transactions

### Papers
- "Consistent Hashing and Random Trees" - Karger et al. (1997)
- "Chord: A Scalable Peer-to-peer Lookup Service" - Stoica et al. (2001)
- "Dynamo: Amazon's Highly Available Key-value Store" (2007)

## Exercises

1. **[partitioning_strategies.md](./exercises/partitioning_strategies.md)**: Analyze partitioning decisions
2. **[rebalancing_analysis.md](./exercises/rebalancing_analysis.md)**: Work through rebalancing scenarios
