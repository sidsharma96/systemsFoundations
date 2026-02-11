# Exercise: Partitioning Strategies

## Exercise 1: Choose the Right Partitioning Strategy

For each scenario, recommend a partitioning strategy and explain your reasoning.

### Scenario A: Social Media Posts
- 100M users, 10B posts
- Common queries:
  - Get all posts by user X (sorted by time)
  - Get post by ID
  - Get posts containing hashtag Y

**Questions:**
1. What should be the partition key?
2. How would you handle hashtag queries?
3. How would you handle a celebrity user with 100M followers posting?

<details>
<summary>Hints</summary>

Consider compound keys: (user_id, timestamp)
Think about local vs global secondary indexes for hashtags
Celebrity problem requires special handling (key splitting)
</details>

---

### Scenario B: Time-Series Sensor Data
- 10,000 IoT sensors
- Each reports every second
- Common queries:
  - All readings from sensor X in time range
  - Average across all sensors at time T

**Questions:**
1. Why is timestamp alone a bad partition key?
2. What compound key would you use?
3. How does this affect cross-sensor queries?

<details>
<summary>Hints</summary>

Timestamp alone = all writes to one partition
Consider (sensor_id, time_bucket)
Cross-sensor queries need scatter/gather
</details>

---

### Scenario C: E-commerce Order System
- Orders identified by order_id (UUID)
- Each order belongs to a customer
- Common queries:
  - Get order by ID
  - Get all orders for customer X
  - Get orders in status "processing"

**Questions:**
1. Should you use order_id or customer_id as partition key?
2. How would you handle status queries efficiently?
3. What's the tradeoff between these approaches?

---

## Exercise 2: Hot Spot Analysis

Given this access pattern, identify and solve the hot spot:

```
Partition layout (hash by user_id):
P0: users 1-1000      (10% of reads)
P1: users 1001-2000   (10% of reads)
P2: users 2001-3000   (10% of reads)
P3: users 3001-4000   (70% of reads)  <- User 3500 is a celebrity
```

**Questions:**
1. What's causing the hot spot?
2. Propose two different solutions
3. What are the tradeoffs of each solution?

---

## Exercise 3: Secondary Index Design

You're building a product catalog with these access patterns:
- Get product by ID (most common)
- Search products by category
- Search products by price range
- Search products by brand

**Design questions:**
1. Draw the data layout for document-partitioned indexes
2. Draw the data layout for term-partitioned indexes
3. Which queries benefit from which index type?
4. What's the write amplification for each approach?

---

## Exercise 4: Rebalancing Scenarios

### Scenario: Adding a Node

Current state: 3 nodes, 12 partitions, fixed partitioning

```
Node A: P0, P1, P2, P3
Node B: P4, P5, P6, P7
Node C: P8, P9, P10, P11
```

**Questions:**
1. Node D is added. Show the new partition assignment.
2. How many partitions need to move?
3. What's the data movement as a percentage of total data?
4. Compare this to hash(key) mod N approach.

### Scenario: Node Failure

Node B fails permanently.

**Questions:**
1. How should partitions be redistributed?
2. What happens if partitions were also replicated?
3. How would you prioritize which partitions to restore first?

---

## Exercise 5: Request Routing

Design request routing for a 5-node cluster with 20 partitions.

```
Partitions 0-3:   Node 1
Partitions 4-7:   Node 2
Partitions 8-11:  Node 3
Partitions 12-15: Node 4
Partitions 16-19: Node 5
```

**Questions:**
1. Draw the routing layer architecture
2. How does a client find partition 13?
3. Node 4 fails. How is this detected and handled?
4. Partition 10 moves from Node 3 to Node 1. How do clients learn this?

---

## Exercise 6: Calculating Partition Sizes

Given:
- Total data: 10 TB
- Expected growth: 2x per year
- Rebalancing should move < 10% of data when adding a node

**Questions:**
1. How many partitions should you create initially?
2. What's the maximum cluster size you can grow to?
3. What's the partition size at year 0? Year 3?

---

## Solutions Approach

### Exercise 1A Solution Sketch

```
Partition key: user_id (hash)
Clustering key: timestamp (sorted)

Table: posts (
  user_id      -- partition key
  timestamp    -- clustering key
  post_id
  content
)

Hashtag index: Global (term-partitioned)
  hashtag -> [post_id, post_id, ...]

Celebrity handling:
  - Detect hot keys (> N writes/second)
  - Add random suffix: user_123 -> user_123_0 through user_123_99
  - Reads aggregate all 100 shards
```
