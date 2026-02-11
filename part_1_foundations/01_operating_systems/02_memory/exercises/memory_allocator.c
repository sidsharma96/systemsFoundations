/**
 * Slab Allocator — Pre-allocated pools of fixed-size objects.
 *
 * Build a slab allocator that manages memory in fixed-size chunks (slabs).
 * Each slab is a pool of identically-sized objects, eliminating external
 * fragmentation and reducing allocation overhead.
 *
 * System Design Connection:
 *     This is what the Linux kernel uses internally (SLUB allocator) and what
 *     many high-performance systems implement for their own memory management.
 *
 *     Database buffer pools are essentially slab allocators for page-sized
 *     objects, with added features like pinning (prevent eviction while a
 *     transaction is using the page) and dirty page tracking.
 *
 *     Understanding slab allocation helps you reason about:
 *     - Connection pool sizing (pools of fixed-size connection objects)
 *     - Object pool patterns in game engines and real-time systems
 *     - Why arena allocators reduce GC pressure in managed languages
 *     - How PostgreSQL's shared_buffers manages 8KB page buffers
 *
 * Compile: gcc -Wall -g -o slab_allocator memory_allocator.c
 * Run: ./slab_allocator
 *
 * Implementation Notes:
 *     This is a STUB. Implement each function body. The comments describe
 *     the expected behavior. See the test file for the specification.
 */

#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <assert.h>

/* --------------------------------------------------------------------------
 * Constants
 * -------------------------------------------------------------------------- */

#define SLAB_PAGE_SIZE      4096    /* Size of each slab page (like an OS page) */
#define SLAB_MAX_CACHES     16      /* Maximum number of slab caches */
#define SLAB_MAGIC          0xDEADBEEF  /* Magic number for corruption detection */

/* --------------------------------------------------------------------------
 * Data Structures
 * -------------------------------------------------------------------------- */

/**
 * Free list node — embedded in each free object within a slab.
 *
 * When an object is free, its first bytes are used as a pointer to the next
 * free object. When allocated, the entire object is available to the user.
 * This is a standard technique: no extra metadata per object.
 */
typedef struct free_node {
    struct free_node *next;
} free_node_t;

/**
 * Slab — a single page of pre-allocated fixed-size objects.
 *
 * Each slab is SLAB_PAGE_SIZE bytes. The first part contains the slab_t
 * metadata. The rest is divided into object_size chunks, each on the
 * free list initially.
 *
 * Layout:
 *   [slab_t header | obj0 | obj1 | obj2 | ... | objN]
 *   ^               ^
 *   slab start      objects start (after header, aligned to object_size)
 */
typedef struct slab {
    uint32_t magic;             /* SLAB_MAGIC for corruption detection */
    struct slab *next;          /* Next slab in the cache's slab list */
    struct slab_cache *cache;   /* Back-pointer to owning cache */
    free_node_t *free_list;     /* Head of the free list within this slab */
    uint16_t total_objects;     /* Total number of objects in this slab */
    uint16_t free_count;        /* Number of currently free objects */
    uint8_t objects[];          /* Flexible array member: start of object storage */
} slab_t;

/**
 * Slab Cache — manages a set of slabs for objects of one size.
 *
 * A slab cache is a pool for one specific object size. You might have
 * separate caches for 32-byte objects, 64-byte objects, 128-byte objects, etc.
 *
 * This is analogous to:
 *   - PostgreSQL's buffer pool: a cache of 8KB page objects
 *   - Linux kernel's kmem_cache: caches for inodes, dentries, etc.
 *   - Connection pools: caches of connection objects
 */
typedef struct slab_cache {
    char name[32];              /* Human-readable name (e.g., "inode_cache") */
    size_t object_size;         /* Size of each object in bytes */
    size_t alignment;           /* Alignment requirement for objects */
    slab_t *slabs;              /* Linked list of slabs */
    uint32_t total_slabs;       /* Number of slabs allocated */
    uint32_t total_allocated;   /* Number of objects currently allocated */
    uint32_t total_freed;       /* Number of objects freed (lifetime) */
} slab_cache_t;

/**
 * Slab Allocator — the top-level allocator managing multiple caches.
 *
 * Provides a general-purpose allocation interface by maintaining caches
 * for common object sizes (powers of 2 from 8 to SLAB_PAGE_SIZE/2).
 */
typedef struct slab_allocator {
    slab_cache_t caches[SLAB_MAX_CACHES];   /* Array of size-class caches */
    uint32_t num_caches;                     /* Number of active caches */
} slab_allocator_t;

/**
 * Allocator statistics — for monitoring and debugging.
 */
typedef struct slab_stats {
    size_t total_memory;        /* Total memory allocated from system */
    size_t used_memory;         /* Memory in use by application */
    size_t free_memory;         /* Memory available in free lists */
    float utilization;          /* used / total (0.0 - 1.0) */
    uint32_t total_slabs;       /* Total number of slab pages */
    uint32_t total_objects;     /* Total object slots (allocated + free) */
    uint32_t allocated_objects; /* Currently allocated objects */
} slab_stats_t;

/* --------------------------------------------------------------------------
 * Slab Cache Functions
 * -------------------------------------------------------------------------- */

/**
 * Initialize a slab cache for objects of a given size.
 *
 * @param cache     Pointer to the slab_cache_t to initialize.
 * @param name      Name of the cache (e.g., "page_buffer", "connection").
 * @param obj_size  Size of each object in bytes. Minimum 8 bytes (to fit
 *                  the free list pointer). Will be rounded up to alignment.
 * @param alignment Alignment requirement (must be power of 2, minimum 8).
 * @return          0 on success, -1 on error (invalid parameters).
 *
 * HINT: Initialize all fields. Don't allocate any slabs yet — they'll
 * be allocated on demand when the first object is requested.
 * Round obj_size up to the nearest multiple of alignment.
 */
int slab_cache_init(slab_cache_t *cache, const char *name,
                    size_t obj_size, size_t alignment) {
    /* YOUR IMPLEMENTATION HERE */
    (void)cache; (void)name; (void)obj_size; (void)alignment;
    return -1;
}

/**
 * Allocate a new slab page and add it to the cache.
 *
 * @param cache  The slab cache to grow.
 * @return       Pointer to the new slab, or NULL on allocation failure.
 *
 * HINT:
 * 1. Allocate SLAB_PAGE_SIZE bytes (aligned) using aligned_alloc or posix_memalign.
 * 2. Initialize the slab_t header at the start of the page.
 * 3. Calculate how many objects fit: (SLAB_PAGE_SIZE - sizeof(slab_t)) / object_size
 * 4. Build the free list: chain all objects together via their free_node_t.
 * 5. Add the slab to the cache's slab list.
 */
slab_t *slab_grow(slab_cache_t *cache) {
    /* YOUR IMPLEMENTATION HERE */
    (void)cache;
    return NULL;
}

/**
 * Allocate one object from the slab cache.
 *
 * @param cache  The slab cache to allocate from.
 * @return       Pointer to the allocated object, or NULL if out of memory.
 *
 * HINT:
 * 1. Find a slab with free objects (scan the slab list).
 * 2. If no slab has free objects, call slab_grow() to add a new slab.
 * 3. Pop the first entry from the slab's free list.
 * 4. Update free_count and total_allocated.
 * 5. Zero the object memory before returning (memset).
 */
void *slab_alloc(slab_cache_t *cache) {
    /* YOUR IMPLEMENTATION HERE */
    (void)cache;
    return NULL;
}

/**
 * Free an object back to its slab cache.
 *
 * @param cache  The slab cache the object belongs to.
 * @param ptr    Pointer to the object to free.
 *
 * HINT:
 * 1. Find which slab the pointer belongs to (ptr is within a slab page).
 *    The slab header is at the start of the aligned page containing ptr.
 * 2. Verify the slab's magic number (corruption detection).
 * 3. Push the object onto the slab's free list.
 * 4. Update free_count and total_freed.
 *
 * To find the slab from a pointer: mask off the low bits of ptr to get
 * the page-aligned slab start. E.g., slab = (slab_t *)((uintptr_t)ptr & ~(SLAB_PAGE_SIZE - 1))
 */
void slab_free(slab_cache_t *cache, void *ptr) {
    /* YOUR IMPLEMENTATION HERE */
    (void)cache; (void)ptr;
}

/**
 * Destroy a slab cache and free all slab pages.
 *
 * @param cache  The slab cache to destroy.
 *
 * HINT: Walk the slab list and free each slab page. Reset all counters.
 * This is called during shutdown or when a cache is no longer needed.
 */
void slab_cache_destroy(slab_cache_t *cache) {
    /* YOUR IMPLEMENTATION HERE */
    (void)cache;
}

/**
 * Get statistics for a slab cache.
 *
 * @param cache  The slab cache to query.
 * @param stats  Output: filled with current statistics.
 *
 * HINT: Walk all slabs and sum up total objects, free objects, etc.
 * total_memory = total_slabs * SLAB_PAGE_SIZE
 * used_memory = allocated_objects * object_size
 */
void slab_cache_stats(const slab_cache_t *cache, slab_stats_t *stats) {
    /* YOUR IMPLEMENTATION HERE */
    (void)cache; (void)stats;
}

/* --------------------------------------------------------------------------
 * General-Purpose Allocator Functions
 * -------------------------------------------------------------------------- */

/**
 * Initialize the slab allocator with size-class caches.
 *
 * Creates caches for common sizes: 8, 16, 32, 64, 128, 256, 512, 1024, 2048.
 *
 * @param allocator  Pointer to the slab_allocator_t to initialize.
 * @return           0 on success, -1 on error.
 *
 * HINT: Create a slab_cache for each power-of-2 size from 8 to 2048.
 * Name them "size-8", "size-16", etc.
 */
int slab_allocator_init(slab_allocator_t *allocator) {
    /* YOUR IMPLEMENTATION HERE */
    (void)allocator;
    return -1;
}

/**
 * Allocate memory of a given size from the slab allocator.
 *
 * @param allocator  The slab allocator.
 * @param size       Number of bytes to allocate.
 * @return           Pointer to allocated memory, or NULL if size too large.
 *
 * HINT: Find the smallest cache whose object_size >= requested size.
 * If no cache is large enough, return NULL.
 */
void *slab_malloc(slab_allocator_t *allocator, size_t size) {
    /* YOUR IMPLEMENTATION HERE */
    (void)allocator; (void)size;
    return NULL;
}

/**
 * Free memory back to the slab allocator.
 *
 * @param allocator  The slab allocator.
 * @param ptr        Pointer to the memory to free.
 *
 * HINT: Determine which cache the pointer belongs to by finding its slab
 * and reading the cache back-pointer. Then call slab_free on that cache.
 */
void slab_mfree(slab_allocator_t *allocator, void *ptr) {
    /* YOUR IMPLEMENTATION HERE */
    (void)allocator; (void)ptr;
}

/**
 * Destroy the slab allocator and all its caches.
 *
 * @param allocator  The slab allocator to destroy.
 */
void slab_allocator_destroy(slab_allocator_t *allocator) {
    /* YOUR IMPLEMENTATION HERE */
    (void)allocator;
}

/* --------------------------------------------------------------------------
 * Buffer Pool Extension (Database Connection)
 *
 * Extend the slab allocator with pinning and dirty tracking — the two
 * features that distinguish a database buffer pool from a general allocator.
 * -------------------------------------------------------------------------- */

/**
 * Buffer descriptor — metadata for a pinned buffer (like a database page).
 */
typedef struct buffer_desc {
    void *data;                 /* Pointer to the buffer data */
    uint32_t pin_count;         /* Number of active pins (0 = evictable) */
    bool is_dirty;              /* Has the buffer been modified? */
    uint32_t page_id;           /* Logical page identifier */
    uint32_t usage_count;       /* For clock sweep eviction */
} buffer_desc_t;

/**
 * Pin a buffer — prevent it from being evicted.
 *
 * @param desc  The buffer descriptor to pin.
 *
 * HINT: Increment pin_count. A pinned buffer (pin_count > 0) must not
 * be evicted by the replacement algorithm. This is how PostgreSQL prevents
 * a page from being evicted while a query is reading it.
 */
void buffer_pin(buffer_desc_t *desc) {
    /* YOUR IMPLEMENTATION HERE */
    (void)desc;
}

/**
 * Unpin a buffer — allow it to be evicted again.
 *
 * @param desc  The buffer descriptor to unpin.
 *
 * HINT: Decrement pin_count. Assert pin_count >= 0.
 */
void buffer_unpin(buffer_desc_t *desc) {
    /* YOUR IMPLEMENTATION HERE */
    (void)desc;
}

/**
 * Mark a buffer as dirty — it has been modified and needs to be written back.
 *
 * @param desc  The buffer descriptor to mark dirty.
 *
 * HINT: Set is_dirty = true. In a real database, dirty pages are written
 * back to disk by the background writer or during checkpoint.
 */
void buffer_mark_dirty(buffer_desc_t *desc) {
    /* YOUR IMPLEMENTATION HERE */
    (void)desc;
}

/**
 * Check if a buffer can be evicted.
 *
 * @param desc  The buffer descriptor to check.
 * @return      true if the buffer is not pinned (pin_count == 0).
 *
 * HINT: A buffer can be evicted only if pin_count == 0. If dirty, it
 * must be written back to disk before the memory can be reused.
 */
bool buffer_is_evictable(const buffer_desc_t *desc) {
    /* YOUR IMPLEMENTATION HERE */
    (void)desc;
    return false;
}

/* --------------------------------------------------------------------------
 * Main — placeholder for manual testing
 * -------------------------------------------------------------------------- */

int main(void) {
    printf("Slab Allocator — STUB\n");
    printf("Implement the functions above and run the test file.\n");
    printf("\n");
    printf("Compile: gcc -Wall -g -o slab_allocator memory_allocator.c\n");
    printf("Run tests: (see tests/test_exercises.py for Python test harness,\n");
    printf("            or write a C test harness and compile together)\n");
    return 0;
}
