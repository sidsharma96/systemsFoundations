"""
Reliable Transport — Build a reliable transport protocol on simulated UDP.

Implement the core mechanisms that TCP uses to provide reliability on top of
an unreliable network: sequence numbers, acknowledgments, retransmission
with adaptive timeout, and a sliding window for throughput.

The exercise uses a simulated unreliable channel (SimulatedChannel) that
drops, delays, and reorders packets — just like real networks. Your job is
to build a ReliableTransport layer on top of it.

System design connection:
    This is what QUIC does on top of UDP — but QUIC adds independent stream
    management (no head-of-line blocking), TLS integration, and connection
    migration. Understanding reliable transport from the ground up helps you
    reason about message delivery guarantees in distributed systems:
    at-most-once (UDP), at-least-once (TCP retransmission), and exactly-once
    (application-level deduplication on top of at-least-once).

Run tests:
    pytest test_reliable_transport.py -v
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable


# ---------------------------------------------------------------------------
# Simulated unreliable network (provided — do NOT modify)
# ---------------------------------------------------------------------------


@dataclass
class Segment:
    """A transport-layer segment sent over the simulated channel.

    Attributes:
        seq_num: Sequence number of this segment.
        ack_num: Acknowledgment number (next expected byte from the other side).
        payload: Application data bytes carried by this segment.
        is_ack: True if this segment is an ACK (no payload).
        timestamp: Time the segment was created (for RTT estimation).
    """

    seq_num: int = 0
    ack_num: int = 0
    payload: bytes = b""
    is_ack: bool = False
    timestamp: float = 0.0


class SimulatedChannel:
    """An unreliable channel that drops, delays, and reorders segments.

    Simulates real network conditions. Configured with a drop rate and
    delay range. Segments are queued and can be retrieved in order of
    arrival (which may differ from send order due to delays).

    Args:
        drop_rate: Probability of dropping a segment (0.0 to 1.0).
        min_delay: Minimum one-way delay in seconds.
        max_delay: Maximum one-way delay in seconds.
        seed: Random seed for reproducibility.
    """

    def __init__(
        self,
        drop_rate: float = 0.0,
        min_delay: float = 0.0,
        max_delay: float = 0.0,
        seed: int | None = None,
    ) -> None:
        self._drop_rate = drop_rate
        self._min_delay = min_delay
        self._max_delay = max_delay
        self._rng = random.Random(seed)
        self._queue: list[tuple[float, Segment]] = []  # (available_at, segment)
        self._dropped_count = 0
        self._sent_count = 0

    def send(self, segment: Segment) -> None:
        """Send a segment through the channel.

        The segment may be dropped (based on drop_rate) or delayed (based
        on min/max delay). Dropped segments disappear silently — the sender
        gets no notification, just like real networks.
        """
        self._sent_count += 1
        if self._rng.random() < self._drop_rate:
            self._dropped_count += 1
            return  # Dropped — no notification
        delay = self._rng.uniform(self._min_delay, self._max_delay)
        available_at = time.monotonic() + delay
        self._queue.append((available_at, segment))

    def receive(self) -> Segment | None:
        """Receive the next available segment, or None if nothing is ready.

        Returns segments that have passed their delay period. May return
        segments out of send order (simulating network reordering).
        """
        now = time.monotonic()
        # Find segments that are ready
        ready = [(t, s) for t, s in self._queue if t <= now]
        if not ready:
            return None
        # Return the one with earliest available time
        ready.sort(key=lambda x: x[0])
        chosen = ready[0]
        self._queue.remove(chosen)
        return chosen[1]

    def receive_all(self) -> list[Segment]:
        """Receive all currently available segments."""
        now = time.monotonic()
        ready = [(t, s) for t, s in self._queue if t <= now]
        ready.sort(key=lambda x: x[0])
        for item in ready:
            self._queue.remove(item)
        return [s for _, s in ready]

    def drain(self) -> list[Segment]:
        """Force-receive all segments regardless of delay (for testing)."""
        segments = [s for _, s in sorted(self._queue, key=lambda x: x[0])]
        self._queue.clear()
        return segments

    @property
    def dropped_count(self) -> int:
        return self._dropped_count

    @property
    def sent_count(self) -> int:
        return self._sent_count


# ---------------------------------------------------------------------------
# RTT Estimator (your implementation)
# ---------------------------------------------------------------------------


class RTTEstimator:
    """Estimates round-trip time using Jacobson's algorithm.

    Maintains a smoothed RTT (SRTT) and RTT variance (RTTVAR) to compute
    a retransmission timeout (RTO) that adapts to network conditions.

    The algorithm (from RFC 6298):
        On first sample:
            SRTT = sample
            RTTVAR = sample / 2
        On subsequent samples:
            RTTVAR = (1 - beta) * RTTVAR + beta * |SRTT - sample|
            SRTT = (1 - alpha) * SRTT + alpha * sample
        Where alpha = 0.125, beta = 0.25

        RTO = SRTT + 4 * RTTVAR
        RTO is clamped to [min_rto, max_rto].

    Args:
        min_rto: Minimum RTO in seconds.
        max_rto: Maximum RTO in seconds.
        initial_rto: Initial RTO before any samples.
    """

    def __init__(
        self,
        min_rto: float = 0.2,
        max_rto: float = 60.0,
        initial_rto: float = 1.0,
    ) -> None:
        self._min_rto = min_rto
        self._max_rto = max_rto
        self._initial_rto = initial_rto
        self._srtt: float | None = None
        self._rttvar: float | None = None
        self._has_samples = False

    def add_sample(self, rtt: float) -> None:
        """Record a new RTT measurement.

        Updates SRTT and RTTVAR using Jacobson's algorithm.

        Args:
            rtt: Measured round-trip time in seconds (must be positive).

        HINT: Check if this is the first sample. If so, initialize SRTT
        and RTTVAR. Otherwise, update using the exponential moving average
        formulas with alpha=0.125 and beta=0.25.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def rto(self) -> float:
        """Current retransmission timeout in seconds.

        Returns initial_rto if no samples have been recorded.
        Otherwise returns SRTT + 4 * RTTVAR, clamped to [min_rto, max_rto].

        HINT: Don't forget to clamp the result.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def backoff(self) -> None:
        """Double the RTO for exponential backoff on retransmission timeout.

        Called when a retransmission timer expires. Doubles the effective
        RTO (by doubling SRTT) up to max_rto.

        HINT: The simplest approach is to double SRTT (which doubles RTO).
        If no samples yet, double initial_rto.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


# ---------------------------------------------------------------------------
# Sliding Window Sender (your implementation)
# ---------------------------------------------------------------------------


class SlidingWindowSender:
    """Sends data using a sliding window protocol with retransmission.

    Breaks data into fixed-size segments, assigns sequence numbers, and
    sends segments within a configurable window. Handles ACKs to advance
    the window and retransmits segments that time out.

    Args:
        channel: The unreliable channel to send data through.
        window_size: Maximum number of unacknowledged segments in flight.
        segment_size: Maximum payload bytes per segment.
    """

    def __init__(
        self,
        channel: SimulatedChannel,
        window_size: int = 4,
        segment_size: int = 1024,
    ) -> None:
        self._channel = channel
        self._window_size = window_size
        self._segment_size = segment_size
        self._rtt_estimator = RTTEstimator()

        # Sender state — you may add more fields as needed
        self._send_base: int = 0       # Oldest unacknowledged sequence number
        self._next_seq: int = 0        # Next sequence number to use
        self._buffer: dict[int, bytes] = {}  # seq_num → payload
        self._send_times: dict[int, float] = {}  # seq_num → send timestamp
        self._retransmit_count: int = 0

    def send_data(self, data: bytes) -> None:
        """Buffer data for reliable delivery.

        Splits data into segment_size chunks and assigns sequential
        sequence numbers starting from current next_seq.

        Args:
            data: Application data to send reliably.

        HINT: Split data into chunks of segment_size. Assign each chunk
        a sequence number (0, 1, 2, ...). Store in the buffer.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def send_window(self) -> int:
        """Send all segments within the current window that haven't been sent.

        Sends segments with sequence numbers from send_base to
        send_base + window_size - 1, but only if they haven't been sent
        yet (no entry in send_times) or need retransmission.

        Returns:
            Number of segments sent in this call.

        HINT: Iterate from send_base to min(send_base + window_size, next_seq).
        For each unsent segment, create a Segment with the payload and
        send it through the channel. Record the send time.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def handle_ack(self, ack: Segment) -> None:
        """Process an acknowledgment from the receiver.

        Advances the window base if the ACK covers new data. Updates
        the RTT estimate using the ACK's timestamp.

        Args:
            ack: An acknowledgment segment with ack_num set to the next
                expected sequence number.

        HINT: If ack_num > send_base, advance send_base to ack_num.
        Remove acknowledged segments from the buffer and send_times.
        Use the time difference between now and the original send time
        to feed the RTT estimator.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def retransmit_expired(self) -> int:
        """Retransmit segments whose retransmission timer has expired.

        For each in-flight segment (in send_times), check if the elapsed
        time since sending exceeds the current RTO. If so, retransmit
        the segment and apply exponential backoff to the RTO.

        Returns:
            Number of segments retransmitted.

        HINT: Check each segment in the window. If time.monotonic() -
        send_times[seq] > rto, resend the segment and update send_time.
        Call rtt_estimator.backoff() on each retransmission.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def is_complete(self) -> bool:
        """True if all data has been sent and acknowledged.

        HINT: Complete when send_base >= next_seq and the buffer is empty.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def send_base(self) -> int:
        return self._send_base

    @property
    def next_seq(self) -> int:
        return self._next_seq

    @property
    def retransmit_count(self) -> int:
        return self._retransmit_count

    @property
    def rto(self) -> float:
        return self._rtt_estimator.rto


# ---------------------------------------------------------------------------
# Sliding Window Receiver (your implementation)
# ---------------------------------------------------------------------------


class SlidingWindowReceiver:
    """Receives segments and sends cumulative ACKs.

    Buffers out-of-order segments and delivers data in order to the
    application. Sends cumulative ACKs indicating the next expected
    sequence number.

    Args:
        channel: The unreliable channel to send ACKs through.
    """

    def __init__(self, channel: SimulatedChannel) -> None:
        self._channel = channel
        self._expected_seq: int = 0  # Next expected sequence number
        self._buffer: dict[int, bytes] = {}  # Out-of-order buffer
        self._delivered: bytearray = bytearray()  # In-order delivered data

    def receive_segment(self, segment: Segment) -> None:
        """Process a received data segment.

        If the segment is the next expected one, deliver it (and any
        buffered consecutive segments) and send a cumulative ACK.
        If the segment is out of order but within a reasonable range,
        buffer it and send a duplicate ACK for the current expected seq.

        Args:
            segment: A data segment (not an ACK).

        HINT: If segment.seq_num == expected_seq, append its payload to
        delivered data and advance expected_seq. Then check the buffer
        for consecutive segments. Always send an ACK with ack_num =
        expected_seq (cumulative ACK).
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def delivered_data(self) -> bytes:
        """All data delivered in order so far."""
        return bytes(self._delivered)

    @property
    def expected_seq(self) -> int:
        return self._expected_seq


# ---------------------------------------------------------------------------
# Reliable Transport (top-level orchestrator)
# ---------------------------------------------------------------------------


class ReliableTransport:
    """Orchestrates reliable data transfer using sender and receiver.

    Provides a simple API to reliably transfer data over an unreliable
    channel. Runs a send/receive loop until all data is acknowledged.

    Args:
        forward_channel: Channel from sender to receiver (data segments).
        reverse_channel: Channel from receiver to sender (ACKs).
        window_size: Sliding window size in segments.
        segment_size: Maximum payload per segment.
    """

    def __init__(
        self,
        forward_channel: SimulatedChannel,
        reverse_channel: SimulatedChannel,
        window_size: int = 4,
        segment_size: int = 1024,
    ) -> None:
        self._forward = forward_channel
        self._reverse = reverse_channel
        self._sender = SlidingWindowSender(
            forward_channel, window_size=window_size, segment_size=segment_size
        )
        self._receiver = SlidingWindowReceiver(reverse_channel)

    def transfer(self, data: bytes, max_iterations: int = 10000) -> bytes:
        """Reliably transfer data from sender to receiver.

        Runs a loop that:
          1. Sends segments within the window
          2. Checks for received data segments and processes them
          3. Checks for received ACKs and processes them
          4. Retransmits expired segments
          5. Repeats until all data is acknowledged or max_iterations reached

        Args:
            data: The application data to transfer.
            max_iterations: Safety limit to prevent infinite loops.

        Returns:
            The data as received by the receiver (should match input).

        Raises:
            TimeoutError: If transfer doesn't complete within max_iterations.

        HINT: This is the main event loop. Buffer data via sender.send_data(),
        then loop: send_window(), check for segments (forward channel →
        receiver), check for ACKs (reverse channel → sender), retransmit
        expired segments. Stop when sender.is_complete.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def sender(self) -> SlidingWindowSender:
        return self._sender

    @property
    def receiver(self) -> SlidingWindowReceiver:
        return self._receiver
