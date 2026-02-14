"""
KV-Cache Memory Calculator for LLM Inference

Implement functions to calculate KV-cache memory requirements for various LLM
configurations and determine maximum batch sizes on different GPU types.

This is the core calculation for LLM inference platform capacity planning.
Every team running models in production — at Anthropic, OpenAI, Baseten, Modal —
does this math to determine how many GPUs they need and what batch size they can
achieve.

Key formula:
    KV-cache per token = 2 × num_layers × num_kv_heads × head_dim × bytes_per_element

    Where:
    - 2: one for keys, one for values
    - num_layers: number of transformer layers
    - num_kv_heads: key-value attention heads (may differ from query heads with GQA)
    - head_dim: dimension per attention head (typically 128)
    - bytes_per_element: 2 for FP16/BF16, 1 for INT8/FP8

Cross-reference:
- Module 01.02 (Memory): PagedAttention applies OS paging to KV-cache management
- Module 05.01 (GPU Fundamentals): GPU memory capacity drives max batch size
- Design Exercise 07 (LLM Inference Platform): Uses these calculations for capacity planning
"""

from dataclasses import dataclass
from enum import Enum


class Precision(Enum):
    """Model weight and KV-cache precision formats."""
    FP32 = 4    # 4 bytes per element
    FP16 = 2    # 2 bytes per element
    BF16 = 2    # 2 bytes per element
    INT8 = 1    # 1 byte per element
    FP8 = 1     # 1 byte per element
    INT4 = 0.5  # 0.5 bytes per element (packed)


@dataclass
class ModelConfig:
    """Configuration for a transformer-based LLM.

    Attributes:
        name: Human-readable model name (e.g., "Llama-3.1-70B")
        num_params_billions: Total parameter count in billions
        num_layers: Number of transformer layers
        hidden_dim: Model hidden dimension (embedding size)
        num_attention_heads: Number of query attention heads
        num_kv_heads: Number of key-value heads (< num_attention_heads means GQA)
        head_dim: Dimension per attention head
        vocab_size: Size of the token vocabulary
        max_seq_len: Maximum supported sequence length
    """
    name: str
    num_params_billions: float
    num_layers: int
    hidden_dim: int
    num_attention_heads: int
    num_kv_heads: int
    head_dim: int
    vocab_size: int
    max_seq_len: int


@dataclass
class GPUConfig:
    """Configuration for a GPU type.

    Attributes:
        name: GPU model name (e.g., "H100-80GB")
        memory_gb: Total HBM memory in GB
        bandwidth_tb_s: Memory bandwidth in TB/s
        fp16_tflops: Peak FP16 TFLOPS
        cost_per_hour: Approximate cloud cost in $/hr
    """
    name: str
    memory_gb: float
    bandwidth_tb_s: float
    fp16_tflops: float
    cost_per_hour: float


# Pre-defined model configurations
LLAMA_8B = ModelConfig(
    name="Llama-3.1-8B",
    num_params_billions=8.0,
    num_layers=32,
    hidden_dim=4096,
    num_attention_heads=32,
    num_kv_heads=8,
    head_dim=128,
    vocab_size=128256,
    max_seq_len=131072,
)

LLAMA_70B = ModelConfig(
    name="Llama-3.1-70B",
    num_params_billions=70.0,
    num_layers=80,
    hidden_dim=8192,
    num_attention_heads=64,
    num_kv_heads=8,
    head_dim=128,
    vocab_size=128256,
    max_seq_len=131072,
)

LLAMA_405B = ModelConfig(
    name="Llama-3.1-405B",
    num_params_billions=405.0,
    num_layers=126,
    hidden_dim=16384,
    num_attention_heads=128,
    num_kv_heads=8,
    head_dim=128,
    vocab_size=128256,
    max_seq_len=131072,
)

# Pre-defined GPU configurations
A100_80GB = GPUConfig(
    name="A100-80GB",
    memory_gb=80.0,
    bandwidth_tb_s=2.0,
    fp16_tflops=312.0,
    cost_per_hour=2.50,
)

H100_80GB = GPUConfig(
    name="H100-80GB",
    memory_gb=80.0,
    bandwidth_tb_s=3.35,
    fp16_tflops=990.0,
    cost_per_hour=4.00,
)

H200_141GB = GPUConfig(
    name="H200-141GB",
    memory_gb=141.0,
    bandwidth_tb_s=4.8,
    fp16_tflops=990.0,
    cost_per_hour=5.00,
)


def kv_cache_per_token_bytes(
    model: ModelConfig,
    kv_precision: Precision = Precision.FP16,
) -> float:
    """Calculate the KV-cache memory required per token for a single request.

    This is the fundamental building block for all KV-cache calculations.
    Each token stores a key vector and value vector at every layer.

    Args:
        model: Model configuration
        kv_precision: Precision format for KV-cache storage

    Returns:
        Bytes of KV-cache memory per token (per request)

    HINT: Formula is 2 × num_layers × num_kv_heads × head_dim × bytes_per_element
    The factor of 2 accounts for storing both keys and values.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def kv_cache_per_request_bytes(
    model: ModelConfig,
    seq_len: int,
    kv_precision: Precision = Precision.FP16,
) -> float:
    """Calculate total KV-cache memory for a single request at a given sequence length.

    Args:
        model: Model configuration
        seq_len: Current sequence length (prompt + generated tokens so far)
        kv_precision: Precision format for KV-cache storage

    Returns:
        Total bytes of KV-cache memory for this request

    HINT: Multiply per-token KV-cache by the sequence length.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def model_weight_bytes(
    model: ModelConfig,
    weight_precision: Precision = Precision.FP16,
) -> float:
    """Calculate the memory required to store model weights.

    Args:
        model: Model configuration
        weight_precision: Precision format for weight storage

    Returns:
        Total bytes for model weights

    HINT: num_params (in billions) × 10^9 × bytes_per_element
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def max_batch_size_contiguous(
    model: ModelConfig,
    gpu: GPUConfig,
    num_gpus: int = 1,
    weight_precision: Precision = Precision.FP16,
    kv_precision: Precision = Precision.FP16,
    max_seq_len: int | None = None,
    overhead_gb: float = 2.0,
) -> int:
    """Calculate maximum batch size with CONTIGUOUS KV-cache pre-allocation.

    In contiguous allocation (pre-PagedAttention), each request pre-allocates
    KV-cache memory for the MAXIMUM sequence length, even if most requests
    use much less. This wastes memory through internal fragmentation.

    Args:
        model: Model configuration
        gpu: GPU configuration
        num_gpus: Number of GPUs (tensor parallelism splits weights)
        weight_precision: Precision for model weights
        kv_precision: Precision for KV-cache
        max_seq_len: Maximum sequence length to pre-allocate. If None, use model's max.
        overhead_gb: Reserved memory for framework overhead, activations, etc.

    Returns:
        Maximum number of concurrent requests (batch size)

    HINT:
    1. Calculate total GPU memory: gpu.memory_gb × num_gpus
    2. Subtract model weights (split across num_gpus, but total stays the same)
    3. Subtract overhead
    4. Remaining memory / KV-cache per request (at max_seq_len) = max batch
    5. Floor to integer, minimum 0
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def max_batch_size_paged(
    model: ModelConfig,
    gpu: GPUConfig,
    num_gpus: int = 1,
    weight_precision: Precision = Precision.FP16,
    kv_precision: Precision = Precision.FP16,
    avg_seq_len: int = 2048,
    overhead_gb: float = 2.0,
) -> int:
    """Calculate maximum batch size with PagedAttention (non-contiguous allocation).

    With PagedAttention, KV-cache is allocated in pages as needed.
    Each request only uses memory proportional to its ACTUAL sequence length,
    not the maximum possible length. This eliminates internal fragmentation.

    Args:
        model: Model configuration
        gpu: GPU configuration
        num_gpus: Number of GPUs (tensor parallelism)
        weight_precision: Precision for model weights
        kv_precision: Precision for KV-cache
        avg_seq_len: Average actual sequence length (not max)
        overhead_gb: Reserved memory for framework overhead

    Returns:
        Maximum number of concurrent requests (batch size)

    HINT:
    1. Same total memory and weight calculation as contiguous
    2. But KV-cache per request uses avg_seq_len instead of max_seq_len
    3. This is why PagedAttention dramatically increases effective batch size
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def memory_utilization_comparison(
    model: ModelConfig,
    gpu: GPUConfig,
    num_gpus: int = 1,
    weight_precision: Precision = Precision.FP16,
    kv_precision: Precision = Precision.FP16,
    avg_seq_len: int = 2048,
    max_seq_len: int | None = None,
    overhead_gb: float = 2.0,
) -> dict:
    """Compare memory utilization between contiguous and paged allocation.

    Returns a dictionary with:
    - contiguous_max_batch: max batch with contiguous pre-allocation
    - paged_max_batch: max batch with PagedAttention
    - improvement_factor: how many more requests paged supports
    - contiguous_wasted_pct: percentage of KV-cache memory wasted on average
      (memory pre-allocated for max_seq_len but only avg_seq_len used)

    Args:
        model: Model configuration
        gpu: GPU configuration
        num_gpus: Number of GPUs
        weight_precision: Weight precision
        kv_precision: KV-cache precision
        avg_seq_len: Average actual sequence length
        max_seq_len: Maximum pre-allocated sequence length. If None, use model's max.
        overhead_gb: Framework overhead

    Returns:
        Dict with comparison metrics

    HINT:
    1. Call max_batch_size_contiguous and max_batch_size_paged
    2. improvement_factor = paged_max_batch / contiguous_max_batch (handle div by zero)
    3. contiguous_wasted_pct = (max_seq_len - avg_seq_len) / max_seq_len × 100
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def decode_tokens_per_second(
    model: ModelConfig,
    gpu: GPUConfig,
    num_gpus: int = 1,
    weight_precision: Precision = Precision.FP16,
    batch_size: int = 1,
) -> float:
    """Estimate decode throughput in tokens per second.

    During decode, the bottleneck is reading model weights from HBM.
    Each decode step reads the model weights once and produces batch_size tokens.

    This is a simplified estimate: time_per_step ≈ weight_bytes / total_bandwidth

    Args:
        model: Model configuration
        gpu: GPU configuration
        num_gpus: Number of GPUs (bandwidth scales with num_gpus)
        weight_precision: Weight precision (determines bytes to read)
        batch_size: Number of concurrent requests

    Returns:
        Estimated tokens per second (total across the batch)

    HINT:
    1. Calculate weight_bytes = model weights in the given precision
    2. Total bandwidth = gpu.bandwidth_tb_s × num_gpus (in bytes/sec)
    3. time_per_step = weight_bytes / total_bandwidth (seconds)
    4. tokens_per_second = batch_size / time_per_step
    Note: This is a simplified model. Real throughput also depends on KV-cache
    reads, attention computation, and framework overhead.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def cost_per_million_tokens(
    model: ModelConfig,
    gpu: GPUConfig,
    num_gpus: int = 1,
    weight_precision: Precision = Precision.FP16,
    batch_size: int = 32,
) -> float:
    """Calculate the cost per million output tokens.

    This is the key metric for inference economics.

    Args:
        model: Model configuration
        gpu: GPU configuration
        num_gpus: Number of GPUs
        weight_precision: Weight precision
        batch_size: Operating batch size

    Returns:
        Cost in dollars per million output tokens

    HINT:
    1. Get tokens_per_second from decode_tokens_per_second
    2. tokens_per_hour = tokens_per_second × 3600
    3. total_cost_per_hour = gpu.cost_per_hour × num_gpus
    4. cost_per_million = total_cost_per_hour / tokens_per_hour × 1_000_000
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def num_gpus_required(
    model: ModelConfig,
    weight_precision: Precision = Precision.FP16,
    gpu: GPUConfig = H100_80GB,
    overhead_gb: float = 2.0,
) -> int:
    """Calculate minimum number of GPUs needed to load the model weights.

    The model weights must fit in GPU memory (across all GPUs with tensor parallelism).
    Each GPU also needs overhead for framework, activations, and some KV-cache.

    Args:
        model: Model configuration
        weight_precision: Precision for model weights
        gpu: GPU configuration
        overhead_gb: Per-GPU overhead in GB

    Returns:
        Minimum number of GPUs required

    HINT:
    1. Calculate total weight bytes
    2. Available memory per GPU = gpu.memory_gb - overhead_gb (in bytes)
    3. num_gpus = ceil(weight_bytes / available_per_gpu)
    4. Minimum of 1
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
