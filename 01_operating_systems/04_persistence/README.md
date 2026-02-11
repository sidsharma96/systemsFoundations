# Persistence

Persistence deals with storing data reliably across system failures. This section covers I/O devices, hard disk drives, file systems, and crash consistency mechanisms.

## Learning Objectives

After completing this section, you will be able to:

1. Explain how I/O devices interact with the CPU
2. Describe disk scheduling algorithms and their tradeoffs
3. Understand file system organization and implementation
4. Explain journaling and other crash consistency mechanisms
5. Analyze the RAID levels and their tradeoffs

## Key Concepts

### I/O Device Interaction

Three methods for CPU-device interaction:

1. **Programmed I/O (Polling)**
   - CPU repeatedly checks device status
   - Simple but wastes CPU cycles
   - Good for fast devices

2. **Interrupt-Driven I/O**
   - Device signals CPU when ready
   - CPU can do other work while waiting
   - Context switch overhead on interrupt

3. **DMA (Direct Memory Access)**
   - Device transfers data directly to/from memory
   - CPU only involved at start and end
   - Best for large transfers

### Hard Disk Drives

```
Disk Structure:
            Spindle
               |
    Track 0 ---|-------------------
    Track 1 ---|-------------------
    Track 2 ---|-------------------
               |
         Platter (rotates)

Time components:
- Seek time: Move head to correct track (0.5-15ms)
- Rotational delay: Wait for sector to rotate under head (0-8ms)
- Transfer time: Read/write data (depends on bandwidth)

Total = Seek + Rotation + Transfer
```

### Disk Scheduling Algorithms

| Algorithm | Description | Pros | Cons |
|-----------|-------------|------|------|
| FCFS | First Come First Served | Fair | Poor performance |
| SSTF | Shortest Seek Time First | Good throughput | Starvation possible |
| SCAN (Elevator) | Move in one direction, then reverse | No starvation | Favors middle tracks |
| C-SCAN | Only scan in one direction | More uniform wait times | Slightly lower throughput |

### File System Concepts

**File**: Named collection of persistent data
**Directory**: Container of files and other directories
**Inode**: Metadata structure describing a file

```
Inode Structure (simplified):
+----------------+
| Type/Mode      |  (file, directory, etc.)
| Owner/Group    |
| Size           |
| Timestamps     |
| Direct[12]     |  -> Data blocks
| Indirect       |  -> Block of pointers
| Double Indirect|  -> Block of blocks of pointers
+----------------+
```

### File System Layout

```
+-------+-------+-------+-------+-------+-------+
| Super | Inode | Data  | Inode | Data  | ...   |
| Block | Bitmap| Bitmap| Table | Region|       |
+-------+-------+-------+-------+-------+-------+

Super Block: File system metadata (size, block count, etc.)
Inode Bitmap: Which inodes are allocated
Data Bitmap: Which data blocks are allocated
Inode Table: Array of inodes
Data Region: Actual file data
```

### Crash Consistency Problem

What happens if system crashes during multi-block update?

Example: Appending to a file requires:
1. Write new data block
2. Update inode (size, block pointer)
3. Update data bitmap

Possible crash states:
- Only data written: Data lost (not linked)
- Only inode updated: Points to garbage
- Only bitmap updated: Leaked block

### Journaling (Write-Ahead Logging)

**Key insight**: Write changes to journal first, then to final locations.

```
Journal Structure:
+--------+--------+--------+--------+--------+
| TxBegin| Inode  | Bitmap | Data   | TxEnd  |
+--------+--------+--------+--------+--------+

Steps:
1. Write all updates to journal (journal write)
2. Write TxEnd to commit (journal commit)
3. Write updates to final locations (checkpoint)
4. Free journal space
```

Recovery: Replay committed transactions, discard incomplete ones.

**Journaling Modes**:
- **Data journaling**: Journal both metadata and data (safest, slowest)
- **Metadata journaling**: Journal only metadata (faster, common)
- **Ordered mode**: Write data before metadata journal (ext4 default)

### Log-Structured File Systems

**Key insight**: Treat entire disk as a log, always write sequentially.

Benefits:
- Sequential writes are fast
- Crash recovery is simple

Challenges:
- Garbage collection needed
- Reading scattered data is slow

### RAID (Redundant Array of Independent Disks)

| Level | Description | Capacity | Fault Tolerance |
|-------|-------------|----------|-----------------|
| RAID 0 | Striping | N disks | None |
| RAID 1 | Mirroring | N/2 disks | 1 disk |
| RAID 4 | Block-level parity | N-1 disks | 1 disk |
| RAID 5 | Distributed parity | N-1 disks | 1 disk |
| RAID 6 | Double parity | N-2 disks | 2 disks |
| RAID 10 | Striped mirrors | N/2 disks | 1 per mirror |

## OSTEP Readings

1. Chapter 36: I/O Devices
2. Chapter 37: Hard Disk Drives
3. Chapter 38: Redundant Arrays of Inexpensive Disks (RAIDs)
4. Chapter 39: Interlude: Files and Directories
5. Chapter 40: File System Implementation
6. Chapter 41: Locality and The Fast File System
7. Chapter 42: Crash Consistency: FSCK and Journaling
8. Chapter 43: Log-structured File Systems

## Exercises

### Conceptual Exercises

1. **[disk_scheduling.md](./exercises/disk_scheduling.md)**: Calculate seek times for different algorithms
2. **[crash_scenarios.md](./exercises/crash_scenarios.md)**: Analyze crash consistency scenarios

### Implementation Exercises

1. **[filesystem_sim.py](./exercises/filesystem_sim.py)**: Simple file system simulation

## Key Insights

1. **Disk is slow**: Design systems to minimize seeks and maximize sequential access
2. **Crash is inevitable**: Always consider what happens if power fails mid-operation
3. **Write-ahead logging**: A fundamental technique used everywhere (databases, file systems)
4. **Tradeoffs**: Every RAID level trades capacity, performance, and reliability differently
5. **Indirection**: Inodes decouple file names from file data

## Common Pitfalls

1. Assuming disk operations are atomic (they're not)
2. Not considering fsync() for durability
3. Confusing RAID with backup (RAID is not backup!)
4. Underestimating the cost of small random writes
5. Forgetting about write reordering by disk/OS
