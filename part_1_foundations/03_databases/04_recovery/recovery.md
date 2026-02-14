# Recovery

## What Is It?

Database recovery is the mechanism that ensures committed data survives crashes and uncommitted data is rolled back — it delivers the D and A in ACID. The core technique is **write-ahead logging (WAL)**: before any modification reaches the actual data pages on disk, a description of that change is appended to a sequential, durable log. When a crash happens, the database replays the log to reconstruct the exact state it was in before the crash.

WAL isn't just a database concept — it's a universal pattern. File systems use journaling (ext4's journal is a WAL). Kafka's commit log is a distributed WAL. etcd's Raft log is a WAL for consensus. Redis AOF is a WAL for an in-memory store. Understanding WAL at the implementation level means understanding the durability foundation of virtually every production system you'll work with.

## How It Works

### The Recovery Problem

```
The challenge:

  Application                   Database Memory              Disk
  ┌──────────┐                 ┌──────────────┐          ┌──────────┐
  │ INSERT   │───────────────> │ Buffer Pool  │          │ Data     │
  │ UPDATE   │                 │ (modified    │ ·····>   │ Pages    │
  │ COMMIT   │                 │  pages)      │ async    │ (may be  │
  └──────────┘                 └──────────────┘ flush    │  stale)  │
                                                         └──────────┘

  ⚡ CRASH ⚡

  Buffer pool contents are LOST.
  Disk may have STALE data (unflushed pages).
  Some transactions committed but their pages weren't flushed.
  Some transactions were in-progress and partially flushed.

  Recovery must:
  1. REDO committed transactions whose pages weren't flushed
  2. UNDO uncommitted transactions whose pages WERE flushed
  3. Do this correctly even if we crash during recovery
```

### Write-Ahead Logging (WAL)

**The WAL Protocol**: Before any modified data page is written to disk, the log record describing that modification must be flushed to the WAL on disk first.

```
WAL Write Path:

  Application: UPDATE accounts SET balance = 900 WHERE id = 1;

  Step 1: Write to WAL (sequential append, fsynced)
  ┌────────────────────────────────────────────────┐
  │ WAL Record:                                     │
  │ [LSN=1001 | TxID=42 | UPDATE | page=7 |        │
  │  offset=128 | before=1000 | after=900]          │
  └────────────────────────────────────────────────┘
                    │
                    v fsync (WAL is durable)

  Step 2: Modify page in buffer pool (memory, NOT on disk yet)
  ┌────────────────────────────────────────────────┐
  │ Buffer Pool Page 7:                             │
  │ [... | id=1, balance=900 | ...]                 │
  │ pageLSN = 1001 (latest WAL record applied)      │
  │ DIRTY = true                                    │
  └────────────────────────────────────────────────┘

  Step 3: Eventually, background writer flushes dirty page to disk
  (Could be milliseconds or minutes later)

  Key invariant: WAL record is ALWAYS on disk before the
  corresponding data page modification reaches disk.
```

### Log Record Structure

```
WAL Log Record:
┌──────┬───────┬────────┬────────┬────────┬──────────┬──────────┐
│ LSN  │ TxID  │ Type   │ PageID │ Offset │ Before   │ After    │
│      │       │        │        │        │ Image    │ Image    │
├──────┼───────┼────────┼────────┼────────┼──────────┼──────────┤
│ 1001 │ 42    │ UPDATE │ 7      │ 128    │ bal=1000 │ bal=900  │
│ 1002 │ 42    │ UPDATE │ 12     │ 64     │ bal=500  │ bal=600  │
│ 1003 │ 42    │ COMMIT │ -      │ -      │ -        │ -        │
│ 1004 │ 43    │ UPDATE │ 7      │ 256    │ name=old │ name=new │
│ 1005 │ 43    │ ABORT  │ -      │ -      │ -        │ -        │
└──────┴───────┴────────┴────────┴────────┴──────────┴──────────┘

LSN: Log Sequence Number — monotonically increasing, unique
TxID: Which transaction generated this record
Type: UPDATE, INSERT, DELETE, COMMIT, ABORT, CHECKPOINT, CLR
Before Image: Old value (needed for UNDO)
After Image: New value (needed for REDO)
```

### Force vs No-Force, Steal vs No-Steal

These two policies determine when dirty pages are flushed to disk and how complex recovery needs to be:

```
                     Force                      No-Force
                  ┌──────────────────┐      ┌──────────────────┐
                  │ Flush ALL dirty  │      │ Dirty pages      │
                  │ pages at COMMIT  │      │ flushed lazily   │
                  │                  │      │ (background)     │
                  │ ✅ Simple: if    │      │ ✅ Fast commits  │
                  │   committed,     │      │ ❌ Need REDO log │
                  │   it's on disk   │      │   (committed but │
                  │ ❌ Slow commits  │      │   unflushed data)│
                  └──────────────────┘      └──────────────────┘

                     No-Steal                    Steal
                  ┌──────────────────┐      ┌──────────────────┐
                  │ Never flush      │      │ CAN flush        │
                  │ uncommitted      │      │ uncommitted      │
                  │ pages to disk    │      │ pages to disk    │
                  │                  │      │                  │
                  │ ✅ No UNDO needed│      │ ✅ Buffer pool   │
                  │ ❌ Buffer pool   │      │   flexibility    │
                  │   must hold ALL  │      │ ❌ Need UNDO log │
                  │   dirty pages    │      │   (uncommitted   │
                  │   until commit   │      │   data on disk)  │
                  └──────────────────┘      └──────────────────┘

Most databases use: No-Force + Steal
  → Need both REDO log and UNDO log
  → Most complex recovery, but best runtime performance
  → This is what ARIES implements
```

### Checkpointing

Without checkpoints, recovery must replay the entire WAL from the beginning of time. Checkpoints bound the recovery window.

```
Simple Checkpoint (blocking):
  1. Stop accepting new transactions
  2. Flush ALL dirty pages to disk
  3. Write CHECKPOINT record to WAL
  4. Resume transactions

  Recovery starts from last CHECKPOINT.
  ❌ Requires stopping the world — unacceptable in production.

──────────────────────────────────────────────────

Fuzzy Checkpoint (non-blocking, used in practice):

  WAL timeline:
  ──────────────────────────────────────────────────────>
  ... | BEGIN_CKPT | ... normal ops ... | END_CKPT | ...
                   |                    |
                   | Record:            |
                   | - Active txns      |
                   | - Dirty pages      |
                   | (at this instant)  |

  1. Write BEGIN_CHECKPOINT to WAL
  2. Record snapshot of:
     - Active Transaction Table (ATT): all running transactions
     - Dirty Page Table (DPT): all dirty pages + their oldest LSN
  3. Continue normal operations (no blocking!)
  4. Write END_CHECKPOINT with the ATT and DPT

  Recovery: Start analysis from BEGIN_CHECKPOINT, but must
  still process log records between BEGIN and END checkpoint.
```

### The ARIES Recovery Algorithm

ARIES (Algorithms for Recovery and Isolation Exploiting Semantics) is the standard recovery algorithm used by PostgreSQL, MySQL, SQL Server, and DB2. It has three phases:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Phase 1: ANALYSIS"
        A1[Scan log from<br/>last checkpoint]
        A2[Rebuild Active<br/>Transaction Table]
        A3[Rebuild Dirty<br/>Page Table]
    end

    subgraph "Phase 2: REDO"
        R1[Scan forward<br/>from oldest dirty<br/>page LSN]
        R2[Redo ALL updates<br/>even for aborted txns]
        R3[Restore crash-time<br/>state exactly]
    end

    subgraph "Phase 3: UNDO"
        U1[Scan backward]
        U2[Undo uncommitted<br/>transactions]
        U3[Write CLR for<br/>each undo]
    end

    A1 --> A2 --> A3
    R1 --> R2 --> R3
    U1 --> U2 --> U3

    A3 --> R1
    R3 --> U1
```

```
ARIES Three-Phase Recovery:

════════════════════════════════════════════════════════
PHASE 1: ANALYSIS (What happened?)
════════════════════════════════════════════════════════

  Start at last checkpoint's BEGIN_CHECKPOINT record.
  Scan forward through the entire remaining log.

  For each log record:
    - If BEGIN(T):  Add T to Active Transaction Table
    - If COMMIT(T): Remove T from ATT, mark as committed
    - If UPDATE:    Add page to Dirty Page Table (if not already)
                    Track oldest LSN that dirtied each page

  Output:
    - ATT: Transactions that were active at crash (need UNDO)
    - DPT: Pages that were dirty at crash (need REDO)
    - RedoLSN: Oldest LSN in DPT (where REDO starts)

════════════════════════════════════════════════════════
PHASE 2: REDO (Repeat history)
════════════════════════════════════════════════════════

  Start at RedoLSN. Scan forward.
  For each UPDATE record with LSN = X and PageID = P:

    if P not in DPT:
      skip (page wasn't dirty, change was already on disk)

    if X < DPT[P].recoveryLSN:
      skip (change was made before the page became dirty)

    Read page P from disk.
    if page.pageLSN >= X:
      skip (page already has this change — it was flushed)
    else:
      APPLY the change (redo the update)
      Set page.pageLSN = X

  After REDO: database is in EXACTLY the same state as at crash.
  Including: uncommitted modifications are present.

════════════════════════════════════════════════════════
PHASE 3: UNDO (Clean up uncommitted)
════════════════════════════════════════════════════════

  For each transaction in ATT (active at crash):
    Scan backward through its log records.
    For each UPDATE by this transaction:
      Apply the BEFORE image (reverse the change)
      Write a CLR (Compensation Log Record) to the WAL

  CLR records ensure idempotent recovery:
  If crash during UNDO → re-recovery sees CLRs → skips already-undone ops.
```

### Compensation Log Records (CLR)

CLRs are the key to crash-safe recovery. They record undo operations and contain a pointer to the *next* record to undo, so recovery can skip already-undone work:

```
Original log:
  LSN 100: T1 UPDATE page 5, old=10, new=20
  LSN 101: T1 UPDATE page 8, old=30, new=40
  ⚡ CRASH ⚡

First recovery:
  UNDO T1:
    Undo LSN 101: set page 8 back to 30, write CLR (LSN 200, undoNextLSN=100)
    ⚡ CRASH DURING RECOVERY ⚡

Second recovery:
  REDO phase: replay CLR at LSN 200 (page 8 → 30)
  UNDO phase: CLR at 200 says undoNextLSN=100
    → Undo LSN 100: set page 5 back to 10, write CLR (LSN 201, undoNextLSN=0)
    → undoNextLSN=0 means we're done undoing T1

Even with repeated crashes, ARIES converges to the correct state.
```

### fsync and the Durability Stack

The path from `write()` to actual persistent storage has multiple layers, each with its own buffer:

```
Durability Stack:

  Application
  ┌─────────────────┐
  │ write(fd, data) │  → data enters OS page cache
  └────────┬────────┘
           │
           v
  OS Page Cache (RAM)
  ┌─────────────────┐
  │ Cached pages    │  → NOT durable! Lost on power failure.
  │ (dirty pages)   │
  └────────┬────────┘
           │ fsync(fd) or fdatasync(fd)
           v
  Disk Controller Cache (battery-backed on enterprise SSDs)
  ┌─────────────────┐
  │ Write-back      │  → May be durable (if battery-backed)
  │ cache           │  → NOT durable on consumer SSDs!
  └────────┬────────┘
           │ FUA (Force Unit Access) or cache flush
           v
  Physical Media (NAND flash / magnetic platters)
  ┌─────────────────┐
  │ Actually durable │  → Survives power failure
  └─────────────────┘
```

**fsync() vs fdatasync() vs O_SYNC vs O_DIRECT:**

| Call | What It Does | When to Use |
|------|-------------|-------------|
| `write()` | Copies to OS page cache only | Never sufficient alone for durability |
| `fsync()` | Flushes file data + metadata to disk | WAL writes (need metadata updated) |
| `fdatasync()` | Flushes file data only (not metadata) | Data files (slightly faster than fsync) |
| `O_SYNC` | Every write() is synchronous | Equivalent to write()+fsync() per call |
| `O_DIRECT` | Bypass OS page cache entirely | Database engines that manage their own cache |

**The PostgreSQL fsync() bug (2018)**: PostgreSQL checked the return value of `fsync()` but if it returned an error, PostgreSQL would retry `fsync()` on the same file descriptor. On Linux, a failed `fsync()` marks the page cache pages as clean — the retry would succeed *without actually flushing the data*. This meant PostgreSQL could report committed data as durable when it wasn't. The fix required changes to both PostgreSQL (retry with `O_DIRECT` read + rewrite) and the Linux kernel.

### fsync Batching: Performance vs Durability

```
fsync per write (maximum durability):
  INSERT → WAL append → fsync()     ← ~100-200 us per fsync on SSD
  INSERT → WAL append → fsync()     ← limits to ~5,000-10,000 TPS
  INSERT → WAL append → fsync()

fsync per batch (grouped commit):
  INSERT → WAL append ─┐
  INSERT → WAL append  ├─→ fsync()  ← one fsync for 50 writes
  INSERT → WAL append  │             ← ~5ms batch window
  ...                  │
  INSERT → WAL append ─┘

  50x higher throughput! (250K-500K TPS)
  Trade-off: up to 5ms of committed-but-not-yet-fsynced data
  could be lost in a crash (this batch of transactions lost).

PostgreSQL: commit_delay (group commit) defaults to 0 (no batching).
  Production tuning: commit_delay = 5ms for high-throughput workloads.
  This is acceptable because WAL replication provides a durable copy
  on the standby even if the primary loses the last 5ms.
```

## Production Reality

### WAL as a Replication Mechanism

PostgreSQL's WAL isn't just for crash recovery — it's the foundation of replication:

```
WAL-based Streaming Replication:

  Primary                         Standby
  ┌─────────────┐                ┌─────────────┐
  │ WAL writer  │ ──WAL stream──>│ WAL receiver │
  │ (append)    │   (TCP)        │ (apply)      │
  └──────┬──────┘                └──────┬───────┘
         │                              │
  ┌──────v──────┐                ┌──────v───────┐
  │ Data pages  │                │ Data pages   │
  │ (primary)   │                │ (replica)    │
  └─────────────┘                └──────────────┘

  Synchronous replication:
    Primary waits for standby to confirm WAL receipt before
    acknowledging COMMIT to the client.
    → Zero data loss, but higher commit latency.

  Asynchronous replication:
    Primary acknowledges COMMIT immediately after local WAL fsync.
    Standby applies WAL asynchronously.
    → Lower latency, but up to seconds of data loss on failover.
```

**WAL is conceptually the same as Kafka**: Both are append-only, durable, ordered logs. Kafka's commit log is a distributed WAL across partitions and replicas. PostgreSQL's WAL is a single-node log that can be streamed to replicas. The difference is scope: Kafka's log is the *primary data store* (messages are the data), while PostgreSQL's WAL is a *recovery mechanism* (the heap is the primary data store).

### Change Data Capture (CDC) via WAL

WAL enables CDC — streaming database changes to other systems in real-time:

```
CDC via Logical Replication:

  PostgreSQL WAL
  ┌────────────────────────┐
  │ INSERT user(id=1, ...) │
  │ UPDATE user(id=1, ...) │──→ Logical Decoding ──→ Debezium ──→ Kafka
  │ DELETE user(id=1)      │    (WAL → change events)
  └────────────────────────┘
                                                         │
                                           ┌─────────────┼──────────────┐
                                           v             v              v
                                    Elasticsearch   Data Warehouse   Cache
                                    (search index)  (analytics)     (invalidation)
```

**Debezium**: Reads the PostgreSQL WAL (logical replication slot), converts changes to events, publishes to Kafka. This enables event-driven architectures without modifying the application code — the database's own WAL becomes the event source.

### Recovery in Distributed Databases

Distributed databases extend WAL with consensus protocols:

```
CockroachDB Recovery:

  Each range (partition) has its own Raft log.
  Raft log ≈ distributed WAL.

  Range 1:  Node A (leader) → Raft log → Nodes B, C (followers)
  Range 2:  Node B (leader) → Raft log → Nodes A, C (followers)

  Recovery after node crash:
  1. Surviving nodes elect new leader for affected ranges
  2. New leader has all committed Raft log entries
  3. Recovered node catches up by replaying Raft log
  4. No separate WAL replay needed — Raft provides durability

  Key insight: Raft consensus makes WAL distributed and fault-tolerant.
  A single-node WAL is a single point of failure; Raft log is not.
```

### Real-World Recovery Scenarios

**Scenario 1: PostgreSQL crash after COMMIT, before dirty page flush**
```
Before crash:
  WAL: [..., UPDATE(page 7, balance 1000→900), COMMIT(T42)]  ← fsynced ✅
  Disk page 7: balance = 1000 (old value, not yet flushed)

Recovery:
  ANALYSIS: T42 committed. Page 7 is dirty (in DPT).
  REDO: Replay UPDATE on page 7. balance → 900. ✅
  UNDO: Nothing to undo (T42 committed).
  Result: Committed data recovered successfully.
```

**Scenario 2: PostgreSQL crash with in-progress transaction**
```
Before crash:
  WAL: [..., UPDATE(page 7, old=1000, new=900), UPDATE(page 12, old=500, new=600)]
  No COMMIT record for T43.
  Disk page 7: balance = 900 (was flushed — steal policy)
  Disk page 12: balance = 500 (was not flushed)

Recovery:
  ANALYSIS: T43 was active at crash. Pages 7, 12 in DPT.
  REDO: Replay both UPDATEs (page 7 already has change → skip,
        page 12 needs replay → balance = 600).
  UNDO: T43 not committed → undo both:
        page 7: balance → 1000, write CLR
        page 12: balance → 500, write CLR
  Result: Uncommitted transaction fully rolled back.
```

**Scenario 3: Redis AOF recovery**
```
Redis Append-Only File (AOF) — a simplified WAL:

  *3\r\n$3\r\nSET\r\n$3\r\nfoo\r\n$3\r\nbar\r\n
  *3\r\n$3\r\nSET\r\n$3\r\nbaz\r\n$4\r\nqux1\r\n

  Recovery: Replay every command in order.
  Simpler than ARIES because:
  - No UNDO needed (Redis is single-threaded, no partial commits)
  - No dirty pages (everything is in memory)
  - No checkpointing (use RDB snapshots for base + AOF for incremental)

  Trade-off: AOF can grow large. Redis uses AOF rewriting
  (background fork → compact AOF) to keep it manageable.
```

## Complexity / Performance Summary

| Operation | Cost | Notes |
|-----------|------|-------|
| WAL append + fsync | 100-200 us (SSD) | Sequential write — fastest I/O pattern |
| Group commit (batched fsync) | 1-5 ms per batch | 10-50x throughput improvement |
| Checkpoint (fuzzy) | Minutes | Background, non-blocking |
| Recovery (ARIES) | Proportional to WAL since last checkpoint | Checkpoint frequency bounds this |
| fsync per write | ~5,000-10,000 TPS | Durability guarantee per transaction |
| fsync per batch | ~100,000-500,000 TPS | Group commit, trade latest batch for throughput |
| O_DIRECT bypass | Eliminates double-caching | Used by InnoDB, not by default PostgreSQL |

| Recovery Phase | Time Complexity | What It Does |
|---------------|----------------|-------------|
| Analysis | O(WAL since checkpoint) | Scan forward, build ATT + DPT |
| Redo | O(dirty pages × relevant WAL) | Replay committed changes |
| Undo | O(uncommitted operations) | Roll back active transactions |
| Total | O(WAL since checkpoint) | Usually seconds to minutes |

## Connections to Other Modules

- **[[../01_storage_engines/storage_engines|01. Storage Engines]]**: WAL protects whatever storage engine the database uses. B-tree page splits, LSM memtable flushes, heap page modifications — all are WAL-logged for crash safety.
- **[[../03_transactions/transactions|03. Transactions]]**: WAL implements atomicity (UNDO uncommitted on crash) and durability (REDO committed after crash). COMMIT = writing a commit record to WAL + fsync.
- **[[../../part_1_foundations/01_operating_systems/04_persistence/persistence|Module 01 — Persistence]]**: fsync, write ordering, journaling — WAL is the database equivalent of filesystem journaling. ext4's journal and PostgreSQL's WAL solve the same problem (crash consistency) at different layers.
- **[[../../part_1_foundations/04_distributed_systems/02_replication/replication|Module 04 — Replication]]**: WAL-based replication (PostgreSQL streaming replication) ships WAL records to standbys. The replication lag = time for standby to apply the WAL stream.
- **[[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Module 04 — Consensus]]**: Raft's log is a distributed WAL. Understanding single-node WAL recovery helps you understand why Raft's log replication guarantees correctness.
- **[[../../part_3_building_blocks/07_building_blocks/03_message_queues.md|Building Blocks — Message Queues]]**: Kafka's commit log is a distributed WAL. Kafka's durability guarantees (acks=all, min.insync.replicas) are analogous to synchronous replication in PostgreSQL.
- **[[../../part_4_design_practice/09_deep_dive_exercises/01_what_happens_when/kafka_produce.md|Deep-Dive: Kafka Produce]]**: Tracing a Kafka produce from client to durable storage reveals the same WAL + fsync + replication pattern.

## Deep-Dive Questions

### 1. "Explain the difference between a write() system call returning and the data being durable on disk. What layers of caching exist between your application and the physical storage?"

**A strong answer touches on:**
- `write()` returns when data is in the OS page cache — NOT durable. Data can be lost on power failure.
- Layers: Application buffer → OS page cache (RAM) → disk controller cache (may be battery-backed) → physical media (NAND/platters).
- `fsync()` forces data from OS page cache to disk controller. Whether the controller actually writes to physical media depends on the hardware. Enterprise SSDs typically have capacitor-backed caches (write is durable). Consumer SSDs may not.
- `O_DIRECT` bypasses the OS page cache entirely but doesn't guarantee durability — you still need fsync.
- Connect to Module 01 (Persistence): this is the same I/O path covered there, applied to database durability.

### 2. "PostgreSQL calls fsync() after writing to the WAL. What exactly does fsync() guarantee? Why was there a major PostgreSQL bug in 2018 related to fsync() error handling?"

**A strong answer touches on:**
- `fsync()` guarantees that all dirty pages for the file descriptor are flushed from OS page cache to the storage device. It returns when the device acknowledges the write.
- The 2018 bug: When `fsync()` returned an error (e.g., I/O error to disk), PostgreSQL would retry `fsync()`. But on Linux, a failed `fsync()` marks the dirty pages as *clean* in the page cache (data potentially lost). The retry succeeds because the pages are now "clean" — but the data may not have reached disk.
- The fundamental issue: `fsync()` error semantics are poorly specified across operating systems and filesystems. Linux's behavior (mark clean on error) was surprising to database developers.
- The fix: PostgreSQL now re-reads pages after `fsync()` failure using `O_DIRECT` and retries the write. The Linux kernel also improved error reporting.

### 3. "Explain how ARIES recovery works when the database crashes DURING recovery. Why doesn't this cause an infinite loop?"

**A strong answer touches on:**
- ARIES writes CLR (Compensation Log Record) for each undo operation during the UNDO phase. CLRs are themselves WAL records that survive crashes.
- If a crash happens during UNDO: re-recovery starts. ANALYSIS and REDO replay normally (including redoing the CLR effects). The UNDO phase sees CLRs and uses their `undoNextLSN` pointers to skip already-undone operations.
- CLRs make recovery *idempotent*: no matter how many times you crash during recovery, the correct state is eventually reached. Each undo operation is logged, so it's never re-undone.
- This is why ARIES says "repeat history" — the REDO phase replays everything, including CLRs from a previous recovery attempt.

### 4. "WAL is used for both crash recovery and replication in PostgreSQL. Kafka's commit log serves a similar purpose. Compare the two — what are the structural similarities and differences?"

**A strong answer touches on:**
- Similarities: Both are append-only, ordered, durable logs. Both provide ordering guarantees (LSN in PostgreSQL, offset in Kafka). Both can be replayed from any point. Both use fsync for durability.
- Differences: (1) PostgreSQL's WAL is a recovery mechanism — the heap is the primary data store. Kafka's log IS the primary data store. (2) PostgreSQL's WAL is single-node; Kafka's log is partitioned and replicated across brokers. (3) PostgreSQL's WAL contains physical page modifications (page 7, offset 128, old value, new value); Kafka's log contains logical messages (the application data). (4) PostgreSQL truncates WAL after checkpoint + replication; Kafka retains based on time/size policies.
- The key insight: WAL and Kafka's commit log are the same abstract concept (an ordered, durable, replayable log) applied at different scales and for different purposes.

### 5. "Why do most databases use the No-Force + Steal buffer management policy? What would change if you used Force + No-Steal instead?"

**A strong answer touches on:**
- No-Force: Don't flush dirty pages at commit time. Commits are fast (just fsync the WAL, not every dirty page). But need REDO log to recover committed data that wasn't flushed.
- Steal: Allow flushing uncommitted dirty pages. Buffer pool can evict any page, even dirty ones from uncommitted transactions. More buffer pool flexibility. But need UNDO log to roll back uncommitted changes that were flushed.
- Force + No-Steal: Flush all dirty pages at commit (slow commits), never flush uncommitted pages (buffer pool constraints). Recovery is trivial: committed data is already on disk, uncommitted data was never flushed. No UNDO or REDO needed. Used by simpler systems (e.g., early SQLite).
- Most databases choose No-Force + Steal because commit performance and buffer pool flexibility matter more than recovery simplicity. ARIES handles the resulting complexity.

### 6. "Your team is building a new key-value store. How would you design the WAL for maximum write throughput without sacrificing durability?"

**A strong answer touches on:**
- Group commit: Batch multiple transaction commits into a single fsync. Queue commits for a short window (1-5ms), flush once. 10-50x throughput improvement.
- Separate WAL disk: Put the WAL on a dedicated SSD so sequential WAL writes don't compete with random data page I/O.
- Pre-allocated WAL files: Avoid filesystem allocation overhead by pre-allocating WAL segment files.
- Async WAL flushing with replication safety: Acknowledge commit after local write (not fsync), but ensure synchronous replication to a standby. The standby has a durable copy even if the primary crashes before fsyncing.
- WAL compression: Compress WAL records before writing. Reduces I/O at the cost of CPU. Useful when WAL I/O is the bottleneck.
- Consider O_DIRECT for WAL: Bypass the OS page cache (WAL data is written once and rarely re-read, so caching wastes memory).

## Recommended Reading

### Blog Posts and Articles
- **"How PostgreSQL handles fsync failure"** — PostgreSQL wiki and LWBY discussion. The 2018 fsync bug deep dive.
- **"How the Append-Only Log Works"** — Kafka documentation. Understanding Kafka's commit log as a distributed WAL.
- **"Scaling ChatGPT's PostgreSQL to 800M Users"** — OpenAI Engineering Blog (January 2026). WAL replication at scale.

### Textbook References

| Topic | DDIA | Database Internals | Other |
|-------|------|-------------------|-------|
| WAL fundamentals | Ch. 7 (Durability) | Ch. 4-5 (WAL, recovery) | CMU 15-445 Lectures 19-21 |
| ARIES algorithm | — | Ch. 5 (ARIES section) | Mohan et al. ARIES paper |
| fsync and durability | Ch. 7 (brief) | Ch. 4 (disk guarantees) | OSTEP Ch. 42 (Crash Consistency) |
| Checkpointing | — | Ch. 5 (checkpointing) | ARIES paper Section 4 |
| Replication via WAL | Ch. 5 (Replication) | — | PostgreSQL docs: Streaming Replication |

## Exercises

### 1. WAL Recovery Simulator (`exercises/wal_recovery.py`)

Build a key-value store backed by a WAL. Every write (`put(key, value)`) appends a log record to the WAL and updates an in-memory hash table. Support transactions (`begin()`, `commit()`, `abort()`). Simulate crashes at random points by discarding the in-memory state. Recover by replaying the WAL. Measure: how many committed operations survived? What's the performance difference between fsync-per-write vs fsync-per-batch?

**System design connection**: This is exactly how PostgreSQL, MySQL, SQLite, and Kafka achieve crash safety. The WAL + replay pattern is the most important durability technique in systems engineering. Understanding it at the implementation level helps you reason about `acks=all` in Kafka, `fsync_on_commit` in PostgreSQL, and why Redis AOF has different appendfsync modes.
