# Exercise: Address Translation

## Objective
Practice translating virtual addresses to physical addresses using different mechanisms.

## Exercise 1: Base and Bounds

A process has:
- Base register: 16KB (16384)
- Bounds register: 4KB (4096)
- Virtual address space: 0 to 4KB

**Translate these virtual addresses**:

| Virtual Address | Physical Address | Valid? |
|-----------------|------------------|--------|
| 0 | | |
| 1024 | | |
| 4000 | | |
| 4096 | | |
| 5000 | | |

**Formula**: `physical = base + virtual` (if virtual < bounds)

## Exercise 2: Segmentation

A process has three segments:

| Segment | Base | Size | Grows |
|---------|------|------|-------|
| Code (00) | 32KB | 2KB | Positive |
| Heap (01) | 34KB | 3KB | Positive |
| Stack (11) | 28KB | 2KB | Negative |

Virtual address format: `[2-bit segment][12-bit offset]`
Total address space: 16KB (14 bits)

**Translate these virtual addresses**:

1. Virtual: 0x0100 (code segment, offset 256)
   - Segment: ___
   - Offset: ___
   - Physical: ___

2. Virtual: 0x1800 (heap segment, offset 2048)
   - Segment: ___
   - Offset: ___
   - Physical: ___

3. Virtual: 0x3C00 (stack segment, offset 1024)
   - Segment: ___
   - Direction: ___
   - Physical: ___

**Stack calculation** (negative growth):
```
max_offset = segment_size
actual_offset = max_offset - (max_possible_offset - virtual_offset)
physical = base + actual_offset
```

## Exercise 3: Single-Level Paging

Configuration:
- Virtual address: 16 bits
- Page size: 256 bytes (2^8)
- Physical memory: 32KB

**Questions**:
1. How many bits for the offset? ___
2. How many bits for the VPN? ___
3. How many virtual pages? ___
4. How many physical frames? ___

**Page Table**:
| VPN | PFN | Valid | Protection |
|-----|-----|-------|------------|
| 0 | 10 | 1 | RX |
| 1 | 5 | 1 | RW |
| 2 | - | 0 | - |
| 3 | 20 | 1 | RX |
| ... | | | |

**Translate**:

1. Virtual: 0x0150
   - VPN: 0x01, Offset: 0x50
   - PFN from table: ___
   - Physical: ___

2. Virtual: 0x0364
   - VPN: ___, Offset: ___
   - PFN from table: ___
   - Physical: ___

3. Virtual: 0x0201
   - VPN: ___, Offset: ___
   - Result: ___ (hint: check valid bit)

## Exercise 4: Two-Level Paging

Configuration:
- Virtual address: 32 bits
- Page size: 4KB (2^12)
- Page Table Entry size: 4 bytes
- PTE per page: 1024 (4KB / 4 bytes)

**Address breakdown**:
```
[10-bit PD Index][10-bit PT Index][12-bit Offset]
```

**Given**:
- Page Directory at physical address 0x1000
- PD[0] points to PT at 0x5000
- PD[1] points to PT at 0x6000

**Page Table at 0x5000**:
| Index | PFN | Valid |
|-------|-----|-------|
| 0 | 100 | 1 |
| 1 | 200 | 1 |
| ... | | |

**Page Table at 0x6000**:
| Index | PFN | Valid |
|-------|-----|-------|
| 0 | 300 | 1 |
| 1 | 400 | 1 |
| ... | | |

**Translate virtual address 0x00401234**:
1. Binary: 0000 0000 0100 0000 0001 0010 0011 0100
2. PD Index (bits 22-31): ___
3. PT Index (bits 12-21): ___
4. Offset (bits 0-11): ___
5. Which Page Directory entry? ___
6. Which Page Table? ___
7. Which PTE in that table? ___
8. Final physical address: ___

## Exercise 5: TLB Behavior

**TLB State** (4 entries, fully associative):
| Valid | VPN | PFN | Dirty | Ref |
|-------|-----|-----|-------|-----|
| 1 | 5 | 100 | 0 | 1 |
| 1 | 7 | 200 | 1 | 0 |
| 0 | - | - | - | - |
| 1 | 10 | 300 | 0 | 1 |

**Memory Access Sequence**:
For each access, determine if it's a TLB hit or miss, and the resulting state.

1. Read from VPN 5
   - Hit/Miss: ___
   - Action: ___

2. Write to VPN 7
   - Hit/Miss: ___
   - Action: ___

3. Read from VPN 8 (maps to PFN 150 in page table)
   - Hit/Miss: ___
   - Action: ___
   - New TLB state?

4. Read from VPN 5
   - Hit/Miss: ___

5. Context switch occurs
   - What happens to TLB? ___
   - Why is this expensive? ___

## Exercise 6: Page Table Size Calculation

**Scenario**: 64-bit virtual address space, 4KB pages, 8-byte PTEs

1. How many bits for offset? ___
2. How many bits for VPN? ___
3. How many PTEs needed for full address space? ___
4. Size of single-level page table? ___

**Why is this problematic?**

**With 4-level page tables** (like x86-64):
- 9 bits per level (4 levels)
- 12 bits for offset
- 16 bits unused (canonical addresses)

Calculate:
1. Entries per page table page: ___
2. Maximum pages addressable: ___
3. Minimum page tables for a small process (1 page of code): ___

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1: Base and Bounds
| Virtual | Physical | Valid? |
|---------|----------|--------|
| 0 | 16384 | Yes |
| 1024 | 17408 | Yes |
| 4000 | 20384 | Yes |
| 4096 | - | No (= bounds) |
| 5000 | - | No (> bounds) |

### Exercise 2: Segmentation
1. 0x0100: Segment=00 (code), Offset=256, Physical=32KB+256=33024
2. 0x1800: Segment=01 (heap), Offset=2048, Physical=34KB+2048=36864
3. 0x3C00: Segment=11 (stack), Offset=1024
   - Stack grows negative, max offset = 4095
   - Negative offset = 4095 - 1024 = 3071
   - Physical = 28KB - (2KB - (4KB - 1024)) = ...
   (Stack addressing is tricky - see OSTEP Chapter 16)

### Exercise 3: Single-Level Paging
- Offset bits: 8 (256 = 2^8)
- VPN bits: 16 - 8 = 8
- Virtual pages: 256
- Physical frames: 32KB / 256 = 128

1. 0x0150: VPN=1, Offset=0x50, PFN=5, Physical=0x0550
2. 0x0364: VPN=3, Offset=0x64, PFN=20, Physical=0x1464
3. 0x0201: VPN=2, Invalid - PAGE FAULT!

### Exercise 4: Two-Level Paging
0x00401234:
- Binary: 0000 0000 0100 0000 0001 0010 0011 0100
- PD Index: 1 (bits 22-31 = 0000000001)
- PT Index: 1 (bits 12-21 = 0000000001)
- Offset: 0x234 (bits 0-11)
- PD[1] -> PT at 0x6000
- PT[1] -> PFN 400
- Physical: 400 * 4096 + 0x234 = 0x190234

### Exercise 5: TLB
1. VPN 5: HIT, update Ref=1
2. VPN 7: HIT, update Dirty=1
3. VPN 8: MISS, load into empty slot, Ref=1
4. VPN 5: HIT
5. Context switch: TLB flushed (or ASIDs used)
   - Expensive because next process starts with empty TLB

### Exercise 6: Page Table Size
- Offset: 12 bits (4KB = 2^12)
- VPN: 64 - 12 = 52 bits
- PTEs: 2^52
- Size: 2^52 * 8 = 2^55 bytes = 32 PB (petabytes!)

4-level page tables:
- Entries per page: 4KB / 8 = 512 = 2^9
- Max pages: 2^(9*4) = 2^36 pages
- Small process: 4 page tables minimum (one at each level)

</details>
