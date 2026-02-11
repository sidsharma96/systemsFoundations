# Memory Virtualization

Memory virtualization creates the illusion that each process has its own private address space, providing isolation and simplifying programming while efficiently sharing physical memory.

## Learning Objectives

After completing this section, you will be able to:

1. Explain how virtual addresses are translated to physical addresses
2. Describe the role of page tables and the TLB
3. Analyze different page replacement algorithms
4. Understand segmentation and its limitations
5. Implement a basic memory allocator

## Key Concepts

### The Address Space Abstraction

```
Virtual Address Space (per process):
+-------------------+ 0xFFFFFFFF (high)
|      Stack        |  (grows down)
|        |          |
|        v          |
|                   |
|        ^          |
|        |          |
|       Heap        |  (grows up)
+-------------------+
|       BSS         |  (uninitialized data)
+-------------------+
|       Data        |  (initialized data)
+-------------------+
|       Code        |  (text segment)
+-------------------+ 0x00000000 (low)
```

### Address Translation

**Goal**: Convert virtual addresses to physical addresses transparently.

**Base and Bounds (Dynamic Relocation)**:

```
physical = base + virtual
if (physical >= base + bounds) -> trap (segfault)
```

**Segmentation**:

```
Segment = top bits of virtual address
Offset = remaining bits
physical = segment_base[segment] + offset
```

**Paging**:

```
VPN (Virtual Page Number) = virtual >> PAGE_SHIFT
Offset = virtual & PAGE_MASK
PFN (Physical Frame Number) = page_table[VPN]
physical = (PFN << PAGE_SHIFT) | offset
```

### Page Table Entry (PTE)

```
+---+---+---+---+---+---+---+---+---+-----------------------+
| G | - | D | A | - | - | U | W | P |        PFN           |
+---+---+---+---+---+---+---+---+---+-----------------------+

P (Present): Page is in physical memory
W (Write): Page is writable
U (User): User-mode accessible
A (Accessed): Page has been read
D (Dirty): Page has been written
G (Global): Don't flush from TLB on context switch
PFN: Physical Frame Number
```

### TLB (Translation Lookaside Buffer)

The TLB is a cache for address translations:

```
TLB Hit (fast path):
1. Extract VPN from virtual address
2. Look up VPN in TLB
3. If found and valid, use PFN directly
4. Total time: ~1 cycle

TLB Miss (slow path):
1. Walk page table in memory
2. Load PTE into TLB
3. Retry translation
4. Total time: ~100+ cycles
```

### Multi-Level Page Tables

Single-level page table problem: too much memory for sparse address spaces.

```
Two-Level Page Table:
Virtual Address: [PD Index | PT Index | Offset]

1. Use PD Index to find Page Table
2. Use PT Index to find PTE
3. Use PFN + Offset for physical address

Benefit: Only allocate page tables for used regions
```

### Page Replacement Policies

When physical memory is full, which page to evict?

| Policy  | Description                         | Pros                          | Cons                                   |
| ------- | ----------------------------------- | ----------------------------- | -------------------------------------- |
| FIFO    | Evict oldest page                   | Simple                        | Poor performance                       |
| Random  | Evict random page                   | Simple, no thrashing          | Unpredictable                          |
| LRU     | Evict least recently used           | Good approximation of optimal | Expensive to implement exactly         |
| Clock   | Approximate LRU with reference bits | Good balance                  | Slightly worse than LRU                |
| Optimal | Evict page used furthest in future  | Theoretical best              | Impossible (requires future knowledge) |

### Working Set Model

The **working set** is the set of pages a process actively uses during a time window.

- If working set fits in memory: few page faults
- If working set > available memory: thrashing

## OSTEP Readings

1. Chapter 13: The Abstraction: Address Spaces
2. Chapter 14: Interlude: Memory API
3. Chapter 15: Mechanism: Address Translation
4. Chapter 16: Segmentation
5. Chapter 17: Free-Space Management
6. Chapter 18: Paging: Introduction
7. Chapter 19: Paging: Faster Translations (TLBs)
8. Chapter 20: Paging: Smaller Tables
9. Chapter 21: Beyond Physical Memory: Mechanisms
10. Chapter 22: Beyond Physical Memory: Policies

## Exercises

### Conceptual Exercises

1. **[address_translation.md](./exercises/address_translation.md)**: Manual address translation practice
2. **[page_replacement.md](./exercises/page_replacement.md)**: Trace replacement algorithms

### Implementation Exercises

1. **[memory_allocator.c](./exercises/memory_allocator.c)**: Implement malloc/free
2. **[tlb_simulation.py](./exercises/tlb_simulation.py)**: TLB behavior simulation

## Key Insights

1. **Indirection power**: Virtual memory enables sharing, protection, and efficient use
2. **Locality matters**: TLB effectiveness depends on spatial/temporal locality
3. **Space-time tradeoff**: Multi-level tables save space but cost time
4. **Caching everywhere**: TLB is just one of many system caches
5. **Policy vs mechanism**: HW provides mechanism (page tables), OS provides policy (replacement)

## Common Pitfalls

1. Forgetting that page table itself is in memory (and can be paged!)
2. Confusing VPN/PFN with actual addresses
3. Not considering TLB flush cost on context switches
4. Assuming LRU is always best (it's not for scanning workloads)
