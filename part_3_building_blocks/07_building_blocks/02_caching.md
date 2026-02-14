# Building Block 02: Caching

## What It Is

Caching stores copies of frequently accessed data in **faster storage** (memory vs disk, local vs remote, edge vs origin) to reduce latency and backend load. It is the single most impactful optimization in system design -- a well-placed cache can reduce latency from 50ms to <1ms and cut database load by 90%+.

Every layer of a modern system has a cache. CPUs have L1/L2/L3 caches. Operating systems cache disk pages in memory. Databases maintain buffer pools. Applications use Redis or Memcached. CDNs cache content at the edge. Browsers cache HTTP responses. The principles are the same at every layer: **store recently or frequently used data closer to where it's needed, and manage the inevitable staleness that results**.

The fundamental trade-off of caching is **freshness vs performance**. Perfectly fresh data means no cache (every read goes to the source). Perfect performance means aggressive caching (reads never reach the source, but data may be stale). Every caching decision lives somewhere on this spectrum.

---

## When to Use It

| Scenario | Why Caching Helps | Example |
|----------|------------------|---------|
| Read-heavy workloads (read:write > 10:1) | Absorbs repeated reads, shields database | User profiles, product catalogs |
| Expensive computations that are reusable | Amortize computation cost across requests | ML feature calculations, aggregation queries |
| Data that tolerates staleness | Bounded inconsistency is acceptable | Timelines, recommendation feeds |
| Hot-spot mitigation | Prevents single keys from overwhelming storage | Celebrity tweets, flash sale items, viral content |
| Session storage | Fast read/write for ephemeral user state | Auth tokens, shopping carts, form state |
| Configuration / feature flags | Rarely changes, read on every request | Feature flag evaluations, A/B test assignments |
| API response caching | Identical requests from many users | Public API responses, GraphQL query results |

### When NOT to Cache

- **Write-heavy workloads**: If write:read ratio is close to 1:1, caching adds complexity without benefit. Every write invalidates the cache.
- **Highly personalized data with low reuse**: If every user's data is unique and rarely re-read, the cache just churns.
- **Data requiring strict consistency**: Financial balances, inventory counts during checkout -- caching adds dangerous staleness.
- **Large, infrequently accessed datasets**: Caching a 500GB dataset that's scanned once is waste. Cache working set, not everything.

---

## How It Works

### Cache Hierarchy

Every production system has multiple cache layers. Each layer absorbs a fraction of traffic, so the layers behind it see progressively less load.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        Cache Hierarchy                                  │
│                                                                         │
│  Browser Cache    CDN Edge     App Cache      DB Query Cache   Storage  │
│  (HTTP cache)     (Cloudflare) (Redis)        (Buffer pool)    (Disk)   │
│                                                                         │
│     ~0ms           ~5ms          ~1ms            ~10ms          ~50ms   │
│                                                                         │
│  ┌──────┐      ┌──────┐      ┌──────┐        ┌──────┐      ┌──────┐   │
│  │ 60%  │─miss→│ 25%  │─miss→│ 10%  │──miss─→│  4%  │─miss→│  1%  │   │
│  │ hits │      │ hits │      │ hits │        │ hits │      │ reads│   │
│  └──────┘      └──────┘      └──────┘        └──────┘      └──────┘   │
│                                                                         │
│  Of 1M requests, only ~10K actually reach disk storage                  │
└─────────────────────────────────────────────────────────────────────────┘
```

Each layer has different characteristics:

| Layer | Capacity | Latency | Shared? | Invalidation |
|-------|----------|---------|---------|-------------|
| Browser cache | ~100MB | 0ms | Per-user | `Cache-Control` headers |
| CDN edge | ~TB per PoP | 1-10ms | Per-region | TTL, purge API |
| Local app cache | ~1GB per instance | <0.1ms | Per-instance | Process restart, TTL |
| Distributed cache (Redis) | ~100GB-1TB | 0.5-2ms | Global | Explicit delete, TTL |
| DB buffer pool | ~GB (configured) | ~0.1ms | Per-DB instance | LRU/Clock eviction |

### Read Patterns

#### Cache-Aside (Lazy Loading)

The application manages the cache explicitly. On read: check cache first, on miss read from database, then populate cache. This is the **most common pattern** in production systems.

```python
def get_user(user_id: str) -> User:
    # 1. Check cache
    cached = redis.get(f"user:{user_id}")
    if cached:
        return deserialize(cached)  # Cache HIT

    # 2. Cache MISS — read from database
    user = db.query("SELECT * FROM users WHERE id = %s", user_id)

    # 3. Populate cache for next time
    redis.setex(f"user:{user_id}", ttl=3600, value=serialize(user))

    return user
```

```mermaid
sequenceDiagram
    participant App
    participant Cache
    participant DB

    App->>Cache: GET user:123
    alt Cache HIT
        Cache-->>App: user data
    else Cache MISS
        Cache-->>App: null
        App->>DB: SELECT * FROM users WHERE id=123
        DB-->>App: user data
        App->>Cache: SET user:123 (TTL 1h)
        Cache-->>App: OK
    end
```

**Pros**:
- Only caches data that is actually requested (no wasted memory)
- Cache failure is non-fatal -- reads fall through to database
- Simple to implement and reason about

**Cons**:
- First request for any key is always slow (cache miss + DB read + cache write)
- Data can become stale (cache holds old value until TTL expires or explicit invalidation)
- "Cache stampede" risk when popular keys expire (see thundering herd section below)

#### Read-Through

The cache itself handles database reads on miss. The application only talks to the cache -- the cache library transparently fetches from the source on miss.

```python
# Read-through: cache handles DB fetch internally
# Application code is simpler
def get_user(user_id: str) -> User:
    # Cache automatically fetches from DB on miss
    return cache.get(f"user:{user_id}", loader=lambda: db.get_user(user_id))
```

```mermaid
sequenceDiagram
    participant App
    participant Cache
    participant DB

    App->>Cache: GET user:123
    alt Cache HIT
        Cache-->>App: user data
    else Cache MISS
        Cache->>DB: SELECT * FROM users WHERE id=123
        DB-->>Cache: user data
        Note over Cache: Stores in cache
        Cache-->>App: user data
    end
```

**Pros**: Simpler application code -- no cache management logic scattered through the app.
**Cons**: Cache library must support it. Tighter coupling between cache and database. Less flexibility per-caller.

**Used by**: Guava `LoadingCache` in Java, Caffeine's `CacheLoader`, NCache read-through provider.

#### Refresh-Ahead (Predictive Refresh)

Proactively refresh entries **before** TTL expires. When a key is accessed and its remaining TTL is below a threshold, trigger an async background refresh. The current (still valid) value is returned immediately while the refresh happens in the background.

**Pros**: Eliminates cache misses for popular keys. Users always get fast responses.
**Cons**: Wastes resources refreshing data that may not be accessed again. More complex to implement.

**Used by**: Amazon ElastiCache with lazy-loading + TTL thresholds, Caffeine's `refreshAfterWrite`.

---

### Write Patterns

#### Write-Through

Write to cache **and** database synchronously. The cache is always consistent with the database.

```python
def update_user(user_id: str, data: dict):
    # Write to both cache and DB
    db.execute("UPDATE users SET ... WHERE id = %s", user_id, data)
    redis.setex(f"user:{user_id}", ttl=3600, value=serialize(data))
```

```mermaid
sequenceDiagram
    participant App
    participant Cache
    participant DB

    App->>Cache: SET user:123
    App->>DB: UPDATE users SET ...
    Note over App: Both must succeed
    DB-->>App: OK
    Cache-->>App: OK
```

**Pros**: Cache is always fresh immediately after writes.
**Cons**: Higher write latency (two writes per operation). If DB write fails after cache write, inconsistency. Should wrap in a transaction or write DB first, then cache.

#### Write-Behind (Write-Back)

Write to cache immediately, asynchronously flush to database. The cache acts as a write buffer.

```
Write request
    │
    ▼
┌────────┐     async      ┌────────────┐
│  Cache  │───(batched)───→│  Database   │
│ (Redis) │               │ (PostgreSQL)│
└────────┘               └────────────┘
    │
    ▼
Response to client (fast -- only waited for cache write)
```

**Pros**: Very low write latency. Can batch writes to database for efficiency.
**Cons**: **Data loss risk** if cache crashes before flushing. Complexity in ensuring flush ordering and handling flush failures.

**Used by**: CPU write-back caches, Linux page cache (`dirty pages` flushed by `pdflush`), some application-level buffering systems.

#### Write-Around

Write directly to the database, do **not** update the cache. Optionally invalidate (delete) the cache key so the next read fetches fresh data.

```python
def update_user(user_id: str, data: dict):
    # Write to DB only
    db.execute("UPDATE users SET ... WHERE id = %s", user_id, data)
    # Invalidate cache — next read will repopulate via cache-aside
    redis.delete(f"user:{user_id}")
```

**Pros**: Avoids cache pollution with data that may not be read soon. Simple.
**Cons**: Next read is a cache miss (higher latency). Good for write-once or write-rarely data.

**Best for**: Infrequently read data, large objects that shouldn't consume cache memory, append-heavy workloads (logs, events).

---

### Write Pattern Comparison

| Pattern | Write Latency | Read Latency | Consistency | Data Loss Risk |
|---------|--------------|-------------|-------------|----------------|
| Write-Through | High (2 writes) | Low (cache hit) | Strong | None |
| Write-Behind | Low (cache only) | Low (cache hit) | Eventual | **Yes** (cache crash) |
| Write-Around | Medium (DB only) | First read slow | Eventual | None |

---

### Eviction Policies

When cache memory is full, which entries should be removed?

| Policy | How It Works | Pros | Cons | Used By |
|--------|-------------|------|------|---------|
| **LRU** (Least Recently Used) | Evict the entry not accessed for the longest time | Good general purpose, captures temporal locality | Doesn't account for frequency | Memcached, most app caches |
| **LFU** (Least Frequently Used) | Evict the entry accessed fewest times | Keeps genuinely popular items | Slow to adapt to changing access patterns | Redis (with `allkeys-lfu`) |
| **FIFO** (First In, First Out) | Evict oldest entry | Simplest implementation | Ignores access patterns entirely | Simple buffer caches |
| **TTL-based** | Evict entries whose time-to-live has expired | Bounded staleness guaranteed | Does not free space based on usage | All (usually combined with LRU/LFU) |
| **Random** | Evict a random entry | O(1), no bookkeeping | Can evict hot keys | CPU caches (some implementations) |

#### Redis's Approximated LRU

True LRU requires maintaining an ordered list of all keys by last access time -- O(n) memory overhead. Redis instead uses **approximated LRU**:

1. Sample `maxmemory-samples` random keys (default: 5)
2. Evict the least recently used key among the sampled keys
3. Repeat until under memory limit

```
True LRU accuracy vs Redis approximated LRU (sample size):

Accuracy ▲
   100% │ ████████████████████████  True LRU
    95% │ ████████████████████      Sample=10
    90% │ ████████████████          Sample=5 (default)
    80% │ ██████████                Sample=3
        └──────────────────────────→ Keys

Increasing sample size improves accuracy at marginal CPU cost.
Redis default (5) is "good enough" for nearly all workloads.
```

This is **O(1)** per eviction (sample constant number of keys) vs O(n) for true LRU. The approximation quality is excellent -- Redis documentation shows sample=10 is nearly indistinguishable from true LRU.

#### ARC (Adaptive Replacement Cache)

Used by database buffer pools (ZFS, PostgreSQL's clock-sweep variant). ARC maintains two LRU lists -- one for recency, one for frequency -- and dynamically adjusts the balance based on workload. This adapts to both scan-heavy and point-lookup workloads without manual tuning.

---

### Cache Invalidation

> "There are only two hard things in Computer Science: cache invalidation and naming things."
> -- Phil Karlton

Cache invalidation is the process of removing or updating stale entries. Getting this wrong means users see outdated data; getting it overly aggressive means losing the performance benefit of caching.

#### TTL-Based Invalidation

The simplest approach: every cache entry has a time-to-live. After TTL expires, the entry is removed (or marked stale).

```python
# Set with TTL of 5 minutes
redis.setex("user:123:profile", 300, serialized_data)

# Bounded staleness: data is at most 5 minutes old
```

**Trade-off**: Short TTL = fresher data but more DB load. Long TTL = fewer DB reads but staler data.

| Data Type | Typical TTL | Rationale |
|-----------|-------------|-----------|
| User session | 30 min - 24h | Security vs convenience |
| Feature flags | 10-30s | Changes need to propagate quickly |
| Product catalog | 5-15 min | Updates are infrequent |
| User profile | 1-5 min | Users expect quick updates |
| Dashboard metrics | 30-60s | Near-real-time is sufficient |
| DNS records | 300s (standard) | RFC recommendation |

#### Explicit Invalidation on Write

When data changes, immediately delete or update the cache entry.

```python
def update_user_profile(user_id: str, new_data: dict):
    # 1. Update database (source of truth)
    db.execute("UPDATE users SET ... WHERE id = %s", user_id, new_data)

    # 2. Invalidate cache (prefer delete over set to avoid race conditions)
    redis.delete(f"user:{user_id}:profile")

    # Why delete instead of set?
    # If two concurrent updates happen:
    #   Thread A: DB update (v2) → cache set (v2)
    #   Thread B: DB update (v3) → cache set (v3)
    # If Thread A's cache set happens AFTER Thread B's:
    #   DB has v3, cache has v2 — STALE!
    # With delete, the next read always fetches the latest from DB.
```

**The delete-vs-set race condition**:

```
DANGEROUS (set on write):                SAFE (delete on write):

T1: DB write v2                          T1: DB write v2
T2: DB write v3                          T2: DB write v3
T2: Cache SET v3                         T2: Cache DELETE
T1: Cache SET v2  ← STALE!              T1: Cache DELETE  ← safe (idempotent)
                                         T3: Cache MISS → reads v3 from DB ✓
Cache: v2, DB: v3 — INCONSISTENT
```

#### Event-Driven Invalidation

Use a message bus (Kafka) or Change Data Capture (CDC) to trigger cache invalidation when the database changes. Decouples the write path from invalidation.

```mermaid
flowchart LR
    A[Application] -->|write| B[Database]
    B -->|CDC / WAL| C[Kafka]
    C -->|consume| D[Cache Invalidation Service]
    D -->|delete key| E[Redis Cache]
```

**Pros**: The application doesn't need to know about caching at all. Database is the single source of truth, and changes propagate automatically.
**Cons**: Added latency (CDC has a small lag). More infrastructure to operate.

**Used by**: Debezium (CDC for PostgreSQL/MySQL) + Kafka + custom consumer that invalidates Redis keys.

#### Version-Based Invalidation

Include a version number in the cache key. When the data changes, increment the version. Old keys simply age out via TTL.

```python
# Store current version in a fast-lookup location
version = redis.get("user:123:version")  # returns "7"

# Cache key includes version
cache_key = f"user:123:v{version}:profile"
data = redis.get(cache_key)

# On update: increment version
redis.incr("user:123:version")  # now "8"
# Old key "user:123:v7:profile" naturally expires via TTL
# New reads use "user:123:v8:profile" → cache miss → fresh DB read
```

**Pros**: No explicit deletion needed. Old and new versions can coexist. Good for immutable content (build artifacts, static assets).
**Cons**: Requires an extra lookup for the version. Old keys consume memory until TTL expires.

---

## Cache Locking: Solving the Thundering Herd

This is a **must-know pattern** for staff-level interviews. When a popular cache entry expires, thousands of requests simultaneously miss the cache and all hit the database -- the classic **thundering herd** / **cache stampede** problem.

### The Problem

```
Normal operation:          Cache expiry:

Req → Cache HIT ✓         Req A → Cache MISS → DB
Req → Cache HIT ✓         Req B → Cache MISS → DB
Req → Cache HIT ✓         Req C → Cache MISS → DB
Req → Cache HIT ✓         Req D → Cache MISS → DB
                           ...
                           Req N → Cache MISS → DB

                           DB receives N simultaneous queries
                           for the SAME data → overload / crash
```

This is especially dangerous for:
- Expensive queries (aggregations, joins across large tables)
- Keys accessed at high frequency (trending content, global config)
- Cold-start scenarios (new cache, after restart)

### Solution: Cache Locking (Single-Flight / Request Coalescing)

When a cache miss occurs, the first request acquires a short-lived lock. Subsequent requests for the same key see the lock and **wait** instead of hitting the database.

**How it works**:

1. Request A arrives, cache miss on key K
2. Request A acquires a lock: `SET lock:K NX EX 5` (set-if-not-exists, 5-second expiry)
3. Request A fetches from database, writes result to cache, releases lock
4. Requests B, C, D...N arrive while A holds lock
5. They see the lock exists, so they **poll the cache key with short sleep** (or subscribe to a pub/sub notification)
6. When A writes the cached result, B through N all read it from cache without touching the database

```
Without cache locking:              With cache locking:

Cache miss on key K!                Cache miss on key K!
├── Req A → DB query                ├── Req A → acquires lock → DB query
├── Req B → DB query                ├── Req B → sees lock → waits (poll)
├── Req C → DB query                ├── Req C → sees lock → waits (poll)
├── Req D → DB query                ├── Req D → sees lock → waits (poll)
├── ... (1000 more)                 │
└── DB gets 1000+ identical         ├── Req A: writes cache, releases lock
    queries simultaneously          └── Req B,C,D → read from cache

DB load: O(N) per expiry            DB load: O(1) per expiry
```

### Implementation

```python
import time
import redis

def get_with_cache_lock(
    redis_client: redis.Redis,
    key: str,
    fetch_fn,          # callable that fetches from DB
    ttl: int = 3600,   # cache TTL in seconds
    lock_ttl: int = 10 # lock TTL (must be > DB query time)
) -> str:
    # 1. Try cache first
    value = redis_client.get(key)
    if value is not None:
        return value

    # 2. Cache miss — try to acquire lock
    lock_key = f"lock:{key}"
    acquired = redis_client.set(lock_key, "1", nx=True, ex=lock_ttl)

    if acquired:
        # 3a. We got the lock — we're responsible for fetching
        try:
            value = fetch_fn()
            redis_client.setex(key, ttl, value)
            return value
        finally:
            redis_client.delete(lock_key)
    else:
        # 3b. Someone else has the lock — wait for them
        for _ in range(lock_ttl * 10):  # poll every 100ms
            time.sleep(0.1)
            value = redis_client.get(key)
            if value is not None:
                return value

        # 4. Fallback: lock holder may have crashed
        # Fetch from DB directly (lock TTL expired)
        return fetch_fn()
```

### Implementation Considerations

- **Lock TTL must exceed DB query time**: If your query takes 3 seconds, set lock TTL to at least 5-10 seconds. Otherwise the lock expires while still fetching, and the stampede resumes.
- **Lock holder crash safety**: The `EX` (expiry) on the lock prevents permanent deadlock. If the lock holder crashes, the lock auto-expires and another request takes over.
- **Stale-while-revalidate**: As a complement, serve stale cached data while refreshing in the background. Clients get instant (slightly stale) responses while one request fetches fresh data.

### Complementary Strategy: Probabilistic Early Expiration

Instead of all requests discovering the key expired at the same instant, randomly refresh **before** TTL expires:

```python
def get_with_early_refresh(redis_client, key, fetch_fn, ttl=3600, beta=1.0):
    value, remaining_ttl = redis_client.get_with_ttl(key)

    if value is not None:
        # Probabilistic early refresh:
        # As TTL approaches 0, probability of refresh approaches 1
        # "XFetch" algorithm from Vattani et al.
        gap = ttl - remaining_ttl  # how long since cached
        if remaining_ttl - beta * gap * random.random() > 0:
            return value  # serve cached, no refresh needed
        # else: fall through to refresh

    # Fetch and cache (ideally with cache locking too)
    new_value = fetch_fn()
    redis_client.setex(key, ttl, new_value)
    return new_value
```

This **spreads out** cache refreshes over time, avoiding the cliff where all keys expire simultaneously.

Cross-reference: [[03_databases/databases|Module 03]] for database query optimization that reduces the cost of cache misses. Specifically:
- [[03_databases/01_storage_engines/storage_engines|Module 03.01 (Storage Engines)]]: The database buffer pool IS a cache — PostgreSQL's `shared_buffers` uses clock-sweep eviction, similar to application-level LRU. A cache miss that reaches the DB may still be served from the buffer pool (warm) or hit disk (cold).
- [[03_databases/03_transactions/transactions|Module 03.03 (Transactions)]]: Cache invalidation must respect transaction isolation. If a write transaction updates a row and invalidates the cache, but then rolls back, the cache is now missing a valid entry. Solution: invalidate after commit, not during the transaction. The OpenAI cache locking pattern above avoids this by using the cache as a read-through layer that re-queries after commit.
- [[03_databases/04_recovery/recovery|Module 03.04 (Recovery)]]: WAL-based replication introduces replication lag. If you invalidate the cache on primary write but the read replica hasn't caught up, re-populating the cache from a replica returns stale data. This is the "replication lag + cache invalidation" race condition — solved by reading from primary for a short window after writes.

---

## Implementation Patterns

### Redis vs Memcached

| Feature | Redis | Memcached |
|---------|-------|-----------|
| **Data structures** | Strings, lists, sets, sorted sets, hashes, streams, HyperLogLog | Strings only |
| **Persistence** | RDB snapshots + AOF (append-only file) | None |
| **Replication** | Built-in leader-follower | None (client-side) |
| **Clustering** | Redis Cluster (16384 hash slots) | Client-side consistent hashing |
| **Memory efficiency** | Higher overhead per key (~90 bytes) | Lower overhead (slab allocator) |
| **Max value size** | 512MB | 1MB (configurable) |
| **Scripting** | Lua scripting (atomic operations) | None |
| **Pub/Sub** | Built-in | None |
| **Transactions** | MULTI/EXEC (optimistic) | CAS (compare-and-swap) |
| **Threading** | Single-threaded event loop (6.0+ has I/O threads) | Multi-threaded |
| **Throughput** | ~100K-200K ops/sec (single instance) | ~200K-600K ops/sec (multi-threaded) |
| **Best for** | Feature-rich caching + data structure server | Pure high-throughput key-value caching |

**When to choose Redis**: You need data structures beyond strings (sorted sets for leaderboards, lists for queues, sets for unique counting), or you need persistence, or pub/sub.

**When to choose Memcached**: Pure caching with maximum throughput, multi-threaded performance, and you only need string key-value operations. Meta's TAO and social graph services are built on Memcached.

### Local Cache + Distributed Cache (Two-Tier)

A two-tier architecture combines the speed of in-process memory with the shared consistency of a distributed cache.

```
┌─────────────────────────────────────────────────────────┐
│                    Service Instance A                     │
│  ┌──────────────────┐                                    │
│  │  Local Cache      │ ← Sub-microsecond latency         │
│  │  (Caffeine/LRU)   │   ~100MB, per-instance            │
│  │  TTL: 10-30s      │   Inconsistent across instances   │
│  └────────┬─────────┘                                    │
│           │ miss                                         │
│           ▼                                              │
│  ┌──────────────────┐                                    │
│  │  Redis / Memcached│ ← ~1ms latency                    │
│  │  (Distributed)    │   ~100GB, shared across instances  │
│  │  TTL: 5-60 min    │   Consistent view                 │
│  └────────┬─────────┘                                    │
│           │ miss                                         │
│           ▼                                              │
│  ┌──────────────────┐                                    │
│  │  Database          │ ← ~5-50ms latency                 │
│  └──────────────────┘                                    │
└─────────────────────────────────────────────────────────┘
```

**Local cache considerations**:
- **Capacity**: Limited to JVM heap or process memory. Keep small (100MB-1GB).
- **Consistency**: Each instance has its own copy. After a write, other instances may serve stale data until local TTL expires. Use very short TTLs (10-30s) or pub/sub to broadcast invalidations.
- **Libraries**: Caffeine (Java, near-optimal eviction), `functools.lru_cache` (Python), Ristretto (Go).

**When two-tier pays off**: When you have a small number of extremely hot keys (top 1000 products, site configuration, feature flags). The local cache absorbs 80%+ of reads for those keys, and Redis handles the long tail.

### Cache Key Design

Good cache key design prevents collisions, enables efficient invalidation, and makes debugging easier.

**Best practices**:

- **Namespace by service**: `userservice:user:123` -- prevents collision across services
- **Include all query parameters**: `products:category:shoes:sort:price:page:3` -- different queries need different keys
- **Hash complex queries**: `query:sha256("SELECT ... WHERE ...")` -- SQL strings are too long for keys
- **Version on schema change**: `v2:user:123` -- deploy new schema without stale v1 data
- **Use colon as delimiter**: `user:123:profile` -- Redis convention, enables `SCAN user:*` for debugging
- **Keep keys under 100 bytes**: Shorter keys = less memory overhead across millions of entries

### Serialization

Choose based on your constraints: **MessagePack** is the most common choice for Redis (compact, fast, language-agnostic). **Protocol Buffers** if you already use gRPC. **JSON** for debugging ease at small scale. Avoid language-specific formats (Pickle, Kryo) -- they break cross-service caching and create upgrade hazards.

---

## Scale Characteristics

| Scale | Architecture | What Works | What Breaks |
|-------|-------------|-----------|-------------|
| **10 RPS** | Local in-memory cache (dict/map) | Everything | Nothing |
| **1K RPS** | Single Redis instance | Redis handles 100K+ ops/sec easily | Nothing -- Redis is far from saturated |
| **10K RPS** | Redis with read replicas | Read scaling via replicas | Hot key problem (single key getting disproportionate traffic) |
| **100K RPS** | Redis Cluster (16384 hash slots, sharded) | Horizontal write/read scaling | Cross-slot operations (`MGET` across shards), hot keys still problematic |
| **1M RPS** | Multi-tier: local cache + Redis Cluster + CDN | Each tier absorbs traffic | Cache coherence across tiers, stampede on cold start, operational complexity |

### The Hot Key Problem

A single cache key receiving disproportionate traffic. Examples: a celebrity's tweet, a flash sale product page, a viral video's metadata.

**Why it's dangerous**: Even in a Redis Cluster, a single key lives on a single shard. If 100K of your 1M RPS target the same key, that shard is overloaded while others are idle.

```
Redis Cluster with 10 shards:

Normal distribution:         Hot key problem:
┌──┐┌──┐┌──┐┌──┐┌──┐       ┌──┐┌──┐┌──┐┌──┐┌──┐
│10││10││10││10││10│       │ 1││ 1││ 1││ 1││ 1│
│K ││K ││K ││K ││K │       │K ││K ││K ││K ││K │
├──┤├──┤├──┤├──┤├──┤       ├──┤├──┤├──┤├──┤├──┤
│10││10││10││10││10│       │ 1││ 1││ 1││ 1││95│ ← hot shard
│K ││K ││K ││K ││K │       │K ││K ││K ││K ││K │
└──┘└──┘└──┘└──┘└──┘       └──┘└──┘└──┘└──┘└──┘
Total: 100K evenly          Total: 100K, one shard at 95K
```

**Solutions**:

1. **Key replication with random suffix**: Replicate the hot key across N shards by appending a random suffix. Client reads from a random replica.

```python
# Write: replicate to N shards
for i in range(N):
    redis.set(f"hot_key:{i}", value, ex=ttl)

# Read: pick a random shard
shard = random.randint(0, N - 1)
value = redis.get(f"hot_key:{shard}")
```

2. **Local cache for hot keys**: Detect hot keys (by counting access frequency) and cache them locally. The local cache absorbs the traffic before it reaches Redis.

3. **Read replicas for hot shards**: Add Redis read replicas specifically for the shard serving the hot key.

4. **Client-side tracking (Redis 6.0+)**: Redis can broadcast invalidation messages to clients that have cached a key locally, enabling safe local caching with server-assisted invalidation.

### Cold Start / Cache Warming

A new or restarted cache is empty. Without mitigation, 100% cache miss rate can overwhelm the database.

**Strategies**: Gradual traffic shift (route 1% then 10% then 100%), pre-warming (populate from known hot queries before routing traffic), snapshot restore (restore from RDB dump of previous instance), or background population (iterate known entities and seed cache).

---

## Trade-offs and Anti-patterns

### Trade-offs

| Decision | Option A | Option B | When to Choose A | When to Choose B |
|----------|----------|----------|-----------------|-----------------|
| TTL length | Short (10-60s) | Long (5-60 min) | Data changes often, freshness critical | Data changes rarely, DB load is concern |
| Cache level | Local (in-process) | Distributed (Redis) | Single-instance, microsecond latency needed | Multi-instance, consistency matters |
| Invalidation | TTL-only | Explicit delete | Simple system, bounded staleness OK | Strong consistency needed, writes frequent |
| Write pattern | Write-through | Write-around | Reads follow writes immediately | Reads are infrequent after writes |
| Serialization | JSON | Binary (Protobuf/MsgPack) | Debugging ease, small scale | Performance, large scale |

### Anti-patterns

**Caching everything**: Only cache data with high read:write ratio. Caching write-heavy data wastes memory and complicates invalidation. If a key is written as often as it's read, the cache is doing work (invalidation, serialization) without saving any DB reads.

**Ignoring cold-start**: A new or restarted cache is empty. If you route 100% of traffic immediately, the database sees the full production load. Always plan for gradual warm-up.

**TTL too long / too short**: No TTL means data never refreshes (stale forever or until manual purge). TTL too short means excessive DB load (cache churns constantly). TTL too long means users see stale data.

**Cache as primary store**: If losing the cache means losing data, it is not a cache -- it is a database without durability guarantees. If Redis is your only copy of session data, use Redis persistence (AOF with `fsync every second`) or accept session loss on failure.

**Distributed cache for local data**: If data is only needed by one service instance (compiled templates, parsed configs), a local in-process cache is faster (no network hop) and simpler.

**Not monitoring hit rate**: A cache with <80% hit rate is probably not caching the right data. Track hit rate, miss rate, and eviction rate. If miss rate is high, investigate: wrong TTL? Wrong cache key? Working set too large for cache size?

**Cache-DB race condition (double-delete problem)**: In high-concurrency scenarios, a read thread can re-populate the cache with stale data between your DB write and cache delete. Mitigation: delayed double-delete (delete cache, wait 500ms, delete again) or use event-driven invalidation via CDC.

**Megakeys**: Caching a 50MB JSON blob in Redis. Large values cause latency spikes (Redis is single-threaded -- serving one large value blocks all other operations). Break large values into smaller pieces or store in blob storage with a reference in cache.

---

## Real-World Examples

### Meta (Scaling Memcache at Facebook)

The seminal paper on caching at scale. Meta serves billions of requests per day through a Memcached-based caching layer.

Key innovations:
- **Leases**: A form of cache locking. On cache miss, the server issues a lease token. Only the holder of the lease can populate the cache. Prevents thundering herd.
- **Regional pools**: Different Memcached pools for different data types (low-churn vs high-churn). Optimizes memory allocation.
- **Multi-region invalidation**: When data changes in one region, invalidation events propagate to all regions via a dedicated invalidation pipeline (McSqueal reads MySQL replication stream).
- **Gutter pools**: When a Memcached server fails, requests go to a "gutter" pool (spare capacity) instead of hitting the database. Prevents cascade failure.

Reference: "Scaling Memcache at Facebook" (NSDI 2013)

### Netflix (EVCache)

Netflix's caching layer, built on top of Memcached.

- **Multi-region replication**: EVCache replicates data across AWS regions for disaster recovery. Writes go to all regions; reads are served locally.
- **Zone-aware**: Prefers reading from the same availability zone to minimize latency.
- **Consistent hashing with virtual nodes**: Minimizes redistribution when nodes are added/removed.
- **Used for**: User session data, personalization data (recommendations, watch history), AB test assignments.
- **Scale**: Trillions of operations per day, petabytes of data cached.

### Twitter (Timeline Caching with Fan-Out-on-Write)

Twitter precomputes user timelines and stores them in Redis.

- When a user tweets, the tweet is **fanned out** to the Redis-cached timelines of all followers.
- Each user's timeline is a Redis list (sorted by timestamp).
- On read: fetch the precomputed timeline from Redis. No expensive joins at read time.
- **Celebrity exception**: Users with millions of followers (Lady Gaga, Obama) are NOT fanned out on write (too expensive). Their tweets are merged at read time (fan-out-on-read for celebrities, fan-out-on-write for everyone else).
- **Scale**: ~300K writes/sec for tweet fan-out, ~600K reads/sec for timeline fetches.

### OpenAI (Cache Locking for PostgreSQL Protection)

At OpenAI's scale, cache expiry on popular keys causes thundering herd against PostgreSQL.

- **Cache locking** (described in detail above): First request acquires a Redis lock, fetches from PostgreSQL, populates cache. Concurrent requests wait for the cache to be populated.
- **Probabilistic early refresh**: Complementary strategy to spread out refresh times.
- **Multi-tier**: Local in-process cache (for model config, routing tables) + Redis (for user session data, API rate limit counters).

### Cloudflare (Tiered Edge Caching)

Cloudflare's CDN uses a multi-tier cache hierarchy to minimize origin load.

```
┌────────────────────────────────────────────────────────┐
│                                                        │
│   User → Edge PoP (300+ locations worldwide)           │
│              │ miss                                    │
│              ▼                                         │
│          Regional Tier (13 regional data centers)       │
│              │ miss                                    │
│          Origin Shield (1 designated PoP near origin)   │
│              │ miss                                    │
│          Customer Origin Server                         │
│                                                        │
│   Each tier absorbs misses, so the origin sees         │
│   minimal traffic — typically 90%+ reduction.          │
└────────────────────────────────────────────────────────┘
```

- **Edge**: 300+ PoPs, serves cached content with <10ms latency.
- **Regional tier**: Aggregates misses from multiple edge PoPs. Reduces origin load by preventing the same content from being fetched by every edge PoP independently.
- **Origin shield**: A single designated PoP that is the only one allowed to fetch from the customer's origin server. Collapses all misses into a single origin request.

### Discord (Lazy Member Lists + Presence Caching)

- **Member lists**: Loaded lazily -- only the visible portion of a server's member list is fetched and cached. As the user scrolls, more members are loaded.
- **Presence data** (online/idle/DND): Cached in memory on the gateway servers, propagated via a gossip protocol. Not stored in a database.
- **Message history**: Cached in memory for recently active channels. Cold channels are fetched from the database on demand.
- **Scale**: Millions of concurrent users, presence updates fanning out to servers with 100K+ members.

---

## Named Design Patterns

This building block is central to three of the seven named patterns in [[07_building_blocks/building_blocks|Module 07]]:

### Scaling Reads

Caching is **THE** primary technique for scaling reads. Before you add read replicas to your database, add a cache. A well-tuned cache with 95%+ hit rate means only 5% of reads reach the database -- often eliminating the need for read replicas entirely.

Read-scaling progression:
1. Add application-level cache (Redis) -- handles most cases
2. Add local in-process cache for hot keys -- eliminates network hop for top keys
3. Add CDN for static/semi-static content -- moves reads to the edge
4. Only then consider database read replicas -- for the remaining cache misses

### Real-Time Updates

Cache serves as the **snapshot state** in the snapshot-plus-delta pattern. When a client connects (or reconnects), it receives the full current state from cache (snapshot), then subscribes to a stream of incremental changes (deltas). The cache enables instant snapshot delivery without hitting the database.

### Dealing with Contention

Cache locking (described above) prevents thundering herd -- a form of contention where many requests compete to refresh the same cached value. By serializing the refresh through a lock, only one request does the expensive work while others wait for the result.

---

## Appears In Design Exercises

| Exercise | How Caching Is Used |
|----------|---------------------|
| [[08_high_level_design/04_twitter_timeline\|04: Twitter Timeline]] | Precomputed timeline cache (fan-out-on-write), celebrity tweet caching, hot tweet caching |
| [[08_high_level_design/06_social_graph\|06: Social Graph]] | Friend list cache, TAO-style graph cache (Meta's graph cache for social data) |
| [[08_high_level_design/11_feature_flag_system\|11: Feature Flags]] | Local SDK cache for flag evaluations, background refresh with short TTL |
| [[08_high_level_design/12_cdn_design\|12: CDN Design]] | Edge cache, tiered caching (edge / regional / origin shield), cache invalidation at global scale |
| [[08_high_level_design/13_realtime_analytics\|13: Analytics Dashboard]] | Pre-aggregated dashboard data cache, query result cache for expensive aggregations |
| [[08_high_level_design/15_ab_testing\|15: A/B Testing]] | Experiment assignment cache (deterministic hashing means assignments are cacheable) |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | Market data caching (quotes, order book snapshots), user portfolio cache |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | Cell formula result cache (invalidate on edit), document metadata cache, recently-accessed sheet cache for fast open |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery Platform]] | Restaurant menu cache (infrequent updates, high read volume), delivery ETA cache, driver location cache with short TTL |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking]] | Seat availability cache (with careful invalidation on booking), session-based hold cache |

---

## Connections

### Theory Modules

- **[[01_operating_systems/02_memory/memory|Module 01.02 (Memory)]]**: CPU caches (L1/L2/L3), TLB (translation lookaside buffer), page cache -- same hierarchy concepts, same LRU eviction, same temporal/spatial locality principles. Understanding hardware caches gives intuition for software caches.
- **[[03_databases/01_storage_engines/storage_engines|Module 03.01 (Storage Engines)]]**: Database buffer pools use the same LRU/Clock eviction algorithms as application caches. The buffer pool IS a cache -- it caches disk pages in memory.
- **[[04_distributed_systems/02_replication/replication|Module 04.02 (Replication)]]**: Cache replication (Redis leader-follower, EVCache multi-region) parallels database replication. Same trade-offs: consistency vs availability, replication lag, failover.
- **[[04_distributed_systems/03_partitioning/partitioning|Module 04.03 (Partitioning)]]**: Redis Cluster partitions data across shards using hash slots -- the same consistent hashing concepts from distributed systems theory.

### Building Blocks

- **[[07_building_blocks/06_cdns_edge|06: CDNs and Edge]]**: CDNs are a specialized cache layer at the network edge. Edge caching is caching with geographic distribution.
- **[[07_building_blocks/04_databases_at_scale|04: Databases at Scale]]**: Query cache, buffer pool, materialized views -- databases have built-in caching. Understanding database-level caching informs when application-level caching is needed.
- **[[07_building_blocks/03_message_queues|03: Message Queues]]**: Event-driven cache invalidation via Kafka/CDC. Message queues enable asynchronous, decoupled cache invalidation.
- **[[07_building_blocks/08_rate_limiting|08: Rate Limiting]]**: Rate limit counters are often stored in Redis (the same infrastructure as cache). Rate limiting and caching are complementary: caching reduces load, rate limiting caps it.

### Textbook References

- **DDIA Chapter 5 (Replication)**: Cache consistency mirrors replication consistency models. Read-your-writes consistency with caching requires careful cache invalidation on write.
- **"Scaling Memcache at Facebook" (NSDI 2013)**: The definitive paper on caching at scale. Covers leases, thundering herd, regional pools, multi-region invalidation.
- **Redis documentation**: Eviction policies, persistence options, Cluster specification. <https://redis.io/docs/>
- **"A large-scale analysis of hundreds of in-memory cache clusters at Twitter" (OSDI 2020)**: Empirical study of cache workloads, hit rates, and sizing strategies.
