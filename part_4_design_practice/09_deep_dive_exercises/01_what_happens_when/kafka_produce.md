# What Happens When: A Kafka Produce

## The Question

A producer calls `producer.send(new ProducerRecord("orders", orderId, orderJson))`. Walk me through everything that happens from the `send()` call until a consumer receives and processes this message.

## Why This Is Asked

This question tests a candidate's understanding of distributed messaging systems end-to-end. Interviewers are probing for:

- **Producer internals**: Does the candidate know about batching, partitioning, and the RecordAccumulator — or do they think `send()` is a single network call?
- **Durability vs performance trade-offs**: Can the candidate explain `acks=0` vs `acks=1` vs `acks=all` and when each is appropriate?
- **Replication mechanics**: Does the candidate understand ISR, high-water marks, and why `min.insync.replicas` matters?
- **Consumer semantics**: Can the candidate articulate at-least-once vs at-most-once vs exactly-once processing?
- **Performance reasoning**: Does the candidate understand why Kafka is fast (sequential I/O, zero-copy, batching)?

A staff engineer designing event-driven architectures must understand Kafka's guarantees at every layer, not just the client API.

## How to Approach

- **Start at the producer client**: Serialization and partitioning happen before any network I/O. The producer is not just a thin wrapper — it has significant client-side machinery.
- **Emphasize batching as the key design decision**: The RecordAccumulator and linger.ms are where latency vs throughput trade-offs are made explicit.
- **Walk through the broker write path**: Sequential writes, segment files, index structures. Kafka's storage layer is simple but deliberately designed.
- **Explain replication in terms of ISR and high-water mark**: These two concepts are the foundation of Kafka's durability and consistency model.
- **End with the consumer**: Fetch loop, offset management, and delivery semantics. The consumer side is where most application-level bugs live.

## The Walkthrough

### Step 1: Serialization

The `ProducerRecord` contains a topic ("orders"), a key (`orderId`), and a value (`orderJson`). Before anything else, the producer serializes both key and value into byte arrays using the configured serializers.

Common serializers:
- **StringSerializer**: UTF-8 encoding. Simple but no schema evolution.
- **JsonSerializer**: JSON bytes. Human-readable but no schema enforcement.
- **KafkaAvroSerializer** (with Confluent Schema Registry): Serializes using an Avro schema. The producer contacts the Schema Registry to register or look up the schema, and embeds the **schema ID** (4 bytes) as a magic byte prefix in the serialized payload. This enables schema evolution (backward/forward compatibility checks enforced by the registry).
- **Protobuf / JSON Schema serializers**: Similar pattern via Schema Registry.

The serialized key and value, plus any headers, form the record that enters the producer's internal pipeline.

#### What can go wrong

- **Schema Registry unavailable**: If using Avro/Protobuf with Schema Registry, the producer blocks until it can resolve the schema. Cache helps, but a cold start with a downed registry stops all production.
- **Serialization failures**: If the value doesn't conform to the schema (e.g., missing required field), serialization throws an exception before the record ever reaches the accumulator. This is a good thing — fail fast.
- **Message size exceeds `max.request.size`**: The serialized record exceeds the producer's configured maximum (default 1MB). The send fails immediately.

### Step 2: Partitioning

The partitioner determines which partition of the "orders" topic this record should go to. Kafka's default partitioning logic:

- **Key is present** (our case — `orderId`): `murmur2(keyBytes) % numPartitions`. This guarantees all records with the same key go to the same partition, which guarantees ordering per key.
- **Key is null**: The **sticky partitioner** (Kafka 2.4+) batches records to a single partition until the batch is full or `linger.ms` expires, then switches to another partition. This optimizes batching efficiency. Before 2.4, round-robin per record produced tiny batches.
- **Custom partitioner**: Applications can implement the `Partitioner` interface for domain-specific routing (e.g., route by geographic region, by customer tier).

The partition count is fixed at topic creation time (or expanded later, but expansion breaks key-based ordering guarantees for existing keys because the modulo changes).

#### What can go wrong

- **Hot partitions**: If key distribution is skewed (e.g., one `orderId` generates 90% of traffic), one partition gets overwhelmed while others sit idle. The solution is choosing a key with high cardinality and uniform distribution.
- **Partition count change breaks ordering**: If you increase partitions from 8 to 16, `murmur2("order-123") % 8` and `murmur2("order-123") % 16` may yield different partitions. Historical and future records for the same key may land in different partitions.

### Step 3: RecordAccumulator — Batching

The record does **not** immediately get sent over the network. Instead, it enters the **RecordAccumulator** — an in-memory buffer organized as a map of `TopicPartition → Deque<ProducerBatch>`.

A `ProducerBatch` accumulates records destined for the same partition. The batch is considered ready to send when either:
- The batch reaches `batch.size` (default 16,384 bytes / 16KB)
- The time since the first record was added exceeds `linger.ms` (default 0ms)
- The accumulator's total memory usage reaches `buffer.memory` (default 32MB)

With `linger.ms=0` (default), the batch is sent as soon as the sender thread picks it up — effectively one record per batch in low-throughput scenarios. Setting `linger.ms=5` to `linger.ms=20` allows the batch to accumulate more records before sending, dramatically improving throughput at the cost of a few milliseconds of added latency.

The accumulator uses a pool of pre-allocated `ByteBuffer` objects (`buffer.memory`) to avoid GC pressure. If the pool is exhausted, `send()` blocks for up to `max.block.ms` (default 60 seconds) before throwing a `BufferExhaustedException`.

#### What can go wrong

- **Buffer exhaustion under backpressure**: If the broker is slow or the network is congested, batches pile up in the accumulator. Once `buffer.memory` is full, producers block. This is Kafka's built-in backpressure mechanism — the producer slows down to match the broker's capacity.
- **linger.ms too high in latency-sensitive applications**: A `linger.ms=100` adds 100ms of latency to every record in the worst case. For real-time systems, this is unacceptable. For analytics pipelines, it's a great trade-off.

### Step 4: Sender Thread and Network Client

A dedicated **sender thread** (single-threaded, separate from the application thread) continuously polls the RecordAccumulator for ready batches and sends them as `ProduceRequest` RPCs to the appropriate broker.

The sender maintains a metadata cache mapping `TopicPartition → leader broker`. This metadata is refreshed via periodic `MetadataRequest` RPCs (every `metadata.max.age.ms`, default 5 minutes) or on-demand when a `NotLeaderForPartitionException` is received.

Requests are pipelined: up to `max.in.flight.requests.per.connection` (default 5) requests can be outstanding to a single broker simultaneously. This is critical for throughput — waiting for each response before sending the next would serialize all I/O on the network round-trip.

However, with `max.in.flight > 1` and `retries > 0`, **message ordering can be violated**: if batch 1 fails and is retried while batch 2 succeeds, batch 2's records appear before batch 1's in the log. Setting `enable.idempotence=true` (Kafka 3.0+ default) solves this by using sequence numbers per partition.

#### What can go wrong

- **Leader election during send**: If a broker fails and a new partition leader is elected, in-flight requests to the old leader fail. The producer refreshes metadata and retries. With `retries=Integer.MAX_VALUE` (default since Kafka 2.1), transient failures are retried indefinitely (bounded by `delivery.timeout.ms`, default 2 minutes).
- **Request timeout**: If the broker doesn't respond within `request.timeout.ms` (default 30 seconds), the request is treated as failed and retried.

### Step 5: Broker — Leader Receives ProduceRequest

The leader broker for the target partition receives the `ProduceRequest` and performs validation:

1. **Authorization**: ACL check — does this producer have WRITE permission on this topic?
2. **Topic and partition existence**: Is this a valid topic? Is this broker the leader for this partition?
3. **Message format validation**: CRC check, message version compatibility

The broker then **assigns an offset** to each record in the batch. Offsets are monotonically increasing, 64-bit integers, unique per partition. This offset is the record's permanent address in the log.

The broker appends the batch to the **active segment file** as a **sequential write**. This is a critical performance decision — sequential disk writes are orders of magnitude faster than random writes (even on SSDs, sequential writes avoid write amplification in the FTL).

The **record batch format** (Kafka 0.11+, also called "message format v2") is designed for efficiency:
- Batch header: producer ID, producer epoch, base offset, partition leader epoch, CRC, compression type, timestamp delta encoding
- Records within a batch use **varint-encoded deltas** for offset, timestamp, and key/value lengths — dramatically reducing per-record overhead (typically 1-3 bytes per field vs 8 bytes for a full long)
- The entire batch can be **compressed** (gzip, snappy, lz4, zstd) as a single unit — compressing multiple records together gets far better ratios than compressing individually

The broker stores the batch exactly as received from the producer — no deserialization, no re-serialization. This is critical for zero-copy reads later.

#### What can go wrong

- **Disk full**: If the broker's log directory runs out of space, it stops accepting writes. Monitoring `kafka.log.LogFlushRateAndTimeMs` and disk utilization is essential. Best practice: separate disks for OS and Kafka data, with alerts at 80% utilization.
- **Unclean leader election**: If `unclean.leader.election.enable=true` and all ISR replicas are down, a non-ISR replica can become leader — causing data loss for any records that hadn't replicated to it. In Kafka 3.0+, `unclean.leader.election.enable` defaults to `false`.
- **Compression CPU overhead**: Compression happens on the producer (CPU cost on the client) and decompression on the consumer. The broker stores compressed batches as-is. zstd offers the best compression ratio with moderate CPU cost; lz4 offers the best speed with moderate compression.

### Step 6: Segment File Structure

Each partition is stored as a directory on the broker's filesystem. Inside the directory, the log is broken into **segments**:

```
orders-0/
  00000000000000000000.log       # segment starting at offset 0
  00000000000000000000.index     # sparse offset → file position index
  00000000000000000000.timeindex # sparse timestamp → offset index
  00000000000000345678.log       # segment starting at offset 345678
  00000000000000345678.index
  00000000000000345678.timeindex
```

- **Active segment**: The newest segment file, still accepting writes. Only one active segment per partition.
- **Closed segments**: Immutable. A segment is closed when it reaches `log.segment.bytes` (default 1GB) or `log.roll.ms` (default 7 days).
- **Sparse index**: The `.index` file maps offsets to file positions, but not for every record — only every `log.index.interval.bytes` (default 4KB). Finding a specific offset involves: binary search in the sparse index to find the nearest lower entry, then a linear scan in the `.log` file.
- **Retention**: Segments are deleted when they exceed `log.retention.hours` (default 168 hours / 7 days) or when total partition size exceeds `log.retention.bytes` (default unlimited). Log compaction (`cleanup.policy=compact`) is an alternative that keeps the latest value per key.

#### What can go wrong

- **Segment deletion during active consumption**: If a slow consumer's offset points to a deleted segment, it gets an `OffsetOutOfRangeException`. It must reset to `earliest` (process duplicates) or `latest` (skip missed messages).
- **Log compaction lag**: If the compaction thread can't keep up (many keys, large log), the log grows unboundedly. `log.cleaner.threads` and `log.cleaner.io.max.bytes.per.second` tune this.

### Step 7: Replication

Kafka uses **leader-based replication**. For each partition, one broker is the leader and handles all reads and writes. The remaining replicas are followers.

Follower replicas **pull** from the leader by sending `FetchRequest` RPCs (they act as consumers of the leader's log). Each follower maintains its own fetch offset. The replication process:

1. Follower sends `FetchRequest` with its current offset
2. Leader responds with records from that offset forward
3. Follower appends records to its local log and advances its offset
4. Leader tracks each follower's offset and determines the **ISR (In-Sync Replicas)** set

A replica is "in-sync" if it has fetched records within `replica.lag.time.max.ms` (default 30 seconds) of the leader. The **high-water mark (HWM)** is the offset up to which ALL ISR replicas have acknowledged. Only records below the HWM are visible to consumers — this prevents consumers from reading records that might be lost if the leader fails.

#### What can go wrong

- **ISR shrinkage**: If replicas fall behind (slow disk, network issues, GC pauses), they're removed from ISR. If ISR shrinks to just the leader, `acks=all` degrades to `acks=1` — a single broker failure now causes data loss.
- **`min.insync.replicas`**: Setting this to 2 (with replication factor 3) ensures `acks=all` requires at least 2 replicas to acknowledge. If ISR < `min.insync.replicas`, the broker rejects writes with `NotEnoughReplicasException`. This trades availability for durability.

### Step 8: Acknowledgment to Producer

The broker sends a `ProduceResponse` back to the producer based on the `acks` configuration:

- **`acks=0`**: The broker does not send a response. Fire-and-forget. Maximum throughput, possible data loss. Used for metrics, logging where loss is tolerable.
- **`acks=1`**: Response sent after the leader writes the record to its local log. Fast. Data loss possible if the leader crashes before followers replicate.
- **`acks=all` (or `acks=-1`)**: Response sent after ALL ISR replicas acknowledge the write. Safest. Latency = leader write + slowest ISR replica write + network round-trips.

The producer's `send()` returns a `Future<RecordMetadata>`. The `RecordMetadata` contains: topic, partition, offset, timestamp, serialized key/value sizes. The application can register a callback via `send(record, callback)` that fires when the acknowledgment arrives (or on failure).

#### What can go wrong

- **Callback exceptions**: If the callback throws an exception, it runs in the sender thread and can block subsequent sends. Keep callbacks lightweight.
- **Silent data loss with `acks=1`**: The leader acknowledges, but crashes before replication completes. The new leader doesn't have the record. The producer got a success response for data that no longer exists.

### Step 9: Consumer — Fetch Loop

A consumer in a consumer group subscribes to the "orders" topic. The group coordinator (a broker) assigns partitions to consumers in the group via the **partition assignment protocol** (range, round-robin, sticky, or cooperative-sticky assignor).

Each consumer runs a fetch loop:

1. Sends `FetchRequest` to each partition's leader broker with: current offset, `fetch.min.bytes` (default 1), `fetch.max.wait.ms` (default 500ms), `fetch.max.bytes` (default 50MB)
2. The broker responds with records from the current offset up to the high-water mark, up to `max.partition.fetch.bytes` (default 1MB)
3. The consumer deserializes records and passes them to the application's `poll()` loop
4. The application processes records and commits offsets

The consumer commits its offset to the `__consumer_offsets` internal topic (a compacted topic with 50 partitions by default). This offset represents "I have processed all records up to this point."

#### What can go wrong

- **Consumer group rebalance storms**: When a consumer joins or leaves, all partition assignments may shuffle. During rebalance, no consumer processes any records. Frequent rebalances (e.g., from unstable consumers, long GC pauses exceeding `session.timeout.ms`) cause processing stalls. Cooperative rebalancing (incremental) reduces the blast radius.
- **Max poll interval exceeded**: If processing takes longer than `max.poll.interval.ms` (default 5 minutes), the consumer is considered dead and a rebalance is triggered.

### Step 10: Consumer — Offset Management and Delivery Semantics

The offset commit strategy determines the delivery semantics:

**At-least-once** (most common): Process records, then commit offset. If the consumer crashes after processing but before committing, it reprocesses those records on restart. The application must be **idempotent** — processing the same record twice must produce the same result.

**At-most-once**: Commit offset, then process records. If the consumer crashes after committing but before processing, those records are skipped. No duplicates, but possible data loss.

**Exactly-once** (Kafka transactions): Requires `enable.idempotence=true` on the producer (assigns a Producer ID and sequence numbers to detect duplicates) plus transactional semantics (`isolation.level=read_committed` on the consumer). The producer wraps `send()` + `sendOffsetsToTransaction()` in an atomic transaction. Either all records are written AND the offset is committed, or none are. This uses a two-phase commit protocol coordinated by the transaction coordinator broker.

#### What can go wrong

- **Auto-commit losing messages**: With `enable.auto.commit=true` (default), offsets are committed every `auto.commit.interval.ms` (default 5 seconds). If the consumer crashes between a commit and processing the next batch, records are lost (at-most-once). For critical data, use manual commit after processing.
- **Exactly-once overhead**: Transactions add latency (transaction coordinator round-trips) and complexity (fencing zombies with epoch numbers). Many systems opt for at-least-once + idempotent consumers as a simpler alternative.
- **Consumer lag as a system health indicator**: The difference between the log-end offset (latest produced offset) and the consumer's committed offset is the **consumer lag**. Growing lag means the consumer can't keep up with the production rate. Monitoring per-partition lag via `kafka.consumer:type=consumer-fetch-manager-metrics,client-id=*,topic=*,partition=*` (or via Burrow/Kafka Lag Exporter) is essential for operational health.

### Step 11: Zero-Copy Read Path

When the consumer's `FetchRequest` arrives at the broker, the read path is where Kafka's performance engineering truly shines:

1. The broker looks up the segment file and offset position using the sparse `.index` file (binary search to the nearest entry, then linear scan to the exact offset)
2. The broker does **not** read the data into user space. Instead, it uses the `sendfile()` system call (or `transferTo()` in Java NIO), which instructs the kernel to transfer data directly from the OS page cache to the network socket's kernel buffer
3. This **zero-copy** transfer avoids two memory copies and two context switches that a normal read+write path would incur:
   - Normal path: disk → page cache → user buffer → socket buffer → NIC (4 copies, 4 context switches)
   - Zero-copy path: disk → page cache → NIC (2 copies, 0 user-space context switches)

Because Kafka reads are typically sequential (consumers read offsets in order) and recent (most consumption is near the log tail), the OS page cache acts as an extremely effective read cache. The data written by the producer is often still in the page cache when the consumer fetches it, meaning **no disk I/O at all for real-time consumption**.

This is why Kafka brokers should NOT set a large JVM heap — the memory is better used by the OS page cache. A typical recommendation: 4-6GB JVM heap, rest of memory for page cache.

#### What can go wrong

- **Page cache thrashing**: If the working set (active segment files across all partitions) exceeds available memory, the OS evicts cached pages and re-reads from disk. Throughput drops dramatically. This is why Kafka's "it's all sequential I/O" story breaks down when you have too many partitions on one broker.
- **Consumers reading old data**: A consumer catching up from hours or days ago reads cold data not in page cache. This causes random-ish disk reads and can slow down real-time consumers by evicting their hot data from the page cache. Solution: tiered storage (Kafka 3.6+) moves old segments to cheaper object storage, keeping hot data on local disk.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Kafka's secret is sequential I/O plus zero-copy**: The broker never deserializes message content. On the write path, batches are appended sequentially to segment files. On the read path, the `sendfile()` syscall transfers data from the OS page cache directly to the network socket — bypassing user-space entirely. This is why a single broker can sustain 500MB/s+ of throughput on commodity hardware.

2. **The partition is both the unit of parallelism AND ordering**: Within a single partition, records are strictly ordered by offset. Across partitions, there is no ordering guarantee. This means your choice of partition key determines what ordering guarantees your application gets. Choose wisely: too few distinct keys = hot partitions; partition key changes = broken ordering for in-flight data.

3. **`acks=all` does not mean all replicas — it means all in-sync replicas**: If the ISR shrinks to just the leader (because followers are lagging and `min.insync.replicas=1`), then `acks=all` provides the same durability as `acks=1`. The `min.insync.replicas` setting is the real safety net. Setting it to 2 with a replication factor of 3 ensures that `acks=all` always waits for at least 2 replicas — at the cost of rejecting writes when fewer than 2 replicas are in sync.

4. **Consumer offsets are themselves a Kafka topic**: The `__consumer_offsets` topic stores consumer group offsets as compacted key-value pairs (key = group + topic + partition, value = committed offset). Kafka uses itself as its offset store. This is elegant but means offset commits have the same latency and durability characteristics as any other Kafka produce — including the same failure modes.

5. **The producer's `linger.ms` + `batch.size` is a textbook latency vs throughput trade-off**: With `linger.ms=0`, each record is sent individually — lowest latency, worst throughput, maximum network overhead. With `linger.ms=5-20`, the producer waits a few milliseconds to fill up batches — dramatically improving throughput (often 10-50x) with minimal perceived latency increase. This is the single most impactful producer tuning parameter.

6. **Log compaction turns Kafka into a database**: With `cleanup.policy=compact`, Kafka retains the latest value for every key indefinitely (deleting only older versions of the same key). This transforms a Kafka partition from an ephemeral event stream into a durable changelog or key-value store. Kafka Streams' KTable abstraction builds directly on this — a materialized view backed by a compacted topic. This is how Kafka can serve as both a message broker and a source-of-truth state store.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]], [[../../../part_1_foundations/01_operating_systems/04_persistence/persistence|Persistence]], [[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]], [[../../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]], [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]]
- **Related deep-dives**: [[../02_why_did_they_choose/kafka_append_log|Kafka's Append-Only Log]], [[../03_your_system_is_broken/kafka_consumer_lag|Kafka Consumer Lag]]
- **Design exercises**: [[../../08_high_level_design/13_realtime_analytics|Real-Time Analytics]], [[../../08_high_level_design/14_log_aggregation|Log Aggregation]], [[../../08_high_level_design/19_ad_click_aggregator|Ad Click Aggregator]]
