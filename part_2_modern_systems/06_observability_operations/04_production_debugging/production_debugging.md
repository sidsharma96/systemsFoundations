# Production Debugging

## What Is It?

Production debugging is the systematic process of diagnosing issues in live systems under real traffic. It is fundamentally different from debugging code on your laptop: you cannot add print statements, you cannot attach a debugger, you cannot stop the world, and the problem might only manifest under specific traffic patterns at specific scale. A deadlock that never appears in your integration tests surfaces at 3 AM when a burst of concurrent requests hits a code path your load tests never exercised. A memory leak that takes 72 hours to cause an OOM kill is invisible in a 20-minute test run.

Production debugging requires a **framework**, not just intuition. The engineers who resolve incidents fastest are not the ones with the deepest knowledge of any single component -- they are the ones who systematically narrow the search space, gathering data before forming hypotheses, and testing hypotheses without making things worse. This is a learnable skill, and it is tested explicitly in every staff-level interview: "Your p99 latency doubled -- walk me through your debugging approach."

This module teaches four debugging domains -- **latency**, **memory**, **database**, and **distributed systems** -- each with specific tools, patterns, and decision trees. By the end, you should be able to pick up a page at 3 AM, look at a dashboard, and within 5 minutes know which category the problem falls into and what to investigate next.

---

## How It Works

### Systematic Debugging Framework

The most important thing about production debugging is having a process. Without one, you thrash: jumping between hypotheses, running commands that produce noise, and wasting the most precious resource in an incident -- time.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
flowchart TD
    A["1. DEFINE THE PROBLEM<br/>What metric changed?<br/>When did it start?<br/>How severe is it?<br/>Who is affected?"] --> B["2. GATHER DATA<br/>Metrics dashboards<br/>Logs (structured, errors)<br/>Traces (request-level)<br/>Recent changes (deploys, configs)"]
    B --> C["3. FORM HYPOTHESIS<br/>What could explain ALL<br/>the observed symptoms?<br/>Not just one — ALL of them"]
    C --> D["4. TEST HYPOTHESIS<br/>Can you prove or disprove it<br/>WITHOUT making things worse?<br/>Read-only queries, not mutations"]
    D --> E{Confirmed?}
    E -->|Yes| F["5. MITIGATE<br/>Fix or rollback<br/>Communicate status<br/>Document findings"]
    E -->|No| G["6. ITERATE<br/>Refine hypothesis<br/>Gather more data<br/>Widen search scope"]
    G --> C

    style A fill:#3b4252,stroke:#a3be8c,color:#eceff4
    style B fill:#3b4252,stroke:#88c0d0,color:#eceff4
    style C fill:#3b4252,stroke:#ebcb8b,color:#eceff4
    style D fill:#3b4252,stroke:#d08770,color:#eceff4
    style E fill:#434c5e,stroke:#81a1c1,color:#eceff4
    style F fill:#3b4252,stroke:#a3be8c,color:#eceff4
    style G fill:#3b4252,stroke:#bf616a,color:#eceff4
```

**The number one mistake is jumping straight to step 3 without doing steps 1 and 2.** You hear "latency is high" and immediately SSH into a box to check CPU. But you have not asked: high for whom? Since when? Which endpoints? Which regions? Defining the problem precisely cuts the search space in half before you run a single command.

**Key principles of the framework:**

| Principle | Why It Matters | Anti-Pattern |
|-----------|---------------|--------------|
| **Define before investigating** | A precise problem statement eliminates 50% of possibilities | "Latency is high" (for whom? since when? which endpoint?) |
| **Gather data, then hypothesize** | Data prevents tunnel vision | Jumping to "must be the database" without checking metrics |
| **Hypothesis must explain ALL symptoms** | Prevents solving the wrong problem | Fixing a slow query when the real issue is network partition |
| **Test without making it worse** | Read-only investigation first | Running `ALTER TABLE` during an incident |
| **Time-bound each step** | Prevents rabbit holes | Spending 30 minutes reading code when a rollback would fix it |

---

### The First 5 Minutes

When you get paged, the goal of the first 5 minutes is to **narrow the search space**, not to find the root cause. You are triaging, not diagnosing. Run through this decision tree top to bottom -- each check either confirms or eliminates an entire category of causes.

```
THE FIRST 5 MINUTES — Decision Tree
═══════════════════════════════════════════════════════════════

  [PAGE RECEIVED: "Service X latency/errors elevated"]
                          │
                          v
  ┌─────────────────────────────────────────────────────┐
  │ 1. CHECK DEPLOYMENT TIMELINE                        │
  │    Did anything deploy in the last 2 hours?         │
  │    ─ Code deploy? Config change? Feature flag?      │
  │    ─ Infrastructure change? K8s rollout?            │
  │    ─ Database migration?                            │
  │                                                     │
  │    Tools: deployment dashboard, git log, CI/CD      │
  │    pipeline, kubectl rollout history                │
  └───────────────────────┬─────────────────────────────┘
              ┌───────────┴───────────┐
              v                       v
        [YES: recent                [NO: nothing
         change found]               changed]
              │                       │
              v                       v
  ┌────────────────────┐  ┌─────────────────────────────┐
  │ STRONG CANDIDATE:  │  │ 2. CHECK DEPENDENT SERVICES │
  │ Correlate timing   │  │    Are downstream services  │
  │ of deploy with     │  │    having issues?            │
  │ onset of symptoms. │  │    ─ Database healthy?       │
  │ Consider rollback. │  │    ─ Cache (Redis) healthy?  │
  │                    │  │    ─ Third-party APIs ok?    │
  │ 70-80% of issues   │  │    ─ DNS/service discovery?  │
  │ are caused by      │  │                             │
  │ recent changes.    │  │    Tools: dependency status  │
  └────────────────────┘  │    page, service mesh dash   │
                          └──────────────┬──────────────┘
                                         │
                                         v
                          ┌─────────────────────────────┐
                          │ 3. CHECK RESOURCE USAGE     │
                          │    ─ CPU > 80%? (throttling) │
                          │    ─ Memory > 90%? (OOM)    │
                          │    ─ Disk > 90%? (writes    │
                          │      failing)               │
                          │    ─ Network errors? (TCP   │
                          │      retransmits, drops)    │
                          │                             │
                          │    Tools: top, htop, free,  │
                          │    iostat, K8s metrics      │
                          └──────────────┬──────────────┘
                                         │
                                         v
                          ┌─────────────────────────────┐
                          │ 4. CHECK ERROR RATES        │
                          │    ─ New error types?       │
                          │    ─ Error rate vs. normal  │
                          │      baseline?              │
                          │    ─ Errors from specific   │
                          │      endpoint/user/region?  │
                          │                             │
                          │    Tools: error tracking    │
                          │    (Sentry, Datadog APM),   │
                          │    structured log queries   │
                          └──────────────┬──────────────┘
                                         │
                                         v
                          ┌─────────────────────────────┐
                          │ 5. CHECK TRAFFIC PATTERNS   │
                          │    ─ Traffic volume normal? │
                          │    ─ Unusual traffic shape? │
                          │      (spike, geographic     │
                          │       shift, bot traffic)   │
                          │    ─ Upstream service       │
                          │      sending more traffic?  │
                          │                             │
                          │    Tools: load balancer     │
                          │    metrics, RPS dashboards  │
                          └─────────────────────────────┘

  After 5 minutes, you should know:
  ─ Was there a recent change? (likely cause)
  ─ Is a dependency down? (investigate dependency)
  ─ Is it a resource problem? (CPU/mem/disk/net)
  ─ Is it an error problem? (new errors appearing)
  ─ Is it a traffic problem? (volume or pattern change)

  This narrows your search from "anything" to one category.
```

**Common mistakes in the first 5 minutes:**
- **Skipping the deployment check.** This is always step 1. Always.
- **SSH-ing into a random box.** You should be looking at aggregate dashboards, not individual hosts. A single host might be fine while the fleet is on fire.
- **Reading code.** In the first 5 minutes, you do not have time to read code. You are looking at dashboards, metrics, and deployment timelines.
- **Making changes.** The first 5 minutes are read-only. Do not restart services, do not run migrations, do not change config. Gather data first.

---

### Latency Debugging

Latency problems are the most common production issues. The first question to answer: **is the problem CPU-bound, I/O-bound, network-bound, or lock-contention-bound?** Each has completely different tools and solutions.

```
LATENCY DEBUGGING — Decision Tree
═══════════════════════════════════════════════════════════════

  [SYMPTOM: Service latency is elevated]
                    │
                    v
            ┌───────────────┐
            │ Check CPU     │
            │ utilization   │
            └───────┬───────┘
          ┌─────────┴──────────┐
          v                    v
    [CPU HIGH               [CPU LOW
     (> 70-80%)]             but latency high]
          │                    │
          v                    v
  ┌────────────────┐   ┌───────────────┐
  │ CPU-BOUND      │   │ Check I/O     │
  │                │   │ wait (iowait) │
  │ ─ Flame graph  │   └───────┬───────┘
  │   (perf, async │     ┌─────┴──────┐
  │    -profiler)  │     v            v
  │ ─ Hot function │  [iowait      [iowait
  │   analysis     │   HIGH]        LOW]
  │ ─ CPU cgroup   │     │            │
  │   throttling?  │     v            v
  │   (K8s limits) │  ┌──────────┐ ┌──────────────┐
  │ ─ GC pauses?   │  │ I/O-BOUND│ │ Check network│
  │   (JVM, Go)    │  │          │ │ and locks    │
  └────────────────┘  │ ─ Disk   │ └──────┬───────┘
                      │   latency│   ┌────┴─────┐
                      │ ─ DB     │   v          v
                      │   queries│ [Network   [Lock
                      │ ─ Conn   │  latency]   contention]
                      │   pool   │   │          │
                      │   waits  │   v          v
                      └──────────┘ ┌────────┐ ┌───────────┐
                                   │NETWORK │ │CONTENTION │
                                   │        │ │           │
                                   │─ TCP   │ │─ Mutex    │
                                   │ retrans│ │  wait time│
                                   │─ DNS   │ │─ DB lock  │
                                   │ timeout│ │  waits    │
                                   │─ TLS   │ │─ Thread   │
                                   │ handshk│ │  pool sat.│
                                   └────────┘ └───────────┘
```

#### CPU-Bound Latency

When CPU is the bottleneck, your primary tool is the **flame graph**.

```
Reading a Flame Graph:
═══════════════════════════════════════════════════════════════

  A flame graph shows the call stack (y-axis) over time (x-axis width).
  Width = proportion of CPU time spent in that function.

  ┌─────────────────────────────────────────────────────────┐
  │                    main()                               │ 100%
  ├───────────────────────────────┬─────────────────────────┤
  │        handleRequest()        │      gcWorker()         │  70% / 30%
  ├──────────────────┬────────────┤                         │
  │  parseJSON()     │serializeDB│                         │  40% / 30%
  ├──────┬───────────┤Result()   │                         │
  │alloc │ validate  │           │                         │  15% / 25%
  │Buffer│ Schema()  │           │                         │
  └──────┴───────────┴───────────┴─────────────────────────┘

  Reading this flame graph:
  ─ 30% of CPU is in GC → investigate heap pressure, allocation rate
  ─ 40% in parseJSON → is JSON parsing the bottleneck? Check payload sizes
  ─ 25% in validateSchema → is schema validation too expensive?

  The widest bars at the TOP of the stack are what matters.
  Wide bars at the bottom (main, handleRequest) just mean
  "everything runs under this" — not interesting.

  Tools:
  ─ Linux perf:       perf record -F 99 -g -p PID && perf script | stackcollapse | flamegraph.pl
  ─ async-profiler:   asprof -d 30 -f flame.html PID          (JVM, low overhead)
  ─ Go pprof:         go tool pprof -http=:8080 http://localhost:6060/debug/pprof/profile
  ─ py-spy:           py-spy record -o flame.svg --pid PID     (Python, no restart needed)
```

**CPU throttling in Kubernetes** is a silent killer. Your service has a CPU limit of 2 cores, but it briefly needs 4 cores for a burst. Kubernetes throttles it -- the process is paused until its quota resets. CPU utilization looks fine (you are using 2 cores on average), but latency spikes because of throttling periods.

```
K8s CPU Throttling Detection:
═══════════════════════════════════════════════════════════════

  # Check if your container is being throttled:
  $ cat /sys/fs/cgroup/cpu/cpu.stat
  nr_periods 100000
  nr_throttled 45000        ← 45% of periods were throttled!
  throttled_time 890000000  ← 890ms total throttle time

  Prometheus query:
    rate(container_cpu_cfs_throttled_periods_total[5m])
    / rate(container_cpu_cfs_periods_total[5m])

  If > 10%, you are being throttled. Solutions:
  ─ Increase CPU limit (costs money)
  ─ Optimize hot path (reduce burst CPU need)
  ─ Remove CPU limit entirely (use requests only — controversial but Google recommends it)
```

#### I/O-Bound Latency

When CPU is low but latency is high, check I/O wait.

```
I/O Debugging Checklist:
═══════════════════════════════════════════════════════════════

  $ vmstat 1 5
  procs -----------memory---------- ---swap-- -----io---- -system-- ------cpu-----
   r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st
   1  4      0 102400  10240 512000    0    0  8000  2000  500  200  5  2 40 53  0
                                                                            ^^
                                                          iowait = 53% ────┘
  b = 4 processes blocked on I/O

  High iowait → processes are waiting for disk. Investigate:
  ─ Disk latency:  iostat -x 1
  ─ Which process: iotop -a
  ─ What files:    strace -e trace=read,write -p PID (careful: adds overhead)

  Common causes:
  ─ Database doing sequential scan (missing index)
  ─ Logging to disk synchronously
  ─ Compaction running (LSM-tree, RocksDB, Cassandra)
  ─ WAL fsync under heavy write load
  ─ Swap usage (memory pressure causing disk I/O)
```

**Connection pool exhaustion** is a specific I/O-related latency pattern that appears as low CPU, low I/O, but high latency:

```
Connection Pool Exhaustion:
═══════════════════════════════════════════════════════════════

  Application Thread Pool (50 threads):
  ┌─────────────────────────────────────────────────────────┐
  │ Thread 1: [████████░░░░░░░░░░░░] waiting for DB conn   │
  │ Thread 2: [████████░░░░░░░░░░░░] waiting for DB conn   │
  │ Thread 3: [████████░░░░░░░░░░░░] waiting for DB conn   │
  │ ...                                                     │
  │ Thread 50: [████████░░░░░░░░░░░] waiting for DB conn   │
  └─────────────────────────────────────────────────────────┘
                          │
                          v
  Database Connection Pool (max_size=10):
  ┌─────────────────────────────────────────────────────────┐
  │ Conn 1: [██████████████████████] executing slow query   │
  │ Conn 2: [██████████████████████] executing slow query   │
  │ ...                                                     │
  │ Conn 10: [█████████████████████] executing slow query   │
  └─────────────────────────────────────────────────────────┘
  Queue: [40 threads waiting...] ← timeout after 30s

  Symptoms:
  ─ CPU low, I/O low, latency high
  ─ Threads blocked on pool.getConnection()
  ─ Eventually: connection timeout errors
  ─ New requests queue up → latency grows linearly with queue depth

  Diagnosis:
  ─ Check pool metrics: active connections, idle connections, wait count, wait time
  ─ HikariCP (JVM): hikaricp_connections_active, hikaricp_connections_pending
  ─ pgbouncer: SHOW POOLS; (sv_active, sv_idle, cl_waiting)

  Root causes:
  ─ Slow queries holding connections too long
  ─ Long transactions (BEGIN without COMMIT)
  ─ Connection leak (code path that doesn't return connection to pool)
  ─ Pool too small for the traffic volume
```

#### Sporadic Latency Spikes

The hardest latency problems are intermittent. They do not show up as sustained high latency -- they appear as periodic spikes in p99 or p999, while p50 looks fine.

```
Sporadic Latency Spikes — Cause Map:
═══════════════════════════════════════════════════════════════

  [p99 spikes but p50 is fine]
              │
    ┌─────────┼─────────┬──────────────┬───────────────┐
    v         v         v              v               v
  GC        Noisy     Background     TCP             Lock
  Pauses    Neighbor  Jobs           Retransmits     Contention
    │         │         │              │               │
    v         v         v              v               v
  JVM:      Shared    Cron jobs,     Network          Mutex
  GC logs,  infra:    compaction,    partitions,      waits,
  -XX:+     K8s node, log rotation,  packet loss,     DB row
  PrintGC   VM host,  backup jobs    congested        locks,
  Details   EBS I/O                  switch           advisory
                                                      locks
  Go:       AWS:      Cassandra:     Check:
  GODEBUG=  Check     nodetool       ss -ti
  gctrace=1 instance  compaction     (retransmits)
            type      stats          netstat -s
            (t2/t3                   (TCP errors)
             burst?)

  Investigation strategy:
  1. Correlate spike timing with GC logs → periodic? (GC)
  2. Check if all pods spike simultaneously → shared infra (noisy neighbor)
  3. Check if spikes align with cron schedule → background job
  4. Check TCP retransmit metrics → network issue
  5. Check lock wait metrics → contention
```

---

### Memory Debugging

Memory issues in production range from gradual leaks that take days to manifest to sudden OOM kills that crash your service. Understanding how process memory works is essential for diagnosing these problems.

```
Process Memory Layout:
═══════════════════════════════════════════════════════════════

  Virtual Address Space (what the OS gives your process)
  ┌─────────────────────────────────────────────────────────┐
  │ Stack (thread stacks — grows downward)                  │
  │   ─ Default 1 MB per thread in Linux                    │
  │   ─ 1000 threads = 1 GB of virtual memory               │
  │   ─ But RSS (actual pages) much less (stack pages       │
  │     are allocated on demand)                            │
  ├─────────────────────────────────────────────────────────┤
  │ Memory-mapped files (mmap)                              │
  │   ─ Shared libraries (.so files)                        │
  │   ─ Memory-mapped DB files (RocksDB, LMDB)             │
  │   ─ Not counted in heap but IS counted in RSS           │
  ├─────────────────────────────────────────────────────────┤
  │ Heap (malloc, new, runtime allocations)                 │
  │   ─ This is what your application mostly uses           │
  │   ─ Managed by runtime (JVM heap, Go heap, Python)      │
  │   ─ Grows upward                                        │
  ├─────────────────────────────────────────────────────────┤
  │ BSS (uninitialized globals)                             │
  ├─────────────────────────────────────────────────────────┤
  │ Data (initialized globals)                              │
  ├─────────────────────────────────────────────────────────┤
  │ Text (code — read-only, shared across processes)        │
  └─────────────────────────────────────────────────────────┘

  Key metrics:
  ─ VSS (Virtual Set Size): total virtual address space.
    Usually very large, mostly irrelevant.
  ─ RSS (Resident Set Size): physical memory actually used.
    THIS is what matters for OOM kills.
  ─ Heap: memory managed by the language runtime.
    RSS = Heap + Stack + mmap + native buffers + runtime overhead

  CRITICAL: RSS > Heap. If your JVM heap is 4 GB but RSS is 8 GB,
  the other 4 GB is off-heap: native buffers (Netty), mmap, thread
  stacks, JNI allocations, class metadata (Metaspace).
```

#### Memory Leak Patterns

```
Memory Debugging — Pattern Recognition:
═══════════════════════════════════════════════════════════════

  Pattern 1: GRADUAL GROWTH (memory leak)
  ┌──────────────────────────────────────────────┐
  │ RSS                                    ╱     │
  │  ▲                              ╱─────       │
  │  │                       ╱─────╱              │
  │  │                ╱─────╱                     │
  │  │         ╱─────╱                            │
  │  │  ╱─────╱                                   │
  │  │─╱                                          │
  │  └─────────────────────────────────────▶ time │
  └──────────────────────────────────────────────┘
  Causes:
  ─ Growing maps/caches without eviction policy
  ─ Unclosed resources (DB connections, file handles, HTTP clients)
  ─ Circular references preventing GC (Python, JVM weak refs)
  ─ Event listeners registered but never removed
  ─ Go goroutine leak (goroutines waiting on channel nobody sends to)

  Diagnosis:
  ─ Heap dump comparison: dump at T, dump at T+1hr, diff the two
  ─ JVM: jmap -dump:live,format=b,file=heap.hprof PID → open in Eclipse MAT
  ─ Go: go tool pprof http://localhost:6060/debug/pprof/heap
  ─ Python: objgraph, tracemalloc


  Pattern 2: SUDDEN SPIKE (large allocation)
  ┌──────────────────────────────────────────────┐
  │ RSS           │                              │
  │  ▲            │ OOM kill                     │
  │  │       ╱────┤                              │
  │  │      ╱     │                              │
  │  │─────╱      │                              │
  │  │            │                              │
  │  └─────────────────────────────────────▶ time │
  └──────────────────────────────────────────────┘
  Causes:
  ─ Loading entire dataset into memory (SELECT * without LIMIT)
  ─ Batch processing without streaming (loading 10M rows into a list)
  ─ Deserializing massive JSON/protobuf payloads
  ─ Memory-mapped file suddenly faulted into memory

  Diagnosis:
  ─ Correlate timing with specific request or batch job
  ─ Check request payload sizes (outlier large request?)
  ─ Check batch job scheduling


  Pattern 3: OOM KILLS (container limit reached)
  ┌──────────────────────────────────────────────┐
  │ RSS              ┌─── K8s memory limit (4Gi) │
  │  ▲           ╱───┤                           │
  │  │        ╱──    │ ← OOM killed here         │
  │  │     ╱──       │   (exit code 137)         │
  │  │──╱──          │                           │
  │  │╱              │                           │
  │  └─────────────────────────────────────▶ time │
  └──────────────────────────────────────────────┘
  Key insight: K8s OOM kill is based on RSS, not heap.
  Your JVM heap might be 2 GB, but RSS = heap + metaspace +
  native memory + thread stacks + mmap = 4+ GB.

  Diagnosis:
  ─ Check cgroup memory stats:
    $ cat /sys/fs/cgroup/memory/memory.usage_in_bytes
    $ cat /sys/fs/cgroup/memory/memory.limit_in_bytes
    $ cat /sys/fs/cgroup/memory/memory.oom_control
  ─ dmesg | grep -i "oom\|killed" (kernel OOM killer logs)
  ─ kubectl describe pod POD_NAME (look for OOMKilled in status)

  JVM-specific: RSS >> heap because of:
  ─ Metaspace (class metadata): -XX:MaxMetaspaceSize
  ─ Thread stacks: -Xss * thread_count (default 1 MB * 200 threads = 200 MB)
  ─ Direct byte buffers (Netty): -XX:MaxDirectMemorySize
  ─ Code cache (JIT compiled code): -XX:ReservedCodeCacheSize
  ─ GC overhead: G1 remembers set, card tables
  ─ Native memory from JNI calls

  Rule of thumb: Set K8s memory limit to JVM max heap * 1.5 to 2x
```

---

### Database Debugging

Database issues are among the most impactful production problems because the database is typically on the critical path for every request. A slow database makes everything slow.

#### Slow Query Analysis

```
EXPLAIN ANALYZE — Reading the Output:
═══════════════════════════════════════════════════════════════

  EXPLAIN ANALYZE SELECT u.name, o.total
  FROM users u JOIN orders o ON u.id = o.user_id
  WHERE o.created_at > '2024-01-01'
  AND o.status = 'shipped';

  Query Plan:
  ┌─────────────────────────────────────────────────────────────────────┐
  │ Hash Join  (cost=1250..45000 rows=5000)                            │
  │   (actual time=120.5..890.2 rows=4800 loops=1)                     │
  │   Hash Cond: (o.user_id = u.id)                                    │
  │   ├─ Seq Scan on orders o  (cost=0..35000 rows=5000)               │
  │   │    (actual time=0.05..750.0 rows=4800 loops=1)    ← PROBLEM   │
  │   │    Filter: (created_at > '2024-01-01' AND status = 'shipped')  │
  │   │    Rows Removed by Filter: 9995200                 ← PROBLEM   │
  │   └─ Hash  (cost=1250..1250 rows=100000)                           │
  │        (actual time=50.0..50.0 rows=100000 loops=1)                │
  │        └─ Seq Scan on users u                                      │
  │             (actual time=0.01..30.0 rows=100000 loops=1)           │
  │ Planning time: 0.5 ms                                              │
  │ Execution time: 892.3 ms                                           │
  └─────────────────────────────────────────────────────────────────────┘

  RED FLAGS in this plan:
  1. Seq Scan on orders: scanning 10M rows to find 4,800. Missing index!
  2. Rows Removed by Filter: 9,995,200 — the filter is doing the work,
     not an index. 99.95% of rows read were discarded.
  3. Actual time 750ms on orders scan — this dominates total time.

  Fix: CREATE INDEX idx_orders_status_created ON orders(status, created_at);

  After index:
  ┌─────────────────────────────────────────────────────────────────────┐
  │ Nested Loop  (cost=5..500 rows=5000)                               │
  │   (actual time=0.1..5.2 rows=4800 loops=1)                        │
  │   ├─ Index Scan using idx_orders_status_created on orders o        │
  │   │    (actual time=0.05..2.1 rows=4800 loops=1)      ← FIXED    │
  │   │    Index Cond: (status = 'shipped' AND created_at > '...')     │
  │   └─ Index Scan using users_pkey on users u                        │
  │        (actual time=0.01..0.01 rows=1 loops=4800)                  │
  │ Planning time: 0.3 ms                                              │
  │ Execution time: 5.8 ms                          ← 150x faster    │
  └─────────────────────────────────────────────────────────────────────┘
```

#### Query Plan Anti-Patterns

```
Common EXPLAIN ANALYZE Red Flags:
═══════════════════════════════════════════════════════════════

  1. SEQUENTIAL SCAN on large table
     Seq Scan on orders (rows=10000000)
     → Missing index for the WHERE clause columns

  2. NESTED LOOP JOIN on large tables
     Nested Loop (actual rows=1000000)
       → Seq Scan on table_a (rows=10000)
       → Seq Scan on table_b (rows=100, loops=10000)
     Total reads: 10000 * 100 = 1,000,000 row reads
     → Consider Hash Join or add index for join condition

  3. SORT with high cost
     Sort (actual time=500..800 rows=1000000)
       Sort Key: created_at
       Sort Method: external merge Disk: 450MB
     → Sort spilled to disk. Add index for ORDER BY column
       or increase work_mem

  4. ROWS REMOVED BY FILTER >> actual rows
     Rows Removed by Filter: 9995200
     Actual rows: 4800
     → Index should be doing this filtering, not a post-scan filter

  5. BITMAP HEAP SCAN with many recheck conditions
     Bitmap Heap Scan on orders
       Recheck Cond: (status = 'shipped')
       Rows Removed by Index Recheck: 500000
     → Bitmap became lossy (too many matching rows),
       falling back to rechecking. Index is not selective enough.

  6. ESTIMATED vs ACTUAL rows wildly different
     (cost=0..100 rows=10)
     (actual time=0..500 rows=1000000)
     → Statistics are stale. Run ANALYZE on the table.
       Bad estimates → bad plan choices.
```

#### Database Lock Debugging

```
PostgreSQL Lock Debugging:
═══════════════════════════════════════════════════════════════

  -- Find blocking queries:
  SELECT
    blocked_locks.pid     AS blocked_pid,
    blocked_activity.query AS blocked_query,
    blocking_locks.pid    AS blocking_pid,
    blocking_activity.query AS blocking_query,
    blocked_activity.wait_event_type,
    now() - blocked_activity.query_start AS blocked_duration
  FROM pg_catalog.pg_locks blocked_locks
  JOIN pg_catalog.pg_stat_activity blocked_activity
    ON blocked_activity.pid = blocked_locks.pid
  JOIN pg_catalog.pg_locks blocking_locks
    ON blocking_locks.locktype = blocked_locks.locktype
    AND blocking_locks.database IS NOT DISTINCT FROM blocked_locks.database
    AND blocking_locks.relation IS NOT DISTINCT FROM blocked_locks.relation
    AND blocking_locks.page IS NOT DISTINCT FROM blocked_locks.page
    AND blocking_locks.tuple IS NOT DISTINCT FROM blocked_locks.tuple
    AND blocking_locks.transactionid IS NOT DISTINCT FROM blocked_locks.transactionid
    AND blocking_locks.pid != blocked_locks.pid
  JOIN pg_catalog.pg_stat_activity blocking_activity
    ON blocking_activity.pid = blocking_locks.pid
  WHERE NOT blocked_locks.granted;

  Common lock scenarios:

  Scenario 1: Long transaction blocks DDL
    Session A: BEGIN; SELECT * FROM users WHERE id = 1;  (holds AccessShareLock)
    Session B: ALTER TABLE users ADD COLUMN email text;  (needs AccessExclusiveLock)
    Session C: SELECT * FROM users;                      (needs AccessShareLock)
    → Session B is blocked by A. Session C is blocked by B.
    → One open transaction blocks the whole table.

  Scenario 2: Row-level lock contention
    Session A: UPDATE accounts SET balance = balance - 100 WHERE id = 1;
    Session B: UPDATE accounts SET balance = balance + 50 WHERE id = 1;
    → B waits for A's row lock. Under high concurrency, this creates a queue.

  Scenario 3: Deadlock
    Session A: UPDATE accounts SET balance = balance - 100 WHERE id = 1;
    Session A: UPDATE accounts SET balance = balance + 100 WHERE id = 2;
    Session B: UPDATE accounts SET balance = balance - 50 WHERE id = 2;
    Session B: UPDATE accounts SET balance = balance + 50 WHERE id = 1;
    → A holds lock on row 1, wants row 2. B holds lock on row 2, wants row 1.
    → PostgreSQL detects this and kills one session (ERROR: deadlock detected).
```

#### Connection Pool Exhaustion and Replication Lag

```
Connection Pool Debugging:
═══════════════════════════════════════════════════════════════

  -- PostgreSQL: check connection usage
  SELECT count(*) AS total,
         count(*) FILTER (WHERE state = 'active') AS active,
         count(*) FILTER (WHERE state = 'idle') AS idle,
         count(*) FILTER (WHERE state = 'idle in transaction') AS idle_in_txn,
         count(*) FILTER (WHERE wait_event_type = 'Lock') AS waiting_on_lock
  FROM pg_stat_activity
  WHERE backend_type = 'client backend';

  -- Find idle in transaction (connection hogs):
  SELECT pid, now() - xact_start AS txn_duration, query
  FROM pg_stat_activity
  WHERE state = 'idle in transaction'
  ORDER BY xact_start;

  Danger: "idle in transaction" means a BEGIN was issued but no
  COMMIT/ROLLBACK. The connection is held, locks are held, and
  VACUUM cannot clean up dead tuples created after the transaction started.

═══════════════════════════════════════════════════════════════

Replication Lag Debugging:
═══════════════════════════════════════════════════════════════

  -- On primary: check replication status
  SELECT client_addr,
         state,
         sent_lsn,
         write_lsn,
         flush_lsn,
         replay_lsn,
         sent_lsn - replay_lsn AS replay_lag_bytes,
         now() - pg_last_xact_replay_timestamp() AS replay_lag_time
  FROM pg_stat_replication;

  Replication lag causes:
  ─ Heavy write load on primary (replica can't keep up)
  ─ Long-running transactions on primary (blocks WAL replay)
  ─ Replica under-provisioned (CPU/IO slower than primary)
  ─ Large transactions (schema migration, bulk load)
  ─ Network issues between primary and replica
  ─ Vacuum operations generating extra WAL

  Impact: Read replicas serve stale data. Users update their
  profile, read from replica, see old data → "my update was lost!"
  Solution: Read-your-writes consistency (route reads after writes
  to primary, or check replication position before serving from replica).
```

---

### Distributed Systems Debugging

Distributed systems debugging is the hardest category because the problem space is enormous: the issue might be in any of N services, any of M network paths, any of K data stores, or in the interaction between them. The signal-to-noise ratio is low, and symptoms in one service often have root causes in a completely different service.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
flowchart TD
    A["Distributed System Issue"] --> B{Error rate pattern?}
    B -->|"~100% errors"| C["Total outage<br/>─ Service completely down<br/>─ Dependency completely down<br/>─ Network partition"]
    B -->|"Elevated but <100%"| D["Partial failure<br/>─ One replica/partition affected<br/>─ One AZ having issues<br/>─ Subset of requests fail"]
    B -->|"Errors growing<br/>over time"| E["Cascading failure<br/>─ One service degraded<br/>─ Others failing due to<br/>  retries/timeouts<br/>─ Thread pool exhaustion"]
    B -->|"Intermittent,<br/>seemingly random"| F["Subtle issue<br/>─ Retry storms<br/>─ Split brain<br/>─ Clock skew<br/>─ Data inconsistency"]

    C --> G["Check: Is the service process running?<br/>Is the load balancer routing?<br/>Is the network reachable?"]
    D --> H["Check: Which requests fail?<br/>Is it tied to a partition key?<br/>A specific host?<br/>A specific AZ?"]
    E --> I["Check: What was the FIRST service<br/>to degrade? Look at timestamps.<br/>Follow the dependency chain backward."]
    F --> J["Check: Trace individual failed requests.<br/>Compare failed vs successful paths.<br/>Look for traffic amplification."]

    style A fill:#3b4252,stroke:#bf616a,color:#eceff4
    style C fill:#3b4252,stroke:#bf616a,color:#eceff4
    style D fill:#3b4252,stroke:#d08770,color:#eceff4
    style E fill:#3b4252,stroke:#ebcb8b,color:#eceff4
    style F fill:#3b4252,stroke:#b48ead,color:#eceff4
```

#### Partial Failures

```
Partial Failure — One Replica Down:
═══════════════════════════════════════════════════════════════

  Load Balancer
       │
       ├──► Replica 1  [HEALTHY]   ← 33% of traffic → 200 OK
       ├──► Replica 2  [UNHEALTHY] ← 33% of traffic → 500/timeout
       └──► Replica 3  [HEALTHY]   ← 33% of traffic → 200 OK

  Symptoms:
  ─ Error rate: ~33% (not 100%, not 0%)
  ─ Latency: bimodal distribution (fast for healthy replicas,
    slow/timeout for unhealthy one)
  ─ Retries: if client retries, error rate drops to ~11%
    (33% * 33% = 11% chance of hitting bad replica twice)
  ─ Users report: "it works sometimes and doesn't work sometimes"

  Debugging:
  1. Check per-instance metrics (not aggregate)
  2. Look for one instance with different CPU/memory/error pattern
  3. Check health checks — is the LB not detecting the failure?
     (health check passes but requests fail = liveness check too lenient)
  4. Check if issue is AZ-specific (AWS us-east-1a down but 1b/1c fine)

  This is why per-instance dashboards matter. Aggregate metrics
  (avg across all replicas) hide partial failures.
```

#### Cascading Failures

```
Cascading Failure — The Domino Effect:
═══════════════════════════════════════════════════════════════

  Timeline of a cascading failure:

  T=0    Database starts slow (disk I/O spike from compaction)
         ─ DB query latency: 50ms → 500ms
         ─ DB CPU: normal

  T=30s  Service A (calls DB) starts queueing requests
         ─ Service A latency: 100ms → 600ms
         ─ Service A thread pool: 50% → 90% utilized
         ─ Service A starts timing out DB calls

  T=60s  Service A thread pool saturated
         ─ Service A: rejecting new requests (503)
         ─ Service B (calls A): starts seeing 503s
         ─ Service B: retries failed calls to A (2x traffic to A!)

  T=90s  Service B thread pool filling up (waiting for A)
         ─ Service B latency: 200ms → 5000ms
         ─ Service C (calls B): starts timing out
         ─ Service D (calls B): starts timing out

  T=120s Full cascade — services A, B, C, D all degraded
         ─ Error rate across all services: 40-60%
         ─ On-call for Service C gets paged
         ─ On-call starts investigating Service C... wrong trail!

  KEY INSIGHT: The on-call for Service C sees C is failing, but the
  root cause is the DATABASE. You must find the FIRST service to
  degrade, then trace backward to its dependencies.

  How to find the root cause:
  1. Plot latency timeline for ALL services on one graph
  2. The service that degraded FIRST is closest to root cause
  3. Check that service's dependencies
  4. Look for the resource that changed (DB disk, network, etc.)

  Prevention:
  ─ Circuit breakers (stop calling a failing dependency)
  ─ Timeouts (don't let threads wait forever)
  ─ Bulkheads (isolate thread pools per dependency)
  ─ Load shedding (reject requests early when overloaded)
  See [[../03_operational_patterns/operational_patterns|Operational Patterns]]
```

#### Retry Storms

```
Retry Storm — Traffic Amplification:
═══════════════════════════════════════════════════════════════

  Normal traffic: 1000 RPS to Service A

  Service A is struggling at 80% capacity:
  ─ 20% of requests fail (timeout)
  ─ Clients retry each failed request 3 times

  Result:
  ─ Original traffic:      1000 RPS
  ─ First retry (20%):      200 RPS
  ─ Second retry (20%):      40 RPS
  ─ Third retry (20%):        8 RPS
  ─ Total actual traffic:  1248 RPS → 125% of original

  But if Service A was already at 80% capacity, 125% puts it over.
  Now 40% of requests fail:
  ─ Original:              1000 RPS
  ─ First retry (40%):      400 RPS
  ─ Second retry (40%):     160 RPS
  ─ Third retry (40%):       64 RPS
  ─ Total:                 1624 RPS → 162% of original

  Now 60% fail... 70%... 80%... the service collapses.

  This is a positive feedback loop:
  failure → retries → more load → more failure → more retries

  Detection:
  ─ Compare inbound RPS at server vs client-side sent RPS
  ─ If server sees more traffic than clients intend to send → retries
  ─ Look for "retry" headers or retry counters in traces

  Prevention:
  ─ Exponential backoff with jitter
  ─ Retry budgets (max 10% of requests can be retries)
  ─ Circuit breakers (stop retrying after N failures)
  ─ Client-side: respect Retry-After headers
```

#### Split Brain and Data Inconsistencies

```
Split Brain Debugging:
═══════════════════════════════════════════════════════════════

  Normal state:
  ┌──────────┐    heartbeat    ┌──────────┐
  │ Leader   │ ◄────────────► │ Follower  │
  │ (writes) │                │ (standby) │
  └──────────┘                └──────────┘

  Network partition:
  ┌──────────┐    ╳ ╳ ╳ ╳     ┌──────────┐
  │ Leader   │                │ Follower  │
  │ (thinks  │                │ (thinks   │
  │  it's    │                │  leader   │
  │  leader) │                │  is dead, │
  │          │                │  promotes │
  │          │                │  self)    │
  └──────────┘                └──────────┘
       │                            │
   Writes go here              Writes ALSO go here
       │                            │
       v                            v
  balance = $100              balance = $50

  After partition heals: TWO leaders, conflicting data.

  Diagnosis:
  ─ Check consensus system health (etcd, ZooKeeper, Consul)
  ─ Check leader election logs for multiple elections
  ─ Check for data inconsistencies across replicas
  ─ Look for network partition events (check ping/connectivity logs)

  Data inconsistency investigation:
  ─ Compare records between two services/databases
  ─ Check event timestamps — where did the histories diverge?
  ─ Check replication lag at time of inconsistency
  ─ Look for out-of-order event processing
  ─ Verify idempotency of operations (was the same operation applied twice?)
```

---

## Production Reality

### Google's SRE Methodology

Google's Site Reliability Engineering book formalizes production debugging into a **"describe, hypothesize, test"** methodology. The core principle is that debugging is a scientific process, not an art:

1. **Describe** the problem with data. Not "the system is slow" but "the p95 latency of the `/api/search` endpoint increased from 200ms to 800ms starting at 14:32 UTC, affecting 15% of requests, correlating with a deployment of commit abc123."

2. **Hypothesize** what could cause all observed symptoms. Google's emphasis: the hypothesis must explain ALL symptoms, not just some. If your hypothesis is "bad query plan" but network errors also increased, your hypothesis is incomplete.

3. **Test** the hypothesis with read-only investigation. Never make changes to test a theory during an active incident unless you are confident in the diagnosis.

Google uses **USE/RED** as the starting framework:
- **USE** (Utilization, Saturation, Errors) for infrastructure resources: CPU, memory, disk, network
- **RED** (Rate, Errors, Duration) for application services: request rate, error rate, latency

Google's strongest operational insight: **"What changed?"** Most production issues are caused by recent changes. The first question in any Google incident is: what was deployed or changed? This alone resolves the majority of incidents.

### Brendan Gregg's Performance Methodology

Brendan Gregg, performance engineer at Netflix and Intel, developed the definitive approach to systems performance debugging. His contributions are foundational:

**The USE Method applied to every resource:**

| Resource | Utilization | Saturation | Errors |
|----------|------------|------------|--------|
| **CPU** | `mpstat -P ALL 1` (per-CPU%) | Run queue length (`vmstat r`) | Machine check exceptions |
| **Memory** | `free -m` (used/total) | Swap usage, OOM events | `dmesg` ECC errors |
| **Disk I/O** | `iostat -xz 1` (%util) | `iostat` avgqu-sz (queue depth) | `/sys/devices/.../errors` |
| **Network** | `sar -n DEV 1` (throughput) | `ss -s` (TCP retransmits) | `ip -s link` (errors, drops) |

**"Linux Performance Analysis in 60 Seconds"** -- Gregg's checklist for the first minute:

```
Brendan Gregg's 60-Second Checklist:
═══════════════════════════════════════════════════════════════

  1. uptime          → load averages (1/5/15 min — is it getting worse?)
  2. dmesg -T | tail → kernel errors (OOM kills, hardware errors, TCP issues)
  3. vmstat 1        → CPU, memory, swap, I/O in one view
  4. mpstat -P ALL 1 → per-CPU utilization (one hot CPU = single-threaded bottleneck)
  5. pidstat 1       → per-process CPU usage (which process is consuming resources?)
  6. iostat -xz 1    → disk I/O latency and utilization (slow disk = slow everything)
  7. free -m         → memory usage (is swap being used? bad.)
  8. sar -n DEV 1    → network throughput (saturated NIC?)
  9. sar -n TCP 1    → TCP stats (retransmits = network issues)
  10. top             → overview (confirm findings from above)

  This checklist is sequential for a reason: each step builds context.
  By step 10, you know if the problem is CPU, memory, disk, or network.
```

**Flame graphs**, invented by Gregg, are the single most important debugging visualization for CPU performance. Before flame graphs, profiling output was tables of function names and percentages -- usable but not intuitive. Flame graphs show the call stack visually, making hot paths immediately obvious. Every major language runtime now supports flame graph generation: `perf` for Linux, `async-profiler` for JVM, `pprof` for Go, `py-spy` for Python.

### Netflix's Full-Cycle Developer Model

Netflix does not have a separate operations team. Engineers who build a service also operate it, debug it, and get paged for it. This "full-cycle developer" model means every Netflix engineer is a production debugger.

Netflix's observability stack that enables this:

| Tool | Purpose | How It Helps Debugging |
|------|---------|----------------------|
| **Atlas** | Dimensional metrics (like Prometheus but at Netflix scale) | Tag-based queries: `name=server.requests, status=500, region=us-east-1, app=api-gateway` -- slice by any dimension during an incident |
| **Edgar** | Distributed tracing (spans, dependencies) | Follow a request across 50+ microservices. Identify which service added latency. |
| **Mantis** | Real-time stream processing for logs and events | Ad-hoc queries over live log streams during an incident -- no waiting for log indexing |
| **Kayenta** | Automated canary analysis | Statistically compare canary metrics to baseline. Catches regressions before they reach 100% of traffic. |

Netflix's key insight: **the team that built the service has the most context for debugging it.** A centralized ops team would need to understand hundreds of services. The owning team knows the code, the failure modes, the dependencies, and the history. This is why "you build it, you run it" has become the industry standard at companies like Amazon, Uber, and Stripe.

### Meta's Scuba: High-Cardinality Debugging

Meta's Scuba is a real-time event data analytics system designed for production debugging at massive scale. It allows engineers to run ad-hoc queries across **billions of events in seconds** during an incident.

Why this matters: traditional monitoring (Prometheus, Grafana) shows pre-aggregated metrics. You can see that p99 latency is high, but you cannot ask "which specific user IDs are experiencing high latency?" or "is the latency correlated with payload size?" Scuba (and its open-source equivalent, Honeycomb) lets you explore high-cardinality data -- slicing by user ID, request path, feature flag state, server version, or any arbitrary dimension.

```
Traditional Monitoring vs. High-Cardinality Exploration:
═══════════════════════════════════════════════════════════════

  Pre-aggregated (Prometheus):
  ─ "p99 latency for /api/search is 800ms"
  ─ Cannot drill down further. Why 800ms? Which requests?

  High-cardinality (Scuba/Honeycomb):
  ─ "p99 latency for /api/search is 800ms"
  ─ "GROUP BY user_region → only us-west-2 is slow"
  ─ "GROUP BY query_type → only 'fuzzy' queries are slow"
  ─ "GROUP BY index_version → only index v3 is slow"
  ─ Root cause: index v3 deployed to us-west-2 has a performance regression

  This is the difference between knowing THAT something is broken
  and knowing WHY it's broken. Honeycomb calls this "observability"
  vs. "monitoring" — the ability to ask arbitrary questions of your
  production data without defining the questions ahead of time.
```

### The "What Changed?" Principle

Studies and industry experience consistently show that **70-80% of production incidents are caused by recent changes**. This is not a heuristic -- it is a statistical fact born from decades of incident postmortems at Google, Amazon, Microsoft, and Meta.

The categories of change to check, in order of likelihood:

```
The "What Changed?" Checklist:
═══════════════════════════════════════════════════════════════

  1. CODE DEPLOY (most common)
     ─ New code version deployed in the last 1-2 hours?
     ─ Check: deployment dashboard, CI/CD pipeline status
     ─ Mitigation: rollback to previous version

  2. CONFIGURATION CHANGE
     ─ Feature flag toggled? Rate limit changed? Timeout adjusted?
     ─ These are often overlooked because they're not "code changes"
     ─ Check: config management system, feature flag dashboard
     ─ Mitigation: revert config change

  3. INFRASTRUCTURE CHANGE
     ─ K8s cluster upgrade? Node scaling event? Network policy change?
     ─ AWS maintenance event? AZ issue?
     ─ Check: infrastructure dashboard, cloud provider status page
     ─ Mitigation: varies (may need to wait for AWS to fix)

  4. TRAFFIC PATTERN CHANGE
     ─ Marketing campaign launched? Bot traffic? DDoS?
     ─ Viral moment (celebrity tweet, HackerNews front page)?
     ─ Check: load balancer metrics, RPS by source
     ─ Mitigation: auto-scaling, rate limiting, CDN caching

  5. DEPENDENT SERVICE CHANGE
     ─ A service you depend on deployed a new version?
     ─ Their response format changed? Their latency increased?
     ─ Check: dependency dashboard, their deployment timeline
     ─ Mitigation: circuit breaker, fallback, contact their team

  6. DATA CHANGE
     ─ A batch job loaded unusual data? A user uploaded a huge file?
     ─ A database migration ran? Partition rebalancing?
     ─ Check: batch job logs, data pipeline status
     ─ Mitigation: varies

  When nothing changed → environmental cause:
  ─ Clock drift, certificate expiration, DNS TTL, cron job overlap
  ─ Seasonal traffic pattern (Black Friday, back-to-school)
  ─ Resource exhaustion over time (disk filling up, connection leak)
```

---

## Complexity / Performance Summary

### Debugging Tools and Their Overhead

| Tool | What It Measures | Overhead | When to Use | Safe in Production? |
|------|-----------------|----------|-------------|-------------------|
| **top/htop** | CPU, memory per process | Negligible | Always — first tool to run | Yes |
| **vmstat** | CPU, memory, I/O, swap | Negligible | First 60 seconds | Yes |
| **iostat** | Disk I/O latency and throughput | Negligible | Disk performance issues | Yes |
| **perf stat** | CPU counters (IPC, cache misses) | Negligible | CPU-bound investigation | Yes |
| **perf record** (flame graph) | CPU call stacks | 1-5% CPU | Identifying hot functions | Yes (brief periods) |
| **async-profiler** (JVM) | CPU and allocation call stacks | <1% | JVM profiling | Yes (designed for prod) |
| **pprof** (Go) | CPU, heap, goroutines, mutex | 1-3% | Go service profiling | Yes (built-in) |
| **py-spy** (Python) | CPU call stacks | ~2% | Python profiling | Yes (no code change) |
| **strace** | System calls | 10-50% | Last resort for I/O debugging | Risky (high overhead) |
| **tcpdump** | Network packets | 5-20% | Network debugging | Risky (CPU + disk) |
| **jmap** (heap dump) | Full heap snapshot | Pauses JVM | Memory leak analysis | Risky (GC pause) |
| **EXPLAIN ANALYZE** | Query execution plan | Runs the query | Slow query analysis | Yes (read-only queries) |
| **pg_stat_activity** | Active queries and locks | Negligible | Connection/lock debugging | Yes |

### Debugging Time Complexity

| Problem Type | Typical Time to Diagnose | Why |
|-------------|------------------------|-----|
| Recent deploy broke something | 5-15 minutes | Correlation with deploy timestamp; rollback fixes it |
| Resource exhaustion (CPU/mem/disk) | 10-30 minutes | Visible in basic metrics; solution usually clear |
| Slow database query | 15-45 minutes | EXPLAIN ANALYZE identifies the issue; fix requires thought |
| Connection pool exhaustion | 20-60 minutes | Need to correlate pool metrics with query patterns |
| Cascading failure | 30-90 minutes | Must trace across multiple services to find root cause |
| Memory leak | 1-8 hours | Requires heap dump analysis, may need to reproduce |
| Intermittent distributed issue | 2-24 hours | Low signal-to-noise; may need to wait for recurrence |
| Data inconsistency | 4-48 hours | Must reconstruct event history across systems |

---

## Connections to Other Modules

Production debugging draws on every systems concept you have learned. This is where the theory becomes viscerally practical.

### Foundations That Enable Debugging

- **[[../../../part_1_foundations/01_operating_systems/01_processes/processes|Module 01: Processes]]** -- CPU debugging requires understanding process scheduling, CPU utilization metrics, context switching overhead, and cgroup limits (K8s CPU throttling). When you see high `sy` (system) CPU in `top`, you know it is kernel time -- likely I/O or syscall overhead, not your application code.

- **[[../../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01: Memory]]** -- Memory debugging requires understanding virtual memory, RSS vs VSS, page faults, and the OOM killer. When a JVM process is OOM-killed despite a "small" heap, the answer is in off-heap memory: mmap, thread stacks, native buffers -- concepts from the virtual memory module.

- **[[../../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Module 01: Concurrency]]** -- Lock contention debugging (mutex waits, deadlocks, priority inversion) connects directly to the concurrency primitives module. Understanding reader-writer locks, condition variables, and lock ordering is essential for diagnosing contention.

- **[[../../../part_1_foundations/03_databases/02_indexing/indexing|Module 03: Indexing]]** -- EXPLAIN ANALYZE output only makes sense if you understand B+ tree index mechanics: why a sequential scan is bad, why composite index column order matters, why a covering index avoids heap access. The indexing module gives you the foundation for database debugging.

- **[[../../../part_1_foundations/03_databases/03_transactions/transactions|Module 03: Transactions]]** -- Connection pool exhaustion and lock contention often trace back to transaction behavior: long-running transactions, isolation level interactions (serializable vs read committed), and the interaction between MVCC and vacuum.

- **[[../../../part_1_foundations/03_databases/04_recovery/recovery|Module 03: Recovery]]** -- WAL corruption and crash recovery debugging connect directly to the recovery module. Understanding WAL, checkpoints, and crash-safe writes helps diagnose data corruption and recovery failures.

- **[[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Module 04: Replication]]** -- Replication lag debugging, stale reads, and split brain scenarios are direct applications of the replication module. Understanding synchronous vs asynchronous replication explains why users see stale data.

- **[[../../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Module 04: Consensus]]** -- Split brain debugging requires understanding consensus protocols. When etcd or ZooKeeper has issues, understanding Raft/ZAB leader election helps you diagnose why a cluster has multiple leaders.

- **[[../../../part_1_foundations/02_networking/01_fundamentals/fundamentals|Module 02: Networking Fundamentals]]** -- Network debugging (TCP retransmits, packet loss, DNS resolution failures, TLS handshake timeouts) is a core debugging domain. When latency is high but CPU and I/O are low, the network is the next suspect. Understanding TCP's retransmission behavior (exponential backoff starting at ~200ms), connection establishment (three-way handshake adding one RTT), and DNS resolution (UDP with fallback to TCP, caching with TTLs) from Module 02 directly informs the "network-bound" branch of the latency debugging decision tree.

- **[[../../../part_5_estimation/11_estimation/estimation|Module 11: Estimation]]** -- Reference numbers from the estimation module are essential for recognizing anomalous values during debugging. If you know that an SSD random read takes ~100μs, a "normal" 10ms disk read in your metrics immediately signals something is wrong (queueing, degraded hardware, wrong storage type). Availability math (99.9% = 43.2 min/month) helps you contextualize error rates during incidents. Throughput estimates help you distinguish "this is expected load" from "this is a traffic anomaly" in the first 5 minutes of triage.

### Observability Modules

- **[[../01_monitoring_metrics/monitoring_metrics|Module 06.01: Monitoring & Metrics]]** -- Metrics are the first data source in any debugging session. The RED and USE methods from the monitoring module define the vocabulary for step 2 (gather data) of the debugging framework. Without metrics, you are debugging blind.

- **[[../02_distributed_tracing/distributed_tracing|Module 06.02: Distributed Tracing]]** -- Traces provide request-level debugging context. When metrics tell you "latency is high," traces tell you "this specific request spent 400ms waiting for the payment service." Trace waterfalls are the primary tool for distributed latency debugging.

- **[[../03_operational_patterns/operational_patterns|Module 06.03: Operational Patterns]]** -- Operational patterns (circuit breakers, canary deployments, load shedding) are the prevention side of debugging. When these patterns fail or are misconfigured, you debug the result. Understanding how a circuit breaker should work is essential for diagnosing why it did not prevent a cascading failure.

### Where Debugging Skills Are Applied

- **Module 09: Deep-Dive Exercises** -- The "Your System Is Broken" category of deep-dive exercises is a direct application of the debugging framework from this module. Every scenario gives you symptoms and asks you to systematically diagnose the root cause.

---

## Deep-Dive Questions

These questions are designed for staff-level interview preparation. Each requires synthesizing knowledge across multiple domains. A strong answer demonstrates a systematic approach, not just pattern matching.

### 1. "Your service's p99 latency doubled after a deployment that only changed business logic, not infrastructure. Walk me through your debugging approach."

> **A strong answer touches on:**
> - Start with the framework: define (which endpoints? which users?), then gather data
> - Check if the latency increase correlates exactly with the deployment timestamp
> - Even "business logic only" changes can cause performance issues: new code path doing more DB queries, larger response payloads, different serialization, changed branching introducing new allocations
> - Check flame graph before/after: is there a new hot function?
> - Check DB query patterns: did the new code introduce a new query or change query parameters (causing different query plans)?
> - Check for regression in GC behavior (more allocations = more GC pauses = p99 impact)
> - The fact that it is p99 (not p50) suggests it affects a subset of requests -- possibly a conditional code path triggered by specific inputs

### 2. "A Java service is OOM-killed every 3 days in production. Heap dumps show nothing unusual. What's happening?"

> **A strong answer touches on:**
> - OOM kill is based on RSS, not JVM heap. If heap dumps look normal, the leak is **off-heap**
> - Off-heap memory sources: Netty direct byte buffers (`-XX:MaxDirectMemorySize`), memory-mapped files, JNI native allocations, Metaspace (class loading leak from dynamic class generation), thread stacks (`-Xss` * thread count)
> - Native Memory Tracking: `-XX:NativeMemoryTracking=summary` and `jcmd PID VM.native_memory summary`
> - Check thread count over time: if threads grow without bound, stack memory grows linearly
> - Check if the service uses a library that does mmap (RocksDB JNI, LMDB) -- mmap'd memory is RSS but not heap
> - Check `/proc/PID/smaps` for memory-mapped regions growing over time
> - The "3 days" pattern suggests a slow leak at ~1-2 MB/hour

### 3. "A microservice that calls 3 downstream services has intermittent timeouts. Only 2% of requests fail, but it's causing customer complaints. How do you debug this?"

> **A strong answer touches on:**
> - 2% failure rate with 3 downstream services could mean one downstream is failing intermittently -- if each has 0.7% failure rate, the aggregate is ~2%
> - Check per-downstream error rates and latency separately, not just the aggregate
> - Use distributed traces: look at the traces for failed requests specifically. Which downstream service timed out? Is it always the same one?
> - Check if failures correlate with specific partitions, geographic regions, or times of day
> - Check for retry storms: if the service retries, a 2% failure rate at the downstream becomes amplified traffic
> - Check connection pool metrics per downstream: is one pool exhausted?
> - Check for head-of-line blocking: is a slow response from one downstream blocking threads that serve other requests?
> - The customer complaints angle: 2% overall might mean 100% for specific users (e.g., users whose data lives on a specific shard)

### 4. "After a database migration added an index, query performance got WORSE for some queries. Explain how this is possible."

> **A strong answer touches on:**
> - New index changes the query planner's cost estimates. A query that previously did a sequential scan now does an index scan -- but if the index is poorly selective (e.g., boolean column with 50/50 distribution), the index scan + heap lookups is slower than a sequential scan
> - Index adds overhead to writes: every INSERT/UPDATE/DELETE must update the new index. Write-heavy workloads slow down.
> - Statistics may not reflect the new index yet (`ANALYZE` not run). Query planner makes bad decisions with stale statistics.
> - Correlation between physical row order and index order: if rows are physically ordered by `created_at` and you add an index on `status`, index scans on `status` produce random I/O to the heap (not sequential)
> - The index may cause PostgreSQL to choose a different join strategy (e.g., nested loop using the index instead of a hash join) that is worse for this specific query's data distribution
> - Possible: the migration locked the table (`CREATE INDEX` without `CONCURRENTLY`), causing query queuing during the migration itself

### 5. "Two services disagree on the state of a user's account. One shows a balance of $100, the other shows $50. Walk through how you'd investigate this data inconsistency."

> **A strong answer touches on:**
> - First: which service is the source of truth? Identify the system of record for balance
> - Check replication lag: if one service reads from a replica, it might be seeing stale data
> - Check event ordering: if balance updates are propagated via events (Kafka), check if events were delivered out of order or duplicated
> - Check for race conditions: two concurrent transactions modifying the balance -- one committed, one rolled back, but the downstream service saw both
> - Check idempotency: was a debit applied twice to one system?
> - Check for split brain: was there a partition event that caused two writes to different leaders?
> - Reconstruct the event history: trace the balance through every modification event with timestamps. Where do the histories diverge?
> - This is a domain where event sourcing helps: with an event log, you can replay history and identify the divergent event

### 6. "Your Kafka consumer lag is growing steadily despite no increase in producer throughput. What are the possible causes?"

> **A strong answer touches on:**
> - Consumer throughput decreased (even though producer throughput is unchanged): slow downstream dependency, consumer processing time increased, GC pauses on consumer
> - Consumer rebalancing: a consumer instance left the group (crash, deployment), triggering a rebalance. During rebalance, no consumption happens. Frequent rebalances = growing lag
> - Consumer committed offsets but did not process: if using auto-commit, offsets advance but if processing fails, messages are effectively lost (not reprocessed)
> - Partition skew: one partition has significantly more data than others, and the consumer for that partition is bottlenecked
> - Consumer is stuck: infinite loop, deadlock, or waiting on an unresponsive external service
> - Deserialization issues: consumer is failing to deserialize certain messages, hitting error handling path (retry loop or dead letter queue processing)
> - Max poll interval exceeded: consumer takes too long between polls, broker considers it dead, triggers rebalance -- repeat

---

## Textbook References

### Primary Texts

- **Site Reliability Engineering** (Beyer, Jones, Petoff, Murphy -- Google, free online)
  - Chapter 12: "Effective Troubleshooting" -- Google's formalized debugging methodology. The "describe, hypothesize, test" framework. This chapter is the single best resource on systematic debugging.
  - Chapter 15: "Postmortem Culture: Learning from Failure" -- How to conduct postmortems that prevent recurrence. The blameless postmortem template. Why "human error" is never a root cause.

- **Systems Performance: Enterprise and the Cloud** (Brendan Gregg)
  - Chapter 2: "Methodology" -- USE method, workload characterization, latency analysis methodology
  - Chapter 3: "Operating Systems" -- CPU, memory, disk, and network performance analysis at the OS level
  - Chapter 6: "CPUs" -- CPU profiling, flame graphs, scheduling analysis
  - Chapter 7: "Memory" -- RSS, VSS, page faults, leak detection, memory profiling
  - This is the definitive reference for systems performance debugging. Gregg's methodology is used by performance engineers at Netflix, Meta, Google, and every major infrastructure company.

- **Designing Data-Intensive Applications** (Kleppmann)
  - Chapter 1: "Reliable, Scalable, and Maintainable Applications" -- Reliability concepts, fault types, SLA/SLO definitions
  - Chapter 5: "Replication" -- Replication lag, consistency models, failure scenarios that cause the distributed debugging problems described in this module
  - Chapter 8: "The Trouble with Distributed Systems" -- Partial failures, unreliable networks, clock skew -- the theoretical foundation for distributed systems debugging
  - Chapter 9: "Consistency and Consensus" -- Split brain, leader election failures, the theoretical foundation for consensus-related debugging

- **Database Internals** (Petrov)
  - Chapter 7: "Log-Structured Storage" -- Compaction behavior that causes I/O spikes, read amplification, write amplification
  - Chapter 13: "Distributed Transactions" -- Failure modes in distributed transactions that lead to data inconsistencies

### Recommended Blog Posts and Resources

- **Brendan Gregg's blog** (brendangregg.com) -- "Linux Performance Analysis in 60 Seconds," flame graph tutorials, USE method checklists. The single best resource for performance debugging.
- **Google SRE Book Chapter 12** (free online) -- "Effective Troubleshooting." Read this chapter before anything else in this module.
- **Charity Majors (Honeycomb)** -- "Observability is a Many-Splendored Thing" and "Debugging Under Fire" -- the philosophy behind high-cardinality debugging and why pre-aggregated metrics are insufficient.
- **Netflix Tech Blog** -- "Full Cycle Developers at Netflix" -- how Netflix's operational model works in practice.
- **Jaana Dogan (Google/AWS)** -- "Debugging Latency in Production" -- practical latency debugging techniques.
- **Julia Evans** -- "Bite Size Linux" and "Bite Size Networking" zines -- accessible explanations of `strace`, `tcpdump`, `perf`, and other Linux debugging tools.

---

## Exercises

### [`debugging_scenarios.md`](exercises/debugging_scenarios.md)

5 structured debugging scenarios, each with a realistic symptom, monitoring data, guided debugging walkthrough, and key insights. This is a Type 2 design/analysis exercise -- fully written, not a stub.

**Scenarios covered:**
1. **P99 latency spike** after a routine deployment
2. **Slow database queries** after a schema migration
3. **Intermittent 503s** from a downstream service
4. **Growing Kafka consumer lag** with no increase in producer throughput
5. **Memory leak** that causes OOM kills every 3-4 days

Each scenario follows the systematic debugging framework from this module: you are given the symptoms, the monitoring data, and asked to walk through your investigation step by step.

**System design connection**: These mirror the debugging scenarios you will face in Module 09 deep-dives and in real production environments. The ability to systematically debug production issues is tested in every staff-level interview. Companies like Google, Amazon, Meta, and Netflix explicitly evaluate debugging methodology -- not just whether you find the answer, but whether your approach was systematic, data-driven, and efficient.
