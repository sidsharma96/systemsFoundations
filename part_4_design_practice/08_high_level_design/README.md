# Case Studies

Applying system design concepts to real problems. Each case study follows a structured approach.

## Industry Case Studies

Learn from how successful companies solved scaling challenges:

- **[Industry Case Studies](./industry_case_studies.md)**: Real-world lessons from WhatsApp, GitHub, Netflix, Airbnb, LinkedIn, Stripe, Uber, and Notion

---

## Interview-Style Case Studies

## Case Study 1: URL Shortener

### Requirements

**Functional**:
- Create short URL from long URL
- Redirect short URL to original
- Custom short URLs (optional)
- Analytics (optional)

**Non-Functional**:
- 100M URLs created per month
- 10:1 read/write ratio
- Short URLs should be short
- High availability

### Estimation

```
Write: 100M/month = 40/sec
Read: 400/sec (10x writes)
Storage: 100M * 500 bytes = 50 GB/month
5 years: 3 TB
```

### Design

```
                      +-> Write API -> DB (writes)
User -> LB -> API ----+
                      +-> Read API -> Cache -> DB
```

**Short URL Generation**:
```
Option 1: Counter + Base62
  - Counter: 1, 2, 3, ...
  - Base62: a, b, ..., z, A, ..., Z, 0, ..., 9
  - 7 chars = 62^7 = 3.5 trillion URLs

Option 2: Hash + Collision Check
  - MD5(long_url)[:7]
  - Check if exists, if collision, try again
```

**Database Schema**:
```sql
urls:
  id: BIGINT PRIMARY KEY
  short_code: VARCHAR(10) UNIQUE INDEX
  long_url: TEXT
  created_at: TIMESTAMP
  user_id: BIGINT (optional)
```

### Deep Dive: Scaling

**Caching**: Cache popular short codes in Redis
**Partitioning**: By short_code hash
**Read replicas**: For read scaling

---

## Case Study 2: Rate Limiter

### Requirements

**Functional**:
- Limit requests per time window
- Support different limits by user/endpoint
- Return 429 when exceeded

**Non-Functional**:
- Low latency (< 1ms added)
- Distributed (multiple servers)
- Accurate (no significant over-limit)

### Algorithms

**Token Bucket**:
```
bucket_size: 10
refill_rate: 1 token/second

on request:
    if tokens > 0:
        tokens -= 1
        allow()
    else:
        reject()
```

**Sliding Window Log**:
```
Keep timestamp of each request in window
Count requests in last window
Accurate but memory-intensive
```

**Sliding Window Counter**:
```
Track count in current and previous window
Weighted average based on position in current window
Approximate but memory-efficient
```

### Design

```
User -> Rate Limiter Middleware -> API

Rate Limiter:
  1. Build key (user_id:endpoint)
  2. Check limit in Redis
  3. If under: increment, allow
  4. If over: reject with 429
```

**Redis Implementation**:
```lua
-- Sliding window with sorted set
ZADD requests <timestamp> <request_id>
ZREMRANGEBYSCORE requests 0 <now - window>
ZCARD requests
```

---

## Case Study 3: Distributed Cache

### Requirements

**Functional**:
- Get/Set/Delete operations
- TTL support
- Eviction when full

**Non-Functional**:
- Sub-millisecond latency
- Scales to petabytes
- High availability

### Design

```
                    +-> Cache Node 1
Client -> Router ---+-> Cache Node 2
                    +-> Cache Node 3

Routing: Consistent hashing
```

**Consistent Hashing**:
```
Hash(key) -> position on ring
Find first node clockwise from position
Virtual nodes for balance
```

**Data Partitioning**:
- Each key maps to one primary node
- Optional replication to next N nodes

**Handling Node Failures**:
```
Node failure detected
Requests routed to next healthy node
When node recovers, sync data
```

---

## Case Study 4: News Feed

### Requirements

**Functional**:
- Users follow other users
- Users post updates
- Feed shows posts from followed users
- Chronological (or ranked) order

**Non-Functional**:
- 100M DAU
- Feed load < 200ms
- Post visible to followers within seconds

### Design Choices

**Pull Model**:
```
On feed request:
  1. Get list of followed users
  2. Get recent posts from each
  3. Merge and sort
  4. Return top N

Problem: Slow for users following many people
```

**Push Model (Fan-out on write)**:
```
On post:
  1. Get list of followers
  2. Write post to each follower's feed
  3. Follower's feed is pre-computed

Problem: Slow for users with many followers (celebrities)
```

**Hybrid**:
```
Regular users: Push model
Celebrities (>10K followers): Pull on read
```

### Data Model

```
posts:
  id, user_id, content, created_at

follows:
  follower_id, followee_id

feeds (pre-computed):
  user_id, post_id, created_at
```

### Feed Generation

```python
def get_feed(user_id):
    # Get pre-computed feed
    posts = feed_cache.get(user_id)

    # Add posts from celebrities followed
    celebrities = get_celebrity_followees(user_id)
    for celeb in celebrities:
        posts += get_recent_posts(celeb)

    # Sort and return
    return sorted(posts, key=lambda p: p.created_at, reverse=True)[:50]
```

---

## Case Study 5: Chat System

### Requirements

**Functional**:
- 1:1 chat
- Group chat (up to 500 members)
- Online status
- Read receipts
- Message history

**Non-Functional**:
- Real-time delivery (< 500ms)
- Message ordering preserved
- Messages never lost
- Offline message support

### Architecture

```
User A <-> WebSocket Server A <-> Message Queue <-> WebSocket Server B <-> User B
               |                                          |
               +---------> Message Storage <--------------+
```

### Components

**Connection Management**:
```
User connects via WebSocket
Map: user_id -> server_id (in Redis)
Heartbeat to detect disconnection
```

**Message Delivery**:
```
1. Client sends message
2. Server validates, generates ID
3. Store message in DB
4. Lookup recipient's server
5. Route message (via queue if different server)
6. Deliver to recipient's WebSocket
7. Send acknowledgment to sender
```

**Group Chat**:
```
Small groups: Fan-out on write (push to each member)
Large groups: Pull on read (paginated history)
```

**Message Ordering**:
```
Per-chat sequence number
Client orders by sequence number
Server rejects out-of-order (retransmit)
```

---

## Practice Template

For each design problem:

1. **Clarify Requirements** (5 min)
   - Functional: What does it do?
   - Non-functional: Scale, latency, availability
   - Constraints: What's out of scope?

2. **Estimate** (5 min)
   - Users, requests, data size
   - Storage, bandwidth, servers

3. **High-Level Design** (10 min)
   - Draw components
   - Show data flow
   - Identify key decisions

4. **Deep Dive** (20 min)
   - Critical component details
   - Handle edge cases
   - Address bottlenecks

5. **Wrap Up** (5 min)
   - Trade-offs made
   - Future improvements
   - Operational concerns

## Exercises

1. **[design_exercises.md](./exercises/design_exercises.md)**: Practice design problems
