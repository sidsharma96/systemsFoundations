// Custom Memory Allocator in Zig
//
// This exercise teaches the same concepts as the C malloc implementation,
// but with Zig's cleaner syntax and memory safety features.
//
// Key Concepts:
// - Heap organization with block headers
// - Free list management
// - Allocation strategies (first-fit, best-fit)
// - Fragmentation and coalescing
//
// Build: zig build-exe memory_allocator.zig
// Run:   ./memory_allocator
//
// Reference: OSTEP Chapter 17 (Free Space Management)

const std = @import("std");

// ============================================================================
// Block Header Structure
// ============================================================================
//
// Each memory block has a header that tracks:
// - size: The usable size (not including the header)
// - is_free: Whether this block is available for allocation
// - next: Pointer to next block in the free list
//
// Memory Layout:
// [Header | User Data .................]
// ^       ^
// |       |-- This is what we return to the user
// |-- This is where the block actually starts

const BlockHeader = struct {
    size: usize,
    is_free: bool,
    next: ?*BlockHeader,

    const Self = @This();

    // Get pointer to user data (right after the header)
    fn getUserData(self: *Self) *anyopaque {
        const header_ptr = @intFromPtr(self);
        const data_ptr = header_ptr + @sizeOf(BlockHeader);
        return @ptrFromInt(data_ptr);
    }

    // Get header from user data pointer
    fn fromUserData(ptr: *anyopaque) *Self {
        const data_ptr = @intFromPtr(ptr);
        const header_ptr = data_ptr - @sizeOf(BlockHeader);
        return @ptrFromInt(header_ptr);
    }
};

// ============================================================================
// Simple Heap Allocator
// ============================================================================
//
// This allocator manages a fixed-size heap using a free list.
// It demonstrates the core concepts of malloc/free.

pub const HeapAllocator = struct {
    heap: []u8,
    free_list: ?*BlockHeader,
    stats: AllocationStats,

    const Self = @This();

    pub const AllocationStats = struct {
        total_allocations: usize = 0,
        total_frees: usize = 0,
        current_allocated: usize = 0,
        peak_allocated: usize = 0,
        fragmentation_count: usize = 0,
    };

    // Alignment requirement (8 bytes for 64-bit systems)
    const ALIGNMENT = 8;

    // Minimum block size (to avoid tiny fragments)
    const MIN_BLOCK_SIZE = 16;

    // Initialize allocator with given heap memory
    pub fn init(heap_memory: []u8) Self {
        var self = Self{
            .heap = heap_memory,
            .free_list = null,
            .stats = .{},
        };

        // Create initial free block spanning entire heap
        const initial_block: *BlockHeader = @alignCast(@ptrCast(heap_memory.ptr));
        initial_block.* = .{
            .size = heap_memory.len - @sizeOf(BlockHeader),
            .is_free = true,
            .next = null,
        };
        self.free_list = initial_block;

        return self;
    }

    // ========================================================================
    // Allocation - First Fit Strategy
    // ========================================================================
    //
    // First-fit: Scan free list, use first block that's large enough.
    // Pros: Fast
    // Cons: Can cause fragmentation at the start of heap

    pub fn alloc(self: *Self, requested_size: usize) ?*anyopaque {
        if (requested_size == 0) return null;

        // Align the size
        const aligned_size = alignUp(requested_size, ALIGNMENT);
        // Total bytes needed (for reference/debugging)
        _ = aligned_size + @sizeOf(BlockHeader);

        // First-fit: find first block that fits
        var prev: ?*BlockHeader = null;
        var current = self.free_list;

        while (current) |block| {
            if (block.is_free and block.size >= aligned_size) {
                // Found a suitable block!
                return self.allocateBlock(block, prev, aligned_size);
            }
            prev = block;
            current = block.next;
        }

        // No suitable block found
        return null;
    }

    fn allocateBlock(
        self: *Self,
        block: *BlockHeader,
        prev: ?*BlockHeader,
        size: usize,
    ) *anyopaque {
        const remaining = block.size - size;

        // Split block if there's enough room for another block
        if (remaining > @sizeOf(BlockHeader) + MIN_BLOCK_SIZE) {
            self.splitBlock(block, size);
        }

        // Mark block as allocated
        block.is_free = false;

        // Remove from free list
        if (prev) |p| {
            p.next = block.next;
        } else {
            self.free_list = block.next;
        }
        block.next = null;

        // Update stats
        self.stats.total_allocations += 1;
        self.stats.current_allocated += block.size;
        if (self.stats.current_allocated > self.stats.peak_allocated) {
            self.stats.peak_allocated = self.stats.current_allocated;
        }

        return block.getUserData();
    }

    // ========================================================================
    // Block Splitting
    // ========================================================================
    //
    // When we allocate from a large block, split it to avoid wasting space.
    //
    // Before: [Header | ...... large free space ......]
    // After:  [Header | used] [Header | remaining free]

    fn splitBlock(self: *Self, block: *BlockHeader, size: usize) void {
        // Calculate where new block starts
        const block_addr = @intFromPtr(block);
        const new_block_addr = block_addr + @sizeOf(BlockHeader) + size;
        const new_block: *BlockHeader = @ptrFromInt(new_block_addr);

        // Initialize new block
        new_block.* = .{
            .size = block.size - size - @sizeOf(BlockHeader),
            .is_free = true,
            .next = block.next,
        };

        // Update original block
        block.size = size;
        block.next = new_block;

        // Add new block to free list
        new_block.next = self.free_list;
        self.free_list = new_block;

        self.stats.fragmentation_count += 1;
    }

    // ========================================================================
    // Free
    // ========================================================================
    //
    // Mark block as free and add to free list.
    // Coalesce with adjacent free blocks to reduce fragmentation.

    pub fn free(self: *Self, ptr: ?*anyopaque) void {
        if (ptr == null) return;

        const block = BlockHeader.fromUserData(ptr.?);

        // Safety check: is this a valid block?
        if (!self.isValidBlock(block)) {
            std.debug.print("ERROR: Invalid free! Pointer not from this heap.\n", .{});
            return;
        }

        // Safety check: double free
        if (block.is_free) {
            std.debug.print("ERROR: Double free detected!\n", .{});
            return;
        }

        // Mark as free
        block.is_free = true;

        // Update stats
        self.stats.total_frees += 1;
        self.stats.current_allocated -= block.size;

        // Add to free list
        block.next = self.free_list;
        self.free_list = block;

        // Coalesce adjacent free blocks
        self.coalesce();
    }

    fn isValidBlock(self: *Self, block: *BlockHeader) bool {
        const block_addr = @intFromPtr(block);
        const heap_start = @intFromPtr(self.heap.ptr);
        const heap_end = heap_start + self.heap.len;
        return block_addr >= heap_start and block_addr < heap_end;
    }

    // ========================================================================
    // Coalescing
    // ========================================================================
    //
    // Merge adjacent free blocks to reduce fragmentation.
    // This is simplified - only merges blocks that are physically adjacent.

    fn coalesce(self: *Self) void {
        var current = self.free_list;

        while (current) |block| {
            if (block.is_free) {
                // Check if next physical block is also free
                const next_addr = @intFromPtr(block) + @sizeOf(BlockHeader) + block.size;
                const heap_end = @intFromPtr(self.heap.ptr) + self.heap.len;

                if (next_addr < heap_end) {
                    const next_block: *BlockHeader = @ptrFromInt(next_addr);

                    if (next_block.is_free) {
                        // Merge: absorb next block into current
                        block.size += @sizeOf(BlockHeader) + next_block.size;

                        // Remove next_block from free list
                        self.removeFromFreeList(next_block);

                        // Don't advance - check for more coalescing
                        continue;
                    }
                }
            }
            current = block.next;
        }
    }

    fn removeFromFreeList(self: *Self, target: *BlockHeader) void {
        if (self.free_list == target) {
            self.free_list = target.next;
            return;
        }

        var current = self.free_list;
        while (current) |block| {
            if (block.next == target) {
                block.next = target.next;
                return;
            }
            current = block.next;
        }
    }

    // ========================================================================
    // Debugging: Heap Dump
    // ========================================================================

    pub fn dumpHeap(self: *Self) void {
        std.debug.print("\n=== Heap Dump ===\n", .{});
        std.debug.print("Heap: {*} - {*} ({} bytes)\n", .{
            self.heap.ptr,
            self.heap.ptr + self.heap.len,
            self.heap.len,
        });

        var addr = @intFromPtr(self.heap.ptr);
        const heap_end = addr + self.heap.len;
        var block_num: usize = 0;

        while (addr < heap_end) {
            const block: *BlockHeader = @ptrFromInt(addr);
            const status = if (block.is_free) "FREE" else "USED";

            std.debug.print("  Block {}: addr={x}, size={}, status={s}\n", .{
                block_num,
                addr,
                block.size,
                status,
            });

            addr += @sizeOf(BlockHeader) + block.size;
            block_num += 1;

            if (block_num > 100) {
                std.debug.print("  (stopping - too many blocks)\n", .{});
                break;
            }
        }

        std.debug.print("\nStats:\n", .{});
        std.debug.print("  Total allocations: {}\n", .{self.stats.total_allocations});
        std.debug.print("  Total frees: {}\n", .{self.stats.total_frees});
        std.debug.print("  Current allocated: {} bytes\n", .{self.stats.current_allocated});
        std.debug.print("  Peak allocated: {} bytes\n", .{self.stats.peak_allocated});
        std.debug.print("================\n\n", .{});
    }

    // Helper: align up to given alignment
    fn alignUp(size: usize, alignment: usize) usize {
        return (size + alignment - 1) & ~(alignment - 1);
    }
};

// ============================================================================
// TODO: Best-Fit Allocator
// ============================================================================
//
// Exercise: Implement best-fit allocation strategy.
// Best-fit: Scan ALL free blocks, use the smallest one that fits.
// Pros: Minimizes wasted space
// Cons: Slower, can create tiny unusable fragments

pub fn allocBestFit(self: *HeapAllocator, requested_size: usize) ?*anyopaque {
    _ = self;
    _ = requested_size;
    // TODO: Implement best-fit
    // 1. Scan all free blocks
    // 2. Find the smallest one that fits
    // 3. Allocate from it
    @panic("TODO: Implement best-fit allocation");
}

// ============================================================================
// TODO: Realloc
// ============================================================================
//
// Exercise: Implement realloc.
// realloc changes the size of an existing allocation.
// - If new size fits in current block, just return
// - If not, allocate new block, copy data, free old

pub fn realloc(
    self: *HeapAllocator,
    ptr: ?*anyopaque,
    new_size: usize,
) ?*anyopaque {
    _ = self;
    _ = ptr;
    _ = new_size;
    // TODO: Implement realloc
    @panic("TODO: Implement realloc");
}

// ============================================================================
// Tests
// ============================================================================

fn testBasicAllocation(allocator: *HeapAllocator) !void {
    std.debug.print("\n=== Test: Basic Allocation ===\n", .{});

    const ptr1 = allocator.alloc(100);
    std.debug.print("Allocated 100 bytes at {?}\n", .{ptr1});

    const ptr2 = allocator.alloc(200);
    std.debug.print("Allocated 200 bytes at {?}\n", .{ptr2});

    const ptr3 = allocator.alloc(50);
    std.debug.print("Allocated 50 bytes at {?}\n", .{ptr3});

    allocator.dumpHeap();

    // Free middle allocation
    std.debug.print("Freeing ptr2 (200 bytes)...\n", .{});
    allocator.free(ptr2);

    allocator.dumpHeap();

    // Allocate something that fits in the freed space
    const ptr4 = allocator.alloc(150);
    std.debug.print("Allocated 150 bytes at {?} (should reuse freed space)\n", .{ptr4});

    allocator.dumpHeap();

    // Clean up
    allocator.free(ptr1);
    allocator.free(ptr3);
    allocator.free(ptr4);

    std.debug.print("All freed!\n", .{});
    allocator.dumpHeap();
}

fn testCoalescing(allocator: *HeapAllocator) !void {
    std.debug.print("\n=== Test: Coalescing ===\n", .{});

    // Allocate three adjacent blocks
    const ptr1 = allocator.alloc(100);
    const ptr2 = allocator.alloc(100);
    const ptr3 = allocator.alloc(100);

    std.debug.print("Allocated 3 blocks of 100 bytes each\n", .{});
    allocator.dumpHeap();

    // Free them in order (should coalesce)
    std.debug.print("Freeing all three blocks...\n", .{});
    allocator.free(ptr1);
    allocator.free(ptr2);
    allocator.free(ptr3);

    std.debug.print("After freeing (should be coalesced):\n", .{});
    allocator.dumpHeap();
}

fn testFragmentation(allocator: *HeapAllocator) !void {
    std.debug.print("\n=== Test: Fragmentation ===\n", .{});

    // Allocate many small blocks
    var ptrs: [10]?*anyopaque = undefined;
    for (&ptrs, 0..) |*ptr, i| {
        ptr.* = allocator.alloc(32);
        _ = i;
    }

    std.debug.print("Allocated 10 blocks of 32 bytes each\n", .{});

    // Free every other one (creates fragmentation)
    var i: usize = 0;
    while (i < 10) : (i += 2) {
        allocator.free(ptrs[i]);
        ptrs[i] = null;
    }

    std.debug.print("Freed every other block (fragmented):\n", .{});
    allocator.dumpHeap();

    // Try to allocate a large block (may fail due to fragmentation!)
    const big = allocator.alloc(200);
    if (big) |_| {
        std.debug.print("Large allocation succeeded (got lucky or had space)\n", .{});
    } else {
        std.debug.print("Large allocation failed (fragmentation!)\n", .{});
    }

    // Clean up remaining allocations
    for (&ptrs) |*ptr| {
        allocator.free(ptr.*);
    }
}

// ============================================================================
// Main
// ============================================================================

pub fn main() !void {
    std.debug.print("=============================================\n", .{});
    std.debug.print("  Memory Allocator Exercises (Zig)\n", .{});
    std.debug.print("=============================================\n", .{});

    // Create a 4KB heap
    var heap_memory: [4096]u8 = undefined;
    var allocator = HeapAllocator.init(&heap_memory);

    std.debug.print("Heap initialized: {} bytes\n", .{heap_memory.len});
    std.debug.print("Block header size: {} bytes\n", .{@sizeOf(BlockHeader)});

    // Run tests
    try testBasicAllocation(&allocator);

    // Reset for next test
    allocator = HeapAllocator.init(&heap_memory);
    try testCoalescing(&allocator);

    // Reset for next test
    allocator = HeapAllocator.init(&heap_memory);
    try testFragmentation(&allocator);

    std.debug.print("\n=== All tests completed! ===\n", .{});
}
