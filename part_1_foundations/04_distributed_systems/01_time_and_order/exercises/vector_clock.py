"""
Vector Clock Implementation

Implement vector clocks for tracking causality in distributed systems.
Vector clocks are arrays of logical counters (one per process) that capture
the happens-before relationship precisely — unlike Lamport timestamps,
vector clocks can distinguish causally related events from concurrent ones.

System Design Connection:
    Vector clocks are how Dynamo-style databases (Riak, early DynamoDB) detect
    conflicting writes from concurrent clients. When two writes to the same key
    happen without knowledge of each other, their vector clocks are incomparable,
    signaling a conflict that needs resolution. Understanding causal ordering
    helps you reason about consistency in any replicated system — from Cassandra's
    last-write-wins to CRDTs in collaborative editors like Figma.

DDIA Reference: Chapter 5 (Version Vectors), Chapter 8 (Ordering)
Lamport 1978: "Time, Clocks, and the Ordering of Events in a Distributed System"

Usage:
    pytest test_vector_clock.py
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CausalOrdering(Enum):
    """Possible causal orderings between two events."""
    BEFORE = "before"           # a → b (a happened before b)
    AFTER = "after"             # b → a (a happened after b)
    CONCURRENT = "concurrent"   # a ∥ b (concurrent, no causal relation)
    EQUAL = "equal"             # same logical timestamp


class VectorClock:
    """
    Vector clock implementation for tracking causality.

    Each process in the system maintains a vector of counters, one per process.
    The counter for process i represents the number of events at process i
    that causally precede (or include) the current event.

    Rules:
        1. Before each local event at process i: increment clock[i]
        2. When sending a message: include the entire vector clock
        3. When receiving a message at process i:
           - Merge: clock[j] = max(clock[j], received[j]) for all j
           - Then increment clock[i]

    Attributes:
        clock: Dictionary mapping process IDs to their counter values.
               Missing keys are implicitly 0.
    """

    def __init__(self, clock: dict[str, int] | None = None) -> None:
        """
        Initialize a vector clock.

        Args:
            clock: Optional initial clock values. Defaults to empty (all zeros).
        """
        # HINT: Store a copy of the clock dict (or empty dict if None)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get(self, process_id: str) -> int:
        """
        Get the counter value for a process.

        Args:
            process_id: The process identifier.

        Returns:
            The counter value (0 if the process hasn't been seen).
        """
        # HINT: Use dict.get() with default 0
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def increment(self, process_id: str) -> VectorClock:
        """
        Create a new VectorClock with the counter for process_id incremented.

        This is called when a process generates a local event.
        Vector clocks are immutable — this returns a NEW clock.

        Args:
            process_id: The process generating the event.

        Returns:
            A new VectorClock with the incremented counter.
        """
        # HINT: Deep copy the current clock, increment the process's counter,
        # return a new VectorClock with the updated values
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def merge(self, other: VectorClock) -> VectorClock:
        """
        Merge this clock with another by taking the element-wise maximum.

        This captures "knowledge of both clocks" — the merged clock
        reflects all events known to either clock.

        Args:
            other: The other vector clock to merge with.

        Returns:
            A new VectorClock with max values from both clocks.
        """
        # HINT: Union of all process IDs from both clocks,
        # take max(self.get(pid), other.get(pid)) for each
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def receive(self, sender_clock: VectorClock, receiver_id: str) -> VectorClock:
        """
        Handle receiving a message: merge with sender's clock, then increment.

        This is the standard receive operation:
            1. Merge with sender's timestamp (captures causal knowledge)
            2. Increment receiver's own counter (this is a new event)

        Args:
            sender_clock: The vector clock attached to the received message.
            receiver_id: The ID of the receiving process.

        Returns:
            A new VectorClock reflecting the receive event.
        """
        # HINT: First merge, then increment receiver_id on the merged result
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def compare(self, other: VectorClock) -> CausalOrdering:
        """
        Compare this clock with another to determine causal ordering.

        Vector clock comparison rules:
            - V1 < V2  iff  V1[i] <= V2[i] for all i, AND V1 != V2
              (V1 happened before V2)
            - V1 > V2  iff  V1[i] >= V2[i] for all i, AND V1 != V2
              (V1 happened after V2)
            - V1 ∥ V2  iff  neither V1 < V2 nor V2 < V1
              (concurrent — some components greater, some less)
            - V1 == V2  iff  V1[i] == V2[i] for all i

        Args:
            other: The vector clock to compare against.

        Returns:
            CausalOrdering indicating the relationship.
        """
        # HINT: Iterate over all process IDs in both clocks.
        # Track two booleans: has_less (self[i] < other[i] for some i)
        # and has_greater (self[i] > other[i] for some i).
        # BEFORE → has_less and not has_greater
        # AFTER → has_greater and not has_less
        # CONCURRENT → has_less and has_greater
        # EQUAL → neither has_less nor has_greater
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def all_process_ids(self) -> set[str]:
        """Return the set of all process IDs this clock has seen."""
        # HINT: Return the keys of the internal clock dict
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, VectorClock):
            return NotImplemented
        return self.compare(other) == CausalOrdering.EQUAL

    def __repr__(self) -> str:
        items = sorted(self._clock.items()) if hasattr(self, '_clock') else []
        return "VC{" + ", ".join(f"{k}:{v}" for k, v in items) + "}"


@dataclass
class Event:
    """An event in a distributed system with its vector clock timestamp."""
    process_id: str
    name: str
    clock: VectorClock
    data: Any = None


class DistributedProcess:
    """
    Simulates a process in a distributed system that uses vector clocks.

    Each process can:
    - Generate local events (incrementing its own clock)
    - Send messages (local event + attach clock to message)
    - Receive messages (merge clocks + increment)

    Attributes:
        process_id: Unique identifier for this process.
        clock: Current vector clock state.
        event_log: List of all events generated by this process.
    """

    def __init__(self, process_id: str) -> None:
        """
        Initialize a distributed process.

        Args:
            process_id: Unique identifier for this process.
        """
        # HINT: Initialize process_id, an empty VectorClock, and an empty event log
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def local_event(self, event_name: str) -> Event:
        """
        Generate a local event (no message passing).

        Steps:
            1. Increment this process's counter in the vector clock
            2. Create an Event with the new clock
            3. Append to event log

        Args:
            event_name: Descriptive name for the event.

        Returns:
            The Event that was generated.
        """
        # HINT: Increment clock, create Event with deepcopy of clock, append to log
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def send(self, event_name: str) -> tuple[Event, VectorClock]:
        """
        Generate a send event and return the message timestamp.

        A send is a local event that also produces a clock to attach
        to the outgoing message.

        Args:
            event_name: Descriptive name for the send event.

        Returns:
            Tuple of (the send Event, a copy of the clock to attach to message).
        """
        # HINT: Generate a local event, then return (event, deepcopy of current clock)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def receive(self, event_name: str, sender_clock: VectorClock) -> Event:
        """
        Handle receiving a message with an attached vector clock.

        Steps:
            1. Merge current clock with sender's clock
            2. Increment this process's counter
            3. Create and log the receive event

        Args:
            event_name: Descriptive name for the receive event.
            sender_clock: The vector clock attached to the received message.

        Returns:
            The receive Event that was generated.
        """
        # HINT: Use self.clock.receive(sender_clock, self.process_id),
        # update self.clock, create Event, append to log
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class CausalBroadcast:
    """
    Causal broadcast protocol using vector clocks.

    Ensures messages are delivered in causal order:
    - If send(m1) → send(m2), then deliver(m1) before deliver(m2)
    - Messages that are concurrent may be delivered in any order

    This buffers messages until they are "causally ready" — i.e., all
    causally preceding messages have been delivered.

    A message from process S with clock VC is causally ready at process P if:
        1. VC[S] == P.clock[S] + 1  (this is the NEXT expected message from S)
        2. VC[j] <= P.clock[j] for all j != S  (P has seen everything S saw)
    """

    def __init__(self, process_id: str, all_process_ids: list[str]) -> None:
        """
        Initialize the causal broadcast handler.

        Args:
            process_id: This process's identifier.
            all_process_ids: List of all process IDs in the system.
        """
        # HINT: Store process_id, initialize a VectorClock, create an empty
        # buffer (list) for pending messages, and a list for delivered messages
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def broadcast_send(self, message: str) -> tuple[str, VectorClock]:
        """
        Prepare a message for broadcast.

        Increments the local clock and returns the message with its timestamp.
        The caller is responsible for actually sending to all processes.

        Args:
            message: The message content to broadcast.

        Returns:
            Tuple of (message, vector clock to attach).
        """
        # HINT: Increment clock for self.process_id, return (message, deepcopy of clock)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def receive_message(
        self, sender_id: str, message: str, sender_clock: VectorClock
    ) -> list[tuple[str, str]]:
        """
        Receive a broadcast message — buffer it, then deliver any ready messages.

        A message is "causally ready" when:
            1. sender_clock[sender_id] == self.clock[sender_id] + 1
            2. sender_clock[j] <= self.clock[j] for all j != sender_id

        When a message is delivered:
            - Update self.clock by merging with sender_clock and incrementing
            - Add to delivered list
            - Check if any buffered messages are now ready

        Args:
            sender_id: The process that sent the message.
            message: The message content.
            sender_clock: The vector clock attached to the message.

        Returns:
            List of (sender_id, message) pairs that were delivered (in order).
            May include the current message and/or previously buffered messages.
        """
        # HINT:
        # 1. Add (sender_id, message, sender_clock) to the pending buffer
        # 2. Loop: scan buffer for any causally ready message
        #    - If found, remove from buffer, deliver it (merge clock + increment),
        #      add to result list, restart scan (new deliveries may unblock others)
        #    - If none found, break
        # 3. Return list of delivered (sender_id, message) pairs
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _is_causally_ready(
        self, sender_id: str, sender_clock: VectorClock
    ) -> bool:
        """
        Check if a message is causally ready for delivery.

        Args:
            sender_id: The sender of the message.
            sender_clock: The vector clock of the message.

        Returns:
            True if the message can be delivered now.
        """
        # HINT: Check the two conditions:
        # 1. sender_clock.get(sender_id) == self.clock.get(sender_id) + 1
        # 2. For all other process IDs, sender_clock.get(j) <= self.clock.get(j)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def delivered_messages(self) -> list[tuple[str, str]]:
        """Return the list of delivered (sender_id, message) pairs in order."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def pending_count(self) -> int:
        """Return the number of messages waiting in the buffer."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")
