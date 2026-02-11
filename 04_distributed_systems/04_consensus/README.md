# Consensus

Consensus is the problem of getting multiple nodes to agree on a value. It's fundamental to building reliable distributed systems.

## Learning Objectives

After completing this section, you will be able to:

1. Define the consensus problem and its requirements
2. Understand the FLP impossibility result
3. Explain the Paxos algorithm concepts
4. Understand and trace through the Raft algorithm
5. Apply consensus to practical problems

## Key Concepts

### The Consensus Problem

**Goal**: Multiple nodes agree on a single value.

**Requirements**:
1. **Agreement**: All nodes decide the same value
2. **Validity**: Decided value was proposed by some node
3. **Termination**: All correct nodes eventually decide

### Why is Consensus Hard?

**Network partitions**: Nodes can't communicate
**Node failures**: Nodes may crash at any time
**Asynchrony**: No bound on message delays

### FLP Impossibility

"Impossibility of Distributed Consensus with One Faulty Process" (1985)

**Result**: No deterministic consensus protocol can guarantee termination in an asynchronous system with even one crash failure.

**Implication**: Real systems must either:
- Use timeouts (assume partial synchrony)
- Use randomization
- Accept non-termination in some cases

### Two-Phase Commit (2PC)

Simple but flawed consensus for distributed transactions.

```
Phase 1 (Prepare):
  Coordinator: "Can you commit?"
  Participants: "Yes" or "No"

Phase 2 (Commit/Abort):
  If all said Yes:
    Coordinator: "Commit"
  Else:
    Coordinator: "Abort"
```

**Problem**: Coordinator failure blocks everyone
- Participants voted Yes, waiting for decision
- Coordinator crashed, never sends decision
- Participants can't decide on their own

### Three-Phase Commit (3PC)

Adds "pre-commit" phase, but still not partition-tolerant.

### Paxos

Lamport's consensus algorithm. Complex but foundational.

**Roles**:
- **Proposers**: Propose values
- **Acceptors**: Accept/reject proposals
- **Learners**: Learn decided value

**Key insight**: Use ballot numbers (rounds) to order proposals.

```
Phase 1 (Prepare):
  Proposer: Prepare(n)  // n = ballot number
  Acceptor: If n > highest seen:
              Promise to reject < n
              Reply with any accepted value

Phase 2 (Accept):
  Proposer: If majority promised:
              Accept(n, v)  // v = own value or highest accepted
  Acceptor: If n >= promised:
              Accept(n, v)
              Reply accepted

Decision:
  When majority accepted same (n, v):
    Value v is decided
```

**Key properties**:
- Higher ballot numbers override lower ones
- Must use already-accepted value if any (preserves safety)
- Progress requires majority availability

### Raft

"Understandable consensus" - designed for clarity.

**Three sub-problems**:
1. Leader election
2. Log replication
3. Safety

**Leader Election**:
```
States: Follower, Candidate, Leader

Follower timeout -> become Candidate
Candidate:
  - Increment term
  - Vote for self
  - Request votes from others
  - Win: majority votes -> Leader
  - Lose: see higher term -> Follower
  - Tie: timeout, try again
```

**Log Replication**:
```
Leader:
  1. Receive client request
  2. Append to local log
  3. Send AppendEntries to followers
  4. When majority acknowledges: commit
  5. Apply to state machine
  6. Respond to client

Follower:
  1. Receive AppendEntries
  2. If log matches: append, acknowledge
  3. If log conflicts: reject (leader will retry with earlier entries)
```

**Safety Guarantees**:
- Election safety: At most one leader per term
- Leader append-only: Leader never overwrites log
- Log matching: Same index+term = same entry
- Leader completeness: Committed entries in future leaders' logs
- State machine safety: Same log index = same command applied

### Raft Log Replication Example

```
Term 1, Leader: A

Client: SET x=1
A's log: [(1, SET x=1)]
A sends AppendEntries to B, C
B, C append and acknowledge
A commits, applies, responds to client

Client: SET x=2
A's log: [(1, SET x=1), (1, SET x=2)]
A sends AppendEntries...

--- A crashes, B becomes leader in term 2 ---

B's log: [(1, SET x=1), (1, SET x=2)]  (already replicated)
B continues from where A left off
```

### Raft Leader Election Example

```
Initial: A, B, C are followers, A has highest log

T=0: Election timeout at B
B: term=1, RequestVote to A, C
A: Votes for B (B's log is up-to-date)
C: Votes for B
B: Wins with 2 votes, becomes leader

T=100: B crashes
T=150: Election timeout at A
A: term=2, RequestVote to B, C
C: Votes for A
A: Wins with 2 votes (including self)
```

### Practical Considerations

**Leader lease**: Leader holds "lease" on leadership
- Prevents reads from going to partitioned leader
- Requires clock synchronization assumption

**Membership changes**: Adding/removing nodes
- Joint consensus: Two-phase membership change
- Single-node changes: Simpler but one at a time

**Log compaction**: Logs can't grow forever
- Snapshotting: Periodically save state, truncate log
- Incremental compaction: Remove committed entries

### Use Cases for Consensus

1. **Leader election**: Coordination service picks leader
2. **Distributed lock**: Consensus on who holds lock
3. **Atomic broadcast**: Total order of messages
4. **State machine replication**: Consensus on operation sequence
5. **Metadata storage**: Config, membership, schema

### Consensus Services

| Service | Algorithm | Use Case |
|---------|-----------|----------|
| ZooKeeper | ZAB (Paxos-like) | Coordination, config |
| etcd | Raft | Kubernetes, config |
| Consul | Raft | Service discovery |

## References

- DDIA: Chapter 9 (Consistency and Consensus)
- "In Search of an Understandable Consensus Algorithm" (Raft)
- "Paxos Made Simple" - Lamport
- Raft visualization: raft.github.io

## Exercises

1. **[consensus_trace.md](./exercises/consensus_trace.md)**: Trace Raft scenarios

## Key Insights

1. **FLP is theoretical**: Real systems use timeouts
2. **Majority is key**: Quorums overlap, ensuring consistency
3. **Leader simplifies**: Single leader makes ordering easy
4. **Terms prevent conflicts**: Higher term always wins
5. **Safety vs Liveness**: Raft prioritizes safety (never wrong, may be slow)
