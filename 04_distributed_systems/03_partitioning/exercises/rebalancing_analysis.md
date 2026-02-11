# Exercise: Rebalancing Analysis

## Background

Rebalancing is the process of moving data between nodes when:
- A node is added to handle increased load
- A node is removed or fails
- Data becomes unevenly distributed

This exercise explores different rebalancing strategies and their implications.

---

## Exercise 1: Hash Mod N (Anti-Pattern)

Consider a system that partitions by `hash(key) % num_nodes`.

Initial state: 3 nodes
```
hash(key) % 3:
  "user_1" -> hash=100 -> 100%3 = 1 -> Node 1
  "user_2" -> hash=205 -> 205%3 = 1 -> Node 1
  "user_3" -> hash=333 -> 333%3 = 0 -> Node 0
  "user_4" -> hash=444 -> 444%3 = 0 -> Node 0
  "user_5" -> hash=512 -> 512%3 = 2 -> Node 2
```

**Task 1:** A 4th node is added. Calculate new assignments:
```
hash(key) % 4:
  "user_1" -> hash=100 -> 100%4 = ?
  "user_2" -> hash=205 -> 205%4 = ?
  "user_3" -> hash=333 -> 333%4 = ?
  "user_4" -> hash=444 -> 444%4 = ?
  "user_5" -> hash=512 -> 512%4 = ?
```

**Questions:**
1. How many keys moved to different nodes?
2. What percentage of data moved?
3. Why is this approach problematic at scale?

---

## Exercise 2: Fixed Partition Count

System: 4 nodes, 16 partitions (fixed)

Initial assignment:
```
Node 0: P0, P1, P2, P3      (25% of data)
Node 1: P4, P5, P6, P7      (25% of data)
Node 2: P8, P9, P10, P11    (25% of data)
Node 3: P12, P13, P14, P15  (25% of data)
```

**Scenario A:** Add Node 4

**Task:** Design a rebalancing that:
- Moves minimum data
- Results in roughly equal distribution
- Doesn't require all nodes to participate

Show the new partition assignment.

**Scenario B:** Node 2 fails permanently

**Task:** Redistribute Node 2's partitions across remaining nodes.

**Questions:**
1. How much data moves in each scenario?
2. What's the maximum number of nodes this system can scale to?
3. What happens if partitions become too small or too large?

---

## Exercise 3: Dynamic Partitioning

System uses dynamic partitioning with:
- Split threshold: 10 GB per partition
- Merge threshold: 1 GB per partition

Initial state: 1 partition, 5 GB

**Timeline:**
```
T0: 5 GB  -> 1 partition
T1: 8 GB  -> ?
T2: 12 GB -> ?
T3: 25 GB -> ?
T4: 20 GB (data deleted) -> ?
T5: 8 GB  -> ?
```

**Task:** Trace the number of partitions at each time point.

**Questions:**
1. What triggers a split?
2. What triggers a merge?
3. What's the advantage over fixed partitioning?

---

## Exercise 4: Consistent Hashing Ring

Design a consistent hashing ring for 4 nodes with 3 virtual nodes each.

**Setup:**
- Hash space: 0 to 1000
- Virtual nodes assigned randomly:
  ```
  Node A: positions 100, 400, 800
  Node B: positions 200, 500, 900
  Node C: positions 50, 350, 750
  Node D: positions 150, 600, 950
  ```

**Task 1:** For each key hash, determine which node owns it:
- hash = 75
- hash = 250
- hash = 420
- hash = 700
- hash = 960

**Task 2:** Node B fails. Which keys need to be remapped?

**Task 3:** Node E joins at positions 300, 550, 850. Which keys move?

---

## Exercise 5: Rebalancing During Operation

You're rebalancing a live system. During rebalancing, both reads and writes continue.

**Scenario:**
- Partition P5 moving from Node 2 to Node 3
- Rebalancing takes 10 minutes
- During this time, P5 receives writes

**Questions:**
1. Where should reads for P5 go during rebalancing?
2. Where should writes for P5 go?
3. How do you ensure consistency?
4. What happens if Node 2 fails mid-rebalancing?

**Design a protocol for:**
```
1. Initiating the move
2. Copying data
3. Handling concurrent writes
4. Completing the switchover
5. Cleanup
```

---

## Exercise 6: Partition Size Planning

You're designing a new system with these requirements:
- Expected data: 1 TB now, 100 TB in 3 years
- Cluster: 10 nodes now, up to 100 nodes
- Partition size sweet spot: 1-10 GB

**Questions:**
1. How many partitions should you create?
2. What's the partition size at each milestone?
   - Year 0 (1 TB, 10 nodes)
   - Year 1 (10 TB, 30 nodes)
   - Year 3 (100 TB, 100 nodes)
3. Can you use the same partition count throughout?

---

## Exercise 7: Comparing Strategies

Fill in this comparison table:

| Aspect | Hash Mod N | Fixed Partitions | Dynamic | Consistent Hash |
|--------|------------|------------------|---------|-----------------|
| Data moved on add node | ? | ? | ? | ? |
| Data moved on remove node | ? | ? | ? | ? |
| Supports range queries | ? | ? | ? | ? |
| Handles hot spots | ? | ? | ? | ? |
| Complexity | ? | ? | ? | ? |

---

## Solutions

### Exercise 1 Solution

```
hash(key) % 4:
  "user_1" -> 100%4 = 0 -> Node 0 (moved from Node 1)
  "user_2" -> 205%4 = 1 -> Node 1 (stayed)
  "user_3" -> 333%4 = 1 -> Node 1 (moved from Node 0)
  "user_4" -> 444%4 = 0 -> Node 0 (stayed)
  "user_5" -> 512%4 = 0 -> Node 0 (moved from Node 2)

3 out of 5 keys moved = 60%

At scale: ~75% of data moves when going from N to N+1 nodes.
This is why hash mod N is considered an anti-pattern.
```

### Exercise 2A Solution

```
Add Node 4, steal one partition from each existing node:

Node 0: P0, P1, P2          (3 partitions)
Node 1: P4, P5, P6          (3 partitions)
Node 2: P8, P9, P10         (3 partitions)
Node 3: P12, P13, P14       (3 partitions)
Node 4: P3, P7, P11, P15    (4 partitions)

Data moved: 4 partitions = 25% of data
Only 4 partition moves needed, regardless of data size.
```
