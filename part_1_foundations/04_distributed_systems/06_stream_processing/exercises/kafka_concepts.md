# Exercise: Kafka Concepts

## Exercise 1: Partition Assignment

### Scenario
You have a Kafka topic "user-events" with 6 partitions.

Consumer Group A has 3 consumers.
Consumer Group B has 4 consumers.
Consumer Group C has 8 consumers.

### Questions

1. How are partitions assigned to consumers in Group A?
2. How are partitions assigned to consumers in Group B?
3. In Group C, what happens to the extra 2 consumers?
4. Consumer A1 crashes. What happens to its partitions?

<details>
<summary>Solution</summary>

```
Group A (3 consumers, 6 partitions):
  A1: P0, P1
  A2: P2, P3
  A3: P4, P5
  -> Each consumer gets 2 partitions

Group B (4 consumers, 6 partitions):
  B1: P0, P1
  B2: P2, P3
  B3: P4
  B4: P5
  -> Some get 2, some get 1

Group C (8 consumers, 6 partitions):
  C1: P0
  C2: P1
  C3: P2
  C4: P3
  C5: P4
  C6: P5
  C7: (idle)
  C8: (idle)
  -> 2 consumers sit idle!

If A1 crashes:
  Rebalance occurs
  A2: P0, P1, P2
  A3: P3, P4, P5
  (or some other 3-3 split)
```
</details>

---

## Exercise 2: Message Ordering

### Scenario
Producer sends these events in order:
```
1. User 100 signs up
2. User 200 signs up
3. User 100 updates profile
4. User 200 makes purchase
5. User 100 makes purchase
```

Topic has 3 partitions, keyed by user_id.

### Questions

1. Which partition does each event go to? (Assume hash(100) % 3 = 1, hash(200) % 3 = 2)

2. Within each partition, what is the order?

3. If consumed by multiple consumers, can you guarantee:
   - All User 100 events processed in order? Why?
   - Event 1 processed before event 2? Why?

---

## Exercise 3: Consumer Offset Management

### Scenario
Consumer is processing messages from partition 0:
```
Offset: 0    1    2    3    4    5
Event:  A    B    C    D    E    F
```

Consumer commits offset every 5 messages or 10 seconds.

### Timeline
```
T=0:  Consumer starts at offset 0
T=1:  Processes A (offset 0)
T=2:  Processes B (offset 1)
T=3:  Processes C (offset 2)
T=4:  Consumer CRASHES
T=5:  Consumer restarts
```

### Questions

1. What offset does the consumer resume from?
2. Which messages are reprocessed?
3. How would you prevent this duplicate processing?
4. What are the tradeoffs of committing more frequently?

---

## Exercise 4: Producer Acknowledgments

### Scenario
Producer sends message to a topic with replication factor 3.

### Questions

Compare these acks settings:

| acks | What it means | Durability | Latency |
|------|---------------|------------|---------|
| 0 | ? | ? | ? |
| 1 | ? | ? | ? |
| all | ? | ? | ? |

When would you use each setting?

---

## Exercise 5: Retention and Compaction

### Scenario A: Time-based retention
Topic configured with:
- retention.ms = 7 days
- retention.bytes = unlimited

Messages:
```
Day 1: 100 messages
Day 5: 200 messages
Day 8: 50 messages
Day 10: (now)
```

**Question:** Which messages are available to consume?

### Scenario B: Log compaction
Topic configured with:
- cleanup.policy = compact
- Key-value messages

Messages over time:
```
1. (user:100, {name: "Alice"})
2. (user:200, {name: "Bob"})
3. (user:100, {name: "Alice Smith"})  <- update
4. (user:300, {name: "Carol"})
5. (user:200, null)  <- tombstone (delete)
```

**Question:** After compaction, what remains?

---

## Exercise 6: Exactly-Once Semantics

### Scenario
You're building a payment processing system:
```
Input: payment-requests topic
Output: payment-results topic
Side effect: Update account balance in database
```

### Questions

1. What can go wrong with at-least-once processing?

2. Draw a sequence diagram showing duplicate payment scenario.

3. How would you achieve exactly-once processing?
   - Within Kafka only
   - With external database

4. What is the performance impact?

---

## Exercise 7: Consumer Lag Monitoring

### Scenario
Topic "orders" has 3 partitions.

Current state:
```
Partition 0: Latest offset = 1000, Consumer offset = 950
Partition 1: Latest offset = 800, Consumer offset = 800
Partition 2: Latest offset = 1200, Consumer offset = 900
```

Producer rate: 100 messages/second (evenly distributed)
Consumer rate: 80 messages/second (evenly distributed)

### Questions

1. What is the total consumer lag?
2. At current rates, how long until P0 catches up?
3. What's the lag growth rate?
4. What actions would you take?

---

## Exercise 8: Kafka Transactions

### Scenario
Microservice reads from "input-topic", processes, writes to "output-topic".

```python
consumer = KafkaConsumer("input-topic", group_id="my-group")
producer = KafkaProducer(transactional_id="my-tx")

producer.init_transactions()

for message in consumer:
    producer.begin_transaction()
    try:
        result = process(message)
        producer.send("output-topic", result)
        producer.send_offsets_to_transaction(
            {TopicPartition("input-topic", message.partition): message.offset + 1},
            "my-group"
        )
        producer.commit_transaction()
    except:
        producer.abort_transaction()
```

### Questions

1. Why is `send_offsets_to_transaction` needed?
2. What happens if the service crashes after `send()` but before `commit_transaction()`?
3. What guarantees does this provide?
4. What are the performance implications?

---

## Exercise 9: Design a Kafka Topic Schema

### Scenario
Design topics for an e-commerce event stream.

Events to capture:
- User browses product
- User adds to cart
- User removes from cart
- User starts checkout
- User completes order
- Order is shipped
- Order is delivered

### Questions

1. How many topics would you create? Why?
2. What would be the key for each topic?
3. Draw the partition layout.
4. Define the schema for one event type.
5. How would you handle schema evolution?

---

## Solutions

### Exercise 3 Solution

```
1. Consumer resumes from offset 0 (last committed)

2. Messages A, B, C are reprocessed (duplicates!)

3. Prevention strategies:
   a. Commit after each message (high overhead)
   b. Idempotent processing (dedup by message_id)
   c. Store offset with processing result in same transaction

4. Frequent commit tradeoffs:
   + Less reprocessing on crash
   - More overhead (Kafka API calls)
   - Slower throughput
```

### Exercise 5B Solution

```
After compaction:
1. (user:100, {name: "Alice Smith"})  <- latest for key user:100
2. (user:300, {name: "Carol"})        <- only entry for user:300
Note: user:200 deleted (tombstone removes it)

Compaction keeps only the LATEST value for each key.
```

### Exercise 7 Solution

```
1. Total lag = (1000-950) + (800-800) + (1200-900) = 50 + 0 + 300 = 350 messages

2. P0 lag: 50 messages
   Producer adds: 100/3 ≈ 33 msg/sec to P0
   Consumer processes: 80/3 ≈ 27 msg/sec from P0
   Net lag increase: 33 - 27 = 6 msg/sec
   P0 will NEVER catch up at this rate!

3. Total lag growth: 100 - 80 = 20 msg/sec
   Lag will grow indefinitely.

4. Actions:
   - Add more consumer instances (up to partition count)
   - Increase consumer processing capacity
   - Temporarily reduce producer rate
   - Increase partition count (future prevention)
```
