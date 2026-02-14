# Persistence

## What Is It?

Persistence is the art of making data survive power failures, crashes, and hardware death. It answers the most fundamental question in systems engineering: *when you call write(), is your data actually safe?*

The answer is surprisingly nuanced. Between your application and the physical storage media sit multiple layers of caching, buffering, and reordering — each of which can lose your data if the system crashes at the wrong moment. Understanding this I/O stack is essential for any engineer working with databases, message brokers, or any system that promises durability.

The core tension: writes are slow (especially to spinning disks), so every layer tries to batch and reorder them for performance. But batching and reordering make crash recovery harder. Every major database, file system, and distributed system resolves this tension with some variant of **write-ahead logging** — the single most important technique in persistence.

## How It Works

### The I/O Stack: Application to Physical Media

When your application writes data, it passes through multiple layers, each with its own buffer:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
flowchart TD
    A(["Application writes data"]) --> B["Application Buffer\n(stdio, BufferedIO)"]
    B -->|"write() syscall"| C["OS Page Cache (RAM)\nData is here after write() returns"]
    C -->|"writeback (async)\nor fsync (forced)"| D["Disk Controller\nWrite Cache (volatile DRAM!)"]
    D -->|"controller flushes\nto media"| E[("Physical Media\n(SSD NAND / HDD platter)\nData is truly durable here")]

    style C fill:#ebcb8b,color:#000,stroke:#333
    style D fill:#bf616a,color:#fff,stroke:#333
    style E fill:#a3be8c,color:#000,stroke:#333
```

> **CRITICAL**: `write()` returning does NOT mean data is on disk.
> Only `fsync()` forces data through all layers to persistent media.
> (And even fsync has caveats — see Production Reality.)

```
Application writes data
        │
        v
┌──────────────────────┐
│  Application Buffer  │  ← Your language runtime's buffered I/O
│  (stdio, BufferedIO) │    (fwrite, Python's open())
└──────────┬───────────┘
           │ write() syscall
           v
┌──────────────────────┐
│   OS Page Cache      │  ← Kernel's in-memory cache of disk pages
│   (RAM)              │    Data is here after write() returns
└──────────┬───────────┘
           │ writeback (async) or fsync (forced)
           v
┌──────────────────────┐
│  Disk Controller     │  ← Hardware write cache (volatile!)
│  Write Cache (DRAM)  │    May acknowledge write before media commit
└──────────┬───────────┘
           │ controller flushes to media
           v
┌──────────────────────┐
│  Physical Media      │  ← Actual persistent storage
│  (SSD NAND / HDD     │    Data is truly durable here
│   magnetic platter)  │
└──────────────────────┘
```

### The Crash Consistency Problem

The fundamental problem: multi-block updates are not atomic. If the system crashes mid-update, you can end up in an inconsistent state.

**Example: appending to a file requires three writes:**
1. Write the new data block
2. Update the inode (size, new block pointer)
3. Update the data bitmap (mark block as allocated)

```
Crash During Multi-Block Update:

All 3 written:     ✅ Consistent — normal operation

Only data written: ❌ Data block exists but nothing points to it
                      (leaked block — space wasted, no corruption)

Only inode updated:❌ Inode points to block with garbage data
                      (DATA CORRUPTION — file reads return garbage)

Only bitmap updated:❌ Block marked used but no file owns it
                       (leaked block — space wasted)

Inode + bitmap,    ❌ Metadata is consistent but data block
no data:              contains old/garbage content
                      (SILENT DATA CORRUPTION — worst case)
```

There is no safe ordering of these three writes that prevents all inconsistencies. This is why we need journaling.

### Write-Ahead Logging (Journaling)

**The key insight**: Before modifying any data in place, write a complete record of what you intend to do to a sequential log. If you crash, replay the log.

```
Write-Ahead Log (WAL) Protocol:

Step 1: Write to journal (sequential, append-only)
┌────────────────────────────────────────────────────┐
│ TxBegin │ Inode(new) │ Bitmap(new) │ Data │ TxEnd │
└────────────────────────────────────────────────────┘
              Journal area on disk

Step 2: Wait for journal write to reach physical media (fsync)

Step 3: Write updates to actual locations (checkpoint)
┌────────────┐  ┌──────────┐  ┌────────────┐
│ Inode area │  │  Bitmap  │  │ Data area  │
└────────────┘  └──────────┘  └────────────┘

Step 4: Mark journal entry as complete (free space)
```

**Recovery after crash:**
- If crash before TxEnd written → discard incomplete journal entry (nothing was modified)
- If crash after TxEnd but before checkpoint → replay journal entries to their target locations
- If crash after checkpoint → nothing to do (already consistent)

**This is the same protocol used by:**
- ext4 (filesystem journaling)
- PostgreSQL (WAL)
- MySQL/InnoDB (redo log)
- SQLite (rollback journal or WAL mode)
- Kafka (append-only commit log — the entire log IS the data)

### Journaling Modes

File systems offer different journaling modes that trade safety for performance:

```
                        Journals Metadata?  Journals Data?  Performance  Safety
                        ─────────────────  ──────────────  ───────────  ──────
data=journal            Yes                Yes             Slowest      Safest
data=ordered (ext4 default) Yes            No*             Medium       Good
data=writeback          Yes                No              Fastest      Weakest

* data=ordered: data blocks written BEFORE metadata journal commit.
  This ensures that if metadata says "file is 1000 bytes," the data
  blocks for those bytes contain valid (new) data, not garbage.
```

**Why most databases bypass filesystem journaling entirely**: Databases implement their own WAL because:
1. They need control over exactly when data hits disk (fsync timing)
2. They need page-level (not block-level) crash recovery
3. They need transaction semantics (commit/rollback) that filesystems don't provide
4. They can't afford the double-write penalty (data written to filesystem journal AND database WAL)

### Log-Structured File Systems (LFS)

Instead of updating data in place (overwrite), write everything sequentially to a log:

```
Traditional (in-place update):
┌──────────────────────────────────────┐
│  Block 5  │  Block 6  │  Block 7    │
└──────────────────────────────────────┘
Update block 6: seek to block 6, overwrite it (random write)

Log-structured:
┌──────────────────────────────────────────────────────┐
│  Block 5  │  Block 6  │  Block 7  │  Block 6'(new)  │───> always append
└──────────────────────────────────────────────────────┘
Update block 6: append new version at the end (sequential write)
```

**Benefits**: Sequential writes are 10-100x faster than random writes on HDDs. Crash recovery is simpler (the log IS the recovery log).

**Challenges**: Reading requires an index to find the latest version. Old versions must be garbage collected (compaction). This is exactly the trade-off LSM trees make — covered in [[../../03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]].

### RAID

RAID distributes data across multiple disks for performance and/or redundancy:

| Level | Name | Layout | Capacity | Fault Tolerance | Use Case |
|-------|------|--------|----------|-----------------|----------|
| RAID 0 | Striping | Split across N disks | N × disk | None | Temporary data, caches |
| RAID 1 | Mirroring | Full copy on 2 disks | 1 × disk | 1 disk failure | Boot drives, logs |
| RAID 5 | Distributed parity | Data + parity across N disks | (N-1) × disk | 1 disk failure | General storage |
| RAID 6 | Double parity | Data + 2 parity blocks | (N-2) × disk | 2 disk failures | Large arrays |
| RAID 10 | Striped mirrors | RAID 0 of RAID 1 pairs | N/2 × disk | 1 per mirror pair | Databases (performance + safety) |

**RAID is NOT backup.** RAID protects against disk failure. It does not protect against accidental deletion, corruption, ransomware, or site-wide disaster. Backups are a separate concern.

## Production Reality

### File System Journaling (ext4)

ext4 is the default Linux filesystem and uses journaling to ensure crash consistency. Its default mode (`data=ordered`) journals metadata only but forces data blocks to be written before the metadata journal commit.

**The ext4 delayed allocation controversy**: ext4 batches block allocation for better performance (allocates at writeback time, not write time). This means data can sit in the page cache without allocated disk blocks. If the system crashes before writeback, data is lost — even if the application called `write()`. This caused data loss for users upgrading from ext3 and led to patches ensuring `fsync()` forces allocation.

**Production implication**: Never assume `write()` means your data is durable. Always `fsync()` critical data. Databases and log systems (PostgreSQL, Kafka) call `fsync()` explicitly because they cannot rely on filesystem writeback timing.

### Direct I/O vs Buffered I/O

```
Buffered I/O (default):
Application → write() → OS Page Cache → writeback → Disk
                              │
                    Application reads hit the cache
                    (fast, but OS decides when to flush)

Direct I/O (O_DIRECT):
Application → write() → Disk controller → Disk
                   │
            Bypasses OS page cache entirely
            Application manages its own caching
```

**Why databases use Direct I/O:**

1. **Avoid double caching**: PostgreSQL maintains its own buffer pool (`shared_buffers`). With buffered I/O, data exists in both PostgreSQL's cache AND the OS page cache — wasting RAM. Direct I/O eliminates the OS copy.
2. **Predictable I/O timing**: With buffered I/O, the OS can delay writeback indefinitely. Direct I/O gives the application control over when data hits disk.
3. **Avoid page cache pollution**: A sequential scan reading a 100GB table would evict hot data from the OS page cache. Direct I/O prevents this.

**Who uses Direct I/O:**
- MySQL/InnoDB (`innodb_flush_method=O_DIRECT`)
- Oracle Database (always)
- ScyllaDB (always — their entire I/O stack is async direct I/O via `io_uring`)

**Who doesn't:**
- PostgreSQL (uses buffered I/O by default because it also needs OS readahead for sequential scans; see `effective_io_concurrency`)
- SQLite (targets small/embedded use cases where page cache is helpful)

### fsync and Durability Guarantees

`fsync(fd)` tells the OS: "flush all modifications of this file from page cache to physical media. Do not return until the data is durable."

**What fsync() guarantees:**
- All data written to this file descriptor is on persistent media
- All metadata (size, timestamps, block pointers) is on persistent media
- On conformant hardware, the data will survive power loss

**What fsync() does NOT guarantee:**
- That the *directory entry* is durable (you need `fsync()` on the parent directory too for new files)
- That the disk controller's write cache has actually flushed (some controllers lie — `barriers` and `FUA` bits exist for this)
- That the data is on persistent media for non-enterprise SSDs (consumer SSDs may have volatile write caches)

**The 2018 PostgreSQL fsync bug:**

PostgreSQL assumed that if `fsync()` failed (returned an error), it could simply retry the `fsync()` later and the data would be written. This was wrong. On Linux, when `fsync()` fails due to an I/O error:
1. The kernel marks the dirty pages as clean (because it tried and failed)
2. A subsequent `fsync()` finds no dirty pages and returns success
3. The data was never written to disk — but PostgreSQL thinks it was

This could cause silent data corruption. The fix required PostgreSQL to treat `fsync()` errors as fatal — panic and restart, rather than retry. This was a wake-up call for the entire database community about the subtleties of the I/O stack.

**The lesson**: `fsync()` is the foundation of crash safety, and it's more complex than "make data durable." Understanding its guarantees and edge cases is critical for any system that promises durability.

### SSD vs HDD Access Patterns

```
HDD (spinning disk):
┌─────────────────────────────────────────┐
│  Seek: move head to track    (3-15 ms)  │
│  Rotate: wait for sector     (2-8 ms)   │
│  Transfer: read/write data   (fast)     │
│                                          │
│  Random read: ~10 ms (100 IOPS)          │
│  Sequential read: ~100-200 MB/s          │
│  Ratio: sequential is ~1000x faster     │
└─────────────────────────────────────────┘

SSD (NAND flash):
┌─────────────────────────────────────────┐
│  No moving parts — no seek/rotation     │
│  Random read: ~50-100 μs (10K-100K IOPS)│
│  Sequential read: ~500-3500 MB/s         │
│  Ratio: sequential is ~3-10x faster     │
│                                          │
│  BUT: writes are asymmetric!             │
│  - Must erase entire block (128-512 KB)  │
│    before writing                        │
│  - Erase is slow (1-2 ms)               │
│  - This causes write amplification      │
└─────────────────────────────────────────┘
```

**Implications for data structure design:**

| Data Structure | HDD Performance | SSD Performance | Reason |
|---------------|----------------|----------------|--------|
| B-tree | Good (large nodes reduce seeks) | Excellent | Seeks don't matter on SSD; node reads are fast |
| LSM tree | Excellent (all sequential writes) | Good | Sequential advantage smaller on SSD |
| Hash index | Terrible (random reads) | Good | Random reads are fast on SSD |
| Heap scan | Good (sequential) | Good | Both do well with sequential access |

**Why LSM trees were invented for HDDs but still matter on SSDs**: LSM trees convert random writes to sequential writes. On HDDs, this was essential (1000x speedup). On SSDs, the advantage is smaller (~3-10x), but LSM trees still help by reducing write amplification and enabling better space utilization. RocksDB (LSM) is used extensively in SSD-based systems (CockroachDB, TiDB, YugabyteDB).

### Write Amplification

**Write amplification (WA)** is the ratio of actual bytes written to physical media vs. the logical bytes your application intended to write. A WA of 10x means writing 1 MB of application data causes 10 MB of physical writes.

Sources of write amplification stack multiplicatively:

```
Write Amplification Stack:

Application writes 1 KB
    │
    ├── Filesystem journaling: writes data + journal entry     ×2
    │   (data=journal mode)
    │
    ├── Database WAL: writes to WAL + data file                ×2
    │
    ├── LSM compaction: rewrites data during merge             ×10-30
    │   (depends on write pattern and compaction strategy)
    │
    ├── SSD Flash Translation Layer (FTL):                     ×2-5
    │   - Must erase entire 128KB block to rewrite 4KB page
    │   - Garbage collection rewrites valid pages from
    │     partially-invalid blocks
    │
    └── Total WA: can be 40-300x for worst-case patterns!
```

**Why write amplification matters:**
1. **SSD lifetime**: NAND flash cells wear out after a finite number of writes (typically 1K-100K program-erase cycles). High WA shortens SSD lifespan.
2. **Write throughput**: The SSD's internal bandwidth is consumed by amplified writes, reducing effective throughput for your application.
3. **Tail latency**: SSD garbage collection causes latency spikes when it needs to erase and rewrite blocks. This is why SSDs sometimes have unexplained latency outliers.

**Production mitigation:**
- RocksDB uses **leveled compaction** to limit WA to ~10-30x
- RocksDB's **universal compaction** offers lower WA (~5-10x) but uses more space
- Kafka's **append-only log** has WA of ~1-2x (almost no amplification, since it never rewrites data)
- Enterprise SSDs have **over-provisioning** (extra NAND reserved for GC) to reduce WA and improve endurance

### The Buffer Pool (Databases Managing Their Own Persistence)

Production databases don't just write to files — they maintain elaborate in-memory buffer pools to manage which pages are in RAM and which are on disk:

```
PostgreSQL Buffer Pool:

                  shared_buffers (e.g., 8 GB)
              ┌─────────────────────────────────┐
              │ Page 42 │ Page 17 │ Page 203 │...│
              │ (dirty) │ (clean) │ (dirty)  │   │
              └────┬────────────────────┬────────┘
                   │                    │
         ┌────────┘                    └────────┐
         │ Background writer                    │ Checkpointer
         │ writes dirty pages                   │ periodic bulk flush
         v                                      v
    ┌──────────────────────────────────────────────┐
    │              Data files on disk               │
    └──────────────────────────────────────────────┘

Buffer replacement: Clock algorithm (approximation of LRU)
Pin/unpin: prevent eviction during active use
Dirty flag: track which pages need writing back
```

This is literally the same concept as OS page cache management — covered in [[02_memory]]. The database implements its own version because it needs:
- **Pinning**: prevent eviction of pages being actively used by a query
- **Write ordering**: control exactly when dirty pages are flushed (WAL must be flushed before data pages)
- **Page-level recovery**: track modifications at page granularity for crash recovery

## Complexity / Performance Summary

| Operation | HDD | SSD (SATA) | SSD (NVMe) | Notes |
|-----------|-----|-----------|-----------|-------|
| Random read (4 KB) | ~10 ms | ~100 μs | ~10-20 μs | 1000x HDD→NVMe improvement |
| Sequential read (1 MB) | ~5 ms | ~1 ms | ~0.3 ms | Sequential advantage smaller on SSD |
| Random write (4 KB) | ~10 ms | ~50-100 μs | ~10-20 μs | SSD writes are slower than reads due to erase |
| Sequential write (1 MB) | ~5 ms | ~0.5 ms | ~0.2 ms | Append-only patterns exploit this |
| fsync() | ~5-15 ms | ~0.1-1 ms | ~10-50 μs | The cost of durability |

| I/O Metric | HDD | SATA SSD | NVMe SSD | Notes |
|-----------|-----|----------|----------|-------|
| IOPS (random 4 KB) | ~100-200 | ~10K-100K | ~100K-1M | Per device |
| Bandwidth (sequential) | ~100-200 MB/s | ~500 MB/s | ~3-7 GB/s | NVMe uses PCIe directly |
| Latency (random) | ~5-15 ms | ~50-100 μs | ~10-20 μs | Median; p99 can be much higher on SSD (GC) |
| Write endurance | Unlimited | 1-10 DWPD | 1-10 DWPD | Drive Writes Per Day (for rated lifetime) |

**Key ratios to remember:**
- **fsync cost**: Calling `fsync()` per write limits you to ~100 writes/sec on HDD, ~10K/sec on SSD. This is why databases batch WAL writes.
- **Sequential vs random on HDD**: ~1000x. This drives the entire LSM tree design.
- **Sequential vs random on NVMe SSD**: ~3-10x. Still matters, but B-trees work well too.

## Connections to Other Modules

- **[[02_memory]]**: The OS page cache is virtual memory applied to file I/O. Database buffer pools mirror OS page replacement algorithms. `mmap()` is the intersection of memory and persistence — covered in memory module.
- **[[03_concurrency]]**: Concurrent file access requires careful synchronization. WAL writes must be serialized or use group commit. The fsync decision (when to flush) is a latency vs throughput trade-off that interacts with concurrent writer performance.
- **[[01_processes]]**: File descriptors are per-process state. `fork()` shares file descriptors with the child — relevant for Redis's background persistence. Processes interact with storage entirely through system calls.
- **[[../../03_databases/01_storage_engines/storage_engines|Databases — Storage Engines]]**: B-trees and LSM trees are the two primary on-disk data structures. Their performance characteristics directly follow from the I/O costs in this module.
- **[[../../03_databases/04_recovery/recovery|Databases — Recovery]]**: WAL and crash recovery are covered here at the OS level; the database recovery module covers ARIES and more sophisticated recovery protocols.
- **[[../../04_distributed_systems/06_stream_processing/stream_processing|Distributed Systems — Stream Processing]]**: Kafka's durability model is built on append-only logs and fsync. Understanding the I/O stack explains Kafka's performance characteristics.
- **[[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Building Blocks — Blob Storage]]**: Object stores (S3) have different durability guarantees than local filesystems. Understanding the I/O stack helps you reason about durability trade-offs.
- **[[../../part_2_modern_systems/06_observability_operations/04_production_debugging/production_debugging|Observability — Production Debugging]]**: I/O latency is a common root cause of production incidents. Understanding the I/O stack helps you read `iostat`, `blktrace`, and identify whether latency is in the application, page cache, or device.

## Deep-Dive Questions

### 1. "Explain the difference between a write() system call returning and the data being durable on disk. What layers of caching exist between your application and the physical storage?"

**A strong answer touches on:**
- `write()` returns as soon as data is copied to the OS page cache — it does NOT mean data is on disk.
- The layers: application buffer → OS page cache (RAM) → disk controller write cache (volatile DRAM on the drive) → physical media (NAND/platter).
- Each layer can lose data on crash. `fsync()` forces through page cache and tells the disk controller to flush. But some consumer SSDs don't honor flush commands (lie about durability).
- Enterprise SSDs have capacitor-backed write caches that flush on power loss. Consumer SSDs generally don't.
- This is why databases call `fsync()` and why "just write to a file" is not crash-safe.
- See also [[02_memory]] for how the OS page cache fits into the broader memory hierarchy

### 2. "PostgreSQL calls fsync() after writing to the WAL. What exactly does fsync() guarantee? What does it NOT guarantee? Why was there a major PostgreSQL bug discovered in 2018 related to fsync() error handling?"

**A strong answer touches on:**
- `fsync()` guarantees that all dirty pages for the file are written to persistent media. The call blocks until the hardware acknowledges persistence.
- It does NOT guarantee: (1) directory entry durability for new files (need `fsync()` on parent directory), (2) that the disk controller actually flushed its cache (depends on hardware honesty / FUA bit), (3) atomicity of the write (partial pages can be written).
- The 2018 bug: Linux clears dirty page flags after a failed `fsync()`. If PostgreSQL retried `fsync()`, the kernel found no dirty pages and returned success — but data was never written. PostgreSQL was designed to retry, not panic.
- The fix: treat `fsync()` failure as fatal (crash and recover from WAL). This was a fundamental assumption violation that the PostgreSQL community, and the broader DB community, had to reckon with.

### 3. "ext4's journaling mode can be 'data=journal', 'data=ordered', or 'data=writeback'. What does each mode guarantee? Why do most databases use their own WAL rather than relying on filesystem journaling?"

**A strong answer touches on:**
- `data=journal`: both data and metadata written to journal first. Safest, but everything is written twice (2x write amplification). Rarely used in production.
- `data=ordered` (default): metadata journaled, data blocks written before metadata journal commit. Guarantees metadata consistency and that new files don't contain garbage. Good default.
- `data=writeback`: metadata journaled, data written whenever. Fastest, but new files may briefly contain garbage from old blocks.
- Databases use their own WAL because: (1) they need transaction-level consistency, not file-level, (2) they need control over fsync timing for performance, (3) filesystem journaling adds write amplification on top of the database's own WAL (double journaling), (4) databases need page-level recovery semantics the filesystem can't provide.
- InnoDB with `O_DIRECT` + its own redo log bypasses filesystem journaling entirely.

### 4. "Why do some databases use O_DIRECT (bypassing the OS page cache) while others don't? What are the trade-offs?"

**A strong answer touches on:**
- O_DIRECT eliminates double caching: without it, data exists in both the database's buffer pool and the OS page cache (wasting RAM).
- O_DIRECT gives the database full control over what's cached, when it's flushed, and I/O ordering — critical for crash safety.
- Trade-off: O_DIRECT means the database must implement its own readahead for sequential scans (the OS page cache does this automatically). It also means small random reads can't benefit from the OS's readahead and caching heuristics.
- MySQL/InnoDB uses O_DIRECT because InnoDB has a sophisticated buffer pool. PostgreSQL doesn't by default because it benefits from OS readahead for sequential scans, though this is changing (work on direct I/O support for PostgreSQL is ongoing).
- ScyllaDB uses O_DIRECT + io_uring for completely async direct I/O, controlling every aspect of the I/O path.
- This connects to [[02_memory]] for the double-buffering problem and [[../../03_databases/01_storage_engines/storage_engines|Databases — Storage Engines]] for buffer pool implementation details

### 5. "Write amplification is a critical concern for SSD-based systems. Explain the sources of write amplification in a system running RocksDB on ext4 on an SSD. How do they compound?"

**A strong answer touches on:**
- Application level: RocksDB LSM compaction rewrites data during merge. WA of ~10-30x depending on level structure and workload.
- Filesystem level: ext4 journaling adds ~1-2x (metadata only in ordered mode). Creating and deleting SST files during compaction involves metadata journaling.
- SSD FTL level: erase block size (128-512 KB) vs write size (4 KB) means garbage collection rewrites valid pages. WA of ~2-5x depending on workload and over-provisioning.
- Total: can compound to 40-300x in worst case. A 1 GB/day logical write workload could cause 40-300 GB/day of physical writes.
- Mitigation: RocksDB's tunable compaction, SSD over-provisioning, choosing appropriate compaction strategy (leveled vs FIFO for time-series data), using direct I/O to avoid filesystem double-write.
- This connects to [[../../03_databases/01_storage_engines/storage_engines|Databases — Storage Engines]] for LSM compaction strategies and B-tree vs LSM write amplification trade-offs

### 6. "Compare Kafka's approach to persistence (append-only log with segment files) to PostgreSQL's approach (WAL + heap files with in-place updates). What are the trade-offs in write amplification, read performance, and crash recovery?"

**A strong answer touches on:**
- Kafka: append-only, never modifies data. Write amplification is ~1x (the best possible). Sequential writes maximize disk bandwidth. Crash recovery is simple: find the last valid offset. Trade-off: no random access by key (consumers must read sequentially), data grows unbounded without compaction/retention policies.
- PostgreSQL: in-place updates with WAL. Each write goes to WAL (sequential) then to heap (random). WA is ~2-3x minimum (WAL + data page + index updates). Crash recovery replays WAL (ARIES protocol). Trade-off: supports random reads by primary key (via B-tree index), but pays for it with write amplification and VACUUM overhead for MVCC dead tuples.
- The fundamental trade-off: Kafka optimizes for throughput of sequential writes/reads (message streaming). PostgreSQL optimizes for random access and transaction semantics (OLTP). Neither is "better" — they solve different problems.
- This connects to the LSM vs B-tree discussion in [[../../03_databases/01_storage_engines/storage_engines|Databases — Storage Engines]]: LSM (like Kafka's log) favors writes; B-tree (like PostgreSQL's heap + index) favors reads. See also [[../../04_distributed_systems/06_stream_processing/stream_processing|Distributed Systems — Stream Processing]] for Kafka's durability model and [[../../03_databases/04_recovery/recovery|Databases — Recovery]] for ARIES recovery protocol details

## Recommended Reading

### Blog Posts and Articles
- **Anthropic "Intermittent Infrastructure Bugs" (September 2025 postmortem)** — While primarily a concurrency bug, this postmortem touches on how hardware differences in floating-point precision affect data persistence and reproducibility in ML inference systems.
- **"Files are hard" (Dan Luu, 2017)** — Comprehensive survey of all the ways file I/O can go wrong: fsync semantics, rename atomicity, partial writes, disk lies.
- **"Ensuring data reaches disk" (LWN.net, 2007)** — Deep dive into the Linux I/O stack and what fsync actually does.
- **"PostgreSQL's handling of fsync() errors is unsafe and risks data loss" (2018)** — The bug report that changed how the PostgreSQL community thinks about fsync.
- **Brendan Gregg's blog on Linux I/O** — iostat, blktrace, and diagnosing I/O latency in production.

### Textbook References

| Topic | OSTEP | DDIA | Other |
|-------|-------|------|-------|
| I/O devices and interaction | Ch. 36: I/O Devices | — | Tanenbaum MOS Ch. 5 |
| Hard disk drives | Ch. 37: Hard Disk Drives | — | — |
| RAID | Ch. 38: RAID | — | "A Case for Redundant Arrays of Inexpensive Disks" (Patterson et al., 1988) |
| Files and directories | Ch. 39: Files and Directories | — | Stevens APUE Ch. 3-4 |
| File system implementation | Ch. 40: FS Implementation | — | — |
| FFS (locality-aware FS) | Ch. 41: FFS | — | "A Fast File System for UNIX" (McKusick et al., 1984) |
| Crash consistency and journaling | Ch. 42: FSCK and Journaling | — | — |
| Log-structured file systems | Ch. 43: LFS | — | "The Design of a Log-Structured File System" (Rosenblum & Ousterhout, 1992) |
| Database WAL and recovery | — | Ch. 3: Storage and Retrieval | Database Internals Ch. 7 (Petrov) |
| B-tree and LSM on disk | — | Ch. 3: Storage and Retrieval | Database Internals Ch. 2-4 (Petrov) |
| SSD internals | — | — | "Understanding Flash" (Cornwell, 2012); Coding for SSDs series (codecapsule.com) |

## Exercises

### 1. Journaling Simulator (`exercises/journaling_sim.py`)

Build a simulated WAL (Write-Ahead Log) with crash recovery. Write operations go to the WAL first (append-only), then to the "data file" (a dict simulating pages on disk). Simulate crashes at different points in the write pipeline and recover by replaying the WAL. Measure: how many operations survive the crash? What's the trade-off between fsync-per-write vs fsync-per-batch?

**System design connection**: This is exactly how PostgreSQL, MySQL, and SQLite achieve crash safety. The same principle powers Kafka's durability — Kafka's commit log IS a WAL where the log itself is the data. Understanding WAL mechanics helps you reason about durability guarantees, recovery time, and the performance cost of `fsync()` in any storage system.
