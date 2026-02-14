"""
Tests for KV-Cache Memory Calculator.

These tests define the specification that the learner's implementation must pass.
They verify KV-cache calculations, batch size estimates, memory utilization
comparisons, throughput estimates, and cost modeling.

Run with: pytest test_kv_cache_calculator.py -v
"""

import math
import pytest

from kv_cache_calculator import (
    Precision,
    ModelConfig,
    GPUConfig,
    LLAMA_8B,
    LLAMA_70B,
    LLAMA_405B,
    A100_80GB,
    H100_80GB,
    H200_141GB,
    kv_cache_per_token_bytes,
    kv_cache_per_request_bytes,
    model_weight_bytes,
    max_batch_size_contiguous,
    max_batch_size_paged,
    memory_utilization_comparison,
    decode_tokens_per_second,
    cost_per_million_tokens,
    num_gpus_required,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helper: small model for easier-to-verify calculations
# ─────────────────────────────────────────────────────────────────────────────

TINY_MODEL = ModelConfig(
    name="Tiny-Test",
    num_params_billions=1.0,
    num_layers=10,
    hidden_dim=1024,
    num_attention_heads=16,
    num_kv_heads=16,
    head_dim=64,
    vocab_size=32000,
    max_seq_len=4096,
)

TINY_GQA_MODEL = ModelConfig(
    name="Tiny-GQA-Test",
    num_params_billions=1.0,
    num_layers=10,
    hidden_dim=1024,
    num_attention_heads=16,
    num_kv_heads=4,  # GQA: 4 KV heads for 16 query heads
    head_dim=64,
    vocab_size=32000,
    max_seq_len=4096,
)

SMALL_GPU = GPUConfig(
    name="Small-Test-GPU",
    memory_gb=16.0,
    bandwidth_tb_s=1.0,
    fp16_tflops=100.0,
    cost_per_hour=1.0,
)


# ═════════════════════════════════════════════════════════════════════════════
# Test kv_cache_per_token_bytes
# ═════════════════════════════════════════════════════════════════════════════

class TestKVCachePerToken:
    """Test the fundamental per-token KV-cache calculation."""

    def test_tiny_model_fp16(self):
        """Tiny model: 2 × 10 layers × 16 heads × 64 dim × 2 bytes = 40,960 bytes."""
        result = kv_cache_per_token_bytes(TINY_MODEL, Precision.FP16)
        expected = 2 * 10 * 16 * 64 * 2  # 40960
        assert result == pytest.approx(expected), (
            f"Expected {expected} bytes per token, got {result}"
        )

    def test_tiny_model_int8(self):
        """INT8 should be exactly half of FP16."""
        fp16 = kv_cache_per_token_bytes(TINY_MODEL, Precision.FP16)
        int8 = kv_cache_per_token_bytes(TINY_MODEL, Precision.INT8)
        assert int8 == pytest.approx(fp16 / 2), (
            "INT8 KV-cache should be half of FP16"
        )

    def test_gqa_reduces_kv_cache(self):
        """GQA (4 KV heads vs 16) should reduce KV-cache by 4×."""
        no_gqa = kv_cache_per_token_bytes(TINY_MODEL, Precision.FP16)
        with_gqa = kv_cache_per_token_bytes(TINY_GQA_MODEL, Precision.FP16)
        assert with_gqa == pytest.approx(no_gqa / 4), (
            "GQA with 4 KV heads (vs 16) should reduce KV-cache by 4×"
        )

    def test_llama_8b_fp16(self):
        """Llama 8B: 2 × 32 × 8 × 128 × 2 = 131,072 bytes per token."""
        result = kv_cache_per_token_bytes(LLAMA_8B, Precision.FP16)
        expected = 2 * 32 * 8 * 128 * 2  # 131072
        assert result == pytest.approx(expected)

    def test_llama_70b_fp16(self):
        """Llama 70B: 2 × 80 × 8 × 128 × 2 = 327,680 bytes per token."""
        result = kv_cache_per_token_bytes(LLAMA_70B, Precision.FP16)
        expected = 2 * 80 * 8 * 128 * 2  # 327680
        assert result == pytest.approx(expected)

    def test_llama_405b_fp16(self):
        """Llama 405B: 2 × 126 × 8 × 128 × 2 = 516,096 bytes per token."""
        result = kv_cache_per_token_bytes(LLAMA_405B, Precision.FP16)
        expected = 2 * 126 * 8 * 128 * 2  # 516096
        assert result == pytest.approx(expected)

    def test_fp32_double_fp16(self):
        """FP32 should give 2× the bytes of FP16."""
        fp16 = kv_cache_per_token_bytes(TINY_MODEL, Precision.FP16)
        fp32 = kv_cache_per_token_bytes(TINY_MODEL, Precision.FP32)
        assert fp32 == pytest.approx(fp16 * 2)

    def test_int4_half_of_int8(self):
        """INT4 should be half the bytes of INT8."""
        int8 = kv_cache_per_token_bytes(TINY_MODEL, Precision.INT8)
        int4 = kv_cache_per_token_bytes(TINY_MODEL, Precision.INT4)
        assert int4 == pytest.approx(int8 / 2)


# ═════════════════════════════════════════════════════════════════════════════
# Test kv_cache_per_request_bytes
# ═════════════════════════════════════════════════════════════════════════════

class TestKVCachePerRequest:
    """Test total KV-cache per request at various sequence lengths."""

    def test_single_token(self):
        """Request with 1 token should equal per-token bytes."""
        per_token = kv_cache_per_token_bytes(TINY_MODEL, Precision.FP16)
        per_request = kv_cache_per_request_bytes(TINY_MODEL, 1, Precision.FP16)
        assert per_request == pytest.approx(per_token)

    def test_scales_with_seq_len(self):
        """KV-cache should scale linearly with sequence length."""
        at_100 = kv_cache_per_request_bytes(TINY_MODEL, 100, Precision.FP16)
        at_1000 = kv_cache_per_request_bytes(TINY_MODEL, 1000, Precision.FP16)
        assert at_1000 == pytest.approx(at_100 * 10)

    def test_llama_70b_4k_context(self):
        """Llama 70B at 4096 tokens: 327,680 × 4096 ≈ 1.28 GB."""
        result = kv_cache_per_request_bytes(LLAMA_70B, 4096, Precision.FP16)
        expected = 2 * 80 * 8 * 128 * 4096 * 2
        assert result == pytest.approx(expected)
        # Verify it's approximately 1.28 GB
        result_gb = result / (1024 ** 3)
        assert 1.2 < result_gb < 1.4, f"Expected ~1.28 GB, got {result_gb:.2f} GB"

    def test_zero_seq_len(self):
        """Zero sequence length should give 0 bytes."""
        result = kv_cache_per_request_bytes(TINY_MODEL, 0, Precision.FP16)
        assert result == pytest.approx(0.0)


# ═════════════════════════════════════════════════════════════════════════════
# Test model_weight_bytes
# ═════════════════════════════════════════════════════════════════════════════

class TestModelWeightBytes:
    """Test model weight memory calculations."""

    def test_tiny_model_fp16(self):
        """1B params × 2 bytes = 2 GB."""
        result = model_weight_bytes(TINY_MODEL, Precision.FP16)
        expected = 1.0e9 * 2  # 2 GB in bytes
        assert result == pytest.approx(expected)

    def test_llama_70b_fp16(self):
        """70B params × 2 bytes = 140 GB."""
        result = model_weight_bytes(LLAMA_70B, Precision.FP16)
        expected = 70.0e9 * 2
        assert result == pytest.approx(expected)
        result_gb = result / (1024 ** 3)
        assert 129 < result_gb < 132, f"Expected ~130 GB, got {result_gb:.2f} GB"

    def test_int8_half_of_fp16(self):
        """INT8 weights should be half the size of FP16."""
        fp16 = model_weight_bytes(LLAMA_70B, Precision.FP16)
        int8 = model_weight_bytes(LLAMA_70B, Precision.INT8)
        assert int8 == pytest.approx(fp16 / 2)

    def test_int4_quarter_of_fp16(self):
        """INT4 weights should be a quarter of FP16."""
        fp16 = model_weight_bytes(LLAMA_70B, Precision.FP16)
        int4 = model_weight_bytes(LLAMA_70B, Precision.INT4)
        assert int4 == pytest.approx(fp16 / 4)

    def test_llama_405b_fp16(self):
        """405B params × 2 bytes = 810 GB."""
        result = model_weight_bytes(LLAMA_405B, Precision.FP16)
        expected = 405.0e9 * 2
        assert result == pytest.approx(expected)


# ═════════════════════════════════════════════════════════════════════════════
# Test max_batch_size_contiguous
# ═════════════════════════════════════════════════════════════════════════════

class TestMaxBatchSizeContiguous:
    """Test contiguous (pre-PagedAttention) batch size calculation."""

    def test_tiny_model_small_gpu(self):
        """Tiny model on small GPU: should fit some requests."""
        batch = max_batch_size_contiguous(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            max_seq_len=4096,
            overhead_gb=2.0,
        )
        # GPU: 16 GB, weights: 2 GB, overhead: 2 GB, remaining: 12 GB
        # KV per request at 4096: 40960 * 4096 = ~160 MB
        # 12 GB / 160 MB ≈ 75
        assert isinstance(batch, int)
        assert batch > 0
        assert batch < 200  # Sanity upper bound

    def test_model_too_large_for_gpu(self):
        """If model weights + overhead exceed GPU memory, batch = 0."""
        # 70B FP16 = 140 GB, single GPU 80 GB → won't fit
        batch = max_batch_size_contiguous(
            LLAMA_70B, H100_80GB, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            overhead_gb=2.0,
        )
        assert batch == 0

    def test_tensor_parallel_enables_serving(self):
        """70B FP16 on 2× H100 should fit with room for KV-cache."""
        batch = max_batch_size_contiguous(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            max_seq_len=4096,
            overhead_gb=2.0,
        )
        # 2 × 80 GB = 160 GB total
        # Weights: 140 GB, overhead: 2 GB, remaining: 18 GB
        # KV per request at 4096 (FP16): ~1.28 GB
        # 18 / 1.28 ≈ 14
        assert batch > 0
        assert batch < 50

    def test_quantization_increases_batch(self):
        """INT8 weights should allow larger batch than FP16."""
        fp16_batch = max_batch_size_contiguous(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            max_seq_len=4096,
            overhead_gb=2.0,
        )
        int8_batch = max_batch_size_contiguous(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8,
            kv_precision=Precision.FP16,
            max_seq_len=4096,
            overhead_gb=2.0,
        )
        assert int8_batch > fp16_batch, (
            "INT8 weights free memory, allowing larger batch"
        )

    def test_returns_integer(self):
        """Batch size must be an integer (you can't serve half a request)."""
        batch = max_batch_size_contiguous(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            max_seq_len=4096,
        )
        assert isinstance(batch, int)

    def test_never_negative(self):
        """Batch size should never be negative, even if memory is insufficient."""
        huge_model = ModelConfig(
            name="Huge",
            num_params_billions=1000.0,
            num_layers=200,
            hidden_dim=16384,
            num_attention_heads=128,
            num_kv_heads=128,
            head_dim=128,
            vocab_size=128000,
            max_seq_len=4096,
        )
        batch = max_batch_size_contiguous(
            huge_model, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
        )
        assert batch >= 0


# ═════════════════════════════════════════════════════════════════════════════
# Test max_batch_size_paged
# ═════════════════════════════════════════════════════════════════════════════

class TestMaxBatchSizePaged:
    """Test PagedAttention (non-contiguous) batch size calculation."""

    def test_paged_greater_than_contiguous(self):
        """PagedAttention should always allow at least as many requests
        as contiguous allocation when avg_seq_len < max_seq_len."""
        contiguous = max_batch_size_contiguous(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            max_seq_len=4096,
            overhead_gb=2.0,
        )
        paged = max_batch_size_paged(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            avg_seq_len=1024,  # 25% of max
            overhead_gb=2.0,
        )
        assert paged >= contiguous, (
            "PagedAttention with avg_seq_len < max_seq_len should fit more requests"
        )

    def test_paged_with_avg_equals_max(self):
        """When avg_seq_len == max_seq_len, paged should match contiguous."""
        contiguous = max_batch_size_contiguous(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            max_seq_len=4096,
            overhead_gb=2.0,
        )
        paged = max_batch_size_paged(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            avg_seq_len=4096,
            overhead_gb=2.0,
        )
        assert paged == contiguous

    def test_lower_avg_seq_len_higher_batch(self):
        """Lower average sequence length should allow more concurrent requests."""
        batch_short = max_batch_size_paged(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8,
            kv_precision=Precision.FP16,
            avg_seq_len=512,
            overhead_gb=2.0,
        )
        batch_long = max_batch_size_paged(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8,
            kv_precision=Precision.FP16,
            avg_seq_len=4096,
            overhead_gb=2.0,
        )
        assert batch_short > batch_long


# ═════════════════════════════════════════════════════════════════════════════
# Test memory_utilization_comparison
# ═════════════════════════════════════════════════════════════════════════════

class TestMemoryUtilizationComparison:
    """Test the PagedAttention vs contiguous comparison report."""

    def test_returns_all_keys(self):
        """Result should contain all expected keys."""
        result = memory_utilization_comparison(
            TINY_MODEL, SMALL_GPU,
            avg_seq_len=1024,
            max_seq_len=4096,
        )
        assert "contiguous_max_batch" in result
        assert "paged_max_batch" in result
        assert "improvement_factor" in result
        assert "contiguous_wasted_pct" in result

    def test_improvement_factor_correct(self):
        """Improvement factor should be paged / contiguous."""
        result = memory_utilization_comparison(
            TINY_MODEL, SMALL_GPU,
            avg_seq_len=1024,
            max_seq_len=4096,
        )
        if result["contiguous_max_batch"] > 0:
            expected_factor = result["paged_max_batch"] / result["contiguous_max_batch"]
            assert result["improvement_factor"] == pytest.approx(expected_factor, rel=0.01)

    def test_wasted_percentage(self):
        """Wasted percentage should be (max - avg) / max × 100."""
        result = memory_utilization_comparison(
            TINY_MODEL, SMALL_GPU,
            avg_seq_len=1024,
            max_seq_len=4096,
        )
        expected_waste = (4096 - 1024) / 4096 * 100  # 75%
        assert result["contiguous_wasted_pct"] == pytest.approx(expected_waste, rel=0.01)

    def test_no_waste_when_avg_equals_max(self):
        """No waste when average equals max sequence length."""
        result = memory_utilization_comparison(
            TINY_MODEL, SMALL_GPU,
            avg_seq_len=4096,
            max_seq_len=4096,
        )
        assert result["contiguous_wasted_pct"] == pytest.approx(0.0)
        assert result["improvement_factor"] == pytest.approx(1.0)

    def test_realistic_llama_70b(self):
        """Llama 70B on 2× H100: PagedAttention should give significant improvement."""
        result = memory_utilization_comparison(
            LLAMA_70B, H100_80GB,
            num_gpus=2,
            weight_precision=Precision.INT8,
            kv_precision=Precision.FP16,
            avg_seq_len=2048,
            max_seq_len=8192,
            overhead_gb=2.0,
        )
        assert result["improvement_factor"] >= 2.0, (
            "PagedAttention should give at least 2× improvement for avg_seq=2048 vs max=8192"
        )


# ═════════════════════════════════════════════════════════════════════════════
# Test decode_tokens_per_second
# ═════════════════════════════════════════════════════════════════════════════

class TestDecodeTokensPerSecond:
    """Test decode throughput estimation."""

    def test_batch_1_basic(self):
        """Basic throughput: tokens/s = bandwidth / weight_bytes for batch=1."""
        tps = decode_tokens_per_second(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16, batch_size=1,
        )
        # Weight bytes: 1B × 2 = 2 GB = 2e9 bytes
        # Bandwidth: 1 TB/s = 1e12 bytes/s
        # Time per step: 2e9 / 1e12 = 0.002 s
        # Tokens/s = 1 / 0.002 = 500
        assert tps == pytest.approx(500.0, rel=0.01)

    def test_batch_scales_linearly(self):
        """Throughput should scale linearly with batch size."""
        tps_1 = decode_tokens_per_second(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16, batch_size=1,
        )
        tps_8 = decode_tokens_per_second(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16, batch_size=8,
        )
        assert tps_8 == pytest.approx(tps_1 * 8, rel=0.01)

    def test_quantization_doubles_throughput(self):
        """INT8 should roughly double throughput vs FP16 (half the bytes)."""
        fp16_tps = decode_tokens_per_second(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.FP16, batch_size=1,
        )
        int8_tps = decode_tokens_per_second(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8, batch_size=1,
        )
        assert int8_tps == pytest.approx(fp16_tps * 2, rel=0.01)

    def test_multi_gpu_scales_bandwidth(self):
        """More GPUs should proportionally increase bandwidth and throughput."""
        tps_1 = decode_tokens_per_second(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16, batch_size=1,
        )
        tps_2 = decode_tokens_per_second(
            TINY_MODEL, SMALL_GPU, num_gpus=2,
            weight_precision=Precision.FP16, batch_size=1,
        )
        assert tps_2 == pytest.approx(tps_1 * 2, rel=0.01)

    def test_llama_70b_fp16_h100(self):
        """Llama 70B FP16 on 2× H100 should give ~24 tok/s at batch=1."""
        tps = decode_tokens_per_second(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.FP16, batch_size=1,
        )
        # Weight: 140 GB = 140e9 bytes
        # Bandwidth: 2 × 3.35 TB/s = 6.7e12 bytes/s
        # Time: 140e9 / 6.7e12 ≈ 0.0209 s
        # TPS ≈ 47.9
        assert 40 < tps < 60, f"Expected ~48 tok/s, got {tps:.1f}"

    def test_positive_throughput(self):
        """Throughput should always be positive."""
        tps = decode_tokens_per_second(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.FP16, batch_size=1,
        )
        assert tps > 0


# ═════════════════════════════════════════════════════════════════════════════
# Test cost_per_million_tokens
# ═════════════════════════════════════════════════════════════════════════════

class TestCostPerMillionTokens:
    """Test inference cost calculations."""

    def test_basic_cost(self):
        """Verify basic cost calculation."""
        cost = cost_per_million_tokens(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16, batch_size=1,
        )
        # TPS = 500 (from earlier test), cost = $1/hr
        # Tokens/hr = 500 × 3600 = 1,800,000
        # Cost/M tokens = $1 / 1.8M × 1M ≈ $0.556
        assert cost == pytest.approx(0.556, rel=0.05)

    def test_higher_batch_lower_cost(self):
        """Higher batch size should reduce cost per token."""
        cost_1 = cost_per_million_tokens(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8, batch_size=1,
        )
        cost_32 = cost_per_million_tokens(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8, batch_size=32,
        )
        assert cost_32 < cost_1, "Higher batch should give lower cost per token"
        assert cost_32 == pytest.approx(cost_1 / 32, rel=0.01)

    def test_quantization_reduces_cost(self):
        """INT8 should roughly halve the cost vs FP16 (2× throughput, same GPU cost)."""
        cost_fp16 = cost_per_million_tokens(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.FP16, batch_size=32,
        )
        cost_int8 = cost_per_million_tokens(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8, batch_size=32,
        )
        assert cost_int8 == pytest.approx(cost_fp16 / 2, rel=0.05)

    def test_cost_always_positive(self):
        """Cost should always be positive."""
        cost = cost_per_million_tokens(
            TINY_MODEL, SMALL_GPU, num_gpus=1,
            weight_precision=Precision.FP16, batch_size=1,
        )
        assert cost > 0


# ═════════════════════════════════════════════════════════════════════════════
# Test num_gpus_required
# ═════════════════════════════════════════════════════════════════════════════

class TestNumGPUsRequired:
    """Test minimum GPU count calculations."""

    def test_tiny_model_fits_on_one(self):
        """1B FP16 = 2 GB. Easily fits on any GPU."""
        gpus = num_gpus_required(TINY_MODEL, Precision.FP16, H100_80GB)
        assert gpus == 1

    def test_llama_70b_fp16_needs_two_h100(self):
        """70B FP16 = 140 GB. Doesn't fit on 1× H100 (80 GB)."""
        gpus = num_gpus_required(LLAMA_70B, Precision.FP16, H100_80GB)
        assert gpus == 2

    def test_llama_70b_int8_fits_on_one(self):
        """70B INT8 = 70 GB. Fits on 1× H100 (80 GB) with overhead."""
        gpus = num_gpus_required(LLAMA_70B, Precision.INT8, H100_80GB)
        assert gpus == 1

    def test_llama_405b_fp16(self):
        """405B FP16 = 810 GB. Needs many GPUs."""
        gpus = num_gpus_required(LLAMA_405B, Precision.FP16, H100_80GB)
        # 810 GB / (80 - 2) = 810 / 78 ≈ 10.4 → 11 GPUs
        assert gpus >= 10
        assert gpus <= 12

    def test_llama_405b_int4(self):
        """405B INT4 = ~202.5 GB. Needs fewer GPUs."""
        gpus = num_gpus_required(LLAMA_405B, Precision.INT4, H100_80GB)
        # 202.5 GB / (80 - 2) = 202.5 / 78 ≈ 2.6 → 3 GPUs
        assert gpus >= 2
        assert gpus <= 4

    def test_always_at_least_one(self):
        """Should always return at least 1 GPU."""
        gpus = num_gpus_required(TINY_MODEL, Precision.INT4, H200_141GB)
        assert gpus >= 1

    def test_returns_integer(self):
        """GPU count must be an integer."""
        gpus = num_gpus_required(LLAMA_70B, Precision.FP16, H100_80GB)
        assert isinstance(gpus, int)

    def test_h200_fits_more(self):
        """H200 (141 GB) should need fewer GPUs than H100 (80 GB)."""
        gpus_h100 = num_gpus_required(LLAMA_70B, Precision.FP16, H100_80GB)
        gpus_h200 = num_gpus_required(LLAMA_70B, Precision.FP16, H200_141GB)
        assert gpus_h200 <= gpus_h100


# ═════════════════════════════════════════════════════════════════════════════
# Integration tests: realistic scenarios
# ═════════════════════════════════════════════════════════════════════════════

class TestRealisticScenarios:
    """End-to-end tests for realistic serving scenarios."""

    def test_llama_70b_int8_2xh100_capacity(self):
        """Full capacity planning for Llama 70B INT8 on 2× H100."""
        # How many GPUs do we need?
        gpus = num_gpus_required(LLAMA_70B, Precision.INT8, H100_80GB)
        assert gpus <= 2, "70B INT8 = 70 GB, should fit on 1-2 H100s"

        # What batch size can we achieve with PagedAttention?
        batch = max_batch_size_paged(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8,
            kv_precision=Precision.FP16,
            avg_seq_len=2048,
            overhead_gb=2.0,
        )
        assert batch >= 30, f"Expected batch >= 30, got {batch}"

        # What throughput?
        tps = decode_tokens_per_second(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8,
            batch_size=min(batch, 32),
        )
        assert tps > 1000, f"Expected >1000 tok/s at batch=32, got {tps:.0f}"

        # What cost?
        cost = cost_per_million_tokens(
            LLAMA_70B, H100_80GB, num_gpus=2,
            weight_precision=Precision.INT8,
            batch_size=min(batch, 32),
        )
        assert cost < 5.0, f"Expected <$5/M tokens, got ${cost:.2f}"

    def test_llama_8b_single_a100(self):
        """Llama 8B should be very cheap to serve on a single A100."""
        gpus = num_gpus_required(LLAMA_8B, Precision.FP16, A100_80GB)
        assert gpus == 1

        batch = max_batch_size_paged(
            LLAMA_8B, A100_80GB, num_gpus=1,
            weight_precision=Precision.FP16,
            kv_precision=Precision.FP16,
            avg_seq_len=2048,
            overhead_gb=2.0,
        )
        assert batch >= 50, f"8B model should support large batches, got {batch}"

        cost = cost_per_million_tokens(
            LLAMA_8B, A100_80GB, num_gpus=1,
            weight_precision=Precision.FP16,
            batch_size=64,
        )
        assert cost < 1.0, f"8B model should be very cheap, got ${cost:.2f}/M tokens"
