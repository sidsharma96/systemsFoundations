"""
B+ Tree with Disk I/O Simulation

System Design Connection:
    This is the core index structure in PostgreSQL, MySQL/InnoDB, and virtually
    every relational database. Each node is a "page" on "disk" — understanding
    I/O costs per operation helps you reason about index design decisions.

    When comparing B+ tree vs LSM-tree I/O characteristics, you're making
    the same decision that CockroachDB (LSM via RocksDB), PostgreSQL (B-tree),
    and Cassandra (LSM) made for their storage engines.

Exercise:
    1. Implement a B+ tree where each node is a disk page
    2. Track page reads and writes for each operation
    3. Implement insert, search, and range scan
    4. Compare I/O characteristics with a simple LSM-tree simulation
    5. Analyze: for an 80% write / 20% read workload, which is better?
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DiskIOStats:
    """Track disk I/O operations.

    Attributes:
        page_reads: Number of pages read from disk.
        page_writes: Number of pages written to disk.
    """

    page_reads: int = 0
    page_writes: int = 0

    def reset(self) -> None:
        """Reset all I/O counters to zero."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def total_ios(self) -> int:
        """Return total I/O operations (reads + writes)."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class BPlusTreeNode:
    """A node in the B+ tree, representing one disk page.

    Attributes:
        keys: Sorted list of keys in this node.
        is_leaf: Whether this is a leaf node.
        children: Child node references (internal nodes only).
        values: Values/record pointers (leaf nodes only).
        next_leaf: Pointer to the next leaf node (for range scans).
        page_id: Unique identifier for this "disk page".

    HINT: Internal nodes have len(children) == len(keys) + 1.
    Leaf nodes have len(values) == len(keys).
    """

    def __init__(self, is_leaf: bool = False, page_id: int = 0) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class BPlusTree:
    """B+ tree with disk I/O tracking.

    Each node represents a disk page. Reading a node = 1 page read.
    Writing (modifying) a node = 1 page write.
    Creating a new node = 1 page write.

    Args:
        order: Maximum number of keys per node. A node splits when it
               has `order` keys. Internal nodes have at most `order + 1`
               children. Choose order to simulate realistic page sizes
               (e.g., order=4 for testing, order=500 for realistic simulation).

    Attributes:
        root: The root node of the tree.
        order: Maximum keys per node.
        stats: DiskIOStats tracking all I/O operations.
        _next_page_id: Counter for assigning page IDs.

    HINT: In a real database, order is determined by page size and key size:
    order ≈ (PAGE_SIZE - HEADER) / (key_size + pointer_size)
    For 8KB pages with 8-byte keys and 8-byte pointers: order ≈ 500
    """

    def __init__(self, order: int = 4) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _new_node(self, is_leaf: bool = False) -> BPlusTreeNode:
        """Create a new node and count it as a page write.

        Args:
            is_leaf: Whether the new node is a leaf.

        Returns:
            A new BPlusTreeNode with a unique page_id.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _read_node(self, node: BPlusTreeNode) -> BPlusTreeNode:
        """Simulate reading a node from disk.

        Increments page_reads counter and returns the node.

        Args:
            node: The node to "read from disk."

        Returns:
            The same node (simulates loading it into the buffer pool).
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _write_node(self, node: BPlusTreeNode) -> None:
        """Simulate writing a node to disk.

        Increments page_writes counter.

        Args:
            node: The node being written.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def search(self, key: int) -> Any | None:
        """Search for a key in the B+ tree.

        Traverse from root to leaf, reading each node along the way.
        Each node access counts as a page read.

        Args:
            key: The key to search for.

        Returns:
            The value associated with the key, or None if not found.

        HINT: At each internal node, find the child to follow:
        - If key < keys[0], go to children[0]
        - If key >= keys[-1], go to children[-1]
        - Otherwise, find i where keys[i-1] <= key < keys[i], go to children[i]
        At the leaf, scan keys for an exact match.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def insert(self, key: int, value: Any) -> None:
        """Insert a key-value pair into the B+ tree.

        If the root is full after insertion, split it and create a new root.

        Args:
            key: The key to insert.
            value: The value to associate with the key.

        HINT: Use a helper method _insert_non_full that:
        1. If node is a leaf: insert key-value in sorted position, write node
        2. If node is internal: find correct child, recurse
        3. If child split during recursion: insert the promoted key into this node
        4. If this node is now full: split it and return the promoted key

        A split divides keys into two halves and promotes the middle key.
        For leaves: both halves keep their values, link via next_leaf.
        For internals: middle key goes up, children are distributed.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def range_scan(self, start_key: int, end_key: int) -> list[tuple[int, Any]]:
        """Scan all key-value pairs in [start_key, end_key] inclusive.

        Find the leaf containing start_key, then follow next_leaf pointers
        until end_key is exceeded. Each leaf node accessed counts as a page read.

        Args:
            start_key: The lower bound of the range (inclusive).
            end_key: The upper bound of the range (inclusive).

        Returns:
            List of (key, value) tuples in the range, sorted by key.

        HINT: First traverse from root to the leaf containing start_key
        (counting page reads). Then follow next_leaf pointers, collecting
        matching key-value pairs, until you pass end_key or run out of leaves.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def height(self) -> int:
        """Return the height of the tree (root = level 0).

        Traverse from root to any leaf, counting levels.
        Does NOT count as I/O (this is metadata).
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class SimpleLSMTree:
    """Simplified LSM-tree for I/O comparison.

    Simulates the core LSM-tree structure:
    - MemTable: in-memory sorted buffer (no I/O for reads/writes)
    - Flushed SSTables: sorted files on disk (I/O for reads)

    When the memtable reaches capacity, it's "flushed" to disk as an SSTable.
    Reads check memtable first, then SSTables from newest to oldest.

    This is a simplified model — real LSM trees have levels, compaction,
    Bloom filters, etc. But it captures the essential I/O characteristics.

    Args:
        memtable_capacity: Max entries before flushing to disk.

    Attributes:
        memtable: dict of key -> value (in-memory, no I/O)
        sstables: list of dicts, each representing a flushed SSTable
        stats: DiskIOStats
        memtable_capacity: threshold for flushing

    HINT: Each SSTable is a sorted dict on "disk".
    Reading an SSTable = 1 page read (simplified).
    Flushing memtable = 1 page write per SSTable created.
    """

    def __init__(self, memtable_capacity: int = 1000) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def put(self, key: int, value: Any) -> None:
        """Insert or update a key-value pair.

        Write to memtable (no I/O). If memtable reaches capacity, flush to disk.

        Args:
            key: The key to insert.
            value: The value to associate with the key.

        HINT: Flushing creates a new SSTable (page write),
        then clears the memtable.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get(self, key: int) -> Any | None:
        """Look up a key.

        Check memtable first (no I/O), then SSTables from newest to oldest.
        Each SSTable checked counts as 1 page read.

        Args:
            key: The key to look up.

        Returns:
            The value, or None if not found.

        HINT: In a real LSM tree, Bloom filters would skip SSTables
        that definitely don't contain the key. We don't simulate that here.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def compare_workloads(
    num_operations: int = 10_000,
    write_ratio: float = 0.8,
    btree_order: int = 50,
    lsm_memtable_size: int = 500,
) -> dict[str, dict[str, int]]:
    """Compare B+ tree and LSM tree I/O for a mixed workload.

    Generate a workload with the given write/read ratio.
    Writes insert random keys. Reads look up random previously-inserted keys.

    Args:
        num_operations: Total number of operations.
        write_ratio: Fraction of operations that are writes (0.0 to 1.0).
        btree_order: Order of the B+ tree.
        lsm_memtable_size: Memtable capacity for the LSM tree.

    Returns:
        Dict with structure:
        {
            "btree": {"page_reads": N, "page_writes": N, "total": N},
            "lsm": {"page_reads": N, "page_writes": N, "total": N},
        }

    HINT: Generate random keys. For write operations, insert into both
    data structures. For read operations, search in both. Compare total I/O.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
