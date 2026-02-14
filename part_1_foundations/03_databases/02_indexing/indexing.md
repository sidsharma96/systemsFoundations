# Indexing

## What Is It?

An index is an auxiliary data structure that maps lookup keys to the physical location of records, trading write performance and storage space for dramatically faster reads. Without an index, finding a row in a million-row table requires scanning every page — a full table scan. With a B+ tree index, it takes 3-4 page reads. With a hash index, it's essentially one lookup.

But indexes aren't free. Every index on a table must be updated on every INSERT, UPDATE, and DELETE. A table with 5 indexes does 6 writes per INSERT (1 heap + 5 index entries). Indexes consume storage — sometimes more than the table itself. And in databases with MVCC (like PostgreSQL), indexes accumulate dead entries that must be cleaned up by VACUUM. Understanding indexing isn't just about knowing *what* to index — it's about reasoning through the read/write trade-off, choosing the right index type for the access pattern, and diagnosing index-related performance problems in production.

## How It Works

### B+ Tree Index

The B+ tree is the default index in virtually every relational database. It's a balanced tree where:
- **Internal nodes** contain keys and child pointers (routing decisions)
- **Leaf nodes** contain keys and values (or row pointers), linked in a doubly-linked list for range scans
- Each node is one disk page (8 KB in PostgreSQL, 16 KB in InnoDB)

```
B+ Tree Index Structure (branching factor ~500):

Level 0 (root):        ┌──────────────────────────┐
                        │ 1000 | 5000 | 9000       │
                        └──┬──────┬──────┬─────────┘
                           │      │      │
Level 1:          ┌────────┘      │      └────────┐
                  v               v               v
            ┌──────────┐   ┌──────────┐    ┌──────────┐
            │ 200|400  │   │ 2000|3500│    │ 9200|9800│
            │ |600|800 │   │ |4200    │    │          │
            └──┬─┬─┬───┘   └──┬─┬─┬──┘    └──┬─┬────┘
               │ │ │          │ │ │           │ │
Level 2:       v v v          v v v           v v
(leaves)  [100,120,...] [200,215,...] ... [9200,9210,...]
               ↕               ↕               ↕
          (sibling pointers for range scans)
```

**Why B+ trees work for databases:**
- **High fanout** (~500 keys per node for 8 KB pages with integer keys): A tree with 500M rows fits in just 4 levels. That's 4 page reads for any lookup.
- **Leaf-level linked list**: Range scans (`WHERE created_at BETWEEN '2024-01' AND '2024-03'`) traverse the leaf chain sequentially — no need to go back to the root.
- **Balanced**: All leaves at the same depth — guaranteed worst-case performance.

```
B+ Tree Operations:

Search(key=350):
  Root [1000|5000] → go left (350 < 1000)
  Node [200|400|600] → between 200 and 400
  Leaf [..., 340, 350, 360, ...] → found!
  Total: 3 page reads (for billion-row table: 4)

Insert(key=350, value):
  1. Find leaf using search
  2. If leaf has space: insert in sorted order
  3. If leaf is full: SPLIT
     ┌─────────────────┐
     │ 300|320|340|360 │  ← full (4 keys, max=4)
     └─────────────────┘
           │ insert 350
           v
     ┌──────────┐   ┌──────────┐
     │ 300|320  │ → │ 340|350  │
     └──────────┘   │ |360     │
                    └──────────┘
     Promote middle key (340) to parent
     Parent may also split → cascades up

Range Scan(300..400):
  1. Find leaf containing 300
  2. Follow sibling pointers: 300→320→340→350→360→400
  3. Sequential I/O — fast
```

### B+ Tree Page Layout

```
B+ Tree Internal Node (Page):
┌─────────────────────────────────────────────────────┐
│ Page Header [page_type=INTERNAL | key_count | LSN]  │
├─────────────────────────────────────────────────────┤
│ P0 | Key1 | P1 | Key2 | P2 | Key3 | P3 | ...      │
│                                                     │
│ Pi = page number of child node                      │
│ Rows with key < Key1 are in subtree rooted at P0    │
│ Rows with Key1 ≤ key < Key2 are in subtree at P1    │
└─────────────────────────────────────────────────────┘

B+ Tree Leaf Node (Page):
┌─────────────────────────────────────────────────────┐
│ Page Header [page_type=LEAF | key_count | LSN]      │
├─────────────────────────────────────────────────────┤
│ Key1 | TID1 | Key2 | TID2 | Key3 | TID3 | ...      │
│                                                     │
│ TID = tuple identifier (page_number, slot_number)   │
│ Points to the actual row in the heap                │
├─────────────────────────────────────────────────────┤
│ Prev Leaf Page | Next Leaf Page                     │
│ (doubly-linked list for range scans)                │
└─────────────────────────────────────────────────────┘
```

### PostgreSQL Index Types

PostgreSQL offers multiple index types beyond the default B-tree, each optimized for different access patterns:

| Index Type | Best For | Example Use Case | How It Works |
|-----------|---------|------------------|-------------|
| **B-tree** | Equality + range (`=`, `<`, `>`, `BETWEEN`, `ORDER BY`) | `WHERE user_id = 42`, `ORDER BY created_at` | Balanced tree, sorted keys |
| **Hash** | Equality only (`=`) | `WHERE session_token = 'abc123'` | Hash buckets, O(1) lookup |
| **GIN** (Generalized Inverted) | Multi-valued columns | Full-text search, JSONB `@>`, arrays `&&` | Inverted index: value → list of rows |
| **GiST** (Generalized Search Tree) | Spatial, geometric, range types | PostGIS `ST_Contains`, range overlap `&&` | Generalized balanced tree with custom operators |
| **BRIN** (Block Range Index) | Physically sorted data, large tables | `WHERE timestamp > '2024-01-01'` on append-only tables | Min/max per block range, tiny index |
| **SP-GiST** | Non-balanced, partitioned structures | Phone numbers (trie), IP ranges | Space-partitioned generalized tree |

```
GIN Index (Inverted Index) for Full-Text Search:

Document table:
  id=1: "PostgreSQL is a relational database"
  id=2: "Redis is an in-memory database"
  id=3: "PostgreSQL supports full-text search"

GIN Index:
  "database"   → {1, 2}
  "full-text"  → {3}
  "in-memory"  → {2}
  "PostgreSQL" → {1, 3}
  "Redis"      → {2}
  "relational" → {1}
  "search"     → {3}
  "supports"   → {3}

Query: WHERE to_tsvector(text) @@ to_tsquery('PostgreSQL & database')
→ Intersect {1,3} ∩ {1,2} = {1}

──────────────────────────────────────────

BRIN Index (Block Range Index):

Table with 1M rows, physically ordered by timestamp:
  Pages 0-99:    timestamps 2024-01-01 to 2024-01-15
  Pages 100-199: timestamps 2024-01-15 to 2024-02-01
  Pages 200-299: timestamps 2024-02-01 to 2024-02-15

BRIN stores just:
  Range 0:   min=2024-01-01, max=2024-01-15
  Range 1:   min=2024-01-15, max=2024-02-01
  Range 2:   min=2024-02-01, max=2024-02-15

Query: WHERE timestamp > '2024-02-10'
→ Skip ranges 0, 1 entirely. Only scan range 2+.
→ BRIN index: ~1 KB. B-tree index: ~20 MB.
```

### Composite Indexes and the Leftmost Prefix Rule

```
CREATE INDEX idx ON orders(user_id, status, created_at);

This single index supports:
  ✅ WHERE user_id = 42
  ✅ WHERE user_id = 42 AND status = 'shipped'
  ✅ WHERE user_id = 42 AND status = 'shipped' AND created_at > '2024-01'
  ✅ WHERE user_id = 42 ORDER BY created_at  (if status not filtered)

This index does NOT support:
  ❌ WHERE status = 'shipped'              (skips leftmost column)
  ❌ WHERE created_at > '2024-01'          (skips leftmost columns)
  ❌ WHERE user_id = 42 OR status = 'shipped'  (OR can't use composite)

The B+ tree sorts by (user_id, status, created_at) lexicographically:
  (1, 'active', '2024-01')
  (1, 'active', '2024-03')
  (1, 'shipped', '2024-02')   ← same user_id, different status
  (2, 'active', '2024-01')
  (2, 'shipped', '2024-01')

Without the leftmost column, the data isn't grouped usefully.
```

**Column order matters:**
```
Query pattern: WHERE user_id = ? AND created_at > ? ORDER BY created_at

Option A: INDEX(user_id, created_at)
  → Find user_id section, scan forward in time order ✅

Option B: INDEX(created_at, user_id)
  → Data sorted by time first — must scan all times, filtering by user_id ❌
     (unless you also add user_id equality, but range on created_at breaks prefix)
```

### Covering Indexes and Index-Only Scans

A **covering index** includes all columns needed by a query, eliminating the need to visit the heap (table data) entirely.

```
Without covering index:
  Query: SELECT email, name FROM users WHERE email = 'alice@example.com'

  Step 1: Index lookup on email → find TID (page 42, slot 7)
  Step 2: Heap lookup → read page 42, get name column
  Total: index I/O + heap I/O

With covering index:
  CREATE INDEX idx_email_name ON users(email) INCLUDE (name);

  Step 1: Index lookup on email → find name directly in index leaf
  Total: index I/O only (no heap access!)

  PostgreSQL calls this an "index-only scan" in EXPLAIN output.
```

**PostgreSQL's INCLUDE clause** (since v11): Adds non-searchable columns to the index leaf pages without including them in the search key. The column is stored but not sorted:

```sql
CREATE INDEX idx ON orders(user_id) INCLUDE (total, created_at);

-- This supports index-only scans for:
SELECT total, created_at FROM orders WHERE user_id = 42;

-- But NOT for:
SELECT * FROM orders WHERE created_at > '2024-01'; -- created_at isn't in search key
```

### Partial Indexes

Index only a subset of rows. Saves space and write overhead:

```sql
-- Only index active users (5% of table):
CREATE INDEX idx_active_users ON users(email) WHERE active = true;

-- Instead of indexing ALL 100M users, index only ~5M active ones.
-- Index is 20x smaller, 20x faster to maintain.

-- Useful for: soft deletes, status filtering, recent-only queries
CREATE INDEX idx_recent_orders ON orders(created_at)
  WHERE created_at > '2024-01-01';
```

### Index Bloat

In PostgreSQL, MVCC doesn't just bloat the heap — it bloats indexes too.

```
How index bloat happens:

1. Row version (1) exists at heap page 42, slot 7
   → B-tree index has entry: key=100 → (42, 7)

2. UPDATE changes the row → new version (2) at heap page 55, slot 3
   → New index entry: key=100 → (55, 3)
   → Old entry (42, 7) is now DEAD but still in the index

3. After many updates, the index is full of dead entries:
   key=100 → (42, 7)  DEAD
   key=100 → (55, 3)  DEAD
   key=100 → (71, 1)  DEAD
   key=100 → (89, 5)  LIVE  ← only this one is current

4. VACUUM removes dead heap tuples but index cleanup
   depends on the index type and VACUUM's ability to
   process the index efficiently.

Result: Index size grows over time even if table size is stable.
Fix: REINDEX CONCURRENTLY (PostgreSQL 12+) or pg_repack.
```

**HOT (Heap-Only Tuple) updates** in PostgreSQL avoid index bloat for updates that don't change any indexed column. If you UPDATE a column that's not indexed, PostgreSQL creates a new heap tuple but chains it from the old one — no new index entries needed. This is why it's important to only index columns you actually query on.

### Fill Factor

```
PostgreSQL default B-tree fill factor: 90%

┌─────────────────────────────────┐
│ ████████████████████░░░░        │  90% full
│ (used space)        (reserved)  │
└─────────────────────────────────┘

Why not 100%? The reserved 10% absorbs new inserts without
immediately triggering page splits. For tables with many
UPDATEs, lowering fill factor (e.g., 70%) leaves more room
for HOT updates within the same page.

For append-only tables (e.g., logs, events): fill factor 100%
is fine — pages are written once and never updated.
```

## Probabilistic Data Structures

These structures appear in multiple design exercises and demonstrate staff-level depth. They trade exactness for massive space and time savings — using probabilistic methods to answer questions about large datasets.

### Bloom Filters

**Probabilistic set membership**: "Is X in the set?" Answer: "Definitely not" or "Probably yes."

```
Bloom Filter (m=16 bits, k=3 hash functions):

Insert "apple":
  h1("apple")=2, h2("apple")=5, h3("apple")=11
  Set bits 2, 5, 11 to 1:
  [0,0,1,0,0,1,0,0,0,0,0,1,0,0,0,0]

Insert "banana":
  h1("banana")=1, h2("banana")=5, h3("banana")=14
  Set bits 1, 5, 14 to 1:
  [0,1,1,0,0,1,0,0,0,0,0,1,0,0,1,0]

Query "cherry":
  h1("cherry")=2, h2("cherry")=7, h3("cherry")=14
  Check bits 2=1 ✓, 7=0 ✗ → DEFINITELY NOT IN SET ✅

Query "grape":
  h1("grape")=1, h2("grape")=5, h3("grape")=11
  Check bits 1=1 ✓, 5=1 ✓, 11=1 ✓ → PROBABLY IN SET ⚠️
  (False positive! "grape" was never inserted)
```

**Properties:**
- No false negatives: If it says "no," the element is definitely not in the set
- False positives possible: ~1% with 10 bits per element and 7 hash functions
- Space: ~10 bits per element (vs. storing the actual elements)
- Cannot delete elements (use Counting Bloom Filter for deletions)

**Where Bloom filters appear:**
- **LSM-tree SSTables**: Skip SSTables that definitely don't contain a key (avoid disk reads)
- **Cassandra**: Skip partitions during reads
- **Web crawlers**: URL deduplication (have we seen this URL before?)
- **CDN cache**: Quick "definitely not cached" check before checking disk
- **Design Exercise: Web Crawler / URL shortener**: Deduplication at scale

### Count-Min Sketch

**Approximate frequency counting**: "How many times has X appeared?" Answer: within a bounded error.

```
Count-Min Sketch (w=8 columns, d=3 rows/hash functions):

         col0  col1  col2  col3  col4  col5  col6  col7
hash1:  [  0  |  0  |  3  |  0  |  0  |  2  |  0  |  0  ]
hash2:  [  0  |  2  |  0  |  0  |  3  |  0  |  0  |  0  ]
hash3:  [  0  |  0  |  0  |  2  |  0  |  0  |  3  |  0  ]

Insert("click_user_42"):
  hash1 → col 2: increment → 4
  hash2 → col 4: increment → 4
  hash3 → col 6: increment → 4

Query("click_user_42"):
  hash1[2]=4, hash2[4]=4, hash3[6]=4
  Estimate = min(4, 4, 4) = 4

  (Actual count might be 3 — collisions cause over-counting,
   but taking the minimum across rows reduces error)
```

**Where Count-Min Sketch appears:**
- **Top-K problems**: Ad click counting, trending hashtags, hot keys detection
- **Traffic analysis**: Approximate frequency of IP addresses
- **Design Exercise 19 (Ad Click Aggregator)**: Count clicks per ad without storing every click
- **Design Exercise 4 (Twitter Timeline)**: Detect trending topics

### HyperLogLog

**Cardinality estimation**: "How many distinct elements are in the set?" Answer: within ~2% error using only 12 KB of memory.

```
HyperLogLog Intuition:

Hash each element, count leading zeros in binary:

  hash("user_1")  = 0001...  → 3 leading zeros
  hash("user_42") = 00001... → 4 leading zeros
  hash("user_7")  = 1...     → 0 leading zeros
  hash("user_99") = 000001.. → 5 leading zeros

The maximum number of leading zeros observed estimates
the cardinality: if max_zeros = k, estimate ≈ 2^k

With 16384 registers (12 KB total), HyperLogLog achieves
~0.81% standard error for billions of distinct elements.

Redis: PFADD key element    → add element
       PFCOUNT key          → estimated cardinality
       PFMERGE dest key1 key2 → merge (union) estimates
```

**Where HyperLogLog appears:**
- **Redis**: `PFADD`/`PFCOUNT` commands for counting unique visitors
- **Analytics dashboards**: "How many unique users visited today?" without storing every user ID
- **Design Exercise 13 (Real-Time Analytics)**: Unique user counts per metric
- **Design Exercise 15 (A/B Testing)**: Unique users per experiment variant

### t-digest

**Approximate percentile calculation** for streaming data. Accurately estimates extreme percentiles (p99, p99.9) which is exactly where you need precision for SLO monitoring.

```
t-digest clusters data with variable precision:

        Low precision          High precision
        (many values           (few values
         per cluster)           per cluster)
┌─────────────────────────────────────────────┐
│ ████   ███   ██  ██  ██  ██  █  █  █ █ █ █ │
│ p0-p10     p25  p50       p75    p90 p95 p99│
└─────────────────────────────────────────────┘
  ↑ Less precision             More precision ↑
    in the middle              at the extremes

This means p99 and p99.9 estimates are very accurate,
which is exactly what you need for latency monitoring.
```

**Where t-digest appears:**
- **Elasticsearch**: Percentile aggregations use t-digest
- **Prometheus/Grafana**: Client-side percentile approximation
- **Design Exercise 13 (Real-Time Analytics)**: p99 latency calculation
- **[[../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Module 06 — Observability]]**: Why you can't average percentiles across services (but you can merge t-digests)

## Production Reality

### OpenAI: Index Strategy at Scale

OpenAI's PostgreSQL scaling reveals critical indexing lessons:

1. **Index creation discipline**: All new indexes must use `CREATE INDEX CONCURRENTLY` — the regular `CREATE INDEX` takes an exclusive lock on the table, blocking all writes for the duration. On a table with hundreds of millions of rows, that could be minutes of downtime.

2. **ORM-generated query disaster**: An ORM produced a query joining 12 tables. PostgreSQL's query planner selected a nested loop join with index scans on each table — but with 12 tables, even efficient indexes couldn't prevent the combinatorial explosion. This caused multiple high-severity incidents. Lesson: for critical paths, always review the generated SQL and its `EXPLAIN ANALYZE` output.

3. **MVCC and index bloat**: Every UPDATE creates a new row version, and every index entry pointing to the old version becomes dead. With millions of updates per day, index sizes can double or triple. Autovacuum configuration is critical — OpenAI tunes `autovacuum_vacuum_scale_factor` and `autovacuum_vacuum_cost_delay` aggressively.

4. **Covering indexes for hot queries**: For frequently executed queries, OpenAI uses covering indexes (with `INCLUDE`) to avoid heap lookups entirely. This reduces I/O and improves latency, especially on read replicas where heap pages may not be cached.

> *Source: OpenAI Engineering Blog, January 2026*

### PostgreSQL Index Selection in Practice

Real-world PostgreSQL index decisions follow patterns:

```
Decision tree for PostgreSQL index type:

Is the query pattern...
├── Equality or range on scalar columns?
│   └── B-tree (default, almost always correct)
│       ├── High-cardinality column (user_id)? → B-tree
│       └── Very low cardinality (status: active/inactive)? → Partial index
│
├── Full-text search (LIKE '%keyword%')?
│   └── GIN with tsvector (NOT B-tree with LIKE — B-tree can't use LIKE with leading %)
│
├── JSONB containment (@>, ?, ?|, ?&)?
│   └── GIN (indexes every key and value in the JSONB)
│
├── Spatial/geometric (PostGIS)?
│   └── GiST (supports bounding box operations)
│
├── Timestamp range on append-only table?
│   └── BRIN (tiny index, leverages physical ordering)
│       Only works if data is physically sorted by the column!
│
└── Array containment (&&, @>, <@)?
    └── GIN (indexes each array element)
```

### How Databases Use Indexes for Joins

```
Nested Loop Join with Index:
  FOR each row r1 in table1:
    Use INDEX on table2 to find matching rows
    Total: |table1| × O(log n) index lookups

  Good when: table1 is small, table2 has index on join column

Hash Join:
  Build hash table from smaller table
  Probe with each row from larger table
  Total: O(|table1| + |table2|)

  Good when: no useful index, equality join, enough memory

Merge Join:
  Sort both tables on join column (or use existing sorted index)
  Merge like merge step of merge sort
  Total: O(|table1| log |table1| + |table2| log |table2|)

  Good when: both tables are large, result is needed sorted
```

### Index Maintenance Costs

Real-world index overhead measurements:

| Metric | 0 indexes | 3 indexes | 7 indexes |
|--------|----------|----------|----------|
| INSERT throughput | 50,000/s | 25,000/s | 12,000/s |
| UPDATE throughput | 40,000/s | 15,000/s | 7,000/s |
| Storage overhead | 1x | 2.5x | 5x |
| VACUUM duration | 10s | 45s | 120s |

Every additional index roughly halves write throughput. This is why staff engineers are deliberate about which indexes to create and regularly audit unused indexes (`pg_stat_user_indexes.idx_scan = 0`).

## Complexity / Performance Summary

| Operation | B-tree | Hash | GIN | BRIN |
|-----------|--------|------|-----|------|
| Point lookup (=) | O(log n) | O(1) amortized | O(log n + k) | O(pages per range) |
| Range scan (<, >) | O(log n + k) | Not supported | Not supported | O(matching ranges) |
| Insert | O(log n) | O(1) amortized | O(log n + values) | O(1) |
| Storage | Large (full tree) | Medium | Large (inverted lists) | Tiny (summary only) |
| Write overhead | Medium | Low | High (multi-valued) | Very low |

| B+ Tree Metric | Value | Notes |
|----------------|-------|-------|
| Page size | 8 KB (PostgreSQL), 16 KB (InnoDB) | Trade-off: larger pages = fewer levels but more wasted I/O |
| Branching factor | ~500 (integer keys, 8 KB pages) | Higher for smaller keys |
| Levels for 1B rows | 4 | 500^4 = 62.5 billion |
| Fill factor default | 90% (PostgreSQL) | 10% reserved for updates |
| Index-only scan speed | 2-10x faster than heap access | Avoids heap page random I/O |

## Connections to Other Modules

- **[[../01_storage_engines/storage_engines|01. Storage Engines]]**: Indexes are built on top of the storage engine. In InnoDB, the primary index *is* the storage engine (clustered index). In PostgreSQL, indexes are separate files from the heap.
- **[[../03_transactions/transactions|03. Transactions]]**: MVCC creates dead index entries on every UPDATE. Index bloat is a direct consequence of MVCC's approach to concurrency.
- **[[../04_recovery/recovery|04. Recovery]]**: Index modifications are logged in the WAL. Index page splits, merges, and updates are all WAL-logged for crash recovery.
- **[[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01 — Memory]]**: B+ tree traversals cause random page reads. TLB misses and cache misses matter for index performance. Buffer pool caching of frequently-accessed index pages is critical.
- **[[../../part_2_modern_systems/05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|Module 05 — Vector Databases]]**: pgvector adds HNSW and IVFFlat index types to PostgreSQL for approximate nearest neighbor search on embeddings.
- **[[../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Module 06 — Observability]]**: Bloom filters and HyperLogLog appear in time-series databases. t-digest is used for percentile estimation in monitoring systems.
- **Design Exercises**: Probabilistic data structures (Bloom filters, Count-Min Sketch, HyperLogLog) appear in nearly every data-intensive design exercise. Understanding when to use exact vs approximate counting is a staff-level skill.

## Deep-Dive Questions

### 1. "You have a PostgreSQL table with 100M rows. Queries filter by (user_id, created_at). Should you create an index on (user_id, created_at) or (created_at, user_id)? Why? What if you also need ORDER BY created_at DESC?"

**A strong answer touches on:**
- `(user_id, created_at)` is correct: the B+ tree groups all rows for a given user_id together, sorted by created_at within that user. A query `WHERE user_id = 42 AND created_at > '2024-01'` does a single index range scan.
- `(created_at, user_id)` is wrong for this pattern: data is sorted by time first, so finding all of user 42's rows requires scanning a large time range.
- `ORDER BY created_at DESC` works with `(user_id, created_at DESC)` — PostgreSQL B-tree indexes can be created with DESC and the index scan follows the leaf chain in reverse.
- For the opposite query pattern (filter by time, group by user), you'd want `(created_at, user_id)` instead.
- Connect to OpenAI's case: their most critical query patterns determine composite index column order.

### 2. "PostgreSQL's default fill factor for B-tree indexes is 90%, not 100%. Why? What happens during a page split? How does this interact with concurrent writes?"

**A strong answer touches on:**
- 10% reserved space absorbs new inserts within existing pages, avoiding page splits. Page splits are expensive: allocate new page, move half the entries, update parent pointers, potentially cascade splits up the tree.
- Concurrent writes during a page split require careful locking. PostgreSQL uses "right-link" B-trees where a page split adds a right-link pointer, allowing concurrent readers to follow the link if they land on a split-in-progress page.
- For append-only tables (logs, events), fill factor 100% is optimal — pages are written once and never updated, so reserved space is wasted.
- For frequently-updated tables, lower fill factor (e.g., 70%) allows more HOT updates within the same page, reducing index bloat.

### 3. "When should you use an LSM-tree index vs a B-tree index? Give specific examples of systems that made each choice and explain the workload characteristics that drove the decision."

**A strong answer touches on:**
- B-tree (PostgreSQL, MySQL InnoDB): Read-heavy OLTP with point lookups and range scans. B-trees give predictable, low read latency. OpenAI uses PostgreSQL because ChatGPT reads far more than it writes.
- LSM-tree (RocksDB, Cassandra): Write-heavy workloads. Social media (Meta's RocksDB for social graph), messaging (Discord's Cassandra/ScyllaDB), metrics (InfluxDB). Converts random writes to sequential writes for 5-10x write throughput.
- The hybrid approach: TiDB and CockroachDB use LSM (RocksDB) for storage but provide SQL-level B-tree-like index semantics. The LSM handles the physical I/O while the distributed SQL layer handles index logic.
- The cost of LSM: Read amplification (check multiple levels), compaction background I/O, and space amplification during compaction. Bloom filters mitigate read amplification.

### 4. "Explain how Bloom filters are used in LSM-tree storage engines. What would happen to read performance without them?"

**A strong answer touches on:**
- Without Bloom filters: A point lookup for key X requires checking the MemTable, then every SSTable at every level (L0, L1, L2, L3...). For a 4-level LSM tree with 10 SSTables per level, that's up to 40 disk reads per lookup.
- With Bloom filters: Each SSTable has a Bloom filter (~10 bits per key, loaded in memory). Before reading an SSTable, check the Bloom filter. False negative rate = 0%, so "definitely not here" avoids the disk read entirely. False positive rate ~1% means you occasionally read an SSTable that doesn't have the key.
- Net effect: Instead of reading 40 SSTables, you read ~1-2 (the ones that actually contain the key) + ~0-1 false positives. Read amplification drops from O(L × T) to O(1).
- Trade-off: Bloom filters consume memory. For a database with 1 billion keys at 10 bits/key = ~1.2 GB of RAM just for Bloom filters. This is usually acceptable.

### 5. "A system design candidate proposes using HyperLogLog for counting unique users per experiment in an A/B testing platform. Is this a good idea? When would you use exact counting instead?"

**A strong answer touches on:**
- HyperLogLog: ~0.81% standard error, 12 KB per counter, mergeable (can combine counts from multiple servers). Good for: dashboard metrics, approximate analytics, billing estimates.
- NOT good for A/B testing: Statistical significance calculations require exact or near-exact counts. A 0.81% error on user counts could mask or exaggerate small but meaningful differences between experiment variants (e.g., a 0.5% conversion rate difference).
- Exact counting for A/B testing: Use a Set (Redis SADD/SCARD) or a database with DISTINCT. For millions of users, a Redis HyperLogLog uses 12 KB but a Redis Set uses ~40 bytes × N users. For 1M users, that's 40 MB — acceptable.
- The right split: HyperLogLog for operational dashboards ("how many unique users are online now?"), exact counting for business-critical decisions (A/B test results, billing, compliance).

### 6. "Your PostgreSQL table has 500M rows and 7 indexes. Write throughput has degraded by 80% over 6 months despite no schema changes. What's happening and how do you fix it?"

**A strong answer touches on:**
- Index bloat from MVCC: Dead tuples in indexes accumulate faster than VACUUM cleans them. Each UPDATE creates dead entries in all 7 indexes.
- Autovacuum may not be keeping up: Default autovacuum settings are conservative. With 500M rows, the vacuum threshold (`autovacuum_vacuum_scale_factor = 0.2`) means VACUUM triggers after 100M dead tuples — far too late.
- Diagnosis: `SELECT pg_relation_size('index_name')` — compare index size to expected size. `pg_stat_user_indexes.idx_scan` — find unused indexes. `pg_stat_user_tables.n_dead_tup` — count dead tuples.
- Fix: (1) Tune autovacuum: lower `autovacuum_vacuum_scale_factor` to 0.01, increase `autovacuum_vacuum_cost_limit`. (2) Drop unused indexes. (3) `REINDEX CONCURRENTLY` for bloated indexes. (4) Consider `pg_repack` for zero-downtime table + index rebuild.
- Prevention: Only create indexes you actually need. Audit `idx_scan = 0` indexes quarterly. Monitor index size growth.

## Recommended Reading

### Blog Posts and Articles
- **"Things Every Developer Should Know About Database Indexing"** — Use the Index, Luke (web book). Interactive examples of index usage.
- **"Data Structures for Big Data in System Design Interviews"** — HelloInterview deep dive. Bloom filters, Count-Min Sketch, HyperLogLog, t-digest.
- **"Scaling ChatGPT's PostgreSQL to 800M Users"** — OpenAI Engineering Blog. Indexing discipline at massive scale.

### Textbook References

| Topic | DDIA | Database Internals | Other |
|-------|------|-------------------|-------|
| B-tree index internals | Ch. 3 (B-tree section) | Ch. 2-4 (B-tree variants, page structure) | CLRS Ch. 18 |
| LSM-tree indexing | Ch. 3 (LSM section) | Ch. 7 (Log-Structured Storage) | O'Neil LSM paper |
| Hash indexes | Ch. 3 (Hash indexes) | Ch. 6 (Hash indexes) | — |
| Composite/covering indexes | — | — | Use the Index, Luke (web book) |
| PostgreSQL index types | — | — | PostgreSQL docs: Index Types |
| Bloom filters | — | Ch. 7 (Bloom filters in LSM) | "Space/Time Trade-offs in Hash Coding" (Bloom, 1970) |
| Probabilistic structures | — | — | "Mining of Massive Datasets" Ch. 4 (Stanford) |

## Exercises

### 1. B+ Tree with Disk I/O Simulation (`exercises/btree_with_disk.py`)

Build a B+ tree where each node is a "page" on "disk." Count page reads/writes for inserts, lookups, and range scans. Then: given a workload that's 80% writes and 20% reads, compare your B+ tree's I/O count with a simulated LSM tree (memtable + sorted runs). Which has better total I/O and why?

**System design connection**: This is the core decision in storage engine design. Every database makes this choice. When you're designing a system and choosing between PostgreSQL (B-tree) and Cassandra (LSM), you're reasoning about exactly these I/O trade-offs. Understanding them from implementation helps you make the right call in a design interview.
