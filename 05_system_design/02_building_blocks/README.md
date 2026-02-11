# Building Blocks

Large systems are composed of common building blocks. Understanding these components and when to use them is essential for system design.

## Learning Objectives

After completing this section, you will be able to:

1. Explain the purpose and tradeoffs of each building block
2. Choose appropriate components for given requirements
3. Understand how components interact in a system

## Load Balancers

**Purpose**: Distribute traffic across multiple servers

```
                   +-> Server 1
Client -> LB ------+-> Server 2
                   +-> Server 3
```

### Algorithms

| Algorithm | Description | Use Case |
|-----------|-------------|----------|
| Round Robin | Rotate through servers | Equal capacity servers |
| Weighted Round Robin | Proportional to weight | Different capacity |
| Least Connections | Send to least busy | Varying request durations |
| IP Hash | Consistent by client IP | Session affinity |
| Consistent Hash | Stable mapping | Cache servers |

### Layer 4 vs Layer 7

**Layer 4 (TCP)**:
- Routes based on IP and port
- Lower latency, higher throughput
- No application awareness

**Layer 7 (HTTP)**:
- Routes based on URL, headers, cookies
- Can modify requests
- Enables smarter routing

### Health Checks

```
Active: LB periodically pings servers
Passive: LB monitors response success

Unhealthy server:
1. Remove from rotation
2. Continue health checks
3. Re-add when healthy
```

## Caches

**Purpose**: Store frequently accessed data in fast storage

### Cache Levels

```
Browser Cache -> CDN -> App Cache -> DB Cache -> DB
```

### Caching Strategies

**Cache-Aside (Lazy Loading)**:
```python
def get(key):
    value = cache.get(key)
    if value is None:
        value = db.get(key)
        cache.set(key, value)
    return value
```

**Write-Through**:
```python
def set(key, value):
    cache.set(key, value)
    db.set(key, value)
```

**Write-Behind (Write-Back)**:
```python
def set(key, value):
    cache.set(key, value)
    queue.add(key)  # async write to DB
```

### Cache Eviction

| Policy | Description |
|--------|-------------|
| LRU | Evict least recently used |
| LFU | Evict least frequently used |
| FIFO | Evict oldest |
| TTL | Evict after time expires |

### Cache Invalidation

```
Problem: Cache becomes stale

Solutions:
1. TTL: Acceptable staleness
2. Explicit invalidation: On write, delete cache
3. Event-driven: Pub/sub for changes
```

## Message Queues

**Purpose**: Decouple producers and consumers, handle load spikes

```
Producer -> [Queue] -> Consumer(s)
```

### Two Categories

**Traditional Message Brokers** (RabbitMQ, ActiveMQ):
- Messages deleted after acknowledgment
- Routing flexibility (exchanges, bindings)
- At-least-once or at-most-once delivery

**Log-Based Message Brokers** (Kafka, Kinesis):
- Messages retained for days/weeks (replayable)
- Consumer tracks offset
- High throughput, partition-based parallelism

### Patterns

**Point-to-Point**: One consumer gets each message
```
Producer -> [Queue] -> Consumer (one of many)
```

**Publish-Subscribe**: All subscribers get each message
```
Publisher -> [Topic] -> Subscriber 1
                    -> Subscriber 2
```

**Consumer Groups** (Kafka): Each group gets all messages, within group load is balanced
```
Topic -> Consumer Group A -> Consumer 1 (partitions 0-2)
                          -> Consumer 2 (partitions 3-5)
      -> Consumer Group B -> Consumer 3 (all partitions)
```

### Guarantees

| Guarantee | Description |
|-----------|-------------|
| At-most-once | May lose messages |
| At-least-once | May duplicate messages |
| Exactly-once | Hardest, requires dedup |

### Use Cases

1. **Task queues**: Background job processing
2. **Event streaming**: Real-time analytics
3. **Load leveling**: Handle traffic spikes
4. **Decoupling**: Independent scaling
5. **Change Data Capture**: Sync databases to other systems
6. **Event Sourcing**: Store events as source of truth

> **Deep Dive**: See [Stream Processing](../../04_distributed_systems/06_stream_processing/) for Kafka architecture, CDC, and event sourcing patterns.

## CDN (Content Delivery Network)

**Purpose**: Serve content from geographically close servers

```
User -> Closest Edge Server -> (cache miss) -> Origin

Benefits:
- Lower latency (closer server)
- Reduced origin load
- DDoS protection
```

### CDN Patterns

**Pull**: CDN fetches from origin on miss
**Push**: Origin uploads to CDN proactively

### Caching Rules

```
Static content: Long TTL (days/years)
  - Images, CSS, JS
  - Version with hash in filename

Dynamic content: Short/no TTL
  - API responses
  - Personalized content
```

## Databases

### SQL (Relational)

**Strengths**:
- ACID transactions
- Complex queries (joins)
- Well-understood

**Limitations**:
- Horizontal scaling is hard
- Schema changes can be painful

**Examples**: PostgreSQL, MySQL

### NoSQL Types

**Document** (MongoDB, CouchDB):
- Flexible schema
- Nested data
- Good for: Content, catalogs

**Key-Value** (Redis, DynamoDB):
- Simple, fast
- Limited querying
- Good for: Sessions, caching

**Column-Family** (Cassandra, HBase):
- Wide rows
- Write-optimized
- Good for: Time series, logs

**Graph** (Neo4j):
- Relationships first-class
- Traversal queries
- Good for: Social networks, recommendations

### Database Scaling

**Read replicas**: Scale reads
**Sharding**: Scale writes and storage
**Caching**: Reduce database load

## Search Systems

**Purpose**: Full-text search, faceted navigation

**Architecture**:
```
Application -> Search Index <- Indexer <- Database
```

**Key Concepts**:
- Inverted index: word -> document list
- Relevance scoring (TF-IDF, BM25)
- Analyzers (tokenization, stemming)

**Examples**: Elasticsearch, Solr, Algolia

## Putting It Together

### Typical Web Architecture

```
                      +-> CDN (static)
                      |
Users -> DNS -> LB ---+-> Web Servers -> Cache -> DB
                      |       |
                      |       +-> Queue -> Workers
                      |
                      +-> API Servers -> Cache -> DB
```

### Checklist for Building Blocks

1. **Need low latency?** -> Add caching
2. **Need to scale reads?** -> Read replicas, CDN
3. **Need to scale writes?** -> Sharding, async processing
4. **Need decoupling?** -> Message queues
5. **Need search?** -> Search system
6. **Need high availability?** -> Redundancy at every layer

## Deep Dive Topics

For in-depth coverage of specific building blocks:

- **[Load Balancing Deep Dive](./load_balancing_deep_dive.md)**: L4 vs L7, algorithms, health checks, real-world patterns
- **[Caching Strategies](./caching_strategies.md)**: Read/write patterns, eviction policies, distributed caching, anti-patterns
- **[Rate Limiting](./rate_limiting.md)**: Token bucket, sliding window, load shedding, distributed rate limiting

## Exercises

1. **[building_blocks_practice.md](./exercises/building_blocks_practice.md)**: Choose components for scenarios
