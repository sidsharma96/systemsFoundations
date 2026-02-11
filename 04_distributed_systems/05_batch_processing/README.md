# Batch Processing

Batch processing systems process large amounts of data by running jobs that read input, perform computations, and produce output. Unlike online systems where response time matters, batch systems optimize for throughput.

## Learning Objectives

After completing this section, you will understand:

1. The Unix philosophy and its application to data processing
2. MapReduce programming model and execution
3. Distributed filesystems (HDFS)
4. Join algorithms in distributed systems
5. Modern dataflow engines (Spark, Flink)

## Core Concepts

### Three Types of Systems

| Type | Latency | Example | Metric |
|------|---------|---------|--------|
| **Online (Services)** | ms | Web server | Response time |
| **Batch (Offline)** | hours | Daily reports | Throughput |
| **Stream (Near-real-time)** | seconds | Analytics | Latency + Throughput |

### The Unix Philosophy

Unix pipes embody key principles that apply to large-scale batch processing:

```bash
# Find top 5 URLs in web server log
cat /var/log/nginx/access.log |
  awk '{print $7}' |
  sort |
  uniq -c |
  sort -r -n |
  head -n 5
```

**Key principles:**
1. **Do one thing well** - Each tool has a single purpose
2. **Expect output to be input** - Composable interfaces
3. **Use text streams** - Universal data format
4. **Immutable inputs** - Don't modify source data

### Why This Matters at Scale

```
Unix Pipeline:
stdin -> [sort] -> stdout

MapReduce:
HDFS -> [Mapper] -> shuffle -> [Reducer] -> HDFS

Same principles, distributed across 1000s of machines!
```

## MapReduce

### The Programming Model

```
Input     ->   Map      ->   Shuffle    ->   Reduce   ->   Output
(records)    (extract      (sort by       (aggregate)    (results)
             key-value)    key)

Example: Word Count
"hello world"  ->  (hello,1)   ->  (hello,[1,1]) -> (hello,2)
"hello foo"    ->  (world,1)       (world,[1])     (world,1)
               ->  (hello,1)       (foo,[1])       (foo,1)
               ->  (foo,1)
```

### MapReduce Job Execution

```
                    +---> Mapper ---> Sort --+
                    |                        |
Input Splits --+---> Mapper ---> Sort -------|---> Shuffle ---> Reducer ---> Output
               |                             |         ^              |
               +---> Mapper ---> Sort -------+         |              |
                                                       |              |
                              Partition by key --------+              v
                              (same key to same reducer)           HDFS
```

### Distributed Execution

1. **Input splitting**: Large files split into ~128MB chunks
2. **Map phase**: Each mapper processes one split locally
3. **Shuffle**: Framework sorts and routes by key
4. **Reduce phase**: Each reducer processes one key range

**Key insight**: Mappers run on nodes storing the data (data locality)

```
Node 1 (has split A)     Node 2 (has split B)
+------------------+     +------------------+
| Mapper A runs    |     | Mapper B runs    |
| locally here     |     | locally here     |
+------------------+     +------------------+
        |                        |
        +------------------------+
                   |
                   v
             Network shuffle
                   |
        +----------+----------+
        |                     |
   +----v----+           +----v----+
   | Reducer |           | Reducer |
   | (keys   |           | (keys   |
   |  A-M)   |           |  N-Z)   |
   +---------+           +---------+
```

## HDFS (Hadoop Distributed File System)

### Architecture

```
+---------------+
|   NameNode    |  <- Metadata: which blocks on which nodes
+-------+-------+
        |
+-------+-------+-------+
|       |       |       |
v       v       v       v
DataNode  DataNode  DataNode  DataNode
(blocks)  (blocks)  (blocks)  (blocks)

File stored as blocks (128MB), replicated 3x
```

### Key Properties

- **Shared-nothing**: Commodity hardware, no SAN
- **Fault tolerance**: Block replication (typically 3x)
- **Write-once**: Optimized for append, not random writes
- **Data locality**: Computation moves to data

## Join Algorithms in MapReduce

### Problem: Joining Large Datasets

```
Users table (1TB):        Activity log (100TB):
user_id, name             user_id, action, timestamp
-------                   ---------
1, Alice                  1, view, 2024-01-01
2, Bob                    1, click, 2024-01-01
                          2, view, 2024-01-01
```

### Sort-Merge Join

Both datasets sorted by join key, then merged.

```
Mapper (users):   (user_id, ("user", name))
Mapper (activity): (user_id, ("activity", action))

After shuffle, reducer sees:
user_id=1: [("user", "Alice"), ("activity", "view"), ("activity", "click")]

Reducer outputs:
(1, Alice, view)
(1, Alice, click)
```

### Broadcast Join (Map-Side Join)

When one dataset is small, broadcast it to all mappers.

```
Small table (users) -> loaded into every mapper's memory

+--------+     +--------+     +--------+
| Mapper |     | Mapper |     | Mapper |
| users  |     | users  |     | users  |
| in RAM |     | in RAM |     | in RAM |
+--------+     +--------+     +--------+
    |              |              |
Large table partitions (activity)

No shuffle needed! Much faster.
```

### Partitioned Join

Both datasets pre-partitioned by join key.

```
Users partitioned by user_id % 10
Activity partitioned by user_id % 10

Partition 0 of users joins with partition 0 of activity
(no shuffle, each mapper handles one partition pair)
```

## Beyond MapReduce: Dataflow Engines

### Limitations of MapReduce

1. **Materialization**: Every stage writes to disk
2. **Rigid**: Only map and reduce operations
3. **Inefficient**: Multiple jobs for complex pipelines

### Modern Engines: Spark, Flink

```
MapReduce Pipeline:
Job 1: Map -> Reduce -> HDFS
Job 2: Map (read HDFS) -> Reduce -> HDFS
Job 3: Map (read HDFS) -> Reduce -> HDFS

Spark Pipeline:
Map -> Shuffle -> Map -> Shuffle -> Reduce
      ^-- In-memory, pipelined --^
```

### Key Improvements

| Feature | MapReduce | Spark/Flink |
|---------|-----------|-------------|
| Intermediate data | Disk | Memory (spill to disk) |
| Operations | Map, Reduce | Many (filter, join, aggregate...) |
| Iteration | Multiple jobs | Single job with loops |
| DAG | Linear | Arbitrary |

### Spark Example

```python
# Word count in Spark
text_file = spark.read.text("hdfs://input.txt")
counts = text_file \
    .flatMap(lambda line: line.split()) \
    .map(lambda word: (word, 1)) \
    .reduceByKey(lambda a, b: a + b)
counts.saveAsTextFile("hdfs://output")
```

## Fault Tolerance

### MapReduce Approach

- Deterministic functions (same input -> same output)
- Failed tasks re-executed on different node
- Output written to temporary location, renamed on success

### Spark Approach (Lineage)

```
RDD A -> map -> RDD B -> filter -> RDD C

If partition of RDD C lost:
1. Check lineage: C = filter(B) = filter(map(A))
2. Recompute from A (or checkpoint)
```

## Output Usage Patterns

### Building Search Indexes

```
Batch job builds index:
Documents -> MapReduce -> Index files

Index files copied to search servers:
[Search 1]  [Search 2]  [Search 3]
  index       index       index

Queries go to search servers (not Hadoop)
```

### Building ML Models

```
Training data -> Batch job -> Model file
                              (serialized model)

Model deployed to serving system:
Request -> [ML Serving] -> Prediction
              ^
              |
           Model file
```

### Materializing Views

```
Raw events -> Batch aggregation -> Summary tables

Summary tables used for dashboards:
User reads summary table (pre-computed)
instead of running query on raw data
```

## Comparison with Databases

| Aspect | Batch Processing | OLTP Database |
|--------|------------------|---------------|
| Data size | PB | GB-TB |
| Query latency | Minutes-hours | Milliseconds |
| Data model | Unstructured/semi | Structured |
| Schema | Read-time | Write-time |
| Fault handling | Retry task | Transaction rollback |

## References

### Primary Reading
- **DDIA Chapter 10**: Batch Processing
- "MapReduce: Simplified Data Processing on Large Clusters" - Dean & Ghemawat (2004)

### Tools
- Apache Hadoop (MapReduce + HDFS)
- Apache Spark
- Apache Flink
- Apache Beam (unified API)

### Papers
- "The Google File System" - Ghemawat et al. (2003)
- "Resilient Distributed Datasets" (Spark) - Zaharia et al. (2012)

## Exercises

1. **[mapreduce_tracing.md](./exercises/mapreduce_tracing.md)**: Trace data through MapReduce jobs
2. **[join_strategies.md](./exercises/join_strategies.md)**: Choose join algorithms for scenarios
