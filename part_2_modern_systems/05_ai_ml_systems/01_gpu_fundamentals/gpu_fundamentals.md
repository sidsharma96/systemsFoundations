# GPU Fundamentals

## What Is It?

A GPU (Graphics Processing Unit) is a massively parallel processor designed around a simple insight: thousands of simple cores executing the same operation on different data elements is vastly more efficient than a few complex cores executing arbitrary instructions. This architecture — originally built for rendering millions of pixels simultaneously — turns out to be the perfect match for machine learning workloads, where the dominant operations (matrix multiplications, element-wise functions) are embarrassingly parallel with regular, predictable memory access patterns.

You do not need to write CUDA kernels to be an effective ML systems engineer. What you need is a mental model of GPU architecture that lets you answer questions like: *Why is LLM inference memory-bandwidth-bound?* *Why does quantizing from FP16 to INT8 nearly double inference throughput?* *How do you estimate whether a model fits on a single GPU or needs tensor parallelism?* *Why does batch size affect GPU utilization so dramatically?* This subtopic gives you that mental model.

The key insight: modern GPU workloads — especially LLM inference — are increasingly limited not by compute (how fast the cores can multiply) but by **memory bandwidth** (how fast data can be moved from memory to the cores). An H100 can perform 990 trillion floating-point operations per second, but its memory can only deliver 3.35 trillion bytes per second. When every operation requires reading data from memory first, bandwidth becomes the bottleneck. Understanding this distinction is the single most important concept for reasoning about ML infrastructure performance.

## How It Works

### GPU Architecture Overview

You don't need to memorize every component — focus on the hierarchy (GPU → SMs → warps → threads) and the memory hierarchy (registers → shared memory → L2 → HBM). These two hierarchies explain nearly every performance characteristic you'll encounter.

A GPU is organized as a hierarchy of processing units:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "GPU (e.g., H100)"
        subgraph "GPC 1 (Graphics Processing Cluster)"
            subgraph "SM 1 (Streaming Multiprocessor)"
                W1[Warp 0<br/>32 threads]
                W2[Warp 1<br/>32 threads]
                W3[Warp 2<br/>32 threads]
                W4["... Warp N"]
                RF1[Register File<br/>256 KB]
                SMEM1[Shared Memory<br/>up to 228 KB]
                L1_1[L1 Cache<br/>combined with shared mem]
                TC1[Tensor Cores<br/>4th gen]
            end
            subgraph "SM 2"
                W5["Warps..."]
                RF2[Register File]
                SMEM2[Shared Memory]
            end
        end
        subgraph "GPC 2-8"
            SM_N["SMs 3-132..."]
        end
        L2[L2 Cache<br/>50 MB]
        MC[Memory Controllers]
    end
    HBM[HBM3 Memory<br/>80 GB @ 3.35 TB/s]

    SM_N --> L2
    L1_1 --> L2
    L2 --> MC
    MC --> HBM
```

**Key components:**

- **Streaming Multiprocessors (SMs)**: The fundamental processing unit. An H100 has 132 SMs. Each SM can execute multiple warps concurrently, has its own register file, shared memory, and L1 cache.

- **Warps (32 threads)**: The actual unit of execution. A warp is a group of 32 threads that execute the *same instruction* at the *same time* on *different data*. This is SIMT (Single Instruction, Multiple Threads) — the GPU version of SIMD. If threads in a warp need to take different code paths (branch divergence), the warp executes both paths serially, masking threads that shouldn't execute each path.

- **Tensor Cores**: Specialized hardware units for matrix multiply-accumulate operations. A single Tensor Core instruction computes a small matrix multiply (e.g., 4x4 FP16 matrix multiply + FP32 accumulate) in one cycle. This is what gives GPUs their enormous TFLOPS numbers for ML workloads.

- **Memory Controllers + HBM**: The interface to the GPU's main memory (High Bandwidth Memory). HBM stacks DRAM dies vertically on the GPU package, connected via silicon interposers, achieving bandwidth far beyond what traditional GDDR memory provides.

### Warp Execution: The SIMT Model

```
Warp Execution (32 threads, same instruction):

  Instruction: multiply(A[i], B[i])

  Thread 0:  A[0] * B[0]  → C[0]     ┐
  Thread 1:  A[1] * B[1]  → C[1]     │
  Thread 2:  A[2] * B[2]  → C[2]     │
  Thread 3:  A[3] * B[3]  → C[3]     │
  ...                                  ├── All 32 execute SIMULTANEOUSLY
  Thread 30: A[30] * B[30] → C[30]   │
  Thread 31: A[31] * B[31] → C[31]   ┘

  ONE instruction fetch, ONE decode, 32 EXECUTIONS in parallel.
  This is why GPUs are efficient: amortize instruction overhead across 32 threads.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Branch Divergence (what happens when threads disagree):

  if (thread_id < 16):          # Threads 0-15 take this path
      result = expensive_op(A)
  else:                          # Threads 16-31 take this path
      result = cheap_op(B)

  Step 1: ALL 32 threads fetch the branch instruction
  Step 2: Threads 0-15 ACTIVE, threads 16-31 MASKED (idle but consuming a slot)
          Execute expensive_op(A) for threads 0-15
  Step 3: Threads 0-15 MASKED, threads 16-31 ACTIVE
          Execute cheap_op(B) for threads 16-31
  Step 4: All threads reconverge

  Total time: time(expensive_op) + time(cheap_op)
  NOT: max(time(expensive_op), time(cheap_op))

  This is why GPU code avoids branches — divergent warps waste cycles.
  ML workloads are naturally branch-free (matrix multiply has no conditionals),
  which is one reason GPUs are so well-suited for ML.
```

### GPU Memory Hierarchy

The memory hierarchy is the most important concept for reasoning about GPU performance. Each level trades capacity for speed:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "GPU Memory Hierarchy (H100)"
        REG["Registers<br/>256 KB per SM<br/>~20 TB/s effective bandwidth<br/>1 cycle latency<br/>Private to each thread"]
        SMEM["Shared Memory<br/>up to 228 KB per SM<br/>~19 TB/s aggregate<br/>~20-30 cycle latency<br/>Shared across threads in a block"]
        L1["L1 Cache<br/>configurable split with shared mem<br/>~15 TB/s aggregate<br/>~30 cycle latency<br/>Per-SM, hardware managed"]
        L2["L2 Cache<br/>50 MB total<br/>~12 TB/s<br/>~200 cycle latency<br/>Shared across all SMs"]
        HBM["HBM3 (Global Memory)<br/>80 GB total<br/>3.35 TB/s<br/>~400-600 cycle latency<br/>Accessible by all threads"]
    end

    REG --> SMEM
    SMEM --> L1
    L1 --> L2
    L2 --> HBM

    style REG fill:#bf616a,color:#eceff4
    style SMEM fill:#d08770,color:#eceff4
    style L1 fill:#ebcb8b,color:#2e3440
    style L2 fill:#a3be8c,color:#2e3440
    style HBM fill:#5e81ac,color:#eceff4
```

```
Memory Hierarchy — Concrete Numbers (H100):

  Level          Capacity     Bandwidth       Latency      Analogy
  ─────────────  ───────────  ──────────────  ───────────  ─────────────────
  Registers      256 KB/SM    ~20 TB/s eff.   1 cycle      Your hands
  Shared Memory  228 KB/SM    ~19 TB/s agg.   20-30 cyc    Your desk
  L1 Cache       Combined     ~15 TB/s agg.   ~30 cyc      Filing cabinet
  L2 Cache       50 MB        ~12 TB/s        ~200 cyc     Office bookshelf
  HBM3 (global)  80 GB        3.35 TB/s       400-600 cyc  Warehouse

  The gap: HBM bandwidth is 3.35 TB/s.
  Compute can consume data at ~990 TFLOPS (FP16) = ~1980 TB/s of operands.
  That's a ~590x gap between what compute wants and what memory delivers.

  This is why memory bandwidth is the bottleneck for most ML workloads.
```

### Why GPUs Are Good for ML

Matrix multiplication — the core operation in neural networks — is the ideal GPU workload:

```
Why matrix multiply maps perfectly to GPU architecture:

  Matrix C = A × B
  where A is (M × K), B is (K × N), C is (M × N)

  To compute C[i][j]:
    C[i][j] = sum(A[i][k] * B[k][j] for k in 0..K)

  Key properties:
  1. MASSIVE PARALLELISM: Each C[i][j] can be computed independently.
     For M=N=4096: that's 16 million independent dot products.
     A GPU with 132 SMs × 64 warps × 32 threads = ~270,000 threads
     can all work on different output elements simultaneously.

  2. REGULAR MEMORY ACCESS: Threads in a warp access contiguous memory
     (adjacent rows of A, adjacent columns of B). This enables coalesced
     memory access — multiple threads' requests merged into a single
     wide memory transaction. No random access patterns.

  3. DATA REUSE: Each row of A is used N times (once for each column of B).
     Each column of B is used M times. Shared memory lets a warp load a
     tile of A and B once, then reuse it across multiple output elements.
     This is why Tensor Cores operate on small matrix tiles.

  4. NO BRANCHES: Matrix multiply has zero conditional logic.
     Every thread does the same operations. No warp divergence.
     100% execution efficiency.

  Compare to a CPU workload like "parse JSON objects":
  - Highly branchy (different keys, types, nesting levels)
  - Irregular memory access (pointer chasing through hash maps)
  - Limited parallelism (each object depends on parsing state)
  - CPU's complex branch predictor and out-of-order execution excel here
  - GPU would waste cycles on divergent warps and cache misses
```

### Memory Bandwidth vs Compute: The Roofline Model

The roofline model is the key framework for understanding whether a workload is limited by compute or by memory bandwidth:

```
The Roofline Model:

  Performance (FLOPS)
       │
  Peak ├─────────────────────────────── Compute Ceiling (990 TFLOPS FP16)
  FLOPS│                         ╱
       │                       ╱
       │                     ╱     ← Workload is memory-bandwidth-bound
       │                   ╱         in this region (left of ridge point)
       │                 ╱
       │               ╱
       │             ╱
       │           ╱  ← Bandwidth ceiling (slope = memory bandwidth)
       │         ╱
       │       ╱
       │     ╱
       │   ╱
       │ ╱
       ├──────────────────────────────────────────────────
       0                Ridge Point                Arithmetic Intensity
                     (FLOPS/byte)               (FLOPS per byte loaded)

  Arithmetic Intensity = FLOPS performed / Bytes loaded from memory

  Ridge Point = Peak FLOPS / Memory Bandwidth
  H100: 990 TFLOPS / 3.35 TB/s = 295 FLOPS/byte

  If your workload's arithmetic intensity < 295 FLOPS/byte:
    → MEMORY BANDWIDTH BOUND (performance limited by data movement)

  If your workload's arithmetic intensity > 295 FLOPS/byte:
    → COMPUTE BOUND (performance limited by arithmetic throughput)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Where ML workloads fall:

  ┌─────────────────────────────┬───────────────────┬───────────────────┐
  │ Workload                    │ Arith. Intensity  │ Bound By          │
  ├─────────────────────────────┼───────────────────┼───────────────────┤
  │ Training (large batch)      │ ~100-500 FLOPS/B  │ COMPUTE           │
  │ Prefill (prompt processing) │ ~50-200 FLOPS/B   │ Often COMPUTE     │
  │ Decode (token generation)   │ ~1-2 FLOPS/B      │ MEMORY BANDWIDTH  │
  │ Embedding generation        │ ~50-200 FLOPS/B   │ COMPUTE           │
  │ Element-wise ops (ReLU)     │ ~1 FLOP/B         │ MEMORY BANDWIDTH  │
  └─────────────────────────────┴───────────────────┴───────────────────┘

  The critical insight: LLM autoregressive decoding has an arithmetic
  intensity of ~1-2 FLOPS/byte. For EACH token generated, you must read
  the model weights from memory (~140 GB for a 70B FP16 model) but only
  perform a single token's worth of computation. You're reading massive
  amounts of data for a tiny amount of work per byte.
```

### Why LLM Inference Is Bandwidth-Bound

This deserves a detailed explanation because it's counterintuitive and the single most important insight for reasoning about LLM serving:

```
LLM Inference: Two Phases with Different Characteristics

Phase 1: PREFILL (process the entire prompt)
─────────────────────────────────────────────
  Input:  entire prompt (e.g., 1000 tokens)
  Output: KV-cache for all prompt tokens + first output token

  Matrix multiply: [batch × seq_len × hidden_dim] × [hidden_dim × hidden_dim]
  For seq_len=1000, hidden_dim=8192:
    FLOPS ≈ 2 × 1000 × 8192 × 8192 ≈ 134 billion FLOPS (per layer)
    Bytes loaded ≈ 2 × 8192 × 8192 × 2 bytes ≈ 268 MB (weights, FP16)

  Arithmetic intensity ≈ 134B / 268M ≈ 500 FLOPS/byte
  → COMPUTE BOUND (above ridge point)
  → All those parallel tokens give the GPU plenty of work per byte loaded

Phase 2: DECODE (generate tokens one at a time, autoregressively)
─────────────────────────────────────────────────────────────────
  Input:  one token (the most recently generated token)
  Output: next token

  Matrix multiply: [batch × 1 × hidden_dim] × [hidden_dim × hidden_dim]
  For batch=1, hidden_dim=8192:
    FLOPS ≈ 2 × 1 × 8192 × 8192 ≈ 134 million FLOPS (per layer)
    Bytes loaded ≈ 2 × 8192 × 8192 × 2 bytes ≈ 268 MB (same weights!)

  Arithmetic intensity ≈ 134M / 268M ≈ 0.5 FLOPS/byte
  → MEMORY BANDWIDTH BOUND (far below ridge point)
  → You're reading the ENTIRE weight matrix for just ONE token's computation

  The decode phase reads 268 MB of weights per layer but only does 134M FLOPS.
  For a 70B parameter model with 80 layers: reading ~140 GB of weights
  per token, doing ~10 GFLOPS of compute per token.

  On H100 (3.35 TB/s bandwidth): 140 GB / 3.35 TB/s ≈ 42 ms per token
  That's ~24 tokens/sec — and we're ALREADY at the memory bandwidth limit.
  The 990 TFLOPS of compute is >99% idle during decode.

  This is why:
  - Quantization helps: INT8 weights are half the size → half the bytes to read
    → nearly 2x token generation speed. The compute savings are negligible.
  - Batching helps: batch=8 means you read weights once, use them for 8 tokens.
    Same bytes loaded, 8x the compute → higher arithmetic intensity.
  - More memory bandwidth helps: H200 (4.8 TB/s) vs H100 (3.35 TB/s) →
    43% more tokens/sec for bandwidth-bound decode.
```

### Key GPU Specs for Capacity Planning

```
GPU Comparison (data center GPUs relevant for ML):

  ┌──────────┬────────────┬───────────┬─────────────┬───────────────┬─────────┐
  │ GPU      │ Memory     │ Bandwidth │ FP16 TFLOPS │ Tensor TFLOPS │ Cost/hr │
  ├──────────┼────────────┼───────────┼─────────────┼───────────────┼─────────┤
  │ A100 40G │ 40 GB HBM2e│ 1.6 TB/s  │ 312         │ 312 (TF32)    │ ~$1.50  │
  │ A100 80G │ 80 GB HBM2e│ 2.0 TB/s  │ 312         │ 312 (TF32)    │ ~$2.50  │
  │ H100 80G │ 80 GB HBM3 │ 3.35 TB/s │ 990         │ 990 (TF32)    │ ~$4.00  │
  │ H200 141G│ 141GB HBM3e│ 4.8 TB/s  │ 990         │ 990 (TF32)    │ ~$5.00  │
  └──────────┴────────────┴───────────┴─────────────┴───────────────┴─────────┘

  For capacity planning, the three numbers that matter:

  1. MEMORY CAPACITY: Determines the largest model you can load.
     A 70B parameter model in FP16 = 70B × 2 bytes = 140 GB.
     Doesn't fit on one H100 (80 GB). Needs 2+ GPUs (tensor parallelism).
     Fits on one H200 (141 GB) — barely, with no room for KV-cache.

  2. MEMORY BANDWIDTH: Determines tokens/sec for bandwidth-bound decode.
     Back-of-envelope: model_size_bytes / bandwidth = time per decode step.
     70B FP16 on H100: 140 GB / 3.35 TB/s ≈ 42 ms/token ≈ 24 tok/s.
     70B INT8 on H100: 70 GB / 3.35 TB/s ≈ 21 ms/token ≈ 48 tok/s.
     70B INT4 on H100: 35 GB / 3.35 TB/s ≈ 10 ms/token ≈ 100 tok/s.

  3. COMPUTE (TFLOPS): Determines prefill speed and training throughput.
     The bottleneck for batch training and prompt processing (prefill).
     H100's 3x compute advantage over A100 matters for training;
     for inference decode, the 1.7x bandwidth advantage matters more.
```

### GPU Interconnects: NVLink and NVSwitch

When a model doesn't fit on a single GPU, multiple GPUs must communicate. The interconnect bandwidth determines how efficiently they can do so:

```
GPU Interconnect Hierarchy:

  Within a single server (DGX H100 / 8× H100):
  ┌─────────────────────────────────────────────────────────┐
  │                      NVSwitch                            │
  │                                                         │
  │  ┌──────┐  ┌──────┐  ┌──────┐  ┌──────┐               │
  │  │ H100 │──│ H100 │──│ H100 │──│ H100 │               │
  │  │ GPU 0│  │ GPU 1│  │ GPU 2│  │ GPU 3│               │
  │  └──────┘  └──────┘  └──────┘  └──────┘               │
  │  ┌──────┐  ┌──────┐  ┌──────┐  ┌──────┐               │
  │  │ H100 │──│ H100 │──│ H100 │──│ H100 │               │
  │  │ GPU 4│  │ GPU 5│  │ GPU 6│  │ GPU 7│               │
  │  └──────┘  └──────┘  └──────┘  └──────┘               │
  │                                                         │
  │  NVLink: 900 GB/s bidirectional per GPU                 │
  │  Every GPU can talk to every other GPU at full speed    │
  └─────────────────────────────────────────────────────────┘

  Across servers (InfiniBand / RoCE):
  ┌───────────┐                    ┌───────────┐
  │ Server 1  │                    │ Server 2  │
  │ 8× H100   │◄── InfiniBand ───►│ 8× H100   │
  │           │    400 Gb/s        │           │
  │           │    (~50 GB/s)      │           │
  └───────────┘                    └───────────┘

  The bandwidth gap:
  - NVLink (within server):   900 GB/s  ← fast, tensor parallelism works here
  - InfiniBand (across servers): ~50 GB/s ← 18× slower, limits cross-server parallelism

  This is why tensor parallelism (splitting a single layer) is done within
  a server (NVLink), while data parallelism and pipeline parallelism
  (less communication-intensive) work across servers (InfiniBand).
```

## Production Reality

### NVIDIA's Dominance and What It Means

NVIDIA controls >80% of the data center GPU market for ML. This matters for systems engineering because:

- **CUDA ecosystem lock-in**: Nearly all ML frameworks (PyTorch, TensorFlow, JAX) are optimized for CUDA. Switching to AMD (ROCm) or Intel GPUs is technically possible but often requires significant engineering effort and may sacrifice performance.
- **Supply constraints**: H100 GPUs had 6-12 month lead times in 2023-2024. Companies like Meta and Microsoft ordered hundreds of thousands. Startups had to use cloud providers (AWS, GCP, CoreWeave) or specialized GPU clouds (Lambda, Modal, RunPod).
- **GPU cloud pricing** varies wildly: on-demand H100s on AWS cost ~$30/hr, while spot instances or reserved capacity can be $3-5/hr. Companies like Modal and Baseten built businesses around efficient GPU scheduling — spinning up GPUs for inference requests and spinning down during idle time (scale-to-zero).

### How Training Clusters Are Built

Large training runs use clusters of thousands of GPUs organized in a specific topology:

**Meta's Llama 3.1 405B training** used 16,384 H100 GPUs across 2,048 servers. Each server has 8 H100s connected via NVLink (900 GB/s per GPU). Servers are connected via a 3-tier InfiniBand network. The training ran for ~54 days. With 16K GPUs at ~$4/hr each, that's ~$84M in GPU cost alone (not counting networking, cooling, and engineering time).

**Google's TPU pods** are an alternative architecture. TPU v4 pods connect 4,096 TPU chips via an optical circuit-switched network (ICI, Inter-Chip Interconnect) in a 3D torus topology. This gives more uniform all-to-all bandwidth than the hierarchical NVLink + InfiniBand topology. Google uses TPUs for all internal training (Gemini, PaLM) and offers them via GCP.

### GPU Memory Is the Primary Constraint for Inference

For inference serving, the GPU memory budget is:

```
GPU Memory Budget for Inference (H100 80GB):

  ┌──────────────────────────────────────────────────────┐
  │                  Total: 80 GB                         │
  │                                                      │
  │  ┌──────────────────────────────────────────────┐    │
  │  │ Model Weights                                │    │
  │  │ 7B FP16: ~14 GB  |  70B FP16: ~140 GB       │    │
  │  │ 7B INT8: ~7 GB   |  70B INT8:  ~70 GB       │    │
  │  │ 7B INT4: ~3.5 GB |  70B INT4:  ~35 GB       │    │
  │  └──────────────────────────────────────────────┘    │
  │                                                      │
  │  ┌──────────────────────────────────────────────┐    │
  │  │ KV-Cache (grows with batch size × seq length) │    │
  │  │ Per-request KV-cache for Llama 70B FP16:      │    │
  │  │   2 × 80 layers × 64 heads × 128 dim × 2B   │    │
  │  │   = ~2.6 MB per token per request              │    │
  │  │   For 4096 tokens: ~10 GB per request         │    │
  │  └──────────────────────────────────────────────┘    │
  │                                                      │
  │  ┌──────────────────────────────────────────────┐    │
  │  │ Activation Memory & Framework Overhead        │    │
  │  │ ~1-5 GB (depends on framework)               │    │
  │  └──────────────────────────────────────────────┘    │
  └──────────────────────────────────────────────────────┘

  Example: Serving Llama 70B INT8 on 2× H100 (tensor parallel)
    Model weights: 70 GB (split 35 GB per GPU)
    Available for KV-cache: ~80 - 35 - 3 = 42 GB per GPU = 84 GB total
    KV-cache per request (4K context): ~10 GB
    Max concurrent requests: 84 / 10 ≈ 8 concurrent requests

  This is why KV-cache management (PagedAttention) is so critical —
  it determines how many requests you can serve concurrently,
  which directly determines throughput and cost per token.
```

### The Prefill vs Decode Disaggregation Trend

A growing trend in production inference systems is to **disaggregate prefill and decode** onto different GPU pools:

- **Prefill** is compute-bound → benefits from high-TFLOPS GPUs, runs efficiently even without batching
- **Decode** is bandwidth-bound → benefits from high-bandwidth GPUs, needs large batch sizes for efficiency

Companies like Anthropic, together.ai, and Anyscale have explored serving architectures where prompt processing (prefill) runs on one set of GPUs optimized for compute, and token generation (decode) runs on another set optimized for memory bandwidth and capacity. After prefill, the KV-cache is transferred to the decode cluster. This allows each pool to be sized and configured independently for its workload characteristics.

## Complexity / Performance Summary

| Metric | A100 80GB | H100 80GB | H200 141GB |
|--------|-----------|-----------|------------|
| FP16 TFLOPS | 312 | 990 (3.2×) | 990 |
| Memory Bandwidth | 2.0 TB/s | 3.35 TB/s (1.7×) | 4.8 TB/s (2.4×) |
| Memory Capacity | 80 GB | 80 GB | 141 GB (1.8×) |
| NVLink Bandwidth | 600 GB/s | 900 GB/s | 900 GB/s |
| 7B FP16 decode tok/s (est.) | ~170 | ~285 | ~410 |
| 70B INT8 decode tok/s (est.) | ~28 | ~48 | ~69 |
| Max 70B FP16 batch (with KV) | Not feasible (1 GPU) | Not feasible (1 GPU) | ~1-2 requests |
| Cloud cost/hr (approx) | $2-3 | $3.50-5 | $4-6 |

**Cost per million tokens** (rough estimates for 70B model, INT8):
- 2× A100: ~28 tok/s → ~$0.05-0.10 per 1M input tokens
- 2× H100: ~48 tok/s → ~$0.04-0.07 per 1M input tokens
- 1× H200: ~69 tok/s → ~$0.02-0.04 per 1M input tokens

These are rough estimates for decode-only. Real-world numbers vary significantly based on batching efficiency, request patterns, and optimization.

## Connections to Other Modules

- **[[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01 — Memory]]**: The GPU memory hierarchy (registers → shared memory → L2 → HBM) mirrors the CPU memory hierarchy (registers → L1 → L2 → L3 → DRAM). The same principles apply: locality of reference, cache line utilization, and bandwidth vs latency trade-offs. PagedAttention in [[../03_inference_serving/inference_serving|Module 05.03]] directly applies OS virtual memory paging concepts to GPU memory management.
- **[[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Module 01 — Concurrency]]**: GPU warp scheduling is analogous to OS thread scheduling, but with thousands of hardware threads and no context switch overhead. The concept of "occupancy" (how many warps are active per SM) is the GPU equivalent of CPU utilization.
- **[[../02_training_infrastructure/training_infrastructure|02. Training Infrastructure]]**: GPU specs determine training cluster design. NVLink bandwidth dictates tensor parallelism boundaries (within-server only). HBM capacity determines how model state is partitioned across GPUs (ZeRO stages). Compute TFLOPS determines time-to-train.
- **[[../03_inference_serving/inference_serving|03. Inference Serving]]**: The compute vs bandwidth distinction directly explains prefill vs decode characteristics, why quantization helps, why batching improves utilization, and how to calculate max batch size for a given GPU.
- **[[../../part_5_estimation/11_estimation/reference_numbers.md|Module 11 — Reference Numbers]]**: GPU specs (memory, bandwidth, TFLOPS, cost) are essential reference numbers for back-of-envelope capacity planning.

## Deep-Dive Questions

### 1. "LLM inference is memory-bandwidth-bound during the autoregressive decode phase. Explain why. What changes this — and when is prefill compute-bound instead?"

**A strong answer touches on:**
- During decode, each token generation reads the model weights and KV-cache from HBM but only performs one token's worth of computation per byte read. Arithmetic intensity ≈ 1-2 FLOPS/byte, far below the ridge point (~295 for H100).
- Prefill processes the entire prompt at once: seq_len tokens worth of computation per weight read. Arithmetic intensity scales linearly with sequence length. At seq_len=1000, it's ~500 FLOPS/byte → compute-bound.
- Batching shifts decode toward compute-bound: batch_size=8 means 8 tokens computed per weight read, increasing arithmetic intensity 8×. This is why batching is the primary lever for inference throughput.
- KV-cache reads compound the bandwidth problem: as sequence length grows, each decode step must also read the entire KV-cache in addition to weights.

### 2. "An H100 has 80GB of HBM. A 70B parameter model in FP16 requires ~140GB. How do you serve it? What's the communication overhead?"

**A strong answer touches on:**
- Tensor parallelism across 2 GPUs: split each weight matrix across 2 GPUs. Each GPU holds half the weights (~70 GB). During forward pass, each GPU computes its portion, then they exchange partial results via NVLink.
- Communication cost: each transformer layer requires 2 AllReduce operations (one in the attention block, one in the MLP). Each AllReduce sends O(hidden_dim × batch_size × seq_len) bytes. With NVLink at 900 GB/s, this is fast within a server.
- Alternative: quantize to INT8 (70 GB) — fits on a single GPU with room for KV-cache. Avoids communication overhead entirely. Trade-off: small quality degradation.
- At larger scale (175B+), you might need 4+ GPUs. With 4-way tensor parallelism, communication cost doubles (2 AllReduces per layer, each across 4 GPUs). Pipeline parallelism can be combined to reduce the AllReduce size.

### 3. "Why does quantization (FP16 → INT8 → INT4) improve inference throughput? Is it because of reduced compute or reduced memory bandwidth?"

**A strong answer touches on:**
- For inference decode: primarily memory bandwidth. INT8 weights are half the size of FP16. Reading 70 GB instead of 140 GB from HBM at 3.35 TB/s saves ~21 ms per decode step → nearly 2× throughput.
- The compute savings exist but are marginal: INT8 operations are faster than FP16, but during decode, the GPU's compute units are >99% idle anyway (bandwidth-bound). Making idle compute faster doesn't help.
- For prefill: compute savings matter more because prefill IS compute-bound. INT8 compute is 2× faster than FP16 on Tensor Cores (H100: 1979 TOPS INT8 vs 990 TFLOPS FP16). This speeds up prefill.
- Quality trade-offs: INT8 (GPTQ, AWQ) typically has <1% quality degradation. INT4 has more noticeable degradation, especially for reasoning-heavy tasks. GGML/GGUF formats allow mixed precision (e.g., important layers in higher precision).
- The economic argument: if INT8 gives 95% quality at 2× throughput, your cost per token is halved. For a company spending $1M/month on inference, that's $500K/month in savings.

### 4. "Compare GPU architecture to CPU architecture. Why can't you just use CPUs for ML training? When ARE CPUs the right choice?"

**A strong answer touches on:**
- CPUs optimize for latency (fast single-thread performance): deep pipelines, branch prediction, out-of-order execution, large caches. GPUs optimize for throughput (total work per second): thousands of simple cores, massive parallelism, high memory bandwidth.
- A single CPU core is ~10-100× faster than a single GPU core for branchy, sequential code. But an H100 has ~16,896 CUDA cores vs a CPU's ~64 cores. For parallelizable workloads, the GPU's aggregate throughput is 100-1000× higher.
- CPUs are the right choice for: inference of small models where batch size is always 1 (latency-sensitive, no parallelism to exploit), preprocessing/tokenization, model compilation, orchestration logic, and any workload with irregular memory access or heavy branching.
- Intel AMX and AWS Graviton with ML extensions are closing the gap for inference of quantized models at small batch sizes. For a 7B INT4 model serving one request at a time, a high-end CPU can be cost-competitive with a GPU.

### 5. "You're designing an LLM serving system and need to choose between A100 80GB and H100 80GB GPUs. The workload is 70B model serving with an average of 2000-token prompts and 500-token completions. Walk through the analysis."

**A strong answer touches on:**
- Prefill (2000 tokens): compute-bound. H100 has 3.2× more FP16 TFLOPS (990 vs 312). Prefill will be ~3× faster on H100. Time-to-first-token (TTFT) is significantly better.
- Decode (500 tokens): bandwidth-bound. H100 has 1.7× more bandwidth (3.35 vs 2.0 TB/s). Each token generated is ~1.7× faster. Token generation rate improves proportionally.
- Memory: both 80 GB. Same model loading and KV-cache constraints. Same max batch size.
- Cost: H100 is ~1.6× more expensive ($4 vs $2.50/hr). But throughput improvement is ~2-3× (considering both prefill and decode). Net cost-per-token is lower on H100.
- Tensor parallelism across 2 GPUs: NVLink bandwidth is 900 GB/s (H100) vs 600 GB/s (A100). H100 inter-GPU communication is 50% faster, which matters for tensor parallel efficiency.
- Recommendation: H100 for this workload. The 3.2× compute advantage for prefill (improves TTFT) and 1.7× bandwidth advantage for decode, at only 1.6× the cost, make it clearly more cost-effective.

## Textbook References

### Primary Texts
- **Efficient Deep Learning** — Menghani (O'Reilly, 2024)
  - Chapter 2: Hardware for Deep Learning (GPU architecture, memory hierarchy, compute vs bandwidth)
  - Chapter 3: Benchmarking and Profiling (roofline model, bottleneck analysis)

- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 1: Reliability, Scalability, Maintainability (throughput vs latency thinking — the same framework applies to GPU workload analysis)

- **Programming Massively Parallel Processors** — Kirk & Hwu (4th Edition)
  - Chapters 1-4: GPU architecture fundamentals, thread hierarchy, memory hierarchy
  - Chapter 5: Performance considerations (memory bandwidth, occupancy, coalescing)
  - This is the most comprehensive GPU architecture textbook. Recommended if you want to go deeper than this module covers.

### Recommended Blog Posts
- **NVIDIA Technical Blog** — "NVIDIA H100 Tensor Core GPU Architecture Overview" (detailed H100 architecture)
- **Lilian Weng** — "Large Transformer Model Inference Optimization" (excellent overview of why inference is bandwidth-bound)
- **Horace He** — "Making Deep Learning Go Brrrr From First Principles" (roofline model applied to deep learning)
- **Kipply's Blog** — "Transformer Inference Arithmetic" (step-by-step arithmetic of transformer inference)
- **Meta Engineering** — "Introducing MAD: A Scalable Infrastructure for Large Language Model Training" (how Meta builds GPU clusters)
- **Google Research** — "TPU v4: An Optically Reconfigurable Supercomputer for Machine Learning" (alternative to NVIDIA GPU architecture)

## Exercises

No implementation exercises for this subtopic. GPU fundamentals builds the mental model you need to reason about memory bandwidth, compute bottlenecks, and capacity planning — skills exercised directly in the [[../03_inference_serving/inference_serving|Inference Serving]] exercises (`kv_cache_calculator.py` and `batching_simulator.py`), which depend on understanding the GPU specs and roofline model covered here.

**System design connection**: Every capacity planning question in a system design interview involving ML infrastructure ("How many GPUs do you need?", "What's the cost per token?", "Why does quantization help?") requires the GPU mental model from this subtopic. You don't need to write CUDA — you need to multiply model size by bytes per parameter and divide by memory bandwidth.
