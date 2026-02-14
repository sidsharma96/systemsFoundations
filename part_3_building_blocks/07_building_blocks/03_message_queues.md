# Building Block 03: Message Queues

---

## What It Is

Message queues decouple producers from consumers, enabling **asynchronous communication** between services. They absorb traffic spikes, enable independent scaling, and provide durability guarantees for inter-service communication.

In the analogy of building blocks:
- If databases are **memory** (persistent state),
- And APIs are **function calls** (synchronous requests),
- Then message queues are **mailboxes** (asynchronous, durable messages).

A producer writes a message to the queue and moves on. A consumer reads and processes messages at its own pace. Neither needs to know about the other. This fundamental decoupling is what makes large-scale distributed systems possible --- without it, every service would need to be available simultaneously, scale identically, and tolerate the same latency.

> **Staff-level insight**: The choice between synchronous (HTTP/gRPC) and asynchronous (queue) communication is one of the most consequential architectural decisions you make. Queues add operational complexity and eventual consistency, but they are the only way to build systems that survive partial failures gracefully.

---

## When to Use It

| Scenario | Why a Queue Helps |
|----------|------------------|
| Downstream service is slower than upstream | Queue absorbs the difference in processing rate |
| Traffic spikes are unpredictable | Queue buffers writes; consumers drain at steady rate |
| Work can be processed later | Async processing frees the request path (e.g., sending emails) |
| Multiple consumers need the same event | Fan-out via pub/sub avoids point-to-point coupling |
| You need reliable delivery across failures | Durable queues survive producer/consumer crashes |
| You need to replay past events | Log-based brokers (Kafka) retain messages for days/weeks |
| Multi-step processes span services | Events drive saga choreography without distributed transactions |

**When NOT to use it**:
- Request-response patterns where the caller needs an immediate answer (use gRPC/HTTP)
- Simple in-process communication (use function calls or channels)
- When strong ordering across all messages is required (queues trade global order for throughput)
- When the operational burden of running a broker is not justified by the decoupling benefit

---

## How It Works

### Two Fundamental Models

There are two fundamentally different architectures for message queues. Understanding the distinction is essential for making the right technology choice.

#### Model 1: Traditional Message Brokers

**Examples**: RabbitMQ, ActiveMQ, Amazon SQS

Traditional brokers behave like a post office. The broker receives messages, routes them to the correct queue based on rules (exchanges, bindings, topic patterns), and **deletes messages after consumer acknowledgment**.

```mermaid
graph LR
    P1[Producer A] -->|publish| E[Exchange]
    P2[Producer B] -->|publish| E
    E -->|routing key: order.*| Q1[Queue: Orders]
    E -->|routing key: payment.*| Q2[Queue: Payments]
    E -->|routing key: *.critical| Q3[Queue: Alerts]
    Q1 --> C1[Consumer 1]
    Q1 --> C2[Consumer 2]
    Q2 --> C3[Consumer 3]
    Q3 --> C4[Consumer 4]

    style E fill:#f9f,stroke:#333
    style Q1 fill:#bbf,stroke:#333
    style Q2 fill:#bbf,stroke:#333
    style Q3 fill:#bbf,stroke:#333
```

**Characteristics**:
- Messages **deleted after acknowledgment** --- no replay
- Complex routing logic (direct, topic, fanout, headers exchanges)
- At-most-once or at-least-once delivery
- Low latency (sub-millisecond in-memory), moderate throughput
- Broker tracks which messages have been delivered

```
Traditional Broker Message Lifecycle:

  Producer               Broker                Consumer
     |                     |                      |
     |--- publish msg ---->|                      |
     |                     |-- store in queue ---> |
     |                     |                      |
     |                     |<-- deliver msg ------|
     |                     |                      |-- process --|
     |                     |                      |             |
     |                     |<---- ACK ------------|             |
     |                     |                      |
     |                  [DELETE msg]               |
     |                     |                      |
```

#### Model 2: Log-Based Message Brokers

**Examples**: Apache Kafka, Apache Pulsar, Amazon Kinesis

Log-based brokers behave like an append-only file. Messages are written to an immutable, ordered log. Consumers track their own position (**offset**) in the log. Messages are **retained for a configurable period** (hours, days, or weeks) regardless of whether they have been consumed.

```mermaid
graph TD
    subgraph Topic: user-events
        subgraph Partition 0
            direction LR
            M0[msg 0] --> M1[msg 1] --> M2[msg 2] --> M3[msg 3]
        end
        subgraph Partition 1
            direction LR
            M4[msg 0] --> M5[msg 1] --> M6[msg 2]
        end
        subgraph Partition 2
            direction LR
            M7[msg 0] --> M8[msg 1] --> M9[msg 2] --> M10[msg 3] --> M11[msg 4]
        end
    end

    P1[Producer] -->|key=user_42| Partition 0
    P2[Producer] -->|key=user_17| Partition 1
    P3[Producer] -->|key=user_99| Partition 2

    Partition 0 --> CG1_C1[Consumer Group A - Consumer 1]
    Partition 1 --> CG1_C2[Consumer Group A - Consumer 2]
    Partition 2 --> CG1_C2

    Partition 0 --> CG2_C1[Consumer Group B - Consumer 1]
    Partition 1 --> CG2_C1
    Partition 2 --> CG2_C2[Consumer Group B - Consumer 2]
```

**Characteristics**:
- Messages **retained for configurable period** --- replayable
- Consumer tracks its own offset (position in the log)
- High throughput via partition-based parallelism
- Ordered **within a partition** (not globally)
- Broker is simpler (append-only log); consumer manages more state

```
Log-Based Broker Message Lifecycle:

  Producer               Broker (Partition)       Consumer (offset=3)
     |                     |                          |
     |--- publish msg ---->|                          |
     |                  [APPEND to log at offset 5]   |
     |                     |                          |
     |                     |<--- poll (offset=3) -----|
     |                     |--- msgs 3,4,5 --------->|
     |                     |                          |-- process --|
     |                     |                          |             |
     |                     |<--- commit offset=6 -----|             |
     |                     |                          |
     |              [msg STILL in log]                |
     |              [retained until TTL expires]       |
     |                     |                          |
```

### Kafka Architecture Deep-Dive

Kafka is the dominant log-based broker in production systems. Understanding its architecture is essential for staff-level system design.

#### Core Concepts

| Concept | Definition |
|---------|-----------|
| **Topic** | A named, logical stream of messages (e.g., `user-events`, `order-updates`) |
| **Partition** | A topic is split into partitions. Each partition is an ordered, immutable log on a single broker. |
| **Offset** | A sequential ID for each message within a partition (0, 1, 2, ...) |
| **Broker** | A single Kafka server. A cluster has multiple brokers. |
| **Consumer Group** | A set of consumers that cooperatively consume a topic. Each partition is assigned to exactly one consumer in the group. |
| **ISR (In-Sync Replicas)** | The set of replicas that are caught up with the leader. Only ISR members can become the new leader on failover. |
| **Controller** | One broker elected as the cluster controller. Manages partition leadership, broker membership, and topic creation. |

#### Partition Assignment to Consumer Groups

A topic with 6 partitions distributed across a consumer group of 3 consumers:

```
Topic: order-events (6 partitions)

Partition 0  ──┐
Partition 1  ──┤── Consumer 1 (handles P0, P1)
               │
Partition 2  ──┐
Partition 3  ──┤── Consumer 2 (handles P2, P3)
               │
Partition 4  ──┐
Partition 5  ──┤── Consumer 3 (handles P4, P5)
```

If Consumer 3 dies, rebalancing occurs:

```
After rebalance (Consumer 3 down):

Partition 0  ──┐
Partition 1  ──┤── Consumer 1 (handles P0, P1, P4)
Partition 4  ──┘

Partition 2  ──┐
Partition 3  ──┤── Consumer 2 (handles P2, P3, P5)
Partition 5  ──┘
```

> **Key constraint**: You cannot have more consumers in a group than partitions. If you have 6 partitions and 8 consumers, 2 consumers sit idle. This is why partition count is a capacity planning decision you make early.

#### Replication and ISR

Each partition has one **leader** and N-1 **followers** (replicas). All reads and writes go through the leader. Followers replicate asynchronously.

```
Partition 0 Replication (replication factor = 3):

  Broker 1 (Leader)     Broker 2 (Follower)    Broker 3 (Follower)
  ┌──────────────┐      ┌──────────────┐       ┌──────────────┐
  │ offset 0     │      │ offset 0     │       │ offset 0     │
  │ offset 1     │      │ offset 1     │       │ offset 1     │
  │ offset 2     │      │ offset 2     │       │ offset 2     │
  │ offset 3     │      │ offset 3     │       │              │
  │ offset 4     │ <--- │ (catching up) │       │ (lagging)    │
  │ offset 5     │      │              │       │              │
  └──────────────┘      └──────────────┘       └──────────────┘

  ISR = {Broker 1, Broker 2}    (Broker 3 fell out of ISR)

  - If Broker 1 fails: Broker 2 becomes leader (it's in ISR)
  - If min.insync.replicas=2: Writes succeed (2 replicas in ISR)
  - Broker 3 must catch up before re-joining ISR
```

#### Key Configuration Parameters

| Parameter | What It Controls | Trade-off |
|-----------|-----------------|-----------|
| `acks=0` | No acknowledgment | Fastest, may lose messages |
| `acks=1` | Leader acknowledges | Fast, may lose if leader fails before replication |
| `acks=all` | All ISR members acknowledge | Slowest, highest durability |
| `min.insync.replicas` | Minimum ISR size to accept writes | Higher = more durable, but writes fail if too many replicas are down |
| `enable.idempotence=true` | Deduplicates producer retries | Prevents duplicates from network retries |
| `retention.ms` | How long to keep messages | Longer = more replay ability, more disk |
| `max.poll.records` | Max records per consumer poll | Higher = better throughput, more memory |

---

### Delivery Guarantees

This is one of the most misunderstood topics in distributed systems. The guarantee describes what happens when failures occur.

#### At-Most-Once

Fire and forget. The producer sends the message and does not wait for acknowledgment. If the broker is down or the network drops the message, it is lost.

```
Producer ---> [message] ---> Broker (maybe)
                                |
                         (no retry on failure)
```

- **When to use**: Metrics, analytics, logs where occasional loss is acceptable
- **Kafka config**: `acks=0`
- **Risk**: Silent data loss

#### At-Least-Once

The producer retries until the broker acknowledges. The consumer processes and then acknowledges. If the consumer crashes after processing but before acknowledging, the message is redelivered.

```
Producer ---> [message] ---> Broker ---> Consumer
                  |                         |
            (retry until ACK)        (may process twice)
```

- **When to use**: Most production systems. Combine with idempotent consumers.
- **Kafka config**: `acks=all`, `retries=MAX_INT`, `enable.idempotence=true`
- **Risk**: Duplicate processing (handle with idempotency)

#### Exactly-Once

The hardest guarantee. Requires either:
1. **Idempotent consumers**: Processing the same message twice has the same effect as processing it once (the application handles deduplication)
2. **Transactional messaging**: Kafka transactions (read-process-write atomically within Kafka)

```
Option A: Idempotent Consumer
  Queue delivers msg X twice
  Consumer: "I already processed X (seen in dedup table), skip"

Option B: Kafka Transactions
  Consumer reads from input topic
  Processes message
  Writes to output topic + commits offset  <-- all-or-nothing
```

- **When to use**: Financial transactions, payment processing, inventory management
- **Kafka config**: `transactional.id`, `isolation.level=read_committed`
- **Cost**: Higher latency, reduced throughput, operational complexity

> **Staff-level insight**: True exactly-once is impossible in the general case (see the Two Generals' Problem). What systems call "exactly-once" is really "at-least-once delivery + idempotent processing" or "at-least-once delivery + transactional state updates." The semantics are effectively exactly-once from the application's perspective, but the mechanism is deduplication, not prevention.

---

### Consumer Patterns

#### Competing Consumers (Work Queue)

Multiple consumers share a queue. Each message is delivered to exactly **one** consumer. This is the pattern for parallelizing work.

```
                    ┌──── Consumer A (processes msg 1, 4, 7...)
                    │
Queue ──────────────┼──── Consumer B (processes msg 2, 5, 8...)
                    │
                    └──── Consumer C (processes msg 3, 6, 9...)
```

- **Kafka**: One consumer group, multiple consumers. Each partition assigned to one consumer.
- **RabbitMQ**: Multiple consumers on the same queue.
- **SQS**: Multiple pollers on the same queue; visibility timeout prevents double-delivery.
- **Use case**: Video transcoding jobs, email sending, order processing.

#### Fan-Out (Pub/Sub)

Each subscriber (consumer group) gets **all** messages. This is the pattern for broadcasting events.

```
                    ┌──── Consumer Group A (analytics) ──── gets ALL messages
                    │
Topic ──────────────┼──── Consumer Group B (search index) ── gets ALL messages
                    │
                    └──── Consumer Group C (notifications) ─ gets ALL messages
```

- **Kafka**: Multiple consumer groups on the same topic.
- **RabbitMQ**: Fanout exchange binds to multiple queues.
- **SNS + SQS**: SNS topic fans out to multiple SQS queues.
- **Use case**: Order placed event triggers inventory update, analytics, email, and fraud check.

#### Dead Letter Queue (DLQ)

Messages that fail processing repeatedly are moved to a separate queue for inspection rather than blocking the main queue or being silently dropped.

```
Main Queue ──── Consumer ──── [process]
                   |
                   |── success ──> commit
                   |
                   |── failure (attempt 1) ──> NACK, requeue
                   |── failure (attempt 2) ──> NACK, requeue
                   |── failure (attempt 3) ──> move to DLQ
                                                    |
                                              Dead Letter Queue
                                                    |
                                              Manual inspection
                                              or automated retry
                                              after fix deployed
```

- **SQS**: Built-in DLQ support with `maxReceiveCount`.
- **RabbitMQ**: Dead letter exchange with `x-dead-letter-exchange` and `x-message-ttl`.
- **Kafka**: No built-in DLQ; implement in application code (publish to a `*.dlq` topic).

#### Consumer Lag Monitoring

Consumer lag is the difference between the latest message offset and the consumer's committed offset. It is the single most important operational metric for queue-based systems.

```
Partition offset:    0  1  2  3  4  5  6  7  8  9  10  11  12
                     ■  ■  ■  ■  ■  ■  ■  ■  ■  ■   ■   ■   ■
                                    ^                       ^
                              consumer offset          latest offset
                              (committed: 5)           (head: 12)

                              LAG = 12 - 5 = 7 messages behind
```

- **Healthy lag**: Small and stable (< 100 messages, depending on processing time)
- **Growing lag**: Consumers cannot keep up --- add consumers or optimize processing
- **Lag spike after deploy**: Normal if consumer restarts. Should recover.
- **Tools**: Kafka's `consumer_lag` metric, Burrow (LinkedIn's lag monitor), Prometheus exporters

---

### Ordering Guarantees

Ordering is where most message queue misunderstandings happen.

| System | Ordering Guarantee | Mechanism |
|--------|--------------------|-----------|
| **Kafka** | Ordered within a partition | Partition key determines routing. All messages with key `user_42` go to the same partition. |
| **RabbitMQ** | Ordered within a queue (single consumer) | Lost with competing consumers. Use single consumer or consistent hashing exchange. |
| **SQS Standard** | **No ordering guarantee** | Designed for maximum throughput. Messages may arrive out of order. |
| **SQS FIFO** | Ordered within a message group | `MessageGroupId` determines ordering scope. 300 msg/sec per group, 3000 msg/sec per queue. |
| **Pulsar** | Ordered within a partition (like Kafka) | Key-based routing to partitions. |
| **Redis Streams** | Ordered within a stream | Single stream = single ordered log. Consumer groups for parallel consumption. |

**The partition key decision is critical**:

```
Topic: order-events

If partition key = order_id:
  ✓ All events for order #123 are in order (created → paid → shipped)
  ✗ Events across orders may be out of order

If partition key = user_id:
  ✓ All events for user #42 are in order
  ✗ Events for different users may be out of order
  ✓ All of user #42's orders are in order relative to each other

If partition key = none (round-robin):
  ✗ No ordering guarantees at all
  ✓ Maximum throughput (even distribution)
```

---

## Stripe's Idempotency as Event Sourcing

Stripe's approach to reliable payment processing is a masterclass in combining message queues with idempotency. It effectively implements event sourcing without a formal event sourcing framework.

### The Idempotency Key Pattern

Every mutating Stripe API call accepts an `Idempotency-Key` header:

```
POST /v1/charges
Idempotency-Key: abc123
Content-Type: application/json

{ "amount": 2000, "currency": "usd", "source": "tok_visa" }
```

**The server-side flow**:

```
Request arrives with Idempotency-Key: abc123
         |
         v
┌─────────────────────────────┐
│ Check idempotency store:    │
│ Has abc123 been seen?       │
├──────────┬──────────────────┤
│   YES    │       NO         │
│          │                  │
│ Return   │ 1. Lock on abc123│
│ stored   │ 2. Execute req   │
│ result   │ 3. Store result  │
│          │ 4. Release lock  │
│          │ 5. Return result │
└──────────┴──────────────────┘
```

### How This Connects to Event Sourcing

The idempotency store is conceptually an event log:

| Event Sourcing Concept | Stripe Equivalent |
|----------------------|-------------------|
| Event | API request (identified by idempotency key) |
| Event log | Idempotency store (key -> request + result) |
| Deterministic replay | Same idempotency key always returns same result |
| Exactly-once semantics | Achieved via deduplication, not prevention |

### The "Completer" Process Pattern

For multi-step operations (create charge -> capture -> settle), Stripe uses a pattern that ensures completion even if the original request handler crashes:

```
                        ┌──────────────────┐
   Client Request ────> │ Write Job Record │
                        │ (intent + steps) │
                        └────────┬─────────┘
                                 │
                     ┌───────────┴───────────┐
                     │                       │
              ┌──────▼──────┐         ┌──────▼──────┐
              │ Process     │         │ Completer   │
              │ Steps       │         │ Process     │
              │ (happy path)│         │ (picks up   │
              └──────┬──────┘         │  incomplete │
                     │                │  jobs)      │
                     │ (crash!)       └──────┬──────┘
                     │                       │
                     └───────────────────────┘
                                 │
                          ┌──────▼──────┐
                          │ Job Record  │
                          │ marked      │
                          │ COMPLETE    │
                          └─────────────┘
```

**Step-by-step**:

1. **Write the intent**: Before doing anything, write a durable "job record" describing the full operation (all steps needed).
2. **Process steps sequentially**: Each step is individually idempotent. The job record tracks which steps have completed.
3. **Completer sweeps**: A background process periodically scans for incomplete job records (started > N seconds ago but not complete). It re-executes from the last checkpoint.
4. **Each step is idempotent**: The completer can retry any step safely --- the external system (payment processor, bank) recognizes duplicate requests via idempotency keys.

This is essentially a simple **saga with automatic completion**. No saga orchestrator needed --- just a durable job record and an idempotent retry loop.

**Cross-references**: [[07_building_blocks/05_api_design|API Design]] for idempotency key design, [[07_building_blocks/04_databases_at_scale|Databases at Scale]] for the outbox pattern that ensures the job record and business state are written atomically.

---

## Implementation Patterns

### Kafka

**When to choose**: High throughput (100K+ msg/sec), need replay capability, stream processing pipelines, event sourcing.

**Key configuration for production**:

```properties
# Producer - durability
acks=all
min.insync.replicas=2
enable.idempotence=true
retries=2147483647
max.in.flight.requests.per.connection=5

# Consumer - reliability
enable.auto.commit=false
auto.offset.reset=earliest
max.poll.records=500
session.timeout.ms=30000
heartbeat.interval.ms=10000

# Topic - data management
retention.ms=604800000          # 7 days
cleanup.policy=delete           # or "compact" for changelog topics
num.partitions=12               # plan for growth
replication.factor=3
```

**Partition key strategy**:

| Use Case | Partition Key | Rationale |
|----------|--------------|-----------|
| User activity | `user_id` | All activity for one user in order |
| Order lifecycle | `order_id` | Created/paid/shipped events in order |
| Multi-tenant SaaS | `tenant_id` | Isolate tenant processing |
| IoT telemetry | `device_id` | All readings from one device in order |
| General high-throughput | None (round-robin) | Maximum parallelism, no ordering |

**Common Kafka patterns**:

```python
# Pseudo-code: Idempotent consumer with deduplication

def consume(message):
    msg_id = message.headers["message-id"]

    # Check dedup table (within same transaction as business logic)
    if db.exists("processed_messages", msg_id):
        log.info(f"Duplicate message {msg_id}, skipping")
        return

    # Process business logic
    result = process_order(message.value)

    # Write result AND dedup record in same DB transaction
    with db.transaction():
        db.insert("orders", result)
        db.insert("processed_messages", {"id": msg_id, "processed_at": now()})

    # Commit Kafka offset AFTER database transaction succeeds
    consumer.commit(message.offset + 1)
```

### RabbitMQ

**When to choose**: Complex routing requirements, moderate volume (< 50K msg/sec), need fine-grained acknowledgment and dead letter handling, task queues.

**Exchange types**:

```
Direct Exchange (exact routing key match):
  Producer --[key: "order.created"]--> Exchange ---> Queue: order-processing

Topic Exchange (pattern matching):
  Producer --[key: "order.created"]--> Exchange ---> Queue: order.* (matches)
  Producer --[key: "payment.failed"]--> Exchange ---> Queue: *.failed (matches)
  Producer --[key: "audit.order.created"]--> Exchange ---> Queue: audit.# (matches)

Fanout Exchange (broadcast):
  Producer --[any key]--> Exchange ---> Queue A (gets copy)
                                   ---> Queue B (gets copy)
                                   ---> Queue C (gets copy)

Headers Exchange (header-based routing):
  Producer --[headers: {type: "alert", severity: "critical"}]--> Exchange
  Queue bound with x-match: all, type: alert, severity: critical (matches)
```

**Key configuration**:

```python
# Prefetch count (how many unacknowledged messages per consumer)
channel.basic_qos(prefetch_count=10)  # Process 10 at a time

# Dead letter exchange
channel.queue_declare(
    queue="orders",
    arguments={
        "x-dead-letter-exchange": "dlx",
        "x-dead-letter-routing-key": "orders.dead",
        "x-message-ttl": 60000,          # 60s before dead-lettering
        "x-max-length": 100000,           # Max queue depth
    }
)

# Publisher confirms (producer-side durability)
channel.confirm_delivery()
```

### SQS / SNS (AWS)

**When to choose**: Serverless architectures, AWS-native, managed (no operational burden), moderate throughput needs.

**Architecture patterns**:

```
Pattern 1: Point-to-Point (SQS)
  Producer --> SQS Queue --> Consumer (Lambda / ECS)

Pattern 2: Fan-Out (SNS)
  Producer --> SNS Topic --> Subscriber A (Lambda)
                         --> Subscriber B (HTTP endpoint)
                         --> Subscriber C (Email)

Pattern 3: Fan-Out + Durability (SNS -> SQS)
  Producer --> SNS Topic --> SQS Queue A --> Consumer A
                         --> SQS Queue B --> Consumer B
                         --> SQS Queue C --> Consumer C
  (Each SQS queue independently retries and DLQs)

Pattern 4: Event Bus (EventBridge)
  Producer --> EventBridge --> Rule A --> SQS Queue A
                           --> Rule B --> Lambda B
                           --> Rule C --> Step Functions
  (Content-based filtering without topic proliferation)
```

**SQS Standard vs FIFO**:

| Feature | SQS Standard | SQS FIFO |
|---------|-------------|----------|
| Throughput | Nearly unlimited | 300 msg/sec per group, 3000/sec per queue (with batching) |
| Ordering | Best-effort | Strict within message group |
| Delivery | At-least-once (may duplicate) | Exactly-once (5-min dedup window) |
| Cost | Lower | ~25% more expensive |
| Use case | High-volume, order-insensitive | Financial transactions, sequential workflows |

### Redis Streams

**When to choose**: Already running Redis, need lightweight streaming with consumer groups, can tolerate limited durability, want sub-millisecond latency.

```
# Add message to stream
XADD mystream * user_id 42 action "purchase" amount 99.99

# Create consumer group
XGROUP CREATE mystream my-group 0

# Read as consumer in group
XREADGROUP GROUP my-group consumer-1 COUNT 10 BLOCK 2000 STREAMS mystream >

# Acknowledge processing
XACK mystream my-group 1526569495631-0

# Check pending (unacknowledged) messages
XPENDING mystream my-group - + 10

# Claim stuck messages (consumer died)
XCLAIM mystream my-group consumer-2 30000 1526569495631-0
```

**Limitations compared to Kafka**:
- Single-node durability (unless using Redis Cluster with replicas)
- No built-in exactly-once semantics
- Limited retention capabilities (memory-bound)
- No built-in schema registry or ecosystem tooling

**Advantages over Kafka**:
- Sub-millisecond latency
- Zero additional infrastructure if already running Redis
- Simpler operational model
- Built-in message claiming for stuck consumers

---

## Scale Characteristics

| Scale | Architecture | What Breaks |
|-------|-------------|-------------|
| **10 msg/sec** | Single RabbitMQ or Redis list | Nothing --- any broker handles this trivially |
| **1K msg/sec** | Single Kafka broker or RabbitMQ | Nothing --- well within limits of a single node |
| **10K msg/sec** | Kafka cluster (3-5 brokers), multiple partitions | Consumer lag if processing is slow. Need to monitor and auto-scale consumers. |
| **100K msg/sec** | Kafka cluster (10+ brokers), partition fanout | **Partition hot spots** (skewed partition key), **consumer rebalancing storms** (frequent consumer joins/leaves), network saturation between brokers |
| **1M msg/sec** | Multi-cluster Kafka, MirrorMaker2, dedicated hardware | **Cross-datacenter replication lag**, partition count limits (~4000 partitions/broker), ZooKeeper bottlenecks (mitigated in KRaft mode), **operational complexity** |

### What Breaks at Each Scale Boundary

**10K -> 100K msg/sec (the "real distributed systems" boundary)**:

- **Partition hot spots**: If 80% of messages have the same partition key, one partition (and one consumer) handles 80% of the work. Solution: composite partition keys, pre-aggregation.
- **Consumer rebalancing storms**: When a consumer group member joins/leaves, Kafka pauses all consumers to reassign partitions. At high throughput, this pause causes lag spikes. Solution: static group membership (`group.instance.id`), cooperative rebalancing.
- **Disk I/O saturation**: Kafka is disk-bound at high throughput. Solution: dedicated disks for Kafka data, SSD for commit log, separate disks for OS page cache.

**100K -> 1M msg/sec (the "multi-cluster" boundary)**:

- **Single-cluster limits**: A single Kafka cluster tops out around 200K-500K msg/sec depending on message size and replication factor.
- **Cross-DC replication**: MirrorMaker2 replicates topics between clusters but introduces lag (100ms - seconds). Consumer applications need to handle offset mapping between clusters.
- **Partition count ceiling**: Each partition uses file handles, memory for indexes, and replication bandwidth. Beyond ~10K partitions per cluster, controller operations become slow.
- **Operational complexity**: Multi-cluster Kafka requires dedicated operations teams, custom tooling for topic management, and careful capacity planning.

---

## Trade-offs and Anti-patterns

### Anti-pattern 1: Queue as Database

Queues are for transient, flowing data. If you need to query messages by field, filter by attribute, or perform aggregations, you need a database.

```
BAD:
  "Let me store all user profiles in a Kafka topic and query by user_id"
  (Kafka is not a database --- no efficient key lookup)

GOOD:
  "User profile changes flow through Kafka to update a PostgreSQL table
   and an Elasticsearch index. Queries go to the appropriate store."
```

**Exception**: Kafka with log compaction can serve as a changelog (latest value per key), but it is not a general-purpose data store.

### Anti-pattern 2: Too Many Topics

Each topic/queue has overhead (file descriptors, memory, replication traffic, monitoring). Creating one topic per customer or one queue per request type leads to thousands of topics that overwhelm the broker.

```
BAD:
  orders-customer-001, orders-customer-002, ... orders-customer-999999

GOOD:
  orders (partitioned by customer_id)
```

### Anti-pattern 3: Ignoring Consumer Lag

Consumer lag means your system is falling behind. If lag is growing, your consumers cannot keep up with producers. Eventually, messages expire (in Kafka with retention) or memory fills up (in RabbitMQ).

**Alert thresholds** (example):
- Warning: Lag > 1000 messages for > 5 minutes
- Critical: Lag > 10000 messages or lag growing for > 15 minutes
- Emergency: Lag > retention period (messages being lost)

### Anti-pattern 4: Synchronous Communication over Queue

Using a queue for request-response (put request on queue A, wait for response on queue B) adds latency and complexity without the benefits of async processing. If the caller needs an immediate response, use gRPC or HTTP.

```
BAD:
  Client --> Request Queue --> Service --> Response Queue --> Client
  (Added 2 network hops, queue overhead, and polling latency)

GOOD:
  Client --> gRPC/HTTP --> Service --> Response
  (Direct, low-latency, simple error handling)
```

**Exception**: If the operation takes minutes/hours (video transcoding, ML training), a queue + polling/webhook for completion is the right approach.

### Anti-pattern 5: Unbounded Retry

Messages that fail processing should not be retried forever. They block the queue (head-of-line blocking in ordered queues) and waste resources.

```
GOOD retry policy:
  Attempt 1: immediate
  Attempt 2: after 1 second
  Attempt 3: after 10 seconds
  Attempt 4: after 60 seconds
  Attempt 5: move to DLQ

  DLQ messages: alert on-call, manual inspection after fix deployed
```

### Anti-pattern 6: Large Messages

Queues are optimized for small messages (< 1 MB). Large messages (images, videos, datasets) cause:
- Memory pressure on the broker
- Slow replication between broker nodes
- Consumer processing bottlenecks

```
BAD:
  Produce 50MB video file directly to Kafka topic

GOOD:
  1. Upload video to S3 (get URL: s3://bucket/video-123.mp4)
  2. Produce small message to Kafka: { "video_url": "s3://...", "format": "mp4" }
  3. Consumer downloads from S3 for processing
```

### Anti-pattern 7: No Schema Evolution Strategy

Messages evolve over time. Without a schema strategy, producers and consumers fall out of sync, causing deserialization failures in production.

```
GOOD:
  - Use a schema registry (Confluent Schema Registry, AWS Glue)
  - Avro or Protobuf with backward/forward compatibility
  - Schema evolution rules: new fields must have defaults,
    fields cannot be removed (only deprecated)
```

---

## Real-World Examples

### LinkedIn (Kafka's Origin)

Kafka was created at LinkedIn in 2011 to handle the activity stream pipeline. Today:
- **Trillions of messages per day** across hundreds of clusters
- Powers activity feeds, recommendations, analytics, and ad serving
- Open-sourced and maintained by Confluent (founded by Kafka creators)
- Key innovation: treating the message broker as a **distributed commit log** rather than a transient queue

### Stripe (Idempotent Event Processing)

Stripe processes billions of dollars in payments with extreme reliability:
- **Idempotency keys** on every mutating API call prevent double charges
- **Completer processes** ensure multi-step operations finish even after crashes
- Combination of Kafka for event streaming and custom job queues for sequential processing
- Blog post: "Idempotency Keys: How Stripe Prevents Double Charges" is a must-read for this pattern

### Uber (uReplicator)

Uber built **uReplicator** on top of Kafka MirrorMaker for cross-datacenter replication:
- Handles **trillions of messages per day** across multiple data centers
- Custom consumer framework with per-topic partition management
- Apache Helix for consumer coordination (replaced ZooKeeper dependency for consumer management)
- Uses Kafka for trip events, driver location updates, pricing, and ETA calculations

### Netflix (Event-Driven Microservices)

Netflix uses a combination of messaging technologies:
- **Kafka** for high-throughput event sourcing (billions of events/day from streaming activity)
- **SQS** for some job queue workloads (simpler operational model)
- Custom libraries on top of Kafka for schema evolution, consumer lifecycle management
- Key pattern: every microservice publishes domain events to Kafka; downstream services consume as needed

### Slack (RabbitMQ + Kafka)

Slack uses different message brokers for different use cases:
- **RabbitMQ** for real-time message delivery (low latency, complex routing to channels/DMs)
- **Kafka** for event sourcing, analytics, and search indexing (high throughput, replay)
- Migration story: moved from a single RabbitMQ cluster to a federated architecture as scale grew
- Key lesson: the broker choice depends on the workload characteristics, not a one-size-fits-all decision

### Shopify (Event-Driven Commerce)

Shopify processes millions of commerce events per day:
- Uses Kafka for order events, inventory updates, and webhook delivery
- **Outbox pattern** ensures events are published exactly once (write to DB + outbox in one transaction)
- Event-driven architecture allows merchants' apps to react to store events without polling

---

## Named Design Patterns

This building block enables and is central to the following named patterns from the [[07_building_blocks/building_blocks|Module 07 overview]]:

### Multi-Step Processes (Pattern 6)

Message queues drive **saga choreography**: each service publishes an event when its step completes, and the next service in the saga reacts to that event. The outbox pattern ensures events are published reliably.

```
Order Service          Payment Service        Inventory Service
     |                       |                       |
     |-- OrderCreated ------>|                       |
     |                       |-- PaymentCharged ---->|
     |                       |                       |-- InventoryReserved -->
     |                       |                       |
     |    (if payment fails) |                       |
     |                       |-- PaymentFailed ----->|
     |<-- OrderCancelled ----|                       |-- InventoryReleased -->
```

### Managing Long-Running Tasks (Pattern 7)

Message queues are the backbone of **job queue systems**: producers enqueue work items, worker pools consume them, DLQs handle failures, and lag monitoring tracks system health.

### Scaling Writes (Pattern 4)

Message queues **buffer writes** during spikes. Instead of writing directly to a database that might saturate, producers write to Kafka. Consumers drain the queue at a sustainable rate, writing to the database in controlled batches.

```
  Spike: 50K writes/sec          Queue (Kafka)           DB: 10K writes/sec
         │                            │                          │
         │──── 50K msg/sec ──────────>│                          │
         │                            │──── 10K msg/sec ────────>│
         │                            │    (steady drain)        │
         │   (spike absorbed)         │                          │
         │                            │   [lag grows during      │
         │                            │    spike, recovers       │
         │                            │    when spike ends]      │
```

### Real-Time Updates (Pattern 1)

Message queues enable **fan-out via pub/sub**: when a write happens, an event is published to a topic. Multiple consumer groups react independently --- one updates the cache, another sends push notifications, a third updates the search index.

---

## Appears In Design Exercises

| Exercise | How Message Queues Are Used |
|----------|-----------------------------|
| [[08_high_level_design/04_twitter_timeline\|04: Twitter Timeline]] | Fan-out-on-write via Kafka: when a user tweets, enqueue timeline update jobs for each follower. Partition by `follower_id` for ordered timeline assembly. |
| [[08_high_level_design/05_notification_system\|05: Notification System]] | Multi-channel delivery queue (push/email/SMS). Priority queuing: critical alerts skip the line. DLQ for failed deliveries. Rate limiting per user. |
| [[08_high_level_design/10_distributed_task_queue\|10: Distributed Task Queue]] | Core of the entire system. Job queues with priority, retry policies, DLQ, consumer groups, and lag monitoring. This exercise IS a message queue system design. |
| [[08_high_level_design/13_realtime_analytics\|13: Analytics Dashboard]] | Metric ingestion pipeline via Kafka. High-volume events (clicks, impressions) flow through Kafka to aggregation layer (Flink/Spark Streaming) to time-series DB. |
| [[08_high_level_design/14_log_aggregation\|14: Log Aggregation]] | Kafka as the durable transport layer between log shippers (Fluentd/Filebeat) and log storage (Elasticsearch/ClickHouse). Handles bursty log volumes. |
| [[08_high_level_design/16_video_transcoding\|16: Video Transcoding]] | Encoding job queue with priority-based processing. Multiple output formats queued as separate jobs. Progress tracking via status updates on a results topic. |
| [[08_high_level_design/17_payment_processing\|17: Payment Processing]] | Idempotent event processing with Stripe-style completer pattern. Webhook delivery queue with retry and DLQ. Transaction event sourcing for audit trail. |
| [[08_high_level_design/18_ride_matching\|18: Ride Matching]] | Driver dispatch events partitioned by geo-region. Trip lifecycle events (requested -> matched -> started -> completed) for saga orchestration. |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | Order event streaming via Kafka partitioned by `symbol` for ordered execution. Market data feed distribution to subscribers. Trade confirmation events for settlement pipeline. Compliance event log for regulatory audit trail. |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | Operation log propagation to connected clients via pub/sub. Cell change events for formula recalculation pipeline. Undo/redo event streams. |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery]] | Order lifecycle events drive kitchen, courier, and customer notification flows. Delivery assignment queue partitioned by zone. |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking System]] | Booking confirmation events trigger payment, email, and ticket generation flows. Waitlist queue with priority. Seat release events on hold expiry. |

---

## Connections

### Theory Modules (Backward References)

- **[[04_distributed_systems/06_stream_processing/stream_processing|Module 04.06: Stream Processing]]** --- Kafka architecture, CDC (Change Data Capture), stream processing frameworks (Flink, Spark Streaming). Message queues are the transport layer for stream processing.
- **[[04_distributed_systems/02_replication/replication|Module 04.02: Replication]]** --- Kafka replication is leader-follower replication applied to a commit log. ISR (in-sync replicas) is the same concept as synchronous vs asynchronous replication.
- **[[03_databases/04_recovery/recovery|Module 03.04: Recovery]]** --- The Kafka commit log is architecturally identical to a database WAL (Write-Ahead Log). Both are append-only, durable, ordered logs that enable replay and recovery.
- **[[04_distributed_systems/04_consensus/consensus|Module 04.04: Consensus]]** --- Kafka controller election uses ZooKeeper (or KRaft in newer versions) for leader election, which is a consensus problem. ISR-based leader election is a form of quorum.
- **[[04_distributed_systems/03_partitioning/partitioning|Module 04.03: Partitioning]]** --- Kafka partitions are the same concept as database partitions/shards. The partition key decision, hot spots, and rebalancing challenges are identical.

### Building Blocks (Lateral References)

- **[[07_building_blocks/05_api_design|05: API Design]]** --- Idempotency keys for exactly-once semantics. WebSocket/SSE as the delivery mechanism for queue-driven real-time updates.
- **[[07_building_blocks/04_databases_at_scale|04: Databases at Scale]]** --- The outbox pattern bridges database writes and queue publishing. Transactional outbox ensures at-least-once event delivery without distributed transactions.
- **[[07_building_blocks/08_rate_limiting|08: Rate Limiting]]** --- Backpressure mechanisms. When consumers are overwhelmed, rate limiting on the producer side prevents queue overflow. Consumer-side rate limiting prevents downstream overload.
- **[[07_building_blocks/02_caching|02: Caching]]** --- Cache invalidation via message queue: when data changes, publish an event that triggers cache eviction. This is more reliable than TTL-based invalidation.
- **[[07_building_blocks/01_load_balancing|01: Load Balancing]]** --- Kafka consumer group rebalancing is a form of load balancing. Sticky partition assignment minimizes rebalancing overhead.

### Textbook References

- **DDIA** (Designing Data-Intensive Applications), Ch. 11: Stream Processing --- Core theory behind log-based message brokers, exactly-once semantics, and stream processing
- **"Kafka: The Definitive Guide"** (Shapira, Palino) --- Comprehensive Kafka architecture, operations, and patterns
- **Stripe Engineering Blog**: "Idempotency Keys: How Stripe Prevents Double Charges" --- The completer pattern and idempotent event processing
- **"Enterprise Integration Patterns"** (Hohpe, Woolf) --- Canonical reference for messaging patterns (competing consumers, dead letter channel, message router)
- **"Building Event-Driven Microservices"** (Bellemare) --- Event-driven architecture patterns using Kafka

---

## Deep-Dive Questions

These questions are designed to test synthesis across domains, not factual recall. A strong answer demonstrates understanding of trade-offs and production realities.

> **1. You have a Kafka topic with 12 partitions and consumer lag is growing steadily. Adding more consumers to the consumer group does not help. What could be wrong, and how would you diagnose it?**
>
> A strong answer touches on: partition hot spots (most messages going to a few partitions), slow consumer processing (I/O bound, external dependency), consumer rebalancing thrashing, `max.poll.interval.ms` exceeded causing repeated rebalances, or insufficient partitions if there are already 12 consumers. Diagnosis: check per-partition lag, consumer processing time metrics, rebalance logs.

> **2. Your team uses RabbitMQ for task queuing. A new requirement demands exactly-once processing of payment events. How would you approach this without switching to Kafka?**
>
> A strong answer touches on: at-least-once delivery (publisher confirms + consumer acks) combined with idempotent consumers (deduplication table in the database, check message ID before processing). Discuss transactional outbox pattern for reliable publishing. Acknowledge that "exactly-once" is really "at-least-once + idempotent processing."

> **3. Explain why Stripe chose idempotency keys over distributed transactions for multi-step payment processing. What are the trade-offs?**
>
> A strong answer touches on: distributed transactions (2PC) are slow, fragile, and require all participants to be available simultaneously. Idempotency keys allow each step to fail independently and be retried. The completer pattern provides eventual completion. Trade-off: requires careful idempotency key design, storage for idempotency records, and the system is eventually consistent rather than immediately consistent.

> **4. You are designing a notification system that must deliver to push, email, and SMS channels. Should you use one topic with channel as a message field, or three separate topics? Defend your choice.**
>
> A strong answer discusses: separate topics allow independent consumer scaling (SMS might be slow due to carrier APIs), independent DLQs, and independent retry policies. One topic is simpler operationally but forces all channels to the same consumer group, making it harder to scale and retry independently. The strong choice is typically separate topics (or one topic with routing to channel-specific queues).

> **5. A Kafka cluster is experiencing "consumer rebalancing storms" --- consumers frequently join and leave the group, causing repeated pauses. What architectural and configuration changes would you recommend?**
>
> A strong answer touches on: static group membership (`group.instance.id`), increasing `session.timeout.ms`, cooperative sticky partitioning (`partition.assignment.strategy=cooperative-sticky`), reducing consumer group size, ensuring consumers are healthy (not OOMing or hitting `max.poll.interval.ms`), and potentially using incremental cooperative rebalancing protocol.

> **6. Compare the outbox pattern with Kafka transactions for ensuring exactly-once event publishing. When would you choose each?**
>
> A strong answer touches on: outbox pattern works with any database and any message broker (more portable), uses a single DB transaction (simpler), but requires a polling/CDC process to publish events. Kafka transactions are Kafka-specific, enable atomic read-process-write within Kafka, but do not help with external databases. Choose outbox when you need DB + event atomicity; choose Kafka transactions for pure Kafka stream processing pipelines.
