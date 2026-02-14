# Project: Systems Foundations — Staff-Level Systems Design Curriculum

## Overview

Restructure and massively expand an existing systems study repository into a staff-level engineering training system. The project transforms passive textbook notes into an active, interview-ready curriculum targeting senior/staff roles at companies like Anthropic, OpenAI, Figma, Notion, Meta, Google, Netflix, Spotify, Modal, Baseten, ElevenLabs, and high-growth startups.

The core shift: from "understand concepts" to "reason about trade-offs and design under ambiguity."

## Project Name

`systemsFoundations` (existing repo, restructured in place)

## Key Decisions

- **Existing modules 01-04**: Major rewrite with production reality sections, deep-dive questions, cross-module connections
- **Existing exercises**: Replace with better versions that connect to system design thinking
- **Zig exercises**: Dropped entirely
- **Design exercise format**: Rubric + key insights document (5-6 critical points, not full solutions)
- **AI/ML depth**: Medium on GPU fundamentals, deep on inference serving and RAG
- **High-level design exercises**: 18 exercises across 6 company archetypes
- **Separate from systems-forge**: This is systems design; systems-forge is data structures

## Repository Structure

```
systemsFoundations/
├── README.md                                    # Project overview, learning path, module map
├── SPEC.md                                      # This file
├── CLAUDE.md                                    # Claude Code instructions
├── .gitignore
│
├── part_1_foundations/                           # Theory (rewritten from existing)
│   ├── overview.md
│   ├── 01_operating_systems/
│   │   ├── operating_systems.md                 # Section overview + connections
│   │   ├── 01_processes/
│   │   │   ├── processes.md                     # Theory + production reality + deep-dive Qs
│   │   │   └── exercises/
│   │   │       ├── process_supervisor.py         # Build a simple systemd-like supervisor
│   │   │       └── scheduler_sim.py              # Scheduler with K8s connection
│   │   ├── 02_memory/
│   │   │   ├── memory.md
│   │   │   └── exercises/
│   │   │       ├── page_table_walker.py          # TLB + page table with hit rate analysis
│   │   │       └── memory_allocator.c            # Slab allocator with buffer pool connection
│   │   ├── 03_concurrency/
│   │   │   ├── concurrency.md
│   │   │   └── exercises/
│   │   │       ├── bounded_buffer.py             # With backpressure + Kafka connection
│   │   │       └── lock_implementations.py       # Spin lock, mutex, read-write lock
│   │   └── 04_persistence/
│   │       ├── persistence.md
│   │       └── exercises/
│   │           └── journaling_sim.py             # WAL + crash recovery simulation
│   │
│   ├── 02_networking/
│   │   ├── networking.md
│   │   ├── 01_fundamentals/
│   │   │   ├── fundamentals.md
│   │   │   └── exercises/
│   │   │       └── packet_parser.py              # Parse raw packet bytes
│   │   ├── 02_transport/
│   │   │   ├── transport.md
│   │   │   └── exercises/
│   │   │       └── reliable_transport.py         # Build reliable transport on UDP
│   │   └── 03_application/
│   │       ├── application.md
│   │       └── exercises/
│   │           └── http_server.py                # Simple HTTP/1.1 server from scratch
│   │
│   ├── 03_databases/
│   │   ├── databases.md
│   │   ├── 01_storage_engines/
│   │   │   ├── storage_engines.md
│   │   │   └── exercises/
│   │   │       └── page_layout.py                # Simulate row vs column storage
│   │   ├── 02_indexing/
│   │   │   ├── indexing.md
│   │   │   └── exercises/
│   │   │       └── btree_with_disk.py            # B+ tree with disk I/O simulation
│   │   ├── 03_transactions/
│   │   │   ├── transactions.md
│   │   │   └── exercises/
│   │   │       └── mvcc_sim.py                   # MVCC with snapshot isolation
│   │   └── 04_recovery/
│   │       ├── recovery.md
│   │       └── exercises/
│   │           └── wal_recovery.py               # WAL write + crash + replay
│   │
│   └── 04_distributed_systems/
│       ├── distributed_systems.md
│       ├── 01_time_and_order/
│       │   ├── time_and_order.md
│       │   └── exercises/
│       │       └── vector_clock.py               # Vector clocks + causal violation detection
│       ├── 02_replication/
│       │   ├── replication.md
│       │   └── exercises/
│       │       └── replication_sim.py            # Leader-follower with lag measurement
│       ├── 03_partitioning/
│       │   ├── partitioning.md
│       │   └── exercises/
│       │       └── partitioning_sim.py           # Hash vs range partitioning + rebalancing
│       ├── 04_consensus/
│       │   ├── consensus.md
│       │   └── exercises/
│       │       └── raft_sim.py                   # Simplified Raft leader election
│       ├── 05_batch_processing/
│       │   ├── batch_processing.md
│       │   └── exercises/
│       │       └── mapreduce_sim.py              # MapReduce word count + shuffle phase
│       └── 06_stream_processing/
│           ├── stream_processing.md
│           └── exercises/
│               └── stream_processor.py           # Windowed aggregation + watermarks
│
├── part_2_modern_systems/                        # Entirely new
│   ├── overview.md
│   ├── 05_ai_ml_systems/
│   │   ├── ai_ml_systems.md                     # Module overview
│   │   ├── 01_gpu_fundamentals/
│   │   │   └── gpu_fundamentals.md
│   │   ├── 02_training_infrastructure/
│   │   │   └── training_infrastructure.md
│   │   ├── 03_inference_serving/
│   │   │   ├── inference_serving.md
│   │   │   └── exercises/
│   │   │       ├── kv_cache_calculator.py        # KV-cache memory calculations
│   │   │       └── batching_simulator.py         # Static vs continuous batching comparison
│   │   ├── 04_vector_databases_rag/
│   │   │   ├── vector_databases_rag.md
│   │   │   └── exercises/
│   │   │       └── rag_pipeline.py               # Chunk → embed → retrieve pipeline
│   │   └── 05_agentic_architecture/
│   │       └── agentic_architecture.md
│   │
│   └── 06_observability_operations/
│       ├── observability_operations.md
│       ├── 01_monitoring_metrics/
│       │   └── monitoring_metrics.md
│       ├── 02_distributed_tracing/
│       │   └── distributed_tracing.md
│       ├── 03_operational_patterns/
│       │   └── operational_patterns.md
│       └── 04_production_debugging/
│           ├── production_debugging.md
│           └── exercises/
│               └── debugging_scenarios.md        # Structured debugging walkthroughs
│
├── part_3_building_blocks/                       # Restructured from existing
│   ├── overview.md
│   └── 07_building_blocks/
│       ├── building_blocks.md                    # Overview + when to use what
│       ├── 01_load_balancing.md
│       ├── 02_caching.md
│       ├── 03_message_queues.md
│       ├── 04_databases_at_scale.md
│       ├── 05_api_design.md
│       ├── 06_cdns_edge.md
│       ├── 07_search_systems.md
│       ├── 08_rate_limiting.md
│       ├── 09_blob_storage.md
│       └── 10_service_mesh.md
│
├── part_4_design_practice/                       # The core training ground
│   ├── overview.md
│   ├── 08_high_level_design/
│   │   ├── high_level_design.md                  # How to approach design exercises
│   │   ├── 01_figma_multiplayer.md
│   │   ├── 02_notion_realtime_editor.md
│   │   ├── 03_collaborative_code_editor.md
│   │   ├── 04_twitter_timeline.md
│   │   ├── 05_notification_system.md
│   │   ├── 06_social_graph_service.md
│   │   ├── 07_llm_inference_platform.md
│   │   ├── 08_rag_enterprise_search.md
│   │   ├── 09_realtime_voice_ai.md
│   │   ├── 10_distributed_task_queue.md
│   │   ├── 11_feature_flag_system.md
│   │   ├── 12_cdn_design.md
│   │   ├── 13_realtime_analytics.md
│   │   ├── 14_log_aggregation.md
│   │   ├── 15_ab_testing_platform.md
│   │   ├── 16_video_transcoding.md
│   │   ├── 17_payment_processing.md
│   │   └── 18_ride_matching.md
│   │
│   ├── 09_deep_dive_exercises/
│   │   ├── deep_dive_exercises.md
│   │   ├── 01_what_happens_when/                 # "Walk me through..." questions
│   │   │   ├── url_to_page.md
│   │   │   ├── postgres_insert.md
│   │   │   ├── kafka_produce.md
│   │   │   └── k8s_deployment.md
│   │   ├── 02_why_did_they_choose/               # Architecture decision analysis
│   │   │   ├── cassandra_vs_postgres.md
│   │   │   ├── redis_single_thread.md
│   │   │   ├── bigtable_design.md
│   │   │   ├── kafka_append_log.md
│   │   │   └── discord_db_migrations.md
│   │   ├── 03_your_system_is_broken/             # Debugging scenarios
│   │   │   ├── latency_spike.md
│   │   │   ├── slow_query.md
│   │   │   ├── partial_failure.md
│   │   │   ├── kafka_consumer_lag.md
│   │   │   └── memory_leak.md
│   │   └── 04_cross_domain_synthesis/            # Connecting concepts across modules
│   │       ├── virtual_memory_everywhere.md
│   │       ├── consistency_tradeoffs.md
│   │       └── backpressure_patterns.md
│   │
│   └── 10_low_level_design/
│       ├── low_level_design.md
│       ├── 01_connection_pool.md
│       ├── 02_circuit_breaker.md
│       ├── 03_distributed_rate_limiter.md
│       ├── 04_job_scheduler.md
│       ├── 05_pub_sub_system.md
│       ├── 06_distributed_lock.md
│       ├── 07_url_shortener.md
│       ├── 08_write_through_cache.md
│       ├── 09_event_sourcing.md
│       └── 10_webhook_delivery.md
│
├── part_5_estimation/
│   ├── overview.md
│   └── 11_estimation/
│       ├── estimation.md                         # Reference numbers, methodology
│       ├── reference_numbers.md                  # Latency, throughput, cost, GPU specs
│       └── exercises/
│           └── estimation_drills.md              # 15 back-of-envelope calculations
│
└── resources/
    └── learning_resources.md                     # Reading list, papers, courses
```

---

## Theory Module Content Template (Part 1)

Every theory module content file follows this enhanced structure:

```markdown
# [Topic Name]

## What Is It?
Clear explanation. Not a textbook definition — explain what problem this solves
and why an engineer should care.

## How It Works

### [Subtopic]
Explanation with diagrams (Mermaid + ASCII art).
Cover the mechanism, not just the interface.

### [Subtopic]
...

## Production Reality

This is the CRITICAL new section. Bridge textbook concepts to how they actually
manifest in real production systems. Examples:

- "In practice, most Go services use goroutines with channels (CSP model) rather
  than raw mutexes. But when you hit a race condition in production at 3 AM,
  understanding what's happening underneath those abstractions is what lets you
  diagnose it."
- "PostgreSQL uses process-per-connection. Nginx uses single-threaded event loop.
  MySQL uses thread-per-connection. Here's why each made that choice..."

Cover real systems by name. Be specific, not generic.

## Complexity / Performance Summary

Table of key metrics, costs, or trade-offs with numbers where possible.

## Connections to Other Modules

Explicit links showing how this topic connects to other parts of the curriculum:
- Forward references: "This concept reappears in [Module X] when we discuss..."
- Backward references: "This builds on [Module Y] where we covered..."
- systems-forge references: "The data structure underlying this is covered in
  systems-forge Module [N]"

## Deep-Dive Questions

5-8 open-ended questions that test synthesis, not recall. These are the kind of
questions a staff-level interviewer asks to probe depth:

1. "[Question that requires connecting this topic to another domain]"
2. "[Question about a real system's design decision]"
3. "[Question about what breaks at scale]"
...

Each question should have a brief "What a strong answer touches on" note
(3-4 bullet points, not a full answer).

## Textbook References

Specific chapter/section references in OSTEP, DDIA, Database Internals, TCP/IP
Illustrated, or relevant papers. Cross-reference multiple sources when they cover
the same topic from different angles.

## Exercises

Brief description of each exercise in the exercises/ directory and what system
design concept it connects to.
```

---

## Part 1: Theory Foundations — Detailed Module Specs

### Module 01: Operating Systems (Major Rewrite)

#### 01_processes/ README enhancements:

**Production Reality section must cover:**
- PostgreSQL process-per-connection vs Nginx event loop vs MySQL thread-per-connection — trade-offs and implications for connection pooling
- Container runtime isolation: how Docker uses namespaces + cgroups (not VMs) and what OS concepts are directly involved
- Kubernetes pod scheduling as a real-world MLFQ variant — priorities, preemption, resource requests/limits
- Process supervision: why systemd exists, how it restarts crashed services, health checks
- JVM as a "process within a process" — how the JVM's threads map to OS threads, GC stop-the-world pauses

**Deep-dive questions:**
1. "PostgreSQL uses a process-per-connection model. Nginx uses a single-threaded event loop with worker processes. Why did each system make this choice? How does this affect connection pooling design in a microservices architecture?"
2. "The Linux CFS scheduler uses a red-black tree keyed by virtual runtime. Why not a simple priority queue? What property of the red-black tree makes it right for CFS? (Connect to systems-forge Module 06)"
3. "When a containerized service is OOM-killed by the kernel, what happened at the process/memory management level? How do cgroup memory limits interact with the kernel's OOM killer?"
4. "In a Kubernetes cluster, the scheduler decides which node runs a pod. Compare this to OS CPU scheduling. What are the analogous concepts? Where does the analogy break down?"
5. "Explain the performance difference between fork() on a system with 4GB of RSS (resident set size) vs a system using copy-on-write. How does Redis exploit this for RDB snapshots, and what's the memory risk?"

**Exercise replacements:**
- `process_supervisor.py` — Build a simple process supervisor (like a minimal systemd). It spawns child processes from a config, monitors them with health checks, restarts crashed processes with exponential backoff, and handles graceful shutdown (SIGTERM propagation). **System design connection**: "This is exactly what Kubernetes kubelet does for pods. Your supervisor is a single-node kubelet."
- `scheduler_sim.py` — Build a scheduler that implements FIFO, SJF, Round Robin, and MLFQ. But the exercise goes further: after implementing, analyze how Kubernetes pod scheduling differs from CPU scheduling (hint: pods don't preempt easily, affinity rules add constraints, resource requests create a bin-packing problem).

#### 02_memory/ README enhancements:

**Production Reality section must cover:**
- Database buffer pools: PostgreSQL's `shared_buffers` is literally an application-level page cache on top of the OS page cache, using the same LRU/clock algorithms
- Huge pages: why databases (PostgreSQL, MySQL) and JVM use huge pages (2MB or 1GB) — TLB pressure at scale
- Memory-mapped files: how databases (MongoDB WiredTiger, LMDB) and search engines (Lucene) use mmap for I/O
- Redis and fork(): how copy-on-write interacts with Redis memory during background persistence, why it can temporarily double memory
- vLLM's PagedAttention: the direct analogy between OS virtual memory paging and KV-cache management in LLM inference (connect to Module 05_03)
- JVM garbage collection: how GC pauses interact with OS memory management, why GC pressure causes page faults

**Deep-dive questions:**
1. "Redis is single-threaded but uses fork() for RDB snapshots. Explain exactly what happens to memory during and after the fork. Why can a 10GB Redis instance temporarily require 20GB of physical memory? How does copy-on-write mitigate this, and when does it fail to help?"
2. "PostgreSQL has both `shared_buffers` (its own page cache) and the OS page cache. Why does PostgreSQL maintain its own cache instead of relying entirely on the OS? When do these two caches conflict? (Hint: double-buffering problem)"
3. "vLLM's PagedAttention applies virtual memory concepts to LLM KV-cache. What are the 'pages'? What is the 'page table'? What is the equivalent of a TLB miss? Why does this matter for inference throughput?"
4. "Why do databases use huge pages? Calculate the TLB coverage for a 128GB database with 4KB pages vs 2MB pages. How many TLB entries would you need in each case?"
5. "Explain how a memory-mapped file (mmap) works at the OS level. Why does Lucene use mmap for its index files? What are the risks — when does mmap perform worse than explicit read() calls?"

**Exercise replacements:**
- `page_table_walker.py` — Build a two-level page table with TLB cache. Simulate different access patterns (sequential, random, strided) and measure TLB hit rates. Then answer: "Why do database sequential scans have different TLB behavior than random index lookups? How does prefetching interact with the TLB?"
- `memory_allocator.c` — Build a slab allocator (pre-allocated pools of fixed-size objects). Then answer: "How would you design the memory allocator for a database buffer pool that needs to pin pages in memory (preventing eviction)? What's different from a general-purpose allocator?"

#### 03_concurrency/ README enhancements:

**Production Reality section must cover:**
- Go's goroutines and channels (CSP model) vs Java's threads + synchronized vs Rust's ownership-based safety
- Lock-free data structures: CAS operations, compare-and-swap, why lock-free queues matter for high-performance systems (LMAX Disruptor)
- Read-write locks in databases: shared locks for readers, exclusive for writers — how this maps to database MVCC
- Connection pool thread safety: why database connection pools need careful synchronization
- Event loop model: Node.js, Nginx, Redis — when single-threaded event loops beat multi-threading
- The thundering herd problem: what happens when a lock is released and 1000 threads wake up

**Deep-dive questions:**
1. "Go uses goroutines (M:N threading — many goroutines mapped to fewer OS threads). Java uses 1:1 threading (one Java thread = one OS thread). Rust uses 1:1 by default but supports async/await for M:N. What are the trade-offs? When would you choose each model for a high-concurrency service?"
2. "Explain the thundering herd problem. Give three real-world scenarios where it occurs (cache stampede, lock release, accept() on a shared socket). For each, explain the mitigation strategy."
3. "Redis is single-threaded but handles 100K+ operations per second. Explain how this is possible. What are the limitations? When did the Redis team add multi-threading (io-threads) and for what specifically?"
4. "MVCC (Multi-Version Concurrency Control) lets readers and writers proceed without blocking each other. Explain how this relates to the readers-writers problem from this module. What's the trade-off PostgreSQL makes by keeping old row versions?"

**Exercise replacements:**
- `bounded_buffer.py` — Build a bounded buffer (producer-consumer) with explicit backpressure — when the buffer is full, producers block. Add monitoring: track queue depth over time, producer wait time, consumer idle time. **System design connection**: "Kafka partitions are essentially distributed bounded buffers. Your backpressure mechanism here is analogous to Kafka's `max.block.ms` on producers."
- `lock_implementations.py` — Implement a spin lock (with test-and-set), a blocking mutex (using threading primitives), and a read-write lock. Benchmark them under different contention levels. **System design connection**: "Database row-level locks use similar primitives. Understanding lock overhead helps you reason about database throughput under contention."

#### 04_persistence/ README enhancements:

**Production Reality section must cover:**
- File system journaling (ext4): write to journal first, then update data — same concept as database WAL
- Direct I/O vs buffered I/O: why databases (PostgreSQL, MySQL) often bypass the OS page cache with O_DIRECT
- fsync and durability guarantees: the difference between write() and fsync(), why databases call fsync(), what happens when they don't (data loss)
- SSD vs HDD access patterns: why LSM trees and B-trees have different performance characteristics on SSDs vs HDDs
- Write amplification: how many actual bytes hit the storage device for each logical byte you write (critical for SSD lifetime and performance)

**Deep-dive questions:**
1. "Explain the difference between a write() system call returning and the data being durable on disk. What layers of caching exist between your application and the physical storage? (Application buffer → OS page cache → disk controller cache → actual media)"
2. "PostgreSQL calls fsync() after writing to the WAL. What exactly does fsync() guarantee? What does it NOT guarantee? Why was there a major PostgreSQL bug discovered in 2018 related to fsync() error handling?"
3. "ext4's journaling mode can be 'data=journal', 'data=ordered', or 'data=writeback'. What does each mode guarantee? Why do most databases use their own WAL rather than relying on filesystem journaling?"

**Exercise:**
- `journaling_sim.py` — Build a simulated WAL with crash recovery. Write operations go to WAL first (append-only), then to the "data file." Simulate crashes at different points and recover by replaying the WAL. Count how many operations survive the crash. **System design connection**: "This is exactly how PostgreSQL, MySQL, and SQLite achieve crash safety. The same principle powers Kafka's durability."

---

### Module 02: Networking (Major Rewrite — currently thin)

#### 01_fundamentals/ README enhancements:

**Production Reality section must cover:**
- How cloud networking works: VPCs, security groups, load balancers — what's happening at the network layer
- DNS in production: DNS-based load balancing, TTLs, DNS failover, why DNS caching causes headaches during deployments
- IPv4 exhaustion and NAT: why every cloud instance has a private IP + NAT gateway, how this affects peer-to-peer communication
- BGP and internet routing: why understanding BGP matters (cloud outages often involve BGP misconfigurations)
- Container networking: how Docker/Kubernetes networking works (veth pairs, bridges, overlay networks)

**Deep-dive questions:**
1. "Your service has pods in us-east-1 and eu-west-1. A user in London makes a request. Trace the network path: DNS resolution (where? which resolver?), routing (through what infrastructure?), load balancing (what layer?), to your pod. What adds latency at each hop?"
2. "Explain how Kubernetes pod-to-pod networking works. What is a CNI plugin? How does a packet get from Pod A to Pod B when they're on different nodes?"
3. "Your service experiences intermittent connection resets from one specific downstream service. What network-level debugging would you do? What tools would you use?"

**Exercise:**
- `packet_parser.py` — Parse raw Ethernet frames, extract IP headers, TCP headers, and HTTP payload. Given a pcap-like byte sequence, reconstruct the application data. **System design connection**: "Understanding packet structure helps you reason about MTU sizes, packet fragmentation, and why jumbo frames matter for inter-datacenter replication."

#### 02_transport/ README enhancements:

**Production Reality section must cover:**
- TCP connection pooling in HTTP/1.1 vs HTTP/2 multiplexing vs HTTP/3 QUIC — why these evolved
- TCP head-of-line blocking: why HTTP/2 still suffers from this (it's TCP-level, not HTTP-level) and why QUIC exists
- TCP tuning in production: window sizes, keepalive settings, TIME_WAIT states piling up on high-traffic servers
- gRPC internals: how gRPC uses HTTP/2 streams, bidirectional streaming, deadlines, and why it's preferred for inter-service communication
- WebSockets: how they upgrade from HTTP, how they're load-balanced (sticky sessions / connection affinity), and why they're essential for real-time features (Figma, Notion, Slack)

**Deep-dive questions:**
1. "Explain the difference between HTTP/1.1 keep-alive, HTTP/2 multiplexing, and HTTP/3 QUIC streams. Why wasn't HTTP/2 sufficient — what problem does QUIC solve that HTTP/2 can't?"
2. "Your WebSocket-based real-time service needs to handle 1M concurrent connections. What are the bottlenecks at the network layer? (File descriptors, memory per connection, epoll scalability, load balancer connection limits)"
3. "TCP's congestion control (slow start, AIMD) was designed for dial-up-era networks. How do modern variants (BBR, CUBIC) differ? Why did Google develop BBR and where is it used?"

**Exercise:**
- `reliable_transport.py` — Build a reliable transport protocol on top of UDP. Implement: sequence numbers, acknowledgments, retransmission with timeout, and a simple sliding window. Measure throughput vs window size. **System design connection**: "This is what QUIC does on top of UDP. Understanding reliable transport helps you reason about message delivery guarantees in distributed systems."

#### 03_application/ README enhancements:

**Production Reality section must cover:**
- HTTP in production: reverse proxies (Nginx, HAProxy), connection pooling, request routing, health checks
- TLS performance: the TLS handshake cost, session resumption, TLS 1.3 improvements, certificate management at scale
- API design patterns: REST vs gRPC vs GraphQL — when each is appropriate, how they interact with load balancing and caching
- DNS at scale: DNS-based service discovery (Consul DNS, Kubernetes CoreDNS), DNS caching layers, TTL trade-offs
- CDN mechanics: how edge caching works, cache keys, cache invalidation, origin shielding

**Exercise:**
- `http_server.py` — Build a simple HTTP/1.1 server from TCP sockets. Handle: connection parsing, request routing, concurrent connections (using threading or event loop), keep-alive. **System design connection**: "This is what Nginx does, orders of magnitude faster. Understanding the HTTP protocol from the ground up helps you debug production HTTP issues."

---

### Module 03: Databases (Major Rewrite)

#### 01_storage_engines/ README enhancements:

**Production Reality section must cover:**
- PostgreSQL's storage: heap files with MVCC row versioning, TOAST for large values, the visibility map
- InnoDB clustered index: the table IS the B+ tree, ordered by primary key. Implications for primary key choice.
- RocksDB (LSM) as the universal storage engine: used in CockroachDB, TiDB, Flink, YugabyteDB
- Column stores (ClickHouse, DuckDB, Parquet): why analytics queries are 10-100x faster on column stores
- Row vs column: when to use which, how hybrid approaches (PostgreSQL with columnar extensions) work

**Deep-dive questions:**
1. "PostgreSQL uses heap storage with a separate B+ tree index. InnoDB uses a clustered index (the table data IS the B+ tree). What are the implications for: primary key choice, secondary index lookups (why InnoDB secondary indexes are more expensive), range scans, and insert performance?"
2. "ClickHouse can scan 1 billion rows per second on a single server for analytical queries. Explain why columnar storage enables this. What would happen if you tried to run the same query on a row-store?"
3. "Why did Meta build RocksDB (LSM-based) rather than using a B-tree engine for their workloads? What characteristics of social media data make LSM trees a better fit?"

**Exercise:**
- `page_layout.py` — Simulate row-oriented vs column-oriented page storage. Insert 100K records, then run: (a) SELECT * WHERE id = X (point lookup), (b) SELECT AVG(price) WHERE category = Y (analytical scan). Measure "pages read" for each and explain the difference.

#### 02_indexing/ README enhancements:

**Production Reality section must cover:**
- PostgreSQL index types: B-tree (default), Hash, GIN (full-text), GiST (spatial), BRIN (block range)
- Covering indexes and index-only scans: including extra columns in an index to avoid table lookups
- Index bloat: why PostgreSQL indexes grow over time with updates (dead tuples in the index), REINDEX
- Partial indexes: indexing only a subset of rows (WHERE active = true) — saves space and write overhead
- Composite indexes: column order matters — the leftmost prefix rule

**Deep-dive questions:**
1. "You have a PostgreSQL table with 100M rows. Queries filter by (user_id, created_at). Should you create an index on (user_id, created_at) or (created_at, user_id)? Why? What if you also need ORDER BY created_at DESC?"
2. "PostgreSQL's default fill factor for B-tree indexes is 90%, not 100%. Why? What happens during a page split? How does this interact with concurrent writes?"
3. "When should you use an LSM-tree index vs a B-tree index? Give specific examples of systems that made each choice and explain the workload characteristics that drove the decision."

**Exercise:**
- `btree_with_disk.py` — Build a B+ tree where each node is a "page" on "disk." Count page reads/writes for inserts, lookups, and range scans. Then: given a workload that's 80% writes and 20% reads, compare your B+ tree's I/O count with a simulated LSM tree (memtable + sorted runs). Which is better and why?

#### 03_transactions/ README enhancements:

**Production Reality section must cover:**
- Isolation levels in PostgreSQL vs MySQL: "Read Committed" means different things in each
- MVCC implementation: how PostgreSQL keeps old row versions (in the heap) vs how MySQL/InnoDB keeps them (in undo logs)
- The serializable vs snapshot isolation debate: why most applications use Read Committed or Repeatable Read
- Distributed transactions: two-phase commit, why it's avoided, Saga pattern as an alternative
- Optimistic vs pessimistic concurrency: when each is appropriate

**Deep-dive questions:**
1. "Explain the difference between PostgreSQL's 'Repeatable Read' and true 'Serializable' isolation. Give a concrete example of an anomaly that Repeatable Read allows but Serializable prevents (write skew)."
2. "Two-phase commit (2PC) is the 'textbook' way to do distributed transactions. Why do most modern distributed systems (microservices) avoid it? What do they use instead?"
3. "MVCC allows readers and writers to proceed without blocking each other. What's the cost? (Hint: old versions, vacuum, bloat). How does PostgreSQL's VACUUM work and why is it a source of operational pain?"

**Exercise:**
- `mvcc_sim.py` — Build a simplified MVCC system. Each row has a version chain (list of versions with transaction IDs). Implement snapshot isolation: a transaction sees only versions committed before its start time. Demonstrate a write skew anomaly that snapshot isolation allows. **System design connection**: "This is how PostgreSQL and CockroachDB provide concurrent access."

#### 04_recovery/ remains similar but adds WAL → Kafka connection and ARIES mention.

**Exercise:**
- `wal_recovery.py` — Build a key-value store with WAL. Every write goes to WAL (append-only file) before modifying the in-memory store. Simulate crash at random points, recover by replaying WAL. Measure: how many operations survived? What's the performance cost of fsync-per-write vs fsync-per-batch?

---

### Module 04: Distributed Systems (Major Rewrite)

All subtopics get enhanced Production Reality and deep-dive questions. Key additions:

**02_replication/ — new exercise:**
- `replication_sim.py` — Simulate leader-follower replication with configurable lag. Write to leader, read from follower. Measure: at what lag do you start reading stale data? Implement read-your-writes consistency. **System design connection**: "This is why services like Notion and Figma need to route reads to the leader for the user who just wrote."

**04_consensus/ — new exercise:**
- `raft_sim.py` — Implement simplified Raft leader election. Multiple "nodes" communicate via message passing. Simulate leader crash and observe re-election. Simulate network partition and observe split-brain prevention. **System design connection**: "etcd uses Raft. Kubernetes depends on etcd. Understanding Raft helps you reason about control plane availability."

**05_batch_processing/ and 06_stream_processing/ — enhance:**
Add production reality on modern data engineering: Spark vs Flink, exactly-once in Kafka, CDC with Debezium, data lake architecture (Delta Lake, Iceberg).

**Exercise for stream processing:**
- `stream_processor.py` — Build a windowed stream processor. Process an event stream with tumbling and sliding windows. Handle late-arriving events with watermarks. Calculate windowed aggregates (count, sum, avg per window). **System design connection**: "This is the core of Flink and Kafka Streams. Windowing is how real-time analytics dashboards work."

---

## Part 2: Modern Systems — Detailed Module Specs

### Module 05: AI/ML Systems Engineering

#### 05_01: GPU Fundamentals (README only, no exercises)

**README must cover:**
- GPU architecture at a conceptual level: streaming multiprocessors (SMs), warps (groups of 32 threads), SIMT execution
- Memory hierarchy: registers (fastest, tiny) → shared memory (fast, small, per-SM) → L1/L2 cache → global memory (large, slower, HBM)
- Why GPUs are good for ML: matrix multiplication is massively parallel and regular — perfect for thousands of simple cores
- Memory bandwidth vs compute: modern LLM inference is memory-bandwidth-bound, not compute-bound. Explain why with a roofline model concept.
- Key GPU specs to know (for capacity planning): A100 (80GB HBM2e, 2TB/s bandwidth, 312 TFLOPS FP16), H100 (80GB HBM3, 3.35TB/s, 990 TFLOPS FP16), H200 (141GB HBM3e)
- NOT teaching CUDA programming — teaching enough to reason about GPU utilization, cost, and throughput in design discussions

**Deep-dive questions:**
1. "LLM inference is memory-bandwidth-bound during the autoregressive decode phase. Explain why. (Hint: each token generation reads the entire KV-cache but does relatively little compute per byte read.)"
2. "An H100 has 80GB of HBM. A 70B parameter model in FP16 requires ~140GB. How do you serve it? (Tensor parallelism across 2+ GPUs.) What's the communication overhead?"
3. "Why does quantization (FP16 → INT8 → INT4) improve inference throughput? Is it because of reduced compute or reduced memory bandwidth? (Answer: primarily bandwidth for inference.)"

#### 05_02: Training Infrastructure (README only, no exercises)

**README must cover:**
- Data parallelism: each GPU has a full model copy, processes different data, gradients are synchronized (AllReduce)
- Tensor parallelism: split individual layers across GPUs (used for very large layers)
- Pipeline parallelism: split model layers across GPUs sequentially (GPipe, PipeDream)
- ZeRO optimization (DeepSpeed): ZeRO-1 (partition optimizer states), ZeRO-2 (+ partition gradients), ZeRO-3 (+ partition parameters) — progressive memory savings
- FSDP (PyTorch Fully Sharded Data Parallel): PyTorch's native ZeRO-3 equivalent
- Communication patterns: AllReduce (data parallelism), AllGather (FSDP forward pass), ReduceScatter (FSDP backward pass)
- Checkpointing: full checkpoints vs activation checkpointing (trade compute for memory)
- Training data pipelines: large-scale shuffling, tokenization, data loading bottlenecks

**Deep-dive questions:**
1. "You need to train a 70B parameter model. Each parameter is 4 bytes (FP32) in the optimizer state (Adam stores 3 copies: parameters, momentum, variance = 12 bytes per parameter). Calculate total memory. How does ZeRO-3 across 64 GPUs change this?"
2. "Tensor parallelism splits individual matrix multiplications across GPUs. Pipeline parallelism splits layers across GPUs. When would you use each? What happens to GPU utilization with pipeline parallelism (pipeline bubbles)?"

#### 05_03: Inference Serving (README + exercises — deep coverage)

**README must cover:**
- The inference pipeline: tokenize → prefill (process entire prompt, generate KV-cache) → decode (generate tokens one at a time autoregressively) → detokenize
- Why autoregressive decoding is memory-bandwidth-bound: each token reads the entire KV-cache from GPU memory, but the matrix multiply is small (one token × model weights)
- KV-cache mechanics: for each layer, store key and value tensors for all previous tokens. Memory = 2 × num_layers × num_heads × head_dim × seq_len × batch_size × bytes_per_element
- PagedAttention (vLLM): allocate KV-cache in fixed-size "pages" instead of contiguous memory. Map logical pages to physical blocks via a "page table." Enables: non-contiguous KV-cache (reduces memory waste from fragmentation), memory sharing (beam search, parallel sampling), dynamic memory allocation
- Batching strategies: static batching (wait for batch, process together — high latency), dynamic batching (fill batch as requests arrive — medium latency), continuous batching (start new requests as soon as a slot opens — lowest latency)
- Speculative decoding: use a small "draft" model to generate K candidate tokens, verify all K in one forward pass of the large model. Accepts correct tokens (often most of them), rejects wrong ones.
- Quantization trade-offs: FP16 (baseline), INT8 (2x memory savings, ~1% quality loss), INT4 (4x savings, more quality loss). GPTQ, AWQ, GGML formats.
- Model serving frameworks: vLLM (PagedAttention, continuous batching), TensorRT-LLM (NVIDIA optimized), TGI (Hugging Face), SGLang (structured generation)
- Multi-model serving: routing requests to different models, A/B testing between model versions, model cascading (try small model first, escalate to large if needed)
- Cost modeling: tokens/second per GPU type, cost per million tokens, break-even analysis for self-hosting vs API

**Exercises:**
- `kv_cache_calculator.py` — Calculate KV-cache memory for various model configurations. Inputs: num_layers, num_heads, head_dim, precision (FP16/INT8), batch_size, sequence_length. Calculate: memory per request, max batch size on A100 80GB (accounting for model weights + KV-cache), and how PagedAttention's non-contiguous allocation improves utilization vs contiguous allocation (wasted memory from max_seq_len pre-allocation).
- `batching_simulator.py` — Simulate static vs dynamic vs continuous batching. Generate a stream of requests with varying arrival times and sequence lengths. Measure: average latency, p99 latency, throughput (tokens/sec), GPU utilization. Demonstrate why continuous batching is superior for mixed-length requests.

#### 05_04: Vector Databases & RAG (README + exercise)

**README must cover:**
- Embedding models: what they produce (dense vectors in 768-3072 dimensions), popular models (OpenAI ada-002, Cohere embed, open-source models), dimensionality vs quality trade-off
- Vector search algorithms: brute force (exact, O(n)), IVF (inverted file index — cluster, then search within clusters), HNSW (graph-based ANN — connect to systems-forge Module 34)
- Chunking strategies: fixed-size (simple but breaks context), recursive character splitting (better boundaries), semantic chunking (use embeddings to find natural boundaries), document-structure-aware (headers, paragraphs, tables)
- Hybrid search: combine dense vector search with sparse keyword search (BM25). Reciprocal rank fusion to merge ranked lists.
- RAG pipeline architecture: ingest → chunk → embed → index → (at query time) embed query → retrieve → rerank → augment prompt → generate
- Production RAG challenges: stale embeddings (source documents change), context window management (how much retrieved context to include), citation and grounding (attributing answers to sources), access control (user A shouldn't see user B's documents), evaluation (how to measure retrieval quality)
- Vector DB landscape: Pinecone (managed, simple), Weaviate (open source, rich features), Qdrant (Rust, fast), pgvector (PostgreSQL extension, simplest to operate), Milvus (scalable), Chroma (lightweight)

**Exercise:**
- `rag_pipeline.py` — Build a simplified RAG pipeline. Given a corpus of ~30 text documents, implement: chunking (fixed-size with overlap), embedding (simulate with random vectors or use a hash-based pseudo-embedding), indexing (brute-force or simple IVF), retrieval (top-K by cosine similarity), and prompt augmentation. Evaluate retrieval quality: given known question-answer pairs, measure whether the correct source document chunk is in the top-K results.

#### 05_05: Agentic & MCP Architecture (README only, no exercises)

**README must cover:**
- Tool use / function calling: how LLMs select and invoke tools, structured output for tool arguments
- Context engineering: what goes into the system prompt, conversation history management, context window budgeting
- MCP (Model Context Protocol): architecture (host → client → server), tools (functions the model can call), resources (data the model can read), prompts (reusable prompt templates)
- Agent memory: short-term (conversation buffer), long-term (retrieval from knowledge base), working memory (scratchpad for multi-step reasoning)
- Orchestration patterns: ReAct (reason-act-observe loop), plan-and-execute (generate plan, execute steps), tree-of-thought (explore multiple reasoning paths)
- Multi-agent systems: delegation patterns, handoff between specialized agents, supervisor agent
- Evaluation and observability: LLM-as-judge for quality, trace logging for debugging agent behavior, cost tracking per agent step

**Deep-dive questions:**
1. "You're building an AI agent that can search the web, read documents, and write code. It needs to answer complex research questions. Design the orchestration: how does the agent decide which tool to use? How does it handle tool failures? How does it know when it has enough information to answer?"
2. "Context window management is a critical challenge. You have a 128K context window but the user's conversation history, system prompt, retrieved documents, and tool results total 200K tokens. What's your strategy? (Summarization, sliding window, importance-based pruning, hierarchical memory)"

---

### Module 06: Observability & Operations

#### 06_01: Monitoring & Metrics (README only)

**README must cover:**
- The three pillars: metrics (numeric measurements over time), logs (discrete events), traces (request flow across services)
- RED method for services: Rate (requests/sec), Errors (error rate), Duration (latency distribution)
- USE method for resources: Utilization (% busy), Saturation (queue depth), Errors
- Time-series databases: why they exist (write-heavy, time-based queries, downsampling), how they work (LSM trees optimized for time-indexed data)
- Percentiles: why p50, p95, p99 matter more than averages. How percentiles are calculated (histograms, t-digest). Why you can't average percentiles across services.
- Alerting philosophy: alert on symptoms (users are affected), not causes (CPU is high). SLO-based alerting (burn rate alerts). Alert fatigue.
- Grafana/Prometheus architecture: Prometheus pull model, PromQL, Grafana dashboards

#### 06_02: Distributed Tracing (README only)

**README must cover:**
- Trace propagation: trace ID (identifies the full request) + span ID (identifies one operation) + parent span ID (identifies the caller). Propagated via HTTP headers or gRPC metadata.
- Span anatomy: operation name, start/end time, tags (key-value metadata), logs (events within the span), status (OK/ERROR)
- Sampling strategies: head-based (decide at trace start — misses interesting traces), tail-based (decide after trace completes — captures errors/slow traces but requires buffering), error-based (always capture errors)
- OpenTelemetry: the emerging standard for instrumentation. Auto-instrumentation vs manual spans.
- How to read a trace waterfall: identifying bottlenecks, parallelism, sequential dependencies

#### 06_03: Operational Patterns (README only)

**README must cover:**
- Deployment strategies: rolling (gradual replacement), blue-green (instant switchover), canary (small % first, then expand), cell-based (deploy to one "cell" at a time)
- Feature flags: runtime configuration to enable/disable features without deployment. Targeting rules (by user, percentage, environment). Flag lifecycle management.
- Circuit breaker pattern: states (closed → open → half-open), failure detection (error rate threshold, consecutive failures), recovery (timed retry), implementation considerations (per-service, per-endpoint)
- Load shedding: when system is overloaded, reject some requests gracefully rather than failing for everyone. Priority-based shedding, client-side backoff, 503 with Retry-After.
- Graceful degradation: serve partial results, serve cached data, disable non-essential features
- Incident response: detection (alerts, customer reports) → triage (severity, impact) → mitigation (rollback, feature flag, scaling) → resolution (root cause fix) → postmortem (what happened, how to prevent)

#### 06_04: Production Debugging (README + exercise)

**README must cover:**
- Systematic debugging framework: define the problem → gather data → form hypothesis → test → iterate
- Latency debugging: is it CPU-bound, I/O-bound, network-bound, or lock-contention-bound? Tools: flame graphs, trace analysis, connection pool metrics
- Memory debugging: heap dumps, allocation profiling, RSS vs VSS, memory leak patterns (growing maps, unclosed resources, circular references)
- Database debugging: EXPLAIN ANALYZE, slow query logs, connection pool exhaustion, lock contention (pg_locks), missing indexes
- Distributed debugging: partial failures (one replica down), cascading failures (one slow service blocks all callers), split brain (network partition causes conflicting leaders)

**Exercise:**
- `debugging_scenarios.md` — 5 structured debugging scenarios. Each one gives you: the symptom, the monitoring data (metrics, logs, traces — described in text), and asks you to walk through your debugging approach and identify the root cause. Scenarios: (1) p99 latency spike, (2) slow database query after schema change, (3) intermittent 503s from one downstream service, (4) growing Kafka consumer lag, (5) memory leak over weeks.

---

## Part 3: Building Blocks — Detailed Specs

### Module 07: Building Blocks

Each building block is a standalone markdown file following this template:

```markdown
# [Building Block Name]

## What It Is
One paragraph. What problem does it solve?

## When to Use It
Specific scenarios where this building block is the right choice.

## How It Works
Architecture, key components, data flow. With diagrams.

## Implementation Patterns
Common ways to implement or configure this building block.

## Scale Characteristics
- What happens at 10 RPS? 1K RPS? 100K RPS? 1M RPS?
- What breaks first?
- How do you scale past the breaking point?

## Trade-offs and Anti-patterns
What can go wrong. Common mistakes.

## Real-World Examples
Specific companies/systems that use this building block and how.

## Appears In Design Exercises
Forward references to Module 08 exercises that use this building block.
```

**Building block files:**

1. `01_load_balancing.md` — L4 vs L7, algorithms (round-robin, least-connections, consistent hashing), health checks, session affinity, DNS-based vs hardware vs software LB
2. `02_caching.md` — cache-aside, read-through, write-through, write-behind. Eviction policies. Cache invalidation (the hard problem). Cache stampede. Multi-layer caching (browser → CDN → app cache → DB cache). Redis vs Memcached.
3. `03_message_queues.md` — Kafka vs RabbitMQ vs SQS. At-most-once, at-least-once, exactly-once. Consumer groups. Ordering guarantees. Dead letter queues. Backpressure.
4. `04_databases_at_scale.md` — Sharding strategies (hash, range), read replicas, connection pooling (PgBouncer, ProxySQL), choosing SQL vs NoSQL, NewSQL (CockroachDB, TiDB, Spanner).
5. `05_api_design.md` — REST vs gRPC vs GraphQL vs WebSocket vs SSE. When to use each. Pagination strategies. Idempotency. Rate limiting. API versioning.
6. `06_cdns_edge.md` — Edge caching, cache keys, purging/invalidation, origin shielding, TLS termination, DDoS protection, edge compute (Cloudflare Workers, Vercel Edge).
7. `07_search_systems.md` — Elasticsearch architecture, inverted indexes at scale, relevance scoring, faceted search, typeahead. When to use search vs database queries.
8. `08_rate_limiting.md` — Token bucket, leaky bucket, fixed window, sliding window. Distributed rate limiting (Redis-based). Rate limit headers. Load shedding vs rate limiting.
9. `09_blob_storage.md` — S3 architecture (objects, buckets, eventual consistency), when to use object storage vs file systems vs databases. Pre-signed URLs. Lifecycle policies.
10. `10_service_mesh.md` — Service discovery (DNS, consul, K8s services), sidecar proxy (Envoy, Istio), mTLS, circuit breaking at the mesh level, observability.

---

## Part 4: Design Practice — Detailed Exercise Specs

### Module 08: High-Level Design Exercises

#### high_level_design.md — How to Approach Design Exercises

Cover the structured approach:
1. Clarify requirements (5 min) — ask questions, distinguish functional vs non-functional
2. Estimate scale (5 min) — back-of-envelope calculations
3. High-level design (10 min) — major components, data flow
4. Deep dive (20 min) — critical components, bottlenecks, trade-offs
5. Wrap up (5 min) — operational concerns, future improvements

Also cover: common mistakes (jumping to solutions, over-engineering, ignoring failure modes, not discussing trade-offs).

#### Exercise Template

Every design exercise follows this format:

```markdown
# Design: [System Name]

## Brief
[2-3 sentences. Deliberately vague — the first skill is asking the right
clarifying questions.]

## Before You Begin
Spend 5 minutes thinking about:
- What clarifying questions would you ask the interviewer?
- What are the functional requirements?
- What are the non-functional requirements (latency, availability, consistency)?
- What's the expected scale?

## Requirements

### Functional Requirements
[Numbered list of what the system must do]

### Non-Functional Requirements
[Latency, throughput, availability, consistency targets]

### Out of Scope
[What we're explicitly NOT designing]

## Scale Parameters
- Daily active users: X
- Peak requests per second: X
- Storage: X
- Bandwidth: X

## Design Sections

### 1. [First major component/decision]

Think about: [prompt to guide thinking without giving the answer]

**Interviewer follow-up**: "[A harder question that probes deeper]"

### 2. [Second major component/decision]

Think about: ...

**Interviewer follow-up**: "..."
**Interviewer follow-up**: "[An operational/failure question]"

### 3. [Third major component/decision]
...

[Continue for 4-6 sections]

## Key Trade-offs
The non-obvious decisions where reasonable engineers disagree:
1. [Trade-off A vs B] — considerations for each side
2. [Trade-off C vs D] — considerations for each side
...

## Evaluation Rubric
What a strong answer addresses:
- [ ] [Dimension 1]
- [ ] [Dimension 2]
...
- [ ] [Dimension N]

## Key Insights
The 5-6 critical points a strong candidate hits. NOT a full answer — the points
that differentiate a senior answer from a mid-level answer.

1. **[Insight name]**: [2-3 sentence explanation]
2. **[Insight name]**: [2-3 sentence explanation]
...

## Connections
- **Theory modules**: [Which Part 1 modules are relevant and why]
- **Building blocks**: [Which Part 3 building blocks are used]
- **Related exercises**: [Other design exercises with similar patterns]
- **systems-forge modules**: [Relevant data structure modules from the DS&A repo]
```

#### The 18 Design Exercises (brief specs for each)

**Collaborative / Real-Time (3)**

1. **Design Figma's Multiplayer Engine** — Focus: real-time collaboration, conflict resolution (CRDTs vs OT), cursor/selection presence, WebSocket infrastructure, canvas rendering sync. Key trade-off: CRDT complexity vs OT centralization.

2. **Design Notion's Real-Time Block Editor** — Focus: block-based document model (tree of blocks), real-time sync across devices, offline-first with sync, block-level permissions, comments/mentions. Key trade-off: block granularity (fine = more network, coarse = more conflicts).

3. **Design a Collaborative Code Editor** — Focus: syntax-aware editing, concurrent cursors, embedded terminal/REPL, language server protocol integration, file system abstraction. Key trade-off: latency of collaboration vs consistency of code state.

**Social / Feed (3)**

4. **Design Twitter's Home Timeline** — Focus: fan-out-on-write vs fan-out-on-read, celebrity/hot user problem, ranking/relevance, real-time tweet delivery, tweet storage and retrieval. Key trade-off: write amplification (fan-out-on-write) vs read latency (fan-out-on-read).

5. **Design a Notification System at Scale** — Focus: multi-channel delivery (push/email/SMS/in-app), user preferences, deduplication, batching/digesting, delivery guarantees, priority levels. Key trade-off: delivery latency vs delivery reliability vs cost.

6. **Design a Social Graph Service** — Focus: graph storage at scale (adjacency lists), friend-of-friend queries (2-hop BFS), privacy/visibility rules, graph caching (TAO-style), feed fanout integration. Key trade-off: graph query flexibility vs read performance.

**AI-Native (3)**

7. **Design an LLM Inference Serving Platform** (Baseten/Modal-style) — Focus: multi-model serving, GPU auto-scaling (scale-to-zero, cold start), continuous batching, request routing, cost optimization, model versioning. Key trade-off: cold start latency vs GPU cost (keeping warm instances).

8. **Design a RAG Pipeline for Enterprise Search** — Focus: document ingestion at scale, chunking strategy, embedding pipeline, vector index, hybrid search, access control (user can only see their docs), freshness (re-embed on document update). Key trade-off: chunk size (small = precise retrieval, large = more context per chunk).

9. **Design a Real-Time Voice AI System** (ElevenLabs-style) — Focus: streaming TTS, voice cloning model serving, low-latency audio delivery, WebSocket streaming, GPU resource management, concurrent session handling. Key trade-off: audio quality vs latency (smaller chunks = lower latency but choppier audio).

**Infrastructure / Platform (3)**

10. **Design a Distributed Task Queue** (Celery/Temporal-style) — Focus: task submission, worker pool management, retry with backoff, dead letter queue, priority queues, workflow orchestration (task dependencies), exactly-once execution, progress tracking. Key trade-off: at-least-once simplicity vs exactly-once complexity.

11. **Design a Feature Flag System** (LaunchDarkly-style) — Focus: flag evaluation engine (real-time, in-process), targeting rules (user attributes, percentages, segments), flag dependencies, SDK design, audit logging, real-time flag updates (SSE/WebSocket). Key trade-off: evaluation latency (local cache) vs flag freshness (network fetch).

12. **Design a CDN** — Focus: edge caching strategy, cache invalidation, origin shielding, TLS termination, geographic routing (anycast/GeoDNS), DDoS protection, cache key design, hot content handling. Key trade-off: cache hit rate vs freshness.

**Data / Analytics (3)**

13. **Design a Real-Time Analytics Dashboard** (Datadog-style) — Focus: metric ingestion (millions of metrics/sec), time-series storage, pre-aggregation vs raw storage, query engine for dashboards, alerting pipeline, downsampling for historical data. Key trade-off: query latency vs storage cost vs metric granularity.

14. **Design a Log Aggregation Pipeline** — Focus: log collection (agents on every server), transport (reliable delivery), parsing/enrichment, indexing (inverted index), search, retention policies, cost management at petabyte scale. Key trade-off: indexing completeness (full-text vs structured) vs storage cost.

15. **Design an A/B Testing Platform** — Focus: experiment assignment (deterministic hashing), metric collection pipeline, statistical analysis engine (sample size, significance), guardrail metrics, feature interaction detection, experiment lifecycle. Key trade-off: statistical rigor (longer experiments) vs iteration speed.

**Media / Commerce (3)**

16. **Design a Video Transcoding Pipeline** (Netflix-style) — Focus: distributed encoding, quality ladders (multiple resolutions/codecs), adaptive bitrate streaming (DASH/HLS), storage optimization, encoding priority queue, cost optimization. Key trade-off: encoding quality vs encoding speed vs storage cost.

17. **Design a Payment Processing System** (Stripe-style) — Focus: idempotency (prevent double charges), exactly-once processing, PCI compliance implications, webhook delivery with retry, reconciliation, multi-currency, ledger design. Key trade-off: consistency (strong — never double charge) vs availability (always accept payments).

18. **Design a Ride-Matching Service** (Uber-style) — Focus: geospatial indexing (find nearby drivers), real-time matching algorithm, surge pricing, ETA calculation, driver dispatch optimization, handling supply/demand imbalance. Key trade-off: match quality (find best driver) vs match speed (assign quickly).

---

### Module 09: Deep-Dive Exercises

Each deep-dive is a markdown file with the scenario, guiding prompts, and key insights.

**Format:**
```markdown
# [Question Title]

## The Question
[Full question as an interviewer would ask it]

## Why This Is Asked
[What the interviewer is testing — what skill or depth of knowledge]

## How to Approach
[Structured thinking framework for this type of question]

## Key Points to Cover
Walk through these areas in your answer:
1. [Area 1] — what to discuss
2. [Area 2] — what to discuss
...

## Key Insights (what separates senior from mid-level answers)
1. **[Insight]**: [explanation]
2. **[Insight]**: [explanation]
...

## Connections
[Links to relevant theory modules]
```

Four categories, files as specified in directory structure above. Content per the detailed question list in the earlier discussion.

---

### Module 10: Low-Level Component Design

Each exercise follows this format:

```markdown
# Design: [Component Name]

## Brief
[What this component does and where it's used in production systems]

## Requirements
### Functional
[What the component must do]
### Non-Functional
[Performance, thread safety, failure handling requirements]

## API Design
Think about: What interface would consumers of this component use?
Consider: method signatures, configuration options, error handling

## Data Model
Think about: What internal state does this component maintain?
Consider: data structures, thread safety, memory usage

## Key Algorithms
Think about: What are the core algorithms?
Consider: edge cases, concurrency, performance characteristics

## Failure Scenarios
Think about: What can go wrong?
Consider: timeout, resource exhaustion, partial failure, network issues

## Key Insights
1. **[Insight]**: [explanation]
2. **[Insight]**: [explanation]
...

## Connections
[Which theory modules and building blocks are relevant]
```

---

## Part 5: Estimation — Detailed Specs

### Module 11: Estimation

#### reference_numbers.md

Organized tables of numbers engineers should know:

**Latency numbers (2025)**:
- L1 cache: 1ns, L2 cache: 4ns, L3 cache: 40ns
- Main memory: 100ns
- SSD random read: 50μs, SSD sequential 1MB: 0.5ms
- HDD random read: 10ms, HDD sequential 1MB: 5ms
- Network round trip (same datacenter): 0.5ms
- Network round trip (cross-continent): 100ms

**Throughput numbers:**
- Redis: 100K-500K ops/sec (single instance)
- PostgreSQL: 10K-50K simple queries/sec
- Kafka: 1M messages/sec per broker, 10MB/sec per partition
- Nginx: 10K-100K concurrent connections
- Single server HTTP: 10K-50K requests/sec

**GPU numbers:**
- A100 80GB: 312 TFLOPS FP16, 2TB/s memory bandwidth, ~$2/hr cloud
- H100 80GB: 990 TFLOPS FP16, 3.35TB/s bandwidth, ~$3.50/hr cloud
- LLM inference: ~30-50 tokens/sec for 70B model on 2x A100
- Embedding generation: ~1000 embeddings/sec for 768-dim model on 1 GPU

**Storage/Cost numbers:**
- S3: $0.023/GB/month, $0.0004/1000 GET requests
- EBS SSD: $0.08/GB/month, 16K IOPS
- RDS PostgreSQL: $0.017/hr (smallest) to $50/hr (largest)
- GPU cloud: $2-4/hr (A100), $3-6/hr (H100)
- Network egress: $0.09/GB

#### estimation_drills.md

15 estimation exercises. Each one has:
- The question
- Hints on how to approach it
- Key assumptions to make
- The calculation walk-through (hidden/collapsible)
- Sanity check against real-world data

---

## Root README.md

The root README must include:
- Project philosophy (from textbook notes to staff-level design ability)
- Visual learning path (Mermaid diagram showing parts and module dependencies)
- Complete module table with: module number, name, part, status (theory/practice), estimated time
- "Where to start" guide based on experience level and goals
- "Preparing for an interview at [company type]" guide
- Prerequisites
- Connection to systems-forge (the companion DS&A repo)

---

## Exercise Philosophy

This project has TWO types of exercises with different philosophies:

### Type 1: Implementation Exercises (Part 1 theory modules)
These are code exercises where you BUILD something to understand a concept. Same stub format as systems-forge:
- Stub files with signatures, docstrings, type hints, `raise NotImplementedError`
- Tests that define the specification
- Connection to system design stated in the docstring

### Type 2: Design/Analysis Exercises (Parts 4 and 5)
These are THINKING exercises in markdown. There's no code to write — you think through the design, ideally on paper or whiteboard, then compare against the rubric and key insights. These have:
- The problem/scenario
- Guiding prompts (not the answer — prompts to direct your thinking)
- Key insights document (the 5-6 critical points, hidden until you've attempted)
- Rubric for self-evaluation
- NO full solutions (because design is open-ended)
