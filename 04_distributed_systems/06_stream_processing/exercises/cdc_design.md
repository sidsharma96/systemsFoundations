# Exercise: Change Data Capture Design

## Exercise 1: CDC Architecture

### Scenario
You have a PostgreSQL database with these tables:
- `users` (id, name, email, created_at, updated_at)
- `orders` (id, user_id, total, status, created_at, updated_at)
- `order_items` (id, order_id, product_id, quantity, price)

You need to sync this data to:
1. Elasticsearch (for search)
2. Redis (for caching user profiles)
3. Data warehouse (for analytics)

### Task 1: Design CDC Pipeline

Draw the architecture:
```
PostgreSQL -> ? -> ? -> Elasticsearch
                   -> Redis
                   -> Data Warehouse
```

### Questions

1. What CDC tool would you use?
2. How many Kafka topics would you create?
3. What is the message format for an update?
4. How do you handle initial data load?

---

## Exercise 2: CDC Message Format

### Scenario
A user updates their email:

```sql
UPDATE users SET email = 'new@example.com' WHERE id = 123;
```

### Task

Design the CDC message for this change using Debezium format:

```json
{
  "op": "?",
  "before": {
    ?
  },
  "after": {
    ?
  },
  "source": {
    ?
  }
}
```

### Questions

1. What does `op` represent?
2. Why include `before` state?
3. What metadata should be in `source`?
4. How would a DELETE message look?

---

## Exercise 3: Handling Different Change Types

### Scenario
Consumer receives these CDC messages in order:

```json
// Message 1
{"op": "c", "after": {"id": 1, "name": "Alice", "status": "active"}}

// Message 2
{"op": "u", "before": {"id": 1, "name": "Alice", "status": "active"},
           "after": {"id": 1, "name": "Alice Smith", "status": "active"}}

// Message 3
{"op": "u", "before": {"id": 1, "name": "Alice Smith", "status": "active"},
           "after": {"id": 1, "name": "Alice Smith", "status": "inactive"}}

// Message 4
{"op": "d", "before": {"id": 1, "name": "Alice Smith", "status": "inactive"}}
```

### Task

Write pseudocode for a consumer that updates Elasticsearch:

```python
def process_cdc_message(message):
    op = message["op"]

    if op == "c":
        # TODO: Handle create
        pass
    elif op == "u":
        # TODO: Handle update
        pass
    elif op == "d":
        # TODO: Handle delete
        pass
```

---

## Exercise 4: Order Guarantees

### Scenario
Two updates happen to the same row:

```sql
-- Transaction 1 (commits first)
UPDATE users SET balance = 100 WHERE id = 123;

-- Transaction 2 (commits second)
UPDATE users SET balance = 200 WHERE id = 123;
```

### Questions

1. In what order will CDC messages arrive?
2. How do you ensure final state is correct (balance = 200)?
3. What if messages arrive out of order?
4. What if the same row is updated in different partitions?

### Design Solution

```
Option A: Single partition per key
  - All changes for user 123 go to same partition
  - Order guaranteed within partition

Option B: Version/timestamp checking
  - Each message has LSN (log sequence number)
  - Consumer checks: only apply if LSN > current_LSN

Option C: Idempotent upsert
  - Always write latest state
  - Use updated_at timestamp to resolve conflicts
```

Which would you choose? Why?

---

## Exercise 5: Schema Evolution

### Scenario
Initial table:
```sql
CREATE TABLE users (
    id INT PRIMARY KEY,
    name VARCHAR(100),
    email VARCHAR(100)
);
```

Schema change:
```sql
ALTER TABLE users ADD COLUMN phone VARCHAR(20);
ALTER TABLE users DROP COLUMN name;
ALTER TABLE users ADD COLUMN first_name VARCHAR(50);
ALTER TABLE users ADD COLUMN last_name VARCHAR(50);
```

### Questions

1. How do consumers handle messages with old schema?
2. How do consumers handle messages with new schema?
3. What schema registry would you use?
4. Design a migration strategy.

### Consumer Code

```python
def process_user_change(message):
    user = message["after"]

    # How to handle both old and new schemas?
    if "name" in user:
        # Old schema
        name = user["name"]
        first_name, last_name = name.split(" ", 1)
    else:
        # New schema
        first_name = user["first_name"]
        last_name = user["last_name"]

    # Process...
```

---

## Exercise 6: Initial Load

### Scenario
You're setting up CDC for an existing database with:
- 10 million users
- 50 million orders
- Need to sync to Elasticsearch

### Questions

1. How do you capture the initial state before CDC starts?
2. How do you avoid duplicates during transition?
3. How do you handle ongoing changes during initial load?

### Approaches

**Approach A: Snapshot then CDC**
```
1. Take database snapshot
2. Load snapshot to Elasticsearch
3. Start CDC from after snapshot
4. Apply CDC changes

Problem: Changes during step 2 might be missed
```

**Approach B: CDC from beginning**
```
1. Start CDC, recording start position
2. Keep offset in Kafka
3. Wait for CDC to catch up
4. Replay from beginning to Elasticsearch

Problem: Very slow for large databases
```

**Approach C: Parallel snapshot + CDC**
```
1. Start CDC immediately
2. Take snapshot with consistent point
3. Load snapshot to Elasticsearch
4. Replay CDC from snapshot point
5. CDC continues normally

How would you implement this?
```

---

## Exercise 7: Failure Handling

### Scenario
CDC pipeline:
```
PostgreSQL -> Debezium -> Kafka -> Consumer -> Elasticsearch
```

### Failure Scenarios

For each scenario, describe the behavior and recovery:

1. **Debezium crashes**
   - What happens to changes during downtime?
   - How does it recover?

2. **Kafka unavailable**
   - Can Debezium continue?
   - What happens when Kafka recovers?

3. **Consumer crashes**
   - Are messages lost?
   - How does consumer resume?

4. **Elasticsearch unavailable**
   - What should consumer do?
   - How to handle backlog?

---

## Exercise 8: Performance Optimization

### Scenario
CDC pipeline processes 10,000 changes/second.

### Questions

1. How do you batch Elasticsearch writes?

```python
# Instead of:
for message in messages:
    es.index(message)

# Do:
batch = []
for message in messages:
    batch.append(message)
    if len(batch) >= BATCH_SIZE:
        es.bulk(batch)
        batch = []
```

2. How do you parallelize consumers?

3. What's the optimal Kafka partition count?

4. How do you monitor CDC lag?

---

## Exercise 9: Complete CDC Design

### Scenario
Design a complete CDC solution for an e-commerce system:

**Source database tables:**
- users
- products
- orders
- order_items
- inventory

**Target systems:**
- Elasticsearch (product search)
- Redis (user sessions, inventory cache)
- Data warehouse (analytics)
- Recommendation service (user behavior)

### Deliverables

1. **Architecture diagram**
   - Show all components
   - Show data flow
   - Show failure boundaries

2. **Topic design**
   - Topic names
   - Partition strategy
   - Retention policy

3. **Consumer design**
   - How many consumer groups?
   - What does each consume?
   - Stateless or stateful?

4. **Monitoring plan**
   - What metrics to track?
   - What alerts to set?
   - How to debug issues?

---

## Solutions

### Exercise 2 Solution

```json
{
  "op": "u",
  "before": {
    "id": 123,
    "name": "John",
    "email": "old@example.com",
    "created_at": "2024-01-01T00:00:00Z",
    "updated_at": "2024-01-01T00:00:00Z"
  },
  "after": {
    "id": 123,
    "name": "John",
    "email": "new@example.com",
    "created_at": "2024-01-01T00:00:00Z",
    "updated_at": "2024-01-15T10:30:00Z"
  },
  "source": {
    "connector": "postgresql",
    "db": "ecommerce",
    "schema": "public",
    "table": "users",
    "lsn": 12345678,
    "ts_ms": 1705315800000
  }
}
```

**op values:**
- "c" = create (INSERT)
- "u" = update (UPDATE)
- "d" = delete (DELETE)
- "r" = read (snapshot)

**DELETE message:**
```json
{
  "op": "d",
  "before": {
    "id": 123,
    "name": "John",
    "email": "old@example.com"
  },
  "after": null,
  "source": {...}
}
```

### Exercise 6 Solution (Approach C)

```
1. Configure Debezium with snapshot.mode=initial
2. Debezium automatically:
   a. Locks table (brief moment)
   b. Records current WAL position
   c. Starts streaming to Kafka
   d. Takes consistent snapshot
   e. Sends snapshot records with op="r"
   f. Unlocks table
   g. Continues with WAL changes

Consumer behavior:
- Process all "r" (read) messages first
- Then process "c", "u", "d" messages
- Debezium guarantees no gaps

For Elasticsearch:
- Bulk load snapshot messages
- Then switch to real-time processing
```
