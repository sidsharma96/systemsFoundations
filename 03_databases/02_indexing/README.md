# Indexing

Indexes are auxiliary data structures that speed up data retrieval. Understanding index internals is crucial for database performance tuning.

## Learning Objectives

After completing this section, you will be able to:

1. Implement and understand B-tree operations
2. Understand LSM-tree compaction strategies
3. Choose appropriate index types for different queries
4. Analyze index performance and tradeoffs
5. Understand secondary index implementations

## Key Concepts

### What is an Index?

An index maps keys to locations of records:
```
Index: key -> record location

Without index: Full table scan O(n)
With index: O(log n) or O(1)
```

**Tradeoff**: Indexes speed up reads but slow down writes.

### B-tree Index

The most common index structure for databases.

**Properties**:
- Balanced: All leaf nodes at same depth
- Self-balancing: Splits and merges maintain balance
- High fanout: Many keys per node (hundreds)
- Low height: Even billions of records fit in 3-4 levels

**Node Structure**:
```
Internal Node:
+----+----+----+----+----+
| P0 | K1 | P1 | K2 | P2 |
+----+----+----+----+----+

- Ki = keys (sorted)
- Pi = pointers to child nodes
- Keys in P0 subtree < K1 < keys in P1 subtree < K2 < ...

Leaf Node:
+----+----+----+----+----+----+
| K1 | V1 | K2 | V2 | K3 | V3 | -> next leaf
+----+----+----+----+----+----+

- Ki = keys (sorted)
- Vi = values or record pointers
- Linked list of leaf nodes for range scans
```

### B-tree Operations

**Search**:
```
search(key):
    node = root
    while node is not leaf:
        find i such that keys[i-1] <= key < keys[i]
        node = pointers[i]
    find key in leaf
    return value
```

**Insert**:
```
insert(key, value):
    leaf = find_leaf(key)
    if leaf has space:
        insert (key, value) in sorted order
    else:
        split leaf into two
        promote middle key to parent
        recursively split parent if needed
```

**Delete**:
```
delete(key):
    leaf = find_leaf(key)
    remove (key, value) from leaf
    if leaf too empty (< half full):
        borrow from sibling or merge
        recursively fix parent if needed
```

### B-tree Example

```
Order: 3 (max 3 keys per node)

Insert sequence: 10, 20, 30, 40, 50, 15

After 10, 20, 30:
    [10, 20, 30]

Insert 40 (split required):
        [20]
       /    \
[10]      [30, 40]

After 50, 15:
        [20, 40]
       /   |    \
[10, 15] [30] [50]
```

### LSM-tree Index

**MemTable**: In-memory balanced tree (red-black tree, skip list)
**SSTable**: Sorted String Table on disk

**SSTable Structure**:
```
+-------------------+
| Data blocks       |  (sorted key-value pairs)
|-------------------|
| Index block       |  (key -> block offset)
|-------------------|
| Bloom filter      |  (quick "not present" check)
|-------------------|
| Footer            |  (metadata)
+-------------------+
```

### Compaction Strategies

**Size-Tiered Compaction**:
- Group similar-sized SSTables
- Merge when group gets too large
- Good for write-heavy workloads
- Higher space amplification

**Leveled Compaction**:
- Fixed size limit per level
- Level 0: Direct from MemTable
- Level n+1 is 10x larger than level n
- Better read performance, more write amplification

```
Leveled Compaction:
L0: [SST] [SST] [SST]           (small, overlapping)
L1: [  SST  ] [  SST  ]         (no overlap)
L2: [    SST    ][    SST    ]  (10x size of L1)
L3: [        SST        ][...]  (10x size of L2)
```

### Bloom Filters

Probabilistic data structure for set membership.

**Properties**:
- No false negatives: If it says "no", definitely no
- Possible false positives: If it says "maybe", might not be there
- Space efficient: ~10 bits per element for 1% false positive rate

**Use in LSM-trees**: Skip SSTables that definitely don't contain the key.

### Hash Index

O(1) lookup for exact matches.

```
hash(key) -> bucket -> record
```

**Limitations**:
- No range queries
- No prefix queries
- May need rehashing on growth

**Use cases**: Primary key lookups, join hash tables

### Secondary Indexes

Index on non-primary-key columns.

**Implementation options**:

1. **Store record pointer**:
   ```
   Secondary Index: name -> (page_id, slot_id)
   ```
   Problem: If record moves, must update index

2. **Store primary key** (clustered):
   ```
   Secondary Index: name -> primary_key
   Primary Index: primary_key -> record
   ```
   Requires two lookups but robust to record movement

### Composite Indexes

Index on multiple columns.

```
CREATE INDEX idx ON users(last_name, first_name, age);

Supports:
- WHERE last_name = 'Smith'
- WHERE last_name = 'Smith' AND first_name = 'John'
- WHERE last_name = 'Smith' AND first_name = 'John' AND age = 30

Does NOT support:
- WHERE first_name = 'John' (leftmost prefix not used)
- WHERE age = 30 (leftmost prefix not used)
```

### Covering Indexes

Index contains all columns needed by query.

```
CREATE INDEX idx ON orders(customer_id, order_date, total);

SELECT order_date, total FROM orders WHERE customer_id = 123;

-- Can be answered entirely from index (index-only scan)
```

## References

- Database Internals: Chapters 2-7
- DDIA: Chapter 3
- "The Log-Structured Merge-Tree" - O'Neil et al.

## Exercises

1. **[btree_operations.md](./exercises/btree_operations.md)**: Deep dive into B-tree internals from Database Internals
   - B-tree search, insert, and delete operations
   - Page splits and redistribution strategies
   - B+Tree vs B-Tree comparison
   - Sibling pointers and range queries
   - Concurrent B-tree operations (latch crabbing)
   - Write amplification analysis
   - Buffer pool integration
2. **[btree.py](./exercises/btree.py)**: Implement a B-tree

## Key Insights

1. **B-trees are ubiquitous**: Default choice for OLTP databases
2. **LSM-trees trade reads for writes**: Better write throughput, more read overhead
3. **Index order matters**: Composite indexes only support leftmost prefixes
4. **Bloom filters are essential for LSM**: Avoid checking all SSTables
5. **No free lunch**: Every index costs write performance and space
