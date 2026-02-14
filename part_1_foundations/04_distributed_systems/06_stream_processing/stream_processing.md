# Stream Processing

## What Is It?

Stream processing is the continuous, incremental processing of unbounded data as it arrives. Unlike batch processing, which operates on a complete, finite dataset and produces a result when it finishes, stream processing operates on data that *never ends* — events flow in, get processed, and results are emitted with low latency, often within seconds. Every notification you receive, every real-time dashboard you check, every fraud alert that fires on your credit card — these are stream processing systems at work.

The core abstraction is the **event**: a small, self-contained, immutable record of something that happened at a specific point in time. An event might be a user click, a payment authorization, a sensor reading, or a database row change. Events are produced by **producers**, stored durably in a **log** (typically Kafka), and consumed by **consumers** that transform, aggregate, join, and route them. The combination of an append-only log, consumer group coordination, and windowed aggregation gives you a complete framework for building real-time data pipelines.

Stream processing isn't just "fast batch processing." It introduces fundamentally different challenges: **event time vs processing time** (when did something happen vs when did you hear about it), **windowing** (how do you aggregate infinite data), **watermarks** (when is it safe to close a window), and **exactly-once semantics** (how do you avoid processing an event twice in a distributed system). These concepts appear in nearly every production data system — Kafka, Flink, Spark Streaming, Kafka Streams — and in every design interview that involves real-time data: analytics dashboards, notification systems, payment processing, log aggregation.

Understanding stream processing at the implementation level connects directly to [[../04_consensus/consensus|consensus]] (Kafka's ISR mechanism), [[../../03_databases/04_recovery/recovery|WAL-based recovery]] (CDC reads the database's WAL), [[../02_replication/replication|replication]] (CDC is replication to external systems), and [[../05_batch_processing/batch_processing|batch processing]] (the Lambda/Kappa architecture debate). Martin Kleppmann's "Turning the Database Inside Out" thesis makes the connection explicit: a database's WAL is an event log, its indexes are materialized views derived from that log, and its replication is event streaming. Once you see this, databases and stream processors become different points on the same continuum.

## How It Works

### What Is an Event?

An event is a small, self-contained, immutable record of something that happened:

```json
{
  "event_type": "payment_authorized",
  "event_id": "evt_8f3a2b1c",
  "timestamp": "2025-03-15T14:22:03.847Z",
  "user_id": "user_91827",
  "amount_cents": 4999,
  "currency": "USD",
  "merchant_id": "merch_stripe_demo",
  "idempotency_key": "idem_x7k9m2"
}
```

Key properties:
- **Immutable**: Once produced, an event never changes. You don't update "payment_authorized" — you produce a new event "payment_refunded."
- **Self-contained**: Contains everything needed to understand what happened, without requiring a database lookup.
- **Ordered within a partition**: Events for the same entity (user, order, device) are ordered. Cross-entity ordering is not guaranteed.
- **Timestamped**: Every event carries the time it *actually happened* (event time), which may differ from when it was processed.

### Messaging Systems: Brokers vs Logs

There are two fundamentally different models for moving events between producers and consumers:

```
Traditional Message Broker (RabbitMQ, ActiveMQ, SQS):

  Producer ──> [ Exchange ] ──> [ Queue ] ──> Consumer
                  │                            │
                  │  routing rules              │  ACK
                  │  (fanout, topic, direct)    │  (message deleted)
                  v                            v
              [ Queue 2 ] ──> Consumer 2

  - Messages deleted after acknowledgment
  - No replay (once consumed, gone)
  - Flexible routing (exchanges, bindings, DLQs)
  - Great for task distribution, work queues
  - Consumer doesn't track position — broker does

────────────────────────────────────────────────────

Log-Based Message Broker (Kafka, Redpanda, Pulsar):

  Producer ──> [ Topic Partition ] ──> Consumer (tracks offset)
                     │
                append-only, durable, ordered
                     │
               [0][1][2][3][4][5][6][7]...
                           ^
                     consumer offset = 5
                     (consumer controls position)

  - Messages retained for days/weeks/forever (configurable)
  - Replay by resetting offset to any position
  - Order guaranteed within partition
  - Consumer tracks own position (offset)
  - Great for event streaming, CDC, replay
```

**When to use which:**

| Use Case | Traditional Broker | Log-Based (Kafka) |
|----------|-------------------|-------------------|
| Task queue (email sending) | RabbitMQ | Overkill |
| Event streaming | Poor fit | Kafka |
| Multiple consumers need same data | Requires fanout exchange | Consumer groups — free |
| Replay / reprocessing | Not possible | Reset offset |
| Order guarantees | Per-queue only | Per-partition |
| Backpressure | Queue depth grows, may OOM | Consumers fall behind, data stays on disk |

### Kafka Architecture in Detail

Apache Kafka is the dominant log-based message broker. Understanding its architecture in detail is essential for staff-level engineering.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Kafka Cluster (3 Brokers)"
        subgraph "Broker 0"
            P0L["Topic: orders<br/>Partition 0 (Leader)"]
            P1F1["Topic: orders<br/>Partition 1 (Follower)"]
            P2F1["Topic: orders<br/>Partition 2 (Follower)"]
        end

        subgraph "Broker 1"
            P0F1["Topic: orders<br/>Partition 0 (Follower)"]
            P1L["Topic: orders<br/>Partition 1 (Leader)"]
            P2F2["Topic: orders<br/>Partition 2 (Follower)"]
        end

        subgraph "Broker 2"
            P0F2["Topic: orders<br/>Partition 0 (Follower)"]
            P1F2["Topic: orders<br/>Partition 1 (Follower)"]
            P2L["Topic: orders<br/>Partition 2 (Leader)"]
        end
    end

    subgraph "Consumer Group A"
        C1["Consumer 1<br/>← Partition 0"]
        C2["Consumer 2<br/>← Partition 1"]
        C3["Consumer 3<br/>← Partition 2"]
    end

    P0L --> C1
    P1L --> C2
    P2L --> C3
```

#### Topics, Partitions, and Offsets

```
Topic: "user-events" (replication factor = 3, partitions = 4)

Partition 0:  [0] [1] [2] [3] [4] [5] [6] [7] [8]  ← offsets
              │                       ▲                │
              oldest                  │                newest
                              consumer offset = 5
                              (next message to read)

Partition 1:  [0] [1] [2] [3] [4] [5]

Partition 2:  [0] [1] [2] [3] [4] [5] [6] [7]

Partition 3:  [0] [1] [2] [3]

Partition assignment: hash(message_key) % num_partitions
  → All events for user_id=42 go to the same partition
  → Ordering guaranteed per user within a partition
  → No ordering guarantee ACROSS partitions
```

#### Consumer Groups

```
Consumer Group "analytics" (3 consumers, 4 partitions):
  Consumer A1 ← Partition 0, Partition 1
  Consumer A2 ← Partition 2
  Consumer A3 ← Partition 3

Consumer Group "search-indexer" (2 consumers, 4 partitions):
  Consumer B1 ← Partition 0, Partition 1
  Consumer B2 ← Partition 2, Partition 3

Key rules:
  1. Each partition → at most one consumer per group
  2. Each consumer group sees ALL messages
  3. Adding consumers (up to partition count) → parallel processing
  4. More consumers than partitions → some consumers idle
  5. Consumer failure → partition reassigned (rebalance)

Consumer offsets stored in internal topic: __consumer_offsets
  → This is how Kafka remembers where each consumer group left off
```

#### Replication and ISR (In-Sync Replicas)

```
Partition 0 (replication factor = 3):

  Broker 0: [0][1][2][3][4][5][6][7]   ← Leader
  Broker 1: [0][1][2][3][4][5][6]      ← Follower (ISR, 1 behind)
  Broker 2: [0][1][2][3][4][5][6][7]   ← Follower (ISR, caught up)

  ISR = {Broker 0, Broker 1, Broker 2}   (all replicas within replica.lag.time.max.ms)

  High Watermark (HW) = 6   (highest offset replicated to ALL ISR members)
  Log End Offset (LEO) = 7   (latest offset on leader)

  Consumers can only read up to HW (offset 6).
  Offset 7 is not yet "committed" — could be lost if leader crashes.

  acks=0:   Producer doesn't wait → at-most-once, fastest
  acks=1:   Leader writes to local log → at-least-once (data lost if leader crashes before replication)
  acks=all: ALL ISR members acknowledge → strongest durability
            + min.insync.replicas=2: Requires at least 2 ISR members to be alive for writes to succeed

  If a follower falls behind (> replica.lag.time.max.ms), it's removed from ISR.
  Leader failure → controller elects new leader from ISR.
  No ISR member available → partition is unavailable (if unclean.leader.election.enable=false).
```

### Delivery Guarantees

| Guarantee | Mechanism | Trade-off |
|-----------|-----------|-----------|
| **At-most-once** | Fire-and-forget. Producer sends, doesn't retry. Consumer commits offset before processing. | Fastest, but may lose messages. Good for metrics where occasional loss is acceptable. |
| **At-least-once** | Producer retries on failure. Consumer commits offset after processing. | Messages may be duplicated on retry. Most common default. |
| **Exactly-once** | Idempotent producer + transactional consumer, OR idempotent consumer logic. | Most expensive. ~3-20% throughput overhead. Required for financial systems. |

### Change Data Capture (CDC)

CDC captures changes from a database's internal log and publishes them as events. It answers a fundamental question: *how do you keep derived systems (search indexes, caches, analytics warehouses) in sync with the source of truth (the database)?*

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Source of Truth"
        DB[("PostgreSQL")]
        WAL[("WAL (Write-Ahead Log)")]
        DB --> WAL
    end

    subgraph "CDC Pipeline"
        DBZ["Debezium<br/>(reads WAL via<br/>logical replication slot)"]
        WAL --> DBZ
        DBZ --> K[("Kafka Topic:<br/>dbserver1.public.users")]
    end

    subgraph "Derived Systems"
        ES[("Elasticsearch<br/>(search index)")]
        DW[("Data Warehouse<br/>(analytics)")]
        CACHE[("Redis<br/>(cache invalidation)")]
        K --> ES
        K --> DW
        K --> CACHE
    end
```

**Why CDC exists**: The alternative — having the application write to PostgreSQL AND Elasticsearch AND the cache AND the data warehouse — creates a distributed transaction problem. If the Elasticsearch write fails after the PostgreSQL write succeeds, your systems are inconsistent. CDC solves this by making the database's WAL the single source of truth, and streaming changes downstream.

**Database Log Mining Methods:**

| Database | Log Type | CDC Mechanism |
|----------|----------|---------------|
| PostgreSQL | WAL (Write-Ahead Log) | Logical replication slots + logical decoding |
| MySQL | Binary Log (binlog) | Binlog connector (row-based replication format) |
| MongoDB | Oplog (operations log) | Oplog tailing (capped collection) |

**Debezium CDC event format:**
```json
{
  "op": "u",
  "before": {"id": 42, "name": "Alice", "email": "alice@old.com"},
  "after":  {"id": 42, "name": "Alice", "email": "alice@new.com"},
  "source": {
    "connector": "postgresql",
    "db": "mydb",
    "schema": "public",
    "table": "users",
    "lsn": 234881124,
    "txId": 12345
  },
  "ts_ms": 1710510123847
}
```

The `before` and `after` images let downstream consumers handle updates correctly — for example, an Elasticsearch indexer can update only the changed fields.

### Event Sourcing

Instead of storing the *current state* of an entity, store the complete *sequence of events* that led to that state:

```
Traditional CRUD (state-based):

  UPDATE accounts SET balance = 750 WHERE id = 42;

  accounts table:
  ┌─────┬─────────┐
  │ id  │ balance │
  ├─────┼─────────┤
  │ 42  │ 750     │  ← Only current state. History is gone.
  └─────┴─────────┘

─────────────────────────────────────────────────────────────

Event Sourcing (event-based):

  Event Store for account 42:
  ┌────┬──────────────────┬────────┬──────────────────────────┐
  │ #  │ Event Type        │ Amount │ Timestamp                │
  ├────┼──────────────────┼────────┼──────────────────────────┤
  │ 1  │ AccountCreated    │ -      │ 2025-01-01T00:00:00Z     │
  │ 2  │ MoneyDeposited    │ +1000  │ 2025-01-15T10:30:00Z     │
  │ 3  │ MoneyWithdrawn    │ -200   │ 2025-02-01T14:22:00Z     │
  │ 4  │ MoneyWithdrawn    │ -50    │ 2025-02-15T09:00:00Z     │
  │ 5  │ MoneyDeposited    │ +500   │ 2025-03-01T11:45:00Z     │
  │ 6  │ MoneyWithdrawn    │ -500   │ 2025-03-10T16:00:00Z     │
  └────┴──────────────────┴────────┴──────────────────────────┘

  Current balance = replay all events = 1000 - 200 - 50 + 500 - 500 = 750

  But now you can also answer:
  - "What was the balance on Feb 1?" → Replay events 1-3 = 800
  - "Who withdrew $500 on March 10?" → Full audit trail
  - "Replay with new business logic" → Recompute from events
```

**Benefits:**
1. **Complete audit trail** — every state change is recorded
2. **Temporal queries** — "what was the state at time T?"
3. **Replay and reprocessing** — fix bugs by replaying events through corrected logic
4. **Event-driven integration** — downstream services subscribe to the event stream

**Challenges:**
1. **Schema evolution** — event #1 from 3 years ago may have a different schema than today's events
2. **Storage growth** — events accumulate forever; need snapshots/compaction
3. **Replay time** — replaying millions of events to reconstruct current state is slow without snapshots
4. **Debugging complexity** — understanding the current state requires tracing through the event history

#### CQRS (Command Query Responsibility Segregation)

Event sourcing naturally pairs with CQRS — separate the write model (append events) from the read model (materialized views optimized for queries):

```
Commands (writes):                 Queries (reads):
     │                                   ▲
     v                                   │
┌──────────────┐     async         ┌─────────────────────┐
│ Event Store  │ ──projection──>   │ Read Model(s)       │
│ (append-only │     events        │ (materialized views, │
│  event log)  │                   │  denormalized for    │
└──────────────┘                   │  specific queries)   │
                                   └─────────────────────┘

Write side: validates command, appends event.
  Optimized for: consistency, business rules.

Read side: projects events into query-friendly views.
  Optimized for: read performance, specific access patterns.
  Multiple views for different query patterns.
```

### Stream Processing Frameworks

| Framework | Model | Latency | State Management | Exactly-Once | Best For |
|-----------|-------|---------|-----------------|--------------|----------|
| **Kafka Streams** | Library (no cluster) | Low (ms) | RocksDB (local) | Yes (Kafka txns) | Kafka-native processing, microservices |
| **Apache Flink** | Cluster (JobManager + TaskManagers) | Very low (ms) | RocksDB or HashMap | Yes (checkpointing + 2PC) | Complex event processing, large state |
| **Spark Structured Streaming** | Micro-batch (cluster) | Medium (100ms-sec) | In-memory / checkpoint | Yes (micro-batch atomicity) | Batch/stream unified, SQL-friendly |

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Kafka Streams (Library)"
        KS_APP["Your Application<br/>(JVM process)"]
        KS_ROCKS[("RocksDB<br/>(local state)")]
        KS_APP --> KS_ROCKS
    end

    subgraph "Apache Flink (Cluster)"
        JM["JobManager<br/>(coordinator)"]
        TM1["TaskManager 1"]
        TM2["TaskManager 2"]
        TM3["TaskManager 3"]
        S3[("S3 / HDFS<br/>(checkpoints)")]
        JM --> TM1
        JM --> TM2
        JM --> TM3
        TM1 --> S3
        TM2 --> S3
        TM3 --> S3
    end

    subgraph "Spark Structured Streaming"
        DRIVER["Spark Driver"]
        E1["Executor 1<br/>(micro-batch)"]
        E2["Executor 2<br/>(micro-batch)"]
        DRIVER --> E1
        DRIVER --> E2
    end
```

### Windowing

Streams are unbounded — they never end. To perform aggregations (counts, averages, sums), you need to define *windows*: finite slices of the infinite stream.

#### Tumbling Windows (Fixed, Non-Overlapping)

```
Tumbling Window: size = 10 seconds

Events:  A   B  C    D  E     F  G    H  I  J     K
Time:    0   2  4    8  10    13 15   20 22 24    30
         |<── Window 1 ──>|<── Window 2 ──>|<── Window 3 ──>|
         |  [0, 10)       |  [10, 20)      |  [20, 30)      |
         |  A, B, C, D    |  E, F, G       |  H, I, J       |
         |  count = 4     |  count = 3     |  count = 3     |

Each event belongs to EXACTLY ONE window.
No overlap. Simple. Most common window type.

Use case: "Count page views per 1-minute interval"
```

#### Sliding / Hopping Windows (Fixed, Overlapping)

```
Hopping Window: size = 10 seconds, hop = 5 seconds

Events:  A   B  C    D  E     F  G    H  I  J
Time:    0   2  4    8  10    13 15   20 22 24

Window 1: [0, 10)     → A, B, C, D       count = 4
Window 2: [5, 15)     → C, D, E, F       count = 4
Window 3: [10, 20)    → E, F, G          count = 3
Window 4: [15, 25)    → G, H, I, J       count = 4

         |<──── W1 ────>|
              |<──── W2 ────>|
                   |<──── W3 ────>|
                        |<──── W4 ────>|
Time:    0    5    10   15   20   25

Each event may belong to MULTIPLE windows.
Overlap = window_size / hop_interval = 10/5 = 2 windows per event.

Use case: "Moving average over last 10 minutes, updated every 5 minutes"
```

#### Session Windows (Dynamic, Activity-Based)

```
Session Window: gap timeout = 5 seconds

Events:  A  B  C        D  E           F
Time:    0  2  3        12 14          25

         |<─ Session 1 ─>|      |<─ Session 2 ─>|  |<─ S3 ─>|
         |  A, B, C      |      |  D, E          |  |  F     |
         |  [0, 8)       |      |  [12, 19)      |  | [25,30)|
         |  (end = last  |      |                 |  |        |
         |   + gap)      |      |                 |  |        |

    3+5=8 (gap)     12-8=4>5? No...    14-12=2<5     25-14=11>5
    Wait...          Actually:          → same        → new
    3→next=12       3+5=8, 12>8        session       session
    12-3=9>5        → new session
    → new session

Sessions are per-key (per user).
No two events in the same session are > gap apart.

Use case: "User browsing sessions" (group clicks by activity)
```

### Event Time vs Processing Time

This is the fundamental challenge of stream processing. Events don't arrive in order, and they don't arrive instantly.

```
Real-world timeline:

Event time (when it actually happened):
  10:00:00  10:00:01  10:00:02  10:00:03  10:00:04  10:00:05
     A         B         C         D         E         F

Processing time (when the processor received it):
  10:00:01  10:00:03  10:00:02  10:00:07  10:00:05  10:00:06
     A         C         B         D         F         E

  Event B arrived after C (network delay).
  Event D arrived 4 seconds late (mobile device was offline).
  Event E arrived after F (out of order).

  If you window by PROCESSING time:
    Window [10:00:00, 10:00:05) = {A, C, B, D, F}  ← WRONG (includes D from event time 10:00:03)

  If you window by EVENT time:
    Window [10:00:00, 10:00:05) = {A, B, C, D, E}  ← CORRECT
    But when do you close this window? Event E arrived at 10:00:05 processing time...
    What if another event with event_time 10:00:01 arrives at 10:00:30?

This is why we need watermarks.
```

### Watermarks

A watermark is a declaration: "I believe I have received all events with event time <= T." It tells the stream processor when it's safe to close a window.

```
Stream of events with event times and a watermark:

Processing time →
  10:00  10:01  10:02  10:03  10:04  10:05  10:06  10:07
   A       B      D      C      E    [WM=    F      G
  (10:00) (10:01)(10:03)(10:02)(10:04) 10:02]

  Watermark at 10:02 means:
  "We believe all events with event_time <= 10:02 have arrived."

  → Window [10:00, 10:02) can now be closed: {A, B}
  → Event C (event_time 10:02) arrived before watermark → included in next window
  → If an event with event_time 10:01 arrives AFTER the watermark → LATE EVENT

Late event strategies:
  1. Drop it (simplest, acceptable for metrics)
  2. Emit an updated/corrected window result (Flink "allowed lateness")
  3. Route to a side output for manual processing
  4. Always accept and update (most correct, most expensive)
```

**Watermark strategies:**

| Strategy | How It Works | Trade-off |
|----------|-------------|-----------|
| **Fixed delay** | `watermark = max_event_time - 5_minutes` | Simple, predictable. Late events within 5 min are OK. Events later than 5 min are dropped. |
| **Heuristic** | Based on observed distribution of lateness per source | Better accuracy, more complex. Adapts to source behavior. |
| **Per-partition** | Track watermark per Kafka partition, take minimum | Handles slow partitions. One stalled partition holds back all windows. |

### Exactly-Once Processing

Exactly-once processing means each input event affects the output exactly once — no duplicates, no lost events. This is the hardest guarantee to achieve in a distributed system.

```
The problem:

  Producer ──(1)──> Kafka ──(2)──> Consumer ──(3)──> Output

  Failure at (1): Producer sends, Kafka writes, ACK lost → producer retries → DUPLICATE in Kafka
  Failure at (2): Consumer reads, processes, crashes before committing offset → reprocesses → DUPLICATE output
  Failure at (3): Consumer writes to output DB, crashes before committing offset → reprocesses → DUPLICATE in DB
```

**Solution 1: Idempotent Operations**

Make the consumer's output naturally idempotent:
```
Instead of:                    Use:
  UPDATE t SET count = count+1   UPDATE t SET count = 5 WHERE event_id = 'X'
  (not idempotent)               (idempotent — same result no matter how many times applied)

Or: Deduplicate with event_id:
  if event_id already processed:
      skip
  else:
      process and record event_id
```

**Solution 2: Kafka Transactions (Idempotent Producer + Transactional Consumer)**

```
Idempotent Producer:
  Each producer gets a Producer ID (PID).
  Each message gets a sequence number per partition.
  Kafka broker deduplicates: (PID, partition, sequence_number).
  → Retries are safe. No duplicates in the log.
  Config: enable.idempotence=true

Transactional Producer + Consumer:
  producer.beginTransaction()
  producer.send(outputTopic, result)         // write output
  producer.sendOffsetsToTransaction(offsets)  // commit consumer offsets
  producer.commitTransaction()               // atomic: output + offset commit
  → If crash before commit → both output and offset rolled back
  → Consumer with isolation.level=read_committed skips uncommitted messages

  This is exactly-once WITHIN KAFKA (input topic → processing → output topic).
  For external systems, you need Flink's 2-phase commit or idempotent writes.
```

**Solution 3: Flink Checkpointing + 2-Phase Commit**

```
Flink's approach to exactly-once with external sinks:

  1. Checkpoint barriers flow through the dataflow graph:

     Source ──[barrier]──> Map ──[barrier]──> Sink
                            │
                     operator state
                     saved to S3

  2. When barrier reaches ALL operators:
     - All operator state is snapshotted to S3 atomically
     - Sink pre-commits to external system (e.g., Kafka transaction started)

  3. When checkpoint is confirmed complete:
     - Sink commits the transaction (2-phase commit)
     - External system now has exactly-once output

  On failure:
     - Restore all operators from last completed checkpoint
     - Kafka source replays from checkpointed offsets
     - External transactions that weren't committed are aborted
     → Exactly once, end to end
```

### Lambda vs Kappa Architecture

```
Lambda Architecture (batch + speed layers):

                    ┌──────────────────────────────┐
                    │   Batch Layer (MapReduce)     │
  Raw ──> Kafka ──>│   Complete, accurate, slow    │──> Serving Layer ──> Queries
  Events           │   (runs every few hours)       │     (merge results)
                    └──────────────────────────────┘
                    ┌──────────────────────────────┐
                ──>│   Speed Layer (Flink/Storm)   │──>
                    │   Fast, approximate, real-time│
                    └──────────────────────────────┘

  Pros: Batch layer is the "source of truth" — simple, correct, reprocessable
  Cons: TWO codebases (batch + stream), two systems to maintain, merging results is complex

────────────────────────────────────────────────────────────────

Kappa Architecture (stream only):

  Raw ──> Kafka ──> Stream Processing (Flink) ──> Serving Layer ──> Queries
  Events    │
            │  (retained for days/weeks/forever)
            │
            └──> Reprocess: Start new stream job consuming from offset 0
                 Write to new output table. Swap when caught up.

  Pros: ONE codebase, simpler operations, Kafka is the "source of truth"
  Cons: Reprocessing is slower than batch (sequential read of Kafka vs parallel MapReduce)
        Complex event-time processing logic needed for correctness
```

**In practice, most companies end up with a hybrid**: Kafka + Flink for real-time, Spark/BigQuery for batch analytics, with Kafka as the shared event bus. The ideological purity of Kappa architecture breaks down when you need complex analytical joins that are far easier in SQL on a data warehouse.

## Production Reality

### Kafka Exactly-Once Semantics: How It Actually Works

Kafka's exactly-once story has three layers, each with increasing cost:

**Layer 1: Idempotent Producer** (`enable.idempotence=true`)

The Kafka broker assigns each producer a unique Producer ID (PID). The producer stamps each message with a monotonically increasing sequence number *per partition*. The broker maintains a map of `(PID, partition) → last_sequence_number` and rejects duplicates. If the producer retries a send (because the ACK was lost), the broker sees the duplicate sequence number and returns success without writing the message again.

Cost: ~3% throughput overhead. Negligible. You should **always** enable this.

**Layer 2: Transactional Producer** (`transactional.id` configured)

The producer can atomically write to multiple partitions and commit consumer offsets in a single transaction. Internally, Kafka uses a transaction coordinator and a `__transaction_state` internal topic. The protocol:

1. `producer.beginTransaction()`
2. Producer sends messages to output topics (marked as "uncommitted")
3. Producer sends consumer offsets to `__consumer_offsets` (marked as "uncommitted")
4. `producer.commitTransaction()` — coordinator writes COMMIT to `__transaction_state`
5. All messages and offsets become visible to `read_committed` consumers

Cost: ~20% throughput overhead. The transaction coordinator adds a round-trip per transaction, and uncommitted messages consume broker memory. Transactions also increase end-to-end latency because `read_committed` consumers must wait for the transaction to commit.

**Layer 3: Transactional Consumer** (`isolation.level=read_committed`)

Consumers with `read_committed` isolation only see messages from committed transactions. Uncommitted or aborted messages are invisible. This completes the exactly-once chain: idempotent producer ensures no duplicates in the log, transactions ensure atomic writes, and `read_committed` consumers ensure no uncommitted data is read.

**When is the 20% transaction overhead worth it?**

- **Worth it**: Processing payments, updating financial balances, exactly-once stream processing where downstream consumers must not see partial results.
- **Not worth it**: Metrics ingestion, log aggregation, click tracking — anywhere at-least-once with idempotent consumers is sufficient. Most streaming pipelines fall in this category.

> *The pragmatic approach used by most companies: `enable.idempotence=true` (always), transactions only for financial/critical paths, idempotent consumer logic everywhere else.*

### CDC with Debezium: Production Deep-Dive

Debezium is the standard open-source CDC tool. It runs as a Kafka Connect connector, reads the database's WAL/binlog, and publishes change events to Kafka topics.

**How it works per database:**

| Database | Debezium reads... | Mechanism | Initial Snapshot |
|----------|------------------|-----------|-----------------|
| PostgreSQL | Logical replication slot | `pgoutput` or `decoderbufs` plugin decodes WAL | Consistent snapshot via `SERIALIZABLE` txn |
| MySQL | Binary log (binlog) | Binlog connector reads row-change events | `LOCK TABLES` then read + release |
| MongoDB | Oplog (change streams) | Tails the oplog capped collection | Reads current collection state |

**Debezium handles three hard problems:**

1. **Initial snapshot**: When you first connect Debezium to a database with existing data, it performs a consistent snapshot (reads the entire table), then switches to streaming WAL changes. No data is lost in the transition because Debezium records the WAL position at the start of the snapshot.

2. **Schema changes**: Debezium detects DDL changes (`ALTER TABLE ADD COLUMN`) in the WAL and updates the schema registry. Downstream consumers must handle schema evolution (Avro with schema registry is the standard approach).

3. **Exactly-once delivery**: Debezium tracks its position in the WAL via Kafka Connect offsets. On restart, it resumes from the last committed offset. Combined with Kafka's idempotent producer, this gives effectively exactly-once delivery to Kafka.

**Production gotcha: PostgreSQL replication slots and disk space**

```
PostgreSQL Replication Slot Behavior:

  Normal operation:
  WAL: [segment 1] [segment 2] [segment 3] [segment 4] [segment 5]
                                     ▲
                              Debezium consumer
                              (replication slot at segment 3)
                              → PostgreSQL retains segments 3+

  Debezium goes down for 2 hours:
  WAL: [seg 1] [seg 2] [seg 3] [seg 4] [seg 5] [seg 6] ... [seg 500]
                          ▲
                   Replication slot still at segment 3
                   → PostgreSQL retains ALL segments from 3 onward
                   → WAL grows unbounded → DISK FULL → DATABASE DOWN

  This is the #1 production incident with Debezium + PostgreSQL.

  Mitigations:
  1. Monitor replication slot lag (pg_replication_slots.confirmed_flush_lsn)
  2. Alert if slot lag > threshold (e.g., 1GB)
  3. Set max_slot_wal_keep_size (PostgreSQL 13+) to cap WAL retention
  4. If Debezium will be down for hours: DROP the slot, re-snapshot later

  If the slot IS deleted while Debezium is down:
  → Debezium cannot resume — WAL data is gone
  → Must re-snapshot the entire database
  → Downstream consumers see the full snapshot as "new" events
  → Must handle this with upsert/idempotent logic
```

> *Source: Debezium documentation, "PostgreSQL Connector" section on replication slots*

### Apache Flink Deep-Dive

**The critical question before choosing stream processing**: "Do I really need real-time latencies?"

Many problems that seem to require stream processing can actually be solved with batch processing running every 5 minutes (micro-batches). A dashboard that updates every 5 minutes is often indistinguishable from "real-time" to the user, and batch processing is dramatically simpler to build, test, debug, and operate. Flink is the right choice when you genuinely need sub-second latency or complex event-time processing — fraud detection, real-time bidding, live monitoring. For daily reports, hourly aggregations, or even minute-level dashboards, Spark micro-batches or even a cron job reading from Kafka may be simpler and cheaper.

**Flink Checkpointing:**

```
Flink Periodic Checkpointing:

  Source (Kafka) ──> Map/Filter ──> KeyBy/Window ──> Sink (Kafka/DB)
         │                              │
         │          checkpoint barrier flows through DAG
         │                              │
         v                              v
  ┌──────────────┐              ┌──────────────┐
  │ Save offsets │              │ Save window  │
  │ to S3       │              │ state to S3  │
  └──────────────┘              └──────────────┘

  Checkpoint interval: configurable (e.g., 30s, 1min, 5min)

  Short interval (30s):
    + Fast recovery (lose at most 30s of work)
    + Small re-processing window
    - Higher overhead (frequent S3 writes)
    - Checkpoint may not complete before next one starts (backpressure)

  Long interval (5min):
    + Lower overhead
    + Simpler checkpoint management
    - Slower recovery (replay up to 5 min of Kafka data)
    - More data to re-process on failure

  When to DISABLE checkpointing:
    - Small aggregation windows (1 minute tumbling windows)
    - State is cheap to recompute from Kafka
    - Example: You're computing 1-minute counts. On failure, just re-read
      the last few minutes from Kafka. Faster than maintaining checkpoints.
```

**Flink State Backends:**

| State Backend | Storage | Speed | Capacity | When to Use |
|--------------|---------|-------|----------|-------------|
| `HashMapStateBackend` | JVM heap (in-memory) | Very fast (ns) | Limited by heap (typically < 10GB) | Small state, low latency requirements |
| `EmbeddedRocksDBStateBackend` | RocksDB on local disk | Fast (us) | TB+ (limited by local disk) | Large state, long windows, high cardinality keys |

Flink's choice of RocksDB for its disk-based state backend connects back to [[../../03_databases/01_storage_engines/storage_engines|Storage Engines]]: RocksDB's LSM-tree architecture gives fast writes (checkpoint-friendly) and good compression for large state.

**Exactly-once in Flink: end-to-end with 2-phase commit:**

```
  Flink's exactly-once guarantee for external sinks:

  Step 1: Checkpoint barrier arrives at sink operator
  Step 2: Sink PRE-COMMITS to external system:
          - Kafka: begins a transaction, writes messages
          - JDBC: writes to a temporary table / uses prepared transaction
  Step 3: Checkpoint completes (all operators saved state to S3)
  Step 4: JobManager notifies all operators: "checkpoint N confirmed"
  Step 5: Sink COMMITS the pre-committed transaction:
          - Kafka: commitTransaction()
          - JDBC: COMMIT PREPARED

  If failure between pre-commit and commit:
  → Restore from checkpoint N-1
  → Pre-committed transaction times out and is aborted by external system
  → Re-process from checkpoint N-1 offsets
  → No duplicates in external system

  Cost: 2-phase commit adds latency (must wait for checkpoint completion).
  External system must support transactions (Kafka does, many databases do,
  plain files on S3 do NOT — use write-ahead log or idempotent writes).
```

> *Source: HelloInterview, "Flink Deep Dive for System Design Interviews"*

### Netflix Keystone Pipeline

Netflix's Keystone pipeline is one of the largest stream processing deployments in the world, routing events from hundreds of microservices to multiple downstream sinks.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Event Producers (hundreds of microservices)"
        MS1["Service A"]
        MS2["Service B"]
        MS3["Service C"]
        MSN["Service ..."]
    end

    subgraph "Kafka (Event Bus)"
        KT[("Kafka Topics<br/>(partitioned, replicated)")]
    end

    MS1 --> KT
    MS2 --> KT
    MS3 --> KT
    MSN --> KT

    subgraph "Flink Processing (isolated clusters)"
        F1["Flink Job 1<br/>→ S3 (Data Lake)"]
        F2["Flink Job 2<br/>→ Elasticsearch"]
        F3["Flink Job 3<br/>→ Hive (Batch)"]
        F4["Flink Job 4<br/>→ Secondary Kafka"]
        F5["Flink Job 5<br/>→ Mantis (Real-time)"]
    end

    KT --> F1
    KT --> F2
    KT --> F3
    KT --> F4
    KT --> F5

    subgraph "Sinks"
        S3[("S3<br/>(Data Lake)")]
        ES[("Elasticsearch<br/>(Search/Analytics)")]
        HIVE[("Hive<br/>(Batch Processing)")]
        K2[("Secondary Kafka<br/>(Downstream Consumers)")]
        MANTIS["Mantis<br/>(Real-time Stream<br/>Processing as a Service)"]
    end

    F1 --> S3
    F2 --> ES
    F3 --> HIVE
    F4 --> K2
    F5 --> MANTIS
```

**Key architectural decisions:**

1. **Each Flink job runs in its own cluster**: No noisy-neighbor problems. A spike in the Elasticsearch indexing job doesn't slow down the S3 data lake writer. Jobs share only ZooKeeper (for coordination) and S3 (for checkpoint storage). This isolation is critical at Netflix's scale — a single misbehaving job would otherwise affect all downstream sinks.

2. **Declarative reconciliation protocol**: The desired infrastructure state (how many TaskManagers per job, which Kafka topics to consume, which sinks to write to) is stored in AWS RDS as the single source of truth. A control plane continuously reconciles the actual state (running Flink clusters, Kafka consumer group assignments) toward the desired state. This is the same pattern as Kubernetes controllers — declare what you want, let the system converge.

3. **Scale**: Keystone processes *trillions of events per day*. Every user interaction on Netflix — play, pause, search, browse, scroll — is an event flowing through Keystone to analytics, machine learning pipelines, and operational dashboards.

4. **Multi-sink routing**: A single event can be routed to 5+ sinks simultaneously (S3 for archival, Elasticsearch for search, Kafka for downstream services, Mantis for real-time alerting). Kafka's consumer group model makes this natural — each sink is its own consumer group.

> *Source: Netflix Tech Blog, "Keystone Real-time Stream Processing Platform" and "Evolution of the Netflix Data Pipeline"*

### Stripe's Idempotency as Event Sourcing

Stripe's payment processing architecture is fundamentally event sourcing in disguise. Every payment transitions through a state machine, and every state transition is recorded as an event.

```
Stripe Payment State Machine:

  ┌─────────────────────┐
  │ requires_payment_    │
  │ method               │
  └──────────┬──────────┘
             │ PaymentMethodAttached
             v
  ┌─────────────────────┐
  │ requires_            │
  │ confirmation         │
  └──────────┬──────────┘
             │ PaymentConfirmed
             v
  ┌─────────────────────┐     ┌─────────────────────┐
  │ processing           │────>│ succeeded            │
  │ (idempotency key     │     └─────────────────────┘
  │  locked here)        │
  └──────────┬──────────┘
             │ (on failure)
             v
  ┌─────────────────────┐
  │ requires_action /    │
  │ failed               │
  └─────────────────────┘

  Each state transition:
  1. Recorded as an immutable event
  2. Protected by an idempotency key
  3. Atomically updates state machine + event log
```

**How Stripe's idempotency achieves exactly-once payment processing:**

1. The client sends a payment request with an **idempotency key** (e.g., `idem_x7k9m2`).
2. Stripe stores the idempotency key alongside the state machine state in the database.
3. If the same idempotency key is seen again (client retry), Stripe returns the stored result without re-processing.
4. The state machine ensures each payment progresses through states in order — you can't skip from `requires_payment_method` to `succeeded`.
5. A **"completer" process** periodically sweeps for stuck payments — those in the `processing` state for longer than a timeout (e.g., 5 minutes). The completer pushes these through to `succeeded` or `failed` based on the payment processor's response, preventing payments from getting stuck forever.

**Why this matters**: This is a production-proven pattern for exactly-once financial processing handling billions of dollars. It's not theoretical — Stripe processes hundreds of billions of dollars annually with this architecture. The combination of idempotency keys + state machines + a completer process is the standard pattern for exactly-once semantics in systems that interact with external services (payment processors, banks, third-party APIs) where you can't use Kafka transactions.

> *Source: Stripe Engineering Blog, "Designing Robust and Predictable APIs with Idempotency"*

### Event Sourcing in Practice: When It Works vs When It's Overkill

**When event sourcing works:**
- **Audit-heavy domains**: Banking, compliance, healthcare — regulatory requirements mandate complete audit trails
- **Temporal queries are core**: "What was the portfolio value on March 15?" requires replaying events to that point
- **Multi-consumer derived views**: Multiple read models (search index, analytics, cache) all derived from the same event stream
- **Compensation-based workflows**: Sagas in microservices — each step is an event, compensation events undo failed steps

**When event sourcing is overkill (the "event sourcing tax"):**
- **Simple CRUD applications**: A blog, a TODO app, a content management system. The overhead of schema evolution, replay, and separate read models far exceeds the benefit.
- **When you don't need audit trails**: If no one will ever ask "what was the state at time T?", events are write-only overhead.
- **When the team is small**: Event sourcing requires discipline around schema evolution, event versioning, snapshot management, and projection logic. A team of 3 engineers maintaining an event-sourced system will spend more time on infrastructure than on features.

**The event sourcing tax:**
1. **Schema evolution**: Event #1 from 2020 has a different schema than events today. You need upcasters (functions that transform old event schemas to new ones) or accept multiple schema versions forever.
2. **Replay time**: Replaying 100 million events to rebuild a read model takes hours. Snapshots help but add complexity.
3. **Debugging complexity**: "Why is the balance $750?" requires tracing through hundreds of events rather than reading one row.
4. **Storage growth**: Events never die. Compaction strategies (periodic snapshots + discarding pre-snapshot events) add operational complexity.

### "Turning the Database Inside Out" — Kleppmann

Martin Kleppmann's 2014 talk (and ongoing work) proposes a fundamental reframing: **a traditional database is already a stream processor**.

```
Traditional Database Internals:

  Client writes ──> WAL (append-only log)
                      │
                      ├──> Apply to B-tree/heap (primary storage)
                      ├──> Update indexes (derived views)
                      └──> Ship to replica (replication = event streaming)

  The WAL IS an event log.
  Indexes ARE materialized views derived from the event log.
  Replication IS event streaming to other nodes.

"Turning it Inside Out":

  Instead of the database owning the log internally,
  EXTERNALIZE the log (Kafka) and build derived views explicitly:

  Kafka (the log) ──> PostgreSQL (one materialized view)
                  ──> Elasticsearch (another materialized view)
                  ──> Redis cache (another materialized view)
                  ──> Flink aggregations (another materialized view)

  Each "view" is a consumer of the log.
  The log is the source of truth, not any single database.
  CDC makes this possible without modifying the application.
```

This mental model connects databases (Module 03) to stream processing: the WAL that enables crash recovery ([[../../03_databases/04_recovery/recovery|Recovery]]) is the same log that enables CDC, which is the same concept as Kafka's commit log. They're all append-only, ordered, durable logs at different scales.

> *Source: Martin Kleppmann, "Turning the Database Inside Out with Apache Samza" (Strange Loop 2014) and DDIA Chapter 11*

## Complexity / Performance Summary

### Kafka Performance Characteristics

| Operation | Throughput | Latency | Notes |
|-----------|-----------|---------|-------|
| Producer (no idempotence) | 1-2 M msgs/sec per partition | < 5ms (acks=1) | Sequential append, page cache friendly |
| Producer (idempotent) | ~97% of non-idempotent | < 5ms | ~3% overhead for sequence number tracking |
| Producer (transactional) | ~80% of non-idempotent | 10-50ms | Transaction coordinator round-trip |
| Consumer | 1-2 M msgs/sec per partition | ms | Sequential read, OS page cache |
| End-to-end (produce to consume) | — | 2-10ms (typical) | Depends on acks, batching, consumer poll interval |
| Replication (ISR) | — | < 10ms (same DC) | Followers fetch from leader continuously |

### Stream Processing Latency Comparison

| Framework | Processing Latency | Checkpoint Overhead | State Size Limit | Exactly-Once Cost |
|-----------|-------------------|--------------------|-----------------|--------------------|
| Kafka Streams | 1-10 ms | N/A (changelog topics) | Single machine disk | Kafka transactions (~20%) |
| Apache Flink | 1-50 ms | Seconds (async to S3) | TB+ (RocksDB) | Checkpoint + 2PC (variable) |
| Spark Structured Streaming | 100ms-seconds | Per micro-batch | Cluster memory | Micro-batch atomicity |

### Windowing Costs

| Window Type | Memory per Window | When Window Fires | Late Event Handling |
|-------------|------------------|-------------------|---------------------|
| Tumbling (1 min) | Fixed (one accumulator) | At window end | Watermark or fixed delay |
| Hopping (10 min, hop 1 min) | 10x tumbling (overlapping) | Every hop interval | Same as tumbling |
| Session (5 min gap) | Per key, dynamic | On gap timeout | Must buffer; session may reopen |

### CDC Throughput

| Database | CDC Throughput | Latency | Bottleneck |
|----------|---------------|---------|------------|
| PostgreSQL (Debezium) | 10-50K events/sec | 50-500ms | Logical decoding CPU, WAL read speed |
| MySQL (Debezium) | 20-100K events/sec | 50-200ms | Binlog read speed, network |
| MongoDB (Debezium) | 10-50K events/sec | 100-500ms | Oplog read speed |

## Connections to Other Modules

- **[[../05_batch_processing/batch_processing|05. Batch Processing]]**: Batch and stream processing form a continuum. Lambda architecture combines both; Kappa architecture replaces batch with stream replay. Understanding when batch is sufficient (and dramatically simpler) prevents over-engineering with stream processing.

- **[[../01_time_and_order/time_and_order|01. Time and Order]]**: Event time ordering is the core challenge of stream processing. Watermarks use logical time concepts — a watermark is essentially a lower bound on the event timestamps that remain unprocessed. Vector clocks and happens-before relationships inform how we reason about event ordering across partitions.

- **[[../02_replication/replication|02. Replication]]**: CDC is database replication to external systems. Debezium reading a PostgreSQL replication slot is architecturally identical to a PostgreSQL standby replica reading the WAL stream — the difference is the consumer (another PostgreSQL instance vs Kafka). Kafka's ISR mechanism is itself a form of leader-follower replication.

- **[[../04_consensus/consensus|04. Consensus]]**: Kafka's ISR mechanism for leader election and the guarantee that committed messages are not lost requires coordination similar to consensus. Exactly-once processing across distributed operators (Flink's 2-phase commit) is a distributed agreement problem. Kafka's use of ZooKeeper (or KRaft) for metadata consensus connects directly to Raft/ZAB.

- **[[../../03_databases/04_recovery/recovery|Module 03 — Recovery (WAL)]]**: The WAL is the source for CDC. Debezium reads PostgreSQL's WAL via logical decoding. Understanding WAL structure, LSN ordering, and checkpoint mechanics from the Recovery module is prerequisite knowledge for understanding how CDC maintains exactly-once guarantees and why replication slot management matters.

- **[[../../03_databases/03_transactions/transactions|Module 03 — Transactions]]**: Exactly-once stream processing parallels database transaction guarantees. Kafka's transactional producer implements atomicity (all-or-nothing writes to multiple partitions) and isolation (`read_committed`). Flink's checkpoint-based recovery is analogous to database crash recovery with WAL replay. Idempotent processing mirrors the concept of idempotent transactions.

- **[[../../01_operating_systems/03_concurrency/concurrency|Module 01 — Concurrency]]**: Backpressure in stream processing (when a consumer can't keep up with a producer) parallels the bounded buffer / producer-consumer problem from concurrency. Kafka's approach (consumers fall behind, data stays on disk) is different from in-memory bounded buffers (producers block), but the fundamental coordination challenge is the same.

- **[[../../part_3_building_blocks/07_building_blocks/03_message_queues.md|Building Blocks — Message Queues]]**: Kafka's architecture in full detail — partitioning strategies, consumer group rebalancing, retention policies, exactly-once configuration. Stream processing builds on top of the message queue abstraction.

- **[[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale.md|Building Blocks — Databases at Scale]]**: CDC keeps derived data (search indexes, caches, denormalized views) in sync with the source of truth. The "databases at scale" building block covers read replicas and denormalization; CDC provides the mechanism.

- **Design Exercises**:
  - [[../../part_4_design_practice/08_high_level_design/13_realtime_analytics.md|Real-Time Analytics Dashboard]] — stream processing for live dashboards, windowed aggregations, event-time semantics
  - [[../../part_4_design_practice/08_high_level_design/15_notification_system.md|Notification System]] — event-driven architecture with Kafka as the backbone
  - [[../../part_4_design_practice/08_high_level_design/17_payment_processing.md|Payment Processing]] — Stripe's idempotency pattern, exactly-once financial processing
  - [[../../part_4_design_practice/08_high_level_design/20_log_aggregation.md|Log Aggregation System]] — a log pipeline IS stream processing (producers → Kafka → Flink → Elasticsearch/S3)

- **Low-Level Design Exercise**: [[../../part_5_low_level_design/10_low_level_design/event_sourcing.md|Module 10 — Event Sourcing]] — implement a complete event-sourced system with an event store, projections, and snapshotting. Event sourcing is the storage pattern underlying CDC and stream processing: instead of storing current state, store the sequence of events that produced the state. This exercise connects directly to the CDC, event sourcing, and CQRS sections in this module — you'll build the append-only event log, the projection that materializes derived state, and the snapshotting mechanism that bounds replay time.

## Deep-Dive Questions

### 1. "Kafka provides exactly-once semantics through idempotent producers and transactional consumers. Explain the mechanism. When is the ~20% throughput overhead of transactions worth it vs using at-least-once with idempotent consumers?"

**A strong answer touches on:**
- Idempotent producer: PID + sequence number per partition, broker deduplicates, ~3% overhead, should always be enabled.
- Transactional producer: `beginTransaction()`, writes to multiple partitions + consumer offset commits atomically, uses `__transaction_state` internal topic and a transaction coordinator.
- Transactional consumer: `isolation.level=read_committed` skips uncommitted messages. End-to-end exactly-once within Kafka.
- ~20% overhead comes from: transaction coordinator round-trip, holding uncommitted messages in memory, `read_committed` consumers waiting for transaction resolution.
- Worth it: financial data, exactly-once required for correctness (payment processing, balance updates), multi-partition atomic writes.
- Not worth it: metrics, logs, click tracking, search indexing — anywhere duplicates can be handled by idempotent consumer logic (upsert, deduplicate by event ID). At-least-once + idempotent consumers covers 90%+ of use cases.

### 2. "You're using Debezium CDC to keep an Elasticsearch search index in sync with PostgreSQL. The Debezium connector crashes and restarts. What happens to the replication slot? What data consistency guarantees do you have? What if the slot is deleted while Debezium is down?"

**A strong answer touches on:**
- The replication slot is retained by PostgreSQL even when Debezium is down. PostgreSQL will NOT delete WAL segments that haven't been consumed by the slot. This guarantees no data loss on restart.
- The danger: while the slot is unconsumed, WAL accumulates on disk. If Debezium is down for hours during a high-write-volume period, WAL can fill the disk and crash PostgreSQL. Monitor `pg_replication_slots` and alert on lag.
- On restart: Debezium resumes from its last committed Kafka Connect offset, which corresponds to a WAL position. Events produced to Kafka may be duplicated (Debezium produces at-least-once to Kafka), so the Elasticsearch consumer must be idempotent (upsert by document ID).
- If the slot is deleted while Debezium is down: catastrophic. The WAL data between the last consumed position and now is gone forever. Debezium must perform a full re-snapshot of the database. Downstream consumers see the entire dataset as "new" inserts. The Elasticsearch index must handle this (full reindex, or upsert logic).
- Mitigation: `max_slot_wal_keep_size` (PostgreSQL 13+) caps WAL retention, preventing disk-full incidents but potentially losing data if Debezium is down too long. The trade-off is disk safety vs data completeness.

### 3. "Flink checkpointing writes state to S3 periodically. What's the trade-off between checkpoint interval (e.g., 30 seconds vs 5 minutes)? When would you disable checkpointing entirely?"

**A strong answer touches on:**
- Short interval (30s): fast recovery (at most 30s of re-processing from Kafka), small re-processing window. But: higher S3 write overhead, checkpoint may not complete before the next one starts (causing backpressure), more frequent checkpoint barriers flowing through the DAG (can affect throughput).
- Long interval (5min): less overhead, checkpoints complete comfortably. But: on failure, must replay up to 5 minutes of Kafka data, which takes time and increases recovery latency.
- Disable entirely when: the computation is stateless or state is trivially recomputable. Example: 1-minute tumbling window counts. On failure, just re-read the last few minutes from Kafka and recompute. The cost of maintaining checkpoints exceeds the cost of recomputation. Also when the job is idempotent and output is written to an idempotent sink (upsert to a database by event ID).
- Checkpoint size matters: if state is TBs (EmbeddedRocksDBStateBackend with large windows), checkpointing to S3 takes minutes. In this case, longer intervals or incremental checkpoints (only changed state) are necessary.
- Connection to databases: Flink checkpointing is analogous to database checkpointing (fuzzy checkpoints bound the recovery window). The trade-off is identical: checkpoint frequency vs recovery time vs runtime overhead.

### 4. "Stripe uses idempotency keys with state machines for payment processing. Explain how this achieves exactly-once payment processing. What happens when the 'completer' process finds a stuck payment?"

**A strong answer touches on:**
- The idempotency key is stored alongside the state machine in the database. If a request with the same key arrives (client retry), Stripe returns the stored result without re-executing the payment.
- The state machine (`requires_payment_method` → `processing` → `succeeded`/`failed`) ensures each payment progresses through states in order. You can't skip states or go backward.
- When a payment enters `processing`, the idempotency key is "locked" to that state. Concurrent retries see the `processing` state and wait (or return immediately with a "still processing" response).
- The completer process is a background sweep that queries for payments in `processing` state for longer than a timeout (e.g., 5 minutes). It checks the downstream payment processor's API: "Did this payment actually go through?" and pushes the state machine to `succeeded` or `failed` accordingly.
- This handles the distributed systems failure mode: the application crashes after sending the payment to the processor but before recording the result. Without the completer, the payment is stuck in `processing` forever.
- This pattern generalizes: any interaction with an external system (API calls, bank transfers, third-party services) where you can't use Kafka transactions can use idempotency key + state machine + completer. It's Stripe's production-proven alternative to distributed transactions.

### 5. "Netflix routes trillions of events per day through Keystone to multiple sinks. Why does each Flink job run in its own cluster? What are the alternatives and why did Netflix reject them?"

**A strong answer touches on:**
- **Isolation**: In a shared cluster, a misbehaving job (memory leak, CPU spike, checkpoint storm) affects all other jobs. With per-job clusters, the blast radius is limited to one sink. At Netflix's scale with trillions of events, isolation is non-negotiable.
- **Alternative 1: Shared Flink cluster with resource quotas** — rejected because Flink's resource isolation (YARN containers, Kubernetes pods) is not perfect. JVM GC in one TaskManager can affect co-located tasks. Resource contention during checkpointing is especially problematic.
- **Alternative 2: Single Flink job with multiple sinks** — rejected because different sinks have different performance characteristics. Elasticsearch indexing is slow and bursty; S3 writes are fast and sequential. Coupling them in one job means the slowest sink creates backpressure on all sinks.
- **Cost of per-job clusters**: More infrastructure, more ZooKeeper load, more S3 checkpoint storage. Netflix accepts this cost because operational isolation is worth more than resource efficiency at their scale.
- **The shared components**: Jobs share ZooKeeper (for coordination metadata) and S3 (for checkpoint storage) — both are designed for high fan-out. This gives Netflix the benefits of shared infrastructure for coordination without sharing the data plane.
- **Declarative reconciliation**: Netflix's control plane manages hundreds of Flink clusters via desired-state reconciliation (stored in AWS RDS). This is the same pattern as Kubernetes controllers — without this automation, per-job clusters would be operationally impossible.

### 6. "A candidate proposes event sourcing for a simple CRUD application. What questions would you ask to determine if event sourcing is appropriate? What's the 'event sourcing tax'?"

**A strong answer touches on:**
- Questions to ask:
  - "Do you have regulatory requirements for complete audit trails?" (banking, healthcare, compliance → yes to event sourcing)
  - "Do users need temporal queries — 'what was the state at time T?'" (if yes, event sourcing is natural)
  - "How many downstream consumers need real-time updates from this data?" (many → event sourcing enables pub/sub naturally)
  - "What's the team size and experience with event-driven architectures?" (small team, no experience → event sourcing will slow them down)
  - "What's the read-to-write ratio?" (read-heavy with simple queries → CQRS overhead is high for little benefit)
  - "Will you ever need to reprocess historical data with new business logic?" (if yes, event replay is powerful)
- The event sourcing tax:
  1. Schema evolution: old events must be upcasted or you maintain multiple schema versions. This is ongoing maintenance cost.
  2. Replay time: rebuilding read models from events is slow (millions of events → hours). Snapshots mitigate but add complexity.
  3. Debugging: "why is the balance wrong?" requires tracing through event history, not reading one row.
  4. Storage: events accumulate forever. Compaction (snapshots + discard) is an operational task.
  5. Eventual consistency: CQRS means the read model lags the write model. Users may see stale data.
- For a simple CRUD app (blog, TODO list, CMS), the tax exceeds the benefit by 10x. Use a relational database with `updated_at` timestamps and a changelog table if you need basic auditing.

### 7. "Compare Lambda architecture (batch + speed layers) with Kappa architecture (stream only). When does each make sense? Why do most companies end up with a hybrid?"

**A strong answer touches on:**
- **Lambda**: Batch layer provides accuracy and completeness (reprocess everything periodically), speed layer provides low latency (approximate, real-time). Two codebases, two execution paths, results merged at the serving layer.
- **Kappa**: Single codebase (stream processing), Kafka retains all data, reprocess by replaying from offset 0 into a new output. Simpler operationally.
- Lambda makes sense when: batch processing gives fundamentally different (better) results than streaming — complex ML model training, graph analytics, large-scale joins that don't fit in streaming state. Also when the batch layer is already mature and adding a speed layer is cheaper than rewriting everything as streaming.
- Kappa makes sense when: the stream processing logic is the same as the batch logic, Kafka retention is long enough for complete reprocessing, and the team wants one codebase.
- Why companies end up hybrid: The "stream only" promise of Kappa breaks down for complex analytical queries. SQL on a data warehouse (BigQuery, Snowflake) is dramatically easier than implementing complex joins in Flink. So companies use Kafka + Flink for real-time (fraud detection, dashboards, notifications) and Spark/BigQuery for batch analytics (daily reports, ML feature engineering, ad-hoc analysis). Kafka is the shared event bus connecting both paths. This is neither pure Lambda nor pure Kappa — it's practical engineering.
- Jay Kreps (Kafka creator) argued for Kappa in 2014. A decade later, most Kafka-centric companies still have batch pipelines for analytics. The batch/stream distinction is blurring (Spark Structured Streaming, Flink batch mode) but hasn't disappeared.

## Textbook References

| Topic | Primary Reference | Additional Reading |
|-------|------------------|-------------------|
| Stream processing fundamentals | DDIA Ch. 11: Stream Processing | — |
| Kafka architecture | "Kafka: The Definitive Guide" — Narkhede, Shapira, Palino | Confluent documentation |
| The log abstraction | "The Log: What every software engineer should know about real-time data's unifying abstraction" — Jay Kreps (2013) | LinkedIn Engineering Blog |
| Fault-tolerant stream processing | MillWheel paper — Akidau et al. (Google, 2013) | Dataflow Model paper (2015) |
| Database as stream processor | "Turning the Database Inside Out" — Martin Kleppmann (Strange Loop 2014) | DDIA Ch. 11 "Processing Streams" section |
| Exactly-once semantics | Kafka KIP-98: Exactly-Once Delivery and Transactional Messaging | Confluent Blog "Exactly-Once Semantics Are Possible" |
| CDC with Debezium | Debezium documentation — debezium.io | DDIA Ch. 11 "Change Data Capture" section |
| Flink internals | "Apache Flink: Stream and Batch Processing in a Single Engine" — Carbone et al. | Flink documentation on checkpointing |
| Event sourcing | "Event Sourcing" — Martin Fowler | DDIA Ch. 11 "Event Sourcing" section |
| Netflix Keystone | Netflix Tech Blog: "Keystone Real-time Stream Processing Platform" | Netflix Tech Blog: "Evolution of the Netflix Data Pipeline" |
| Stripe idempotency | Stripe Engineering Blog: "Designing Robust and Predictable APIs with Idempotency" | Stripe Engineering Blog: "Idempotency" |
| Windowing and watermarks | "The Dataflow Model" — Akidau et al. (Google, 2015) | "Streaming 101" and "Streaming 102" — Tyler Akidau |

## Exercises

### 1. Windowed Stream Processor (`exercises/stream_processor.py`)

Build a stream processor that implements windowed aggregation over an event stream, with watermark-based late event handling and exactly-once semantics.

**What you'll implement:**
- **Event ingestion**: Accept timestamped events (each with an event_time, a key, and a value)
- **Tumbling windows**: Fixed-size, non-overlapping windows that aggregate events by key
- **Sliding/hopping windows**: Overlapping windows with configurable size and hop interval
- **Watermark tracking**: Track the watermark (max event time seen minus a configurable delay). When the watermark advances past a window's end time, emit the window result.
- **Late event handling**: Events arriving after the watermark has passed their window's end time are routed to a late event handler (configurable: drop, emit update, or route to side output)
- **Exactly-once aggregation**: Maintain an idempotency log of processed event IDs. Re-processing the same event (simulating consumer retries) must not change the aggregation result.
- **Window state management**: In-memory state for active windows, with the ability to serialize/deserialize state (simulating checkpoint/restore)

**Key classes:**
- `Event`: Immutable dataclass with `event_id`, `event_time`, `key`, `value`
- `WindowAssigner`: Assigns events to windows (tumbling or hopping)
- `WatermarkTracker`: Tracks watermark based on observed event times
- `WindowedAggregator`: Manages window state, emits results when watermark triggers
- `StreamProcessor`: Orchestrates ingestion, windowing, watermarking, and output

**System design connection**: This is what Kafka Streams and Flink do internally. Kafka Streams uses RocksDB for window state; Flink uses RocksDB or in-memory HashMap with periodic S3 checkpoints. Understanding the implementation-level mechanics — how windows are assigned, when they fire, how late events are handled, how state is checkpointed — lets you reason about Flink checkpoint intervals, Kafka Streams state store sizes, and the trade-offs in window configuration that appear in every real-time analytics design interview.
