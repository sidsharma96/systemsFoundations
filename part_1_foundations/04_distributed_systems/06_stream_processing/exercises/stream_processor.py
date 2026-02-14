"""
Windowed Stream Processor

Build a stream processor that handles windowed aggregation over unbounded
event streams. Implements tumbling windows, sliding windows, watermark-based
late event handling, and exactly-once aggregation semantics.

System Design Connection:
    This is the core abstraction in Apache Flink and Kafka Streams. Every
    real-time analytics dashboard, fraud detection system, and monitoring
    pipeline uses windowed aggregation. Netflix's Keystone pipeline processes
    trillions of events per day through Flink with exactly these windowing
    primitives. The critical engineering decision is the watermark strategy:
    too aggressive (small allowed lateness) and you lose events; too
    conservative (large allowed lateness) and your results are delayed.

DDIA Reference: Chapter 11 (Stream Processing) — Windowing section
Flink Deep Dive: HelloInterview "Flink Deep Dive for System Design Interviews"
    — "Do I really need real-time latencies?" is the first question to ask

Usage:
    pytest test_stream_processor.py
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


@dataclass(frozen=True)
class Event:
    """
    An event in the stream.

    Attributes:
        key: Grouping key (e.g., user_id, sensor_id).
        value: The event value (numeric for aggregation).
        event_time: When the event actually occurred (epoch seconds).
            This is the time the event was generated, NOT when it was processed.
        event_id: Unique identifier for deduplication (exactly-once).
    """
    key: str
    value: float
    event_time: float
    event_id: str


@dataclass(frozen=True)
class WindowKey:
    """
    Identifies a specific window instance.

    Attributes:
        key: The grouping key from the event.
        window_start: Start time of the window (inclusive).
        window_end: End time of the window (exclusive).
    """
    key: str
    window_start: float
    window_end: float


@dataclass
class WindowResult:
    """
    The aggregated result for a window.

    Attributes:
        window_key: Which window this result is for.
        count: Number of events in the window.
        total: Sum of event values.
        min_value: Minimum event value.
        max_value: Maximum event value.
    """
    window_key: WindowKey
    count: int = 0
    total: float = 0.0
    min_value: float = float('inf')
    max_value: float = float('-inf')

    @property
    def avg(self) -> float:
        """Average value in the window."""
        return self.total / self.count if self.count > 0 else 0.0


class WindowType(Enum):
    """Types of windows supported by the processor."""
    TUMBLING = "tumbling"   # Fixed-size, non-overlapping
    SLIDING = "sliding"     # Fixed-size, overlapping (with slide interval)


class TumblingWindowAssigner:
    """
    Assigns events to tumbling (fixed-size, non-overlapping) windows.

    Example with window_size=60 (1 minute):
        Window 0: [0, 60)
        Window 1: [60, 120)
        Window 2: [120, 180)

    Each event belongs to exactly one window.
    """

    def __init__(self, window_size: float) -> None:
        """
        Args:
            window_size: Size of each window in seconds.
        """
        # HINT: Store window_size
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def assign_windows(self, event_time: float) -> list[tuple[float, float]]:
        """
        Determine which window(s) an event belongs to.

        For tumbling windows, each event belongs to exactly one window.

        Args:
            event_time: The event's timestamp.

        Returns:
            List of (window_start, window_end) tuples.
            For tumbling windows, this list always has exactly one element.
        """
        # HINT: window_start = event_time - (event_time % window_size)
        # window_end = window_start + window_size
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class SlidingWindowAssigner:
    """
    Assigns events to sliding (overlapping) windows.

    Example with window_size=60, slide_interval=30:
        Window 0: [0, 60)
        Window 1: [30, 90)
        Window 2: [60, 120)

    Each event may belong to multiple windows (window_size / slide_interval).
    """

    def __init__(self, window_size: float, slide_interval: float) -> None:
        """
        Args:
            window_size: Size of each window in seconds.
            slide_interval: How often a new window starts.
        """
        # HINT: Store window_size and slide_interval
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def assign_windows(self, event_time: float) -> list[tuple[float, float]]:
        """
        Determine which windows an event belongs to.

        For sliding windows, an event can belong to multiple overlapping windows.

        Args:
            event_time: The event's timestamp.

        Returns:
            List of (window_start, window_end) tuples the event falls into.
        """
        # HINT: Find all windows that contain event_time.
        # A window [start, start + window_size) contains event_time if:
        #   start <= event_time < start + window_size
        # Windows start at multiples of slide_interval.
        # The earliest window start that could contain event_time is:
        #   event_time - window_size + slide_interval (rounded down to slide boundary)
        # Iterate from there, adding windows until start > event_time
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class StreamProcessor:
    """
    A windowed stream processor with watermark-based late event handling.

    Processes an event stream by:
        1. Assigning each event to one or more windows
        2. Aggregating event values within each window
        3. Using watermarks to determine when a window is "complete"
        4. Handling late events (events that arrive after their window closed)
        5. Deduplicating events by event_id (exactly-once semantics)

    Watermark: An assertion that "no more events with event_time < W will arrive."
    When the watermark passes a window's end time, that window is closed and
    its result is emitted.

    Attributes:
        window_assigner: Determines which windows events belong to.
        allowed_lateness: How long after a window closes to still accept late events.
        watermark: Current watermark (advances as events arrive).
        max_event_time: The maximum event_time seen so far.
        watermark_delay: How far behind max_event_time the watermark trails.
    """

    def __init__(
        self,
        window_assigner: TumblingWindowAssigner | SlidingWindowAssigner,
        watermark_delay: float = 5.0,
        allowed_lateness: float = 0.0,
    ) -> None:
        """
        Initialize the stream processor.

        Args:
            window_assigner: Determines window assignment for events.
            watermark_delay: Watermark = max_event_time - watermark_delay.
                Accounts for expected out-of-order-ness in the stream.
            allowed_lateness: Seconds after window close to still accept events.
                Events arriving after window_end + allowed_lateness are dropped.
        """
        # HINT: Store parameters. Initialize:
        #   - watermark = 0.0
        #   - max_event_time = 0.0
        #   - active_windows: dict[WindowKey, WindowResult] (open windows)
        #   - closed_results: list[WindowResult] (emitted results)
        #   - seen_event_ids: set[str] (for deduplication)
        #   - late_events: list[Event] (events that arrived late but within allowed_lateness)
        #   - dropped_events: list[Event] (events too late, dropped entirely)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def process_event(self, event: Event) -> list[WindowResult]:
        """
        Process a single event through the stream processor.

        Steps:
            1. Deduplicate: skip if event_id already seen
            2. Update max_event_time and watermark
            3. Assign event to windows
            4. For each assigned window:
                a. If window is still open: add event to window aggregation
                b. If window is closed but within allowed_lateness: add as late event
                c. If window is past allowed_lateness: drop the event
            5. Check if any windows should be closed (watermark passed window_end)
            6. Return any newly closed window results

        Args:
            event: The event to process.

        Returns:
            List of WindowResult for any windows that were just closed.
        """
        # HINT:
        # 1. Check event_id in seen_event_ids — if seen, return [] (deduplicated)
        # 2. Add event_id to seen_event_ids
        # 3. Update max_event_time = max(max_event_time, event.event_time)
        # 4. Update watermark = max_event_time - watermark_delay
        # 5. Get windows from window_assigner.assign_windows(event.event_time)
        # 6. For each window, create WindowKey(event.key, start, end):
        #    - If watermark < window_end: window is open, aggregate event
        #    - Elif watermark < window_end + allowed_lateness: late but accepted
        #    - Else: too late, add to dropped_events
        # 7. Close windows: any active window where watermark >= window_end
        #    - Move to closed_results, return newly closed
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def process_events(self, events: list[Event]) -> list[WindowResult]:
        """
        Process a batch of events, returning all closed window results.

        Args:
            events: List of events to process (in arrival order).

        Returns:
            All window results that were closed during processing.
        """
        # HINT: Call process_event for each event, collect all results
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def flush(self) -> list[WindowResult]:
        """
        Force-close all remaining open windows and return their results.

        Called at the end of processing to emit results for windows that
        haven't been closed by the watermark yet.

        Returns:
            Results for all remaining open windows.
        """
        # HINT: Move all active_windows to closed_results, return them
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _aggregate_event(self, window_key: WindowKey, event: Event) -> None:
        """
        Add an event's value to a window's aggregation.

        Updates count, total, min_value, and max_value.

        Args:
            window_key: The window to aggregate into.
            event: The event to aggregate.
        """
        # HINT: Get or create WindowResult for this window_key in active_windows.
        # Update count += 1, total += event.value,
        # min_value = min(min_value, event.value),
        # max_value = max(max_value, event.value)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def num_open_windows(self) -> int:
        """Number of currently open (not yet closed) windows."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def num_dropped_events(self) -> int:
        """Number of events dropped for being too late."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def num_late_events(self) -> int:
        """Number of late events that were still accepted."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def current_watermark(self) -> float:
        """Current watermark value."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")
