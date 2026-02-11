#!/usr/bin/env python3
"""
Producer-Consumer Problem Implementation

The classic bounded-buffer synchronization problem. This demonstrates:
1. Thread coordination with condition variables
2. Proper use of locks
3. Bounded buffer management

OSTEP Reference: Chapters 30-31

Usage:
    python producer_consumer.py

Exercises:
    1. Implement the missing parts (marked with TODO)
    2. Add multiple producers and consumers
    3. Implement using semaphores instead of condition variables
    4. Add statistics (items produced, consumed, wait times)
"""

import threading
import time
import random
from collections import deque
from typing import Optional, Any
from dataclasses import dataclass


@dataclass
class Item:
    """Represents an item in the buffer."""
    producer_id: int
    sequence: int
    value: Any


class BoundedBuffer:
    """
    Thread-safe bounded buffer using condition variables.

    This implementation demonstrates the classic solution to the
    producer-consumer problem.
    """

    def __init__(self, capacity: int):
        self.capacity = capacity
        self.buffer = deque()
        self.lock = threading.Lock()
        self.not_full = threading.Condition(self.lock)
        self.not_empty = threading.Condition(self.lock)

        # Statistics
        self.items_produced = 0
        self.items_consumed = 0

    def put(self, item: Item) -> None:
        """
        Add an item to the buffer.
        Blocks if buffer is full.
        """
        with self.not_full:
            # Wait while buffer is full
            while len(self.buffer) >= self.capacity:
                print(f"  Producer {item.producer_id}: Buffer full, waiting...")
                self.not_full.wait()

            # Add item to buffer
            self.buffer.append(item)
            self.items_produced += 1
            print(f"  Producer {item.producer_id}: Added item {item.sequence} "
                  f"(buffer: {len(self.buffer)}/{self.capacity})")

            # Signal that buffer is not empty
            self.not_empty.notify()

    def get(self, consumer_id: int) -> Item:
        """
        Remove and return an item from the buffer.
        Blocks if buffer is empty.
        """
        with self.not_empty:
            # Wait while buffer is empty
            while len(self.buffer) == 0:
                print(f"  Consumer {consumer_id}: Buffer empty, waiting...")
                self.not_empty.wait()

            # Remove item from buffer
            item = self.buffer.popleft()
            self.items_consumed += 1
            print(f"  Consumer {consumer_id}: Got item {item.sequence} from producer {item.producer_id} "
                  f"(buffer: {len(self.buffer)}/{self.capacity})")

            # Signal that buffer is not full
            self.not_full.notify()

            return item


class BrokenBoundedBuffer:
    """
    INTENTIONALLY BROKEN bounded buffer for educational purposes.

    TODO Exercise 1: Identify all the bugs in this implementation.
    """

    def __init__(self, capacity: int):
        self.capacity = capacity
        self.buffer = deque()
        self.lock = threading.Lock()

    def put(self, item: Item) -> None:
        # BUG 1: No waiting when full
        if len(self.buffer) < self.capacity:
            self.buffer.append(item)

    def get(self, consumer_id: int) -> Optional[Item]:
        # BUG 2: No locking!
        # BUG 3: No waiting when empty
        if len(self.buffer) > 0:
            return self.buffer.popleft()
        return None


class SemaphoreBoundedBuffer:
    """
    TODO Exercise 2: Implement bounded buffer using semaphores.

    Use three semaphores:
    - mutex: For mutual exclusion (initial value = 1)
    - empty_slots: Count of empty slots (initial value = capacity)
    - full_slots: Count of full slots (initial value = 0)
    """

    def __init__(self, capacity: int):
        self.capacity = capacity
        self.buffer = deque()

        # TODO: Initialize semaphores
        self.mutex = threading.Semaphore(1)
        self.empty_slots = threading.Semaphore(capacity)
        self.full_slots = threading.Semaphore(0)

    def put(self, item: Item) -> None:
        """
        TODO: Implement using semaphores.

        Order of operations:
        1. Wait on empty_slots (blocks if no empty slots)
        2. Acquire mutex
        3. Add to buffer
        4. Release mutex
        5. Signal full_slots
        """
        self.empty_slots.acquire()  # Wait for empty slot
        self.mutex.acquire()        # Enter critical section

        self.buffer.append(item)

        self.mutex.release()        # Exit critical section
        self.full_slots.release()   # Signal item available

    def get(self, consumer_id: int) -> Item:
        """
        TODO: Implement using semaphores.
        """
        self.full_slots.acquire()   # Wait for item
        self.mutex.acquire()        # Enter critical section

        item = self.buffer.popleft()

        self.mutex.release()        # Exit critical section
        self.empty_slots.release()  # Signal empty slot

        return item


def producer(buffer: BoundedBuffer, producer_id: int, num_items: int,
             delay_range: tuple = (0.1, 0.5)) -> None:
    """Producer thread function."""
    for i in range(num_items):
        # Simulate work to produce item
        time.sleep(random.uniform(*delay_range))

        item = Item(
            producer_id=producer_id,
            sequence=i,
            value=f"item-{producer_id}-{i}"
        )
        buffer.put(item)

    print(f"Producer {producer_id}: Finished producing {num_items} items")


def consumer(buffer: BoundedBuffer, consumer_id: int, num_items: int,
             delay_range: tuple = (0.1, 0.5)) -> None:
    """Consumer thread function."""
    for i in range(num_items):
        item = buffer.get(consumer_id)

        # Simulate work to consume item
        time.sleep(random.uniform(*delay_range))

    print(f"Consumer {consumer_id}: Finished consuming {num_items} items")


def run_basic_demo():
    """Basic demonstration with one producer and one consumer."""
    print("\n" + "=" * 60)
    print("BASIC DEMO: 1 Producer, 1 Consumer, Buffer Size 3")
    print("=" * 60)

    buffer = BoundedBuffer(capacity=3)

    producer_thread = threading.Thread(
        target=producer,
        args=(buffer, 1, 10, (0.2, 0.4))
    )
    consumer_thread = threading.Thread(
        target=consumer,
        args=(buffer, 1, 10, (0.3, 0.6))
    )

    producer_thread.start()
    consumer_thread.start()

    producer_thread.join()
    consumer_thread.join()

    print(f"\nFinal stats: Produced={buffer.items_produced}, Consumed={buffer.items_consumed}")


def run_multi_producer_consumer():
    """Multiple producers and consumers."""
    print("\n" + "=" * 60)
    print("MULTI DEMO: 3 Producers, 2 Consumers, Buffer Size 5")
    print("=" * 60)

    buffer = BoundedBuffer(capacity=5)

    num_producers = 3
    num_consumers = 2
    items_per_producer = 5

    threads = []

    # Create producer threads
    for i in range(num_producers):
        t = threading.Thread(
            target=producer,
            args=(buffer, i + 1, items_per_producer, (0.1, 0.3))
        )
        threads.append(t)

    # Create consumer threads
    total_items = num_producers * items_per_producer
    items_per_consumer = total_items // num_consumers

    for i in range(num_consumers):
        items = items_per_consumer
        if i == num_consumers - 1:
            items = total_items - (num_consumers - 1) * items_per_consumer

        t = threading.Thread(
            target=consumer,
            args=(buffer, i + 1, items, (0.2, 0.4))
        )
        threads.append(t)

    # Start all threads
    for t in threads:
        t.start()

    # Wait for all threads
    for t in threads:
        t.join()

    print(f"\nFinal stats: Produced={buffer.items_produced}, Consumed={buffer.items_consumed}")


def run_semaphore_demo():
    """Demonstrate semaphore-based implementation."""
    print("\n" + "=" * 60)
    print("SEMAPHORE DEMO: Using Semaphore-based Buffer")
    print("=" * 60)

    buffer = SemaphoreBoundedBuffer(capacity=3)

    def sem_producer(buffer, pid, count):
        for i in range(count):
            time.sleep(random.uniform(0.1, 0.3))
            item = Item(pid, i, f"sem-item-{pid}-{i}")
            buffer.put(item)
            print(f"  Producer {pid}: Put item {i}")
        print(f"Producer {pid}: Done")

    def sem_consumer(buffer, cid, count):
        for i in range(count):
            item = buffer.get(cid)
            print(f"  Consumer {cid}: Got {item.value}")
            time.sleep(random.uniform(0.2, 0.4))
        print(f"Consumer {cid}: Done")

    threads = [
        threading.Thread(target=sem_producer, args=(buffer, 1, 5)),
        threading.Thread(target=sem_consumer, args=(buffer, 1, 5)),
    ]

    for t in threads:
        t.start()
    for t in threads:
        t.join()


def exercise_varying_rates():
    """
    TODO Exercise 3: Experiment with different production/consumption rates.

    Try:
    1. Fast producer (0.1-0.2s), slow consumer (0.5-1.0s)
    2. Slow producer (0.5-1.0s), fast consumer (0.1-0.2s)
    3. Multiple fast producers, one slow consumer

    Observe:
    - How often does the buffer fill up or empty out?
    - What happens to wait times?
    """
    print("\n" + "=" * 60)
    print("EXERCISE: Varying Production/Consumption Rates")
    print("=" * 60)
    print("TODO: Implement this exercise")
    print("Experiment with different delay_range values")


def exercise_poison_pill():
    """
    TODO Exercise 4: Implement graceful shutdown using poison pill pattern.

    Instead of specifying num_items in advance:
    1. Producer sends a special "poison pill" item when done
    2. Consumer stops when it receives the poison pill
    3. With multiple consumers, each needs a poison pill
    """
    print("\n" + "=" * 60)
    print("EXERCISE: Poison Pill Pattern for Graceful Shutdown")
    print("=" * 60)
    print("TODO: Implement this exercise")
    print("Hint: Use a special Item with value=None as the poison pill")


if __name__ == "__main__":
    print("Producer-Consumer Problem")
    print("=" * 60)

    run_basic_demo()
    run_multi_producer_consumer()
    run_semaphore_demo()

    print("\n" + "=" * 60)
    print("EXERCISES")
    print("=" * 60)
    print("""
1. BrokenBoundedBuffer Analysis:
   - Find all bugs in the BrokenBoundedBuffer class
   - Explain what could go wrong for each bug
   - Run with it (replace BoundedBuffer) and observe failures

2. Semaphore Implementation:
   - The SemaphoreBoundedBuffer is provided
   - Verify it works correctly
   - Compare with the condition variable version
   - What are the advantages of each approach?

3. Varying Rates:
   - Modify delay_range parameters in producer/consumer
   - What happens when producers are much faster?
   - What happens when consumers are much faster?
   - How does buffer size affect behavior?

4. Poison Pill Pattern:
   - Implement graceful shutdown without knowing item count in advance
   - Producer sends special "end" message when done
   - Consumer terminates upon receiving end message

5. Statistics:
   - Add tracking for: average wait time, max buffer usage, throughput
   - Use threading.Lock for statistics updates
   - Print statistics at the end

6. Priority Queue:
   - Modify buffer to be a priority queue
   - Items have priority levels
   - Higher priority items are consumed first
   - What synchronization challenges does this add?
""")
