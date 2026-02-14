# Memory Virtualization

## What Is It?

Memory virtualization creates the illusion that each process owns a private, contiguous address space — from address 0 up to some large number. In reality, physical memory is shared, fragmented, and scarce. The OS and hardware collaborate through page tables, the TLB, and page replacement policies to maintain this illusion transparently.

Why should a systems engineer care? Because this abstraction leaks — constantly and consequentially. When PostgreSQL configures `shared_buffers`, it's building an application-level page cache. When Redis forks for a snapshot and memory doubles, that's copy-on-write page faults. When your database uses huge pages, it's fighting TLB pressure. When vLLM manages KV-cache with PagedAttention, it's literally reimplementing virtual memory for GPU memory. Understanding how memory virtualization actually works is the key to understanding why all these systems behave the way they do.

## How It Works

### The Address Space

Every process sees a virtual address space laid out like this:

```
Virtual Address Space (per process):
┌───────────────────┐ 0xFFFF...F (high)
│      Stack        │  ↓ grows down
│                   │
│   (unmapped gap)  │
│                   │
│       Heap        │  ↑ grows up
├───────────────────┤
│       BSS         │  uninitialized globals (zeroed)
├───────────────────┤
│       Data        │  initialized globals
├───────────────────┤
│       Code        │  text segment (read-only)
└───────────────────┘ 0x0000...0 (low)
```

The address space is *sparse* — most of the virtual address range is unmapped. Only regions the process actually uses have physical memory backing them (via page table entries).

### Address Translation: From Virtual to Physical

The hardware (MMU) translates every memory access from a virtual address to a physical address:

```
Virtual Address: [Virtual Page Number (VPN) | Offset]
                         │                       │
                         v                       │
                   ┌───────────┐                 │
                   │ Page Table │                 │
                   │  VPN → PFN │                 │
                   └─────┬─────┘                 │
                         │                       │
                         v                       v
Physical Address: [Physical Frame Number (PFN) | Offset]
```

With 4KB pages and a 48-bit virtual address space:
- Offset: 12 bits (2^12 = 4096 bytes per page)
- VPN: 36 bits (2^36 = ~64 billion virtual pages)
- A flat page table would need 2^36 entries x 8 bytes = 512 GB — obviously impractical

### Multi-Level Page Tables

The solution: only allocate page table entries for memory regions the process actually uses.

```
Two-Level Page Table (simplified):

Virtual Address: [PD Index (10 bits) | PT Index (10 bits) | Offset (12 bits)]

                    Page Directory (always in memory)
                    ┌──────────────┐
     PD Index ───>  │   PDE 0      │──> Page Table 0 (only if needed)
                    │   PDE 1      │──> NULL (not allocated — saves memory)
                    │   PDE 2      │──> Page Table 2 (only if needed)
                    │   ...        │
                    │   PDE 1023   │
                    └──────────────┘

     Page Table 0               Page Table 2
     ┌──────────┐               ┌──────────┐
     │ PTE 0    │──> PFN 42     │ PTE 0    │──> PFN 100
     │ PTE 1    │──> PFN 7      │ PTE 1    │──> PFN 201
     │ ...      │               │ ...      │
     └──────────┘               └──────────┘

x86-64 uses 4-level page tables (PML4 → PDP → PD → PT → Page)
Each level adds one memory access to the translation
```

**Trade-off**: Multi-level tables save memory (don't allocate unused regions) but cost time (multiple memory accesses per translation). This is why the TLB exists.

### Page Table Entry (PTE)

```
x86-64 Page Table Entry (64 bits):
┌───┬───┬───┬───┬───┬───┬───┬───┬───┬──────────────────────────┐
│NX │   │ G │ D │ A │PCD│PWT│U/S│R/W│ P │     PFN (40 bits)      │
└───┴───┴───┴───┴───┴───┴───┴───┴───┴──────────────────────────┘

P   (Present):  Page is in physical memory (if 0 → page fault)
R/W (Read/Write): 1 = writable, 0 = read-only
U/S (User/Supervisor): 1 = user-accessible
A   (Accessed): Set by hardware on read or write
D   (Dirty):   Set by hardware on write
G   (Global):  Don't flush from TLB on CR3 change (context switch)
NX  (No Execute): Prevent code execution from this page (security)
PFN: Physical Frame Number (the actual physical page)
```

### TLB (Translation Lookaside Buffer)

The TLB is a small, fast hardware cache for recent virtual-to-physical translations. It's the most critical performance structure in the memory system.

```
┌─────────────────────────────────────────────────────┐
│                   CPU Core                          │
│                                                     │
│   Virtual Address ──> ┌─────────┐                   │
│                       │  TLB    │                   │
│                       │ (64-1K  │──> Hit: PFN in ~1 cycle
│                       │ entries)│                   │
│                       └────┬────┘                   │
│                            │ Miss                   │
│                            v                        │
│                    ┌──────────────┐                  │
│                    │ Page Table   │                  │
│                    │ Walk         │──> 4 memory accesses
│                    │ (hardware)   │    (~100-400 cycles)
│                    └──────────────┘                  │
└─────────────────────────────────────────────────────┘

TLB Entry: [VPN | PFN | Valid | Protection | ASID]

Typical TLB sizes:
- L1 ITLB: 64 entries (instruction translations)
- L1 DTLB: 64 entries (data translations)
- L2 STLB: 1024-2048 entries (unified, shared)
```

**TLB coverage** = number of TLB entries x page size

With 1024 TLB entries and 4KB pages: coverage = 4MB. If your working set exceeds 4MB, you'll see TLB misses on nearly every access to non-cached pages.

With 2MB huge pages: coverage = 2GB. This is why databases use huge pages.

### Page Replacement Policies

When physical memory is full and a new page must be loaded, which existing page should be evicted?

| Policy | Mechanism | Hit Rate | Cost | Used By |
|--------|-----------|----------|------|---------|
| **FIFO** | Evict oldest | Poor | O(1) | Simple systems |
| **Random** | Evict random | Surprisingly decent | O(1) | Some TLBs |
| **LRU** | Evict least recently used | Good | Expensive (exact) | Theoretical |
| **Clock** | Approximate LRU with reference bit | Good | O(1) amortized | Linux, PostgreSQL |
| **2Q / ARC** | Separate queues for frequency/recency | Excellent | Moderate | PostgreSQL, ZFS |
| **Optimal** | Evict page needed furthest in future | Perfect | Impossible | Benchmark only |

```
Clock Algorithm (used by PostgreSQL's buffer manager):

        ┌───┐
   ┌───>│ A │ ref=1  ← hand sweeps clockwise
   │    ├───┤           if ref=1: set ref=0, advance
   │    │ B │ ref=0  ← if ref=0: EVICT this page
   │    ├───┤
   │    │ C │ ref=1
   │    ├───┤
   │    │ D │ ref=0
   │    └───┘
   └────────┘
```

### Copy-on-Write (COW)

When `fork()` is called, the OS doesn't copy any memory pages. Instead:

```
Before fork:
  Parent page table: VPN 0 → PFN 42 (R/W)

After fork:
  Parent page table: VPN 0 → PFN 42 (R/O)  ← marked read-only
  Child page table:  VPN 0 → PFN 42 (R/O)  ← shares same physical page

When parent writes to VPN 0:
  1. Hardware traps (write to read-only page)
  2. OS allocates new page (PFN 99)
  3. Copies PFN 42 → PFN 99
  4. Updates parent: VPN 0 → PFN 99 (R/W)
  5. Child still points to PFN 42

Result: Only modified pages get copied ("lazy copying")
```

## Production Reality

### Database Buffer Pools: Application-Level Page Caches

PostgreSQL's `shared_buffers` is literally a page cache implemented in application code, sitting on top of the OS page cache. It uses the same Clock/LRU algorithms the kernel uses for page replacement.

**Why does PostgreSQL maintain its own cache instead of relying on the OS?**

1. **Eviction control**: The OS doesn't know which pages are "hot" for the database. PostgreSQL tracks access patterns per-query and per-table.
2. **Pin semantics**: PostgreSQL can "pin" a buffer (prevent eviction) while it's being modified in a transaction. The OS page cache has no pin concept.
3. **Dirty page write ordering**: PostgreSQL must write dirty pages in WAL order (write-ahead logging). The OS can write dirty pages in any order.
4. **Prefetch intelligence**: PostgreSQL knows it's doing a sequential scan and can prefetch upcoming pages. The OS can guess, but PostgreSQL knows.

**The double-buffering problem**: Data sits in both `shared_buffers` AND the OS page cache — wasting memory. This is why PostgreSQL recommends setting `shared_buffers` to 25% of RAM (not 90%) and letting the OS cache the rest. Some databases (MySQL with InnoDB, most embedded databases) use `O_DIRECT` to bypass the OS cache entirely.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
flowchart TD
    A(["Application Request"]) --> B["PostgreSQL shared_buffers\n(25% of RAM, Clock sweep)\n8KB pages, pinnable, WAL-ordered"]
    B -->|cache miss| C["OS Page Cache\n(most of remaining RAM)\n4KB pages, LRU/MGLRU"]
    C -->|cache miss| D[("Disk (SSD / HDD)")]
    B -->|cache hit| R1(["Return data (~ns)"])
    C -->|cache hit| R2(["Return data (~μs)"])
    D --> R3(["Return data (~ms HDD, ~μs SSD)"])

    style C fill:#ebcb8b,color:#000,stroke:#333
    style D fill:#bf616a,color:#fff,stroke:#333
```

```
Application Request
      │
      v
┌─────────────────────────────┐
│  PostgreSQL shared_buffers  │  ← Application-level page cache
│  (25% of RAM, Clock sweep)  │     8KB pages, pinnable, WAL-ordered
└──────────────┬──────────────┘
               │ cache miss
               v
┌─────────────────────────────┐
│     OS Page Cache           │  ← Kernel-level page cache
│  (most of remaining RAM)    │     4KB pages, LRU/MGLRU
└──────────────┬──────────────┘
               │ cache miss
               v
┌─────────────────────────────┐
│     Disk (SSD / HDD)       │
└─────────────────────────────┘
```

### Huge Pages: Fighting TLB Pressure at Scale

A standard 4KB page with 1024 TLB entries covers only 4MB. For a database with a 128GB working set, the TLB can only cover a tiny fraction — leading to constant TLB misses on random access patterns (think: B-tree index lookups).

**Huge pages** (2MB on x86, or 1GB "gigantic" pages) dramatically increase TLB coverage:

| Page Size | TLB Entries | Coverage | Use Case |
|-----------|-------------|----------|----------|
| 4 KB | 1024 | 4 MB | General purpose |
| 2 MB | 1024 | 2 GB | Databases, JVM, Redis |
| 1 GB | 1024 | 1 TB | Very large databases |

**Who uses huge pages and why:**
- **PostgreSQL**: `huge_pages = on` for shared_buffers. Reduces TLB misses by ~10-30% for large buffer pools.
- **MySQL/InnoDB**: Supports huge pages for the buffer pool.
- **JVM**: `-XX:+UseLargePages` for heap memory. Reduces GC pause time by reducing TLB pressure during heap traversal.
- **Redis**: Benefits from huge pages for large datasets, but *disable* Transparent Huge Pages (THP) — THP's background compaction causes latency spikes.
- **DPDK/Networking**: Uses 1GB huge pages for packet buffer memory to ensure zero TLB misses on the fast path.

```
TLB miss calculation for 128GB database:

With 4KB pages:
  Pages needed: 128GB / 4KB = 33.5 million pages
  TLB coverage: 1024 * 4KB = 4MB (covers 0.003% of data)
  Random access = near-certain TLB miss every time

With 2MB huge pages:
  Pages needed: 128GB / 2MB = 65,536 pages
  TLB coverage: 1024 * 2MB = 2GB (covers 1.5% of data)
  ~50x improvement in TLB hit rate for random access
```

### Memory-Mapped Files (mmap)

`mmap()` maps a file directly into a process's virtual address space. Reads become page faults that the kernel services from the page cache. No `read()` system call needed.

```
Process Address Space              Kernel Page Cache              Disk
┌────────────────────┐         ┌──────────────────┐
│                    │         │   Page 0 ────────────────> File offset 0
│  mmap'd region     │ ──────>│   Page 1 ────────────────> File offset 4K
│  (virtual pages)   │         │   Page 2 (not loaded)      File offset 8K
│                    │         │   Page 3 ────────────────> File offset 12K
└────────────────────┘         └──────────────────┘
     Access page 2 → page fault → kernel loads from disk → resumes process
```

**Who uses mmap:**
- **Lucene/Elasticsearch**: mmap for reading index segments. The OS manages caching — Lucene doesn't need its own buffer pool. Works well for read-heavy, sequential access patterns.
- **MongoDB (WiredTiger)**: Used mmap in the original storage engine (MMAPv1). WiredTiger uses a mix of mmap and explicit reads.
- **LMDB**: Fully mmap-based. Copy-on-write B-tree with zero-copy reads.
- **SQLite (WAL mode)**: Uses mmap for read-only access to the database file.

**When mmap hurts:**
- **Random writes**: Each write may trigger a page fault + COW copy. `write()` with buffering is often faster.
- **Uncontrollable eviction**: The OS decides when to evict mmap'd pages. If the database needs a page that was evicted, it stalls on a major page fault — with no visibility into why latency spiked.
- **Error handling**: mmap I/O errors (disk failure) manifest as SIGBUS signals, which are hard to handle gracefully. `read()` returns an error code you can handle.
- **Memory pressure**: mmap'd pages compete with the rest of the system for physical memory. Under memory pressure, the OS may evict hot database pages to make room for other processes.

This is why Andrew Pavlo (CMU) argues that databases should NOT use mmap — explicit I/O gives the database more control. See his paper: "Are You Sure You Want to Use MMAP in Your Database Management System?"

### Redis and fork(): Copy-on-Write in Action

Redis uses `fork()` for background persistence (RDB snapshots and AOF rewrite). This is the canonical example of COW in production:

```
Timeline of a Redis RDB Snapshot:

t=0: Redis is using 10GB of physical memory
     ┌──────────────────────────┐
     │ Redis parent: 10GB       │ All pages R/W
     └──────────────────────────┘

t=1: BGSAVE triggers fork()
     ┌──────────────────────────┐
     │ Redis parent: pages R/O  │─┐
     └──────────────────────────┘ │ Same physical pages!
     ┌──────────────────────────┐ │ (COW: marked read-only)
     │ Redis child: pages R/O   │─┘
     └──────────────────────────┘
     Physical memory used: still ~10GB

t=2: Child starts writing RDB file to disk (reads only — no COW triggers)
     Parent continues serving writes (triggers COW on modified pages)

t=3: Parent has modified 30% of keys
     ┌──────────────────────────┐
     │ Parent: 7GB shared +     │
     │         3GB COW copies   │ = 10GB for parent
     └──────────────────────────┘
     ┌──────────────────────────┐
     │ Child: 10GB original     │ = 10GB original (7GB shared)
     └──────────────────────────┘
     Physical memory used: 10GB + 3GB = 13GB

Worst case: 100% of pages modified during snapshot
     Physical memory: 10GB + 10GB = 20GB ← OOM risk!
```

**Production implications:**
- Set `vm.overcommit_memory = 1` on Redis servers (allow fork even if memory looks "overcommitted")
- Size your Redis server for 2x peak memory during snapshots
- Disable Transparent Huge Pages (THP) — THP causes 2MB COW copies instead of 4KB, amplifying memory usage during snapshots
- Monitor `copy_on_write_bytes` in Redis INFO output

### vLLM PagedAttention: Virtual Memory for GPU KV-Cache

vLLM's PagedAttention is a direct application of OS virtual memory concepts to LLM inference. The analogy is precise:

| OS Concept | PagedAttention Equivalent |
|-----------|--------------------------|
| Virtual page | Logical KV-cache block (e.g., 16 tokens of K and V tensors) |
| Physical frame | Physical GPU memory block |
| Page table | Block table (maps logical blocks → physical blocks) |
| TLB miss | Block table lookup (but in software, not hardware) |
| Page fault | Allocate new physical block when sequence grows |
| COW | Shared prefix blocks in beam search / parallel sampling |
| Fragmentation | Wasted GPU memory from pre-allocated max_seq_len |

**Why it matters**: Without PagedAttention, systems pre-allocate KV-cache for `max_sequence_length` per request. If max is 2048 tokens but the actual sequence is 100 tokens, 95% of GPU memory is wasted. PagedAttention allocates cache in small blocks (like pages), growing dynamically. This increases GPU memory utilization from ~30% to ~95%, enabling 2-4x more concurrent requests.

```
Traditional (contiguous allocation):
Request 1: [████████████░░░░░░░░] 50% wasted (allocated for max_len)
Request 2: [██████░░░░░░░░░░░░░░] 70% wasted
             GPU memory is mostly empty slots

PagedAttention (paged allocation):
Block table for Request 1: [0→A, 1→C, 2→F]  (non-contiguous!)
Block table for Request 2: [0→B, 1→D]

GPU physical blocks: [A|B|C|D|  |F|  |  ]
                      ← Only allocated blocks use memory →
```

### JVM Garbage Collection and OS Memory

The JVM is a fascinating case study in layered memory management:

1. **JVM heap**: Managed by the garbage collector. Objects are allocated in young gen, promoted to old gen.
2. **OS virtual memory**: The JVM requests large contiguous regions via `mmap` or `brk`. The OS maps these to physical pages on demand.
3. **Page cache**: JVM's off-heap I/O (NIO, memory-mapped files) uses the OS page cache.

**Where these layers interact badly:**

- **GC full pause + page faults**: During a full GC, the JVM traverses the entire heap, touching every object. If parts of the heap have been paged out to swap, GC triggers major page faults — turning a 200ms GC into a 10-second GC. **Rule**: Never let JVM heap be swapped. Use `mlockall()` or size heap to fit in physical memory.
- **GC pressure → page cache eviction**: When the JVM allocates aggressively (high allocation rate), the OS may evict page cache pages to make room for heap pages. If those page cache pages were hot for the JVM's own file I/O (e.g., Cassandra reading SSTables), performance collapses.
- **G1/ZGC concurrent GC**: Modern collectors do most work concurrently with application threads. But they still need to access all heap pages — which means the working set during GC is the entire heap, not just the application's hot set.

## Complexity / Performance Summary

| Operation | Latency | Notes |
|-----------|---------|-------|
| TLB hit | ~1 ns (1 cycle) | Fastest possible translation |
| TLB miss (4-level walk) | ~40-100 ns | 4 memory accesses, may hit cache |
| TLB miss (uncached walk) | ~200-400 ns | All 4 levels miss in cache |
| Page fault (minor) | ~1-10 us | Page in memory but not in page table |
| Page fault (major) | ~1-10 ms | Page must be loaded from disk |
| mmap page fault (SSD) | ~50-100 us | Random read from SSD |
| COW page fault | ~2-5 us | Allocate page + copy 4KB |
| Context switch TLB flush | ~1-5 us | Entire TLB invalidated (PCID mitigates) |
| Huge page TLB miss | ~30-70 ns | Fewer page table levels to walk |

| Memory Structure | Size | Coverage (4KB) | Coverage (2MB) |
|------------------|------|----------------|----------------|
| L1 DTLB | 64 entries | 256 KB | 128 MB |
| L2 STLB | 1024 entries | 4 MB | 2 GB |
| Page table (per process) | 10-100 MB | Full VA space | Full VA space |

## Connections to Other Modules

- **[[01_processes]]**: Process address spaces, fork() with COW, and OOM killing are implemented by the memory subsystem. The PCB stores a pointer to the process's page table.
- **[[03_concurrency]]**: Threads share a page table (same address space). Memory barriers and cache coherence (MESI protocol) are related concepts — the TLB and CPU caches interact with concurrent access patterns.
- **[[04_persistence]]**: The OS page cache is a memory-mapped view of on-disk files. `mmap()` blurs the line between memory and storage. `fsync()` forces dirty pages from the page cache to disk.
- **[[../02_networking/networking|Networking]]**: Zero-copy networking (`sendfile()`, `splice()`) avoids copying data between kernel and user-space page caches. Understanding virtual memory explains why zero-copy matters.
- **[[../03_databases/01_storage_engines/storage_engines|Databases — Storage Engines]]**: Buffer pool management IS page replacement. PostgreSQL's shared_buffers is an application-level page cache. Index lookups are random page accesses with TLB implications.
- **[[../03_databases/02_indexing/indexing|Databases — Indexing]]**: B-tree node size is chosen to match page size. Index scans are sequential page accesses (good TLB behavior) vs random lookups (bad TLB behavior).
- **[[../04_distributed_systems/distributed_systems|Distributed Systems]]**: Memory limits and OOM behavior affect distributed system availability. A node OOM-killed during a Raft election can cause a leader re-election cascade.
- **[[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|AI/ML — Inference Serving]]**: vLLM's PagedAttention is a direct application of virtual memory paging to GPU KV-cache management.

## Deep-Dive Questions

### 1. "Redis is single-threaded but uses fork() for RDB snapshots. Explain exactly what happens to memory during and after the fork. Why can a 10GB Redis instance temporarily require 20GB of physical memory? How does copy-on-write mitigate this, and when does it fail to help?"

**A strong answer touches on:**
- fork() creates a child with shared physical pages, all marked read-only (COW)
- Child reads pages sequentially to serialize to disk — doesn't trigger COW
- Parent continues serving writes — each write to a page triggers a COW fault, copying that 4KB page
- If the workload modifies every page during the snapshot window, you need 2x physical memory
- THP makes this worse: COW copies 2MB instead of 4KB per write, amplifying memory usage
- `overcommit_memory` must allow fork even when physical memory looks insufficient
- Monitoring: `used_memory_rss` vs `used_memory` in Redis INFO shows COW overhead

### 2. "PostgreSQL has both `shared_buffers` (its own page cache) and the OS page cache. Why does PostgreSQL maintain its own cache instead of relying entirely on the OS? When do these two caches conflict?"

**A strong answer touches on:**
- PostgreSQL needs: pin semantics (hold pages during transactions), dirty page write ordering (WAL), access pattern awareness (sequential scan prefetch), eviction control (clock sweep with usage count)
- The OS page cache doesn't support these — it's generic LRU with no concept of database transactions
- Double-buffering: the same 8KB PostgreSQL page sits in both shared_buffers and the OS page cache, wasting memory
- This is why `shared_buffers` is set to ~25% of RAM, not 100% — leave room for OS cache of the rest of the data
- MySQL InnoDB uses `O_DIRECT` to bypass OS cache entirely, avoiding double-buffering but losing the benefit of OS-level caching for non-buffer-pool reads
- The debate: explicit I/O management (InnoDB) vs cooperative caching (PostgreSQL) vs full mmap (LMDB)
- This connects to [[../../03_databases/01_storage_engines/storage_engines|Databases — Storage Engines]] for buffer pool internals and [[04_persistence]] for the double-caching / O_DIRECT trade-off

### 3. "vLLM's PagedAttention applies virtual memory concepts to LLM KV-cache. What are the 'pages'? What is the 'page table'? What is the equivalent of a TLB miss? Why does this matter for inference throughput?"

**A strong answer touches on:**
- Pages = fixed-size blocks of KV-cache (e.g., 16 tokens worth of key and value tensors)
- Page table = block table mapping logical token positions to physical GPU memory blocks
- TLB miss equivalent = block table lookup miss, requiring a "walk" to find the physical block
- Without paging: each request pre-allocates max_seq_len of contiguous GPU memory → massive internal fragmentation
- With paging: allocate blocks on demand, non-contiguously → 2-4x better GPU memory utilization → 2-4x more concurrent requests → 2-4x better throughput
- COW equivalent: beam search / parallel sampling can share prefix KV-cache blocks, copying only on divergence
- This connects to [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|AI/ML — Inference Serving]] for production PagedAttention details

### 4. "Why do databases use huge pages? Calculate the TLB coverage for a 128GB database with 4KB pages vs 2MB pages. How many TLB entries would you need in each case?"

**A strong answer touches on:**
- 128GB / 4KB = 33,554,432 pages. With 1024 TLB entries, coverage = 4MB = 0.003% of the dataset. Random index lookups miss the TLB nearly every time, adding ~100ns per access.
- 128GB / 2MB = 65,536 pages. With 1024 TLB entries, coverage = 2GB = 1.6% of the dataset. 512x improvement.
- To cover 128GB with 4KB pages: need 33.5M TLB entries (impossible). With 2MB pages: need 65,536 entries (large but closer to feasible).
- In practice, databases with random access patterns (B-tree lookups) benefit enormously from huge pages. Sequential scan workloads (analytics) benefit less because they have good spatial locality even with 4KB pages.
- Caveat: Redis should disable THP (Transparent Huge Pages) because THP's background compaction and COW at 2MB granularity cause latency spikes.

### 5. "Explain how a memory-mapped file (mmap) works at the OS level. Why does Lucene use mmap for its index files? What are the risks — when does mmap perform worse than explicit read() calls?"

**A strong answer touches on:**
- mmap creates PTEs mapping virtual pages to file offsets. No data is loaded until accessed. First access → page fault → kernel loads page from disk into page cache → updates PTE → resumes process.
- Lucene benefits: zero system-call overhead for reads (just memory access), OS handles caching automatically, multiple Lucene segments can share cached pages.
- Risks: (1) Eviction is controlled by OS, not application — hot pages can be evicted under memory pressure, causing unpredictable latency spikes. (2) Error handling — I/O errors become SIGBUS signals instead of return codes. (3) Random write patterns trigger per-page COW. (4) Memory accounting is confusing (RSS vs shared vs file-backed pages).
- Andrew Pavlo's argument against mmap in databases: databases know their access patterns better than the OS. Explicit I/O lets databases control prefetching, eviction, and error handling.
- This connects to [[../../03_databases/01_storage_engines/storage_engines|Databases — Storage Engines]] for how databases implement their own buffer management

### 6. "A JVM-based service (e.g., Cassandra) has a 32GB heap. During a full GC, the GC traverses the entire heap. Explain how this interacts with the OS memory system. What happens if parts of the heap have been paged out to swap?"

**A strong answer touches on:**
- Full GC traverses every live object, touching every heap page. Working set during GC = entire heap (32GB).
- If any heap pages are in swap, GC triggers major page faults — each adding ~5-10ms. With thousands of swapped pages, GC can take minutes instead of seconds.
- Rule: never let JVM heap be swapped. Use `-XX:+AlwaysPreTouch` to fault in all heap pages at startup. Set `vm.swappiness = 1` or use `mlockall()`.
- Even without swap, GC pressure causes the OS to reclaim page cache pages. If Cassandra's SSTables are cached in the page cache, GC-induced eviction causes I/O latency spikes on the next read.
- Modern collectors (ZGC, Shenandoah) do concurrent marking but still need to access the full heap for relocation. They reduce pause time but don't reduce the memory pressure.
- This connects to [[03_concurrency]] for how GC pauses interact with thread scheduling and tail latency

## Recommended Reading

### Blog Posts and Articles
- **"Are You Sure You Want to Use MMAP in Your DBMS?" (Andrew Pavlo et al., CIDR 2022)** — Rigorous analysis of why mmap is problematic for databases. Essential reading for understanding the buffer pool vs mmap debate.
- **"Transparent Huge Pages: measuring the performance impact" (Tomas Doran, 2019)** — Practical measurements of THP impact on Redis, MongoDB, and JVM workloads. Explains when to enable/disable THP.
- **"vLLM: Easy, Fast, and Cheap LLM Serving with PagedAttention" (Kwon et al., SOSP 2023)** — The paper introducing PagedAttention. A beautiful example of applying OS concepts to ML systems.

### Textbook References

| Topic | OSTEP | DDIA | Other |
|-------|-------|------|-------|
| Address spaces | Ch. 13: Address Spaces | — | Tanenbaum MOS Ch. 3 |
| Memory API (malloc/free) | Ch. 14: Memory API | — | Stevens APUE Ch. 7 |
| Address translation | Ch. 15: Address Translation | — | — |
| Segmentation | Ch. 16: Segmentation | — | — |
| Free-space management | Ch. 17: Free-Space Mgmt | — | — |
| Paging: introduction | Ch. 18: Paging Introduction | — | — |
| TLBs | Ch. 19: Faster Translations | — | — |
| Multi-level page tables | Ch. 20: Smaller Tables | — | — |
| Swapping: mechanisms | Ch. 21: Beyond Physical Memory | — | — |
| Swapping: policies | Ch. 22: Page Replacement | — | — |
| Buffer pool management | — | Ch. 3: Storage and Retrieval | Database Internals Ch. 5 |
| Memory-mapped I/O | — | — | Stevens APUE Ch. 14 |
| Huge pages | — | — | Linux Kernel Dev Ch. 15 (Love) |

## Exercises

### 1. Page Table Walker (`exercises/page_table_walker.py`)

Build a two-level page table with a TLB cache. Simulate different memory access patterns (sequential, random, strided) and measure TLB hit rates. Analyze why database sequential scans have different TLB behavior than random index lookups, and how prefetching interacts with the TLB.

**System design connection**: TLB behavior directly affects database performance. When PostgreSQL does a sequential scan, it accesses pages in order — excellent TLB locality. When it does a random B-tree lookup, each node access may miss the TLB. This is one reason why PostgreSQL's query planner sometimes chooses a sequential scan over an index scan for large result sets — the TLB and cache locality of sequential access can outweigh the I/O savings of an index.

### 2. Memory Allocator (`exercises/memory_allocator.c`)

Build a slab allocator — pre-allocated pools of fixed-size objects. This is what the Linux kernel uses internally (SLUB allocator) and what many high-performance systems implement for their own memory management.

**System design connection**: Database buffer pools are essentially slab allocators for page-sized objects, with added features like pinning (prevent eviction while a transaction is using the page) and dirty page tracking. Understanding slab allocation helps you reason about connection pool sizing, object pool patterns, and why arena allocators reduce GC pressure in managed languages.
