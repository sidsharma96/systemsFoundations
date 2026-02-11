"""
Tests for ProcessSupervisor — A minimal systemd-like process manager.

These tests define the specification. The learner implements process_supervisor.py
to pass these tests.

Run with: pytest test_process_supervisor.py -v

NOTE: These tests spawn real OS child processes using subprocess.Popen.
All commands are short-lived and timeouts are kept tight to ensure fast test runs.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

import pytest

from process_supervisor import (
    ProcessConfig,
    ProcessInfo,
    ProcessState,
    ProcessSupervisor,
    RestartPolicy,
)


# ---------------------------------------------------------------------------
# Helper constants and fixtures
# ---------------------------------------------------------------------------

# Commands used throughout tests.  All are cross-platform (rely on python).
CMD_EXIT_ZERO = [sys.executable, "-c", "import sys; sys.exit(0)"]
CMD_EXIT_ONE = [sys.executable, "-c", "import sys; sys.exit(1)"]
CMD_EXIT_42 = [sys.executable, "-c", "import sys; sys.exit(42)"]
CMD_SLEEP_SHORT = [sys.executable, "-c", "import time; time.sleep(0.3)"]
CMD_SLEEP_LONG = [sys.executable, "-c", "import time; time.sleep(100)"]
CMD_IGNORE_SIGTERM = [
    sys.executable,
    "-c",
    "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(100)",
]

# Defaults for fast testing.
SHUTDOWN_TIMEOUT = 0.5
BACKOFF_BASE = 0.01
BACKOFF_MAX = 0.5


def _make_config(
    name: str,
    command: list[str] | None = None,
    restart_policy: RestartPolicy = RestartPolicy.ON_FAILURE,
    max_restarts: int = 5,
    shutdown_timeout: float = SHUTDOWN_TIMEOUT,
    backoff_base: float = BACKOFF_BASE,
    backoff_max: float = BACKOFF_MAX,
) -> ProcessConfig:
    """Create a ProcessConfig with sensible test defaults."""
    return ProcessConfig(
        name=name,
        command=command or CMD_SLEEP_LONG,
        restart_policy=restart_policy,
        max_restarts=max_restarts,
        shutdown_timeout=shutdown_timeout,
        backoff_base=backoff_base,
        backoff_max=backoff_max,
    )


@pytest.fixture
def supervisor() -> ProcessSupervisor:
    """Return a fresh ProcessSupervisor instance."""
    return ProcessSupervisor()


@pytest.fixture
def running_supervisor() -> ProcessSupervisor:
    """Return a supervisor with one long-running process already started.

    Ensures cleanup after the test even if the test fails.
    """
    sup = ProcessSupervisor()
    sup.add_process(_make_config("worker", CMD_SLEEP_LONG))
    sup.start_process("worker")
    yield sup  # type: ignore[misc]
    # Cleanup: stop anything still running.
    try:
        sup.shutdown_all()
    except Exception:
        pass


@pytest.fixture
def multi_supervisor() -> ProcessSupervisor:
    """Return a supervisor with several registered (but not started) processes."""
    sup = ProcessSupervisor()
    sup.add_process(_make_config("alpha", CMD_SLEEP_LONG))
    sup.add_process(_make_config("beta", CMD_SLEEP_LONG))
    sup.add_process(_make_config("gamma", CMD_SLEEP_LONG))
    yield sup  # type: ignore[misc]
    try:
        sup.shutdown_all()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Construction and registration
# ---------------------------------------------------------------------------


class TestConstruction:
    """Test supervisor initialization and add_process."""

    def test_supervisor_initializes(self, supervisor: ProcessSupervisor) -> None:
        info = supervisor.get_all_info()
        assert isinstance(info, dict)
        assert len(info) == 0

    def test_add_process_registers_config(self, supervisor: ProcessSupervisor) -> None:
        config = _make_config("web")
        supervisor.add_process(config)
        info = supervisor.get_process_info("web")
        assert isinstance(info, ProcessInfo)
        assert info.config is config
        assert info.state == ProcessState.PENDING
        assert info.pid is None
        assert info.restart_count == 0

    def test_add_multiple_processes(self, supervisor: ProcessSupervisor) -> None:
        supervisor.add_process(_make_config("a"))
        supervisor.add_process(_make_config("b"))
        supervisor.add_process(_make_config("c"))
        assert len(supervisor.get_all_info()) == 3

    def test_duplicate_name_raises_value_error(self, supervisor: ProcessSupervisor) -> None:
        supervisor.add_process(_make_config("dup"))
        with pytest.raises(ValueError):
            supervisor.add_process(_make_config("dup"))

    def test_is_running_false_initially(self, supervisor: ProcessSupervisor) -> None:
        supervisor.add_process(_make_config("idle"))
        assert supervisor.is_running() is False


# ---------------------------------------------------------------------------
# Starting a single process
# ---------------------------------------------------------------------------


class TestStartProcess:
    """Test start_process for a single named process."""

    def test_start_returns_pid(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(_make_config("p", CMD_SLEEP_LONG))
        pid = sup.start_process("p")
        assert isinstance(pid, int)
        assert pid > 0
        sup.shutdown_all()

    def test_state_becomes_running(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(_make_config("p", CMD_SLEEP_LONG))
        sup.start_process("p")
        info = sup.get_process_info("p")
        assert info.state == ProcessState.RUNNING
        assert info.pid is not None
        assert info.started_at is not None
        sup.shutdown_all()

    def test_unknown_name_raises_key_error(self, supervisor: ProcessSupervisor) -> None:
        with pytest.raises(KeyError):
            supervisor.start_process("nonexistent")

    def test_already_running_raises_runtime_error(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(_make_config("p", CMD_SLEEP_LONG))
        sup.start_process("p")
        with pytest.raises(RuntimeError):
            sup.start_process("p")
        sup.shutdown_all()

    def test_pid_corresponds_to_real_process(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(_make_config("p", CMD_SLEEP_LONG))
        pid = sup.start_process("p")
        # The process should be alive — sending signal 0 checks existence.
        try:
            os.kill(pid, 0)
        except OSError:
            pytest.fail(f"Process with PID {pid} is not running")
        sup.shutdown_all()


# ---------------------------------------------------------------------------
# Starting all processes
# ---------------------------------------------------------------------------


class TestStartAll:
    """Test start_all to launch every registered process."""

    def test_start_all_returns_name_to_pid_dict(self, multi_supervisor: ProcessSupervisor) -> None:
        result = multi_supervisor.start_all()
        assert isinstance(result, dict)
        assert set(result.keys()) == {"alpha", "beta", "gamma"}
        for name, pid in result.items():
            assert isinstance(pid, int)
            assert pid > 0

    def test_all_processes_running(self, multi_supervisor: ProcessSupervisor) -> None:
        multi_supervisor.start_all()
        for name in ("alpha", "beta", "gamma"):
            info = multi_supervisor.get_process_info(name)
            assert info.state == ProcessState.RUNNING

    def test_start_all_skips_already_running(self, multi_supervisor: ProcessSupervisor) -> None:
        multi_supervisor.start_process("alpha")
        original_pid = multi_supervisor.get_process_info("alpha").pid
        result = multi_supervisor.start_all()
        # alpha was already running so it should keep its original PID
        # result may or may not include alpha — either is acceptable
        assert multi_supervisor.get_process_info("alpha").pid == original_pid
        # beta and gamma should now be running
        assert multi_supervisor.get_process_info("beta").state == ProcessState.RUNNING
        assert multi_supervisor.get_process_info("gamma").state == ProcessState.RUNNING

    def test_start_all_with_no_processes(self, supervisor: ProcessSupervisor) -> None:
        result = supervisor.start_all()
        assert result == {}


# ---------------------------------------------------------------------------
# Stopping a process
# ---------------------------------------------------------------------------


class TestStopProcess:
    """Test stop_process graceful shutdown (SIGTERM then SIGKILL)."""

    def test_stop_returns_exit_code(self, running_supervisor: ProcessSupervisor) -> None:
        exit_code = running_supervisor.stop_process("worker")
        assert isinstance(exit_code, int)

    def test_state_after_stop(self, running_supervisor: ProcessSupervisor) -> None:
        running_supervisor.stop_process("worker")
        info = running_supervisor.get_process_info("worker")
        # Process was terminated — state should be STOPPED or FAILED.
        assert info.state in (ProcessState.STOPPED, ProcessState.FAILED)
        assert info.last_exit_code is not None
        assert info.stopped_at is not None

    def test_stop_unknown_raises_key_error(self, supervisor: ProcessSupervisor) -> None:
        with pytest.raises(KeyError):
            supervisor.stop_process("ghost")

    def test_stop_not_running_raises_runtime_error(self, supervisor: ProcessSupervisor) -> None:
        supervisor.add_process(_make_config("idle"))
        with pytest.raises(RuntimeError):
            supervisor.stop_process("idle")

    def test_sigterm_is_sent_first(self) -> None:
        """A process that exits on SIGTERM should be stopped within the timeout."""
        sup = ProcessSupervisor()
        sup.add_process(_make_config("gentle", CMD_SLEEP_LONG, shutdown_timeout=SHUTDOWN_TIMEOUT))
        sup.start_process("gentle")
        start = time.monotonic()
        sup.stop_process("gentle")
        elapsed = time.monotonic() - start
        # Should finish quickly (well before the shutdown_timeout).
        assert elapsed < SHUTDOWN_TIMEOUT + 0.5

    def test_sigkill_after_timeout_for_stubborn_process(self) -> None:
        """A process ignoring SIGTERM gets SIGKILL after shutdown_timeout."""
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "stubborn",
                CMD_IGNORE_SIGTERM,
                shutdown_timeout=0.3,
            )
        )
        sup.start_process("stubborn")
        pid = sup.get_process_info("stubborn").pid

        start = time.monotonic()
        exit_code = sup.stop_process("stubborn")
        elapsed = time.monotonic() - start

        # Should have waited approximately shutdown_timeout before SIGKILL.
        assert elapsed >= 0.2, "Should wait before sending SIGKILL"
        assert elapsed < 2.0, "Should not wait forever"

        # SIGKILL produces -9 on Unix.
        assert exit_code == -signal.SIGKILL

        # Process should actually be dead.
        time.sleep(0.05)
        with pytest.raises(OSError):
            os.kill(pid, 0)


# ---------------------------------------------------------------------------
# Check and restart
# ---------------------------------------------------------------------------


class TestCheckAndRestart:
    """Test the supervisor loop: detect exited processes and restart per policy."""

    def test_detects_exited_process(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("fast", CMD_EXIT_ONE, restart_policy=RestartPolicy.NEVER)
        )
        sup.start_process("fast")
        # Wait for the process to finish.
        time.sleep(0.3)
        sup.check_and_restart()
        info = sup.get_process_info("fast")
        assert info.state == ProcessState.FAILED
        assert info.last_exit_code == 1

    def test_on_failure_restarts_nonzero_exit(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("crasher", CMD_EXIT_ONE, restart_policy=RestartPolicy.ON_FAILURE)
        )
        sup.start_process("crasher")
        time.sleep(0.3)
        restarted = sup.check_and_restart()
        # The process should either be restarted immediately or scheduled for backoff.
        info = sup.get_process_info("crasher")
        assert info.state in (ProcessState.RUNNING, ProcessState.BACKOFF)
        # If in BACKOFF, calling check_and_restart again after the delay should restart it.
        if info.state == ProcessState.BACKOFF:
            time.sleep(BACKOFF_BASE * 2 + 0.05)
            restarted = sup.check_and_restart()
            info = sup.get_process_info("crasher")
            assert info.state == ProcessState.RUNNING
        assert info.restart_count >= 1
        sup.shutdown_all()

    def test_on_failure_does_not_restart_zero_exit(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("clean", CMD_EXIT_ZERO, restart_policy=RestartPolicy.ON_FAILURE)
        )
        sup.start_process("clean")
        time.sleep(0.3)
        restarted = sup.check_and_restart()
        info = sup.get_process_info("clean")
        assert info.state == ProcessState.STOPPED
        assert info.restart_count == 0
        assert "clean" not in restarted

    def test_always_restarts_on_zero_exit(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("respawner", CMD_EXIT_ZERO, restart_policy=RestartPolicy.ALWAYS)
        )
        sup.start_process("respawner")
        time.sleep(0.3)
        sup.check_and_restart()
        info = sup.get_process_info("respawner")
        assert info.state in (ProcessState.RUNNING, ProcessState.BACKOFF)
        sup.shutdown_all()

    def test_always_restarts_on_nonzero_exit(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("respawner", CMD_EXIT_ONE, restart_policy=RestartPolicy.ALWAYS)
        )
        sup.start_process("respawner")
        time.sleep(0.3)
        sup.check_and_restart()
        info = sup.get_process_info("respawner")
        assert info.state in (ProcessState.RUNNING, ProcessState.BACKOFF)
        sup.shutdown_all()

    def test_never_does_not_restart(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("oneshot", CMD_EXIT_ONE, restart_policy=RestartPolicy.NEVER)
        )
        sup.start_process("oneshot")
        time.sleep(0.3)
        restarted = sup.check_and_restart()
        info = sup.get_process_info("oneshot")
        assert info.state == ProcessState.FAILED
        assert info.restart_count == 0
        assert "oneshot" not in restarted

    def test_returns_list_of_restarted_names(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("a", CMD_EXIT_ONE, restart_policy=RestartPolicy.ALWAYS)
        )
        sup.add_process(
            _make_config("b", CMD_EXIT_ONE, restart_policy=RestartPolicy.NEVER)
        )
        sup.start_all()
        time.sleep(0.3)
        restarted = sup.check_and_restart()
        # If using backoff, we may need a second call.
        if "a" not in restarted:
            time.sleep(BACKOFF_BASE * 2 + 0.05)
            restarted = sup.check_and_restart()
        assert isinstance(restarted, list)
        assert "a" in restarted
        assert "b" not in restarted
        sup.shutdown_all()

    def test_check_running_process_is_noop(self) -> None:
        """check_and_restart on a still-running process should do nothing."""
        sup = ProcessSupervisor()
        sup.add_process(_make_config("alive", CMD_SLEEP_LONG))
        sup.start_process("alive")
        original_pid = sup.get_process_info("alive").pid
        restarted = sup.check_and_restart()
        assert restarted == []
        assert sup.get_process_info("alive").pid == original_pid
        assert sup.get_process_info("alive").state == ProcessState.RUNNING
        sup.shutdown_all()


# ---------------------------------------------------------------------------
# Exponential backoff
# ---------------------------------------------------------------------------


class TestExponentialBackoff:
    """Test backoff delay calculation and max_restarts enforcement."""

    def test_backoff_formula(self) -> None:
        """delay = min(base * 2^restart_count, max_delay)."""
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "backoff-test",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ON_FAILURE,
                backoff_base=1.0,
                backoff_max=10.0,
            )
        )
        # Before any restarts, restart_count = 0 so delay = min(1.0 * 2^0, 10) = 1.0.
        delay = sup.get_backoff_delay("backoff-test")
        assert abs(delay - 1.0) < 0.001

    def test_backoff_increases_with_restart_count(self) -> None:
        """After each restart, the delay should double (up to max)."""
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "escalate",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ON_FAILURE,
                max_restarts=10,
                backoff_base=0.01,
                backoff_max=1.0,
            )
        )
        sup.start_process("escalate")

        delays: list[float] = []
        for _ in range(4):
            time.sleep(0.3)
            sup.check_and_restart()
            delays.append(sup.get_backoff_delay("escalate"))
            info = sup.get_process_info("escalate")
            # Wait for backoff and restart.
            if info.state == ProcessState.BACKOFF:
                time.sleep(delays[-1] + 0.05)
                sup.check_and_restart()

        # Delays should be non-decreasing.
        for i in range(1, len(delays)):
            assert delays[i] >= delays[i - 1], (
                f"Backoff should not decrease: {delays}"
            )
        sup.shutdown_all()

    def test_backoff_caps_at_max(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "capped",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ON_FAILURE,
                max_restarts=-1,
                backoff_base=1.0,
                backoff_max=5.0,
            )
        )
        # Simulate a high restart count by starting and letting it crash many times.
        # Instead, we can check the formula directly after manual state:
        # After 10 restarts: delay = min(1.0 * 2^10, 5.0) = min(1024, 5.0) = 5.0.
        # We'll start the process, let it crash, and keep restarting.
        sup.start_process("capped")
        for _ in range(5):
            time.sleep(0.2)
            sup.check_and_restart()
            info = sup.get_process_info("capped")
            if info.state == ProcessState.BACKOFF:
                delay = sup.get_backoff_delay("capped")
                assert delay <= 5.0, f"Backoff {delay} exceeds max 5.0"
                time.sleep(delay + 0.05)
                sup.check_and_restart()
        sup.shutdown_all()

    def test_process_enters_backoff_state(self) -> None:
        """After a crash the process should enter BACKOFF before restarting."""
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "crasher",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ON_FAILURE,
                backoff_base=1.0,  # Long enough to observe the BACKOFF state.
                backoff_max=10.0,
            )
        )
        sup.start_process("crasher")
        time.sleep(0.3)
        sup.check_and_restart()
        info = sup.get_process_info("crasher")
        # Should be in BACKOFF (since backoff_base is 1s, it won't restart instantly).
        assert info.state == ProcessState.BACKOFF
        assert info.next_restart_at is not None
        sup.shutdown_all()

    def test_max_restarts_stops_restarting(self) -> None:
        """After max_restarts, the process should not be restarted."""
        sup = ProcessSupervisor()
        max_r = 2
        sup.add_process(
            _make_config(
                "limited",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ON_FAILURE,
                max_restarts=max_r,
                backoff_base=0.01,
                backoff_max=0.05,
            )
        )
        sup.start_process("limited")

        # Let it crash and restart up to max_restarts times.
        for _ in range(max_r + 3):  # Extra iterations to be sure.
            time.sleep(0.3)
            sup.check_and_restart()
            info = sup.get_process_info("limited")
            if info.state == ProcessState.BACKOFF:
                time.sleep(0.1)
                sup.check_and_restart()

        info = sup.get_process_info("limited")
        assert info.restart_count <= max_r
        # Should have stopped restarting — state is FAILED, not RUNNING or BACKOFF.
        assert info.state == ProcessState.FAILED

    def test_unlimited_restarts(self) -> None:
        """max_restarts=-1 means unlimited restarts."""
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "phoenix",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ALWAYS,
                max_restarts=-1,
                backoff_base=0.01,
                backoff_max=0.05,
            )
        )
        sup.start_process("phoenix")

        for _ in range(5):
            time.sleep(0.3)
            sup.check_and_restart()
            info = sup.get_process_info("phoenix")
            if info.state == ProcessState.BACKOFF:
                time.sleep(0.1)
                sup.check_and_restart()

        info = sup.get_process_info("phoenix")
        assert info.restart_count >= 3, "Should have restarted several times"
        sup.shutdown_all()


# ---------------------------------------------------------------------------
# Shutdown all
# ---------------------------------------------------------------------------


class TestShutdownAll:
    """Test shutdown_all shuts down every running process."""

    def test_shutdown_all_returns_exit_codes(self, multi_supervisor: ProcessSupervisor) -> None:
        multi_supervisor.start_all()
        result = multi_supervisor.shutdown_all()
        assert isinstance(result, dict)
        assert set(result.keys()) == {"alpha", "beta", "gamma"}
        for name, code in result.items():
            assert isinstance(code, int)

    def test_all_processes_stopped_after_shutdown(self, multi_supervisor: ProcessSupervisor) -> None:
        multi_supervisor.start_all()
        multi_supervisor.shutdown_all()
        for name in ("alpha", "beta", "gamma"):
            info = multi_supervisor.get_process_info(name)
            assert info.state in (ProcessState.STOPPED, ProcessState.FAILED)

    def test_shutdown_empty_supervisor(self, supervisor: ProcessSupervisor) -> None:
        result = supervisor.shutdown_all()
        assert result == {}

    def test_shutdown_with_mix_of_running_and_stopped(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(_make_config("running1", CMD_SLEEP_LONG))
        sup.add_process(_make_config("stopped1", CMD_EXIT_ZERO, restart_policy=RestartPolicy.NEVER))
        sup.start_all()
        time.sleep(0.3)
        # stopped1 has exited by now; check_and_restart to update its state.
        sup.check_and_restart()
        result = sup.shutdown_all()
        assert isinstance(result, dict)
        # running1 should be in the result.
        assert "running1" in result

    def test_shutdown_kills_stubborn_processes(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("stubborn", CMD_IGNORE_SIGTERM, shutdown_timeout=0.3)
        )
        sup.start_process("stubborn")
        pid = sup.get_process_info("stubborn").pid

        start = time.monotonic()
        result = sup.shutdown_all()
        elapsed = time.monotonic() - start

        assert "stubborn" in result
        assert result["stubborn"] == -signal.SIGKILL
        assert elapsed < 3.0, "Shutdown should not hang"

        # Verify process is truly dead.
        time.sleep(0.05)
        with pytest.raises(OSError):
            os.kill(pid, 0)


# ---------------------------------------------------------------------------
# Get info
# ---------------------------------------------------------------------------


class TestGetInfo:
    """Test get_process_info and get_all_info."""

    def test_get_process_info_returns_process_info(self, supervisor: ProcessSupervisor) -> None:
        supervisor.add_process(_make_config("svc"))
        info = supervisor.get_process_info("svc")
        assert isinstance(info, ProcessInfo)
        assert info.config.name == "svc"
        assert info.state == ProcessState.PENDING

    def test_get_process_info_unknown_raises_key_error(self, supervisor: ProcessSupervisor) -> None:
        with pytest.raises(KeyError):
            supervisor.get_process_info("missing")

    def test_get_process_info_after_start(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(_make_config("p", CMD_SLEEP_LONG))
        sup.start_process("p")
        info = sup.get_process_info("p")
        assert info.state == ProcessState.RUNNING
        assert info.pid is not None
        assert info.started_at is not None
        assert info.started_at <= time.time()
        sup.shutdown_all()

    def test_get_process_info_after_stop(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(_make_config("p", CMD_SLEEP_LONG))
        sup.start_process("p")
        sup.stop_process("p")
        info = sup.get_process_info("p")
        assert info.state in (ProcessState.STOPPED, ProcessState.FAILED)
        assert info.last_exit_code is not None
        assert info.stopped_at is not None
        assert info.stopped_at >= info.started_at

    def test_get_all_info_returns_dict(self, multi_supervisor: ProcessSupervisor) -> None:
        all_info = multi_supervisor.get_all_info()
        assert isinstance(all_info, dict)
        assert len(all_info) == 3
        assert set(all_info.keys()) == {"alpha", "beta", "gamma"}
        for name, info in all_info.items():
            assert isinstance(info, ProcessInfo)
            assert info.config.name == name

    def test_get_all_info_empty(self, supervisor: ProcessSupervisor) -> None:
        all_info = supervisor.get_all_info()
        assert all_info == {}


# ---------------------------------------------------------------------------
# is_running
# ---------------------------------------------------------------------------


class TestIsRunning:
    """Test is_running reflects process lifecycle."""

    def test_false_when_no_processes(self, supervisor: ProcessSupervisor) -> None:
        assert supervisor.is_running() is False

    def test_false_when_all_pending(self, multi_supervisor: ProcessSupervisor) -> None:
        assert multi_supervisor.is_running() is False

    def test_true_when_process_running(self, running_supervisor: ProcessSupervisor) -> None:
        assert running_supervisor.is_running() is True

    def test_false_after_all_stopped(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("short", CMD_EXIT_ZERO, restart_policy=RestartPolicy.NEVER)
        )
        sup.start_process("short")
        time.sleep(0.3)
        sup.check_and_restart()
        assert sup.is_running() is False

    def test_true_when_in_backoff(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "crasher",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ON_FAILURE,
                backoff_base=5.0,  # Long backoff so state stays BACKOFF.
                backoff_max=10.0,
            )
        )
        sup.start_process("crasher")
        time.sleep(0.3)
        sup.check_and_restart()
        info = sup.get_process_info("crasher")
        assert info.state == ProcessState.BACKOFF
        assert sup.is_running() is True
        sup.shutdown_all()

    def test_true_with_mix_of_states(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("done", CMD_EXIT_ZERO, restart_policy=RestartPolicy.NEVER)
        )
        sup.add_process(_make_config("alive", CMD_SLEEP_LONG))
        sup.start_all()
        time.sleep(0.3)
        sup.check_and_restart()
        # "done" is stopped, but "alive" is still running.
        assert sup.is_running() is True
        sup.shutdown_all()


# ---------------------------------------------------------------------------
# should_restart
# ---------------------------------------------------------------------------


class TestShouldRestart:
    """Test restart policy logic."""

    def _prepare_exited_process(
        self,
        command: list[str],
        policy: RestartPolicy,
        max_restarts: int = 5,
    ) -> ProcessSupervisor:
        """Helper: create a supervisor, start a process, wait for it to exit,
        and call check_and_restart to update state."""
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "test",
                command,
                restart_policy=policy,
                max_restarts=max_restarts,
                backoff_base=5.0,  # Long backoff so it doesn't restart within the test.
                backoff_max=10.0,
            )
        )
        sup.start_process("test")
        time.sleep(0.3)
        sup.check_and_restart()
        return sup

    # -- ALWAYS --

    def test_always_with_zero_exit(self) -> None:
        sup = self._prepare_exited_process(CMD_EXIT_ZERO, RestartPolicy.ALWAYS)
        assert sup.should_restart("test") is True
        sup.shutdown_all()

    def test_always_with_nonzero_exit(self) -> None:
        sup = self._prepare_exited_process(CMD_EXIT_ONE, RestartPolicy.ALWAYS)
        assert sup.should_restart("test") is True
        sup.shutdown_all()

    # -- ON_FAILURE --

    def test_on_failure_with_nonzero_exit(self) -> None:
        sup = self._prepare_exited_process(CMD_EXIT_ONE, RestartPolicy.ON_FAILURE)
        assert sup.should_restart("test") is True
        sup.shutdown_all()

    def test_on_failure_with_zero_exit(self) -> None:
        sup = self._prepare_exited_process(CMD_EXIT_ZERO, RestartPolicy.ON_FAILURE)
        assert sup.should_restart("test") is False

    def test_on_failure_with_different_nonzero_codes(self) -> None:
        sup = self._prepare_exited_process(CMD_EXIT_42, RestartPolicy.ON_FAILURE)
        assert sup.should_restart("test") is True
        sup.shutdown_all()

    # -- NEVER --

    def test_never_with_zero_exit(self) -> None:
        sup = self._prepare_exited_process(CMD_EXIT_ZERO, RestartPolicy.NEVER)
        assert sup.should_restart("test") is False

    def test_never_with_nonzero_exit(self) -> None:
        sup = self._prepare_exited_process(CMD_EXIT_ONE, RestartPolicy.NEVER)
        assert sup.should_restart("test") is False

    # -- max_restarts boundary --

    def test_respects_max_restarts_boundary(self) -> None:
        """When restart_count reaches max_restarts, should_restart returns False."""
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "test",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ALWAYS,
                max_restarts=2,
                backoff_base=0.01,
                backoff_max=0.05,
            )
        )
        sup.start_process("test")

        # Let it crash and restart until max_restarts is hit.
        for _ in range(10):
            time.sleep(0.2)
            sup.check_and_restart()
            info = sup.get_process_info("test")
            if info.state == ProcessState.BACKOFF:
                time.sleep(0.1)
                sup.check_and_restart()
            if info.restart_count >= 2:
                break

        assert sup.should_restart("test") is False


# ---------------------------------------------------------------------------
# Edge cases and integration
# ---------------------------------------------------------------------------


class TestEdgeCases:
    """Integration-style tests and edge cases."""

    def test_restart_produces_new_pid(self) -> None:
        """After a crash and restart, the PID should change."""
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "ephemeral",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ON_FAILURE,
                backoff_base=0.01,
                backoff_max=0.05,
            )
        )
        sup.start_process("ephemeral")
        first_pid = sup.get_process_info("ephemeral").pid

        time.sleep(0.3)
        sup.check_and_restart()
        info = sup.get_process_info("ephemeral")
        if info.state == ProcessState.BACKOFF:
            time.sleep(0.1)
            sup.check_and_restart()

        second_pid = sup.get_process_info("ephemeral").pid
        assert second_pid is not None
        assert second_pid != first_pid
        sup.shutdown_all()

    def test_multiple_crashes_increment_restart_count(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config(
                "crashy",
                CMD_EXIT_ONE,
                restart_policy=RestartPolicy.ALWAYS,
                max_restarts=-1,
                backoff_base=0.01,
                backoff_max=0.05,
            )
        )
        sup.start_process("crashy")

        for _ in range(4):
            time.sleep(0.3)
            sup.check_and_restart()
            info = sup.get_process_info("crashy")
            if info.state == ProcessState.BACKOFF:
                time.sleep(0.1)
                sup.check_and_restart()

        info = sup.get_process_info("crashy")
        assert info.restart_count >= 2
        sup.shutdown_all()

    def test_clean_exit_sets_stopped_state(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("clean", CMD_EXIT_ZERO, restart_policy=RestartPolicy.NEVER)
        )
        sup.start_process("clean")
        time.sleep(0.3)
        sup.check_and_restart()
        info = sup.get_process_info("clean")
        assert info.state == ProcessState.STOPPED
        assert info.last_exit_code == 0

    def test_nonzero_exit_sets_failed_state(self) -> None:
        sup = ProcessSupervisor()
        sup.add_process(
            _make_config("broken", CMD_EXIT_ONE, restart_policy=RestartPolicy.NEVER)
        )
        sup.start_process("broken")
        time.sleep(0.3)
        sup.check_and_restart()
        info = sup.get_process_info("broken")
        assert info.state == ProcessState.FAILED
        assert info.last_exit_code == 1

    def test_supervisor_handles_many_processes(self) -> None:
        """Supervisor should handle a moderate number of processes."""
        sup = ProcessSupervisor()
        n = 10
        for i in range(n):
            sup.add_process(_make_config(f"proc-{i}", CMD_SLEEP_LONG))
        result = sup.start_all()
        assert len(result) == n
        assert sup.is_running() is True
        exit_codes = sup.shutdown_all()
        assert len(exit_codes) == n
        assert sup.is_running() is False
