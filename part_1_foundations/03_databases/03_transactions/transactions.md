# Transactions

## What Is It?

A transaction is a group of database operations that either all succeed (commit) or all fail (abort) — the database guarantees there's no in-between state. This sounds simple, but implementing it while allowing thousands of concurrent transactions to run efficiently is one of the hardest problems in computer science. It's the reason you can transfer money between bank accounts without losing it, why two users editing the same document don't corrupt each other's data, and why your payment system doesn't double-charge customers.

Understanding transactions at a staff level means knowing more than the ACID acronym. It means understanding *how* isolation levels are implemented (locking vs MVCC vs SSI), *why* different databases chose different defaults, *what anomalies* your chosen isolation level allows, and *when* to give up on database transactions entirely and use application-level patterns like Sagas. These decisions directly affect correctness, performance, and operational complexity in every system you design.

## How It Works

### ACID Properties

```
┌─────────────────────────────────────────────────────────────┐
│                    ACID Properties                           │
├──────────────┬──────────────────────────────────────────────┤
│  Atomicity   │  All-or-nothing. If any part of the         │
│              │  transaction fails, the entire thing is      │
│              │  rolled back. Implemented via undo logs.     │
├──────────────┼──────────────────────────────────────────────┤
│  Consistency │  Database moves from one valid state to     │
│              │  another. Constraints (FK, CHECK, UNIQUE)    │
│              │  are enforced. (Application's responsibility │
│              │  for business logic constraints.)            │
├──────────────┼──────────────────────────────────────────────┤
│  Isolation   │  Concurrent transactions don't interfere.   │
│              │  Each transaction appears to execute alone.  │
│              │  Different isolation levels allow different  │
│              │  degrees of interference for performance.    │
├──────────────┼──────────────────────────────────────────────┤
│  Durability  │  Once committed, data survives crashes.     │
│              │  Implemented via WAL + fsync.                │
│              │  See Module 04: Recovery.                    │
└──────────────┴──────────────────────────────────────────────┘
```

### Isolation Levels and Their Anomalies

The SQL standard defines four isolation levels, but real databases implement them differently. Here's what actually happens:

```
Isolation Levels (weakest → strongest):

Read Uncommitted ← Dirty reads allowed (almost never used)
       │
Read Committed   ← Each statement sees latest committed data
       │            (PostgreSQL default, Oracle default)
       │
Repeatable Read  ← Snapshot at transaction start
       │            (MySQL/InnoDB default)
       │
Serializable     ← As if transactions ran one-at-a-time
                    (most expensive, highest correctness)
```

#### Anomalies in Detail

**Dirty Read**: Reading data from an uncommitted transaction that might roll back.
```
T1: BEGIN
T1: UPDATE accounts SET balance = 0 WHERE id = 1;   -- was 1000
                   T2: BEGIN
                   T2: SELECT balance FROM accounts WHERE id = 1;
                   T2: → reads 0 (UNCOMMITTED data!)
T1: ROLLBACK       -- balance goes back to 1000
                   T2: → made a decision based on data that never existed
```

**Non-Repeatable Read**: Same query returns different results within one transaction.
```
T1: BEGIN
T1: SELECT balance FROM accounts WHERE id = 1;  → 1000
                   T2: BEGIN
                   T2: UPDATE accounts SET balance = 500 WHERE id = 1;
                   T2: COMMIT
T1: SELECT balance FROM accounts WHERE id = 1;  → 500 (different!)
```

**Phantom Read**: New rows appear in a repeated range query.
```
T1: BEGIN
T1: SELECT COUNT(*) FROM orders WHERE user_id = 5;  → 10
                   T2: BEGIN
                   T2: INSERT INTO orders (user_id, ...) VALUES (5, ...);
                   T2: COMMIT
T1: SELECT COUNT(*) FROM orders WHERE user_id = 5;  → 11 (phantom!)
```

**Write Skew**: The most subtle anomaly. Two transactions read overlapping data, make independent decisions, and together violate a constraint that neither would violate alone.
```
Constraint: At least one doctor must be on call.
Currently: Alice and Bob are both on call.

T1: BEGIN                          T2: BEGIN
T1: SELECT COUNT(*) FROM doctors   T2: SELECT COUNT(*) FROM doctors
    WHERE on_call = true;              WHERE on_call = true;
    → 2 (safe to go off call)          → 2 (safe to go off call)
T1: UPDATE doctors                 T2: UPDATE doctors
    SET on_call = false                SET on_call = false
    WHERE name = 'Alice';              WHERE name = 'Bob';
T1: COMMIT ✅                      T2: COMMIT ✅
                                   → Nobody is on call! CONSTRAINT VIOLATED
```

Write skew is allowed by Snapshot Isolation (PostgreSQL's "Repeatable Read") but prevented by true Serializable isolation.

### MVCC (Multi-Version Concurrency Control)

MVCC is the dominant concurrency control mechanism in modern databases. The key idea: instead of blocking readers when a writer is active, keep multiple versions of each row. Readers see a consistent snapshot; writers create new versions.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "MVCC Version Chain"
        V1["Version 1<br/>xmin=100, xmax=105<br/>balance=1000"]
        V2["Version 2<br/>xmin=105, xmax=110<br/>balance=800"]
        V3["Version 3<br/>xmin=110, xmax=∞<br/>balance=950"]
    end
    V3 -->|"previous version"| V2
    V2 -->|"previous version"| V1

    subgraph "Transaction Visibility"
        TX_A["Transaction 103<br/>Sees: Version 1<br/>(started before 105)"]
        TX_B["Transaction 108<br/>Sees: Version 2<br/>(started after 105,<br/>before 110)"]
        TX_C["Transaction 115<br/>Sees: Version 3<br/>(started after 110)"]
    end

    TX_A -.->|sees| V1
    TX_B -.->|sees| V2
    TX_C -.->|sees| V3
```

**The fundamental MVCC visibility rule:**
```
A row version is visible to transaction T if:
  1. xmin (creating transaction) committed before T's snapshot
  2. xmax (deleting transaction) is either:
     - NULL (row not deleted), OR
     - NOT committed, OR
     - Committed AFTER T's snapshot

In PostgreSQL terms:
  visible = (xmin committed && xmin < snapshot_xid) &&
            (xmax == 0 || !xmax_committed || xmax >= snapshot_xid)
```

### PostgreSQL vs InnoDB MVCC: Two Different Approaches

This is a critical implementation difference with real operational consequences:

```
PostgreSQL MVCC: Old versions stored IN THE HEAP

Heap Page:
┌──────────────────────────────────────────────┐
│ Version 3 (LIVE)   xmin=110, xmax=0          │
│ Version 2 (DEAD)   xmin=105, xmax=110        │
│ Version 1 (DEAD)   xmin=100, xmax=105        │
│ (dead versions accumulate until VACUUM)       │
└──────────────────────────────────────────────┘

Consequences:
  ✅ Simple implementation, fast writes (just append new version)
  ❌ Table bloat: dead versions consume space until VACUUM runs
  ❌ Index bloat: ALL indexes point to dead versions too
  ❌ VACUUM is operationally painful at scale
  ❌ Transaction ID wraparound (must VACUUM before 2B transactions)

──────────────────────────────────────────────────────

InnoDB MVCC: Old versions stored in UNDO LOG (separate)

Clustered Index (table):
┌──────────────────────────────────────────────┐
│ Version 3 (LIVE, latest)  → undo ptr ─────┐ │
│ (only latest version in the main table)    │ │
└────────────────────────────────────────────┘ │
                                               │
Undo Log (rollback segment):                   │
┌──────────────────────────────────────────────┤
│ Version 2 (previous)       ← ──────────────┘ │
│ Version 1 (oldest)                            │
│ (automatically purged by purge thread)        │
└───────────────────────────────────────────────┘

Consequences:
  ✅ Table stays compact (only live data in clustered index)
  ✅ No VACUUM needed — undo log purged automatically
  ✅ No transaction ID wraparound problem
  ❌ Long-running transactions prevent undo log purging → undo log grows
  ❌ Older versions require traversing the undo chain → slower for
     long version chains
```

### Snapshot Isolation vs Serializable

```
Snapshot Isolation (SI):
  - Each transaction gets a snapshot at BEGIN
  - Reads see the snapshot, never blocked by writes
  - Writes use "first-writer-wins": if two transactions
    write the same row, the second one aborts
  - ALLOWS write skew anomaly

Serializable Snapshot Isolation (SSI):
  - Built on SI, adds conflict detection
  - Tracks read sets and write sets
  - Detects rw-conflicts (T1 reads something T2 writes)
  - If a dangerous pattern is detected, aborts one transaction
  - PREVENTS write skew (but may have false positives → unnecessary aborts)

PostgreSQL's "Serializable":
  - Uses SSI (Cahill et al., 2008)
  - No locking! Optimistic: run transactions, abort if conflict detected
  - Lower overhead than traditional 2PL serializable
  - Must handle aborted transactions (retry logic in application)

MySQL's "Serializable":
  - Uses traditional 2PL (two-phase locking)
  - SELECT → shared lock, UPDATE → exclusive lock
  - Readers block writers, writers block readers
  - No phantom protection without gap locks
  - Higher overhead, more deadlocks, but simpler model
```

### Two-Phase Locking (2PL)

The textbook approach to serializable transactions. Still used by MySQL at the Serializable level.

```
Two-Phase Locking Protocol:

Phase 1 (Growing): Acquire locks, never release
Phase 2 (Shrinking): Release locks, never acquire

  Time →
  ┌──────────────────────────────────────────┐
  │                    ╱╲                     │
  │  Locks held      ╱  ╲                    │
  │                 ╱    ╲                   │
  │               ╱      ╲                  │
  │             ╱        ╲                 │
  │           ╱ Growing    ╲ Shrinking      │
  │         ╱   phase       ╲ phase         │
  └──────────────────────────────────────────┘

Lock Types:
  S (Shared):    Multiple transactions can hold simultaneously (readers)
  X (Exclusive): Only one transaction can hold (writer)

  Compatibility:
       │ S │ X │
  ─────┼───┼───┤
    S  │ ✅│ ❌│
    X  │ ❌│ ❌│

Deadlock:
  T1: LOCK(A) →→→→ LOCK(B) wait...
  T2: LOCK(B) →→→→ LOCK(A) wait...  ← Circular wait!

  Solutions:
  1. Timeout: Abort after N seconds waiting
  2. Wait-for graph: Detect cycles, abort one transaction
  3. Lock ordering: Always acquire locks in the same order
     (application-level prevention)
```

### Distributed Transactions: 2PC and Why It's Avoided

**Two-Phase Commit (2PC)**: The textbook protocol for distributed transactions across multiple databases or services.

```
Two-Phase Commit Protocol:

                    Coordinator
                   ┌──────────┐
                   │ PREPARE? │
                   └──┬───┬───┘
                      │   │
           ┌──────────┘   └──────────┐
           v                         v
    ┌──────────────┐          ┌──────────────┐
    │ Participant A│          │ Participant B│
    │              │          │              │
    │ "Yes, I can  │          │ "Yes, I can  │
    │  commit"     │          │  commit"     │
    └──────┬───────┘          └──────┬───────┘
           │                         │
           └──────────┐   ┌──────────┘
                      v   v
                   ┌──────────┐
                   │  COMMIT  │
                   └──────────┘

Phase 1: Coordinator asks all participants "Can you commit?"
Phase 2: If ALL say yes → COMMIT. If ANY say no → ABORT.
```

**Why 2PC is avoided in microservices:**
1. **Blocking**: If the coordinator crashes after Phase 1, participants are stuck holding locks, waiting for a decision. No participant can independently decide.
2. **Latency**: Network round trips to every participant before any can commit. Tail latency of the slowest participant.
3. **Availability**: ALL participants must be available. One down participant blocks the entire transaction.
4. **Coupling**: All services must support the same 2PC protocol. Breaks service independence.

### The Saga Pattern: Distributed Transactions Without 2PC

Sagas decompose a distributed transaction into a sequence of local transactions, each with a compensating action if a later step fails.

```
Saga: Place Order

Step 1: Create Order → Compensate: Cancel Order
  │
  v
Step 2: Reserve Inventory → Compensate: Release Inventory
  │
  v
Step 3: Charge Payment → Compensate: Refund Payment
  │
  v
Step 4: Ship Order → Compensate: Cancel Shipment

If Step 3 (Payment) fails:
  Run compensations in REVERSE:
  → Release Inventory (Step 2 compensation)
  → Cancel Order (Step 1 compensation)

Two orchestration styles:

Choreography (event-driven):
  Order Service → "OrderCreated" event
  → Inventory Service listens, reserves, emits "InventoryReserved"
  → Payment Service listens, charges, emits "PaymentCharged"
  Each service reacts independently.

Orchestration (coordinator):
  Saga Orchestrator calls each service in sequence.
  If a step fails, calls compensation services in reverse.
  Orchestrator maintains saga state.
```

**Saga trade-offs:**
- No atomicity guarantee across the full saga — intermediate states are visible
- Compensations must be idempotent (might be called multiple times)
- Handling failures during compensation is complex
- But: no distributed locks, no 2PC blocking, services remain independent

### Optimistic vs Pessimistic Concurrency

```
Pessimistic (locking):
  "Assume conflicts are common. Lock before you read/write."

  T1: SELECT * FROM accounts WHERE id=1 FOR UPDATE;  ← acquires lock
  T2: SELECT * FROM accounts WHERE id=1 FOR UPDATE;  ← BLOCKS (waits)
  T1: UPDATE ... ; COMMIT;
  T2: → now proceeds (lock released)

  Good for: High contention (many writers on same rows)
  Bad for: Long-running transactions (locks held the whole time)

Optimistic (validate-before-commit):
  "Assume conflicts are rare. Check at commit time."

  T1: BEGIN; READ(x)=100; ... WRITE(x)=110;
  T2: BEGIN; READ(x)=100; ... WRITE(x)=120;
  T1: COMMIT; → succeeds (first writer wins)
  T2: COMMIT; → ABORTS! (x was modified since T2 read it)
  T2: RETRY with fresh data

  Good for: Low contention, read-heavy workloads
  Bad for: High contention (many aborts → wasted work)
```

**Application-level optimistic concurrency** is common in web applications:
```sql
-- Read current version:
SELECT balance, version FROM accounts WHERE id = 1;
-- → balance=1000, version=5

-- Application logic...

-- Write with version check:
UPDATE accounts SET balance = 900, version = 6
WHERE id = 1 AND version = 5;

-- If 0 rows affected → someone else updated! Retry.
```

## Production Reality

### Isolation Levels: What Databases Actually Do

The SQL standard's isolation levels are ambiguous. Real databases implement them differently:

| Database | Default | "Repeatable Read" Actually Is | "Serializable" Actually Is |
|----------|---------|------------------------------|---------------------------|
| **PostgreSQL** | Read Committed | Snapshot Isolation (allows write skew) | SSI (optimistic, may abort) |
| **MySQL InnoDB** | Repeatable Read | Snapshot + gap locks (closer to serializable) | 2PL (pessimistic, may deadlock) |
| **Oracle** | Read Committed | Not supported (use Serializable instead) | Snapshot Isolation (!!) |
| **SQL Server** | Read Committed | 2PL (blocking, not snapshot-based) | 2PL (blocking) |
| **CockroachDB** | Serializable | N/A (only offers serializable) | SSI (like PostgreSQL) |

**Critical insight**: Oracle's "Serializable" is actually Snapshot Isolation — it allows write skew! This has caused real bugs in banking and financial systems that assumed Oracle's "Serializable" meant true serializability.

**Why most applications use Read Committed or Repeatable Read**: Serializable isolation requires either locking (2PL — deadlocks, reduced throughput) or optimistic conflict detection (SSI — transaction aborts that require application retry logic). For the vast majority of CRUD workloads, the anomalies prevented by Serializable (write skew, phantom reads) either don't apply or are handled by application logic (e.g., `SELECT FOR UPDATE` on specific rows). Read Committed is "good enough" for most web applications: each statement sees a consistent view, performance overhead is minimal, and no retry logic is needed. Repeatable Read (snapshot isolation) adds consistency within a transaction — useful when a transaction performs multiple reads that must be consistent with each other — at the cost of slightly more memory for snapshots. The practical guideline: start with Read Committed, upgrade specific transactions to Repeatable Read or Serializable only when you identify a concrete anomaly risk.

**CockroachDB's approach**: Only offer Serializable isolation. No weaker levels, no ambiguity. All transactions are serializable, implemented via SSI. The philosophy: correctness by default, optimize performance within that constraint.

### PostgreSQL VACUUM: The Operational Reality

PostgreSQL's heap-based MVCC means dead row versions accumulate and must be cleaned up by VACUUM:

```
VACUUM Process:

1. Scan heap pages for dead tuples (xmax committed, no active
   transaction needs them)
2. Remove dead tuples from heap pages
3. Remove corresponding dead index entries (for ALL indexes)
4. Update the visibility map and free space map
5. Optionally: VACUUM FULL rewrites entire table (locks table!)

Autovacuum runs automatically based on:
  trigger = autovacuum_vacuum_threshold +
            autovacuum_vacuum_scale_factor × table_row_count

  Defaults: threshold=50, scale_factor=0.2
  For 100M rows: triggers after 20M dead tuples (20%!)
  This is WAY too late for large tables.

Production tuning:
  autovacuum_vacuum_scale_factor = 0.01  (1% instead of 20%)
  autovacuum_vacuum_cost_delay = 2ms     (less sleeping)
  autovacuum_vacuum_cost_limit = 1000    (more aggressive)
```

**Transaction ID wraparound**: PostgreSQL uses 32-bit transaction IDs (4 billion). After ~2 billion transactions without VACUUM, the database must freeze old transaction IDs. If it can't, it shuts down to prevent data corruption. This is the infamous "transaction ID wraparound" emergency — autovacuum prevents it, but misconfigured autovacuum on large tables has caused outages at many companies.

### OpenAI: Lazy Writes and Controlled Backfills

OpenAI smooths write spikes using a pattern called **lazy writes**:

```
Standard write pattern:
  User action → immediate database write → response

  Problem: Write spikes during peak hours flood the WAL,
  increase replication lag, and stress autovacuum.

Lazy write pattern:
  User action → write to fast queue (Redis/Kafka) → response
                    │
                    v (asynchronous, off-peak)
              Batch writer → database write

  Non-critical updates (analytics, preferences, activity logs)
  are batched and written during off-peak periods.
```

**Controlled backfills**: When OpenAI needs to add data to existing rows (e.g., adding a new column and populating it), they throttle the backfill to prevent:
- WAL volume spikes (each update generates WAL records)
- MVCC write amplification (each update creates a new row version)
- Replication lag (replicas must process the extra WAL)
- Autovacuum pressure (dead tuples from the old row versions)

A controlled backfill might process 10,000 rows per batch, sleep for 100ms between batches, and run only during low-traffic hours. This is a practical MVCC optimization pattern that every staff engineer should know.

> *Source: OpenAI Engineering Blog, January 2026*

### Real-World Transaction Patterns

**Payment processing (Stripe-style)**:
```sql
-- Idempotency key prevents double charges:
BEGIN;
  -- Check idempotency (SELECT FOR UPDATE to lock the row):
  SELECT * FROM idempotency_keys
    WHERE key = 'pay_abc123' FOR UPDATE;

  -- If key exists and completed → return cached result
  -- If key exists and in-progress → wait/error
  -- If key doesn't exist → proceed:

  INSERT INTO idempotency_keys (key, status) VALUES ('pay_abc123', 'processing');
  UPDATE accounts SET balance = balance - 100 WHERE id = 1;
  INSERT INTO transactions (amount, status) VALUES (100, 'completed');
  UPDATE idempotency_keys SET status = 'completed' WHERE key = 'pay_abc123';
COMMIT;

-- If crash between steps → transaction rolls back → retry is safe
-- If duplicate request → idempotency key catches it
```

**Inventory reservation (preventing oversell)**:
```sql
-- Optimistic approach (retry on conflict):
BEGIN;
  SELECT quantity, version FROM inventory WHERE product_id = 42;
  -- → quantity=5, version=10

  -- Application checks: is quantity >= requested?
  -- If yes:

  UPDATE inventory
    SET quantity = quantity - 1, version = version + 1
    WHERE product_id = 42 AND version = 10;
  -- If 0 rows updated → version changed → retry
  -- If 1 row updated → success

COMMIT;
```

## Complexity / Performance Summary

| Isolation Level | Anomalies Prevented | Anomalies Allowed | Performance Cost |
|----------------|--------------------|--------------------|-----------------|
| Read Uncommitted | None | All | Lowest |
| Read Committed | Dirty reads | Non-repeatable, phantom, write skew | Low |
| Repeatable Read (PostgreSQL) | Dirty, non-repeatable, phantom | Write skew | Medium |
| Repeatable Read (MySQL) | Dirty, non-repeatable, most phantoms | Some write skew | Medium |
| Serializable (SSI) | All | None (but may abort unnecessarily) | Medium-High |
| Serializable (2PL) | All | None (but may deadlock) | High |

| Concurrency Control | Throughput | Latency | Failure Mode | Best For |
|---------------------|-----------|---------|-------------|---------|
| 2PL (locking) | Lower under contention | Higher (blocking) | Deadlocks | Short transactions, high contention |
| MVCC (snapshot) | Higher (readers don't block) | Lower (no blocking) | Stale reads possible | Read-heavy, long transactions |
| SSI (optimistic) | Highest when contention is low | Lowest | Abort storms under contention | Read-heavy with correctness needs |
| OCC (app-level) | Highest | Lowest | Retry storms under contention | Web apps, known low contention |

## Connections to Other Modules

- **[[../01_storage_engines/storage_engines|01. Storage Engines]]**: MVCC creates row versions in the storage layer. PostgreSQL's heap-based MVCC causes table and index bloat. InnoDB's undo-log-based MVCC keeps the clustered index clean but grows the undo log.
- **[[../02_indexing/indexing|02. Indexing]]**: Every UPDATE in PostgreSQL creates dead index entries in all indexes on the table. Index bloat is a direct consequence of MVCC. HOT updates avoid index bloat when no indexed column changes.
- **[[../04_recovery/recovery|04. Recovery]]**: WAL records every transaction's modifications for crash recovery. COMMIT writes a commit record to WAL and fsyncs. ABORT uses undo information to roll back.
- **[[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Module 01 — Concurrency]]**: MVCC is an evolution of the readers-writers problem. Traditional RW locks block readers during writes; MVCC eliminates this blocking by keeping old versions for readers. The trade-off is storage overhead (dead versions) vs throughput.
- **[[../../part_1_foundations/04_distributed_systems/distributed_systems|Module 04 — Distributed Systems]]**: Distributed transactions (2PC, Saga), consensus protocols for serializable distributed isolation (CockroachDB, Spanner). Cross-shard transactions require distributed commit protocols.
- **[[../../part_4_design_practice/08_high_level_design/17_payment_processing.md|Exercise 17 — Payment Processing]]**: Idempotency, exactly-once payment guarantees, and transaction isolation for financial correctness.
- **[[../../part_4_design_practice/08_high_level_design/10_distributed_task_queue.md|Exercise 10 — Distributed Task Queue]]**: At-least-once vs exactly-once execution requires understanding transaction boundaries.
- **[[../../part_4_design_practice/09_deep_dive_exercises/02_why_did_they_choose/discord_db_migrations.md|Deep-Dive: Discord Migrations]]**: Cassandra and ScyllaDB use eventual consistency — no ACID transactions. Understanding why Discord accepted this trade-off requires deep transaction knowledge.

## Deep-Dive Questions

### 1. "Explain the difference between PostgreSQL's 'Repeatable Read' and true 'Serializable' isolation. Give a concrete example of an anomaly that Repeatable Read allows but Serializable prevents."

**A strong answer touches on:**
- PostgreSQL's "Repeatable Read" is actually Snapshot Isolation (SI). It prevents dirty reads, non-repeatable reads, and phantom reads — but allows write skew.
- The write skew example: two doctors going off-call simultaneously (each reads count=2, each decides it's safe, both go off-call → constraint violated). SI allows this because the transactions read overlapping data but write to different rows.
- PostgreSQL's "Serializable" uses SSI (Serializable Snapshot Isolation), which detects rw-conflicts between concurrent transactions and aborts one if a dangerous pattern is found.
- SSI is *optimistic* — it doesn't block; it runs transactions normally and checks for conflicts at commit. This means applications must handle retries for aborted transactions.
- Compare to MySQL: MySQL's "Serializable" uses 2PL, which blocks instead of aborting. Different failure mode but same correctness guarantee.

### 2. "Two-phase commit (2PC) is the textbook way to do distributed transactions. Why do most modern distributed systems avoid it? What do they use instead?"

**A strong answer touches on:**
- 2PC problems: coordinator crash blocks participants (locks held indefinitely), latency proportional to slowest participant, ALL participants must be available (one down = entire transaction fails), tight coupling between services.
- Alternatives: (1) Saga pattern — decompose into local transactions with compensating actions. Used by most microservice architectures. (2) Outbox pattern — write event to database in same transaction as business logic, then asynchronously publish. (3) CockroachDB/Spanner approach — use Raft consensus per range/partition, then coordinate across ranges. Avoids classic 2PC problems by using consensus.
- The philosophical shift: Rather than guaranteeing atomicity across services, design services to be *eventually consistent* with compensation. Accept that intermediate states are visible and design around it.
- Where 2PC is still used: Within a single database (internal 2PC for multi-partition operations in CockroachDB), between a database and a message broker (Kafka transactions + database in 2PC-like pattern).

### 3. "MVCC allows readers and writers to proceed without blocking each other. What's the cost? How does PostgreSQL's VACUUM work and why is it a source of operational pain?"

**A strong answer touches on:**
- Cost of MVCC: Dead row versions consume space (table bloat), dead index entries consume space (index bloat), and cleaning up requires VACUUM — a background process that competes with application workload for I/O.
- VACUUM process: scan heap for dead tuples, remove them, update indexes, update visibility map and free space map. VACUUM FULL rewrites the entire table (exclusive lock — downtime).
- Operational pain: (1) Default autovacuum settings are too conservative for large tables. (2) Long-running transactions prevent VACUUM from cleaning up rows (they might still be visible to the old transaction). (3) Transaction ID wraparound requires VACUUM to "freeze" old XIDs — if it can't keep up, the database shuts down. (4) VACUUM on large tables can take hours and compete with application I/O.
- Connect to OpenAI: Their MVCC write amplification (every UPDATE creates a full new row version) requires aggressive autovacuum tuning and lazy write patterns to smooth out VACUUM pressure.

### 4. "You're designing a payment system. Your architect says 'use Serializable isolation for correctness.' Your SRE says 'that will kill throughput.' How do you resolve this?"

**A strong answer touches on:**
- Serializable everywhere is overkill. Most operations don't need it. Apply isolation levels surgically: serializable for balance checks and transfers (critical), read committed for reporting and analytics (non-critical).
- Application-level idempotency (idempotency keys) provides stronger guarantees than database isolation for payment correctness. The real risk isn't isolation level — it's double-charging due to retries.
- SELECT FOR UPDATE (pessimistic locking) on the specific rows involved in a payment provides serializable-like guarantees for those rows without full serializable overhead on all transactions.
- SSI (PostgreSQL serializable) has lower overhead than 2PL (MySQL serializable) — it's optimistic, so it doesn't block. But applications must handle retries.
- The real answer: defense in depth. Isolation level provides one layer. Idempotency keys provide another. Reconciliation jobs provide a third. No single mechanism is sufficient.

### 5. "Compare how PostgreSQL and MySQL/InnoDB implement MVCC. What are the operational implications of each approach for a table with billions of rows and heavy UPDATE workload?"

**A strong answer touches on:**
- PostgreSQL (heap-based MVCC): Old versions in the heap → table bloat, index bloat, VACUUM required. For a billion-row table with heavy UPDATEs, VACUUM may never catch up. Table size could be 3-5x the actual live data. Autovacuum tuning is critical. Transaction ID wraparound is a real risk.
- InnoDB (undo-log MVCC): Only latest version in clustered index → table stays compact. Old versions in undo log, automatically purged. BUT: long-running transactions prevent undo log purging → "history list length" grows, reads get slower (must traverse version chain). No VACUUM needed, but undo log management is its own challenge.
- Operational trade-offs: PostgreSQL requires VACUUM expertise and monitoring (dead tuples, bloat ratio, transaction age). InnoDB requires monitoring history list length and preventing long-running transactions.
- For a billion-row table with heavy UPDATEs: InnoDB is operationally simpler because the table stays compact. PostgreSQL requires aggressive VACUUM configuration and possibly partitioning to keep VACUUM manageable.

### 6. "When would you choose a Saga pattern over a distributed transaction? Design a Saga for an e-commerce order flow and explain what happens when the payment step fails."

**A strong answer touches on:**
- Choose Saga when: (1) services are owned by different teams, (2) operations are long-running (minutes, not milliseconds), (3) some intermediate visibility is acceptable, (4) services need independent availability.
- Choose distributed transaction when: (1) operations must be truly atomic (financial regulations), (2) all participants are in the same trust domain, (3) operations are fast (sub-second).
- E-commerce Saga: CreateOrder → ReserveInventory → ChargePayment → ShipOrder. If ChargePayment fails: compensate by ReleaseInventory, then CancelOrder.
- Key design decisions: compensation must be idempotent (might run multiple times due to failures). Each step should be independently committable. Orchestrator vs choreography choice affects debugging and complexity.
- Edge case: what if compensation fails? Dead letter queue for manual intervention. This is why Sagas are "simple to understand, hard to implement correctly."

## Recommended Reading

### Blog Posts and Articles
- **"Scaling ChatGPT's PostgreSQL to 800M Users"** — OpenAI Engineering Blog (January 2026). MVCC tuning, lazy writes, controlled backfills.
- **"How CockroachDB Does Distributed Transactions"** — Cockroach Labs blog. SSI in a distributed database.
- **"Sagas" original paper** — Hector Garcia-Molina, Kenneth Salem (1987). The foundation for modern Saga patterns.

### Textbook References

| Topic | DDIA | Database Internals | Other |
|-------|------|-------------------|-------|
| ACID and transactions | Ch. 7: Transactions | Ch. 5: Transaction Processing | CMU 15-445 Lectures 15-18 |
| Isolation levels | Ch. 7 (Weak isolation) | — | Berenson et al. "A Critique of ANSI SQL Isolation Levels" |
| MVCC | Ch. 7 (Snapshot isolation) | Ch. 5 (MVCC section) | PostgreSQL docs: MVCC |
| SSI | Ch. 7 (Serializable SI) | — | Cahill et al. "Serializable Isolation for Snapshot Databases" |
| Distributed transactions | Ch. 9 (2PC, consensus) | Part II | — |
| Saga pattern | — | — | Garcia-Molina & Salem "Sagas" (1987) |

## Exercises

### 1. MVCC Simulator (`exercises/mvcc_sim.py`)

Build a simplified MVCC system. Each row has a version chain — a list of versions tagged with the transaction ID that created them. Implement snapshot isolation: a transaction sees only versions committed before its start time. Then demonstrate a write skew anomaly that snapshot isolation allows but serializable would prevent.

**System design connection**: This is exactly how PostgreSQL and CockroachDB provide concurrent access. Understanding MVCC at the implementation level helps you reason about transaction costs, bloat, and isolation level trade-offs when designing systems that need concurrent database access — which is virtually every system.
