# Distributed Systems

Distributed systems involve multiple computers working together to provide services. Understanding the fundamental challenges and solutions is essential for building reliable, scalable systems.

## Learning Objectives

By completing this section, you will understand:

1. The fundamental challenges of distributed systems
2. Time, ordering, and causality in distributed systems
3. Replication strategies and their tradeoffs
4. Data partitioning approaches
5. Consensus algorithms and their guarantees

## Core Challenges

### The Eight Fallacies of Distributed Computing

1. The network is reliable
2. Latency is zero
3. Bandwidth is infinite
4. The network is secure
5. Topology doesn't change
6. There is one administrator
7. Transport cost is zero
8. The network is homogeneous

### Types of Failures

| Failure Type | Description | Example |
|--------------|-------------|---------|
| Crash | Process stops responding | Server dies |
| Omission | Message is lost | Network packet dropped |
| Timing | Response too slow | Overloaded server |
| Byzantine | Arbitrary/malicious behavior | Compromised node |

### The CAP Theorem

You can only have two of three:
- **Consistency**: All nodes see the same data at the same time
- **Availability**: Every request receives a response
- **Partition tolerance**: System continues despite network partitions

**Reality**: Partitions happen, so you're choosing between C and A during partitions.

## Section Structure

### [01. Time and Order](./01_time_and_order/)
- Physical clocks and their limitations
- Logical clocks (Lamport, Vector)
- Causality and happens-before
- Hybrid logical clocks

### [02. Replication](./02_replication/)
- Single-leader replication
- Multi-leader replication
- Leaderless replication
- Consistency models

### [03. Partitioning](./03_partitioning/)
- Partitioning strategies (hash, range)
- Rebalancing
- Request routing
- Secondary indexes

### [04. Consensus](./04_consensus/)
- The consensus problem
- Paxos fundamentals
- Raft algorithm
- Practical considerations

### [05. Batch Processing](./05_batch_processing/)
- Unix philosophy and data pipelines
- MapReduce programming model
- Distributed filesystems (HDFS)
- Join algorithms in distributed systems
- Modern dataflow engines (Spark, Flink)

### [06. Stream Processing](./06_stream_processing/)
- Event streams and messaging systems
- Log-based message brokers (Kafka)
- Change Data Capture (CDC)
- Event Sourcing patterns
- Windowing and stateful processing
- Exactly-once semantics

## References

### Primary Texts
- **Designing Data-Intensive Applications** - Martin Kleppmann
  - Chapters 5-9 are essential
  - Best practical coverage

- **Distributed Systems** - van Steen & Tanenbaum
  - Free online: distributed-systems.net
  - Comprehensive theoretical coverage

### Papers (Must Read)
- "Time, Clocks, and the Ordering of Events" - Lamport (1978)
- "Impossibility of Distributed Consensus with One Faulty Process" (FLP) - 1985
- "The Part-Time Parliament" (Paxos) - Lamport (1998)
- "In Search of an Understandable Consensus Algorithm" (Raft) - 2014
- "Dynamo: Amazon's Highly Available Key-value Store" - 2007

### Papers (Recommended)
- "Life beyond Distributed Transactions" - Helland
- "Harvest, Yield, and Scalable Tolerant Systems" - Fox & Brewer
- "CAP Twelve Years Later" - Brewer
- "MapReduce: Simplified Data Processing on Large Clusters" - Dean & Ghemawat (2004)
- "The Google File System" - Ghemawat et al. (2003)
- "Resilient Distributed Datasets" (Spark) - Zaharia et al. (2012)
- "The Log: What every software engineer should know" - Jay Kreps
- "Kafka: a Distributed Messaging System" - Kreps, Narkhede, Rao (2011)

## Exercises Overview

| Topic | Conceptual | Implementation |
|-------|------------|----------------|
| Time | Vector clock tracing | Vector clock implementation |
| Replication | Consistency analysis | - |
| Partitioning | Partitioning strategies, rebalancing | - |
| Consensus | Raft trace analysis | - |
| Batch Processing | MapReduce tracing, join strategies | - |
| Stream Processing | Kafka concepts, windowing, CDC design | - |

## Time Estimate

- Reading: 25-30 hours
- Exercises: 15-20 hours
- Total: 4-6 weeks at 10 hours/week

## Prerequisites

- Solid understanding of networking (TCP/IP)
- Database fundamentals (transactions, replication)
- Concurrent programming concepts
