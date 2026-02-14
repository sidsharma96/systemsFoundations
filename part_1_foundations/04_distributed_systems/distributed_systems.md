# Module 04: Distributed Systems

## Why Distributed Systems?

Every production system you interact with — from a search query to a chat message to a payment — involves multiple machines coordinating to serve your request. A single PostgreSQL instance (even one serving 800M users, as OpenAI proved) is a distributed system the moment you add read replicas. Distributed systems are where the abstractions from Modules 01-03 (processes, networking, databases) collide with the fundamental impossibility of perfect coordination across unreliable networks.

| Distributed Systems Concept | What It Does | Where It Reappears |
|---|---|---|
| **Time and Order** | Establish causality without shared clocks | CockroachDB HLC timestamps, Kafka partition ordering, vector clocks in Dynamo-style stores |
| **Replication** | Keep copies of data on multiple machines | PostgreSQL streaming replication, Cassandra eventual consistency, Redis Sentinel |
| **Partitioning** | Split data across machines for horizontal scale | DynamoDB hash partitioning, Cassandra vnodes, MongoDB sharding, Kafka topic partitions |
| **Consensus** | Get nodes to agree on a value | etcd/Raft in Kubernetes, ZooKeeper/ZAB in Kafka, Paxos in Google Spanner |
| **Batch Processing** | Process bounded datasets at scale | Spark, MapReduce, data lake architecture with Delta Lake/Iceberg, dbt transformations |
| **Stream Processing** | Process unbounded event streams in real-time | Kafka exactly-once, Flink windowing, CDC with Debezium, Netflix Keystone pipeline |

The core intellectual challenge is reasoning about **trade-offs under uncertainty**: you cannot have perfect consistency, perfect availability, and partition tolerance simultaneously (CAP). But CAP is just the beginning — real systems navigate a rich landscape of trade-offs between latency, durability, ordering guarantees, and operational complexity. A staff engineer needs to reason about *why* Cassandra chose eventual consistency, *why* Spanner uses TrueTime instead of vector clocks, *why* Kafka's exactly-once semantics require both idempotent producers and transactional consumers, and *when* batch processing is actually the right answer instead of stream processing.

## Module Map

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Module 04: Distributed Systems"
        TO[01 Time and Order<br/>Lamport clocks, vector clocks,<br/>HLC, causality, TrueTime]
        RP[02 Replication<br/>Leader-follower, multi-leader,<br/>leaderless, consistency models]
        PT[03 Partitioning<br/>Hash vs range, rebalancing,<br/>secondary indexes, hot partitions]
        CN[04 Consensus<br/>Paxos, Raft, ZAB,<br/>FLP impossibility, leader election]
        BP[05 Batch Processing<br/>MapReduce, Spark, data lakes,<br/>Delta Lake/Iceberg, dbt]
        SP[06 Stream Processing<br/>Kafka, Flink, CDC, event sourcing,<br/>windowing, exactly-once]
    end

    TO -->|"clocks establish order for"| RP
    TO -->|"causality detection for"| CN
    RP -->|"replicas need"| PT
    RP -->|"leader election via"| CN
    PT -->|"partition assignment via"| CN
    BP -->|"batch → stream continuum"| SP

    subgraph "Builds On"
        NET[Module 02: Networking<br/>TCP, HTTP, gRPC]
        DB_TX[Module 03: Transactions<br/>MVCC, isolation levels, 2PC]
        DB_RC[Module 03: Recovery<br/>WAL, crash recovery]
        DB_SE[Module 03: Storage Engines<br/>B-tree, LSM, RocksDB]
        CONC[Module 01: Concurrency<br/>Locks, readers-writers]
    end

    subgraph "Feeds Into"
        BB[Module 07: Building Blocks<br/>Message queues, databases at scale,<br/>caching, load balancing]
        DD[Module 08: Design Exercises<br/>Nearly every design problem]
        OBS[Module 06: Observability<br/>Distributed tracing,<br/>log aggregation]
        AI[Module 05: AI/ML<br/>Distributed training,<br/>inference serving]
    end

    NET -.->|"message passing,<br/>network partitions"| TO
    DB_TX -.->|"distributed transactions,<br/>2PC, Sagas"| CN
    DB_RC -.->|"WAL → replication log"| RP
    DB_SE -.->|"RocksDB in etcd,<br/>LSM in Cassandra"| PT
    CONC -.->|"readers-writers →<br/>replication consistency"| RP

    RP -.->|"read replicas,<br/>replication lag"| BB
    PT -.->|"sharding strategies"| BB
    SP -.->|"Kafka, CDC"| BB
    CN -.->|"leader election,<br/>distributed locks"| BB
    SP -.->|"event pipelines"| DD
    BP -.->|"data processing"| DD
    SP -.->|"log/metric pipelines"| OBS
    BP -.->|"training data pipelines"| AI
```

## How the Six Subtopics Connect

The six subtopics form a progression from fundamental primitives to applied data processing:

### Time and Order → Everything Else
Time is the foundational challenge. Without a shared clock, you can't determine what happened first. Every other topic in this module — replication, consensus, stream processing — builds on ordering primitives. Lamport timestamps give you a total order. Vector clocks give you causal order. Hybrid logical clocks (HLC) give you the practical middle ground used by CockroachDB and MongoDB. Google's TrueTime gives you bounded real-time ordering at the cost of specialized hardware.

### Replication ↔ Consensus
Replication keeps data available across failures. But when a leader fails, how do followers agree on a new leader? That's consensus (Raft, Paxos). And consensus itself is implemented via replicated state machines — a form of replication. These two topics are deeply intertwined: you can't understand one fully without the other.

### Partitioning + Replication
In practice, every partition is also replicated. A Cassandra cluster doesn't just partition data across nodes — each partition has 3 replicas (replication factor 3). The partition decides *which* data goes where; replication decides *how many copies* exist. DynamoDB, CockroachDB, and Kafka all combine partitioning with replication.

### Consensus → Partition Assignment
Who decides which node owns which partition? A consensus service. Kafka uses ZooKeeper (ZAB consensus) to track partition assignments. Kubernetes uses etcd (Raft consensus) to track pod scheduling. The consensus layer is the control plane for partition management.

### Batch Processing → Stream Processing
These form a continuum. Batch processing (MapReduce, Spark) handles bounded datasets with high throughput. Stream processing (Kafka, Flink) handles unbounded event streams with low latency. Modern data architectures combine both: batch for historical reprocessing, stream for real-time. The Kappa architecture argues you can do everything with streams; in practice, most companies use both (Netflix, Uber, Spotify).

## What's in Each Subtopic

### [[01_time_and_order/time_and_order|01. Time and Order]]
The fundamental challenge of distributed systems: establishing order without a shared clock. Physical clock problems (skew, drift, NTP limitations), logical clocks (Lamport timestamps, vector clocks), hybrid logical clocks, Google TrueTime with GPS/atomic clocks, version vectors for conflict detection, CRDTs. **Production reality**: CockroachDB's HLC implementation, Spanner's TrueTime giving globally consistent reads, Cassandra's LWW conflict resolution.

**Exercise:**
- `vector_clock.py` — Implement vector clocks with causality detection, a distributed process simulator, and causal broadcast ordering. **System design connection**: "Vector clocks are how Dynamo-style databases (Riak, early DynamoDB) detect conflicting writes. Understanding causal ordering helps you reason about consistency in any replicated system."

### [[02_replication/replication|02. Replication]]
Strategies for keeping copies of data on multiple machines: single-leader (PostgreSQL streaming replication), multi-leader (CockroachDB, collaborative editing), leaderless (Cassandra, DynamoDB). Consistency models from linearizability to eventual consistency. Replication lag effects and how to handle them. **Production reality**: PostgreSQL WAL-based replication, MySQL group replication, read-your-writes in Notion/Figma, Cassandra quorum reads.

**Exercise:**
- `replication_sim.py` — Simulate leader-follower replication with configurable lag. Implement read-your-writes and monotonic reads consistency. **System design connection**: "This is why services like Notion and Figma route reads to the leader for the user who just wrote."

### [[03_partitioning/partitioning|03. Partitioning]]
Splitting data across nodes for horizontal scaling: hash partitioning, range partitioning, compound keys (Cassandra), secondary indexes (local vs global), rebalancing strategies, request routing. **Production reality**: DynamoDB adaptive capacity, Cassandra vnodes, MongoDB sharding with mongos routers, hot partition problems at scale.

**Exercise:**
- `partitioning_sim.py` — Implement hash and range partitioning with consistent hashing and virtual nodes. Simulate rebalancing when adding/removing nodes. **System design connection**: "This is how DynamoDB and Cassandra distribute data. Understanding partitioning helps you choose partition keys that avoid hot spots."

### [[04_consensus/consensus|04. Consensus]]
Getting distributed nodes to agree: the consensus problem, FLP impossibility, 2PC (and why it's avoided), Paxos (foundational but complex), Raft (understandable consensus), ZAB (ZooKeeper's protocol). Leader election, log replication, safety guarantees. **Production reality**: etcd/Raft powering Kubernetes control plane, ZooKeeper/ZAB coordinating Kafka, Paxos in Google Spanner.

**Exercise:**
- `raft_sim.py` — Implement simplified Raft leader election with term-based voting, heartbeats, and split-brain prevention. **System design connection**: "etcd uses Raft. Kubernetes depends on etcd. Understanding Raft helps you reason about control plane availability."

### [[05_batch_processing/batch_processing|05. Batch Processing]]
Processing bounded datasets at scale: Unix philosophy applied to distributed processing, MapReduce model and execution, HDFS architecture, join strategies (sort-merge, broadcast, partition), modern engines (Spark vs Flink batch mode), data lake architecture. **Production reality**: Spark's dominance for batch ETL, Delta Lake and Apache Iceberg as open table formats, dbt for transformation workflows, Netflix Maestro orchestrating millions of jobs daily.

**Exercise:**
- `mapreduce_sim.py` — Implement a MapReduce framework with map, shuffle, and reduce phases. Run word count and inverted index jobs. **System design connection**: "This is what happens under the hood in Spark. Understanding the shuffle phase is critical for optimizing large-scale data pipelines."

### [[06_stream_processing/stream_processing|06. Stream Processing]]
Processing unbounded event streams: event streams and messaging (Kafka architecture), CDC with Debezium, event sourcing patterns, stream processing frameworks (Kafka Streams, Flink), windowing (tumbling, sliding, session), watermarks for late events, exactly-once semantics. **Production reality**: Kafka exactly-once with idempotent producers + transactional consumers, Flink checkpointing for stateful processing, Netflix Keystone routing events to S3/Elasticsearch/Hive, Stripe's idempotency as event sourcing for financial processing.

**Exercise:**
- `stream_processor.py` — Build a windowed stream processor with tumbling and sliding windows, watermark-based late event handling, and exactly-once aggregation. **System design connection**: "This is the core of Flink and Kafka Streams. Windowing is how real-time analytics dashboards work."

## How Distributed Systems Concepts Underpin Everything Else

| Later Module | Distributed Systems Concept in Action |
|---|---|
| **Building Blocks: Message Queues** | Kafka partitioning, consumer groups, exactly-once — all from this module |
| **Building Blocks: Databases at Scale** | Sharding (partitioning), read replicas (replication), distributed locks (consensus) |
| **Building Blocks: Caching** | Cache invalidation across replicas, distributed cache consistency |
| **Building Blocks: Load Balancing** | Consistent hashing (partitioning concept), health checks (failure detection) |
| **Observability: Distributed Tracing** | Trace propagation across services relies on causal ordering |
| **Observability: Log Aggregation** | Log pipelines are stream processing systems (Kafka → Elasticsearch) |
| **AI/ML: Training Infrastructure** | Data parallelism uses AllReduce (a form of consensus); training data pipelines use batch processing |
| **AI/ML: Inference Serving** | Model routing, request batching, and state management across GPU workers |
| **Design: Twitter Timeline** | Fan-out is a partitioning + replication problem |
| **Design: Payment Processing** | Exactly-once via idempotency keys + event sourcing (Stripe pattern) |
| **Design: Real-Time Analytics** | Stream processing with windowed aggregation |
| **Design: Notification System** | Event-driven with Kafka, CDC for triggering notifications |
| **Design: Distributed Task Queue** | Consensus for task assignment, replication for durability |
| **Deep-Dive: Kafka Consumer Lag** | Requires understanding partitioning, consumer groups, and replication |

## The CAP Theorem — Beyond the Textbook

The CAP theorem states you can only have two of three: **Consistency**, **Availability**, **Partition tolerance**. But the textbook presentation is misleading — here's the production reality:

1. **Partitions happen.** Network partitions are not optional. So you're really choosing between C and A *during* partitions.

2. **CAP is a spectrum, not a binary.** Real systems offer tunable consistency. Cassandra lets you choose per-query: `QUORUM` reads for consistency, `ONE` reads for availability. DynamoDB offers both eventual and strongly consistent reads.

3. **PACELC is more useful.** During a **P**artition, choose **A** or **C**. **E**lse (normal operation), choose **L**atency or **C**onsistency. Most systems care more about the latency-consistency trade-off during normal operation than the availability-consistency trade-off during rare partitions.

4. **Linearizability is expensive.** Google Spanner achieves it with GPS clocks and atomic clocks (TrueTime). CockroachDB approximates it with HLC. Most systems don't need it — causal consistency or read-your-writes is sufficient.

## The Eight Fallacies of Distributed Computing

These assumptions, first articulated by Peter Deutsch at Sun Microsystems, are traps that catch engineers building their first distributed system:

1. The network is reliable
2. Latency is zero
3. Bandwidth is infinite
4. The network is secure
5. Topology doesn't change
6. There is one administrator
7. Transport cost is zero
8. The network is homogeneous

Every subtopic in this module addresses one or more of these fallacies. Replication handles unreliable networks. Partitioning handles finite bandwidth. Consensus handles topology changes. Stream processing handles non-zero latency.

## Time Estimate

| Activity | Hours |
|----------|-------|
| Reading (READMEs + textbook references) | 25-30 |
| Implementation exercises | 18-24 |
| Deep-dive questions (self-study) | 10-12 |
| **Total** | **53-66** |

## Prerequisites

- [[../03_databases/03_transactions/transactions|Module 03 — Transactions]]: 2PC, isolation levels, MVCC (distributed transactions extend these)
- [[../03_databases/04_recovery/recovery|Module 03 — Recovery]]: WAL mechanics (replication ships WAL records)
- [[../03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]]: B-tree and LSM-tree trade-offs (distributed databases build on these)
- [[../02_networking/02_transport/transport|Module 02 — Transport]]: TCP, connection management, reliability guarantees
- [[../01_operating_systems/03_concurrency/concurrency|Module 01 — Concurrency]]: Readers-writers problem, synchronization primitives
- Comfortable with Python 3.11+ (for implementation exercises)

## References

### Primary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 5: Replication
  - Chapter 6: Partitioning
  - Chapter 8: The Trouble with Distributed Systems
  - Chapter 9: Consistency and Consensus
  - Chapter 10: Batch Processing
  - Chapter 11: Stream Processing
- **Database Internals** — Petrov
  - Part II: Distributed Systems (consensus, replication, consistency)

### Key Papers
- "Time, Clocks, and the Ordering of Events in a Distributed System" — Lamport (1978)
- "Impossibility of Distributed Consensus with One Faulty Process" (FLP) — Fischer, Lynch, Paterson (1985)
- "The Part-Time Parliament" (Paxos) — Lamport (1998)
- "In Search of an Understandable Consensus Algorithm" (Raft) — Ongaro, Ousterhout (2014)
- "Dynamo: Amazon's Highly Available Key-Value Store" — DeCandia et al. (2007)
- "MapReduce: Simplified Data Processing on Large Clusters" — Dean, Ghemawat (2004)
- "The Log: What Every Software Engineer Should Know About Real-Time Data's Unifying Abstraction" — Kreps (2013)
- "Spanner: Google's Globally Distributed Database" — Corbett et al. (2012)
- "Kafka: A Distributed Messaging System for Log Processing" — Kreps, Narkhede, Rao (2011)

### Recommended Blog Posts
- **Netflix Tech Blog** — "Keystone Real-Time Stream Processing Platform" (real-time event routing)
- **Netflix Tech Blog** — "Incremental Processing using Netflix Maestro and Apache Spark" (batch orchestration)
- **Stripe Engineering** — "Designing Robust and Predictable APIs with Idempotency" (event sourcing for payments)
- **Martin Kleppmann** — "Turning the Database Inside Out with Apache Samza" (event-driven architecture)
- **HelloInterview** — "Flink Deep Dive for System Design Interviews" (when to use stream processing)
