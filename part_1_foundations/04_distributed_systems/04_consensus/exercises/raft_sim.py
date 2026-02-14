"""
Simplified Raft Consensus Simulator

Implement the core of Raft's leader election protocol: term-based voting,
election timeouts, heartbeats, and split-brain prevention. This is a
simplified simulation — real Raft also includes log replication and
safety guarantees, but leader election is the foundation.

System Design Connection:
    etcd uses Raft and is the backbone of Kubernetes — all cluster state
    (pods, services, configmaps, secrets) is stored in etcd. When the etcd
    leader fails, Raft elects a new leader, and during that transition ALL
    Kubernetes operations stall (no pod scheduling, no service updates).
    Understanding Raft helps you reason about: why etcd clusters should be
    3 or 5 nodes (never even), why cross-region etcd is problematic (RTT
    affects heartbeat timing), and why etcd performance directly impacts
    Kubernetes responsiveness.

DDIA Reference: Chapter 9 (Consistency and Consensus)
Raft Paper: "In Search of an Understandable Consensus Algorithm" (Ongaro, 2014)

Usage:
    pytest test_raft_sim.py
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class NodeState(Enum):
    """Raft node states."""
    FOLLOWER = "follower"
    CANDIDATE = "candidate"
    LEADER = "leader"


@dataclass
class RequestVoteRequest:
    """
    RequestVote RPC sent by candidates during election.

    Attributes:
        term: Candidate's current term.
        candidate_id: ID of the candidate requesting the vote.
        last_log_index: Index of candidate's last log entry (for log comparison).
        last_log_term: Term of candidate's last log entry (for log comparison).
    """
    term: int
    candidate_id: str
    last_log_index: int = 0
    last_log_term: int = 0


@dataclass
class RequestVoteResponse:
    """
    Response to RequestVote RPC.

    Attributes:
        term: Responder's current term (for candidate to update itself).
        vote_granted: True if the responder voted for the candidate.
        voter_id: ID of the node that sent this response.
    """
    term: int
    vote_granted: bool
    voter_id: str


@dataclass
class AppendEntriesRequest:
    """
    AppendEntries RPC sent by leaders (also serves as heartbeat).

    When entries is empty, this is a heartbeat.

    Attributes:
        term: Leader's current term.
        leader_id: ID of the leader sending this.
        entries: Log entries to append (empty for heartbeat).
    """
    term: int
    leader_id: str
    entries: list[Any] = field(default_factory=list)


@dataclass
class AppendEntriesResponse:
    """
    Response to AppendEntries RPC.

    Attributes:
        term: Responder's current term.
        success: True if the follower accepted the entries.
        responder_id: ID of the responding node.
    """
    term: int
    success: bool
    responder_id: str


class RaftNode:
    """
    A single node in a Raft cluster.

    Implements the core Raft state machine for leader election:
    - Followers wait for heartbeats; if timeout, become candidate
    - Candidates request votes from all peers; majority wins
    - Leaders send periodic heartbeats to maintain authority

    Safety properties:
    - At most one leader per term (election safety)
    - A node votes for at most one candidate per term
    - Higher terms always win (term acts as a logical clock)

    Attributes:
        node_id: Unique identifier for this node.
        state: Current state (FOLLOWER, CANDIDATE, or LEADER).
        current_term: The latest term this node has seen.
        voted_for: Candidate ID this node voted for in current term (or None).
        log: The replicated log entries.
        peers: List of peer node IDs.
    """

    def __init__(self, node_id: str, peer_ids: list[str]) -> None:
        """
        Initialize a Raft node as a follower in term 0.

        Args:
            node_id: Unique identifier for this node.
            peer_ids: List of all other node IDs in the cluster.
        """
        # HINT: Initialize:
        #   - node_id, peers (list of peer IDs)
        #   - state = FOLLOWER
        #   - current_term = 0
        #   - voted_for = None
        #   - log = [] (list of (term, entry) tuples)
        #   - leader_id = None (who this node thinks is the leader)
        #   - votes_received = set() (votes received during current election)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def start_election(self) -> list[RequestVoteRequest]:
        """
        Start an election: transition to candidate state.

        Steps:
            1. Increment current_term
            2. Transition to CANDIDATE state
            3. Vote for self
            4. Create RequestVoteRequest messages for all peers

        Returns:
            List of RequestVoteRequest messages to send to peers.
        """
        # HINT:
        # 1. self.current_term += 1
        # 2. self.state = NodeState.CANDIDATE
        # 3. self.voted_for = self.node_id
        # 4. self.votes_received = {self.node_id}
        # 5. self.leader_id = None
        # 6. Create RequestVoteRequest for each peer with current term,
        #    self.node_id, and last log info
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def handle_request_vote(self, request: RequestVoteRequest) -> RequestVoteResponse:
        """
        Handle a RequestVote RPC from a candidate.

        Voting rules:
            1. If request.term < current_term: reject (stale candidate)
            2. If request.term > current_term: update term, become follower,
               then consider the vote
            3. Grant vote if: (a) haven't voted for anyone else in this term,
               AND (b) candidate's log is at least as up-to-date as ours

        Log comparison (Section 5.4.1 of Raft paper):
            Candidate's log is "at least as up-to-date" if:
            - Its last log term is greater than ours, OR
            - Its last log term equals ours AND its log is at least as long

        Args:
            request: The RequestVote RPC.

        Returns:
            RequestVoteResponse with vote decision.
        """
        # HINT:
        # 1. If request.term > self.current_term:
        #    self.current_term = request.term, become follower, clear voted_for
        # 2. If request.term < self.current_term: reject
        # 3. If already voted for someone else this term: reject
        # 4. Check log up-to-date-ness:
        #    - Get own last_log_term and last_log_index
        #    - Compare with request's
        # 5. If all checks pass: grant vote, set voted_for
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def handle_vote_response(self, response: RequestVoteResponse) -> bool:
        """
        Handle a response to our RequestVote.

        If we receive a majority of votes, become leader.

        Args:
            response: The RequestVoteResponse from a peer.

        Returns:
            True if this node just became leader (won election).
        """
        # HINT:
        # 1. If response.term > current_term: update term, become follower, return False
        # 2. If we're not a candidate: ignore (already resolved)
        # 3. If vote_granted: add voter to votes_received
        # 4. If votes_received >= majority: become leader, return True
        # Majority = (len(peers) + 1) // 2 + 1  (including self)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def handle_append_entries(
        self, request: AppendEntriesRequest
    ) -> AppendEntriesResponse:
        """
        Handle an AppendEntries RPC from a leader (or heartbeat).

        Rules:
            1. If request.term < current_term: reject (stale leader)
            2. If request.term >= current_term: recognize the leader,
               become follower if not already, reset election timeout

        Args:
            request: The AppendEntries RPC.

        Returns:
            AppendEntriesResponse indicating success or failure.
        """
        # HINT:
        # 1. If request.term < self.current_term: reject
        # 2. If request.term > self.current_term: update term
        # 3. Become follower (even if we were candidate — someone else won)
        # 4. Set leader_id = request.leader_id
        # 5. If entries are non-empty, append them to log
        # 6. Return success
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def send_heartbeat(self) -> list[AppendEntriesRequest] | None:
        """
        Send heartbeat to all peers (leader only).

        Returns:
            List of AppendEntriesRequest messages to send, or None if not leader.
        """
        # HINT: If not leader, return None.
        # Create empty AppendEntriesRequest for each peer.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _become_follower(self, term: int) -> None:
        """
        Transition to follower state for the given term.

        Args:
            term: The new term to adopt.
        """
        # HINT: Update current_term, state = FOLLOWER, voted_for = None,
        # clear votes_received
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _become_leader(self) -> None:
        """Transition to leader state."""
        # HINT: state = LEADER, leader_id = self.node_id
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def is_leader(self) -> bool:
        """Check if this node is currently the leader."""
        return self.state == NodeState.LEADER

    @property
    def majority_size(self) -> int:
        """
        The number of votes needed to win an election.
        Majority of (self + peers).
        """
        # HINT: (len(self.peers) + 1) // 2 + 1
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class RaftCluster:
    """
    A cluster of Raft nodes for simulating elections.

    Provides methods to simulate election timeouts, message delivery,
    and network partitions. This is a discrete event simulation — you
    drive time forward by calling methods, not by real wall-clock time.

    Attributes:
        nodes: Dict mapping node_id to RaftNode.
        partitioned: Set of node_ids that are network-partitioned
            (cannot send or receive messages).
    """

    def __init__(self, node_ids: list[str]) -> None:
        """
        Initialize a Raft cluster with the given node IDs.

        Args:
            node_ids: List of unique node identifiers (e.g., ["n1", "n2", "n3"]).
        """
        # HINT: Create a RaftNode for each ID, store in a dict.
        # Initialize partitioned as empty set.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def trigger_election(self, node_id: str) -> str | None:
        """
        Simulate an election timeout on the given node.

        The node starts an election. Vote requests are delivered to all
        reachable peers. Responses are collected and processed.

        Args:
            node_id: The node that timed out.

        Returns:
            The node_id of the new leader, or None if election failed
            (e.g., split vote, partitioned).
        """
        # HINT:
        # 1. Node starts election, gets RequestVoteRequests
        # 2. For each peer (if not partitioned and peer not partitioned):
        #    - Deliver RequestVoteRequest to peer
        #    - Get RequestVoteResponse
        #    - Deliver response back to the candidate
        #    - If candidate became leader, return candidate's node_id
        # 3. Return None if no majority achieved
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def send_heartbeats(self, leader_id: str) -> int:
        """
        Have the leader send heartbeats to all reachable peers.

        Args:
            leader_id: The current leader.

        Returns:
            Number of successful heartbeat acknowledgments.
        """
        # HINT: Get heartbeat messages from leader.
        # For each reachable peer, deliver AppendEntriesRequest and count successes.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def partition_node(self, node_id: str) -> None:
        """
        Simulate a network partition: isolate a node from the cluster.

        Args:
            node_id: The node to isolate.
        """
        # HINT: Add to self.partitioned set
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def heal_partition(self, node_id: str) -> None:
        """
        Heal a network partition: restore connectivity for a node.

        Args:
            node_id: The node to restore.
        """
        # HINT: Remove from self.partitioned set
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_leader(self) -> str | None:
        """
        Find the current leader (the node that thinks it's leader).

        Returns:
            The leader's node_id, or None if no leader.
            If multiple nodes think they're leader (split-brain),
            returns the one with the highest term.
        """
        # HINT: Find all nodes with state == LEADER.
        # If multiple, return the one with highest current_term.
        # If none, return None.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_cluster_state(self) -> dict[str, dict[str, Any]]:
        """
        Get a summary of the cluster state.

        Returns:
            Dict mapping node_id to {state, term, voted_for, leader_id}.
        """
        # HINT: Return dict with each node's state, current_term, voted_for, leader_id
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")
