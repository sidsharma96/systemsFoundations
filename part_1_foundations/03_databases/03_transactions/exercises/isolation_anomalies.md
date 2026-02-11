# Exercise: Transaction Isolation Anomalies

## Objective
Learn to identify isolation anomalies and choose appropriate isolation levels.

## Exercise 1: Identify the Anomaly

For each scenario, identify which anomaly occurs and at which isolation level it would be prevented.

### Scenario A
```sql
-- Account has $500. Transfer $300 if balance sufficient.

T1: SELECT balance FROM accounts WHERE id = 1;  -- returns 500
T2: SELECT balance FROM accounts WHERE id = 1;  -- returns 500
T1: UPDATE accounts SET balance = 200 WHERE id = 1;  -- 500 - 300
T2: UPDATE accounts SET balance = 200 WHERE id = 1;  -- 500 - 300
T1: COMMIT;
T2: COMMIT;

-- Both transactions "succeeded" but only $300 was deducted
```

**Anomaly**: ______________________
**Prevented at**: ______________________ level

### Scenario B
```sql
-- Calculate total orders and compare to audit log

T1: SELECT SUM(amount) FROM orders;  -- returns 10000
T2: INSERT INTO orders (amount) VALUES (500);
T2: COMMIT;
T1: SELECT COUNT(*) FROM audit_log WHERE total = 10000;  -- returns 0
-- Inconsistency: sum doesn't match any audit log entry
```

**Anomaly**: ______________________
**Why this happened**: ______________________

### Scenario C
```sql
T1: BEGIN;
T1: UPDATE products SET price = price * 1.1;  -- 10% increase
T2: BEGIN;
T2: SELECT price FROM products WHERE id = 5;  -- sees new price? old price?
T1: COMMIT;
T2: SELECT price FROM products WHERE id = 5;  -- same as before?
```

**At Read Committed**: ______________________
**At Repeatable Read**: ______________________

### Scenario D
```sql
-- Rule: username must be unique (enforced by application)

T1: SELECT * FROM users WHERE username = 'alice';  -- empty
T2: SELECT * FROM users WHERE username = 'alice';  -- empty
T1: INSERT INTO users (username) VALUES ('alice');
T2: INSERT INTO users (username) VALUES ('alice');
T1: COMMIT;
T2: COMMIT;

-- Result: Two 'alice' users!
```

**Anomaly**: ______________________
**How to prevent**: ______________________

## Exercise 2: Write Skew Analysis

Write skew is one of the trickiest anomalies. Analyze these cases:

### Case A: Double-Booking
```sql
-- Meeting room booking. Room can only have one booking per time slot.
-- Currently no bookings for Room A at 2pm.

T1: SELECT COUNT(*) FROM bookings
    WHERE room = 'A' AND time = '2pm';  -- 0
T2: SELECT COUNT(*) FROM bookings
    WHERE room = 'A' AND time = '2pm';  -- 0
T1: INSERT INTO bookings (room, time, user)
    VALUES ('A', '2pm', 'Alice');
T2: INSERT INTO bookings (room, time, user)
    VALUES ('A', '2pm', 'Bob');
T1: COMMIT;
T2: COMMIT;

-- Both bookings succeed!
```

**Questions**:
1. Why doesn't Repeatable Read prevent this?
2. How would you fix this at the application level?
3. How would you fix this using database constraints?

### Case B: Inventory
```sql
-- Warehouse has 10 items. Two transactions want 7 each.

T1: SELECT quantity FROM inventory WHERE item = 'X';  -- 10
T2: SELECT quantity FROM inventory WHERE item = 'X';  -- 10
T1: UPDATE inventory SET quantity = 10 - 7 WHERE item = 'X';
T2: UPDATE inventory SET quantity = 10 - 7 WHERE item = 'X';
T1: COMMIT;
T2: COMMIT;

-- Final quantity: 3 (but we gave out 14 items!)
```

**How is this different from Case A?**
**Why does this have different solutions?**

## Exercise 3: Design Isolation Strategy

For each application scenario, recommend an isolation level and explain why.

### Scenario 1: Analytics Dashboard
- Reads aggregate data (sums, counts)
- Writes are rare (data loaded in batches)
- Slight staleness is OK
- High read concurrency needed

**Recommended level**: ______________________
**Reasoning**: ______________________

### Scenario 2: Banking Transfer
- Moves money between accounts
- Both debit and credit must succeed
- Must never lose money
- Moderate concurrency

**Recommended level**: ______________________
**Additional measures**: ______________________

### Scenario 3: Social Media Feed
- Reads posts from followed users
- Writes are individual posts
- Eventual consistency acceptable
- Very high concurrency

**Recommended level**: ______________________
**Reasoning**: ______________________

### Scenario 4: Auction Bidding
- Must see latest highest bid
- New bid must exceed current highest
- Cannot miss bids
- Critical consistency

**Recommended level**: ______________________
**Implementation strategy**: ______________________

## Exercise 4: MVCC Visibility

Given this MVCC state, determine which version each transaction sees.

### Data State
```
Row X versions:
| xmin | xmax | value |
|------|------|-------|
| 100  | 105  | 'A'   |  (created by T100, deleted by T105)
| 105  | NULL | 'B'   |  (created by T105, still current)

Committed transactions: 100, 105
Active transactions: 110, 115
```

**Question 1**: Transaction 108 (started after 105 committed) reads X.
- Which version does it see? ______
- Why? ______

**Question 2**: Transaction 103 (started before 105 committed) reads X.
- Which version does it see? ______
- Why? ______

**Question 3**: Transaction 115 reads X.
- Which version does it see? ______

## Exercise 5: Deadlock Analysis

Identify if these scenarios will deadlock, and if so, how to prevent.

### Scenario A
```
T1: BEGIN;
T1: UPDATE accounts SET balance = balance - 100 WHERE id = 1;
T2: BEGIN;
T2: UPDATE accounts SET balance = balance - 50 WHERE id = 2;
T1: UPDATE accounts SET balance = balance + 100 WHERE id = 2;  -- waits for T2
T2: UPDATE accounts SET balance = balance + 50 WHERE id = 1;  -- waits for T1
```

**Will this deadlock?** ______
**Prevention strategy?** ______

### Scenario B
```
T1: BEGIN;
T1: SELECT * FROM orders WHERE customer = 'A' FOR UPDATE;
T2: BEGIN;
T2: SELECT * FROM products WHERE category = 'X' FOR UPDATE;
T1: UPDATE products SET stock = stock - 1 WHERE category = 'X';  -- waits?
```

**Will this deadlock?** ______
**Why or why not?** ______

## Exercise 6: Real-World Design

### E-Commerce Checkout
Design the transaction strategy for an e-commerce checkout:
1. Verify items still in stock
2. Reserve items (decrement stock)
3. Charge payment
4. Create order record
5. Send confirmation email

**Questions**:
1. Should this all be one transaction?
2. What isolation level?
3. How to handle payment failure after stock decremented?
4. What if the email fails?

### Recommendation System
Design for a "users who bought X also bought Y" feature:
1. Need to count co-purchases
2. Writes happen on every order
3. Reads happen on every product page
4. Perfect accuracy not required

**Questions**:
1. What isolation level for writes?
2. What isolation level for reads?
3. How to scale this?

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1 Solutions

**Scenario A**: Lost Update
- T2's update overwrites T1's
- Prevented at: Serializable level (or use SELECT FOR UPDATE)

**Scenario B**: Phantom Read
- New row appeared between reads
- The read was a range query (COUNT of orders matching total)

**Scenario C**:
- Read Committed: First SELECT might see old, second sees new
- Repeatable Read: Both SELECTs see same value (snapshot)

**Scenario D**: Write Skew
- Both read "no alice", both decide to insert
- Prevent with: UNIQUE constraint, or Serializable, or SELECT FOR UPDATE NOWAIT

### Exercise 2 Solutions

**Case A (Double-Booking)**:
1. Repeatable Read only prevents seeing other's uncommitted changes. Both see "0 bookings" and both insert. No row was modified that the other read.
2. Application fix: Use advisory locks, or retry with conflict detection
3. Database fix: UNIQUE constraint on (room, time)

**Case B (Inventory)**:
- Different because both UPDATE the same row
- With proper locking, T2's UPDATE would wait for T1
- Solution: SELECT FOR UPDATE, or check row version in UPDATE WHERE clause

### Exercise 3 Solutions

**Analytics Dashboard**: Read Committed
- Stale data OK, high concurrency needed
- MVCC ensures consistent reads within single query

**Banking Transfer**: Serializable (or Read Committed + explicit locks)
- Money must never be lost
- SELECT FOR UPDATE on both accounts
- Single transaction for both debit and credit

**Social Media Feed**: Read Committed
- Eventual consistency is fine
- High performance more important

**Auction Bidding**: Serializable or explicit locking
- SELECT FOR UPDATE on current highest bid
- Compare-and-swap pattern

### Exercise 4 Solutions

**Q1**: Sees 'B' (version from T105)
- T108 started after T105 committed
- Version with xmax=NULL is current

**Q2**: Sees 'A' (version from T100)
- T103 started before T105 committed
- Uses snapshot as of T103's start

**Q3**: Sees 'B'
- T105 is committed
- Version B is current (xmax=NULL)

### Exercise 5 Solutions

**Scenario A**: Yes, deadlock
- T1 holds lock on account 1, wants account 2
- T2 holds lock on account 2, wants account 1
- Prevention: Always lock accounts in ID order (1 then 2)

**Scenario B**: No deadlock
- T1 and T2 lock different tables
- T1 will wait for T2's products lock
- T2 doesn't need T1's orders lock
- No cycle in wait graph

### Exercise 6 Solutions

**E-Commerce Checkout**:
1. Not all in one transaction - payment is external
2. Two-phase approach:
   - Transaction 1: Reserve inventory, create pending order
   - External: Process payment
   - Transaction 2: Confirm order or rollback reservation
3. Payment failure: Rollback inventory reservation
4. Email failure: Log for retry, don't rollback order (saga pattern)

**Recommendation System**:
1. Writes: Read Committed (just incrementing counters)
2. Reads: Read Committed, or even read replica
3. Scale: Pre-compute recommendations periodically, serve from cache

</details>
