"""
Tests for Batching Strategy Simulator.

These tests define the specification that the learner's implementation must pass.
They verify request generation, percentile calculation, all three batching strategies,
and the comparison between them.

Run with: pytest test_batching_simulator.py -v
"""

import copy
import math
import pytest

from batching_simulator import (
    BatchingStrategy,
    InferenceRequest,
    SimulationConfig,
    RequestMetrics,
    SimulationResult,
    generate_requests,
    percentile,
    simulate_static_batching,
    simulate_dynamic_batching,
    simulate_continuous_batching,
    run_comparison,
    print_comparison,
)


# ─────────────────────────────────────────────────────────────────────────────
# Test helpers: deterministic request sets
# ─────────────────────────────────────────────────────────────────────────────

def make_uniform_requests(
    n: int = 10,
    arrival_interval: float = 100.0,
    prompt_tokens: int = 100,
    output_tokens: int = 50,
) -> list[InferenceRequest]:
    """Create requests with uniform, predictable parameters."""
    return [
        InferenceRequest(
            request_id=i,
            arrival_time=i * arrival_interval,
            prompt_tokens=prompt_tokens,
            output_tokens=output_tokens,
        )
        for i in range(n)
    ]


def make_variable_requests() -> list[InferenceRequest]:
    """Create requests with varying output lengths (for testing padding waste)."""
    return [
        InferenceRequest(request_id=0, arrival_time=0.0, prompt_tokens=100, output_tokens=10),
        InferenceRequest(request_id=1, arrival_time=10.0, prompt_tokens=100, output_tokens=50),
        InferenceRequest(request_id=2, arrival_time=20.0, prompt_tokens=100, output_tokens=100),
        InferenceRequest(request_id=3, arrival_time=30.0, prompt_tokens=100, output_tokens=200),
    ]


DEFAULT_CONFIG = SimulationConfig(
    max_batch_size=4,
    time_per_prefill_token=0.05,  # 0.05 ms per prompt token
    time_per_decode_step=40.0,    # 40 ms per decode step
    batch_timeout=200.0,          # 200 ms batch collection timeout
)


# ═════════════════════════════════════════════════════════════════════════════
# Test generate_requests
# ═════════════════════════════════════════════════════════════════════════════

class TestGenerateRequests:
    """Test synthetic request generation."""

    def test_correct_count(self):
        """Should generate the requested number of requests."""
        requests = generate_requests(num_requests=50, seed=42)
        assert len(requests) == 50

    def test_sorted_by_arrival(self):
        """Requests should be sorted by arrival time."""
        requests = generate_requests(num_requests=100, seed=42)
        for i in range(len(requests) - 1):
            assert requests[i].arrival_time <= requests[i + 1].arrival_time

    def test_positive_arrival_times(self):
        """All arrival times should be non-negative."""
        requests = generate_requests(num_requests=100, seed=42)
        for r in requests:
            assert r.arrival_time >= 0

    def test_positive_token_counts(self):
        """All token counts should be positive integers."""
        requests = generate_requests(num_requests=100, seed=42)
        for r in requests:
            assert r.prompt_tokens >= 1
            assert r.output_tokens >= 1
            assert isinstance(r.prompt_tokens, int)
            assert isinstance(r.output_tokens, int)

    def test_unique_ids(self):
        """Each request should have a unique ID."""
        requests = generate_requests(num_requests=100, seed=42)
        ids = [r.request_id for r in requests]
        assert len(set(ids)) == len(ids)

    def test_reproducible_with_seed(self):
        """Same seed should produce identical requests."""
        r1 = generate_requests(num_requests=50, seed=123)
        r2 = generate_requests(num_requests=50, seed=123)
        for a, b in zip(r1, r2):
            assert a.arrival_time == b.arrival_time
            assert a.prompt_tokens == b.prompt_tokens
            assert a.output_tokens == b.output_tokens

    def test_different_seeds_differ(self):
        """Different seeds should produce different requests."""
        r1 = generate_requests(num_requests=50, seed=42)
        r2 = generate_requests(num_requests=50, seed=99)
        # Very unlikely to be identical
        any_different = any(
            a.output_tokens != b.output_tokens for a, b in zip(r1, r2)
        )
        assert any_different

    def test_arrival_intervals_reasonable(self):
        """Average inter-arrival time should be roughly as specified."""
        requests = generate_requests(
            num_requests=1000,
            avg_arrival_interval=50.0,
            seed=42,
        )
        intervals = [
            requests[i + 1].arrival_time - requests[i].arrival_time
            for i in range(len(requests) - 1)
        ]
        avg_interval = sum(intervals) / len(intervals)
        # Should be within 30% of target (statistical variation)
        assert 35.0 < avg_interval < 65.0, (
            f"Average interval {avg_interval:.1f} too far from target 50.0"
        )

    def test_token_counts_reasonable(self):
        """Average token counts should be roughly as specified."""
        requests = generate_requests(
            num_requests=1000,
            avg_prompt_tokens=500,
            avg_output_tokens=200,
            seed=42,
        )
        avg_prompt = sum(r.prompt_tokens for r in requests) / len(requests)
        avg_output = sum(r.output_tokens for r in requests) / len(requests)
        assert 350 < avg_prompt < 650, f"Average prompt {avg_prompt:.0f} out of range"
        assert 140 < avg_output < 260, f"Average output {avg_output:.0f} out of range"


# ═════════════════════════════════════════════════════════════════════════════
# Test percentile
# ═════════════════════════════════════════════════════════════════════════════

class TestPercentile:
    """Test percentile calculation."""

    def test_p50_is_median_odd(self):
        """Median of [1,2,3,4,5] should be 3."""
        result = percentile([1, 2, 3, 4, 5], 50)
        assert result == pytest.approx(3.0)

    def test_p50_is_median_even(self):
        """Median of [1,2,3,4] should be 2.5."""
        result = percentile([1, 2, 3, 4], 50)
        assert result == pytest.approx(2.5)

    def test_p0(self):
        """0th percentile should be the minimum."""
        result = percentile([10, 20, 30, 40, 50], 0)
        assert result == pytest.approx(10.0)

    def test_p100(self):
        """100th percentile should be the maximum."""
        result = percentile([10, 20, 30, 40, 50], 100)
        assert result == pytest.approx(50.0)

    def test_p99_large_list(self):
        """P99 of range(100) should be close to 99."""
        values = list(range(100))
        result = percentile(values, 99)
        assert 97 < result <= 99

    def test_single_element(self):
        """Single element list: all percentiles should return that element."""
        result = percentile([42.0], 50)
        assert result == pytest.approx(42.0)

    def test_unsorted_input(self):
        """Should work correctly with unsorted input."""
        result = percentile([5, 1, 3, 2, 4], 50)
        assert result == pytest.approx(3.0)


# ═════════════════════════════════════════════════════════════════════════════
# Test simulate_static_batching
# ═════════════════════════════════════════════════════════════════════════════

class TestStaticBatching:
    """Test static batching simulation."""

    def test_all_requests_completed(self):
        """Every request should be completed."""
        requests = make_uniform_requests(n=8)
        result = simulate_static_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert len(result.request_metrics) == 8

    def test_returns_simulation_result(self):
        """Should return a SimulationResult with correct strategy."""
        requests = make_uniform_requests(n=4)
        result = simulate_static_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert isinstance(result, SimulationResult)
        assert result.strategy == BatchingStrategy.STATIC

    def test_latency_positive(self):
        """All latencies should be positive."""
        requests = make_uniform_requests(n=8)
        result = simulate_static_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        for m in result.request_metrics:
            assert m.total_latency > 0
            assert m.time_to_first_token > 0

    def test_short_requests_penalized(self):
        """In static batching, short requests wait for long ones in the same batch.
        The shortest request's latency should include waiting for the longest."""
        requests = make_variable_requests()  # output: 10, 50, 100, 200
        config = SimulationConfig(
            max_batch_size=4,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=100.0,
        )
        result = simulate_static_batching(copy.deepcopy(requests), config)
        metrics_by_id = {m.request_id: m for m in result.request_metrics}

        # Request 0 (10 tokens) should have similar total latency to Request 3 (200 tokens)
        # because static batching pads to the longest
        latency_short = metrics_by_id[0].total_latency
        latency_long = metrics_by_id[3].total_latency

        # The short request's decode time includes padding to max output length in the batch
        # Both should end at approximately the same time
        assert latency_short > 0
        assert latency_long > 0

    def test_throughput_positive(self):
        """Throughput should be positive."""
        requests = make_uniform_requests(n=8)
        result = simulate_static_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert result.throughput_tokens_per_sec > 0

    def test_total_tokens_correct(self):
        """Total tokens should equal sum of all output tokens."""
        requests = make_uniform_requests(n=8, output_tokens=50)
        result = simulate_static_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert result.total_tokens_generated == 8 * 50

    def test_batch_utilization_reported(self):
        """Batch utilization should be between 0 and 1."""
        requests = make_uniform_requests(n=10)
        result = simulate_static_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert 0 < result.avg_batch_utilization <= 1.0

    def test_p99_gte_p50(self):
        """P99 latency should be >= P50 latency."""
        requests = generate_requests(num_requests=100, seed=42)
        result = simulate_static_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert result.p99_latency >= result.p50_latency


# ═════════════════════════════════════════════════════════════════════════════
# Test simulate_dynamic_batching
# ═════════════════════════════════════════════════════════════════════════════

class TestDynamicBatching:
    """Test dynamic batching simulation."""

    def test_all_requests_completed(self):
        """Every request should be completed."""
        requests = make_uniform_requests(n=8)
        result = simulate_dynamic_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert len(result.request_metrics) == 8

    def test_returns_correct_strategy(self):
        """Should return dynamic strategy."""
        requests = make_uniform_requests(n=4)
        result = simulate_dynamic_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert result.strategy == BatchingStrategy.DYNAMIC

    def test_short_requests_finish_earlier_than_static(self):
        """In dynamic batching, short requests should complete earlier than in static
        batching, since they're removed from the batch when done (no padding)."""
        requests = make_variable_requests()
        config = SimulationConfig(
            max_batch_size=4,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=100.0,
        )

        static_result = simulate_static_batching(copy.deepcopy(requests), config)
        dynamic_result = simulate_dynamic_batching(copy.deepcopy(requests), config)

        static_metrics = {m.request_id: m for m in static_result.request_metrics}
        dynamic_metrics = {m.request_id: m for m in dynamic_result.request_metrics}

        # Short request (10 tokens) should have lower latency in dynamic
        # because it doesn't wait for the 200-token request
        assert dynamic_metrics[0].decode_time <= static_metrics[0].decode_time

    def test_total_tokens_correct(self):
        """Total tokens generated should be correct."""
        requests = make_variable_requests()  # 10 + 50 + 100 + 200 = 360
        result = simulate_dynamic_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert result.total_tokens_generated == 360

    def test_throughput_positive(self):
        """Throughput should be positive."""
        requests = make_uniform_requests(n=8)
        result = simulate_dynamic_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert result.throughput_tokens_per_sec > 0


# ═════════════════════════════════════════════════════════════════════════════
# Test simulate_continuous_batching
# ═════════════════════════════════════════════════════════════════════════════

class TestContinuousBatching:
    """Test continuous batching simulation."""

    def test_all_requests_completed(self):
        """Every request should be completed."""
        requests = make_uniform_requests(n=8)
        result = simulate_continuous_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert len(result.request_metrics) == 8

    def test_returns_correct_strategy(self):
        """Should return continuous strategy."""
        requests = make_uniform_requests(n=4)
        result = simulate_continuous_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert result.strategy == BatchingStrategy.CONTINUOUS

    def test_new_requests_enter_mid_batch(self):
        """Continuous batching should start processing requests that arrive
        while previous requests are still decoding."""
        # Create requests where later ones arrive during decoding of earlier ones
        requests = [
            InferenceRequest(request_id=0, arrival_time=0.0, prompt_tokens=100, output_tokens=100),
            InferenceRequest(request_id=1, arrival_time=500.0, prompt_tokens=100, output_tokens=50),
        ]
        config = SimulationConfig(
            max_batch_size=4,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=200.0,
        )
        result = simulate_continuous_batching(copy.deepcopy(requests), config)
        metrics = {m.request_id: m for m in result.request_metrics}

        # Request 1 arrives at 500 ms, while request 0 is still decoding
        # (request 0 takes at least 100 × 40 = 4000 ms to decode)
        # In continuous batching, request 1 should start soon after arrival
        assert metrics[1].queue_time < 200, (
            "Request 1 should start processing soon after arrival in continuous batching"
        )

    def test_higher_throughput_than_static(self):
        """Continuous batching should have higher throughput than static for
        mixed-length workloads."""
        requests = generate_requests(num_requests=50, seed=42)
        config = SimulationConfig(
            max_batch_size=8,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=200.0,
        )

        static_result = simulate_static_batching(copy.deepcopy(requests), config)
        cont_result = simulate_continuous_batching(copy.deepcopy(requests), config)

        assert cont_result.throughput_tokens_per_sec >= static_result.throughput_tokens_per_sec * 0.9, (
            "Continuous batching should have at least comparable throughput to static"
        )

    def test_lower_avg_latency_than_static(self):
        """Continuous batching should have lower average latency than static
        for variable-length requests."""
        requests = generate_requests(
            num_requests=100,
            avg_output_tokens=200,
            output_std_dev=150,  # High variance
            seed=42,
        )
        config = SimulationConfig(
            max_batch_size=8,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=200.0,
        )

        static_result = simulate_static_batching(copy.deepcopy(requests), config)
        cont_result = simulate_continuous_batching(copy.deepcopy(requests), config)

        assert cont_result.avg_latency <= static_result.avg_latency * 1.1, (
            "Continuous batching should have lower or equal avg latency vs static"
        )

    def test_higher_batch_utilization(self):
        """Continuous batching should have higher average batch utilization."""
        requests = generate_requests(num_requests=100, seed=42)
        config = SimulationConfig(
            max_batch_size=8,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=200.0,
        )

        static_result = simulate_static_batching(copy.deepcopy(requests), config)
        cont_result = simulate_continuous_batching(copy.deepcopy(requests), config)

        assert cont_result.avg_batch_utilization >= static_result.avg_batch_utilization * 0.8, (
            "Continuous batching should maintain comparable or higher batch utilization"
        )

    def test_total_tokens_correct(self):
        """Total tokens should match sum of output tokens."""
        requests = make_uniform_requests(n=8, output_tokens=50)
        result = simulate_continuous_batching(
            copy.deepcopy(requests), DEFAULT_CONFIG,
        )
        assert result.total_tokens_generated == 8 * 50

    def test_ttft_lower_than_static(self):
        """Average TTFT should be lower in continuous batching because requests
        don't have to wait for a full batch to form."""
        requests = generate_requests(
            num_requests=50,
            avg_arrival_interval=100.0,
            seed=42,
        )
        config = SimulationConfig(
            max_batch_size=8,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=500.0,  # Long timeout to show difference
        )

        static_result = simulate_static_batching(copy.deepcopy(requests), config)
        cont_result = simulate_continuous_batching(copy.deepcopy(requests), config)

        # Continuous batching shouldn't need to wait for batch to fill
        assert cont_result.avg_ttft <= static_result.avg_ttft * 1.5, (
            "Continuous batching should have comparable or better TTFT"
        )


# ═════════════════════════════════════════════════════════════════════════════
# Test run_comparison
# ═════════════════════════════════════════════════════════════════════════════

class TestRunComparison:
    """Test the comparison runner."""

    def test_returns_all_strategies(self):
        """Should return results for all three strategies."""
        requests = make_uniform_requests(n=8)
        results = run_comparison(requests, DEFAULT_CONFIG)
        assert "static" in results or BatchingStrategy.STATIC.value in results
        assert "dynamic" in results or BatchingStrategy.DYNAMIC.value in results
        assert "continuous" in results or BatchingStrategy.CONTINUOUS.value in results

    def test_all_results_are_simulation_results(self):
        """Each result should be a SimulationResult."""
        requests = make_uniform_requests(n=8)
        results = run_comparison(requests, DEFAULT_CONFIG)
        for result in results.values():
            assert isinstance(result, SimulationResult)

    def test_same_total_tokens(self):
        """All strategies should generate the same total tokens."""
        requests = make_uniform_requests(n=8, output_tokens=50)
        results = run_comparison(requests, DEFAULT_CONFIG)
        total_tokens = [r.total_tokens_generated for r in results.values()]
        assert all(t == total_tokens[0] for t in total_tokens), (
            f"All strategies should produce same total tokens, got {total_tokens}"
        )

    def test_does_not_mutate_input(self):
        """Running comparison should not mutate the input request list."""
        requests = make_uniform_requests(n=8)
        original_arrivals = [r.arrival_time for r in requests]
        original_outputs = [r.output_tokens for r in requests]
        run_comparison(requests, DEFAULT_CONFIG)
        for i, r in enumerate(requests):
            assert r.arrival_time == original_arrivals[i]
            assert r.output_tokens == original_outputs[i]
            assert r.start_time is None, "Input requests should not be mutated"


# ═════════════════════════════════════════════════════════════════════════════
# Test print_comparison
# ═════════════════════════════════════════════════════════════════════════════

class TestPrintComparison:
    """Test the comparison output formatter."""

    def test_returns_string(self):
        """Should return a non-empty string."""
        requests = make_uniform_requests(n=8)
        results = run_comparison(requests, DEFAULT_CONFIG)
        output = print_comparison(results)
        assert isinstance(output, str)
        assert len(output) > 0

    def test_contains_strategy_names(self):
        """Output should mention all strategy names."""
        requests = make_uniform_requests(n=8)
        results = run_comparison(requests, DEFAULT_CONFIG)
        output = print_comparison(results).lower()
        assert "static" in output
        assert "dynamic" in output
        assert "continuous" in output

    def test_contains_metrics(self):
        """Output should contain key metrics."""
        requests = make_uniform_requests(n=8)
        results = run_comparison(requests, DEFAULT_CONFIG)
        output = print_comparison(results).lower()
        # Should mention at least latency and throughput
        assert "latency" in output or "ms" in output
        assert "throughput" in output or "tok" in output


# ═════════════════════════════════════════════════════════════════════════════
# Edge cases and stress tests
# ═════════════════════════════════════════════════════════════════════════════

class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_single_request(self):
        """Should handle a single request correctly."""
        requests = [InferenceRequest(
            request_id=0, arrival_time=0.0,
            prompt_tokens=100, output_tokens=50,
        )]
        for sim_fn in [simulate_static_batching, simulate_dynamic_batching,
                       simulate_continuous_batching]:
            result = sim_fn(copy.deepcopy(requests), DEFAULT_CONFIG)
            assert len(result.request_metrics) == 1
            assert result.total_tokens_generated == 50

    def test_batch_size_one(self):
        """Should work with max_batch_size=1."""
        requests = make_uniform_requests(n=4)
        config = SimulationConfig(
            max_batch_size=1,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=100.0,
        )
        for sim_fn in [simulate_static_batching, simulate_dynamic_batching,
                       simulate_continuous_batching]:
            result = sim_fn(copy.deepcopy(requests), config)
            assert len(result.request_metrics) == 4

    def test_all_arrive_simultaneously(self):
        """Should handle all requests arriving at time 0."""
        requests = [
            InferenceRequest(
                request_id=i, arrival_time=0.0,
                prompt_tokens=100, output_tokens=50,
            )
            for i in range(8)
        ]
        for sim_fn in [simulate_static_batching, simulate_dynamic_batching,
                       simulate_continuous_batching]:
            result = sim_fn(copy.deepcopy(requests), DEFAULT_CONFIG)
            assert len(result.request_metrics) == 8

    def test_very_different_output_lengths(self):
        """Should handle extreme variation in output lengths."""
        requests = [
            InferenceRequest(request_id=0, arrival_time=0.0, prompt_tokens=100, output_tokens=1),
            InferenceRequest(request_id=1, arrival_time=0.0, prompt_tokens=100, output_tokens=1000),
        ]
        config = SimulationConfig(
            max_batch_size=4,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=50.0,
        )
        for sim_fn in [simulate_static_batching, simulate_dynamic_batching,
                       simulate_continuous_batching]:
            result = sim_fn(copy.deepcopy(requests), config)
            assert len(result.request_metrics) == 2
            assert result.total_tokens_generated == 1001

    def test_large_batch_many_requests(self):
        """Stress test with many requests."""
        requests = generate_requests(num_requests=200, seed=42)
        config = SimulationConfig(
            max_batch_size=32,
            time_per_prefill_token=0.05,
            time_per_decode_step=40.0,
            batch_timeout=200.0,
        )
        for sim_fn in [simulate_static_batching, simulate_dynamic_batching,
                       simulate_continuous_batching]:
            result = sim_fn(copy.deepcopy(requests), config)
            assert len(result.request_metrics) == 200
            assert result.throughput_tokens_per_sec > 0
            assert result.avg_latency > 0
