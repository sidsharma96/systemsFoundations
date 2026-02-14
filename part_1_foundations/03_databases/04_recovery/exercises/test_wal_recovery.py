"""Tests for the WAL Recovery Simulator exercise."""

import pytest

from wal_recovery import (
    LogRecordType,
    LogRecord,
    CheckpointData,
    WriteAheadLog,
    WALKeyValueStore,
    compare_durability_modes,
)


# --- WriteAheadLog Tests ---


class TestWriteAheadLog:
    """Tests for the WAL implementation."""

    def test_append_returns_lsn(self):
        """Each append returns a unique, increasing LSN."""
        wal = WriteAheadLog(fsync_per_write=True)
        lsn1 = wal.append(1, LogRecordType.BEGIN)
        lsn2 = wal.append(1, LogRecordType.PUT, key="x", value="v1")
        assert lsn2 > lsn1

    def test_append_monotonic_lsn(self):
        """LSNs are monotonically increasing."""
        wal = WriteAheadLog(fsync_per_write=True)
        lsns = []
        for i in range(10):
            lsns.append(wal.append(1, LogRecordType.PUT, key=f"k{i}", value=f"v{i}"))
        assert lsns == sorted(lsns)
        assert len(set(lsns)) == 10  # All unique

    def test_get_records(self):
        """get_records returns all durable records."""
        wal = WriteAheadLog(fsync_per_write=True)
        wal.append(1, LogRecordType.BEGIN)
        wal.append(1, LogRecordType.PUT, key="x", value="10")
        wal.append(1, LogRecordType.COMMIT)
        records = wal.get_records()
        assert len(records) == 3

    def test_get_records_from_lsn(self):
        """get_records with from_lsn filters correctly."""
        wal = WriteAheadLog(fsync_per_write=True)
        lsn1 = wal.append(1, LogRecordType.BEGIN)
        lsn2 = wal.append(1, LogRecordType.PUT, key="x", value="10")
        lsn3 = wal.append(1, LogRecordType.COMMIT)
        records = wal.get_records(from_lsn=lsn2)
        assert len(records) == 2

    def test_fsync_per_write_durable(self):
        """With fsync_per_write, records survive crash immediately."""
        wal = WriteAheadLog(fsync_per_write=True)
        wal.append(1, LogRecordType.BEGIN)
        wal.append(1, LogRecordType.PUT, key="x", value="10")
        lost = wal.simulate_crash()
        assert lost == 0
        assert len(wal.get_records()) == 2


class TestWriteAheadLogBatched:
    """Tests for batched (non-fsync-per-write) WAL."""

    def test_buffered_records_not_durable(self):
        """Without flush, records are in buffer and lost on crash."""
        wal = WriteAheadLog(fsync_per_write=False)
        wal.append(1, LogRecordType.BEGIN)
        wal.append(1, LogRecordType.PUT, key="x", value="10")
        # Records in buffer, not yet flushed
        assert len(wal.get_records()) == 0
        lost = wal.simulate_crash()
        assert lost == 2

    def test_flush_makes_durable(self):
        """After flush, records are durable."""
        wal = WriteAheadLog(fsync_per_write=False)
        wal.append(1, LogRecordType.BEGIN)
        wal.append(1, LogRecordType.PUT, key="x", value="10")
        flushed = wal.flush()
        assert flushed == 2
        assert len(wal.get_records()) == 2
        lost = wal.simulate_crash()
        assert lost == 0

    def test_partial_flush(self):
        """Records appended after flush are lost on crash."""
        wal = WriteAheadLog(fsync_per_write=False)
        wal.append(1, LogRecordType.BEGIN)
        wal.flush()
        wal.append(1, LogRecordType.PUT, key="x", value="10")
        lost = wal.simulate_crash()
        assert lost == 1
        assert len(wal.get_records()) == 1

    def test_fsync_count_batched(self):
        """Batched mode uses fewer fsyncs than per-write mode."""
        wal_batch = WriteAheadLog(fsync_per_write=False)
        for i in range(10):
            wal_batch.append(1, LogRecordType.PUT, key=f"k{i}", value=f"v{i}")
        wal_batch.flush()

        wal_perwrite = WriteAheadLog(fsync_per_write=True)
        for i in range(10):
            wal_perwrite.append(1, LogRecordType.PUT, key=f"k{i}", value=f"v{i}")

        assert wal_batch.fsync_count < wal_perwrite.fsync_count


# --- WALKeyValueStore Tests ---


class TestWALKeyValueStore:
    """Tests for the WAL-backed key-value store."""

    def test_basic_put_and_get(self):
        """Put and get within a transaction."""
        store = WALKeyValueStore()
        txn = store.begin()
        store.put(txn, "key1", "value1")
        store.commit(txn)
        assert store.get("key1") == "value1"

    def test_multiple_puts(self):
        """Multiple puts in one transaction."""
        store = WALKeyValueStore()
        txn = store.begin()
        store.put(txn, "a", 1)
        store.put(txn, "b", 2)
        store.put(txn, "c", 3)
        store.commit(txn)
        assert store.get("a") == 1
        assert store.get("b") == 2
        assert store.get("c") == 3

    def test_delete(self):
        """Delete removes a key."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "key1", "value1")
        store.commit(txn1)

        txn2 = store.begin()
        store.delete(txn2, "key1")
        store.commit(txn2)
        assert store.get("key1") is None

    def test_delete_nonexistent_raises(self):
        """Deleting a nonexistent key raises KeyError."""
        store = WALKeyValueStore()
        txn = store.begin()
        with pytest.raises(KeyError):
            store.delete(txn, "nonexistent")

    def test_abort_undoes_changes(self):
        """Aborting a transaction undoes its changes."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "key1", "value1")
        store.commit(txn1)

        txn2 = store.begin()
        store.put(txn2, "key1", "modified")
        store.abort(txn2)
        assert store.get("key1") == "value1"

    def test_abort_undoes_insert(self):
        """Aborting a transaction that inserted a new key removes it."""
        store = WALKeyValueStore()
        txn = store.begin()
        store.put(txn, "new_key", "value")
        store.abort(txn)
        assert store.get("new_key") is None

    def test_abort_undoes_delete(self):
        """Aborting a transaction that deleted a key restores it."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "key1", "value1")
        store.commit(txn1)

        txn2 = store.begin()
        store.delete(txn2, "key1")
        store.abort(txn2)
        assert store.get("key1") == "value1"

    def test_multiple_transactions(self):
        """Multiple sequential transactions work correctly."""
        store = WALKeyValueStore()
        for i in range(10):
            txn = store.begin()
            store.put(txn, f"key_{i}", f"value_{i}")
            store.commit(txn)
        for i in range(10):
            assert store.get(f"key_{i}") == f"value_{i}"

    def test_put_invalid_txn(self):
        """Put with committed transaction raises ValueError."""
        store = WALKeyValueStore()
        txn = store.begin()
        store.commit(txn)
        with pytest.raises(ValueError):
            store.put(txn, "key", "value")


# --- Crash Recovery Tests ---


class TestCrashRecovery:
    """Tests for crash and recovery behavior."""

    def test_crash_clears_memory(self):
        """Crash clears the in-memory store."""
        store = WALKeyValueStore()
        txn = store.begin()
        store.put(txn, "key1", "value1")
        store.commit(txn)
        assert store.get("key1") == "value1"

        store.crash()
        assert store.get("key1") is None

    def test_recover_committed_transactions(self):
        """Recovery restores committed transactions."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "key1", "value1")
        store.commit(txn1)

        txn2 = store.begin()
        store.put(txn2, "key2", "value2")
        store.commit(txn2)

        store.crash()
        stats = store.recover()
        assert store.get("key1") == "value1"
        assert store.get("key2") == "value2"
        assert stats["transactions_recovered"] == 2

    def test_recover_skips_uncommitted(self):
        """Recovery does not restore uncommitted transactions."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "committed_key", "value1")
        store.commit(txn1)

        txn2 = store.begin()
        store.put(txn2, "uncommitted_key", "value2")
        # txn2 NOT committed

        store.crash()
        stats = store.recover()
        assert store.get("committed_key") == "value1"
        assert store.get("uncommitted_key") is None
        assert stats["transactions_lost"] >= 1

    def test_recover_skips_aborted(self):
        """Recovery does not restore aborted transactions."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "key1", "value1")
        store.commit(txn1)

        txn2 = store.begin()
        store.put(txn2, "key1", "aborted_value")
        store.abort(txn2)

        store.crash()
        store.recover()
        assert store.get("key1") == "value1"

    def test_recover_with_updates(self):
        """Recovery correctly replays updates (later values win)."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "key1", "v1")
        store.commit(txn1)

        txn2 = store.begin()
        store.put(txn2, "key1", "v2")
        store.commit(txn2)

        store.crash()
        store.recover()
        assert store.get("key1") == "v2"

    def test_recover_with_deletes(self):
        """Recovery correctly replays deletes."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "key1", "value1")
        store.commit(txn1)

        txn2 = store.begin()
        store.delete(txn2, "key1")
        store.commit(txn2)

        store.crash()
        store.recover()
        assert store.get("key1") is None

    def test_recover_returns_stats(self):
        """Recovery returns meaningful statistics."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "a", 1)
        store.put(txn1, "b", 2)
        store.commit(txn1)

        txn2 = store.begin()
        store.put(txn2, "c", 3)
        # Uncommitted

        store.crash()
        stats = store.recover()
        assert stats["records_replayed"] >= 2
        assert stats["transactions_recovered"] >= 1
        assert stats["transactions_lost"] >= 1
        assert stats["keys_recovered"] >= 2

    def test_multiple_crashes_and_recoveries(self):
        """Store can crash and recover multiple times."""
        store = WALKeyValueStore()

        # First cycle
        txn = store.begin()
        store.put(txn, "key1", "v1")
        store.commit(txn)
        store.crash()
        store.recover()
        assert store.get("key1") == "v1"

        # Second cycle
        txn = store.begin()
        store.put(txn, "key2", "v2")
        store.commit(txn)
        store.crash()
        store.recover()
        assert store.get("key1") == "v1"
        assert store.get("key2") == "v2"

    def test_crash_during_transaction(self):
        """Crash during an active transaction loses that transaction."""
        store = WALKeyValueStore()
        txn1 = store.begin()
        store.put(txn1, "safe_key", "safe_value")
        store.commit(txn1)

        txn2 = store.begin()
        store.put(txn2, "unsafe_key", "unsafe_value")
        store.put(txn2, "safe_key", "overwritten")
        # txn2 active, crash

        store.crash()
        store.recover()
        assert store.get("safe_key") == "safe_value"  # Original value
        assert store.get("unsafe_key") is None


# --- Batched Durability Tests ---


class TestBatchedDurability:
    """Tests for batched fsync mode and data loss characteristics."""

    def test_batched_mode_loses_unflushed(self):
        """In batched mode, unflushed transactions are lost on crash."""
        store = WALKeyValueStore(fsync_per_write=False)
        txn = store.begin()
        store.put(txn, "key1", "value1")
        store.commit(txn)
        # Not flushed yet!

        lost = store.crash()
        assert lost > 0
        store.recover()
        # Transaction was committed but WAL wasn't flushed → data lost
        assert store.get("key1") is None

    def test_batched_mode_preserves_flushed(self):
        """In batched mode, flushed transactions survive crashes."""
        store = WALKeyValueStore(fsync_per_write=False)
        txn = store.begin()
        store.put(txn, "key1", "value1")
        store.commit(txn)
        store.wal.flush()

        store.crash()
        store.recover()
        assert store.get("key1") == "value1"


# --- Durability Comparison Tests ---


class TestCompareDurabilityModes:
    """Tests for the durability mode comparison function."""

    def test_returns_correct_structure(self):
        """compare_durability_modes returns expected structure."""
        result = compare_durability_modes(num_transactions=10, ops_per_transaction=3)
        assert "per_write" in result
        assert "per_batch" in result
        assert "fsync_count" in result["per_write"]
        assert "committed_transactions" in result["per_write"]

    def test_per_write_more_fsyncs(self):
        """Per-write mode uses more fsyncs than batched mode."""
        result = compare_durability_modes(num_transactions=20, ops_per_transaction=5)
        assert result["per_write"]["fsync_count"] > result["per_batch"]["fsync_count"]

    def test_per_batch_may_lose_data(self):
        """Batched mode may lose more transactions on crash."""
        result = compare_durability_modes(num_transactions=50, ops_per_transaction=3)
        # Per-write should lose fewer (or zero) transactions
        assert result["per_write"]["transactions_lost_on_crash"] <= result["per_batch"]["transactions_lost_on_crash"]
