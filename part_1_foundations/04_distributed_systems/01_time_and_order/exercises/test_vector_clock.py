"""
Tests for Vector Clock Implementation

These tests define the specification for a vector clock system used to
track causality in distributed systems. The learner must implement the
classes in vector_clock.py to make these tests pass.

Covers:
    - VectorClock basics (creation, get, increment, repr)
    - VectorClock merge (element-wise max, disjoint process IDs)
    - VectorClock receive (merge then increment)
    - VectorClock compare (BEFORE, AFTER, CONCURRENT, EQUAL)
    - DistributedProcess (local events, send, receive)
    - Multi-process causality scenarios
    - Concurrent event detection
    - CausalBroadcast (causal delivery ordering, buffering, completeness)

Usage:
    pytest test_vector_clock.py -v
"""

import pytest
from copy import deepcopy

from vector_clock import (
    VectorClock,
    CausalOrdering,
    Event,
    DistributedProcess,
    CausalBroadcast,
)


# ---------------------------------------------------------------------------
# 1. VectorClock basics: creation, get, increment, repr
# ---------------------------------------------------------------------------

def test_vector_clock_creation_empty():
    """A new VectorClock with no arguments should be empty."""
    vc = VectorClock()
    assert vc.all_process_ids() == set()


def test_vector_clock_creation_with_initial_values():
    """A VectorClock can be created with initial counter values."""
    vc = VectorClock({"A": 2, "B": 3})
    assert vc.get("A") == 2
    assert vc.get("B") == 3


def test_vector_clock_creation_copies_input():
    """VectorClock should copy the input dict, not share a reference."""
    initial = {"A": 1}
    vc = VectorClock(initial)
    initial["A"] = 999
    assert vc.get("A") == 1, "VectorClock must copy the input dict"


def test_vector_clock_get_default_zero():
    """Getting a process ID not in the clock should return 0."""
    vc = VectorClock({"A": 5})
    assert vc.get("Z") == 0, "Unknown process IDs should default to 0"


def test_vector_clock_get_existing():
    """Getting an existing process ID returns its counter value."""
    vc = VectorClock({"A": 3, "B": 7})
    assert vc.get("A") == 3
    assert vc.get("B") == 7


def test_vector_clock_increment_creates_new():
    """Increment should return a NEW VectorClock, not mutate the original."""
    vc = VectorClock({"A": 1})
    new_vc = vc.increment("A")
    assert new_vc.get("A") == 2
    assert vc.get("A") == 1, "Original clock must not be mutated"


def test_vector_clock_increment_existing_process():
    """Incrementing an existing process ID adds 1 to its counter."""
    vc = VectorClock({"A": 3, "B": 1})
    new_vc = vc.increment("A")
    assert new_vc.get("A") == 4
    assert new_vc.get("B") == 1, "Other counters should remain unchanged"


def test_vector_clock_increment_new_process():
    """Incrementing a process not yet in the clock should set it to 1."""
    vc = VectorClock({"A": 2})
    new_vc = vc.increment("B")
    assert new_vc.get("B") == 1
    assert new_vc.get("A") == 2


def test_vector_clock_multiple_increments():
    """Multiple increments chain correctly."""
    vc = VectorClock()
    vc = vc.increment("A")
    vc = vc.increment("A")
    vc = vc.increment("A")
    assert vc.get("A") == 3


def test_vector_clock_repr():
    """The repr should contain process IDs and their counter values."""
    vc = VectorClock({"A": 1, "B": 2})
    r = repr(vc)
    assert "A" in r and "1" in r
    assert "B" in r and "2" in r


def test_vector_clock_repr_empty():
    """The repr of an empty clock should be valid."""
    vc = VectorClock()
    r = repr(vc)
    assert isinstance(r, str)


# ---------------------------------------------------------------------------
# 2. VectorClock merge: element-wise max, handles disjoint process IDs
# ---------------------------------------------------------------------------

def test_merge_element_wise_max():
    """Merge takes the element-wise maximum of both clocks."""
    vc1 = VectorClock({"A": 3, "B": 1})
    vc2 = VectorClock({"A": 1, "B": 5})
    merged = vc1.merge(vc2)
    assert merged.get("A") == 3, "Should take max(3, 1) = 3 for A"
    assert merged.get("B") == 5, "Should take max(1, 5) = 5 for B"


def test_merge_disjoint_process_ids():
    """Merge handles processes that appear in only one of the two clocks."""
    vc1 = VectorClock({"A": 2, "B": 3})
    vc2 = VectorClock({"C": 4, "D": 1})
    merged = vc1.merge(vc2)
    assert merged.get("A") == 2
    assert merged.get("B") == 3
    assert merged.get("C") == 4
    assert merged.get("D") == 1


def test_merge_partially_overlapping():
    """Merge with partially overlapping process IDs."""
    vc1 = VectorClock({"A": 5, "B": 2})
    vc2 = VectorClock({"B": 7, "C": 3})
    merged = vc1.merge(vc2)
    assert merged.get("A") == 5
    assert merged.get("B") == 7
    assert merged.get("C") == 3


def test_merge_does_not_mutate_originals():
    """Merge should return a new clock without mutating either input."""
    vc1 = VectorClock({"A": 1})
    vc2 = VectorClock({"A": 5})
    merged = vc1.merge(vc2)
    assert vc1.get("A") == 1, "vc1 must not be mutated"
    assert vc2.get("A") == 5, "vc2 must not be mutated"
    assert merged.get("A") == 5


def test_merge_with_empty_clock():
    """Merging with an empty clock should return a copy of the non-empty one."""
    vc1 = VectorClock({"A": 3, "B": 2})
    vc2 = VectorClock()
    merged = vc1.merge(vc2)
    assert merged.get("A") == 3
    assert merged.get("B") == 2


def test_merge_both_empty():
    """Merging two empty clocks results in an empty clock."""
    vc1 = VectorClock()
    vc2 = VectorClock()
    merged = vc1.merge(vc2)
    assert merged.all_process_ids() == set()


# ---------------------------------------------------------------------------
# 3. VectorClock receive: merge then increment
# ---------------------------------------------------------------------------

def test_receive_merges_then_increments():
    """Receive should merge with sender clock, then increment receiver's counter."""
    receiver_clock = VectorClock({"A": 0, "B": 2})
    sender_clock = VectorClock({"A": 3, "B": 1})
    result = receiver_clock.receive(sender_clock, "B")
    # After merge: A=3, B=2 (max of each)
    # After increment B: A=3, B=3
    assert result.get("A") == 3, "Should take max(0, 3) = 3 for A"
    assert result.get("B") == 3, "Should take max(2, 1) = 2, then increment to 3 for B"


def test_receive_with_new_sender_process():
    """Receive from a process not yet in the receiver's clock."""
    receiver_clock = VectorClock({"B": 1})
    sender_clock = VectorClock({"A": 2})
    result = receiver_clock.receive(sender_clock, "B")
    # After merge: A=2, B=1
    # After increment B: A=2, B=2
    assert result.get("A") == 2
    assert result.get("B") == 2


def test_receive_does_not_mutate_receiver():
    """Receive should return a new clock, not mutate the receiver's clock."""
    receiver_clock = VectorClock({"B": 1})
    sender_clock = VectorClock({"A": 5, "B": 3})
    result = receiver_clock.receive(sender_clock, "B")
    assert receiver_clock.get("B") == 1, "Original receiver clock must not be mutated"
    assert result.get("B") == 4  # max(1,3)=3, then +1=4


# ---------------------------------------------------------------------------
# 4. VectorClock compare: BEFORE, AFTER, CONCURRENT, EQUAL cases
# ---------------------------------------------------------------------------

def test_compare_equal_empty():
    """Two empty clocks are EQUAL."""
    vc1 = VectorClock()
    vc2 = VectorClock()
    assert vc1.compare(vc2) == CausalOrdering.EQUAL


def test_compare_equal_same_values():
    """Clocks with identical values are EQUAL."""
    vc1 = VectorClock({"A": 2, "B": 3})
    vc2 = VectorClock({"A": 2, "B": 3})
    assert vc1.compare(vc2) == CausalOrdering.EQUAL


def test_compare_before():
    """vc1 BEFORE vc2 when all of vc1's counters <= vc2's and at least one is strictly less."""
    vc1 = VectorClock({"A": 1, "B": 2})
    vc2 = VectorClock({"A": 2, "B": 3})
    assert vc1.compare(vc2) == CausalOrdering.BEFORE


def test_compare_before_some_equal():
    """vc1 BEFORE vc2 even if some counters are equal, as long as none are greater."""
    vc1 = VectorClock({"A": 2, "B": 1})
    vc2 = VectorClock({"A": 2, "B": 3})
    assert vc1.compare(vc2) == CausalOrdering.BEFORE


def test_compare_after():
    """vc1 AFTER vc2 when all of vc1's counters >= vc2's and at least one is strictly greater."""
    vc1 = VectorClock({"A": 3, "B": 4})
    vc2 = VectorClock({"A": 2, "B": 3})
    assert vc1.compare(vc2) == CausalOrdering.AFTER


def test_compare_after_some_equal():
    """vc1 AFTER vc2 even if some counters are equal, as long as none are less."""
    vc1 = VectorClock({"A": 2, "B": 5})
    vc2 = VectorClock({"A": 2, "B": 3})
    assert vc1.compare(vc2) == CausalOrdering.AFTER


def test_compare_concurrent():
    """Clocks are CONCURRENT when neither dominates the other."""
    vc1 = VectorClock({"A": 3, "B": 1})
    vc2 = VectorClock({"A": 1, "B": 3})
    assert vc1.compare(vc2) == CausalOrdering.CONCURRENT


def test_compare_concurrent_three_processes():
    """Concurrent detection with three processes."""
    vc1 = VectorClock({"A": 2, "B": 1, "C": 3})
    vc2 = VectorClock({"A": 1, "B": 4, "C": 3})
    assert vc1.compare(vc2) == CausalOrdering.CONCURRENT


def test_compare_with_missing_process_before():
    """Missing process IDs count as 0 in comparisons — BEFORE case."""
    vc1 = VectorClock({"A": 1})
    vc2 = VectorClock({"A": 1, "B": 2})
    # vc1: A=1, B=0.  vc2: A=1, B=2.  vc1 is BEFORE vc2.
    assert vc1.compare(vc2) == CausalOrdering.BEFORE


def test_compare_with_missing_process_after():
    """Missing process IDs count as 0 in comparisons — AFTER case."""
    vc1 = VectorClock({"A": 1, "B": 2})
    vc2 = VectorClock({"A": 1})
    # vc1: A=1, B=2.  vc2: A=1, B=0.  vc1 is AFTER vc2.
    assert vc1.compare(vc2) == CausalOrdering.AFTER


def test_compare_with_missing_process_concurrent():
    """Missing process IDs count as 0 — CONCURRENT case."""
    vc1 = VectorClock({"A": 2})
    vc2 = VectorClock({"B": 3})
    # vc1: A=2, B=0.  vc2: A=0, B=3.  Concurrent.
    assert vc1.compare(vc2) == CausalOrdering.CONCURRENT


def test_compare_symmetry_before_after():
    """If vc1 is BEFORE vc2, then vc2 is AFTER vc1."""
    vc1 = VectorClock({"A": 1, "B": 1})
    vc2 = VectorClock({"A": 2, "B": 3})
    assert vc1.compare(vc2) == CausalOrdering.BEFORE
    assert vc2.compare(vc1) == CausalOrdering.AFTER


def test_compare_symmetry_concurrent():
    """If vc1 is CONCURRENT with vc2, then vc2 is CONCURRENT with vc1."""
    vc1 = VectorClock({"A": 3, "B": 1})
    vc2 = VectorClock({"A": 1, "B": 3})
    assert vc1.compare(vc2) == CausalOrdering.CONCURRENT
    assert vc2.compare(vc1) == CausalOrdering.CONCURRENT


def test_vector_clock_equality_operator():
    """The __eq__ method should use compare for EQUAL."""
    vc1 = VectorClock({"A": 1, "B": 2})
    vc2 = VectorClock({"A": 1, "B": 2})
    assert vc1 == vc2


def test_vector_clock_inequality():
    """Unequal clocks should not be equal."""
    vc1 = VectorClock({"A": 1, "B": 2})
    vc2 = VectorClock({"A": 1, "B": 3})
    assert vc1 != vc2


# ---------------------------------------------------------------------------
# 5. VectorClock all_process_ids
# ---------------------------------------------------------------------------

def test_all_process_ids_empty():
    """Empty clock has no process IDs."""
    vc = VectorClock()
    assert vc.all_process_ids() == set()


def test_all_process_ids():
    """all_process_ids returns all known process IDs."""
    vc = VectorClock({"A": 1, "B": 2, "C": 3})
    assert vc.all_process_ids() == {"A", "B", "C"}


def test_all_process_ids_after_increment():
    """Incrementing a new process should add it to the set."""
    vc = VectorClock({"A": 1})
    vc = vc.increment("B")
    assert vc.all_process_ids() == {"A", "B"}


# ---------------------------------------------------------------------------
# 6. DistributedProcess: local events, send, receive
# ---------------------------------------------------------------------------

def test_distributed_process_init():
    """A new process starts with an empty clock and empty event log."""
    p = DistributedProcess("A")
    assert p.process_id == "A"
    assert p.clock.get("A") == 0
    assert len(p.event_log) == 0


def test_distributed_process_local_event_increments_own_counter():
    """A local event should increment the process's own counter."""
    p = DistributedProcess("A")
    event = p.local_event("read_x")
    assert p.clock.get("A") == 1
    assert event.clock.get("A") == 1
    assert event.process_id == "A"
    assert event.name == "read_x"


def test_distributed_process_multiple_local_events():
    """Multiple local events increment the counter each time."""
    p = DistributedProcess("A")
    p.local_event("e1")
    p.local_event("e2")
    e3 = p.local_event("e3")
    assert p.clock.get("A") == 3
    assert e3.clock.get("A") == 3
    assert len(p.event_log) == 3


def test_distributed_process_event_log_preserves_order():
    """Events should appear in the log in chronological order."""
    p = DistributedProcess("A")
    p.local_event("first")
    p.local_event("second")
    p.local_event("third")
    names = [e.name for e in p.event_log]
    assert names == ["first", "second", "third"]


def test_distributed_process_event_clocks_independent():
    """Each event in the log should have its own clock snapshot, not a shared reference."""
    p = DistributedProcess("A")
    e1 = p.local_event("e1")
    e2 = p.local_event("e2")
    assert e1.clock.get("A") == 1, "e1's clock should be frozen at time of creation"
    assert e2.clock.get("A") == 2


def test_distributed_process_send():
    """Send produces a local event and returns (event, clock_for_message)."""
    p = DistributedProcess("A")
    event, msg_clock = p.send("send_to_B")
    assert event.process_id == "A"
    assert event.name == "send_to_B"
    assert event.clock.get("A") == 1
    assert msg_clock.get("A") == 1
    assert len(p.event_log) == 1


def test_distributed_process_send_clock_is_copy():
    """The message clock returned by send should be a separate copy."""
    p = DistributedProcess("A")
    _, msg_clock = p.send("send_msg")
    # Further events at A should not affect the returned message clock
    p.local_event("later_event")
    assert msg_clock.get("A") == 1, "Message clock must be a snapshot, not a reference"
    assert p.clock.get("A") == 2


def test_distributed_process_receive():
    """Receive should merge with sender clock and increment own counter."""
    p_a = DistributedProcess("A")
    p_b = DistributedProcess("B")

    # A does a local event, then sends
    _, msg_clock = p_a.send("msg_from_A")
    # msg_clock: {A: 1}

    # B receives the message
    recv_event = p_b.receive("recv_from_A", msg_clock)
    assert recv_event.process_id == "B"
    assert recv_event.name == "recv_from_A"
    # B's clock should now be: A=1 (from merge), B=1 (incremented)
    assert p_b.clock.get("A") == 1
    assert p_b.clock.get("B") == 1
    assert recv_event.clock.get("A") == 1
    assert recv_event.clock.get("B") == 1


def test_distributed_process_receive_merges_correctly():
    """Receive should take element-wise max before incrementing."""
    p_b = DistributedProcess("B")
    p_b.local_event("local_at_B")
    # B's clock: {B: 1}

    sender_clock = VectorClock({"A": 3, "B": 0})
    p_b.receive("recv", sender_clock)
    # Merge: A=max(0,3)=3, B=max(1,0)=1
    # Increment B: A=3, B=2
    assert p_b.clock.get("A") == 3
    assert p_b.clock.get("B") == 2


# ---------------------------------------------------------------------------
# 7. Three-process scenario: A -> B -> C, verify causality chain
# ---------------------------------------------------------------------------

def test_three_process_causality_chain():
    """
    Scenario: A sends to B, B sends to C.
    The send at A should be BEFORE the receive at B,
    and the send at B should be BEFORE the receive at C.
    Transitively, the send at A should be BEFORE the receive at C.
    """
    p_a = DistributedProcess("A")
    p_b = DistributedProcess("B")
    p_c = DistributedProcess("C")

    # A does a local event, then sends to B
    p_a.local_event("a_local")
    send_a_event, msg_a_clock = p_a.send("a_sends_to_b")

    # B receives from A, does a local event, then sends to C
    recv_b_event = p_b.receive("b_recv_from_a", msg_a_clock)
    p_b.local_event("b_local")
    send_b_event, msg_b_clock = p_b.send("b_sends_to_c")

    # C receives from B
    recv_c_event = p_c.receive("c_recv_from_b", msg_b_clock)

    # Verify causality chain:
    # A's send happened before B's receive
    assert send_a_event.clock.compare(recv_b_event.clock) == CausalOrdering.BEFORE

    # B's send happened before C's receive
    assert send_b_event.clock.compare(recv_c_event.clock) == CausalOrdering.BEFORE

    # Transitive: A's send happened before C's receive
    assert send_a_event.clock.compare(recv_c_event.clock) == CausalOrdering.BEFORE


def test_three_process_clock_values():
    """Verify the actual clock values in the A -> B -> C scenario."""
    p_a = DistributedProcess("A")
    p_b = DistributedProcess("B")
    p_c = DistributedProcess("C")

    # A sends: A's clock = {A: 1}
    send_a_event, msg_a_clock = p_a.send("a_to_b")
    assert msg_a_clock.get("A") == 1

    # B receives from A: merge {A:1} with {}, then increment B
    # B's clock = {A: 1, B: 1}
    p_b.receive("b_recv", msg_a_clock)
    assert p_b.clock.get("A") == 1
    assert p_b.clock.get("B") == 1

    # B sends to C: increment B -> {A: 1, B: 2}
    _, msg_b_clock = p_b.send("b_to_c")
    assert msg_b_clock.get("A") == 1
    assert msg_b_clock.get("B") == 2

    # C receives from B: merge {A:1, B:2} with {}, then increment C
    # C's clock = {A: 1, B: 2, C: 1}
    p_c.receive("c_recv", msg_b_clock)
    assert p_c.clock.get("A") == 1
    assert p_c.clock.get("B") == 2
    assert p_c.clock.get("C") == 1


# ---------------------------------------------------------------------------
# 8. Concurrent events: two processes with no communication are concurrent
# ---------------------------------------------------------------------------

def test_concurrent_events_no_communication():
    """Two processes that never communicate have concurrent events."""
    p_a = DistributedProcess("A")
    p_b = DistributedProcess("B")

    e_a = p_a.local_event("a_does_stuff")
    e_b = p_b.local_event("b_does_stuff")

    assert e_a.clock.compare(e_b.clock) == CausalOrdering.CONCURRENT


def test_concurrent_events_after_divergence():
    """
    After A sends to B, subsequent independent events at A and B
    (without further communication) are concurrent.
    """
    p_a = DistributedProcess("A")
    p_b = DistributedProcess("B")

    _, msg_clock = p_a.send("a_to_b")
    p_b.receive("b_recv", msg_clock)

    # Now both do independent local events
    e_a = p_a.local_event("a_independent")
    e_b = p_b.local_event("b_independent")

    assert e_a.clock.compare(e_b.clock) == CausalOrdering.CONCURRENT


def test_concurrent_events_multiple_independent_processes():
    """Three processes all doing local events without communication are all pairwise concurrent."""
    p_a = DistributedProcess("A")
    p_b = DistributedProcess("B")
    p_c = DistributedProcess("C")

    e_a = p_a.local_event("work_a")
    e_b = p_b.local_event("work_b")
    e_c = p_c.local_event("work_c")

    assert e_a.clock.compare(e_b.clock) == CausalOrdering.CONCURRENT
    assert e_b.clock.compare(e_c.clock) == CausalOrdering.CONCURRENT
    assert e_a.clock.compare(e_c.clock) == CausalOrdering.CONCURRENT


# ---------------------------------------------------------------------------
# 9. CausalBroadcast: basic delivery
# ---------------------------------------------------------------------------

def test_causal_broadcast_init():
    """A new CausalBroadcast handler starts with no delivered or pending messages."""
    cb = CausalBroadcast("A", ["A", "B", "C"])
    assert cb.delivered_messages == []
    assert cb.pending_count == 0


def test_causal_broadcast_send():
    """broadcast_send increments the local clock and returns (message, clock)."""
    cb = CausalBroadcast("A", ["A", "B", "C"])
    msg, clock = cb.broadcast_send("hello")
    assert msg == "hello"
    assert clock.get("A") == 1


def test_causal_broadcast_send_increments_each_time():
    """Each call to broadcast_send increments the counter."""
    cb = CausalBroadcast("A", ["A", "B", "C"])
    _, clock1 = cb.broadcast_send("m1")
    _, clock2 = cb.broadcast_send("m2")
    assert clock1.get("A") == 1
    assert clock2.get("A") == 2


def test_causal_broadcast_simple_delivery():
    """A single message with no causal dependencies is delivered immediately."""
    cb_a = CausalBroadcast("A", ["A", "B"])
    cb_b = CausalBroadcast("B", ["A", "B"])

    msg, clock = cb_a.broadcast_send("hello")
    delivered = cb_b.receive_message("A", msg, clock)

    assert len(delivered) == 1
    assert delivered[0] == ("A", "hello")
    assert cb_b.pending_count == 0


def test_causal_broadcast_in_order_delivery():
    """Messages delivered in causal order are delivered immediately."""
    cb_a = CausalBroadcast("A", ["A", "B"])
    cb_b = CausalBroadcast("B", ["A", "B"])

    msg1, clock1 = cb_a.broadcast_send("first")
    msg2, clock2 = cb_a.broadcast_send("second")

    # Deliver in order
    d1 = cb_b.receive_message("A", msg1, clock1)
    d2 = cb_b.receive_message("A", msg2, clock2)

    assert d1 == [("A", "first")]
    assert d2 == [("A", "second")]
    assert cb_b.pending_count == 0


def test_causal_broadcast_delivered_messages_property():
    """The delivered_messages property returns all delivered messages in order."""
    cb_a = CausalBroadcast("A", ["A", "B"])
    cb_b = CausalBroadcast("B", ["A", "B"])

    msg1, clock1 = cb_a.broadcast_send("m1")
    msg2, clock2 = cb_a.broadcast_send("m2")

    cb_b.receive_message("A", msg1, clock1)
    cb_b.receive_message("A", msg2, clock2)

    assert cb_b.delivered_messages == [("A", "m1"), ("A", "m2")]


# ---------------------------------------------------------------------------
# 10. CausalBroadcast: out-of-order messages buffered until ready
# ---------------------------------------------------------------------------

def test_causal_broadcast_out_of_order_buffered():
    """
    If m2 from A arrives before m1 from A, m2 must be buffered
    because we haven't seen the message that causally precedes it.
    """
    cb_a = CausalBroadcast("A", ["A", "B"])
    cb_b = CausalBroadcast("B", ["A", "B"])

    msg1, clock1 = cb_a.broadcast_send("first")
    msg2, clock2 = cb_a.broadcast_send("second")

    # Deliver m2 first — it should be buffered (not delivered)
    d2 = cb_b.receive_message("A", msg2, clock2)
    assert d2 == [], "m2 should be buffered since m1 hasn't been delivered yet"
    assert cb_b.pending_count == 1

    # Now deliver m1 — both m1 and m2 should be delivered
    d1 = cb_b.receive_message("A", msg1, clock1)
    assert len(d1) == 2, "Both m1 and then m2 should be delivered"
    assert d1[0] == ("A", "first")
    assert d1[1] == ("A", "second")
    assert cb_b.pending_count == 0


def test_causal_broadcast_all_messages_eventually_delivered():
    """All messages are eventually delivered when dependencies are satisfied."""
    cb_a = CausalBroadcast("A", ["A", "B"])
    cb_b = CausalBroadcast("B", ["A", "B"])

    # Send three messages
    msg1, clock1 = cb_a.broadcast_send("m1")
    msg2, clock2 = cb_a.broadcast_send("m2")
    msg3, clock3 = cb_a.broadcast_send("m3")

    # Deliver in reverse order
    d3 = cb_b.receive_message("A", msg3, clock3)
    assert d3 == []
    assert cb_b.pending_count == 1

    d2 = cb_b.receive_message("A", msg2, clock2)
    assert d2 == []
    assert cb_b.pending_count == 2

    # Delivering m1 should unblock m2 and m3 in a cascade
    d1 = cb_b.receive_message("A", msg1, clock1)
    assert len(d1) == 3
    assert d1[0] == ("A", "m1")
    assert d1[1] == ("A", "m2")
    assert d1[2] == ("A", "m3")
    assert cb_b.pending_count == 0


# ---------------------------------------------------------------------------
# 11. CausalBroadcast: causal ordering across multiple senders
# ---------------------------------------------------------------------------

def test_causal_broadcast_cross_sender_dependency():
    """
    If m1 from A causally precedes m2 from B (because B received m1 before
    sending m2), then m1 MUST be delivered before m2 at C, even if m2
    arrives at C first.

    Scenario:
        A broadcasts m1
        B receives m1 from A, then broadcasts m2
        C receives m2 first, then m1

    Expected: m2 is buffered at C until m1 is delivered.
    """
    all_ids = ["A", "B", "C"]
    cb_a = CausalBroadcast("A", all_ids)
    cb_b = CausalBroadcast("B", all_ids)
    cb_c = CausalBroadcast("C", all_ids)

    # A broadcasts m1
    msg1, clock1 = cb_a.broadcast_send("m1_from_A")

    # B receives m1 from A (this updates B's causal knowledge)
    cb_b.receive_message("A", msg1, clock1)

    # B broadcasts m2 (its clock now reflects knowledge of A's m1)
    msg2, clock2 = cb_b.broadcast_send("m2_from_B")

    # C receives m2 FIRST (out of causal order)
    d_m2 = cb_c.receive_message("B", msg2, clock2)
    assert d_m2 == [], "m2 depends on m1 from A, which C hasn't seen yet"
    assert cb_c.pending_count == 1

    # C receives m1 (the dependency)
    d_m1 = cb_c.receive_message("A", msg1, clock1)
    assert len(d_m1) == 2, "Delivering m1 should unblock m2"
    assert d_m1[0] == ("A", "m1_from_A")
    assert d_m1[1] == ("B", "m2_from_B")
    assert cb_c.pending_count == 0


def test_causal_broadcast_concurrent_messages_delivered_immediately():
    """
    If two messages from different senders are causally independent
    (concurrent), they can each be delivered as soon as they arrive.
    """
    all_ids = ["A", "B", "C"]
    cb_a = CausalBroadcast("A", all_ids)
    cb_b = CausalBroadcast("B", all_ids)
    cb_c = CausalBroadcast("C", all_ids)

    # A and B independently send messages (no communication between them)
    msg_a, clock_a = cb_a.broadcast_send("from_A")
    msg_b, clock_b = cb_b.broadcast_send("from_B")

    # C can receive them in any order and deliver immediately
    d1 = cb_c.receive_message("B", msg_b, clock_b)
    assert d1 == [("B", "from_B")], "Concurrent messages should deliver immediately"

    d2 = cb_c.receive_message("A", msg_a, clock_a)
    assert d2 == [("A", "from_A")], "Concurrent messages should deliver immediately"
    assert cb_c.pending_count == 0


def test_causal_broadcast_complex_scenario():
    """
    Complex scenario with three processes and interleaved communication.

    Timeline:
        A sends m1
        B sends m2 (concurrent with m1, no knowledge of it)
        A receives m2 from B
        A sends m3 (causally after both m1 and m2)

    At C, m3 should only be delivered after both m1 and m2.
    """
    all_ids = ["A", "B", "C"]
    cb_a = CausalBroadcast("A", all_ids)
    cb_b = CausalBroadcast("B", all_ids)
    cb_c = CausalBroadcast("C", all_ids)

    # A broadcasts m1
    m1, clock_m1 = cb_a.broadcast_send("m1")

    # B independently broadcasts m2 (concurrent with m1)
    m2, clock_m2 = cb_b.broadcast_send("m2")

    # A receives m2 from B
    cb_a.receive_message("B", m2, clock_m2)

    # A broadcasts m3 (now A knows about both m1 and m2)
    m3, clock_m3 = cb_a.broadcast_send("m3")

    # C receives m3 first — should be buffered (depends on m1 from A and m2 from B)
    d = cb_c.receive_message("A", m3, clock_m3)
    assert d == [], "m3 depends on m1 and m2, which C hasn't seen"
    assert cb_c.pending_count == 1

    # C receives m1 — delivered, but m3 still waiting for m2
    d = cb_c.receive_message("A", m1, clock_m1)
    assert len(d) == 1
    assert d[0] == ("A", "m1")
    assert cb_c.pending_count == 1, "m3 still waiting for m2 from B"

    # C receives m2 — delivered, and this should also unblock m3
    d = cb_c.receive_message("B", m2, clock_m2)
    assert len(d) == 2
    assert d[0] == ("B", "m2")
    assert d[1] == ("A", "m3")
    assert cb_c.pending_count == 0


def test_causal_broadcast_total_delivery_count():
    """Verify that after all messages are processed, the total delivered count is correct."""
    all_ids = ["A", "B", "C"]
    cb_a = CausalBroadcast("A", all_ids)
    cb_b = CausalBroadcast("B", all_ids)
    cb_c = CausalBroadcast("C", all_ids)

    # A sends two messages
    m1, c1 = cb_a.broadcast_send("a1")
    m2, c2 = cb_a.broadcast_send("a2")

    # B sends one message (independent)
    m3, c3 = cb_b.broadcast_send("b1")

    # C receives all in scrambled order
    cb_c.receive_message("A", m2, c2)  # buffered (needs a1 first)
    cb_c.receive_message("B", m3, c3)  # delivered (independent)
    cb_c.receive_message("A", m1, c1)  # delivered, unblocks a2

    assert len(cb_c.delivered_messages) == 3
    assert cb_c.pending_count == 0

    # Verify causal order: a1 before a2
    delivered_msgs = [m for _, m in cb_c.delivered_messages]
    a1_idx = delivered_msgs.index("a1")
    a2_idx = delivered_msgs.index("a2")
    assert a1_idx < a2_idx, "a1 must be delivered before a2"
