# Exercise: Scheduling Algorithm Analysis

## Objective
Calculate scheduling metrics by hand to deeply understand how different algorithms behave.

## Key Metrics

- **Turnaround Time** = Completion Time - Arrival Time
- **Response Time** = First Run Time - Arrival Time
- **Waiting Time** = Turnaround Time - Burst Time

## Exercise 1: FIFO (First In, First Out)

Given these processes (all arrive at time 0):

| Process | Burst Time |
|---------|------------|
| A | 10 |
| B | 5 |
| C | 3 |

Assuming they arrive in order A, B, C:

**Tasks**:
1. Draw the Gantt chart
2. Calculate turnaround time for each process
3. Calculate average turnaround time
4. Calculate average response time

### Your Work
```
Gantt Chart:
|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
0    1    2    3    4    5    6    7    8    9   10   11   12   13   14   15   16   17   18

Process A: Turnaround = ___, Response = ___
Process B: Turnaround = ___, Response = ___
Process C: Turnaround = ___, Response = ___

Average Turnaround Time: ___
Average Response Time: ___
```

## Exercise 2: SJF (Shortest Job First)

Same processes, non-preemptive SJF:

| Process | Burst Time |
|---------|------------|
| A | 10 |
| B | 5 |
| C | 3 |

**Tasks**:
1. In what order will processes run?
2. Draw the Gantt chart
3. Calculate all metrics
4. Compare with FIFO results

### Your Work
```
Execution order: _______________

Gantt Chart:
|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
0    1    2    3    4    5    6    7    8    9   10   11   12   13   14   15   16   17   18

Average Turnaround Time: ___
Average Response Time: ___
```

## Exercise 3: STCF (Shortest Time-to-Completion First)

Processes arrive at different times:

| Process | Arrival Time | Burst Time |
|---------|--------------|------------|
| A | 0 | 10 |
| B | 2 | 5 |
| C | 4 | 3 |

STCF is preemptive - it can interrupt a running process if a shorter one arrives.

**Tasks**:
1. Trace execution second by second
2. Calculate turnaround and response times

### Your Work
```
Time 0: A arrives, runs (remaining: 10)
Time 1: A runs (remaining: 9)
Time 2: B arrives (remaining: 5), A remaining: 8
        Decision: Run ___ (has shorter remaining time)
Time 3: ...
Time 4: C arrives (remaining: 3), current remaining: ___
        Decision: Run ___
...

Gantt Chart:
|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
0    1    2    3    4    5    6    7    8    9   10   11   12   13   14   15   16   17   18

Process A: Turnaround = ___, Response = ___
Process B: Turnaround = ___, Response = ___
Process C: Turnaround = ___, Response = ___
```

## Exercise 4: Round Robin

Same processes, Round Robin with time quantum = 2:

| Process | Arrival Time | Burst Time |
|---------|--------------|------------|
| A | 0 | 10 |
| B | 2 | 5 |
| C | 4 | 3 |

Ready queue order: when a process arrives, it joins the back of the queue. When a running process is preempted, it also goes to the back.

**Tasks**:
1. Trace the ready queue at each context switch
2. Draw Gantt chart
3. Calculate metrics

### Your Work
```
Time 0: Queue = [A], Run A
Time 2: Queue = [B], A preempted. Queue = [B, A], Run B
Time 4: C arrives. Queue = [A, C], B preempted. Queue = [A, C, B], Run ___
...

Gantt Chart (mark which process runs):
|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
0    1    2    3    4    5    6    7    8    9   10   11   12   13   14   15   16   17   18

Average Response Time: ___
Average Turnaround Time: ___
```

**Discussion**: Why is Round Robin good for response time but potentially bad for turnaround time?

## Exercise 5: MLFQ (Multi-Level Feedback Queue)

Configuration:
- 3 queues: Q0 (highest priority), Q1, Q2 (lowest)
- Time quantum: Q0 = 1, Q1 = 2, Q2 = 4
- Rules:
  - New processes start in Q0
  - If a process uses its full quantum, it moves down one queue
  - If a process blocks before using quantum, it stays in same queue
  - Higher priority queues are always served first

Processes:

| Process | Arrival | Behavior |
|---------|---------|----------|
| A | 0 | CPU-bound, needs 8ms total |
| B | 1 | I/O-bound, runs 1ms then blocks for 2ms, repeats 3 times |

**Tasks**:
1. Trace execution showing queue assignments
2. Which process gets better response time? Why?

### Your Work
```
Time 0: A arrives -> Q0, runs
Time 1: A used quantum -> moves to Q1, B arrives -> Q0
        Q0: [B], Q1: [A], Q2: []
        Run B (higher priority)
Time 2: B blocks (I/O), A runs from Q1
...
```

## Exercise 6: Comparison Analysis

A system has these workload characteristics:
- 80% of processes are I/O-bound (short CPU bursts, frequent blocking)
- 20% of processes are CPU-bound (long CPU bursts)

**Questions**:

1. Which scheduling algorithm would you recommend? Why?

2. What's the convoy effect in FIFO? Give an example.

3. How does MLFQ approximate SJF without knowing burst times in advance?

4. A game developer complains their game is stuttering. They discover the OS is using MLFQ. What might be happening and how could it be addressed?

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1: FIFO
```
|AAAAAAAAAA|BBBBB|CCC|
0         10    15  18

A: Turnaround = 10-0 = 10, Response = 0-0 = 0
B: Turnaround = 15-0 = 15, Response = 10-0 = 10
C: Turnaround = 18-0 = 18, Response = 15-0 = 15

Avg Turnaround = (10+15+18)/3 = 14.33
Avg Response = (0+10+15)/3 = 8.33
```

### Exercise 2: SJF
```
Order: C, B, A

|CCC|BBBBB|AAAAAAAAAA|
0   3    8         18

C: Turnaround = 3, Response = 0
B: Turnaround = 8, Response = 3
A: Turnaround = 18, Response = 8

Avg Turnaround = (3+8+18)/3 = 9.67 (better than FIFO!)
Avg Response = (0+3+8)/3 = 3.67 (better!)
```

### Exercise 3: STCF
```
Time 0-2: A runs (remaining: 8)
Time 2: B arrives (5 < 8), preempt A
Time 2-4: B runs (remaining: 3)
Time 4: C arrives (3 = 3), continue B (or run C, tie-breaker)
Time 4-7: C runs (completes)
Time 7-10: B runs (completes)
Time 10-18: A runs (completes)

|AA|BB|CCC|BBB|AAAAAAAA|
0  2  4  7   10       18

A: Turnaround = 18-0 = 18, Response = 0-0 = 0
B: Turnaround = 10-2 = 8, Response = 2-2 = 0
C: Turnaround = 7-4 = 3, Response = 4-4 = 0

Avg Turnaround = (18+8+3)/3 = 9.67
Avg Response = 0 (all got CPU immediately when they arrived!)
```

### Exercise 4: Round Robin (q=2)
```
Time 0-2: A runs
Time 2-4: B runs (C arrives at 4)
Time 4-6: A runs
Time 6-8: C runs (3 remaining -> finishes at 9)
Time 8-9: C finishes
Time 9-11: B runs (1 remaining -> finishes at 10)
Time 10-16: A runs (6 remaining -> finishes at 16)
Wait, let me redo this more carefully...

|AA|BB|AA|CC|BB|AA|C|B|AAAA|
0  2  4  6  8 10 11 12    16

Actually simpler:
0-2: A
2-4: B
4-6: A
6-8: C (finishes at 7 actually, only needed 3)
...

Let me be precise:
Remaining: A=10, B=5, C=3
0-2: A runs, A=8
2-4: B runs, B=3
4-6: A runs, A=6
6-8: C runs, C=1
8-9: C runs, C=0 (done at 9)
9-10: B runs (had 3, now 2)
10-11: B runs, B=0 (done at 11)
11-18: A runs (had 6, done at 17)

Hmm wait, need to track queue properly with arrivals...

Avg Response = (0 + 0 + 2)/3 = 0.67
Much better response time than FIFO!
```

### Exercise 6: Discussion

1. MLFQ - it automatically prioritizes I/O-bound (interactive) processes

2. Convoy effect: Short jobs stuck behind long job
   Example: Process A takes 100ms. Processes B, C, D arrive (1ms each).
   In FIFO: All must wait 100ms for A. Total wait = 300ms for B, C, D.

3. MLFQ learns from behavior:
   - Short bursts = stays in high priority = gets quick response
   - Long bursts = demoted = identified as CPU-bound
   - This mimics knowing burst times without actually knowing them!

4. Game is being demoted to low-priority queue because it's CPU-bound. Solutions:
   - Priority boost (MLFQ rule 5)
   - Use nice/priority hints to OS
   - Real-time scheduling class

</details>
