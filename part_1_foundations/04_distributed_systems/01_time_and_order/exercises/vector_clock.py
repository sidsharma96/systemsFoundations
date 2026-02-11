#!/usr/bin/env python3
"""
Vector Clock Implementation

Demonstrates vector clocks for tracking causality in distributed systems.

DDIA Reference: Chapter 5, 8

Usage:
    python vector_clock.py

Exercises:
    1. Trace through the examples
    2. Implement missing methods (marked TODO)
    3. Build a simple distributed simulation using vector clocks
"""

from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum
from copy import deepcopy


class Ordering(Enum):
    """Possible orderings between two events."""
    BEFORE = "before"       # a → b
    AFTER = "after"         # b → a
    CONCURRENT = "concurrent"  # a ∥ b
    EQUAL = "equal"         # same event


@dataclass
class VectorClock:
    """
    Vector clock implementation.

    Each process maintains a vector of counters:
    - Index i corresponds to process i
    - clock[i] is the number of events at process i that causally precede
      (or include) the current event
    """
    clock: Dict[str, int] = field(default_factory=dict)

    def __getitem__(self, process: str) -> int:
        """Get the counter for a process (0 if not seen)."""
        return self.clock.get(process, 0)

    def __setitem__(self, process: str, value: int) -> None:
        """Set the counter for a process."""
        self.clock[process] = value

    def increment(self, process: str) -> 'VectorClock':
        """
        Increment the counter for a process.
        Called when process generates an event.
        """
        new_clock = VectorClock(deepcopy(self.clock))
        new_clock[process] = self[process] + 1
        return new_clock

    def merge(self, other: 'VectorClock') -> 'VectorClock':
        """
        Merge with another vector clock (take element-wise max).
        Called when receiving a message.
        """
        new_clock = VectorClock()
        all_processes = set(self.clock.keys()) | set(other.clock.keys())

        for process in all_processes:
            new_clock[process] = max(self[process], other[process])

        return new_clock

    def receive(self, other: 'VectorClock', process: str) -> 'VectorClock':
        """
        Handle receiving a message with timestamp.
        Merge and then increment.
        """
        merged = self.merge(other)
        return merged.increment(process)

    def compare(self, other: 'VectorClock') -> Ordering:
        """
        Compare this clock with another.

        Returns:
            BEFORE: self → other (self happened before other)
            AFTER: other → self (self happened after other)
            CONCURRENT: self ∥ other (concurrent events)
            EQUAL: same vector
        """
        all_processes = set(self.clock.keys()) | set(other.clock.keys())

        less_than_some = False
        greater_than_some = False

        for process in all_processes:
            if self[process] < other[process]:
                less_than_some = True
            elif self[process] > other[process]:
                greater_than_some = True

        if less_than_some and not greater_than_some:
            return Ordering.BEFORE
        elif greater_than_some and not less_than_some:
            return Ordering.AFTER
        elif less_than_some and greater_than_some:
            return Ordering.CONCURRENT
        else:
            return Ordering.EQUAL

    def __repr__(self) -> str:
        items = sorted(self.clock.items())
        return "{" + ", ".join(f"{k}:{v}" for k, v in items) + "}"


@dataclass
class Event:
    """Represents an event in the system."""
    process: str
    name: str
    clock: VectorClock
    data: Optional[str] = None


class Process:
    """
    Simulates a process in a distributed system.
    """
    def __init__(self, name: str):
        self.name = name
        self.clock = VectorClock()
        self.events: List[Event] = []

    def local_event(self, event_name: str) -> Event:
        """Generate a local event."""
        self.clock = self.clock.increment(self.name)
        event = Event(self.name, event_name, deepcopy(self.clock))
        self.events.append(event)
        return event

    def send(self, event_name: str) -> Tuple[Event, VectorClock]:
        """
        Generate a send event and return message timestamp.
        """
        event = self.local_event(event_name)
        return event, deepcopy(self.clock)

    def receive(self, event_name: str, sender_clock: VectorClock) -> Event:
        """
        Handle receiving a message with timestamp.
        """
        self.clock = self.clock.receive(sender_clock, self.name)
        event = Event(self.name, event_name, deepcopy(self.clock))
        self.events.append(event)
        return event


class VersionVector:
    """
    Version vector for conflict detection in distributed storage.

    Similar to vector clock but used for data versions rather than events.
    """

    def __init__(self, versions: Optional[Dict[str, int]] = None):
        self.versions = versions or {}

    def update(self, node: str) -> 'VersionVector':
        """Increment version for a node."""
        new_versions = deepcopy(self.versions)
        new_versions[node] = new_versions.get(node, 0) + 1
        return VersionVector(new_versions)

    def merge(self, other: 'VersionVector') -> 'VersionVector':
        """Merge two version vectors (take max of each)."""
        new_versions = {}
        all_nodes = set(self.versions.keys()) | set(other.versions.keys())
        for node in all_nodes:
            new_versions[node] = max(
                self.versions.get(node, 0),
                other.versions.get(node, 0)
            )
        return VersionVector(new_versions)

    def dominates(self, other: 'VersionVector') -> bool:
        """
        Check if this version dominates (is strictly newer than) other.
        """
        all_nodes = set(self.versions.keys()) | set(other.versions.keys())
        at_least_one_greater = False

        for node in all_nodes:
            self_v = self.versions.get(node, 0)
            other_v = other.versions.get(node, 0)

            if self_v < other_v:
                return False
            if self_v > other_v:
                at_least_one_greater = True

        return at_least_one_greater

    def concurrent_with(self, other: 'VersionVector') -> bool:
        """
        Check if versions are concurrent (conflict).
        """
        return not self.dominates(other) and not other.dominates(self) and self.versions != other.versions

    def __repr__(self) -> str:
        items = sorted(self.versions.items())
        return "{" + ", ".join(f"{k}:{v}" for k, v in items) + "}"


def demonstrate_vector_clocks():
    """Demonstrate basic vector clock operations."""
    print("=" * 60)
    print("VECTOR CLOCK DEMONSTRATION")
    print("=" * 60)

    # Create three processes
    alice = Process("A")
    bob = Process("B")
    carol = Process("C")

    print("\n--- Scenario: Three processes exchanging messages ---\n")

    # Alice does local event
    e1 = alice.local_event("a1")
    print(f"Alice: {e1.name} at {e1.clock}")

    # Bob does local event
    e2 = bob.local_event("b1")
    print(f"Bob: {e2.name} at {e2.clock}")

    # Alice sends to Bob
    e3, msg_clock = alice.send("a2_send_to_bob")
    print(f"Alice: {e3.name} at {e3.clock}")

    e4 = bob.receive("b2_recv_from_alice", msg_clock)
    print(f"Bob: {e4.name} at {e4.clock}")

    # Bob sends to Carol
    e5, msg_clock = bob.send("b3_send_to_carol")
    print(f"Bob: {e5.name} at {e5.clock}")

    e6 = carol.receive("c1_recv_from_bob", msg_clock)
    print(f"Carol: {e6.name} at {e6.clock}")

    # Compare events
    print("\n--- Comparing events ---\n")

    comparisons = [
        (e1, e4, "Alice's a1 vs Bob's b2 (message delivery)"),
        (e2, e4, "Bob's b1 vs Bob's b2 (same process)"),
        (e1, e2, "Alice's a1 vs Bob's b1 (concurrent)"),
        (e1, e6, "Alice's a1 vs Carol's c1 (transitive)"),
    ]

    for ev1, ev2, desc in comparisons:
        ordering = ev1.clock.compare(ev2.clock)
        print(f"{desc}")
        print(f"  {ev1.name} {ev1.clock} vs {ev2.name} {ev2.clock}")
        print(f"  Result: {ordering.value}")
        print()


def demonstrate_conflict_detection():
    """Demonstrate version vectors for conflict detection."""
    print("\n" + "=" * 60)
    print("CONFLICT DETECTION WITH VERSION VECTORS")
    print("=" * 60)

    # Scenario: Distributed key-value store
    print("\n--- Scenario: Concurrent writes to same key ---\n")

    # Initial version
    v0 = VersionVector({"A": 1})
    print(f"Initial version: {v0}")

    # Node A updates
    v1 = v0.update("A")
    print(f"Node A writes: {v1}")

    # Node B updates (from same initial version - concurrent!)
    v2 = v0.update("B")
    print(f"Node B writes (concurrent): {v2}")

    # Check for conflict
    print(f"\nv1 dominates v2: {v1.dominates(v2)}")
    print(f"v2 dominates v1: {v2.dominates(v1)}")
    print(f"Concurrent (conflict): {v1.concurrent_with(v2)}")

    # Resolution: merge and create new version
    v3 = v1.merge(v2).update("A")
    print(f"\nAfter conflict resolution by A: {v3}")
    print(f"v3 dominates v1: {v3.dominates(v1)}")
    print(f"v3 dominates v2: {v3.dominates(v2)}")


def exercise_causal_broadcast():
    """
    TODO Exercise: Implement causal broadcast using vector clocks.

    Requirements:
    1. Messages must be delivered in causal order
    2. If send(m1) → send(m2), then deliver(m1) → deliver(m2)
    3. Buffer messages until causally ready

    Hint:
    - Message is causally ready if:
      * sender's component equals msg_clock[sender]
      * all other components <= local_clock
    """
    print("\n" + "=" * 60)
    print("EXERCISE: CAUSAL BROADCAST")
    print("=" * 60)
    print("\nTODO: Implement causal broadcast")
    print("See the docstring for requirements")


def exercise_distributed_snapshot():
    """
    TODO Exercise: Implement Chandy-Lamport distributed snapshot.

    The algorithm:
    1. Initiator records local state, sends marker on all outgoing channels
    2. When process receives first marker:
       - Record local state
       - Send marker on all outgoing channels
    3. For each incoming channel:
       - If marker not yet received: record all messages until marker arrives
       - These recorded messages are "in-flight" at snapshot time

    Hint: Use vector clocks to identify "in-flight" messages
    """
    print("\n" + "=" * 60)
    print("EXERCISE: DISTRIBUTED SNAPSHOT")
    print("=" * 60)
    print("\nTODO: Implement Chandy-Lamport algorithm")
    print("See the docstring for the algorithm")


if __name__ == "__main__":
    demonstrate_vector_clocks()
    demonstrate_conflict_detection()

    exercise_causal_broadcast()
    exercise_distributed_snapshot()

    print("\n" + "=" * 60)
    print("ADDITIONAL EXERCISES")
    print("=" * 60)
    print("""
1. Trace Exercise:
   Given events: A1, A2 (send to B), B1, B2 (recv from A), B3 (send to C),
                 C1 (recv from B), A3 (send to C), C2 (recv from A)
   Draw the vector clock at each event.
   Which events are concurrent?

2. Implement Lamport timestamps and compare with vector clocks:
   - When does Lamport fail to detect concurrency?
   - How much space does each approach use?

3. Implement a distributed counter using version vectors:
   - Support increment() on any node
   - Support read() that returns total count
   - Handle merge() when nodes synchronize

4. Implement Hybrid Logical Clocks (HLC):
   - HLC = (physical_time, logical_counter, node_id)
   - physical_time should be close to wall clock
   - logical_counter handles events within same millisecond
   - Compare space efficiency vs vector clocks

5. Build a simple chat system with causal delivery:
   - Multiple users can send messages
   - Messages are delivered in causal order
   - Display messages with their vector clocks
""")
