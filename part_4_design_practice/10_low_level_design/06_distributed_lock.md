# Design: Distributed Lock

## Brief

A distributed lock ensures that only one process (across multiple machines) can access a shared resource at a time. Unlike in-process mutexes, distributed locks must handle network partitions, clock skew, and process crashes --- making them fundamentally harder. They're used for leader election, exclusive resource access (one writer to a file), singleton task execution (only one scheduler instance fires jobs), and coordination (database migration runs on exactly one pod). Redis (Redlock), ZooKeeper, etcd, and DynamoDB are common backing stores.

## Requirements

### Functional

1. Acquire a named lock with a TTL (time-to-live / lease duration)
2. Release a named lock (only if the caller holds it)
3. Extend/renew a lock's TTL before it expires (for long-running operations)
4. Support fencing tokens to prevent stale lock holders from corrupting resources
5. Provide a blocking `acquire_with_timeout` that waits up to N seconds for the lock
6. Support lock contention metrics (wait time, hold time, acquisition failures)

### Non-Functional

- **Mutual exclusion**: at most one holder at any time (safety)
- **Liveness**: lock is eventually released even if the holder crashes (TTL prevents deadlock)
- **Performance**: <10ms acquisition when uncontended (single Redis round-trip)
- **Fault tolerance**: lock survives single-node failure (depends on backing store)
- **No split-brain**: network partition must not allow two holders simultaneously

## API Design

Think about: What interface would consumers of this component use?

- What does `acquire(name, ttl)` return? Bool? A lock handle with a fencing token? A context manager?
- How does `release(name)` verify that the caller is the current holder? (Ownership token)
- How does `extend(name, new_ttl)` work? What if the lock already expired?
- What happens when `acquire` fails? Exception? False return? Block with timeout?
- Should the API support try-lock (non-blocking) and lock-with-timeout (blocking) separately?

**Interviewer follow-up**: "What is a fencing token and why is it essential for correctness? Give a concrete scenario where a lock without fencing tokens leads to data corruption."

## Data Model

Think about: What internal state does this component maintain?

- What does a lock look like in Redis? (`SET lock_name owner_id NX PX ttl_ms`)
- What is the owner_id? (UUID per lock acquisition? Process ID? Thread ID?)
- How do you store the fencing token? (Monotonically increasing integer associated with each acquisition)
- What does a lock look like in ZooKeeper vs etcd vs Redis? (Ephemeral znodes, lease-based keys, key-value with TTL)
- How do you handle the waiting queue for blocked acquirers? (Redis list? ZooKeeper sequential ephemeral nodes?)

**Interviewer follow-up**: "ZooKeeper uses ephemeral nodes that auto-delete on session loss. Redis uses TTL-based keys. What's the fundamental difference in failure detection, and which gives stronger guarantees?"

## Key Algorithms

Think about: What are the core operations?

1. **Single-node Redis lock**: `SET key value NX PX ttl` --- atomic set-if-not-exists with expiry. Release via Lua script: `if GET(key) == my_value then DEL(key)`. Why must release be a Lua script?

2. **Redlock (multi-node)**: Acquire lock on N/2+1 of N independent Redis nodes. If majority acquired within a time budget, lock is held. Why does Martin Kleppmann argue Redlock is fundamentally flawed?

3. **ZooKeeper lock**: Create a sequential ephemeral znode under `/locks/resource`. Watch the znode with the next-lower sequence number. When it's deleted, you hold the lock. Why is this a fair lock (FIFO ordering)?

4. **Fencing**: Each lock acquisition generates a monotonically increasing fencing token. The protected resource rejects operations with a token lower than the highest seen. How does this prevent the "process paused while holding lock" problem?

**Interviewer follow-up**: "Process A acquires the lock, then gets a long GC pause. The lock expires. Process B acquires the lock and begins work. Process A wakes up, thinks it still holds the lock, and writes to the resource. Walk me through how fencing tokens prevent this."

## Failure Scenarios

Think about: What can go wrong?

1. **Lock holder crashes**: Lock is held forever without TTL. With TTL, lock auto-releases but the holder's incomplete work may be inconsistent. How do you handle partial state?
2. **Lock holder paused (GC, swap)**: Holder is alive but paused. Lock expires. Another process acquires. Holder wakes up and operates on the resource concurrently. Fencing tokens mitigate but require resource-side cooperation.
3. **Network partition**: Holder can't reach the lock server to renew. Lock expires. Another process acquires in a different partition. Two holders simultaneously. This is fundamentally unsolvable without fencing.
4. **Clock jump**: Redis TTL-based locks depend on the server's clock. If the clock jumps forward, locks expire prematurely. ZooKeeper's session-based model is less vulnerable.
5. **Renewal failure loop**: Holder tries to renew but network is flaky. The lock occasionally expires between renewals, allowing brief windows of concurrent access.

**Interviewer follow-up**: "Martin Kleppmann's critique of Redlock argues that distributed locks backed by Redis cannot provide strong guarantees. Summarize his argument. When is Redlock sufficient despite this critique?"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Locks are either for efficiency or correctness --- pick one**: If you use a lock for efficiency (preventing duplicate work), a rare double-acquisition is harmless --- you just do the work twice. Redis with TTL is fine. If you use a lock for correctness (preventing data corruption), you need fencing tokens AND the protected resource must enforce them. Most engineers conflate these two use cases and either over-engineer the efficiency case or under-engineer the correctness case.

2. **The GC pause problem makes locks fundamentally unsafe without fencing**: A process acquires a lock, then enters a GC pause (or is swapped to disk, or gets CPU-starved in a noisy-neighbor VM). The lock expires. Another process acquires and begins work. The first process wakes up, doesn't know the lock expired, and corrupts the resource. TTL alone cannot prevent this. Only fencing tokens --- where the resource itself rejects stale operations --- provide safety. This is Martin Kleppmann's central critique of Redlock.

3. **ZooKeeper gives stronger guarantees than Redis for locks**: ZooKeeper's ephemeral nodes are tied to a client session, not a clock-based TTL. If the client's session times out (detected by heartbeat failure), the node is deleted. This means lock release is based on failure detection, not clock expiration. The trade-off: ZooKeeper is operationally heavier and slower than Redis. etcd provides a middle ground (lease-based with session keepalive).

4. **Redlock is a paper-napkin algorithm**: Redlock (lock on N/2+1 independent Redis instances) appears to provide fault tolerance, but Kleppmann showed that process pauses, clock drift, and network delays can all cause safety violations. The algorithm requires assumptions about bounded process pauses and bounded clock drift that cannot be guaranteed in practice. For efficiency locks, Redlock is fine. For correctness locks, use ZooKeeper/etcd or fencing tokens.

5. **The fairness vs. throughput trade-off**: A fair lock (FIFO ordering, like ZooKeeper's sequential nodes) prevents starvation but adds latency --- each waiter must be notified in order. An unfair lock (Redis SET NX with retry) allows thundering herd but is simpler and faster. For short-lived locks (milliseconds), unfair is fine. For long-lived locks (seconds to minutes), fairness prevents starvation of waiting processes.

6. **Leader election IS distributed locking**: A service that needs exactly one active instance (scheduler, migration runner, singleton processor) is doing leader election, which is just a long-lived distributed lock. The "leader" holds the lock, periodically renews it, and steps down if renewal fails. etcd's election recipe and ZooKeeper's leader election recipe are both built on top of their locking primitives. Understanding locks deeply is understanding leader election.

</details>

## Connections

- **Theory**: [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus]] --- distributed locks approximate consensus for mutual exclusion
- **Theory**: [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] --- mutexes, lock ordering, deadlock --- same concepts, distributed
- **Theory**: [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] --- clock skew undermines TTL-based locks
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] --- advisory locks in PostgreSQL, SELECT FOR UPDATE
- **Design exercise**: [[../08_high_level_design/10_distributed_task_queue|Distributed Task Queue]] --- exactly-once task execution via distributed locks
- **Design exercise**: [[../08_high_level_design/17_payment_processing|Payment Processing]] --- idempotency keys act as a form of distributed lock
- **Deep dive**: [[../09_deep_dive_exercises/04_cross_domain_synthesis/consistency_tradeoffs|Consistency Trade-offs]] --- locks enforce consistency at the cost of availability
- **Related**: [[01_connection_pool|Connection Pool]] --- pools use local locks; distributed pools need distributed locks
- **Related**: [[04_job_scheduler|Job Scheduler]] --- scheduler leader election uses distributed locks
