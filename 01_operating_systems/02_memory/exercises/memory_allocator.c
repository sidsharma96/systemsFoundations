/*
 * Memory Allocator Implementation
 *
 * Implement a simple memory allocator to understand how malloc/free work.
 *
 * OSTEP Reference: Chapter 17 (Free-Space Management)
 *
 * This exercise implements:
 * 1. First-fit allocation
 * 2. Free list management
 * 3. Coalescing of adjacent free blocks
 *
 * Compile: gcc -Wall -g -o allocator memory_allocator.c
 * Run: ./allocator
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <assert.h>

/* Configuration */
#define HEAP_SIZE 4096
#define ALIGNMENT 8
#define MIN_BLOCK_SIZE 16

/* Block header structure */
typedef struct block_header {
    size_t size;              /* Size of the data area (not including header) */
    int is_free;              /* 1 if free, 0 if allocated */
    struct block_header *next; /* Next block in free list (only used when free) */
} block_header_t;

#define HEADER_SIZE sizeof(block_header_t)

/* Global heap */
static char heap[HEAP_SIZE];
static block_header_t *free_list = NULL;
static int initialized = 0;

/* Align size to ALIGNMENT boundary */
static size_t align_size(size_t size) {
    return (size + ALIGNMENT - 1) & ~(ALIGNMENT - 1);
}

/* Initialize the allocator */
void allocator_init(void) {
    if (initialized) return;

    /* Create one big free block spanning the entire heap */
    free_list = (block_header_t *)heap;
    free_list->size = HEAP_SIZE - HEADER_SIZE;
    free_list->is_free = 1;
    free_list->next = NULL;

    initialized = 1;
    printf("Allocator initialized: heap=%p, size=%zu\n",
           (void *)heap, free_list->size);
}

/*
 * Find a free block using first-fit strategy.
 *
 * TODO Exercise 1: Implement best-fit as an alternative.
 * Compare fragmentation between first-fit and best-fit.
 */
static block_header_t *find_free_block(size_t size) {
    block_header_t *current = free_list;

    while (current != NULL) {
        if (current->is_free && current->size >= size) {
            return current;
        }
        current = current->next;
    }
    return NULL; /* No suitable block found */
}

/*
 * Split a block if it's larger than needed.
 *
 * Before split:
 * +--------+---------------------------+
 * | Header |       Data Area           |
 * +--------+---------------------------+
 *
 * After split (if remaining space is sufficient):
 * +--------+----------+--------+-------+
 * | Header | Alloc'd  | Header | Free  |
 * +--------+----------+--------+-------+
 */
static void split_block(block_header_t *block, size_t size) {
    size_t remaining = block->size - size - HEADER_SIZE;

    if (remaining >= MIN_BLOCK_SIZE) {
        /* Create new block from remaining space */
        block_header_t *new_block = (block_header_t *)((char *)block + HEADER_SIZE + size);
        new_block->size = remaining;
        new_block->is_free = 1;
        new_block->next = block->next;

        /* Update original block */
        block->size = size;
        block->next = new_block;
    }
}

/*
 * Allocate memory.
 *
 * Returns pointer to usable memory (after header).
 */
void *my_malloc(size_t size) {
    if (!initialized) {
        allocator_init();
    }

    if (size == 0) {
        return NULL;
    }

    /* Align the size */
    size = align_size(size);
    if (size < MIN_BLOCK_SIZE - HEADER_SIZE) {
        size = MIN_BLOCK_SIZE - HEADER_SIZE;
    }

    /* Find a suitable free block */
    block_header_t *block = find_free_block(size);

    if (block == NULL) {
        printf("my_malloc: Out of memory! Requested %zu bytes\n", size);
        return NULL;
    }

    /* Split the block if it's too large */
    split_block(block, size);

    /* Mark as allocated */
    block->is_free = 0;

    /* Return pointer to data area (after header) */
    return (void *)((char *)block + HEADER_SIZE);
}

/*
 * Coalesce adjacent free blocks.
 *
 * TODO Exercise 2: Implement this function.
 *
 * Walk through the heap and merge adjacent free blocks.
 * This prevents fragmentation from accumulating.
 */
static void coalesce(void) {
    /* Start from the beginning of the heap */
    block_header_t *current = (block_header_t *)heap;
    char *heap_end = heap + HEAP_SIZE;

    while ((char *)current < heap_end) {
        if (current->is_free) {
            /* Look at the next block */
            block_header_t *next = (block_header_t *)((char *)current + HEADER_SIZE + current->size);

            if ((char *)next < heap_end && next->is_free) {
                /* Merge with next block */
                current->size += HEADER_SIZE + next->size;
                current->next = next->next;
                /* Don't advance - check if we can merge more */
                continue;
            }
        }

        /* Move to next block */
        current = (block_header_t *)((char *)current + HEADER_SIZE + current->size);
    }
}

/*
 * Free memory.
 */
void my_free(void *ptr) {
    if (ptr == NULL) {
        return;
    }

    /* Get the block header */
    block_header_t *block = (block_header_t *)((char *)ptr - HEADER_SIZE);

    /* Validate the pointer is within our heap */
    if ((char *)block < heap || (char *)block >= heap + HEAP_SIZE) {
        printf("my_free: Invalid pointer %p (outside heap)\n", ptr);
        return;
    }

    if (block->is_free) {
        printf("my_free: Double free detected at %p\n", ptr);
        return;
    }

    /* Mark as free */
    block->is_free = 1;

    /* Coalesce adjacent free blocks */
    coalesce();
}

/*
 * Print the current state of the heap for debugging.
 */
void heap_dump(void) {
    printf("\n=== Heap Dump ===\n");
    printf("Heap: %p to %p (%d bytes)\n", (void *)heap, (void *)(heap + HEAP_SIZE), HEAP_SIZE);

    block_header_t *current = (block_header_t *)heap;
    char *heap_end = heap + HEAP_SIZE;
    int block_num = 0;

    while ((char *)current < heap_end) {
        printf("Block %d: addr=%p, size=%zu, %s\n",
               block_num,
               (void *)current,
               current->size,
               current->is_free ? "FREE" : "ALLOCATED");

        current = (block_header_t *)((char *)current + HEADER_SIZE + current->size);
        block_num++;
    }
    printf("=================\n\n");
}

/*
 * Calculate heap statistics.
 */
void heap_stats(void) {
    size_t total_free = 0;
    size_t total_allocated = 0;
    int free_blocks = 0;
    int allocated_blocks = 0;
    size_t largest_free = 0;

    block_header_t *current = (block_header_t *)heap;
    char *heap_end = heap + HEAP_SIZE;

    while ((char *)current < heap_end) {
        if (current->is_free) {
            total_free += current->size;
            free_blocks++;
            if (current->size > largest_free) {
                largest_free = current->size;
            }
        } else {
            total_allocated += current->size;
            allocated_blocks++;
        }
        current = (block_header_t *)((char *)current + HEADER_SIZE + current->size);
    }

    printf("=== Heap Statistics ===\n");
    printf("Allocated: %zu bytes in %d blocks\n", total_allocated, allocated_blocks);
    printf("Free: %zu bytes in %d blocks\n", total_free, free_blocks);
    printf("Largest free block: %zu bytes\n", largest_free);
    printf("Fragmentation: %d free blocks\n", free_blocks);
    printf("========================\n\n");
}


/* ========== Test Cases ========== */

void test_basic_allocation(void) {
    printf("\n>>> Test: Basic Allocation\n");
    allocator_init();

    void *p1 = my_malloc(100);
    printf("Allocated 100 bytes at %p\n", p1);
    assert(p1 != NULL);

    void *p2 = my_malloc(200);
    printf("Allocated 200 bytes at %p\n", p2);
    assert(p2 != NULL);

    heap_dump();

    my_free(p1);
    printf("Freed first allocation\n");

    heap_dump();

    my_free(p2);
    printf("Freed second allocation\n");

    heap_dump();
    printf("Test passed!\n");
}

void test_coalescing(void) {
    printf("\n>>> Test: Coalescing\n");
    allocator_init();

    void *p1 = my_malloc(100);
    void *p2 = my_malloc(100);
    void *p3 = my_malloc(100);

    printf("Allocated three 100-byte blocks\n");
    heap_dump();

    my_free(p1);
    my_free(p3);
    printf("Freed first and third (leaving hole)\n");
    heap_dump();

    my_free(p2);
    printf("Freed middle - should coalesce all three\n");
    heap_dump();

    heap_stats();
    printf("Test passed!\n");
}

void test_fragmentation(void) {
    printf("\n>>> Test: Fragmentation\n");
    allocator_init();

    /* Allocate many small blocks */
    void *blocks[20];
    for (int i = 0; i < 20; i++) {
        blocks[i] = my_malloc(50);
    }

    printf("Allocated 20 blocks of 50 bytes each\n");
    heap_stats();

    /* Free every other block */
    for (int i = 0; i < 20; i += 2) {
        my_free(blocks[i]);
    }

    printf("Freed every other block (creating fragmentation)\n");
    heap_stats();

    /* Try to allocate a large block */
    void *big = my_malloc(500);
    if (big == NULL) {
        printf("Cannot allocate 500 bytes due to fragmentation!\n");
        printf("(Even though enough total free space exists)\n");
    } else {
        printf("Allocated 500 bytes at %p\n", big);
    }

    heap_dump();
    printf("Test passed!\n");
}

/*
 * TODO Exercise 3: Implement realloc
 *
 * void *my_realloc(void *ptr, size_t size);
 *
 * Should:
 * 1. If ptr is NULL, equivalent to malloc(size)
 * 2. If size is 0, equivalent to free(ptr), return NULL
 * 3. Otherwise, allocate new block, copy data, free old block
 * 4. BONUS: Check if current block can be expanded in-place
 */

/*
 * TODO Exercise 4: Implement calloc
 *
 * void *my_calloc(size_t nmemb, size_t size);
 *
 * Allocate array of nmemb elements of size bytes each.
 * Memory should be zeroed.
 */

/*
 * TODO Exercise 5: Implement best-fit allocation
 *
 * Modify find_free_block to find the smallest block that fits.
 * Compare fragmentation with first-fit.
 */

/*
 * TODO Exercise 6: Add block footers for bidirectional coalescing
 *
 * Current coalescing only works forward. With footers, we can
 * also coalesce with the previous block efficiently.
 */


int main(int argc, char *argv[]) {
    printf("Memory Allocator Exercises\n");
    printf("==========================\n");

    if (argc > 1) {
        int test = atoi(argv[1]);
        switch (test) {
            case 1: test_basic_allocation(); break;
            case 2: test_coalescing(); break;
            case 3: test_fragmentation(); break;
            default:
                printf("Unknown test: %d\n", test);
                return 1;
        }
    } else {
        printf("\nUsage: %s <test_number>\n", argv[0]);
        printf("\nTests:\n");
        printf("  1 - Basic allocation and free\n");
        printf("  2 - Coalescing of free blocks\n");
        printf("  3 - Fragmentation demonstration\n");
        printf("\nOr run all tests:\n");

        test_basic_allocation();
        initialized = 0;  /* Reset for next test */

        test_coalescing();
        initialized = 0;

        test_fragmentation();
    }

    return 0;
}
