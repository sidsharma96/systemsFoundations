# Databases

This section covers database internals: how data is stored, indexed, queried, and kept consistent. Understanding these concepts is essential for designing efficient data systems.

## Learning Objectives

By completing this section, you will understand:

1. How storage engines organize data on disk
2. B-tree and LSM-tree index structures
3. Transaction isolation levels and their implementation
4. Write-ahead logging and crash recovery
5. Query optimization basics

## Core Concepts

### Storage vs Memory

| Aspect | Memory | Disk (SSD) | Disk (HDD) |
|--------|--------|------------|------------|
| Random Read | ~100 ns | ~50 us | ~10 ms |
| Sequential Read | Fast | Fast | Fast |
| Write | Fast | Slower | Much slower |
| Persistence | No | Yes | Yes |
| Cost per GB | $$$ | $$ | $ |

**Key insight**: Random I/O is expensive. Sequential I/O is fast.

### The Two Families of Storage Engines

**B-tree based** (traditional):
- Read-optimized
- In-place updates
- Examples: PostgreSQL, MySQL InnoDB

**LSM-tree based** (log-structured):
- Write-optimized
- Append-only
- Examples: RocksDB, LevelDB, Cassandra

## Section Structure

### [01. Storage Engines](./01_storage_engines/)
- Page-based storage
- Heap files vs clustered
- Row vs column stores
- B-trees vs LSM-trees

### [02. Indexing](./02_indexing/)
- B-tree structure and operations
- LSM-tree and compaction
- Hash indexes
- Secondary indexes

### [03. Transactions](./03_transactions/)
- ACID properties
- Isolation levels
- Concurrency control (locking, MVCC)
- Distributed transactions

### [04. Recovery](./04_recovery/)
- Write-ahead logging (WAL)
- Checkpointing
- ARIES recovery algorithm
- Crash consistency

## References

### Primary Texts
- **Database Internals** - Alex Petrov
  - Excellent coverage of storage engines
  - Modern perspective on distributed databases

- **Designing Data-Intensive Applications** - Martin Kleppmann
  - Chapters 3, 7 are essential
  - Great for connecting concepts

### Supplementary
- **Architecture of a Database System** - Hellerstein et al. (paper)
- CMU 15-445 course materials (free online)

### Papers
- "The Log-Structured Merge-Tree (LSM-Tree)" - O'Neil et al.
- "ARIES: A Transaction Recovery Method" - Mohan et al.
- "A Critique of ANSI SQL Isolation Levels" - Berenson et al.

## Exercises Overview

| Topic | Conceptual | Implementation |
|-------|------------|----------------|
| Storage | Page layout analysis | - |
| Indexing | B-tree operations | B-tree implementation |
| Transactions | Isolation anomaly analysis | - |
| Recovery | WAL trace analysis | - |

## Time Estimate

- Reading: 20-25 hours
- Exercises: 15-20 hours
- Total: 4-5 weeks at 10 hours/week

## Prerequisites

- Understanding of basic data structures (trees, hash tables)
- Familiarity with SQL
- Understanding of concurrent programming basics
