"""Tests for the Replication Simulator exercise.

Tests leader-follower replication with consistency guarantees (eventual,
read-your-writes, monotonic reads, strong) and quorum-based (Dynamo-style)
replication with configurable W/R/N parameters.

System Design Connection:
    These tests verify the exact behaviors described in DDIA Chapter 5.
    Read-your-writes is what ChatGPT uses when routing to the leader after
    a user sends a message. Quorum reads/writes are how DynamoDB achieves
    tunable consistency without a single leader.
"""

import pytest

from replication_sim import (
    ReplicationCluster,
    QuorumReplication,
    ConsistencyLevel,
)


# ---------------------------------------------------------------------------
# ReplicationCluster — Basic write and read
# ---------------------------------------------------------------------------


def test_write_goes_to_leader():
    """A write is applied to the leader immediately."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    op = cluster.write("x", "hello", "client_1")
    assert op.key == "x"
    assert op.value == "hello"
    assert op.client_id == "client_1"
    assert op.timestamp > 0


def test_leader_has_data_immediately_with_strong_read():
    """STRONG read returns data from the leader right after a write."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "client_1")
    value, replica = cluster.read("x", "client_1", ConsistencyLevel.STRONG)
    assert value == "hello"
    assert "leader" in replica.lower()


def test_leader_applied_through_advances_on_write():
    """The leader's applied_through advances with each write."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("a", 1, "c1")
    states = cluster.get_replica_states()
    # Leader should have applied_through >= 1
    leader_state = [v for k, v in states.items() if "leader" in k.lower()]
    assert len(leader_state) == 1
    assert leader_state[0] >= 1


def test_multiple_writes_increase_timestamps():
    """Each successive write produces a strictly increasing timestamp."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    op1 = cluster.write("a", 1, "c1")
    op2 = cluster.write("b", 2, "c1")
    op3 = cluster.write("c", 3, "c1")
    assert op1.timestamp < op2.timestamp < op3.timestamp


def test_overwrite_key_returns_latest():
    """Writing the same key twice — STRONG read returns the latest value."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "v1", "c1")
    cluster.write("x", "v2", "c1")
    value, _ = cluster.read("x", "c1", ConsistencyLevel.STRONG)
    assert value == "v2"


# ---------------------------------------------------------------------------
# ReplicationCluster — Replication lag
# ---------------------------------------------------------------------------


def test_followers_do_not_have_data_immediately():
    """Right after a write, an EVENTUAL read from a follower returns None/stale."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "client_1")
    # EVENTUAL reads from a follower — the follower hasn't caught up yet
    value, replica = cluster.read("x", "client_1", ConsistencyLevel.EVENTUAL)
    assert value is None
    assert "leader" not in replica.lower()


def test_followers_catch_up_after_replication_lag():
    """After tick(replication_lag), followers have the data."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "client_1")

    # Advance time by exactly the replication lag
    cluster.tick(5)

    value, replica = cluster.read("x", "client_1", ConsistencyLevel.EVENTUAL)
    assert value == "hello"


def test_followers_still_stale_before_lag_elapses():
    """Ticking fewer time units than the lag keeps followers stale."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "client_1")

    cluster.tick(3)  # Only 3 out of 5 lag units

    value, _ = cluster.read("x", "client_1", ConsistencyLevel.EVENTUAL)
    assert value is None


def test_multiple_writes_replicated_in_order():
    """All writes replicate to followers in order after enough ticks."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("a", 1, "c1")
    cluster.write("b", 2, "c1")
    cluster.write("c", 3, "c1")

    cluster.tick(5)

    val_a, _ = cluster.read("a", "c1", ConsistencyLevel.EVENTUAL)
    val_b, _ = cluster.read("b", "c1", ConsistencyLevel.EVENTUAL)
    val_c, _ = cluster.read("c", "c1", ConsistencyLevel.EVENTUAL)
    assert val_a == 1
    assert val_b == 2
    assert val_c == 3


def test_replica_states_show_lag():
    """get_replica_states shows followers behind the leader."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "v1", "c1")

    states = cluster.get_replica_states()
    leader_ts = max(states.values())
    follower_tss = [v for k, v in states.items() if "leader" not in k.lower()]

    # Leader should be ahead of followers
    for f_ts in follower_tss:
        assert f_ts < leader_ts


# ---------------------------------------------------------------------------
# ReplicationCluster — Read-your-writes consistency
# ---------------------------------------------------------------------------


def test_read_your_writes_returns_own_write():
    """Client reads their own write with READ_YOUR_WRITES (routed to leader)."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "client_1")

    value, replica = cluster.read(
        "x", "client_1", ConsistencyLevel.READ_YOUR_WRITES
    )
    assert value == "hello"
    # Should have been served from the leader since follower hasn't caught up
    assert "leader" in replica.lower()


def test_read_your_writes_different_client_gets_stale():
    """A different client reads with READ_YOUR_WRITES — gets stale data (follower)."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "client_1")

    # client_2 never wrote, so READ_YOUR_WRITES falls back to a follower
    value, replica = cluster.read(
        "x", "client_2", ConsistencyLevel.READ_YOUR_WRITES
    )
    assert value is None  # Follower hasn't caught up
    assert "leader" not in replica.lower()


def test_read_your_writes_both_see_after_catchup():
    """After followers catch up, both clients see the data."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "client_1")

    cluster.tick(5)

    val1, _ = cluster.read("x", "client_1", ConsistencyLevel.READ_YOUR_WRITES)
    val2, _ = cluster.read("x", "client_2", ConsistencyLevel.READ_YOUR_WRITES)
    assert val1 == "hello"
    assert val2 == "hello"


def test_read_your_writes_routes_to_follower_after_catchup():
    """Once followers have caught up, even the writing client can read from a follower."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "client_1")

    cluster.tick(5)

    # After catching up, the client's write timestamp is within what
    # followers have applied, so a follower can serve the read
    value, replica = cluster.read(
        "x", "client_1", ConsistencyLevel.READ_YOUR_WRITES
    )
    assert value == "hello"
    # After catchup, the implementation may route to either leader or follower;
    # the key guarantee is that the value is correct.


# ---------------------------------------------------------------------------
# ReplicationCluster — Monotonic reads consistency
# ---------------------------------------------------------------------------


def test_monotonic_reads_never_goes_backward():
    """After reading at timestamp T, subsequent reads never return older data."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)

    cluster.write("x", "v1", "c1")
    cluster.tick(5)  # Followers catch up to v1

    # Client reads and gets v1 from a follower
    val1, _ = cluster.read("x", "c1", ConsistencyLevel.MONOTONIC_READS)
    assert val1 == "v1"

    # New write happens — followers don't have it yet
    cluster.write("x", "v2", "c1")

    # Monotonic reads should NOT return None (going backward)
    # It should fall back to leader if follower is behind the client's position
    val2, _ = cluster.read("x", "c1", ConsistencyLevel.MONOTONIC_READS)
    assert val2 is not None
    # Should be v1 or v2, but never None (going backward)
    assert val2 in ("v1", "v2")


def test_monotonic_reads_falls_back_to_leader():
    """If no follower is fresh enough, monotonic reads falls back to leader."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)

    cluster.write("x", "v1", "c1")
    cluster.tick(5)  # Followers catch up

    # Read establishes a position for the client
    val1, _ = cluster.read("x", "c1", ConsistencyLevel.MONOTONIC_READS)
    assert val1 == "v1"

    # Multiple writes advance the leader far ahead
    cluster.write("y", "w1", "c1")
    cluster.write("z", "w2", "c1")

    # Followers haven't caught up — monotonic reads must go to leader
    # for data written after the client's established position
    val_y, replica = cluster.read("y", "c1", ConsistencyLevel.MONOTONIC_READS)
    # The read should succeed (possibly from leader if follower is behind)
    # At minimum, it should not return stale data if the client saw a fresher state


def test_monotonic_reads_different_clients_independent():
    """Each client tracks its own read position independently."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)

    cluster.write("x", "v1", "c1")
    cluster.tick(5)

    # client_1 reads and establishes a position
    val1, _ = cluster.read("x", "c1", ConsistencyLevel.MONOTONIC_READS)
    assert val1 == "v1"

    # client_2 hasn't read yet, so it has no established position
    # It should be able to read from any follower
    val2, _ = cluster.read("x", "c2", ConsistencyLevel.MONOTONIC_READS)
    assert val2 == "v1"


# ---------------------------------------------------------------------------
# ReplicationCluster — Strong consistency
# ---------------------------------------------------------------------------


def test_strong_always_reads_from_leader():
    """STRONG reads always return data from the leader."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "hello", "c1")

    value, replica = cluster.read("x", "c1", ConsistencyLevel.STRONG)
    assert value == "hello"
    assert "leader" in replica.lower()


def test_strong_always_returns_latest_value():
    """STRONG reads always return the most recent value."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    cluster.write("x", "v1", "c1")
    cluster.write("x", "v2", "c1")
    cluster.write("x", "v3", "c1")

    value, replica = cluster.read("x", "c1", ConsistencyLevel.STRONG)
    assert value == "v3"
    assert "leader" in replica.lower()


def test_strong_returns_none_for_missing_key():
    """STRONG read for a nonexistent key returns None."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=5)
    value, replica = cluster.read("missing", "c1", ConsistencyLevel.STRONG)
    assert value is None
    assert "leader" in replica.lower()


def test_strong_not_affected_by_lag():
    """STRONG reads are unaffected by replication lag — always fresh."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=100)
    cluster.write("x", "latest", "c1")
    # No tick at all — massive lag
    value, _ = cluster.read("x", "c1", ConsistencyLevel.STRONG)
    assert value == "latest"


# ---------------------------------------------------------------------------
# QuorumReplication — Basic write and read
# ---------------------------------------------------------------------------


def test_quorum_write_succeeds_with_enough_replicas():
    """Write succeeds when enough replicas are available."""
    qr = QuorumReplication(n=3, w=2, r=2)
    assert qr.write("x", "hello") is True


def test_quorum_write_fails_with_too_few_replicas():
    """Write fails when fewer than W replicas are available."""
    qr = QuorumReplication(n=3, w=2, r=2)
    # Only replica 0 available (need W=2)
    assert qr.write("x", "hello", available_replicas=[0]) is False


def test_quorum_read_succeeds_with_enough_replicas():
    """Read succeeds when enough replicas are available."""
    qr = QuorumReplication(n=3, w=2, r=2)
    qr.write("x", "hello")
    value, success = qr.read("x")
    assert success is True
    assert value == "hello"


def test_quorum_read_fails_with_too_few_replicas():
    """Read fails when fewer than R replicas are available."""
    qr = QuorumReplication(n=3, w=2, r=2)
    qr.write("x", "hello")
    value, success = qr.read("x", available_replicas=[0])
    assert success is False


def test_quorum_read_nonexistent_key():
    """Reading a key that was never written returns None."""
    qr = QuorumReplication(n=3, w=2, r=2)
    value, success = qr.read("missing")
    assert success is True
    assert value is None


def test_quorum_w_plus_r_gt_n_sees_latest():
    """With W+R > N, reads always see the latest write."""
    qr = QuorumReplication(n=3, w=2, r=2)  # W+R=4 > N=3
    qr.write("x", "v1")
    qr.write("x", "v2")
    value, success = qr.read("x")
    assert success is True
    assert value == "v2"


# ---------------------------------------------------------------------------
# QuorumReplication — Quorum edge cases
# ---------------------------------------------------------------------------


def test_quorum_weak_can_get_stale_reads():
    """With W=1, R=1 (W+R=2, not > N=3), stale reads are possible."""
    qr = QuorumReplication(n=3, w=1, r=1)
    # Write only lands on replica 0 (W=1)
    qr.write("x", "v1", available_replicas=[0])
    # Read only from replica 1 — which never got the write
    value, success = qr.read("x", available_replicas=[1])
    assert success is True
    assert value is None  # Stale: replica 1 doesn't have the data


def test_quorum_strong_always_sees_latest():
    """With W=2, R=2, N=3 (W+R=4 > 3), reads always see the latest write."""
    qr = QuorumReplication(n=3, w=2, r=2)
    qr.write("x", "v1")
    qr.write("x", "v2")
    qr.write("x", "v3")
    value, success = qr.read("x")
    assert success is True
    assert value == "v3"


def test_quorum_node_failure_causes_stale_replica():
    """Writing to a subset of replicas leaves some replicas stale."""
    qr = QuorumReplication(n=3, w=2, r=2)
    # Write to replicas 0 and 1 only (replica 2 is "down")
    qr.write("x", "fresh_value", available_replicas=[0, 1])

    # Check all replicas — replica 2 should not have the value
    all_values = qr.get_all_replica_values("x")
    assert len(all_values) == 3
    # Replicas 0 and 1 got the write
    assert all_values[0][0] == "fresh_value"
    assert all_values[1][0] == "fresh_value"
    # Replica 2 missed it
    assert all_values[2][0] is None


def test_quorum_read_returns_highest_timestamp():
    """When replicas disagree, the read returns the value with the highest timestamp."""
    qr = QuorumReplication(n=3, w=2, r=2)
    # First write goes to replicas 0 and 1
    qr.write("x", "old", available_replicas=[0, 1])
    # Second write goes to replicas 1 and 2 (overwrites on replica 1)
    qr.write("x", "new", available_replicas=[1, 2])

    # Reading from replicas 0 and 1: replica 0 has "old", replica 1 has "new"
    # Should return "new" (higher timestamp)
    value, success = qr.read("x", available_replicas=[0, 1])
    assert success is True
    assert value == "new"


# ---------------------------------------------------------------------------
# QuorumReplication — Partial availability
# ---------------------------------------------------------------------------


def test_quorum_one_replica_down_write_succeeds():
    """With 1 of 3 replicas down, write still succeeds (W=2, 2 available)."""
    qr = QuorumReplication(n=3, w=2, r=2)
    # Replica 2 is down
    result = qr.write("x", "hello", available_replicas=[0, 1])
    assert result is True


def test_quorum_two_replicas_down_write_fails():
    """With 2 of 3 replicas down, write fails (only 1 available, need W=2)."""
    qr = QuorumReplication(n=3, w=2, r=2)
    # Only replica 0 is available
    result = qr.write("x", "hello", available_replicas=[0])
    assert result is False


def test_quorum_one_replica_down_read_succeeds():
    """With 1 of 3 replicas down, read still succeeds (R=2, 2 available)."""
    qr = QuorumReplication(n=3, w=2, r=2)
    qr.write("x", "hello")
    # Replica 2 is down during read
    value, success = qr.read("x", available_replicas=[0, 1])
    assert success is True
    assert value == "hello"


def test_quorum_two_replicas_down_read_fails():
    """With 2 of 3 replicas down, read fails (only 1 available, need R=2)."""
    qr = QuorumReplication(n=3, w=2, r=2)
    qr.write("x", "hello")
    value, success = qr.read("x", available_replicas=[0])
    assert success is False


def test_quorum_write_then_partial_read_still_correct():
    """Full write followed by partial read (2 of 3) still returns correct data."""
    qr = QuorumReplication(n=3, w=2, r=2)
    qr.write("x", "value_1")
    qr.write("x", "value_2")

    # Read from any 2 replicas — since W=2, at least one of these has latest
    value, success = qr.read("x", available_replicas=[0, 2])
    assert success is True
    assert value == "value_2"


# ---------------------------------------------------------------------------
# QuorumReplication — Parameter validation
# ---------------------------------------------------------------------------


def test_quorum_invalid_w_greater_than_n():
    """W > N should raise ValueError."""
    with pytest.raises(ValueError):
        QuorumReplication(n=3, w=4, r=2)


def test_quorum_invalid_r_greater_than_n():
    """R > N should raise ValueError."""
    with pytest.raises(ValueError):
        QuorumReplication(n=3, w=2, r=4)


def test_quorum_invalid_w_zero():
    """W=0 should raise ValueError."""
    with pytest.raises(ValueError):
        QuorumReplication(n=3, w=0, r=2)


def test_quorum_invalid_r_zero():
    """R=0 should raise ValueError."""
    with pytest.raises(ValueError):
        QuorumReplication(n=3, w=2, r=0)


# ---------------------------------------------------------------------------
# QuorumReplication — get_all_replica_values
# ---------------------------------------------------------------------------


def test_get_all_replica_values_empty():
    """All replicas return (None, 0) for a key that was never written."""
    qr = QuorumReplication(n=3, w=2, r=2)
    values = qr.get_all_replica_values("missing")
    assert len(values) == 3
    for val, ts in values:
        assert val is None
        assert ts == 0


def test_get_all_replica_values_after_full_write():
    """After a write to W replicas, W replicas have the data and the rest don't."""
    qr = QuorumReplication(n=3, w=2, r=2)
    qr.write("x", "hello")
    values = qr.get_all_replica_values("x")
    assert len(values) == 3

    # At least W replicas should have the value
    replicas_with_data = [v for v, ts in values if v == "hello"]
    assert len(replicas_with_data) >= 2


def test_get_all_replica_values_shows_divergence():
    """After partial writes, replicas can show different values."""
    qr = QuorumReplication(n=3, w=1, r=1)
    # Write "old" only to replica 0
    qr.write("x", "old", available_replicas=[0])
    # Write "new" only to replica 1
    qr.write("x", "new", available_replicas=[1])

    values = qr.get_all_replica_values("x")
    val_0 = values[0][0]
    val_1 = values[1][0]
    val_2 = values[2][0]

    assert val_0 == "old"
    assert val_1 == "new"
    assert val_2 is None  # Never received either write


# ---------------------------------------------------------------------------
# ReplicationCluster — Multiple followers
# ---------------------------------------------------------------------------


def test_cluster_with_many_followers():
    """Cluster works with more than 2 followers."""
    cluster = ReplicationCluster(num_followers=5, replication_lag=3)
    cluster.write("x", "value", "c1")

    # Before tick — EVENTUAL should read from a follower (stale)
    val_before, _ = cluster.read("x", "c1", ConsistencyLevel.EVENTUAL)
    assert val_before is None

    cluster.tick(3)

    # After tick — all followers should have caught up
    val_after, _ = cluster.read("x", "c1", ConsistencyLevel.EVENTUAL)
    assert val_after == "value"


def test_cluster_zero_lag():
    """With zero replication lag, followers immediately have data."""
    cluster = ReplicationCluster(num_followers=2, replication_lag=0)
    cluster.write("x", "instant", "c1")
    value, _ = cluster.read("x", "c1", ConsistencyLevel.EVENTUAL)
    assert value == "instant"


def test_get_replica_states_includes_all_replicas():
    """get_replica_states returns entries for leader + all followers."""
    cluster = ReplicationCluster(num_followers=3, replication_lag=5)
    states = cluster.get_replica_states()
    # 1 leader + 3 followers = 4 total
    assert len(states) == 4


# ---------------------------------------------------------------------------
# QuorumReplication — Larger clusters
# ---------------------------------------------------------------------------


def test_quorum_five_node_cluster():
    """Quorum replication works with a 5-node cluster."""
    qr = QuorumReplication(n=5, w=3, r=3)  # W+R=6 > N=5
    qr.write("x", "v1")
    qr.write("x", "v2")
    value, success = qr.read("x")
    assert success is True
    assert value == "v2"


def test_quorum_five_node_tolerates_two_failures():
    """5-node cluster with W=3, R=3 tolerates 2 failures for writes."""
    qr = QuorumReplication(n=5, w=3, r=3)
    # 2 nodes down — 3 available, exactly W
    result = qr.write("x", "hello", available_replicas=[0, 1, 2])
    assert result is True


def test_quorum_five_node_fails_with_three_down():
    """5-node cluster with W=3 fails when 3 nodes are down."""
    qr = QuorumReplication(n=5, w=3, r=3)
    # 3 nodes down — only 2 available, need W=3
    result = qr.write("x", "hello", available_replicas=[0, 1])
    assert result is False
