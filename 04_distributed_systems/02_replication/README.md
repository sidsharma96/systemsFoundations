# Replication

Replication maintains copies of data on multiple machines. It improves availability, fault tolerance, and read performance, but introduces consistency challenges.

## Learning Objectives

After completing this section, you will be able to:

1. Compare single-leader, multi-leader, and leaderless replication
2. Understand consistency models and their guarantees
3. Explain replication lag and its effects
4. Design appropriate replication strategies for different requirements

## Key Concepts

### Why Replicate?

1. **Fault tolerance**: Data survives machine failures
2. **Availability**: System works even if some nodes are down
3. **Latency**: Serve reads from geographically closer replicas
4. **Throughput**: Distribute read load across replicas

### Replication Approaches

```
Single-Leader:
    Client
       |
       v
    [Leader] ----replicate----> [Follower]
       |                            |
    writes                       reads
       |                            |
       v                            v
    [storage]                  [storage]


Multi-Leader:
    Clients          Clients
       |                |
       v                v
    [Leader A] <---> [Leader B]
       |     conflict    |
       v   resolution    v
    [storage]        [storage]


Leaderless:
    Client
       |
       +--write--> [Node A]
       +--write--> [Node B]
       +--write--> [Node C]
       |
       +--read--> [Node A]
       +--read--> [Node B]  -> return if quorum agrees
```

### Single-Leader Replication

**Process**:
1. All writes go to leader
2. Leader writes to local log
3. Leader sends log to followers
4. Followers apply log

**Synchronous vs Asynchronous**:
- **Synchronous**: Leader waits for follower(s) to confirm
  - Pro: Strong consistency
  - Con: Higher latency, availability depends on follower
- **Asynchronous**: Leader doesn't wait
  - Pro: Lower latency, leader always available
  - Con: Data loss if leader fails

**Common configuration**: One synchronous follower (semi-sync)

### Replication Lag

With async replication, followers may be behind:

```
Time 0: Leader writes x = 1
Time 1: Follower still has x = 0  (lag!)
Time 2: Client reads from follower, sees stale data
Time 3: Follower catches up, x = 1
```

### Read Consistency Problems

**Read-your-writes**: User should see their own changes
```
User writes comment (goes to leader)
User reads comments (goes to stale follower)
User doesn't see their own comment!

Solution: Route user's reads to leader (for recently written data)
```

**Monotonic reads**: Reading shouldn't go backward in time
```
Read 1 from follower A: sees x = 2
Read 2 from follower B (more stale): sees x = 1

Solution: Stick reads to one replica
```

**Consistent prefix reads**: Causal order preserved
```
Q: "What's the score?"
A: "2-0"

If A is replicated before Q, observer sees:
"2-0" ... "What's the score?"

Solution: Write causally related data to same partition
```

### Multi-Leader Replication

Multiple nodes can accept writes.

**Use cases**:
- Multi-datacenter operation
- Offline-capable apps
- Collaborative editing

**Conflict handling**:
```
User A: Update title = "Draft"
User B: Update title = "Final"

Strategies:
1. Last-write-wins (LWW): Timestamp-based, loses data
2. Merge: Combine both ("Draft + Final")
3. Keep both: Let application/user resolve
4. CRDTs: Conflict-free by design
```

### Leaderless Replication

Any replica can accept writes. Used by Dynamo, Cassandra, Riak.

**Quorum reads and writes**:
```
n = total replicas
w = write quorum (must acknowledge)
r = read quorum (must query)

Guarantee: If w + r > n, read will see latest write

Example: n=3, w=2, r=2
- Write to 2 of 3 replicas
- Read from 2 of 3 replicas
- At least 1 replica has latest value
```

**Sloppy quorum**: During partition, write to any available nodes
- Improves availability
- Reduces consistency (hinted handoff needed later)

### Consistency Models

| Model | Guarantee | Example |
|-------|-----------|---------|
| Linearizability | Behaves like single copy | Replicated lock |
| Sequential | All operations in some total order | Social media feed |
| Causal | Causally related ops in order | Comment threads |
| Eventual | All replicas eventually converge | DNS, CDN |

### Linearizability

Strongest consistency: operations appear instantaneous.

```
If operation A completes before B starts:
  A's effect is visible to B

Requires:
- Real-time ordering
- Single "point" where op takes effect
```

**Use cases**: Leader election, distributed locks, uniqueness constraints

**Cost**: Higher latency, lower availability (can't tolerate partitions)

### Eventual Consistency

Weakest useful guarantee: given no new writes, all replicas converge.

```
Writes propagate asynchronously
During propagation: different replicas may disagree
After propagation: all replicas have same value
```

**Use cases**: DNS, CDN caching, social media (likes, views)

## References

- DDIA: Chapter 5 (Replication)
- "Dynamo: Amazon's Highly Available Key-value Store"
- "Chain Replication for Supporting High Throughput and Availability"

## Exercises

1. **[replication_scenarios.md](./exercises/replication_scenarios.md)**: Analyze replication tradeoffs

## Key Insights

1. **No free lunch**: Strong consistency costs availability and latency
2. **Async replication loses data**: Leader failure can lose committed writes
3. **Quorums are flexible**: Trade latency for consistency by adjusting w and r
4. **Conflicts are fundamental**: Multi-leader and leaderless must handle them
5. **Read consistency matters**: Users have expectations about their writes
