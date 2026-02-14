# Processes

## What Is It?

A **process** is the OS's fundamental abstraction for executing a program. It's the answer to a deceptively simple question: how do you run multiple programs on a single CPU? The OS virtualizes the CPU by time-sharing it among processes, giving each the illusion of exclusive access to the hardware.

Understanding processes isn't just academic — every production system you design or debug involves processes. When PostgreSQL forks a new backend per connection, when Kubernetes schedules a pod to a node, when Docker creates an isolated container, when your service gets OOM-killed at 3 AM — these are all process abstractions at work.

## How It Works

### Process State Machine

Every process transitions through a well-defined set of states. The OS scheduler orchestrates these transitions:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
stateDiagram-v2
    [*] --> New
    New --> Ready : admitted
    Ready --> Running : dispatched
    Running --> Ready : preempted (timer interrupt)
    Running --> Blocked : I/O request / event wait
    Blocked --> Ready : I/O complete / event
    Running --> Terminated : exit
    Terminated --> [*]
```

```
                    ┌──────────┐
                    │   New    │
                    └────┬─────┘
                         │ admitted
                         v
           ┌─────────────────────────┐
     ┌────>│         Ready           │<────────┐
     │     └─────────┬───────────────┘         │
     │               │ dispatched              │ I/O complete /
     │               v                         │ event
     │     ┌─────────────────────────┐         │
     │     │        Running          │─────────┤
     │     └──────┬──────────┬───────┘         │
     │            │          │ I/O request /    │
     │  exit      │          │ event wait       │
     │            │          v                  │
     │            │  ┌───────────────────┐      │
     │            │  │     Blocked       │──────┘
     │            │  └───────────────────┘
     │            v
     │     ┌──────────┐
     │     │Terminated│
     │     └──────────┘
     │
     └── preempted (timer interrupt)
```

### Limited Direct Execution

The key mechanism: run user programs directly on the CPU for speed, but with restrictions for safety.

```
                    User Mode                           Kernel Mode
              ┌──────────────────┐              ┌──────────────────────┐
              │                  │   syscall    │                      │
              │  Application     │─────────────>│  Kernel handles      │
              │  code runs at    │   (trap)     │  privileged op       │
              │  full speed      │              │  (disk I/O, memory   │
              │                  │<─────────────│   allocation, etc.)  │
              │                  │  return-     │                      │
              │                  │  from-trap   │                      │
              └──────────────────┘              └──────────────────────┘
                                                         │
                                                Timer interrupt
                                                (OS regains control)
```

**The three pillars of limited direct execution:**

1. **Dual mode operation**: User mode restricts access to hardware; kernel mode has full access. System calls are the controlled gateway.
2. **Timer interrupts**: Hardware timer fires periodically (typically every 1-10ms), trapping into the OS so it can decide whether to keep running the current process or switch.
3. **Context switching**: Save current process state (registers, PC, stack pointer) to its PCB, load another process's state, resume execution.

### Process Control Block (PCB)

The kernel maintains a PCB for each process — the complete snapshot needed to pause and resume execution:

```c
struct pcb {
    int pid;                    // Process ID
    int state;                  // READY, RUNNING, BLOCKED
    int priority;               // Scheduling priority
    void *program_counter;      // Where to resume execution
    void *registers;            // Saved register values
    void *stack_pointer;        // Stack pointer
    struct memory_info *memory; // Page tables, memory limits
    struct file_table *files;   // Open file descriptors
    struct pcb *parent;         // Parent process
    struct list children;       // Child processes
    int exit_status;            // Return code
};
```

### Process API: fork(), exec(), wait()

Unix separates process creation into two steps — `fork()` (clone the process) and `exec()` (replace the program). This separation is powerful: the parent can set up the child's environment (redirect I/O, set environment variables) between fork and exec.

```
  Parent Process (PID 100)
         │
         │ fork()
         │
    ┌────┴────────────────────────┐
    │                             │
    v                             v
  Parent (PID 100)          Child (PID 101)
  pid = 101 (child's PID)   pid = 0
    │                             │
    │ wait()                      │ exec("/bin/ls")
    │ (blocks)                    │
    │                             v
    │                        Child is now running
    │                        /bin/ls program
    │                             │
    │                             │ exit(0)
    v                             v
  Parent resumes             Child terminated
  (wait returns 101)
```

**Copy-on-write optimization**: `fork()` doesn't actually copy memory. Both processes share the same physical pages, marked read-only. Only when one process writes does the OS copy that page. This makes fork nearly instant for large processes — critical for Redis RDB snapshots.

### CPU Scheduling Algorithms

The scheduler decides which ready process runs next. Different algorithms optimize for different metrics:

```
FIFO (First-In, First-Out):
───────────────────────────────────────────────>
│  Process A (100ms) │  B (10ms) │  C (10ms) │
──────────────────────────────────────────────>
Problem: "Convoy effect" — short jobs stuck behind long ones

Round Robin (time quantum = 10ms):
──────────────────────────────────────────────>
│A│B│C│A│B│C│A│ ... │A│
──────────────────────────────────────────────>
Good response time, but poor turnaround for long jobs

MLFQ (Multi-Level Feedback Queue):
┌─────────────────────────┐ Highest Priority
│ Queue 0: RR (q=8ms)     │ ← New processes start here
├─────────────────────────┤
│ Queue 1: RR (q=16ms)    │ ← Demoted after using full quantum
├─────────────────────────┤
│ Queue 2: RR (q=32ms)    │ ← Demoted again
├─────────────────────────┤
│ Queue 3: FIFO            │ ← Long-running (CPU-bound) jobs
└─────────────────────────┘ Lowest Priority

Key rules:
- Interactive (I/O-bound) jobs stay in high queues (they yield before quantum)
- CPU-bound jobs sink to lower queues
- Periodic priority boost prevents starvation
```

#### Scheduling Metrics

| Metric | Definition | Optimized By |
|--------|-----------|-------------|
| Turnaround time | T_completion - T_arrival | SJF, STCF |
| Response time | T_first_run - T_arrival | Round Robin |
| Fairness | Equal CPU time distribution | RR, CFS |
| Throughput | Jobs completed per second | SJF |

### The CFS Scheduler (Linux)

Linux's Completely Fair Scheduler uses a red-black tree keyed by **virtual runtime** (vruntime). Every running process accumulates vruntime. The scheduler always picks the process with the lowest vruntime — the one that has received the least CPU time relative to its fair share.

```
CFS Red-Black Tree (sorted by vruntime):

                   (vruntime=30)
                   /            \
          (vruntime=15)     (vruntime=45)
          /          \             \
   (vruntime=10)  (vruntime=20)  (vruntime=50)
        ^
        │
   Next to run (leftmost node = minimum vruntime)
```

**Why a red-black tree?** O(log n) insert, delete, and find-minimum. A simple priority queue (min-heap) can find the minimum in O(1) but doesn't efficiently support the update operations CFS needs when processes change priority or vruntime.

## Production Reality

### PostgreSQL: Process-per-Connection

PostgreSQL forks a new backend process for every client connection. Each backend has its own memory space, its own copy of the query executor, and communicates with the postmaster via shared memory.

**Why processes, not threads?** Isolation. If one backend crashes (segfault, OOM), it doesn't bring down the entire server. The postmaster detects the crash and cleans up. This is critical for a database — a bug in one query shouldn't corrupt another user's transaction.

**The cost**: Each backend uses 5-10MB of RSS. At 500 connections, that's 2.5-5GB just for backends. At 10,000 connections, it's unsustainable. This is why **PgBouncer** and **pgpool** exist — connection poolers that multiplex thousands of application connections onto a smaller pool of PostgreSQL backends.

```
Without connection pooling:            With PgBouncer:
App (10K connections)                  App (10K connections)
    │ │ │ ... │                            │ │ │ ... │
    v v v     v                            v v v     v
PostgreSQL (10K backends)              PgBouncer (10K → 100)
    ❌ OOM, context switch hell             │ │ ... │
                                           v v     v
                                       PostgreSQL (100 backends)
                                           ✅ Manageable
```

### Nginx vs Apache: Event Loop vs Process/Thread-per-Connection

**Nginx** uses a single-threaded event loop per worker process. One process handles thousands of connections using `epoll`/`kqueue` — never blocking on I/O. This is why Nginx can handle 10K+ concurrent connections with minimal memory.

**Apache** (prefork MPM) forks a process per connection, like PostgreSQL. Apache (worker MPM) uses threads. Both models consume more memory per connection than Nginx's event loop.

**MySQL** uses thread-per-connection. Lighter than process-per-connection but still limits concurrency. This is why ProxySQL and MySQL Router exist.

| System | Model | Memory/Connection | Max Connections | Why |
|--------|-------|-------------------|-----------------|-----|
| PostgreSQL | Process-per-conn | 5-10 MB | ~500-1000 | Isolation, crash safety |
| MySQL | Thread-per-conn | ~256 KB-1 MB | ~5000-10000 | Lighter than processes |
| Nginx | Event loop | ~2.5 KB | 10K-100K+ | Async I/O, no blocking |
| Node.js | Event loop | ~1-2 KB | 10K-100K+ | Single-threaded + libuv |
| Go (net/http) | Goroutine-per-conn | ~4-8 KB | 100K+ | M:N scheduling, cheap stacks |

### Container Isolation: Namespaces + Cgroups

Docker containers are **not VMs**. They're regular Linux processes with two layers of isolation:

1. **Namespaces** — restrict what a process can *see*:
   - PID namespace: container process thinks it's PID 1
   - Network namespace: its own network stack, IP address
   - Mount namespace: its own filesystem view
   - User namespace: its own uid/gid mapping
   - UTS namespace: its own hostname

2. **Cgroups** (control groups) — restrict what a process can *use*:
   - Memory limits: hard cap on RSS. Exceed it → OOM kill
   - CPU limits: CPU shares, CPU quota (e.g., 0.5 CPU = 50% of one core)
   - I/O limits: bandwidth and IOPS caps

```
Host Kernel
├── cgroup: /docker/container-abc
│   ├── memory.limit_in_bytes = 512MB
│   ├── cpu.cfs_quota_us = 100000  (1 CPU)
│   └── Process PID 12345 (appears as PID 1 inside container)
│       └── namespaces: [pid, net, mnt, user, uts, ipc]
└── cgroup: /docker/container-xyz
    ├── memory.limit_in_bytes = 1GB
    └── Process PID 12346 (also appears as PID 1 inside its container)
```

**When a container gets OOM-killed**: The kernel's OOM killer checks cgroup memory limits. If a container's processes collectively exceed their cgroup limit, the kernel sends SIGKILL to the process with the highest `oom_score_adj` in that cgroup. This is why your Kubernetes pod shows `OOMKilled` — the kernel enforced the cgroup memory limit.

### Kubernetes Pod Scheduling

Kubernetes scheduling is a real-world analog of MLFQ, but with critical differences:

| Concept | OS Scheduler | K8s Scheduler |
|---------|-------------|---------------|
| Unit of scheduling | Thread/Process | Pod |
| Optimization | CPU utilization, response time | Resource packing (bin-packing) |
| Preemption | Timer-based, milliseconds | Priority-based, rare, minutes |
| Constraints | None (any process can run on the CPU) | Affinity, taints, tolerations, topology |
| Resource model | CPU time slices | Requests (guaranteed) + Limits (ceiling) |

K8s scheduling is a **bin-packing problem with constraints**: fit pods onto nodes such that resource requests are satisfied, affinity/anti-affinity rules are met, and taints are tolerated. This is NP-hard in general — K8s uses heuristic scoring.

### Process Supervision: systemd

Production services don't just run — they need to be supervised. `systemd` is the process supervisor for modern Linux:

- **Restart policies**: `Restart=on-failure` (restart if exit code != 0), `Restart=always`
- **Health checks**: `ExecStartPost` scripts, watchdog timers
- **Resource limits**: `MemoryMax=`, `CPUQuota=` (delegates to cgroups)
- **Dependency ordering**: `After=network.target`, `Requires=postgresql.service`
- **Graceful shutdown**: Sends SIGTERM, waits `TimeoutStopSec`, then SIGKILL

This is exactly what Kubernetes kubelet does for pods — it's a distributed process supervisor.

### JVM as a "Process Within a Process"

The JVM runs as a single OS process but internally manages many threads:

- **Java threads map 1:1 to OS threads** (since JDK 1.2). Each `new Thread()` creates a `pthread`. This means Java thread scheduling is OS scheduling.
- **Virtual threads** (Project Loom, JDK 21+): M:N threading like Go goroutines. Thousands of virtual threads mapped to a small pool of OS threads.
- **GC stop-the-world pauses**: When the garbage collector runs a full GC, it pauses *all* application threads. In a latency-sensitive service, a 200ms GC pause is a 200ms latency spike for every in-flight request. This is a process-level event — the OS sees the JVM process as "running" (doing GC), but from the application's perspective, it's frozen.

## Complexity / Performance Summary

| Operation | Cost | Notes |
|-----------|------|-------|
| Context switch (process) | 1-10 us | Includes TLB flush, cache pollution |
| Context switch (thread) | 0.5-5 us | Shared address space, no TLB flush |
| Context switch (goroutine) | ~100 ns | User-space, no kernel involvement |
| fork() with COW | ~100 us | Regardless of process memory size |
| fork() actual copy (no COW) | ~1 ms per GB | Proportional to memory |
| System call overhead | ~100 ns | Mode switch, not full context switch |
| Timer interrupt frequency | 1-10 ms | Linux default: 4ms (250 HZ) |
| CFS scheduling decision | O(log n) | Red-black tree lookup |
| K8s scheduling decision | 5-10 ms | Scoring across all nodes |

## Connections to Other Modules

- **[[02_memory]]**: Process address space is implemented via virtual memory and page tables. `fork()` COW is a memory management mechanism. OOM kills happen when memory limits are breached.
- **[[03_concurrency]]**: Threads are lightweight execution units within a process. The scheduling algorithms here apply to threads too. The event loop model (Nginx, Node.js) is an alternative to multi-threaded concurrency.
- **[[04_persistence]]**: Processes interact with storage via system calls (`read()`, `write()`, `fsync()`). File descriptors are per-process state tracked in the PCB.
- **[[../02_networking/02_transport/transport|Networking — Transport]]**: Connection-per-process (PostgreSQL) and connection-per-thread (MySQL) models directly affect how many concurrent network connections a server can handle.
- **[[../03_databases/databases|Databases]]**: PostgreSQL's process model drives its need for connection pooling. Understanding process isolation explains why PostgreSQL can survive backend crashes.
- **[[../04_distributed_systems/distributed_systems|Distributed Systems]]**: Kubernetes pod scheduling is OS scheduling at cluster scale. Leader election is analogous to scheduling — deciding which replica "runs."
- **[[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|AI/ML — Inference Serving]]**: GPU process scheduling matters for multi-tenant inference. NVIDIA MPS and MIG partition GPU resources like cgroups partition CPU/memory.

## Deep-Dive Questions

### 1. "PostgreSQL uses process-per-connection. Nginx uses a single-threaded event loop with worker processes. Why did each system make this choice? How does this affect connection pooling design in a microservices architecture?"

**A strong answer touches on:**
- PostgreSQL needs isolation — a crashing query shouldn't corrupt other transactions. Databases do complex, potentially buggy operations (custom functions, extensions) where crash isolation is worth the memory cost.
- Nginx does simple, predictable work (proxying bytes) with no risk of crashes per-request. Event loops maximize throughput for I/O-bound work.
- In microservices, each service opens connections to PostgreSQL. With 100 services x 10 instances x 10 connections = 10,000 connections. PostgreSQL can't handle this — connection pooling (PgBouncer) becomes mandatory.
- Nginx doesn't need pooling because each worker can handle thousands of connections with minimal memory.
- This connects to [[03_concurrency]] for event loop vs thread models and [[../02_networking/02_transport/transport|Networking — Transport]] for connection handling patterns

### 2. "The Linux CFS scheduler uses a red-black tree keyed by virtual runtime. Why not a simple priority queue? What property of the red-black tree makes it right for CFS?"

**A strong answer touches on:**
- CFS needs O(log n) for insert, delete, *and* find-minimum. A min-heap gives O(1) find-min but O(n) for arbitrary delete (when a process changes priority or exits).
- Processes frequently enter and leave the ready queue — efficient delete is critical.
- The red-black tree gives balanced O(log n) for all operations with good cache behavior for the in-order traversal CFS uses.
- Connect to systems-forge: red-black trees are covered in balanced BST modules. This is a real-world application.

### 3. "When a containerized service is OOM-killed by the kernel, what happened at the process/memory management level? How do cgroup memory limits interact with the kernel's OOM killer?"

**A strong answer touches on:**
- Cgroups set a hard memory limit. When a process in the cgroup allocates memory and the cgroup total exceeds the limit, the kernel's memory reclaim fails.
- The OOM killer scores processes within the cgroup by RSS, `oom_score_adj`, and other factors. It sends SIGKILL (not SIGTERM — unblockable, no cleanup).
- In Kubernetes, this manifests as `OOMKilled` status. The kubelet sees the exit code (137 = 128 + SIGKILL) and potentially restarts the pod.
- The pod's memory `request` affects scheduling (bin-packing), while `limit` sets the cgroup limit. Setting limit = request avoids overcommit but wastes resources.

### 4. "In a Kubernetes cluster, the scheduler decides which node runs a pod. Compare this to OS CPU scheduling. What are the analogous concepts? Where does the analogy break down?"

**A strong answer touches on:**
- Analogies: ready queue ↔ pending pods, CPU cores ↔ nodes, context switch ↔ pod migration, priority ↔ PriorityClass, preemption exists in both.
- Where it breaks down: (1) Pod migration is extremely expensive (minutes, not microseconds) — you can't time-slice pods like threads. (2) K8s has constraint satisfaction (affinity, taints) with no OS analog. (3) K8s is a bin-packing problem (fit resources), not a time-sharing problem. (4) K8s scheduling is mostly a one-time placement decision, not continuous re-scheduling.
- The OS optimizes for latency and fairness; K8s optimizes for resource utilization and constraint satisfaction.
- See [[../04_distributed_systems/distributed_systems|Distributed Systems]] for more on distributed scheduling and leader election as scheduling problems

### 5. "Explain the performance difference between fork() on a system with 4GB of RSS vs a system using copy-on-write. How does Redis exploit this for RDB snapshots, and what's the memory risk?"

**A strong answer touches on:**
- Without COW: fork copies all 4GB of physical pages. Proportional to memory size — could take seconds.
- With COW: fork copies only the page table entries (a few MB), marking all pages read-only. Near-instant regardless of memory size.
- Redis forks for RDB snapshots. The child serializes the dataset to disk while the parent continues serving writes. Writes trigger COW page copies.
- Risk: if the workload is write-heavy during the snapshot, every modified page gets copied. A 10GB Redis instance could need up to 20GB of physical memory during the snapshot (original + COW copies). This is why `overcommit_memory` tuning matters for Redis.
- This connects to [[02_memory]] — COW is a virtual memory mechanism, and the memory risk is a page-fault-driven allocation pattern.

### 6. "Your Go service is handling 50K concurrent connections. Explain the stack of abstractions from the network connection to the goroutine to the OS thread. What happens when a goroutine blocks on a network read?"

**A strong answer touches on:**
- Go uses M:N threading: M goroutines on N OS threads (typically N = GOMAXPROCS = number of CPUs).
- Each goroutine has a tiny stack (~4KB, grows dynamically). 50K goroutines = ~200MB of stacks — manageable.
- When a goroutine blocks on network I/O, the Go runtime parks it and schedules another goroutine on the same OS thread. The blocked goroutine is registered with the netpoller (epoll/kqueue).
- When the network read is ready, the netpoller wakes the goroutine, putting it back in the run queue.
- The OS sees only N threads. The Go scheduler is doing OS-like scheduling in user space.
- This connects to [[03_concurrency]] for M:N threading models and the event loop/epoll mechanisms that underpin goroutine scheduling

## Recommended Reading

### Blog Posts and Articles
- **"The Tail at Scale" (Jeff Dean & Luiz Barroso, 2013)** — Why tail latency matters and how process scheduling contributes to it. Directly relevant to understanding why p99 latency is harder to control than p50.
- **"Containers From Scratch" (Eric Chiang, 2017)** — Build a container runtime using namespaces and cgroups. Demystifies what Docker actually does at the syscall level.
- **"Why Discord Moved from Go to Rust"** — Discusses goroutine scheduling overhead, GC pauses, and how process/thread model choices affect tail latency at scale.

### Textbook References

| Topic | OSTEP | DDIA | Other |
|-------|-------|------|-------|
| Process abstraction | Ch. 4: The Process | — | Tanenbaum MOS Ch. 2 |
| Process API (fork/exec/wait) | Ch. 5: Process API | — | Stevens APUE Ch. 8 |
| Limited direct execution | Ch. 6: Limited Direct Execution | — | — |
| Scheduling (FIFO, SJF, RR) | Ch. 7: Scheduling Intro | — | — |
| MLFQ | Ch. 8: MLFQ | — | — |
| CFS & Linux scheduling | Ch. 9: Proportional Share | — | Linux Kernel Dev Ch. 4 (Love) |
| Connection models | — | Ch. 1: Reliable, Scalable, Maintainable | — |
| Container isolation | — | — | "Namespaces in Operation" (LWN.net series) |

## Exercises

### 1. Process Supervisor (`exercises/process_supervisor.py`)

Build a minimal process supervisor — like a single-node systemd or kubelet. It spawns child processes from a configuration, monitors them with health checks, restarts crashed processes with exponential backoff, and handles graceful shutdown via SIGTERM propagation.

**System design connection**: This is exactly what Kubernetes kubelet does for pods on a single node. Your supervisor is a simplified kubelet — it manages process lifecycle, implements restart policies, and handles graceful shutdown. In production, tools like systemd, supervisord, and kubelet all implement this pattern.

### 2. Scheduler Simulator (`exercises/scheduler_sim.py`)

Implement FIFO, SJF, Round Robin, and MLFQ scheduling algorithms. Feed them identical workloads and compare turnaround time, response time, and fairness. Then analyze: how does Kubernetes pod scheduling differ from CPU scheduling?

**System design connection**: Understanding scheduling trade-offs helps you reason about Kubernetes resource requests/limits, pod priority classes, and preemption policies. The MLFQ principle — "use past behavior to predict future behavior" — appears in load balancer algorithms (least-connections), cache eviction (LRU), and autoscaling policies.
