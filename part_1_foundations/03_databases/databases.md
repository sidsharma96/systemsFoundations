# Module 03: Databases

## Why Databases?

Every system you design — from a chat application to an analytics pipeline to an AI inference platform — stores and retrieves data. Databases are the engines that make this possible, and they're built entirely from the OS primitives you studied in Module 01: page caches, file I/O, fsync, concurrency control, and process models. Understanding database internals transforms you from someone who *uses* databases into someone who can *reason about* database behavior under pressure.

| Database Concept | What It Does | Where It Reappears |
|-----------------|-------------|-------------------|
| **Storage Engines** | Organize data on disk (B-tree vs LSM) | Kafka (log-structured), Elasticsearch (Lucene segments), RocksDB in everything |
| **Indexes** | Speed up reads at the cost of writes | Search systems, time-series DBs, covering indexes eliminating table lookups |
| **Transactions** | Guarantee correctness under concurrency | Payment systems (exactly-once), Saga patterns in microservices, distributed locks |
| **Recovery (WAL)** | Survive crashes without data loss | Kafka durability, etcd reliability, PostgreSQL crash recovery, filesystem journaling |

Databases aren't black boxes — they make explicit trade-offs between read performance, write performance, storage efficiency, and durability. A staff engineer needs to understand *why* PostgreSQL is slow for a particular query, *why* an LSM-based system has write amplification, *why* MVCC causes bloat, and *when* to reach for a different tool entirely. This module gives you that understanding.

## Module Map

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Module 03: Databases"
        SE[01 Storage Engines<br/>Page layout, heap vs clustered,<br/>B-tree vs LSM, column stores]
        IX[02 Indexing<br/>B-tree internals, PostgreSQL indexes,<br/>probabilistic data structures]
        TX[03 Transactions<br/>Isolation levels, MVCC,<br/>distributed transactions, Sagas]
        RC[04 Recovery<br/>WAL, checkpointing,<br/>ARIES, fsync]
    end

    SE -->|"indexes sit on top of"| IX
    TX -->|"MVCC creates row versions in"| SE
    RC -->|"WAL protects"| TX
    RC -->|"WAL enables crash recovery for"| SE
    IX -->|"index bloat from"| TX

    subgraph "Builds On"
        OS_M[Module 01: Memory<br/>Page caches, TLB, mmap]
        OS_P[Module 01: Persistence<br/>fsync, journaling, I/O]
        OS_C[Module 01: Concurrency<br/>Locks, readers-writers]
    end

    subgraph "Feeds Into"
        DIST[Module 04: Distributed<br/>Replication, partitioning,<br/>consensus]
        BB[Module 07: Building Blocks<br/>Databases at scale,<br/>caching, message queues]
        DD[Module 08: Design Exercises<br/>Nearly every design problem]
        OBS[Module 06: Observability<br/>Time-series storage,<br/>log indexing]
        AI[Module 05: AI/ML<br/>Vector databases, RAG]
    end

    OS_M -.->|"buffer pools are<br/>application-level page caches"| SE
    OS_P -.->|"fsync, direct I/O"| RC
    OS_C -.->|"readers-writers → MVCC"| TX

    SE -.->|"LSM trees, replication"| DIST
    TX -.->|"distributed transactions"| DIST
    SE -.->|"storage engine choices"| BB
    SE -.->|"time-series storage"| OBS
    IX -.->|"vector indexes"| AI
    SE -.-> DD
    TX -.-> DD
```

## How the Four Subtopics Connect

The four subtopics form a coherent stack — you can't fully understand any one without the others:

### Storage Engines → Indexing
Storage engines determine *how* data is physically organized on disk. Indexes are structures *built on top of* that storage to accelerate reads. A B-tree index in PostgreSQL is a separate file from the heap (table data). In InnoDB, the primary index *is* the table (clustered index). Understanding the storage engine tells you what an index lookup actually does at the I/O level.

### Transactions → Storage Engines
MVCC (the dominant concurrency control mechanism) creates multiple physical versions of each row. In PostgreSQL, old versions live in the heap alongside current data — causing table bloat. In MySQL/InnoDB, old versions go to a separate undo log. The storage engine design directly determines the cost of concurrency.

### Recovery → Everything
Write-ahead logging (WAL) is the foundation of both durability and atomicity. Every write goes to the WAL before it touches data pages. The WAL also powers replication (PostgreSQL streaming replication ships WAL records) and change data capture. Understanding WAL connects databases to Kafka (which *is* a distributed WAL) and to filesystem journaling from Module 01.

### Indexing → Transactions
Index maintenance has transactional implications. When PostgreSQL's MVCC creates a new row version, *every* index pointing to that row gets a new entry (unless HOT updates apply). This is why heavy-write workloads cause index bloat, and why `VACUUM` exists to reclaim dead index entries.

## What's in Each Subtopic

### [[01_storage_engines/storage_engines|01. Storage Engines]]
How databases physically organize data on disk: page-oriented storage (slotted pages, heap files), clustered vs heap storage (PostgreSQL vs InnoDB), B-tree vs LSM-tree engines, row stores vs column stores, and time-series database storage. **Production reality**: PostgreSQL heap storage with MVCC versioning, InnoDB clustered indexes, RocksDB as the universal LSM engine, ClickHouse columnar scanning at 1B rows/sec, OpenAI scaling PostgreSQL to 800M users, Discord's database migrations.

**Exercise:**
- `page_layout.py` — Simulate row-oriented vs column-oriented page storage. Compare I/O for point lookups vs analytical scans.

### [[02_indexing/indexing|02. Indexing]]
Index structures and their trade-offs: B+ tree internals with disk I/O simulation, PostgreSQL index types (B-tree, Hash, GIN, GiST, BRIN), covering indexes and index-only scans, composite indexes and the leftmost prefix rule, index bloat. Plus: probabilistic data structures (Bloom filters, Count-Min Sketch, HyperLogLog, t-digest) that appear in multiple design exercises.

**Exercise:**
- `btree_with_disk.py` — B+ tree where each node is a disk page. Count I/O for operations and compare with LSM-tree I/O.

### [[03_transactions/transactions|03. Transactions]]
Concurrency control and correctness guarantees: ACID properties, isolation levels across PostgreSQL/MySQL/Oracle, MVCC implementation differences (PostgreSQL heap-based vs InnoDB undo-log-based), snapshot isolation vs serializable, write skew anomalies, distributed transactions (2PC and why it's avoided), Saga pattern, optimistic vs pessimistic concurrency.

**Exercise:**
- `mvcc_sim.py` — Build a simplified MVCC system with version chains and snapshot isolation. Demonstrate write skew.

### [[04_recovery/recovery|04. Recovery]]
Crash recovery and durability: WAL mechanics, log record structure, force/no-force and steal/no-steal policies, checkpointing (simple and fuzzy), ARIES recovery algorithm (analysis, redo, undo phases), fsync and durability layers, WAL as a replication and CDC mechanism.

**Exercise:**
- `wal_recovery.py` — Key-value store with WAL. Simulate crashes and recover by replaying the log.

## How Database Concepts Underpin Everything Else

| Later Module | Database Concept in Action |
|-------------|--------------------------|
| **Distributed Systems: Replication** | PostgreSQL streaming replication ships WAL records; leader-follower is standard for read scaling |
| **Distributed Systems: Partitioning** | Hash partitioning (Cassandra), range partitioning (CockroachDB), the sharding decision |
| **Distributed Systems: Consensus** | etcd uses Raft for consensus on a key-value store backed by... a storage engine with WAL |
| **Building Blocks: Caching** | Cache-aside pattern requires understanding read/write paths through the storage engine |
| **Building Blocks: Databases at Scale** | Sharding, read replicas, connection pooling — all depend on understanding database internals |
| **AI/ML: Vector Databases** | pgvector extends PostgreSQL's index system with HNSW and IVFFlat |
| **Observability: Metrics** | Time-series databases (Prometheus, InfluxDB) use LSM-tree storage optimized for time-indexed writes |
| **Design: Payment Processing** | Exactly-once payment requires understanding transaction isolation and idempotency |
| **Design: Real-Time Analytics** | Column stores (ClickHouse) vs time-series DBs (TimescaleDB) — storage engine choice drives query performance |
| **Design: Twitter Timeline** | Fan-out decisions depend on understanding write amplification vs read amplification |
| **Deep-Dive: Discord Migrations** | MongoDB → Cassandra → ScyllaDB illustrates storage engine trade-offs at trillion-message scale |

## Time Estimate

| Activity | Hours |
|----------|-------|
| Reading (READMEs + textbook references) | 20-25 |
| Implementation exercises | 15-20 |
| Deep-dive questions (self-study) | 8-10 |
| **Total** | **43-55** |

## Prerequisites

- [[../01_operating_systems/02_memory/memory|Module 01 — Memory]]: Page caches, virtual memory (database buffer pools build directly on these)
- [[../01_operating_systems/04_persistence/persistence|Module 01 — Persistence]]: fsync, journaling, I/O patterns (WAL and crash recovery assume this knowledge)
- [[../01_operating_systems/03_concurrency/concurrency|Module 01 — Concurrency]]: Locks, readers-writers problem (MVCC is an evolution of readers-writers)
- Comfortable with SQL (SELECT, INSERT, UPDATE, transactions, indexes)
- Python 3.11+ (for implementation exercises)

## References

### Primary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 3: Storage and Retrieval (storage engines, indexes)
  - Chapter 7: Transactions (isolation levels, MVCC, distributed transactions)
  - Chapter 5: Replication (WAL-based replication, consistency)
- **Database Internals** — Petrov
  - Part I: Storage Engines (B-trees, LSM-trees, page structures)
  - Part II: Distributed Systems (covers consensus on storage)

### Supplementary Texts
- **Architecture of a Database System** — Hellerstein, Stonebraker, Hamilton (paper — excellent overview)
- **CMU 15-445** — Andy Pavlo's database course (free lectures and notes online)
- **PostgreSQL Internals** — Suzuki (for PostgreSQL-specific implementation details)

### Key Papers
- "The Log-Structured Merge-Tree (LSM-Tree)" — O'Neil et al.
- "ARIES: A Transaction Recovery Method Supporting Fine-Granularity Locking" — Mohan et al.
- "A Critique of ANSI SQL Isolation Levels" — Berenson et al.
- "Serializable Isolation for Snapshot Databases" — Cahill et al.
- "The Design and Implementation of Modern Column-Oriented Database Systems" — Abadi et al.

### Recommended Blog Posts
- **"Scaling ChatGPT's PostgreSQL to 800M Users"** — OpenAI Engineering Blog (January 2026)
- **"How Discord Stores Trillions of Messages"** — Discord Engineering Blog (2023)
- **"How Uber Serves Over 40 Million Reads Per Second"** — Uber Engineering (2024)
- **"Time Series Databases for System Design"** — HelloInterview deep dive
- **"Data Structures for Big Data in System Design"** — HelloInterview deep dive
