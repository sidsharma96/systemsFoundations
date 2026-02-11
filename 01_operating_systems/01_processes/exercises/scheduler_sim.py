#!/usr/bin/env python3
"""
Process Scheduler Simulation

This module implements various CPU scheduling algorithms to help understand
their behavior and trade-offs. Run the simulation to compare metrics across
different algorithms.

OSTEP Reference: Chapters 7-8

Usage:
    python scheduler_sim.py [--algorithm ALGO] [--quantum Q] [--workload FILE]

Exercises:
    1. Implement the MLFQ scheduler (marked with TODO)
    2. Add priority aging to prevent starvation
    3. Create a workload that shows the convoy effect
    4. Modify RR to use different quanta and observe effects
"""

from dataclasses import dataclass, field
from typing import List, Optional, Callable
from enum import Enum
from collections import deque
import heapq


class ProcessState(Enum):
    NEW = "new"
    READY = "ready"
    RUNNING = "running"
    BLOCKED = "blocked"
    TERMINATED = "terminated"


@dataclass
class Process:
    """Represents a process in the system."""
    pid: int
    arrival_time: int
    burst_time: int
    priority: int = 0

    # Runtime state (not set at creation)
    remaining_time: int = field(init=False)
    state: ProcessState = field(default=ProcessState.NEW)
    first_run_time: Optional[int] = None
    completion_time: Optional[int] = None

    def __post_init__(self):
        self.remaining_time = self.burst_time

    @property
    def turnaround_time(self) -> Optional[int]:
        if self.completion_time is None:
            return None
        return self.completion_time - self.arrival_time

    @property
    def response_time(self) -> Optional[int]:
        if self.first_run_time is None:
            return None
        return self.first_run_time - self.arrival_time

    @property
    def waiting_time(self) -> Optional[int]:
        if self.turnaround_time is None:
            return None
        return self.turnaround_time - self.burst_time


@dataclass
class SchedulerMetrics:
    """Aggregated metrics from a scheduling simulation."""
    algorithm: str
    avg_turnaround: float
    avg_response: float
    avg_waiting: float
    total_time: int
    context_switches: int
    timeline: List[tuple]  # (time, pid) pairs showing who ran when

    def __str__(self) -> str:
        return (
            f"{self.algorithm}:\n"
            f"  Avg Turnaround Time: {self.avg_turnaround:.2f}\n"
            f"  Avg Response Time:   {self.avg_response:.2f}\n"
            f"  Avg Waiting Time:    {self.avg_waiting:.2f}\n"
            f"  Total Time:          {self.total_time}\n"
            f"  Context Switches:    {self.context_switches}"
        )


class Scheduler:
    """Base class for CPU schedulers."""

    def __init__(self, processes: List[Process]):
        # Create deep copies so we can run multiple algorithms on same data
        self.processes = [
            Process(p.pid, p.arrival_time, p.burst_time, p.priority)
            for p in processes
        ]
        self.time = 0
        self.timeline = []
        self.context_switches = 0
        self.current_process: Optional[Process] = None

    def get_ready_processes(self) -> List[Process]:
        """Get all processes that have arrived and are ready."""
        return [
            p for p in self.processes
            if p.arrival_time <= self.time and p.state in (ProcessState.NEW, ProcessState.READY)
        ]

    def run_process(self, process: Process, time_slice: int = 1) -> None:
        """Run a process for the given time slice."""
        if process != self.current_process:
            if self.current_process is not None:
                self.context_switches += 1
            self.current_process = process

        if process.first_run_time is None:
            process.first_run_time = self.time

        process.state = ProcessState.RUNNING

        run_time = min(time_slice, process.remaining_time)
        for _ in range(run_time):
            self.timeline.append((self.time, process.pid))
            self.time += 1
            process.remaining_time -= 1

        if process.remaining_time == 0:
            process.state = ProcessState.TERMINATED
            process.completion_time = self.time
        else:
            process.state = ProcessState.READY

    def all_done(self) -> bool:
        """Check if all processes have completed."""
        return all(p.state == ProcessState.TERMINATED for p in self.processes)

    def advance_to_next_arrival(self) -> None:
        """If no processes are ready, advance time to next arrival."""
        pending = [p for p in self.processes if p.arrival_time > self.time and p.state == ProcessState.NEW]
        if pending:
            next_arrival = min(p.arrival_time for p in pending)
            while self.time < next_arrival:
                self.timeline.append((self.time, None))  # CPU idle
                self.time += 1

    def select_next(self) -> Optional[Process]:
        """Select the next process to run. Override in subclasses."""
        raise NotImplementedError

    def run(self) -> SchedulerMetrics:
        """Run the scheduling simulation."""
        while not self.all_done():
            ready = self.get_ready_processes()
            if not ready:
                self.advance_to_next_arrival()
                continue

            process = self.select_next()
            if process:
                self.run_process(process)

        return self._compute_metrics()

    def _compute_metrics(self) -> SchedulerMetrics:
        """Compute final metrics after simulation."""
        turnarounds = [p.turnaround_time for p in self.processes]
        responses = [p.response_time for p in self.processes]
        waitings = [p.waiting_time for p in self.processes]

        return SchedulerMetrics(
            algorithm=self.__class__.__name__,
            avg_turnaround=sum(turnarounds) / len(turnarounds),
            avg_response=sum(responses) / len(responses),
            avg_waiting=sum(waitings) / len(waitings),
            total_time=self.time,
            context_switches=self.context_switches,
            timeline=self.timeline
        )


class FIFO(Scheduler):
    """First In, First Out (FCFS) scheduler."""

    def select_next(self) -> Optional[Process]:
        ready = self.get_ready_processes()
        if not ready:
            return None
        # Select process that arrived first (already in ready state)
        ready.sort(key=lambda p: (p.arrival_time, p.pid))
        return ready[0]

    def run(self) -> SchedulerMetrics:
        """FIFO runs each process to completion."""
        while not self.all_done():
            ready = self.get_ready_processes()
            if not ready:
                self.advance_to_next_arrival()
                continue

            process = self.select_next()
            if process:
                # Run until completion (non-preemptive)
                self.run_process(process, process.remaining_time)

        return self._compute_metrics()


class SJF(Scheduler):
    """Shortest Job First (non-preemptive)."""

    def select_next(self) -> Optional[Process]:
        ready = self.get_ready_processes()
        if not ready:
            return None
        # Select shortest job
        ready.sort(key=lambda p: (p.burst_time, p.arrival_time, p.pid))
        return ready[0]

    def run(self) -> SchedulerMetrics:
        """SJF runs each selected process to completion."""
        while not self.all_done():
            ready = self.get_ready_processes()
            if not ready:
                self.advance_to_next_arrival()
                continue

            process = self.select_next()
            if process:
                self.run_process(process, process.remaining_time)

        return self._compute_metrics()


class STCF(Scheduler):
    """Shortest Time-to-Completion First (preemptive SJF)."""

    def select_next(self) -> Optional[Process]:
        ready = self.get_ready_processes()
        if not ready:
            return None
        # Select process with shortest remaining time
        ready.sort(key=lambda p: (p.remaining_time, p.arrival_time, p.pid))
        return ready[0]

    def run(self) -> SchedulerMetrics:
        """STCF can preempt at each time unit if shorter job arrives."""
        while not self.all_done():
            ready = self.get_ready_processes()
            if not ready:
                self.advance_to_next_arrival()
                continue

            process = self.select_next()
            if process:
                # Only run for 1 time unit, then re-evaluate
                self.run_process(process, 1)

        return self._compute_metrics()


class RoundRobin(Scheduler):
    """Round Robin scheduler with configurable time quantum."""

    def __init__(self, processes: List[Process], quantum: int = 2):
        super().__init__(processes)
        self.quantum = quantum
        self.ready_queue = deque()
        self.in_queue = set()

    def add_new_arrivals(self) -> None:
        """Add newly arrived processes to the ready queue."""
        for p in self.processes:
            if (p.arrival_time <= self.time and
                p.state == ProcessState.NEW and
                p.pid not in self.in_queue):
                p.state = ProcessState.READY
                self.ready_queue.append(p)
                self.in_queue.add(p.pid)

    def run(self) -> SchedulerMetrics:
        """Run Round Robin scheduling."""
        while not self.all_done():
            self.add_new_arrivals()

            if not self.ready_queue:
                self.advance_to_next_arrival()
                continue

            process = self.ready_queue.popleft()

            # Track first run
            if process.first_run_time is None:
                process.first_run_time = self.time

            # Run for quantum or until done
            run_time = min(self.quantum, process.remaining_time)

            if process != self.current_process:
                if self.current_process is not None:
                    self.context_switches += 1
                self.current_process = process

            process.state = ProcessState.RUNNING

            for _ in range(run_time):
                self.timeline.append((self.time, process.pid))
                self.time += 1
                process.remaining_time -= 1
                # Check for new arrivals during execution
                self.add_new_arrivals()

            if process.remaining_time == 0:
                process.state = ProcessState.TERMINATED
                process.completion_time = self.time
            else:
                process.state = ProcessState.READY
                self.ready_queue.append(process)

        return self._compute_metrics()


class MLFQ(Scheduler):
    """
    Multi-Level Feedback Queue scheduler.

    TODO: Complete this implementation!

    Rules (from OSTEP Chapter 8):
    1. If Priority(A) > Priority(B), A runs
    2. If Priority(A) == Priority(B), A and B run in RR
    3. New jobs start at highest priority
    4. If a job uses its entire time slice, priority is reduced
    5. After some time period S, move all jobs to highest priority (boost)
    """

    def __init__(self, processes: List[Process],
                 num_queues: int = 3,
                 base_quantum: int = 1,
                 boost_interval: int = 50):
        super().__init__(processes)
        self.num_queues = num_queues
        self.base_quantum = base_quantum
        self.boost_interval = boost_interval

        # Queues: index 0 is highest priority
        self.queues = [deque() for _ in range(num_queues)]
        self.process_priority = {}  # pid -> queue index
        self.time_in_level = {}     # pid -> time spent at current level
        self.last_boost = 0

    def get_quantum(self, queue_level: int) -> int:
        """Get time quantum for a given queue level."""
        return self.base_quantum * (2 ** queue_level)

    def run(self) -> SchedulerMetrics:
        """
        TODO: Implement MLFQ scheduling.

        Hints:
        1. New processes go to queue 0 (highest priority)
        2. When running, always pick from highest non-empty queue
        3. Track how much time each process has used at its level
        4. If process uses full quantum, demote it
        5. Periodically boost all processes to queue 0
        """
        # YOUR IMPLEMENTATION HERE

        # For now, fall back to Round Robin behavior
        rr = RoundRobin(self.processes, self.base_quantum)
        return rr.run()


def create_sample_workload() -> List[Process]:
    """Create a sample workload for testing."""
    return [
        Process(pid=1, arrival_time=0, burst_time=10),
        Process(pid=2, arrival_time=2, burst_time=5),
        Process(pid=3, arrival_time=4, burst_time=3),
    ]


def create_convoy_workload() -> List[Process]:
    """
    Create a workload that demonstrates the convoy effect.

    One long job followed by many short jobs.
    """
    return [
        Process(pid=1, arrival_time=0, burst_time=100),  # Long job
        Process(pid=2, arrival_time=1, burst_time=2),     # Short job
        Process(pid=3, arrival_time=2, burst_time=2),     # Short job
        Process(pid=4, arrival_time=3, burst_time=2),     # Short job
        Process(pid=5, arrival_time=4, burst_time=2),     # Short job
    ]


def visualize_timeline(metrics: SchedulerMetrics) -> str:
    """Create a simple ASCII visualization of the schedule."""
    if not metrics.timeline:
        return "No timeline data"

    # Group consecutive runs by same process
    runs = []
    current_pid = None
    start_time = 0

    for time, pid in metrics.timeline:
        if pid != current_pid:
            if current_pid is not None:
                runs.append((start_time, time, current_pid))
            current_pid = pid
            start_time = time

    # Don't forget the last run
    if current_pid is not None:
        runs.append((start_time, metrics.total_time, current_pid))

    # Create visualization
    lines = [f"\n{metrics.algorithm} Timeline:"]

    # Time axis
    time_axis = "|"
    for t in range(0, metrics.total_time + 1, 5):
        time_axis += f"{t:<5}"
    lines.append(time_axis)

    # Process runs
    for start, end, pid in runs:
        if pid is None:
            label = "-"
        else:
            label = str(pid)
        bar = " " * start + label * (end - start)
        lines.append(f"|{bar}")

    return "\n".join(lines)


def compare_algorithms(processes: List[Process], quantum: int = 2) -> None:
    """Run all scheduling algorithms and compare results."""
    print("=" * 60)
    print("SCHEDULING ALGORITHM COMPARISON")
    print("=" * 60)
    print("\nWorkload:")
    for p in processes:
        print(f"  P{p.pid}: arrival={p.arrival_time}, burst={p.burst_time}")
    print()

    algorithms = [
        ("FIFO", lambda: FIFO(processes)),
        ("SJF", lambda: SJF(processes)),
        ("STCF", lambda: STCF(processes)),
        (f"RR(q={quantum})", lambda: RoundRobin(processes, quantum)),
    ]

    results = []
    for name, create_scheduler in algorithms:
        scheduler = create_scheduler()
        metrics = scheduler.run()
        results.append(metrics)
        print(metrics)
        print(visualize_timeline(metrics))
        print()

    # Summary comparison
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"{'Algorithm':<15} {'Turnaround':>12} {'Response':>12} {'Switches':>10}")
    print("-" * 60)
    for m in results:
        print(f"{m.algorithm:<15} {m.avg_turnaround:>12.2f} {m.avg_response:>12.2f} {m.context_switches:>10}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="CPU Scheduler Simulation")
    parser.add_argument("--quantum", type=int, default=2, help="Time quantum for RR")
    parser.add_argument("--convoy", action="store_true", help="Use convoy effect workload")
    args = parser.parse_args()

    if args.convoy:
        print("\n*** CONVOY EFFECT DEMONSTRATION ***\n")
        workload = create_convoy_workload()
    else:
        workload = create_sample_workload()

    compare_algorithms(workload, args.quantum)

    print("\n" + "=" * 60)
    print("EXERCISES")
    print("=" * 60)
    print("""
1. Run with --convoy flag to see the convoy effect:
   python scheduler_sim.py --convoy

   Observe how FIFO performs poorly compared to other algorithms.

2. Try different quantum values:
   python scheduler_sim.py --quantum 1
   python scheduler_sim.py --quantum 5

   What happens to context switches and response time?

3. Implement the MLFQ scheduler (see the TODO in the code).

4. Create a workload where SJF and STCF produce different results.
   (Hint: consider arrival times)

5. Add priority aging to MLFQ to prevent starvation.
""")
