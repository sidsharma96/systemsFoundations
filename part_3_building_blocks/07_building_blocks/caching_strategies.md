# Caching Strategies

Caching stores frequently accessed data in fast storage to reduce latency and database load. Understanding caching patterns is critical for building performant systems.

## The Caching Tier

```
Client → [Cache] → [Database]
           ↑
        Fast (ms)
           ↓
        Slow (10-100ms)
```

**Common caching stores:**
- Redis: In-memory, supports data structures
- Memcached: Simple key-value, very fast
- Local memory: Application-level caching

## Cache Read Patterns

### Cache-Aside (Lazy Loading)

Application manages cache explicitly.

```
1. Client requests data
2. App checks cache
3. If HIT: Return cached data
4. If MISS:
   a. Query database
   b. Store in cache
   c. Return data
```

```python
def get_user(user_id):
    # Check cache first
    user = cache.get(f"user:{user_id}")
    if user:
        return user  # Cache hit

    # Cache miss - query database
    user = db.query("SELECT * FROM users WHERE id = ?", user_id)

    # Store in cache for next time
    cache.set(f"user:{user_id}", user, ttl=3600)
    return user
```

**Pros:**
- Only caches data that's actually requested
- Cache failure doesn't break the app

**Cons:**
- First request always hits database
- Data can become stale

### Read-Through

Cache sits in front of database, handles reads automatically.

```
1. Client requests data from cache
2. If HIT: Cache returns data
3. If MISS:
   a. Cache queries database
   b. Cache stores result
   c. Cache returns data
```

**Pros:**
- Simpler application code
- Consistent read pattern

**Cons:**
- Cache library must support this
- Less control over what gets cached

## Cache Write Patterns

### Write-Through

Write to cache AND database synchronously.

```
1. Client writes data
2. App writes to cache
3. App writes to database
4. Return success
```

```python
def update_user(user_id, data):
    # Write to database first
    db.update("UPDATE users SET ... WHERE id = ?", data, user_id)

    # Update cache
    cache.set(f"user:{user_id}", data, ttl=3600)

    return success
```

**Pros:**
- Cache always consistent with DB
- No stale reads

**Cons:**
- Higher write latency
- Writes may cache data that's never read

### Write-Behind (Write-Back)

Write to cache immediately, database asynchronously.

```
1. Client writes data
2. App writes to cache
3. Return success immediately
4. Background: Cache writes to database
```

```python
def update_user(user_id, data):
    # Write to cache only
    cache.set(f"user:{user_id}", data)

    # Queue async write to database
    write_queue.push({"table": "users", "id": user_id, "data": data})

    return success  # Return immediately

# Background worker
def process_writes():
    while True:
        write = write_queue.pop()
        db.update(write["table"], write["id"], write["data"])
```

**Pros:**
- Very low write latency
- Batching reduces DB load

**Cons:**
- Data loss risk if cache crashes
- Complexity of async processing

### Write-Around

Write directly to database, skip cache.

```
1. Client writes data
2. App writes to database only
3. Cache entry invalidated (if exists)
```

**Pros:**
- Cache not polluted with write-once data
- Simpler than write-through

**Cons:**
- Read after write causes cache miss

## Cache Invalidation

The hardest problem in caching: keeping cache consistent with source.

### Time-To-Live (TTL)

Data expires after set time.

```python
cache.set("user:123", user_data, ttl=3600)  # Expires in 1 hour
```

**Choosing TTL:**
- Short TTL (seconds): More fresh, more DB load
- Long TTL (hours): Stale data, less DB load

### Explicit Invalidation

Delete/update cache when data changes.

```python
def update_user(user_id, data):
    db.update(user)
    cache.delete(f"user:{user_id}")  # Invalidate
```

**Challenges:**
- Must track all cache keys for an entity
- Distributed systems: invalidation propagation

### Event-Driven Invalidation

Use events (Kafka, Redis Pub/Sub) to invalidate.

```
[Service A] → writes DB → publishes event → [Service B] invalidates cache
```

## Eviction Policies

When cache is full, which entries to remove?

### Least Recently Used (LRU)

Remove entry that hasn't been accessed longest.

```
Access: A, B, C, D, E (cache size = 4)

[A] [B] [C] [D]  ← Cache full
Access E:
[B] [C] [D] [E]  ← A evicted (least recently used)
Access B:
[C] [D] [E] [B]  ← B moves to end (recently used)
```

**Implementation:** Doubly-linked list + hash map

### Least Frequently Used (LFU)

Remove entry with fewest accesses.

```
Entry A: accessed 10 times
Entry B: accessed 100 times
Entry C: accessed 5 times  ← Evict this
```

**Pros:** Good for hot data with consistent access
**Cons:** New entries may be evicted immediately

### First-In-First-Out (FIFO)

Simple queue, remove oldest entry.

**Pros:** Simple, predictable
**Cons:** Doesn't consider access patterns

### Random

Randomly evict an entry.

**Pros:** Simple, no tracking overhead
**Cons:** May evict hot data

## Caching Patterns for Specific Scenarios

### Database Query Results

```python
def get_users_by_company(company_id):
    cache_key = f"company_users:{company_id}"
    users = cache.get(cache_key)
    if users:
        return users

    users = db.query("SELECT * FROM users WHERE company_id = ?", company_id)
    cache.set(cache_key, users, ttl=300)
    return users
```

**Invalidation:** When any user in company changes, invalidate key.

### Computed/Aggregated Data

```python
def get_dashboard_stats():
    cache_key = "dashboard_stats"
    stats = cache.get(cache_key)
    if stats:
        return stats

    # Expensive computation
    stats = {
        "total_users": db.count("users"),
        "active_sessions": db.count("sessions WHERE active = true"),
        "revenue_today": db.sum("orders WHERE date = today()")
    }
    cache.set(cache_key, stats, ttl=60)  # Short TTL for freshness
    return stats
```

### Session Data

```python
def get_session(session_id):
    return cache.get(f"session:{session_id}")

def create_session(user_id):
    session_id = generate_uuid()
    session_data = {"user_id": user_id, "created_at": now()}
    cache.set(f"session:{session_id}", session_data, ttl=86400)  # 24 hours
    return session_id
```

## Caching Anti-Patterns

### Cache Stampede

Many requests hit cache miss simultaneously.

```
Cache expires
100 requests arrive
All 100 query database simultaneously!
```

**Solutions:**

1. **Locking:** Only one request queries DB
```python
def get_data(key):
    data = cache.get(key)
    if data:
        return data

    if cache.acquire_lock(f"lock:{key}"):
        data = db.query(...)
        cache.set(key, data)
        cache.release_lock(f"lock:{key}")
        return data
    else:
        # Wait for lock holder to populate cache
        time.sleep(0.1)
        return get_data(key)  # Retry
```

2. **Early expiration:** Refresh before TTL
```python
def get_data(key):
    data, expiry = cache.get_with_expiry(key)
    if expiry - now() < 60:  # Less than 1 minute left
        refresh_in_background(key)  # Async refresh
    return data
```

### Cache Penetration

Queries for non-existent data always miss.

```
get_user(999999999)  # User doesn't exist
→ Cache miss
→ DB returns nothing
→ Nothing cached
→ Next request: same thing!
```

**Solutions:**

1. **Cache negative results:**
```python
def get_user(user_id):
    data = cache.get(f"user:{user_id}")
    if data == "NULL":
        return None  # Cached non-existence
    if data:
        return data

    user = db.query(...)
    if user:
        cache.set(f"user:{user_id}", user)
    else:
        cache.set(f"user:{user_id}", "NULL", ttl=60)  # Short TTL
    return user
```

2. **Bloom filter:** Check if key possibly exists before querying

### Over-Caching

Caching everything, including rarely-accessed data.

**Result:** Cache fills with cold data, hot data gets evicted

**Solution:** Only cache data with high read:write ratio

## Distributed Caching Considerations

### Consistency

With multiple cache nodes:
- Client A writes to node 1
- Client B reads from node 2 (stale data!)

**Solutions:**
- Consistent hashing: Same key always on same node
- Cache replication: Write to all nodes
- Accept eventual consistency

### Cache Warmup

New/restarted cache is empty, causing stampede.

**Solutions:**
- Pre-populate from database
- Gradually shift traffic to new cache
- Replicate from existing cache

## Monitoring Metrics

- **Hit rate:** hits / (hits + misses)
- **Memory usage:** Track to avoid OOM
- **Eviction rate:** High rate = cache too small
- **Latency:** P50, P99 for cache operations

## References

- "Caching Strategies" - AWS Whitepaper
- Redis Documentation
- "Scaling Memcache at Facebook" - Nishtala et al.
