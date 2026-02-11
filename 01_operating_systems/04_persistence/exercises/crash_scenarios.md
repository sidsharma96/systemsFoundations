# Exercise: Crash Consistency Scenarios

## Objective
Understand the crash consistency problem and how journaling solves it.

## Background

File system operations often require multiple writes:
- Creating a file: write inode, write directory entry, update bitmap
- Appending data: write data block, update inode, update bitmap
- Deleting a file: remove directory entry, clear inode, update bitmap

A crash can occur between any of these writes, leaving the file system inconsistent.

## Exercise 1: Identify Inconsistencies

### Scenario: Appending to a File

To append data to an existing file, we must:
1. Write new data block (D)
2. Update inode to point to new block and update size (I)
3. Update data bitmap to mark block as used (B)

**For each crash scenario, describe the inconsistency:**

| Crash After | D | I | B | Inconsistency |
|-------------|---|---|---|---------------|
| None | - | - | - | No crash, consistent |
| D only | Y | - | - | ? |
| I only | - | Y | - | ? |
| B only | - | - | Y | ? |
| D, I | Y | Y | - | ? |
| D, B | Y | - | Y | ? |
| I, B | - | Y | Y | ? |

**Questions:**
1. Which scenarios cause data loss?
2. Which scenarios cause file system corruption?
3. Which scenarios cause space leaks?

### Your Answers
```
D only: _________________________________
I only: _________________________________
B only: _________________________________
D, I:   _________________________________
D, B:   _________________________________
I, B:   _________________________________
```

## Exercise 2: File Creation Crash

Creating a new file "foo.txt" requires:
1. Allocate and initialize inode (I)
2. Add entry to parent directory (Dir)
3. Update inode bitmap (IB)
4. Update data bitmap if directory grew (DB)

**Analyze these crash scenarios:**

1. Only inode allocated (I written):
   - Is the inode reachable?
   - What happens on next mount?

2. Inode and directory updated (I, Dir written):
   - Is the inode bitmap correct?
   - What happens if we try to allocate another inode?

3. Directory and bitmaps updated (Dir, IB, DB written):
   - What does the inode contain?
   - What happens when we read foo.txt?

## Exercise 3: File Deletion Analysis

Deleting a file requires:
1. Remove directory entry (Dir)
2. Clear inode (I)
3. Update inode bitmap (IB)
4. Update data bitmap for all data blocks (DB)

**Scenario**: Crash after only removing directory entry

**Questions:**
1. Can you access the file by name?
2. Is the inode still allocated according to bitmap?
3. Are the data blocks still allocated?
4. What would fsck detect and fix?

## Exercise 4: Journaling Trace

Given this journaling sequence:
```
Time 1: Write journal block: TxBegin (TxID=7)
Time 2: Write journal block: Inode 42 (new data)
Time 3: Write journal block: Data bitmap (new data)
Time 4: Write journal block: TxEnd (TxID=7)
Time 5: Write final location: Inode 42
Time 6: Write final location: Data bitmap
Time 7: Free journal blocks for TxID=7
```

**For each crash point, describe recovery:**

| Crash After | Recovery Action |
|-------------|-----------------|
| Time 1 | ? |
| Time 2 | ? |
| Time 3 | ? |
| Time 4 | ? |
| Time 5 | ? |
| Time 6 | ? |

## Exercise 5: Metadata vs Data Journaling

**Scenario**: Application writes 1MB of data to a file.

**With data journaling:**
1. Write 1MB data to journal
2. Write metadata to journal
3. Write TxEnd
4. Write 1MB data to final location
5. Write metadata to final location

**With metadata journaling (ordered mode):**
1. Write 1MB data to final location
2. Write metadata to journal
3. Write TxEnd
4. Write metadata to final location

**Questions:**
1. How much data is written in each mode?
2. Why is metadata-only journaling faster?
3. What could go wrong with metadata-only journaling if we don't use ordered mode?
4. Why is ordered mode the default in ext4?

## Exercise 6: Rename Atomicity

The rename() system call should be atomic. Renaming "old.txt" to "new.txt":
1. Add "new.txt" entry pointing to inode
2. Remove "old.txt" entry

**Without journaling, what could go wrong?**

| Crash After | State |
|-------------|-------|
| Step 1 only | ? |
| Between 1 and 2 | ? |
| Step 2 only | ? |

**How does journaling make this atomic?**

## Exercise 7: fsck Analysis

The fsck (file system check) utility detects and repairs inconsistencies.

**For each inconsistency, describe what fsck would do:**

1. **Inode bitmap shows free, but directory references it**
   - Detection: ?
   - Repair: ?

2. **Data bitmap shows used, but no inode references the block**
   - Detection: ?
   - Repair: ?

3. **Link count in inode doesn't match directory references**
   - Detection: ?
   - Repair: ?

4. **Two directory entries point to same inode, but link count is 1**
   - Detection: ?
   - Repair: ?

## Exercise 8: Write Ordering

Modern systems can reorder writes for performance. Consider:

```c
write(fd, data, size);   // Write A
fsync(fd);               // Barrier
write(fd, more_data, size); // Write B
```

**Questions:**
1. Can Write B reach disk before Write A without the fsync?
2. Where can reordering occur? (application, OS, disk controller, disk)
3. What does fsync() guarantee?
4. Why is write ordering important for journaling?

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1 Solutions

| Crash After | Inconsistency |
|-------------|---------------|
| D only | Data written but lost (no reference), eventually overwritten |
| I only | Inode points to uninitialized/old data - CORRUPTION |
| B only | Block marked used but not referenced - space leak |
| D, I | Bitmap doesn't know block is used - block could be reused - CORRUPTION |
| D, B | Data written, space reserved, but inode doesn't point to it - data lost, space leak |
| I, B | Inode references old/garbage data - CORRUPTION |

### Exercise 3 Solution

After removing only directory entry:
- Cannot access file by name (correct - file was "deleted")
- Inode still shows allocated in bitmap
- Data blocks still show allocated in bitmap
- fsck would find "orphan inode" - inode with no directory reference
- fsck repair: Move to lost+found directory

### Exercise 4 Solutions

| Crash After | Recovery Action |
|-------------|-----------------|
| Time 1 | Incomplete transaction, discard |
| Time 2 | Incomplete transaction, discard |
| Time 3 | Incomplete transaction, discard |
| Time 4 | Complete transaction, REPLAY to final locations |
| Time 5 | Complete transaction, replay (inode already done, bitmap needed) |
| Time 6 | Transaction complete and checkpointed, nothing to do |

### Exercise 5 Solutions

1. Data journaling: 2MB written (1MB to journal + 1MB to final)
   Metadata journaling: 1MB+ written (1MB to final + small metadata to journal)

2. Metadata-only is faster because:
   - Writes data only once (not twice)
   - Journal stays small, better cache utilization

3. Without ordered mode: Metadata could be journaled before data is written.
   On crash, metadata points to unwritten/garbage data blocks.

4. Ordered mode ensures data blocks are written before metadata is journaled,
   maintaining data integrity without the cost of data journaling.

### Exercise 6 Solutions

| Crash After | State |
|-------------|-------|
| Step 1 only | BOTH names exist pointing to same file |
| Between 1 and 2 | Same as above |
| Step 2 only | NEITHER name exists - file data is orphaned |

Journaling solution:
- Journal both directory operations
- After TxEnd, both complete atomically during recovery
- Result: Either rename completes fully or not at all

### Exercise 7 Solutions

1. **Inode bitmap free, directory references it**
   - Detection: Scan directories, compare with bitmap
   - Repair: Mark inode as allocated in bitmap

2. **Data block used in bitmap, unreferenced**
   - Detection: Walk all inodes, track referenced blocks
   - Repair: Mark block as free (potential data loss if actually used)

3. **Link count mismatch**
   - Detection: Count directory references, compare with inode
   - Repair: Update link count to match references

4. **Two references, link count is 1**
   - Detection: Same as #3
   - Repair: Update link count to 2

</details>
