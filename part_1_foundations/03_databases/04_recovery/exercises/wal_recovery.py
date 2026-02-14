"""
WAL Recovery Simulator

System Design Connection:
    This is exactly how PostgreSQL, MySQL, SQLite, and Kafka achieve crash
    safety. The WAL + replay pattern is the most important durability
    technique in systems engineering.

    Understanding it at the implementation level helps you reason about
    acks=all in Kafka, fsync_on_commit in PostgreSQL, and why Redis AOF
    has different appendfsync modes.

Exercise:
    1. Build a key-value store backed by a WAL
    2. Every write appends a log record before modifying in-memory state
    3. Support transactions (begin, put, delete, commit, abort)
    4. Simulate crashes by discarding in-memory state
    5. Recover by replaying the WAL
    6. Compare fsync-per-write vs fsync-per-batch durability/performance
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any


class LogRecordType(Enum):
    """Types of WAL log records."""

    BEGIN = auto()
    PUT = auto()
    DELETE = auto()
    COMMIT = auto()
    ABORT = auto()
    CHECKPOINT = auto()


@dataclass
class LogRecord:
    """A single record in the write-ahead log.

    Attributes:
        lsn: Log Sequence Number (monotonically increasing, unique).
        txn_id: Transaction ID that generated this record.
        record_type: Type of operation.
        key: Key being modified (None for BEGIN/COMMIT/ABORT/CHECKPOINT).
        value: New value (None for DELETE/BEGIN/COMMIT/ABORT/CHECKPOINT).
        old_value: Previous value for undo (None for INSERT/BEGIN/COMMIT/ABORT).

    HINT: The LSN establishes a total order on all operations.
    During recovery, replay records in LSN order.
    """

    lsn: int
    txn_id: int
    record_type: LogRecordType
    key: str | None = None
    value: Any = None
    old_value: Any = None


@dataclass
class CheckpointData:
    """Data recorded during a checkpoint.

    Attributes:
        active_transactions: Set of transaction IDs that were active.
        store_snapshot: Copy of the key-value store at checkpoint time.
    """

    active_transactions: set[int] = field(default_factory=set)
    store_snapshot: dict[str, Any] = field(default_factory=dict)


class WriteAheadLog:
    """Write-Ahead Log implementation.

    Append-only log that stores all modifications before they are
    applied to the data store. Supports two durability modes:
    - Per-write fsync: each append is immediately durable
    - Batched fsync: records buffered, flushed periodically

    Attributes:
        _records: List of LogRecord (the "durable" log).
        _buffer: List of LogRecord (unflushed records, lost on crash).
        _next_lsn: Counter for assigning LSNs.
        _fsync_per_write: If True, every append is immediately durable.
        _fsynced_lsn: Highest LSN that has been fsynced.
        _fsync_count: Number of fsync operations performed.

    HINT: When fsync_per_write is True, each append() moves the record
    directly to _records. When False, records go to _buffer and only
    move to _records on flush(). A crash discards _buffer.
    """

    def __init__(self, fsync_per_write: bool = True) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def fsync_count(self) -> int:
        """Return the number of fsync operations performed."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def append(self, txn_id: int, record_type: LogRecordType,
               key: str | None = None, value: Any = None,
               old_value: Any = None) -> int:
        """Append a log record to the WAL.

        Assigns a new LSN and creates the log record.
        If fsync_per_write is True, the record is immediately durable.
        Otherwise, it goes to the buffer.

        Args:
            txn_id: Transaction ID.
            record_type: Type of log record.
            key: Key being modified (if applicable).
            value: New value (if applicable).
            old_value: Old value for undo (if applicable).

        Returns:
            The LSN assigned to this record.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def flush(self) -> int:
        """Flush all buffered records to durable storage.

        Moves all records from _buffer to _records (simulates fsync).
        Counts as one fsync operation regardless of buffer size.

        Returns:
            Number of records flushed.

        HINT: This simulates the group commit optimization —
        one fsync for many records.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_records(self, from_lsn: int = 0) -> list[LogRecord]:
        """Get all durable log records starting from a given LSN.

        Only returns records that have been fsynced (in _records).
        Buffered records are NOT returned (they'd be lost in a crash).

        Args:
            from_lsn: Return records with LSN >= from_lsn.

        Returns:
            List of durable LogRecords in LSN order.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def simulate_crash(self) -> int:
        """Simulate a crash by discarding unflushed buffer.

        Returns:
            Number of records lost in the crash.

        HINT: Clear the buffer. Records in _records survive.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class WALKeyValueStore:
    """Key-value store with WAL-based crash recovery.

    All modifications are logged to the WAL before being applied
    to the in-memory store. On crash, the in-memory store is lost
    but can be reconstructed by replaying the WAL.

    Supports transactions: begin(), put(), delete(), commit(), abort().

    Attributes:
        _store: dict[str, Any] — the in-memory key-value store
        _wal: WriteAheadLog — the write-ahead log
        _active_transactions: dict[int, dict[str, Any]] — uncommitted
            transaction state (maps txn_id -> {key: old_value} for undo)
        _next_txn_id: Counter for transaction IDs
        _committed_txn_ids: Set of transaction IDs that have committed

    HINT: The WAL protocol requires:
    1. Log the operation to WAL FIRST
    2. Then modify the in-memory store
    3. On commit, log COMMIT to WAL
    4. On abort, undo changes using old_values and log ABORT to WAL
    """

    def __init__(self, fsync_per_write: bool = True) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def wal(self) -> WriteAheadLog:
        """Return the underlying WAL."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def begin(self) -> int:
        """Start a new transaction.

        Logs a BEGIN record to the WAL.

        Returns:
            The new transaction ID.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def put(self, txn_id: int, key: str, value: Any) -> None:
        """Write a key-value pair within a transaction.

        Logs a PUT record to the WAL (with old_value for undo),
        then modifies the in-memory store.

        Args:
            txn_id: The transaction performing the write.
            key: The key to write.
            value: The new value.

        Raises:
            ValueError: If the transaction is not active.

        HINT: Record the old value (if key exists) in both the WAL
        record and the transaction's undo information.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def delete(self, txn_id: int, key: str) -> None:
        """Delete a key within a transaction.

        Logs a DELETE record to the WAL (with old_value for undo),
        then removes the key from the in-memory store.

        Args:
            txn_id: The transaction performing the delete.
            key: The key to delete.

        Raises:
            ValueError: If the transaction is not active.
            KeyError: If the key does not exist.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get(self, key: str) -> Any | None:
        """Read a value from the store (not transactional).

        Args:
            key: The key to read.

        Returns:
            The value, or None if key doesn't exist.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def commit(self, txn_id: int) -> None:
        """Commit a transaction.

        Logs a COMMIT record to the WAL. After this, the transaction's
        modifications are durable (assuming WAL is fsynced).

        Args:
            txn_id: The transaction to commit.

        Raises:
            ValueError: If the transaction is not active.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def abort(self, txn_id: int) -> None:
        """Abort a transaction.

        Undoes all modifications made by this transaction (using saved
        old_values), then logs an ABORT record to the WAL.

        Args:
            txn_id: The transaction to abort.

        Raises:
            ValueError: If the transaction is not active.

        HINT: Iterate through the transaction's undo information
        in REVERSE order. Restore old values (or delete keys that
        were inserted). Log the ABORT record.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def checkpoint(self) -> None:
        """Create a checkpoint.

        Logs a CHECKPOINT record with the current store state and
        active transactions. This bounds recovery time — recovery
        only needs to process WAL records after the checkpoint.

        HINT: In a real database, checkpointing also flushes dirty
        pages. Here we just record the snapshot in the WAL.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def crash(self) -> int:
        """Simulate a crash.

        Clears the in-memory store and active transactions.
        WAL records that were fsynced survive.

        Returns:
            Number of WAL records lost (unflushed buffer).
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def recover(self) -> dict[str, Any]:
        """Recover the store by replaying the WAL.

        REDO phase: Replay all committed transactions' operations
        in LSN order. Skip operations from aborted or uncommitted
        transactions.

        This is a simplified version of ARIES recovery:
        1. Scan the WAL to find committed and aborted transaction IDs
        2. Replay PUT/DELETE operations for committed transactions only
        3. Ignore operations from uncommitted/aborted transactions

        Returns:
            Dict with recovery stats:
            {
                "records_replayed": int,
                "transactions_recovered": int,
                "transactions_lost": int,  (uncommitted at crash time)
                "keys_recovered": int,
            }

        HINT: First pass — scan WAL to determine which txn_ids committed.
        Second pass — replay PUT/DELETE for committed txn_ids in order.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def compare_durability_modes(
    num_transactions: int = 100,
    ops_per_transaction: int = 5,
) -> dict[str, Any]:
    """Compare fsync-per-write vs fsync-per-batch durability.

    Run the same workload with both durability modes. Simulate a crash
    at a random point. Compare:
    - Number of fsync operations (proxy for performance)
    - Number of committed transactions lost in the crash

    Args:
        num_transactions: Number of transactions to execute.
        ops_per_transaction: Number of put operations per transaction.

    Returns:
        Dict with comparison results:
        {
            "per_write": {
                "fsync_count": int,
                "committed_transactions": int,
                "transactions_lost_on_crash": int,
            },
            "per_batch": {
                "fsync_count": int,
                "committed_transactions": int,
                "transactions_lost_on_crash": int,
            },
        }

    HINT: For per-batch mode, flush every N transactions.
    Crash at 80% completion. Compare fsync counts and data loss.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
