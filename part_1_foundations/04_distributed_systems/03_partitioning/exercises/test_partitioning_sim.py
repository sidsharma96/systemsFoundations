"""
Tests for the Partitioning (Sharding) Simulator exercise.

Tests hash-based partitioning, consistent hashing with virtual nodes,
and range-based partitioning. Validates data distribution, rebalancing
behavior, and the trade-offs that motivate consistent hashing over
naive hash-mod-N.

System Design Connection:
    These tests verify the partitioning primitives used by DynamoDB,
    Cassandra, Kafka, and HBase. Understanding why hash-mod-N fails
    at rebalancing (and how consistent hashing fixes it) is essential
    for distributed system design interviews.
"""

import pytest
import random

from partitioning_sim import HashPartitioner, ConsistentHashRing, RangePartitioner


# ---------------------------------------------------------------------------
# HashPartitioner — Basics
# ---------------------------------------------------------------------------


def test_hash_partitioner_deterministic():
    """Same key always maps to the same partition."""
    hp = HashPartitioner(num_partitions=8)
    key = "user:12345"
    partition = hp.get_partition(key)
    for _ in range(100):
        assert hp.get_partition(key) == partition


def test_hash_partitioner_put_get():
    """put stores a value, get retrieves it."""
    hp = HashPartitioner(num_partitions=4)
    hp.put("name", "Alice")
    hp.put("age", "30")
    assert hp.get("name") == "Alice"
    assert hp.get("age") == "30"


def test_hash_partitioner_get_missing_key():
    """get returns None for a key that was never stored."""
    hp = HashPartitioner(num_partitions=4)
    hp.put("exists", "yes")
    assert hp.get("does_not_exist") is None


def test_hash_partitioner_put_returns_partition_index():
    """put returns the partition index where the key was stored."""
    hp = HashPartitioner(num_partitions=4)
    idx = hp.put("key1", "value1")
    assert isinstance(idx, int)
    assert 0 <= idx < 4
    # The returned index should match get_partition
    assert idx == hp.get_partition("key1")


def test_hash_partitioner_overwrite():
    """Putting the same key again overwrites the value."""
    hp = HashPartitioner(num_partitions=4)
    hp.put("key", "old_value")
    hp.put("key", "new_value")
    assert hp.get("key") == "new_value"


def test_hash_partitioner_distribution_roughly_even():
    """1000 random keys across 4 partitions should be roughly even."""
    hp = HashPartitioner(num_partitions=4)
    random.seed(42)
    for i in range(1000):
        hp.put(f"key-{i}", f"value-{i}")

    dist = hp.get_distribution()
    assert sum(dist.values()) == 1000

    # Each partition should have between 150 and 350 keys (25% +/- 10%)
    for partition_idx, count in dist.items():
        assert 150 <= count <= 350, (
            f"Partition {partition_idx} has {count} keys — expected ~250"
        )


def test_hash_partitioner_all_partitions_in_distribution():
    """get_distribution includes all partitions, even empty ones."""
    hp = HashPartitioner(num_partitions=4)
    dist = hp.get_distribution()
    assert len(dist) == 4
    for i in range(4):
        assert i in dist
        assert dist[i] == 0


# ---------------------------------------------------------------------------
# HashPartitioner — Rebalancing (the problem with hash-mod-N)
# ---------------------------------------------------------------------------


def test_hash_partitioner_rebalance_moves_most_keys():
    """
    Rebalancing from 4 to 5 partitions moves the majority of keys.
    This demonstrates the fundamental problem with hash-mod-N partitioning.
    """
    hp = HashPartitioner(num_partitions=4)
    for i in range(1000):
        hp.put(f"key-{i}", f"value-{i}")

    moved = hp.rebalance(new_num_partitions=5)
    pct_moved = len(moved) / 1000

    # With hash-mod-N, changing N moves ~(1 - 4/5) = ~80% of keys
    # We check at least 60% moved to demonstrate the problem clearly
    assert pct_moved >= 0.60, (
        f"Only {pct_moved:.1%} of keys moved — expected >= 60% "
        f"to demonstrate the hash-mod-N problem"
    )


def test_hash_partitioner_rebalance_returns_correct_mapping():
    """Rebalance returns {key: (old_partition, new_partition)} with correct values."""
    hp = HashPartitioner(num_partitions=4)
    hp.put("alpha", 1)
    hp.put("beta", 2)
    hp.put("gamma", 3)

    moved = hp.rebalance(new_num_partitions=5)

    for key, (old_part, new_part) in moved.items():
        assert old_part != new_part, "Moved keys should have different old/new partitions"
        assert 0 <= old_part < 4
        assert 0 <= new_part < 5


def test_hash_partitioner_rebalance_same_num_moves_nothing():
    """Rebalancing to the same number of partitions moves no keys."""
    hp = HashPartitioner(num_partitions=4)
    for i in range(100):
        hp.put(f"key-{i}", f"value-{i}")
    moved = hp.rebalance(new_num_partitions=4)
    assert len(moved) == 0


# ---------------------------------------------------------------------------
# ConsistentHashRing — Basics
# ---------------------------------------------------------------------------


def test_consistent_ring_empty_returns_none():
    """An empty ring returns None for any key lookup."""
    ring = ConsistentHashRing(virtual_nodes_per_node=100)
    assert ring.get_node("any-key") is None
    assert ring.get("any-key") is None


def test_consistent_ring_single_node_owns_everything():
    """With one node on the ring, all keys map to that node."""
    ring = ConsistentHashRing(virtual_nodes_per_node=100)
    ring.add_node("node-A")
    for i in range(50):
        assert ring.get_node(f"key-{i}") == "node-A"


def test_consistent_ring_put_get():
    """put stores data, get retrieves it from the correct node."""
    ring = ConsistentHashRing(virtual_nodes_per_node=100)
    ring.add_node("node-A")
    ring.add_node("node-B")

    ring.put("user:1", {"name": "Alice"})
    ring.put("user:2", {"name": "Bob"})

    assert ring.get("user:1") == {"name": "Alice"}
    assert ring.get("user:2") == {"name": "Bob"}


def test_consistent_ring_put_returns_node_id():
    """put returns the node_id where the key was stored."""
    ring = ConsistentHashRing(virtual_nodes_per_node=100)
    ring.add_node("node-A")
    node = ring.put("key1", "value1")
    assert node == "node-A"


def test_consistent_ring_put_empty_ring_returns_none():
    """put on an empty ring returns None."""
    ring = ConsistentHashRing(virtual_nodes_per_node=100)
    result = ring.put("key1", "value1")
    assert result is None


def test_consistent_ring_get_missing_key():
    """get returns None for a key that was never stored."""
    ring = ConsistentHashRing(virtual_nodes_per_node=100)
    ring.add_node("node-A")
    ring.put("exists", "yes")
    assert ring.get("missing") is None


def test_consistent_ring_node_count():
    """node_count tracks the number of physical nodes."""
    ring = ConsistentHashRing(virtual_nodes_per_node=100)
    assert ring.node_count == 0
    ring.add_node("node-A")
    assert ring.node_count == 1
    ring.add_node("node-B")
    assert ring.node_count == 2
    ring.add_node("node-C")
    assert ring.node_count == 3
    ring.remove_node("node-B")
    assert ring.node_count == 2


# ---------------------------------------------------------------------------
# ConsistentHashRing — Distribution
# ---------------------------------------------------------------------------


def test_consistent_ring_distribution_balanced():
    """With 3 nodes and 1000 keys, no node should have more than 50%."""
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")

    for i in range(1000):
        ring.put(f"key-{i}", f"value-{i}")

    dist = ring.get_distribution()
    total = sum(dist.values())
    assert total == 1000

    for node_id, count in dist.items():
        pct = count / total
        assert pct < 0.50, (
            f"Node {node_id} has {pct:.1%} of keys — expected < 50% "
            f"for balanced distribution with 3 nodes"
        )


def test_consistent_ring_more_vnodes_better_distribution():
    """More virtual nodes per physical node yields a more even distribution."""
    random.seed(42)
    keys = [f"key-{i}" for i in range(2000)]

    # Few virtual nodes — expect wider spread
    ring_few = ConsistentHashRing(virtual_nodes_per_node=10)
    for n in ["A", "B", "C"]:
        ring_few.add_node(n)
    for k in keys:
        ring_few.put(k, "v")
    dist_few = ring_few.get_distribution()
    spread_few = max(dist_few.values()) - min(dist_few.values())

    # Many virtual nodes — expect tighter spread
    ring_many = ConsistentHashRing(virtual_nodes_per_node=300)
    for n in ["A", "B", "C"]:
        ring_many.add_node(n)
    for k in keys:
        ring_many.put(k, "v")
    dist_many = ring_many.get_distribution()
    spread_many = max(dist_many.values()) - min(dist_many.values())

    assert spread_many < spread_few, (
        f"300 vnodes spread={spread_many} should be tighter than "
        f"10 vnodes spread={spread_few}"
    )


# ---------------------------------------------------------------------------
# ConsistentHashRing — Add/Remove Node
# ---------------------------------------------------------------------------


def test_consistent_ring_add_node_moves_subset():
    """
    Adding a 4th node to a 3-node ring moves roughly 1/4 of keys,
    NOT all keys like hash-mod-N would.
    """
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")

    num_keys = 1000
    for i in range(num_keys):
        ring.put(f"key-{i}", f"value-{i}")

    # Record which node each key maps to before adding the 4th node
    before = {f"key-{i}": ring.get_node(f"key-{i}") for i in range(num_keys)}

    moved = ring.add_node("node-D")
    pct_moved = len(moved) / num_keys

    # Ideal: 1/4 = 25% of keys move. Allow range 10%-40%.
    assert 0.10 <= pct_moved <= 0.40, (
        f"{pct_moved:.1%} of keys moved — expected ~25% (range 10%-40%)"
    )


def test_consistent_ring_add_node_much_less_than_hash_mod():
    """
    Consistent hashing moves far fewer keys than hash-mod-N when adding a node.
    This is the entire reason consistent hashing exists.
    """
    num_keys = 1000

    # Consistent hashing: 3 -> 4 nodes
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")
    for i in range(num_keys):
        ring.put(f"key-{i}", f"value-{i}")
    moved_ch = ring.add_node("node-D")

    # Hash-mod-N: 3 -> 4 partitions
    hp = HashPartitioner(num_partitions=3)
    for i in range(num_keys):
        hp.put(f"key-{i}", f"value-{i}")
    moved_hm = hp.rebalance(new_num_partitions=4)

    assert len(moved_ch) < len(moved_hm), (
        f"Consistent hashing moved {len(moved_ch)} keys, "
        f"hash-mod-N moved {len(moved_hm)} — CH should move fewer"
    )


def test_consistent_ring_remove_node_redistributes():
    """Removing a node redistributes its keys to the remaining nodes."""
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")

    for i in range(500):
        ring.put(f"key-{i}", f"value-{i}")

    dist_before = ring.get_distribution()
    keys_on_B = dist_before.get("node-B", 0)

    moved = ring.remove_node("node-B")
    assert len(moved) == keys_on_B, (
        f"Expected {keys_on_B} moved keys (all of node-B's data), got {len(moved)}"
    )


def test_consistent_ring_remove_node_all_keys_accessible():
    """After removing a node, all keys are still accessible on remaining nodes."""
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")

    num_keys = 200
    for i in range(num_keys):
        ring.put(f"key-{i}", f"value-{i}")

    ring.remove_node("node-B")

    for i in range(num_keys):
        val = ring.get(f"key-{i}")
        assert val == f"value-{i}", (
            f"key-{i} lost after removing node-B — got {val}"
        )


def test_consistent_ring_remove_node_only_two_nodes_remain():
    """After removal, all keys map to one of the remaining nodes."""
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")

    for i in range(300):
        ring.put(f"key-{i}", f"value-{i}")

    ring.remove_node("node-C")

    for i in range(300):
        node = ring.get_node(f"key-{i}")
        assert node in ("node-A", "node-B"), (
            f"key-{i} mapped to {node} — expected node-A or node-B"
        )


# ---------------------------------------------------------------------------
# ConsistentHashRing — Consistency Guarantees
# ---------------------------------------------------------------------------


def test_consistent_ring_unaffected_keys_stable_after_add():
    """Keys not affected by adding a node still map to the same node."""
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")

    num_keys = 500
    for i in range(num_keys):
        ring.put(f"key-{i}", f"value-{i}")

    mapping_before = {f"key-{i}": ring.get_node(f"key-{i}") for i in range(num_keys)}

    moved_keys = ring.add_node("node-D")

    for i in range(num_keys):
        key = f"key-{i}"
        if key not in moved_keys:
            assert ring.get_node(key) == mapping_before[key], (
                f"Unmoved key {key} changed from {mapping_before[key]} "
                f"to {ring.get_node(key)}"
            )


def test_consistent_ring_unaffected_keys_stable_after_remove():
    """Keys not affected by removing a node still map to the same node."""
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")

    num_keys = 500
    for i in range(num_keys):
        ring.put(f"key-{i}", f"value-{i}")

    mapping_before = {f"key-{i}": ring.get_node(f"key-{i}") for i in range(num_keys)}

    moved_keys = ring.remove_node("node-C")

    for i in range(num_keys):
        key = f"key-{i}"
        if key not in moved_keys:
            assert ring.get_node(key) == mapping_before[key], (
                f"Unmoved key {key} changed from {mapping_before[key]} "
                f"to {ring.get_node(key)}"
            )


def test_consistent_ring_add_then_remove_restores_state():
    """
    Adding and then removing a node returns unaffected keys to their
    original node assignments.
    """
    ring = ConsistentHashRing(virtual_nodes_per_node=150)
    ring.add_node("node-A")
    ring.add_node("node-B")
    ring.add_node("node-C")

    num_keys = 300
    for i in range(num_keys):
        ring.put(f"key-{i}", f"value-{i}")

    mapping_before = {f"key-{i}": ring.get_node(f"key-{i}") for i in range(num_keys)}

    moved_on_add = ring.add_node("node-D")
    ring.remove_node("node-D")

    # All keys should now map to the same nodes as before
    for i in range(num_keys):
        key = f"key-{i}"
        assert ring.get_node(key) == mapping_before[key], (
            f"After add+remove, {key} maps to {ring.get_node(key)} "
            f"instead of original {mapping_before[key]}"
        )


# ---------------------------------------------------------------------------
# RangePartitioner — Basics
# ---------------------------------------------------------------------------


def test_range_partitioner_boundaries():
    """Keys partition correctly based on boundaries ["m", "t"]."""
    rp = RangePartitioner(boundaries=["m", "t"])

    # Partition 0: keys < "m"
    assert rp.get_partition("apple") == 0
    assert rp.get_partition("banana") == 0
    assert rp.get_partition("lemon") == 0

    # Partition 1: "m" <= keys < "t"
    assert rp.get_partition("mango") == 1
    assert rp.get_partition("orange") == 1
    assert rp.get_partition("pear") == 1

    # Partition 2: keys >= "t"
    assert rp.get_partition("tomato") == 2
    assert rp.get_partition("watermelon") == 2
    assert rp.get_partition("zucchini") == 2


def test_range_partitioner_boundary_edge_cases():
    """Boundary values themselves go to the higher partition."""
    rp = RangePartitioner(boundaries=["m", "t"])
    # "m" is exactly the first boundary, so it goes to partition 1
    assert rp.get_partition("m") == 1
    # "t" is exactly the second boundary, so it goes to partition 2
    assert rp.get_partition("t") == 2


def test_range_partitioner_put_get():
    """put and get work correctly across partitions."""
    rp = RangePartitioner(boundaries=["m", "t"])
    rp.put("apple", 1.50)
    rp.put("mango", 2.00)
    rp.put("tomato", 0.75)

    assert rp.get("apple") == 1.50
    assert rp.get("mango") == 2.00
    assert rp.get("tomato") == 0.75


def test_range_partitioner_put_returns_partition_index():
    """put returns the partition index."""
    rp = RangePartitioner(boundaries=["m", "t"])
    assert rp.put("apple", 1) == 0
    assert rp.put("mango", 2) == 1
    assert rp.put("tomato", 3) == 2


def test_range_partitioner_get_missing_key():
    """get returns None for a key that was never stored."""
    rp = RangePartitioner(boundaries=["m", "t"])
    rp.put("apple", 1)
    assert rp.get("banana") is None


def test_range_partitioner_single_boundary():
    """A single boundary creates two partitions."""
    rp = RangePartitioner(boundaries=["m"])
    assert rp.get_partition("apple") == 0
    assert rp.get_partition("zebra") == 1


def test_range_partitioner_many_boundaries():
    """Multiple boundaries create the right number of partitions."""
    rp = RangePartitioner(boundaries=["d", "h", "m", "r", "w"])
    assert rp.get_partition("apple") == 0   # < "d"
    assert rp.get_partition("dog") == 1     # >= "d", < "h"
    assert rp.get_partition("hat") == 2     # >= "h", < "m"
    assert rp.get_partition("mango") == 3   # >= "m", < "r"
    assert rp.get_partition("red") == 4     # >= "r", < "w"
    assert rp.get_partition("zebra") == 5   # >= "w"


# ---------------------------------------------------------------------------
# RangePartitioner — Range Queries
# ---------------------------------------------------------------------------


def test_range_query_basic():
    """Range query returns only keys within [start, end), sorted."""
    rp = RangePartitioner(boundaries=["m", "t"])
    for fruit, price in [
        ("apple", 1.5), ("banana", 0.5), ("cherry", 2.0),
        ("mango", 1.0), ("orange", 1.2), ("peach", 0.8),
        ("tomato", 0.7), ("watermelon", 3.0),
    ]:
        rp.put(fruit, price)

    results = rp.range_query("banana", "orange")
    keys = [k for k, v in results]
    # Should include banana, cherry, mango but NOT orange (exclusive end)
    assert "banana" in keys
    assert "cherry" in keys
    assert "mango" in keys
    assert "orange" not in keys
    # Should NOT include keys outside the range
    assert "apple" not in keys
    assert "tomato" not in keys


def test_range_query_sorted_output():
    """Range query results are sorted by key."""
    rp = RangePartitioner(boundaries=["m", "t"])
    for fruit in ["peach", "mango", "nectarine", "orange", "plum"]:
        rp.put(fruit, 1.0)

    results = rp.range_query("mango", "plum")
    keys = [k for k, v in results]
    assert keys == sorted(keys)


def test_range_query_spans_multiple_partitions():
    """Range query spanning multiple partitions returns all matching keys."""
    rp = RangePartitioner(boundaries=["m", "t"])
    rp.put("banana", 1)    # partition 0
    rp.put("mango", 2)     # partition 1
    rp.put("orange", 3)    # partition 1
    rp.put("tomato", 4)    # partition 2

    # Range from "banana" to "tomato" spans all three partitions
    results = rp.range_query("banana", "tomato")
    keys = [k for k, v in results]
    assert "banana" in keys
    assert "mango" in keys
    assert "orange" in keys
    # "tomato" should NOT be included (exclusive end)
    assert "tomato" not in keys


def test_range_query_empty_result():
    """Range query with no matching keys returns empty list."""
    rp = RangePartitioner(boundaries=["m", "t"])
    rp.put("apple", 1)
    rp.put("banana", 2)

    # Query a range where no keys exist
    results = rp.range_query("xylophone", "zebra")
    assert results == []


def test_range_query_full_range():
    """Range query covering everything returns all keys sorted."""
    rp = RangePartitioner(boundaries=["m", "t"])
    items = [("apple", 1), ("mango", 2), ("tomato", 3), ("banana", 4)]
    for k, v in items:
        rp.put(k, v)

    # Use a range that includes everything
    results = rp.range_query("a", "z")
    keys = [k for k, v in results]
    assert len(keys) == 4
    assert keys == sorted(keys)


# ---------------------------------------------------------------------------
# RangePartitioner — Hot Spots
# ---------------------------------------------------------------------------


def test_range_partitioner_hotspot_alphabetical():
    """
    Demonstrate that alphabetical data causes uneven distribution.
    If all keys start with the same letter, they all go to one partition.
    """
    rp = RangePartitioner(boundaries=["m", "t"])

    # All keys starting with "a" go to partition 0
    a_keys = [f"a-record-{i}" for i in range(100)]
    for k in a_keys:
        rp.put(k, "data")

    dist = rp.get_distribution()
    assert dist[0] == 100, "All 'a' keys should be in partition 0"
    assert dist.get(1, 0) == 0, "Partition 1 should be empty"
    assert dist.get(2, 0) == 0, "Partition 2 should be empty"


def test_range_partitioner_hotspot_temporal_prefix():
    """
    Demonstrate that temporal/sequential keys cause hot spots.
    Keys like timestamps or sequential IDs that share a prefix
    cluster in the same partition.
    """
    rp = RangePartitioner(boundaries=["2024-04", "2024-08"])

    # Simulate a burst of writes in January-March (all < "2024-04")
    for day in range(1, 90):
        key = f"2024-01-{day:02d}-event-{day}"
        rp.put(key, {"event": day})

    # Simulate a few writes later
    rp.put("2024-05-01-event", {"event": "may"})
    rp.put("2024-09-01-event", {"event": "sep"})

    dist = rp.get_distribution()
    assert dist[0] >= 89, (
        f"Partition 0 should have the hot spot (89 keys), got {dist[0]}"
    )
    # This demonstrates why range partitioning with temporal keys is problematic


def test_range_partitioner_distribution_all_partitions():
    """get_distribution reports all partitions including empty ones."""
    rp = RangePartitioner(boundaries=["m", "t"])
    rp.put("apple", 1)  # Only populate partition 0

    dist = rp.get_distribution()
    # Should have 3 partitions (boundaries create len(boundaries)+1 partitions)
    assert len(dist) == 3
    for i in range(3):
        assert i in dist


def test_range_partitioner_distribution_counts():
    """get_distribution accurately counts keys per partition."""
    rp = RangePartitioner(boundaries=["m", "t"])
    rp.put("apple", 1)
    rp.put("banana", 2)
    rp.put("cherry", 3)
    rp.put("mango", 4)
    rp.put("orange", 5)
    rp.put("tomato", 6)
    rp.put("watermelon", 7)

    dist = rp.get_distribution()
    assert dist[0] == 3   # apple, banana, cherry
    assert dist[1] == 2   # mango, orange
    assert dist[2] == 2   # tomato, watermelon
