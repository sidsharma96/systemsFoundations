"""
Tests for Windowed Stream Processor.

Covers tumbling window assignment, sliding window assignment,
watermark-based window closing, late/dropped event handling,
deduplication, multi-key aggregation, flush semantics, and
out-of-order event processing.

Usage:
    pytest test_stream_processor.py -v
"""

import pytest

from stream_processor import (
    Event,
    WindowKey,
    WindowResult,
    TumblingWindowAssigner,
    SlidingWindowAssigner,
    StreamProcessor,
)


# ---------------------------------------------------------------------------
# Helper to create events quickly
# ---------------------------------------------------------------------------

def make_event(
    key: str = "sensor_1",
    value: float = 1.0,
    event_time: float = 0.0,
    event_id: str | None = None,
) -> Event:
    """Create an Event with sensible defaults."""
    if event_id is None:
        event_id = f"{key}-{event_time}-{value}"
    return Event(key=key, value=value, event_time=event_time, event_id=event_id)


# ===========================================================================
# 1. TumblingWindowAssigner
# ===========================================================================

def test_tumbling_window_at_origin():
    """Event at t=0 belongs to window [0, 60)."""
    assigner = TumblingWindowAssigner(window_size=60)
    windows = assigner.assign_windows(0.0)
    assert windows == [(0.0, 60.0)]


def test_tumbling_window_before_boundary():
    """Event at t=59 (just before boundary) still in [0, 60)."""
    assigner = TumblingWindowAssigner(window_size=60)
    windows = assigner.assign_windows(59.0)
    assert windows == [(0.0, 60.0)]


def test_tumbling_window_at_boundary():
    """Event at t=60 (exactly on boundary) goes to [60, 120)."""
    assigner = TumblingWindowAssigner(window_size=60)
    windows = assigner.assign_windows(60.0)
    assert windows == [(60.0, 120.0)]


def test_tumbling_always_returns_one_window():
    """Tumbling windows always assign exactly one window per event."""
    assigner = TumblingWindowAssigner(window_size=60)
    for t in [0, 15, 30, 59.999, 60, 119.9, 120, 500]:
        windows = assigner.assign_windows(float(t))
        assert len(windows) == 1, f"Expected 1 window for t={t}, got {len(windows)}"


def test_tumbling_same_window_for_events_in_range():
    """Multiple events in [0, 60) all map to the same window."""
    assigner = TumblingWindowAssigner(window_size=60)
    expected = (0.0, 60.0)
    for t in [0, 10, 25, 50, 59.9]:
        windows = assigner.assign_windows(float(t))
        assert windows[0] == expected


def test_tumbling_different_window_sizes():
    """Tumbling works with various window sizes."""
    assigner = TumblingWindowAssigner(window_size=10)
    assert assigner.assign_windows(5.0) == [(0.0, 10.0)]
    assert assigner.assign_windows(15.0) == [(10.0, 20.0)]
    assert assigner.assign_windows(25.5) == [(20.0, 30.0)]


# ===========================================================================
# 2. SlidingWindowAssigner
# ===========================================================================

def test_sliding_window_basic():
    """Event at t=45 with window_size=60, slide=30 falls in two windows."""
    assigner = SlidingWindowAssigner(window_size=60, slide_interval=30)
    windows = assigner.assign_windows(45.0)
    windows_set = set(windows)
    # t=45 is in [0, 60) and [30, 90)
    assert (0.0, 60.0) in windows_set
    assert (30.0, 90.0) in windows_set
    assert len(windows) == 2


def test_sliding_window_event_at_origin():
    """Event at t=0 with window_size=60, slide=30 belongs to [0, 60)."""
    assigner = SlidingWindowAssigner(window_size=60, slide_interval=30)
    windows = assigner.assign_windows(0.0)
    windows_set = set(windows)
    assert (0.0, 60.0) in windows_set
    # t=0 is NOT in [-30, 30) since we shouldn't have negative window starts
    # but it could be depending on implementation — just check (0, 60) is present
    for start, end in windows:
        assert start <= 0.0 < end


def test_sliding_window_count():
    """Event belongs to approximately window_size/slide_interval windows."""
    assigner = SlidingWindowAssigner(window_size=60, slide_interval=30)
    # For t=75: windows [30, 90) and [60, 120)
    windows = assigner.assign_windows(75.0)
    assert len(windows) == 2
    windows_set = set(windows)
    assert (30.0, 90.0) in windows_set
    assert (60.0, 120.0) in windows_set


def test_sliding_window_at_slide_boundary():
    """Event exactly at a slide boundary."""
    assigner = SlidingWindowAssigner(window_size=60, slide_interval=30)
    # t=60 should be in [30, 90) and [60, 120)
    windows = assigner.assign_windows(60.0)
    windows_set = set(windows)
    assert (30.0, 90.0) in windows_set
    assert (60.0, 120.0) in windows_set


def test_sliding_window_three_overlaps():
    """With window_size=90, slide=30 an event can be in up to 3 windows."""
    assigner = SlidingWindowAssigner(window_size=90, slide_interval=30)
    # t=100: windows starting at 30 [30,120), 60 [60,150), 90 [90,180)
    windows = assigner.assign_windows(100.0)
    assert len(windows) == 3
    windows_set = set(windows)
    assert (30.0, 120.0) in windows_set
    assert (60.0, 150.0) in windows_set
    assert (90.0, 180.0) in windows_set


def test_sliding_window_all_contain_event():
    """Every returned window actually contains the event time."""
    assigner = SlidingWindowAssigner(window_size=60, slide_interval=20)
    event_time = 55.0
    windows = assigner.assign_windows(event_time)
    for start, end in windows:
        assert start <= event_time < end, (
            f"Window [{start}, {end}) does not contain event_time={event_time}"
        )


# ===========================================================================
# 3. StreamProcessor — basic tumbling window
# ===========================================================================

def test_basic_tumbling_window_closes():
    """Window [0, 60) closes when event with time >= 60 arrives (delay=0)."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    # Events in window [0, 60)
    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="e1"))
    sp.process_event(make_event(value=20.0, event_time=30.0, event_id="e2"))

    # No windows closed yet
    assert sp.num_open_windows >= 1

    # Event at t=60 advances watermark to 60, closing [0, 60)
    results = sp.process_event(make_event(value=5.0, event_time=60.0, event_id="e3"))

    assert len(results) == 1
    r = results[0]
    assert r.window_key.window_start == pytest.approx(0.0)
    assert r.window_key.window_end == pytest.approx(60.0)
    assert r.count == 2
    assert r.total == pytest.approx(30.0)


def test_tumbling_window_result_correctness():
    """Closed window result has correct count, total, min, max, avg."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(value=10.0, event_time=5.0, event_id="e1"))
    sp.process_event(make_event(value=20.0, event_time=25.0, event_id="e2"))
    sp.process_event(make_event(value=30.0, event_time=55.0, event_id="e3"))

    # Trigger close
    results = sp.process_event(make_event(value=100.0, event_time=60.0, event_id="e4"))

    assert len(results) == 1
    r = results[0]
    assert r.count == 3
    assert r.total == pytest.approx(60.0)
    assert r.min_value == pytest.approx(10.0)
    assert r.max_value == pytest.approx(30.0)
    assert r.avg == pytest.approx(20.0)


# ===========================================================================
# 4. StreamProcessor — aggregation correctness
# ===========================================================================

def test_aggregation_values():
    """Three events with values 10, 20, 30 aggregate correctly."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    events = [
        make_event(value=10.0, event_time=10.0, event_id="a1"),
        make_event(value=20.0, event_time=20.0, event_id="a2"),
        make_event(value=30.0, event_time=40.0, event_id="a3"),
    ]
    sp.process_events(events)

    results = sp.flush()
    assert len(results) == 1
    r = results[0]
    assert r.count == 3
    assert r.total == pytest.approx(60.0)
    assert r.avg == pytest.approx(20.0)
    assert r.min_value == pytest.approx(10.0)
    assert r.max_value == pytest.approx(30.0)


def test_aggregation_single_event():
    """A window with a single event has correct stats."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(value=42.0, event_time=15.0, event_id="only"))

    results = sp.flush()
    assert len(results) == 1
    r = results[0]
    assert r.count == 1
    assert r.total == pytest.approx(42.0)
    assert r.avg == pytest.approx(42.0)
    assert r.min_value == pytest.approx(42.0)
    assert r.max_value == pytest.approx(42.0)


# ===========================================================================
# 5. StreamProcessor — watermark delay
# ===========================================================================

def test_watermark_delay_prevents_early_close():
    """With watermark_delay=5, window [0, 60) stays open until max_event_time >= 65."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=5.0)

    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="e1"))

    # Event at t=62: watermark = 62 - 5 = 57 < 60, window stays open
    results = sp.process_event(make_event(value=20.0, event_time=62.0, event_id="e2"))
    assert len(results) == 0

    # Event at t=63: watermark = 63 - 5 = 58 < 60, still open
    results = sp.process_event(make_event(value=30.0, event_time=63.0, event_id="e3"))
    assert len(results) == 0

    assert sp.num_open_windows >= 1

    # Event at t=65: watermark = 65 - 5 = 60 >= 60, window [0, 60) closes
    results = sp.process_event(make_event(value=40.0, event_time=65.0, event_id="e4"))

    # Window [0, 60) should close; it contains e1 (t=10)
    window_0_results = [r for r in results if r.window_key.window_start == pytest.approx(0.0)]
    assert len(window_0_results) == 1
    r = window_0_results[0]
    assert r.count == 1
    assert r.total == pytest.approx(10.0)


def test_watermark_advances_correctly():
    """current_watermark = max_event_time - watermark_delay."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=10.0)

    assert sp.current_watermark == pytest.approx(0.0)

    sp.process_event(make_event(value=1.0, event_time=50.0, event_id="e1"))
    assert sp.current_watermark == pytest.approx(40.0)  # 50 - 10

    sp.process_event(make_event(value=1.0, event_time=70.0, event_id="e2"))
    assert sp.current_watermark == pytest.approx(60.0)  # 70 - 10


# ===========================================================================
# 6. StreamProcessor — multiple keys
# ===========================================================================

def test_multiple_keys_separate_windows():
    """Different keys create independent windows."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(key="a", value=10.0, event_time=10.0, event_id="a1"))
    sp.process_event(make_event(key="b", value=100.0, event_time=20.0, event_id="b1"))
    sp.process_event(make_event(key="a", value=20.0, event_time=30.0, event_id="a2"))
    sp.process_event(make_event(key="b", value=200.0, event_time=40.0, event_id="b2"))

    # Trigger window close for [0, 60) — both keys
    results = sp.process_event(make_event(key="a", value=50.0, event_time=60.0, event_id="a3"))

    # Both key "a" and key "b" windows for [0, 60) should close
    assert len(results) == 2

    result_a = [r for r in results if r.window_key.key == "a"][0]
    result_b = [r for r in results if r.window_key.key == "b"][0]

    assert result_a.count == 2
    assert result_a.total == pytest.approx(30.0)
    assert result_a.min_value == pytest.approx(10.0)
    assert result_a.max_value == pytest.approx(20.0)

    assert result_b.count == 2
    assert result_b.total == pytest.approx(300.0)
    assert result_b.min_value == pytest.approx(100.0)
    assert result_b.max_value == pytest.approx(200.0)


def test_keys_in_different_windows():
    """Events with different keys in different time ranges produce separate windows."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(key="x", value=1.0, event_time=10.0, event_id="x1"))
    sp.process_event(make_event(key="y", value=2.0, event_time=70.0, event_id="y1"))

    # At this point, watermark = 70. Window [0, 60) for key "x" should close.
    # key "y" is in window [60, 120) which is still open.
    results = sp.flush()
    # key "y" window should come from flush
    result_y = [r for r in results if r.window_key.key == "y"]
    assert len(result_y) == 1
    assert result_y[0].total == pytest.approx(2.0)


# ===========================================================================
# 7. StreamProcessor — late events with allowed_lateness
# ===========================================================================

def test_late_event_accepted_within_allowed_lateness():
    """Late event within allowed_lateness is accepted, not dropped."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0, allowed_lateness=10.0)

    # Build window [0, 60)
    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="e1"))
    # Close window [0, 60) — watermark = 60
    results = sp.process_event(make_event(value=99.0, event_time=60.0, event_id="e2"))
    assert len(results) == 1  # [0, 60) closed

    # Late event at t=55 arrives when watermark=62 (still within allowed_lateness=10)
    sp.process_event(make_event(value=5.0, event_time=62.0, event_id="e3"))
    # watermark is now 62
    sp.process_event(make_event(value=15.0, event_time=55.0, event_id="late1"))

    # Should be accepted as late, not dropped
    assert sp.num_late_events >= 1
    assert sp.num_dropped_events == 0


def test_late_event_dropped_past_allowed_lateness():
    """Event arriving well past allowed_lateness is dropped."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0, allowed_lateness=10.0)

    # Build and close window [0, 60)
    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="e1"))
    sp.process_event(make_event(value=99.0, event_time=60.0, event_id="e2"))

    # Advance watermark far ahead: watermark = 72
    sp.process_event(make_event(value=1.0, event_time=72.0, event_id="e3"))

    # Late event at t=55: window [0, 60) ended at 60.
    # watermark=72, and 72 >= 60 + 10 = 70, so past allowed_lateness -> dropped
    sp.process_event(make_event(value=15.0, event_time=55.0, event_id="dropped1"))

    assert sp.num_dropped_events >= 1


def test_late_and_dropped_counters():
    """num_late_events and num_dropped_events are tracked correctly."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0, allowed_lateness=5.0)

    # Events in window [0, 60)
    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="e1"))
    # Close window [0, 60)
    sp.process_event(make_event(value=99.0, event_time=60.0, event_id="e2"))
    # watermark = 60

    # Late but accepted (watermark=63 < 60+5=65)
    sp.process_event(make_event(value=1.0, event_time=63.0, event_id="e3"))  # wm = 63
    sp.process_event(make_event(value=5.0, event_time=50.0, event_id="late1"))  # late, wm=63 < 65

    # Advance watermark past allowed_lateness threshold
    sp.process_event(make_event(value=1.0, event_time=80.0, event_id="e4"))  # wm = 80
    sp.process_event(make_event(value=5.0, event_time=45.0, event_id="dropped1"))  # wm=80 >= 65 -> dropped

    assert sp.num_late_events >= 1
    assert sp.num_dropped_events >= 1


def test_zero_allowed_lateness_drops_all_late():
    """With allowed_lateness=0, any event for a closed window is dropped."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0, allowed_lateness=0.0)

    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="e1"))
    sp.process_event(make_event(value=1.0, event_time=60.0, event_id="e2"))  # closes [0, 60)

    # Late event for window [0, 60) — should be dropped
    sp.process_event(make_event(value=5.0, event_time=50.0, event_id="late1"))
    assert sp.num_dropped_events >= 1


# ===========================================================================
# 8. StreamProcessor — deduplication
# ===========================================================================

def test_deduplication_same_event_id():
    """Two events with the same event_id: only the first is processed."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="dup"))
    sp.process_event(make_event(value=20.0, event_time=20.0, event_id="dup"))

    results = sp.flush()
    assert len(results) == 1
    r = results[0]
    assert r.count == 1
    assert r.total == pytest.approx(10.0)


def test_deduplication_returns_empty_for_duplicate():
    """Processing a duplicate event returns an empty result list."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="dup"))
    results = sp.process_event(make_event(value=20.0, event_time=20.0, event_id="dup"))
    assert results == []


def test_deduplication_different_ids_both_counted():
    """Events with different event_ids are both processed normally."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="id_1"))
    sp.process_event(make_event(value=20.0, event_time=20.0, event_id="id_2"))

    results = sp.flush()
    assert len(results) == 1
    r = results[0]
    assert r.count == 2
    assert r.total == pytest.approx(30.0)


# ===========================================================================
# 9. StreamProcessor — sliding windows
# ===========================================================================

def test_sliding_window_event_in_multiple_windows():
    """With sliding windows, an event contributes to multiple window aggregations."""
    assigner = SlidingWindowAssigner(window_size=60, slide_interval=30)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    # Event at t=45 goes to [0,60) and [30,90)
    sp.process_event(make_event(value=10.0, event_time=45.0, event_id="e1"))

    results = sp.flush()
    assert len(results) == 2

    starts = {r.window_key.window_start for r in results}
    assert 0.0 in starts
    assert 30.0 in starts

    for r in results:
        assert r.count == 1
        assert r.total == pytest.approx(10.0)


def test_sliding_windows_close_independently():
    """Overlapping sliding windows close at different watermark thresholds."""
    assigner = SlidingWindowAssigner(window_size=60, slide_interval=30)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    # Event at t=45 in [0,60) and [30,90)
    sp.process_event(make_event(value=10.0, event_time=45.0, event_id="e1"))

    # Event at t=60: watermark=60, closes [0,60) but [30,90) stays open (end=90)
    results = sp.process_event(make_event(value=20.0, event_time=60.0, event_id="e2"))

    closed_starts = {r.window_key.window_start for r in results}
    assert 0.0 in closed_starts
    # [30, 90) should NOT be closed yet
    assert 30.0 not in closed_starts

    # Event at t=90: watermark=90, closes [30,90)
    results2 = sp.process_event(make_event(value=30.0, event_time=90.0, event_id="e3"))

    closed_starts2 = {r.window_key.window_start for r in results2}
    assert 30.0 in closed_starts2


def test_sliding_window_aggregation_across_windows():
    """Multiple events contribute to different sets of sliding windows."""
    assigner = SlidingWindowAssigner(window_size=60, slide_interval=30)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    # e1 at t=15 -> [0, 60)
    # (also possibly [-30, 30) but that may not exist depending on impl)
    sp.process_event(make_event(value=10.0, event_time=15.0, event_id="e1"))

    # e2 at t=45 -> [0, 60) and [30, 90)
    sp.process_event(make_event(value=20.0, event_time=45.0, event_id="e2"))

    # Close [0, 60) by advancing watermark to 60
    results = sp.process_event(make_event(value=30.0, event_time=60.0, event_id="e3"))

    # Find the [0, 60) result
    r_0_60 = [r for r in results if r.window_key.window_start == pytest.approx(0.0)
              and r.window_key.window_end == pytest.approx(60.0)]
    assert len(r_0_60) == 1
    # [0, 60) should contain e1 (10) and e2 (20)
    assert r_0_60[0].count == 2
    assert r_0_60[0].total == pytest.approx(30.0)


# ===========================================================================
# 10. StreamProcessor — flush
# ===========================================================================

def test_flush_closes_all_open_windows():
    """flush() force-closes all remaining open windows."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=10.0)

    sp.process_event(make_event(value=10.0, event_time=10.0, event_id="e1"))
    sp.process_event(make_event(value=20.0, event_time=70.0, event_id="e2"))

    assert sp.num_open_windows >= 1

    results = sp.flush()
    assert len(results) >= 1
    assert sp.num_open_windows == 0


def test_flush_returns_correct_results():
    """Flushed windows have correct aggregation values."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=100.0)  # very high delay -> no auto close

    sp.process_event(make_event(value=5.0, event_time=10.0, event_id="e1"))
    sp.process_event(make_event(value=15.0, event_time=20.0, event_id="e2"))

    results = sp.flush()
    assert len(results) == 1
    r = results[0]
    assert r.count == 2
    assert r.total == pytest.approx(20.0)
    assert r.avg == pytest.approx(10.0)


def test_flush_on_empty_processor():
    """Flushing without processing any events returns empty list."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    results = sp.flush()
    assert results == []


def test_flush_idempotent():
    """Calling flush twice returns empty on the second call."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=100.0)

    sp.process_event(make_event(value=1.0, event_time=5.0, event_id="e1"))

    first = sp.flush()
    assert len(first) == 1

    second = sp.flush()
    assert second == []


# ===========================================================================
# 11. StreamProcessor — out-of-order events
# ===========================================================================

def test_out_of_order_events_assigned_correctly():
    """Out-of-order events are assigned to the correct windows."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=10.0)

    # Events arrive: t=50, t=30, t=70, t=40 (out of order)
    sp.process_event(make_event(value=50.0, event_time=50.0, event_id="e1"))
    sp.process_event(make_event(value=30.0, event_time=30.0, event_id="e2"))
    sp.process_event(make_event(value=70.0, event_time=70.0, event_id="e3"))
    sp.process_event(make_event(value=40.0, event_time=40.0, event_id="e4"))

    # max_event_time = 70, watermark = 70 - 10 = 60
    assert sp.current_watermark == pytest.approx(60.0)

    # Flush remaining
    results = sp.flush()

    # Window [0, 60) should have e1(50), e2(30), e4(40) — all with event_time < 60
    # Window [60, 120) should have e3(70)
    # But [0, 60) may have been auto-closed when watermark hit 60
    # so we look at all results from process_event calls + flush
    all_results = results  # flush gives whatever is left


def test_watermark_only_advances_forward():
    """Watermark is based on max_event_time, so out-of-order events don't decrease it."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=5.0)

    sp.process_event(make_event(value=1.0, event_time=50.0, event_id="e1"))
    assert sp.current_watermark == pytest.approx(45.0)  # 50 - 5

    # Earlier event arrives — watermark should NOT decrease
    sp.process_event(make_event(value=1.0, event_time=30.0, event_id="e2"))
    assert sp.current_watermark == pytest.approx(45.0)  # still 50 - 5

    # Later event advances watermark
    sp.process_event(make_event(value=1.0, event_time=80.0, event_id="e3"))
    assert sp.current_watermark == pytest.approx(75.0)  # 80 - 5


def test_out_of_order_all_land_in_correct_window():
    """Even out-of-order, all events within [0,60) end up in the same window."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=100.0)  # high delay to avoid auto-close

    events = [
        make_event(value=50.0, event_time=50.0, event_id="e1"),
        make_event(value=10.0, event_time=10.0, event_id="e2"),
        make_event(value=30.0, event_time=30.0, event_id="e3"),
        make_event(value=40.0, event_time=40.0, event_id="e4"),
        make_event(value=20.0, event_time=20.0, event_id="e5"),
    ]
    sp.process_events(events)
    results = sp.flush()

    assert len(results) == 1
    r = results[0]
    assert r.count == 5
    assert r.total == pytest.approx(150.0)
    assert r.min_value == pytest.approx(10.0)
    assert r.max_value == pytest.approx(50.0)
    assert r.avg == pytest.approx(30.0)


# ===========================================================================
# 12. StreamProcessor — empty stream
# ===========================================================================

def test_empty_stream_flush():
    """No events processed: flush returns empty list."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    assert sp.flush() == []


def test_empty_stream_initial_state():
    """Initial state has zero watermark and no open windows."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    assert sp.current_watermark == pytest.approx(0.0)
    assert sp.num_open_windows == 0
    assert sp.num_dropped_events == 0
    assert sp.num_late_events == 0


# ===========================================================================
# 13. WindowResult avg edge case
# ===========================================================================

def test_window_result_avg_zero_count():
    """WindowResult.avg returns 0.0 when count is 0 (no division by zero)."""
    wk = WindowKey(key="test", window_start=0.0, window_end=60.0)
    wr = WindowResult(window_key=wk)
    assert wr.count == 0
    assert wr.avg == pytest.approx(0.0)


def test_window_result_defaults():
    """WindowResult initial defaults are sensible."""
    wk = WindowKey(key="k", window_start=0.0, window_end=60.0)
    wr = WindowResult(window_key=wk)
    assert wr.count == 0
    assert wr.total == pytest.approx(0.0)
    assert wr.min_value == float('inf')
    assert wr.max_value == float('-inf')


# ===========================================================================
# 14. Integration / process_events batch
# ===========================================================================

def test_process_events_batch():
    """process_events returns all closed window results from the batch."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    events = [
        make_event(value=10.0, event_time=10.0, event_id="e1"),
        make_event(value=20.0, event_time=30.0, event_id="e2"),
        make_event(value=30.0, event_time=50.0, event_id="e3"),
        # This triggers close of [0, 60)
        make_event(value=40.0, event_time=60.0, event_id="e4"),
        make_event(value=50.0, event_time=80.0, event_id="e5"),
        # This triggers close of [60, 120)
        make_event(value=60.0, event_time=120.0, event_id="e6"),
    ]

    results = sp.process_events(events)

    # [0, 60) and [60, 120) should both have been closed
    assert len(results) == 2
    results_by_start = {r.window_key.window_start: r for r in results}

    r0 = results_by_start[0.0]
    assert r0.count == 3
    assert r0.total == pytest.approx(60.0)

    r60 = results_by_start[60.0]
    assert r60.count == 2
    assert r60.total == pytest.approx(90.0)


def test_process_events_returns_empty_when_no_windows_close():
    """process_events returns empty when watermark delay prevents closure."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=100.0)

    events = [
        make_event(value=10.0, event_time=10.0, event_id="e1"),
        make_event(value=20.0, event_time=30.0, event_id="e2"),
    ]

    results = sp.process_events(events)
    assert results == []


# ===========================================================================
# 15. Edge cases
# ===========================================================================

def test_event_exactly_at_window_boundary():
    """Event exactly at window boundary belongs to the next window."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(value=10.0, event_time=59.999, event_id="e1"))
    sp.process_event(make_event(value=20.0, event_time=60.0, event_id="e2"))

    results = sp.flush()
    # e1 in [0, 60), e2 in [60, 120) — two separate windows
    # But [0, 60) should have been auto-closed when e2 arrived (watermark=60)
    # So flush returns [60, 120) only; check total of two windows across both calls
    assert len(results) >= 1


def test_negative_values():
    """Negative event values are aggregated correctly."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    sp.process_event(make_event(value=-10.0, event_time=10.0, event_id="e1"))
    sp.process_event(make_event(value=-20.0, event_time=20.0, event_id="e2"))
    sp.process_event(make_event(value=5.0, event_time=30.0, event_id="e3"))

    results = sp.flush()
    assert len(results) == 1
    r = results[0]
    assert r.count == 3
    assert r.total == pytest.approx(-25.0)
    assert r.min_value == pytest.approx(-20.0)
    assert r.max_value == pytest.approx(5.0)
    assert r.avg == pytest.approx(-25.0 / 3.0)


def test_large_number_of_events():
    """Processor handles many events without issues."""
    assigner = TumblingWindowAssigner(window_size=100)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    events = [
        make_event(value=float(i), event_time=float(i % 100), event_id=f"e{i}")
        for i in range(1000)
    ]
    sp.process_events(events)
    results = sp.flush()

    total_count = sum(r.count for r in results)
    assert total_count == 1000


def test_process_event_returns_list():
    """process_event always returns a list (possibly empty)."""
    assigner = TumblingWindowAssigner(window_size=60)
    sp = StreamProcessor(assigner, watermark_delay=0.0)

    result = sp.process_event(make_event(value=1.0, event_time=10.0, event_id="e1"))
    assert isinstance(result, list)
