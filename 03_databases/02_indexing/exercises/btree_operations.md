# Exercise: B-Tree Operations (from Database Internals)

## B-Tree Structure Review

```
B-Tree of order M:
- Each node has at most M children
- Each node (except root) has at least ⌈M/2⌉ children
- Root has at least 2 children (if not a leaf)
- All leaves at same depth
- Keys separate children

Internal Node:
+------+------+------+------+
| ptr0 | k1   | ptr1 | k2   | ptr2 |
+------+------+------+------+

Leaf Node (B+Tree):
+----+----+----+----+---+
| k1 | k2 | k3 | k4 |-->| next leaf
+----+----+----+----+---+
| v1 | v2 | v3 | v4 |
```

---

## Exercise 1: B-Tree Search

### Given B-Tree (M=4)
```
                    [30|60]
                   /   |   \
            [10|20] [40|50] [70|80|90]
            /|\     /|\       /| \ \
          [leaf   [leaf     [leaf nodes]
           nodes]  nodes]
```

### Task
Trace the search path for:
1. Key = 45
2. Key = 25
3. Key = 85
4. Key = 100 (not present)

For each, list:
- Nodes visited
- Comparisons made
- Result

---

## Exercise 2: B-Tree Insertion

### Initial Tree (M=4, max 3 keys per node)
```
          [30]
         /    \
    [10|20] [40|50]
```

### Task
Insert keys in order: 25, 35, 45, 15, 5, 60, 70, 80

After each insertion, draw the tree and note any splits.

### Questions
1. When does the root split?
2. How many disk writes per insertion (worst case)?
3. How does the tree height change?

---

## Exercise 3: B-Tree Deletion

### Initial Tree (M=4)
```
                [40]
              /      \
        [20|30]    [50|60|70]
        / | \       /  |  \  \
      [leaves with appropriate values]
```

### Task
Delete keys in order: 60, 70, 40, 30

For each deletion:
1. Is redistribution possible?
2. Is merge needed?
3. Draw resulting tree

### Key Rules
- If node underflows (< ⌈M/2⌉ children):
  1. Try redistribute from sibling
  2. If not possible, merge with sibling
  3. May cascade to parent

---

## Exercise 4: B+Tree vs B-Tree

### Comparison Task
Given 1 million records, each 100 bytes:
- Page size: 4KB
- Key size: 8 bytes
- Pointer size: 8 bytes

Calculate for B-Tree:
1. Maximum keys per leaf node
2. Maximum keys per internal node
3. Tree height (worst case)
4. Disk reads for point query

Calculate for B+Tree (same parameters):
1. Keys per leaf
2. Keys per internal
3. Tree height
4. Disk reads for range query of 1000 records

---

## Exercise 5: Page Splits

### Scenario
Leaf page is full with keys: [10, 20, 30, 40]
Insert key: 25

### Task
Show two splitting strategies:

**Strategy 1: Split at middle**
```
Before: [10, 20, 30, 40]
Insert 25
After: [10, 20, 25] | [30, 40]
       Parent gets separator key: 30
```

**Strategy 2: Split at insertion point**
```
Before: [10, 20, 30, 40]
Insert 25
After: [10, 20] | [25, 30, 40]
       Parent gets separator key: 25
```

### Questions
1. Which is better for sequential inserts?
2. Which is better for random inserts?
3. What does bulk loading use?

---

## Exercise 6: Sibling Pointers

### Task
Draw a B+Tree with sibling pointers at the leaf level.

```
Root: [30|60]

Level 1: [10|20] <--> [40|50] <--> [70|80]
              ^           ^           ^
              |           |           |
            prev/next pointers
```

### Questions
1. How do sibling pointers help range queries?
2. What's the cost of maintaining sibling pointers during splits?
3. Do internal nodes need sibling pointers? Why or why not?

---

## Exercise 7: Concurrent B-Tree Operations

### Scenario
Two threads operating on same B-Tree:
- T1: Search for key 50
- T2: Insert key 45 (causes split)

### Latch Crabbing Protocol
```
Read path:
1. Acquire S latch on root
2. Acquire S latch on child
3. Release parent latch
4. Repeat to leaf

Write path:
1. Acquire X latch on root
2. Acquire X latch on child
3. If child is "safe" (won't split/merge), release all ancestor latches
4. Repeat to leaf
```

### Task
Trace the latches acquired by T1 and T2.

### Questions
1. Can T1 and T2 proceed concurrently? When?
2. What makes a node "safe"?
3. What's the problem with always holding latches to root?

---

## Exercise 8: Write Amplification

### Scenario
Updating one key-value pair in a B+Tree.

### Calculate
Given:
- Page size: 16KB
- Key-value size: 100 bytes
- Tree height: 4

Worst case bytes written:
```
1. Leaf page: ?
2. Internal pages (if splits): ?
3. Write-ahead log: ?
Total write amplification: ?
```

### Compare with LSM-Tree
```
LSM write path:
1. MemTable: in-memory
2. WAL: 100 bytes
3. SSTable flush: eventually
4. Compaction: multiple times

Total amplification: ~10-30x
```

---

## Exercise 9: Buffer Pool Integration

### Scenario
B-Tree with buffer pool of 100 pages.
Tree has 1000 pages total.

### Task
Design buffer pool integration:

```
B-Tree Operation (e.g., search):
1. Request page from buffer pool
2. Buffer pool checks if page in memory
3. If not, evict a page (if needed) and read from disk
4. Pin page for duration of operation
5. Unpin when done
```

### Questions
1. What pages should have highest priority in buffer pool?
2. How does LRU perform for B-Tree access patterns?
3. Why might a separate buffer for internal nodes help?

---

## Solutions

### Exercise 2 Solution (partial)

```
Initial:
          [30]
         /    \
    [10|20] [40|50]

Insert 25:
          [30]
         /    \
    [10|20|25] [40|50]

Insert 35:
          [30]
         /    \
    [10|20|25] [35|40|50]

Insert 45: Causes split of right leaf
            [30|45]
           /   |   \
    [10|20|25] [35|40] [50]

Insert 15:
            [30|45]
           /   |   \
    [10|15|20|25] [35|40] [50]
    ^ full!

Insert 5: Causes split of left leaf
              [20|30|45]
             /  |   |   \
         [5|10|15] [25] [35|40] [50]

(Or different structure depending on split strategy)
```

### Exercise 4 Solution

**B-Tree:**
```
Internal node: Can fit (4096 - header) / (8 + 8) ≈ 250 keys
Leaf node: Can fit (4096 - header) / 100 ≈ 40 records

Height for 1M records:
- Level 0 (root): 1 node, 250 children
- Level 1: 250 nodes, 250*250 = 62,500 children
- Level 2: 62,500 nodes → enough for 62,500 * 40 = 2.5M records

Height = 3 (including leaf level)
Point query: 3 disk reads
```

**B+Tree:**
```
Internal node: Same, ~250 keys (no data stored)
Leaf node: Same, ~40 records per leaf

For range query of 1000 records:
- 3 reads to find first leaf
- 1000/40 = 25 additional leaf reads (sequential via sibling pointers)
Total: 28 disk reads

vs B-Tree range query: potentially 1000 separate searches = 3000 reads
```
