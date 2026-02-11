# Storage Engines

A storage engine determines how data is stored, retrieved, and managed on disk. The choice of storage engine has profound implications for performance characteristics.

## Learning Objectives

After completing this section, you will be able to:

1. Explain the difference between page-oriented and log-structured storage
2. Understand how B-trees organize data
3. Understand how LSM-trees achieve high write throughput
4. Compare row stores vs column stores
5. Choose appropriate storage engines for different workloads

## Key Concepts

### Page-Oriented Storage

Most traditional databases use fixed-size pages (4KB, 8KB, 16KB).

```
Database File:
+--------+--------+--------+--------+--------+
| Page 0 | Page 1 | Page 2 | Page 3 | ...    |
+--------+--------+--------+--------+--------+

Page Layout (slotted page):
+--------------------------------------------------+
| Page Header | Free Space Pointer | Slot Count... |
+--------------------------------------------------+
| Slot 1 | Slot 2 | Slot 3 | ... | Free Space      |
+--------------------------------------------------+
|                  Free Space                       |
+--------------------------------------------------+
| <- Data grows from end | Record 3 | Rec 2 | Rec 1|
+--------------------------------------------------+
```

### Heap Files vs Clustered Storage

**Heap File**: Records stored in no particular order
- Simple insertion (append)
- Full scan for queries without index
- Deletion leaves holes

**Clustered Storage**: Records ordered by primary key
- Range queries on primary key are fast
- Inserts may require page splits
- Secondary indexes point to primary key

### Row Stores vs Column Stores

**Row Store**: Each row stored contiguously
```
| id | name  | age | city    |
| 1  | Alice | 30  | NYC     |  <- Row 1 stored together
| 2  | Bob   | 25  | LA      |  <- Row 2 stored together
```

Good for:
- OLTP (transactional) workloads
- Queries that need entire rows
- INSERT/UPDATE operations

**Column Store**: Each column stored contiguously
```
ids:   [1, 2, 3, 4, 5, ...]
names: [Alice, Bob, Carol, ...]
ages:  [30, 25, 35, ...]
```

Good for:
- OLAP (analytical) workloads
- Aggregations on few columns
- Compression (similar values together)

### B-tree Storage Engine

**Key characteristics**:
- Balanced tree structure
- Each node is a page
- Updates in place
- Logarithmic read/write complexity

```
B-tree Structure:
                 [30|60]
                /   |   \
          [10|20] [40|50] [70|80]
          / | \   / | \   / | \
        [data pages (leaf nodes)]
```

**Operations**:
- Search: Follow pointers from root to leaf
- Insert: Find leaf, insert, split if full
- Delete: Find record, mark deleted or reorganize

### LSM-tree Storage Engine

**Key characteristics**:
- Write-optimized
- Sequential writes only
- Background compaction
- Multiple levels of sorted files

```
LSM-tree Structure:

Memory:   [ MemTable (sorted) ]
              |
              v flush
Disk L0:  [SSTable] [SSTable] [SSTable]
              |
              v compact
Disk L1:  [  SSTable  ] [  SSTable  ]
              |
              v compact
Disk L2:  [      SSTable      ]
```

**Write path**:
1. Write to in-memory buffer (MemTable)
2. Also write to Write-Ahead Log (for durability)
3. When MemTable full, flush to disk as SSTable
4. Background compaction merges SSTables

**Read path**:
1. Check MemTable
2. Check SSTables from newest to oldest
3. Use Bloom filters to skip SSTables

### Comparison: B-tree vs LSM-tree

| Aspect | B-tree | LSM-tree |
|--------|--------|----------|
| Write pattern | Random | Sequential |
| Write amplification | 1-2x | 10-30x |
| Read amplification | 1x | Multiple files |
| Space amplification | ~1x (holes) | 2x (during compaction) |
| Best for | Read-heavy | Write-heavy |
| Predictability | More consistent | Variable (compaction) |

### Write Amplification

**Definition**: Ratio of bytes written to storage vs bytes written by application

B-tree: Modify one record might rewrite entire page
LSM-tree: Data written multiple times (MemTable, L0, L1, L2...)

### Read Amplification

**Definition**: Number of disk reads needed to satisfy a query

B-tree: One read path through tree (O(log n))
LSM-tree: May need to check multiple SSTables

### Space Amplification

**Definition**: Ratio of disk space used vs actual data size

B-tree: Some space wasted in partially-full pages
LSM-tree: Multiple copies during compaction

## Data Layout Formats

### Row Format Example (simplified)
```
Record Header:
| Null bitmap | Variable-length offsets |

Record Data:
| Col1 (fixed) | Col2 (fixed) | Col3 (variable) | Col4 (variable) |

Full record: [Header][Col1][Col2][Offset1][Offset2][Col3 data][Col4 data]
```

### Column Format Example (Parquet-style)
```
Column Chunk:
| Repetition levels | Definition levels | Values |

Encoding: Dictionary, Run-Length, Delta, etc.
```

## References

- Database Internals: Part 1 (Storage Engines)
- DDIA: Chapter 3 (Storage and Retrieval)
- "The Design and Implementation of Modern Column-Oriented Database Systems"

## Exercises

1. **[storage_comparison.md](./exercises/storage_comparison.md)**: Compare storage engines for workloads

## Key Insights

1. **Random vs Sequential I/O**: The fundamental constraint shaping storage design
2. **Write amplification tradeoff**: LSM trades write amplification for sequential writes
3. **No one-size-fits-all**: Choose based on read/write ratio and access patterns
4. **Column stores win for analytics**: Compression + skipping irrelevant columns
5. **Hybrid approaches exist**: PostgreSQL can use columnar extensions
