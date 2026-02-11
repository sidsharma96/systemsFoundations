"""
Tests for Lock Implementations — SpinLock, BlockingMutex, ReadWriteLock.

These tests define the specification. The learner implements lock_implementations.py
to pass these tests.

Run with: pytest test_lock_implementations.py -v
"""

from __future__ import annotations

import threading
import time

import pytest

from lock_implementations import (
    BenchmarkResult,
    BlockingMutex,
    ReadWriteLock,
    SpinLock,
    benchmark_lock,
)


# ---------------------------------------------------------------------------
# SpinLock tests
# ---------------------------------------------------------------------------


class TestSpinLock:
    def test_acquire_and_release(self) -> None:
        lock = SpinLock()
        lock.acquire()
        lock.release()  # Should not raise

    def test_context_manager(self) -> None:
        lock = SpinLock()
        with lock:
            pass  # Should acquire and release without error

    def test_mutual_exclusion(self) -> None:
        """Two threads incrementing a shared counter — result must be exact."""
        lock = SpinLock()
        counter = [0]
        iterations = 10_000

        def worker() -> None:
            for _ in range(iterations):
                lock.acquire()
                counter[0] += 1
                lock.release()

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert counter[0] == 4 * iterations

    def test_context_manager_mutual_exclusion(self) -> None:
        lock = SpinLock()
        counter = [0]
        iterations = 5_000

        def worker() -> None:
            for _ in range(iterations):
                with lock:
                    counter[0] += 1

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert counter[0] == 4 * iterations

    def test_only_one_thread_in_critical_section(self) -> None:
        """Verify that at most one thread is in the critical section at a time."""
        lock = SpinLock()
        in_critical = [0]
        max_concurrent = [0]
        violations = []

        def worker() -> None:
            for _ in range(100):
                lock.acquire()
                in_critical[0] += 1
                if in_critical[0] > 1:
                    violations.append(in_critical[0])
                if in_critical[0] > max_concurrent[0]:
                    max_concurrent[0] = in_critical[0]
                # Small delay to increase chance of detecting violations
                time.sleep(0.0001)
                in_critical[0] -= 1
                lock.release()

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(violations) == 0
        assert max_concurrent[0] == 1


# ---------------------------------------------------------------------------
# BlockingMutex tests
# ---------------------------------------------------------------------------


class TestBlockingMutex:
    def test_acquire_and_release(self) -> None:
        mutex = BlockingMutex()
        mutex.acquire()
        mutex.release()

    def test_context_manager(self) -> None:
        mutex = BlockingMutex()
        with mutex:
            pass

    def test_mutual_exclusion(self) -> None:
        mutex = BlockingMutex()
        counter = [0]
        iterations = 10_000

        def worker() -> None:
            for _ in range(iterations):
                mutex.acquire()
                counter[0] += 1
                mutex.release()

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert counter[0] == 4 * iterations

    def test_context_manager_mutual_exclusion(self) -> None:
        mutex = BlockingMutex()
        counter = [0]
        iterations = 5_000

        def worker() -> None:
            for _ in range(iterations):
                with mutex:
                    counter[0] += 1

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert counter[0] == 4 * iterations

    def test_blocking_behavior(self) -> None:
        """A thread should block (not spin) when mutex is held."""
        mutex = BlockingMutex()
        mutex.acquire()
        acquired = threading.Event()

        def waiter() -> None:
            mutex.acquire()
            acquired.set()
            mutex.release()

        t = threading.Thread(target=waiter)
        t.start()
        time.sleep(0.05)
        assert not acquired.is_set(), "Thread should be blocked"
        mutex.release()
        t.join(timeout=2.0)
        assert acquired.is_set(), "Thread should have acquired after release"

    def test_only_one_thread_in_critical_section(self) -> None:
        mutex = BlockingMutex()
        in_critical = [0]
        violations = []

        def worker() -> None:
            for _ in range(100):
                mutex.acquire()
                in_critical[0] += 1
                if in_critical[0] > 1:
                    violations.append(in_critical[0])
                time.sleep(0.0001)
                in_critical[0] -= 1
                mutex.release()

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(violations) == 0


# ---------------------------------------------------------------------------
# ReadWriteLock tests
# ---------------------------------------------------------------------------


class TestReadWriteLock:
    def test_single_reader(self) -> None:
        rwlock = ReadWriteLock()
        rwlock.acquire_read()
        rwlock.release_read()

    def test_single_writer(self) -> None:
        rwlock = ReadWriteLock()
        rwlock.acquire_write()
        rwlock.release_write()

    def test_concurrent_readers(self) -> None:
        """Multiple readers should be able to hold the lock simultaneously."""
        rwlock = ReadWriteLock()
        readers_inside = [0]
        max_readers = [0]
        lock = threading.Lock()

        def reader() -> None:
            rwlock.acquire_read()
            with lock:
                readers_inside[0] += 1
                if readers_inside[0] > max_readers[0]:
                    max_readers[0] = readers_inside[0]
            time.sleep(0.05)  # Hold read lock to allow overlap
            with lock:
                readers_inside[0] -= 1
            rwlock.release_read()

        threads = [threading.Thread(target=reader) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert max_readers[0] > 1, "Multiple readers should run concurrently"

    def test_writer_excludes_readers(self) -> None:
        """While a writer holds the lock, no readers should enter."""
        rwlock = ReadWriteLock()
        rwlock.acquire_write()
        reader_acquired = threading.Event()

        def reader() -> None:
            rwlock.acquire_read()
            reader_acquired.set()
            rwlock.release_read()

        t = threading.Thread(target=reader)
        t.start()
        time.sleep(0.05)
        assert not reader_acquired.is_set(), "Reader should be blocked by writer"
        rwlock.release_write()
        t.join(timeout=2.0)
        assert reader_acquired.is_set()

    def test_writer_excludes_writers(self) -> None:
        """While a writer holds the lock, another writer should block."""
        rwlock = ReadWriteLock()
        rwlock.acquire_write()
        writer2_acquired = threading.Event()

        def writer2() -> None:
            rwlock.acquire_write()
            writer2_acquired.set()
            rwlock.release_write()

        t = threading.Thread(target=writer2)
        t.start()
        time.sleep(0.05)
        assert not writer2_acquired.is_set(), "Writer2 should be blocked by writer1"
        rwlock.release_write()
        t.join(timeout=2.0)
        assert writer2_acquired.is_set()

    def test_readers_block_writer(self) -> None:
        """A writer should wait until all readers release."""
        rwlock = ReadWriteLock()
        rwlock.acquire_read()
        writer_acquired = threading.Event()

        def writer() -> None:
            rwlock.acquire_write()
            writer_acquired.set()
            rwlock.release_write()

        t = threading.Thread(target=writer)
        t.start()
        time.sleep(0.05)
        assert not writer_acquired.is_set(), "Writer should block while reader holds lock"
        rwlock.release_read()
        t.join(timeout=2.0)
        assert writer_acquired.is_set()

    def test_writer_preference(self) -> None:
        """When a writer is waiting, new readers should block (prevent writer starvation)."""
        rwlock = ReadWriteLock()
        rwlock.acquire_read()  # Reader 1 holds lock

        writer_waiting = threading.Event()
        writer_done = threading.Event()
        reader2_acquired = threading.Event()

        def writer() -> None:
            writer_waiting.set()
            rwlock.acquire_write()
            # Writer got in — hold briefly
            time.sleep(0.05)
            rwlock.release_write()
            writer_done.set()

        def reader2() -> None:
            writer_waiting.wait()  # Wait until writer is queued
            time.sleep(0.02)  # Small delay to ensure writer is waiting
            rwlock.acquire_read()
            reader2_acquired.set()
            rwlock.release_read()

        tw = threading.Thread(target=writer)
        tr = threading.Thread(target=reader2)
        tw.start()
        tr.start()

        # Give writer time to start waiting
        writer_waiting.wait(timeout=2.0)
        time.sleep(0.05)

        # Reader2 should NOT have acquired (writer-preference blocks new readers)
        assert not reader2_acquired.is_set(), \
            "New reader should be blocked when a writer is waiting"

        # Release Reader 1 — writer should proceed, then reader2
        rwlock.release_read()
        tw.join(timeout=5.0)
        tr.join(timeout=5.0)
        assert writer_done.is_set()
        assert reader2_acquired.is_set()

    def test_read_write_correctness(self) -> None:
        """Readers see consistent data; writers modify exclusively."""
        rwlock = ReadWriteLock()
        shared_data = [0]
        read_values: list[int] = []
        rlock = threading.Lock()

        def reader() -> None:
            for _ in range(50):
                rwlock.acquire_read()
                val = shared_data[0]
                # Value should not change while we hold the read lock
                time.sleep(0.001)
                assert shared_data[0] == val, "Data changed while read lock held!"
                with rlock:
                    read_values.append(val)
                rwlock.release_read()

        def writer() -> None:
            for i in range(1, 51):
                rwlock.acquire_write()
                shared_data[0] = i
                time.sleep(0.001)
                rwlock.release_write()

        readers = [threading.Thread(target=reader) for _ in range(3)]
        writers = [threading.Thread(target=writer) for _ in range(2)]

        for r in readers:
            r.start()
        for w in writers:
            w.start()
        for r in readers:
            r.join(timeout=30.0)
        for w in writers:
            w.join(timeout=30.0)

        # All read values should be valid values that were written
        for val in read_values:
            assert 0 <= val <= 100  # Initial 0, or any value written by writers


# ---------------------------------------------------------------------------
# Benchmark tests
# ---------------------------------------------------------------------------


class TestBenchmark:
    def test_spin_lock_benchmark_correctness(self) -> None:
        result = benchmark_lock(
            lock_type="spin",
            num_threads=4,
            operations_per_thread=1_000,
        )
        assert isinstance(result, BenchmarkResult)
        assert result.lock_type == "spin"
        assert result.num_threads == 4
        assert result.total_operations == 4_000
        assert result.final_counter_value == 4_000
        assert result.elapsed_time > 0
        assert result.operations_per_second > 0

    def test_blocking_mutex_benchmark_correctness(self) -> None:
        result = benchmark_lock(
            lock_type="blocking",
            num_threads=4,
            operations_per_thread=1_000,
        )
        assert result.final_counter_value == 4_000
        assert result.lock_type == "blocking"

    def test_rwlock_write_benchmark_correctness(self) -> None:
        result = benchmark_lock(
            lock_type="rwlock_write",
            num_threads=4,
            operations_per_thread=1_000,
        )
        assert result.final_counter_value == 4_000
        assert result.lock_type == "rwlock_write"

    def test_rwlock_read_benchmark(self) -> None:
        """Read-only benchmark — counter should reflect concurrent reads."""
        result = benchmark_lock(
            lock_type="rwlock_read",
            num_threads=4,
            operations_per_thread=1_000,
        )
        assert isinstance(result, BenchmarkResult)
        assert result.lock_type == "rwlock_read"
        assert result.total_operations == 4_000

    def test_benchmark_with_work_inside_lock(self) -> None:
        result = benchmark_lock(
            lock_type="blocking",
            num_threads=2,
            operations_per_thread=500,
            work_inside_lock=100,
        )
        assert result.final_counter_value == 1_000

    def test_benchmark_with_work_outside_lock(self) -> None:
        result = benchmark_lock(
            lock_type="blocking",
            num_threads=2,
            operations_per_thread=500,
            work_outside_lock=100,
        )
        assert result.final_counter_value == 1_000

    def test_single_thread_benchmark(self) -> None:
        result = benchmark_lock(
            lock_type="spin",
            num_threads=1,
            operations_per_thread=5_000,
        )
        assert result.final_counter_value == 5_000
        assert result.num_threads == 1


# ---------------------------------------------------------------------------
# Stress tests
# ---------------------------------------------------------------------------


class TestStress:
    def test_spin_lock_high_contention(self) -> None:
        """Many threads, high contention — correctness must hold."""
        lock = SpinLock()
        counter = [0]

        def worker() -> None:
            for _ in range(1_000):
                with lock:
                    counter[0] += 1

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert counter[0] == 8_000

    def test_blocking_mutex_high_contention(self) -> None:
        mutex = BlockingMutex()
        counter = [0]

        def worker() -> None:
            for _ in range(1_000):
                with mutex:
                    counter[0] += 1

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert counter[0] == 8_000

    def test_rwlock_mixed_workload(self) -> None:
        """Mix of readers and writers — data consistency must hold."""
        rwlock = ReadWriteLock()
        data = {"value": 0}
        errors: list[str] = []

        def reader() -> None:
            for _ in range(200):
                rwlock.acquire_read()
                v = data["value"]
                # Ensure stable read
                assert data["value"] == v
                rwlock.release_read()

        def writer() -> None:
            for i in range(100):
                rwlock.acquire_write()
                data["value"] = i
                time.sleep(0.0001)
                if data["value"] != i:
                    errors.append(f"Write not stable: expected {i}")
                rwlock.release_write()

        readers = [threading.Thread(target=reader) for _ in range(4)]
        writers = [threading.Thread(target=writer) for _ in range(2)]

        for r in readers:
            r.start()
        for w in writers:
            w.start()
        for r in readers:
            r.join(timeout=30.0)
        for w in writers:
            w.join(timeout=30.0)

        assert len(errors) == 0, f"Errors during mixed workload: {errors}"
