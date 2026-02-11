"""
Lock Implementations: Spin Lock, Mutex, and Read-Write Lock

Implement three types of locks with increasing sophistication:
1. SpinLock — busy-wait using atomic test-and-set
2. BlockingMutex — sleep on contention, wake on release
3. ReadWriteLock — shared access for readers, exclusive for writers

Then benchmark them under different contention levels to understand when
each lock type is appropriate.

System Design Connection:
    Database row-level locks use similar primitives. Understanding lock overhead
    and contention scaling helps you reason about:
    - Database throughput under concurrent writes (InnoDB row locks)
    - Connection pool sizing (HikariCP uses lock-free ConcurrentBag)
    - When to choose optimistic vs pessimistic concurrency control
    - Why lock-free structures matter for high-throughput systems (LMAX Disruptor)
    - Read-write locks map directly to database shared/exclusive locks

Implementation Notes:
    - Python's GIL limits true parallelism, but the synchronization logic is
      still correct and testable. The GIL doesn't prevent race conditions on
      compound operations (read-modify-write).
    - Use threading module primitives (Lock, Condition, Event) as building blocks
    - The spin lock should use a real atomic operation pattern, not just a plain bool
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass


class SpinLock:
    """A spin lock that busy-waits until the lock is available.

    Uses test-and-set semantics via Python's threading.Lock as the atomic
    primitive. In a real systems language (C, Rust), this would use CPU
    atomic instructions (LOCK XCHG on x86, LDXR/STXR on ARM).

    When to use: Very short critical sections (< 1 μs) where the overhead
    of sleeping and waking a thread exceeds the expected wait time.

    When NOT to use: Long critical sections, high contention, or when
    you can't afford to waste CPU cycles.

    HINT: Use a threading.Lock in non-blocking mode (acquire(blocking=False))
    in a loop to simulate test-and-set spinning. A real spin lock would use
    atomic CPU instructions, but the logic is the same: try to acquire, if
    fail, try again immediately.
    """

    def __init__(self) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def acquire(self) -> None:
        """Acquire the spin lock, busy-waiting if held by another thread.

        HINT: Loop calling self._lock.acquire(blocking=False) until it
        returns True. This is the "spin" — the thread stays on the CPU
        and keeps trying.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def release(self) -> None:
        """Release the spin lock.

        HINT: Simply release the underlying lock. No need to check if
        the current thread holds it (trust the caller, like real spin locks).
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def __enter__(self) -> SpinLock:
        self.acquire()
        return self

    def __exit__(self, *args: object) -> None:
        self.release()


class BlockingMutex:
    """A mutex that puts the calling thread to sleep on contention.

    When the lock is held, waiting threads sleep (yield the CPU) rather than
    spinning. They are woken when the lock is released.

    This is what pthread_mutex and threading.Lock actually do under the hood
    (via Linux futex). Here we implement it explicitly using a Condition
    variable to make the blocking/waking mechanism visible.

    When to use: General-purpose locking. The right default choice for most
    critical sections, especially those that may take > 1 μs.

    HINT: Use a threading.Condition wrapping a threading.Lock. The internal
    state is a boolean `locked` flag. acquire() checks the flag in a
    while-loop, waiting on the condition if locked. release() clears the
    flag and notifies one waiter.
    """

    def __init__(self) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def acquire(self) -> None:
        """Acquire the mutex, blocking (sleeping) if held by another thread.

        HINT: With the condition's lock held:
        1. While self._locked is True, call self._condition.wait()
        2. Set self._locked = True
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def release(self) -> None:
        """Release the mutex and wake one waiting thread.

        HINT: With the condition's lock held:
        1. Set self._locked = False
        2. Call self._condition.notify() to wake ONE waiter
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def __enter__(self) -> BlockingMutex:
        self.acquire()
        return self

    def __exit__(self, *args: object) -> None:
        self.release()


class ReadWriteLock:
    """A read-write lock allowing concurrent readers OR a single writer.

    Multiple threads can hold the read lock simultaneously. The write lock
    is exclusive — no readers or other writers can proceed while a writer
    holds the lock.

    This implementation uses writer-preference to prevent writer starvation:
    when a writer is waiting, new readers are blocked even if current readers
    still hold the lock. Existing readers are allowed to finish.

    When to use: Read-heavy workloads where reads vastly outnumber writes.
    The classic example is a configuration cache that's read by every request
    but updated rarely.

    When NOT to use: Write-heavy workloads (writers will serialize anyway,
    and the RWLock overhead exceeds a simple mutex). Also avoid if reads are
    very short — the RWLock acquire/release overhead may exceed the benefit
    of concurrent reads.

    HINT: Track state with:
    - _readers: int — number of active readers
    - _writer_active: bool — whether a writer holds the lock
    - _writers_waiting: int — number of writers waiting (for writer-preference)
    Use a Condition variable. Readers wait if _writer_active or _writers_waiting > 0.
    Writers wait if _writer_active or _readers > 0.
    """

    def __init__(self) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def acquire_read(self) -> None:
        """Acquire the read lock (shared access).

        Blocks if a writer holds the lock or if writers are waiting
        (writer-preference policy to prevent writer starvation).

        HINT: With the condition lock held:
        1. While _writer_active or _writers_waiting > 0: wait()
        2. Increment _readers
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def release_read(self) -> None:
        """Release the read lock.

        If this was the last reader, notify waiting writers.

        HINT: With the condition lock held:
        1. Decrement _readers
        2. If _readers == 0: notify_all() (a waiting writer can proceed)
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def acquire_write(self) -> None:
        """Acquire the write lock (exclusive access).

        Blocks if any readers hold the lock or if another writer holds it.

        HINT: With the condition lock held:
        1. Increment _writers_waiting
        2. While _writer_active or _readers > 0: wait()
        3. Decrement _writers_waiting
        4. Set _writer_active = True
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def release_write(self) -> None:
        """Release the write lock and wake all waiting threads.

        HINT: With the condition lock held:
        1. Set _writer_active = False
        2. notify_all() (readers and writers can compete for the lock)
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


@dataclass
class BenchmarkResult:
    """Results from a lock benchmark run.

    Attributes:
        lock_type: Name of the lock type tested.
        num_threads: Number of threads in the benchmark.
        total_operations: Total lock acquire/release cycles completed.
        elapsed_time: Wall-clock time for the benchmark in seconds.
        operations_per_second: Throughput (total_operations / elapsed_time).
        final_counter_value: Final value of the shared counter (should equal
            total_operations for correctness).
    """

    lock_type: str
    num_threads: int
    total_operations: int
    elapsed_time: float
    operations_per_second: float
    final_counter_value: int


def benchmark_lock(
    lock_type: str,
    num_threads: int,
    operations_per_thread: int,
    work_inside_lock: int = 0,
    work_outside_lock: int = 0,
) -> BenchmarkResult:
    """Benchmark a lock under controlled contention.

    Spawns `num_threads` threads, each performing `operations_per_thread`
    lock/increment/unlock cycles on a shared counter.

    Args:
        lock_type: One of "spin", "blocking", "rwlock_write", "rwlock_read".
            - "spin": Use SpinLock
            - "blocking": Use BlockingMutex
            - "rwlock_write": Use ReadWriteLock (all writers)
            - "rwlock_read": Use ReadWriteLock (all readers, to show concurrency)
        num_threads: Number of concurrent threads.
        operations_per_thread: Number of lock/unlock cycles per thread.
        work_inside_lock: Iterations of busy-work inside the critical section
            (simulates a long critical section). 0 = just increment counter.
        work_outside_lock: Iterations of busy-work outside the critical section
            (simulates work between lock acquisitions). 0 = immediately re-acquire.

    Returns:
        BenchmarkResult with throughput and correctness data.

    HINT: Create the appropriate lock, a shared counter (list of [0] for
    mutability), and spawn threads. Each thread loops operations_per_thread
    times: acquire lock, do work_inside_lock iterations of busy-work,
    increment counter, release lock, do work_outside_lock iterations.
    Measure wall-clock time. Verify final counter value for correctness.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
