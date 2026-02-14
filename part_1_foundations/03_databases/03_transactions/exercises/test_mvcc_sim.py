"""Tests for the MVCC Simulator exercise."""

import pytest

from mvcc_sim import (
    TransactionStatus,
    RowVersion,
    Transaction,
    MVCCStore,
    demonstrate_write_skew,
)


# --- Basic Transaction Tests ---


class TestMVCCBasicOperations:
    """Tests for basic MVCC operations."""

    def test_begin_returns_txn_id(self):
        """begin() returns a unique transaction ID."""
        store = MVCCStore()
        txn1 = store.begin()
        txn2 = store.begin()
        assert txn1 != txn2

    def test_write_and_read_same_txn(self):
        """A transaction can read its own writes."""
        store = MVCCStore()
        txn = store.begin()
        store.write(txn, "key1", "value1")
        result = store.read(txn, "key1")
        assert result == "value1"

    def test_read_nonexistent_key(self):
        """Reading a nonexistent key returns None."""
        store = MVCCStore()
        txn = store.begin()
        result = store.read(txn, "nonexistent")
        assert result is None

    def test_committed_data_visible_to_new_txn(self):
        """Committed data is visible to new transactions."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "key1", "value1")
        store.commit(txn1)

        txn2 = store.begin()
        result = store.read(txn2, "key1")
        assert result == "value1"

    def test_uncommitted_data_not_visible_to_other_txn(self):
        """Uncommitted data is NOT visible to other transactions."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "key1", "value1")
        # Don't commit txn1

        txn2 = store.begin()
        result = store.read(txn2, "key1")
        assert result is None  # txn1's write is not visible

    def test_aborted_data_not_visible(self):
        """Aborted transaction's data is not visible to anyone."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "key1", "value1")
        store.abort(txn1)

        txn2 = store.begin()
        result = store.read(txn2, "key1")
        assert result is None


# --- Snapshot Isolation Tests ---


class TestSnapshotIsolation:
    """Tests for snapshot isolation behavior."""

    def test_snapshot_sees_committed_before_start(self):
        """Transaction sees data committed before it started."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", 100)
        store.commit(txn1)

        txn2 = store.begin()
        assert store.read(txn2, "x") == 100

    def test_snapshot_does_not_see_concurrent_commit(self):
        """Transaction does NOT see data committed after it started."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", 100)
        store.commit(txn1)

        txn2 = store.begin()  # Snapshot taken here

        txn3 = store.begin()
        store.write(txn3, "x", 200)
        store.commit(txn3)

        # txn2 should still see the value from before txn3's commit
        assert store.read(txn2, "x") == 100

    def test_repeatable_reads(self):
        """Same key read twice in same transaction returns same value."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", 100)
        store.commit(txn1)

        txn2 = store.begin()
        first_read = store.read(txn2, "x")

        # Another transaction modifies x
        txn3 = store.begin()
        store.write(txn3, "x", 200)
        store.commit(txn3)

        second_read = store.read(txn2, "x")
        assert first_read == second_read == 100

    def test_no_dirty_reads(self):
        """Cannot read uncommitted data from another transaction."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", "dirty_value")

        txn2 = store.begin()
        result = store.read(txn2, "x")
        assert result is None  # Not "dirty_value"

    def test_no_phantom_reads(self):
        """New keys inserted by concurrent transactions are not visible."""
        store = MVCCStore()
        txn1 = store.begin()

        # Another transaction inserts a new key
        txn2 = store.begin()
        store.write(txn2, "new_key", "phantom")
        store.commit(txn2)

        # txn1 should not see the new key
        result = store.read(txn1, "new_key")
        assert result is None


# --- Write Conflict Tests ---


class TestWriteConflicts:
    """Tests for write-write conflict detection (first-writer-wins)."""

    def test_first_writer_wins(self):
        """First transaction to write wins; second gets conflict."""
        store = MVCCStore()
        # Setup: create initial value
        setup = store.begin()
        store.write(setup, "x", 100)
        store.commit(setup)

        txn1 = store.begin()
        txn2 = store.begin()

        # Both read x
        store.read(txn1, "x")
        store.read(txn2, "x")

        # txn1 writes first
        assert store.write(txn1, "x", 200) is True
        store.commit(txn1)

        # txn2 tries to write — should conflict
        assert store.write(txn2, "x", 300) is False

    def test_no_conflict_on_different_keys(self):
        """Writing to different keys does not cause conflicts."""
        store = MVCCStore()
        txn1 = store.begin()
        txn2 = store.begin()

        assert store.write(txn1, "key_a", "value_a") is True
        assert store.write(txn2, "key_b", "value_b") is True

        store.commit(txn1)
        store.commit(txn2)

        txn3 = store.begin()
        assert store.read(txn3, "key_a") == "value_a"
        assert store.read(txn3, "key_b") == "value_b"

    def test_write_after_abort_succeeds(self):
        """After aborting a conflicting transaction, new writes succeed."""
        store = MVCCStore()
        setup = store.begin()
        store.write(setup, "x", 100)
        store.commit(setup)

        txn1 = store.begin()
        store.write(txn1, "x", 200)
        store.abort(txn1)

        txn2 = store.begin()
        result = store.write(txn2, "x", 300)
        assert result is True
        store.commit(txn2)

        txn3 = store.begin()
        assert store.read(txn3, "x") == 300


# --- Update and Delete Tests ---


class TestUpdateAndDelete:
    """Tests for update and delete operations."""

    def test_update_creates_new_version(self):
        """Updating a key creates a new version."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", "v1")
        store.commit(txn1)

        txn2 = store.begin()
        store.write(txn2, "x", "v2")
        store.commit(txn2)

        assert store.get_version_chain_length("x") >= 2

    def test_delete_makes_key_invisible(self):
        """Deleted key is not visible to new transactions."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", "value")
        store.commit(txn1)

        txn2 = store.begin()
        store.delete(txn2, "x")
        store.commit(txn2)

        txn3 = store.begin()
        assert store.read(txn3, "x") is None

    def test_delete_still_visible_to_older_snapshot(self):
        """Deleted key is still visible to transactions that started before deletion."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", "value")
        store.commit(txn1)

        txn2 = store.begin()  # Snapshot before delete

        txn3 = store.begin()
        store.delete(txn3, "x")
        store.commit(txn3)

        # txn2 should still see the value
        assert store.read(txn2, "x") == "value"


# --- Version Chain and Vacuum Tests ---


class TestVersionChainAndVacuum:
    """Tests for version chain management and vacuum."""

    def test_version_chain_grows(self):
        """Multiple updates grow the version chain."""
        store = MVCCStore()
        for i in range(5):
            txn = store.begin()
            store.write(txn, "x", f"v{i}")
            store.commit(txn)
        assert store.get_version_chain_length("x") >= 5

    def test_vacuum_removes_old_versions(self):
        """Vacuum removes versions no longer needed."""
        store = MVCCStore()
        for i in range(5):
            txn = store.begin()
            store.write(txn, "x", f"v{i}")
            store.commit(txn)

        # No active transactions, all old versions can be vacuumed
        removed = store.vacuum()
        assert removed > 0
        # Should keep at least the latest version
        assert store.get_version_chain_length("x") >= 1

    def test_vacuum_keeps_versions_for_active_txn(self):
        """Vacuum does not remove versions needed by active transactions."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", "v1")
        store.commit(txn1)

        old_txn = store.begin()  # This transaction sees v1

        txn2 = store.begin()
        store.write(txn2, "x", "v2")
        store.commit(txn2)

        txn3 = store.begin()
        store.write(txn3, "x", "v3")
        store.commit(txn3)

        # old_txn is still active and needs to see v1
        store.vacuum()
        # v1 should still be in the chain (needed by old_txn)
        assert store.read(old_txn, "x") == "v1"

    def test_nonexistent_key_chain_length(self):
        """Version chain length is 0 for nonexistent keys."""
        store = MVCCStore()
        assert store.get_version_chain_length("nonexistent") == 0

    def test_vacuum_removes_aborted_versions(self):
        """Vacuum removes versions from aborted transactions."""
        store = MVCCStore()
        txn1 = store.begin()
        store.write(txn1, "x", "aborted_value")
        store.abort(txn1)

        removed = store.vacuum()
        assert removed >= 1


# --- Write Skew Anomaly Test ---


class TestWriteSkew:
    """Tests for the write skew anomaly demonstration."""

    def test_write_skew_demonstration(self):
        """demonstrate_write_skew shows the anomaly."""
        result = demonstrate_write_skew()
        assert "doctor_alice_on_call" in result
        assert "doctor_bob_on_call" in result
        assert "constraint_violated" in result
        assert "explanation" in result

    def test_write_skew_violates_constraint(self):
        """Write skew results in the constraint being violated."""
        result = demonstrate_write_skew()
        # Under snapshot isolation, both doctors go off call
        assert result["constraint_violated"] is True
        # Neither doctor is on call
        assert result["doctor_alice_on_call"] is False
        assert result["doctor_bob_on_call"] is False

    def test_write_skew_has_explanation(self):
        """Write skew demonstration includes an explanation."""
        result = demonstrate_write_skew()
        assert len(result["explanation"]) > 0


# --- Error Handling Tests ---


class TestErrorHandling:
    """Tests for error handling in MVCC operations."""

    def test_read_with_invalid_txn(self):
        """Reading with a committed transaction raises ValueError."""
        store = MVCCStore()
        txn = store.begin()
        store.commit(txn)
        with pytest.raises(ValueError):
            store.read(txn, "key")

    def test_write_with_invalid_txn(self):
        """Writing with a committed transaction raises ValueError."""
        store = MVCCStore()
        txn = store.begin()
        store.commit(txn)
        with pytest.raises(ValueError):
            store.write(txn, "key", "value")

    def test_double_commit(self):
        """Committing an already committed transaction raises ValueError."""
        store = MVCCStore()
        txn = store.begin()
        store.commit(txn)
        with pytest.raises(ValueError):
            store.commit(txn)

    def test_double_abort(self):
        """Aborting an already aborted transaction raises ValueError."""
        store = MVCCStore()
        txn = store.begin()
        store.abort(txn)
        with pytest.raises(ValueError):
            store.abort(txn)
