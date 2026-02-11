# Processes

The process is the fundamental abstraction for CPU virtualization. Understanding processes is essential for comprehending how operating systems create the illusion of multiple programs running simultaneously.

## Learning Objectives

After completing this section, you will be able to:

1. Explain the process abstraction and its role in CPU virtualization
2. Describe process states and state transitions
3. Implement and analyze different CPU scheduling algorithms
4. Use process-related system calls (fork, exec, wait, exit)
5. Understand the concept of limited direct execution

## Key Concepts

### What is a Process?

A **process** is a running program. It includes:

- **Machine state**: Memory (address space), registers, program counter
- **Context**: Open files, current directory, user credentials
- The process is the OS's abstraction for execution

### Process States

```
                  +----------+
                  |   New    |
                  +----+-----+
                       |
                       v
              +--------+--------+
              |      Ready      |<-------+
              +--------+--------+        |
                       |                 |
                       | Scheduled       | I/O Complete
                       v                 |
              +--------+--------+        |
              |     Running     +--------+
              +--------+--------+        |
                       |                 |
                       | I/O Request     |
                       v                 |
              +--------+--------+        |
              |     Blocked     +--------+
              +--------+--------+
                       |
                       v
                  +----+-----+
                  |Terminated|
                  +----------+
```

### Limited Direct Execution

The OS runs programs directly on the CPU but with restrictions:

1. **User mode vs Kernel mode**: Privileged operations require mode switch
2. **System calls**: Controlled entry into kernel for OS services
3. **Timer interrupts**: Allow OS to regain control periodically
4. **Context switching**: Save/restore process state

### Process Control Block (PCB)

```c
struct pcb {
    int pid;                    // Process ID
    int state;                  // Process state
    int priority;               // Scheduling priority
    void *program_counter;      // Where to resume execution
    void *registers;            // Saved register values
    void *stack_pointer;        // Stack pointer
    struct memory_info *memory; // Memory management info
    struct file_table *files;   // Open file descriptors
    struct pcb *parent;         // Parent process
    struct list children;       // Child processes
};
```

### CPU Scheduling Algorithms

| Algorithm   | Preemptive | Starvation | Overhead | Use Case               |
| ----------- | ---------- | ---------- | -------- | ---------------------- |
| FIFO        | No         | Yes        | Low      | Batch systems          |
| SJF         | No         | Yes        | Medium   | When burst times known |
| STCF        | Yes        | Yes        | Medium   | Interactive + batch    |
| Round Robin | Yes        | No         | Higher   | Time-sharing           |
| MLFQ        | Yes        | No         | Highest  | General purpose        |

### Key Metrics

- **Turnaround time**: T_completion - T_arrival
- **Response time**: T_first_run - T_arrival
- **Fairness**: How evenly CPU time is distributed
- **Throughput**: Jobs completed per unit time

## Process API

### fork()

```c
pid_t pid = fork();
if (pid == 0) {
    // Child process
} else if (pid > 0) {
    // Parent process (pid is child's PID)
} else {
    // Error
}
```

### exec()

```c
execvp(program, args);  // Replace current process image
```

### wait()

```c
int status;
pid_t child = wait(&status);  // Wait for any child
pid_t specific = waitpid(pid, &status, options);  // Wait for specific child
```

## OSTEP Readings

1. Chapter 4: The Abstraction: The Process
2. Chapter 5: Interlude: Process API
3. Chapter 6: Mechanism: Limited Direct Execution
4. Chapter 7: Scheduling: Introduction
5. Chapter 8: Scheduling: The Multi-Level Feedback Queue

## Exercises

### Conceptual Exercises

1. **[process_states.md](./exercises/process_states.md)**: Trace process state transitions
2. **[scheduling_analysis.md](./exercises/scheduling_analysis.md)**: Calculate scheduling metrics by hand

### Implementation Exercises

1. **[scheduler_sim.py](./exercises/scheduler_sim.py)**: Implement and compare scheduling algorithms
2. **[fork_exercises.c](./exercises/fork_exercises.c)**: Practice with fork/exec/wait

## Key Insights

1. **Process vs Program**: A program is static code; a process is its execution
2. **Context switch cost**: Saving/restoring state + cache/TLB effects
3. **Scheduling tradeoffs**: Response time vs turnaround time vs fairness
4. **MLFQ insight**: Use past behavior to predict future behavior
5. **Fork copies everything**: But copy-on-write makes it efficient

## Common Pitfalls

1. Forgetting that fork() returns twice (once in each process)
2. Zombie processes (parent doesn't wait for children)
3. Not handling exec() failures (execution continues in original process)
4. Assuming scheduling order when it's non-deterministic
