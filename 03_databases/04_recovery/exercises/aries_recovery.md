# Exercise: ARIES Recovery (from Database Internals)

## Background: Write-Ahead Logging (WAL)

The fundamental rule: **Log the change BEFORE modifying the page.**

```
Transaction Operations:
1. Generate log record
2. Append log record to log buffer
3. Force log to disk (for commit)
4. Modify page in buffer pool

Recovery uses the log to:
- REDO: Replay committed changes that may not be on disk
- UNDO: Rollback uncommitted changes
```

## ARIES Overview

ARIES (Algorithms for Recovery and Isolation Exploiting Semantics) is the gold standard for database recovery.

### Key Data Structures

**1. Log Records**
```
| LSN | TransID | PrevLSN | Type | PageID | Offset | BeforeImage | AfterImage |

LSN: Log Sequence Number (monotonically increasing)
PrevLSN: Previous LSN for this transaction (for UNDO chain)
Type: UPDATE, COMMIT, ABORT, CLR, END, CHECKPOINT
```

**2. Transaction Table**
```
| TransID | Status | LastLSN |

Tracks active transactions and their last log record
```

**3. Dirty Page Table**
```
| PageID | RecLSN |

RecLSN: First LSN that dirtied the page
Used to determine where REDO must start
```

---

## Exercise 1: Understanding Log Records

Given this sequence of operations:

```
T1: UPDATE page P1, offset 100, old=5, new=10
T2: UPDATE page P2, offset 200, old=20, new=25
T1: UPDATE page P1, offset 150, old=8, new=12
T2: COMMIT
T1: UPDATE page P3, offset 50, old=3, new=7
T1: ABORT
```

### Task
Write the log records (simplified format):

```
LSN | Trans | PrevLSN | Type   | Page | Before | After
----|-------|---------|--------|------|--------|------
1   | T1    | NULL    | UPDATE | P1   | 5      | 10
2   | ?     | ?       | ?      | ?    | ?      | ?
...
```

### Questions
1. What is T2's PrevLSN chain?
2. What is T1's PrevLSN chain?
3. What log records are generated for T1's ABORT?

---

## Exercise 2: Checkpointing

### Background
Checkpoints reduce recovery time by recording current state.

**Fuzzy Checkpoint** (ARIES):
```
1. Write BEGIN_CHECKPOINT record
2. Write Transaction Table to log
3. Write Dirty Page Table to log
4. Write END_CHECKPOINT record
```

### Scenario
At checkpoint time:
```
Transaction Table:
| TransID | Status | LastLSN |
|---------|--------|---------|
| T1      | Active | 50      |
| T2      | Active | 45      |

Dirty Page Table:
| PageID | RecLSN |
|--------|--------|
| P1     | 30     |
| P2     | 40     |
| P3     | 48     |
```

### Questions
1. Why is this called a "fuzzy" checkpoint?
2. What is the earliest LSN we might need for REDO?
3. Can we remove any log records before this checkpoint?

---

## Exercise 3: ARIES Recovery Phases

Recovery has three phases:
1. **Analysis**: Determine starting point and active transactions
2. **REDO**: Replay history forward
3. **UNDO**: Rollback uncommitted transactions

### Scenario
Log at crash:
```
LSN | Trans | Type       | Page | PrevLSN
----|-------|------------|------|--------
10  | -     | BEGIN_CKPT |      |
11  | -     | END_CKPT   |      |
    (Checkpoint: Trans={T1,active,LSN=5}, Dirty={P1,RecLSN=5})
20  | T1    | UPDATE     | P1   | 5
30  | T2    | UPDATE     | P2   | NULL
40  | T1    | UPDATE     | P1   | 20
50  | T2    | COMMIT     |      | 30
60  | T1    | UPDATE     | P3   | 40
    [CRASH]
```

### Task: Trace Through Recovery

**Analysis Phase:**
- Start at checkpoint (LSN 11)
- Scan forward to end of log
- Final Transaction Table: ?
- Final Dirty Page Table: ?

**REDO Phase:**
- Start at RecLSN = min(Dirty Page Table RecLSNs)
- For each UPDATE, check if PageLSN < LSN
- Which updates are redone?

**UNDO Phase:**
- Find loser transactions (active at crash)
- Follow PrevLSN chains backward
- Which updates are undone?

---

## Exercise 4: Compensation Log Records (CLR)

When undoing an update, ARIES writes a CLR.

```
CLR contains:
- The undo operation (opposite of original)
- UndoNextLSN: Next record to undo (skips over this change)
```

### Scenario
T1's undo chain:
```
LSN 60 -> LSN 40 -> LSN 20 -> LSN 5 -> NULL
```

When undoing LSN 60:
```
CLR for LSN 60:
| LSN | Trans | Type | UndoNextLSN |
| 70  | T1    | CLR  | 40          |
```

### Questions
1. Why write CLRs?
2. What if we crash during UNDO? (after writing CLR 70)
3. How does UndoNextLSN help?

---

## Exercise 5: Buffer Management and Steal/Force

### Policies

| Policy | Description | Implication |
|--------|-------------|-------------|
| STEAL | Can flush uncommitted pages | Need UNDO |
| NO-STEAL | Cannot flush uncommitted | Simpler UNDO |
| FORCE | Flush all pages at commit | No REDO needed |
| NO-FORCE | Don't force pages at commit | Need REDO |

### Questions

1. Most databases use STEAL + NO-FORCE. Why?

2. What's wrong with NO-STEAL?
   ```
   Consider: Transaction T1 updates pages P1, P2, P3, ..., P1000
   Buffer pool has 100 pages
   ```

3. What's wrong with FORCE?
   ```
   Consider: Page P1 is updated by 100 transactions
   ```

---

## Exercise 6: Page LSN and Recovery Correctness

Each page has a PageLSN field (LSN of last update to this page).

### REDO rule:
```
if PageLSN < log_record.LSN:
    apply the log record
    PageLSN = log_record.LSN
else:
    skip (already applied)
```

### Scenario
```
Page P1 on disk: PageLSN = 35
Log records:
  LSN 30: UPDATE P1 (X=5)
  LSN 40: UPDATE P1 (X=10)
  LSN 50: UPDATE P1 (X=15)
```

### Questions
1. During REDO, which updates are applied?
2. Why is this correct?
3. What if disk had PageLSN = 45?

---

## Exercise 7: Complete Recovery Trace

### Initial State
```
Buffer Pool: P1 (PageLSN=10), P2 (PageLSN=15)
Disk: P1 (PageLSN=10), P2 (PageLSN=5)  -- P2 dirty
```

### Log
```
LSN | Trans | Type       | Page | Before | After | PrevLSN
----|-------|------------|------|--------|-------|--------
5   | T1    | UPDATE     | P2   | 0      | 100   | NULL
10  | T1    | UPDATE     | P1   | 10     | 20    | 5
15  | T2    | UPDATE     | P2   | 100    | 200   | NULL
20  | T1    | COMMIT     |      |        |       | 10
25  | T2    | UPDATE     | P3   | 5      | 50    | 15
[CRASH]
```

### Task
1. What are the loser transactions?
2. Starting point for REDO?
3. Trace REDO phase (which records applied?)
4. Trace UNDO phase (what CLRs written?)
5. Final state of database?

---

## Solutions

### Exercise 1 Solution

```
LSN | Trans | PrevLSN | Type   | Page | Before | After
----|-------|---------|--------|------|--------|------
1   | T1    | NULL    | UPDATE | P1   | 5      | 10
2   | T2    | NULL    | UPDATE | P2   | 20     | 25
3   | T1    | 1       | UPDATE | P1   | 8      | 12
4   | T2    | 2       | COMMIT |      |        |
5   | T1    | 3       | UPDATE | P3   | 3      | 7
6   | T1    | 5       | ABORT  |      |        |
7   | T1    | 3       | CLR    | P3   | 7      | 3    (undo LSN 5)
8   | T1    | 1       | CLR    | P1   | 12     | 8    (undo LSN 3)
9   | T1    | NULL    | CLR    | P1   | 10     | 5    (undo LSN 1)
10  | T1    | -       | END    |      |        |

T2's PrevLSN chain: 4 -> 2 -> NULL
T1's PrevLSN chain: 6 -> 5 -> 3 -> 1 -> NULL
```

### Exercise 3 Solution

**Analysis Phase (starting at checkpoint):**
```
At checkpoint:
  Trans Table: {T1: active, LastLSN=5}
  Dirty Pages: {P1: RecLSN=5}

Scan log 20-60:
  LSN 20: T1 update P1 -> T1.LastLSN=20
  LSN 30: T2 update P2 -> Add T2, LastLSN=30, Dirty add P2.RecLSN=30
  LSN 40: T1 update P1 -> T1.LastLSN=40
  LSN 50: T2 commit -> Remove T2 from Trans Table
  LSN 60: T1 update P3 -> T1.LastLSN=60, Dirty add P3.RecLSN=60

Final Trans Table: {T1: active, LastLSN=60}
Final Dirty Pages: {P1: RecLSN=5, P2: RecLSN=30, P3: RecLSN=60}
```

**REDO Phase (start at LSN 5):**
```
For each UPDATE in LSN order (5, 20, 30, 40, 60):
  Check PageLSN < LSN
  If true, apply update
```

**UNDO Phase:**
```
Losers: {T1}
Follow T1's PrevLSN: 60 -> 40 -> 20 -> 5 -> NULL
Write CLRs as we undo each
```
