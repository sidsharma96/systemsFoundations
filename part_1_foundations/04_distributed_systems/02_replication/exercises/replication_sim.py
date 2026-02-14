"""
Leader-Follower Replication Simulator

Simulate leader-follower (primary-replica) replication with configurable
replication lag and consistency guarantees. This exercise demonstrates
why replication lag causes consistency anomalies and how read-your-writes
and monotonic reads guarantees are implemented in practice.

System Design Connection:
    This is exactly the problem that services like Notion, Figma, and ChatGPT
    face. When a user writes data (creates a document, sends a message), the
    write goes to the leader. But subsequent reads may be routed to a follower
    that hasn't received the write yet — the user doesn't see their own change.
    PostgreSQL streaming replication, MySQL replication, and Redis replication
    all exhibit this behavior. OpenAI's ChatGPT routes reads to the leader for
    recently-written data to provide read-your-writes consistency.

DDIA Reference: Chapter 5 (Replication), specifically "Problems with Replication Lag"

Usage:
    pytest test_replication_sim.py
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ConsistencyLevel(Enum):
    """Read consistency levels for the replication system."""
    EVENTUAL = "eventual"               # Read from any replica (may be stale)
    READ_YOUR_WRITES = "read_your_writes"  # See your own writes
    MONOTONIC_READS = "monotonic_reads"    # Never go backward in time
    STRONG = "strong"                      # Always read from leader


@dataclass
class WriteOperation:
    """A write operation with metadata for replication tracking."""
    key: str
    value: Any
    timestamp: int          # Logical timestamp (monotonically increasing)
    client_id: str          # Which client performed the write


@dataclass
class ReplicaState:
    """
    State of a single replica (leader or follower).

    Attributes:
        name: Human-readable name for this replica.
        data: Current key-value data on this replica.
        applied_through: The highest timestamp applied to this replica.
            All writes with timestamp <= applied_through are reflected in data.
        is_leader: Whether this replica is the leader.
        write_log: Ordered list of writes (the replication log).
    """
    name: str
    data: dict[str, Any] = field(default_factory=dict)
    applied_through: int = 0
    is_leader: bool = False
    write_log: list[WriteOperation] = field(default_factory=list)


class ReplicationCluster:
    """
    A leader-follower replication cluster with configurable lag.

    The cluster has one leader and N followers. Writes go to the leader.
    Followers replicate from the leader's write log with a configurable
    delay (simulating network latency and apply lag).

    Key concepts demonstrated:
        - Replication lag causes stale reads on followers
        - read-your-writes routes recent writes to the leader
        - monotonic reads prevents reading "backward in time"
        - Strong consistency always reads from the leader

    Attributes:
        leader: The leader replica.
        followers: List of follower replicas.
        replication_lag: Number of logical time units each follower is behind.
        current_time: Current logical timestamp.
    """

    def __init__(
        self,
        num_followers: int = 2,
        replication_lag: int = 5,
    ) -> None:
        """
        Initialize the replication cluster.

        Args:
            num_followers: Number of follower replicas.
            replication_lag: How many time units followers lag behind the leader.
                A lag of 5 means followers have applied writes up to (current_time - 5).
        """
        # HINT: Create a leader ReplicaState (is_leader=True), create
        # num_followers follower ReplicaStates, initialize current_time to 0,
        # and create a dict to track per-client write timestamps (for read-your-writes)
        # and per-client read positions (for monotonic reads)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def write(self, key: str, value: Any, client_id: str) -> WriteOperation:
        """
        Perform a write operation (always goes to the leader).

        Steps:
            1. Increment the logical timestamp
            2. Create a WriteOperation
            3. Apply it to the leader's data immediately
            4. Append to the leader's write log
            5. Track this client's latest write timestamp

        Args:
            key: The key to write.
            value: The value to store.
            client_id: The client performing the write.

        Returns:
            The WriteOperation that was created.
        """
        # HINT: Increment current_time, create WriteOperation,
        # apply to leader.data, append to leader.write_log,
        # update leader.applied_through, track client's write timestamp
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def read(
        self,
        key: str,
        client_id: str,
        consistency: ConsistencyLevel = ConsistencyLevel.EVENTUAL,
    ) -> tuple[Any | None, str]:
        """
        Read a key with the specified consistency level.

        Consistency behaviors:
            - EVENTUAL: Read from a random follower (may be stale)
            - READ_YOUR_WRITES: If this client wrote recently (within lag window),
              read from leader. Otherwise, read from a follower.
            - MONOTONIC_READS: Always read from the same follower for this client
              (sticky session). If the follower falls behind the client's last
              read position, fall back to the leader.
            - STRONG: Always read from the leader.

        Args:
            key: The key to read.
            client_id: The client performing the read.
            consistency: The consistency level to use.

        Returns:
            Tuple of (value or None if not found, replica_name that served the read).
        """
        # HINT: First call _advance_time() to simulate replication progress.
        # Then based on consistency level, choose which replica to read from:
        # - EVENTUAL: pick any follower (e.g., first one)
        # - READ_YOUR_WRITES: check if client's last write timestamp > any follower's
        #   applied_through — if so, read from leader
        # - MONOTONIC_READS: track highest applied_through seen by this client,
        #   find a follower at least that fresh (or use leader)
        # - STRONG: always leader
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _advance_time(self) -> None:
        """
        Simulate the passage of time: apply replication lag to followers.

        Each follower applies all writes from the leader's log up to
        (current_time - replication_lag). This simulates asynchronous
        replication where followers are always `replication_lag` time
        units behind the leader.
        """
        # HINT: For each follower, calculate the target timestamp
        # (current_time - replication_lag, but not less than 0).
        # Apply all writes from leader.write_log where
        # follower.applied_through < write.timestamp <= target.
        # Update follower.data and follower.applied_through.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_replica_states(self) -> dict[str, int]:
        """
        Return the applied_through timestamp for each replica.

        Returns:
            Dict mapping replica name to its applied_through value.
        """
        # HINT: Return {replica.name: replica.applied_through} for leader + all followers
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def tick(self, n: int = 1) -> None:
        """
        Advance time by n units without performing any operations.
        This allows followers to catch up.

        Args:
            n: Number of time units to advance.
        """
        # HINT: Increment current_time by n, then call _advance_time()
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class QuorumReplication:
    """
    Leaderless (quorum-based) replication simulator.

    Implements Dynamo-style quorum reads and writes:
        - N replicas total
        - W replicas must acknowledge a write
        - R replicas must respond to a read
        - If W + R > N, reads are guaranteed to see the latest write

    Each replica stores versioned values with timestamps.
    Reads return the value with the highest timestamp across R replicas.
    """

    def __init__(self, n: int = 3, w: int = 2, r: int = 2) -> None:
        """
        Initialize quorum replication.

        Args:
            n: Total number of replicas.
            w: Write quorum size.
            r: Read quorum size.

        Raises:
            ValueError: If w or r is greater than n, or if w or r is 0.
        """
        # HINT: Validate parameters, create N replicas as dicts
        # mapping key -> (value, timestamp). Initialize current_time.
        # Track which replicas are "available" (for simulating failures).
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def write(
        self, key: str, value: Any, available_replicas: list[int] | None = None
    ) -> bool:
        """
        Write to W replicas.

        Args:
            key: The key to write.
            value: The value to store.
            available_replicas: Which replicas are reachable (indices).
                If None, all replicas are available.

        Returns:
            True if the write succeeded (W replicas acknowledged).
            False if not enough replicas were available.
        """
        # HINT: Increment timestamp. Filter to available replicas.
        # If fewer than W available, return False.
        # Write (value, timestamp) to the first W available replicas.
        # Return True.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def read(
        self, key: str, available_replicas: list[int] | None = None
    ) -> tuple[Any | None, bool]:
        """
        Read from R replicas, returning the value with the highest timestamp.

        Args:
            key: The key to read.
            available_replicas: Which replicas are reachable (indices).

        Returns:
            Tuple of (value or None, success). success is False if fewer
            than R replicas were available.
        """
        # HINT: Filter to available replicas. If fewer than R, return (None, False).
        # Read from the first R available replicas. Return the value with
        # the highest timestamp (or None if no replica has the key).
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_all_replica_values(self, key: str) -> list[tuple[Any | None, int]]:
        """
        Get the (value, timestamp) stored on each replica for a key.
        Useful for observing inconsistency between replicas.

        Returns:
            List of (value, timestamp) tuples, one per replica.
            (None, 0) if the key doesn't exist on that replica.
        """
        # HINT: Return [(replica.get(key, (None, 0))) for each replica]
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")
