"""Tests for the B+ Tree with Disk I/O Simulation exercise."""

import pytest
import random

from btree_with_disk import (
    DiskIOStats,
    BPlusTreeNode,
    BPlusTree,
    SimpleLSMTree,
    compare_workloads,
)


# --- DiskIOStats Tests ---


class TestDiskIOStats:
    """Tests for I/O statistics tracking."""

    def test_initial_stats(self):
        """Stats start at zero."""
        stats = DiskIOStats()
        assert stats.page_reads == 0
        assert stats.page_writes == 0

    def test_total_ios(self):
        """Total I/O is sum of reads and writes."""
        stats = DiskIOStats(page_reads=10, page_writes=5)
        assert stats.total_ios == 15

    def test_reset(self):
        """Reset clears all counters."""
        stats = DiskIOStats(page_reads=10, page_writes=5)
        stats.reset()
        assert stats.page_reads == 0
        assert stats.page_writes == 0
        assert stats.total_ios == 0


# --- BPlusTree Tests ---


class TestBPlusTreeBasic:
    """Basic B+ tree operations."""

    def test_insert_single(self):
        """Insert a single key-value pair."""
        tree = BPlusTree(order=4)
        tree.insert(10, "value_10")
        result = tree.search(10)
        assert result == "value_10"

    def test_insert_multiple(self):
        """Insert multiple key-value pairs."""
        tree = BPlusTree(order=4)
        for i in range(10):
            tree.insert(i, f"value_{i}")
        for i in range(10):
            assert tree.search(i) == f"value_{i}"

    def test_search_not_found(self):
        """Search for non-existent key returns None."""
        tree = BPlusTree(order=4)
        tree.insert(1, "one")
        tree.insert(3, "three")
        assert tree.search(2) is None

    def test_search_empty_tree(self):
        """Search in empty tree returns None."""
        tree = BPlusTree(order=4)
        assert tree.search(1) is None

    def test_insert_duplicate_key(self):
        """Inserting duplicate key updates the value."""
        tree = BPlusTree(order=4)
        tree.insert(1, "old")
        tree.insert(1, "new")
        assert tree.search(1) == "new"


class TestBPlusTreeSplitting:
    """Tests for node splitting behavior."""

    def test_root_split(self):
        """Tree grows when root splits."""
        tree = BPlusTree(order=3)  # Max 3 keys per node
        for i in range(5):
            tree.insert(i, f"v{i}")
        # After inserting 5 keys with order 3, at least one split occurred
        assert tree.height() >= 1

    def test_multiple_splits(self):
        """Many inserts cause multiple splits and tree growth."""
        tree = BPlusTree(order=4)
        for i in range(100):
            tree.insert(i, f"v{i}")
        # 100 keys with order 4 should create a tree of height >= 2
        assert tree.height() >= 2
        # All keys should be findable
        for i in range(100):
            assert tree.search(i) == f"v{i}"

    def test_random_inserts(self):
        """Random insert order works correctly."""
        tree = BPlusTree(order=4)
        keys = list(range(50))
        random.shuffle(keys)
        for k in keys:
            tree.insert(k, f"v{k}")
        for k in keys:
            assert tree.search(k) == f"v{k}"

    def test_large_insert(self):
        """Large number of inserts maintains correctness."""
        tree = BPlusTree(order=10)
        n = 1000
        for i in range(n):
            tree.insert(i, i * 10)
        for i in range(n):
            assert tree.search(i) == i * 10


class TestBPlusTreeRangeScan:
    """Tests for range scan operations."""

    def test_range_scan_basic(self):
        """Range scan returns keys in the specified range."""
        tree = BPlusTree(order=4)
        for i in range(20):
            tree.insert(i, f"v{i}")
        results = tree.range_scan(5, 10)
        keys = [k for k, v in results]
        assert keys == [5, 6, 7, 8, 9, 10]

    def test_range_scan_all(self):
        """Range scan covering all keys returns everything."""
        tree = BPlusTree(order=4)
        for i in range(10):
            tree.insert(i, f"v{i}")
        results = tree.range_scan(0, 9)
        assert len(results) == 10

    def test_range_scan_single(self):
        """Range scan with start == end returns one result."""
        tree = BPlusTree(order=4)
        for i in range(10):
            tree.insert(i, f"v{i}")
        results = tree.range_scan(5, 5)
        assert len(results) == 1
        assert results[0] == (5, "v5")

    def test_range_scan_empty(self):
        """Range scan with no matching keys returns empty list."""
        tree = BPlusTree(order=4)
        for i in range(10):
            tree.insert(i, f"v{i}")
        results = tree.range_scan(20, 30)
        assert len(results) == 0

    def test_range_scan_values_correct(self):
        """Range scan returns correct values."""
        tree = BPlusTree(order=4)
        for i in range(20):
            tree.insert(i, i * 100)
        results = tree.range_scan(3, 7)
        expected = [(3, 300), (4, 400), (5, 500), (6, 600), (7, 700)]
        assert results == expected

    def test_range_scan_sorted(self):
        """Range scan results are sorted by key."""
        tree = BPlusTree(order=4)
        keys = list(range(50))
        random.shuffle(keys)
        for k in keys:
            tree.insert(k, k)
        results = tree.range_scan(10, 30)
        result_keys = [k for k, v in results]
        assert result_keys == sorted(result_keys)


class TestBPlusTreeIO:
    """Tests for I/O tracking."""

    def test_search_io_count(self):
        """Search reads exactly height + 1 pages (root to leaf)."""
        tree = BPlusTree(order=4)
        for i in range(100):
            tree.insert(i, f"v{i}")
        h = tree.height()
        tree.stats.reset()
        tree.search(50)
        # Should read one page per level (root → leaf)
        assert tree.stats.page_reads == h + 1

    def test_insert_io_count(self):
        """Insert generates page reads and writes."""
        tree = BPlusTree(order=4)
        tree.insert(1, "v1")
        # At minimum: 1 write for creating/modifying the root
        assert tree.stats.page_writes >= 1

    def test_range_scan_io(self):
        """Range scan counts I/O for traversed nodes."""
        tree = BPlusTree(order=4)
        for i in range(100):
            tree.insert(i, f"v{i}")
        tree.stats.reset()
        tree.range_scan(10, 30)
        # Must read root-to-leaf path + consecutive leaf nodes
        assert tree.stats.page_reads > 0

    def test_larger_order_fewer_ios(self):
        """Higher branching factor means fewer I/Os for search."""
        tree_small = BPlusTree(order=4)
        tree_large = BPlusTree(order=20)
        for i in range(200):
            tree_small.insert(i, i)
            tree_large.insert(i, i)
        tree_small.stats.reset()
        tree_large.stats.reset()
        tree_small.search(100)
        tree_large.search(100)
        assert tree_large.stats.page_reads <= tree_small.stats.page_reads


class TestBPlusTreeHeight:
    """Tests for tree height."""

    def test_single_node_height(self):
        """A tree with few keys has height 0 (just the root)."""
        tree = BPlusTree(order=10)
        tree.insert(1, "v1")
        assert tree.height() == 0

    def test_height_grows_logarithmically(self):
        """Height grows logarithmically with the number of keys."""
        tree = BPlusTree(order=10)
        for i in range(10000):
            tree.insert(i, i)
        # With order 10, 10000 keys should fit in height ~3-4
        assert tree.height() <= 5


# --- SimpleLSMTree Tests ---


class TestSimpleLSMTree:
    """Tests for the simplified LSM tree."""

    def test_put_and_get(self):
        """Basic put and get works."""
        lsm = SimpleLSMTree(memtable_capacity=10)
        lsm.put(1, "hello")
        assert lsm.get(1) == "hello"

    def test_get_not_found(self):
        """Get returns None for missing key."""
        lsm = SimpleLSMTree(memtable_capacity=10)
        assert lsm.get(999) is None

    def test_memtable_flush(self):
        """Memtable flushes to SSTable when capacity reached."""
        lsm = SimpleLSMTree(memtable_capacity=5)
        for i in range(6):
            lsm.put(i, f"v{i}")
        # After 6 inserts with capacity 5, one flush should have occurred
        assert lsm.stats.page_writes >= 1

    def test_read_from_sstable(self):
        """Can read keys that were flushed to SSTable."""
        lsm = SimpleLSMTree(memtable_capacity=5)
        for i in range(10):
            lsm.put(i, f"v{i}")
        # Keys 0-4 should be in SSTable, 5-9 might be in memtable or SSTable
        for i in range(10):
            assert lsm.get(i) == f"v{i}"

    def test_read_io_increases_with_sstables(self):
        """More SSTables means more page reads for lookups."""
        lsm = SimpleLSMTree(memtable_capacity=5)
        for i in range(25):
            lsm.put(i, f"v{i}")
        lsm.stats.reset()
        # Looking up a key in the oldest SSTable requires checking newer ones first
        lsm.get(0)
        assert lsm.stats.page_reads >= 1

    def test_update_in_memtable(self):
        """Updating a key in memtable works."""
        lsm = SimpleLSMTree(memtable_capacity=10)
        lsm.put(1, "old")
        lsm.put(1, "new")
        assert lsm.get(1) == "new"

    def test_memtable_no_io_for_writes(self):
        """Writing to memtable doesn't count as page I/O (it's in memory)."""
        lsm = SimpleLSMTree(memtable_capacity=100)
        lsm.put(1, "value")
        # No flush should have occurred yet
        assert lsm.stats.page_writes == 0

    def test_memtable_no_io_for_reads(self):
        """Reading from memtable doesn't count as page I/O."""
        lsm = SimpleLSMTree(memtable_capacity=100)
        lsm.put(1, "value")
        lsm.stats.reset()
        lsm.get(1)
        assert lsm.stats.page_reads == 0


# --- Workload Comparison Tests ---


class TestCompareWorkloads:
    """Tests for the workload comparison function."""

    def test_returns_correct_structure(self):
        """compare_workloads returns the expected result structure."""
        result = compare_workloads(num_operations=100, write_ratio=0.5)
        assert "btree" in result
        assert "lsm" in result
        assert "page_reads" in result["btree"]
        assert "page_writes" in result["btree"]
        assert "total" in result["btree"]
        assert "page_reads" in result["lsm"]
        assert "page_writes" in result["lsm"]
        assert "total" in result["lsm"]

    def test_write_heavy_lsm_fewer_writes(self):
        """For write-heavy workloads, LSM has fewer write I/Os than B+ tree."""
        result = compare_workloads(
            num_operations=5000,
            write_ratio=0.9,
            btree_order=10,
            lsm_memtable_size=100,
        )
        # LSM batches writes in memtable, flushes less often
        # B+ tree does page reads + writes per insert
        assert result["lsm"]["page_writes"] <= result["btree"]["page_writes"]

    def test_read_heavy_btree_fewer_reads(self):
        """For read-heavy workloads, B+ tree has fewer read I/Os than LSM."""
        result = compare_workloads(
            num_operations=5000,
            write_ratio=0.2,
            btree_order=50,
            lsm_memtable_size=100,
        )
        # B+ tree: O(log n) reads per lookup
        # LSM: may need to check multiple SSTables per lookup
        assert result["btree"]["page_reads"] <= result["lsm"]["page_reads"]

    def test_total_ios_positive(self):
        """Both structures report positive I/O counts."""
        result = compare_workloads(num_operations=100, write_ratio=0.5)
        assert result["btree"]["total"] > 0
        assert result["lsm"]["total"] > 0
