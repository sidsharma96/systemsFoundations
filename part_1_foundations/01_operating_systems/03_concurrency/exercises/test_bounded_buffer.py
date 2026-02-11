"""
Tests for BoundedBuffer — Producer-Consumer Queue with Backpressure.

These tests define the specification. The learner implements bounded_buffer.py
to pass these tests.

Run with: pytest test_bounded_buffer.py -v
"""

from __future__ import annotations

import threading
import time

import pytest

from bounded_buffer import BoundedBuffer, BufferMetrics, run_producer_consumer


# ---------------------------------------------------------------------------
# Basic construction and properties
# ---------------------------------------------------------------------------


class TestConstruction:
    def test_creates_with_valid_capacity(self) -> None:
        buf = BoundedBuffer(capacity=5)
        assert buf.size == 0
        assert buf.is_empty is True
        assert buf.is_full is False

    def test_rejects_zero_capacity(self) -> None:
        with pytest.raises(ValueError):
            BoundedBuffer(capacity=0)

    def test_rejects_negative_capacity(self) -> None:
        with pytest.raises(ValueError):
            BoundedBuffer(capacity=-1)

    def test_capacity_one(self) -> None:
        buf = BoundedBuffer(capacity=1)
        assert buf.is_empty is True
        assert buf.is_full is False


# ---------------------------------------------------------------------------
# Single-threaded put/get
# ---------------------------------------------------------------------------


class TestSingleThread:
    def test_put_and_get_single_item(self) -> None:
        buf = BoundedBuffer(capacity=5)
        assert buf.put("hello") is True
        assert buf.size == 1
        success, item = buf.get()
        assert success is True
        assert item == "hello"
        assert buf.size == 0

    def test_fifo_ordering(self) -> None:
        buf = BoundedBuffer(capacity=10)
        for i in range(5):
            buf.put(i)
        for i in range(5):
            success, item = buf.get()
            assert success is True
            assert item == i

    def test_full_buffer(self) -> None:
        buf = BoundedBuffer(capacity=3)
        assert buf.put("a") is True
        assert buf.put("b") is True
        assert buf.put("c") is True
        assert buf.is_full is True
        assert buf.size == 3

    def test_put_returns_false_on_full_with_zero_timeout(self) -> None:
        buf = BoundedBuffer(capacity=1)
        buf.put("a")
        result = buf.put("b", timeout=0)
        assert result is False
        assert buf.size == 1

    def test_get_returns_false_on_empty_with_zero_timeout(self) -> None:
        buf = BoundedBuffer(capacity=5)
        success, item = buf.get(timeout=0)
        assert success is False
        assert item is None

    def test_put_get_cycle_at_capacity(self) -> None:
        """Fill buffer to capacity, drain it, fill again."""
        buf = BoundedBuffer(capacity=3)
        for _ in range(3):
            for i in range(3):
                assert buf.put(i) is True
            assert buf.is_full is True
            for i in range(3):
                success, item = buf.get()
                assert success is True
                assert item == i
            assert buf.is_empty is True

    def test_various_item_types(self) -> None:
        buf = BoundedBuffer(capacity=5)
        items = [42, "string", 3.14, None, {"key": "value"}]
        for item in items:
            buf.put(item)
        for item in items:
            success, got = buf.get()
            assert success is True
            assert got == item


# ---------------------------------------------------------------------------
# Timeout behavior
# ---------------------------------------------------------------------------


class TestTimeout:
    def test_put_blocks_until_timeout(self) -> None:
        buf = BoundedBuffer(capacity=1)
        buf.put("fill")
        start = time.monotonic()
        result = buf.put("overflow", timeout=0.1)
        elapsed = time.monotonic() - start
        assert result is False
        assert elapsed >= 0.08  # Allow small tolerance

    def test_get_blocks_until_timeout(self) -> None:
        buf = BoundedBuffer(capacity=5)
        start = time.monotonic()
        success, item = buf.get(timeout=0.1)
        elapsed = time.monotonic() - start
        assert success is False
        assert item is None
        assert elapsed >= 0.08

    def test_put_unblocks_when_space_available(self) -> None:
        buf = BoundedBuffer(capacity=1)
        buf.put("fill")
        result_holder: list[bool] = []

        def producer() -> None:
            result = buf.put("item2", timeout=2.0)
            result_holder.append(result)

        t = threading.Thread(target=producer)
        t.start()
        time.sleep(0.05)
        buf.get()  # Free up space
        t.join(timeout=2.0)
        assert len(result_holder) == 1
        assert result_holder[0] is True

    def test_get_unblocks_when_item_available(self) -> None:
        buf = BoundedBuffer(capacity=5)
        result_holder: list[tuple[bool, object | None]] = []

        def consumer() -> None:
            result = buf.get(timeout=2.0)
            result_holder.append(result)

        t = threading.Thread(target=consumer)
        t.start()
        time.sleep(0.05)
        buf.put("hello")
        t.join(timeout=2.0)
        assert len(result_holder) == 1
        assert result_holder[0] == (True, "hello")


# ---------------------------------------------------------------------------
# Multi-threaded correctness
# ---------------------------------------------------------------------------


class TestMultiThreaded:
    def test_concurrent_producers_and_consumers(self) -> None:
        """Multiple producers and consumers — no items lost or duplicated."""
        buf = BoundedBuffer(capacity=10)
        num_producers = 4
        num_consumers = 4
        items_per_producer = 250
        total_items = num_producers * items_per_producer
        produced: list[int] = []
        consumed: list[int] = []
        produced_lock = threading.Lock()
        consumed_lock = threading.Lock()

        def producer(pid: int) -> None:
            for i in range(items_per_producer):
                item = pid * items_per_producer + i
                buf.put(item)
                with produced_lock:
                    produced.append(item)

        def consumer() -> None:
            while True:
                success, item = buf.get(timeout=1.0)
                if not success:
                    break
                with consumed_lock:
                    consumed.append(item)

        producers = [threading.Thread(target=producer, args=(i,)) for i in range(num_producers)]
        consumers = [threading.Thread(target=consumer) for _ in range(num_consumers)]

        for c in consumers:
            c.start()
        for p in producers:
            p.start()
        for p in producers:
            p.join()

        # Wait for buffer to drain
        while buf.size > 0:
            time.sleep(0.01)
        time.sleep(0.1)

        buf.shutdown()
        for c in consumers:
            c.join(timeout=5.0)

        assert sorted(consumed) == sorted(produced)
        assert len(consumed) == total_items

    def test_no_lost_items_under_backpressure(self) -> None:
        """Small buffer with fast producers — backpressure kicks in."""
        buf = BoundedBuffer(capacity=2)
        items_sent: list[int] = []
        items_received: list[int] = []
        lock = threading.Lock()
        num_items = 100

        def producer() -> None:
            for i in range(num_items):
                buf.put(i)
                with lock:
                    items_sent.append(i)

        def consumer() -> None:
            while True:
                success, item = buf.get(timeout=2.0)
                if not success:
                    break
                with lock:
                    items_received.append(item)

        p = threading.Thread(target=producer)
        c = threading.Thread(target=consumer)
        c.start()
        p.start()
        p.join()

        while buf.size > 0:
            time.sleep(0.01)
        time.sleep(0.05)
        buf.shutdown()
        c.join(timeout=5.0)

        assert sorted(items_received) == sorted(items_sent)

    def test_buffer_never_exceeds_capacity(self) -> None:
        """Verify the buffer never holds more items than its capacity."""
        capacity = 3
        buf = BoundedBuffer(capacity=capacity)
        max_observed_size = [0]
        violations = []
        running = threading.Event()
        running.set()

        def monitor() -> None:
            while running.is_set():
                s = buf.size
                if s > max_observed_size[0]:
                    max_observed_size[0] = s
                if s > capacity:
                    violations.append(s)
                time.sleep(0.001)

        def producer() -> None:
            for i in range(200):
                buf.put(i)

        def consumer() -> None:
            while True:
                success, _ = buf.get(timeout=1.0)
                if not success:
                    break

        m = threading.Thread(target=monitor)
        p = threading.Thread(target=producer)
        c = threading.Thread(target=consumer)

        m.start()
        c.start()
        p.start()
        p.join()

        while buf.size > 0:
            time.sleep(0.01)
        buf.shutdown()
        c.join(timeout=5.0)
        running.clear()
        m.join(timeout=2.0)

        assert len(violations) == 0, f"Buffer exceeded capacity: {violations}"
        assert max_observed_size[0] <= capacity


# ---------------------------------------------------------------------------
# Shutdown behavior
# ---------------------------------------------------------------------------


class TestShutdown:
    def test_shutdown_unblocks_waiting_producer(self) -> None:
        buf = BoundedBuffer(capacity=1)
        buf.put("fill")
        result_holder: list[bool] = []

        def producer() -> None:
            result = buf.put("blocked", timeout=5.0)
            result_holder.append(result)

        t = threading.Thread(target=producer)
        t.start()
        time.sleep(0.05)
        buf.shutdown()
        t.join(timeout=2.0)
        assert not t.is_alive()
        assert len(result_holder) == 1
        assert result_holder[0] is False

    def test_shutdown_unblocks_waiting_consumer(self) -> None:
        buf = BoundedBuffer(capacity=5)
        result_holder: list[tuple[bool, object | None]] = []

        def consumer() -> None:
            result = buf.get(timeout=5.0)
            result_holder.append(result)

        t = threading.Thread(target=consumer)
        t.start()
        time.sleep(0.05)
        buf.shutdown()
        t.join(timeout=2.0)
        assert not t.is_alive()
        assert len(result_holder) == 1
        assert result_holder[0] == (False, None)

    def test_put_after_shutdown_returns_false(self) -> None:
        buf = BoundedBuffer(capacity=5)
        buf.shutdown()
        assert buf.put("item") is False

    def test_get_drains_remaining_items_after_shutdown(self) -> None:
        """After shutdown, items already in the buffer can still be consumed."""
        buf = BoundedBuffer(capacity=5)
        buf.put("a")
        buf.put("b")
        buf.shutdown()
        # Should still be able to get existing items
        success1, item1 = buf.get(timeout=0)
        success2, item2 = buf.get(timeout=0)
        # There are two valid behaviors here:
        # 1. get() returns remaining items then False
        # 2. get() returns False immediately after shutdown
        # We accept either, but if items are returned they must be correct
        if success1:
            assert item1 == "a"
            if success2:
                assert item2 == "b"


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


class TestMetrics:
    def test_metrics_initial_state(self) -> None:
        buf = BoundedBuffer(capacity=5)
        metrics = buf.get_metrics()
        assert isinstance(metrics, BufferMetrics)
        assert metrics.total_items_produced == 0
        assert metrics.total_items_consumed == 0
        assert metrics.total_producer_wait_time >= 0
        assert metrics.total_consumer_wait_time >= 0

    def test_metrics_track_produced_and_consumed(self) -> None:
        buf = BoundedBuffer(capacity=10)
        for i in range(5):
            buf.put(i)
        for _ in range(3):
            buf.get()
        metrics = buf.get_metrics()
        assert metrics.total_items_produced == 5
        assert metrics.total_items_consumed == 3

    def test_metrics_track_producer_wait_time(self) -> None:
        """When buffer is full, producer wait time should increase."""
        buf = BoundedBuffer(capacity=1)
        buf.put("fill")

        def delayed_consumer() -> None:
            time.sleep(0.1)
            buf.get()

        t = threading.Thread(target=delayed_consumer)
        t.start()
        buf.put("waited", timeout=2.0)
        t.join()
        metrics = buf.get_metrics()
        assert metrics.total_producer_wait_time >= 0.05

    def test_metrics_track_consumer_wait_time(self) -> None:
        """When buffer is empty, consumer wait time should increase."""
        buf = BoundedBuffer(capacity=5)

        def delayed_producer() -> None:
            time.sleep(0.1)
            buf.put("item")

        t = threading.Thread(target=delayed_producer)
        t.start()
        buf.get(timeout=2.0)
        t.join()
        metrics = buf.get_metrics()
        assert metrics.total_consumer_wait_time >= 0.05

    def test_sample_depth_records_snapshots(self) -> None:
        buf = BoundedBuffer(capacity=10)
        buf.put("a")
        buf.put("b")
        buf.sample_depth()
        buf.put("c")
        buf.sample_depth()
        metrics = buf.get_metrics()
        assert len(metrics.depth_samples) == 2
        assert metrics.depth_samples[0][1] == 2  # depth was 2
        assert metrics.depth_samples[1][1] == 3  # depth was 3
        # Timestamps should be increasing floats
        assert metrics.depth_samples[0][0] <= metrics.depth_samples[1][0]


# ---------------------------------------------------------------------------
# run_producer_consumer integration test
# ---------------------------------------------------------------------------


class TestRunProducerConsumer:
    def test_basic_run(self) -> None:
        buf = BoundedBuffer(capacity=10)
        metrics = run_producer_consumer(
            buffer=buf,
            num_producers=2,
            num_consumers=2,
            items_per_producer=50,
        )
        assert isinstance(metrics, BufferMetrics)
        assert metrics.total_items_produced == 100
        assert metrics.total_items_consumed == 100

    def test_slow_consumer_causes_backpressure(self) -> None:
        """Slow consumers should cause measurable producer wait time."""
        buf = BoundedBuffer(capacity=2)
        metrics = run_producer_consumer(
            buffer=buf,
            num_producers=2,
            num_consumers=1,
            items_per_producer=20,
            consume_delay=0.01,
        )
        assert metrics.total_items_produced == 40
        assert metrics.total_items_consumed == 40
        assert metrics.total_producer_wait_time > 0

    def test_slow_producer_causes_consumer_idle(self) -> None:
        """Slow producers should cause measurable consumer wait time."""
        buf = BoundedBuffer(capacity=10)
        metrics = run_producer_consumer(
            buffer=buf,
            num_producers=1,
            num_consumers=2,
            items_per_producer=20,
            produce_delay=0.01,
        )
        assert metrics.total_items_produced == 20
        assert metrics.total_items_consumed == 20
        assert metrics.total_consumer_wait_time > 0


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_capacity_one_alternating_put_get(self) -> None:
        buf = BoundedBuffer(capacity=1)
        for i in range(50):
            assert buf.put(i) is True
            success, item = buf.get()
            assert success is True
            assert item == i

    def test_many_items_through_small_buffer(self) -> None:
        """Stress test: 10,000 items through a buffer of size 5."""
        buf = BoundedBuffer(capacity=5)
        total = 10_000
        consumed = []
        lock = threading.Lock()

        def producer() -> None:
            for i in range(total):
                buf.put(i)

        def consumer() -> None:
            while True:
                success, item = buf.get(timeout=2.0)
                if not success:
                    break
                with lock:
                    consumed.append(item)

        p = threading.Thread(target=producer)
        c = threading.Thread(target=consumer)
        c.start()
        p.start()
        p.join()
        while buf.size > 0:
            time.sleep(0.01)
        time.sleep(0.1)
        buf.shutdown()
        c.join(timeout=5.0)
        assert len(consumed) == total
        assert sorted(consumed) == list(range(total))
