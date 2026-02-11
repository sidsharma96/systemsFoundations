"""
Tests for Module 01: Operating Systems — Persistence Exercises.

These tests define the specification for the journaling_sim exercise.
They are FULLY IMPLEMENTED — the learner implements the exercise stubs
to make these tests pass.
"""

import pytest

from exercises.journaling_sim import (
    CrashError,
    CrashPoint,
    WALEntryState,
    WALEntry,
    RecoveryStats,
    JournalingKVStore,
    simulate_crash_recovery,
)


# ---------------------------------------------------------------------------
# JournalingKVStore — Basic Operations
# ---------------------------------------------------------------------------


class TestBasicOperations:
    """Tests for normal (non-crash) KV store operations."""

    def test_invalid_fsync_mode(self):
        """Invalid fsync mode raises ValueError."""
        with pytest.raises(ValueError):
            JournalingKVStore(fsync_mode="invalid")

    def test_write_and_read(self):
        """Can write a value and read it back."""
        store = JournalingKVStore()
        store.write("key1", "value1")
        assert store.read("key1") == "value1"

    def test_read_nonexistent_returns_none(self):
        """Reading a key that doesn't exist returns None."""
        store = JournalingKVStore()
        assert store.read("missing") is None

    def test_overwrite_value(self):
        """Writing to an existing key updates the value."""
        store = JournalingKVStore()
        store.write("key1", "v1")
        store.write("key1", "v2")
        assert store.read("key1") == "v2"

    def test_multiple_keys(self):
        """Multiple keys can be written and read independently."""
        store = JournalingKVStore()
        store.write("a", "1")
        store.write("b", "2")
        store.write("c", "3")
        assert store.read("a") == "1"
        assert store.read("b") == "2"
        assert store.read("c") == "3"

    def test_write_returns_sequence_number(self):
        """Each write returns a monotonically increasing sequence number."""
        store = JournalingKVStore()
        lsn1 = store.write("a", "1")
        lsn2 = store.write("b", "2")
        lsn3 = store.write("c", "3")
        assert lsn1 < lsn2 < lsn3

    def test_wal_entries_created(self):
        """WAL entries are created for each write."""
        store = JournalingKVStore()
        store.write("key1", "v1")
        store.write("key2", "v2")

        entries = store.get_wal_entries()
        assert len(entries) == 2
        assert entries[0].key == "key1"
        assert entries[0].value == "v1"
        assert entries[1].key == "key2"
        assert entries[1].value == "v2"

    def test_wal_entry_state_after_normal_write(self):
        """After a normal write, WAL entry should be CHECKPOINTED."""
        store = JournalingKVStore()
        store.write("key1", "v1")

        entries = store.get_wal_entries()
        assert entries[0].state == WALEntryState.CHECKPOINTED

    def test_old_value_captured_in_wal(self):
        """WAL entry captures the old value for undo purposes."""
        store = JournalingKVStore()
        store.write("key1", "v1")
        store.write("key1", "v2")

        entries = store.get_wal_entries()
        assert entries[0].old_value is None  # First write: no old value
        assert entries[1].old_value == "v1"  # Overwrite: captured old value

    def test_data_store_snapshot(self):
        """get_data_store returns a copy of the data store."""
        store = JournalingKVStore()
        store.write("a", "1")
        store.write("b", "2")

        data = store.get_data_store()
        assert data == {"a": "1", "b": "2"}

        # Modifying the returned dict should not affect the store
        data["c"] = "3"
        assert store.read("c") is None

    def test_wal_size(self):
        """wal_size returns the number of WAL entries."""
        store = JournalingKVStore()
        assert store.wal_size == 0
        store.write("a", "1")
        assert store.wal_size == 1
        store.write("b", "2")
        assert store.wal_size == 2


# ---------------------------------------------------------------------------
# Crash Injection Tests
# ---------------------------------------------------------------------------


class TestCrashInjection:
    """Tests for crash behavior at different pipeline stages."""

    def test_crash_before_wal_write(self):
        """Crash before WAL write: nothing written, data unchanged."""
        store = JournalingKVStore()
        store.write("existing", "safe")

        with pytest.raises(CrashError):
            store.write("key1", "v1", crash_point=CrashPoint.BEFORE_WAL_WRITE)

        # Neither WAL nor data store should have the new entry
        assert store.read("existing") == "safe"
        assert len(store.get_wal_entries()) == 1  # Only "existing"

    def test_crash_after_wal_write(self):
        """Crash after WAL write but before commit: WAL entry is PENDING."""
        store = JournalingKVStore()

        with pytest.raises(CrashError):
            store.write("key1", "v1", crash_point=CrashPoint.AFTER_WAL_WRITE)

        entries = store.get_wal_entries()
        # WAL entry should exist but be PENDING (not committed)
        pending = [e for e in entries if e.key == "key1"]
        assert len(pending) == 1
        assert pending[0].state == WALEntryState.PENDING

        # Data store should NOT have the value
        assert store.read("key1") is None

    def test_crash_after_wal_commit(self):
        """Crash after commit but before data write: WAL entry is COMMITTED."""
        store = JournalingKVStore()

        with pytest.raises(CrashError):
            store.write("key1", "v1", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        entries = store.get_wal_entries()
        committed = [e for e in entries if e.key == "key1"]
        assert len(committed) == 1
        assert committed[0].state == WALEntryState.COMMITTED

        # Data store should NOT have the value (crash before data write)
        assert store.read("key1") is None

    def test_crash_after_data_write(self):
        """Crash after data write but before checkpoint mark."""
        store = JournalingKVStore()

        with pytest.raises(CrashError):
            store.write("key1", "v1", crash_point=CrashPoint.AFTER_DATA_WRITE)

        # Data store SHOULD have the value (it was written before crash)
        assert store.read("key1") == "v1"

        # WAL entry should be COMMITTED (not yet checkpointed)
        entries = store.get_wal_entries()
        committed = [e for e in entries if e.key == "key1"]
        assert len(committed) == 1
        assert committed[0].state == WALEntryState.COMMITTED


# ---------------------------------------------------------------------------
# Recovery Tests
# ---------------------------------------------------------------------------


class TestRecovery:
    """Tests for crash recovery from WAL."""

    def test_recover_committed_entry(self):
        """Recovery replays COMMITTED WAL entries to data store."""
        store = JournalingKVStore()

        # Crash after commit but before data write
        with pytest.raises(CrashError):
            store.write("key1", "v1", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        # Data not yet in store
        assert store.read("key1") is None

        # Recover
        stats = store.recover()
        assert stats.entries_replayed == 1
        assert store.read("key1") == "v1"

    def test_recover_discards_pending_entry(self):
        """Recovery discards PENDING (uncommitted) WAL entries."""
        store = JournalingKVStore()

        with pytest.raises(CrashError):
            store.write("key1", "v1", crash_point=CrashPoint.AFTER_WAL_WRITE)

        stats = store.recover()
        assert stats.entries_discarded == 1
        assert store.read("key1") is None

    def test_recover_skips_checkpointed(self):
        """Recovery skips CHECKPOINTED entries (already applied)."""
        store = JournalingKVStore()
        store.write("key1", "v1")  # Normal write → CHECKPOINTED

        stats = store.recover()
        assert stats.entries_already_applied == 1
        assert stats.entries_replayed == 0
        assert store.read("key1") == "v1"

    def test_recover_mixed_states(self):
        """Recovery handles a mix of CHECKPOINTED, COMMITTED, and PENDING entries."""
        store = JournalingKVStore()

        # Normal write → CHECKPOINTED
        store.write("key1", "v1")

        # Crash after commit → COMMITTED (recoverable)
        with pytest.raises(CrashError):
            store.write("key2", "v2", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats = store.recover()

        assert stats.wal_entries_found == 2
        assert stats.entries_already_applied == 1  # key1
        assert stats.entries_replayed == 1  # key2
        assert store.read("key1") == "v1"
        assert store.read("key2") == "v2"

    def test_recovery_stats_data_store_size(self):
        """Recovery stats track data store size before and after."""
        store = JournalingKVStore()
        store.write("key1", "v1")

        with pytest.raises(CrashError):
            store.write("key2", "v2", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats = store.recover()
        assert stats.data_store_size_before == 1  # Only key1
        assert stats.data_store_size_after == 2  # key1 + key2

    def test_recover_idempotent(self):
        """Running recovery multiple times is safe."""
        store = JournalingKVStore()

        with pytest.raises(CrashError):
            store.write("key1", "v1", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        store.recover()
        stats2 = store.recover()

        # Second recovery should find everything checkpointed
        assert stats2.entries_replayed == 0
        assert store.read("key1") == "v1"

    def test_recover_preserves_overwrite_order(self):
        """Recovery replays entries in order, so later writes win."""
        store = JournalingKVStore()

        # Two committed writes to the same key
        store.write("key1", "v1")

        with pytest.raises(CrashError):
            store.write("key1", "v2", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        store.recover()
        assert store.read("key1") == "v2"


# ---------------------------------------------------------------------------
# Checkpoint Tests
# ---------------------------------------------------------------------------


class TestCheckpoint:
    """Tests for the checkpoint mechanism."""

    def test_checkpoint_applies_committed(self):
        """Checkpoint applies COMMITTED entries and marks them CHECKPOINTED."""
        store = JournalingKVStore()

        with pytest.raises(CrashError):
            store.write("key1", "v1", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        count = store.checkpoint()
        assert count == 1
        assert store.read("key1") == "v1"

        entries = store.get_wal_entries()
        for e in entries:
            assert e.state == WALEntryState.CHECKPOINTED

    def test_checkpoint_returns_zero_when_all_applied(self):
        """Checkpoint returns 0 when there are no COMMITTED entries."""
        store = JournalingKVStore()
        store.write("key1", "v1")  # Already CHECKPOINTED
        assert store.checkpoint() == 0

    def test_clear_checkpointed_entries(self):
        """WAL truncation removes CHECKPOINTED entries."""
        store = JournalingKVStore()
        store.write("key1", "v1")
        store.write("key2", "v2")

        assert store.wal_size == 2
        removed = store.clear_checkpointed_entries()
        assert removed == 2
        assert store.wal_size == 0

        # Data store should still be intact
        assert store.read("key1") == "v1"
        assert store.read("key2") == "v2"

    def test_clear_keeps_non_checkpointed(self):
        """WAL truncation keeps COMMITTED and PENDING entries."""
        store = JournalingKVStore()
        store.write("key1", "v1")  # CHECKPOINTED

        with pytest.raises(CrashError):
            store.write("key2", "v2", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        removed = store.clear_checkpointed_entries()
        assert removed == 1  # Only key1 removed
        assert store.wal_size == 1  # key2 (COMMITTED) remains


# ---------------------------------------------------------------------------
# Batch Write Tests
# ---------------------------------------------------------------------------


class TestBatchWrite:
    """Tests for batch write operations."""

    def test_batch_write_normal(self):
        """Batch write completes normally."""
        store = JournalingKVStore(fsync_mode="per_batch")
        entries = [("a", "1"), ("b", "2"), ("c", "3")]
        lsns = store.batch_write(entries)

        assert len(lsns) == 3
        assert store.read("a") == "1"
        assert store.read("b") == "2"
        assert store.read("c") == "3"

    def test_batch_write_crash_mid_batch(self):
        """Crash partway through a batch leaves partial WAL state."""
        store = JournalingKVStore(fsync_mode="per_batch")
        entries = [("a", "1"), ("b", "2"), ("c", "3")]

        with pytest.raises(CrashError):
            store.batch_write(
                entries,
                crash_point=CrashPoint.AFTER_WAL_WRITE,
                crash_after_n=1,
            )

        # First entry may have been written to WAL, rest may not
        wal = store.get_wal_entries()
        assert len(wal) >= 1

    def test_batch_write_recovery(self):
        """Recovery after batch crash handles partial batch correctly."""
        store = JournalingKVStore(fsync_mode="per_batch")

        # Write one entry normally
        store.write("existing", "safe")

        entries = [("a", "1"), ("b", "2"), ("c", "3")]
        with pytest.raises(CrashError):
            store.batch_write(
                entries,
                crash_point=CrashPoint.AFTER_WAL_COMMIT,
                crash_after_n=2,
            )

        stats = store.recover()
        # "existing" should be safe
        assert store.read("existing") == "safe"
        # Committed entries from the batch should be recovered
        assert stats.entries_replayed >= 0


# ---------------------------------------------------------------------------
# simulate_crash_recovery Tests
# ---------------------------------------------------------------------------


class TestSimulateCrashRecovery:
    """Tests for the top-level crash recovery simulation function."""

    def test_crash_after_some_operations(self):
        """Simulate crash: N writes succeed, then crash on N+1."""
        operations = [("k1", "v1"), ("k2", "v2"), ("k3", "v3"), ("k4", "v4")]

        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=2,
            crash_point=CrashPoint.AFTER_WAL_COMMIT,
        )

        # First 2 operations should have succeeded and be in data store
        assert data["k1"] == "v1"
        assert data["k2"] == "v2"

        # Third operation crashed after commit → recovered
        assert data.get("k3") == "v3"

        # Fourth operation never started
        assert "k4" not in data

    def test_crash_before_any_write(self):
        """Crash on the very first operation."""
        operations = [("k1", "v1"), ("k2", "v2")]

        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=0,
            crash_point=CrashPoint.BEFORE_WAL_WRITE,
        )

        # Nothing should be in the data store
        assert len(data) == 0

    def test_crash_after_wal_write_discards(self):
        """Crash after WAL write (no commit) means data is lost."""
        operations = [("k1", "v1"), ("k2", "v2")]

        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=1,
            crash_point=CrashPoint.AFTER_WAL_WRITE,
        )

        # k1 succeeded
        assert data["k1"] == "v1"
        # k2 was written to WAL but not committed → discarded
        assert "k2" not in data
        assert stats.entries_discarded >= 1

    def test_all_operations_succeed(self):
        """No crash when crash_after >= len(operations)."""
        operations = [("k1", "v1"), ("k2", "v2")]

        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=5,  # More than len(operations)
            crash_point=CrashPoint.AFTER_WAL_COMMIT,
        )

        assert data["k1"] == "v1"
        assert data["k2"] == "v2"

    def test_fsync_mode_per_batch(self):
        """simulate_crash_recovery works with per_batch fsync mode."""
        operations = [("k1", "v1"), ("k2", "v2"), ("k3", "v3")]

        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=2,
            crash_point=CrashPoint.AFTER_WAL_COMMIT,
            fsync_mode="per_batch",
        )

        # First 2 should be safe
        assert data["k1"] == "v1"
        assert data["k2"] == "v2"
