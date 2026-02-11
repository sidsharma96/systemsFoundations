"""
Tests for reliable_transport.py — Reliable Transport exercise.

These tests verify that the reliable transport implementation correctly
handles sequence numbering, acknowledgment, retransmission, sliding
window, and RTT estimation. Tests progress from individual components
to full end-to-end transfers over lossy channels.

Run:
    pytest test_reliable_transport.py -v
"""

from __future__ import annotations

import time

import pytest

from reliable_transport import (
    RTTEstimator,
    ReliableTransport,
    Segment,
    SimulatedChannel,
    SlidingWindowReceiver,
    SlidingWindowSender,
)


# ===========================================================================
# RTT Estimator Tests
# ===========================================================================


class TestRTTEstimator:
    """Tests for Jacobson's RTT estimation algorithm."""

    def test_initial_rto(self) -> None:
        """RTO is initial_rto before any samples."""
        est = RTTEstimator(initial_rto=1.0)
        assert est.rto == 1.0

    def test_first_sample_sets_srtt(self) -> None:
        """First sample initializes SRTT and RTTVAR."""
        est = RTTEstimator(min_rto=0.1, max_rto=60.0)
        est.add_sample(0.1)  # 100ms RTT
        # SRTT = 0.1, RTTVAR = 0.05
        # RTO = 0.1 + 4 * 0.05 = 0.3
        assert abs(est.rto - 0.3) < 0.01

    def test_multiple_samples_converge(self) -> None:
        """RTO converges as more samples arrive."""
        est = RTTEstimator(min_rto=0.05)
        samples = [0.1, 0.12, 0.09, 0.11, 0.1, 0.1, 0.1, 0.1]
        for s in samples:
            est.add_sample(s)
        # After many similar samples, RTO should be close to the sample value
        # (RTTVAR shrinks, so RTO → SRTT)
        assert 0.1 < est.rto < 0.5

    def test_rto_clamp_minimum(self) -> None:
        """RTO should not go below min_rto."""
        est = RTTEstimator(min_rto=0.2)
        # Many tiny samples would push RTO very low
        for _ in range(20):
            est.add_sample(0.001)
        assert est.rto >= 0.2

    def test_rto_clamp_maximum(self) -> None:
        """RTO should not exceed max_rto."""
        est = RTTEstimator(max_rto=5.0)
        est.add_sample(100.0)  # Absurdly high RTT
        assert est.rto <= 5.0

    def test_backoff_doubles_rto(self) -> None:
        """Backoff should approximately double the RTO."""
        est = RTTEstimator(min_rto=0.1, max_rto=60.0)
        est.add_sample(0.1)
        rto_before = est.rto
        est.backoff()
        rto_after = est.rto
        assert rto_after > rto_before
        # After backoff, RTO should be roughly doubled
        assert rto_after >= rto_before * 1.5

    def test_backoff_respects_max_rto(self) -> None:
        """Backoff should not exceed max_rto."""
        est = RTTEstimator(max_rto=2.0)
        est.add_sample(0.5)
        for _ in range(10):
            est.backoff()
        assert est.rto <= 2.0

    def test_variable_rtt_increases_variance(self) -> None:
        """Highly variable RTT should increase RTO."""
        stable = RTTEstimator(min_rto=0.05)
        variable = RTTEstimator(min_rto=0.05)

        # Stable: consistent 100ms
        for _ in range(10):
            stable.add_sample(0.1)

        # Variable: oscillating between 50ms and 150ms
        for i in range(10):
            variable.add_sample(0.05 if i % 2 == 0 else 0.15)

        # Variable RTO should be higher (larger RTTVAR)
        assert variable.rto > stable.rto


# ===========================================================================
# Sliding Window Sender Tests
# ===========================================================================


class TestSlidingWindowSender:
    """Tests for the sliding window sender."""

    def test_send_data_splits_into_segments(self) -> None:
        """Data should be split into segment_size chunks."""
        channel = SimulatedChannel()
        sender = SlidingWindowSender(channel, window_size=4, segment_size=10)
        sender.send_data(b"A" * 25)
        # 25 bytes / 10 bytes per segment = 3 segments (10 + 10 + 5)
        assert sender.next_seq == 3

    def test_send_window_sends_up_to_window_size(self) -> None:
        """send_window should send at most window_size segments."""
        channel = SimulatedChannel()
        sender = SlidingWindowSender(channel, window_size=2, segment_size=10)
        sender.send_data(b"A" * 50)  # 5 segments
        sent = sender.send_window()
        assert sent == 2  # Only 2 (window size)

    def test_send_window_does_not_resend(self) -> None:
        """Calling send_window twice should not resend already-sent segments."""
        channel = SimulatedChannel()
        sender = SlidingWindowSender(channel, window_size=4, segment_size=10)
        sender.send_data(b"A" * 30)  # 3 segments
        first = sender.send_window()
        second = sender.send_window()
        assert first == 3
        assert second == 0  # Nothing new to send

    def test_ack_advances_window(self) -> None:
        """ACK should advance send_base and allow sending new segments."""
        channel = SimulatedChannel()
        sender = SlidingWindowSender(channel, window_size=2, segment_size=10)
        sender.send_data(b"A" * 50)  # 5 segments
        sender.send_window()
        assert sender.send_base == 0

        # ACK covers first segment
        ack = Segment(ack_num=1, is_ack=True, timestamp=time.monotonic())
        sender.handle_ack(ack)
        assert sender.send_base == 1

    def test_cumulative_ack(self) -> None:
        """A single ACK can acknowledge multiple segments."""
        channel = SimulatedChannel()
        sender = SlidingWindowSender(channel, window_size=4, segment_size=10)
        sender.send_data(b"A" * 40)  # 4 segments
        sender.send_window()

        # ACK covers first 3 segments at once
        ack = Segment(ack_num=3, is_ack=True, timestamp=time.monotonic())
        sender.handle_ack(ack)
        assert sender.send_base == 3

    def test_is_complete_when_all_acked(self) -> None:
        """is_complete should be True only when all data is acknowledged."""
        channel = SimulatedChannel()
        sender = SlidingWindowSender(channel, window_size=4, segment_size=10)
        sender.send_data(b"A" * 20)  # 2 segments
        assert not sender.is_complete

        sender.send_window()
        assert not sender.is_complete

        ack = Segment(ack_num=2, is_ack=True, timestamp=time.monotonic())
        sender.handle_ack(ack)
        assert sender.is_complete

    def test_is_complete_before_any_data(self) -> None:
        """is_complete should be True if no data has been buffered."""
        channel = SimulatedChannel()
        sender = SlidingWindowSender(channel, window_size=4, segment_size=10)
        assert sender.is_complete


# ===========================================================================
# Sliding Window Receiver Tests
# ===========================================================================


class TestSlidingWindowReceiver:
    """Tests for the sliding window receiver."""

    def test_in_order_delivery(self) -> None:
        """Segments arriving in order should be delivered immediately."""
        ack_channel = SimulatedChannel()
        receiver = SlidingWindowReceiver(ack_channel)

        receiver.receive_segment(Segment(seq_num=0, payload=b"Hello"))
        receiver.receive_segment(Segment(seq_num=1, payload=b" World"))

        assert receiver.delivered_data == b"Hello World"
        assert receiver.expected_seq == 2

    def test_out_of_order_buffering(self) -> None:
        """Out-of-order segments should be buffered, not delivered."""
        ack_channel = SimulatedChannel()
        receiver = SlidingWindowReceiver(ack_channel)

        # Receive segment 1 before segment 0
        receiver.receive_segment(Segment(seq_num=1, payload=b" World"))
        assert receiver.delivered_data == b""  # Not delivered yet
        assert receiver.expected_seq == 0

        # Now receive segment 0 — both should be delivered
        receiver.receive_segment(Segment(seq_num=0, payload=b"Hello"))
        assert receiver.delivered_data == b"Hello World"
        assert receiver.expected_seq == 2

    def test_duplicate_segment_ignored(self) -> None:
        """Duplicate segments should not cause double delivery."""
        ack_channel = SimulatedChannel()
        receiver = SlidingWindowReceiver(ack_channel)

        receiver.receive_segment(Segment(seq_num=0, payload=b"Hello"))
        receiver.receive_segment(Segment(seq_num=0, payload=b"Hello"))  # Duplicate

        assert receiver.delivered_data == b"Hello"
        assert receiver.expected_seq == 1

    def test_sends_cumulative_ack(self) -> None:
        """Receiver should send ACK with next expected sequence number."""
        ack_channel = SimulatedChannel()
        receiver = SlidingWindowReceiver(ack_channel)

        receiver.receive_segment(Segment(seq_num=0, payload=b"A"))
        acks = ack_channel.drain()
        assert len(acks) == 1
        assert acks[0].ack_num == 1
        assert acks[0].is_ack is True

    def test_duplicate_ack_on_gap(self) -> None:
        """Receiving out-of-order should send duplicate ACK for expected seq."""
        ack_channel = SimulatedChannel()
        receiver = SlidingWindowReceiver(ack_channel)

        receiver.receive_segment(Segment(seq_num=0, payload=b"A"))
        receiver.receive_segment(Segment(seq_num=2, payload=b"C"))  # Gap at 1

        acks = ack_channel.drain()
        assert len(acks) == 2
        assert acks[0].ack_num == 1  # After receiving seq=0
        assert acks[1].ack_num == 1  # Duplicate ACK — still waiting for seq=1

    def test_buffered_segments_delivered_when_gap_filled(self) -> None:
        """Multiple buffered segments should be delivered when the gap is filled."""
        ack_channel = SimulatedChannel()
        receiver = SlidingWindowReceiver(ack_channel)

        # Receive 2, 3, 4 (all out of order)
        receiver.receive_segment(Segment(seq_num=2, payload=b"C"))
        receiver.receive_segment(Segment(seq_num=3, payload=b"D"))
        receiver.receive_segment(Segment(seq_num=4, payload=b"E"))

        assert receiver.delivered_data == b""

        # Receive 0 and 1 — should deliver 0,1,2,3,4
        receiver.receive_segment(Segment(seq_num=0, payload=b"A"))
        receiver.receive_segment(Segment(seq_num=1, payload=b"B"))

        assert receiver.delivered_data == b"ABCDE"
        assert receiver.expected_seq == 5


# ===========================================================================
# End-to-End Transfer Tests
# ===========================================================================


class TestReliableTransport:
    """End-to-end tests for reliable data transfer."""

    def test_transfer_no_loss(self) -> None:
        """Transfer should work perfectly with no packet loss."""
        forward = SimulatedChannel(drop_rate=0.0, seed=42)
        reverse = SimulatedChannel(drop_rate=0.0, seed=43)
        transport = ReliableTransport(
            forward, reverse, window_size=4, segment_size=10
        )

        data = b"Hello, reliable transport!"
        received = transport.transfer(data)
        assert received == data

    def test_transfer_small_data(self) -> None:
        """Transfer a single segment's worth of data."""
        forward = SimulatedChannel(drop_rate=0.0, seed=42)
        reverse = SimulatedChannel(drop_rate=0.0, seed=43)
        transport = ReliableTransport(
            forward, reverse, window_size=4, segment_size=1024
        )

        data = b"Hi"
        received = transport.transfer(data)
        assert received == data

    def test_transfer_exact_segment_boundary(self) -> None:
        """Data that exactly fills segments should transfer correctly."""
        forward = SimulatedChannel(drop_rate=0.0, seed=42)
        reverse = SimulatedChannel(drop_rate=0.0, seed=43)
        transport = ReliableTransport(
            forward, reverse, window_size=4, segment_size=10
        )

        data = b"A" * 30  # Exactly 3 segments of 10 bytes
        received = transport.transfer(data)
        assert received == data

    def test_transfer_larger_than_window(self) -> None:
        """Data requiring more segments than the window should work."""
        forward = SimulatedChannel(drop_rate=0.0, seed=42)
        reverse = SimulatedChannel(drop_rate=0.0, seed=43)
        transport = ReliableTransport(
            forward, reverse, window_size=2, segment_size=10
        )

        data = b"X" * 100  # 10 segments, window of 2
        received = transport.transfer(data)
        assert received == data

    def test_transfer_with_moderate_loss(self) -> None:
        """Transfer should succeed despite moderate packet loss (10%)."""
        forward = SimulatedChannel(drop_rate=0.1, seed=42)
        reverse = SimulatedChannel(drop_rate=0.1, seed=43)
        transport = ReliableTransport(
            forward, reverse, window_size=4, segment_size=10
        )

        data = b"Reliable delivery despite loss!" * 3
        received = transport.transfer(data, max_iterations=50000)
        assert received == data

    def test_transfer_with_high_loss(self) -> None:
        """Transfer should succeed despite high packet loss (30%)."""
        forward = SimulatedChannel(drop_rate=0.3, seed=100)
        reverse = SimulatedChannel(drop_rate=0.3, seed=101)
        transport = ReliableTransport(
            forward, reverse, window_size=4, segment_size=10
        )

        data = b"Even with 30% loss, data arrives!"
        received = transport.transfer(data, max_iterations=100000)
        assert received == data

    def test_retransmission_count_increases_with_loss(self) -> None:
        """Higher loss should result in more retransmissions."""
        # No loss
        fwd0 = SimulatedChannel(drop_rate=0.0, seed=42)
        rev0 = SimulatedChannel(drop_rate=0.0, seed=43)
        t0 = ReliableTransport(fwd0, rev0, window_size=4, segment_size=10)
        t0.transfer(b"A" * 50)

        # Some loss
        fwd1 = SimulatedChannel(drop_rate=0.2, seed=42)
        rev1 = SimulatedChannel(drop_rate=0.2, seed=43)
        t1 = ReliableTransport(fwd1, rev1, window_size=4, segment_size=10)
        t1.transfer(b"A" * 50, max_iterations=50000)

        assert t1.sender.retransmit_count >= t0.sender.retransmit_count

    def test_window_size_affects_throughput(self) -> None:
        """Larger window should send more segments per iteration cycle."""
        data = b"A" * 100  # 10 segments of 10 bytes

        # Small window
        fwd1 = SimulatedChannel(drop_rate=0.0, seed=42)
        rev1 = SimulatedChannel(drop_rate=0.0, seed=43)
        sender1 = SlidingWindowSender(fwd1, window_size=1, segment_size=10)
        sender1.send_data(data)
        sent1 = sender1.send_window()

        # Large window
        fwd2 = SimulatedChannel(drop_rate=0.0, seed=42)
        rev2 = SimulatedChannel(drop_rate=0.0, seed=43)
        sender2 = SlidingWindowSender(fwd2, window_size=8, segment_size=10)
        sender2.send_data(data)
        sent2 = sender2.send_window()

        assert sent1 == 1
        assert sent2 == 8

    def test_empty_data(self) -> None:
        """Transferring empty data should succeed immediately."""
        forward = SimulatedChannel(drop_rate=0.0, seed=42)
        reverse = SimulatedChannel(drop_rate=0.0, seed=43)
        transport = ReliableTransport(forward, reverse)

        received = transport.transfer(b"")
        assert received == b""

    def test_timeout_on_stuck_transfer(self) -> None:
        """Transfer should raise TimeoutError if it can't complete."""
        # 100% loss — nothing gets through
        forward = SimulatedChannel(drop_rate=1.0, seed=42)
        reverse = SimulatedChannel(drop_rate=1.0, seed=43)
        transport = ReliableTransport(forward, reverse)

        with pytest.raises(TimeoutError):
            transport.transfer(b"This will never arrive", max_iterations=100)
