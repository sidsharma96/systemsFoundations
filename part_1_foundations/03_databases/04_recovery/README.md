# Recovery

Database recovery ensures durability (D in ACID) and enables atomicity (A in ACID). Write-ahead logging (WAL) is the foundation of crash recovery in most databases.

## Learning Objectives

After completing this section, you will be able to:

1. Explain write-ahead logging and its guarantees
2. Describe the checkpoint process
3. Understand ARIES recovery algorithm concepts
4. Analyze crash recovery scenarios
5. Explain the role of fsync and write ordering

## Key Concepts

### The Recovery Problem

**Challenge**: Database is in memory (fast) and on disk (durable). Crash can happen anytime.

**Goals**:
1. Committed transactions must survive crashes (Durability)
2. Uncommitted transactions must be rolled back (Atomicity)
3. Recovery should be fast

### Write-Ahead Logging (WAL)

**Key Rule**: Before any database page is written to disk, the log records for that page must be flushed to disk.

```
Log Record Structure:
| LSN | TransID | Type | PageID | Offset | Before | After |

LSN: Log Sequence Number (monotonic)
TransID: Which transaction
Type: UPDATE, COMMIT, ABORT, CHECKPOINT, etc.
PageID: Which page modified
Before/After: Old and new values (for undo/redo)
```

**Why WAL?**
- Sequential log writes are fast
- Log records are small
- Enables recovery without losing committed data

### Log Types

**Undo Log**: Records old values (for rollback)
```
WRITE(X, old_value)  -- remember old value
... modify X in memory ...
if COMMIT:
    write X to disk  -- must write data before commit
    log COMMIT
```

**Redo Log**: Records new values (for replay)
```
WRITE(X, new_value)  -- remember new value
log COMMIT
... write X to disk later ...  -- can write data after commit
```

**Undo/Redo Log** (most common): Records both
- More flexible about when to write data pages
- Enables stealing (write uncommitted data) and no-force (don't write at commit)

### Force vs No-Force, Steal vs No-Steal

| Policy | Description | Implications |
|--------|-------------|--------------|
| Force | Write dirty pages at commit | Slow commits, simple recovery |
| No-Force | Write dirty pages lazily | Fast commits, need redo log |
| Steal | Allow uncommitted page writes | More buffer flexibility, need undo log |
| No-Steal | Don't write uncommitted pages | Simple recovery, less flexibility |

**Most databases use No-Force + Steal** (requires both undo and redo logs).

### Checkpointing

Checkpoints reduce recovery time by recording a consistent state.

**Simple Checkpoint**:
1. Stop all transactions
2. Flush all dirty pages
3. Write checkpoint record
4. Resume transactions

**Fuzzy Checkpoint** (non-blocking):
1. Write BEGIN_CHECKPOINT
2. Record active transactions and dirty pages
3. Continue normal operation
4. Write END_CHECKPOINT

Recovery only needs to process log from last checkpoint.

### ARIES Recovery Algorithm

**ARIES** (Algorithms for Recovery and Isolation Exploiting Semantics) is the standard recovery algorithm.

**Three Phases**:

```
1. ANALYSIS PHASE
   - Scan log from last checkpoint
   - Identify:
     * Active transactions at crash
     * Dirty pages at crash
   - Build:
     * Transaction table
     * Dirty page table

2. REDO PHASE
   - Scan forward from earliest dirty page LSN
   - Redo all updates (even for aborted transactions)
   - "Repeat history"
   - Brings database to crash-time state

3. UNDO PHASE
   - Scan backward
   - Undo all uncommitted transactions
   - Uses before-images from log
   - Write CLR (Compensation Log Record) for each undo
```

### Log Sequence Numbers (LSN)

Every page has a pageLSN indicating the latest log record applied.

```
During REDO:
- If log record LSN <= page's pageLSN: skip (already applied)
- If log record LSN > page's pageLSN: apply the change

This handles:
- Pages written to disk before crash (already have changes)
- Pages not yet written (need changes replayed)
```

### Compensation Log Records (CLR)

CLRs record undo operations and prevent re-undoing during repeated crashes.

```
Original:  UPDATE X from 10 to 20 (LSN 100)
Undo:      CLR for LSN 100, set X back to 10 (LSN 150)

If crash during undo, CLR ensures we don't undo again.
```

### Crash Scenarios

**Scenario 1**: Crash after write to log, before write to data page
```
Log:    UPDATE(X, 10->20), COMMIT
Disk:   X = 10 (old value)

Recovery: REDO the update, X becomes 20
```

**Scenario 2**: Crash with uncommitted transaction
```
Log:    UPDATE(X, 10->20), UPDATE(Y, 5->15)
        (no COMMIT)
Disk:   X = 20 (written), Y = 5 (not written)

Recovery:
- REDO: Apply both updates (Y becomes 15)
- UNDO: Roll back both (X->10, Y->5)
```

**Scenario 3**: Crash during recovery
```
First crash recovery UNDOs transaction T1
Second crash before UNDO complete

Recovery:
- CLRs from first recovery are in log
- Second recovery sees CLRs, skips already-undone operations
```

### fsync and Durability

```c
write(fd, data, len);  // Data in OS buffer cache
fsync(fd);             // Data on disk

Without fsync, "committed" data might be lost!
```

**Disk write reordering**: Disks may reorder writes for performance
- Solution: Use write barriers or disable write cache
- This is why log must be on durable storage with fsync

## References

- Database Internals: Part 1, Chapter 4-5
- DDIA: Chapter 7 (Transactions - durability section)
- "ARIES: A Transaction Recovery Method" - Mohan et al.

## Exercises

1. **[recovery_scenarios.md](./exercises/recovery_scenarios.md)**: Analyze crash recovery
2. **[aries_recovery.md](./exercises/aries_recovery.md)**: Deep dive into ARIES from Database Internals
   - Log record structure and PrevLSN chains
   - Fuzzy checkpointing
   - Three-phase recovery tracing
   - Compensation Log Records (CLRs)
   - Buffer management with Steal/Force policies
   - Page LSN and recovery correctness

## Key Insights

1. **WAL is fundamental**: Virtually all databases use it
2. **Durability requires fsync**: OS buffers are not durable
3. **ARIES repeats history**: REDO everything, then UNDO uncommitted
4. **Checkpoints bound recovery time**: Without them, replay from beginning
5. **CLRs ensure idempotent recovery**: Crash during recovery is OK
