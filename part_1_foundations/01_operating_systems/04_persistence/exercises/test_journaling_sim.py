"""
Tests for Journaling Simulator — WAL with Crash Recovery.

These tests define the specification. The learner implements journaling_sim.py
to pass these tests.

Run with: pytest test_journaling_sim.py -v
"""

from __future__ import annotations

import pytest

from journaling_sim import (
    CrashError,
    CrashPoint,
    JournalingKVStore,
    RecoveryStats,
    WALEntryState,
    simulate_crash_recovery,
)


# ---------------------------------------------------------------------------
# Basic construction
# ---------------------------------------------------------------------------


class TestConstruction:
    def test_creates_empty_store(self) -> None:
        store = JournalingKVStore()
        assert store.wal_size == 0
        assert store.get_data_store() == {}

    def test_creates_with_per_write_fsync(self) -> None:
        store = JournalingKVStore(fsync_mode="per_write")
        assert store.wal_size == 0

    def test_creates_with_per_batch_fsync(self) -> None:
        store = JournalingKVStore(fsync_mode="per_batch")
        assert store.wal_size == 0

    def test_creates_with_none_fsync(self) -> None:
        store = JournalingKVStore(fsync_mode="none")
        assert store.wal_size == 0

    def test_rejects_invalid_fsync_mode(self) -> None:
        with pytest.raises(ValueError):
            JournalingKVStore(fsync_mode="invalid")


# ---------------------------------------------------------------------------
# Normal write and read operations
# ---------------------------------------------------------------------------


class TestNormalOperations:
    def test_write_and_read(self) -> None:
        store = JournalingKVStore()
        store.write("name", "alice")
        assert store.read("name") == "alice"

    def test_read_nonexistent_key(self) -> None:
        store = JournalingKVStore()
        assert store.read("missing") is None

    def test_overwrite_existing_key(self) -> None:
        store = JournalingKVStore()
        store.write("key", "v1")
        store.write("key", "v2")
        assert store.read("key") == "v2"

    def test_multiple_keys(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")
        store.write("b", "2")
        store.write("c", "3")
        assert store.read("a") == "1"
        assert store.read("b") == "2"
        assert store.read("c") == "3"

    def test_write_returns_sequence_number(self) -> None:
        store = JournalingKVStore()
        lsn1 = store.write("a", "1")
        lsn2 = store.write("b", "2")
        lsn3 = store.write("c", "3")
        assert lsn1 < lsn2 < lsn3

    def test_wal_entries_created(self) -> None:
        store = JournalingKVStore()
        store.write("key", "value")
        entries = store.get_wal_entries()
        assert len(entries) == 1
        assert entries[0].key == "key"
        assert entries[0].value == "value"
        assert entries[0].state == WALEntryState.CHECKPOINTED

    def test_wal_tracks_old_value(self) -> None:
        store = JournalingKVStore()
        store.write("key", "v1")
        store.write("key", "v2")
        entries = store.get_wal_entries()
        assert len(entries) == 2
        assert entries[0].old_value is None  # First write, no old value
        assert entries[1].old_value == "v1"  # Overwrite, old value was v1

    def test_data_store_snapshot(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")
        store.write("b", "2")
        data = store.get_data_store()
        assert data == {"a": "1", "b": "2"}
        # Verify it's a copy, not a reference
        data["c"] = "3"
        assert store.read("c") is None


# ---------------------------------------------------------------------------
# Crash simulation — BEFORE_WAL_WRITE
# ---------------------------------------------------------------------------


class TestCrashBeforeWALWrite:
    def test_crash_before_wal_loses_write(self) -> None:
        store = JournalingKVStore()
        store.write("existing", "safe")

        with pytest.raises(CrashError):
            store.write("new_key", "lost_value", crash_point=CrashPoint.BEFORE_WAL_WRITE)

        # The key should not exist — crash happened before WAL write
        assert store.read("new_key") is None
        # Existing data should be unaffected
        assert store.read("existing") == "safe"

    def test_no_wal_entry_created(self) -> None:
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.BEFORE_WAL_WRITE)
        assert store.wal_size == 0

    def test_recovery_after_before_wal_crash(self) -> None:
        store = JournalingKVStore()
        store.write("safe_key", "safe_value")
        with pytest.raises(CrashError):
            store.write("lost_key", "lost_value", crash_point=CrashPoint.BEFORE_WAL_WRITE)

        stats = store.recover()
        assert store.read("safe_key") == "safe_value"
        assert store.read("lost_key") is None


# ---------------------------------------------------------------------------
# Crash simulation — AFTER_WAL_WRITE (uncommitted)
# ---------------------------------------------------------------------------


class TestCrashAfterWALWrite:
    def test_crash_after_wal_write_creates_pending_entry(self) -> None:
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_WAL_WRITE)

        entries = store.get_wal_entries()
        assert len(entries) == 1
        assert entries[0].state == WALEntryState.PENDING

    def test_data_not_updated_after_wal_write_crash(self) -> None:
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_WAL_WRITE)
        assert store.read("key") is None

    def test_recovery_discards_uncommitted_entry(self) -> None:
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_WAL_WRITE)

        stats = store.recover()
        assert stats.entries_discarded == 1
        assert stats.entries_replayed == 0
        assert store.read("key") is None


# ---------------------------------------------------------------------------
# Crash simulation — AFTER_WAL_COMMIT
# ---------------------------------------------------------------------------


class TestCrashAfterWALCommit:
    def test_crash_after_commit_creates_committed_entry(self) -> None:
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        entries = store.get_wal_entries()
        assert len(entries) == 1
        assert entries[0].state == WALEntryState.COMMITTED

    def test_data_not_updated_after_commit_crash(self) -> None:
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_WAL_COMMIT)
        # Data store should not have the value yet (crash before data write)
        assert store.read("key") is None

    def test_recovery_replays_committed_entry(self) -> None:
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats = store.recover()
        assert stats.entries_replayed == 1
        assert stats.entries_discarded == 0
        assert store.read("key") == "value"

    def test_recovery_preserves_existing_data(self) -> None:
        store = JournalingKVStore()
        store.write("existing", "data")

        with pytest.raises(CrashError):
            store.write("new_key", "new_value", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats = store.recover()
        assert store.read("existing") == "data"
        assert store.read("new_key") == "new_value"


# ---------------------------------------------------------------------------
# Crash simulation — AFTER_DATA_WRITE
# ---------------------------------------------------------------------------


class TestCrashAfterDataWrite:
    def test_data_written_but_not_checkpointed(self) -> None:
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_DATA_WRITE)

        # Data WAS written before crash
        assert store.read("key") == "value"
        # But WAL entry is still COMMITTED, not CHECKPOINTED
        entries = store.get_wal_entries()
        assert len(entries) == 1
        assert entries[0].state == WALEntryState.COMMITTED

    def test_recovery_after_data_write_crash(self) -> None:
        """Recovery should replay the committed entry (idempotent)."""
        store = JournalingKVStore()
        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_DATA_WRITE)

        stats = store.recover()
        # Entry was committed, so it should be replayed (even if data was already written)
        assert stats.entries_replayed == 1
        assert store.read("key") == "value"


# ---------------------------------------------------------------------------
# Recovery correctness
# ---------------------------------------------------------------------------


class TestRecovery:
    def test_recovery_on_clean_store(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")
        store.write("b", "2")
        stats = store.recover()
        assert stats.entries_replayed == 0
        assert stats.entries_discarded == 0
        assert stats.entries_already_applied >= 0

    def test_recovery_stats_complete(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")  # Will be CHECKPOINTED

        with pytest.raises(CrashError):
            store.write("b", "2", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        with pytest.raises(CrashError):
            store.write("c", "3", crash_point=CrashPoint.AFTER_WAL_WRITE)

        stats = store.recover()
        assert isinstance(stats, RecoveryStats)
        assert stats.wal_entries_found == 3
        assert stats.entries_replayed == 1  # "b" — committed
        assert stats.entries_discarded == 1  # "c" — pending
        assert stats.data_store_size_after == 2  # "a" + "b"

    def test_recovery_is_idempotent(self) -> None:
        """Running recovery twice should produce the same result."""
        store = JournalingKVStore()
        store.write("a", "1")

        with pytest.raises(CrashError):
            store.write("b", "2", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats1 = store.recover()
        assert store.read("b") == "2"

        stats2 = store.recover()
        assert store.read("b") == "2"
        # Second recovery should find nothing to replay
        assert stats2.entries_replayed == 0

    def test_recovery_replays_multiple_committed_entries(self) -> None:
        store = JournalingKVStore()

        # Write normally
        store.write("a", "1")

        # Simulate a scenario with multiple committed but not checkpointed entries
        # by crashing after data write (COMMITTED state)
        with pytest.raises(CrashError):
            store.write("b", "2", crash_point=CrashPoint.AFTER_DATA_WRITE)

        with pytest.raises(CrashError):
            store.write("c", "3", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats = store.recover()
        assert stats.entries_replayed == 2  # b and c
        assert store.read("a") == "1"
        assert store.read("b") == "2"
        assert store.read("c") == "3"

    def test_recovery_handles_overwrite_correctly(self) -> None:
        """If WAL has old and new values for same key, replay should apply latest."""
        store = JournalingKVStore()
        store.write("key", "v1")

        with pytest.raises(CrashError):
            store.write("key", "v2", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats = store.recover()
        assert store.read("key") == "v2"


# ---------------------------------------------------------------------------
# Checkpoint
# ---------------------------------------------------------------------------


class TestCheckpoint:
    def test_checkpoint_marks_entries_as_checkpointed(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")
        store.write("b", "2")
        entries = store.get_wal_entries()
        # Normal writes should already be checkpointed
        for entry in entries:
            assert entry.state == WALEntryState.CHECKPOINTED

    def test_checkpoint_applies_committed_entries(self) -> None:
        store = JournalingKVStore()

        with pytest.raises(CrashError):
            store.write("key", "value", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        # Before checkpoint, data is not in store
        assert store.read("key") is None

        num_checkpointed = store.checkpoint()
        assert num_checkpointed == 1
        assert store.read("key") == "value"

    def test_checkpoint_returns_zero_when_nothing_to_do(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")
        num = store.checkpoint()
        assert num == 0  # Already checkpointed from normal write


# ---------------------------------------------------------------------------
# WAL truncation
# ---------------------------------------------------------------------------


class TestWALTruncation:
    def test_clear_checkpointed_entries(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")
        store.write("b", "2")
        store.write("c", "3")
        assert store.wal_size == 3

        removed = store.clear_checkpointed_entries()
        assert removed == 3
        assert store.wal_size == 0
        # Data should still be readable
        assert store.read("a") == "1"
        assert store.read("b") == "2"

    def test_clear_preserves_non_checkpointed(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")  # CHECKPOINTED

        with pytest.raises(CrashError):
            store.write("b", "2", crash_point=CrashPoint.AFTER_WAL_COMMIT)  # COMMITTED

        with pytest.raises(CrashError):
            store.write("c", "3", crash_point=CrashPoint.AFTER_WAL_WRITE)  # PENDING

        removed = store.clear_checkpointed_entries()
        assert removed == 1  # Only "a" was checkpointed
        assert store.wal_size == 2  # "b" (COMMITTED) and "c" (PENDING) remain


# ---------------------------------------------------------------------------
# Batch write
# ---------------------------------------------------------------------------


class TestBatchWrite:
    def test_batch_write_normal(self) -> None:
        store = JournalingKVStore(fsync_mode="per_batch")
        lsns = store.batch_write([("a", "1"), ("b", "2"), ("c", "3")])
        assert len(lsns) == 3
        assert store.read("a") == "1"
        assert store.read("b") == "2"
        assert store.read("c") == "3"

    def test_batch_write_sequence_numbers_increasing(self) -> None:
        store = JournalingKVStore(fsync_mode="per_batch")
        lsns = store.batch_write([("a", "1"), ("b", "2"), ("c", "3")])
        assert lsns[0] < lsns[1] < lsns[2]

    def test_batch_write_crash_after_n(self) -> None:
        store = JournalingKVStore(fsync_mode="per_batch")
        with pytest.raises(CrashError):
            store.batch_write(
                [("a", "1"), ("b", "2"), ("c", "3")],
                crash_point=CrashPoint.AFTER_WAL_WRITE,
                crash_after_n=2,
            )

        # First 2 entries should be in WAL (possibly uncommitted)
        # The exact behavior depends on implementation, but at minimum
        # we should not have corrupted state
        stats = store.recover()
        # After recovery, check consistency
        data = store.get_data_store()
        # All keys in data store should have valid values
        for key, value in data.items():
            assert isinstance(value, str)

    def test_batch_write_all_or_nothing_on_commit_crash(self) -> None:
        """If crash happens before batch commit, no entries should be committed."""
        store = JournalingKVStore(fsync_mode="per_batch")
        with pytest.raises(CrashError):
            store.batch_write(
                [("a", "1"), ("b", "2"), ("c", "3")],
                crash_point=CrashPoint.AFTER_WAL_WRITE,
            )

        # Recovery should discard uncommitted entries
        stats = store.recover()
        assert stats.entries_replayed == 0


# ---------------------------------------------------------------------------
# simulate_crash_recovery integration
# ---------------------------------------------------------------------------


class TestSimulateCrashRecovery:
    def test_crash_after_all_operations(self) -> None:
        """All operations complete before crash — all data survives."""
        operations = [("a", "1"), ("b", "2"), ("c", "3")]
        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=3,
            crash_point=CrashPoint.BEFORE_WAL_WRITE,
        )
        assert data == {"a": "1", "b": "2", "c": "3"}

    def test_crash_loses_uncommitted_write(self) -> None:
        operations = [("a", "1"), ("b", "2"), ("c", "3")]
        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=2,
            crash_point=CrashPoint.BEFORE_WAL_WRITE,
        )
        assert data == {"a": "1", "b": "2"}
        assert "c" not in data

    def test_crash_after_wal_commit_recovers_data(self) -> None:
        operations = [("a", "1"), ("b", "2"), ("c", "3")]
        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=2,
            crash_point=CrashPoint.AFTER_WAL_COMMIT,
        )
        # "c" was committed to WAL before crash — recovery should replay it
        assert data == {"a": "1", "b": "2", "c": "3"}
        assert stats.entries_replayed >= 1

    def test_crash_after_wal_write_loses_data(self) -> None:
        operations = [("a", "1"), ("b", "2"), ("c", "3")]
        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=2,
            crash_point=CrashPoint.AFTER_WAL_WRITE,
        )
        # "c" written to WAL but not committed — should be discarded
        assert data == {"a": "1", "b": "2"}
        assert stats.entries_discarded >= 1

    def test_crash_with_no_prior_operations(self) -> None:
        operations = [("a", "1")]
        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=0,
            crash_point=CrashPoint.BEFORE_WAL_WRITE,
        )
        assert data == {}

    def test_crash_preserves_all_prior_writes(self) -> None:
        """Operations before crash_after should all be durable."""
        operations = [(f"key_{i}", f"val_{i}") for i in range(10)]
        data, stats = simulate_crash_recovery(
            operations=operations,
            crash_after=7,
            crash_point=CrashPoint.BEFORE_WAL_WRITE,
        )
        for i in range(7):
            assert data[f"key_{i}"] == f"val_{i}"
        assert f"key_7" not in data


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_empty_value(self) -> None:
        store = JournalingKVStore()
        store.write("key", "")
        assert store.read("key") == ""

    def test_overwrite_same_key_many_times(self) -> None:
        store = JournalingKVStore()
        for i in range(100):
            store.write("key", str(i))
        assert store.read("key") == "99"
        assert store.wal_size == 100

    def test_recover_empty_wal(self) -> None:
        store = JournalingKVStore()
        stats = store.recover()
        assert stats.entries_replayed == 0
        assert stats.entries_discarded == 0
        assert stats.wal_entries_found == 0

    def test_clear_empty_wal(self) -> None:
        store = JournalingKVStore()
        removed = store.clear_checkpointed_entries()
        assert removed == 0

    def test_wal_entries_returns_copy(self) -> None:
        store = JournalingKVStore()
        store.write("a", "1")
        entries = store.get_wal_entries()
        entries.clear()
        assert store.wal_size == 1  # Original WAL unaffected

    def test_crash_on_overwrite_recovers_new_value(self) -> None:
        store = JournalingKVStore()
        store.write("key", "old")

        with pytest.raises(CrashError):
            store.write("key", "new", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats = store.recover()
        assert store.read("key") == "new"

    def test_many_writes_then_crash_then_recovery(self) -> None:
        """Stress test: many writes, crash, verify recovery."""
        store = JournalingKVStore()
        for i in range(50):
            store.write(f"key_{i}", f"val_{i}")

        with pytest.raises(CrashError):
            store.write("key_50", "val_50", crash_point=CrashPoint.AFTER_WAL_COMMIT)

        stats = store.recover()
        for i in range(51):
            assert store.read(f"key_{i}") == f"val_{i}"
