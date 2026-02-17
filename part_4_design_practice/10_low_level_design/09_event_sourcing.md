# Design: Event Sourcing Store

## Brief

An event sourcing store persists state changes as an append-only sequence of events rather than overwriting the current state. Instead of storing "account balance = $150," it stores "deposited $100," "deposited $80," "withdrew $30." The current state is derived by replaying all events. This pattern provides a complete audit trail, enables temporal queries (what was the state at time T?), supports event replay for debugging and migration, and naturally integrates with CQRS (Command Query Responsibility Segregation). Stripe's payment ledger, banking systems, EventStoreDB, and Axon Framework are built on event sourcing. The pattern connects directly to Kafka's append-only log, database WAL (write-ahead log), and Git's commit history.

## Requirements

### Functional

1. Append an event to a stream (identified by aggregate ID, e.g., "order-123")
2. Read all events for a stream in order (replay to rebuild state)
3. Read events after a specific version/position (incremental replay)
4. Support optimistic concurrency: append only if the stream version matches expected (prevent conflicting writes)
5. Support global event ordering across streams (for projections that span aggregates)
6. Support snapshots: periodically save derived state to avoid replaying entire history

### Non-Functional

- **Append latency**: <5ms for a single event write
- **Replay throughput**: >10K events/second for stream replay
- **Immutability**: events are never modified or deleted (append-only, compaction only for snapshots)
- **Durability**: events must not be lost (they ARE the source of truth)
- **Ordering**: events within a stream are strictly ordered; global ordering is best-effort
- **Scalable**: handle millions of streams with thousands of events each

## API Design

Think about: What interface would consumers of this component use?

- `append(stream_id, expected_version, events[])` --- returns new_version or ConflictError
- `read_stream(stream_id, from_version?)` --- returns Event[]
- `read_all(from_position?)` --- returns Event[] (global ordered stream for projections)
- `save_snapshot(stream_id, version, state)` / `load_snapshot(stream_id)` --- returns (version, state)
- What does an Event look like? (stream_id, version, event_type, data, metadata, timestamp)
- How does `expected_version` enable optimistic concurrency? What happens on conflict?
- How does the caller specify event types and schemas? (String type + JSON payload? Typed events with schema registry?)

**Interviewer follow-up**: "How would you handle event schema evolution? Version 1 of 'OrderPlaced' has 5 fields, version 2 adds a 6th. Old events still exist in the store. How do you replay them?"

## Data Model

Think about: What internal state does this component maintain?

- **Events table**: (global_position BIGSERIAL, stream_id, version, event_type, data JSONB, metadata JSONB, created_at)
- What index structure supports both per-stream reads and global reads? (Composite index on (stream_id, version) + primary key on global_position)
- **Snapshots table**: (stream_id, version, state JSONB, created_at)
- How do you enforce per-stream ordering without global contention? (Unique constraint on (stream_id, version))
- What's the storage per event? (~500 bytes for metadata + data). For 1 billion events: ~500GB.
- How does partitioning work? By stream_id (good for replay) or by global_position (good for projections)?

**Interviewer follow-up**: "EventStoreDB uses a single append-only log for all events, with stream indexes on top. PostgreSQL-backed event stores use a table with indexes. What are the performance trade-offs?"

## Key Algorithms

Think about: What are the core operations?

1. **Append with optimistic concurrency**:
   ```
   INSERT INTO events (stream_id, version, event_type, data)
   VALUES (stream_id, expected_version + 1, type, data)
   -- unique constraint on (stream_id, version) prevents concurrent conflicting appends
   ```
   If constraint violation --- ConflictError. Caller retries with new expected version.

2. **Stream replay**: `SELECT * FROM events WHERE stream_id = ? AND version > ? ORDER BY version`. For a stream with 10K events, this must be fast. Index on (stream_id, version) makes it a range scan.

3. **Snapshot + replay**: Load latest snapshot (version N, state S), then replay only events from version N+1 forward. Apply each event to state S. When to snapshot? (Every N events? On schedule? On demand?)

4. **Projection building**: Read the global event stream, maintain a read model (e.g., materialized view for "all orders by customer"). The projector tracks its last-processed position and resumes from there. How do you handle projector failures? (Checkpoint position, replay from checkpoint)

5. **The "completer" process (Stripe pattern)**: For operations that span multiple steps (create charge --- capture payment --- send receipt), the event log records each step. A background "completer" process scans for incomplete operations --- events that indicate a step started but no subsequent event indicates completion. The completer retries the incomplete step. Combined with idempotency keys, this provides exactly-once semantics without distributed transactions. This is how Stripe ensures every charge is either fully processed or fully rolled back, even across crashes. See [[../../part_1_foundations/04_distributed_systems/03_consistency/consistency|Consistency]] for the theoretical foundation and [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] for how Kafka's consumer offsets implement a similar checkpoint-and-resume pattern.

**Interviewer follow-up**: "Explain how Stripe's idempotency key pattern works with event sourcing. A client submits a charge with idempotency_key='abc'. The server crashes after recording the event but before calling the payment processor. What happens on retry?"

## Failure Scenarios

Think about: What can go wrong?

1. **Crash between append and side-effect**: Event is appended (charge created) but the side-effect (call payment processor) never happens. Without the completer pattern, the operation is stuck. With it, the completer detects the incomplete operation and retries. The idempotency key ensures the payment processor treats the retry as the same operation, not a duplicate charge --- this is exactly the architecture Stripe describes in their idempotency key documentation. See [[../08_high_level_design/17_payment_processing|Payment Processing]] for the full system context.
2. **Conflicting concurrent writes**: Two processes both read stream at version 5, both try to append version 6. One wins (optimistic concurrency), one gets ConflictError. The loser must re-read, re-decide, and retry. How does this interact with business logic? (The decision may change after seeing the concurrent event.)
3. **Projection falls behind**: The event stream produces 10K events/sec but the projector processes 5K/sec. The projection becomes increasingly stale. How do you scale the projector? (Partition by stream_id, process in parallel)
4. **Event schema change**: Version 2 of an event has a different structure than version 1. Replaying the stream encounters both versions. The event handler must understand both. (Upcasting: transform old events to new schema on read)
5. **Snapshot corruption**: A snapshot is wrong (due to a bug in the state-building logic). All aggregates loaded from that snapshot have incorrect state. How do you recover? (Delete corrupt snapshots, rebuild from events. Events are the source of truth.)

**Interviewer follow-up**: "If events are immutable and a bug caused incorrect events to be appended, how do you 'fix' the data? (Compensating events, not deletion)"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Events are facts, state is derived**: The fundamental mental shift in event sourcing is that the event log IS the database. Current state is a materialized view --- a projection of the event stream, computed on demand or maintained incrementally. This means you can always rebuild state from scratch by replaying events. You can build new projections on old data. You can debug by replaying up to the point of failure. This is the same insight that makes Kafka powerful: the log is the source of truth, consumers are projections.

2. **The "completer" pattern replaces distributed transactions**: Stripe's approach to exactly-once processing doesn't use two-phase commit. Instead: (1) record intent as an event with an idempotency key, (2) attempt the side-effect, (3) record the outcome as another event. If the process crashes between steps 1 and 2, a background "completer" process scans for events without outcome events and retries. The idempotency key ensures the side-effect is safe to retry. This is fundamentally a saga pattern implemented via event sourcing, and it's how most payment processors achieve correctness without distributed transactions. The same pattern applies to any multi-step operation where you need exactly-once semantics --- see [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] for how Kafka consumer groups use a similar checkpoint-and-retry mechanism, and [[../08_high_level_design/17_payment_processing|Payment Processing]] for the full Stripe architecture.

3. **Optimistic concurrency is the only concurrency model**: Pessimistic locking (SELECT FOR UPDATE) doesn't scale in event-sourced systems --- streams are the concurrency boundary, and locking a stream blocks all commands against that aggregate. Optimistic concurrency (append-if-version-matches) lets concurrent commands proceed and detects conflicts at write time. The conflict rate is typically low (most commands target different streams), and conflict resolution is application-specific (retry, merge, reject).

4. **Snapshots trade correctness risk for read performance**: Without snapshots, rebuilding an aggregate with 100K events requires replaying all 100K. With snapshots every 100 events, you replay at most 100. But a snapshot is derived state --- if the event-handling logic had a bug when the snapshot was taken, the snapshot is wrong. Events are always correct (they're facts). Production systems must support "rebuild from scratch" (ignore snapshots, replay from event 0) as a recovery mechanism.

5. **CQRS is the natural companion to event sourcing**: Writes go through the event store (append events). Reads come from projections (materialized views optimized for query patterns). This separation means you can optimize reads independently of writes --- denormalize aggressively, build multiple projections for different query patterns, rebuild projections when requirements change. The cost is eventual consistency between the write model and read models (a write is visible in the event store immediately but takes milliseconds to propagate to projections).

6. **Event sourcing is WAL for application state**: A database WAL (write-ahead log) records every change before applying it to the data files. Event sourcing records every change before deriving the current state. Kafka's append-only log records every message. Git records every change as a commit. The pattern is the same: append-only log + derived views. Understanding this connection means you already understand event sourcing if you understand WAL, and vice versa.

</details>

## Connections

- **Theory**: [[../../part_1_foundations/01_operating_systems/04_persistence/persistence|Persistence]] --- WAL as event sourcing's ancestor
- **Theory**: [[../../part_1_foundations/03_databases/04_recovery/recovery|Recovery]] --- WAL replay = event replay
- **Theory**: [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] --- projections are stream processors consuming the event log
- **Theory**: [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] --- event log replication for HA
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] --- Kafka as a distributed event store; the completer pattern from Stripe's architecture
- **Design exercise**: [[../08_high_level_design/17_payment_processing|Payment Processing]] --- Stripe's idempotency + event sourcing architecture
- **Deep dive**: [[../09_deep_dive_exercises/02_why_did_they_choose/kafka_append_log|Kafka's Append-Only Log]] --- Kafka IS distributed event sourcing
- **Deep dive**: [[../09_deep_dive_exercises/01_what_happens_when/postgres_insert|PostgreSQL INSERT]] --- WAL -> heap -> indexes mirrors event -> snapshot -> projection
- **Related**: [[05_pub_sub_system|Pub/Sub System]] --- events published to subscribers = projections
- **Related**: [[10_webhook_delivery|Webhook Delivery]] --- events trigger outgoing webhooks
