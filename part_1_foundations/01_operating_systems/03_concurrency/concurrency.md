# Concurrency

## What Is It?

Concurrency is the ability for multiple computations to make progress within overlapping time periods. It's the answer to a practical problem: CPUs are fast, I/O is slow, and users are impatient. Rather than waiting for a disk read or network response, a concurrent system can do useful work on behalf of other requests.

But concurrency introduces the hardest bugs in systems programming. Race conditions, deadlocks, and memory ordering issues are notoriously difficult to reproduce, reason about, and fix. Every production outage involving "intermittent failures that only happen under load" is probably a concurrency bug. Understanding the primitives — locks, condition variables, atomics, memory models — gives you the vocabulary to diagnose these issues at 3 AM when your pager goes off.

The gap between "I know what a mutex is" and "I can reason about why this system deadlocks under specific load patterns" is the gap between mid-level and staff-level systems thinking.

## How It Works

### Threads vs Processes

Threads share the same address space within a process. This makes communication trivial (shared memory) but introduces the fundamental challenge: any thread can modify data that another thread is reading.

```
Process Address Space (shared by all threads)
┌──────────────────────────────────────────────┐
│                   Stack T3                    │
├──────────────────────────────────────────────┤
│                   Stack T2                    │
├──────────────────────────────────────────────┤
│                   Stack T1                    │
├──────────────────────────────────────────────┤
│                                              │
│              Heap (SHARED)                   │  ← This is where
│              Global Data (SHARED)            │    concurrency bugs live
│              Code (SHARED)                   │
└──────────────────────────────────────────────┘

Each thread has its own:          Threads share:
- Program counter                 - Code segment
- Registers                       - Data segment (globals)
- Stack                           - Heap
                                  - Open file descriptors
```

| Aspect | Process | Thread |
|--------|---------|--------|
| Address space | Separate | Shared |
| Creation cost | ~100 μs (fork + COW) | ~10 μs |
| Communication | IPC (pipes, sockets, shared memory) | Shared memory (direct) |
| Isolation | Strong (crash one, others survive) | Weak (crash one, all die) |
| Context switch | 1-10 μs (TLB flush) | 0.5-5 μs (no TLB flush) |

### Race Conditions and Critical Sections

A **race condition** occurs when the correctness of a program depends on the relative timing of thread execution. The classic example:

```
Thread A: LOAD  counter → reg    (reg = 0)
Thread A: ADD   reg, 1           (reg = 1)
                                            Thread B: LOAD  counter → reg    (reg = 0)
                                            Thread B: ADD   reg, 1           (reg = 1)
Thread A: STORE reg → counter    (counter = 1)
                                            Thread B: STORE reg → counter    (counter = 1)

Expected: counter = 2
Actual:   counter = 1 (LOST UPDATE)
```

A **critical section** is a region of code that accesses shared state and must execute atomically. The requirements for a correct critical section solution:

1. **Mutual exclusion**: Only one thread in the critical section at a time
2. **Progress**: If no thread is in the CS, a waiting thread can enter (no unnecessary blocking)
3. **Bounded waiting**: A thread cannot wait forever (no starvation)

### Locks (Mutexes)

A lock provides mutual exclusion: only one thread can hold it at a time.

```
  Thread A              Thread B
     │                     │
     │ lock(m)             │
     │ ✅ acquired         │ lock(m)
     │ ┌──────────────┐   │ ⏳ BLOCKED
     │ │ critical      │   │
     │ │ section       │   │
     │ └──────────────┘   │
     │ unlock(m)           │
     │                     │ ✅ acquired
     │                     │ ┌──────────────┐
     │                     │ │ critical      │
     │                     │ │ section       │
     │                     │ └──────────────┘
     │                     │ unlock(m)
```

**Implementation strategies:**

- **Spin lock (test-and-set)**: Busy-wait on an atomic variable. Good for very short critical sections (< 1 μs) where the cost of sleeping/waking exceeds the spin time. Bad when contention is high or critical sections are long — wastes CPU.
- **Blocking mutex**: Put the thread to sleep on contention, wake it when the lock is released. Higher overhead per lock/unlock (syscall for futex), but doesn't waste CPU. The right default choice.
- **Adaptive mutex**: Spin briefly, then block. Used in the Linux kernel and many runtimes. Best of both worlds for mixed workloads.

### Condition Variables

Condition variables let a thread sleep until some condition becomes true, avoiding busy-waiting:

```c
// Pattern: always use while, not if (spurious wakeups)
pthread_mutex_lock(&mutex);
while (!condition_is_true) {
    pthread_cond_wait(&cond, &mutex);  // atomically: release mutex + sleep
}
// condition is true, mutex is held
do_work();
pthread_mutex_unlock(&mutex);
```

```
Producer-Consumer with Condition Variables:

Producer                    Buffer                    Consumer
   │                     ┌─────────┐                    │
   │── put(item) ──────>│ [a][b][c] │<── get() ────────│
   │                     └─────────┘                    │
   │   if full:                          if empty:      │
   │   wait(not_full)                    wait(not_empty) │
   │                                                    │
   │   signal(not_empty)                signal(not_full) │
```

**Key rule**: Always use `while`, never `if`, for the condition check. Spurious wakeups are real — the OS may wake your thread even when no signal was sent (this is specified behavior in POSIX).

### Semaphores

A semaphore is a generalized lock with a counter:

- **`wait()`** (P/down): decrement counter; if result < 0, block
- **`post()`** (V/up): increment counter; if threads are waiting, wake one

A binary semaphore (count=1) acts as a mutex. A counting semaphore (count=N) controls access to N identical resources — like a bounded buffer with N slots.

### The Readers-Writers Problem

Multiple readers can proceed concurrently, but a writer needs exclusive access:

```
Read-Write Lock State Machine:

                    reader_acquire()
         ┌──────────────────────────────┐
         │                              v
    ┌─────────┐                  ┌──────────────┐
    │  FREE   │                  │ READ_LOCKED   │ ← Multiple readers OK
    │         │                  │ (count: N)    │
    └─────────┘                  └──────────────┘
         │                              │
         │ writer_acquire()             │ last reader releases
         v                              v
    ┌──────────────┐             ┌──────────────┐
    │ WRITE_LOCKED │             │    FREE      │
    │ (exclusive)  │             │              │
    └──────────────┘             └──────────────┘

Danger: Writer starvation — a steady stream of readers
can prevent a writer from ever acquiring the lock.
```

### Deadlock

Four conditions must all hold simultaneously for deadlock:

```
Deadlock (circular wait):

  Thread A                Thread B
  holds Lock 1            holds Lock 2
  wants Lock 2            wants Lock 1
       │                       │
       └───── waits ──────────┘
       ┌───── waits ──────────┐
       │                       │
       ❌ Neither can proceed   ❌
```

**Four necessary conditions** (Coffman conditions):
1. **Mutual exclusion**: Resources can't be shared
2. **Hold and wait**: Hold one resource, wait for another
3. **No preemption**: Resources can't be forcibly taken
4. **Circular wait**: Circular chain of waiting threads

**Prevention strategies:**
- **Lock ordering**: Always acquire locks in the same global order (prevents circular wait). This is the most practical strategy.
- **Try-lock with backoff**: Attempt to acquire, release all locks and retry if any acquisition fails.
- **Lock-free algorithms**: Eliminate locks entirely using atomic operations (CAS).

### Atomic Operations and Lock-Free Data Structures

**Compare-and-swap (CAS)** is the building block of lock-free programming:

```
CAS(address, expected, desired):
    atomically {
        if *address == expected:
            *address = desired
            return true
        else:
            return false  // someone else modified it
    }
```

A lock-free stack using CAS:

```
Push(node):
    loop:
        old_head = stack.head          // read current head
        node.next = old_head           // point new node to current head
        if CAS(&stack.head, old_head, node):  // try to swing head
            return                     // success!
        // CAS failed — another thread modified head. Retry.

Pop():
    loop:
        old_head = stack.head
        if old_head == null: return null
        new_head = old_head.next
        if CAS(&stack.head, old_head, new_head):
            return old_head
        // Retry
```

**Lock-free ≠ wait-free**: Lock-free guarantees *system-wide* progress (some thread always makes progress). Wait-free guarantees *per-thread* progress (every thread makes progress in bounded steps). Wait-free is much harder to achieve.

### The Event Loop Model

An alternative to multi-threading: handle all I/O in a single thread using non-blocking operations and an event notification mechanism (`epoll`, `kqueue`, `io_uring`):

```
Event Loop (single thread):

    ┌──────────────────────────────────────────┐
    │                                          │
    │  ┌─────────┐     ┌──────────────────┐   │
    │  │  epoll   │────>│ Event Queue       │   │
    │  │  wait()  │     │ [conn1: readable] │   │
    │  │          │     │ [conn2: writable] │   │
    │  └─────────┘     │ [conn3: readable] │   │
    │       │           └──────────────────┘   │
    │       v                                  │
    │  Process events one by one:              │
    │  ┌─────────────────────────┐             │
    │  │ conn1: read data        │             │
    │  │ conn2: write response   │             │
    │  │ conn3: read data        │             │
    │  │ (all non-blocking)      │             │
    │  └─────────────────────────┘             │
    │       │                                  │
    └───────┘ loop back to epoll_wait()        │
              ─────────────────────────────────┘

No locks needed — only one thread touches the data.
Tradeoff: can't use multiple CPU cores without multiple event loops.
```

This is the model used by Redis, Nginx, Node.js, and many high-performance network servers.

## Production Reality

### Go Goroutines vs Java Threads vs Rust Ownership

Three fundamentally different approaches to concurrency, each chosen for different reasons:

**Go — M:N threading with CSP (Communicating Sequential Processes)**

Go maps M goroutines onto N OS threads (where M >> N). Each goroutine starts with a ~4KB stack that grows dynamically. The Go runtime scheduler handles goroutine-to-thread assignment entirely in user space.

```
Go Runtime:
┌──────────────────────────────────────────┐
│  Goroutines (M = 100,000+)               │
│  ┌──┐ ┌──┐ ┌──┐ ┌──┐ ┌──┐ ... ┌──┐     │
│  │g1│ │g2│ │g3│ │g4│ │g5│     │gM│     │
│  └──┘ └──┘ └──┘ └──┘ └──┘     └──┘     │
│     │     │     │     │                  │
│     └──┬──┘     └──┬──┘                  │
│        v           v                     │
│  OS Threads (N = GOMAXPROCS, e.g. 8)     │
│  ┌──┐ ┌──┐ ┌──┐ ┌──┐ ┌──┐ ... ┌──┐     │
│  │T1│ │T2│ │T3│ │T4│ │T5│     │TN│     │
│  └──┘ └──┘ └──┘ └──┘ └──┘     └──┘     │
└──────────────────────────────────────────┘
```

Go's philosophy: "Don't communicate by sharing memory; share memory by communicating." Channels are the primary synchronization primitive. But underneath, Go still has mutexes (`sync.Mutex`) and atomics — and production Go code uses them heavily when channels add unnecessary overhead.

**When goroutines break down**: Go's garbage collector pauses all goroutines (stop-the-world). For latency-sensitive services, GC pauses (typically < 1ms but occasionally longer) can cause tail latency spikes. This is why Discord migrated from Go to Rust for their read-state service — at millions of concurrent users, even sub-millisecond GC pauses affected p99 latency.

**Java — 1:1 threading (historically), virtual threads (JDK 21+)**

Traditional Java maps one Java thread to one OS thread. Each thread gets a 1MB stack by default. Creating 10,000 threads means 10GB of stack space alone — impractical.

**Project Loom (JDK 21)** introduced virtual threads: M:N threading, like Go goroutines. A million virtual threads on a few OS carrier threads. This is Java's answer to Go's concurrency model, decades later.

The critical difference: Java's ecosystem is built on thread-per-request with blocking I/O. Virtual threads make this existing code scale without rewrites. Go was designed around this model from day one.

**Rust — Ownership-based compile-time safety**

Rust prevents data races at compile time through its ownership system:
- Each value has exactly one owner
- You can have either one mutable reference OR any number of immutable references, but not both
- The compiler rejects code that could have data races

```rust
// This won't compile — two mutable references to shared state
let mut data = vec![1, 2, 3];
let r1 = &mut data;
let r2 = &mut data;  // ERROR: cannot borrow `data` as mutable more than once
```

Rust uses 1:1 threading by default, with `async/await` + `tokio` for M:N cooperative scheduling. The key insight: Rust's concurrency safety is *zero-cost* — it's enforced at compile time with no runtime overhead.

| Language | Model | Stack/Unit | Max Concurrent | Safety Mechanism |
|----------|-------|-----------|----------------|------------------|
| Go | M:N (goroutines) | ~4 KB (growable) | 100K-1M | Runtime + channels (not compile-time) |
| Java (classic) | 1:1 (OS threads) | 1 MB (fixed) | ~5K-10K | `synchronized`, `volatile` |
| Java (Loom) | M:N (virtual threads) | ~few KB | 1M+ | Same as classic Java |
| Rust | 1:1 + async | ~8 KB (OS thread) | 100K+ (async) | Compile-time ownership |
| Python | GIL (effectively single-threaded) | N/A | 1 (CPU-bound) | GIL prevents true parallelism |

### Lock-Free Data Structures in Production

**LMAX Disruptor**: A high-performance inter-thread messaging library used in financial trading systems. Instead of using locks, it uses a ring buffer with CAS operations for coordination. Achieves ~25 million messages/second on a single thread — 5-10x faster than `java.util.concurrent.ArrayBlockingQueue`.

The key insight: lock-free structures eliminate the *convoy effect* where one slow thread holding a lock blocks everyone. In financial trading, a GC pause on one thread holding a lock could delay trades by milliseconds — unacceptable when microseconds matter.

**Java's `ConcurrentHashMap`** uses lock striping (not fully lock-free, but minimizes contention by locking individual segments instead of the whole map). Read operations are completely lock-free using `volatile` reads.

**When NOT to use lock-free**: Lock-free code is extremely hard to get right. The ABA problem, memory ordering issues, and lack of composability make lock-free structures a last resort. Use them when: (1) you've profiled and lock contention is the bottleneck, (2) you need predictable latency without GC-pause-amplified lock waits, (3) a well-tested library implementation exists.

### Read-Write Locks in Databases (MVCC Connection)

The readers-writers problem from textbooks maps directly to database concurrency:

```
Database Concurrency (textbook → production mapping):

Textbook                     Database (PostgreSQL MVCC)
────────                     ────────────────────────
Reader                   →   SELECT (read transaction)
Writer                   →   UPDATE/INSERT/DELETE
Read lock (shared)       →   Snapshot — readers see a consistent snapshot
Write lock (exclusive)   →   Row-level lock for conflicting writes
Reader-writer blocking   →   Readers NEVER block writers (MVCC magic)
                              Writers NEVER block readers
                              Only writer-writer conflicts block
```

MVCC (Multi-Version Concurrency Control) is the production solution to the readers-writers problem. Instead of locking, the database keeps multiple versions of each row. Readers see a snapshot from their transaction's start time. Writers create new versions. This is covered in depth in [[../../03_databases/03_transactions/transactions|Databases — Transactions]].

### Connection Pool Thread Safety

Database connection pools (HikariCP, PgBouncer, c3p0) are classic concurrency problems in disguise:

- Multiple application threads compete for a fixed pool of connections
- This is literally the bounded buffer problem: N connections, M threads wanting them
- Getting a connection = consumer taking from buffer
- Returning a connection = producer putting back into buffer

HikariCP (the fastest Java connection pool) uses a lock-free design internally — `ConcurrentBag` with thread-local caching of connections to avoid contention. A thread first checks its local cache before falling back to the shared pool.

### Event Loop Model: Redis, Nginx, Node.js

Redis handles 100K+ operations/second on a single thread. How?

1. All operations are in-memory (no disk I/O blocking the thread)
2. Operations are simple and fast (GET/SET = O(1), most operations < 1 μs)
3. Network I/O uses `epoll` — the thread never blocks on network reads/writes
4. No locks, no context switches, no cache coherency traffic — all on one CPU core

**When Redis added multi-threading (v6.0)**: Not for command execution — only for network I/O. Parsing client requests and writing responses was taking 30-40% of CPU time. By offloading network I/O to `io-threads`, the main thread focuses on command execution. Commands still execute single-threaded and serially — Redis's consistency model depends on this.

**Node.js** uses the same model via `libuv`: a single-threaded event loop for JavaScript execution, with a thread pool (default 4 threads) for blocking operations like file I/O and DNS lookups. CPU-intensive work blocks the event loop — this is why Node.js is unsuitable for CPU-bound workloads without worker threads.

### The Thundering Herd Problem

When a resource becomes available and many waiters are woken simultaneously:

```
Thundering Herd:

  Lock released / Cache expires / Socket accepts

       Thread 1  ──┐
       Thread 2  ──┤
       Thread 3  ──┤──── ALL wake up simultaneously
       Thread 4  ──┤
       ...         │
       Thread 1000 ┘
                    │
                    v
            Only ONE succeeds
            999 wasted wakeups
            (context switches, cache pollution, CPU spike)
```

**Three real-world scenarios:**

1. **Cache stampede**: A popular cache key expires. 1000 requests simultaneously miss the cache and all hit the database to regenerate it. Mitigation: **probabilistic early expiration** (jitter the TTL), **lock-based regeneration** (one thread regenerates, others wait), or **stale-while-revalidate** (serve stale data while one thread refreshes).

2. **Lock release (pthread_cond_broadcast)**: A lock is released and all waiting threads wake up via `broadcast`. Only one can acquire the lock — the rest immediately go back to sleep. Mitigation: use `signal` (wake one) instead of `broadcast` when only one waiter can proceed. Or use a `FUTEX_WAKE` with count=1 on Linux.

3. **accept() on a shared socket**: Multiple worker processes call `accept()` on the same listening socket. A new connection arrives — all workers wake up, but only one gets the connection. Mitigation: Linux `EPOLLEXCLUSIVE` flag (added in 4.5) or `SO_REUSEPORT` (each worker has its own socket, kernel distributes connections).

### Anthropic's Multi-Hardware Inference: A Real-World Concurrency/Precision Bug

In September 2025, Anthropic published a postmortem revealing a subtle bug in their multi-hardware inference serving architecture. They serve Claude across AWS Trainium, NVIDIA GPUs, and Google TPUs simultaneously, with a **strict equivalence requirement** — the same prompt must produce the same output regardless of which hardware processes it.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
flowchart LR
    Req(["Request"]) --> Router
    Router --> T["AWS Trainium\ncluster"]
    Router --> N["NVIDIA GPU\ncluster"]
    Router --> G["Google TPU\ncluster"]
    T --> Resp(["Response"])
    N --> Resp
    G --> Resp
    style T fill:#b48ead,color:#fff,stroke:#333
    style N fill:#a3be8c,color:#000,stroke:#333
    style G fill:#5e81ac,color:#fff,stroke:#333
```

> **Requirement**: identical outputs regardless of hardware.
> **Reality**: bf16/fp32 precision mismatch caused token corruption.

**The bug**: The XLA:TPU compiler's implementation of approximate top-k used bf16 (bfloat16) precision for an intermediate comparison that NVIDIA's CUDA kernel performed in fp32 (float32). For most tokens, the precision difference was irrelevant — the top candidate was clearly dominant. But at decision boundaries where two tokens had nearly identical logits, the bf16 rounding could flip the comparison result.

**Why this is a concurrency problem**: The requests were being routed across hardware non-deterministically (a form of scheduling). The system assumed hardware equivalence — that the "concurrent" execution paths were interchangeable. The precision mismatch meant they weren't. This is conceptually identical to a race condition: the output depended on *which hardware path* the request took, just as a race condition's output depends on *which thread order* executes.

**The deeper lesson for interviews**: Any time you have concurrent execution paths that are assumed to be equivalent (load-balanced replicas, multi-hardware inference, replicated state machines), you must verify that assumption rigorously. Floating-point non-determinism across hardware is a known class of bugs in distributed ML systems — it affects gradient synchronization in training, model validation across platforms, and inference serving with hardware diversity.

**Connection to OS-level concepts**: Floating-point behavior is determined by the IEEE 754 standard, but hardware implementations have latitude in intermediate precision, rounding modes, and operation ordering. The OS and compiler can further affect this via FPU control word settings, vectorization choices (SSE vs AVX), and optimization levels. This is where OS-level understanding meets ML systems engineering.

## Complexity / Performance Summary

| Operation | Cost | Notes |
|-----------|------|-------|
| `pthread_mutex_lock` (uncontended) | ~25 ns | Futex fast path, no syscall |
| `pthread_mutex_lock` (contended) | 1-10 μs | Syscall to sleep + context switch |
| Spin lock acquire (uncontended) | ~5-10 ns | Single atomic instruction |
| Spin lock acquire (contended) | Unbounded CPU waste | Never use for long critical sections |
| CAS operation (x86) | ~5-10 ns | `LOCK CMPXCHG` instruction |
| `pthread_cond_signal` | ~5 μs | Wakes one waiting thread |
| `pthread_cond_broadcast` | ~5 μs × N waiters | Thundering herd risk |
| Context switch (thread) | 0.5-5 μs | Within same address space |
| Context switch (goroutine) | ~100-200 ns | User-space only |
| Goroutine creation | ~300 ns | 4 KB stack allocation |
| OS thread creation | ~10 μs | 1 MB stack + kernel structures |
| `epoll_wait` latency | ~1-5 μs | Returns batch of ready events |
| Lock-free queue enqueue (LMAX) | ~40 ns | Ring buffer + CAS |

**Contention scaling**: Lock throughput degrades roughly as O(1/N) under contention with N threads. Lock-free structures degrade more gracefully — O(1/log N) in practice — because failed CAS operations retry without sleeping.

## Connections to Other Modules

- **[[01_processes]]**: Threads live inside processes. The event loop model (covered here) is an alternative to process-per-connection (covered in processes). Understanding both models is essential for reasoning about server architecture choices.
- **[[02_memory]]**: Threads share the heap and global memory within a process. False sharing (two threads modifying different variables on the same cache line) is a memory-system concurrency bug. TLB is shared within a process — thread context switches don't flush it.
- **[[04_persistence]]**: File system journaling uses similar write-ahead-log techniques, and fsync guarantees require understanding of the I/O stack. Direct I/O bypasses the OS page cache — relevant when reasoning about concurrent file access.
- **[[../../03_databases/03_transactions/transactions|Databases — Transactions]]**: MVCC is the production solution to the readers-writers problem. Isolation levels (Read Committed, Repeatable Read, Serializable) map to different concurrency control strategies.
- **[[../../03_databases/02_indexing/indexing|Databases — Indexing]]**: B-tree concurrent access uses latch coupling (lock coupling) — acquire lock on child before releasing parent. This is a specialized locking protocol covered in database internals.
- **[[../02_networking/02_transport/transport|Networking — Transport]]**: Connection handling models (thread-per-connection, event loop, goroutine-per-connection) directly use the concurrency primitives from this module.
- **[[../../04_distributed_systems/02_replication/replication|Distributed Systems — Replication]]**: Distributed locks (Chubby, ZooKeeper, etcd) extend single-node lock concepts to distributed environments. Consensus protocols are the distributed equivalent of mutual exclusion.
- **[[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|AI/ML — Inference Serving]]**: Continuous batching in vLLM is a producer-consumer pattern. GPU kernel execution has its own concurrency model (CUDA streams, warp scheduling). The Anthropic multi-hardware precision bug shows how concurrency assumptions break across heterogeneous hardware.
- **systems-forge**: Lock-free data structures rely on understanding linked lists and queues at the pointer level. Ring buffers (LMAX Disruptor) are covered in array-based data structures.

## Deep-Dive Questions

### 1. "Go uses goroutines (M:N threading). Java uses 1:1 threading. Rust uses 1:1 by default but supports async/await for M:N. What are the trade-offs? When would you choose each model for a high-concurrency service?"

**A strong answer touches on:**
- Go's M:N model excels at I/O-bound workloads with many concurrent connections (typical web services). Cheap goroutines mean you can afford one-per-connection without thread pool management.
- Java's 1:1 model has mature tooling (profilers, debuggers understand OS threads) but doesn't scale past ~10K threads. Virtual threads (Loom) fix this but are newer and the ecosystem is still adapting.
- Rust's async model gives zero-cost M:N scheduling but requires "coloring" functions (async vs sync) which infects the entire call stack. The ownership model prevents data races at compile time — no runtime cost.
- The key trade-off is between developer productivity (Go), ecosystem maturity (Java), and performance/safety guarantees (Rust). For a latency-sensitive service, Rust's lack of GC is a real advantage over Go and Java.

### 2. "Explain the thundering herd problem. Give three real-world scenarios where it occurs (cache stampede, lock release, accept() on a shared socket). For each, explain the mitigation strategy."

**A strong answer touches on:**
- Cache stampede: many threads simultaneously miss an expired cache key and hit the database. Mitigate with probabilistic early expiration (randomly refresh before TTL), single-flight / request coalescing (one thread regenerates, others wait on the result), or stale-while-revalidate.
- Lock release with `broadcast`: all waiters wake, only one can proceed. Mitigate by using `signal` instead of `broadcast` when only one waiter should proceed, or by using `FUTEX_WAKE` with count=1.
- `accept()` on shared socket: all worker processes wake for one connection. Mitigate with `SO_REUSEPORT` (kernel distributes connections across sockets) or `EPOLLEXCLUSIVE` (only one epoll waiter is woken).
- The general principle: wake only as many waiters as can actually make progress. Over-notification wastes CPU and causes context switch storms.

### 3. "Redis is single-threaded but handles 100K+ operations per second. Explain how this is possible. What are the limitations? When did the Redis team add multi-threading and for what specifically?"

**A strong answer touches on:**
- Redis operations are in-memory and simple (O(1) for GET/SET). The bottleneck is network I/O, not computation. A single core can process millions of simple in-memory operations per second.
- `epoll`-based event loop handles thousands of connections without blocking. No locks, no context switches, perfect cache locality.
- Limitations: can't use multiple CPU cores for computation, CPU-bound operations (like `KEYS *` or large `SORT`) block all clients, max throughput bounded by single-core speed.
- Redis 6.0 added `io-threads` for network I/O parsing/writing only. Command execution remains single-threaded. This was because network I/O consumed 30-40% of CPU time on high-throughput instances, and offloading it to helper threads improved throughput by ~2x without changing the consistency model.

### 4. "MVCC lets readers and writers proceed without blocking each other. Explain how this relates to the readers-writers problem from this module. What's the trade-off PostgreSQL makes by keeping old row versions?"

**A strong answer touches on:**
- The textbook readers-writers problem has three strategies: reader-priority (writers starve), writer-priority (readers starve), fair (neither starves, lower throughput). All involve blocking.
- MVCC eliminates the read-write conflict entirely: readers see a snapshot, writers create new versions. This is strictly better than any locking strategy for read-heavy workloads.
- PostgreSQL's trade-off: old row versions (dead tuples) accumulate in the heap. VACUUM must periodically clean them. Under write-heavy workloads, table and index bloat can cause significant performance degradation. This is operational pain — VACUUM tuning is one of the most common PostgreSQL issues in production.
- InnoDB (MySQL) stores old versions in undo logs instead of the main heap, which avoids heap bloat but adds complexity to rollback and read-path.
- This connects to [[../../03_databases/03_transactions/transactions|Databases — Transactions]] for MVCC implementation details and isolation level trade-offs

### 5. "Anthropic serves Claude across AWS Trainium, NVIDIA GPUs, and Google TPUs simultaneously. A bug in the XLA:TPU compiler's approximate top-k caused token corruption due to bf16/fp32 precision mismatches. How is this a concurrency problem? What does it teach about multi-hardware equivalence in distributed systems?"

**A strong answer touches on:**
- This is a concurrency/scheduling problem because the request router non-deterministically assigns requests to different hardware — analogous to a scheduler assigning threads to different CPU cores. The system assumed all paths produce identical results.
- The precision mismatch only manifested at decision boundaries (near-tied logits), making it intermittent and hard to reproduce — classic characteristics of concurrency bugs.
- IEEE 754 allows implementation latitude in intermediate precision. bf16 has only 7 bits of mantissa vs fp32's 23 bits. For top-k comparisons where two tokens differ by less than bf16's precision, the comparison result is non-deterministic across hardware.
- The broader lesson: any system with replicated execution paths (load-balanced replicas, RAID parity checks, distributed consensus) must verify that the paths are truly equivalent. "Same code, different hardware" does not guarantee identical behavior for floating-point operations.
- This connects to OS concepts: FPU control word, compiler optimization levels affecting float operations, and how the OS manages floating-point state across context switches.
- See also [[../../04_distributed_systems/02_replication/replication|Distributed Systems — Replication]] for how replicated execution paths can diverge, and [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|AI/ML — Inference Serving]] for multi-hardware serving architecture

### 6. "You're designing a high-throughput message broker (like a simplified Kafka partition). Should the internal buffer between the network I/O thread and the persistence thread use locks, a lock-free ring buffer, or an event loop model? What are the trade-offs at 1M messages/second?"

**A strong answer touches on:**
- At 1M msg/sec, each message has a budget of ~1 μs. Lock acquisition alone (25ns uncontended, up to 10 μs contended) could consume a significant fraction of the budget under contention.
- A lock-free ring buffer (LMAX Disruptor pattern) eliminates lock overhead: ~40ns per enqueue. CAS retry under contention is cheaper than sleep/wake cycles. This is what Kafka's internal queues and Aeron (another high-performance messaging system) use.
- An event loop model (single thread) avoids the inter-thread communication problem entirely but can't utilize multiple cores. At 1M msg/sec, you likely need multiple cores for parsing + validation + persistence.
- The practical answer: lock-free ring buffer between I/O and persistence threads, with batch processing (handle N messages per wake-up) to amortize overhead. This is essentially what modern high-performance message brokers do.
- This connects to [[04_persistence]] for fsync/WAL batching trade-offs and [[../../04_distributed_systems/06_stream_processing/stream_processing|Distributed Systems — Stream Processing]] for Kafka's internal architecture

## Recommended Reading

### Blog Posts and Articles
- **Anthropic "Intermittent Infrastructure Bugs" (September 2025 postmortem)** — Multi-hardware precision bugs in production inference serving. A real concurrency/equivalence bug at the intersection of OS floating-point handling and ML systems.
- **Julia Evans "What happens when you run a process"** — Process lifecycle visualization that connects OS concepts to observable behavior.
- **Brendan Gregg's blog on Linux performance tools** — Essential for diagnosing concurrency bottlenecks (perf, bpftrace, flame graphs for lock contention).
- **"The LMAX Architecture" (Martin Fowler, 2011)** — The definitive case study for lock-free inter-thread messaging in financial systems.
- **"Mechanical Sympathy" blog (Martin Thompson)** — Deep dives into hardware-level concurrency: cache lines, memory barriers, false sharing.

### Textbook References

| Topic | OSTEP | DDIA | Other |
|-------|-------|------|-------|
| Threads and concurrency intro | Ch. 26: Concurrency Introduction | — | Tanenbaum MOS Ch. 2.4 |
| Thread API (pthreads) | Ch. 27: Thread API | — | Stevens APUE Ch. 11-12 |
| Locks | Ch. 28: Locks | — | Herlihy & Shavit "Art of Multiprocessor Programming" Ch. 7 |
| Lock-based data structures | Ch. 29: Lock-based Structures | — | Herlihy & Shavit Ch. 9-13 |
| Condition variables | Ch. 30: Condition Variables | — | — |
| Semaphores | Ch. 31: Semaphores | — | Dijkstra's original paper |
| Concurrency bugs | Ch. 32: Common Bugs | — | — |
| Event-based concurrency | Ch. 33: Event-based Concurrency | — | libuv documentation, Node.js design |
| MVCC and concurrency control | — | Ch. 7: Transactions | — |
| Distributed concurrency | — | Ch. 8-9: Distributed Issues | — |
| Lock-free programming | — | — | Herlihy & Shavit Ch. 5-6; "Is Parallel Programming Hard?" (McKenney) |

## Exercises

### 1. Bounded Buffer (`exercises/bounded_buffer.py`)

Build a bounded buffer (producer-consumer queue) with explicit backpressure — when the buffer is full, producers block. When the buffer is empty, consumers block. Add monitoring: track queue depth over time, cumulative producer wait time, and cumulative consumer idle time.

**System design connection**: Kafka partitions are essentially distributed bounded buffers. Your backpressure mechanism here is analogous to Kafka's `max.block.ms` on producers. When a Kafka partition fills up (or the broker is slow), producers block — exactly your bounded buffer's behavior. Understanding backpressure at the primitive level helps you reason about flow control in any queuing system.

### 2. Lock Implementations (`exercises/lock_implementations.py`)

Implement a spin lock (using test-and-set via `threading` atomics), a blocking mutex (using `threading.Condition`), and a read-write lock. Benchmark them under different contention levels: low (2 threads, long critical section), medium (8 threads, short critical section), and high (32 threads, mixed workload).

**System design connection**: Database row-level locks use similar primitives. Understanding lock overhead and contention scaling helps you reason about database throughput under concurrent writes, connection pool sizing, and when to choose optimistic vs pessimistic concurrency control.
