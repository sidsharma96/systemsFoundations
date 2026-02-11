# Concurrency

Concurrency enables multiple threads to execute within the same process, sharing memory and resources. Understanding concurrency primitives is essential for writing correct multi-threaded programs.

## Learning Objectives

After completing this section, you will be able to:

1. Explain the difference between processes and threads
2. Identify and prevent race conditions
3. Implement and use locks correctly
4. Use condition variables for thread coordination
5. Solve classic synchronization problems
6. Understand deadlock conditions and prevention

## Key Concepts

### Threads vs Processes

| Aspect | Process | Thread |
|--------|---------|--------|
| Address Space | Separate | Shared |
| Creation Cost | High (fork) | Low |
| Communication | IPC (pipes, sockets) | Shared memory |
| Isolation | Strong | Weak |
| Context Switch | Expensive | Cheaper |

### Thread State

Each thread has its own:
- Program counter
- Registers
- Stack

Threads share:
- Code (text segment)
- Data (global variables)
- Heap
- Open files

### Race Conditions

A **race condition** occurs when the outcome depends on the timing of thread execution.

```c
// Dangerous! Both threads read-modify-write simultaneously
int counter = 0;

void *thread_func(void *arg) {
    for (int i = 0; i < 1000000; i++) {
        counter++;  // NOT atomic!
    }
    return NULL;
}
```

The increment operation is actually three steps:
1. Load counter into register
2. Increment register
3. Store register back to counter

### Critical Section

A **critical section** is code that accesses shared resources and must not be executed by multiple threads simultaneously.

Requirements for correct critical sections:
1. **Mutual Exclusion**: Only one thread at a time
2. **Progress**: If no thread is in CS, one waiting thread can enter
3. **Bounded Waiting**: A thread can't wait forever

### Locks (Mutexes)

```c
pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

void *thread_func(void *arg) {
    pthread_mutex_lock(&lock);
    // Critical section
    counter++;
    pthread_mutex_unlock(&lock);
    return NULL;
}
```

Lock implementations:
- **Spin locks**: Busy-wait (good for short critical sections)
- **Blocking locks**: Sleep and wake up (good for long critical sections)

### Condition Variables

Allow threads to wait for a condition to become true.

```c
pthread_cond_t cond = PTHREAD_COND_INITIALIZER;
pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
int ready = 0;

// Waiting thread
pthread_mutex_lock(&lock);
while (!ready) {
    pthread_cond_wait(&cond, &lock);  // Releases lock, waits, reacquires
}
// Proceed with work
pthread_mutex_unlock(&lock);

// Signaling thread
pthread_mutex_lock(&lock);
ready = 1;
pthread_cond_signal(&cond);
pthread_mutex_unlock(&lock);
```

**Key rule**: Always use `while`, not `if`, for the condition check (spurious wakeups).

### Semaphores

A semaphore is a counter with atomic operations:
- **wait (P)**: Decrement, block if result < 0
- **post (V)**: Increment, wake one waiting thread

```c
sem_t sem;
sem_init(&sem, 0, 1);  // Initial value = 1 (binary semaphore = mutex)

sem_wait(&sem);  // Enter critical section
// Critical section
sem_post(&sem);  // Exit critical section
```

### Classic Synchronization Problems

1. **Producer-Consumer (Bounded Buffer)**
   - Producers add items to a buffer
   - Consumers remove items
   - Buffer has limited capacity

2. **Readers-Writers**
   - Multiple readers can read simultaneously
   - Writers need exclusive access
   - Variants: reader priority, writer priority

3. **Dining Philosophers**
   - N philosophers, N forks
   - Need two forks to eat
   - Demonstrates deadlock potential

### Deadlock

Four conditions for deadlock (all must hold):
1. **Mutual Exclusion**: Resources can't be shared
2. **Hold and Wait**: Hold one resource, wait for another
3. **No Preemption**: Resources can't be forcibly taken
4. **Circular Wait**: Circular chain of waiting

Prevention strategies:
- Lock ordering (prevents circular wait)
- Try-lock with backoff
- Deadlock detection and recovery

## OSTEP Readings

1. Chapter 26: Concurrency: An Introduction
2. Chapter 27: Interlude: Thread API
3. Chapter 28: Locks
4. Chapter 29: Lock-based Concurrent Data Structures
5. Chapter 30: Condition Variables
6. Chapter 31: Semaphores
7. Chapter 32: Common Concurrency Problems
8. Chapter 33: Event-based Concurrency

## Exercises

### Conceptual Exercises

1. **[race_conditions.md](./exercises/race_conditions.md)**: Identify and fix race conditions
2. **[deadlock_analysis.md](./exercises/deadlock_analysis.md)**: Analyze deadlock scenarios

### Implementation Exercises

1. **[locks_impl.c](./exercises/locks_impl.c)**: Implement different lock types
2. **[producer_consumer.py](./exercises/producer_consumer.py)**: Classic synchronization problem

## Key Insights

1. **Shared mutable state is dangerous**: Minimize it when possible
2. **Locks protect invariants**: Think about what invariant the lock maintains
3. **Always hold locks for the minimum time**: Reduces contention
4. **Condition variables need mutexes**: The condition check and wait must be atomic
5. **Deadlock is about lock ordering**: Consistent ordering prevents deadlock

## Common Pitfalls

1. Not protecting all accesses to shared data
2. Using `if` instead of `while` with condition variables
3. Releasing locks in wrong order
4. Deadlock from nested locks with inconsistent ordering
5. Data races from missing memory barriers (in lock-free code)
