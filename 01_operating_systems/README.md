# Operating Systems

This section covers the fundamental concepts of operating systems, following the structure of OSTEP (Operating Systems: Three Easy Pieces).

## Learning Objectives

By completing this section, you will understand:

1. How the OS virtualizes the CPU through process abstraction and scheduling
2. How virtual memory provides isolation and efficient memory utilization
3. How concurrency primitives enable safe multi-threaded programming
4. How file systems provide persistent, reliable storage

## Core Concepts

### The Three Pillars

1. **Virtualization**: Making each program believe it has exclusive access to CPU and memory
2. **Concurrency**: Coordinating multiple threads of execution
3. **Persistence**: Storing data reliably across system failures

### Key Abstractions

| Abstraction   | Physical Resource | Key Mechanisms             |
| ------------- | ----------------- | -------------------------- |
| Process       | CPU               | Context switch, scheduling |
| Address Space | Memory            | Paging, TLB, page tables   |
| Thread        | Execution         | Locks, condition variables |
| File          | Disk              | File system, journaling    |

## Section Structure

### [01. Processes](./01_processes/)

- Process abstraction and lifecycle
- Process API (fork, exec, wait)
- Limited direct execution
- CPU scheduling algorithms (FIFO, SJF, RR, MLFQ)

### [02. Memory](./02_memory/)

- Address spaces and memory virtualization
- Segmentation and its limitations
- Paging and page tables
- TLB and page replacement policies

### [03. Concurrency](./03_concurrency/)

- Threads and thread API
- Locks and their implementation
- Condition variables
- Semaphores and classic problems

### [04. Persistence](./04_persistence/)

- I/O devices and drivers
- Hard disk drives and scheduling
- File system implementation
- Crash consistency and journaling

## References

### Primary Text

- **OSTEP** (Operating Systems: Three Easy Pieces)
  - Free online: <https://pages.cs.wisc.edu/~remzi/OSTEP/>
  - Chapters 4-47 cover all topics in this section

### Supplementary

- **Modern Operating Systems** - Tanenbaum
- **Operating System Concepts** - Silberschatz, Galvin, Gagne
- **Linux Kernel Development** - Robert Love

### Papers

- "Scheduler Activations: Effective Kernel Support for the User-Level Management of Parallelism" - Anderson et al.
- "The Performance of Spin Lock Alternatives for Shared-Memory Multiprocessors" - Anderson
- "A Fast File System for UNIX" - McKusick et al.

## Exercises Overview

| Topic       | Conceptual                 | Implementation          |
| ----------- | -------------------------- | ----------------------- |
| Processes   | Process lifecycle analysis | Scheduler simulation    |
| Memory      | Address translation        | Memory allocator        |
| Concurrency | Race condition analysis    | Lock implementations    |
| Persistence | File system analysis       | Log-structured concepts |

## Time Estimate

- Reading: 20-25 hours
- Exercises: 15-20 hours
- Total: 4-6 weeks at 10 hours/week

## Prerequisites

- C programming proficiency
- Basic understanding of computer architecture
- Familiarity with Unix/Linux shell
