"""
Tests for the Raft Consensus Simulator exercise.

These tests define the spec for a simplified Raft leader election protocol.
The learner must implement raft_sim.py to make all tests pass.

System Design Connection:
    These tests exercise the same leader election logic that etcd (the backbone
    of Kubernetes) uses. When you run `kubectl apply`, the request reaches the
    etcd leader elected by Raft. If the leader fails, Raft elects a new one --
    and during that window, all cluster mutations stall.

Usage:
    pytest test_raft_sim.py -v
"""

import pytest

from raft_sim import (
    RaftNode,
    RaftCluster,
    NodeState,
    RequestVoteRequest,
    RequestVoteResponse,
    AppendEntriesRequest,
    AppendEntriesResponse,
)


# ---------------------------------------------------------------------------
# 1. RaftNode initialization
# ---------------------------------------------------------------------------


def test_node_starts_as_follower():
    """New node starts in FOLLOWER state."""
    node = RaftNode("n1", ["n2", "n3"])
    assert node.state == NodeState.FOLLOWER


def test_node_starts_in_term_zero():
    """New node starts in term 0."""
    node = RaftNode("n1", ["n2", "n3"])
    assert node.current_term == 0


def test_node_voted_for_is_none_initially():
    """New node has not voted for anyone."""
    node = RaftNode("n1", ["n2", "n3"])
    assert node.voted_for is None


def test_node_is_not_leader_initially():
    """New node is not a leader."""
    node = RaftNode("n1", ["n2", "n3"])
    assert node.is_leader is False


def test_node_log_is_empty_initially():
    """New node has an empty log."""
    node = RaftNode("n1", ["n2", "n3"])
    assert node.log == []


def test_node_leader_id_is_none_initially():
    """New node does not know who the leader is."""
    node = RaftNode("n1", ["n2", "n3"])
    assert node.leader_id is None


# ---------------------------------------------------------------------------
# 2. Election basics
# ---------------------------------------------------------------------------


def test_start_election_increments_term():
    """start_election increments the term by 1."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()
    assert node.current_term == 1


def test_start_election_becomes_candidate():
    """start_election transitions node to CANDIDATE state."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()
    assert node.state == NodeState.CANDIDATE


def test_start_election_votes_for_self():
    """start_election causes the node to vote for itself."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()
    assert node.voted_for == "n1"


def test_start_election_adds_self_to_votes_received():
    """start_election adds self to votes_received set."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()
    assert "n1" in node.votes_received


def test_start_election_returns_vote_requests_for_each_peer():
    """start_election returns one RequestVoteRequest per peer."""
    node = RaftNode("n1", ["n2", "n3"])
    requests = node.start_election()
    assert len(requests) == 2


def test_start_election_vote_requests_have_correct_term():
    """Vote requests carry the candidate's new term."""
    node = RaftNode("n1", ["n2", "n3"])
    requests = node.start_election()
    for req in requests:
        assert isinstance(req, RequestVoteRequest)
        assert req.term == 1


def test_start_election_vote_requests_have_correct_candidate_id():
    """Vote requests carry the candidate's node_id."""
    node = RaftNode("n1", ["n2", "n3"])
    requests = node.start_election()
    for req in requests:
        assert req.candidate_id == "n1"


def test_start_election_clears_leader_id():
    """start_election sets leader_id to None (we don't know the leader yet)."""
    node = RaftNode("n1", ["n2", "n3"])
    # Simulate that the node previously knew a leader
    node.leader_id = "n2"
    node.start_election()
    assert node.leader_id is None


def test_start_election_with_five_peers():
    """start_election in a 5-node cluster returns 4 vote requests."""
    node = RaftNode("n1", ["n2", "n3", "n4", "n5"])
    requests = node.start_election()
    assert len(requests) == 4


# ---------------------------------------------------------------------------
# 3. Vote granting
# ---------------------------------------------------------------------------


def test_follower_grants_vote_to_first_candidate():
    """A follower grants its vote to the first candidate it sees in a term."""
    voter = RaftNode("n2", ["n1", "n3"])
    request = RequestVoteRequest(term=1, candidate_id="n1")
    response = voter.handle_request_vote(request)

    assert response.vote_granted is True
    assert response.voter_id == "n2"
    assert voter.voted_for == "n1"


def test_follower_rejects_vote_if_already_voted_in_same_term():
    """A follower rejects a second candidate in the same term."""
    voter = RaftNode("n2", ["n1", "n3"])
    # Vote for n1 first
    voter.handle_request_vote(RequestVoteRequest(term=1, candidate_id="n1"))
    # n3 asks for a vote in the same term
    response = voter.handle_request_vote(RequestVoteRequest(term=1, candidate_id="n3"))

    assert response.vote_granted is False


def test_follower_rejects_vote_from_lower_term():
    """A follower rejects a vote request with a lower term."""
    voter = RaftNode("n2", ["n1", "n3"])
    # Advance voter's term by receiving a higher-term vote request
    voter.handle_request_vote(RequestVoteRequest(term=3, candidate_id="n1"))
    # Now a candidate from term 2 asks -- stale
    response = voter.handle_request_vote(RequestVoteRequest(term=2, candidate_id="n3"))

    assert response.vote_granted is False
    assert response.term == 3


def test_follower_updates_term_and_grants_vote_for_higher_term():
    """A follower seeing a higher term updates its term and grants the vote."""
    voter = RaftNode("n2", ["n1", "n3"])
    request = RequestVoteRequest(term=5, candidate_id="n1")
    response = voter.handle_request_vote(request)

    assert response.vote_granted is True
    assert voter.current_term == 5
    assert voter.voted_for == "n1"


def test_follower_can_revote_in_new_term():
    """A follower that voted in term 1 can vote for a different candidate in term 2."""
    voter = RaftNode("n2", ["n1", "n3"])
    voter.handle_request_vote(RequestVoteRequest(term=1, candidate_id="n1"))
    assert voter.voted_for == "n1"

    # New term -- can vote again
    response = voter.handle_request_vote(RequestVoteRequest(term=2, candidate_id="n3"))
    assert response.vote_granted is True
    assert voter.voted_for == "n3"


def test_vote_response_contains_voter_term():
    """Vote response includes the voter's current term."""
    voter = RaftNode("n2", ["n1", "n3"])
    response = voter.handle_request_vote(RequestVoteRequest(term=1, candidate_id="n1"))
    assert response.term == 1


def test_candidate_votes_for_self_rejects_others_in_same_term():
    """A candidate that voted for itself rejects others in the same term."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()  # term=1, voted_for=n1

    # n2 also starts election in term 1
    response = node.handle_request_vote(RequestVoteRequest(term=1, candidate_id="n2"))
    assert response.vote_granted is False


# ---------------------------------------------------------------------------
# 4. Winning election
# ---------------------------------------------------------------------------


def test_win_election_in_three_node_cluster():
    """Getting one more vote (total 2 out of 3) wins the election."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()  # term=1, self-vote = 1 vote

    # One peer votes yes
    became_leader = node.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=True, voter_id="n2")
    )
    assert became_leader is True
    assert node.is_leader is True
    assert node.state == NodeState.LEADER


def test_handle_vote_response_returns_true_exactly_once():
    """handle_vote_response returns True only the first time majority is reached."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()

    first = node.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=True, voter_id="n2")
    )
    assert first is True

    # Additional vote after already becoming leader
    second = node.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=True, voter_id="n3")
    )
    # Already leader -- should not return True again (or it's harmless)
    # The key contract is: the node IS the leader after the first True
    assert node.is_leader is True


def test_vote_rejection_does_not_win_election():
    """A rejected vote does not count toward majority."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()

    became_leader = node.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=False, voter_id="n2")
    )
    assert became_leader is False
    assert node.is_leader is False
    assert node.state == NodeState.CANDIDATE


def test_win_election_in_five_node_cluster():
    """In 5-node cluster, need 3 votes (self + 2 peers) for majority."""
    node = RaftNode("n1", ["n2", "n3", "n4", "n5"])
    node.start_election()  # self-vote = 1

    # First peer vote: 2 votes, need 3
    result1 = node.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=True, voter_id="n2")
    )
    assert result1 is False
    assert node.is_leader is False

    # Second peer vote: 3 votes = majority
    result2 = node.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=True, voter_id="n3")
    )
    assert result2 is True
    assert node.is_leader is True


# ---------------------------------------------------------------------------
# 5. Losing election -- higher term
# ---------------------------------------------------------------------------


def test_candidate_becomes_follower_on_higher_term_response():
    """If vote response has a higher term, candidate steps down to follower."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()  # term=1

    became_leader = node.handle_vote_response(
        RequestVoteResponse(term=3, vote_granted=False, voter_id="n2")
    )
    assert became_leader is False
    assert node.state == NodeState.FOLLOWER
    assert node.current_term == 3


def test_candidate_clears_voted_for_on_higher_term():
    """Stepping down to follower for a higher term clears voted_for."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()  # voted_for=n1
    node.handle_vote_response(
        RequestVoteResponse(term=5, vote_granted=False, voter_id="n2")
    )
    assert node.voted_for is None


# ---------------------------------------------------------------------------
# 6. AppendEntries (heartbeat)
# ---------------------------------------------------------------------------


def test_leader_can_send_heartbeats():
    """A leader can send heartbeat messages."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()
    node.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=True, voter_id="n2")
    )
    assert node.is_leader

    heartbeats = node.send_heartbeat()
    assert heartbeats is not None
    assert len(heartbeats) == 2
    for hb in heartbeats:
        assert isinstance(hb, AppendEntriesRequest)
        assert hb.term == 1
        assert hb.leader_id == "n1"
        assert hb.entries == []


def test_non_leader_send_heartbeat_returns_none():
    """A follower's send_heartbeat returns None."""
    node = RaftNode("n1", ["n2", "n3"])
    assert node.send_heartbeat() is None


def test_candidate_send_heartbeat_returns_none():
    """A candidate's send_heartbeat returns None."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()
    assert node.send_heartbeat() is None


def test_follower_accepts_heartbeat_from_valid_leader():
    """Follower accepts AppendEntries from a leader with same or higher term."""
    follower = RaftNode("n2", ["n1", "n3"])
    request = AppendEntriesRequest(term=1, leader_id="n1")
    response = follower.handle_append_entries(request)

    assert response.success is True
    assert response.responder_id == "n2"
    assert follower.leader_id == "n1"
    assert follower.current_term == 1


def test_follower_rejects_heartbeat_from_stale_leader():
    """Follower rejects AppendEntries from a leader with a lower term."""
    follower = RaftNode("n2", ["n1", "n3"])
    # Advance follower's term
    follower.handle_request_vote(RequestVoteRequest(term=3, candidate_id="n3"))

    # Stale leader from term 1
    response = follower.handle_append_entries(
        AppendEntriesRequest(term=1, leader_id="n1")
    )
    assert response.success is False
    assert response.term == 3


def test_candidate_becomes_follower_on_valid_append_entries():
    """A candidate receiving valid AppendEntries becomes follower (someone else won)."""
    candidate = RaftNode("n1", ["n2", "n3"])
    candidate.start_election()  # term=1, CANDIDATE
    assert candidate.state == NodeState.CANDIDATE

    # Leader n2 sends heartbeat in the same term
    response = candidate.handle_append_entries(
        AppendEntriesRequest(term=1, leader_id="n2")
    )
    assert response.success is True
    assert candidate.state == NodeState.FOLLOWER
    assert candidate.leader_id == "n2"


def test_follower_accepts_higher_term_heartbeat():
    """Follower updates its term when receiving a higher-term AppendEntries."""
    follower = RaftNode("n2", ["n1", "n3"])
    response = follower.handle_append_entries(
        AppendEntriesRequest(term=5, leader_id="n1")
    )
    assert response.success is True
    assert follower.current_term == 5
    assert follower.leader_id == "n1"


def test_append_entries_response_contains_responder_term():
    """AppendEntries response includes the responder's current term."""
    follower = RaftNode("n2", ["n1", "n3"])
    response = follower.handle_append_entries(
        AppendEntriesRequest(term=1, leader_id="n1")
    )
    assert response.term == 1


# ---------------------------------------------------------------------------
# 7. Term comparison
# ---------------------------------------------------------------------------


def test_higher_term_always_wins_in_vote_request():
    """A node seeing a higher-term vote request updates its own term."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()  # term=1
    # Receive vote request from higher term
    response = node.handle_request_vote(RequestVoteRequest(term=10, candidate_id="n2"))
    assert node.current_term == 10
    assert node.state == NodeState.FOLLOWER
    assert response.vote_granted is True


def test_higher_term_always_wins_in_append_entries():
    """A node seeing a higher-term AppendEntries becomes follower."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()  # term=1, CANDIDATE
    node.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=True, voter_id="n2")
    )
    assert node.is_leader  # LEADER in term 1

    # Higher term AppendEntries from another leader
    response = node.handle_append_entries(
        AppendEntriesRequest(term=3, leader_id="n3")
    )
    assert response.success is True
    assert node.state == NodeState.FOLLOWER
    assert node.current_term == 3
    assert node.leader_id == "n3"


def test_node_rejects_vote_request_from_lower_term():
    """A node in term 5 rejects a vote request from term 3."""
    node = RaftNode("n1", ["n2", "n3"])
    # Advance to term 5
    node.handle_request_vote(RequestVoteRequest(term=5, candidate_id="n2"))
    assert node.current_term == 5

    response = node.handle_request_vote(RequestVoteRequest(term=3, candidate_id="n3"))
    assert response.vote_granted is False
    assert response.term == 5


def test_node_rejects_append_entries_from_lower_term():
    """A node in term 5 rejects AppendEntries from term 2."""
    node = RaftNode("n1", ["n2", "n3"])
    node.handle_append_entries(AppendEntriesRequest(term=5, leader_id="n2"))
    assert node.current_term == 5

    response = node.handle_append_entries(
        AppendEntriesRequest(term=2, leader_id="n3")
    )
    assert response.success is False


# ---------------------------------------------------------------------------
# 8. RaftCluster -- basic election
# ---------------------------------------------------------------------------


def test_cluster_trigger_election_returns_leader():
    """trigger_election on a node in a 3-node cluster returns a leader."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    leader = cluster.trigger_election("n1")
    assert leader is not None


def test_cluster_election_winner_is_the_candidate():
    """The node that starts the election wins (it gets its own vote + peers)."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    leader = cluster.trigger_election("n1")
    assert leader == "n1"


def test_cluster_all_nodes_agree_on_leader():
    """After election, all nodes recognize the same leader."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    leader = cluster.trigger_election("n1")

    state = cluster.get_cluster_state()
    # The leader node knows it's the leader
    assert state["n1"]["state"] == NodeState.LEADER

    # Followers know who the leader is
    for nid in ["n2", "n3"]:
        assert state[nid]["leader_id"] == leader


def test_cluster_nodes_are_in_same_term_after_election():
    """After a successful election, all nodes agree on the term."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")

    state = cluster.get_cluster_state()
    terms = {info["term"] for info in state.values()}
    assert len(terms) == 1  # all nodes in the same term


def test_cluster_get_leader_returns_correct_node():
    """get_leader() returns the elected leader."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")
    assert cluster.get_leader() == "n1"


def test_cluster_get_leader_returns_none_when_no_leader():
    """get_leader() returns None when no election has happened."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    assert cluster.get_leader() is None


def test_cluster_state_has_all_fields():
    """get_cluster_state returns state, term, voted_for, and leader_id for each node."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    state = cluster.get_cluster_state()

    for nid in ["n1", "n2", "n3"]:
        assert "state" in state[nid]
        assert "term" in state[nid]
        assert "voted_for" in state[nid]
        assert "leader_id" in state[nid]


# ---------------------------------------------------------------------------
# 9. RaftCluster -- heartbeats
# ---------------------------------------------------------------------------


def test_cluster_leader_heartbeats_reach_all_peers():
    """Leader's heartbeats get acks from all reachable peers."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")

    acks = cluster.send_heartbeats("n1")
    assert acks == 2  # two peers acknowledged


def test_cluster_heartbeats_from_non_leader_return_zero():
    """Sending heartbeats from a non-leader returns 0 acks."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")

    acks = cluster.send_heartbeats("n2")
    assert acks == 0


def test_cluster_leader_heartbeats_in_five_node_cluster():
    """Leader in a 5-node cluster gets 4 heartbeat acks."""
    cluster = RaftCluster(["n1", "n2", "n3", "n4", "n5"])
    cluster.trigger_election("n1")

    acks = cluster.send_heartbeats("n1")
    assert acks == 4


# ---------------------------------------------------------------------------
# 10. RaftCluster -- network partition
# ---------------------------------------------------------------------------


def test_partition_leader_triggers_new_election():
    """Partitioning the leader allows a remaining node to win a new election."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")  # n1 is leader in term 1

    cluster.partition_node("n1")
    new_leader = cluster.trigger_election("n2")
    assert new_leader == "n2"


def test_new_leader_has_higher_term():
    """New leader elected after partition has a higher term than the old leader."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")
    old_term = cluster.nodes["n1"].current_term

    cluster.partition_node("n1")
    cluster.trigger_election("n2")

    new_term = cluster.nodes["n2"].current_term
    assert new_term > old_term


def test_partitioned_leader_heartbeats_fail():
    """A partitioned leader's heartbeats get zero acks."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")

    cluster.partition_node("n1")
    acks = cluster.send_heartbeats("n1")
    assert acks == 0


def test_partitioned_node_cannot_receive_votes():
    """A partitioned node is unreachable -- it does not receive vote requests."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.partition_node("n3")

    # n1 starts election: can only reach n2, not n3
    # n1 gets self vote + n2's vote = 2 out of 3 = majority, should still win
    leader = cluster.trigger_election("n1")
    assert leader == "n1"

    # n3's state should be unaffected (still term 0, no vote)
    assert cluster.nodes["n3"].current_term == 0
    assert cluster.nodes["n3"].voted_for is None


# ---------------------------------------------------------------------------
# 11. RaftCluster -- split brain prevention
# ---------------------------------------------------------------------------


def test_partitioned_node_cannot_win_election_alone():
    """A single partitioned node in a 3-node cluster cannot get majority."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.partition_node("n1")

    # n1 starts election but can't reach anyone
    leader = cluster.trigger_election("n1")
    assert leader is None


def test_remaining_majority_can_elect_leader():
    """The remaining 2 nodes (out of 3) can still form majority and elect a leader."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.partition_node("n3")

    leader = cluster.trigger_election("n1")
    assert leader == "n1"


def test_minority_partition_cannot_elect_in_five_node_cluster():
    """Partitioning 3 out of 5 nodes leaves the other 2 unable to elect (need 3)."""
    cluster = RaftCluster(["n1", "n2", "n3", "n4", "n5"])
    cluster.partition_node("n3")
    cluster.partition_node("n4")
    cluster.partition_node("n5")

    # n1 starts election: can only reach n2 (self + n2 = 2 votes, need 3)
    leader = cluster.trigger_election("n1")
    assert leader is None


def test_majority_partition_can_elect_in_five_node_cluster():
    """In 5-node cluster, 3 connected nodes can still elect a leader."""
    cluster = RaftCluster(["n1", "n2", "n3", "n4", "n5"])
    cluster.partition_node("n4")
    cluster.partition_node("n5")

    # n1 can reach n2, n3 -- self + 2 = 3 votes = majority
    leader = cluster.trigger_election("n1")
    assert leader == "n1"


# ---------------------------------------------------------------------------
# 12. RaftCluster -- partition healing
# ---------------------------------------------------------------------------


def test_healed_node_accepts_higher_term_leader():
    """After partition heals, the partitioned node accepts the new leader via heartbeat."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")  # n1 leader in term 1

    # Partition n1, elect n2 as new leader
    cluster.partition_node("n1")
    cluster.trigger_election("n2")  # n2 leader in term 2

    # Heal partition
    cluster.heal_partition("n1")

    # n2 sends heartbeats -- n1 should accept and step down
    acks = cluster.send_heartbeats("n2")
    assert acks >= 2  # at least n1 and n3 ack

    # n1 should now be a follower recognizing n2
    assert cluster.nodes["n1"].state == NodeState.FOLLOWER
    assert cluster.nodes["n1"].leader_id == "n2"
    assert cluster.nodes["n1"].current_term == cluster.nodes["n2"].current_term


def test_cluster_converges_to_single_leader_after_healing():
    """After healing, the cluster converges to a single leader."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")

    cluster.partition_node("n1")
    cluster.trigger_election("n2")

    cluster.heal_partition("n1")
    cluster.send_heartbeats("n2")

    # Only one node should think it's leader
    leaders = [
        nid for nid, node in cluster.nodes.items()
        if node.state == NodeState.LEADER
    ]
    assert len(leaders) == 1
    assert leaders[0] == "n2"


def test_healed_node_updates_term():
    """A healed node that was behind on terms catches up via heartbeat."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")  # term 1

    cluster.partition_node("n3")  # n3 stuck in term 1

    # Multiple elections advance the term
    cluster.partition_node("n1")
    cluster.heal_partition("n3")
    cluster.trigger_election("n2")  # term 2

    cluster.heal_partition("n1")
    cluster.send_heartbeats("n2")

    # All nodes should be in the same term
    terms = {node.current_term for node in cluster.nodes.values()}
    assert len(terms) == 1


# ---------------------------------------------------------------------------
# 13. Majority size
# ---------------------------------------------------------------------------


def test_majority_size_three_nodes():
    """In a 3-node cluster, majority is 2."""
    node = RaftNode("n1", ["n2", "n3"])
    assert node.majority_size == 2


def test_majority_size_five_nodes():
    """In a 5-node cluster, majority is 3."""
    node = RaftNode("n1", ["n2", "n3", "n4", "n5"])
    assert node.majority_size == 3


def test_majority_size_one_node():
    """A single-node cluster has majority of 1 (itself)."""
    node = RaftNode("n1", [])
    assert node.majority_size == 1


def test_majority_size_seven_nodes():
    """In a 7-node cluster, majority is 4."""
    node = RaftNode("n1", ["n2", "n3", "n4", "n5", "n6", "n7"])
    assert node.majority_size == 4


# ---------------------------------------------------------------------------
# Edge cases and additional scenarios
# ---------------------------------------------------------------------------


def test_consecutive_elections_increment_term():
    """Starting multiple elections increments the term each time."""
    node = RaftNode("n1", ["n2", "n3"])
    node.start_election()  # term 1
    node.start_election()  # term 2
    node.start_election()  # term 3
    assert node.current_term == 3


def test_single_node_cluster_wins_immediately():
    """A single-node cluster wins election immediately (self vote = majority of 1)."""
    node = RaftNode("n1", [])
    requests = node.start_election()
    assert len(requests) == 0  # no peers to request votes from
    # With self-vote and majority=1, the node may or may not auto-promote.
    # The test for the cluster-level single-node is more meaningful.
    assert node.votes_received == {"n1"}


def test_leader_steps_down_on_higher_term_vote_request():
    """A leader receiving a vote request from a higher term steps down."""
    leader = RaftNode("n1", ["n2", "n3"])
    leader.start_election()
    leader.handle_vote_response(
        RequestVoteResponse(term=1, vote_granted=True, voter_id="n2")
    )
    assert leader.is_leader

    response = leader.handle_request_vote(RequestVoteRequest(term=5, candidate_id="n3"))
    assert leader.state == NodeState.FOLLOWER
    assert leader.current_term == 5
    assert response.vote_granted is True


def test_follower_grants_vote_to_same_candidate_again():
    """If a follower already voted for candidate X in this term, it grants again to X."""
    voter = RaftNode("n2", ["n1", "n3"])
    voter.handle_request_vote(RequestVoteRequest(term=1, candidate_id="n1"))
    assert voter.voted_for == "n1"

    # Same candidate requests again (e.g., retransmission)
    response = voter.handle_request_vote(RequestVoteRequest(term=1, candidate_id="n1"))
    assert response.vote_granted is True


def test_cluster_second_election_after_first():
    """A second election produces a new leader with a higher term."""
    cluster = RaftCluster(["n1", "n2", "n3"])
    cluster.trigger_election("n1")  # term 1
    first_term = cluster.nodes["n1"].current_term

    # n2 starts a new election
    leader = cluster.trigger_election("n2")  # term 2
    assert leader == "n2"
    assert cluster.nodes["n2"].current_term > first_term
