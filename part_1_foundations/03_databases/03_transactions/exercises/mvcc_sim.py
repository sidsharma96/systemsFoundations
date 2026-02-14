"""
MVCC Simulator with Snapshot Isolation

System Design Connection:
    This is exactly how PostgreSQL and CockroachDB provide concurrent access.
    Understanding MVCC at the implementation level helps you reason about
    transaction costs, bloat, and isolation level trade-offs.

    PostgreSQL's MVCC creates new row versions on every UPDATE — the old
    versions accumulate until VACUUM cleans them. At OpenAI's scale
    (800M ChatGPT users), MVCC write amplification and autovacuum tuning
    are critical operational concerns.

Exercise:
    1. Implement a multi-version key-value store
    2. Implement snapshot isolation (transaction sees snapshot at BEGIN time)
    3. Implement first-writer-wins for write conflicts
    4. Demonstrate a write skew anomaly that snapshot isolation allows
    5. Track version chain lengths to understand bloat
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any


class TransactionStatus(Enum):
    """Status of a transaction."""

    ACTIVE = auto()
    COMMITTED = auto()
    ABORTED = auto()


@dataclass
class RowVersion:
    """A single version of a row in the MVCC store.

    In PostgreSQL, this corresponds to a heap tuple with xmin/xmax.

    Attributes:
        key: The row's key.
        value: The row's value at this version.
        created_by: Transaction ID that created this version (xmin).
        deleted_by: Transaction ID that deleted/updated this version (xmax).
                    None if this version is still live.
        is_deleted: True if this version represents a deletion (tombstone).

    HINT: A version is "visible" to a transaction T if:
    - created_by is committed AND created_by's commit time < T's start time
    - deleted_by is None OR deleted_by is not committed OR deleted_by committed after T started
    """

    key: str
    value: Any
    created_by: int  # transaction ID
    deleted_by: int | None = None  # transaction ID or None
    is_deleted: bool = False


@dataclass
class Transaction:
    """Represents an active or completed transaction.

    Attributes:
        txn_id: Unique transaction ID (monotonically increasing).
        status: Current status (ACTIVE, COMMITTED, ABORTED).
        start_ts: Timestamp when transaction started (for snapshot).
        commit_ts: Timestamp when transaction committed (None if not committed).
        read_set: Set of keys this transaction has read.
        write_set: Set of keys this transaction has written.
    """

    txn_id: int
    status: TransactionStatus = TransactionStatus.ACTIVE
    start_ts: int = 0
    commit_ts: int | None = None
    read_set: set[str] = field(default_factory=set)
    write_set: set[str] = field(default_factory=set)


class MVCCStore:
    """Multi-Version Concurrency Control key-value store.

    Implements snapshot isolation:
    - Each transaction sees a consistent snapshot as of its start time
    - Readers never block writers, writers never block readers
    - Write conflicts resolved by first-writer-wins
    - Write skew anomaly is possible (not prevented)

    Attributes:
        _versions: dict mapping key -> list of RowVersion (version chain)
        _transactions: dict mapping txn_id -> Transaction
        _next_txn_id: counter for transaction IDs
        _timestamp: logical clock for ordering

    HINT: The version chain for each key is ordered from oldest to newest.
    When looking up a key, scan the chain from newest to oldest to find
    the most recent version visible to the requesting transaction.
    """

    def __init__(self) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def begin(self) -> int:
        """Start a new transaction.

        Assigns a unique transaction ID and records the start timestamp.
        The snapshot for this transaction includes all changes committed
        before start_ts.

        Returns:
            The transaction ID for the new transaction.

        HINT: Increment _timestamp and _next_txn_id.
        Store the new Transaction in _transactions.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _is_visible(self, version: RowVersion, txn: Transaction) -> bool:
        """Check if a row version is visible to a transaction.

        A version is visible to transaction T if:
        1. The creating transaction (created_by) has committed
        2. The creating transaction committed BEFORE T's start_ts
        3. The version is not deleted, OR the deleting transaction
           either hasn't committed or committed AFTER T's start_ts
        4. Special case: T can see its own uncommitted writes

        Args:
            version: The row version to check.
            txn: The transaction checking visibility.

        Returns:
            True if the version is visible to txn.

        HINT: Handle the "own writes" case first (created_by == txn.txn_id
        and not deleted by self). Then handle the general case using
        the transaction status and timestamps.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def read(self, txn_id: int, key: str) -> Any | None:
        """Read a key within a transaction.

        Find the most recent version of the key that is visible to
        the transaction. Add the key to the transaction's read set.

        Args:
            txn_id: The transaction performing the read.
            key: The key to read.

        Returns:
            The value of the most recent visible version, or None if
            no visible version exists (key doesn't exist or was deleted).

        Raises:
            ValueError: If the transaction is not active.

        HINT: Iterate through the version chain for this key from
        NEWEST to OLDEST. Return the first visible, non-deleted version's value.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def write(self, txn_id: int, key: str, value: Any) -> bool:
        """Write a key within a transaction.

        Creates a new version of the key. If another transaction has
        already written to this key and committed since our snapshot,
        the write fails (first-writer-wins).

        For an UPDATE: mark the currently visible version as deleted_by
        this transaction, then create a new version.

        Args:
            txn_id: The transaction performing the write.
            key: The key to write.
            value: The new value.

        Returns:
            True if the write succeeded, False if there's a write conflict.

        Raises:
            ValueError: If the transaction is not active.

        HINT: Check for write-write conflicts: if another ACTIVE transaction
        has written to this key (check if any version was created by an
        active transaction that isn't us), we have a conflict.
        Also check if a COMMITTED transaction wrote after our snapshot
        started.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def delete(self, txn_id: int, key: str) -> bool:
        """Delete a key within a transaction.

        Marks the currently visible version as deleted by this transaction.
        Creates a tombstone version.

        Args:
            txn_id: The transaction performing the delete.
            key: The key to delete.

        Returns:
            True if the delete succeeded, False if there's a conflict.

        Raises:
            ValueError: If the transaction is not active or key doesn't exist.

        HINT: Similar to write(), but create a tombstone version
        (is_deleted=True) instead of a regular version.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def commit(self, txn_id: int) -> bool:
        """Commit a transaction.

        Marks the transaction as committed and records the commit timestamp.

        Args:
            txn_id: The transaction to commit.

        Returns:
            True if commit succeeded.

        Raises:
            ValueError: If the transaction is not active.

        HINT: Increment _timestamp for the commit_ts.
        Set transaction status to COMMITTED.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def abort(self, txn_id: int) -> None:
        """Abort a transaction.

        Marks the transaction as aborted. Versions created by this
        transaction should no longer be visible to anyone.

        Args:
            txn_id: The transaction to abort.

        Raises:
            ValueError: If the transaction is not active.

        HINT: Set status to ABORTED. Optionally remove versions
        created by this transaction (or let visibility rules handle it —
        aborted transaction's versions are never visible).
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_version_chain_length(self, key: str) -> int:
        """Return the number of versions for a key.

        This measures "bloat" — in PostgreSQL, long version chains
        indicate that VACUUM hasn't cleaned up old versions.

        Args:
            key: The key to check.

        Returns:
            Number of versions in the chain (0 if key doesn't exist).
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def vacuum(self) -> int:
        """Remove versions that are no longer needed.

        A version can be vacuumed if:
        - Its creating transaction aborted, OR
        - It has been deleted/superseded AND no active transaction
          can see it anymore (the deleting transaction committed
          before ALL currently active transactions started)

        Returns:
            The number of versions removed.

        HINT: Find the minimum start_ts among all active transactions.
        Any version that was superseded (deleted_by a committed transaction)
        before that minimum start_ts can be removed.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def demonstrate_write_skew() -> dict[str, Any]:
    """Demonstrate the write skew anomaly under snapshot isolation.

    Scenario: Two doctors are on call. Hospital policy requires at least
    one doctor on call at all times. Two transactions concurrently try
    to take a doctor off call.

    Under snapshot isolation, BOTH transactions see two doctors on call,
    both decide it's safe to remove one, and the result violates the
    constraint (zero doctors on call).

    Returns:
        Dict with keys:
        - "doctor_alice_on_call": bool (after both transactions)
        - "doctor_bob_on_call": bool (after both transactions)
        - "constraint_violated": bool (True if no one is on call)
        - "explanation": str describing what happened

    HINT:
    1. Create store, insert alice=on_call, bob=on_call
    2. Begin T1 and T2 (both get same snapshot)
    3. T1 reads count of on-call doctors (sees 2), takes Alice off call
    4. T2 reads count of on-call doctors (sees 2), takes Bob off call
    5. Both commit successfully
    6. Check: are any doctors on call?
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
