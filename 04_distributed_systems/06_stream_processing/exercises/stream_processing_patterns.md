# Exercise: Stream Processing Patterns

## Exercise 1: Windowing

### Scenario
You're building real-time analytics for website traffic.

Input stream:
```
10:00:00 - page_view, user_1, /home
10:00:30 - page_view, user_2, /home
10:01:00 - page_view, user_1, /products
10:01:30 - page_view, user_3, /home
10:02:00 - page_view, user_2, /checkout
10:02:30 - page_view, user_1, /checkout
10:03:00 - page_view, user_3, /products
```

### Task 1: Tumbling Window

Count page views per minute (tumbling window, 1 minute).

Window boundaries:
- [10:00:00 - 10:01:00)
- [10:01:00 - 10:02:00)
- [10:02:00 - 10:03:00)
- [10:03:00 - 10:04:00)

**Output:**
```
Window [10:00 - 10:01): count = ?
Window [10:01 - 10:02): count = ?
Window [10:02 - 10:03): count = ?
Window [10:03 - 10:04): count = ?
```

### Task 2: Hopping Window

Count page views with 2-minute window, 1-minute hop.

Window boundaries:
- [10:00:00 - 10:02:00)
- [10:01:00 - 10:03:00)
- [10:02:00 - 10:04:00)

**Output:**
```
Window [10:00 - 10:02): count = ?
Window [10:01 - 10:03): count = ?
Window [10:02 - 10:04): count = ?
```

### Task 3: Session Window

Count page views per user session (gap > 1 minute = new session).

**Output:**
```
user_1 sessions: ?
user_2 sessions: ?
user_3 sessions: ?
```

---

## Exercise 2: Late Events

### Scenario
Event-time processing with watermarks.

Events arrive at processor:
```
Processing time | Event time | Event
10:05:00        | 10:00:00   | click_1
10:05:30        | 10:01:00   | click_2
10:06:00        | 10:02:00   | click_3
10:06:30        | 10:00:30   | click_4 (LATE!)
10:07:00        | 10:03:00   | click_5
10:07:30        | 10:01:30   | click_6 (LATE!)
```

Watermark strategy: `watermark = max_event_time - 2 minutes`

Window: 1-minute tumbling, event time

### Questions

1. After processing click_3, what is the watermark?
2. Which windows can be closed after click_3?
3. When click_4 arrives, is it late? How do you handle it?
4. When click_6 arrives, is it late? How do you handle it?

---

## Exercise 3: Stateful Aggregation

### Scenario
Calculate running user statistics:
- Total page views per user (all time)
- Pages visited in last 5 minutes per user

Input:
```
user_id, page, timestamp
```

### Questions

1. What state must be maintained for each user?
2. How is state checkpointed for fault tolerance?
3. If the processor crashes and restarts, how is state recovered?
4. What happens when state grows too large for memory?

### Implementation Sketch

```python
class UserStatsProcessor:
    def __init__(self):
        self.state = {}  # user_id -> stats

    def process(self, event):
        user_id = event.user_id
        # TODO: Update state
        # TODO: Handle 5-minute window expiration
        pass

    def checkpoint(self):
        # TODO: Save state durably
        pass
```

---

## Exercise 4: Stream Joins

### Scenario
Join two streams:
- `clicks` stream: (user_id, page, click_time)
- `purchases` stream: (user_id, product, purchase_time)

Goal: Find purchases within 10 minutes of a click.

### Questions

1. What type of join is this? (inner, left, full?)
2. What state needs to be maintained?
3. When can state be cleaned up?
4. Draw the data flow diagram.

### Sample Data
```
Clicks:
  (user_1, /product/123, 10:00)
  (user_1, /product/456, 10:05)
  (user_2, /product/123, 10:10)

Purchases:
  (user_1, product_123, 10:08)
  (user_2, product_123, 10:25)
```

**Expected output:**
```
?
```

---

## Exercise 5: Deduplication

### Scenario
Events may be duplicated due to at-least-once delivery.

Input stream (with duplicates):
```
{id: "evt_1", user: "A", action: "click"}
{id: "evt_2", user: "B", action: "view"}
{id: "evt_1", user: "A", action: "click"}  <- Duplicate!
{id: "evt_3", user: "A", action: "purchase"}
{id: "evt_2", user: "B", action: "view"}  <- Duplicate!
```

### Questions

1. Design a deduplication strategy.
2. How long do you keep seen event IDs?
3. What are the tradeoffs?
4. How would you implement this in Kafka Streams?

---

## Exercise 6: Complex Event Processing

### Scenario
Detect potential fraud patterns:

**Pattern:** User makes 3+ purchases over $100 within 5 minutes from different locations.

Input stream:
```
{user: "U1", amount: 150, location: "NYC", time: "10:00"}
{user: "U2", amount: 50, location: "LA", time: "10:01"}
{user: "U1", amount: 200, location: "Chicago", time: "10:02"}
{user: "U1", amount: 120, location: "Miami", time: "10:04"}
{user: "U1", amount: 300, location: "Boston", time: "10:07"}
```

### Questions

1. Should a fraud alert be raised? When?
2. Design the state machine for this pattern.
3. How would you implement this?
4. What if you need to detect 10+ patterns simultaneously?

---

## Exercise 7: Backpressure Handling

### Scenario
Producer: 10,000 events/second
Processor: Can handle 5,000 events/second

### Questions

1. What happens without backpressure handling?
2. What are the options for handling backpressure?
3. For each option, what are the tradeoffs?

| Option | Description | Pros | Cons |
|--------|-------------|------|------|
| Drop | ? | ? | ? |
| Buffer | ? | ? | ? |
| Block | ? | ? | ? |
| Sample | ? | ? | ? |

---

## Exercise 8: Exactly-Once End-to-End

### Scenario
```
Kafka -> Flink -> PostgreSQL
```

Process events from Kafka, update user balances in PostgreSQL.

Input event:
```json
{"user_id": "123", "amount": 100, "type": "deposit"}
```

### Questions

1. What can cause duplicate processing?
2. How do you achieve exactly-once to Kafka?
3. How do you achieve exactly-once to PostgreSQL?
4. What is the two-phase commit approach?
5. What is the idempotent approach?

### Implementation Options

**Option A: Idempotent writes**
```sql
-- Include version/sequence number
UPDATE balances
SET amount = amount + 100,
    last_event_id = 'evt_456'
WHERE user_id = '123'
  AND last_event_id < 'evt_456';
```

**Option B: Two-phase commit**
```
1. Begin transaction (Kafka + PostgreSQL)
2. Process event
3. Write to PostgreSQL
4. Commit Kafka offset
5. Commit transaction
```

Analyze the tradeoffs.

---

## Exercise 9: Real-Time Dashboard

### Scenario
Build a real-time dashboard showing:
- Page views per minute (last hour)
- Top 10 pages (last 15 minutes)
- Unique users (last 24 hours)

### Design Questions

1. What windowing strategy for each metric?
2. What aggregations are needed?
3. How do you handle late data for each metric?
4. What state must be maintained?
5. How would you query the results in real-time?

---

## Solutions

### Exercise 1 Solutions

**Task 1 (Tumbling):**
```
Window [10:00 - 10:01): 2 (user_1/home, user_2/home)
Window [10:01 - 10:02): 2 (user_1/products, user_3/home)
Window [10:02 - 10:03): 2 (user_2/checkout, user_1/checkout)
Window [10:03 - 10:04): 1 (user_3/products)
```

**Task 2 (Hopping):**
```
Window [10:00 - 10:02): 4 (all from 10:00-10:02)
Window [10:01 - 10:03): 4 (from 10:01-10:03)
Window [10:02 - 10:04): 3 (from 10:02-10:04)
```

**Task 3 (Session):**
```
user_1:
  Session 1: 10:00:00, 10:01:00, 10:02:30 (gap < 1min between events)
  -> 1 session with 3 events

user_2:
  Session 1: 10:00:30
  Session 2: 10:02:00 (gap > 1min from 10:00:30)
  -> 2 sessions

user_3:
  Session 1: 10:01:30
  Session 2: 10:03:00 (gap > 1min from 10:01:30)
  -> 2 sessions
```

### Exercise 2 Solutions

```
After click_3 (event_time 10:02):
  max_event_time = 10:02
  watermark = 10:02 - 2min = 10:00

Windows that can close:
  Only windows ending before 10:00 can close
  Window [09:59-10:00) can close
  Window [10:00-10:01) cannot close yet (watermark is 10:00)

click_4 (event_time 10:00:30):
  current watermark = 10:00
  10:00:30 > 10:00, so NOT late!
  click_4 goes into window [10:00-10:01)

click_6 (event_time 10:01:30):
  After click_5, watermark = 10:03 - 2min = 10:01
  10:01:30 > 10:01, so NOT late!
  Goes into window [10:01-10:02)

Wait, let me recalculate...
After click_5 (event_time 10:03):
  max_event_time = 10:03
  watermark = 10:01

click_6 (event_time 10:01:30):
  10:01:30 > 10:01 (watermark), so NOT late
```
