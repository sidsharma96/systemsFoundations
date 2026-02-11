# Time and Order in Distributed Systems

Time and ordering are fundamental challenges in distributed systems. Without a shared clock, how do we determine what happened before what?

## Learning Objectives

After completing this section, you will be able to:

1. Explain why physical clocks are insufficient for ordering
2. Implement and use Lamport timestamps
3. Implement and use vector clocks
4. Understand causality and happens-before relationship
5. Apply logical clocks to real problems

## Key Concepts

### The Problem with Physical Clocks

**Clock Skew**: Different machines have different times
**Clock Drift**: Clocks run at slightly different rates
**NTP**: Can synchronize to ~milliseconds, but not perfect

```
Machine A thinks: 10:00:00.000
Machine B thinks: 10:00:00.050  (50ms ahead)

Event on A at 10:00:00.010
Event on B at 10:00:00.020 (really 09:59:59.970)

Physical time says: A before B
Real order: B before A!
```

### Happens-Before Relation

Lamport's happens-before (→) captures causality:

1. **Same process**: If a comes before b in process P, then a → b
2. **Message passing**: If a is send of message m and b is receive of m, then a → b
3. **Transitivity**: If a → b and b → c, then a → c

**Concurrent events**: a ∥ b means neither a → b nor b → a

### Lamport Timestamps

Single integer counter per process.

**Rules**:
1. Before each event, increment local counter
2. When sending, include timestamp in message
3. When receiving, set counter = max(local, received) + 1

```
Process A:    Process B:    Process C:
    1             1
    2------------>2
                  3
    3<-----------------------4
    4
                  4----------->5
```

**Property**: If a → b, then L(a) < L(b)
**Limitation**: L(a) < L(b) does NOT imply a → b

### Vector Clocks

Array of counters, one per process. Captures causality precisely.

```
N processes: each maintains vector V[0..N-1]

Rules:
1. Before each event at process i: V[i]++
2. When sending: include entire vector
3. When receiving at process i:
   V[j] = max(V[j], received[j]) for all j
   V[i]++
```

**Example**:
```
Process A:          Process B:          Process C:
  [1,0,0]             [0,1,0]             [0,0,1]
  [2,0,0]----msg---->
                      [2,2,0]
                      [2,3,0]----msg---->
                                          [2,3,2]
  [3,0,0]<---msg-----
  [4,3,0]
```

**Comparing vectors**:
- V1 < V2 iff V1[i] <= V2[i] for all i, AND V1 != V2
- V1 ∥ V2 iff neither V1 < V2 nor V2 < V1

### Causality Detection

```
Event a at process P with vector Va
Event b at process Q with vector Vb

a → b  iff  Va < Vb
b → a  iff  Vb < Va
a ∥ b  iff  neither (concurrent)
```

**Use cases**:
- Conflict detection in distributed databases
- Causal delivery of messages
- Debugging distributed systems

### Version Vectors (Variant)

Used in distributed storage (Dynamo, Riak).

```
{A: 2, B: 1} -- written by A twice, B once

Conflict detection:
{A: 2, B: 1} vs {A: 1, B: 2}
Neither dominates -> conflict! (concurrent writes)
```

### Hybrid Logical Clocks (HLC)

Combines physical time with logical clocks.

```
HLC = (physical_time, logical_counter)

Benefits:
- Always close to physical time
- Maintains causality like vector clocks
- Single value (not vector)
- Works with NTP-synchronized clocks
```

### Total Order from Partial Order

Lamport timestamps give partial order. For total order, use tie-breaker.

```
Total order: (Lamport timestamp, Process ID)

Event a: (5, A)
Event b: (5, B)

Total order: a < b (because A < B in process ordering)
```

This is used in:
- Distributed databases for ordering operations
- Consistent snapshots
- Distributed transactions

## Practical Applications

### Causal Consistency
```
User A posts: "I got the job!"
User B comments: "Congratulations!"

Without causality: User C might see comment before post
With causal delivery: Post always shown before comment
```

### Conflict-Free Replicated Data Types (CRDTs)
```
G-Counter using version vectors:
  Node A: {A: 5, B: 3}  (A incremented 5 times, observed B's 3)
  Node B: {A: 4, B: 7}  (B incremented 7 times, observed A's 4)

Merge: {A: 5, B: 7}  (take max of each)
Total count: 12
```

### Distributed Snapshots
```
Chandy-Lamport algorithm:
1. Initiator records state, sends marker on all channels
2. On receiving first marker: record state, send markers
3. Record messages on each channel until marker received on that channel
```

## References

- DDIA: Chapter 8 (Trouble with Distributed Systems)
- "Time, Clocks, and the Ordering of Events" - Lamport
- "Timestamps in Message-Passing Systems" - Fidge

## Exercises

1. **[vector_clocks.md](./exercises/vector_clocks.md)**: Vector clock tracing
2. **[vector_clock.py](./exercises/vector_clock.py)**: Implement vector clocks

## Key Insights

1. **Physical time is unreliable**: Don't depend on it for ordering
2. **Lamport captures one direction**: a→b implies L(a)<L(b), not reverse
3. **Vector clocks capture causality**: But grow with number of participants
4. **Concurrent doesn't mean simultaneous**: It means "can't determine order"
5. **HLC is practical**: Good enough for most systems
