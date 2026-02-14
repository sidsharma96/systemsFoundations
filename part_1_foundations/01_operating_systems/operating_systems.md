# Module 01: Operating Systems

## Why Operating Systems?

Every system you design or debug — databases, web servers, container orchestrators, ML inference platforms — runs on top of an operating system. The OS provides four fundamental abstractions that reappear everywhere in systems engineering:

| OS Abstraction | What It Does | Where It Reappears |
|---------------|-------------|-------------------|
| **Process** | Virtualizes the CPU | Container runtimes, K8s scheduling, connection models (process-per-conn, thread-per-conn, event loop) |
| **Virtual Memory** | Virtualizes RAM | Database buffer pools, mmap I/O, Redis COW snapshots, vLLM PagedAttention, huge pages |
| **Threads & Locks** | Enables concurrency | Connection pools, MVCC, lock-free queues, goroutines, async/await |
| **File Systems & I/O** | Provides persistence | WAL, fsync, journaling, direct I/O, write amplification, SSD vs HDD trade-offs |

These aren't isolated textbook topics — they're the building blocks of production systems. When a Kafka broker is slow, it might be a page cache issue. When your pod gets OOM-killed, that's cgroup memory limits. When PostgreSQL chooses a sequential scan over an index scan, it's reasoning about TLB locality and I/O patterns.

This module teaches the mechanisms, then immediately connects them to the production systems where they matter.

## Module Map

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Module 01: Operating Systems"
        P[01 Processes<br/>CPU virtualization,<br/>scheduling, containers]
        M[02 Memory<br/>Virtual memory, TLB,<br/>page tables, COW]
        C[03 Concurrency<br/>Threads, locks,<br/>condition variables]
        D[04 Persistence<br/>I/O, file systems,<br/>crash consistency]
    end

    P -->|"fork() COW uses"| M
    P -->|"threads are lightweight"| C
    C -->|"threads share"| M
    D -->|"page cache lives in"| M
    C -->|"I/O needs synchronization"| D

    subgraph "Reappears In"
        DB[Module 03: Databases<br/>Buffer pools, WAL, MVCC]
        NET[Module 02: Networking<br/>Connection models, epoll]
        DIST[Module 04: Distributed<br/>K8s scheduling, consensus]
        AI[Module 05: AI/ML<br/>PagedAttention, GPU memory]
    end

    P -.->|"connection models"| NET
    M -.->|"buffer pools, huge pages"| DB
    C -.->|"MVCC, connection pools"| DB
    D -.->|"WAL, fsync"| DB
    P -.->|"pod scheduling"| DIST
    M -.->|"PagedAttention"| AI
```

## How the Four Subtopics Connect

The four subtopics aren't independent — they form a layered system:

### Processes → Memory
A process's address space is implemented by virtual memory. When `fork()` creates a child process, copy-on-write (a memory management mechanism) makes it efficient. When a container gets OOM-killed, the kernel's memory management (cgroups) is enforcing limits on the process.

### Processes → Concurrency
Threads are lightweight execution units within a process. The scheduling algorithms in the Processes module apply to threads too. The choice between processes (PostgreSQL), threads (MySQL), and event loops (Nginx) is fundamentally about how to multiplex concurrent work.

### Concurrency → Memory
Threads within a process share the same page table (same virtual address space). This is both the power of threads (shared memory = fast communication) and their danger (race conditions on shared data). Memory ordering, cache coherence, and memory barriers are where concurrency meets the memory system.

### Persistence → Memory
The OS page cache lives in physical memory. When you read a file, the data is cached in memory pages. `mmap()` maps file pages directly into a process's virtual address space. The `fsync()` call forces dirty memory pages to persistent storage. Database buffer pools are application-level page caches that sit on top of (and sometimes conflict with) the OS page cache.

## What's in Each Subtopic

### [[01_processes/processes|01. Processes]]
Process abstraction, limited direct execution, CPU scheduling (FIFO, SJF, RR, MLFQ, CFS). **Production reality**: PostgreSQL process-per-connection, Nginx event loops, container isolation (namespaces + cgroups), Kubernetes pod scheduling, process supervision (systemd).

**Exercises:**
- `process_supervisor.py` — Build a minimal systemd-like supervisor with health checks and restart policies
- `scheduler_sim.py` — Implement and compare scheduling algorithms, connect to K8s scheduling

### [[02_memory/memory|02. Memory]]
Virtual memory, paging, multi-level page tables, TLB, page replacement, copy-on-write. **Production reality**: PostgreSQL buffer pools, huge pages, mmap trade-offs, Redis fork/COW, vLLM PagedAttention, JVM GC memory interactions.

**Exercises:**
- `page_table_walker.py` — Two-level page table with TLB simulation, access pattern analysis
- `memory_allocator.c` — Slab allocator with buffer pool connection

### [[03_concurrency/concurrency|03. Concurrency]]
Threads, locks, condition variables, semaphores, deadlock, event-based concurrency. **Production reality**: Go goroutines vs Java threads vs Rust async, lock-free data structures, read-write locks and MVCC, the thundering herd problem, Redis single-threaded model.

**Exercises:**
- `bounded_buffer.py` — Producer-consumer with backpressure and Kafka connection
- `lock_implementations.py` — Spin lock, mutex, read-write lock with benchmarking

### [[04_persistence/persistence|04. Persistence]]
I/O devices, disk scheduling, file system layout, crash consistency, journaling, log-structured file systems. **Production reality**: ext4 journaling, O_DIRECT vs buffered I/O, fsync and durability, SSD vs HDD, write amplification.

**Exercises:**
- `journaling_sim.py` — WAL with crash recovery, connecting to PostgreSQL/Kafka durability

## How OS Concepts Underpin Everything Else

As you work through the rest of this curriculum, you'll see OS concepts everywhere:

| Later Module | OS Concept in Action |
|-------------|---------------------|
| **Databases: Buffer Pools** | Page replacement algorithms (Clock/LRU) managing database pages in memory |
| **Databases: Transactions** | MVCC is conceptually similar to readers-writers locks without blocking |
| **Databases: Recovery** | WAL is the same concept as file system journaling |
| **Networking: Connection Models** | Process-per-conn, thread-per-conn, or event loop — OS scheduling determines the trade-offs |
| **Networking: epoll/kqueue** | Event-driven I/O — the OS notifies your process when a socket is ready |
| **Distributed: Consensus** | Leader election is analogous to process scheduling — who gets to "run"? |
| **Distributed: K8s** | Pod scheduling is OS scheduling at cluster scale |
| **AI/ML: PagedAttention** | OS virtual memory paging applied to GPU KV-cache |
| **AI/ML: GPU Scheduling** | NVIDIA MPS/MIG partitions GPU resources like cgroups partition CPU/memory |
| **Building Blocks: Caching** | Eviction policies (LRU, LFU, FIFO) originated in OS page replacement |
| **Building Blocks: Rate Limiting** | Token bucket and leaky bucket are scheduling algorithms for requests |

## Time Estimate

| Activity | Hours |
|----------|-------|
| Reading (READMEs + textbook references) | 15-20 |
| Implementation exercises | 12-15 |
| Deep-dive questions (self-study) | 5-8 |
| **Total** | **32-43** |

## Prerequisites

- Comfortable reading C (for understanding kernel concepts and the memory_allocator exercise)
- Python 3.11+ (for all Python exercises)
- Basic understanding of computer architecture (CPU, RAM, disk)
- Familiarity with Unix/Linux command line

## References

### Primary Text
- **OSTEP** (Operating Systems: Three Easy Pieces) — Arpaci-Dusseau
  - Free online: [https://pages.cs.wisc.edu/~remzi/OSTEP/](https://pages.cs.wisc.edu/~remzi/OSTEP/)
  - Chapters 4-43 cover all topics in this module

### Supplementary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann, Ch. 1-3 for how OS concepts manifest in databases
- **Database Internals** — Petrov, Ch. 5 (buffer management), Ch. 7 (disk structures)
- **Linux Kernel Development** — Love, Ch. 3-4 (processes, scheduling), Ch. 15 (memory management)
- **Advanced Programming in the UNIX Environment** — Stevens & Rago, Ch. 7-8 (process environment, process control)

### Key Papers
- "Scheduler Activations: Effective Kernel Support for the User-Level Management of Parallelism" — Anderson et al.
- "The Linux Scheduler: A Decade of Wasted Cores" — Lozi et al. (2016) — real-world Linux scheduling bugs
- "Are You Sure You Want to Use MMAP in Your DBMS?" — Pavlo et al. (CIDR 2022)
- "vLLM: Easy, Fast, and Cheap LLM Serving with PagedAttention" — Kwon et al. (SOSP 2023)
