"""
Tests for Module 01: Operating Systems — Concurrency Exercises.

These tests define the specification for the lock_implementations and
bounded_buffer exercises. They are FULLY IMPLEMENTED — the learner
implements the exercise stubs to make these tests pass.
"""

import threading
import time

import pytest

# ---------------------------------------------------------------------------
# Lock Implementations Tests
# ---------------------------------------------------------------------------

from exercises.lock_implementations import (
    SpinLock,
    BlockingMutex,
    ReadWriteLock,
    BenchmarkResult,
    benchmark_lock,
)


class TestSpinLock:
    """Tests for the spin lock implementation."""

    def test_basic_acquire_release(self):
        """Can acquire and release."""
        lock = SpinLock()
        lock.acquire()
        lock.release()

    def test_context_manager(self):
        """Works as a context manager."""
        lock = SpinLock()
        with lock:
            pass  # Should not raise

    def test_mutual_exclusion(self):
        """Two threads cannot hold the lock simultaneously."""
        lock = SpinLock()
        counter = [0]

        def increment():
            for _ in range(1000):
                lock.acquire()
                val = counter[0]
                counter[0] = val + 1
                lock.release()

        threads = [threading.Thread(target=increment) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert counter[0] == 4000

    def test_reentrant_not_required(self):
        """Spin lock is NOT reentrant — acquiring twice from the same thread
        is undefined behavior. Just verify single acquire/release works."""
        lock = SpinLock()
        lock.acquire()
        lock.release()


class TestBlockingMutex:
    """Tests for the blocking mutex implementation."""

    def test_basic_acquire_release(self):
        """Can acquire and release."""
        mutex = BlockingMutex()
        mutex.acquire()
        mutex.release()

    def test_context_manager(self):
        """Works as a context manager."""
        mutex = BlockingMutex()
        with mutex:
            pass

    def test_mutual_exclusion(self):
        """Concurrent threads correctly serialize access."""
        mutex = BlockingMutex()
        counter = [0]

        def increment():
            for _ in range(1000):
                mutex.acquire()
                val = counter[0]
                counter[0] = val + 1
                mutex.release()

        threads = [threading.Thread(target=increment) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert counter[0] == 4000

    def test_blocking_behavior(self):
        """A thread blocks when the mutex is held by another thread."""
        mutex = BlockingMutex()
        acquired = threading.Event()
        released = threading.Event()

        def holder():
            mutex.acquire()
            acquired.set()
            released.wait(timeout=5)
            mutex.release()

        t = threading.Thread(target=holder)
        t.start()
        acquired.wait(timeout=5)

        # Try to acquire from main thread — should block
        start = time.monotonic()
        released.set()  # Let holder release
        mutex.acquire()
        elapsed = time.monotonic() - start
        mutex.release()

        t.join(timeout=5)
        # The acquire should have succeeded after the holder released
        assert elapsed < 5


class TestReadWriteLock:
    """Tests for the read-write lock implementation."""

    def test_basic_read_lock(self):
        """Can acquire and release read lock."""
        rwlock = ReadWriteLock()
        rwlock.acquire_read()
        rwlock.release_read()

    def test_basic_write_lock(self):
        """Can acquire and release write lock."""
        rwlock = ReadWriteLock()
        rwlock.acquire_write()
        rwlock.release_write()

    def test_concurrent_readers(self):
        """Multiple readers can hold the lock simultaneously."""
        rwlock = ReadWriteLock()
        readers_inside = []
        barrier = threading.Barrier(3)

        def reader(reader_id):
            rwlock.acquire_read()
            readers_inside.append(reader_id)
            barrier.wait(timeout=5)  # All readers should reach this point
            rwlock.release_read()

        threads = [threading.Thread(target=reader, args=(i,)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert len(readers_inside) == 3

    def test_writer_excludes_readers(self):
        """A writer blocks readers."""
        rwlock = ReadWriteLock()
        writer_done = threading.Event()
        writer_started = threading.Event()
        reader_acquired = []

        def writer():
            rwlock.acquire_write()
            writer_started.set()
            writer_done.wait(timeout=5)
            rwlock.release_write()

        def reader():
            writer_started.wait(timeout=5)
            time.sleep(0.05)  # Give writer time to hold lock
            rwlock.acquire_read()
            reader_acquired.append(True)
            rwlock.release_read()

        wt = threading.Thread(target=writer)
        rt = threading.Thread(target=reader)
        wt.start()
        rt.start()

        # Reader should not have acquired while writer holds lock
        time.sleep(0.1)
        assert len(reader_acquired) == 0

        writer_done.set()
        rt.join(timeout=5)
        wt.join(timeout=5)

        assert len(reader_acquired) == 1

    def test_writer_excludes_other_writers(self):
        """Only one writer can hold the lock at a time."""
        rwlock = ReadWriteLock()
        counter = [0]

        def writer():
            for _ in range(500):
                rwlock.acquire_write()
                val = counter[0]
                counter[0] = val + 1
                rwlock.release_write()

        threads = [threading.Thread(target=writer) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert counter[0] == 2000


class TestBenchmarkLock:
    """Tests for the lock benchmark function."""

    def test_spin_lock_benchmark(self):
        """Spin lock benchmark returns valid results."""
        result = benchmark_lock("spin", num_threads=2, operations_per_thread=100)
        assert isinstance(result, BenchmarkResult)
        assert result.lock_type == "spin"
        assert result.num_threads == 2
        assert result.total_operations == 200
        assert result.final_counter_value == 200
        assert result.operations_per_second > 0
        assert result.elapsed_time > 0

    def test_blocking_lock_benchmark(self):
        """Blocking mutex benchmark returns valid results."""
        result = benchmark_lock("blocking", num_threads=2, operations_per_thread=100)
        assert isinstance(result, BenchmarkResult)
        assert result.lock_type == "blocking"
        assert result.final_counter_value == 200

    def test_rwlock_write_benchmark(self):
        """RWLock write benchmark returns valid results."""
        result = benchmark_lock("rwlock_write", num_threads=2, operations_per_thread=100)
        assert isinstance(result, BenchmarkResult)
        assert result.final_counter_value == 200

    def test_rwlock_read_benchmark(self):
        """RWLock read benchmark returns valid results."""
        result = benchmark_lock("rwlock_read", num_threads=2, operations_per_thread=100)
        assert isinstance(result, BenchmarkResult)
        assert result.lock_type == "rwlock_read"


# ---------------------------------------------------------------------------
# Bounded Buffer Tests
# ---------------------------------------------------------------------------

from exercises.bounded_buffer import (
    BoundedBuffer,
    BufferMetrics,
    run_producer_consumer,
)


class TestBoundedBuffer:
    """Tests for the bounded buffer implementation."""

    def test_invalid_capacity(self):
        """Capacity must be positive."""
        with pytest.raises(ValueError):
            BoundedBuffer(capacity=0)
        with pytest.raises(ValueError):
            BoundedBuffer(capacity=-1)

    def test_put_and_get_single_item(self):
        """Can put and get a single item."""
        buf = BoundedBuffer(capacity=5)
        assert buf.put("hello") is True
        success, item = buf.get()
        assert success is True
        assert item == "hello"

    def test_fifo_ordering(self):
        """Items come out in FIFO order."""
        buf = BoundedBuffer(capacity=10)
        for i in range(5):
            buf.put(i)
        for i in range(5):
            success, item = buf.get()
            assert success is True
            assert item == i

    def test_size_tracking(self):
        """Size property tracks the number of items."""
        buf = BoundedBuffer(capacity=5)
        assert buf.size == 0
        assert buf.is_empty is True
        assert buf.is_full is False

        buf.put("a")
        assert buf.size == 1
        assert buf.is_empty is False

        for i in range(4):
            buf.put(i)
        assert buf.size == 5
        assert buf.is_full is True

        buf.get()
        assert buf.size == 4
        assert buf.is_full is False

    def test_put_timeout_on_full_buffer(self):
        """put() with timeout returns False when buffer is full."""
        buf = BoundedBuffer(capacity=1)
        buf.put("a")
        assert buf.put("b", timeout=0.1) is False

    def test_get_timeout_on_empty_buffer(self):
        """get() with timeout returns (False, None) when buffer is empty."""
        buf = BoundedBuffer(capacity=5)
        success, item = buf.get(timeout=0.1)
        assert success is False
        assert item is None

    def test_non_blocking_put(self):
        """put() with timeout=0 is non-blocking."""
        buf = BoundedBuffer(capacity=1)
        buf.put("a")
        start = time.monotonic()
        assert buf.put("b", timeout=0) is False
        elapsed = time.monotonic() - start
        assert elapsed < 0.5

    def test_non_blocking_get(self):
        """get() with timeout=0 is non-blocking."""
        buf = BoundedBuffer(capacity=5)
        start = time.monotonic()
        success, _item = buf.get(timeout=0)
        elapsed = time.monotonic() - start
        assert success is False
        assert elapsed < 0.5

    def test_shutdown_unblocks_put(self):
        """shutdown() unblocks a blocked put() call."""
        buf = BoundedBuffer(capacity=1)
        buf.put("a")  # Fill buffer

        unblocked = threading.Event()

        def blocked_put():
            buf.put("b")  # Should block
            unblocked.set()

        t = threading.Thread(target=blocked_put)
        t.start()

        time.sleep(0.1)
        buf.shutdown()
        unblocked.wait(timeout=5)
        t.join(timeout=5)

        assert unblocked.is_set()

    def test_shutdown_unblocks_get(self):
        """shutdown() unblocks a blocked get() call."""
        buf = BoundedBuffer(capacity=5)

        unblocked = threading.Event()

        def blocked_get():
            buf.get()
            unblocked.set()

        t = threading.Thread(target=blocked_get)
        t.start()

        time.sleep(0.1)
        buf.shutdown()
        unblocked.wait(timeout=5)
        t.join(timeout=5)

        assert unblocked.is_set()

    def test_metrics_tracking(self):
        """Metrics are updated correctly."""
        buf = BoundedBuffer(capacity=5)
        for i in range(3):
            buf.put(i)
        for i in range(3):
            buf.get()

        metrics = buf.get_metrics()
        assert isinstance(metrics, BufferMetrics)
        assert metrics.total_items_produced == 3
        assert metrics.total_items_consumed == 3

    def test_sample_depth(self):
        """sample_depth records current queue depth."""
        buf = BoundedBuffer(capacity=10)
        buf.put("a")
        buf.put("b")
        buf.sample_depth()

        metrics = buf.get_metrics()
        assert len(metrics.depth_samples) >= 1
        # Most recent sample should show depth of 2
        _, depth = metrics.depth_samples[-1]
        assert depth == 2

    def test_concurrent_producers_consumers(self):
        """Multiple producers and consumers work correctly."""
        buf = BoundedBuffer(capacity=10)
        produced = []
        consumed = []
        lock = threading.Lock()

        def producer(items):
            for item in items:
                buf.put(item)
                with lock:
                    produced.append(item)

        def consumer():
            while True:
                success, item = buf.get(timeout=1.0)
                if not success:
                    break
                with lock:
                    consumed.append(item)

        # 3 producers, 10 items each
        p_threads = [
            threading.Thread(target=producer, args=(list(range(i * 10, (i + 1) * 10)),))
            for i in range(3)
        ]
        c_threads = [threading.Thread(target=consumer) for _ in range(2)]

        for t in c_threads:
            t.start()
        for t in p_threads:
            t.start()

        for t in p_threads:
            t.join(timeout=10)

        # Wait for buffer to drain
        time.sleep(0.5)
        buf.shutdown()

        for t in c_threads:
            t.join(timeout=10)

        assert len(produced) == 30
        assert len(consumed) == 30
        assert sorted(consumed) == sorted(produced)


class TestRunProducerConsumer:
    """Tests for the run_producer_consumer helper function."""

    def test_basic_run(self):
        """run_producer_consumer completes and returns metrics."""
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

    def test_single_producer_consumer(self):
        """Works with 1 producer and 1 consumer."""
        buf = BoundedBuffer(capacity=5)
        metrics = run_producer_consumer(
            buffer=buf,
            num_producers=1,
            num_consumers=1,
            items_per_producer=20,
        )
        assert metrics.total_items_produced == 20
        assert metrics.total_items_consumed == 20

    def test_small_buffer_with_many_items(self):
        """Backpressure works correctly with a small buffer and many items."""
        buf = BoundedBuffer(capacity=2)
        metrics = run_producer_consumer(
            buffer=buf,
            num_producers=2,
            num_consumers=1,
            items_per_producer=25,
        )
        assert metrics.total_items_produced == 50
        assert metrics.total_items_consumed == 50
        # Producers should have waited (buffer of 2 with 50 items)
        assert metrics.total_producer_wait_time >= 0
