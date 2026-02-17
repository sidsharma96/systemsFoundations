# Design: Write-Through Cache

## Brief

A write-through cache intercepts all reads and writes, serving reads from cache and propagating writes to both the cache and the backing store synchronously. Unlike cache-aside (where the application manages cache and store separately), a write-through cache provides a unified interface --- the caller reads and writes to the cache, and the cache handles persistence transparently. It guarantees that the cache is never stale (writes update both simultaneously), at the cost of higher write latency. Amazon DynamoDB Accelerator (DAX), NCache, and custom application-level caching layers use this pattern.

## Requirements

### Functional

1. `get(key)` returns value: check cache first, fallback to backing store, populate cache on miss
2. `put(key, value)` returns success: write to cache AND backing store atomically (both succeed or operation fails)
3. `delete(key)` returns success: remove from cache AND backing store
4. Support TTL-based expiration (even though cache is always consistent, memory is bounded)
5. Support eviction when cache reaches capacity (LRU, LFU, or configurable)
6. Support batch operations: `multi_get(keys)`, `multi_put(entries)`

### Non-Functional

- **Read latency**: <1ms (cache hit), <10ms (cache miss + backing store read + cache populate)
- **Write latency**: dominated by backing store latency (cache write adds <0.5ms)
- **Consistency**: strong consistency between cache and store (no stale reads)
- **Thread-safe**: concurrent reads and writes to the same key must be serialized
- **Bounded memory**: configurable max cache size with eviction
- **Observable**: hit rate, miss rate, eviction rate, write latency, backing store latency

## API Design

Think about: What interface would consumers of this component use?

- Does the cache expose a simple `get`/`put`/`delete` interface identical to a key-value store?
- How does the caller configure the backing store? (Inject a storage adapter? Provide read/write lambdas?)
- How does the caller handle write failures? (If the backing store rejects the write, is the cache also rolled back?)
- Should the cache support `get_or_load(key, loader_fn)` for cache-aside compatibility?
- How do you expose cache statistics? (Hit rate, miss rate, eviction count, sizes)

**Interviewer follow-up**: "Write-through guarantees consistency but adds latency to every write. Write-behind (write to cache, async flush to store) reduces write latency but sacrifices consistency. When would you choose each?"

## Data Model

Think about: What internal state does this component maintain?

- What does a cache entry look like? (`key`, `value`, `created_at`, `last_accessed_at`, `ttl`, `size_bytes`)
- How do you implement LRU eviction? (Doubly linked list + hash map? Built-in like `LinkedHashMap`?)
- How do you track cache size? (Entry count? Byte size? Both with configurable limit?)
- How do you handle the "write to cache + write to store" atomically? (Lock per key? Transaction? Two-phase with rollback?)
- What metadata do you maintain for observability? (Counters for hits, misses, evictions, write-throughs)

**Interviewer follow-up**: "Your cache has 10 million entries. You need to evict the least recently used one. How do you do this in O(1)? Describe the data structure."

## Key Algorithms

Think about: What are the core operations?

1. **Read path**: Hash key -> check cache map -> if hit: update LRU position, return value -> if miss: read from backing store -> insert into cache (may trigger eviction) -> return value.

2. **Write path**: Hash key -> acquire per-key lock -> write to backing store -> if success: write to cache (may trigger eviction) -> release lock. If backing store fails: don't update cache, return error.

3. **LRU eviction**: Doubly linked list tracks access order. Hash map provides O(1) lookup. On access: move node to head. On eviction: remove tail. On insert when full: evict tail, then insert at head. Total: O(1) for all operations.

4. **Concurrent read-write to same key**: Reader reads stale cache while writer is updating backing store. How do you prevent this? (Read-write lock per key? Pessimistic lock during write? Optimistic with version check?)

5. **Write coalescing**: Multiple concurrent writes to the same key. Rather than serializing N writes to the backing store, coalesce them --- only the last value needs to be persisted. When is this safe?

**Interviewer follow-up**: "LRU is the default, but for some access patterns LFU (Least Frequently Used) is better. When? What data structure does LFU require? What does Redis use?" (Answer: Redis uses an approximated LFU with a logarithmic counter + decay.)

## Failure Scenarios

Think about: What can go wrong?

1. **Backing store is down**: Reads can still be served from cache (degraded mode). Writes fail. Should the cache accept writes optimistically and flush later (becoming write-behind)? Or fail the write?
2. **Cache and store diverge**: Write succeeds in cache but fails in store (network timeout after store committed). Now cache has data that the store doesn't, or vice versa. How do you reconcile?
3. **Thundering herd on cache miss**: 1,000 requests for the same uncached key arrive simultaneously. Without protection, 1,000 backing store reads fire. With "single-flight" or "cache stampede prevention," only one reads and the rest wait.
4. **Eviction under write pressure**: Heavy writes fill the cache. Eviction runs constantly. Hot read keys are evicted because new write keys take their space. Read hit rate collapses.
5. **Memory estimation**: Value sizes vary wildly (1 KB to 1 MB). Entry count limit doesn't bound memory. Byte-size limit requires tracking value sizes and is more complex.

**Interviewer follow-up**: "Google's Singleflight pattern prevents thundering herd on cache miss. How does it work? What's the data structure? What happens if the single in-flight request fails --- do all waiters get the error?"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Write-through is a consistency vs latency trade-off**: Write-through guarantees the cache is never stale --- every write updates both cache and store synchronously. The cost is that write latency equals backing-store latency (typically 5--50ms for a database write). Write-behind reduces latency by buffering writes, but introduces a window where cache and store diverge, and risks data loss if the cache crashes before flushing. The choice depends on whether your system tolerates stale reads (write-behind) or slow writes (write-through).

2. **The LRU data structure is the classic interview answer for a reason**: A hash map provides O(1) key lookup. A doubly linked list tracks access order with O(1) move-to-head and remove-from-tail. Together, they implement LRU with O(1) get, O(1) put, and O(1) eviction. This is LeetCode #146 (LRU Cache) and it appears in every caching system --- from CPU L1 caches to Redis's `maxmemory-policy`. The real production insight: pure LRU is vulnerable to scan pollution (a one-time sequential scan evicts hot keys). Redis's approximated LRU (sample 5 random keys, evict the oldest among them) is more robust and cheaper than maintaining a true linked list.

3. **Single-flight prevents thundering herd**: When multiple goroutines/threads request the same uncached key simultaneously, the "single-flight" (or "request coalescing") pattern ensures only one loads from the backing store while the others wait on the same result. Go's `singleflight` package, Java's Caffeine cache, and Discord's Rust data services layer all implement this. The data structure is a map from key to a shared future/promise. The subtlety: if the single in-flight request fails, all waiters receive the error --- but a retry stampede can follow, so you need to not cache the error (negative caching with very short TTL, or no caching at all for errors).

4. **Per-key locking, not global locking**: A global lock serializes all reads and writes, destroying concurrency. Per-key locking (a striped lock or concurrent hash map) allows concurrent access to different keys while serializing access to the same key. The implementation uses lock striping: hash the key to one of N lock slots (typically 64--256). This bounds the number of locks while providing high concurrency. Java's `ConcurrentHashMap` uses this approach internally.

5. **Byte-size eviction is harder but necessary**: Entry-count-based eviction (evict when count > N) doesn't bound memory --- 1,000 entries of 1 MB each use 1 GB, while 1,000 entries of 1 KB use 1 MB. Byte-size eviction requires tracking the serialized size of each entry and maintaining a running total. When the total exceeds the limit, evict until below. The complexity is in accurately measuring size (nested objects, reference sharing, overhead) and updating the total atomically during concurrent access.

6. **Cache-aside vs write-through isn't a binary choice**: Many production systems use both --- write-through for critical paths where consistency matters (user profile after update) and cache-aside for non-critical paths where eventual consistency is fine (product recommendations). The cache component should support both patterns through its API design, letting the caller choose per-operation rather than per-system.

</details>

## Connections

- **Theory**: [[../../part_1_foundations/01_operating_systems/02_memory/memory|Memory]] --- page caches, LRU/clock eviction, the same algorithms appear at every level
- **Theory**: [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]] --- buffer pool management uses the same eviction strategies
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] --- cache-aside, write-through, write-behind strategies at the building block level
- **Design exercise**: [[../08_high_level_design/12_cdn_design|CDN Design]] --- CDN caching is write-through from origin, with eviction
- **Design exercise**: [[../08_high_level_design/11_feature_flag_system|Feature Flag System]] --- local flag cache uses write-through from remote config
- **Deep dive**: [[../09_deep_dive_exercises/04_cross_domain_synthesis/virtual_memory_everywhere|Virtual Memory Everywhere]] --- caching as a universal pattern across OS, DB, and LLM inference
- **Deep dive**: [[../09_deep_dive_exercises/02_why_did_they_choose/redis_single_thread|Redis Single-Threaded]] --- Redis as the backing cache technology
- **Related**: [[01_connection_pool|Connection Pool]] --- pools cache connections; same lifecycle (create, reuse, evict)
- **Related**: [[07_url_shortener|URL Shortener]] --- URL redirect cache is a write-through pattern
