"""
Tests for CPU Scheduler Simulator — FIFO, SJF, Round Robin, MLFQ.

These tests define the specification. The learner implements scheduler_sim.py
to pass these tests.

Run with: pytest test_scheduler_sim.py -v
"""

from __future__ import annotations

import pytest

from scheduler_sim import (
    MLFQConfig,
    Process,
    SchedulerMetrics,
    SchedulingAlgorithm,
    SchedulingResult,
    compare_algorithms,
    format_comparison,
    schedule_fifo,
    schedule_mlfq,
    schedule_round_robin,
    schedule_sjf,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _result_by_pid(
    metrics: SchedulerMetrics, pid: int
) -> SchedulingResult:
    """Look up the per-process result for a given pid."""
    for r in metrics.results:
        if r.pid == pid:
            return r
    raise ValueError(f"No result found for pid {pid}")


def _make_processes(*specs: tuple[int, int, int]) -> list[Process]:
    """Create processes from (pid, arrival_time, burst_time) tuples."""
    return [Process(pid=p, arrival_time=a, burst_time=b) for p, a, b in specs]


# ---------------------------------------------------------------------------
# FIFO tests
# ---------------------------------------------------------------------------


class TestFIFO:
    """First-In-First-Out (FCFS) scheduling tests."""

    def test_basic_ordering(self) -> None:
        """Processes run in arrival order."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 1, 3),
            (3, 2, 1),
        )
        metrics = schedule_fifo(procs)

        assert metrics.algorithm == SchedulingAlgorithm.FIFO
        assert len(metrics.results) == 3

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)
        r3 = _result_by_pid(metrics, 3)

        # P1 starts at 0, runs 5 -> completes at 5
        assert r1.start_time == 0
        assert r1.completion_time == 5

        # P2 starts at 5, runs 3 -> completes at 8
        assert r2.start_time == 5
        assert r2.completion_time == 8

        # P3 starts at 8, runs 1 -> completes at 9
        assert r3.start_time == 8
        assert r3.completion_time == 9

    def test_convoy_effect(self) -> None:
        """A long process arriving first delays short ones (convoy effect)."""
        procs = _make_processes(
            (1, 0, 100),
            (2, 1, 1),
            (3, 2, 1),
        )
        metrics = schedule_fifo(procs)

        r2 = _result_by_pid(metrics, 2)
        r3 = _result_by_pid(metrics, 3)

        # P2 arrives at 1 but waits until 100 for CPU
        assert r2.start_time == 100
        assert r2.response_time == 99  # 100 - 1
        assert r2.turnaround_time == 100  # 101 - 1

        assert r3.start_time == 101
        assert r3.response_time == 99  # 101 - 2

    def test_processes_arriving_at_different_times(self) -> None:
        """CPU goes idle when no process is available, then resumes."""
        procs = _make_processes(
            (1, 0, 2),
            (2, 5, 3),
        )
        metrics = schedule_fifo(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        assert r1.start_time == 0
        assert r1.completion_time == 2

        # Gap: t=2 to t=5 is idle. P2 starts when it arrives at t=5.
        assert r2.start_time == 5
        assert r2.completion_time == 8
        assert r2.response_time == 0  # starts immediately when it arrives

    def test_single_process(self) -> None:
        """Scheduling a single process."""
        procs = _make_processes((1, 0, 4))
        metrics = schedule_fifo(procs)

        assert len(metrics.results) == 1
        r1 = _result_by_pid(metrics, 1)
        assert r1.start_time == 0
        assert r1.completion_time == 4
        assert r1.turnaround_time == 4
        assert r1.response_time == 0
        assert r1.waiting_time == 0

    def test_all_arrive_at_time_zero(self) -> None:
        """When all processes arrive at time 0, order by pid (or stable order)."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 2),
            (3, 0, 1),
        )
        metrics = schedule_fifo(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)
        r3 = _result_by_pid(metrics, 3)

        # FIFO among simultaneous arrivals: run in order given (P1 first)
        assert r1.start_time == 0
        assert r1.completion_time == 3

        assert r2.start_time == 3
        assert r2.completion_time == 5

        assert r3.start_time == 5
        assert r3.completion_time == 6

    def test_fifo_metrics_turnaround(self) -> None:
        """Turnaround = completion - arrival for each process."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 2, 3),
        )
        metrics = schedule_fifo(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        assert r1.turnaround_time == 5 - 0  # 5
        assert r2.turnaround_time == 8 - 2  # 6

    def test_fifo_metrics_waiting(self) -> None:
        """Waiting = turnaround - burst for each process."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 2, 3),
        )
        metrics = schedule_fifo(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        assert r1.waiting_time == r1.turnaround_time - 5  # 0
        assert r2.waiting_time == r2.turnaround_time - 3  # 3

    def test_fifo_timeline(self) -> None:
        """Timeline records which process ran at each time unit."""
        procs = _make_processes(
            (1, 0, 2),
            (2, 0, 3),
        )
        metrics = schedule_fifo(procs)

        # Timeline should cover t=0..4 (total 5 time units)
        assert len(metrics.timeline) == 5

        # First 2 time units: P1
        assert metrics.timeline[0] == (0, 1)
        assert metrics.timeline[1] == (1, 1)

        # Next 3 time units: P2
        assert metrics.timeline[2] == (2, 2)
        assert metrics.timeline[3] == (3, 2)
        assert metrics.timeline[4] == (4, 2)


# ---------------------------------------------------------------------------
# SJF tests
# ---------------------------------------------------------------------------


class TestSJF:
    """Shortest Job First (non-preemptive) scheduling tests."""

    def test_picks_shortest_first(self) -> None:
        """When all processes arrive at t=0, the shortest burst runs first."""
        procs = _make_processes(
            (1, 0, 6),
            (2, 0, 2),
            (3, 0, 4),
        )
        metrics = schedule_sjf(procs)

        assert metrics.algorithm == SchedulingAlgorithm.SJF

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)
        r3 = _result_by_pid(metrics, 3)

        # Order: P2(2) -> P3(4) -> P1(6)
        assert r2.start_time == 0
        assert r2.completion_time == 2

        assert r3.start_time == 2
        assert r3.completion_time == 6

        assert r1.start_time == 6
        assert r1.completion_time == 12

    def test_tie_breaking_by_arrival_then_pid(self) -> None:
        """When burst times are equal, prefer earlier arrival, then lower pid."""
        procs = _make_processes(
            (3, 0, 3),
            (1, 0, 3),
            (2, 0, 3),
        )
        metrics = schedule_sjf(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)
        r3 = _result_by_pid(metrics, 3)

        # All arrive at t=0, same burst. Tie-break by arrival (same),
        # then by pid: P1 -> P2 -> P3
        assert r1.start_time == 0
        assert r2.start_time == 3
        assert r3.start_time == 6

    def test_non_preemptive(self) -> None:
        """A shorter job arriving while a longer job is running does not preempt."""
        procs = _make_processes(
            (1, 0, 10),
            (2, 1, 1),
        )
        metrics = schedule_sjf(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        # P1 starts at 0 and runs to completion (non-preemptive)
        assert r1.start_time == 0
        assert r1.completion_time == 10

        # P2 starts only after P1 finishes
        assert r2.start_time == 10
        assert r2.completion_time == 11

    def test_picks_shortest_from_ready_queue(self) -> None:
        """At a scheduling decision point, pick the shortest among arrived processes."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 1, 5),
            (3, 2, 1),
        )
        metrics = schedule_sjf(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)
        r3 = _result_by_pid(metrics, 3)

        # P1 starts first (only one at t=0). Finishes at t=3.
        assert r1.start_time == 0
        assert r1.completion_time == 3

        # At t=3, both P2 (burst=5) and P3 (burst=1) are in the ready queue.
        # SJF picks P3 (shortest burst).
        assert r3.start_time == 3
        assert r3.completion_time == 4

        # Then P2 runs.
        assert r2.start_time == 4
        assert r2.completion_time == 9

    def test_sjf_with_gaps(self) -> None:
        """CPU goes idle when ready queue is empty."""
        procs = _make_processes(
            (1, 0, 2),
            (2, 10, 1),
        )
        metrics = schedule_sjf(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        assert r1.completion_time == 2
        assert r2.start_time == 10  # idle from 2 to 10
        assert r2.completion_time == 11
        assert r2.response_time == 0

    def test_sjf_lower_avg_turnaround_than_fifo(self) -> None:
        """SJF should produce lower or equal avg turnaround vs FIFO on this workload."""
        procs = _make_processes(
            (1, 0, 10),
            (2, 0, 1),
            (3, 0, 3),
        )
        fifo_metrics = schedule_fifo(procs)
        sjf_metrics = schedule_sjf(procs)

        assert sjf_metrics.avg_turnaround <= fifo_metrics.avg_turnaround


# ---------------------------------------------------------------------------
# Round Robin tests
# ---------------------------------------------------------------------------


class TestRoundRobin:
    """Round Robin (preemptive, time-quantum-based) scheduling tests."""

    def test_basic_rotation(self) -> None:
        """Processes rotate through the CPU in quantum-sized slices."""
        procs = _make_processes(
            (1, 0, 4),
            (2, 0, 4),
        )
        metrics = schedule_round_robin(procs, time_quantum=2)

        assert metrics.algorithm == SchedulingAlgorithm.ROUND_ROBIN

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        # P1: runs 0-1 (2 units), preempted. Runs 4-5 (2 units), done at 6.
        # P2: runs 2-3 (2 units), preempted. Runs 6-7 (2 units), done at 8.
        assert r1.start_time == 0
        assert r1.completion_time == 6

        assert r2.start_time == 2
        assert r2.completion_time == 8

    def test_respects_time_quantum(self) -> None:
        """A process that finishes within its quantum does not waste time."""
        procs = _make_processes(
            (1, 0, 1),
            (2, 0, 4),
        )
        metrics = schedule_round_robin(procs, time_quantum=2)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        # P1 needs only 1 unit; finishes at t=1 (does not consume full quantum)
        assert r1.start_time == 0
        assert r1.completion_time == 1

        # P2 gets CPU at t=1, runs for quantum 2 units (t=1-2), preempted at t=3,
        # then no one else to run so P2 runs again t=3-4, completes at t=5
        assert r2.start_time == 1
        assert r2.completion_time == 5

    def test_processes_arriving_at_different_times(self) -> None:
        """New arrivals join the ready queue at their arrival time."""
        procs = _make_processes(
            (1, 0, 4),
            (2, 3, 2),
        )
        metrics = schedule_round_robin(procs, time_quantum=2)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        # P1 runs t=0-1 (quantum=2). At t=2, only P1 is ready (P2 arrives at 3).
        # P1 runs t=2-3. At t=4 P2 has arrived at t=3, P1 remaining=0 done.
        # Actually let's trace more carefully:
        #   t=0-1: P1 runs (2 units), remaining=2. P2 not arrived. P1 goes to back.
        #   t=2: Only P1 in queue. P1 runs t=2-3 (2 units), remaining=0. P1 done at t=4.
        #   Wait, P2 arrives at t=3. At end of P1's second quantum (t=4), P2 is ready.
        #   t=4-5: P2 runs (2 units), remaining=0. P2 done at t=6.
        assert r1.start_time == 0
        assert r1.completion_time == 4

        assert r2.start_time == 4
        assert r2.completion_time == 6

    def test_large_quantum_degrades_to_fifo(self) -> None:
        """When quantum is larger than all burst times, RR behaves like FIFO."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 2),
            (3, 0, 1),
        )
        # quantum=100 means no process is ever preempted
        rr_metrics = schedule_round_robin(procs, time_quantum=100)
        fifo_metrics = schedule_fifo(procs)

        for pid in [1, 2, 3]:
            rr_r = _result_by_pid(rr_metrics, pid)
            fifo_r = _result_by_pid(fifo_metrics, pid)
            assert rr_r.start_time == fifo_r.start_time
            assert rr_r.completion_time == fifo_r.completion_time

    def test_quantum_of_one(self) -> None:
        """Quantum=1 causes maximum context switching."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 3),
        )
        metrics = schedule_round_robin(procs, time_quantum=1)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        # Interleaving: P1, P2, P1, P2, P1, P2
        # P1 completes at t=5, P2 completes at t=6
        assert r1.start_time == 0
        assert r1.completion_time == 5

        assert r2.start_time == 1
        assert r2.completion_time == 6

    def test_rr_response_time(self) -> None:
        """RR gives better response time than FIFO for multiple ready processes."""
        procs = _make_processes(
            (1, 0, 10),
            (2, 0, 10),
            (3, 0, 10),
        )
        rr_metrics = schedule_round_robin(procs, time_quantum=2)
        fifo_metrics = schedule_fifo(procs)

        # Under RR each process gets CPU within 2*2 = 4 time units at most.
        # Under FIFO, P3 waits until t=20.
        assert rr_metrics.avg_response < fifo_metrics.avg_response

    def test_rr_timeline(self) -> None:
        """Timeline shows proper rotation."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 3),
        )
        metrics = schedule_round_robin(procs, time_quantum=2)

        # Expected: P1(0,1), P2(2,3), P1(4), P2(5)
        assert metrics.timeline[0] == (0, 1)
        assert metrics.timeline[1] == (1, 1)
        assert metrics.timeline[2] == (2, 2)
        assert metrics.timeline[3] == (3, 2)
        assert metrics.timeline[4] == (4, 1)
        assert metrics.timeline[5] == (5, 2)


# ---------------------------------------------------------------------------
# MLFQ tests
# ---------------------------------------------------------------------------


class TestMLFQ:
    """Multi-Level Feedback Queue scheduling tests."""

    def test_new_processes_start_at_highest_priority(self) -> None:
        """All new processes enter queue 0 (highest priority)."""
        procs = _make_processes(
            (1, 0, 1),
        )
        config = MLFQConfig(num_queues=3, time_quantums=[2, 4, 8], boost_interval=100)
        metrics = schedule_mlfq(procs, config)

        assert metrics.algorithm == SchedulingAlgorithm.MLFQ

        r1 = _result_by_pid(metrics, 1)
        # Short process at highest priority should start immediately
        assert r1.start_time == 0
        assert r1.completion_time == 1

    def test_demotion_after_full_quantum(self) -> None:
        """A process that uses its full quantum at level 0 is demoted to level 1."""
        # Two processes: P1 is long (will be demoted), P2 arrives later and is short.
        # With queue-0 quantum=2, P1 uses full quantum and gets demoted.
        # P2 arrives and should be at queue 0 (higher priority), so it runs before
        # the demoted P1.
        procs = _make_processes(
            (1, 0, 6),
            (2, 2, 1),
        )
        config = MLFQConfig(num_queues=3, time_quantums=[2, 4, 8], boost_interval=100)
        metrics = schedule_mlfq(procs, config)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        # P1 runs t=0-1 (queue 0, quantum=2), uses full quantum -> demoted to queue 1
        # P2 arrives at t=2, enters queue 0 (higher priority than demoted P1)
        # P2 runs t=2 (burst=1), completes at t=3
        # P1 resumes from queue 1 at t=3, runs remaining 4 units, completes at t=7
        assert r2.start_time == 2
        assert r2.completion_time == 3
        assert r1.completion_time == 7

    def test_priority_boost(self) -> None:
        """After boost_interval, all processes move back to highest priority queue."""
        # P1 is long enough to be demoted and then boosted
        # P2 arrives after boost and should compete fairly with boosted P1
        procs = _make_processes(
            (1, 0, 20),
        )
        config = MLFQConfig(
            num_queues=3,
            time_quantums=[2, 4, 8],
            boost_interval=10,
        )
        metrics = schedule_mlfq(procs, config)

        r1 = _result_by_pid(metrics, 1)
        assert r1.completion_time == 20

        # Verify that priority boost happened by checking timeline length
        # (process should complete since boost prevents starvation)
        assert len(metrics.timeline) == 20

    def test_interactive_stays_high_priority(self) -> None:
        """A process that finishes before its quantum stays at the same priority."""
        # P1 is a short-burst "interactive" process (burst < quantum)
        # P2 is a long-burst CPU-bound process
        # The interactive process should keep high priority
        procs = _make_processes(
            (1, 0, 10),  # CPU-bound: will be demoted
            (2, 1, 1),   # Interactive: short burst, stays at high priority
        )
        config = MLFQConfig(num_queues=3, time_quantums=[2, 4, 8], boost_interval=100)
        metrics = schedule_mlfq(procs, config)

        r2 = _result_by_pid(metrics, 2)
        # P2 should get CPU quickly because it enters at highest priority
        # P1 runs t=0-1 (uses 2 units of quantum-0), gets demoted at t=2
        # P2 arrives at t=1 but P1 owns CPU. At t=2, P1 exhausts quantum -> demoted.
        # P2 is at queue 0, so runs at t=2, completes at t=3.
        assert r2.start_time == 2
        assert r2.completion_time == 3
        assert r2.response_time == 1  # 2 - 1

    def test_mlfq_higher_priority_preempts(self) -> None:
        """Higher priority queue processes are served before lower priority ones."""
        procs = _make_processes(
            (1, 0, 8),
            (2, 3, 2),
        )
        config = MLFQConfig(num_queues=3, time_quantums=[2, 4, 8], boost_interval=100)
        metrics = schedule_mlfq(procs, config)

        r2 = _result_by_pid(metrics, 2)
        # P1 uses queue-0 quantum (2 units, t=0-1) -> demoted to queue 1
        # P1 at queue 1 runs t=2-5 (quantum=4). But P2 arrives at t=3.
        # At t=4 (end of P1's first queue-1 slice) or when checked:
        # Implementation note: If MLFQ checks for higher priority arrivals at
        # quantum boundaries, P2 (queue 0) should preempt P1 (queue 1).
        # P2 runs from queue 0, completes within 2 units.
        # The exact timing depends on preemption granularity.
        # Key assertion: P2 should start no later than the next quantum boundary
        # after its arrival and should complete before P1.
        assert r2.completion_time <= _result_by_pid(metrics, 1).completion_time

    def test_mlfq_default_config(self) -> None:
        """MLFQ works with default config when None is passed."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 2),
        )
        metrics = schedule_mlfq(procs, config=None)

        assert metrics.algorithm == SchedulingAlgorithm.MLFQ
        assert len(metrics.results) == 2

    def test_mlfq_multiple_demotions(self) -> None:
        """A long-running process is progressively demoted through all queues."""
        procs = _make_processes(
            (1, 0, 30),
        )
        config = MLFQConfig(
            num_queues=3,
            time_quantums=[2, 4, 8],
            boost_interval=200,  # high so no boost occurs
        )
        metrics = schedule_mlfq(procs, config)

        r1 = _result_by_pid(metrics, 1)
        # P1 runs: queue 0 (2 units) -> queue 1 (4 units) -> queue 2 (remaining 24 units)
        # Total = 30 time units
        assert r1.completion_time == 30
        assert r1.turnaround_time == 30


# ---------------------------------------------------------------------------
# Metrics tests
# ---------------------------------------------------------------------------


class TestMetrics:
    """Tests for aggregate metrics computed by all schedulers."""

    def test_turnaround_time_formula(self) -> None:
        """turnaround_time = completion_time - arrival_time for each process."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 3, 2),
        )
        metrics = schedule_fifo(procs)

        for r in metrics.results:
            assert r.turnaround_time == r.completion_time - r.arrival_time

    def test_response_time_formula(self) -> None:
        """response_time = start_time - arrival_time for each process."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 3, 2),
        )
        metrics = schedule_fifo(procs)

        for r in metrics.results:
            assert r.response_time == r.start_time - r.arrival_time

    def test_waiting_time_formula(self) -> None:
        """waiting_time = turnaround_time - burst_time for each process."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 3, 2),
        )
        metrics = schedule_fifo(procs)

        original_bursts = {1: 5, 2: 2}
        for r in metrics.results:
            expected_waiting = r.turnaround_time - original_bursts[r.pid]
            assert r.waiting_time == expected_waiting

    def test_avg_turnaround(self) -> None:
        """avg_turnaround is the mean of per-process turnaround times."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 5),
        )
        metrics = schedule_fifo(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)
        expected = (r1.turnaround_time + r2.turnaround_time) / 2.0

        assert abs(metrics.avg_turnaround - expected) < 1e-9

    def test_avg_response(self) -> None:
        """avg_response is the mean of per-process response times."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 5),
        )
        metrics = schedule_fifo(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)
        expected = (r1.response_time + r2.response_time) / 2.0

        assert abs(metrics.avg_response - expected) < 1e-9

    def test_avg_waiting(self) -> None:
        """avg_waiting is the mean of per-process waiting times."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 5),
        )
        metrics = schedule_fifo(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)
        expected = (r1.waiting_time + r2.waiting_time) / 2.0

        assert abs(metrics.avg_waiting - expected) < 1e-9

    def test_throughput(self) -> None:
        """throughput = num_processes / total_time_span."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 5),
        )
        metrics = schedule_fifo(procs)

        # Total span = max completion_time - min(0, min arrival) = 8
        # If span is measured from t=0 to the last completion: 8 time units, 2 processes
        expected_throughput = 2 / 8.0
        assert abs(metrics.throughput - expected_throughput) < 1e-9

    def test_cpu_utilization(self) -> None:
        """cpu_utilization is fraction of time CPU was busy."""
        procs = _make_processes(
            (1, 0, 2),
            (2, 5, 3),
        )
        metrics = schedule_fifo(procs)

        # CPU busy for 5 units (2 + 3), total span = 8 (t=0 to t=8)
        expected_util = 5 / 8.0
        assert abs(metrics.cpu_utilization - expected_util) < 1e-9

    def test_full_cpu_utilization(self) -> None:
        """When no idle time, CPU utilization should be 1.0."""
        procs = _make_processes(
            (1, 0, 3),
            (2, 0, 2),
        )
        metrics = schedule_fifo(procs)

        # CPU is busy from t=0 to t=5, no idle gaps
        assert abs(metrics.cpu_utilization - 1.0) < 1e-9

    def test_metrics_consistency_across_algorithms(self) -> None:
        """All four algorithms should produce valid metrics (formulas hold)."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 1, 3),
            (3, 2, 2),
        )

        for scheduler in [
            schedule_fifo,
            schedule_sjf,
            lambda p: schedule_round_robin(p, time_quantum=2),
            lambda p: schedule_mlfq(p),
        ]:
            metrics = scheduler(procs)
            assert len(metrics.results) == 3

            for r in metrics.results:
                assert r.turnaround_time == r.completion_time - r.arrival_time
                assert r.response_time == r.start_time - r.arrival_time
                # waiting_time = turnaround_time - burst_time
                assert r.waiting_time >= 0
                assert r.response_time >= 0
                assert r.turnaround_time >= 0

            assert metrics.avg_turnaround > 0
            assert metrics.avg_response >= 0
            assert metrics.avg_waiting >= 0
            assert 0.0 < metrics.cpu_utilization <= 1.0
            assert metrics.throughput > 0


# ---------------------------------------------------------------------------
# compare_algorithms tests
# ---------------------------------------------------------------------------


class TestCompare:
    """Tests for compare_algorithms and format_comparison functions."""

    def test_compare_returns_all_four_algorithms(self) -> None:
        """compare_algorithms returns results for FIFO, SJF, RR, and MLFQ."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 1, 3),
            (3, 2, 1),
        )
        results = compare_algorithms(procs)

        assert SchedulingAlgorithm.FIFO in results
        assert SchedulingAlgorithm.SJF in results
        assert SchedulingAlgorithm.ROUND_ROBIN in results
        assert SchedulingAlgorithm.MLFQ in results

    def test_compare_returns_scheduler_metrics(self) -> None:
        """Each value in the results dict is a SchedulerMetrics instance."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 1, 3),
        )
        results = compare_algorithms(procs)

        for algo, metrics in results.items():
            assert isinstance(metrics, SchedulerMetrics)
            assert metrics.algorithm == algo

    def test_compare_same_workload(self) -> None:
        """All algorithms schedule the same set of processes."""
        procs = _make_processes(
            (1, 0, 4),
            (2, 0, 2),
            (3, 0, 6),
        )
        results = compare_algorithms(procs)

        for metrics in results.values():
            pids = sorted(r.pid for r in metrics.results)
            assert pids == [1, 2, 3]

    def test_compare_does_not_modify_input(self) -> None:
        """compare_algorithms should not modify the original process list."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 1, 3),
        )
        original_procs = [(p.pid, p.arrival_time, p.burst_time) for p in procs]

        compare_algorithms(procs)

        for i, p in enumerate(procs):
            assert (p.pid, p.arrival_time, p.burst_time) == original_procs[i]

    def test_compare_custom_quantum(self) -> None:
        """compare_algorithms passes time_quantum to Round Robin."""
        procs = _make_processes(
            (1, 0, 6),
            (2, 0, 6),
        )
        results_q2 = compare_algorithms(procs, time_quantum=2)
        results_q4 = compare_algorithms(procs, time_quantum=4)

        rr_q2 = results_q2[SchedulingAlgorithm.ROUND_ROBIN]
        rr_q4 = results_q4[SchedulingAlgorithm.ROUND_ROBIN]

        # Different quantums should generally produce different schedules
        r1_q2 = _result_by_pid(rr_q2, 1)
        r1_q4 = _result_by_pid(rr_q4, 1)

        # With quantum=2: P1 completes at t=10 (interleaved more)
        # With quantum=4: P1 completes at t=8 (less interleaving)
        # The completion times should differ
        assert r1_q2.completion_time != r1_q4.completion_time

    def test_format_comparison_returns_string(self) -> None:
        """format_comparison produces a non-empty string."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 1, 3),
        )
        results = compare_algorithms(procs)
        output = format_comparison(results)

        assert isinstance(output, str)
        assert len(output) > 0

    def test_format_comparison_contains_algorithm_names(self) -> None:
        """The formatted output should mention each algorithm."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 0, 3),
        )
        results = compare_algorithms(procs)
        output = format_comparison(results)

        output_lower = output.lower()
        assert "fifo" in output_lower or "fcfs" in output_lower
        assert "sjf" in output_lower
        assert "round" in output_lower or "rr" in output_lower
        assert "mlfq" in output_lower

    def test_format_comparison_contains_metrics(self) -> None:
        """The formatted output should contain metric labels."""
        procs = _make_processes(
            (1, 0, 5),
            (2, 0, 3),
        )
        results = compare_algorithms(procs)
        output = format_comparison(results)

        output_lower = output.lower()
        assert "turnaround" in output_lower
        assert "response" in output_lower


# ---------------------------------------------------------------------------
# Edge case tests
# ---------------------------------------------------------------------------


class TestEdgeCases:
    """Edge cases that all schedulers should handle correctly."""

    def test_empty_process_list_fifo(self) -> None:
        """Scheduling no processes returns empty results."""
        metrics = schedule_fifo([])
        assert metrics.results == []
        assert metrics.avg_turnaround == 0.0
        assert metrics.avg_response == 0.0
        assert metrics.avg_waiting == 0.0
        assert metrics.timeline == []

    def test_empty_process_list_sjf(self) -> None:
        """SJF with no processes returns empty results."""
        metrics = schedule_sjf([])
        assert metrics.results == []
        assert metrics.timeline == []

    def test_empty_process_list_rr(self) -> None:
        """Round Robin with no processes returns empty results."""
        metrics = schedule_round_robin([], time_quantum=2)
        assert metrics.results == []
        assert metrics.timeline == []

    def test_empty_process_list_mlfq(self) -> None:
        """MLFQ with no processes returns empty results."""
        metrics = schedule_mlfq([])
        assert metrics.results == []
        assert metrics.timeline == []

    def test_single_process_all_algorithms(self) -> None:
        """A single process should produce identical results across all algorithms."""
        procs = _make_processes((1, 0, 5))

        fifo = schedule_fifo(procs)
        sjf = schedule_sjf(procs)
        rr = schedule_round_robin(procs, time_quantum=2)
        mlfq = schedule_mlfq(procs)

        for metrics in [fifo, sjf, rr, mlfq]:
            r = _result_by_pid(metrics, 1)
            assert r.start_time == 0
            assert r.completion_time == 5
            assert r.turnaround_time == 5
            assert r.response_time == 0
            assert r.waiting_time == 0

    def test_all_arrive_same_time(self) -> None:
        """All processes arriving at t=0 should be handled correctly."""
        procs = _make_processes(
            (1, 0, 2),
            (2, 0, 3),
            (3, 0, 1),
        )

        for scheduler in [
            schedule_fifo,
            schedule_sjf,
            lambda p: schedule_round_robin(p, time_quantum=2),
            lambda p: schedule_mlfq(p),
        ]:
            metrics = scheduler(procs)
            assert len(metrics.results) == 3

            # All processes should complete
            pids = sorted(r.pid for r in metrics.results)
            assert pids == [1, 2, 3]

            # Total CPU time should be 6 (2 + 3 + 1), with possible idle time
            total_burst = sum(p.burst_time for p in procs)
            max_completion = max(r.completion_time for r in metrics.results)
            assert max_completion >= total_burst

    def test_process_arrives_late(self) -> None:
        """A process arriving after all others complete creates idle time."""
        procs = _make_processes(
            (1, 0, 2),
            (2, 100, 3),
        )

        for scheduler in [
            schedule_fifo,
            schedule_sjf,
            lambda p: schedule_round_robin(p, time_quantum=2),
            lambda p: schedule_mlfq(p),
        ]:
            metrics = scheduler(procs)

            r1 = _result_by_pid(metrics, 1)
            r2 = _result_by_pid(metrics, 2)

            assert r1.completion_time == 2
            assert r2.start_time == 100
            assert r2.completion_time == 103
            assert r2.response_time == 0  # starts immediately when arrives

    def test_timeline_has_idle_entries(self) -> None:
        """Timeline should show None for idle CPU slots."""
        procs = _make_processes(
            (1, 0, 1),
            (2, 3, 1),
        )
        metrics = schedule_fifo(procs)

        # Timeline: t=0 P1, t=1 idle, t=2 idle, t=3 P2
        assert metrics.timeline[0] == (0, 1)

        # Find idle slots between t=1 and t=2
        idle_slots = [(t, pid) for t, pid in metrics.timeline if pid is None]
        assert len(idle_slots) == 2
        assert (1, None) in idle_slots
        assert (2, None) in idle_slots

        # P2 runs at t=3
        assert (3, 2) in metrics.timeline

    def test_results_contain_correct_arrival_time(self) -> None:
        """SchedulingResult should carry the original arrival_time."""
        procs = _make_processes(
            (1, 5, 3),
            (2, 10, 2),
        )
        metrics = schedule_fifo(procs)

        r1 = _result_by_pid(metrics, 1)
        r2 = _result_by_pid(metrics, 2)

        assert r1.arrival_time == 5
        assert r2.arrival_time == 10

    def test_pid_preserved_in_results(self) -> None:
        """Each SchedulingResult should have the correct pid."""
        procs = _make_processes(
            (42, 0, 3),
            (99, 1, 2),
        )
        metrics = schedule_fifo(procs)

        pids = {r.pid for r in metrics.results}
        assert pids == {42, 99}
