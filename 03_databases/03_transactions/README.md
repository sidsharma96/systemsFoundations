# Transactions

Transactions provide guarantees that make it easier to reason about concurrent database operations. Understanding isolation levels and their implementation is crucial for building correct applications.

## Learning Objectives

After completing this section, you will be able to:

1. Explain ACID properties and their implications
2. Identify anomalies at different isolation levels
3. Understand locking vs MVCC concurrency control
4. Choose appropriate isolation levels for applications
5. Understand the costs of different isolation levels

## Key Concepts

### ACID Properties

**Atomicity**: All-or-nothing execution
- Transaction either commits entirely or aborts entirely
- Implemented via undo logs

**Consistency**: Database moves from one valid state to another
- Application-defined invariants maintained
- Not enforced by database (except constraints)

**Isolation**: Concurrent transactions don't interfere
- Each transaction sees consistent snapshot
- Different levels with different guarantees

**Durability**: Committed transactions persist
- Survive crashes and power failures
- Implemented via redo logs

### Isolation Levels (ANSI SQL)

| Level | Dirty Read | Non-repeatable Read | Phantom Read |
|-------|------------|---------------------|--------------|
| Read Uncommitted | Possible | Possible | Possible |
| Read Committed | Prevented | Possible | Possible |
| Repeatable Read | Prevented | Prevented | Possible |
| Serializable | Prevented | Prevented | Prevented |

### Isolation Anomalies

**Dirty Read**: Reading uncommitted data from another transaction
```
T1: UPDATE account SET balance = 200 WHERE id = 1;
T2: SELECT balance FROM account WHERE id = 1;  -- sees 200
T1: ROLLBACK;
-- T2 read data that never existed!
```

**Non-repeatable Read**: Same query returns different results
```
T1: SELECT balance FROM account WHERE id = 1;  -- returns 100
T2: UPDATE account SET balance = 200 WHERE id = 1; COMMIT;
T1: SELECT balance FROM account WHERE id = 1;  -- returns 200
-- Same query, different result!
```

**Phantom Read**: New rows appear in repeated query
```
T1: SELECT * FROM orders WHERE customer = 'A';  -- 5 rows
T2: INSERT INTO orders (customer) VALUES ('A'); COMMIT;
T1: SELECT * FROM orders WHERE customer = 'A';  -- 6 rows
-- New phantom row appeared!
```

**Write Skew**: Concurrent transactions read same data, make decisions, cause invalid state
```
-- Constraint: At least one doctor must be on call
-- Initially: Both Alice and Bob are on call

T1: SELECT count(*) FROM doctors WHERE on_call = true;  -- returns 2
T2: SELECT count(*) FROM doctors WHERE on_call = true;  -- returns 2
T1: UPDATE doctors SET on_call = false WHERE name = 'Alice';
T2: UPDATE doctors SET on_call = false WHERE name = 'Bob';
T1: COMMIT;
T2: COMMIT;
-- Constraint violated! No one is on call.
```

### Concurrency Control: Locking

**Two-Phase Locking (2PL)**:
- Phase 1 (Growing): Acquire locks, never release
- Phase 2 (Shrinking): Release locks, never acquire

```
Lock Types:
- Shared (S): Multiple readers
- Exclusive (X): Single writer

Compatibility Matrix:
     | S | X |
-----|---|---|
  S  | Y | N |
  X  | N | N |
```

**Deadlock**:
```
T1: LOCK(A)         T2: LOCK(B)
T1: LOCK(B) wait    T2: LOCK(A) wait
-- Circular wait: deadlock!

Solutions:
1. Timeout: Abort after waiting too long
2. Detection: Find cycles in wait-for graph
3. Prevention: Lock ordering
```

### Concurrency Control: MVCC

**Multi-Version Concurrency Control**: Keep multiple versions of each row.

```
Row Version Structure:
| xmin | xmax | data... |

xmin: Transaction ID that created this version
xmax: Transaction ID that deleted/updated (or null)
```

**Visibility Rules** (simplified):
```
Version visible to transaction T if:
1. xmin committed before T started
2. xmax is null OR xmax not committed OR xmax started after T
```

**Read vs Write**:
- Reads never block writes
- Writes never block reads
- Writes may block writes (same row)

### Snapshot Isolation

Each transaction sees a consistent snapshot of the database as of its start time.

```
T1 starts (snapshot at time 100)
T2 starts (snapshot at time 100)
T2: UPDATE x = 10; COMMIT; (at time 101)
T1: SELECT x;  -- still sees old value (from snapshot at 100)
```

**Lost Update Problem**:
```
T1: x = SELECT balance;  -- x = 100
T2: y = SELECT balance;  -- y = 100
T1: UPDATE balance = x + 10;  -- balance = 110
T2: UPDATE balance = y + 20;  -- balance = 120
-- T1's update is lost!

Solution: SELECT FOR UPDATE (acquire lock)
```

### Serializable Snapshot Isolation (SSI)

Detects conflicts that would violate serializability.

```
Tracks:
1. Read set: What each transaction read
2. Write set: What each transaction wrote

Detects:
- Read-write conflicts between concurrent transactions
- Aborts one transaction if conflict detected
```

### Practical Isolation in Databases

| Database | Default | Highest Available |
|----------|---------|-------------------|
| PostgreSQL | Read Committed | Serializable (SSI) |
| MySQL InnoDB | Repeatable Read | Serializable (locking) |
| Oracle | Read Committed | Serializable (SSI) |
| SQL Server | Read Committed | Snapshot, Serializable |

## References

- DDIA: Chapter 7 (Transactions)
- "A Critique of ANSI SQL Isolation Levels" - Berenson et al.
- "Serializable Isolation for Snapshot Databases" - Cahill et al.

## Exercises

1. **[isolation_anomalies.md](./exercises/isolation_anomalies.md)**: Identify and prevent anomalies

## Key Insights

1. **Read Committed is often insufficient**: Many apps need Repeatable Read or higher
2. **MVCC enables high concurrency**: Readers don't block writers
3. **Serializable has overhead**: Either locking (blocks) or SSI (aborts)
4. **Application logic matters**: Some anomalies need app-level handling
5. **Test your assumptions**: Concurrent bugs are hard to find
