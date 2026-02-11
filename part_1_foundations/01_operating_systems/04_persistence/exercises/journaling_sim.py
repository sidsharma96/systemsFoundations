"""
Journaling Simulator: Write-Ahead Log with Crash Recovery

Build a simulated Write-Ahead Log (WAL) system with crash recovery. The simulator
models the key mechanism that makes databases, filesystems, and message brokers
crash-safe: write a record of your intent BEFORE modifying the actual data.

System Design Connection:
    This is exactly how PostgreSQL, MySQL, and SQLite achieve crash safety:
    - PostgreSQL: WAL (pg_wal directory) → shared_buffers → data files
    - MySQL/InnoDB: redo log → buffer pool → tablespace files
    - SQLite: journal or WAL mode → database file
    - Kafka: the commit log IS both the WAL and the data — append-only segments

    Understanding WAL mechanics helps you reason about:
    - Durability guarantees (what survives a crash?)
    - Recovery time (how long to replay the WAL after crash?)
    - fsync trade-offs (per-write vs per-batch — latency vs throughput)
    - Checkpoint frequency (how much WAL to keep? how often to flush to data files?)

Implementation Notes:
    - The "disk" is simulated by dicts (data_store and wal_log)
    - Crashes are simulated by raising CrashError at controlled points
    - No actual file I/O — focus on the WAL protocol logic
    - Think about: what state is the WAL entry in when we crash?
      (not written, partially written, written but not committed,
       committed but not checkpointed)
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field


class CrashError(Exception):
    """Simulates a system crash at a specific point in the I/O pipeline."""

    pass


class CrashPoint(enum.Enum):
    """Points in the write pipeline where a crash can be injected.

    These represent the stages of a WAL write operation:
    1. BEFORE_WAL_WRITE — crash before anything is written
    2. AFTER_WAL_WRITE — WAL entry written but not committed (no TxEnd)
    3. AFTER_WAL_COMMIT — WAL committed (TxEnd written) but data not updated
    4. AFTER_DATA_WRITE — data updated but WAL entry not marked checkpointed
    5. NO_CRASH — no crash (normal operation)
    """

    BEFORE_WAL_WRITE = "before_wal_write"
    AFTER_WAL_WRITE = "after_wal_write"
    AFTER_WAL_COMMIT = "after_wal_commit"
    AFTER_DATA_WRITE = "after_data_write"
    NO_CRASH = "no_crash"


class WALEntryState(enum.Enum):
    """State of a WAL entry in its lifecycle.

    PENDING: written to WAL but not committed (no TxEnd marker)
    COMMITTED: TxEnd written — this entry MUST be applied during recovery
    CHECKPOINTED: data file updated — this entry can be discarded
    """

    PENDING = "pending"
    COMMITTED = "committed"
    CHECKPOINTED = "checkpointed"


@dataclass
class WALEntry:
    """A single entry in the Write-Ahead Log.

    Attributes:
        sequence_number: Monotonically increasing sequence number (LSN).
        key: The key being written.
        value: The new value being written.
        old_value: The previous value (for undo, if needed). None if key was new.
        state: Current state of this WAL entry.
        timestamp: Simulated timestamp for ordering.
    """

    sequence_number: int
    key: str
    value: str
    old_value: str | None
    state: WALEntryState = WALEntryState.PENDING
    timestamp: float = 0.0


@dataclass
class RecoveryStats:
    """Statistics from a crash recovery operation.

    Attributes:
        wal_entries_found: Total WAL entries found in the log.
        entries_replayed: Number of committed entries replayed to data store.
        entries_discarded: Number of uncommitted entries discarded.
        entries_already_applied: Number of checkpointed entries skipped.
        data_store_size_before: Number of keys in data store before recovery.
        data_store_size_after: Number of keys in data store after recovery.
    """

    wal_entries_found: int = 0
    entries_replayed: int = 0
    entries_discarded: int = 0
    entries_already_applied: int = 0
    data_store_size_before: int = 0
    data_store_size_after: int = 0


class JournalingKVStore:
    """A key-value store with Write-Ahead Logging for crash recovery.

    Every write goes to the WAL first, then to the data store. Crashes can be
    injected at any point in the write pipeline to test recovery.

    The WAL protocol:
    1. Write WAL entry (key, old_value, new_value) — state: PENDING
    2. Commit WAL entry (write TxEnd marker) — state: COMMITTED
    3. Apply to data store (update the actual data) — state: still COMMITTED
    4. Mark WAL entry as checkpointed — state: CHECKPOINTED

    Recovery: scan WAL, replay all COMMITTED entries, discard PENDING entries.

    Args:
        fsync_mode: How often to "fsync" the WAL.
            - "per_write": fsync after every WAL write (safest, slowest)
            - "per_batch": fsync after a batch of writes (faster, small window of loss)
            - "none": never fsync (fastest, most data loss risk — like Redis appendfsync no)

    HINT: The data store is a dict[str, str]. The WAL is a list[WALEntry].
    The crash_point parameter on write() controls where the CrashError is raised.
    """

    def __init__(self, fsync_mode: str = "per_write") -> None:
        """Initialize the journaling key-value store.

        Args:
            fsync_mode: One of "per_write", "per_batch", "none".

        Raises:
            ValueError: If fsync_mode is not recognized.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def write(
        self,
        key: str,
        value: str,
        crash_point: CrashPoint = CrashPoint.NO_CRASH,
    ) -> int:
        """Write a key-value pair using the WAL protocol.

        Protocol steps:
        1. Create WAL entry with PENDING state (capture old_value for undo)
        2. [crash_point == BEFORE_WAL_WRITE → crash before writing to WAL]
        3. Append entry to WAL
        4. [crash_point == AFTER_WAL_WRITE → crash after WAL write but before commit]
        5. Mark entry as COMMITTED (TxEnd equivalent)
        6. [crash_point == AFTER_WAL_COMMIT → crash after commit but before data write]
        7. Apply to data store (update the dict)
        8. [crash_point == AFTER_DATA_WRITE → crash after data write but before checkpoint]
        9. Mark entry as CHECKPOINTED

        Args:
            key: The key to write.
            value: The value to write.
            crash_point: Where to simulate a crash. NO_CRASH for normal operation.

        Returns:
            The sequence number (LSN) of the WAL entry.

        Raises:
            CrashError: If crash_point is not NO_CRASH, raised at the specified point.

        HINT: Follow the protocol steps above. At each crash point, check if
        crash_point matches and raise CrashError if so. The sequence number
        should be monotonically increasing.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def read(self, key: str) -> str | None:
        """Read a value from the data store.

        This reads from the data store directly (not the WAL). After a crash,
        the data store may be stale — recovery must be run first.

        Args:
            key: The key to look up.

        Returns:
            The value, or None if the key doesn't exist.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def recover(self) -> RecoveryStats:
        """Recover from a crash by replaying the WAL.

        Scan all WAL entries:
        - CHECKPOINTED entries: skip (already applied to data store)
        - COMMITTED entries: replay to data store, mark as CHECKPOINTED
        - PENDING entries: discard (incomplete transaction, not committed)

        Returns:
            RecoveryStats describing what recovery did.

        HINT: Iterate through the WAL entries in order. For each COMMITTED
        entry, apply it to the data store and mark it CHECKPOINTED. For each
        PENDING entry, simply discard it (or mark it as discarded). Count
        each category for the stats.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def checkpoint(self) -> int:
        """Force a checkpoint: flush all committed WAL entries to the data store.

        In a real database, checkpointing writes dirty pages from the buffer pool
        to disk, then advances the WAL checkpoint pointer (allowing old WAL segments
        to be recycled). Here, we ensure all COMMITTED entries are applied to the
        data store and marked CHECKPOINTED.

        Returns:
            The number of entries checkpointed.

        HINT: Iterate WAL entries. For each COMMITTED entry, apply to data store
        if not already applied, then mark as CHECKPOINTED.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def batch_write(
        self,
        entries: list[tuple[str, str]],
        crash_point: CrashPoint = CrashPoint.NO_CRASH,
        crash_after_n: int | None = None,
    ) -> list[int]:
        """Write multiple key-value pairs as a batch.

        In per_batch fsync mode, the WAL is "fsynced" once after all entries
        are written, rather than after each individual write. This models
        how databases group-commit WAL entries for performance.

        Args:
            entries: List of (key, value) tuples to write.
            crash_point: Where to simulate a crash (applies to the crash_after_n-th
                entry, or the last entry if crash_after_n is None).
            crash_after_n: Crash after this many entries have been written.
                None means crash after the last entry (if crash_point is set).

        Returns:
            List of sequence numbers for successfully written entries.

        Raises:
            CrashError: If crash_point triggers during the batch.

        HINT: For per_batch mode, write all entries to WAL as PENDING, then
        commit all of them together (the "group commit"). The crash_point
        and crash_after_n control where the simulated crash occurs.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_wal_entries(self) -> list[WALEntry]:
        """Return a copy of all WAL entries (for inspection/testing).

        Returns:
            A list of all WAL entries in order.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_data_store(self) -> dict[str, str]:
        """Return a copy of the data store (for inspection/testing).

        Returns:
            A dict of all key-value pairs in the data store.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def wal_size(self) -> int:
        """Return the number of entries in the WAL."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def clear_checkpointed_entries(self) -> int:
        """Remove all CHECKPOINTED entries from the WAL (WAL truncation).

        In a real database, this is how WAL space is reclaimed after
        a checkpoint. Old segments are deleted or recycled.

        Returns:
            The number of entries removed.

        HINT: Filter the WAL list to keep only non-CHECKPOINTED entries.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def simulate_crash_recovery(
    operations: list[tuple[str, str]],
    crash_after: int,
    crash_point: CrashPoint,
    fsync_mode: str = "per_write",
) -> tuple[dict[str, str], RecoveryStats]:
    """Run a crash-recovery simulation.

    Writes `crash_after` operations normally, then crashes at `crash_point`
    on the next operation. After the crash, runs recovery and returns the
    final data store state and recovery statistics.

    Args:
        operations: List of (key, value) tuples to write.
        crash_after: Number of operations to complete before crashing.
        crash_point: Where in the write pipeline to crash.
        fsync_mode: The fsync mode for the store.

    Returns:
        Tuple of (final_data_store, recovery_stats).

    HINT: Create a JournalingKVStore. Write operations[0:crash_after] normally.
    Try to write operations[crash_after] with the crash_point — catch CrashError.
    Then call recover() and return the results.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
