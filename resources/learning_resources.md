# Learning Resources

A comprehensive collection of textbooks, papers, blog posts, tools, and online courses referenced throughout the Systems Foundations curriculum. Organized by category and aligned with the module structure.

---

## Primary Textbooks

### Core Texts (Referenced Throughout)

| Book | Author(s) | Modules | Focus |
|------|-----------|---------|-------|
| **Operating Systems: Three Easy Pieces (OSTEP)** | Arpaci-Dusseau & Arpaci-Dusseau | 01 | Processes, memory, concurrency, persistence |
| **Designing Data-Intensive Applications (DDIA)** | Martin Kleppmann | 03, 04, 06, 07 | Storage, replication, partitioning, transactions, streaming |
| **Database Internals** | Alex Petrov | 03, 04 | Storage engines, B-trees, LSM-trees, distributed consensus |
| **TCP/IP Illustrated, Vol. 1 (2nd Ed)** | Fall & Stevens | 02 | TCP/IP protocol suite, packet-level analysis |
| **Computer Networking: A Top-Down Approach (8th Ed)** | Kurose & Ross | 02 | Application-layer-first networking concepts |

**Free online**: [OSTEP](https://pages.cs.wisc.edu/~remzi/OSTEP/) | [Distributed Systems (van Steen & Tanenbaum)](https://www.distributed-systems.net/)

### Supporting Texts

| Book | Author(s) | Modules | Focus |
|------|-----------|---------|-------|
| **Distributed Systems (3rd Ed)** | van Steen & Tanenbaum | 04 | Comprehensive distributed concepts |
| **Site Reliability Engineering** | Beyer, Jones, Petoff, Murphy (Google) | 06 | Monitoring, alerting, incident response, SLOs |
| **The Site Reliability Workbook** | Beyer et al. (Google) | 06 | SLO implementation, on-call, postmortem culture |
| **Release It! (2nd Ed)** | Michael Nygard | 06, 07 | Circuit breaker, bulkhead, stability patterns |
| **High Performance Browser Networking** | Ilya Grigorik | 02 | HTTP/2, WebSocket, TLS, mobile optimization |
| **Efficient Deep Learning** | Menghani (O'Reilly, 2024) | 05 | Quantization, pruning, parallelism, serving |
| **Observability Engineering** | Majors, Fong-Jones, Miranda (O'Reilly) | 06 | High-cardinality debugging, modern observability |
| **Distributed Systems Observability** | Cindy Sridharan (O'Reilly, free) | 06 | Three pillars of observability |
| **Chaos Engineering** | Rosenthal et al. (O'Reilly) | 06 | Netflix chaos engineering evolution |
| **Kafka: The Definitive Guide** | Narkhede, Shapira, Palino | 04, 07 | Kafka architecture, operations, patterns |
| **Enterprise Integration Patterns** | Hohpe & Woolf | 07 | Messaging patterns (competing consumers, dead letter, routing) |
| **Art of Multiprocessor Programming** | Herlihy & Shavit | 01 | Lock-free data structures, concurrent algorithms |
| **Programming Massively Parallel Processors (4th Ed)** | Kirk & Hwu | 05 | GPU architecture, thread hierarchy, memory hierarchy |
| **System Design Interview** | Alex Xu | 07, 11 | Building block overviews, back-of-envelope estimation |
| **The Art of Scalability** | Abbott & Fisher | 07 | Scale cube framework |
| **Mining of Massive Datasets** | Leskovec, Rajaraman, Ullman (Stanford, free online) | 03 | Probabilistic data structures (Ch. 4) |

### Supplementary References

- **Modern Operating Systems** — Tanenbaum (Chapters on processes, memory, file systems)
- **Advanced Programming in the Unix Environment (APUE)** — Stevens (System call-level programming)
- **Linux Kernel Development** — Robert Love (CFS scheduler, memory management)
- **"Is Parallel Programming Hard, And, If So, What Can You Do About It?"** — Paul McKenney (RCU, lock-free programming)
- **Beej's Guide to Network Programming** — Free online socket programming reference
- **Internet Routing Architectures** — Halabi (BGP deep dive)
- **Kubernetes in Action** — Lukša (Ch. 11: Container networking)

---

## Papers

### Operating Systems
1. **"The UNIX Time-Sharing System"** — Ritchie & Thompson (1974)
2. **"Monitors: An Operating System Structuring Concept"** — Hoare (1974)
3. **"The Design and Implementation of a Log-Structured File System"** — Rosenblum & Ousterhout (1992)
4. **"A Fast File System for UNIX"** — McKusick et al. (1984)
5. **"A Case for Redundant Arrays of Inexpensive Disks (RAID)"** — Patterson et al. (1988)
6. **"Scheduler Activations: Effective Kernel Support for the User-Level Management of Parallelism"** — Anderson et al.
7. **"The Linux Scheduler: A Decade of Wasted Cores"** — Lozi et al. (2016)

### Networking
1. **"A Protocol for Packet Network Intercommunication"** — Cerf & Kahn (1974)
2. **"Congestion Avoidance and Control"** — Jacobson (1988)
3. **"The Design Philosophy of the DARPA Internet Protocols"** — Clark (1988)
4. **"An Argument for Increasing TCP's Initial Congestion Window"** — Dukkipati et al. (Google, 2010)
5. **"QUIC: A UDP-Based Multiplexed and Secure Transport"** — Langley et al. (Google, 2017)
6. **"BBR: Congestion-Based Congestion Control"** — Cardwell et al. (ACM Queue, 2016)
7. **"Architectural Styles and the Design of Network-based Software Architectures"** — Fielding (2000, REST dissertation)
8. **"A Comprehensive Study of Convergent and Commutative Replicated Data Types"** — Shapiro et al. (2011) — CRDTs
9. **"Eg-walker: Efficient Collaborative Text Editing"** — Kleppmann et al. (2024)

### Databases
1. **"A Relational Model of Data for Large Shared Data Banks"** — Codd (1970)
2. **"The Log-Structured Merge-Tree (LSM-Tree)"** — O'Neil et al. (1996)
3. **"ARIES: A Transaction Recovery Method"** — Mohan et al. (1992)
4. **"Architecture of a Database System"** — Hellerstein, Stonebraker, Hamilton (2007)
5. **"A Critique of ANSI SQL Isolation Levels"** — Berenson et al. (1995)
6. **"Serializable Isolation for Snapshot Databases"** — Cahill et al. (2008) — SSI
7. **"The Design and Implementation of Modern Column-Oriented Database Systems"** — Abadi et al.
8. **"Gorilla: A Fast, Scalable, In-Memory Time Series Database"** — Pelkonen et al. (Facebook, VLDB 2015)
9. **"Space/Time Trade-offs in Hash Coding with Allowable Errors"** — Bloom (1970) — Bloom filters
10. **"Sagas"** — Garcia-Molina & Salem (1987)
11. **"Are You Sure You Want to Use MMAP in Your DBMS?"** — Pavlo et al. (CIDR 2022)

### Distributed Systems
1. **"Time, Clocks, and the Ordering of Events in a Distributed System"** — Lamport (1978)
2. **"The Part-Time Parliament" (Paxos)** — Lamport (1998)
3. **"Paxos Made Simple"** — Lamport (2001)
4. **"Paxos Made Live"** — Chandra, Griesemer, Redstone (Google, 2007)
5. **"In Search of an Understandable Consensus Algorithm" (Raft)** — Ongaro & Ousterhout (2014)
6. **"Zab: High-performance broadcast for primary-backup systems"** — Junqueira et al. (2011)
7. **"Impossibility of Distributed Consensus with One Faulty Process" (FLP)** — Fischer, Lynch, Paterson (1985)
8. **"Consensus on Transaction Commit"** — Gray & Lamport
9. **"Dynamo: Amazon's Highly Available Key-Value Store"** — DeCandia et al. (2007)
10. **"MapReduce: Simplified Data Processing on Large Clusters"** — Dean & Ghemawat (2004)
11. **"The Google File System"** — Ghemawat, Gobioff, Leung (2003)
12. **"Bigtable: A Distributed Storage System for Structured Data"** — Chang et al. (2006)
13. **"Spanner: Google's Globally-Distributed Database"** — Corbett et al. (2012)
14. **"CAP Twelve Years Later: How the 'Rules' Have Changed"** — Brewer (2012)
15. **"Logical Physical Clocks and Consistent Snapshots in Globally Distributed Databases"** — Kulkarni et al. (2014) — HLC
16. **"Distributed Snapshots: Determining Global States of Distributed Systems"** — Chandy & Lamport (1985)
17. **"Chain Replication for Supporting High Throughput and Availability"** — van Renesse & Schneider (2004)
18. **"Object Stores on CRAQ"** — Terrace & Freedman (2009)
19. **"Consistent Hashing and Random Trees"** — Karger et al. (1997)
20. **"Chord: A Scalable Peer-to-peer Lookup Service"** — Stoica et al. (2001)
21. **"Kafka: A Distributed Messaging System for Log Processing"** — Kreps, Narkhede, Rao (2011)
22. **"The Log: What Every Software Engineer Should Know About Real-Time Data's Unifying Abstraction"** — Jay Kreps (2013)

### Infrastructure
1. **"Scaling Memcache at Facebook"** — Facebook (NSDI, 2013) — Leases, thundering herd, regional pools, multi-region invalidation
2. **"Maglev: A Fast and Reliable Software Network Load Balancer"** — Eisenbud et al. (Google, SIGCOMM 2016)

### Stream Processing
1. **"MillWheel: Fault-Tolerant Stream Processing at Internet Scale"** — Akidau et al. (Google, 2013)
2. **"The Dataflow Model: A Practical Approach to Balancing Correctness, Latency, and Cost in Massive-Scale, Unbounded, Out-of-Order Data Processing"** — Akidau et al. (Google, 2015)
3. **"Apache Flink: Stream and Batch Processing in a Single Engine"** — Carbone et al.
4. **"Streaming 101" and "Streaming 102"** — Tyler Akidau (O'Reilly)
5. **Kafka KIP-98**: Exactly-Once Delivery and Transactional Messaging
6. **KIP-500**: Replace ZooKeeper with a Self-Managed Metadata Quorum (KRaft)

### AI/ML Systems
1. **"Megatron-LM: Training Multi-Billion Parameter Language Models Using Model Parallelism"** — Shoeybi et al. (NVIDIA, 2020)
2. **"ZeRO: Memory Optimizations Toward Training Trillion Parameter Models"** — Rajbhandari et al. (Microsoft, 2020)
3. **"GPipe: Efficient Training of Giant Neural Networks using Pipeline Parallelism"** — Huang et al. (Google, 2019)
4. **"PyTorch FSDP: Experiences on Scaling Fully Sharded Data Parallel"** — Zhao et al. (Meta, 2023)
5. **"Efficient Memory Management for Large Language Model Serving with PagedAttention"** — Kwon et al. (UC Berkeley, SOSP 2023) — The vLLM paper
6. **"Orca: A Distributed Serving System for Transformer-Based Generative Models"** — Yu et al. (2022) — Continuous batching
7. **"FlashAttention: Fast and Memory-Efficient Exact Attention with IO-Awareness"** — Dao et al. (Stanford, 2022)
8. **"Fast Inference from Transformers via Speculative Decoding"** — Leviathan et al. (Google, 2023)
9. **"MEDUSA: Simple LLM Inference Acceleration Framework with Multiple Decoding Heads"** — Cai et al. (2024)
10. **"EAGLE: Speculative Sampling Requires Rethinking Feature Uncertainty"** — Li et al. (2024)
11. **"Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks"** — Lewis et al. (Meta, 2020) — The RAG paper
12. **"Efficient and Robust Approximate Nearest Neighbor Search Using HNSW Graphs"** — Malkov & Yashunin (2018)
13. **"Product Quantization for Nearest Neighbor Search"** — Jégou et al. (2011) — PQ for billion-scale search
14. **"ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction over BERT"** — Khattab & Zaharia (2020)
15. **"Lost in the Middle: How Language Models Use Long Contexts"** — Liu et al. (2023)
16. **"Precise Zero-Shot Dense Retrieval without Relevance Labels" (HyDE)** — Gao et al. (2023)
17. **"Toolformer: Language Models Can Teach Themselves to Use Tools"** — Schick et al. (Meta, 2023)
18. **"Voyager: An Open-Ended Embodied Agent with Large Language Models"** — Wang et al. (NVIDIA, 2023)
19. **"Generative Agents: Interactive Simulacra of Human Behavior"** — Park et al. (Stanford, 2023)
20. **"LATS: Language Agent Tree Search"** — Zhou et al. (2023)

### Observability
1. **"Dapper, a Large-Scale Distributed Systems Tracing Infrastructure"** — Sigelman et al. (Google, 2010) — The foundational tracing paper

---

## Engineering Blog Posts by Module

### Module 01: Operating Systems

| Post | Source | Topic |
|------|--------|-------|
| "The Tail at Scale" | Jeff Dean & Luiz Barroso (2013) | Tail latency and scheduling |
| "Containers From Scratch" | Eric Chiang (2017) | Building a container runtime with namespaces/cgroups |
| "Why Discord Moved from Go to Rust" | Discord Engineering | Goroutine scheduling overhead, GC pauses |
| "Are You Sure You Want to Use MMAP in Your DBMS?" | Andrew Pavlo et al. (CIDR 2022) | Buffer pool vs mmap debate |
| "Transparent Huge Pages: measuring the performance impact" | Tomas Doran (2019) | THP impact on Redis, MongoDB, JVM |
| "vLLM: PagedAttention" | Kwon et al. (SOSP 2023) | OS paging concepts applied to LLM serving |
| "Intermittent Infrastructure Bugs" | Anthropic (September 2025) | Multi-hardware concurrency bug postmortem |
| "What happens when you run a process" | Julia Evans | Process lifecycle visualization |
| Linux performance tools blog | Brendan Gregg | perf, bpftrace, flame graphs for lock contention |
| "The LMAX Architecture" | Martin Fowler (2011) | Lock-free inter-thread messaging |
| "Mechanical Sympathy" blog | Martin Thompson | Cache lines, memory barriers, false sharing |
| "Files are hard" | Dan Luu (2017) | fsync semantics, rename atomicity, partial writes |
| "Ensuring data reaches disk" | LWN.net (2007) | Linux I/O stack deep dive |
| "PostgreSQL's handling of fsync() errors is unsafe" | PostgreSQL community (2018) | The fsync bug that changed PostgreSQL |
| Linux I/O blog posts | Brendan Gregg | iostat, blktrace, I/O latency diagnosis |

### Module 02: Networking

| Post | Source | Topic |
|------|--------|-------|
| "How Figma's Multiplayer Technology Works" | Evan Wallace / Figma (2019) | WebSocket-based CRDT multiplayer |
| "Making Multiplayer More Reliable" | Figma Engineering (2023) | WAL for multiplayer crash recovery |
| "Canvas, Meet Code: Building Figma's Code Layers" | Figma Engineering (2025) | Eg-walker adoption for text collaboration |
| "HTTP/3: the past, the present, and the future" | Cloudflare Blog | HTTP evolution with performance data |
| "BBR: Congestion-Based Congestion Control" | Cardwell et al. (ACM Queue, 2016) | Google's BBR algorithm |
| "Introduction to gRPC" | gRPC.io | gRPC concepts and streaming patterns |
| "How DNS Works" | Julia Evans (2022) | Visual DNS resolution explanation |
| "Life of a Packet in Kubernetes" | Google (2017) | K8s networking layers trace |
| "The Facebook Outage (October 2021)" | Cloudflare Blog | BGP withdrawal analysis |
| "How HTTPS Works" | DNSimple | Visual TLS explanation |
| "Optimizing NGINX for High Traffic Loads" | Nginx Blog | Production tuning |
| "Building a CDN from Scratch" | Fly.io Blog | Anycast, TLS termination, cache strategies |
| "Choosing an HTTP Status Code" | Racksburg | HTTP status code decision flowchart |

### Module 03: Databases

| Post | Source | Topic |
|------|--------|-------|
| "Scaling ChatGPT's PostgreSQL to 800M Users" | OpenAI Engineering (January 2026) | Anti-sharding, cascading replication, MVCC tuning |
| "How Discord Stores Trillions of Messages" | Discord Engineering (2023) | MongoDB → Cassandra → ScyllaDB migration |
| "How Uber Serves Over 40 Million Reads Per Second" | Uber Engineering (2024) | MySQL-based storage at massive scale |
| "Things Every Developer Should Know About Database Indexing" | Use the Index, Luke | Interactive indexing examples |
| "How PostgreSQL handles fsync failure" | PostgreSQL wiki | The 2018 fsync bug deep dive |
| "How the Append-Only Log Works" | Kafka documentation | Kafka's commit log as distributed WAL |
| "How CockroachDB Does Distributed Transactions" | Cockroach Labs Blog | SSI in a distributed database |

### Module 04: Distributed Systems

| Post | Source | Topic |
|------|--------|-------|
| "Living Without Atomic Clocks" | CockroachDB Blog | HLC vs TrueTime, max-offset mechanism |
| "Spanner, TrueTime and the CAP Theorem" | Eric Brewer (2017) | TrueTime and practical CAP |
| "There is No Now" | Justin Sheehy | Fundamental problem with distributed time |
| "Clocks and Causality" | Aleksey Charapko | Lamport clocks, vector clocks, HLC walkthrough |
| "Scaling ChatGPT's PostgreSQL to 800M Users" | OpenAI Engineering (January 2026) | Cascading replication, read-your-writes |
| "How Notion Keeps Your Data Consistent" | Notion Engineering | Read-your-writes routing at scale |
| "Under the Hood: Redis Replication" | Redis Documentation | Async replication, WAIT, Sentinel |
| "Amazon DynamoDB: A Scalable, Predictably Performant NoSQL Database" | Vig et al. (USENIX ATC, 2022) | DynamoDB evolution from Dynamo paper |
| "Scaling Slack's Job Queue" | Slack Engineering | Hot partition re-partitioning |
| "How Discord Stores Trillions of Messages" | Discord Engineering | Channel + time bucket partitioning |
| "Under the Hood: Kafka's Partition Assignment Strategies" | Confluent Blog | Consumer group partition assignment |
| "Raft Does Not Guarantee Liveness" | Jack Vanlightly | Pre-vote, check-quorum, production Raft |
| "Paxos Made Live" | Chandra, Griesemer, Redstone (Google, 2007) | Paxos implementation for Chubby |
| "How We Built a Forever-Free Serverless SQL Database" | CockroachDB Engineering | Multi-Raft at scale |
| "KIP-500: Replace ZooKeeper with a Self-Managed Metadata Quorum" | Apache Kafka | KRaft design rationale |
| "Keystone Real-Time Stream Processing Platform" | Netflix Tech Blog | Real-time event routing |
| "Incremental Processing using Netflix Maestro and Apache Spark" | Netflix Tech Blog | Batch orchestration |
| "Designing Robust and Predictable APIs with Idempotency" | Stripe Engineering | Event sourcing for payments |
| "Turning the Database Inside Out with Apache Samza" | Martin Kleppmann (Strange Loop 2014) | Event-driven architecture |
| "Exactly-Once Semantics Are Possible" | Confluent Blog | Kafka exactly-once delivery |

### Module 05: AI/ML Systems

| Post | Source | Topic |
|------|--------|-------|
| "NVIDIA H100 Tensor Core GPU Architecture Overview" | NVIDIA Technical Blog | H100 architecture details |
| "Large Transformer Model Inference Optimization" | Lilian Weng | Why inference is bandwidth-bound |
| "Making Deep Learning Go Brrrr From First Principles" | Horace He | Roofline model for deep learning |
| "Transformer Inference Arithmetic" | Kipply's Blog | Step-by-step inference math |
| "Introducing MAD: A Scalable Infrastructure for LLM Training" | Meta Engineering | GPU cluster architecture |
| "TPU v4: An Optically Reconfigurable Supercomputer" | Google Research | Alternative to NVIDIA GPU architecture |
| "How Meta trains large language models at scale" | Meta Engineering | Llama 3 training infrastructure |
| "ZeRO & DeepSpeed" | Microsoft DeepSpeed Blog | ZeRO paper explanation |
| "Getting Started with FSDP" | PyTorch Blog | FSDP usage and internals |
| "Megatron-LM GPU Model Parallelism" | NVIDIA Developer Blog | Tensor parallelism |
| "How to Train Really Large Models on Many GPUs" | Lilian Weng | Comprehensive parallelism overview |
| "Pathways: Asynchronous Distributed Dataflow for ML" | Google Research Blog | Training orchestration |
| "Transformers Math 101" | EleutherAI | Calculating memory requirements |
| "The Baseten Inference Stack" | Baseten | Disaggregated serving, routing, scale-to-zero |
| "Intermittent Infrastructure Bugs" | Anthropic (September 2025) | Multi-hardware postmortem |
| "How Continuous Batching Enables 23x Throughput" | Anyscale | Continuous batching benchmarks |
| "Mastering LLM Techniques: Inference Optimization" | NVIDIA Technical Blog | Comprehensive optimization guide |
| "Retrieval Augmented Generation" | Pinecone Learning Center | RAG pipeline architecture |
| "Chunking Strategies" | LangChain Documentation | Practical chunking implementations |
| "Hybrid Search Explained" | Weaviate Blog | Dense + sparse fusion |
| "Contextual Retrieval" | Anthropic Cookbook | Context-enhanced chunk embeddings |
| "Building Production RAG" | Jerry Liu / LlamaIndex | Production RAG challenges |
| "Building Effective Agents" | Anthropic | Production agent architecture patterns |
| "Model Context Protocol (MCP) Documentation" | Anthropic | Protocol specification and implementation |
| "Function Calling Guide" | OpenAI | Tool use implementation patterns |
| "Agent Architectures" | LangChain Documentation | Framework agent patterns |
| "Building and Evaluating AI Agents" | Simon Willison | Agent evaluation challenges |
| "LLM Powered Autonomous Agents" | Lilian Weng | Agent architectures, memory, planning |
| "Scaling Media Machine Learning at Netflix" | Netflix Tech Blog | Production ML infrastructure |

### Module 06: Observability & Operations

| Post | Source | Topic |
|------|--------|-------|
| "Lessons from Building Observability Tools at Netflix" | Netflix Tech Blog | Atlas, Edgar, Kayenta |
| "ChAP: Chaos Automation Platform" | Netflix Tech Blog | Chaos engineering evolution |
| "Observability is a Many-Splendored Thing" | Charity Majors / Honeycomb | Modern observability philosophy |
| "Monitoring Distributed Systems" (Ch. 6) | Google SRE Book (free online) | Foundational monitoring |
| "Effective Troubleshooting" (Ch. 12) | Google SRE Book (free online) | Systematic debugging |
| "Architecture Overview" | Jaeger Documentation | Distributed tracing implementation |
| "Concepts" | OpenTelemetry Documentation | Instrumentation standard |
| "Linux Performance Analysis in 60 Seconds" | Brendan Gregg | Performance debugging methodology |
| "Full Cycle Developers at Netflix" | Netflix Tech Blog | Netflix operational model |
| "Debugging Latency in Production" | Jaana Dogan | Practical latency debugging |
| "Bite Size Linux" and "Bite Size Networking" | Julia Evans | strace, tcpdump, perf guides |

### Module 07: Building Blocks

| Post | Source | Topic |
|------|--------|-------|
| "Idempotency Keys: How Stripe Prevents Double Charges" | Stripe Engineering | Idempotent event processing |
| "APIs as Infrastructure: Future-proofing with Versioning" | Stripe Engineering | API versioning pattern |
| "How Figma's databases team lived to tell the scale" | Figma Engineering | The case for delaying sharding |
| Anycast, Workers architecture, cache internals | Cloudflare Engineering Blog | CDN implementation details |
| Open Connect architecture | Netflix Tech Blog | Content delivery, ISP partnerships |
| Google API Design Guide | cloud.google.com/apis/design | Resource-oriented API design |

### Industry Case Studies (Module 08)

| Post | Source | Topic |
|------|--------|-------|
| "WhatsApp Engineering" | Rick Reed (Erlang Factory 2014) | Erlang-based messaging at scale |
| "GitHub's Journey from Monolith to Microservices" | Sha Ma (QCon 2020) | Monolith decomposition |
| "How Notion Sharded Their Database" | Notion Engineering Blog | Database sharding strategy |
| "Zuul's Journey to Non-Blocking" | Netflix Tech Blog | API gateway evolution |
| "Airbnb's Great Migration" | Jessica Tai (QCon 2020) | SOA migration |
| "Scaling HDFS to 1 Exabyte" | LinkedIn Engineering Blog | Distributed storage scaling |
| "Stripe's Rate Limiters" | Stripe Engineering Blog | Rate limiting at scale |
| "Uber's API Gateway" | Uber Engineering Blog | API gateway architecture |

---

## HelloInterview Deep Dives

Complementary deep dives from [HelloInterview](https://www.hellointerview.com/) that pair with specific modules in this curriculum. Use these for additional perspective and timed practice.

### Technology Deep Dives

| Deep Dive | URL | Pairs With |
|-----------|-----|------------|
| Time Series Databases | [hellointerview.com/learn/system-design/deep-dives/time-series-databases](https://www.hellointerview.com/learn/system-design/deep-dives/time-series-databases) | Module 03 (Storage Engines), Exercise 13 (Analytics) |
| Data Structures for Big Data | [hellointerview.com/learn/system-design/deep-dives/data-structures-for-big-data](https://www.hellointerview.com/learn/system-design/deep-dives/data-structures-for-big-data) | Module 03 (Indexing), Exercise 19 (Ad Click) |
| Vector Databases | [hellointerview.com/learn/system-design/deep-dives/vector-databases](https://www.hellointerview.com/learn/system-design/deep-dives/vector-databases) | Module 05 (Vector DBs & RAG) |
| Flink | [hellointerview.com/learn/system-design/deep-dives/flink](https://www.hellointerview.com/learn/system-design/deep-dives/flink) | Module 04 (Stream Processing), Exercise 19 |
| Elasticsearch | [hellointerview.com/learn/system-design/deep-dives/elasticsearch](https://www.hellointerview.com/learn/system-design/deep-dives/elasticsearch) | Module 03 (Indexing), Exercise 08 (RAG) |
| Database Indexing | [hellointerview.com/learn/system-design/deep-dives/db-indexing](https://www.hellointerview.com/learn/system-design/deep-dives/db-indexing) | Module 03 (Indexing) |
| PostgreSQL | [hellointerview.com/learn/system-design/deep-dives/postgresql](https://www.hellointerview.com/learn/system-design/deep-dives/postgresql) | Module 03, Deep-Dive: OpenAI PostgreSQL |
| ZooKeeper | [hellointerview.com/learn/system-design/deep-dives/zookeeper](https://www.hellointerview.com/learn/system-design/deep-dives/zookeeper) | Module 04 (Consensus) |
| Redis | [hellointerview.com/learn/system-design/deep-dives/redis](https://www.hellointerview.com/learn/system-design/deep-dives/redis) | Module 07 (Caching) |
| Kafka | [hellointerview.com/learn/system-design/deep-dives/kafka](https://www.hellointerview.com/learn/system-design/deep-dives/kafka) | Module 04 (Stream Processing), Module 07 (Message Queues) |
| DynamoDB | [hellointerview.com/learn/system-design/deep-dives/dynamodb](https://www.hellointerview.com/learn/system-design/deep-dives/dynamodb) | Module 04 (Partitioning, Replication) |
| Cassandra | [hellointerview.com/learn/system-design/deep-dives/cassandra](https://www.hellointerview.com/learn/system-design/deep-dives/cassandra) | Module 04 (Replication, Partitioning) |
| Caching | [hellointerview.com/learn/system-design/deep-dives/caching](https://www.hellointerview.com/learn/system-design/deep-dives/caching) | Module 07 (Caching) |
| Sharding | [hellointerview.com/learn/system-design/deep-dives/sharding](https://www.hellointerview.com/learn/system-design/deep-dives/sharding) | Module 04 (Partitioning), Module 07 (Databases at Scale) |

### Design Patterns (Complement Module 07)

These map directly to the 7 Named Design Patterns in [[../part_3_building_blocks/07_building_blocks/building_blocks|Module 07: Building Blocks]].

| Pattern | URL | Module 07 Section |
|---------|-----|-------------------|
| Real-Time Updates | [hellointerview.com/learn/system-design/patterns/realtime-updates](https://www.hellointerview.com/learn/system-design/patterns/realtime-updates) | Pattern 1: Real-Time Updates |
| Dealing with Contention | [hellointerview.com/learn/system-design/patterns/dealing-with-contention](https://www.hellointerview.com/learn/system-design/patterns/dealing-with-contention) | Pattern 2: Dealing with Contention |
| Multi-Step Processes | [hellointerview.com/learn/system-design/patterns/multi-step-processes](https://www.hellointerview.com/learn/system-design/patterns/multi-step-processes) | Pattern 6: Multi-Step Processes |
| Scaling Reads | [hellointerview.com/learn/system-design/patterns/scaling-reads](https://www.hellointerview.com/learn/system-design/patterns/scaling-reads) | Pattern 3: Scaling Reads |
| Scaling Writes | [hellointerview.com/learn/system-design/patterns/scaling-writes](https://www.hellointerview.com/learn/system-design/patterns/scaling-writes) | Pattern 4: Scaling Writes |
| Handling Large Blobs | [hellointerview.com/learn/system-design/patterns/handling-large-blobs](https://www.hellointerview.com/learn/system-design/patterns/handling-large-blobs) | Pattern 5: Handling Large Blobs |
| Managing Long-Running Tasks | [hellointerview.com/learn/system-design/patterns/managing-long-running-tasks](https://www.hellointerview.com/learn/system-design/patterns/managing-long-running-tasks) | Pattern 7: Managing Long-Running Tasks |

---

## Online Courses

| Course | University | URL | Focus |
|--------|-----------|-----|-------|
| **6.828: Operating System Engineering** | MIT | [pdos.csail.mit.edu/6.828](https://pdos.csail.mit.edu/6.828/) | Hands-on xv6 implementation |
| **CS162: Operating Systems** | Berkeley | [cs162.org](https://cs162.org/) | PintOS project |
| **CS144: Introduction to Computer Networking** | Stanford | [cs144.github.io](https://cs144.github.io/) | Build your own TCP implementation |
| **15-445: Database Systems** | CMU | [15445.courses.cs.cmu.edu](https://15445.courses.cs.cmu.edu/) | Andy Pavlo, BusTub project |
| **15-721: Advanced Database Systems** | CMU | [15721.courses.cs.cmu.edu](https://15721.courses.cs.cmu.edu/) | Modern database research |
| **6.824: Distributed Systems** | MIT | [pdos.csail.mit.edu/6.824](https://pdos.csail.mit.edu/6.824/) | Labs: MapReduce, Raft, KV store |

---

## Tools for Learning

### System Debugging & Profiling

| Tool | What It Does | Module |
|------|-------------|--------|
| **strace** / **dtrace** | System call tracing — see what a process actually does at the kernel boundary | 01 (Processes, Persistence) |
| **perf** | Linux performance analysis — CPU profiling, cache misses, branch mispredictions | 01 (Concurrency) |
| **bpftrace** | Dynamic tracing with eBPF — production-safe kernel/userspace probing | 01, 06 |
| **pprof** | Go/general CPU and memory profiling | 06 (Production Debugging) |
| **Brendan Gregg's flame graphs** | Visualize CPU and lock contention profiles | 01, 06 |

### Network Analysis

| Tool | What It Does | Module |
|------|-------------|--------|
| **Wireshark** | Network protocol analyzer — inspect packets at every layer | 02 (All subtopics) |
| **tcpdump** | Command-line packet capture — production network debugging | 02, 06 |
| **dig** / **nslookup** | DNS query tools | 02 (Fundamentals) |
| **curl** with verbose flags | HTTP debugging (headers, TLS handshake, timing) | 02 (Application Layer) |

### Visualization & Interactive Learning

| Tool | URL | Module |
|------|-----|--------|
| Data structure visualizations | [cs.usfca.edu/~galles/visualization](https://www.cs.usfca.edu/~galles/visualization/) | 03 (B-trees, LSM) |
| Raft consensus visualization | [raft.github.io](https://raft.github.io/) | 04 (Consensus) |
| Grafana playground | [play.grafana.org](https://play.grafana.org/) | 06 (Monitoring) |

### Distributed Systems Practice

| Platform | URL | Focus |
|----------|-----|-------|
| **Fly.io Gossip Glomers** | [fly.io/dist-sys](https://fly.io/dist-sys/) | Distributed systems challenges (Maelstrom) |
| **Jepsen** | [jepsen.io](https://jepsen.io/) | Distributed systems correctness testing and analyses |

---

## Reading Order Recommendation

Aligned with the module structure and [[../README|learning path]].

### Phase 1: OS + Networking Foundations (Weeks 1-8)

**Operating Systems** — Read alongside Module 01:
1. OSTEP Ch. 4-9 (Processes, scheduling) → [[../part_1_foundations/01_operating_systems/01_processes/processes|01. Processes]]
2. OSTEP Ch. 13-22 (Virtual memory, paging) → [[../part_1_foundations/01_operating_systems/02_memory/memory|02. Memory]]
3. OSTEP Ch. 26-33 (Concurrency) → [[../part_1_foundations/01_operating_systems/03_concurrency/concurrency|03. Concurrency]]
4. OSTEP Ch. 36-43 (Persistence) → [[../part_1_foundations/01_operating_systems/04_persistence/persistence|04. Persistence]]

**Networking** — Read alongside Module 02:
1. Kurose & Ross Ch. 1 + TCP/IP Illustrated Ch. 1-2 → [[../part_1_foundations/02_networking/01_fundamentals/fundamentals|01. Fundamentals]]
2. TCP/IP Illustrated Ch. 12-15 + Kurose Ch. 3 → [[../part_1_foundations/02_networking/02_transport/transport|02. Transport]]
3. Kurose Ch. 2 + Grigorik "High Performance Browser Networking" → [[../part_1_foundations/02_networking/03_application/application|03. Application]]

### Phase 2: Databases (Weeks 9-14)

Read alongside Module 03:
1. DDIA Ch. 3 + Database Internals Part I → [[../part_1_foundations/03_databases/01_storage_engines/storage_engines|01. Storage Engines]]
2. Database Internals Ch. 2-4 + DDIA Ch. 3 (indexing section) → [[../part_1_foundations/03_databases/02_indexing/indexing|02. Indexing]]
3. DDIA Ch. 7 + Database Internals Ch. 5 → [[../part_1_foundations/03_databases/03_transactions/transactions|03. Transactions]]
4. Database Internals Ch. 4-5 (WAL, ARIES) + OSTEP Ch. 42 → [[../part_1_foundations/03_databases/04_recovery/recovery|04. Recovery]]

### Phase 3: Distributed Systems (Weeks 15-22)

Read alongside Module 04:
1. DDIA Ch. 8 + Lamport (1978) paper → [[../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|01. Time & Order]]
2. DDIA Ch. 5 + Dynamo paper → [[../part_1_foundations/04_distributed_systems/02_replication/replication|02. Replication]]
3. DDIA Ch. 6 + Dynamo/Chord papers → [[../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|03. Partitioning]]
4. DDIA Ch. 9 + Raft paper + Database Internals Part II → [[../part_1_foundations/04_distributed_systems/04_consensus/consensus|04. Consensus]]
5. DDIA Ch. 11 + Kafka book + Dataflow Model paper → [[../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|06. Stream Processing]]

### Phase 4: Modern Systems (Weeks 23-28)

**AI/ML Systems** — Read alongside Module 05:
1. Kirk & Hwu Ch. 1-5 + Horace He roofline blog → [[../part_2_modern_systems/05_ai_ml_systems/01_gpu_fundamentals/gpu_fundamentals|01. GPU Fundamentals]]
2. Megatron-LM + ZeRO + FSDP papers → [[../part_2_modern_systems/05_ai_ml_systems/02_training_infrastructure/training_infrastructure|02. Training Infrastructure]]
3. vLLM + ORCA + FlashAttention papers → [[../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|03. Inference Serving]]
4. HNSW + RAG papers + Pinecone guide → [[../part_2_modern_systems/05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|04. Vector DBs & RAG]]
5. Anthropic "Building Effective Agents" + Toolformer paper → [[../part_2_modern_systems/05_ai_ml_systems/05_agentic_architecture/agentic_architecture|05. Agentic Architecture]]

**Observability** — Read alongside Module 06:
1. Google SRE Book Ch. 6, 10, 12, 17 + Cindy Sridharan ebook
2. Dapper paper + OpenTelemetry docs
3. Release It! Ch. 4-5 (stability patterns)
4. Brendan Gregg's blog + Julia Evans zines

### Phase 5: Building Blocks + Design (Weeks 29-40+)

1. Module 07: Review building blocks with DDIA and HelloInterview deep dives
2. Module 11: Back-of-envelope estimation drills
3. Module 08: High-level design exercises (pair with HelloInterview design patterns)
4. Module 10: Low-level component design exercises
5. Module 09: Deep-dive scenarios and cross-domain synthesis

---

## Quick Reference: Which Book for Which Topic

| Topic | Go To |
|-------|-------|
| How processes/threads/memory work | OSTEP |
| How TCP/IP actually works at the packet level | TCP/IP Illustrated |
| How databases store and retrieve data | Database Internals |
| How distributed data systems work end-to-end | DDIA |
| How to monitor and debug production systems | Google SRE Book + Brendan Gregg |
| How GPU/LLM inference works | vLLM paper + Kipply's blog + Lilian Weng |
| How to design systems under ambiguity | This curriculum (Module 07-08) + HelloInterview |
