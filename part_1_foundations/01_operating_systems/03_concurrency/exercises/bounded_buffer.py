"""
Bounded Buffer (Producer-Consumer Queue) with Backpressure and Monitoring

Build a thread-safe bounded buffer that supports:
- Blocking put() when the buffer is full (backpressure)
- Blocking get() when the buffer is empty
- Monitoring: queue depth over time, producer wait time, consumer idle time
- Graceful shutdown signaling

System Design Connection:
    Kafka partitions are essentially distributed bounded buffers. Your backpressure
    mechanism here is analogous to Kafka's `max.block.ms` on producers. When a Kafka
    partition is full (or the broker is slow), producers block — exactly this buffer's
    behavior. Understanding backpressure at the primitive level helps you reason about
    flow control in any queuing system: message brokers (Kafka, RabbitMQ), thread pools
    (Java's ThreadPoolExecutor with bounded queue), and streaming systems (Flink
    backpressure).

Implementation Notes:
    - Use threading.Lock and threading.Condition for synchronization
    - The buffer itself can be a collections.deque or a list used as a circular buffer
    - Monitoring should be non-intrusive (don't hold locks while recording metrics)
    - Think about what happens during shutdown: producers and consumers may be blocked
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


@dataclass
class BufferMetrics:
    """Snapshot of buffer monitoring metrics.

    Attributes:
        total_items_produced: Total number of items successfully put into the buffer.
        total_items_consumed: Total number of items successfully taken from the buffer.
        total_producer_wait_time: Cumulative seconds producers spent blocked waiting
            for space in the buffer.
        total_consumer_wait_time: Cumulative seconds consumers spent blocked waiting
            for items in the buffer.
        depth_samples: List of (timestamp, queue_depth) tuples recorded over time.
            Each sample records the buffer's depth at a point in time.
    """

    total_items_produced: int = 0
    total_items_consumed: int = 0
    total_producer_wait_time: float = 0.0
    total_consumer_wait_time: float = 0.0
    depth_samples: list[tuple[float, int]] = field(default_factory=list)


class BoundedBuffer:
    """A thread-safe bounded buffer with backpressure and monitoring.

    The buffer has a fixed capacity. When full, put() blocks until space is available.
    When empty, get() blocks until an item is available. Supports timeout on both
    operations and graceful shutdown.

    Args:
        capacity: Maximum number of items the buffer can hold. Must be > 0.

    Example usage:
        buffer = BoundedBuffer(capacity=10)

        # Producer thread
        buffer.put("item1")

        # Consumer thread
        item = buffer.get()

        # Check metrics
        metrics = buffer.get_metrics()
        print(f"Produced: {metrics.total_items_produced}")

    HINT: Use a threading.Condition that wraps a threading.Lock. The Condition
    provides wait/notify semantics. You need two conditions conceptually (not_full
    and not_empty), but you can use a single Condition and notify_all() — or use
    two Conditions sharing the same underlying lock.
    """

    def __init__(self, capacity: int) -> None:
        """Initialize the bounded buffer.

        Args:
            capacity: Maximum number of items. Must be positive.

        Raises:
            ValueError: If capacity <= 0.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def put(self, item: object, timeout: float | None = None) -> bool:
        """Add an item to the buffer, blocking if full.

        If the buffer is at capacity, the calling thread blocks until space becomes
        available or the timeout expires.

        Args:
            item: The item to add to the buffer.
            timeout: Maximum seconds to wait. None means wait forever.
                     0 means non-blocking (try once, fail if full).

        Returns:
            True if the item was successfully added, False if the timeout expired
            or the buffer has been shut down.

        HINT: Acquire the lock, check if buffer is full in a while loop (not if —
        spurious wakeups are real). If full, wait on the not_full condition with
        the timeout. After adding, notify the not_empty condition. Track the wait
        time for metrics.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get(self, timeout: float | None = None) -> tuple[bool, object | None]:
        """Remove and return an item from the buffer, blocking if empty.

        If the buffer is empty, the calling thread blocks until an item becomes
        available or the timeout expires.

        Args:
            timeout: Maximum seconds to wait. None means wait forever.
                     0 means non-blocking (try once, fail if empty).

        Returns:
            A tuple of (success, item). success is True if an item was retrieved,
            False if the timeout expired or the buffer has been shut down.
            item is the retrieved item or None if unsuccessful.

        HINT: Mirror the put() logic — acquire lock, while-loop check for empty,
        wait on not_empty condition, notify not_full after removing. Track the
        wait time for metrics.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def shutdown(self) -> None:
        """Signal all waiting producers and consumers to stop.

        After shutdown, put() and get() should return False for any currently
        blocked or future callers. Items already in the buffer can still be
        drained by get() calls.

        HINT: Set a shutdown flag and notify_all() on both conditions so all
        blocked threads wake up and see the flag.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def size(self) -> int:
        """Return the current number of items in the buffer (thread-safe)."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def is_empty(self) -> bool:
        """Return True if the buffer is empty (thread-safe)."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def is_full(self) -> bool:
        """Return True if the buffer is at capacity (thread-safe)."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_metrics(self) -> BufferMetrics:
        """Return a snapshot of the current monitoring metrics.

        This should be safe to call from any thread at any time.

        Returns:
            A BufferMetrics instance with current values.

        HINT: You need to protect metric updates with the same lock (or a
        separate metrics lock). Return a copy/snapshot, not a mutable reference.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def sample_depth(self) -> None:
        """Record the current queue depth with a timestamp.

        Call this periodically from a monitoring thread to track buffer depth
        over time. Appends a (time.time(), current_depth) tuple to the metrics.

        HINT: This should be quick — just read the current size under the lock
        and append to the depth_samples list.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def run_producer_consumer(
    buffer: BoundedBuffer,
    num_producers: int,
    num_consumers: int,
    items_per_producer: int,
    produce_delay: float = 0.0,
    consume_delay: float = 0.0,
) -> BufferMetrics:
    """Run a producer-consumer workload and return metrics.

    Spawns producer and consumer threads. Each producer puts `items_per_producer`
    items into the buffer (with optional delay between puts). Each consumer
    continuously gets items until the buffer is shut down.

    After all producers finish, the function waits for the buffer to drain,
    then calls shutdown() and waits for all consumers to finish.

    Args:
        buffer: The BoundedBuffer to use.
        num_producers: Number of producer threads to spawn.
        num_consumers: Number of consumer threads to spawn.
        items_per_producer: How many items each producer will put.
        produce_delay: Seconds to sleep between each put (simulates slow producer).
        consume_delay: Seconds to sleep between each get (simulates slow consumer).

    Returns:
        The final BufferMetrics after all threads have completed.

    HINT: Use a threading.Barrier or simple counter to detect when all producers
    are done. Then wait for the buffer to drain (size == 0) before shutting down.
    Consumers should loop on get() until it returns (False, None) indicating shutdown.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
