# Consensus

## What Is It?

Consensus is the problem of getting multiple nodes in a distributed system to agree on a single value — and to do so even when some nodes crash, messages are delayed or lost, and the network can partition at any moment. It sounds trivially simple ("just have everyone agree!") but it is one of the hardest fundamental problems in computer science. The FLP impossibility result (1985) formally proved that deterministic consensus is impossible in an asynchronous system with even one faulty process. Yet every production distributed system you rely on — Kubernetes, Kafka, CockroachDB, Google Spanner — depends on consensus working correctly every second of every day.

Understanding consensus at a staff level means more than memorizing Paxos or Raft. It means knowing *why* etcd chose Raft over Paxos, *why* Kafka is removing its ZooKeeper dependency, *how* Google Spanner gets away with 2PC on top of Paxos, and *what happens* to your Kubernetes cluster when the etcd leader fails. Consensus is the invisible foundation beneath every coordination service, every distributed lock, every leader election, and every metadata store in modern infrastructure. When consensus breaks, everything built on top of it breaks — and as a staff engineer, you are the person who needs to understand why and how to fix it.

## How It Works

### The Consensus Problem

Three properties define correct consensus:

```
┌────────────────────────────────────────────────────────────────────┐
│                     Consensus Properties                            │
├──────────────┬─────────────────────────────────────────────────────┤
│  Agreement   │  All correct (non-faulty) nodes decide the SAME    │
│              │  value. If node A decides v, node B must also       │
│              │  decide v.                                          │
├──────────────┼─────────────────────────────────────────────────────┤
│  Validity    │  The decided value was proposed by SOME node.       │
│              │  The algorithm cannot invent a value out of thin    │
│              │  air. This prevents trivial solutions like "always  │
│              │  decide 0."                                         │
├──────────────┼─────────────────────────────────────────────────────┤
│  Termination │  All correct nodes EVENTUALLY decide. The           │
│              │  algorithm cannot run forever. This is the liveness │
│              │  property — the hardest one to guarantee.           │
└──────────────┴─────────────────────────────────────────────────────┘
```

In practice, consensus is used not just to agree on a single value but to agree on a *sequence* of values — a replicated log. Each entry in the log is a separate consensus instance. This is how etcd, ZooKeeper, and CockroachDB maintain a consistent, ordered history of all state changes.

### Why Consensus Is Hard

```
Three fundamental obstacles:

1. NETWORK PARTITIONS
   Node A ──────╳──────── Node B
                │
   A and B cannot communicate. Neither knows if the other
   is alive or dead. If both try to make progress independently,
   they may decide different values → AGREEMENT VIOLATED.

2. NODE FAILURES
   Node A: "I vote for v=42"
   Node B: "I vote for v=42"
   Node C: ⚡ CRASH ⚡  (was about to vote)

   Did C already write v=42 to durable storage before crashing?
   When C recovers, will it agree? The algorithm must handle
   this without blocking forever.

3. ASYNCHRONY
   Node A sends message at T=0.
   Node B receives message at T=??? (could be 1ms or 10 seconds).

   There is NO upper bound on message delay. You cannot
   distinguish "the network is slow" from "the node is dead."
   Any timeout-based decision could be WRONG.
```

The combination of these three factors is what makes consensus fundamentally hard. You cannot simply "wait for all responses" (a crashed node will never respond), you cannot "use a timeout" (an asynchronous network has no reliable timeout), and you cannot "let nodes decide independently" (they might disagree).

### The FLP Impossibility Result

In 1985, Fischer, Lynch, and Paterson proved the most important theoretical result in distributed systems:

> **FLP Impossibility**: No deterministic consensus protocol can guarantee agreement, validity, AND termination in an asynchronous system with even one process that might crash.

This is not a conjecture — it is a mathematical proof. The key insight: in a purely asynchronous system, there always exists an adversarial execution schedule where the protocol cannot distinguish a crashed node from a very slow one. The protocol must either wait forever (violating termination) or make a decision without hearing from all nodes (risking a scenario where the "slow" node already committed a different value, violating agreement).

**Practical implications:**

Real systems circumvent FLP by weakening one of its assumptions:
1. **Partial synchrony** (most common): Assume that message delays are bounded *most of the time*. Use timeouts for failure detection. Accept that during periods of true asynchrony (network partitions), the system may temporarily lose liveness (cannot elect a new leader) but never loses safety (never decides two different values). This is what Raft, Paxos, and ZAB do.
2. **Randomization**: Use random coin flips to break ties. Ben-Or's protocol uses randomized consensus to guarantee termination with probability 1 (though expected time may be exponential).
3. **Failure detectors**: Abstract the failure detection problem. Chandra and Toueg showed that an "eventually perfect" failure detector (one that eventually stops making mistakes) is sufficient for consensus.

The practical takeaway: Raft and Paxos prioritize **safety over liveness**. They will never produce an incorrect result (two different leaders, inconsistent logs), but during a network partition they may become unavailable — unable to make progress until the partition heals and a quorum is reachable. This is a deliberate, correct design choice.

### Two-Phase Commit (2PC)

2PC is the textbook protocol for distributed transactions, but it is NOT a true consensus protocol — it is a *coordination* protocol with a critical flaw.

```
Two-Phase Commit Protocol:

Phase 1: PREPARE
                    Coordinator
                   ┌──────────┐
                   │ PREPARE? │
                   └──┬───┬───┘
                      │   │
           ┌──────────┘   └──────────┐
           v                         v
    ┌──────────────┐          ┌──────────────┐
    │ Participant A│          │ Participant B│
    │              │          │              │
    │   Writes to  │          │   Writes to  │
    │   local WAL  │          │   local WAL  │
    │   "PREPARED" │          │   "PREPARED" │
    │              │          │              │
    │  → "YES"     │          │  → "YES"     │
    └──────┬───────┘          └──────┬───────┘
           │                         │
           └──────────┐   ┌──────────┘
                      v   v
Phase 2: COMMIT/ABORT
                   ┌──────────┐
                   │  COMMIT  │  (if ALL said YES)
                   │  or      │
                   │  ABORT   │  (if ANY said NO)
                   └──────────┘

Decision rule:
  ALL YES → COMMIT
  ANY NO  → ABORT
```

**The coordinator failure problem — why 2PC is blocking:**

```
Timeline of disaster:

  T=0: Coordinator sends PREPARE to A and B
  T=1: A replies YES (A has written PREPARED to WAL, holds locks)
  T=2: B replies YES (B has written PREPARED to WAL, holds locks)
  T=3: Coordinator decides COMMIT, writes to its own WAL
  T=4: ⚡ COORDINATOR CRASHES ⚡ before sending COMMIT to A or B

  Now:
    A: "I voted YES. I'm holding locks. I CANNOT abort on my own
        (the coordinator might have committed). I CANNOT commit on
        my own (participant B might have voted NO for all I know).
        I'm STUCK until the coordinator recovers."

    B: Same situation. Stuck. Holding locks. Blocking other
       transactions. Potentially for hours.

  This is the BLOCKING problem of 2PC:
  - Participants CANNOT make progress without the coordinator
  - No participant has enough information to decide alone
  - Locks are held for the entire duration of the failure
  - In a database, this means other transactions that need
    those rows are also blocked → cascading stalls
```

2PC is used *within* databases (PostgreSQL uses it for prepared transactions, Spanner uses it for cross-shard commits) but is generally avoided across independent services in microservice architectures because the blocking problem, combined with latency and availability concerns, makes it operationally dangerous.

### Three-Phase Commit (3PC)

3PC attempts to fix 2PC's blocking problem by adding a PRE-COMMIT phase:

```
Three-Phase Commit:

  Phase 1: PREPARE    → Same as 2PC
  Phase 2: PRE-COMMIT → Coordinator tells participants "everyone voted YES"
                         Participants acknowledge and enter PRE-COMMIT state
  Phase 3: COMMIT     → Coordinator tells participants to commit

  The idea: If the coordinator crashes after Phase 2, participants
  in the PRE-COMMIT state know that ALL participants voted YES.
  They can elect a new coordinator and finish the protocol.

  If the coordinator crashes after Phase 1 (before PRE-COMMIT),
  participants can safely ABORT (no one entered PRE-COMMIT yet).
```

**Why 3PC is not used in practice:**
- 3PC is NOT partition-tolerant. If a network partition separates some PRE-COMMIT nodes from some non-PRE-COMMIT nodes, the two groups can make different decisions (one group commits, the other aborts). This violates agreement.
- The extra round trip (PRE-COMMIT phase) adds latency.
- Real systems use Paxos or Raft instead — they handle partitions correctly.

### Paxos

Paxos, invented by Leslie Lamport in 1989 (published in 1998 as "The Part-Time Parliament" and later simplified in "Paxos Made Simple"), is the foundational consensus algorithm. It is famously difficult to understand, implement, and extend — but it is the intellectual ancestor of every practical consensus protocol.

**Roles:**

```
┌────────────────────────────────────────────────────────────────────┐
│ Proposer:   Proposes a value. Any node can be a proposer.          │
│             In practice, a designated leader proposes most values.  │
│                                                                    │
│ Acceptor:   Votes on proposals. A value is "decided" when a       │
│             MAJORITY of acceptors accept the same proposal.        │
│             Acceptors are the "voters" — they provide durability.  │
│                                                                    │
│ Learner:    Learns the decided value. Learners are the consumers  │
│             of the consensus output. In practice, often the same   │
│             nodes play all three roles.                            │
└────────────────────────────────────────────────────────────────────┘
```

**The Two Phases of Basic Paxos:**

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
sequenceDiagram
    participant P as Proposer
    participant A1 as Acceptor 1
    participant A2 as Acceptor 2
    participant A3 as Acceptor 3

    Note over P: Phase 1: PREPARE
    P->>A1: Prepare(n=5)
    P->>A2: Prepare(n=5)
    P->>A3: Prepare(n=5)

    A1-->>P: Promise(n=5, no prior accepted)
    A2-->>P: Promise(n=5, accepted n=3 v="X")
    A3-->>P: Promise(n=5, no prior accepted)

    Note over P: Majority promised!<br/>Must use highest accepted value: "X"

    Note over P: Phase 2: ACCEPT
    P->>A1: Accept(n=5, v="X")
    P->>A2: Accept(n=5, v="X")
    P->>A3: Accept(n=5, v="X")

    A1-->>P: Accepted(n=5)
    A2-->>P: Accepted(n=5)
    A3-->>P: Accepted(n=5)

    Note over P: Majority accepted!<br/>Value "X" is decided.
```

```
Paxos Detailed Protocol:

Phase 1: PREPARE
  Proposer picks a globally unique ballot number n (higher than any it
  has seen).
  Proposer sends Prepare(n) to all acceptors.

  Acceptor receiving Prepare(n):
    if n > highest_prepare_seen:
      highest_prepare_seen = n
      Reply: Promise(n, accepted_ballot, accepted_value)
             (the highest-numbered proposal previously accepted,
              or null if none)
    else:
      Reject (or ignore)

Phase 2: ACCEPT
  Proposer waits for a majority of Promise replies.
  if ANY promise contains an accepted value:
    Proposer MUST use the value from the highest-numbered accepted
    proposal. (This is the key safety mechanism — it preserves any
    value that might already be decided.)
  else:
    Proposer can use its own proposed value.

  Proposer sends Accept(n, v) to all acceptors.

  Acceptor receiving Accept(n, v):
    if n >= highest_prepare_seen:
      Accept the proposal: accepted_ballot = n, accepted_value = v
      Reply: Accepted(n, v)
    else:
      Reject (a higher prepare superseded this proposal)

Decision:
  When a majority of acceptors have accepted the same (n, v):
  value v is decided. Learners are notified.
```

**Why ballot numbers matter:**

Ballot numbers (also called proposal numbers) serve the same purpose as Raft's term numbers — they impose a total order on proposals and prevent stale proposals from overriding newer ones. A higher ballot number always takes precedence. If two proposers compete (a "dueling proposers" scenario), the one with the higher ballot number wins. In practice, dueling proposers can cause livelock (each keeps preempting the other with higher ballots), which is why Multi-Paxos uses a stable leader.

**Multi-Paxos — the practical version:**

Basic Paxos decides a single value. Real systems need to decide a sequence of values (a replicated log). Multi-Paxos runs a separate Paxos instance for each log entry, but with an optimization: once a leader is established (via Phase 1), it can skip Phase 1 for subsequent entries and jump straight to Phase 2. This reduces the protocol from two round trips to one for the common case.

```
Multi-Paxos Replicated Log:

  Log Index:  1       2       3       4       5
  Entry:    [SET a=1] [SET b=2] [DEL c] [SET a=3] [SET d=4]
              │         │         │        │         │
              └─────────┴─────────┴────────┴─────────┘
              Each entry decided by a separate Paxos instance.
              With a stable leader, Phase 1 is amortized.
              Leader sends Accept(n, v) directly for each entry.
```

### Raft

Raft was designed by Diego Ongaro and John Ousterhout in 2014 with a single overriding goal: **understandability**. Paxos is notoriously difficult to understand, implement correctly, and extend for practical use. Raft achieves the same safety guarantees as Multi-Paxos but decomposes the problem into three independent sub-problems, each of which can be understood and implemented separately.

**The Three Sub-Problems:**

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Raft: Three Sub-Problems"
        LE["1. Leader Election<br/>How to choose a leader<br/>when the current one fails"]
        LR["2. Log Replication<br/>How the leader replicates<br/>log entries to followers"]
        SF["3. Safety<br/>Guarantees that ensure<br/>correctness despite failures"]
    end
    LE --> LR
    LR --> SF
```

**Raft Node States:**

```
State Machine for Each Raft Node:

                    times out,
                    starts election
  ┌──────────┐  ──────────────────>  ┌──────────────┐
  │ FOLLOWER │                       │  CANDIDATE   │
  │          │  <──────────────────  │              │
  └──────────┘    discovers leader   └──────────────┘
       ^          or higher term            │
       │                                    │ receives majority
       │                                    │ of votes
       │         times out,                 │
       │         new election               v
       │         ┌──────────────────────────┐
       └─────────│        LEADER            │
   discovers     │                          │
   higher term   └──────────────────────────┘

  Key rules:
  - Starts as FOLLOWER
  - FOLLOWER → CANDIDATE: election timeout expires with no heartbeat
  - CANDIDATE → LEADER: receives majority of votes in current term
  - CANDIDATE → FOLLOWER: discovers current leader or higher term
  - LEADER → FOLLOWER: discovers higher term (another leader was elected)
  - ANY state → FOLLOWER: receives RPC with higher term number
```

**Term Numbers — Raft's Logical Clock:**

```
Terms in Raft:

  Term 1          Term 2              Term 3
  ┌────────────┐  ┌────────────────┐  ┌──────────...
  │ Election   │  │ Election       │  │ Election
  │ Leader: A  │  │ (no winner,    │  │ Leader: C
  │ Normal ops │  │  split vote)   │  │ Normal ops
  └────────────┘  └────────────────┘  └──────────...
       time ──────────────────────────────────>

  - Each term begins with an election
  - At most ONE leader per term (Election Safety)
  - Terms act as logical clocks — higher term always wins
  - If a node receives a message with a higher term,
    it immediately steps down to FOLLOWER
  - If a node receives a message with a LOWER term,
    it rejects the message
```

### Raft Leader Election — Detailed Example

```
5-node cluster: A, B, C, D, E
Current state: A is leader in term 1, all logs synchronized.

═══════════════════════════════════════════════════════════════
Step 1: Leader A crashes
═══════════════════════════════════════════════════════════════

  A: ⚡ CRASH ⚡ (was leader, term 1)
  B: follower, term 1, election timer running...
  C: follower, term 1, election timer running...
  D: follower, term 1, election timer running...
  E: follower, term 1, election timer running...

  Each follower has a RANDOMIZED election timeout (e.g., 150-300ms).
  This randomization prevents simultaneous elections (split votes).

═══════════════════════════════════════════════════════════════
Step 2: B's election timeout fires first (B picked 150ms)
═══════════════════════════════════════════════════════════════

  B: "I haven't heard from a leader. Starting election."
  B: Transitions FOLLOWER → CANDIDATE
  B: Increments term: term = 2
  B: Votes for itself (1 vote)
  B: Sends RequestVote(term=2, candidateId=B,
                        lastLogIndex=5, lastLogTerm=1) to C, D, E

  RequestVote RPC:
  ┌──────────────────────────────────────────────┐
  │ term:          2       (B's current term)     │
  │ candidateId:   B                              │
  │ lastLogIndex:  5       (index of B's last     │
  │                         log entry)            │
  │ lastLogTerm:   1       (term of B's last      │
  │                         log entry)            │
  └──────────────────────────────────────────────┘

═══════════════════════════════════════════════════════════════
Step 3: Followers receive RequestVote
═══════════════════════════════════════════════════════════════

  Each follower checks:
    1. Is the candidate's term >= my current term?  YES (2 >= 1)
    2. Have I already voted for someone in term 2?  NO
    3. Is the candidate's log at least as up-to-date as mine?
       (Compare lastLogTerm first, then lastLogIndex)
       B's log: index=5, term=1 — same as mine → YES

  C: Grants vote to B. Updates term to 2.
  D: Grants vote to B. Updates term to 2.
  E: Grants vote to B. Updates term to 2.

═══════════════════════════════════════════════════════════════
Step 4: B wins the election
═══════════════════════════════════════════════════════════════

  B receives votes: B (self) + C + D + E = 4 out of 5
  Majority = 3 needed → B WINS
  B transitions CANDIDATE → LEADER in term 2

  B immediately sends heartbeat (empty AppendEntries) to all
  followers to assert leadership and prevent new elections.

  B: AppendEntries(term=2, leaderId=B, entries=[], ...) → C, D, E

═══════════════════════════════════════════════════════════════
Step 5: A recovers
═══════════════════════════════════════════════════════════════

  A comes back online. Still thinks it's leader in term 1.
  A receives a heartbeat from B with term=2.
  A: "Term 2 > my term 1. I step down to FOLLOWER."
  A updates its term to 2 and recognizes B as leader.

  Result: Cluster has a single leader (B) in term 2.
  No data was lost — B had all committed entries.
```

**Split vote scenario (why randomized timeouts matter):**

```
What happens without randomized timeouts:

  A crashes. B and C BOTH timeout at exactly 200ms.
  B: RequestVote(term=2) to C, D, E
  C: RequestVote(term=2) to B, D, E

  D votes for B (received B's request first).
  E votes for C (received C's request first).
  B has 2 votes (B, D). C has 2 votes (C, E). Neither has majority!

  Both timeout again → increment to term 3 → same thing happens.
  LIVELOCK. (Termination violated — FLP in action.)

  Solution: Randomized election timeout (150-300ms).
  B picks 152ms, C picks 287ms. B starts first, gets majority
  before C even starts. Problem solved with overwhelming probability.
```

### Raft Log Replication — Detailed Example

```
═══════════════════════════════════════════════════════════════
Raft Log Replication: Step by Step
═══════════════════════════════════════════════════════════════

3-node cluster: A (leader), B, C. Term = 3.

Step 1: Client sends command "SET x = 42" to leader A.

  A's log (BEFORE):
  ┌────────┬────────┬────────┐
  │ idx: 1 │ idx: 2 │ idx: 3 │
  │ term: 1│ term: 1│ term: 2│
  │ SET a=1│ SET b=2│ DEL c  │
  └────────┴────────┴────────┘
  commitIndex = 3 (all entries committed)

Step 2: A appends "SET x=42" to its local log (NOT committed yet).

  A's log (AFTER append):
  ┌────────┬────────┬────────┬────────┐
  │ idx: 1 │ idx: 2 │ idx: 3 │ idx: 4 │
  │ term: 1│ term: 1│ term: 2│ term: 3│
  │ SET a=1│ SET b=2│ DEL c  │ SET x=42│ ← NEW, uncommitted
  └────────┴────────┴────────┴────────┘
  commitIndex = 3 (entry 4 NOT yet committed)

Step 3: A sends AppendEntries to B and C.

  AppendEntries RPC to B and C:
  ┌──────────────────────────────────────────────┐
  │ term:          3                              │
  │ leaderId:      A                              │
  │ prevLogIndex:  3       (index of entry        │
  │                         BEFORE the new ones)  │
  │ prevLogTerm:   2       (term of entry at      │
  │                         prevLogIndex)         │
  │ entries:       [(idx:4, term:3, "SET x=42")]  │
  │ leaderCommit:  3       (leader's commitIndex) │
  └──────────────────────────────────────────────┘

Step 4: Followers check consistency and append.

  B checks: "Do I have an entry at index 3 with term 2?"
  B's log at index 3: term=2, "DEL c" → YES, matches!
  B appends entry 4 to its log.
  B replies: SUCCESS

  C checks: Same check → YES, matches.
  C appends entry 4 to its log.
  C replies: SUCCESS

Step 5: A receives majority acknowledgment.

  A + B = 2 out of 3 → MAJORITY.
  (Even without waiting for C, A can commit.)

  A advances commitIndex to 4.
  A applies "SET x=42" to its state machine.
  A responds to the client: SUCCESS.

  A's next AppendEntries (or heartbeat) includes leaderCommit=4,
  telling followers they can also advance their commitIndex.

═══════════════════════════════════════════════════════════════
Log Conflict Resolution
═══════════════════════════════════════════════════════════════

What if a follower's log diverges from the leader?

  Leader A (term 4):
  ┌────────┬────────┬────────┬────────┬────────┐
  │ idx: 1 │ idx: 2 │ idx: 3 │ idx: 4 │ idx: 5 │
  │ term: 1│ term: 1│ term: 2│ term: 3│ term: 4│
  └────────┴────────┴────────┴────────┴────────┘

  Follower B (was partitioned, has stale entries):
  ┌────────┬────────┬────────┬────────┐
  │ idx: 1 │ idx: 2 │ idx: 3 │ idx: 4 │
  │ term: 1│ term: 1│ term: 2│ term: 3│  ← MATCHES leader
  └────────┴────────┴────────┴────────┘
  B is just behind — A sends entry 5, B appends. Simple.

  Follower C (was briefly a leader in term 3, has conflicting entry):
  ┌────────┬────────┬────────┬────────────┐
  │ idx: 1 │ idx: 2 │ idx: 3 │ idx: 4     │
  │ term: 1│ term: 1│ term: 2│ term: 3    │
  │ SET a=1│ SET b=2│ DEL c  │ SET y=99   │  ← CONFLICT at idx 4!
  └────────┴────────┴────────┴────────────┘

  A sends AppendEntries with prevLogIndex=4, prevLogTerm=3.
  C checks: "My entry at index 4 has term 3, but the VALUE differs."
  Actually, Raft only checks index+term, not the value. If the term
  matches, the entries are the same (Log Matching Property).

  If terms DON'T match:
  C rejects. A decrements prevLogIndex to 3, retries.
  C: "Index 3, term 2? YES that matches."
  A sends entries [4, 5]. C DELETES its conflicting entry at
  index 4 and replaces with the leader's entries.

  This is the ONLY way conflicting entries are resolved in Raft:
  the leader's log always wins. Leaders NEVER delete or overwrite
  their own entries (Leader Append-Only property).
```

### Raft Safety Guarantees

```
Five safety guarantees that make Raft correct:

1. ELECTION SAFETY
   At most one leader can be elected in a given term.
   Why: Each node votes for at most one candidate per term.
         A candidate needs a majority to win.
         Two candidates in the same term cannot both get majorities
         (majorities always overlap).

2. LEADER APPEND-ONLY
   A leader never overwrites or deletes entries in its log.
   It only appends new entries.
   Why: Log conflicts are resolved by followers adopting the
        leader's log, never the other way around.

3. LOG MATCHING
   If two logs contain an entry with the same index and term,
   then the logs are identical in all entries up to and including
   that index.
   Why: AppendEntries checks prevLogIndex + prevLogTerm before
        appending. A mismatch triggers backtracking.

4. LEADER COMPLETENESS
   If a log entry is committed in a given term, that entry will
   be present in the logs of the leaders for all higher-numbered
   terms.
   Why: A candidate cannot win an election unless its log is at
        least as up-to-date as a majority of nodes. Any committed
        entry is stored on a majority. The winning candidate's
        majority and the committed entry's majority MUST overlap
        (quorum intersection).

5. STATE MACHINE SAFETY
   If a server has applied a log entry at a given index to its
   state machine, no other server will ever apply a different
   log entry for the same index.
   Why: Follows from Log Matching + Leader Completeness.
        The same index always contains the same entry, and that
        entry was committed.
```

### RequestVote and AppendEntries RPCs

```
RequestVote RPC (sent by candidates during elections):

  Arguments:
    term          - candidate's current term
    candidateId   - ID of the candidate
    lastLogIndex  - index of candidate's last log entry
    lastLogTerm   - term of candidate's last log entry

  Receiver (voter) logic:
    if term < currentTerm:
      return false (reject stale candidate)
    if already voted for someone else in this term:
      return false
    if candidate's log is NOT at least as up-to-date as mine:
      return false
      (Compare: higher lastLogTerm wins. If equal, higher
       lastLogIndex wins.)
    else:
      grant vote, reset election timer

──────────────────────────────────────────────────────────

AppendEntries RPC (sent by leader for log replication + heartbeats):

  Arguments:
    term          - leader's current term
    leaderId      - so followers can redirect clients
    prevLogIndex  - index of entry immediately before new ones
    prevLogTerm   - term of entry at prevLogIndex
    entries[]     - log entries to store (empty for heartbeat)
    leaderCommit  - leader's commitIndex

  Receiver (follower) logic:
    if term < currentTerm:
      return false (reject stale leader)
    Reset election timer (leader is alive)
    if log doesn't contain entry at prevLogIndex with prevLogTerm:
      return false (log inconsistency — leader will retry earlier)
    if existing entry conflicts with a new one (same index, diff term):
      delete existing entry and all that follow it
    Append any new entries not already in the log
    if leaderCommit > commitIndex:
      commitIndex = min(leaderCommit, index of last new entry)
```

### ZAB (ZooKeeper Atomic Broadcast)

ZAB is the consensus protocol used by Apache ZooKeeper. It provides **atomic broadcast** — the guarantee that all non-faulty nodes deliver the same messages in the same total order.

```
ZAB vs Raft — Key Differences:

┌────────────────────┬───────────────────┬───────────────────┐
│ Property           │ Raft              │ ZAB               │
├────────────────────┼───────────────────┼───────────────────┤
│ Designed for       │ Replicated log    │ Atomic broadcast   │
│                    │ (state machine    │ (total order of    │
│                    │  replication)     │  messages)         │
├────────────────────┼───────────────────┼───────────────────┤
│ Leader election    │ Any up-to-date    │ Node with longest  │
│                    │ node can win      │ transaction history│
│                    │                   │ preferred          │
├────────────────────┼───────────────────┼───────────────────┤
│ Recovery           │ Leader sends      │ Two phases:        │
│                    │ missing entries   │ 1. Discovery (find │
│                    │ to followers      │    latest state)   │
│                    │                   │ 2. Synchronization │
│                    │                   │    (bring all up   │
│                    │                   │    to date)        │
├────────────────────┼───────────────────┼───────────────────┤
│ Transaction IDs    │ (term, index)     │ (epoch, counter)   │
│                    │ pair uniquely     │ pair — epoch is    │
│                    │ identifies entry  │ like Raft's term   │
├────────────────────┼───────────────────┼───────────────────┤
│ Commit mechanism   │ Implicit via      │ Explicit COMMIT    │
│                    │ leaderCommit in   │ message from leader│
│                    │ AppendEntries     │ after majority ACK │
├────────────────────┼───────────────────┼───────────────────┤
│ Ordering guarantee │ Per-log ordering  │ Causal ordering    │
│                    │                   │ within a session   │
└────────────────────┴───────────────────┴───────────────────┘

ZAB provides two guarantees beyond basic consensus:
1. Total order: All nodes deliver writes in the same order.
2. Causal order: If client C sends write A, then write B,
   all nodes see A before B (session ordering).

These are specifically what ZooKeeper needs for its coordination
primitives (locks, barriers, watches).
```

### Practical Considerations

**Leader Lease:**

```
Problem: A partitioned leader thinks it's still the leader.

  Network partition:
    [A (old leader)] ═══╳═══ [B, C, D, E]
                                 │
                          B elected as new leader
                          in higher term

  If a client reads from A, it gets STALE data
  (A's state machine hasn't applied the latest entries).

  Solution: Leader lease (used by etcd, CockroachDB, Spanner)
    - Leader periodically renews a time-bounded "lease" from followers
    - Lease = "I am the leader for the next T seconds"
    - If the leader loses contact with a quorum, its lease expires
    - Leader stops serving reads after lease expires
    - Requires bounded clock skew assumption
      (clocks don't drift by more than T_max)

  Trade-off: Leader lease makes reads fast (no quorum needed)
  but relies on clock synchronization. If clocks are wrong,
  you can serve stale reads. Spanner uses TrueTime (GPS + atomic
  clocks) to bound this uncertainty.
```

**Membership Changes:**

```
Problem: Adding or removing nodes from a Raft cluster.

  Naive approach: Switch all nodes to new configuration at once.
  Danger: During transition, OLD majority and NEW majority
  may not overlap → two leaders elected simultaneously.

  Example:
    Old config: {A, B, C}       — majority = 2
    New config: {A, B, C, D, E} — majority = 3

    If A, B switch to new config but C hasn't yet:
    Old group: {C} + any 1 old = {C, A_old} → can elect leader
    New group: {A, B, D} → can also elect leader → SPLIT BRAIN

  Raft's solution (single-server changes):
    Add or remove ONE node at a time. Any single-node change
    guarantees that old and new majorities overlap.
    Simpler and used by etcd in practice.

  Raft's original solution (joint consensus):
    Two-phase configuration change. First, enter a "joint"
    configuration where decisions require majorities from BOTH
    old and new configurations. Then switch to new configuration.
    More complex but supports multi-node changes.
```

**Log Compaction and Snapshotting:**

```
Problem: The Raft log grows forever.

  After months of operation:
  ┌──────┬──────┬──────┬──────┬─────────────┬──────┐
  │ idx:1│ idx:2│ idx:3│ ... │ idx:1000000  │ ...  │
  └──────┴──────┴──────┴──────┴─────────────┴──────┘
  We can't keep everything. Disk fills up. Recovery takes forever.

  Solution: Snapshotting
    1. Periodically, take a snapshot of the state machine
       (the result of applying all log entries up to index N)
    2. Discard all log entries up to and including index N
    3. Store the snapshot on disk

  ┌──────────────────────┐  ┌──────┬──────┬──────┐
  │ SNAPSHOT             │  │idx:N+1│idx:N+2│ ...  │
  │ (all state up to N)  │  │      │      │      │
  │ lastIncludedIndex: N │  └──────┴──────┴──────┘
  │ lastIncludedTerm: T  │
  └──────────────────────┘

  When a new node joins (or a slow follower falls too far behind):
    Leader sends the snapshot via InstallSnapshot RPC.
    Follower loads the snapshot, then catches up from index N+1.

  etcd default: snapshot every 10,000 applied entries
  (configurable via --snapshot-count).
```

## Production Reality

### etcd/Raft in Kubernetes

etcd is the brain of Kubernetes. Every piece of cluster state — pods, services, deployments, configmaps, secrets, RBAC policies — is stored in etcd. The Kubernetes API server (kube-apiserver) is essentially a REST frontend to etcd. When you run `kubectl apply -f deployment.yaml`, the API server writes the desired state to etcd. When a controller sees the desired state, it reads from etcd and works to make actual state match desired state.

etcd uses Raft for consensus, and this means **all writes go through the Raft leader**. In a 3-node etcd cluster, one node is the leader and two are followers. Every write requires a majority (2 out of 3) to acknowledge before it is committed.

**Performance numbers (production etcd):**

```
etcd Production Guidelines:

  Cluster size: 3 or 5 nodes.
    NEVER even numbers (2 or 4): no benefit over odd, same fault
    tolerance, but adds a node that must participate in quorum.
    3 nodes → tolerates 1 failure
    5 nodes → tolerates 2 failures
    7 nodes → rarely used (slower writes, minimal benefit)

  Hardware requirements:
    RTT between peers: < 10ms (etcd recommendation)
    Disk: SSD strongly recommended (WAL fsync is on critical path)
    Memory: 8GB minimum for production
    CPU: 2-4 cores sufficient (etcd is not CPU-bound)

  Performance:
    Writes: ~10,000-20,000 writes/sec (3-node, SSD)
    Reads (linearizable): requires quorum read or leader lease
    Reads (serializable): any node, no quorum needed, may be stale
    Raft heartbeat: every 100ms (default)
    Election timeout: 1000ms (default, 10x heartbeat)
```

**What happens when etcd is slow — everything stalls:**

Kubernetes operations all pass through etcd. If etcd write latency spikes:
- `kubectl` commands hang or timeout
- Pod scheduling stalls (scheduler cannot write pod bindings)
- Service discovery breaks (endpoints not updated)
- Deployments freeze (controller cannot update replica sets)
- RBAC checks may fail (cannot verify permissions)

Common causes of etcd slowness in production:
1. **Disk I/O saturation**: etcd fsyncs every Raft log entry to disk. If the disk is slow (network-attached storage instead of local SSD), every write slows down. This is the single most common etcd performance problem.
2. **Network latency between peers**: If RTT between etcd peers exceeds 10ms (common in multi-AZ deployments), Raft round trips slow proportionally. Every write requires a network round trip to get majority acknowledgment.
3. **Large value sizes**: etcd stores Kubernetes objects as values. A ConfigMap with 1MB of data requires writing 1MB to the Raft log, replicating it, and fsyncing. etcd has a default 1.5MB request size limit for this reason.
4. **Too many watchers**: Kubernetes controllers use etcd watches to react to state changes. Thousands of watches consume memory and CPU on etcd nodes.

**etcd tuning knobs:**
- `--snapshot-count`: Number of committed entries between snapshots (default: 10,000). Lower = more frequent snapshots = faster recovery but more I/O.
- `--heartbeat-interval`: Raft heartbeat interval in ms (default: 100). Should be well under the election timeout.
- `--election-timeout`: Election timeout in ms (default: 1000). Must be at least 5-10x the RTT between nodes.
- `--quota-backend-bytes`: Maximum database size (default: 2GB, max: 8GB). If etcd exceeds this, it goes into alarm mode and rejects all writes until compacted.

### ZooKeeper/ZAB in Kafka

Apache Kafka historically depended on ZooKeeper for critical coordination tasks:

```
What ZooKeeper stored for Kafka:

  /brokers/ids/[0...N]     → Which brokers are alive
  /brokers/topics/[name]   → Topic configuration (partitions, replicas)
  /controller              → Which broker is the active controller
  /consumers/[group]       → Consumer group offsets (before Kafka 0.9)
  /admin/reassign_partitions → Partition reassignment state

  ZooKeeper's guarantees used by Kafka:
  1. Ephemeral nodes: Broker registers an ephemeral node.
     When broker crashes, ZK session expires, node disappears
     → Kafka detects broker failure.
  2. Watches: Kafka controller watches /brokers/ids.
     When a broker joins/leaves, the watch fires →
     controller triggers partition reassignment.
  3. Atomic broadcast: ZAB ensures all ZK nodes see broker
     registrations in the same order → consistent view of
     cluster membership.
```

**Operational pain of ZooKeeper + Kafka:**
- **Two systems to operate**: Running ZooKeeper alongside Kafka means two clusters to monitor, upgrade, and debug. Different failure modes, different configuration, different scaling characteristics.
- **ZooKeeper session timeouts**: If a Kafka broker's ZooKeeper session times out (due to GC pauses, network blips, or ZK overload), ZooKeeper considers the broker dead. This triggers unnecessary partition reassignments — "broker thrashing" where partitions keep moving between brokers, causing consumer group rebalances and temporary unavailability.
- **Scaling limits**: ZooKeeper becomes a bottleneck with very large Kafka clusters (hundreds of brokers, thousands of partitions). ZK's throughput for writes is limited by its single-leader architecture.
- **Split-brain risk**: If the network between Kafka brokers and ZooKeeper partitions, Kafka brokers may lose their ZK session but continue operating temporarily. This creates a window where metadata is inconsistent.

**KRaft — Kafka removing ZooKeeper:**

Starting with Kafka 3.3 (production-ready) and completed in Kafka 4.0, Kafka replaced ZooKeeper with KRaft (Kafka Raft metadata mode). Instead of an external ZooKeeper ensemble, Kafka runs its own internal Raft-based metadata quorum:

```
KRaft Architecture:

  Before (ZooKeeper mode):
  ┌─────────────────────────┐   ┌─────────────────────┐
  │ Kafka Broker Cluster     │   │ ZooKeeper Ensemble  │
  │ ┌────┐ ┌────┐ ┌────┐   │   │ ┌──┐ ┌──┐ ┌──┐    │
  │ │ B1 │ │ B2 │ │ B3 │   │──>│ │Z1│ │Z2│ │Z3│    │
  │ └────┘ └────┘ └────┘   │   │ └──┘ └──┘ └──┘    │
  └─────────────────────────┘   └─────────────────────┘
  Two clusters. Two failure domains. Two on-call rotations.

  After (KRaft mode):
  ┌─────────────────────────────────────────────────┐
  │ Kafka Cluster (unified)                          │
  │                                                  │
  │ ┌──────────┐ ┌──────────┐ ┌──────────┐         │
  │ │ B1       │ │ B2       │ │ B3       │         │
  │ │ (voter)  │ │ (voter)  │ │ (voter)  │         │
  │ │ [Raft    │ │ [Raft    │ │ [Raft    │         │
  │ │ metadata]│ │ metadata]│ │ metadata]│         │
  │ └──────────┘ └──────────┘ └──────────┘         │
  │ ┌──────────┐ ┌──────────┐                      │
  │ │ B4       │ │ B5       │  (non-voter brokers) │
  │ └──────────┘ └──────────┘                      │
  └─────────────────────────────────────────────────┘
  Single cluster. Metadata stored as a Raft log inside Kafka.

KRaft advantages:
  - One system to operate (no ZooKeeper)
  - Faster controller failover (no ZK session timeout delay)
  - Scales to millions of partitions (metadata is a Raft log,
    not a ZK tree with watches)
  - Simpler deployment, fewer moving parts
```

### Paxos in Google Spanner

Google Spanner uses Paxos at the core of its globally distributed database. Each tablet (a contiguous range of rows, similar to CockroachDB's "range") is managed by a Paxos group with replicas across multiple datacenters.

```
Spanner Architecture:

  Tablet 1 (rows A-M):
    Paxos Group: [DC-US-East (leader)] [DC-EU-West] [DC-Asia]
                  10-second leader lease

  Tablet 2 (rows N-Z):
    Paxos Group: [DC-EU-West (leader)] [DC-US-East] [DC-Asia]
                  10-second leader lease

  Within a tablet:
    All reads/writes go through the Paxos leader.
    Leader holds a 10-second lease (renewed periodically).
    Writes require Paxos consensus (majority of replicas).
    Reads can be served by the leader alone (lease is active)
    or from any replica if the read timestamp is old enough
    (snapshot reads).

  Cross-tablet (cross-shard) transactions:
    Use 2PC on TOP of Paxos groups.
    Coordinator = Paxos leader of one of the involved tablets.
    Participants = Paxos leaders of the other involved tablets.
```

**Why does Spanner get away with 2PC?**

The standard criticism of 2PC is the coordinator failure problem: if the coordinator crashes after Phase 1, participants are stuck holding locks. Spanner sidesteps this because:

1. **The coordinator IS a Paxos group**, not a single node. If the coordinator leader crashes, Paxos elects a new leader within the group, and the new leader has the 2PC state (it was replicated via Paxos). The 2PC coordinator never truly "crashes" — it is a fault-tolerant replicated state machine.
2. **Participants are also Paxos groups**. A participant's "prepared" state is replicated, so even if a participant leader crashes, the new leader knows whether the participant voted YES or NO.
3. **TrueTime** bounds clock uncertainty, allowing Spanner to assign globally consistent timestamps to transactions. This is what makes Spanner's external consistency (linearizability) possible across continents.

In essence, Spanner wraps 2PC inside Paxos, making the coordinator fault-tolerant. This eliminates 2PC's blocking problem at the cost of additional Paxos round trips. Each 2PC phase requires a Paxos commit within each group, so a cross-shard transaction in Spanner involves multiple Paxos rounds. This is why Spanner writes are slow compared to single-shard operations (typically 10-20ms for cross-shard vs 5-10ms for single-shard).

### Consul/Raft for Service Discovery

HashiCorp Consul uses Raft for its key-value store and service catalog. Every service registration, health check update, and KV write goes through Raft consensus. Consul's architecture mirrors etcd's: a cluster of 3 or 5 servers (Raft voters) plus any number of clients (which forward requests to servers).

Consul is commonly used for:
- **Service discovery**: Services register with Consul and query it to find other services. Health checks ensure only healthy instances are returned.
- **Distributed configuration**: Key-value store for runtime configuration, accessible via HTTP API or DNS.
- **Connect (service mesh)**: Consul Connect uses the service catalog to issue mutual TLS certificates and enforce service-to-service authorization.

### CockroachDB Multi-Raft

CockroachDB takes Raft to an extreme: each range (64MB by default, a contiguous chunk of the key space) has its own independent Raft group. A production CockroachDB cluster with terabytes of data has **thousands of Raft groups per node**.

```
CockroachDB Multi-Raft:

  Node 1                     Node 2                     Node 3
  ┌─────────────────────┐   ┌─────────────────────┐   ┌─────────────────────┐
  │ Range 1 (leader)    │   │ Range 1 (follower)  │   │ Range 1 (follower)  │
  │ Range 2 (follower)  │   │ Range 2 (leader)    │   │ Range 2 (follower)  │
  │ Range 3 (follower)  │   │ Range 3 (follower)  │   │ Range 3 (leader)    │
  │ Range 4 (leader)    │   │ Range 4 (follower)  │   │ Range 4 (follower)  │
  │ ...                 │   │ ...                 │   │ ...                 │
  │ Range 5000 (follower)│  │ Range 5000 (leader) │   │ Range 5000 (follower)│
  └─────────────────────┘   └─────────────────────┘   └─────────────────────┘

  Each range is an independent Raft group.
  Leadership is distributed across nodes (load balanced).
  5000 Raft groups per node = 5000 independent Raft state machines.
```

**Engineering challenges of Multi-Raft at scale:**

1. **Heartbeat overhead**: If each Raft group sends heartbeats independently, 5000 groups x every 100ms = 50,000 messages per second just for heartbeats. CockroachDB batches Raft messages: all messages destined for the same node are coalesced into a single network RPC. A single gRPC call carries heartbeats and log entries for hundreds of Raft groups.

2. **Tick management**: Instead of running 5000 independent Raft timers, CockroachDB uses a single "Raft tick" goroutine that advances the logical clock for all Raft groups on a node simultaneously. This reduces timer overhead from O(n) goroutines to O(1).

3. **Storage**: Each Raft group has its own log. CockroachDB stores all Raft logs in a single RocksDB (now Pebble) instance, using prefixed keys to separate ranges. This avoids the overhead of thousands of separate storage engines.

4. **Snapshot transfer**: When a range needs to catch up a slow follower, it sends a Raft snapshot. With thousands of ranges, snapshot traffic can saturate the network. CockroachDB throttles concurrent snapshot transfers and prioritizes ranges that are furthest behind.

### Real Incidents

**etcd outage taking down Kubernetes (multiple companies, recurring pattern):**

The most common etcd-related Kubernetes incident follows this pattern:
1. etcd runs on shared infrastructure (VMs, not bare metal) with network-attached storage.
2. A noisy neighbor causes I/O latency to spike on the etcd disk.
3. etcd Raft log fsync latency exceeds the heartbeat interval (100ms default).
4. Followers cannot replicate in time. Leader cannot commit entries.
5. An election timeout fires. A new election begins.
6. But disk is still slow — the new leader also struggles with fsync.
7. etcd becomes a flapping cluster: repeated leader elections, no stable leader.
8. All Kubernetes operations stall. `kubectl` hangs. New pods cannot be scheduled. Existing pods continue running but cannot be updated.

**Mitigation**: Dedicated local SSDs for etcd. Separate etcd from the Kubernetes control plane onto dedicated hardware. Monitor etcd `wal_fsync_duration_seconds` and `backend_commit_duration_seconds` — alert if these exceed 10ms consistently.

**ZooKeeper session timeouts causing Kafka broker thrashing:**

A major e-commerce company experienced this during a high-traffic event:
1. Kafka brokers under heavy load experienced GC pauses (JVM garbage collection) lasting several hundred milliseconds.
2. During GC pauses, the broker's ZooKeeper session heartbeats were not sent.
3. ZooKeeper considered the brokers dead (session timeout = 6 seconds, but multiple missed heartbeats triggered it).
4. ZooKeeper removed the ephemeral broker nodes.
5. Kafka's controller detected "dead" brokers and began reassigning partitions.
6. Brokers recovered from GC, re-registered with ZooKeeper.
7. Controller detected them as "new" and reassigned partitions again.
8. This cycle repeated: register → GC pause → timeout → deregister → reassign → register again.
9. Consumer groups continuously rebalanced, causing processing gaps and duplicate message delivery.

**Mitigation**: Increase ZooKeeper session timeout, tune JVM GC (G1GC with appropriate heap sizing), or migrate to KRaft (which doesn't have the external session timeout problem).

## Complexity / Performance Summary

| Protocol | Message Rounds (Common Case) | Fault Tolerance | Partition Tolerant | Blocking? |
|----------|------------------------------|----------------|-------------------|-----------|
| 2PC | 2 (prepare + commit) | 0 (coordinator is SPOF) | No | YES — coordinator failure blocks all |
| 3PC | 3 (prepare + pre-commit + commit) | 1 coordinator failure | No | Less than 2PC, but still problematic |
| Basic Paxos | 2 (prepare + accept) | f failures with 2f+1 nodes | Yes | No — new proposer can take over |
| Multi-Paxos | 1 (accept only, stable leader) | f failures with 2f+1 nodes | Yes | No |
| Raft | 1 (AppendEntries, stable leader) | f failures with 2f+1 nodes | Yes | No |
| ZAB | 1 (proposal + ACK, stable leader) | f failures with 2f+1 nodes | Yes | No |

| System | Consensus Protocol | Write Latency | Read Latency | Cluster Size |
|--------|-------------------|---------------|-------------|-------------|
| etcd | Raft | 2-10ms (local SSD) | < 1ms (serializable) or 2-10ms (linearizable) | 3 or 5 |
| ZooKeeper | ZAB | 2-10ms | < 1ms (follower reads) | 3 or 5 |
| Consul | Raft | 2-10ms | < 1ms (default stale) or 2-10ms (consistent) | 3 or 5 |
| Spanner | Paxos per tablet | 5-20ms (cross-region) | 1-5ms (leader, stale OK) | 3-5 per tablet |
| CockroachDB | Raft per range | 2-10ms (single-region) | 1-5ms (leaseholder) | 3-5 per range |

| Metric | 3-node cluster | 5-node cluster | Notes |
|--------|---------------|----------------|-------|
| Quorum size | 2 | 3 | Minimum responses for commit |
| Fault tolerance | 1 failure | 2 failures | Maximum simultaneous failures |
| Write latency | Lower (fewer nodes to wait for) | Higher (more nodes) | Proportional to quorum size |
| Read availability | Higher with 5 (more nodes to read from) | Higher | For serializable reads, same as writes |
| Election time | ~1-2 seconds | ~1-2 seconds | Dominated by election timeout, not cluster size |

## Connections to Other Modules

- **[[../01_time_and_order/time_and_order|01. Time and Order]]**: Raft's term numbers and Paxos's ballot numbers ARE logical clocks — they impose a total order on proposals/elections. ZAB's epoch numbers serve the same purpose. Without these ordering mechanisms, consensus is impossible. The connection is bidirectional: understanding Lamport clocks from Module 01 makes Raft terms intuitive, and understanding Raft makes you appreciate *why* logical clocks exist.

- **[[../02_replication/replication|02. Replication]]**: Consensus enables the most critical aspect of leader-based replication: **leader election**. When a PostgreSQL primary fails, who becomes the new primary? In simple setups, a human decides (manual failover). In production, a consensus service decides (Patroni uses etcd/Consul for PostgreSQL leader election). Raft itself is a replication protocol — the Raft log IS a replicated log. The concepts are deeply intertwined.

- **[[../03_partitioning/partitioning|03. Partitioning]]**: Consensus services store partition maps — the metadata that says "partition 7 lives on nodes A, B, C." ZooKeeper stores Kafka's partition assignments. etcd stores Kubernetes pod-to-node mappings (which is a partitioning problem). When partitions need to be rebalanced, the new assignment must be agreed upon via consensus to avoid conflicting assignments.

- **[[../../03_databases/03_transactions/transactions|Module 03 — Transactions]]**: 2PC is a degenerate form of consensus — it requires unanimity rather than majority, making it vulnerable to single-node failures. The Saga pattern (from the Transactions module) is an application-level alternative that avoids distributed consensus entirely by decomposing transactions into compensatable local steps. Understanding why 2PC fails and how Sagas work differently requires understanding both transactions and consensus.

- **[[../../03_databases/04_recovery/recovery|Module 03 — Recovery]]**: The Raft log is a distributed WAL. Understanding single-node WAL recovery (ARIES, checkpointing, log replay) directly transfers to understanding Raft log replication and snapshot recovery. etcd's snapshot mechanism is analogous to a database checkpoint — it bounds the amount of log that must be replayed.

- **[[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale.md|Building Blocks — Databases at Scale]]**: Distributed locks, leader election, and coordination primitives all require consensus. CockroachDB uses Raft per range. Spanner uses Paxos per tablet. Understanding consensus is essential for understanding how distributed databases achieve consistency.

- **[[../../../part_3_building_blocks/07_building_blocks/10_service_mesh.md|Building Blocks — Service Mesh]]**: Service discovery (finding healthy instances of a service) is backed by consensus services. Consul uses Raft for its service catalog. Kubernetes service discovery uses etcd (Raft). The service mesh's control plane depends on consensus for consistent routing tables.

- **[[../../../part_4_design_practice/08_high_level_design/10_distributed_task_queue.md|Design Exercise — Distributed Task Queue]]**: Task assignment in a distributed queue is a coordination problem. "Who owns task T?" must be agreed upon — otherwise two workers execute the same task. Consensus-backed distributed locks (etcd, ZooKeeper) are the standard solution.

- **[[../../../part_4_design_practice/08_high_level_design/11_feature_flag_system.md|Design Exercise — Feature Flag System]]**: Feature flag state ("is feature X enabled for user Y?") must be consistent across all application instances. Flag state is typically stored in a consensus-backed KV store (LaunchDarkly uses an internal coordination service; simpler systems use etcd or Consul). Understanding consensus helps you reason about flag consistency vs evaluation latency.

- **[[../../01_operating_systems/03_concurrency/concurrency|Module 01 — OS/Concurrency]]**: Leader election in distributed consensus parallels lock acquisition in single-node concurrency. A Raft leader is conceptually a distributed mutex holder — only one node can be leader (hold the lock) at a time, and there's a protocol for transferring leadership (releasing and re-acquiring). The difference: single-node locks use atomic hardware instructions (CAS, test-and-set) and assume shared memory; distributed leader election uses message passing and assumes network partitions. Priority inversion in OS scheduling (a low-priority thread holds a lock needed by a high-priority thread) has a distributed analogue: a slow leader holding back the entire cluster. Raft's leadership transfer and ZAB's "leader resignation" mechanisms address this.

## Deep-Dive Questions

### 1. "etcd uses Raft and is the backbone of Kubernetes. What happens when the etcd leader fails? Walk through the election process and explain the impact on Kubernetes operations during the transition."

**A strong answer touches on:**
- When the etcd leader fails, followers' election timers expire (after the election timeout, typically 1000ms). One follower transitions to candidate, increments the term, and sends RequestVote RPCs. It needs votes from a majority (2 out of 3, or 3 out of 5). Voters check that the candidate's log is at least as up-to-date as their own.
- During the election (typically 1-2 seconds), **no writes can be committed** to etcd. This means all Kubernetes write operations stall: no new pod scheduling, no deployment updates, no configmap changes. Existing pods continue running (kubelet operates independently), but no new state changes can be made.
- Linearizable reads also stall (they require leader confirmation). Serializable reads from followers may still work but could return stale data.
- The Raft safety guarantees ensure that no data is lost during the transition. The new leader has all previously committed entries (Leader Completeness property). Any uncommitted entries from the old leader may be discarded, but the application (kube-apiserver) will retry.
- In practice, a healthy etcd cluster recovers from leader failure in 1-2 seconds. The risk is when etcd is unhealthy (slow disks, network issues) and elections keep failing — this creates extended unavailability.

### 2. "Kafka is removing its ZooKeeper dependency (KRaft). Why? What were the operational challenges of running ZooKeeper alongside Kafka? How does the KRaft controller quorum work differently?"

**A strong answer touches on:**
- Operational burden: two distinct distributed systems to deploy, monitor, upgrade, and debug. Different JVM tuning, different disk requirements, different failure modes. ZooKeeper needs its own on-call expertise.
- ZooKeeper session timeouts: JVM GC pauses on Kafka brokers can cause ZK session expiry, triggering unnecessary partition reassignment and consumer rebalancing ("broker thrashing"). This was a major source of incidents.
- Scalability limits: ZooKeeper's write throughput is bounded by its single-leader architecture. With very large Kafka clusters (100K+ partitions), ZK metadata operations become a bottleneck. ZK also stores metadata in memory, limiting cluster size.
- KRaft runs a Raft-based metadata quorum inside Kafka itself. A subset of brokers (typically 3) serve as "controller" nodes that form the Raft quorum. Metadata is stored as a replicated Raft log — the "metadata topic" (__cluster_metadata). This is architecturally cleaner: one system, one deployment, one set of operational procedures.
- KRaft controller failover is faster (no ZK session timeout delay — just Raft election timeout). Metadata can scale to millions of partitions because it's stored as a Raft log, not an in-memory tree with watches.

### 3. "Google Spanner uses Paxos for each tablet but 2PC for cross-shard transactions. Isn't 2PC the thing we said was bad? Why does Spanner get away with it?"

**A strong answer touches on:**
- The standard criticism of 2PC is the **coordinator failure problem**: if the coordinator crashes while participants hold locks, they are stuck. Spanner eliminates this by making the coordinator a **Paxos group**, not a single node. If the coordinator leader crashes, Paxos elects a new leader who has the full 2PC state (it was replicated). The coordinator is fault-tolerant.
- Similarly, participants are Paxos groups. A participant's "prepared" vote is replicated. If a participant leader crashes, the new leader knows the vote.
- Spanner also uses **TrueTime** (GPS + atomic clocks) to assign globally consistent timestamps. This allows externally consistent reads without requiring the reader to participate in a consensus round.
- The cost: cross-shard transactions are slower (multiple Paxos rounds for the 2PC protocol) and lock rows for longer. Spanner recommends minimizing cross-shard transactions through careful schema design (interleaved tables to co-locate related data in the same tablet).
- The fundamental insight: 2PC is dangerous when the coordinator is a single point of failure. When you wrap 2PC inside consensus (making every participant fault-tolerant), the blocking problem disappears. Spanner gets away with 2PC because *the thing that makes 2PC bad* (single coordinator) *is the thing Paxos solves*.

### 4. "CockroachDB runs thousands of Raft groups per node (one per range). What are the engineering challenges of 'multi-Raft' at this scale? How does CockroachDB batch Raft messages?"

**A strong answer touches on:**
- Heartbeat overhead: N Raft groups each sending heartbeats every 100ms = N * (cluster_size - 1) messages per tick. With 5000 ranges and 3 nodes, that is 10,000 heartbeat messages per 100ms = 100,000 messages/sec. CockroachDB **coalesces** messages: all Raft messages destined for the same peer node are batched into a single gRPC call, regardless of which Raft group they belong to.
- Timer management: Instead of 5000 independent goroutines with timers, CockroachDB uses a single Raft tick loop. Every tick (e.g., 200ms), it advances the logical clock for all Raft groups, checking election timeouts and heartbeat schedules in a single pass.
- Storage: All Raft logs share a single Pebble (formerly RocksDB) instance with key prefixes to separate ranges. This avoids the overhead of thousands of separate LSM trees and enables efficient batched writes.
- Snapshot management: Slow followers need Raft snapshots. With thousands of ranges, many might need snapshots simultaneously (e.g., after a node restart). CockroachDB limits concurrent snapshot transfers to avoid saturating network bandwidth.
- Range splits and merges: As data grows, ranges split into two Raft groups. As data shrinks, adjacent ranges merge. This is a membership change operation that must be carefully coordinated to maintain consensus safety during the transition.

### 5. "The FLP impossibility says deterministic consensus is impossible with one faulty process in an asynchronous system. Yet etcd, ZooKeeper, and Consul all work in production. How?"

**A strong answer touches on:**
- FLP's assumption is a **purely asynchronous** system — no upper bound on message delays, no timeouts. Real networks are not purely asynchronous. They are **partially synchronous**: messages are usually delivered within a bounded time, with occasional unbounded delays (during partitions or extreme load).
- Raft, Paxos, and ZAB use **timeouts** for failure detection. They assume that *most of the time*, messages arrive within the expected window. When they don't (network partition), the system loses liveness (cannot elect a leader, cannot make progress) but **never loses safety** (never produces an inconsistent result).
- This is the key design choice: prioritize safety over liveness. During a partition, etcd is unavailable but never incorrect. When the partition heals, the system resumes making progress. FLP says you cannot guarantee both safety AND liveness in a purely asynchronous system, so practical systems guarantee safety always and liveness *most of the time*.
- Additionally, randomized election timeouts (Raft) help avoid livelock from simultaneous elections. This is another way around FLP: randomization breaks the adversarial execution schedule that FLP relies on.
- The practical lesson: FLP is a theoretical lower bound that tells us what is impossible. It does not say consensus is impossible in practice — it says we must make assumptions (partial synchrony, randomization) that purely theoretical models avoid.

### 6. "Compare Raft and Paxos. Why did the etcd team choose Raft? What does Paxos provide that Raft doesn't?"

**A strong answer touches on:**
- **Understandability**: Raft's primary design goal. Paxos is notoriously difficult to understand, implement, and verify. The original Paxos paper was presented as an archaeological narrative about a fictional Greek parliament, and even experts have described it as confusing. Raft decomposes consensus into three clean sub-problems (leader election, log replication, safety) that can be understood independently.
- **Implementation complexity**: Multi-Paxos (the practical version) is underspecified. The Paxos papers describe single-decree consensus; extending it to a replicated log requires many implementation decisions that are left to the engineer. Raft fully specifies the replicated log protocol, including leader election, log compaction, and membership changes.
- **Strong leader**: Raft requires a leader for all operations. This simplifies reasoning but means writes are bottlenecked on the leader. Paxos allows leaderless operation (any node can propose), which is more flexible but harder to implement efficiently. In practice, Multi-Paxos also uses a leader for performance, so this difference is more theoretical than practical.
- **What Paxos provides that Raft doesn't**: (1) Flexible quorums — Paxos can use different quorum configurations for reads and writes (e.g., "read quorum + write quorum > total nodes"), enabling asymmetric optimization. Raft uses fixed majority quorums. (2) Leaderless operation — useful for systems where any node should be able to propose (though rarely used in practice). (3) Theoretical generality — Paxos is the foundational theory; Raft is one specific instantiation.
- The etcd team chose Raft because they needed a correct, implementable protocol with clear specification. Raft's understandability meant fewer implementation bugs, easier code review, and simpler debugging. For a system as critical as etcd (powering Kubernetes), correctness and auditability outweigh theoretical flexibility.

### 7. "You are operating a 5-node etcd cluster for Kubernetes. One node has a failing disk. Walk through what happens from the Raft perspective, and explain your operational response."

**A strong answer touches on:**
- A failing disk causes etcd WAL fsyncs to slow down or fail. If the affected node is a follower, the impact is limited: the follower falls behind in replication, but the leader and other followers continue operating. The cluster still has a quorum (4 healthy out of 5).
- If the affected node is the leader, Raft log entries take longer to commit (the leader must fsync before sending AppendEntries). Other followers may time out waiting for heartbeats if the leader is too slow, triggering an election.
- If the disk fails completely, the node crashes. Raft elects a new leader (if needed) within 1-2 seconds. The cluster continues with 4 nodes (quorum = 3, still achievable).
- Operational response: (1) Monitor etcd metrics (`wal_fsync_duration_seconds`, `backend_commit_duration_seconds`) and alert on degradation before failure. (2) When detected, add a new healthy node to the cluster BEFORE removing the failing one (maintain quorum safety). (3) Remove the failing node from the Raft membership via `etcdctl member remove`. (4) Never let the cluster drop below quorum — losing 2 of 5 nodes means 3 remain, which is exactly quorum. Losing a third would be catastrophic (no quorum, no writes, no leader election).
- A staff-level answer also mentions: etcd learner nodes (non-voting members that replicate data but don't participate in quorum) as a way to safely add capacity before promoting to a full voter.

## Textbook References

| Topic | DDIA | Database Internals | Other |
|-------|------|-------------------|-------|
| Consensus problem, FLP | Ch. 9: Consistency and Consensus | Part II: Distributed Systems | FLP paper (Fischer, Lynch, Paterson, 1985) |
| Two-phase commit | Ch. 9 (Distributed Transactions) | Ch. 13 (Distributed Transactions) | Gray & Lamport, "Consensus on Transaction Commit" |
| Paxos | Ch. 9 (brief) | Ch. 14 (Paxos) | "Paxos Made Simple" — Lamport (2001) |
| Raft | Ch. 9 (brief) | Ch. 14 (Raft) | "In Search of an Understandable Consensus Algorithm" — Ongaro & Ousterhout (2014) |
| ZAB | — | Ch. 14 (ZAB) | "Zab: High-performance broadcast for primary-backup systems" — Junqueira et al. (2011) |
| Raft visualization | — | — | [raft.github.io](https://raft.github.io) (interactive) |
| Leader election, replication | Ch. 5 (Replication) + Ch. 9 | Part II | — |
| Spanner and Paxos | Ch. 9 (Linearizability) | — | "Spanner: Google's Globally-Distributed Database" — Corbett et al. (2012) |

### Recommended Blog Posts
- **"Raft Does Not Guarantee Liveness"** — Jack Vanlightly. Subtle liveness issues in Raft, including pre-vote, check-quorum, and how real implementations (etcd, CockroachDB) address them. Essential for understanding the gap between the Raft paper and production.
- **"Paxos Made Live"** — Chandra, Griesemer, Redstone (Google, 2007). How Google engineers implemented Paxos for Chubby — the gap between the algorithm and the working system, including fault injection, testing, and the engineering decisions not covered in Lamport's paper.
- **"How We Built a Forever-Free Serverless SQL Database"** — CockroachDB Engineering. Covers Multi-Raft at scale: coalesced heartbeats, batched Raft messages, Pebble storage for Raft logs, range splits and merges.
- **"KIP-500: Replace ZooKeeper with a Self-Managed Metadata Quorum"** — Apache Kafka design document. The architectural rationale for KRaft, performance comparisons with ZooKeeper, and the migration path. Read this alongside Deep-Dive Question #2.

## Exercises

### 1. Raft Leader Election Simulator (`exercises/raft_sim.py`)

Build a simplified Raft leader election simulator. Multiple "nodes" communicate via an in-memory message-passing system (simulating a network). Each node implements the Raft state machine: FOLLOWER, CANDIDATE, LEADER. Nodes have randomized election timeouts. When the leader crashes (simulated by stopping its heartbeats), followers detect the absence and initiate an election.

**What to implement:**
- Node state machine (follower/candidate/leader transitions)
- Term-based voting (RequestVote RPC logic)
- Leader heartbeats (AppendEntries with empty entries)
- Election timeout with randomization (prevent split votes)
- Split-brain prevention: simulate a network partition and verify that the minority partition cannot elect a leader (it cannot achieve a quorum)
- Leader crash and re-election: stop the leader, observe that a new leader is elected, verify that the new leader has a higher term

**What NOT to implement** (out of scope for this exercise):
- Full log replication (AppendEntries with actual entries)
- Log conflict resolution
- Snapshotting
- Membership changes

**System design connection**: etcd uses Raft. Kubernetes depends on etcd. When the etcd leader fails, Kubernetes operations stall until a new leader is elected — typically 1-2 seconds. Understanding the Raft election protocol at the implementation level helps you reason about control plane availability, etcd cluster sizing (3 vs 5 nodes), and the impact of network latency on election timing. This is the algorithm running inside every Kubernetes cluster, every CockroachDB range, and every Consul server.
