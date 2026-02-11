# Exercise: Process State Transitions

## Objective
Understand how processes transition between states and how the OS manages these transitions.

## Background

Processes move through various states during their lifetime:
- **New**: Being created
- **Ready**: Waiting to be scheduled
- **Running**: Currently executing on CPU
- **Blocked**: Waiting for I/O or event
- **Terminated**: Finished execution

## Exercise 1: State Transition Tracing

Given the following sequence of events for Process P1:
1. P1 is created
2. P1 is scheduled and runs
3. P1 makes a disk read request
4. P2 runs while P1 waits
5. Disk read completes for P1
6. P2's time quantum expires
7. P1 runs and completes

**Task**: Draw a state diagram showing P1's state at each step.

### Your Answer
```
Step 1: _______________
Step 2: _______________
Step 3: _______________
Step 4: _______________
Step 5: _______________
Step 6: _______________
Step 7: _______________
```

## Exercise 2: Multi-Process Scenario

Three processes (A, B, C) execute with the following events:

| Time | Event |
|------|-------|
| 0 | A arrives, starts running |
| 2 | B arrives |
| 3 | A requests I/O |
| 5 | C arrives |
| 6 | A's I/O completes |
| 7 | B requests I/O |
| 9 | B's I/O completes |
| 10 | C completes |
| 12 | A completes |
| 14 | B completes |

**Task**: Fill in the state of each process at each time unit.

| Time | A | B | C |
|------|---|---|---|
| 0 | Running | - | - |
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |
| 6 | | | |
| 7 | | | |
| 8 | | | |
| 9 | | | |
| 10 | | | |
| 11 | | | |
| 12 | | | |
| 13 | | | |
| 14 | | | |

**Assumptions**:
- Round-robin scheduling with time quantum of 2
- Only one process can be Running at a time

## Exercise 3: PCB Analysis

Consider this simplified PCB snapshot:

```
Process A:
  PID: 100
  State: Running
  PC: 0x4005a0
  SP: 0x7fff5000
  Registers: {eax: 42, ebx: 0, ...}
  Open Files: [stdin, stdout, stderr, file.txt]

Process B:
  PID: 101
  State: Ready
  PC: 0x400720
  SP: 0x7fff4000
  Registers: {eax: 10, ebx: 5, ...}
  Open Files: [stdin, stdout, stderr]
```

**Questions**:

1. If the OS decides to context switch from A to B, what information must be saved?

2. After the context switch, what will the CPU's PC and SP registers contain?

3. If A had written "Hello" to file.txt before the switch, and B tries to read file.txt, what will B see? Why?

## Exercise 4: Fork Behavior

Analyze this code:

```c
int main() {
    int x = 0;
    pid_t pid = fork();

    if (pid == 0) {
        x = 1;
        printf("Child: x = %d\n", x);
    } else {
        x = 2;
        printf("Parent: x = %d\n", x);
    }
    printf("PID %d: x = %d\n", getpid(), x);
    return 0;
}
```

**Questions**:

1. How many lines of output will this program produce?

2. List all possible outputs (consider that parent and child can be scheduled in any order).

3. After fork(), is the variable `x` shared between parent and child? Explain.

## Exercise 5: Wait and Exit

```c
int main() {
    pid_t pid = fork();

    if (pid == 0) {
        printf("A\n");
        exit(0);
    } else {
        wait(NULL);
        printf("B\n");
    }
    printf("C\n");
    return 0;
}
```

**Questions**:

1. What is the guaranteed order of outputs?

2. If we remove `wait(NULL)`, what outputs are possible?

3. If the child called `exit(42)` and parent used `wait(&status)`, how would parent retrieve the 42?

## Exercise 6: Process Creation Cost

**Discussion Questions**:

1. Why is fork() potentially expensive? List what must be copied/created.

2. What is copy-on-write (COW) and how does it help?

3. Why might vfork() or posix_spawn() be preferred in some cases?

4. In a web server that needs to handle a request by running a different program, what's the typical pattern? Why is this pattern potentially inefficient?

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1 Solution
```
Step 1: New -> Ready
Step 2: Ready -> Running
Step 3: Running -> Blocked
Step 4: (P1 remains) Blocked
Step 5: Blocked -> Ready
Step 6: (P1 remains) Ready
Step 7: Ready -> Running -> Terminated
```

### Exercise 2 Solution

| Time | A | B | C |
|------|---|---|---|
| 0 | Running | - | - |
| 1 | Running | - | - |
| 2 | Running | Ready | - |
| 3 | Blocked | Running | - |
| 4 | Blocked | Running | - |
| 5 | Blocked | Ready | Running |
| 6 | Ready | Ready | Running |
| 7 | Ready | Blocked | Running |
| 8 | Running | Blocked | Ready |
| 9 | Running | Ready | Ready |
| 10 | Ready | Ready | Terminated |
| 11 | Running | Ready | - |
| 12 | Terminated | Running | - |
| 13 | - | Running | - |
| 14 | - | Terminated | - |

### Exercise 4 Solution

1. 4 lines total (2 from parent, 2 from child)

2. Possible outputs:
   ```
   Child: x = 1      OR      Parent: x = 2
   PID X: x = 1              PID Y: x = 2
   Parent: x = 2             Child: x = 1
   PID Y: x = 2              PID X: x = 1
   ```

3. No, `x` is not shared. fork() creates a copy of the parent's address space. Each process has its own copy of `x`.

### Exercise 5 Solution

1. Guaranteed order: "A" then "B" then "C" (wait ensures parent waits for child)

2. Without wait: Could be "A\nB\nC\n" or "B\nC\nA\n" or "A\nB\nC\n" with A anywhere

3. `WEXITSTATUS(status)` extracts the exit code: `int code = WEXITSTATUS(status);`

</details>
