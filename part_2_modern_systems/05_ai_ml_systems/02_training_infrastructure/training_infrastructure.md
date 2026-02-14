# Training Infrastructure

## What Is It?

Training a modern large language model means running a mathematical optimization process — adjusting billions of parameters to minimize a loss function — across hundreds or thousands of GPUs for days or weeks. A single GPU cannot hold a 70B parameter model's state in memory (model weights + optimizer states + gradients ≈ 840 GB for Adam in FP32), let alone process the terabytes of training data at acceptable speed. Training infrastructure is the set of distributed systems techniques that make large-scale training possible: splitting the model, splitting the data, and coordinating GPUs to work together efficiently.

This is a distributed systems problem at its core. Data parallelism is conceptually a MapReduce over mini-batches with AllReduce as the aggregation step. Tensor parallelism is partitioning individual operations across machines (like sharding a database table across nodes). Pipeline parallelism is a producer-consumer pipeline (like a Kafka topic with stages). ZeRO and FSDP manage distributed state with techniques analogous to virtual memory paging — materializing model parameters on-demand and releasing them when not needed.

You do not need to implement a training framework to be an effective ML systems engineer. What you need is to understand the trade-offs: *When should you use data parallelism vs tensor parallelism vs pipeline parallelism?* *Why does ZeRO-3 allow training models that are 8× larger than what fits on a single GPU?* *What determines the communication overhead of AllReduce, and how does it scale with cluster size?* *Why do large training runs fail, and how do checkpointing strategies mitigate this?*

## How It Works

### The Memory Problem: Why You Can't Train on One GPU

Before diving into parallelism strategies, understand what consumes GPU memory during training:

```
Memory Breakdown for Training a 70B Parameter Model (Adam, FP32/FP16 mixed precision):

  Component               Per-Parameter Bytes    Total (70B params)
  ─────────────────────   ───────────────────    ──────────────────
  Model Parameters (FP16)      2 bytes                140 GB
  Gradients (FP16)             2 bytes                140 GB
  Optimizer State (Adam):
    - FP32 master weights      4 bytes                280 GB
    - First moment (m)         4 bytes                280 GB
    - Second moment (v)        4 bytes                280 GB
  ─────────────────────────────────────────────────────────────
  TOTAL (static)              16 bytes/param         1,120 GB

  Plus:
  - Activation memory (intermediate values for backward pass): 50-200+ GB
    (depends on batch size, sequence length, and activation checkpointing)
  - Temporary buffers, communication buffers: ~10-50 GB

  Grand total: ~1,200-1,400 GB for a 70B model.
  A single H100 has 80 GB.
  You need at minimum 16-18 H100 GPUs just for the static memory.
  With activations, you need 20-30+ GPUs.

  For Llama 3.1 405B: ~6,500+ GB static memory → 80+ H100 GPUs minimum.
  Meta used 16,384 GPUs (not just for memory — also for speed).
```

### Data Parallelism

The simplest and most widely used parallelism strategy. Each GPU has a complete copy of the model and processes a different subset of the training data. After computing gradients on their local data, GPUs synchronize gradients via AllReduce.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Data Parallelism (4 GPUs)"
        subgraph "GPU 0"
            M0[Full Model Copy]
            D0["Data Shard 0<br/>(batch 0-31)"]
            G0["Compute Gradients<br/>on local data"]
        end
        subgraph "GPU 1"
            M1[Full Model Copy]
            D1["Data Shard 1<br/>(batch 32-63)"]
            G1["Compute Gradients<br/>on local data"]
        end
        subgraph "GPU 2"
            M2[Full Model Copy]
            D2["Data Shard 2<br/>(batch 64-95)"]
            G2["Compute Gradients<br/>on local data"]
        end
        subgraph "GPU 3"
            M3[Full Model Copy]
            D3["Data Shard 3<br/>(batch 96-127)"]
            G3["Compute Gradients<br/>on local data"]
        end
    end

    G0 <-->|"AllReduce<br/>gradients"| G1
    G1 <-->|"AllReduce<br/>gradients"| G2
    G2 <-->|"AllReduce<br/>gradients"| G3
    G0 <-->|"AllReduce<br/>gradients"| G3

    AR["AllReduce: Average gradients across all GPUs.<br/>After AllReduce, every GPU has the same averaged gradient.<br/>Each GPU applies the same update → models stay in sync."]
```

```
Data Parallelism — Step by Step:

  1. REPLICATE: Each GPU loads a full copy of the model.
  2. PARTITION DATA: Split the mini-batch across GPUs.
     Global batch size 128, 4 GPUs → 32 samples per GPU.
  3. FORWARD: Each GPU runs forward pass on its local data.
  4. BACKWARD: Each GPU computes gradients on its local data.
  5. ALL-REDUCE: Synchronize gradients across all GPUs.
     After AllReduce, every GPU has the AVERAGE gradient
     (mathematically equivalent to training on the full batch).
  6. UPDATE: Each GPU applies the averaged gradient to its local model copy.
     Since all GPUs start with the same model and apply the same update,
     they remain perfectly synchronized.
  7. REPEAT from step 2 with next mini-batch.

  ┌─────────────────────────────────────────────────────────┐
  │ Scaling properties:                                      │
  │                                                         │
  │ + Throughput scales linearly: N GPUs → N× samples/sec   │
  │   (ignoring communication overhead)                     │
  │                                                         │
  │ + Simple to implement: PyTorch DDP handles this          │
  │   automatically via gradient hooks.                     │
  │                                                         │
  │ - Memory: Each GPU holds a FULL model copy.              │
  │   Doesn't help if the model is too large for one GPU.   │
  │   70B model needs ~1,120 GB → can't use data parallelism│
  │   alone. Need model parallelism (tensor or pipeline).   │
  │                                                         │
  │ - Communication: AllReduce sends gradient_size bytes.    │
  │   For 70B params (FP16): 140 GB per AllReduce.          │
  │   With ring AllReduce and InfiniBand (50 GB/s):         │
  │   ~140 / 50 ≈ 2.8 seconds per AllReduce.               │
  │   If forward+backward takes 5 seconds:                  │
  │   Communication overhead = 2.8 / (5 + 2.8) ≈ 36%.      │
  │   Overlap gradient computation with AllReduce to hide    │
  │   this cost (start AllReduce for layer N while           │
  │   computing gradients for layer N-1).                   │
  └─────────────────────────────────────────────────────────┘
```

### Tensor Parallelism

Split individual layers (weight matrices) across GPUs. Each GPU holds a slice of every layer and computes a partial result. Partial results are combined via AllReduce or AllGather after each layer.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Tensor Parallelism — Splitting a Linear Layer Across 2 GPUs"
        subgraph "Standard (1 GPU)"
            INPUT1["Input X<br/>[batch × hidden_dim]"]
            WEIGHT1["Weight W<br/>[hidden_dim × hidden_dim]"]
            OUTPUT1["Output Y = X × W<br/>[batch × hidden_dim]"]
            INPUT1 --> OUTPUT1
            WEIGHT1 --> OUTPUT1
        end

        subgraph "Tensor Parallel (2 GPUs)"
            INPUT2["Input X<br/>(replicated on both GPUs)"]

            subgraph "GPU 0"
                W0["W₀ (left half)<br/>[hidden_dim × hidden_dim/2]"]
                Y0["Y₀ = X × W₀<br/>[batch × hidden_dim/2]"]
            end
            subgraph "GPU 1"
                W1["W₁ (right half)<br/>[hidden_dim × hidden_dim/2]"]
                Y1["Y₁ = X × W₁<br/>[batch × hidden_dim/2]"]
            end

            INPUT2 --> Y0
            INPUT2 --> Y1
            W0 --> Y0
            W1 --> Y1

            Y0 -->|"AllGather"| FINAL["Y = concat(Y₀, Y₁)<br/>[batch × hidden_dim]"]
            Y1 -->|"AllGather"| FINAL
        end
    end
```

```
Tensor Parallelism — Transformer Layer:

  A Transformer layer has two major sub-layers, each a candidate for splitting:

  1. SELF-ATTENTION (Multi-Head Attention):
     ┌──────────────────────────────────────────────────────┐
     │ Each attention head is independent.                   │
     │ With 64 heads across 4 GPUs: 16 heads per GPU.       │
     │ Each GPU computes Q, K, V projections for its heads.  │
     │ Each GPU runs attention on its heads independently.   │
     │ → AllReduce to combine results after the output proj. │
     └──────────────────────────────────────────────────────┘

  2. MLP (Feed-Forward Network):
     ┌──────────────────────────────────────────────────────┐
     │ MLP: Y = GELU(X × W₁) × W₂                          │
     │                                                      │
     │ Split W₁ column-wise: each GPU gets hidden_dim/N cols │
     │   GPU i computes: Z_i = X × W₁ᵢ (no communication)  │
     │   GPU i applies GELU locally: A_i = GELU(Z_i)        │
     │                                                      │
     │ Split W₂ row-wise: each GPU gets hidden_dim/N rows    │
     │   GPU i computes: Y_i = A_i × W₂ᵢ (partial output)  │
     │   → AllReduce to sum partial outputs: Y = Σ Y_i      │
     └──────────────────────────────────────────────────────┘

  Communication per transformer layer:
  - 2 AllReduce operations (one for attention, one for MLP)
  - Each AllReduce: O(batch × seq_len × hidden_dim × 2 bytes) for FP16
  - For batch=8, seq_len=4096, hidden_dim=8192:
    AllReduce payload ≈ 8 × 4096 × 8192 × 2 ≈ 512 MB per operation
    2 operations per layer × 80 layers = 160 AllReduces per forward pass

  This is why tensor parallelism REQUIRES high-bandwidth interconnects.
  With NVLink (900 GB/s): 512 MB / 900 GB/s ≈ 0.6 ms per AllReduce.
  With InfiniBand (50 GB/s): 512 MB / 50 GB/s ≈ 10 ms per AllReduce.
  160 AllReduces × 10 ms = 1.6 seconds of pure communication overhead.

  Rule of thumb: Tensor parallelism within a node (NVLink).
                 Never across nodes (InfiniBand too slow).
```

### Pipeline Parallelism

Split the model's layers across GPUs sequentially. GPU 0 holds layers 0-19, GPU 1 holds layers 20-39, etc. Each GPU processes its layers and passes activations to the next GPU.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Pipeline Parallelism — 4 GPUs, 80 Layers"
        subgraph "GPU 0"
            L0["Layers 0-19"]
        end
        subgraph "GPU 1"
            L1["Layers 20-39"]
        end
        subgraph "GPU 2"
            L2["Layers 40-59"]
        end
        subgraph "GPU 3"
            L3["Layers 60-79"]
        end
    end

    L0 -->|"activations"| L1
    L1 -->|"activations"| L2
    L2 -->|"activations"| L3
    L3 -->|"loss"| BW3["Backward GPU 3"]
    BW3 -->|"gradients"| BW2["Backward GPU 2"]
    BW2 -->|"gradients"| BW1["Backward GPU 1"]
    BW1 -->|"gradients"| BW0["Backward GPU 0"]
```

```
Pipeline Parallelism — The Bubble Problem:

  Naive pipeline (1 micro-batch):

  Time →
  GPU 0: [FWD 0-19] [  idle   ] [  idle   ] [  idle   ] [BWD 0-19]
  GPU 1: [  idle   ] [FWD 20-39] [  idle   ] [BWD 20-39] [  idle   ]
  GPU 2: [  idle   ] [  idle   ] [FWD 40-59] [BWD 40-59] [  idle   ]
  GPU 3: [  idle   ] [  idle   ] [  idle   ] [FWD+BWD  ] [  idle   ]
                                               60-79

  GPU utilization: ~25% (each GPU idle 75% of the time!)
  The idle time is called the "pipeline bubble."

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  GPipe: Split mini-batch into M micro-batches to fill the pipeline:

  Time →  (4 micro-batches, labeled 1-4)
  GPU 0: [F1][F2][F3][F4][        ][B4][B3][B2][B1]
  GPU 1: [  ][F1][F2][F3][F4][B4][B3][B2][B1][  ]
  GPU 2: [  ][  ][F1][F2][F3][F4][B4][B3][B2][B1]
  GPU 3: [  ][  ][  ][F1][F2][F3+B3][F4+B4][  ][  ]

  Bubble fraction ≈ (P - 1) / M
  where P = pipeline stages, M = micro-batches.

  With P=4, M=32: bubble ≈ 3/32 ≈ 9.4% — much better!
  But: more micro-batches = smaller effective batch per GPU = less compute
  efficiency per micro-batch.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  1F1B (One Forward, One Backward) schedule — PipeDream:

  Time →
  GPU 0: [F1][F2][F3][F4][B1][F5][B2][F6][B3][F7][B4]...
  GPU 1: [  ][F1][F2][F3][F4][B1][F5][B2][F6][B3]...
  GPU 2: [  ][  ][F1][F2][F3][F4][B1][F5][B2]...
  GPU 3: [  ][  ][  ][F1][B1][F2][B2][F3][B3]...

  After the initial warmup, each GPU alternates between forward and backward.
  Smaller bubble (only during warmup). Also limits peak activation memory
  (only a few micro-batches' activations in flight at once).
```

### Comparing the Three Parallelism Strategies

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Data Parallelism"
        DP_G0["GPU 0: Full Model<br/>Data Shard 0"]
        DP_G1["GPU 1: Full Model<br/>Data Shard 1"]
        DP_G2["GPU 2: Full Model<br/>Data Shard 2"]
        DP_G3["GPU 3: Full Model<br/>Data Shard 3"]
        DP_G0 <-->|"AllReduce<br/>gradients"| DP_G1
        DP_G2 <-->|"AllReduce<br/>gradients"| DP_G3
        DP_G0 <-->|"AllReduce"| DP_G3
    end

    subgraph "Tensor Parallelism"
        TP_G0["GPU 0: Every Layer<br/>Columns 0-2047"]
        TP_G1["GPU 1: Every Layer<br/>Columns 2048-4095"]
        TP_G2["GPU 2: Every Layer<br/>Columns 4096-6143"]
        TP_G3["GPU 3: Every Layer<br/>Columns 6144-8191"]
        TP_G0 <-->|"AllReduce per layer<br/>(2× per transformer block)"| TP_G1
        TP_G2 <-->|"AllReduce per layer"| TP_G3
    end

    subgraph "Pipeline Parallelism"
        PP_G0["GPU 0:<br/>Layers 0-19"]
        PP_G1["GPU 1:<br/>Layers 20-39"]
        PP_G2["GPU 2:<br/>Layers 40-59"]
        PP_G3["GPU 3:<br/>Layers 60-79"]
        PP_G0 -->|"activations"| PP_G1
        PP_G1 -->|"activations"| PP_G2
        PP_G2 -->|"activations"| PP_G3
    end
```

```
Parallelism Comparison:

  ┌───────────────────┬──────────────────┬──────────────────┬──────────────────┐
  │                   │ Data Parallelism │ Tensor Parallel  │ Pipeline Parallel│
  ├───────────────────┼──────────────────┼──────────────────┼──────────────────┤
  │ What's split      │ Training data    │ Individual layers│ Model layers     │
  │                   │ (each GPU sees   │ (weight matrices │ (sequential      │
  │                   │  different data)  │  split by column)│  groups of layers│
  ├───────────────────┼──────────────────┼──────────────────┼──────────────────┤
  │ Model replicated? │ Yes (full copy   │ No (each GPU has │ No (each GPU has │
  │                   │  on every GPU)   │  a slice of every│  a subset of     │
  │                   │                  │  layer)          │  layers)         │
  ├───────────────────┼──────────────────┼──────────────────┼──────────────────┤
  │ Communication     │ AllReduce on     │ AllReduce/       │ Point-to-point   │
  │ pattern           │ gradients        │ AllGather per    │ (activations     │
  │                   │ (once per step)  │ layer (160×      │  between adjacent│
  │                   │                  │  per fwd pass)   │  stages)         │
  ├───────────────────┼──────────────────┼──────────────────┼──────────────────┤
  │ Communication     │ Large but        │ Small per op but │ Small (just      │
  │ volume            │ infrequent       │ very frequent    │  activations)    │
  │                   │ (gradient size)  │ (every layer)    │                  │
  ├───────────────────┼──────────────────┼──────────────────┼──────────────────┤
  │ Bandwidth needs   │ Moderate         │ Very high        │ Low              │
  │                   │ (InfiniBand OK)  │ (NVLink required)│ (InfiniBand OK)  │
  ├───────────────────┼──────────────────┼──────────────────┼──────────────────┤
  │ GPU utilization   │ High (~95%+)     │ High (~90%+)     │ Lower            │
  │                   │                  │                  │ (pipeline bubble)│
  ├───────────────────┼──────────────────┼──────────────────┼──────────────────┤
  │ Memory savings    │ None (full model │ Linear (N GPUs → │ Linear (N GPUs → │
  │ per GPU           │  on each GPU)    │  1/N of every    │  1/N of layers)  │
  │                   │                  │  layer)          │                  │
  ├───────────────────┼──────────────────┼──────────────────┼──────────────────┤
  │ Typical scale     │ 8-1000s GPUs     │ 2-8 GPUs         │ 2-64 GPUs        │
  │                   │ (across servers) │ (within server)  │ (across servers) │
  └───────────────────┴──────────────────┴──────────────────┴──────────────────┘
```

### ZeRO: Memory-Efficient Data Parallelism

ZeRO (Zero Redundancy Optimizer), developed by Microsoft for DeepSpeed, is the key innovation that makes data parallelism memory-efficient. Standard data parallelism replicates everything (weights, gradients, optimizer states) on every GPU. ZeRO progressively eliminates this redundancy.

```
ZeRO Stages — Progressive Memory Savings:

  Standard Data Parallelism (no ZeRO):
  ┌─────────────────────────────────────────┐
  │ Each GPU holds:                          │
  │   Parameters (FP16):   2 bytes/param     │
  │   Gradients (FP16):    2 bytes/param     │
  │   Optimizer states:   12 bytes/param     │
  │   ─────────────────────────────────────  │
  │   Total:              16 bytes/param     │
  │                                          │
  │   70B model: 16 × 70B = 1,120 GB/GPU    │
  └─────────────────────────────────────────┘

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  ZeRO Stage 1 — Partition Optimizer States:
  ┌─────────────────────────────────────────┐
  │ Each GPU holds:                          │
  │   Parameters (FP16):   2 bytes/param     │ ← still replicated
  │   Gradients (FP16):    2 bytes/param     │ ← still replicated
  │   Optimizer states:   12/N bytes/param   │ ← PARTITIONED across N GPUs
  │   ─────────────────────────────────────  │
  │   Total:    4 + 12/N bytes/param         │
  │                                          │
  │   70B model, 64 GPUs:                    │
  │   (4 + 12/64) × 70B = 293 GB/GPU        │
  │   Savings: 3.8× vs standard DP           │
  └─────────────────────────────────────────┘

  ZeRO Stage 2 — + Partition Gradients:
  ┌─────────────────────────────────────────┐
  │ Each GPU holds:                          │
  │   Parameters (FP16):   2 bytes/param     │ ← still replicated
  │   Gradients (FP16):    2/N bytes/param   │ ← PARTITIONED
  │   Optimizer states:   12/N bytes/param   │ ← PARTITIONED
  │   ─────────────────────────────────────  │
  │   Total:    2 + 14/N bytes/param         │
  │                                          │
  │   70B model, 64 GPUs:                    │
  │   (2 + 14/64) × 70B = 155 GB/GPU        │
  │   Savings: 7.2× vs standard DP           │
  └─────────────────────────────────────────┘

  ZeRO Stage 3 — + Partition Parameters:
  ┌─────────────────────────────────────────┐
  │ Each GPU holds:                          │
  │   Parameters (FP16):   2/N bytes/param   │ ← PARTITIONED
  │   Gradients (FP16):    2/N bytes/param   │ ← PARTITIONED
  │   Optimizer states:   12/N bytes/param   │ ← PARTITIONED
  │   ─────────────────────────────────────  │
  │   Total:    16/N bytes/param             │
  │                                          │
  │   70B model, 64 GPUs:                    │
  │   (16/64) × 70B = 17.5 GB/GPU           │
  │   Savings: 64× vs standard DP!           │
  │                                          │
  │   This means a 70B model that needs      │
  │   1,120 GB total can train on 64 GPUs    │
  │   with only 17.5 GB of model state       │
  │   per GPU (leaving room for activations).│
  └─────────────────────────────────────────┘

  The trade-off for each ZeRO stage: MORE COMMUNICATION.
  - Stage 1: Communication same as standard DP (AllReduce on gradients).
  - Stage 2: ReduceScatter gradients instead of AllReduce (similar volume).
  - Stage 3: AllGather parameters before each forward/backward pass.
    Each GPU must fetch the full parameters it doesn't own.
    Communication volume ≈ 1.5× standard DP.
    But with gradient-computation overlap, the overhead is often <10%.
```

### FSDP: PyTorch's ZeRO-3

PyTorch Fully Sharded Data Parallel (FSDP) is PyTorch's native implementation of ZeRO Stage 3. It's the standard way to train large models in the PyTorch ecosystem.

```
FSDP Execution Flow (ZeRO-3 equivalent):

  Forward Pass for Layer i:

  Step 1: AllGather — Each GPU gathers the full parameters for layer i
          from all other GPUs.
  ┌──────────────────────────────────────────────────────────┐
  │ GPU 0 has: params_i[0:N/4]                                │
  │ GPU 1 has: params_i[N/4:N/2]                              │
  │ GPU 2 has: params_i[N/2:3N/4]                             │
  │ GPU 3 has: params_i[3N/4:N]                               │
  │                                                          │
  │ After AllGather: ALL GPUs have full params_i              │
  └──────────────────────────────────────────────────────────┘

  Step 2: Compute — Each GPU runs the forward pass for layer i
          using its local data shard and the full parameters.

  Step 3: Free — Discard the non-local parameter shards.
          Only keep the local shard (1/N of the parameters).
          This is the memory savings — parameters are only
          fully materialized briefly during computation.

  Backward Pass for Layer i (in reverse order):

  Step 4: AllGather — Gather full parameters again (needed for gradient
          computation).

  Step 5: Compute — Compute gradients for layer i.

  Step 6: ReduceScatter — Each GPU gets 1/N of the averaged gradients.
          (This is a combined reduce + scatter: reduce gradients across
           GPUs, then scatter so each GPU only keeps its shard.)

  Step 7: Free — Discard non-local parameter shards.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Memory Timeline (per GPU):

  Memory
    │
    │  ┌──┐          ┌──┐          ┌──┐
    │  │  │ AllGather │  │ AllGather │  │ AllGather
    │  │  │ Layer 1   │  │ Layer 2   │  │ Layer 3
    │  │  │ params    │  │ params    │  │ params
    │──┘  └──────────┘  └──────────┘  └──────────
    │  ↑ Full params   ↑ Free         ↑ Full params
    │  ↑ materialized  ↑ non-local    ↑ materialized
    │
    └──────────── Time ──────────────────────>

  Peak memory ≈ 1/N of total parameters (sharded)
               + 1 full layer's parameters (during AllGather)
               + activations
               + gradient shard
```

### Communication Patterns

The three collective communication operations that dominate distributed training:

```
AllReduce — Used in Data Parallelism (gradient synchronization):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Before AllReduce:           After AllReduce:
  GPU 0: [1, 2, 3]            GPU 0: [10, 20, 30]  (sum)
  GPU 1: [4, 5, 6]     →      GPU 1: [10, 20, 30]
  GPU 2: [3, 8, 9]            GPU 2: [10, 20, 30]
  GPU 3: [2, 5, 12]           GPU 3: [10, 20, 30]

  Every GPU ends up with the SAME reduced (summed/averaged) result.

  Ring AllReduce implementation (bandwidth-optimal):
  - Arrange N GPUs in a ring.
  - Each GPU sends 1/N of its data to the next GPU in the ring.
  - After N-1 steps: all GPUs have the full reduced result.
  - Total data transferred per GPU: 2 × (N-1)/N × data_size
  - For large N, this approaches 2 × data_size — independent of N!
  - This is why AllReduce scales well to large clusters.


AllGather — Used in FSDP (parameter gathering):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Before AllGather:           After AllGather:
  GPU 0: [A]                  GPU 0: [A, B, C, D]
  GPU 1: [B]            →     GPU 1: [A, B, C, D]
  GPU 2: [C]                  GPU 2: [A, B, C, D]
  GPU 3: [D]                  GPU 3: [A, B, C, D]

  Each GPU has a shard. After AllGather, every GPU has all shards.
  Used in FSDP forward pass: gather full layer parameters before compute.

  Data transferred per GPU: (N-1)/N × total_data_size


ReduceScatter — Used in FSDP (gradient reduction + scattering):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Before ReduceScatter:       After ReduceScatter:
  GPU 0: [1,2,3,4]            GPU 0: [10]  (sum of all position-0 values)
  GPU 1: [4,5,6,7]     →      GPU 1: [20]  (sum of all position-1 values)
  GPU 2: [3,8,9,2]            GPU 2: [30]  (sum of all position-2 values)
  GPU 3: [2,5,12,1]           GPU 3: [14]  (sum of all position-3 values)

  Reduce across GPUs, then scatter so each GPU gets 1/N of the result.
  Used in FSDP backward pass: reduce gradients and give each GPU its shard.

  Data transferred per GPU: (N-1)/N × data_size
  Note: AllReduce = AllGather + ReduceScatter (or vice versa).
```

### Combining Parallelism Strategies (3D Parallelism)

Large training runs combine all three parallelism strategies in a hierarchy that matches the hardware topology:

```
3D Parallelism — How Llama 3.1 405B Was Trained:

  Cluster: 16,384 H100 GPUs (2,048 servers × 8 GPUs each)

  ┌──────────────────────────────────────────────────────────────┐
  │ Level 1: Tensor Parallelism (TP=8)                           │
  │ Within each server (8 GPUs connected via NVLink at 900 GB/s) │
  │ Split every layer across 8 GPUs.                             │
  │ High bandwidth needed → NVLink provides it.                  │
  └──────────────────────────────────────────────────────────────┘
                            │
                            │ Each 8-GPU group is a "tensor parallel group"
                            │ that collectively holds all layers (split by columns)
                            │
  ┌──────────────────────────────────────────────────────────────┐
  │ Level 2: Pipeline Parallelism (PP=16)                        │
  │ Across 16 servers (128 GPUs total per pipeline)              │
  │ Split 126 layers into 16 pipeline stages.                    │
  │ Lower bandwidth needed → InfiniBand (50 GB/s) sufficient.   │
  │ Each stage: 1 server (8 GPUs with TP) handles ~8 layers.    │
  └──────────────────────────────────────────────────────────────┘
                            │
                            │ Each pipeline holds the full model
                            │ (128 GPUs = 16 stages × 8 TP GPUs)
                            │
  ┌──────────────────────────────────────────────────────────────┐
  │ Level 3: Data Parallelism (DP=128)                           │
  │ 128 identical pipelines, each processing different data.     │
  │ 128 × 128 GPUs = 16,384 total GPUs.                         │
  │ AllReduce gradients across the 128 pipeline replicas.        │
  │ FSDP (ZeRO-3) can be used to shard optimizer states.        │
  └──────────────────────────────────────────────────────────────┘

  Summary:
  TP=8 (within server) × PP=16 (across servers) × DP=128 (replicas)
  = 8 × 16 × 128 = 16,384 GPUs

  Why this hierarchy:
  - TP needs highest bandwidth → within server (NVLink)
  - PP needs moderate bandwidth → across nearby servers (InfiniBand)
  - DP needs moderate bandwidth (FSDP overlaps) → across all servers
```

### Checkpointing

Training runs that last days to weeks will inevitably encounter hardware failures. Checkpointing saves the complete training state so training can resume after a failure.

```
Checkpointing Strategies:

1. FULL CHECKPOINTING (periodic):
   Save complete state every N steps (e.g., every 1000 steps):
   - Model parameters (FP16 + FP32 master weights)
   - Optimizer states (Adam m and v)
   - Learning rate scheduler state
   - Data loader state (which data has been consumed)
   - Random number generator states

   For a 70B model: ~1.1 TB per checkpoint.
   Saving to distributed filesystem (e.g., Lustre, GPFS): ~2-5 minutes.
   Training might checkpoint every 30-60 minutes.
   If a failure occurs, you lose at most 30-60 minutes of training.

   Trade-off: frequent checkpoints = less lost work but more I/O overhead.
   Infrequent checkpoints = less overhead but more lost work.

2. ACTIVATION CHECKPOINTING (memory optimization, NOT fault tolerance):
   Different concept with the same name. This is a memory-compute trade-off.

   Standard backpropagation stores ALL intermediate activations during forward
   pass so they're available for gradient computation in backward pass.

   Problem: For a 70B model with batch_size=8, seq_len=4096,
   activations can consume 100-200+ GB per GPU.

   Solution: Don't store all activations. Re-compute them during backward pass.

   ┌─────────────────────────────────────────────────────────┐
   │ Standard:                                                │
   │                                                         │
   │ Forward:  Save A₁ → Save A₂ → Save A₃ → ... → Save A₈₀ │
   │ Backward: Use A₈₀ → Use A₇₉ → ... → Use A₁            │
   │ Memory:   ALL activations stored (huge)                  │
   │                                                         │
   │ Activation Checkpointing:                                │
   │                                                         │
   │ Forward:  Save A₁ → (skip) → Save A₂₀ → (skip) → Save A₄₀│
   │           → (skip) → Save A₆₀ → (skip) → Save A₈₀       │
   │ Backward: Recompute A₇₉ from A₆₀ → use A₇₉             │
   │           Recompute A₇₈ from A₆₀ → use A₇₈             │
   │           ...                                            │
   │ Memory:   Only checkpointed activations stored (~4-5)    │
   │ Cost:     ~33% extra compute (recompute forward pass     │
   │           segments during backward)                      │
   └─────────────────────────────────────────────────────────┘

   This is almost always used for large model training — the memory savings
   (50-80% reduction in activation memory) far outweigh the 33% compute cost.
```

### Training Data Pipeline

Getting data to the GPUs fast enough to keep them busy is itself a distributed systems problem:

```
Training Data Pipeline:

  ┌──────────┐    ┌──────────┐    ┌───────────┐    ┌──────────┐    ┌──────┐
  │ Raw Data │ →  │ Tokenize │ →  │ Shuffle & │ →  │ Batch &  │ →  │ GPU  │
  │ (text    │    │ (BPE/    │    │ Sample    │    │ Collate  │    │ Train│
  │  files,  │    │  SentPce)│    │ (random   │    │ (pad to  │    │      │
  │  web     │    │          │    │  order)   │    │  max_len)│    │      │
  │  crawls) │    │          │    │           │    │          │    │      │
  └──────────┘    └──────────┘    └───────────┘    └──────────┘    └──────┘
       │                               │                                │
   Terabytes              Global shuffle across           Must feed data
   of text                entire dataset is              faster than GPUs
                          impractical at PB scale.       consume it.
                          Solution: shuffle within
                          large shards (e.g., 1GB
                          shards, shuffle shard order
                          + shuffle within each shard).

  Bottlenecks:
  1. TOKENIZATION: CPU-bound. Pre-tokenize offline and store tokenized data.
     Llama 3.1 training used 15 trillion tokens — pre-tokenized and stored
     in a memory-mapped format for fast random access.

  2. SHUFFLING: For true randomness, you'd need to randomly access any
     position in a multi-TB dataset. In practice, use approximate shuffling:
     - Shuffle shard order each epoch
     - Shuffle within each shard
     - Optionally, use a buffer-based shuffler (read N samples into buffer,
       randomly yield from buffer)

  3. DATA LOADING: Saturating GPU compute requires feeding data fast enough.
     Multiple CPU workers per GPU prepare batches in parallel.
     PyTorch DataLoader with num_workers=4-8 per GPU is standard.
     Pre-fetching: load next batch while current batch is training.
```

## Production Reality

### Meta's Llama 3.1 Training

Meta published details of training Llama 3.1 405B on 16,384 H100 GPUs:

- **Parallelism**: TP=8 (within server) × PP=16 × DP=128 = 16,384 GPUs
- **Training duration**: ~54 days of continuous training
- **Data**: 15 trillion tokens
- **Failures**: Hardware failures occurred every few hours. Automated checkpointing and restart. Each restart lost ~10-30 minutes of training. Over the full run, ~5-10% of total training time was lost to failures and restarts.
- **Communication**: Custom NCCL (NVIDIA Collective Communication Library) optimizations for their specific InfiniBand topology. Gradient AllReduce overlapped with backward computation to hide communication latency.
- **MFU (Model FLOPS Utilization)**: ~38-43%. This means out of the theoretical peak FLOPS, only ~40% was used for actual useful computation. The rest is overhead: communication, pipeline bubbles, memory operations, idle time during failures. Getting above 40% MFU at this scale is considered excellent.

### Google's Training on TPU Pods

Google trains its largest models (Gemini, PaLM) on TPU v4 and v5 pods:

- **TPU v4 pods**: 4,096 chips, connected via an optical circuit-switched network (ICI) in a 3D torus topology. Each chip has 32 GB HBM. All-to-all bandwidth is more uniform than NVIDIA's hierarchical NVLink + InfiniBand.
- **GSPMD (General and Scalable Parallelization for ML Computation)**: Google's framework for automatically partitioning computations across TPU pods. The user annotates tensor sharding, and the compiler figures out the communication.
- **Pathways**: Google's system for orchestrating training across multiple TPU pods. Allows a single training job to span multiple pods (potentially in different data centers), with centralized scheduling and gang scheduling for fault tolerance.

### Failure Handling at Scale

At 16,384 GPUs, something fails every few hours. Training infrastructure must be resilient:

```
Failure Modes in Large Training Runs:

  ┌──────────────────────────────────────────────────────────┐
  │ GPU hardware failure (~1/week per 1000 GPUs):             │
  │ - GPU memory ECC errors, GPU hangs, thermal throttling   │
  │ - Detection: health checks, NaN detection in training     │
  │ - Recovery: checkpoint → restart on healthy GPUs          │
  │                                                          │
  │ Network failures (~several/day at 2000+ servers):         │
  │ - InfiniBand link failures, switch failures               │
  │ - Detection: NCCL timeout (collective ops hang)           │
  │ - Recovery: checkpoint → reroute around failed link       │
  │                                                          │
  │ Software failures (occasional):                           │
  │ - CUDA driver crashes, OOM, framework bugs                │
  │ - Detection: process exit, watchdog timers                │
  │ - Recovery: checkpoint → restart process                  │
  │                                                          │
  │ Silent data corruption (rare but catastrophic):           │
  │ - GPU produces wrong results without error signal         │
  │ - Detection: periodic validation loss checks,             │
  │   gradient norm monitoring, NaN/Inf detection             │
  │ - Recovery: roll back to a known-good checkpoint          │
  └──────────────────────────────────────────────────────────┘

  Mitigation strategies:
  1. Frequent checkpointing (every 10-30 minutes)
  2. Elastic training (continue on N-1 GPUs while replacing failed one)
  3. Spare GPU pool (hot standby servers ready to replace failures)
  4. Gradient monitoring (detect anomalies that indicate hardware issues)
  5. Automated restart scripts (detect failure → load checkpoint → resume)
```

### The Rise of Lower-Precision Training

Historically, training used FP32. Mixed-precision training (FP16 compute + FP32 master weights) became standard with the V100. Newer approaches push further:

- **BF16 (Brain Float16)**: Same range as FP32 (8 exponent bits) but only 7 mantissa bits. More numerically stable than FP16 for training. Used by default on A100/H100. No loss scaling needed (unlike FP16).
- **FP8 training**: H100 Tensor Cores support FP8. Halves memory and compute vs FP16. Requires careful scaling and potentially per-tensor calibration. Still experimental but increasingly adopted for large-scale training.
- **The trend**: Each GPU generation adds support for lower-precision formats, pushing the Pareto frontier of quality vs training cost.

## Complexity / Performance Summary

| Parallelism Strategy | Memory per GPU | Communication Overhead | GPU Utilization | Implementation Complexity |
|---------------------|---------------|----------------------|----------------|------------------------|
| Data Parallelism (DDP) | Full model | AllReduce (gradients) | Very high (>95%) | Low (PyTorch DDP) |
| Data Parallelism (FSDP/ZeRO-3) | 1/N of model | AllGather + ReduceScatter per layer | High (85-95%) | Medium (PyTorch FSDP) |
| Tensor Parallelism | 1/N of each layer | AllReduce per layer (very frequent) | High (85-95%) | High (Megatron-LM) |
| Pipeline Parallelism | 1/N of layers | Point-to-point (activations) | Medium (70-90%, bubbles) | High (schedule design) |
| 3D Parallelism (TP+PP+DP) | Smallest possible | All patterns combined | Medium-High | Very high |

**Scaling efficiency** (how throughput scales with GPU count):
- 8 GPUs (1 server): ~95% linear scaling (NVLink, minimal overhead)
- 64 GPUs (8 servers): ~85-90% scaling (InfiniBand overhead)
- 1024 GPUs: ~70-80% scaling (communication increasingly significant)
- 16,384 GPUs: ~55-65% scaling (Meta Llama 3.1 MFU ~40%, meaning ~60% of ideal throughput)

## Connections to Other Modules

- **[[../../part_1_foundations/04_distributed_systems/02_replication/replication|Module 04 — Replication]]**: Data parallelism is a form of state machine replication — every GPU replica processes the same "log" (averaged gradients) and applies the same update, keeping model state perfectly synchronized. AllReduce is the consensus mechanism.
- **[[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Module 04 — Partitioning]]**: Tensor parallelism is horizontal partitioning (sharding) of weight matrices. Pipeline parallelism is vertical partitioning of the model graph. The same trade-offs apply: partitioning reduces per-node state but adds cross-node communication.
- **[[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Module 04 — Batch Processing]]**: Training is fundamentally a batch processing workload. The data pipeline (shuffle, tokenize, batch) mirrors MapReduce's input processing. The distributed gradient aggregation mirrors the reduce phase.
- **[[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01 — Memory]]**: FSDP/ZeRO-3's technique of materializing parameters on-demand and freeing them after use is analogous to demand paging in virtual memory. Parameters are "paged in" via AllGather when needed and "paged out" when the layer computation is complete. Activation checkpointing trades compute for memory — the same time-space trade-off seen in OS page replacement.
- **[[../01_gpu_fundamentals/gpu_fundamentals|01. GPU Fundamentals]]**: GPU memory capacity determines ZeRO stage needed. NVLink bandwidth determines max tensor parallelism degree. Compute TFLOPS determines training throughput and MFU.
- **[[../03_inference_serving/inference_serving|03. Inference Serving]]**: Training parallelism strategies (TP, PP) reappear in multi-GPU inference. FSDP's parameter gathering technique informs how multi-GPU inference manages model weights.
- **[[../../part_3_building_blocks/07_building_blocks/03_message_queues.md|Building Blocks: Message Queues]]**: Training data pipelines use message queue patterns — pre-fetching, buffering, and backpressure — to keep GPUs fed. The producer-consumer pattern from [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Module 01 Concurrency]] appears directly.

## Deep-Dive Questions

### 1. "You need to train a 70B parameter model. Each parameter uses 16 bytes (FP32 master copy + FP16 working copy + Adam optimizer states). Calculate total memory. How does ZeRO-3 across 64 GPUs change this? What's the communication cost?"

**A strong answer touches on:**
- Total memory: 70B × 16 bytes = 1,120 GB. Doesn't fit on any single GPU. Standard data parallelism requires each GPU to hold all 1,120 GB — impossible.
- ZeRO-3 with 64 GPUs: 1,120 / 64 = 17.5 GB per GPU for static model state. With an H100 (80 GB), that leaves ~60 GB for activations, buffers, and framework overhead. Feasible.
- Communication cost: Each forward and backward layer requires an AllGather (to materialize full layer parameters). For 80 layers, that's 160 AllGather operations per training step. Each AllGather transfers ~(N-1)/N × layer_params bytes. Total communication per step ≈ 2 × 140 GB = 280 GB per GPU (forward + backward AllGathers + ReduceScatter for gradients). With InfiniBand at 50 GB/s, raw transfer time ≈ 5.6 seconds — but this overlaps with computation, so effective overhead is 10-20%.

### 2. "Tensor parallelism splits individual matrix multiplications across GPUs. Pipeline parallelism splits layers across GPUs. When would you use each? What happens to GPU utilization with pipeline parallelism (pipeline bubbles)?"

**A strong answer touches on:**
- Tensor parallelism when: the model is too large for one GPU and you have high-bandwidth interconnects (NVLink). TP splits every layer, so communication happens on every forward/backward pass of every layer. This is only efficient with NVLink (900 GB/s), not across servers.
- Pipeline parallelism when: you need more parallelism than TP within a server provides, and you want to distribute across servers. PP communication is point-to-point (activations between adjacent stages), much less bandwidth-intensive. Works over InfiniBand.
- Pipeline bubbles: With P stages and M micro-batches, bubble fraction ≈ (P-1)/M. If P=16 and M=32, bubble = 47% — nearly half the time, some GPUs are idle. Increasing M reduces the bubble but also means smaller effective batch per micro-batch. The 1F1B schedule reduces bubble to warmup and cooldown phases.
- In practice: combine both. TP=8 within each 8-GPU server (NVLink). PP=16 across servers (InfiniBand). This gives 128 GPUs per pipeline replica, then add DP for more replicas.

### 3. "Compare AllReduce, AllGather, and ReduceScatter. Which communication primitive dominates in each parallelism strategy? How does ring AllReduce achieve bandwidth-optimal communication?"

**A strong answer touches on:**
- Data parallelism (DDP): AllReduce dominates — average gradients across all GPUs after each backward pass. Volume: 2 × model_size (each GPU sends and receives the full gradient once).
- FSDP/ZeRO-3: AllGather (gather full layer parameters before forward/backward computation) + ReduceScatter (reduce gradients and scatter shards). Together they replace AllReduce but happen per-layer.
- Tensor parallelism: AllReduce within the TP group, 2× per transformer layer. Small messages but very frequent.
- Pipeline parallelism: Point-to-point (Send/Recv). Not a collective — just activations from stage i to stage i+1.
- Ring AllReduce: arrange N GPUs in a ring. Phase 1 (ReduceScatter): each GPU sends 1/N of its data to the next, accumulating reductions. After N-1 rounds, each GPU has 1/N of the fully reduced result. Phase 2 (AllGather): each GPU sends its reduced shard around the ring. After N-1 rounds, all GPUs have the complete result. Total data per GPU: 2 × (N-1)/N × data_size. For large N, this is ~2 × data_size, independent of N — bandwidth-optimal.

### 4. "A 2,048-GPU training run fails once every 3 hours on average. Each restart from checkpoint takes 15 minutes. If checkpoints are saved every 30 minutes, what percentage of training time is lost to failures? How would you improve this?"

**A strong answer touches on:**
- Failure every 3 hours with 15-minute restart means every 3 hours, you lose (a) the restart time (15 min) and (b) the work since last checkpoint (on average, 15 min — half of the 30-minute checkpoint interval). Total lost per failure: ~30 min every 3 hours = ~17% of training time lost.
- For a 54-day training run: 54 × 0.17 = ~9 days of lost training time.
- Improvements: (1) More frequent checkpoints — every 10 minutes reduces average lost work to 5 min, but increases I/O overhead. (2) Asynchronous checkpointing — save checkpoint to local SSD while training continues, then async copy to distributed storage. Training doesn't pause. (3) Elastic training — when a GPU fails, redistribute work to remaining GPUs rather than restarting the full job. (4) Hot spare GPUs — pre-configured servers ready to replace failures in seconds, not minutes. (5) In-memory checkpointing — save checkpoints to other GPUs' memory or NVMe, faster than distributed filesystem.
- Meta Llama 3.1: they reported automated failure detection and restart. Their effective training efficiency was ~90%+ (failures + restarts consumed <10% of total wall-clock time, thanks to fast restart and relatively frequent checkpointing).

### 5. "FSDP materializes full layer parameters via AllGather before each layer's computation, then frees them. How is this analogous to virtual memory demand paging? What's the 'TLB miss' equivalent?"

**A strong answer touches on:**
- Analogy: In OS virtual memory, pages are brought into physical memory on demand (page fault triggers page-in) and evicted when memory is needed. In FSDP, layer parameters are brought into GPU memory via AllGather on demand (when that layer is computed) and freed afterward.
- The "pages" are parameter shards for each layer. The "physical memory" is GPU HBM. The "swap space" is the parameter shards distributed across other GPUs' memory.
- The "TLB miss / page fault" equivalent is the AllGather operation — it's the cost of materializing parameters that aren't currently in local memory. Like a page fault has a latency cost (disk access), AllGather has a latency cost (network access to other GPUs).
- Prefetching: Just as the OS prefetches pages that are likely to be accessed soon (sequential prefetch), FSDP prefetches parameters for the next layer while the current layer is computing. This hides the AllGather latency behind computation, analogous to how hardware prefetch hides memory latency.
- The key difference: page faults are unexpected and expensive. FSDP's AllGathers are predictable (model architecture is known) and can be perfectly scheduled. This makes FSDP's "paging" much more efficient than OS demand paging.

## Textbook References

### Primary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 5: Replication (data parallelism as a form of state machine replication — every GPU replica applies the same averaged gradient update)
  - Chapter 6: Partitioning (tensor parallelism as horizontal partitioning of weight matrices; pipeline parallelism as vertical partitioning of the model graph)
  - Chapter 10: Batch Processing (training as a batch processing workload; data pipeline as MapReduce input processing)

- **Efficient Deep Learning** — Menghani (O'Reilly, 2024)
  - Part III: Systems Optimization (parallelism strategies, communication patterns, distributed training)
  - Chapter 8: Distributed Training (data, tensor, pipeline parallelism; ZeRO/FSDP)
  - Chapter 9: Mixed Precision Training (FP16, BF16, FP8, loss scaling)

- **OSTEP** (Operating Systems: Three Easy Pieces) — Arpaci-Dusseau
  - Chapter 23: Virtual Memory (demand paging — the same concept behind FSDP's AllGather-then-free pattern; parameters are "paged in" on demand and released after use)

### Key Papers
- **"ZeRO: Memory Optimizations Toward Training Trillion Parameter Models"** — Rajbhandari et al. (Microsoft, 2020). The ZeRO paper introducing progressive optimizer state, gradient, and parameter partitioning.
- **"Megatron-LM: Training Multi-Billion Parameter Language Models Using Model Parallelism"** — Shoeybi et al. (NVIDIA, 2020). Tensor parallelism for transformer models.
- **"GPipe: Efficient Training of Giant Neural Networks using Pipeline Parallelism"** — Huang et al. (Google, 2019). Pipeline parallelism with micro-batching.
- **"PyTorch FSDP: Experiences on Scaling Fully Sharded Data Parallel"** — Zhao et al. (Meta, 2023). Production experience with FSDP at Meta scale.

### Recommended Blog Posts
- **Meta Engineering** — "How Meta trains large language models at scale" (Llama 3 training infrastructure)
- **Microsoft DeepSpeed Blog** — "ZeRO & DeepSpeed: New system optimizations enable training models with over 100 billion parameters" (ZeRO paper explanation)
- **PyTorch Blog** — "Getting Started with Fully Sharded Data Parallel (FSDP)" (FSDP usage and internals)
- **NVIDIA Developer Blog** — "Megatron-LM: Training Billion-Parameter Language Models Using GPU Model Parallelism" (tensor parallelism)
- **Lilian Weng** — "How to Train Really Large Models on Many GPUs" (comprehensive parallelism overview)
- **Google Research Blog** — "Pathways: Asynchronous Distributed Dataflow for ML" (Google's training orchestration)
- **EleutherAI** — "Transformers Math 101" (calculating memory requirements for training)

## Exercises

No implementation exercises for this subtopic. Training infrastructure builds conceptual understanding of parallelism strategies, memory optimization, and fault tolerance — these concepts are essential background for reasoning about capacity planning in [[../03_inference_serving/inference_serving|Inference Serving]] (where the same parallelism patterns reappear for multi-GPU inference) and for system design discussions involving large-scale ML infrastructure.

**System design connection**: "You're designing the training infrastructure for a 100B parameter model. How would you configure parallelism?" is a staff-level system design question. It requires understanding ZeRO-3 memory calculations, the NVLink vs InfiniBand bandwidth hierarchy, pipeline bubble fractions, and checkpointing trade-offs — all covered in this subtopic. The deep-dive questions above are your practice problems.
