"""
Batching Strategy Simulator for LLM Inference

Simulate static, dynamic, and continuous batching strategies for serving LLM
inference requests. Compare latency distributions, throughput, and GPU utilization
across strategies.

This is why vLLM and TGI use continuous batching. The Anyscale benchmark showed
23x throughput improvement from continuous batching alone. Understanding *why*
requires simulating the interaction between variable-length requests and GPU
scheduling — exactly what this exercise does.

Key insight: During decode, each step reads the model weights from memory once
and produces one token per request in the batch. The time per step is dominated
by the weight read (bandwidth-bound), so processing batch=1 takes roughly the
same wall-clock time as batch=32. This means batching is "free" throughput —
you get N tokens per step for the cost of 1.

Cross-reference:
- Module 01.03 (Concurrency): Continuous batching is a producer-consumer
  scheduling problem with the GPU as consumer
- Module 05.03 (Inference Serving): Theory behind batching strategies
- Design Exercise 07 (LLM Inference Platform): Uses batching for throughput
"""

from dataclasses import dataclass, field
from enum import Enum
import math


class BatchingStrategy(Enum):
    """Available batching strategies."""
    STATIC = "static"
    DYNAMIC = "dynamic"
    CONTINUOUS = "continuous"


@dataclass
class InferenceRequest:
    """A single LLM inference request.

    Attributes:
        request_id: Unique identifier for this request
        arrival_time: When the request arrived (in simulation time units)
        prompt_tokens: Number of tokens in the input prompt
        output_tokens: Number of tokens to generate (known in advance for simulation)
        start_time: When the request started processing (set by simulator)
        end_time: When the request finished (set by simulator)
        tokens_generated: Number of tokens generated so far (set by simulator)
    """
    request_id: int
    arrival_time: float
    prompt_tokens: int
    output_tokens: int
    start_time: float | None = None
    end_time: float | None = None
    tokens_generated: int = 0


@dataclass
class SimulationConfig:
    """Configuration for the batching simulation.

    Attributes:
        max_batch_size: Maximum number of requests in a batch
        time_per_prefill_token: Time to process one prompt token during prefill (ms)
        time_per_decode_step: Time per decode step for the batch (ms).
            This is approximately constant regardless of batch size (bandwidth-bound).
        batch_timeout: For static/dynamic batching, max time to wait for batch to fill (ms)
    """
    max_batch_size: int = 32
    time_per_prefill_token: float = 0.05  # ms per prompt token
    time_per_decode_step: float = 40.0    # ms per decode step (bandwidth-bound)
    batch_timeout: float = 100.0          # ms to wait for batch to fill


@dataclass
class RequestMetrics:
    """Metrics for a single completed request.

    Attributes:
        request_id: Which request this is
        queue_time: Time spent waiting in queue (ms)
        prefill_time: Time spent in prefill phase (ms)
        decode_time: Time spent generating tokens (ms)
        total_latency: End-to-end time from arrival to completion (ms)
        time_to_first_token: Time from arrival to first generated token (ms)
    """
    request_id: int
    queue_time: float
    prefill_time: float
    decode_time: float
    total_latency: float
    time_to_first_token: float


@dataclass
class SimulationResult:
    """Aggregated results from a batching simulation.

    Attributes:
        strategy: Which batching strategy was used
        request_metrics: Per-request metrics
        total_tokens_generated: Total output tokens across all requests
        total_time: Total simulation wall-clock time (ms)
        avg_latency: Average end-to-end latency across all requests (ms)
        p50_latency: Median latency (ms)
        p99_latency: 99th percentile latency (ms)
        avg_ttft: Average time-to-first-token (ms)
        throughput_tokens_per_sec: Total output tokens / total time
        avg_batch_utilization: Average fraction of max_batch_size that was occupied
    """
    strategy: BatchingStrategy
    request_metrics: list[RequestMetrics]
    total_tokens_generated: int
    total_time: float
    avg_latency: float
    p50_latency: float
    p99_latency: float
    avg_ttft: float
    throughput_tokens_per_sec: float
    avg_batch_utilization: float


def generate_requests(
    num_requests: int,
    avg_arrival_interval: float = 50.0,
    avg_prompt_tokens: int = 500,
    avg_output_tokens: int = 200,
    prompt_std_dev: float = 200.0,
    output_std_dev: float = 100.0,
    seed: int = 42,
) -> list[InferenceRequest]:
    """Generate a stream of synthetic inference requests.

    Creates requests with realistic variation in arrival times, prompt lengths,
    and output lengths. Uses a seeded PRNG for reproducible experiments.

    Args:
        num_requests: Number of requests to generate
        avg_arrival_interval: Average time between request arrivals (ms)
        avg_prompt_tokens: Average prompt length in tokens
        avg_output_tokens: Average output length in tokens
        prompt_std_dev: Standard deviation of prompt length
        output_std_dev: Standard deviation of output length
        seed: Random seed for reproducibility

    Returns:
        List of InferenceRequest sorted by arrival_time

    HINT:
    1. Use a simple LCG (Linear Congruential Generator) or Python's random module
       seeded with the given seed for reproducibility
    2. Arrival times: cumulative sum of exponentially distributed intervals
       (Poisson arrival process). Use -avg_interval × ln(uniform(0,1)) for
       exponential distribution.
    3. Prompt tokens: normal distribution, clipped to [10, avg_prompt_tokens * 3]
    4. Output tokens: normal distribution, clipped to [1, avg_output_tokens * 5]
    5. All token counts should be integers >= 1
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def percentile(values: list[float], p: float) -> float:
    """Calculate the p-th percentile of a list of values.

    Args:
        values: List of numeric values
        p: Percentile to calculate (0-100)

    Returns:
        The p-th percentile value

    HINT:
    1. Sort the values
    2. Calculate the index: (p / 100) × (len - 1)
    3. Interpolate between the two surrounding values if the index is not integer
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def simulate_static_batching(
    requests: list[InferenceRequest],
    config: SimulationConfig,
) -> SimulationResult:
    """Simulate static batching strategy.

    Static batching collects requests into fixed-size batches. All requests in a
    batch are processed together and the entire batch runs for the number of decode
    steps equal to the LONGEST request's output. Shorter requests are padded.

    Algorithm:
    1. Wait until batch is full (max_batch_size requests) OR timeout expires
    2. Prefill all requests in the batch (each request's prefill time is proportional
       to its prompt length, but they run sequentially within a batch since the
       GPU processes one prefill at a time for simplicity)
    3. Decode for max(output_tokens) steps across the batch
       - Each step takes config.time_per_decode_step regardless of batch size
       - Shorter requests "complete" but must wait for the longest
    4. Return results for all requests in the batch
    5. Repeat for next batch

    Args:
        requests: List of inference requests sorted by arrival_time
        config: Simulation configuration

    Returns:
        SimulationResult with metrics for all completed requests

    HINT:
    1. Process requests in order of arrival
    2. For each batch: collect up to max_batch_size requests (or until timeout
       after first request in the batch arrived)
    3. Batch start time = max(last request arrival time, previous batch end time)
    4. Prefill time for batch = sum of each request's prompt_tokens × time_per_prefill_token
    5. Decode time = max(output_tokens in batch) × time_per_decode_step
    6. All requests in the batch share the same end_time = batch_start + prefill + decode
    7. Track batch utilization = actual_batch_size / max_batch_size per batch
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def simulate_dynamic_batching(
    requests: list[InferenceRequest],
    config: SimulationConfig,
) -> SimulationResult:
    """Simulate dynamic batching strategy.

    Dynamic batching is like static batching but with two improvements:
    1. Requests are grouped by similar output length (reduces padding waste)
    2. Completed requests are removed from the batch (no padding after completion)

    However, the batch still runs as a unit — new requests cannot join mid-batch.

    Algorithm:
    1. Wait until batch is full OR timeout expires (same as static)
    2. Prefill all requests in the batch
    3. Decode step by step:
       - Each step processes all remaining active requests
       - Remove requests that have generated all their output tokens
       - Continue until all requests in the batch are done
    4. New requests CANNOT enter until the current batch is fully complete
    5. Repeat for next batch

    Args:
        requests: List of inference requests sorted by arrival_time
        config: Simulation configuration

    Returns:
        SimulationResult with metrics

    HINT:
    1. Similar to static, but track per-request completion within the batch
    2. Each request completes after its own output_tokens decode steps
    3. Time for decode = sum over steps of time_per_decode_step, but track
       when each request finishes for accurate per-request latency
    4. Batch utilization decreases as requests complete within the batch
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def simulate_continuous_batching(
    requests: list[InferenceRequest],
    config: SimulationConfig,
) -> SimulationResult:
    """Simulate continuous batching (iteration-level scheduling).

    Continuous batching makes scheduling decisions at EVERY decode step:
    - New requests can enter the batch at any step (if there's room)
    - Completed requests leave immediately (freeing their slot)
    - The batch composition changes every iteration

    This is the strategy used by vLLM, TGI, and TensorRT-LLM.

    Algorithm:
    1. Maintain an "active batch" (requests currently being decoded)
    2. Maintain a "waiting queue" (requests that have arrived but not yet started)
    3. At each decode step:
       a. Remove any request that has generated all its output tokens
       b. From the waiting queue, add new requests to fill empty slots
          (up to max_batch_size)
       c. For newly added requests: run their prefill first
          (prefill time = prompt_tokens × time_per_prefill_token)
       d. Run one decode step for all active requests
       e. Advance simulation time by time_per_decode_step
    4. Continue until all requests are completed

    Args:
        requests: List of inference requests sorted by arrival_time
        config: Simulation configuration

    Returns:
        SimulationResult with metrics

    HINT:
    1. Use a priority queue or sorted list for the waiting queue
    2. At each step, check which waiting requests have arrived (arrival_time <= current_time)
    3. Add as many arrived requests as slots allow
    4. For each newly added request, account for prefill time before it starts decoding
    5. Track batch utilization at each step: active_requests / max_batch_size
    6. Requests that complete mid-batch free their slot for the NEXT step
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def run_comparison(
    requests: list[InferenceRequest],
    config: SimulationConfig,
) -> dict[str, SimulationResult]:
    """Run all three batching strategies on the same request stream and compare.

    Args:
        requests: List of inference requests (will be deep-copied for each strategy)
        config: Simulation configuration

    Returns:
        Dictionary mapping strategy name to SimulationResult

    HINT:
    1. Deep-copy the requests for each strategy (since simulation mutates them)
    2. Run simulate_static_batching, simulate_dynamic_batching, simulate_continuous_batching
    3. Return results keyed by strategy name
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def print_comparison(results: dict[str, SimulationResult]) -> str:
    """Format comparison results as a human-readable table.

    Args:
        results: Dictionary from run_comparison

    Returns:
        Formatted string with comparison table

    HINT:
    Include: strategy name, avg latency, p50 latency, p99 latency, avg TTFT,
    throughput (tok/s), and avg batch utilization percentage.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
