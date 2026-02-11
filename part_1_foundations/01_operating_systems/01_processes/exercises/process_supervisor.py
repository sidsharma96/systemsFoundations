"""
Process Supervisor — A minimal systemd-like process manager.

Build a process supervisor that spawns child processes from a configuration,
monitors them with health checks, restarts crashed processes with exponential
backoff, and handles graceful shutdown (SIGTERM propagation).

System Design Connection:
    This is exactly what Kubernetes kubelet does for pods on a single node.
    Your supervisor is a simplified kubelet — it manages process lifecycle,
    implements restart policies, and handles graceful shutdown. In production,
    tools like systemd, supervisord, and kubelet all implement this pattern.

    Key concepts that map to production:
    - Restart with backoff → K8s CrashLoopBackOff
    - Health checks → K8s liveness/readiness probes
    - Graceful shutdown → K8s terminationGracePeriodSeconds
    - Process groups → K8s pod (group of related containers)
"""

from __future__ import annotations

import signal
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional


class RestartPolicy(Enum):
    """Restart policy for managed processes."""
    ALWAYS = "always"           # Always restart (like systemd Restart=always)
    ON_FAILURE = "on_failure"   # Only restart on non-zero exit (Restart=on-failure)
    NEVER = "never"             # Never restart (Restart=no)


class ProcessState(Enum):
    """Current state of a managed process."""
    PENDING = "pending"         # Not yet started
    RUNNING = "running"         # Currently executing
    STOPPED = "stopped"         # Exited normally (exit code 0)
    FAILED = "failed"           # Exited with error (non-zero exit code)
    BACKOFF = "backoff"         # Waiting before restart (exponential backoff)


@dataclass
class ProcessConfig:
    """Configuration for a single managed process.

    Attributes:
        name: Human-readable name for the process.
        command: Command to execute (list of strings, e.g., ["python", "server.py"]).
        restart_policy: When to restart the process.
        max_restarts: Maximum number of restarts before giving up (-1 for unlimited).
        health_check: Optional callable that returns True if the process is healthy.
            Takes the subprocess.Popen object as an argument.
        shutdown_timeout: Seconds to wait after SIGTERM before sending SIGKILL.
        backoff_base: Base delay in seconds for exponential backoff.
        backoff_max: Maximum backoff delay in seconds.
    """
    name: str
    command: list[str]
    restart_policy: RestartPolicy = RestartPolicy.ON_FAILURE
    max_restarts: int = 5
    health_check: Optional[Callable[[subprocess.Popen], bool]] = None
    shutdown_timeout: float = 10.0
    backoff_base: float = 1.0
    backoff_max: float = 60.0


@dataclass
class ProcessInfo:
    """Runtime information about a managed process.

    Attributes:
        config: The process configuration.
        state: Current state.
        pid: OS process ID (None if not running).
        restart_count: Number of times this process has been restarted.
        last_exit_code: Exit code from the last termination (None if never exited).
        started_at: Timestamp when the process was last started.
        stopped_at: Timestamp when the process last stopped.
        next_restart_at: Timestamp when the next restart attempt will be made
            (only relevant in BACKOFF state).
    """
    config: ProcessConfig
    state: ProcessState = ProcessState.PENDING
    pid: Optional[int] = None
    restart_count: int = 0
    last_exit_code: Optional[int] = None
    started_at: Optional[float] = None
    stopped_at: Optional[float] = None
    next_restart_at: Optional[float] = None


class ProcessSupervisor:
    """A minimal process supervisor (like systemd or Kubernetes kubelet).

    Manages a collection of child processes: starts them, monitors health,
    restarts on failure with exponential backoff, and handles graceful
    shutdown by propagating SIGTERM.

    Usage:
        supervisor = ProcessSupervisor()
        supervisor.add_process(ProcessConfig(
            name="web-server",
            command=["python", "-m", "http.server", "8080"],
            restart_policy=RestartPolicy.ON_FAILURE,
        ))
        supervisor.start_all()

        # In your main loop:
        while supervisor.is_running():
            supervisor.check_and_restart()
            time.sleep(1)

        # On shutdown:
        supervisor.shutdown_all()
    """

    def __init__(self) -> None:
        """Initialize the supervisor with no managed processes."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def add_process(self, config: ProcessConfig) -> None:
        """Register a process configuration with the supervisor.

        Args:
            config: The process configuration to add.

        Raises:
            ValueError: If a process with the same name already exists.

        HINT: Store the config and create a ProcessInfo entry in PENDING state.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def start_process(self, name: str) -> int:
        """Start a single managed process by name.

        Args:
            name: The name of the process to start.

        Returns:
            The PID of the started process.

        Raises:
            KeyError: If no process with the given name is registered.
            RuntimeError: If the process is already running.

        HINT: Use subprocess.Popen to spawn the process. Update ProcessInfo
        with the PID, state=RUNNING, and started_at timestamp.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def start_all(self) -> dict[str, int]:
        """Start all registered processes.

        Returns:
            Dictionary mapping process name to PID.

        HINT: Iterate over all registered processes and start each one.
        Skip processes that are already running.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def stop_process(self, name: str) -> int:
        """Stop a single managed process gracefully.

        Sends SIGTERM first, waits up to shutdown_timeout, then sends SIGKILL
        if the process hasn't exited.

        Args:
            name: The name of the process to stop.

        Returns:
            The exit code of the stopped process.

        Raises:
            KeyError: If no process with the given name is registered.
            RuntimeError: If the process is not running.

        HINT: Send SIGTERM, then poll with a timeout. If the process
        doesn't exit within shutdown_timeout, send SIGKILL. Update
        ProcessInfo with state, exit code, and stopped_at.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def check_and_restart(self) -> list[str]:
        """Check all processes and restart any that have exited unexpectedly.

        This is the core supervisor loop body. For each managed process:
        1. Check if the process is still running (poll the Popen object).
        2. If it exited, update state based on exit code.
        3. If restart policy says to restart, calculate backoff and schedule restart.
        4. If in BACKOFF state and enough time has passed, restart the process.

        Returns:
            List of process names that were restarted during this call.

        HINT: Use process.poll() to check if a subprocess has exited.
        Exponential backoff: delay = min(backoff_base * 2^restart_count, backoff_max)
        Track restart_count to enforce max_restarts.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_backoff_delay(self, name: str) -> float:
        """Calculate the exponential backoff delay for a process.

        Args:
            name: The name of the process.

        Returns:
            The delay in seconds before the next restart attempt.

        HINT: delay = min(base * 2^restart_count, max_delay)
        This is the same formula Kubernetes uses for CrashLoopBackOff.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def shutdown_all(self) -> dict[str, int]:
        """Gracefully shut down all running processes.

        Sends SIGTERM to all running processes, waits for graceful shutdown,
        then SIGKILL any that haven't exited.

        Returns:
            Dictionary mapping process name to exit code.

        HINT: Send SIGTERM to all processes first (don't wait sequentially —
        that would take N * timeout). Then wait for all to exit with a timeout.
        Finally, SIGKILL any survivors. This is how kubelet handles pod termination.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_process_info(self, name: str) -> ProcessInfo:
        """Get current information about a managed process.

        Args:
            name: The name of the process.

        Returns:
            ProcessInfo for the named process.

        Raises:
            KeyError: If no process with the given name is registered.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_all_info(self) -> dict[str, ProcessInfo]:
        """Get information about all managed processes.

        Returns:
            Dictionary mapping process name to ProcessInfo.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def is_running(self) -> bool:
        """Check if any managed process is in RUNNING or BACKOFF state.

        Returns:
            True if at least one process is running or scheduled for restart.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def should_restart(self, name: str) -> bool:
        """Determine if a process should be restarted based on its restart policy.

        Args:
            name: The name of the process.

        Returns:
            True if the process should be restarted.

        HINT: Check restart_policy, max_restarts, and last_exit_code.
        ALWAYS: always restart. ON_FAILURE: restart only if exit code != 0.
        NEVER: never restart. In all cases, respect max_restarts.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")
