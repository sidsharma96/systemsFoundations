# Why Did They Choose: Redis Single-Threaded

## The Question

"Redis processes all commands in a single thread. This seems like a terrible design decision for a system handling 100K+ operations per second. Why did they make this choice? When does it break down?"

## Why This Is Asked

This question tests whether you understand the relationship between threading models, I/O patterns, and bottleneck analysis. Most engineers assume that more threads equals more throughput. The interviewer wants to hear you reason about *where the actual bottleneck is* — and explain why adding threads to a memory-bound, I/O-multiplexed system would make it slower, not faster. It also tests whether you understand the operational and correctness benefits of eliminating concurrency from the data path.

## Context

Redis was created by Salvatore Sanfilippo (antirez) in 2009 as an in-memory data structure server. From day one, all command execution has been single-threaded. Despite this, a single Redis instance routinely achieves 100K-500K operations per second, depending on the operation type and payload size. Benchmarks on modern hardware show 200K+ GET/SET operations per second with pipelining.

In Redis 6.0 (released May 2020), optional I/O threads were introduced for network read/write operations (parsing incoming commands, serializing responses). Command execution still happens on the main thread. In Redis 7.0 (released April 2022), the multi-threaded I/O path was further optimized. Redis 7.2 introduced multi-threaded FLUSHALL/FLUSHDB for faster keyspace clearing.

But the core design principle remains: command execution is single-threaded, and this is a deliberate architectural choice rather than a limitation the team has not gotten around to fixing. The Redis documentation explicitly states this is by design, and the entire data model, transaction system, and persistence mechanism rely on this property.

## How to Approach

- **Identify the bottleneck** — is Redis CPU-bound or I/O-bound? What is the actual cost of processing a command versus reading/writing to the network?
- **Evaluate what concurrency would add** — locks, mutexes, and cache coherency overhead are not free. Would the threading overhead exceed the benefit?
- **Consider correctness guarantees** — what does single-threaded execution give you for free that multi-threaded systems must explicitly implement?
- **Analyze where it breaks down** — what operations make the single thread a liability?
- **Compare the scaling philosophy** — how does Redis achieve horizontal throughput scaling without per-instance multithreading?

## Key Points to Cover

### 1. Why Single-Threaded Works: Redis Is Memory-Bound, Not CPU-Bound

The fundamental insight is that most Redis operations are trivially fast in CPU terms.

A GET on a string key is a hash table lookup: compute the hash (~10-20ns), follow the pointer to the hash bucket (~100ns for a memory access assuming L3 cache miss), compare the key, return the value pointer. Total CPU time: approximately 100-200 nanoseconds.

A SET is a hash table insert: hash computation, bucket lookup, possible resize check, pointer update. Similar cost. A ZADD on a sorted set is a skip list insertion: O(log N) with small constants — even for a sorted set with 1 million elements, this is ~20 pointer comparisons, each at ~100ns, totaling ~2 microseconds.

At 200ns per command, a single core can theoretically process 5 million commands per second. In practice, the bottleneck is not the CPU processing the command — it is:
- Reading the command bytes from the network socket
- Parsing the RESP (Redis Serialization Protocol) framing
- Writing the response bytes back to the socket
- Kernel overhead for socket syscalls (read, write, epoll_wait)

This is the key realization: **adding more threads to process commands would not help because the CPU is not the bottleneck.** The system is bound by network I/O and memory access latency, neither of which benefits from multiple threads processing commands on the same data structures.

Furthermore, on modern multi-core CPUs, adding threads that access shared data structures introduces cache coherency overhead. When core 0 writes to a cache line that core 1 also reads, the CPU must invalidate core 1's cached copy via the MESI protocol. This inter-core communication adds 20-80ns per operation — comparable to the operation itself. For 200ns operations, threading overhead could account for 10-40% of total cost.

### 2. Complexity Avoided

Single-threaded command execution eliminates an entire class of bugs and overhead:

- **No locks or mutexes** — every data structure (hash table, skip list, linked list, intset, ziplist, listpack) is accessed by exactly one thread. There is no need for fine-grained locking, lock-free data structures, or CAS (Compare-And-Swap) loops.
- **No race conditions** — operations on the same key are naturally serialized. Two concurrent INCR commands on the same counter always produce the correct result without any synchronization.
- **No deadlocks** — impossible with one thread. Deadlock detection, timeout mechanisms, and lock ordering disciplines are all unnecessary.
- **No priority inversion** — a high-priority request cannot be starved by a low-priority request holding a lock. Every request completes before the next begins.
- **Trivial atomicity** — MULTI/EXEC transactions execute as an uninterrupted sequence of commands on the single thread. No other client's commands can interleave. Lua scripts execute atomically for the same reason — the entire script runs to completion before any other command is processed.
- **Predictable latency** — no lock contention means no latency variance from thread scheduling or OS preemption during a critical section.

Consider the alternative: a multi-threaded Redis would need to lock the hash table for every GET/SET, lock sorted sets for every ZADD/ZRANGE, and implement some form of MVCC or optimistic concurrency control for transactions. The locking overhead on a 200ns operation could easily double the cost, making the system *slower* than single-threaded execution.

This is not theoretical. Memcached uses multiple threads with a global lock per slab class, and for simple GET/SET operations on small values at high concurrency, the lock contention becomes measurable. Redis avoids this entirely by design.

The codebase benefit is also significant. Redis's core data structure code is straightforward C with no synchronization primitives. This makes it easier to audit, optimize, and extend. A multi-threaded version would require careful lock ordering, lock-free algorithms, or thread-local data structures — each adding substantial complexity and surface area for bugs.

### 3. The Event Loop Model

Redis uses an event-driven, non-blocking I/O model built on OS multiplexing facilities:

- **Linux**: `epoll` — O(1) notification of ready file descriptors, the standard for high-performance servers
- **macOS**: `kqueue` — equivalent to epoll, used in development and macOS deployments
- **Generic fallback**: `select` — limited to 1024 file descriptors, used only on platforms without epoll/kqueue

The event loop works in iterations:

1. Call `epoll_wait` (or equivalent) to get all file descriptors with pending data
2. Read available data from all readable client sockets into per-client input buffers
3. Parse RESP protocol frames to extract complete commands
4. Execute commands sequentially, building per-client response buffers
5. Write responses to all writable client sockets
6. Process timer events (key expiration checks, background tasks like lazy-free and AOF rewrite checks)
7. If server has pending I/O threads work, distribute and synchronize (Redis 6.0+)

This model handles tens of thousands of concurrent connections on a single thread. Each connection does not need a dedicated thread — the single thread services whichever connections have data ready. This is the same architectural insight behind:
- **Nginx** — replaced Apache's thread-per-connection model, handling 10K+ connections per worker process
- **Node.js** — single-threaded event loop with libuv, handles I/O-heavy web server workloads
- **HAProxy** — event-driven load balancer, handles massive connection counts
- **memcached** — uses event loops within each worker thread

The critical property: the event loop never blocks on I/O. All sockets are set to non-blocking mode, so `read()` and `write()` return immediately if no data is available (returning EAGAIN). The thread is always doing useful work — either processing commands or handling network I/O. There is no wasted time waiting for a slow client to send data or acknowledge a response.

### 4. Where Single-Threaded Breaks Down

The single thread becomes a severe liability when a single command takes a long time to execute, because **all other clients are blocked** for the entire duration of that command. There is no preemption — once a command starts, it runs to completion.

Problematic commands:

- **`KEYS *`** — O(N) scan of the entire keyspace. On a Redis instance with 10 million keys, this can take 1-5 seconds. Every other client waits. Use `SCAN` (cursor-based iteration, O(1) per call, returns a batch of keys and a cursor for the next batch) instead.
- **`SORT` on large collections** — sorting a list of 1 million elements blocks the thread for hundreds of milliseconds. The entire sort must complete before any other command runs.
- **`SUNIONSTORE` / `SINTERSTORE` on large sets** — set operations on sets with millions of members are CPU-intensive. A union of two 5-million-element sets takes hundreds of milliseconds.
- **`HGETALL` on huge hashes** — serializing a hash with millions of fields into RESP format takes time proportional to the number of fields. Use `HSCAN` for incremental iteration instead.
- **Long-running Lua scripts** — a Lua script that iterates over thousands of keys or performs complex computation blocks all clients. Redis has a `lua-time-limit` (default 5 seconds) that triggers a BUSY error response to other clients, but it does NOT kill the script by default — the script continues running until completion or until `SCRIPT KILL` is called.
- **Large key deletion** — `DEL` on a key containing a 10-million-element sorted set must free all memory synchronously, which can take 100ms+. Redis 4.0 added `UNLINK` (async deletion on a background thread called lazy-free) to address this specific problem.
- **`FLUSHDB` / `FLUSHALL`** — clearing a database with millions of keys blocks the thread. Redis 7.2 added asynchronous variants using background threads.

The `SLOWLOG` command reveals these problematic operations. The default threshold is 10 microseconds (`slowlog-log-slower-than 10000`), and it stores the last 128 slow entries. In a single-threaded system, a 100ms command means ALL other clients experience at least 100ms of added latency — this can cascade into client-side timeouts and application-level failures.

### 5. Redis 6.0 I/O Threads

Redis 6.0 introduced configurable I/O threads (disabled by default, enable with `io-threads N` in redis.conf, where N is typically set to the number of CPU cores minus 1). These threads handle:

- **Reading data from client sockets** — parsing the RESP protocol from raw bytes into command structures
- **Writing response data to client sockets** — serializing response structures into RESP format and writing to sockets
- **TLS encryption/decryption** — computationally expensive operations that benefit significantly from parallelization across cores

The main thread still executes all commands sequentially. The I/O threads operate in a synchronized batch model:
1. Main thread identifies all clients with pending read data
2. Distributes read work to I/O threads (each thread handles a subset of clients)
3. Waits for all I/O threads to complete parsing
4. Processes all parsed commands sequentially on the main thread
5. Distributes write work to I/O threads (serializing and sending responses)
6. Waits for all I/O threads to complete writing
7. Loop repeats

This helps when:
- Network bandwidth is the bottleneck (transferring large values like 10KB+ strings)
- TLS is enabled (AES encryption overhead is CPU-intensive, 2-4x overhead per byte)
- Many concurrent connections are active simultaneously (thousands of clients)
- The ratio of network I/O bytes to command processing time is high

It does NOT help when:
- Commands themselves are CPU-intensive (Lua scripts, large sorts, set operations)
- The instance is already CPU-bound on command processing
- The number of connections is small (fewer than a few hundred)
- Values are small (< 1KB) where per-command network overhead is minimal

In practice, enabling 4 I/O threads can improve throughput by 50-100% for workloads dominated by large values and many connections. For typical small-value workloads (cache use cases with < 1KB values), the improvement is modest — perhaps 10-20%.

### 6. Horizontal Scaling: Redis Cluster

Instead of making a single instance multi-threaded, Redis scales throughput by running multiple single-threaded instances. Redis Cluster provides:

- **16,384 hash slots** distributed across master nodes
- Each key maps to a slot via `CRC16(key) mod 16384`
- Each master owns a range of slots and is a fully independent single-threaded instance
- Each master can have one or more read replicas for failover and optionally read scaling

Throughput scaling is linear: 10 masters, each handling 100K ops/sec = 1 million ops/sec aggregate. Each master is simple, predictable, and independently debuggable. A slow command on one master does not affect clients hitting other masters — there is natural fault isolation.

This philosophy — **scale out, not up** — is central to the Redis design. It provides:
- **Fault isolation**: one slow instance or one crashed instance does not cascade to the entire cluster
- **Predictable per-instance performance**: each instance is a single thread with a single event loop, behavior is deterministic
- **Simpler debugging**: performance issues are isolated to one instance; profiling a single-threaded process is straightforward
- **Natural sharding of data and load**: keys are distributed across instances by hash slot

The trade-off: cross-slot operations require special handling. `MGET` across keys in different slots requires multiple round trips or is rejected with a `CROSSSLOT` error. Applications must be aware of slot distribution and use hash tags (e.g., `{user:123}:profile` and `{user:123}:settings` both hash to the same slot because of the `{user:123}` tag) to co-locate related keys.

Multi-key transactions (MULTI/EXEC) only work when all keys are in the same slot. Lua scripts can only access keys in a single slot. These constraints require application-level awareness of the data distribution model.

### 7. Comparison: Redis vs Memcached Threading Models

Memcached uses a multi-threaded model with one listener thread accepting connections and distributing them to N worker threads. Each worker thread has its own event loop (using libevent). The shared hash table is protected by fine-grained locks — per-item locks in newer versions, and a coarser cache_lock in older versions.

For simple GET/SET of small values (essentially Memcached's only operations), this multi-threading helps. The workload is embarrassingly parallel because different keys are independent. Lock contention is low when keys are well-distributed across the hash table. A 16-thread Memcached instance can utilize all 16 cores for GET/SET workloads.

But Redis supports complex data structures: sorted sets (skip lists with hash table for O(1) lookup by element), streams (radix trees with consumer group state), HyperLogLog (probabilistic cardinality counters), Bitmaps (bit-level operations on strings), and geospatial indexes (sorted sets with geohash encoding). These structures require multi-step mutations — a ZADD on a sorted set updates both the skip list AND the element-to-score hash table atomically.

In a multi-threaded design, each of these compound operations would need either:
- **Coarse-grained locking** (lock the entire sorted set for every operation) — destroying parallelism for concurrent access to the same key
- **Fine-grained locking** (lock individual skip list nodes and hash table buckets) — enormous complexity, potential for deadlocks, significant overhead on operations that take 200ns total
- **Lock-free data structures** — extremely difficult to implement correctly, often slower than single-threaded for low-contention workloads

Redis made the explicit trade-off: rich data structures with single-threaded simplicity, at the cost of per-instance CPU utilization. Memcached made the opposite trade-off: simple data model (strings only, no data structures) with multi-threaded throughput per instance, at the cost of capabilities.

For cache-only use cases (GET/SET of serialized objects), Memcached's multi-threading gives it higher per-instance throughput. For use cases requiring data structures (leaderboards, rate limiters, session stores with complex state, real-time analytics), Redis's single-threaded model is the only practical approach without introducing concurrency bugs.

### 8. Persistence and the Single-Thread Model

Redis's persistence mechanisms are deeply intertwined with its single-threaded design.

**RDB snapshots** use `fork()` to create a child process that writes the entire dataset to disk as a point-in-time snapshot. The parent process (the single event loop thread) continues serving requests uninterrupted. This works because of the OS **copy-on-write (COW)** mechanism: after fork(), parent and child share the same physical memory pages. Only when the parent modifies a page (due to a write command) does the OS create a private copy of that page for the parent. The child retains the original page, ensuring a consistent snapshot.

The risk: if the write rate is high during the fork, many pages are modified, and each modification triggers a page copy. On a Redis instance with 32GB of data and high write throughput, memory usage can temporarily approach 64GB during an RDB save. This is why Redis documentation recommends provisioning 2x the dataset size in available RAM if using RDB persistence with write-heavy workloads.

**AOF (Append-Only File)** logs every write command to a file. The single thread appends commands to a buffer, and a background thread (separate from the main event loop) handles `fsync` to disk. The `appendfsync` configuration controls durability:
- `always` — fsync after every command (safest, slowest — single-threaded I/O blocks briefly)
- `everysec` — fsync once per second in a background thread (good compromise)
- `no` — let the OS decide when to flush (fastest, risk of losing up to 30 seconds of data)

**AOF rewrite** uses fork() like RDB: a child process reads the dataset and writes a minimal set of commands that reconstruct it. The parent continues serving requests and buffers any new write commands. When the child finishes, the parent appends the buffered commands to the new AOF file and atomically swaps it in.

The single-threaded model makes all of this simpler: there are no concerns about concurrent modifications during the fork(), no need for snapshot isolation or MVCC, and the AOF is a linear sequence of commands that can be replayed in order. A multi-threaded Redis would need to serialize the persistence snapshot somehow — either by stopping all threads (blocking) or by implementing MVCC (complex).

## The Counter-Argument

Multi-threaded in-memory stores win when:

- **Operations are simple and uniform** (GET/SET only, no complex data structures), making lock contention minimal and the workload embarrassingly parallel
- **Per-core CPU scaling on a single machine is critical** and you cannot shard across multiple instances (e.g., constrained deployment environments, licensing models tied to instance count)
- **CPU-bound operations are common** — if your workload involves frequent Lua scripts, large sorts, or set operations, a single thread leaves most cores idle while one core is at 100%
- **TLS overhead dominates** — without I/O threads enabled, TLS encryption/decryption serializes on the main thread and can reduce throughput by 50-75%

Dragonfly (released 2022) is a Redis-compatible in-memory store that uses a multi-threaded, shared-nothing architecture. Each thread owns a portion of the keyspace, similar to Redis Cluster but within a single process. It achieves higher single-instance throughput than Redis by leveraging all cores while avoiding cross-thread coordination for most operations. The trade-off is increased implementation complexity, less battle-tested production history, and potential for subtle behavioral differences from Redis.

KeyDB (now part of Snap) took a different approach: multi-threaded Redis fork with active-active threading. It uses fine-grained locking to allow multiple threads to execute commands concurrently. This works well for simple operations but adds overhead for complex data structure operations.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The single thread is a feature, not a bug**: It eliminates an entire class of concurrency defects — race conditions, deadlocks, lock contention, priority inversion — and makes every operation atomically serializable. The correctness and simplicity benefits outweigh the throughput cost for Redis's workload profile. This is a deliberate trade-off, not a limitation.

2. **Memory-bound workloads do not benefit from multithreading**: If the core operation is "look up a hash table entry" at 100-200 nanoseconds of CPU time, adding threads and locks would increase per-operation cost (lock acquisition at ~25ns, cache coherency traffic between cores at ~20-80ns) without increasing throughput. You would make it slower, not faster.

3. **Redis's real bottleneck is network I/O, not CPU**: The introduction of I/O threads in Redis 6.0 confirms this diagnosis. The optimization that actually helps throughput is parallelizing network reads and writes, not parallelizing command execution. This is why I/O threads exist but command-execution threads do not.

4. **fork() for persistence leverages OS copy-on-write**: RDB snapshots and AOF rewrites use fork() to create a child process that writes the dataset to disk. The parent continues serving requests uninterrupted. The OS copy-on-write mechanism means memory pages are only duplicated when modified after the fork. The risk: if the write rate is high during the fork, memory usage can temporarily approach 2x as modified pages are copied.

5. **The event loop model handles thousands of connections on one thread**: This is the same insight behind Nginx and Node.js — non-blocking I/O with epoll/kqueue multiplexing beats thread-per-connection for I/O-bound workloads. The thread never blocks waiting for a slow client; it services whichever connections have data ready, then moves on.

6. **Redis's philosophy is "scale out, not up"**: Instead of making one instance faster with threads, run more instances via Redis Cluster. Each instance is simple, predictable, and independently debuggable. This provides fault isolation between shards, linear throughput scaling by adding masters, and dramatically simpler operational reasoning compared to debugging concurrency issues in a multi-threaded single instance.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]], [[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]], [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]]
- **Related deep-dives**: [[../01_what_happens_when/url_to_page|What Happens When: URL to Page]], [[../03_your_system_is_broken/latency_spike|Your System Is Broken: Latency Spike]]
- **Design exercises**: [[../../08_high_level_design/04_twitter_timeline|Twitter Timeline]], [[../../08_high_level_design/11_feature_flag_system|Feature Flag System]]
