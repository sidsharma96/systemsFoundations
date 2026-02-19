# Storage Engines

## What Is It?

A storage engine is the component of a database that determines how data is physically written to, organized on, and read from disk. It's the layer that translates logical operations (`INSERT INTO users ...`) into physical I/O operations (write bytes to page 42 at offset 128). Every database has a storage engine, and choosing the right one — or understanding the trade-offs of the one you're stuck with — is often the difference between a system that scales and one that falls over.

There are two fundamental families: **B-tree engines** (PostgreSQL, MySQL/InnoDB) that update data in place and optimize for reads, and **LSM-tree engines** (RocksDB, Cassandra, LevelDB) that batch writes sequentially and optimize for write throughput. Then there's the row-vs-column dimension: **row stores** (PostgreSQL, MySQL) that keep entire rows together for transactional workloads, and **column stores** (ClickHouse, DuckDB, Parquet) that keep columns together for analytical queries. Understanding these axes lets you reason about why ClickHouse scans a billion rows per second while PostgreSQL struggles with the same query, or why RocksDB powers everything from CockroachDB to Flink's state backend.

## How It Works

### Page-Oriented Storage

Most traditional databases organize data into fixed-size **pages** (typically 8 KB in PostgreSQL, 16 KB in MySQL/InnoDB). Pages are the unit of I/O — the database reads and writes whole pages, never individual rows.

```
Database File (e.g., PostgreSQL heap file):
┌─────────┬─────────┬─────────┬─────────┬─────────┐
│ Page 0  │ Page 1  │ Page 2  │ Page 3  │  ...    │
│ (8 KB)  │ (8 KB)  │ (8 KB)  │ (8 KB)  │         │
└─────────┴─────────┴─────────┴─────────┴─────────┘
```

#### Slotted Page Layout

Inside each page, a **slotted page** structure allows variable-length records:

```
┌──────────────────────────────────────────────────┐
│ Page Header                                       │
│ [LSN | Checksum | Free Space Ptr | Slot Count]    │
├──────────────────────────────────────────────────┤
│ Slot Array (grows →)                              │
│ [Slot 0: offset=8100] [Slot 1: offset=7980] ...  │
├──────────────────────────────────────────────────┤
│                                                   │
│              Free Space                           │
│                                                   │
├──────────────────────────────────────────────────┤
│ ← Records (grow ←)                               │
│ ... | Record 1 (120 bytes) | Record 0 (92 bytes) │
└──────────────────────────────────────────────────┘

Slot array grows from the top, records grow from the bottom.
They meet in the middle → page is full.
```

**Why slotted pages?** Records can be moved within a page (for compaction) without invalidating external pointers — the slot array acts as a level of indirection. This is critical for MVCC, where old row versions need to be cleaned up.

### Heap Files vs Clustered Storage

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Heap File (PostgreSQL)"
        H1[Page 1<br/>Row 5, Row 12, Row 3]
        H2[Page 2<br/>Row 8, Row 1, Row 15]
        H3[Page 3<br/>Row 7, Row 11, Row 2]
    end

    subgraph "Clustered Index (InnoDB)"
        C1["Page 1<br/>PK 1, PK 2, PK 3"]
        C2["Page 2<br/>PK 4, PK 5, PK 6"]
        C3["Page 3<br/>PK 7, PK 8, PK 9"]
    end
```

**Heap file** (PostgreSQL): Records are stored in insertion order with no particular organization. Finding a row by primary key requires an index lookup to get the physical location (page number + slot). Deletes leave "holes" that are eventually reclaimed by `VACUUM`.

**Clustered index** (InnoDB): The table *is* a B+ tree, ordered by the primary key. The leaf nodes of the primary key index contain the actual row data. This means:
- Range scans on the primary key are extremely fast (sequential I/O)
- Secondary indexes are more expensive — they store the primary key value, requiring a second B+ tree traversal to get the row data
- Primary key choice matters enormously: UUIDs cause random inserts and page splits; auto-increment integers give sequential inserts

```
InnoDB Clustered Index:

                    [Internal Node: PK 50]
                   /                      \
      [Internal: PK 20, PK 35]     [Internal: PK 70, PK 85]
      /        |         \          /        |         \
[Leaf: rows   [Leaf: rows  [Leaf: rows   [Leaf: rows
 PK 1-19]     PK 20-34]    PK 50-69]     PK 85-99]
     ↕              ↕           ↕              ↕
  (sibling pointers for range scans)
```

### B-Tree Storage Engine

The workhorse of OLTP databases. B-tree engines store data in a balanced tree of pages, with in-place updates.

```
B-tree Write Path:
                                    ┌─────────────┐
  Application                      │  Buffer Pool │
  INSERT INTO users (...)  ──────> │  (in memory) │
                                    │              │
                                    │  Find page,  │
                                    │  modify in   │
                                    │  place        │
                                    └──────┬───────┘
                                           │
                            ┌──────────────┼──────────────┐
                            │              │              │
                            v              v              v
                      ┌──────────┐  ┌──────────┐  ┌──────────┐
                      │ WAL      │  │ Data     │  │ Index    │
                      │ (append) │  │ pages    │  │ pages    │
                      │ FIRST    │  │ (later)  │  │ (later)  │
                      └──────────┘  └──────────┘  └──────────┘
```

**Key characteristics:**
- **In-place updates**: Modifying a row overwrites the existing data in the page
- **Logarithmic I/O**: Finding a row requires O(log_B n) page reads, where B is the branching factor (typically 100-500)
- **Good read performance**: One traversal from root to leaf
- **Random writes**: Updates can touch any page — random I/O

### LSM-Tree Storage Engine

Write-optimized storage used by RocksDB, LevelDB, Cassandra, and ScyllaDB. Converts random writes to sequential writes.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Write Path"
        W([Write Request]) --> WAL[(WAL<br/>append-only)]
        W --> MT[MemTable<br/>sorted in-memory<br/>red-black tree or skip list]
        MT -->|"MemTable full<br/>(e.g., 64MB)"| F[Flush to Disk]
        F --> L0[Level 0 SSTables<br/>may overlap]
    end

    subgraph "Compaction"
        L0 -->|"compact"| L1[Level 1<br/>non-overlapping ranges]
        L1 -->|"compact"| L2[Level 2<br/>10x larger]
        L2 -->|"compact"| L3[Level 3<br/>10x larger]
    end

    subgraph "Read Path"
        R([Read Request]) --> MT
        R --> L0
        R --> L1
        R --> L2
        R --> L3
    end
```

```
LSM-Tree Write Path:

  Write ──> WAL (durability) + MemTable (speed)
                                   │
                        MemTable full (64MB)
                                   │
                                   v
  Level 0:  [SST-a]  [SST-b]  [SST-c]    ← may overlap
                        │
                    compaction
                        │
                        v
  Level 1:  [SST-1: a-m]  [SST-2: n-z]   ← non-overlapping
                        │
                    compaction
                        │
                        v
  Level 2:  [SST-A: a-f][SST-B: g-m][SST-C: n-s][SST-D: t-z]

  Each level is ~10x larger than the previous.
  Compaction merges + sorts + deduplicates.
```

**SSTable (Sorted String Table) internal structure:**
```
┌─────────────────────────────────────────┐
│ Data Block 1  (sorted key-value pairs)  │
│ Data Block 2                            │
│ Data Block 3                            │
│ ...                                     │
├─────────────────────────────────────────┤
│ Meta Block: Bloom Filter                │
│ (quick "definitely not here" check)     │
├─────────────────────────────────────────┤
│ Index Block                             │
│ (key → data block offset)               │
├─────────────────────────────────────────┤
│ Footer (offsets to meta + index blocks) │
└─────────────────────────────────────────┘
```

### Row Stores vs Column Stores

```
Row Store (PostgreSQL, MySQL):
┌────────────────────────────────────┐
│ Row 1: [id=1, name="Alice", age=30, city="NYC", salary=95000]  │
│ Row 2: [id=2, name="Bob",   age=25, city="LA",  salary=82000]  │
│ Row 3: [id=3, name="Carol", age=35, city="SF",  salary=110000] │
└────────────────────────────────────┘

Query: SELECT * FROM users WHERE id = 2
→ Read 1 row, all columns. Fast (1 page read).

Query: SELECT AVG(salary) FROM users
→ Must read EVERY row, but only need 1 column. Wasteful.

────────────────────────────────────────────────────────

Column Store (ClickHouse, DuckDB, Parquet):
┌──────────────┐ ┌──────────────────────┐ ┌──────────────┐
│ id column:   │ │ name column:         │ │ salary col:  │
│ [1, 2, 3...] │ │ ["Alice","Bob"...]   │ │ [95K,82K...] │
└──────────────┘ └──────────────────────┘ └──────────────┘

Query: SELECT AVG(salary) FROM users
→ Read ONLY the salary column. 10-100x less I/O.
→ Plus: column values compress better (similar types together).

Query: SELECT * FROM users WHERE id = 2
→ Must read from EVERY column file, reconstruct the row. Slower.
```

**Why column stores are fast for analytics:**
1. **Column pruning**: Only read columns referenced in the query
2. **Better compression**: Similar values compress 5-10x (run-length encoding, dictionary encoding, delta encoding)
3. **SIMD vectorization**: Process thousands of column values in a single CPU instruction
4. **Zone maps / block statistics**: Min/max values per block enable skipping irrelevant blocks entirely

### Time-Series Database Storage

Time-series databases are critical for observability (Module 06) and analytics design exercises ([[../../part_4_design_practice/08_high_level_design/13_realtime_analytics.md|Exercise 13 — Real-Time Analytics]], [[../../part_4_design_practice/08_high_level_design/19_ad_click_aggregator.md|Exercise 19 — Ad Click Aggregator]]). Under the hood, most TSDBs use **LSM-tree storage engines** — the append-mostly write pattern of time-series data (always writing "now") is a natural fit for LSM trees, which convert random writes to sequential writes. Prometheus uses a custom LSM-like storage engine, InfluxDB uses a TSI (Time-Structured Merge Tree) variant of LSM, and TimescaleDB leverages PostgreSQL's B-tree engine with time-partitioning (chunking) to achieve similar benefits.

```
Time-Series Storage Model:

Writes: Always "now" or near-now (append-only, sequential)
┌─────────────┬─────────────┬─────────────┬─────────────┐
│ Chunk/Block │ Chunk/Block │ Chunk/Block │ Active      │
│ 00:00-06:00 │ 06:00-12:00 │ 12:00-18:00 │ 18:00-now   │
│ (immutable) │ (immutable) │ (immutable) │ (writable)  │
└─────────────┴─────────────┴─────────────┴─────────────┘

Each chunk is time-partitioned:
┌────────────────────────────────┐
│ Block Header                   │
│ [min_time | max_time |         │
│  min_val  | max_val  | count]  │  ← Block metadata for pruning
├────────────────────────────────┤
│ Compressed time-series data    │
│ (delta-of-delta encoding for   │
│  timestamps, XOR encoding for  │
│  float values — Gorilla codec) │
├────────────────────────────────┤
│ Bloom filter (for label lookup)│
└────────────────────────────────┘
```

**Key concepts:**
- **Time-partitioning**: TimescaleDB "chunks," Prometheus 2-hour blocks. Only the most recent partition is writable — old partitions are immutable and compacted.
- **Block pruning**: Each block stores min/max timestamps and values. A query for `WHERE time > '2024-01-15'` can skip all blocks with `max_time < '2024-01-15'` without reading them.
- **Bloom filters on labels**: Quickly reject "this block definitely doesn't have metrics for service=api-gateway."
- **Time-window compaction**: Instead of leveled or size-tiered compaction, merge blocks within the same time window. Old data gets downsampled (1-second → 1-minute → 1-hour resolution).

**When to use a TSDB vs regular PostgreSQL:**

| Scenario | Best Choice | Why |
|----------|------------|-----|
| Metrics/monitoring (millions of data points/sec) | TSDB (Prometheus, InfluxDB) | Optimized for append-only, time-range queries, downsampling |
| IoT sensor data with time-range queries | TSDB (TimescaleDB, QuestDB) | Time-partitioning enables efficient range scans |
| Ad click counting, Top-K problems ([[../../part_4_design_practice/08_high_level_design/19_ad_click_aggregator.md|Exercise 19]]) | Regular DB or stream processor | TSDB actually makes aggregation harder — you want pre-aggregation |
| Application data with some time columns | PostgreSQL with BRIN index | Don't over-engineer; BRIN on timestamp is often sufficient |
| Log aggregation (petabyte scale) | Elasticsearch or ClickHouse | Need full-text search or flexible analytics, not just time-series |

**Cardinality explosion — the primary TSDB failure mode**: TSDBs index by label combinations. A metric with labels `{service, endpoint, status_code, region, pod}` where each has 10/100/5/3/500 values creates 10 × 100 × 5 × 3 × 500 = 7.5 million unique time series. Each series consumes memory for its active head chunk. Prometheus recommends staying under 10M active series; beyond that, ingestion slows, compaction falls behind, and queries timeout. Mitigation: limit label cardinality at the instrumentation layer (never use `user_id` or `request_id` as a label), use recording rules to pre-aggregate high-cardinality metrics.

**Retention policies**: TSDBs treat retention as a first-class concept — old data is automatically dropped or downsampled without manual intervention. Prometheus deletes blocks older than `--storage.tsdb.retention.time` (default 15 days). InfluxDB has per-database retention policies with continuous queries for downsampling. This is fundamentally different from relational databases where data lives forever unless explicitly deleted.

**Technologies:** InfluxDB, Prometheus, TimescaleDB (PostgreSQL extension), QuestDB, VictoriaMetrics. ClickHouse straddles the TSDB/OLAP boundary.

### Write Amplification, Read Amplification, Space Amplification

Every storage engine makes trade-offs across three amplification factors:

```
                    B-tree             LSM-tree
                  ┌─────────┐        ┌─────────┐
Write Amp:        │  Low     │        │  High    │
(bytes written    │  1-2x    │        │  10-30x  │
 to disk / bytes  │          │        │          │
 from app)        │ (rewrite │        │ (data    │
                  │  one     │        │  moves   │
                  │  page)   │        │  through │
                  │          │        │  levels) │
                  └─────────┘        └─────────┘

Read Amp:         ┌─────────┐        ┌─────────┐
(I/Os per         │  Low     │        │  Higher  │
 point read)      │  O(logN) │        │  Check   │
                  │  3-4     │        │  memtable│
                  │  page    │        │  + multi │
                  │  reads   │        │  levels  │
                  └─────────┘        └─────────┘

Space Amp:        ┌─────────┐        ┌─────────┐
(disk used /      │  Moderate│        │  Higher  │
 actual data)     │  ~1.5x   │        │  ~2x     │
                  │  (partial│        │  (during │
                  │  pages)  │        │ compac-  │
                  │          │        │  tion)   │
                  └─────────┘        └─────────┘
```

**The fundamental trade-off**: You can optimize for any two, but not all three.

### Probabilistic Data Structures in Storage Engines

Storage engines use probabilistic data structures to trade a small, bounded error rate for dramatic savings in space and time. These structures answer approximate questions (membership, frequency, cardinality) without storing the full dataset — critical when the full dataset is millions of keys spread across disk.

#### Bloom Filters

The most important probabilistic structure in storage engines. LSM trees use Bloom filters to avoid unnecessary disk reads during point lookups.

**The problem**: A point lookup in an LSM tree must check each level (memtable → L0 → L1 → L2 → ...) until the key is found. Without optimization, a lookup for a key that doesn't exist in the database requires reading from *every* level — potentially 5-7 disk reads.

**How it works**: A Bloom filter is a bit array of *m* bits with *k* independent hash functions. To insert a key, compute k hash positions and set those bits to 1. To query, check if all k positions are 1.

```
Bloom Filter (m=16 bits, k=3 hash functions):

Insert "alice":  h1("alice")=2, h2("alice")=5, h3("alice")=11
Insert "bob":    h1("bob")=5,   h2("bob")=9,   h3("bob")=14

Bit array after inserts:
Position: 0  1  2  3  4  5  6  7  8  9  10 11 12 13 14 15
Value:    [0][0][1][0][0][1][0][0][0][1][0][1][0][0][1][0]

Query "carol": h1("carol")=2, h2("carol")=7, h3("carol")=14
  Position 2: 1 ✓  Position 7: 0 ✗  → Definitely NOT in set

Query "alice": h1("alice")=2, h2("alice")=5, h3("alice")=11
  Position 2: 1 ✓  Position 5: 1 ✓  Position 11: 1 ✓  → Probably in set
```

**Key properties:**
- **No false negatives**: If the filter says "not present," the key is *definitely* not in this SSTable. Skip the disk read.
- **Bounded false positives**: The filter may say "present" when the key isn't there — triggering one unnecessary disk read. The false positive rate is approximately `(1 - e^(-kn/m))^k` where n is the number of inserted keys.
- **Space-efficient**: At 10 bits per key, the false positive rate is ~1%. An SSTable with 1M keys needs only ~1.2 MB for its Bloom filter — trivially fits in memory.

**In RocksDB**: Each SSTable has its own Bloom filter stored in the meta block. The `bits_per_key` parameter (default 10) controls the space/accuracy trade-off. At 10 bits/key and 3 hash functions, ~99% of negative lookups are answered by the Bloom filter alone — turning a 5-level LSM read into a single disk read on average.

```
LSM Point Lookup WITH Bloom Filters:

Query: GET("user:42")

  MemTable → not found
  L0-SST-a → Bloom: "definitely not here" → SKIP     ← saved 1 disk read
  L0-SST-b → Bloom: "definitely not here" → SKIP     ← saved 1 disk read
  L1-SST-3 → Bloom: "maybe here" → read from disk → FOUND ✓

Without Bloom: 4 disk reads
With Bloom:    1 disk read + 3 Bloom checks (microseconds, in memory)
```

#### HyperLogLog (Cardinality Estimation)

Answers: "How many *distinct* elements are in this set?" using O(1) space, regardless of set size.

**The problem**: Counting unique users, unique IPs, or unique search queries over billions of events. Keeping a full set in memory is infeasible (1B unique UUIDs = ~16 GB). Even a hash set grows linearly with cardinality.

**How it works**: Hash each element, observe the maximum number of leading zeros in the hash values. The intuition: if you've seen a hash with 10 leading zeros, you've probably seen ~2^10 = 1024 distinct elements (because each leading zero halves the probability). HyperLogLog uses multiple "registers" (typically 2^14 = 16384) to reduce variance, achieving ~0.8% standard error.

**Space**: 12 KB for ~0.8% error, regardless of whether the actual cardinality is 1000 or 1 billion.

**In production**:
- **Redis** `PFADD` / `PFCOUNT`: The standard way to count unique visitors, unique sessions, unique search terms. Each HyperLogLog uses 12 KB.
- **ClickHouse** `uniqHLL12()`: Approximate distinct count for analytics queries.
- **Presto/Trino** `approx_distinct()`: Uses HyperLogLog internally for distributed cardinality estimation across petabyte-scale data lakes.
- **Design connection**: [[../../part_4_design_practice/08_high_level_design/13_realtime_analytics.md|Exercise 13 — Real-Time Analytics]] uses HyperLogLog for counting unique viewers/visitors without storing individual user IDs.

#### Count-Min Sketch (Frequency Estimation)

Answers: "How many times has this element appeared?" using sub-linear space.

**The problem**: Finding the top-K most frequent items in a stream (hot ad campaigns, trending hashtags, heavy-hitter API endpoints). Maintaining exact counts for millions of distinct keys requires O(n) memory. A Count-Min Sketch uses O(d × w) memory where d is the number of hash functions (typically 4-5) and w is the width (typically 2^16 = 65536).

**How it works**: A 2D array of counters with d hash functions. To increment key k, hash it with each of d functions and increment d[i][h_i(k)]. To query the count of k, take the *minimum* across d[i][h_i(k)] (hence "Count-Min").

```
Count-Min Sketch (d=3 hash rows, w=8 columns):

Event stream: ["AAPL", "GOOG", "AAPL", "AAPL", "TSLA", "GOOG"]

After processing:
         col 0  col 1  col 2  col 3  col 4  col 5  col 6  col 7
Row 0:  [  0  ] [  3  ] [  0  ] [  2  ] [  0  ] [  0  ] [  1  ] [  0  ]
Row 1:  [  0  ] [  0  ] [  1  ] [  0  ] [  3  ] [  2  ] [  0  ] [  0  ]
Row 2:  [  2  ] [  0  ] [  0  ] [  3  ] [  1  ] [  0  ] [  0  ] [  0  ]

Query count("AAPL"): h0→col1(3), h1→col4(3), h2→col3(3) → min = 3 ✓ exact
Query count("TSLA"): h0→col6(1), h1→col2(1), h2→col4(1) → min = 1 ✓ exact
```

**Key properties:**
- **Never undercounts**: The true count ≤ the estimated count. Errors are always overestimates (due to hash collisions).
- **Error bound**: With width w, the overcount is bounded by total_stream_count / w with probability 1 - (1/2)^d.
- **Concrete sizing**: A sketch with d=5, w=65536 uses ~1.3 MB and has error bound of total_count / 65536 — for a stream of 1 billion events, the maximum overcount on any key is ~15000 with 96.9% probability.

**In production**:
- **Hot key detection**: Stream processors use Count-Min Sketch to detect hot partition keys in real time, triggering automatic key salting or repartitioning.
- **Design connection**: [[../../part_4_design_practice/08_high_level_design/19_ad_click_aggregator.md|Exercise 19 — Ad Click Aggregator]] uses Count-Min Sketch for detecting hot ad campaigns within seconds, enabling automatic shard splitting before the hot shard causes downstream backpressure.
- **Top-K with Count-Min Sketch**: Maintain a min-heap of size K alongside the sketch. For each event, query the sketch for the updated count and insert into the heap if it exceeds the current minimum. This gives approximate top-K in O(1) space per event.

#### Cuckoo Filters

A modern alternative to Bloom filters that supports *deletion* — critical for mutable data sets where keys are removed.

**Key differences from Bloom filters:**
- **Supports delete**: Can remove keys without rebuilding the filter (Bloom filters cannot — unsetting bits might affect other keys)
- **Better space efficiency**: At the same false positive rate, Cuckoo filters use ~15% less space than Bloom filters when the target false positive rate is below 3%
- **Used in**: Some LSM implementations for dynamic SSTables, network routers for packet classification, and deduplication systems

**When to choose which:**
| Scenario | Best Choice | Why |
|----------|------------|-----|
| LSM SSTable filter (immutable) | Bloom filter | Simpler, well-understood, no deletions needed |
| Dynamic membership set | Cuckoo filter | Needs deletion support |
| Very low false positive rate (< 0.1%) | Bloom filter | More predictable at extreme accuracy |
| Space-constrained with moderate FP rate | Cuckoo filter | Better space efficiency at 1-3% FP rate |

## Production Reality

### PostgreSQL's Storage Architecture

PostgreSQL uses a **heap file** with **MVCC row versioning**. Every row has hidden system columns:

```
PostgreSQL Row (tuple) on disk:

┌────────────────────────────────────────────────────────┐
│ Header (23 bytes)                                       │
│ [xmin | xmax | cmin/cmax | ctid | infomask | infomask2]│
├────────────────────────────────────────────────────────┤
│ Null bitmap (if any nullable columns)                   │
├────────────────────────────────────────────────────────┤
│ User data: [col1 | col2 | col3 | ...]                  │
└────────────────────────────────────────────────────────┘

xmin = transaction ID that inserted this row
xmax = transaction ID that deleted/updated this row (0 if live)
ctid = physical location (page number, slot number)
```

**TOAST (The Oversized-Attribute Storage Technique)**: When a row exceeds ~2 KB (1/4 of an 8 KB page), PostgreSQL automatically compresses and/or moves large column values to a separate TOAST table. This keeps the main heap pages compact.

**Visibility Map**: A bitmap with one bit per page, indicating whether all tuples on that page are visible to all transactions. Used by:
- `VACUUM` to skip pages that don't need cleaning
- Index-only scans to avoid heap lookups for pages where all tuples are definitely visible

### InnoDB Clustered Index: The Table IS the B+ Tree

MySQL's InnoDB stores the table data itself in a B+ tree ordered by the primary key. This has profound implications:

1. **Primary key choice matters enormously:**
   - Auto-increment integer: Sequential inserts, no page splits, optimal
   - UUID v4: Random inserts, constant page splits, 30-50% slower inserts
   - UUID v7 / ULID: Time-ordered, sequential inserts — the modern fix

2. **Secondary index cost:**
   ```
   Secondary Index Lookup in InnoDB:

   Query: SELECT * FROM users WHERE email = 'alice@example.com'

   Step 1: Traverse email index B+ tree
           → Finds primary key value: PK = 42

   Step 2: Traverse primary key (clustered) index B+ tree
           → Finds the actual row data

   Two B+ tree traversals! (vs one in PostgreSQL)
   ```

3. **Covering indexes save the second traversal:**
   ```sql
   CREATE INDEX idx_email_name ON users(email, name);
   SELECT name FROM users WHERE email = 'alice@example.com';
   -- Index contains both email AND name → no clustered index lookup needed
   ```

### RocksDB: The Universal LSM Engine

RocksDB (developed by Meta, forked from LevelDB) has become the default embedded storage engine:

| System | Uses RocksDB For | Why LSM? |
|--------|-----------------|----------|
| CockroachDB | Underlying KV store | Write-heavy distributed SQL |
| TiDB (TiKV) | Storage layer | Distributed transactions need fast writes |
| YugabyteDB | DocDB storage | Distributed SQL with high write throughput |
| Apache Flink | State backend | Checkpoint-friendly, sequential writes |
| Kafka (KRaft) | Metadata storage | Append-heavy metadata log |
| MyRocks (MySQL) | Alternative to InnoDB | Better compression, less write amp for SSD |

**Why RocksDB everywhere?** It's embeddable (a library, not a server), well-tuned for SSDs, and its LSM architecture gives excellent write throughput and compression. Distributed databases build their replication and transaction layers on top of RocksDB's single-node storage.

### Column Stores: ClickHouse, DuckDB, Parquet

**ClickHouse** can scan 1 billion rows per second on a single server for analytical queries. How?

1. **Columnar storage**: A `SELECT AVG(price)` query on a table with 50 columns reads only 1/50th of the data
2. **Sparse primary index**: ClickHouse stores one index entry per ~8192 rows (a "granule"), not per row. This means the index is tiny (fits in memory) and bulk scans are efficient.
3. **Vectorized execution**: Processes data in batches of thousands of values using SIMD instructions
4. **Data skipping**: Min/max per granule let ClickHouse skip irrelevant blocks entirely
5. **Aggressive compression**: LZ4 or ZSTD on columnar data achieves 5-10x compression

**DuckDB**: "SQLite for analytics." An in-process columnar database. No server, no network — just a library. Used in data science notebooks, embedded analytics, and local development. Reads Parquet files directly.

**Parquet**: The standard columnar file format for data lakes. Used by Spark, BigQuery, Snowflake, DuckDB, Athena. Row-group based with column chunks, dictionary encoding, and page-level statistics for predicate pushdown.

### OpenAI: Scaling PostgreSQL to 800M ChatGPT Users

This is the most important database case study for AI company interviews. OpenAI chose to scale PostgreSQL *without sharding*, proving that a single-writer PostgreSQL cluster can serve one of the largest AI applications in the world.

**Architecture:**
```
                         ┌─────────────────────────┐
                         │   Primary (Writer)       │
                         │   Single PostgreSQL       │
                         │   instance               │
                         └────────┬────────────────┘
                                  │ WAL streaming
                    ┌─────────────┼──────────────────┐
                    │             │                   │
              ┌─────v─────┐ ┌────v──────┐  ┌────────v────────┐
              │ Read       │ │ Read      │  │ Read Replica    │
              │ Replica 1  │ │ Replica 2 │  │ 50+             │
              │ (high-pri) │ │ (high-pri)│  │ (low-priority)  │
              └──────┬─────┘ └─────┬─────┘  └────────┬────────┘
                     │             │                  │
              ┌──────v─────────────v──────────────────v────────┐
              │            PgBouncer (Connection Pooling)       │
              │   Connection time: 50ms → 5ms                  │
              │   10K+ app connections → ~200 PG backends       │
              └────────────────────────────────────────────────┘
```

**Key decisions and their implications:**

1. **No sharding**: OpenAI deliberately chose NOT to shard PostgreSQL. Single-writer means no distributed transactions, no cross-shard joins, no shard rebalancing. Reads scale horizontally via 50+ read replicas. This works because ChatGPT is *read-heavy* — users read conversations far more often than they write messages.

2. **Connection pooling (PgBouncer)**: Cut connection establishment time from 50ms to 5ms. Multiplexes thousands of application connections onto a small pool of PostgreSQL backends.

3. **Cache locking to prevent thundering herd**: When a cache entry expires, only one request fetches from the database. All other concurrent requests wait for that one fetch to complete, then share the result. Without this, 1000 simultaneous requests for the same expired cache entry would hit PostgreSQL with 1000 identical queries.

4. **Workload isolation**: Dedicated read replicas for high-priority traffic (user-facing ChatGPT) vs low-priority traffic (analytics, internal tools). A slow analytics query doesn't affect user latency.

5. **Strict schema change governance**:
   - No new tables on the main cluster (use separate databases)
   - Column additions OK (5-second statement timeout)
   - Index creation: `CONCURRENTLY` only (doesn't lock the table)
   - No full-table rewrites (e.g., changing a column type on a large table)

6. **ORM discipline**: An ORM-generated query that joined 12 tables caused multiple high-severity incidents. Lesson: ORMs are useful for simple CRUD but can generate pathological queries. Staff engineers must review generated SQL for critical paths.

7. **MVCC write amplification**: Every UPDATE in PostgreSQL creates a full new row version (the old version remains until `VACUUM`). This causes index bloat (all indexes pointing to the old row get dead entries) and table bloat. Autovacuum tuning is critical.

8. **WAL replication bottleneck**: As replica count grows, WAL network bandwidth becomes the bottleneck. Each replica receives the full WAL stream. OpenAI manages this via cascading replication (replicas replicate from other replicas, not all from the primary).

**Key insight**: This case study contradicts the conventional wisdom that "you need to shard for scale." PostgreSQL handles millions of QPS combined across replicas for read-heavy workloads. Sharding introduces massive operational complexity — avoid it unless you have a write-scaling problem.

> *Source: OpenAI Engineering Blog, "Scaling ChatGPT's PostgreSQL to 800M Users," January 2026*

### Discord: Three Storage Engine Migrations

Discord's journey from 100 million to trillions of messages illustrates storage engine trade-offs at extreme scale:

**Phase 1 — MongoDB (2015):**
- Single replica set, ~100M messages
- Problem: When data + indexes exceeded available RAM, random I/O caused unpredictable latency spikes
- MongoDB's WiredTiger engine (B-tree based) needs hot data to fit in the page cache

**Phase 2 — Cassandra (2017-2022):**
- Grew from 12 to 177 nodes, storing trillions of messages
- LSM-tree storage engine handled write-heavy workload well initially
- Problem: Java GC pauses caused cascading latency spikes. When one node paused for GC, other nodes' speculative retries increased their load, triggering their own GC pauses — a cascade
- Compaction storms: Background compaction competed with foreground reads for I/O bandwidth

**Phase 3 — ScyllaDB (2022+):**
- Cassandra-compatible API, rewritten in C++ (no garbage collector)
- Shard-per-core architecture: Each CPU core owns a partition of data, no cross-core locking
- 177 Cassandra nodes → 72 ScyllaDB nodes (58% reduction)
- p99 read latency: 40-125ms → 15ms

**Data services layer (Rust + gRPC):**
- Request coalescing: If 10 users in the same Discord channel request the same message, the data service issues one database query and fans out the result
- Consistent hash routing by `channel_id`: All requests for a channel go to the same data service instance, maximizing cache hit rates

> *Source: Discord Engineering Blog, "How Discord Stores Trillions of Messages," 2023*

### Uber: Serving 40M+ Reads Per Second

Uber's online storage system handles 40M+ reads per second using a tiered storage architecture:
- **Docstore** (MySQL-based): Structured document storage with secondary indexes
- **Schemaless** (MySQL shards): Eventually consistent, append-only, immutable rows
- **Caching layer**: Aggressive caching with Redis reduces load on MySQL shards
- Key lesson: Even at Uber's scale, MySQL with sharding + caching handles the read load. The storage engine choice (InnoDB B-tree) works because reads dominate and data locality per shard is high.

> *Source: Uber Engineering Blog, "How Uber Serves Over 40 Million Reads Per Second from Online Storage," 2024*

## Complexity / Performance Summary

| Operation | B-tree (PostgreSQL) | LSM-tree (RocksDB) | Column Store (ClickHouse) |
|-----------|--------------------|--------------------|--------------------------|
| Point read | O(log_B n) ≈ 3-4 I/Os | O(L) levels to check | Slow (read all column files) |
| Range scan | Fast (leaf chain) | Merge across levels | Very fast (sequential column scan) |
| Point write | 1 page read + write | 1 memtable insert (fast) | Append to column batch |
| Bulk write | Random I/O (slow) | Sequential (fast) | Batch insert (fast) |
| Write amplification | 1-2x | 10-30x (leveled) | Low (append-only batches) |
| Read amplification | 1x | Up to L levels | Depends on columns queried |
| Space amplification | ~1.5x (fragmentation) | ~2x (during compaction) | 0.3-0.5x (compression!) |
| Compression ratio | 1-2x | 2-4x | 5-10x |
| Sequential scan throughput | ~100-500 MB/s | ~200-500 MB/s | 1-10 GB/s |

**Rules of thumb:**
- B-tree: Best for OLTP (mixed read/write, point lookups, transactions)
- LSM-tree: Best for write-heavy (logging, metrics, message storage, time-series)
- Column store: Best for OLAP (analytical queries scanning millions of rows, aggregations)

## Connections to Other Modules

- **[[../02_indexing/indexing|02. Indexing]]**: Indexes are structures built *on top of* the storage engine. B+ tree indexes, hash indexes, and specialized indexes (GIN, GiST) all interact with the underlying page layout and MVCC system.
- **[[../03_transactions/transactions|03. Transactions]]**: MVCC creates multiple row versions in the storage engine. PostgreSQL's heap-based MVCC and InnoDB's undo-log-based MVCC are fundamentally different storage decisions with different bloat characteristics.
- **[[../04_recovery/recovery|04. Recovery]]**: The WAL protects the storage engine against crashes. WAL record format depends on the storage engine (heap page modifications vs B-tree page splits vs LSM memtable flushes).
- **[[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01 — Memory]]**: Database buffer pools are application-level page caches. PostgreSQL's `shared_buffers`, InnoDB's buffer pool — these are the same LRU/clock replacement algorithms from OS memory management, applied to database pages.
- **[[../../part_1_foundations/01_operating_systems/04_persistence/persistence|Module 01 — Persistence]]**: fsync, O_DIRECT, write ordering, SSD vs HDD access patterns — storage engines are built on these I/O primitives. LSM trees exploit sequential writes; B-trees need random writes.
- **[[../../part_1_foundations/04_distributed_systems/02_replication/replication|Module 04 — Replication]]**: PostgreSQL streaming replication ships WAL records. The storage engine's WAL format determines replication capabilities.
- **[[../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Module 06 — Observability]]**: Time-series databases (Prometheus, InfluxDB) use LSM storage engines optimized for time-indexed writes.
- **[[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale.md|Building Blocks — Databases at Scale]]**: Sharding, read replicas, and connection pooling decisions depend on understanding the underlying storage engine's characteristics.
- **Design Exercises**: Nearly every design exercise involves a storage engine choice. [[../../part_4_design_practice/08_high_level_design/13_realtime_analytics.md|Exercise 13 (Real-Time Analytics)]] → column store or TSDB. [[../../part_4_design_practice/08_high_level_design/17_payment_processing.md|Exercise 17 (Payment Processing)]] → B-tree with strong transactions. [[../../part_4_design_practice/08_high_level_design/19_ad_click_aggregator.md|Exercise 19 (Ad Click Aggregator)]] → pre-aggregation vs TSDB. Deep-Dive: Discord Migrations → LSM-tree at scale.
- **systems-forge**: The B-tree and LSM-tree data structures underlying these storage engines are covered in the companion systems-forge repository. The B-tree module covers the data structure fundamentals; this module covers how databases *use* B-trees and LSM-trees as storage engines with buffer pools, WAL integration, and MVCC.

## Deep-Dive Questions

### 1. "PostgreSQL uses heap storage with a separate B+ tree index. InnoDB uses a clustered index where the table data IS the B+ tree. What are the implications for: primary key choice, secondary index lookups, range scans, and insert performance?"

**A strong answer touches on:**
- PostgreSQL heap: Primary key choice doesn't affect physical layout. Secondary index lookups are one traversal (index → heap page). INSERT is fast (append to heap).
- InnoDB clustered: Primary key determines physical order. Sequential keys (auto-increment) are optimal; random keys (UUID v4) cause page splits. Secondary index lookups require *two* B+ tree traversals (secondary index → primary key → clustered index). Range scans on primary key are sequential I/O — very fast.
- Covering indexes in InnoDB avoid the second traversal — this is why InnoDB covering indexes are even more valuable than in PostgreSQL.
- Connect to the OpenAI case study: PostgreSQL's heap model means their primary key choice didn't affect storage performance, simplifying operations at scale.

### 2. "ClickHouse can scan 1 billion rows per second on a single server for analytical queries. Explain why columnar storage enables this. What would happen if you tried to run the same query on PostgreSQL?"

**A strong answer touches on:**
- Column pruning: `SELECT AVG(price) FROM events` in ClickHouse reads only the `price` column. PostgreSQL reads entire rows (all 50 columns), doing 50x more I/O.
- Compression: Column values of the same type compress 5-10x. ClickHouse's LZ4 compression on columnar data means less data to read from disk and decompress.
- Vectorized execution: ClickHouse processes thousands of values at once using SIMD CPU instructions. PostgreSQL processes one row (tuple) at a time (the Volcano model).
- Zone maps: ClickHouse stores min/max per granule, skipping irrelevant blocks. PostgreSQL would do a full sequential scan.
- The flip side: ClickHouse is terrible at point lookups and row-level updates — the trade-off is real.

### 3. "Why did Meta build RocksDB (LSM-based) rather than using a B-tree engine? What characteristics of social media data make LSM trees a better fit?"

**A strong answer touches on:**
- Social media writes are heavy and bursty: status updates, likes, comments, shares — all append-heavy
- LSM trees convert random writes to sequential writes, achieving 5-10x write throughput on SSDs
- Data is often written once and read many times (a post is written once, read by thousands of followers) — LSM's write advantage outweighs its read overhead
- Space efficiency: LSM + compression gives better compression ratios, critical at Meta's scale (petabytes of data)
- The cost: Read amplification (checking multiple levels) is mitigated by Bloom filters and block caches
- RocksDB's tunability (write buffer size, compaction strategy, compression per level) lets teams optimize for specific workloads

### 4. "Discord migrated from MongoDB to Cassandra to ScyllaDB over 7 years. Explain the storage engine reasons behind each migration. What was the root cause of each system's failure?"

**A strong answer touches on:**
- MongoDB (WiredTiger, B-tree): Failed when data+index exceeded RAM. B-tree random reads to disk were too slow for the message retrieval pattern. At 100M messages, hot data no longer fit in memory.
- Cassandra (LSM-tree, Java): Handled the write scaling but Java GC pauses caused cascading failures. Compaction storms competed with reads for I/O. At 177 nodes and trillions of messages, operational complexity was unsustainable.
- ScyllaDB (LSM-tree, C++): Same data model as Cassandra but no GC pauses (C++). Shard-per-core eliminates cross-core contention. 58% fewer nodes, 3-8x better p99 latency.
- The lesson isn't "LSM vs B-tree" — it's that the language runtime (Java GC) and the concurrency model (shared-nothing shard-per-core) mattered as much as the storage engine design.

### 5. "When should you use a time-series database vs regular PostgreSQL? A candidate designing a 'Real-Time Analytics Dashboard' says they need InfluxDB. When would you push back?"

**A strong answer touches on:**
- TSDBs shine for: high-cardinality metrics ingestion (millions of data points/sec), time-range queries with downsampling, automated retention/compaction
- PostgreSQL with a BRIN index on timestamp handles moderate time-series workloads (thousands of writes/sec) without operational complexity of a separate TSDB
- TimescaleDB (PostgreSQL extension) is the middle ground: PostgreSQL compatibility + time-partitioning + compression
- Push back when: the analytics use case needs complex JOINs (TSDBs are poor at joins), ad-hoc queries (PostgreSQL's query planner is far more sophisticated), or the scale is moderate (< 100K writes/sec)
- Classic interview trap: Top-K problems (e.g., "top 10 trending hashtags") don't need a TSDB — pre-aggregation in Redis or a streaming processor is simpler and faster
- Connect to [[../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Module 06 — Observability]] for monitoring architecture, [[../../part_4_design_practice/08_high_level_design/13_realtime_analytics.md|Exercise 13 — Real-Time Analytics]] for applying this choice

### 6. "OpenAI chose to NOT shard PostgreSQL, instead using 50+ read replicas for 800M ChatGPT users. When does this strategy work, and when does it break down?"

**A strong answer touches on:**
- Works for read-heavy workloads: ChatGPT reads conversations much more than it writes. Reads scale linearly with replicas.
- WAL bandwidth bottleneck: Each replica receives the full WAL stream. At 50+ replicas, WAL network bandwidth becomes significant. Cascading replication (replicas of replicas) mitigates this.
- Write scaling is the limit: All writes go to a single primary. If OpenAI's write workload grows (more users creating conversations simultaneously), they'll eventually need to shard or use a distributed database.
- Replication lag: Read replicas may be milliseconds to seconds behind the primary. OpenAI handles this with read-your-writes consistency (route to primary for recent writes).
- This strategy fails for: write-heavy workloads (social media feeds, IoT sensor ingestion), multi-tenant systems with hot partitions, or systems needing strong consistency on reads.
- Compare to Discord (needed write scaling → Cassandra) and Uber (sharded MySQL for write distribution).

## Recommended Reading

### Blog Posts and Articles
- **"Scaling ChatGPT's PostgreSQL to 800M Users"** — OpenAI Engineering Blog (January 2026). The defining PostgreSQL scaling case study.
- **"How Discord Stores Trillions of Messages"** — Discord Engineering Blog (2023). MongoDB → Cassandra → ScyllaDB migration story.
- **"How Uber Serves Over 40 Million Reads Per Second"** — Uber Engineering (2024). MySQL-based storage at massive scale.
- **"Time Series Databases for System Design Interviews"** — HelloInterview deep dive. When (and when not) to use TSDBs.

### Textbook References

| Topic | DDIA | Database Internals | Other |
|-------|------|-------------------|-------|
| Storage engine overview | Ch. 3: Storage and Retrieval | Part I: Storage Engines | CMU 15-445 Lectures 3-6 |
| B-tree internals | Ch. 3 (B-tree section) | Ch. 2-4: B-tree variants | Cormen CLRS Ch. 18 |
| LSM-tree internals | Ch. 3 (LSM section) | Ch. 7: Log-Structured Storage | O'Neil LSM paper |
| Column stores | Ch. 3 (Column-oriented) | — | Abadi et al. column store paper |
| MVCC row storage | Ch. 7 (Transactions) | Ch. 5: Transaction Processing | PostgreSQL docs: MVCC |
| Time-series storage | — | — | Gorilla paper (Facebook, 2015) |

## Exercises

### 1. Page Layout Simulator (`exercises/page_layout.py`)

Simulate row-oriented vs column-oriented page storage. Insert 100K records, then run:
- (a) `SELECT * WHERE id = X` (point lookup) — count pages read
- (b) `SELECT AVG(price) WHERE category = Y` (analytical scan) — count pages read
- Compare I/O counts and explain why column stores dominate for analytical queries but lose for point lookups.

**System design connection**: This is the fundamental decision behind ClickHouse (column) vs PostgreSQL (row). When you're designing a Real-Time Analytics Dashboard (Exercise 13), understanding this I/O difference tells you why you'd choose ClickHouse for the analytics path and PostgreSQL for the metadata path.
