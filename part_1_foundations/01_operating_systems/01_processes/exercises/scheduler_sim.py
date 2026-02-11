"""
CPU Scheduler Simulator — FIFO, SJF, Round Robin, and MLFQ.

Implement four scheduling algorithms and compare them on identical workloads.
Measure turnaround time, response time, and fairness.

System Design Connection:
    Understanding scheduling trade-offs helps you reason about Kubernetes
    resource requests/limits, pod priority classes, and preemption policies.
    The MLFQ principle — "use past behavior to predict future behavior" —
    appears in load balancer algorithms (least-connections), cache eviction
    (LRU), and autoscaling policies.

    After implementing, consider:
    - How does K8s pod scheduling differ from CPU scheduling?
    - K8s is a bin-packing problem (fit resources), not a time-sharing problem.
    - Pods don't preempt easily. Affinity rules add constraints OS schedulers
      don't have.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class SchedulingAlgorithm(Enum):
    """Available scheduling algorithms."""
    FIFO = "fifo"
    SJF = "sjf"
    ROUND_ROBIN = "round_robin"
    MLFQ = "mlfq"


@dataclass
class Process:
    """A process to be scheduled.

    Attributes:
        pid: Unique process identifier.
        arrival_time: Time unit when the process arrives in the ready queue.
        burst_time: Total CPU time required to complete the process.
        priority: Optional priority (lower number = higher priority).
    """
    pid: int
    arrival_time: int
    burst_time: int
    priority: int = 0


@dataclass
class SchedulingResult:
    """Result of scheduling a single process.

    Attributes:
        pid: Process identifier.
        arrival_time: When the process arrived.
        start_time: When the process first got CPU time.
        completion_time: When the process finished execution.
        turnaround_time: completion_time - arrival_time.
        response_time: start_time - arrival_time.
        waiting_time: turnaround_time - burst_time.
    """
    pid: int
    arrival_time: int
    start_time: int
    completion_time: int
    turnaround_time: int
    response_time: int
    waiting_time: int


@dataclass
class SchedulerMetrics:
    """Aggregate metrics for a scheduling run.

    Attributes:
        algorithm: The scheduling algorithm used.
        results: Per-process scheduling results.
        avg_turnaround: Average turnaround time across all processes.
        avg_response: Average response time across all processes.
        avg_waiting: Average waiting time across all processes.
        throughput: Processes completed per unit time.
        cpu_utilization: Fraction of time the CPU was busy (0.0 to 1.0).
        timeline: List of (time, pid) tuples showing which process ran at each time unit.
            pid is None if the CPU was idle.
    """
    algorithm: SchedulingAlgorithm
    results: list[SchedulingResult]
    avg_turnaround: float
    avg_response: float
    avg_waiting: float
    throughput: float
    cpu_utilization: float
    timeline: list[tuple[int, Optional[int]]]


@dataclass
class MLFQConfig:
    """Configuration for the Multi-Level Feedback Queue scheduler.

    Attributes:
        num_queues: Number of priority queues (e.g., 4).
        time_quantums: Time quantum for each queue level (e.g., [2, 4, 8, 16]).
            Lower index = higher priority = shorter quantum.
        boost_interval: After this many time units, all processes move to the
            highest priority queue (prevents starvation).
    """
    num_queues: int = 4
    time_quantums: list[int] = field(default_factory=lambda: [2, 4, 8, 16])
    boost_interval: int = 50


def schedule_fifo(processes: list[Process]) -> SchedulerMetrics:
    """Schedule processes using First-In-First-Out (FIFO/FCFS).

    Processes run in order of arrival. Once a process starts, it runs to
    completion (non-preemptive).

    Args:
        processes: List of processes to schedule. May arrive at different times.

    Returns:
        SchedulerMetrics with per-process results and aggregate metrics.

    HINT: Sort by arrival_time, then process in order. Track current_time.
    If no process has arrived yet, advance time to the next arrival.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def schedule_sjf(processes: list[Process]) -> SchedulerMetrics:
    """Schedule processes using Shortest Job First (SJF).

    Non-preemptive: when the CPU is free, pick the arrived process with the
    shortest burst_time. Ties broken by arrival_time, then by pid.

    Args:
        processes: List of processes to schedule. May arrive at different times.

    Returns:
        SchedulerMetrics with per-process results and aggregate metrics.

    HINT: Maintain a ready queue of arrived processes. At each scheduling
    decision point (when CPU is free), pick the shortest burst from the
    ready queue. If ready queue is empty, advance time to next arrival.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def schedule_round_robin(
    processes: list[Process],
    time_quantum: int = 2
) -> SchedulerMetrics:
    """Schedule processes using Round Robin.

    Preemptive: each process gets time_quantum time units. If it doesn't
    finish, it goes to the back of the ready queue.

    Args:
        processes: List of processes to schedule. May arrive at different times.
        time_quantum: Maximum time each process runs before being preempted.

    Returns:
        SchedulerMetrics with per-process results and aggregate metrics.

    HINT: Use a queue (deque). At each quantum boundary:
    1. Add any newly-arrived processes to the queue.
    2. If the current process hasn't finished, put it back in the queue.
    3. Take the next process from the front of the queue.
    Track remaining_time for each process to know when it completes.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def schedule_mlfq(
    processes: list[Process],
    config: Optional[MLFQConfig] = None
) -> SchedulerMetrics:
    """Schedule processes using Multi-Level Feedback Queue (MLFQ).

    Rules:
    1. New processes enter at the highest priority queue (queue 0).
    2. If a process uses its entire time quantum, it's demoted to the
       next lower priority queue.
    3. If a process voluntarily yields (completes before quantum expires),
       it stays at the same priority level.
    4. Higher priority queues are always served first.
    5. Within each queue, scheduling is Round Robin with that queue's
       time quantum.
    6. After boost_interval time units, all processes are moved to the
       highest priority queue (prevents starvation).

    Args:
        processes: List of processes to schedule.
        config: MLFQ configuration. Uses default if None.

    Returns:
        SchedulerMetrics with per-process results and aggregate metrics.

    HINT: Maintain a list of queues (one per priority level). Each queue
    is a deque of processes. The scheduling loop:
    1. Check for priority boost (every boost_interval time units).
    2. Find the highest non-empty queue.
    3. Run the front process for that queue's time quantum.
    4. If it used the full quantum without finishing, demote it.
    5. Add newly-arrived processes to queue 0.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def compare_algorithms(
    processes: list[Process],
    time_quantum: int = 2,
    mlfq_config: Optional[MLFQConfig] = None
) -> dict[SchedulingAlgorithm, SchedulerMetrics]:
    """Run all four scheduling algorithms on the same workload and compare.

    Args:
        processes: List of processes to schedule.
        time_quantum: Time quantum for Round Robin.
        mlfq_config: Configuration for MLFQ.

    Returns:
        Dictionary mapping algorithm to its metrics.

    HINT: Run each algorithm on a copy of the process list (they shouldn't
    modify the originals). Return all four results for comparison.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def format_comparison(results: dict[SchedulingAlgorithm, SchedulerMetrics]) -> str:
    """Format comparison results as a readable table.

    Args:
        results: Output from compare_algorithms().

    Returns:
        A formatted string showing a comparison table of all algorithms.

    HINT: Create a table with columns: Algorithm, Avg Turnaround, Avg Response,
    Avg Waiting, Throughput, CPU Utilization. Include the timeline visualization.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
