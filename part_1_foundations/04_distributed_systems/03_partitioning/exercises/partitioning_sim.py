"""
Partitioning (Sharding) Simulator

Implement hash-based and range-based partitioning strategies with consistent
hashing and virtual nodes. Simulate data distribution, hot spots, and
rebalancing when nodes are added or removed.

System Design Connection:
    This is how DynamoDB, Cassandra, and Kafka distribute data across nodes.
    DynamoDB uses hash partitioning with adaptive capacity for hot partitions.
    Cassandra uses consistent hashing with virtual nodes (vnodes) to spread
    data evenly. Kafka partitions topics by key hash. Understanding partitioning
    helps you choose partition keys that avoid hot spots — the #1 scaling
    mistake in distributed database design.

DDIA Reference: Chapter 6 (Partitioning)
Dynamo Paper: "Dynamo: Amazon's Highly Available Key-value Store" (2007)

Usage:
    pytest test_partitioning_sim.py
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Partition:
    """
    A partition (shard) that holds a subset of the data.

    Attributes:
        partition_id: Unique identifier for this partition.
        node_id: Which physical node hosts this partition.
        data: The key-value pairs stored in this partition.
    """
    partition_id: str
    node_id: str
    data: dict[str, Any] = field(default_factory=dict)


class HashPartitioner:
    """
    Hash-based partitioning using modular hashing.

    Maps keys to partitions using: hash(key) % num_partitions.
    Simple but has a critical flaw: changing num_partitions moves almost
    all keys (this is why consistent hashing was invented).

    This class demonstrates WHY naive hash partitioning is problematic
    and motivates consistent hashing.
    """

    def __init__(self, num_partitions: int) -> None:
        """
        Initialize the hash partitioner.

        Args:
            num_partitions: Number of partitions to create.
        """
        # HINT: Store num_partitions, create a list of Partition objects
        # (partition_id = "p0", "p1", ..., node_id = "node0", "node1", ...)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _hash_key(self, key: str) -> int:
        """
        Hash a key to a non-negative integer.

        Uses SHA-256 for deterministic, well-distributed hashing.

        Args:
            key: The key to hash.

        Returns:
            Non-negative integer hash value.
        """
        # HINT: Use hashlib.sha256(key.encode()).hexdigest(), convert hex to int
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_partition(self, key: str) -> int:
        """
        Determine which partition a key belongs to.

        Args:
            key: The key to partition.

        Returns:
            Partition index (0 to num_partitions - 1).
        """
        # HINT: Return self._hash_key(key) % self.num_partitions
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def put(self, key: str, value: Any) -> int:
        """
        Store a key-value pair in the appropriate partition.

        Args:
            key: The key to store.
            value: The value to associate with the key.

        Returns:
            The partition index where the data was stored.
        """
        # HINT: Get partition index, store in that partition's data dict
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get(self, key: str) -> Any | None:
        """
        Retrieve a value by key.

        Args:
            key: The key to look up.

        Returns:
            The value, or None if not found.
        """
        # HINT: Get partition index, look up key in that partition's data
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_distribution(self) -> dict[int, int]:
        """
        Get the number of keys in each partition.

        Returns:
            Dict mapping partition index to number of keys stored.
        """
        # HINT: Return {i: len(partition.data) for i, partition in ...}
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def rebalance(self, new_num_partitions: int) -> dict[str, tuple[int, int]]:
        """
        Simulate rebalancing to a new number of partitions.

        This demonstrates the problem with hash-mod-N: almost every key
        moves to a different partition.

        Args:
            new_num_partitions: The new partition count.

        Returns:
            Dict mapping key to (old_partition, new_partition) for keys
            that changed partitions.
        """
        # HINT: For each key in all partitions, calculate old partition
        # (current) and new partition (hash % new_num_partitions).
        # Return dict of keys where old != new.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class ConsistentHashRing:
    """
    Consistent hashing with virtual nodes.

    Maps both nodes and keys onto a hash ring (0 to 2^32 - 1).
    Each physical node gets multiple positions on the ring (virtual nodes).
    A key is assigned to the first node found clockwise from its hash position.

    Adding or removing a node only moves keys between neighboring nodes
    on the ring — O(K/N) keys move instead of O(K) with hash-mod-N.

    This is used by:
        - DynamoDB (partition placement)
        - Cassandra (token ring with vnodes)
        - Memcached client-side sharding
        - CDN request routing
    """

    RING_SIZE = 2**32  # Hash ring from 0 to 2^32 - 1

    def __init__(self, virtual_nodes_per_node: int = 150) -> None:
        """
        Initialize an empty consistent hash ring.

        Args:
            virtual_nodes_per_node: Number of virtual nodes per physical node.
                More virtual nodes = better distribution but more memory.
                Typical values: 100-256.
        """
        # HINT: Store virtual_nodes_per_node.
        # Create a sorted list of (hash_position, node_id) for the ring.
        # Create a dict mapping node_id -> set of hash positions.
        # Create a dict mapping node_id -> dict of stored data.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _hash_position(self, key: str) -> int:
        """
        Hash a key to a position on the ring (0 to RING_SIZE - 1).

        Args:
            key: The string to hash.

        Returns:
            Integer position on the ring.
        """
        # HINT: SHA-256 hash, convert to int, mod RING_SIZE
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def add_node(self, node_id: str) -> set[str]:
        """
        Add a physical node to the ring with its virtual nodes.

        Each virtual node is placed at hash(f"{node_id}-vn{i}") for
        i in range(virtual_nodes_per_node).

        Args:
            node_id: Unique identifier for the node.

        Returns:
            Set of keys that were moved TO this new node from other nodes
            (these keys now hash to the new node's virtual nodes).
        """
        # HINT:
        # 1. Create virtual node positions: hash(f"{node_id}-vn{i}")
        # 2. For each position, insert into the sorted ring
        # 3. Find keys that should now belong to this node
        #    (keys between this vnode's predecessor and this vnode)
        # 4. Move those keys from their old node to this node
        # 5. Return the set of moved keys
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def remove_node(self, node_id: str) -> set[str]:
        """
        Remove a physical node and its virtual nodes from the ring.

        Keys that belonged to this node are redistributed to the next
        clockwise node on the ring.

        Args:
            node_id: The node to remove.

        Returns:
            Set of keys that were moved FROM this node to other nodes.
        """
        # HINT:
        # 1. Get all keys stored on this node
        # 2. Remove all virtual node positions from the ring
        # 3. Re-assign each key to the correct node on the updated ring
        # 4. Return the set of moved keys
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_node(self, key: str) -> str | None:
        """
        Find which node is responsible for a given key.

        Walk clockwise from the key's hash position until hitting a node.

        Args:
            key: The key to look up.

        Returns:
            The node_id responsible for this key, or None if ring is empty.
        """
        # HINT: Hash the key, find the first ring position >= key's hash
        # (wrap around if needed). Return that position's node_id.
        # Use binary search (bisect) for efficiency.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def put(self, key: str, value: Any) -> str | None:
        """
        Store a key-value pair on the responsible node.

        Args:
            key: The key to store.
            value: The value to associate.

        Returns:
            The node_id where the data was stored, or None if ring is empty.
        """
        # HINT: Find responsible node with get_node(), store in that node's data
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get(self, key: str) -> Any | None:
        """
        Retrieve a value by key from the responsible node.

        Args:
            key: The key to look up.

        Returns:
            The value, or None if not found.
        """
        # HINT: Find responsible node, look up key in that node's data
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_distribution(self) -> dict[str, int]:
        """
        Get the number of keys stored on each node.

        Returns:
            Dict mapping node_id to number of keys.
        """
        # HINT: Return {node_id: len(data) for node_id, data in ...}
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def node_count(self) -> int:
        """Return the number of physical nodes on the ring."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class RangePartitioner:
    """
    Range-based partitioning.

    Keys are assigned to partitions based on key ranges. Each partition
    owns a contiguous range of the key space. This enables efficient
    range queries (all keys in a range are on the same partition) but
    can create hot spots if keys have temporal patterns.

    Used by: HBase, Google Bigtable, CockroachDB (range-based with auto-splitting).
    """

    def __init__(self, boundaries: list[str]) -> None:
        """
        Initialize range partitioner with partition boundaries.

        Boundaries define the split points. With boundaries ["m", "t"],
        you get three partitions:
            - Partition 0: keys < "m"
            - Partition 1: "m" <= keys < "t"
            - Partition 2: keys >= "t"

        Args:
            boundaries: Sorted list of boundary keys.
        """
        # HINT: Store sorted boundaries. Create len(boundaries) + 1 partitions.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_partition(self, key: str) -> int:
        """
        Determine which partition a key belongs to via binary search.

        Args:
            key: The key to partition.

        Returns:
            Partition index.
        """
        # HINT: Use bisect to find where key falls in the boundaries.
        # bisect_left(boundaries, key) gives the partition index.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def put(self, key: str, value: Any) -> int:
        """Store a key-value pair in the appropriate partition."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get(self, key: str) -> Any | None:
        """Retrieve a value by key."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def range_query(self, start_key: str, end_key: str) -> list[tuple[str, Any]]:
        """
        Retrieve all key-value pairs in the range [start_key, end_key).

        This is the key advantage of range partitioning: range queries
        only need to touch the partitions that overlap with the range.

        Args:
            start_key: Start of range (inclusive).
            end_key: End of range (exclusive).

        Returns:
            Sorted list of (key, value) pairs in the range.
        """
        # HINT: Find which partitions overlap with [start_key, end_key).
        # For each overlapping partition, filter keys in range.
        # Return sorted results.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_distribution(self) -> dict[int, int]:
        """Get the number of keys in each partition."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")
