# Batch Processing

## What Is It?

Batch processing is the paradigm of processing large, bounded datasets by running jobs that read all input, perform computations, and produce output. Unlike online services where a user is waiting for a response in milliseconds, batch jobs optimize for **throughput** — processing terabytes or petabytes of data as efficiently as possible, even if each job takes minutes or hours. The output of a batch job is typically a new derived dataset: a search index, a recommendation model, a set of aggregated analytics tables, or a transformed version of the input for downstream consumers.

There are three types of data processing systems, and understanding where each fits is fundamental to system design:

| Type | Latency | Input | Example | Primary Metric |
|------|---------|-------|---------|---------------|
| **Online (Services)** | 1-500 ms | Individual requests | Web API, payment service | Response time (p99) |
| **Batch (Offline)** | Minutes-hours | Bounded dataset (finite) | Daily ETL, model training, index building | Throughput (GB/hour) |
| **Stream (Near-real-time)** | 100ms-seconds | Unbounded stream (infinite) | Real-time analytics, fraud detection | Latency + throughput |

Batch processing is the oldest and most well-understood paradigm. MapReduce (Google, 2004) brought it to distributed systems. Apache Spark (Berkeley, 2012) replaced MapReduce for most workloads. Today, Spark remains the dominant batch processing engine, while the ecosystem has expanded to include open table formats (Delta Lake, Apache Iceberg), SQL-first transformation tools (dbt), and sophisticated workflow orchestrators (Airflow, Netflix Maestro). Understanding batch processing is essential because (1) most large-scale data transformations still run as batch jobs, (2) the shuffle/partitioning/join concepts transfer directly to stream processing and distributed databases, and (3) every data-intensive design exercise — log aggregation, video transcoding, A/B testing metric computation — has a batch processing layer.

## How It Works

### The Unix Philosophy: The Foundation of Batch Processing

Before MapReduce, there was Unix. The Unix philosophy is the intellectual ancestor of all batch processing systems, and understanding it helps you reason about distributed data pipelines.

```bash
# Find top 5 URLs in a web server log
cat /var/log/nginx/access.log |
  awk '{print $7}' |        # Extract URL (7th field)
  sort |                     # Sort alphabetically
  uniq -c |                  # Count occurrences
  sort -r -n |               # Sort by count descending
  head -n 5                  # Take top 5
```

**Four principles that MapReduce and Spark inherit from Unix:**

1. **Each tool does one thing well** — `sort`, `uniq`, `awk` are composable, single-purpose tools. MapReduce's `map` and `reduce` are the same idea.
2. **Immutable inputs** — The log file is never modified. Each tool reads input and produces new output. MapReduce reads from HDFS, writes new files to HDFS — never modifies the input.
3. **Output becomes input** — Unix pipes connect stdout to stdin. MapReduce chains jobs by writing to HDFS and reading from HDFS. Spark chains transformations in a DAG.
4. **Text streams as the universal interface** — Unix uses newline-delimited text. Distributed batch uses Parquet, Avro, or JSON on a distributed filesystem. The principle is the same: a standard format that every tool can read.

```
Unix Pipeline (single machine):
  stdin ──> [awk] ──> [sort] ──> [uniq -c] ──> [sort -rn] ──> [head] ──> stdout

MapReduce (1000s of machines):
  HDFS ──> [Mapper] ──> shuffle ──> [Reducer] ──> HDFS

Same paradigm. Same immutability. Same composability.
The difference: distributed across a cluster with fault tolerance.
```

### MapReduce Programming Model

MapReduce is a programming model for processing large datasets in parallel across a cluster. You write two functions — `map` and `reduce` — and the framework handles distribution, fault tolerance, and data shuffling.

**Word Count Example (the "Hello World" of MapReduce):**

```
Input Documents (3 splits on HDFS):
  Split 1: "the cat sat on the mat"
  Split 2: "the dog sat on the log"
  Split 3: "the cat and the dog"

═══════════════════════════════════════════════════════════════════════

MAP PHASE — each mapper processes one split, emits (key, value) pairs:

  Mapper 1 (Split 1):              Mapper 2 (Split 2):              Mapper 3 (Split 3):
  ("the", 1)                       ("the", 1)                       ("the", 1)
  ("cat", 1)                       ("dog", 1)                       ("cat", 1)
  ("sat", 1)                       ("sat", 1)                       ("and", 1)
  ("on",  1)                       ("on",  1)                       ("the", 1)
  ("the", 1)                       ("the", 1)                       ("dog", 1)
  ("mat", 1)                       ("log", 1)

═══════════════════════════════════════════════════════════════════════

SHUFFLE PHASE — framework sorts by key, routes same keys to same reducer:

  All pairs with keys A-M  ──────>  Reducer 0
  All pairs with keys N-Z  ──────>  Reducer 1

  Reducer 0 receives:               Reducer 1 receives:
  ("and", [1])                      ("on",  [1, 1])
  ("cat", [1, 1])                   ("sat", [1, 1])
  ("dog", [1, 1])                   ("the", [1, 1, 1, 1, 1])
  ("log", [1])
  ("mat", [1])

═══════════════════════════════════════════════════════════════════════

REDUCE PHASE — each reducer aggregates values for its keys:

  Reducer 0 outputs:                Reducer 1 outputs:
  ("and", 1)                        ("on",  2)
  ("cat", 2)                        ("sat", 2)
  ("dog", 2)                        ("the", 5)
  ("log", 1)
  ("mat", 1)
```

### MapReduce Execution: What Actually Happens on the Cluster

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "1. Input Splitting"
        F[(Large File on HDFS<br/>e.g., 1 TB)] --> S1[Split 1<br/>128 MB]
        F --> S2[Split 2<br/>128 MB]
        F --> S3[Split 3<br/>128 MB]
        F --> SN[...<br/>~8000 splits]
    end

    subgraph "2. Map Phase (data-local)"
        S1 --> M1[Mapper 1<br/>runs on node<br/>storing Split 1]
        S2 --> M2[Mapper 2<br/>runs on node<br/>storing Split 2]
        S3 --> M3[Mapper 3<br/>runs on node<br/>storing Split 3]
    end

    subgraph "3. Shuffle (network transfer)"
        M1 --> SH[Sort by key +<br/>Partition by key<br/>NETWORK TRANSFER]
        M2 --> SH
        M3 --> SH
    end

    subgraph "4. Reduce Phase"
        SH --> R1[Reducer 1<br/>keys A-M]
        SH --> R2[Reducer 2<br/>keys N-Z]
    end

    subgraph "5. Output"
        R1 --> O1[(Output Part 1<br/>on HDFS)]
        R2 --> O2[(Output Part 2<br/>on HDFS)]
    end
```

**Step-by-step execution:**

1. **Input splitting**: The framework divides the input file into splits (typically 128 MB, matching HDFS block size). A 1 TB file becomes ~8,000 splits.
2. **Map phase**: The scheduler assigns each split to a mapper. Critically, the mapper runs on the node that stores that HDFS block — **data locality** means no network transfer for reads. Each mapper applies the user's `map()` function, emitting `(key, value)` pairs.
3. **Shuffle phase**: This is the most expensive step. The framework partitions mapper output by key (e.g., `hash(key) % num_reducers`), sorts within each partition, and transfers data over the network to the correct reducer. Every mapper must send data to every reducer — this is an all-to-all network transfer.
4. **Reduce phase**: Each reducer receives all `(key, [values])` groups for its key range, sorted by key. It applies the user's `reduce()` function to aggregate the values.
5. **Output**: Reducer output is written to HDFS. Each reducer writes one output file.

**Data locality is the key insight**: Moving computation to data is far cheaper than moving data to computation. A 128 MB HDFS block can be read from local disk at ~500 MB/s (0.25 seconds) vs transferred over a 10 Gbps network at ~1 GB/s (0.13 seconds) — but the network is shared with all other jobs on the cluster.

### HDFS: The Distributed Filesystem

HDFS (Hadoop Distributed File System) is the storage layer underneath MapReduce. It's modeled after the Google File System (GFS) paper (2003) and designed for storing very large files across commodity hardware with automatic fault tolerance.

```
HDFS Architecture:

┌──────────────────────────────────────────────────────────┐
│                       NameNode                            │
│   (single master — metadata only, no data)                │
│                                                           │
│   File → Block mapping:                                   │
│     /data/logs.parquet:                                   │
│       Block 0 → [DN1, DN3, DN5]  (3 replicas)            │
│       Block 1 → [DN2, DN4, DN6]                           │
│       Block 2 → [DN1, DN2, DN4]                           │
│                                                           │
│   Namespace: directories, permissions, block locations    │
└────────────────┬─────────────────────────────────────────┘
                 │  Heartbeats + block reports
    ┌────────────┼────────────┬────────────┐
    │            │            │            │
    v            v            v            v
┌────────┐  ┌────────┐  ┌────────┐  ┌────────┐
│DataNode│  │DataNode│  │DataNode│  │DataNode│
│  DN1   │  │  DN2   │  │  DN3   │  │  DN4   │
│        │  │        │  │        │  │        │
│[Blk 0] │  │[Blk 1] │  │[Blk 0] │  │[Blk 1] │
│[Blk 2] │  │[Blk 2] │  │        │  │[Blk 2] │
│        │  │        │  │        │  │        │
│ 128 MB │  │ 128 MB │  │ 128 MB │  │ 128 MB │
│ blocks │  │ blocks │  │ blocks │  │ blocks │
└────────┘  └────────┘  └────────┘  └────────┘
```

**Key HDFS properties:**

- **Block size: 128 MB** (vs 4 KB for a local filesystem). Large blocks minimize NameNode metadata and amortize disk seek time — when you're reading terabytes, you want to spend most time on sequential reads, not seeks.
- **3x replication** (default): Each block is replicated to 3 DataNodes on different racks. If a DataNode dies, the NameNode detects the missing heartbeat and re-replicates the under-replicated blocks.
- **Write-once, read-many**: HDFS is optimized for appending large files, not random updates. Files are immutable after creation — this simplifies replication enormously.
- **NameNode is the single point of failure**: The NameNode holds all metadata in memory. A NameNode failure makes the entire cluster unavailable. Production deployments use a standby NameNode with shared journal (QJM) for high availability.

### Join Algorithms in Distributed Batch Processing

Joining two datasets is one of the most common — and most expensive — batch operations. How you join determines whether your job runs in 10 minutes or 10 hours.

#### Sort-Merge Join (Reduce-Side Join)

The default join strategy. Both datasets are shuffled (sorted and partitioned) by the join key, then merged in the reduce phase.

```
Users (1 TB):                     Activity Log (100 TB):
user_id | name                    user_id | action    | ts
--------|-------                  --------|-----------|--------
1       | Alice                   1       | view      | 2024-01-01
2       | Bob                     1       | click     | 2024-01-02
3       | Carol                   2       | view      | 2024-01-01
                                  3       | purchase  | 2024-01-03

Step 1: MAP — Tag each record with its source
  Mapper (users):    (1, {"src":"user", "name":"Alice"})
                     (2, {"src":"user", "name":"Bob"})
  Mapper (activity): (1, {"src":"act",  "action":"view"})
                     (1, {"src":"act",  "action":"click"})

Step 2: SHUFFLE — All records with same user_id go to same reducer

Step 3: REDUCE — For each key, combine user record with activity records
  Reducer receives user_id=1:
    [{"src":"user","name":"Alice"}, {"src":"act","action":"view"}, {"src":"act","action":"click"}]
  Output:
    (1, Alice, view,  2024-01-01)
    (1, Alice, click, 2024-01-02)
```

**Cost**: Both tables are fully shuffled across the network. For a 1 TB + 100 TB join, that's 101 TB of network transfer.

#### Broadcast Join (Map-Side Join)

When one table is small enough to fit in memory, broadcast it to every mapper. No shuffle needed.

```
Small table (Users, 100 MB)   ──>  Loaded into memory on EVERY mapper

┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│  Mapper 1    │   │  Mapper 2    │   │  Mapper 3    │
│              │   │              │   │              │
│ Users table  │   │ Users table  │   │ Users table  │
│ (in memory)  │   │ (in memory)  │   │ (in memory)  │
│              │   │              │   │              │
│ Reads split  │   │ Reads split  │   │ Reads split  │
│ of Activity  │   │ of Activity  │   │ of Activity  │
│ log, looks   │   │ log, looks   │   │ log, looks   │
│ up user in   │   │ up user in   │   │ up user in   │
│ hash map     │   │ hash map     │   │ hash map     │
└──────────────┘   └──────────────┘   └──────────────┘

No shuffle! Each mapper independently joins its split with the in-memory table.
```

**Cost**: Only the small table is transferred (broadcast to N mappers). The large table is read locally. For a 100 MB + 100 TB join with 1000 mappers: 100 MB x 1000 = 100 GB network transfer vs 101 TB for sort-merge.

#### Partitioned Join (Bucket Join)

Both datasets are pre-partitioned by the same key using the same hash function. Each mapper joins one partition pair — no shuffle, no broadcast.

```
Pre-partitioned data:
  Users:    partition 0 (user_id % 4 = 0), partition 1, partition 2, partition 3
  Activity: partition 0 (user_id % 4 = 0), partition 1, partition 2, partition 3

Mapper 0: joins Users/partition_0 with Activity/partition_0
Mapper 1: joins Users/partition_1 with Activity/partition_1
...

No shuffle, no broadcast — but requires data to be pre-partitioned identically.
```

**When to use which:**

| Strategy | When to Use | Network Cost | Requirement |
|----------|------------|--------------|-------------|
| Sort-merge (reduce-side) | Default, any size | Full shuffle of both tables | None |
| Broadcast (map-side) | One table fits in memory (<~2 GB) | Broadcast small table only | Small table |
| Partitioned | Both tables pre-partitioned by join key | None | Same partition scheme |

### Beyond MapReduce: Why MapReduce Lost

MapReduce dominated from 2004 to ~2013, then was replaced by Spark for almost all workloads. Understanding why is essential.

**MapReduce's three fatal limitations:**

1. **Materialization between stages**: Every MapReduce job writes its full output to HDFS before the next job can read it. A 5-stage pipeline means 5 full read-write cycles to disk. On a 10 TB intermediate dataset, that's 50 TB of unnecessary disk I/O.

2. **Rigid two-phase model**: Every computation must be expressed as `map` then `reduce`. A multi-stage pipeline (filter, join, aggregate, sort) requires chaining multiple MapReduce jobs, each with its own map and reduce phase — even when some stages don't need both.

3. **No iteration support**: Machine learning algorithms (gradient descent, PageRank) that iterate over the same dataset must re-read it from HDFS on every iteration. Spark keeps it in memory.

```
MapReduce: 3-stage pipeline
  Job 1: HDFS ──> Map ──> Reduce ──> HDFS (write full output)
  Job 2: HDFS (read again) ──> Map ──> Reduce ──> HDFS (write full output)
  Job 3: HDFS (read again) ──> Map ──> Reduce ──> HDFS
         ^^^^                                     ^^^^
         Full disk read                            Full disk write
         EACH STAGE                                EACH STAGE

Spark: same pipeline
  HDFS ──> Filter ──> Join ──> Aggregate ──> HDFS
           ^          ^        ^
           In-memory, pipelined — intermediate data
           stays in memory (spills to disk only if needed)
```

### Apache Spark: RDDs, DataFrames, and DAG Execution

Spark (Berkeley, 2012) replaced MapReduce by addressing all three limitations. It is the dominant batch processing engine today.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Spark Architecture"
        D[Driver Program<br/>SparkContext] --> CM[Cluster Manager<br/>YARN / K8s / Standalone]
        CM --> E1[Executor 1<br/>JVM process]
        CM --> E2[Executor 2<br/>JVM process]
        CM --> E3[Executor 3<br/>JVM process]

        E1 --> T1A[Task]
        E1 --> T1B[Task]
        E2 --> T2A[Task]
        E2 --> T2B[Task]
        E3 --> T3A[Task]
        E3 --> T3B[Task]
    end
```

**Core concepts:**

- **RDD (Resilient Distributed Dataset)**: The original Spark abstraction. An immutable, partitioned collection of records that can be operated on in parallel. RDDs support `map`, `filter`, `reduceByKey`, `join`, and dozens of other transformations. You rarely use raw RDDs today — DataFrames have replaced them.

- **DataFrame / Dataset API**: A higher-level API with schema information, enabling the Catalyst query optimizer to generate efficient execution plans. DataFrames are the standard way to write Spark code in 2025+.

- **Lazy evaluation**: Spark transformations (`map`, `filter`, `join`) don't execute immediately — they build a DAG (directed acyclic graph) of operations. Execution happens only when an **action** is called (`count()`, `collect()`, `save()`). This lets the optimizer see the full pipeline and optimize it.

- **DAG execution**: Instead of rigid map-reduce stages, Spark executes an arbitrary DAG of transformations. The DAG scheduler breaks the computation into **stages** at shuffle boundaries and pipelines non-shuffle operations within each stage.

```
Spark Execution DAG Example:

  read CSV ──> filter ──> map ──> ─── shuffle ──> reduceByKey ──> save
               │                       │
               └─── same stage ────────┘   (pipelined, no disk write between them)
                     (Stage 1)                  (Stage 2)

  Only the shuffle boundary requires writing to disk.
  Within a stage, everything is pipelined in memory.
```

- **Lineage-based fault tolerance**: Instead of replicating intermediate data (expensive), Spark remembers the lineage — the sequence of transformations used to compute each partition. If a partition is lost (executor crashes), Spark recomputes it from the parent data using the lineage graph. This is cheap because only the lost partition is recomputed, not the entire dataset.

```
Lineage Graph:
  RDD A (from HDFS) ──map──> RDD B ──filter──> RDD C ──reduceByKey──> RDD D

  If partition 3 of RDD C is lost:
    1. Check lineage: C[3] = filter(B[3]) = filter(map(A[3]))
    2. Re-read A[3] from HDFS (still there, immutable)
    3. Recompute B[3] = map(A[3])
    4. Recompute C[3] = filter(B[3])
    Done. Only partition 3 was recomputed.
```

**Spark word count (DataFrame API):**

```python
from pyspark.sql import SparkSession
from pyspark.sql.functions import explode, split, col

spark = SparkSession.builder.appName("WordCount").getOrCreate()

# Read → Transform → Action
(spark.read.text("s3://bucket/input/")
    .select(explode(split(col("value"), "\\s+")).alias("word"))
    .groupBy("word")
    .count()
    .orderBy(col("count").desc())
    .write.parquet("s3://bucket/output/word_counts"))
```

### Spark vs Flink for Batch

Both Spark and Flink can do batch and stream processing, but they approach it differently:

| Dimension | Spark | Flink |
|-----------|-------|-------|
| **Native model** | Batch (micro-batch for streaming) | Stream (batch as bounded stream) |
| **Batch processing** | Excellent — the dominant choice | Good — treats batch as a special case of streaming |
| **Stream processing** | Structured Streaming (micro-batch, higher latency) | True event-at-a-time (lower latency) |
| **State management** | Stateless batch; limited streaming state | Sophisticated state management (RocksDB backend) |
| **Ecosystem** | Massive — PySpark, Spark SQL, MLlib, Delta Lake | Smaller but growing — excellent for streaming-first architectures |
| **Adoption** | 80%+ of batch workloads | Dominant for true stream processing, growing for batch |

**Key insight**: Spark treats streaming as small batches (micro-batches of ~100ms-seconds). Flink treats batch as a bounded stream. For pure batch ETL, Spark is the industry standard. For low-latency stream processing, Flink wins. Many organizations use both — Spark for batch, Flink for streaming.

### Data Lake Architecture

Modern batch processing doesn't just run jobs — it manages a **data lake**: a centralized repository of structured and unstructured data stored in open formats on object storage (S3, GCS, Azure Blob).

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Data Sources"
        API[APIs / Services]
        DB[(Databases<br/>CDC)]
        LOG[Log Files]
        EV[Event Streams<br/>Kafka]
    end

    subgraph "Ingestion"
        API --> RAW
        DB --> RAW
        LOG --> RAW
        EV --> RAW
    end

    subgraph "Data Lake on S3/GCS"
        RAW[(Raw Zone<br/>Unprocessed data<br/>JSON, CSV, logs<br/>Immutable append-only)]
        RAW -->|"Spark / dbt<br/>Clean, validate,<br/>deduplicate"| CUR[(Curated Zone<br/>Cleaned data<br/>Parquet + Iceberg<br/>Schema enforced)]
        CUR -->|"Spark / dbt<br/>Aggregate,<br/>join, model"| CON[(Consumption Zone<br/>Business-ready tables<br/>Partitioned by date<br/>Optimized for queries)]
    end

    subgraph "Consumers"
        CON --> BI[BI Tools<br/>Tableau, Looker]
        CON --> ML[ML Training<br/>Feature stores]
        CON --> AD[Ad-Hoc Queries<br/>Trino, Athena]
    end
```

**Three zones:**

1. **Raw zone**: Data arrives exactly as produced — JSON from APIs, CSV exports, CDC events, log files. Append-only, immutable. This is the "source of truth" — you can always reprocess from raw.
2. **Curated zone**: Cleaned, validated, deduplicated data in columnar format (Parquet). Schema is enforced. This is where most joins and enrichment happen.
3. **Consumption zone**: Business-ready tables optimized for specific query patterns. Partitioned by date, pre-aggregated where appropriate. BI tools and ML pipelines read from here.

### Open Table Formats: Delta Lake, Apache Iceberg, Apache Hudi

Raw Parquet files on S3 have critical limitations: no ACID transactions (concurrent writes corrupt data), no schema evolution (adding a column requires rewriting all files), no time travel (can't query yesterday's version), and no efficient upserts (must rewrite entire partitions). **Open table formats** solve all of these problems by adding a metadata layer on top of Parquet files.

```
Traditional Data Lake (raw Parquet on S3):

  s3://lake/events/
    year=2024/month=01/part-00000.parquet
    year=2024/month=01/part-00001.parquet
    year=2024/month=02/part-00000.parquet

  Problems:
  - Two Spark jobs write to month=01 simultaneously → corrupt data
  - Schema change → must rewrite ALL files
  - "What did this table look like yesterday?" → impossible
  - Delete user data (GDPR) → rewrite entire partitions

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Open Table Format (e.g., Iceberg on S3):

  s3://lake/events/
    data/
      part-00000.parquet       ← Actual data files (unchanged)
      part-00001.parquet
      part-00002.parquet
    metadata/
      snap-1.avro              ← Snapshot 1: points to files {00000, 00001}
      snap-2.avro              ← Snapshot 2: points to files {00000, 00002}
      v1.metadata.json         ← Table metadata, schema, partition spec
      v2.metadata.json         ← Updated metadata (schema evolution)

  The metadata layer provides:
  ✓ ACID transactions (atomic swap of metadata pointer)
  ✓ Schema evolution (new metadata, old files still valid)
  ✓ Time travel (query any snapshot)
  ✓ Efficient deletes (mark files, compact later)
```

**The three open table formats:**

| Feature | Delta Lake | Apache Iceberg | Apache Hudi |
|---------|-----------|---------------|-------------|
| **Created by** | Databricks | Netflix | Uber |
| **Transaction log** | JSON-based `_delta_log/` | Avro-based snapshot metadata | Timeline-based `.hoodie/` |
| **Engine support** | Best with Spark (Databricks) | Engine-agnostic: Spark, Flink, Trino, Presto, Dremio | Spark, Flink, Presto |
| **Hidden partitioning** | No (user specifies partition columns) | Yes (partition transforms, users don't see partition columns in queries) | No |
| **Time travel** | Yes (versioned commits) | Yes (snapshot-based) | Yes (timeline-based) |
| **Concurrency** | Optimistic (transaction log) | Optimistic (atomic metadata swap) | Optimistic (timeline) |
| **Adoption trend** | Strong in Databricks ecosystem | Increasingly the industry standard — Netflix, Apple, LinkedIn, Adobe | Strong for incremental ingestion (CDC) |

### dbt (Data Build Tool): SQL-First Transformations

dbt has transformed data engineering by making the transformation layer SQL-first. Instead of writing Spark jobs in Python/Scala, data engineers write SQL models that dbt compiles and executes against the data warehouse or lake.

```
dbt Workflow:

  1. Define models as SQL files:
     models/
       staging/
         stg_orders.sql          ← SELECT ... FROM raw.orders (clean + rename)
         stg_customers.sql
       marts/
         fct_daily_revenue.sql   ← SELECT ... FROM {{ ref('stg_orders') }} (aggregate)
         dim_customers.sql       ← SELECT ... FROM {{ ref('stg_customers') }}

  2. dbt builds a DAG from {{ ref() }} calls:
     stg_orders ────────┐
                        ├──> fct_daily_revenue
     stg_customers ─────┤
                        └──> dim_customers

  3. dbt generates and runs SQL in the right order
  4. dbt runs tests: not_null, unique, accepted_values, relationships
  5. dbt generates documentation with lineage graphs
```

**Key insight about dbt**: dbt does NOT move data. It generates and runs SQL inside the data warehouse (Snowflake, BigQuery, Redshift, Databricks SQL). It separates **transformation logic** (SQL) from **orchestration** (when to run) and **execution** (where to run). This is why dbt complements Spark rather than replacing it — Spark moves and transforms data at the raw/curated layer; dbt transforms data within the warehouse at the curated/consumption layer.

### Workflow Orchestration

Batch pipelines involve dozens to thousands of interdependent jobs that must run in the right order, retry on failure, and alert on issues. Workflow orchestrators manage this complexity.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Airflow DAG: daily_etl"
        A[Extract from<br/>Postgres CDC] --> B[Load to S3<br/>raw zone]
        B --> C[Spark Job:<br/>Clean + validate]
        C --> D[Spark Job:<br/>Join with<br/>dim tables]
        D --> E[dbt run:<br/>Build mart tables]
        E --> F[dbt test:<br/>Data quality checks]
        F --> G[Notify Slack<br/>on completion]
        C --> H[Spark Job:<br/>ML feature<br/>extraction]
        H --> I[Update<br/>feature store]
    end
```

**Common orchestrators:**

| Orchestrator | Key Characteristics | Used By |
|-------------|-------------------|---------|
| **Apache Airflow** | Python DAGs, huge community, most popular open-source orchestrator | Airbnb (creator), most companies |
| **Netflix Maestro** | Handles 100K+ workflows, millions of jobs daily, declarative definitions | Netflix |
| **Prefect** | Modern Python-native, better developer experience than Airflow | Growing adoption |
| **Dagster** | Software-defined assets, strong typing, built-in data quality | Growing adoption |
| **Google Cloud Composer** | Managed Airflow | GCP users |
| **AWS Step Functions** | Serverless orchestration, JSON state machines | AWS-native pipelines |

## Production Reality

### Spark's Dominance for Batch ETL

Spark is the de facto standard for large-scale batch processing in 2025. The numbers are staggering:

- **Netflix** processes petabytes of data daily with Spark for recommendations, A/B test analysis, content analytics, and ETL. Their data platform runs tens of thousands of Spark jobs per day.
- **Uber** uses Spark for trip data processing, pricing model training, and ETA calculations. Their data lake processes hundreds of petabytes.
- **LinkedIn** runs one of the largest Spark deployments in the world for feed ranking, people-you-may-know, and ad analytics.

**How companies actually use Spark:**
- **PySpark** for data engineers: Python API is the most popular. Data engineers write PySpark for ETL jobs — ingesting from Kafka, cleaning data, writing to the lake.
- **Spark SQL** for analysts and dbt-on-Spark: SQL interface enables analysts to query data lake tables without writing Python.
- **Databricks** as managed Spark: Most companies don't run Spark on their own YARN/Kubernetes clusters. Databricks provides a managed Spark platform with auto-scaling, job scheduling, notebooks, and Unity Catalog for governance. It's the most common way to run Spark in 2025.
- **AWS EMR / Google Dataproc**: Cloud-managed Spark clusters for companies not using Databricks.

**Real performance characteristics:**
- A well-tuned Spark job processes 1-10 TB/hour on a 50-node cluster
- Shuffle is the bottleneck: a 10 TB shuffle can take 30-60 minutes on a moderate cluster
- Memory pressure is the most common failure mode: `OutOfMemoryError` during shuffle, skewed partitions with 100x more data than average, executor memory limits exceeded during broadcast joins

### Delta Lake vs Apache Iceberg

Both solve the same fundamental problem: making S3/GCS behave like a database (ACID, schema evolution, time travel) while keeping data in open formats.

**Delta Lake** (Databricks):
- Tight integration with Spark and Databricks. The `_delta_log/` directory stores a JSON transaction log. Each commit is a new JSON file listing which Parquet files were added/removed. Optimistic concurrency: two writers can conflict, and one retries.
- `OPTIMIZE` command compacts small files into larger ones. `Z-ORDER` clustering co-locates related data for faster queries.
- Dominant within the Databricks ecosystem. If you're using Databricks, you're using Delta Lake.

**Apache Iceberg** (Netflix):
- Created by Netflix, now an Apache top-level project. Engine-agnostic — works with Spark, Flink, Trino, Presto, Dremio, and more. This is its killer advantage over Delta Lake.
- **Hidden partitioning**: Users write `WHERE event_date = '2024-01-15'` and Iceberg automatically prunes to the right partition. No need to know the physical partitioning scheme. Delta Lake requires users to know about partition columns.
- **Time-travel queries**: `SELECT * FROM events FOR SYSTEM_TIME AS OF '2024-01-14'` queries yesterday's snapshot. Essential for reproducible ML training, debugging data pipeline issues, and regulatory compliance.
- Netflix chose Iceberg for their entire data lake on S3. Apple, LinkedIn, and Adobe have adopted Iceberg.
- Increasingly the industry standard for new data lake deployments. The engine-agnostic design means you're not locked into one compute engine.

**Both solve:**
- ACID transactions on object storage (no more corrupt data from concurrent writes)
- Schema evolution without rewriting data files
- Time travel for auditing and reproducibility
- Efficient partition pruning (skip files that can't contain matching rows)
- Row-level deletes and updates (for GDPR compliance)

### Netflix Data Platform Architecture

Netflix's data platform is one of the most sophisticated batch processing architectures in production, processing petabytes daily for recommendations, content decisions, and operational analytics.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Data Sources"
        MS[Microservices<br/>100s of services]
        CDC[Database CDC<br/>MySQL, Cassandra]
    end

    subgraph "Keystone Pipeline (Event Router)"
        MS --> KP[Keystone<br/>Event routing]
        CDC --> KP
        KP --> S3[(S3 Data Lake<br/>Apache Iceberg)]
        KP --> ES[(Elasticsearch<br/>Operational search)]
        KP --> HIVE[(Hive Tables)]
        KP --> K2[Secondary Kafka Topics]
        KP --> MANTIS[Mantis<br/>Stream Processing<br/>as a Service]
    end

    subgraph "Storage Layer"
        S3
        ICE[(Apache Iceberg<br/>Open table format<br/>on S3)]
    end

    subgraph "Compute Layer"
        ICE --> SPARK[Spark Jobs<br/>Batch ETL<br/>tens of thousands/day]
        ICE --> FLINK[Flink Jobs<br/>Stream processing<br/>each in own cluster]
        ICE --> TRINO[Trino<br/>Ad-hoc SQL queries]
    end

    subgraph "Orchestration"
        MAESTRO[Maestro<br/>Workflow Orchestrator<br/>100K+ workflows<br/>millions of jobs/day]
        MAESTRO --> SPARK
        MAESTRO --> FLINK
    end

    subgraph "Consumers"
        SPARK --> REC[Recommendation<br/>Models]
        SPARK --> AB[A/B Test<br/>Analysis]
        TRINO --> ANA[Analyst<br/>Dashboards]
    end
```

**Keystone pipeline**: Netflix's event routing system. Every microservice publishes events to Keystone, which routes them to the appropriate destinations — S3 (for batch), Elasticsearch (for operational search), Hive tables, secondary Kafka topics, and Mantis (Netflix's stream processing platform). Think of Keystone as a smart event bus that decouples producers from consumers.

**Maestro** (replacing Meson as workflow orchestrator): Handles hundreds of thousands of workflows and millions of jobs daily. Key differentiators:
- **Declarative workflow definitions**: Workflows are defined as data (YAML/JSON), not code (unlike Airflow's Python DAGs). This enables tooling to analyze, validate, and optimize workflows without executing them.
- **Dependency management**: Jobs declare what data they need (e.g., "table X, partition for yesterday"). Maestro waits until the dependency is satisfied before scheduling the job.
- **Retry policies and SLAs**: Each workflow has configurable retry policies (exponential backoff, max attempts) and SLA deadlines (alert if not completed by 6 AM).
- **Scale**: Maestro's architecture is designed for Netflix's scale — hundreds of thousands of concurrent workflows, millions of individual jobs. Airflow struggles at this scale due to its monolithic scheduler.

**Flink isolation model**: Each Flink streaming job runs in its own dedicated cluster, sharing only ZooKeeper for coordination and S3 for checkpoints. This isolation prevents one misbehaving job from affecting others — a lesson Netflix learned from shared compute platforms.

**Declarative reconciliation protocol**: Netflix's infrastructure management uses a declarative reconciliation approach. The desired state of infrastructure (clusters, jobs, configurations) is stored in AWS RDS as a single source of truth. A reconciliation loop continuously compares desired state with actual state and takes corrective action.

> *Source: Netflix Tech Blog — "Keystone Real-Time Stream Processing Platform" (2018), "Maestro: Netflix's Workflow Orchestrator" (2024), "Data Mesh — A Data Movement and Processing Platform" (2024)*

### dbt in Production

dbt (data build tool) has become the standard transformation layer for analytics engineering. It replaces custom Python ETL scripts with SQL models that are version-controlled, tested, and documented.

**How dbt works in practice:**
- **Models are SQL files**: Each `.sql` file is a `SELECT` statement that defines a table or view. dbt compiles `{{ ref('other_model') }}` references into the correct table names and executes SQL in dependency order.
- **Tests are assertions**: `not_null`, `unique`, `accepted_values`, `relationships` (foreign key integrity). Custom tests can be SQL queries that must return zero rows.
- **Documentation is YAML**: Each model has a `.yml` file describing its columns, their types, descriptions, and tests. dbt generates a documentation website with a lineage graph.
- **dbt does NOT move data**: It runs SQL inside the warehouse. dbt compiles your models into `CREATE TABLE AS SELECT ...` or `INSERT INTO ... SELECT ...` statements and executes them against Snowflake, BigQuery, Redshift, or Databricks SQL.

**When dbt is the right choice:**
- Transforming curated data into consumption-ready tables within a SQL warehouse
- Defining business logic (revenue calculations, user segmentation) in testable, version-controlled SQL
- Building a consistent semantic layer across the organization

**When you need Spark instead of dbt:**
- Processing raw data that's not in a SQL warehouse (JSON logs on S3, Kafka events)
- Transformations that require Python/Scala (ML feature engineering, complex parsing)
- Data volumes that exceed what a single SQL warehouse query can handle efficiently (multi-petabyte shuffles)
- Real-time or near-real-time processing

dbt and Spark are complementary, not competing. A typical pipeline: Kafka -> Spark (raw -> curated on S3/Iceberg) -> dbt (curated -> consumption in Snowflake).

### Workflow Orchestration at Scale

**Apache Airflow** is the most widely used open-source workflow orchestrator. Workflows are defined as Python DAGs (directed acyclic graphs). Each node in the DAG is an "operator" that runs a task — a Spark job, a dbt command, a SQL query, an API call. Airflow handles scheduling, dependency management, retries, and alerting.

**Airflow's limitations at Netflix scale:**
- Airflow's scheduler is a single process that scans all DAGs to determine what to run. At hundreds of thousands of DAGs, this becomes a bottleneck.
- DAGs are Python code, which makes them flexible but hard to validate, optimize, or analyze programmatically.
- Airflow was designed for batch scheduling, not for the hybrid batch/stream workflows that modern data platforms require.

**Netflix Maestro vs Airflow:**

| Dimension | Apache Airflow | Netflix Maestro |
|-----------|---------------|-----------------|
| Workflow definition | Python code (DAGs) | Declarative (YAML/JSON) |
| Scheduler architecture | Single scheduler process | Distributed, horizontally scalable |
| Scale | Thousands of DAGs | Hundreds of thousands of workflows, millions of jobs |
| Dependency model | DAG-level (task A before task B) | Data-level ("wait for table X, partition Y") |
| Use case | Most companies (sufficient scale) | Netflix scale (custom-built for their needs) |

For most companies, Airflow (or Dagster/Prefect) is sufficient. You build Maestro when Airflow's scheduler becomes the bottleneck — and that's a problem most companies will never have.

> *Source: Netflix Tech Blog — "Maestro: Netflix's Workflow Orchestrator" (2024), Apache Airflow documentation*

## Complexity / Performance Summary

| Dimension | MapReduce | Spark | Flink (Batch) |
|-----------|----------|-------|---------------|
| **Intermediate storage** | HDFS (disk) | Memory (spill to disk) | Memory (spill to disk) |
| **Shuffle cost** | Full disk write + read between stages | In-memory with sort-based shuffle | Pipelined, network-based shuffle |
| **Iteration performance** | Re-read from HDFS each iteration | Cache in memory across iterations | Cache in memory |
| **Latency per stage** | Minutes (disk I/O dominated) | Seconds-minutes (memory-dominated) | Seconds-minutes |
| **Throughput (10-node cluster)** | ~100 GB/hour | ~1-5 TB/hour | ~1-5 TB/hour |
| **Throughput (100-node cluster)** | ~1 TB/hour | ~10-50 TB/hour | ~10-50 TB/hour |
| **Fault tolerance** | Re-execute task | Lineage recomputation | Checkpoint-based |
| **Fault tolerance cost** | Low (small tasks) | Can be high (recompute from source) | Low (replay from checkpoint) |

**Shuffle performance rules of thumb:**
- Shuffle is the single biggest performance bottleneck in any distributed batch job
- A 10 TB shuffle on a 50-node cluster (10 Gbps network): ~20-40 minutes just for data transfer
- Skewed keys kill performance: if one key has 1000x more data than average, one reducer takes 1000x longer
- Map-side aggregation (combiners) can reduce shuffle volume by 10-100x for aggregation jobs
- Broadcast joins eliminate shuffle entirely for small tables — always check if one side fits in memory

**Data format performance:**

| Format | Read Speed | Write Speed | Compression | Schema Evolution | Best For |
|--------|-----------|-------------|-------------|-----------------|----------|
| CSV/JSON | Slow (parse text) | Fast (simple write) | Poor (1x) | None | Raw ingestion |
| Parquet | Very fast (columnar, predicate pushdown) | Moderate | Excellent (5-10x) | Limited | Analytical queries |
| Avro | Moderate | Fast | Good (3-5x) | Excellent | Schema evolution, Kafka |
| ORC | Very fast (columnar) | Moderate | Excellent (5-10x) | Moderate | Hive ecosystem |

## Connections to Other Modules

- **[[../06_stream_processing/stream_processing|06. Stream Processing]]**: Batch and stream are two ends of a continuum. The Kappa architecture argues you can do everything with stream processing (treat batch as a bounded stream). In practice, most organizations use both — Spark for batch, Flink for stream. The concepts transfer directly: shuffle in batch = repartition in streaming, reduce in batch = aggregate in a window.

- **[[../03_partitioning/partitioning|03. Partitioning]]**: MapReduce's shuffle phase is literally hash partitioning by key. The same concepts — hash vs range partitioning, hot keys, rebalancing — apply to both batch shuffle and database sharding. A skewed partition key in MapReduce causes the same problems as a hot shard in a database.

- **[[../../03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]]**: Parquet columnar format uses the same principles as ClickHouse and DuckDB column stores — column pruning, predicate pushdown, compression. LSM-tree compaction (merging sorted runs) is conceptually identical to the external merge-sort used in MapReduce's shuffle phase. Both are variations of the k-way merge algorithm.

- **[[../../03_databases/02_indexing/indexing|Module 03 — Indexing]]**: Data lake table formats (Iceberg, Delta Lake) maintain partition-level metadata that acts like a coarse-grained index — min/max statistics per file enable predicate pushdown, similar to B-tree zone maps or BRIN indexes in PostgreSQL.

- **[[../../../part_3_building_blocks/07_building_blocks/03_message_queues.md|Building Blocks — Message Queues]]**: Kafka is both a source and sink for batch jobs. Batch pipelines often read from Kafka topics that have been materialized to S3 (via Kafka Connect). The batch-stream boundary happens at Kafka: events flow through Kafka in real-time, then land on S3 for batch processing.

- **[[../../../part_3_building_blocks/07_building_blocks/09_blob_storage.md|Building Blocks — Blob Storage]]**: S3 is the foundation of every modern data lake. Understanding S3's consistency model (strong read-after-write since December 2020), request rate limits (~5,500 GET/3,500 PUT per prefix per second), and pricing model (cheap storage, expensive requests) is essential for designing batch pipelines.

- **[[../../../part_4_design_practice/08_high_level_design/14_log_aggregation.md|Design — Log Aggregation]]**: Log aggregation is a classic batch processing use case. Logs are collected, batched to S3, then processed by Spark jobs to build search indexes, compute metrics, and detect anomalies. Understanding batch processing helps you design the "cold path" of a log aggregation system.

- **[[../../../part_4_design_practice/08_high_level_design/16_video_transcoding.md|Design — Video Transcoding]]**: Video transcoding pipelines are batch processing systems — each video is a "job" that reads an input file, applies transformations (encoding at multiple resolutions/codecs), and writes output files. The orchestration (job queuing, priority, retry, resource allocation) uses the same patterns as batch workflow orchestration.

- **[[../../../part_4_design_practice/08_high_level_design/15_ab_testing_platform.md|Design — A/B Testing Platform]]**: A/B test metric computation is a batch processing problem. Daily or hourly Spark/dbt jobs compute experiment metrics (conversion rates, revenue impact, statistical significance) from event data. Netflix's experimentation platform runs thousands of these batch metric computations daily.

## Deep-Dive Questions

### 1. "Spark replaced MapReduce for most batch workloads. What specific limitations of MapReduce did Spark address? Why does Spark's in-memory processing not simply mean 'faster MapReduce'?"

**A strong answer touches on:**
- Three MapReduce limitations: disk materialization between stages, rigid map-reduce-only model, no iteration support. Spark addresses all three with in-memory DAG execution, arbitrary transformations, and RDD caching.
- Spark's in-memory processing is not just "cache intermediate data." The DAG scheduler pipelines operations within a stage (no intermediate write at all), the Catalyst optimizer rewrites query plans (predicate pushdown, join reordering), and lazy evaluation lets the optimizer see the full pipeline before executing.
- Lineage-based fault tolerance is a fundamentally different design than MapReduce's "write everything to HDFS for safety." Spark trades disk I/O for recomputation risk — usually a massive win, but can be expensive for long lineage chains (which is why `checkpoint()` exists).
- The programming model matters: DataFrames with a SQL-like API enabled the query optimizer, which generates better execution plans than hand-written MapReduce code.

### 2. "Netflix uses Apache Iceberg on S3 for their data lake. What problems do open table formats solve that raw Parquet files on S3 don't? Why not just use a traditional data warehouse like Snowflake?"

**A strong answer touches on:**
- Raw Parquet on S3 has no concurrency control (two writers corrupt data), no schema evolution (adding a column requires rewriting), no time travel, and no efficient deletes (GDPR compliance requires rewriting entire partitions).
- Iceberg adds a metadata layer: atomic commits (swap a metadata pointer), snapshot-based time travel, hidden partitioning (users don't need to know the physical layout), and schema evolution (new columns appear in metadata, old files still valid).
- Why not Snowflake? Cost and flexibility. At Netflix's scale (petabytes), Snowflake's compute-on-demand model becomes extremely expensive for heavy ETL. Iceberg on S3 gives Netflix cheap storage (~$23/TB/month), open format (not locked into one vendor), and engine flexibility (Spark, Flink, Trino all read the same tables). Snowflake charges for both storage and compute, and data is in a proprietary format.
- The real answer is "it depends on scale." For most companies under 100 TB, Snowflake or BigQuery is simpler and cheaper (no infrastructure to manage). At Netflix/Uber/LinkedIn scale, the economics flip — open formats on cheap object storage with BYO compute wins.

### 3. "The shuffle phase is the most expensive part of a MapReduce/Spark job. Explain what happens during shuffle, why it requires network transfer, and what optimizations Spark applies (map-side aggregation, sort-based shuffle)."

**A strong answer touches on:**
- Shuffle is an all-to-all data exchange: each mapper's output for key K must go to the reducer responsible for key K. If there are M mappers and R reducers, there are M x R network connections. For 1000 mappers and 200 reducers, that's 200,000 connections.
- Why network transfer is required: data locality means each mapper processes local data, but after mapping, records for the same key are scattered across all mappers. The only way to bring them together is network transfer.
- Spark's sort-based shuffle: mapper output is partitioned by `hash(key) % num_reducers`, sorted within each partition, and written to local disk. Reducers pull sorted chunks from each mapper and do a k-way merge. Sorting enables sequential disk I/O (instead of random) and enables merge-based operations downstream.
- Map-side aggregation (combiners): For associative/commutative operations (sum, count, max), Spark pre-aggregates on the mapper side before shuffling. Word count: instead of shuffling 1 million `(word, 1)` pairs, the combiner emits `(word, count_on_this_mapper)` — potentially 1000x reduction in shuffle volume.
- Skew handling: if one key has 1000x more data, one reducer gets 1000x more work. Mitigations: salted keys (add random prefix, aggregate in two stages), adaptive query execution (Spark 3.0+ detects skew at runtime and splits large partitions).

### 4. "Compare broadcast join vs sort-merge join for joining a 1TB table with a 100MB lookup table in Spark. When does each approach win? What happens if the small table is 10GB instead of 100MB?"

**A strong answer touches on:**
- Broadcast join: the 100 MB table is serialized, broadcast to every executor, and loaded into a hash map. Each task joins its partition of the 1 TB table against the in-memory hash map. No shuffle of the large table. Network cost: 100 MB x N executors (maybe 100 executors = 10 GB total). This is overwhelmingly better than sort-merge for this case.
- Sort-merge join: both tables are shuffled by the join key. Network cost: 1 TB + 100 MB shuffled. 10x more network transfer, plus disk spill for the 1 TB shuffle. Much slower.
- At 10 GB for the "small" table: broadcast becomes problematic. 10 GB x 100 executors = 1 TB of network transfer just for the broadcast, plus 10 GB of memory per executor consumed by the hash map. If executors have 8 GB of memory, the hash map doesn't fit.
- The threshold: Spark's `spark.sql.autoBroadcastJoinThreshold` defaults to 10 MB. In practice, teams increase this to 100 MB-1 GB depending on executor memory. Beyond ~2 GB, broadcast joins risk OOM errors.
- Advanced strategies for the 10 GB case: sort-merge is the default. If the 1 TB table is pre-bucketed (pre-partitioned) by the join key, Spark can do a bucket join without shuffle. This is why data lake table design (partitioning and bucketing strategy) matters so much.

### 5. "Netflix's Maestro orchestrates millions of batch jobs daily. What are the challenges of workflow orchestration at this scale? How does Maestro differ from Apache Airflow?"

**A strong answer touches on:**
- Scheduler bottleneck: Airflow's single-process scheduler scans all DAGs to determine runnable tasks. At hundreds of thousands of DAGs, this becomes the bottleneck — the scheduler can't keep up. Maestro uses a distributed, horizontally scalable scheduler.
- Dependency management at scale: Maestro uses data-level dependencies ("wait for table X, partition for 2024-01-15 to exist") rather than task-level dependencies ("wait for task A to finish"). This decouples workflows — workflow B doesn't need to know about workflow A's internals, only about the data it produces.
- Declarative vs imperative: Airflow DAGs are Python code (imperative). Maestro workflows are YAML/JSON (declarative). Declarative definitions enable programmatic analysis, validation, optimization, and migration — critical at Netflix's scale where manual review of hundreds of thousands of workflows is impossible.
- Failure handling: At millions of jobs/day, failures are constant (transient S3 errors, Spark executor OOMs, data arrival delays). Maestro has sophisticated retry policies, SLA tracking (alert if a pipeline misses its 6 AM deadline), and automatic escalation.
- For most companies, Airflow (or Dagster/Prefect) is the right choice. Maestro is a solution to a problem that only Netflix-scale companies have.

### 6. "dbt has transformed data engineering by making transformations SQL-first. What are the limitations of this approach? When do you need Spark instead of dbt?"

**A strong answer touches on:**
- dbt's power: version-controlled SQL, automated testing, documentation with lineage, modular and composable models. It brings software engineering practices (CI/CD, testing, code review) to data transformations.
- Limitation 1: dbt only generates SQL — it can only transform data that's already in a SQL warehouse. It can't read from Kafka, parse JSON logs on S3, or call external APIs. The "EL" in ELT must happen before dbt runs.
- Limitation 2: SQL is not great for everything. Complex feature engineering (sliding window statistics, text parsing, geospatial calculations), ML model training, and graph algorithms are awkward or impossible in SQL. Spark/Python is the right tool for these.
- Limitation 3: Scale. dbt runs SQL in the warehouse. If your warehouse is Snowflake and the query scans 50 TB, you're paying Snowflake compute prices. For very large transformations, Spark on your own cluster or EMR can be cheaper.
- Limitation 4: Real-time. dbt runs on a schedule (typically hourly or daily). If you need sub-second transformations, you need a stream processor (Flink, Kafka Streams), not dbt.
- The sweet spot: dbt for curated → consumption layer transformations within the warehouse. Spark for raw → curated layer transformations that involve data movement, complex parsing, or processing data outside the warehouse.

## Textbook References

| Topic | Primary Source | Secondary Source |
|-------|---------------|-----------------|
| Batch processing overview | DDIA Ch. 10: Batch Processing | — |
| MapReduce model and execution | MapReduce paper (Dean & Ghemawat, 2004) | DDIA Ch. 10 |
| Distributed filesystem (GFS/HDFS) | Google File System paper (Ghemawat et al., 2003) | DDIA Ch. 10 |
| Spark and RDDs | Spark RDD paper (Zaharia et al., 2012) | DDIA Ch. 10 (dataflow engines) |
| Join algorithms | DDIA Ch. 10 (map-side and reduce-side joins) | Database Internals Ch. 14 (distributed joins) |
| Data lake architecture | Databricks documentation, Iceberg specification | — |
| Open table formats | Apache Iceberg paper (Netflix, 2017) | Delta Lake paper (Databricks, 2020) |
| Workflow orchestration | Apache Airflow documentation | Netflix Tech Blog: Maestro (2024) |

**Recommended reading order:**
1. DDIA Chapter 10 — foundational, covers MapReduce, HDFS, joins, and dataflow engines
2. MapReduce paper — the original, surprisingly readable
3. Spark RDD paper — understand lineage and why RDDs matter
4. Netflix Tech Blog posts on Keystone, Maestro, and Iceberg — production reality at scale

## Exercises

### MapReduce Simulator (`exercises/mapreduce_sim.py`)

Implement a single-machine MapReduce framework that correctly executes the map, shuffle, and reduce phases.

**What you build:**
- A `MapReduceEngine` class with `map_phase()`, `shuffle_phase()`, and `reduce_phase()` methods
- The `shuffle_phase()` must partition mapper output by key, grouping all values for the same key together — this is the heart of MapReduce
- Two applications using your engine:
  1. **Word count**: Given a list of documents (strings), count the frequency of every word
  2. **Inverted index**: Given a list of `(doc_id, text)` pairs, build an inverted index mapping each word to the set of document IDs containing it

**What the tests verify:**
- Correct word counts for a corpus with known frequencies
- Correct inverted index: every word maps to exactly the documents containing it
- Shuffle correctness: all values for the same key arrive at the same reducer
- Multiple mappers and reducers process data in parallel (simulated)
- Custom partitioner: verify that a hash-based partitioner sends the same key to the same reducer

**System design connection**: This is exactly what happens inside Spark's `reduceByKey` and `groupByKey` operations — and at a higher level, what happens during the shuffle phase of any distributed join. When you're designing a Log Aggregation Pipeline (Exercise 14) and need to count log entries per service per hour, you're doing a distributed word count. When you're building a search engine for a RAG pipeline (Exercise 08), you're building an inverted index. Understanding shuffle mechanics helps you reason about why Spark jobs are slow (shuffle is the bottleneck) and how to optimize them (map-side aggregation, broadcast joins, pre-partitioning).
