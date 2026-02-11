# Stream Processing

Stream processing handles unbounded data that arrives continuously over time. Unlike batch processing which operates on fixed datasets, stream processing must handle data that never ends.

## Learning Objectives

After completing this section, you will understand:

1. Event streams and messaging systems
2. Log-based message brokers (Kafka)
3. Change Data Capture (CDC)
4. Event Sourcing patterns
5. Stream processing frameworks and windowing
6. Exactly-once semantics

## Core Concepts

### Batch vs Stream

| Aspect | Batch | Stream |
|--------|-------|--------|
| Input | Bounded (finite) | Unbounded (infinite) |
| Processing | All at once | Continuous |
| Latency | Hours | Seconds to minutes |
| Output | Complete result | Progressive updates |
| Reprocessing | Easy (re-run job) | Requires replay |

### What is an Event?

An event is a small, self-contained, immutable record of something that happened:

```json
{
  "event_type": "page_view",
  "timestamp": "2024-01-15T10:30:00Z",
  "user_id": "user_123",
  "page": "/products/widget",
  "session_id": "sess_456"
}
```

## Messaging Systems

### Traditional Message Brokers (RabbitMQ, ActiveMQ)

```
Producer --> [Queue] --> Consumer

Features:
- Transient storage (delete after delivery)
- At-least-once or at-most-once delivery
- Flexible routing (exchanges, bindings)
- Message acknowledgment
```

**Delivery Guarantees:**

| Guarantee | Behavior | Use Case |
|-----------|----------|----------|
| At-most-once | May lose messages | Metrics (acceptable loss) |
| At-least-once | May duplicate | Important events |
| Exactly-once | Neither lost nor duplicated | Financial transactions |

### Log-Based Message Brokers (Kafka)

```
Producer -> [Log Partition] -> Consumer
              ^
              |
         Append-only, durable

Topic "orders" with 3 partitions:
+------------------+
| P0: [0][1][2][3] |  <- Messages appended
+------------------+
| P1: [0][1][2]    |
+------------------+
| P2: [0][1][2][3][4]|
+------------------+

Consumer tracks offset:
  "Consumer A at P0:2, P1:1, P2:3"
```

**Key Properties:**
- Messages stored durably (days/weeks)
- Consumers read by offset (replayable)
- Partitions enable parallelism
- Order guaranteed within partition

## Apache Kafka Architecture

### Topics and Partitions

```
Topic: user-events
  Partition 0: Events for user_ids 0-999
  Partition 1: Events for user_ids 1000-1999
  Partition 2: Events for user_ids 2000-2999

Partitioning key = user_id
All events for same user go to same partition
-> Ordered per user
```

### Consumer Groups

```
Consumer Group A (3 consumers):
  Consumer A1 <- Partition 0
  Consumer A2 <- Partition 1
  Consumer A3 <- Partition 2

Consumer Group B (2 consumers):
  Consumer B1 <- Partitions 0, 1
  Consumer B2 <- Partition 2

Each group sees ALL messages
Within a group, partitions divided among consumers
```

### Producer Guarantees

```python
# Fire and forget (at-most-once)
producer.send("topic", message)

# Wait for ack (at-least-once)
producer.send("topic", message).get()

# Idempotent producer (exactly-once to Kafka)
producer = KafkaProducer(enable_idempotence=True)
```

## Change Data Capture (CDC)

CDC captures changes from a database and streams them as events.

### Why CDC?

```
Problem: Multiple systems need same data
         +-> Search Index
Database -+-> Cache
         +-> Analytics

Traditional: Each system polls database
  - Inefficient
  - Different systems may see different state
  - Doesn't capture history

CDC: Database streams changes
Database -> [CDC] -> [Kafka] -> Search Index
                            -> Cache
                            -> Analytics
```

### CDC Methods

**1. Database Log Mining**
```
Read database's write-ahead log (WAL)
  PostgreSQL: logical replication
  MySQL: binlog
  MongoDB: oplog

Tools: Debezium, Maxwell, Canal
```

**2. Trigger-Based**
```sql
CREATE TRIGGER user_changes AFTER UPDATE ON users
FOR EACH ROW
  INSERT INTO changes_queue (old_data, new_data);
```

**3. Polling**
```sql
-- Requires updated_at column
SELECT * FROM users WHERE updated_at > ?
```

### Debezium CDC Example

```
PostgreSQL -> Debezium Connector -> Kafka Topic

Kafka message for INSERT:
{
  "op": "c",  // c=create, u=update, d=delete
  "before": null,
  "after": {"id": 1, "name": "Alice", "email": "alice@example.com"},
  "source": {"table": "users", "lsn": 12345}
}
```

## Event Sourcing

Instead of storing current state, store the sequence of events that led to it.

### Traditional vs Event Sourcing

```
Traditional (current state):
+------------------------+
| account_id | balance   |
| 123        | 500       |
+------------------------+

Event Sourcing (event log):
+----+----------+--------+----------+
| id | event    | amount | balance  |
+----+----------+--------+----------+
| 1  | deposit  | 1000   | 1000     |
| 2  | withdraw | 200    | 800      |
| 3  | withdraw | 300    | 500      |
+----+----------+--------+----------+

Current balance = replay all events
```

### Benefits

1. **Complete audit trail** - Every change recorded
2. **Debugging** - Replay to any point in time
3. **Event-driven integration** - Other services subscribe to events
4. **Temporal queries** - What was state at time T?

### Challenges

1. **Event schema evolution** - Old events may have old schema
2. **Storage growth** - Events accumulate forever
3. **Query complexity** - Must derive current state
4. **Snapshots needed** - Periodically save current state

### CQRS (Command Query Responsibility Segregation)

```
Commands (writes):        Queries (reads):
  |                           ^
  v                           |
[Event Store] --events--> [Read Models]
   (append)                (materialized views)

Write optimized for appending events
Read optimized for queries (different data structure)
```

## Stream Processing Frameworks

### Comparison

| Framework | Latency | Throughput | Exactly-Once | State |
|-----------|---------|------------|--------------|-------|
| Kafka Streams | Low | High | Yes | RocksDB |
| Apache Flink | Very low | Very high | Yes | RocksDB |
| Apache Spark Streaming | Medium | High | Yes | Memory |
| Apache Storm | Low | Medium | At-least-once | External |

### Processing Patterns

**Stateless Operations:**
```
filter: events.filter(e => e.type == "error")
map: events.map(e => transform(e))
flatMap: events.flatMap(e => explode(e))
```

**Stateful Operations:**
```
count: events.groupBy("user").count()
aggregate: events.groupBy("user").sum("amount")
join: stream1.join(stream2).on("user_id")
```

## Windowing

When aggregating streams, you need to define time boundaries.

### Window Types

```
Tumbling Window (fixed, non-overlapping):
|----1----|----2----|----3----|
Time: 0    10    20    30

Events in window 1: [0-10)
Events in window 2: [10-20)
No overlap

Hopping Window (fixed, overlapping):
|------1------|
    |------2------|
        |------3------|
Window size: 10, hop: 5
Events may appear in multiple windows

Sliding Window (continuous):
Triggered for each event
"Last 5 minutes" recalculated continuously

Session Window (dynamic):
|--session1--|          |--session2--|
Activity gap defines session boundaries
```

### Event Time vs Processing Time

```
Event time: When event actually occurred
Processing time: When event reaches processor

Event (created 10:00) arrives at processor (10:05)
  Event time: 10:00
  Processing time: 10:05

Problem: Late-arriving events!
  Window [10:00-10:10] closed at 10:10
  Event with event_time 10:03 arrives at 10:12
  -> Should it be included?
```

### Watermarks

```
Watermark: Assertion that "no more events before time T"

Stream: [10:00] [10:02] [watermark:10:05] [10:08] [10:03-late!]

When watermark T arrives:
  - Windows ending before T can be closed
  - Late events can be dropped or handled specially

Watermark strategies:
  - Fixed delay: watermark = max_event_time - 5min
  - Heuristic: Based on observed lateness
```

## Exactly-Once Processing

### Challenges

```
1. Producer sends event
2. Event written to Kafka
3. ACK lost in network
4. Producer retries -> Duplicate!

Or:
1. Consumer processes event
2. Consumer crashes before committing offset
3. Consumer restarts, reprocesses -> Duplicate!
```

### Solutions

**Idempotent Operations:**
```
Instead of: count += 1
Use: count = max(count, event.sequence_number)

Or: Deduplicate by event_id
```

**Transactional Processing (Kafka):**
```
1. Begin transaction
2. Consume from input topic
3. Process
4. Produce to output topic
5. Commit offset AND output atomically
6. Commit transaction
```

**Two-Phase Commit:**
```
For external systems (database + Kafka):
1. Prepare: Write to both, mark pending
2. Commit: Confirm both writes

Expensive, but guarantees consistency
```

## Real-World Architecture

### Lambda Architecture

```
       Batch Layer (accurate, slow)
      /                            \
Input --                            --> Serving Layer --> Queries
      \                            /
       Speed Layer (fast, approximate)

Batch: MapReduce, runs periodically, complete reprocessing
Speed: Stream processing, real-time updates
Serving: Merge batch and speed results

Problems: Two codebases, complexity
```

### Kappa Architecture

```
Input -> [Kafka] -> Stream Processing -> Output
            |
            +-> Reprocessing (replay from beginning)

Single codebase (stream processing)
Kafka stores history for replay
Reprocess by consuming from offset 0
```

## References

### Primary Reading
- **DDIA Chapter 11**: Stream Processing
- "Kafka: The Definitive Guide" - Narkhede et al.

### Papers
- "The Log: What every software engineer should know" - Jay Kreps
- "Discretized Streams: Fault-Tolerant Streaming" (Spark Streaming)
- "MillWheel: Fault-Tolerant Stream Processing at Internet Scale" (Google)

### Tools
- Apache Kafka
- Apache Flink
- Apache Kafka Streams
- Debezium (CDC)

## Exercises

1. **[kafka_concepts.md](./exercises/kafka_concepts.md)**: Kafka architecture and guarantees
2. **[stream_processing_patterns.md](./exercises/stream_processing_patterns.md)**: Windowing and stateful processing
3. **[cdc_design.md](./exercises/cdc_design.md)**: Design CDC pipelines
