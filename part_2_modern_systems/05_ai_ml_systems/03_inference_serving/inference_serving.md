# Inference Serving

## What Is It?

Inference serving is the systems problem of taking a trained model and making it available to answer requests — quickly, cheaply, and at scale. Training a model is a one-time cost measured in weeks and millions of dollars. Serving it is an ongoing cost measured in tokens per second per GPU per dollar, sustained 24/7 for millions of users. The engineering challenge is fundamentally different: training optimizes for throughput (process as many training samples as possible); serving optimizes simultaneously for latency (time-to-first-token, inter-token latency), throughput (total tokens per second across all requests), and cost (dollars per million tokens).

What makes LLM inference serving uniquely challenging — and uniquely interesting — is the **autoregressive decode loop**. Unlike a classification model that runs a single forward pass and returns a label, an LLM generates tokens one at a time, each dependent on all previous tokens. This creates a workload that is **memory-bandwidth-bound** during token generation: every decode step reads the entire model's weights and the accumulated KV-cache from GPU memory, but only produces a single token's worth of computation. The GPU's enormous compute capacity sits >99% idle, waiting for data to arrive from memory.

This single constraint — decode is memory-bandwidth-bound — drives virtually every optimization in LLM serving:
- **KV-cache management** (PagedAttention) prevents memory waste so you can fit more concurrent requests
- **Continuous batching** amortizes weight reads across multiple requests, increasing arithmetic intensity
- **Quantization** shrinks the bytes that must be read per token, nearly linearly improving throughput
- **Speculative decoding** generates multiple tokens per weight read via draft-then-verify
- **Disaggregated prefill/decode** puts each phase on hardware optimized for its bottleneck

This module is the crown jewel of the AI/ML systems section. If you understand why decode is bandwidth-bound, how PagedAttention applies virtual memory to KV-cache, and why continuous batching was a breakthrough — you can reason about inference platform design at companies like Anthropic, OpenAI, Modal, Baseten, and any team serving models in production.

## How It Works

### The Inference Pipeline

An LLM inference request flows through four stages:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "LLM Inference Pipeline"
        TOK["1. Tokenize<br/>Text → Token IDs<br/>(CPU, fast)"]
        PRE["2. Prefill<br/>Process entire prompt<br/>Generate KV-cache<br/>(GPU, compute-bound)"]
        DEC["3. Decode<br/>Generate tokens<br/>one at a time<br/>(GPU, bandwidth-bound)"]
        DETOK["4. Detokenize<br/>Token IDs → Text<br/>(CPU, fast)"]
    end

    TOK -->|"token IDs<br/>[prompt_len]"| PRE
    PRE -->|"KV-cache +<br/>first token"| DEC
    DEC -->|"output<br/>token IDs"| DETOK

    style PRE fill:#bf616a,color:#eceff4
    style DEC fill:#d08770,color:#eceff4
```

```
The Four Stages — Detailed:

1. TOKENIZE (CPU, microseconds)
   ─────────────────────────────
   Convert raw text into token IDs using the model's tokenizer (BPE, SentencePiece).
   "The cat sat on the mat" → [464, 3857, 3290, 319, 278, 1775]

   Fast, CPU-bound, not a bottleneck. But tokenizer choice affects model quality
   and sequence length — a better tokenizer produces fewer tokens for the same
   text, saving KV-cache memory and decode time.

2. PREFILL (GPU, compute-bound, milliseconds to seconds)
   ──────────────────────────────────────────────────────
   Process the ENTIRE input prompt in one forward pass.
   - Feed all input tokens through the model simultaneously
   - Compute attention across all input tokens (self-attention is parallelizable)
   - Generate the KV-cache: key and value vectors for every token at every layer
   - Output: the first generated token + populated KV-cache

   This is compute-bound because we process seq_len tokens at once:
   - FLOPS: 2 × seq_len × hidden_dim² per layer (many tokens worth of work)
   - Bytes: 2 × hidden_dim² × bytes_per_element per layer (same weights regardless of seq_len)
   - Arithmetic intensity: proportional to seq_len → high for long prompts

   A 2000-token prompt on a 70B model:
   - FLOPS ≈ 2 × 2000 × 8192² × 80 layers ≈ 21.5 TFLOPS
   - Time on H100 (990 TFLOPS): ~22 ms (compute-limited)
   - This is the time-to-first-token (TTFT) — critical for user experience

3. DECODE (GPU, memory-bandwidth-bound, milliseconds per token)
   ──────────────────────────────────────────────────────────────
   Generate output tokens ONE AT A TIME, autoregressively.
   Each step:
   - Feed the most recently generated token through the model
   - Attend to ALL previous tokens via the KV-cache
   - Produce probability distribution over vocabulary
   - Sample the next token

   This is bandwidth-bound because we process only 1 token at a time:
   - FLOPS: 2 × 1 × hidden_dim² per layer (tiny computation)
   - Bytes: model weights + KV-cache (enormous reads from HBM)
   - Arithmetic intensity: ~1-2 FLOPS/byte → far below the ridge point

   Continues until: EOS token, max length, or stop sequence.

4. DETOKENIZE (CPU, microseconds)
   ────────────────────────────────
   Convert output token IDs back to text.
   [464, 3857] → "The cat"
   For streaming: detokenize each token as it's generated.
   Complications: some tokenizers require multiple tokens to produce a complete
   character (e.g., UTF-8 multi-byte characters split across tokens).
```

### Why Decode Is Memory-Bandwidth-Bound

This is the single most important concept in LLM inference. Let's work through the math:

```
Memory-Bandwidth Analysis for Decode (70B model, FP16, batch=1):

  For EACH token generated, the GPU must:

  1. Read model weights from HBM:
     - 70B parameters × 2 bytes (FP16) = 140 GB
     - These weights are read once per token, used for one matrix multiply per layer

  2. Read KV-cache from HBM:
     - At sequence position t, the KV-cache contains t key-value pairs per layer
     - Size = 2 × num_layers × num_heads × head_dim × t × 2 bytes
     - For Llama 70B (80 layers, 64 heads, 128 dim) at t=2000:
       2 × 80 × 64 × 128 × 2000 × 2 bytes = 5.24 GB
     - This grows linearly with sequence length

  3. Perform computation:
     - Per layer: 2 × 1 × 8192 × 8192 = 134M FLOPS (attention projection)
     - 80 layers: ~10.7 GFLOPS total
     - Plus attention against KV-cache: ~2 × 80 × 64 × 128 × 2000 = 2.6 GFLOPS
     - Total: ~13 GFLOPS per decode step

  Summary per decode step:
  ┌──────────────────────────────────────────────────────────┐
  │ Bytes read from HBM:   140 GB (weights) + 5.24 GB (KV)  │
  │                        = ~145 GB                          │
  │                                                          │
  │ FLOPS performed:       ~13 GFLOPS                        │
  │                                                          │
  │ Arithmetic intensity:  13 GFLOPS / 145 GB                │
  │                        = 0.09 FLOPS/byte                  │
  │                                                          │
  │ H100 ridge point:      295 FLOPS/byte                    │
  │                                                          │
  │ You are 3,000× below the ridge point.                    │
  │ The GPU's 990 TFLOPS of compute is >99.99% idle.         │
  └──────────────────────────────────────────────────────────┘

  On H100 (3.35 TB/s bandwidth):
  Time per decode step = 145 GB / 3.35 TB/s ≈ 43 ms
  Decode throughput = 1 / 0.043 ≈ 23 tokens/sec (batch=1)

  You could have a GPU with 10× the TFLOPS and it would barely matter.
  The ONLY way to go faster is:
  1. Read fewer bytes (quantization: INT8 → 70 GB weights → ~21 ms → ~47 tok/s)
  2. Get more work per byte read (batching: batch=8 → 8 tokens per weight read)
  3. Use memory with higher bandwidth (H200: 4.8 TB/s → ~30 ms → ~33 tok/s)
  4. Read weights fewer times per output token (speculative decoding)
```

### KV-Cache Mechanics

The KV-cache stores the intermediate key and value tensors from self-attention, allowing each decode step to attend to all previous tokens without recomputing them:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "KV-Cache During Decode"
        subgraph "Layer 1"
            K1["Keys: [t × num_heads × head_dim]<br/>One K vector per past token"]
            V1["Values: [t × num_heads × head_dim]<br/>One V vector per past token"]
        end
        subgraph "Layer 2"
            K2["Keys: [t × num_heads × head_dim]"]
            V2["Values: [t × num_heads × head_dim]"]
        end
        subgraph "Layer N"
            KN["Keys: [t × num_heads × head_dim]"]
            VN["Values: [t × num_heads × head_dim]"]
        end
    end

    NEW["New token embedding"] --> K1
    NEW --> K2
    NEW --> KN
    K1 --> ATT1["Attention output<br/>Q_new · K_all → scores<br/>scores · V_all → output"]
    V1 --> ATT1
```

```
KV-Cache Memory Formula:

  KV-cache per request = 2 × num_layers × num_kv_heads × head_dim × seq_len × bytes_per_element

  Where:
  - 2: one for keys, one for values
  - num_layers: number of transformer layers
  - num_kv_heads: number of key-value heads (may differ from query heads with GQA)
  - head_dim: dimension per attention head (typically 128)
  - seq_len: current sequence length (grows during decode)
  - bytes_per_element: 2 for FP16, 1 for INT8

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Example Models:

  ┌──────────────────┬────────┬────────┬──────────┬──────────────────────────┐
  │ Model            │ Layers │KV Heads│ Head Dim │ KV-cache per token (FP16)│
  ├──────────────────┼────────┼────────┼──────────┼──────────────────────────┤
  │ Llama 3.1 8B     │ 32     │ 8 (GQA)│ 128      │ 2×32×8×128×2 = 128 KB   │
  │ Llama 3.1 70B    │ 80     │ 8 (GQA)│ 128      │ 2×80×8×128×2 = 320 KB   │
  │ Llama 3.1 405B   │ 126    │ 8 (GQA)│ 128      │ 2×126×8×128×2 = 504 KB  │
  │ GPT-4 class (est)│ 120    │ 128*   │ 128      │ 2×120×128×128×2 ≈ 7.5MB │
  └──────────────────┴────────┴────────┴──────────┴──────────────────────────┘
  * Models without GQA (Grouped Query Attention) use more KV heads

  GQA (Grouped Query Attention) is critical for inference:
  Llama 70B uses 64 query heads but only 8 KV heads.
  This reduces KV-cache size by 8× vs using 64 KV heads.
  KV-cache per request at 4K tokens (Llama 70B, FP16):
    320 KB/token × 4096 tokens = 1.28 GB per request
  Without GQA (64 KV heads):
    2×80×64×128×4096×2 = 10.24 GB per request — 8× more!

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  GPU Memory Budget (serving Llama 70B INT8 on 2× H100):

  ┌──────────────────────────────────────────────────────┐
  │ Total GPU memory: 2 × 80 GB = 160 GB                 │
  │                                                      │
  │ Model weights (INT8): 70 GB (35 GB per GPU with TP=2)│
  │ Framework overhead:   ~4 GB                           │
  │ Available for KV-cache: 160 - 70 - 4 = 86 GB         │
  │                                                      │
  │ KV-cache per request (4K context, FP16): 1.28 GB      │
  │ Max concurrent requests: 86 / 1.28 ≈ 67 requests     │
  │                                                      │
  │ But with pre-allocated contiguous memory (no paging): │
  │ Each request pre-allocates for max_seq_len (e.g. 8K)  │
  │ KV-cache per request (8K pre-alloc): 2.56 GB          │
  │ Max concurrent requests: 86 / 2.56 ≈ 33 requests     │
  │                                                      │
  │ With PagedAttention (allocate only what's needed):    │
  │ Average actual usage: 4K tokens → 1.28 GB             │
  │ Max concurrent requests: 86 / 1.28 ≈ 67 requests     │
  │ PagedAttention doubles effective batch size!           │
  └──────────────────────────────────────────────────────┘
```

### PagedAttention and vLLM: Virtual Memory for KV-Cache

PagedAttention is the key innovation from the vLLM paper (UC Berkeley, 2023). It applies operating system virtual memory concepts — specifically paging — to manage KV-cache memory on GPUs.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Traditional KV-Cache Allocation (Contiguous)"
        subgraph "GPU Memory"
            R1_T["Request 1: pre-allocated for max_seq_len<br/>[██████████░░░░░░░░░░░░░░]<br/>Used: 40%  Wasted: 60%"]
            R2_T["Request 2: pre-allocated for max_seq_len<br/>[████████████████░░░░░░░░]<br/>Used: 67%  Wasted: 33%"]
            R3_T["Request 3: REJECTED — no contiguous block<br/>Even though total free memory is sufficient!"]
        end
    end

    subgraph "PagedAttention (Non-Contiguous Pages)"
        subgraph "GPU Memory (same total)"
            BLOCKS["Physical blocks (pages):<br/>[R1][R2][R1][R2][R2][R1][R3][R3][R2][R3][ ][ ]<br/>No wasted space. No fragmentation."]
        end
        subgraph "Block Table (Page Table)"
            BT1["Request 1 → blocks [0, 2, 5]"]
            BT2["Request 2 → blocks [1, 3, 4, 8]"]
            BT3["Request 3 → blocks [6, 7, 9]"]
        end
        BT1 --> BLOCKS
        BT2 --> BLOCKS
        BT3 --> BLOCKS
    end
```

```
PagedAttention — The Virtual Memory Analogy:

  OS Virtual Memory              PagedAttention (vLLM)
  ═══════════════════            ═══════════════════════
  Virtual address space    ←→    Logical KV-cache (per request)
  Physical memory (RAM)    ←→    GPU HBM
  Page (4 KB)              ←→    Block (fixed number of KV slots, e.g., 16 tokens)
  Page table               ←→    Block table (maps logical blocks → physical blocks)
  Page fault               ←→    Block allocation (allocate new block when needed)
  Memory fragmentation     ←→    KV-cache fragmentation (solved by paging)
  Copy-on-write            ←→    KV-cache sharing (beam search, parallel sampling)
  Demand paging            ←→    Allocate blocks only as sequence grows

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  How PagedAttention Works:

  1. GPU memory is divided into fixed-size PHYSICAL BLOCKS.
     Each block stores KV vectors for a fixed number of tokens (e.g., 16).
     Block size = 2 × num_layers × num_kv_heads × head_dim × block_tokens × bytes

  2. Each request has a BLOCK TABLE (analogous to a page table).
     Maps logical block index → physical block address.
     Request doesn't need contiguous memory.

  3. When a request generates new tokens and fills its current block:
     - Allocate a new physical block from the free list
     - Add mapping to the block table
     - No copying, no reallocation, no fragmentation

  4. When a request completes:
     - Return all its physical blocks to the free list
     - Immediate reuse by other requests

  Example — Two requests sharing GPU memory:

  Block table for Request A (3 tokens so far):
    Logical Block 0 → Physical Block 7  [tokens 0-15, 3 occupied]

  Block table for Request B (40 tokens so far):
    Logical Block 0 → Physical Block 2  [tokens 0-15, full]
    Logical Block 1 → Physical Block 5  [tokens 16-31, full]
    Logical Block 2 → Physical Block 11 [tokens 32-47, 8 occupied]

  GPU Memory (physical blocks):
  [ 0: free ][ 1: free ][ 2: Req B ][ 3: free ][ 4: free ][ 5: Req B ]
  [ 6: free ][ 7: Req A ][ 8: free ][ 9: free ][10: free ][11: Req B ]

  No memory wasted on pre-allocation. No fragmentation.
  If Request C arrives, it gets any free block — no need for contiguous space.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Why This Matters — Quantified:

  Without PagedAttention (contiguous pre-allocation):
  - Must allocate max_seq_len per request upfront
  - Average utilization: 20-50% (most requests don't use full context)
  - Internal fragmentation wastes 50-80% of KV-cache memory
  - External fragmentation prevents allocation even with free memory
  - Result: fewer concurrent requests → lower throughput → higher cost

  With PagedAttention:
  - Allocate only what's actually used
  - Near-zero internal fragmentation (<4% waste in the last block)
  - Zero external fragmentation (any free block works)
  - Result: 2-4× more concurrent requests at the same GPU memory
  - The vLLM paper showed 2-4× throughput improvement over HuggingFace TGI

  Cross-reference: Module 01.02 Memory — the same principles that make OS virtual
  memory work (paging eliminates external fragmentation, demand paging avoids
  over-allocation) apply here. PagedAttention IS virtual memory, reimplemented
  for GPU KV-cache instead of CPU RAM.
```

### Batching Strategies

Batching is the primary lever for improving GPU utilization during decode. By processing multiple requests simultaneously, you amortize the cost of reading model weights across multiple tokens:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Static Batching"
        SB_WAIT["Wait for N requests<br/>or timeout"]
        SB_PROC["Process entire batch together<br/>All must finish before<br/>new batch starts"]
        SB_PAD["Problem: shortest request<br/>waits for longest to finish<br/>→ padding waste + high latency"]
        SB_WAIT --> SB_PROC --> SB_PAD
    end

    subgraph "Dynamic Batching"
        DB_QUEUE["Queue incoming requests"]
        DB_FILL["Fill batch as requests arrive<br/>(up to max batch size)"]
        DB_PROC["Process batch<br/>Remove completed requests"]
        DB_QUEUE --> DB_FILL --> DB_PROC
        DB_PROC -->|"batch still<br/>has room"| DB_FILL
    end

    subgraph "Continuous Batching"
        CB_ITER["Per-iteration scheduling"]
        CB_ADD["Add new requests mid-generation<br/>as soon as a slot opens"]
        CB_REM["Remove finished requests immediately<br/>Free their KV-cache blocks"]
        CB_ITER --> CB_ADD --> CB_REM
        CB_REM -->|"next iteration"| CB_ITER
    end

    style SB_PAD fill:#bf616a,color:#eceff4
    style CB_ADD fill:#a3be8c,color:#2e3440
```

```
Batching Strategies — Detailed Comparison:

1. STATIC BATCHING
   ─────────────────
   Collect N requests, process them as a fixed batch.
   All requests in the batch run for the same number of decode steps
   (padded to the longest sequence).

   Time →
   ┌─────────────────────────────────────────┐
   │  Req A: ████████████░░░░░░░░░░░░░ (12 tokens, done, waiting)
   │  Req B: ████████████████████████░ (23 tokens, done, waiting)
   │  Req C: █████████████████████████ (25 tokens, the longest)
   │  Req D: █████████░░░░░░░░░░░░░░░░ (9 tokens, done, waiting)
   └─────────────────────────────────────────┘
              ↑ All wait for Req C to finish before results return
              ↑ GPU processes padding tokens for completed requests (wasted compute)

   Problems:
   - Requests with short outputs wait for the longest request
   - GPU computes padding tokens (wasted FLOPS)
   - New requests must wait for the entire batch to complete
   - High average latency, low GPU utilization

   GPU utilization: ~30-50% (significant padding waste)

2. DYNAMIC BATCHING (token-level batching)
   ─────────────────────────────────────────
   Like static batching but with smarter grouping:
   - Batch requests with similar expected output lengths
   - Remove completed requests from the batch
   - Improved over static but still has batch boundaries

   GPU utilization: ~50-70%

3. CONTINUOUS BATCHING (iteration-level scheduling)
   ──────────────────────────────────────────────────
   The breakthrough: make scheduling decisions at EVERY decode step.

   Time → (each column is one decode iteration)
   ┌──────────────────────────────────────────────────┐
   │  Slot 1: [A][A][A][A][A][✓][D][D][D][D][D][D][✓]│
   │  Slot 2: [B][B][B][B][B][B][B][B][✓][E][E][E][E]│
   │  Slot 3: [C][C][C][C][C][C][C][C][C][C][C][C][✓]│
   └──────────────────────────────────────────────────┘
              ↑ Request A finishes after 5 tokens
                ↑ Request D immediately takes A's slot — no waiting!
                            ↑ Request B finishes, E takes its slot

   Key properties:
   - New requests enter the batch as soon as a slot opens (no waiting!)
   - Finished requests leave immediately (no padding waste)
   - GPU is always doing useful work (high utilization)
   - Each request gets its result as soon as it's done (low latency)

   GPU utilization: ~85-95%

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Why continuous batching was transformative:

  Anyscale benchmark showed continuous batching achieved 23× higher throughput
  than static batching on the same hardware for a realistic workload with
  mixed-length requests.

  The insight: in static batching, GPU utilization drops as requests finish at
  different times. With continuous batching, the GPU is always working on a full
  batch of active requests. The batch composition changes every iteration, but
  the batch SIZE stays near the maximum.

  Continuous batching + PagedAttention = the foundation of modern LLM serving.
  vLLM, TGI, TensorRT-LLM, and SGLang all implement continuous batching.
```

### Disaggregated Prefill and Decode

A major production pattern: **separate the prefill and decode phases onto different hardware with different runtimes**.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    REQ["Incoming<br/>Request"] --> ROUTER["Router"]

    subgraph "Prefill Pool (Compute-Optimized)"
        P1["Prefill Worker 1<br/>High TFLOPS GPU"]
        P2["Prefill Worker 2<br/>High TFLOPS GPU"]
    end

    subgraph "Decode Pool (Bandwidth-Optimized)"
        D1["Decode Worker 1<br/>High Bandwidth GPU"]
        D2["Decode Worker 2<br/>High Bandwidth GPU"]
        D3["Decode Worker 3<br/>High Bandwidth GPU"]
    end

    ROUTER -->|"prompt"| P1
    ROUTER -->|"prompt"| P2
    P1 -->|"KV-cache<br/>transfer"| D1
    P1 -->|"KV-cache<br/>transfer"| D2
    P2 -->|"KV-cache<br/>transfer"| D3
    D1 -->|"tokens"| RESP["Streaming<br/>Response"]
    D2 -->|"tokens"| RESP
    D3 -->|"tokens"| RESP
```

```
Why Disaggregate Prefill and Decode:

  Prefill and decode have fundamentally different hardware requirements:

  ┌────────────────────┬────────────────────────┬────────────────────────┐
  │                    │ Prefill                │ Decode                 │
  ├────────────────────┼────────────────────────┼────────────────────────┤
  │ Bottleneck         │ Compute (TFLOPS)       │ Memory bandwidth (TB/s)│
  │ Batch size needed  │ 1 is fine (parallelism │ Large (amortize weight │
  │                    │ comes from seq_len)    │ reads across requests) │
  │ Memory per request │ Small (weights only,   │ Large (weights + KV    │
  │                    │ KV-cache is output)    │ cache for all requests)│
  │ Latency target     │ Low TTFT               │ Low inter-token latency│
  │ Ideal hardware     │ High compute GPU       │ High bandwidth, high   │
  │                    │ (H100 > A100)          │ memory capacity GPU    │
  │                    │                        │ (H200 > H100 > A100)  │
  └────────────────────┴────────────────────────┴────────────────────────┘

  The problem with running both on the same GPU:
  - A long prefill blocks decode for existing requests (causes inter-token
    latency spikes — "stalls")
  - Prefill and decode compete for GPU memory (KV-cache vs compute workspace)
  - Hardware can't be independently optimized for each phase

  Disaggregated architecture:
  1. Request arrives → routed to prefill pool
  2. Prefill worker processes the prompt, generates KV-cache
  3. KV-cache transferred to a decode worker (via high-speed interconnect)
  4. Decode worker generates tokens, streaming back to client
  5. When request completes, decode worker frees KV-cache blocks

  The KV-cache transfer is the handoff cost:
  - For Llama 70B at 4K context: ~1.28 GB of KV-cache to transfer
  - Over NVLink (900 GB/s): ~1.4 ms
  - Over InfiniBand (50 GB/s): ~26 ms
  - This handoff latency must be acceptable vs TTFT budget

  Companies using disaggregated serving:
  - Baseten: documented disaggregated prefill/decode in their inference stack
  - Anthropic: serves Claude across different hardware with phase-specific optimization
  - Together.ai: pioneered disaggregated serving research
  - DeepSeek: documented prefill/decode disaggregation in their V3 technical report
```

### Speculative Decoding

Speculative decoding addresses the bandwidth bottleneck by generating multiple tokens per forward pass of the large model:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Speculative Decoding (Draft-Target)"
        DRAFT["Draft Model (small, fast)<br/>Generate K candidate tokens<br/>e.g., 'The cat sat on the'"]
        VERIFY["Target Model (large, accurate)<br/>Verify all K tokens in ONE<br/>forward pass (parallel)"]
        ACCEPT["Accept/Reject<br/>Accept first N correct tokens<br/>Resample from target for<br/>first rejected position"]
    end

    DRAFT -->|"K candidates"| VERIFY
    VERIFY -->|"verified tokens"| ACCEPT
    ACCEPT -->|"accepted 4 of 5<br/>→ 4 tokens for cost of<br/>1 target forward pass"| OUTPUT["Output<br/>Tokens"]
    ACCEPT -->|"continue from<br/>last accepted"| DRAFT
```

```
Speculative Decoding — How It Works:

  Standard autoregressive decode:
  - Generate 1 token per forward pass of the large model
  - 1 weight read → 1 token output

  Speculative decoding:
  - Draft model (e.g., 1B params) generates K candidates very quickly
  - Target model (e.g., 70B params) verifies all K candidates in 1 forward pass
  - Accept the first N tokens that match the target model's distribution
  - If all K are accepted: K tokens for the cost of 1 target forward pass
  - If some rejected: still get N accepted tokens + 1 resampled token

  Step by step:
  1. Draft model generates: ["The", "cat", "sat", "on", "a"]  (K=5)
  2. Target model processes all 5 tokens in parallel (1 forward pass)
  3. Target model outputs probabilities for each position
  4. Compare: target agrees with "The", "cat", "sat", "on" but disagrees with "a"
     (target would have said "the")
  5. Accept 4 tokens, resample position 5 → "the"
  6. Output: ["The", "cat", "sat", "on", "the"] — 5 tokens from 1 target pass!

  Why verification is "free":
  - Verification uses the SAME computation as prefill: process K tokens in parallel
  - Prefill is compute-bound, not bandwidth-bound
  - So verifying K tokens takes roughly the same time as generating 1 token
  - Net effect: up to K× speedup (in practice, 2-3× typical)

  Acceptance rate depends on how well the draft model approximates the target:
  - Draft model matches target well → high acceptance (80-90%)
  - Draft model is too small/different → low acceptance (50-60%)
  - Temperature matters: greedy decoding has higher acceptance than high-temperature

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Speculation Strategies:

  1. DRAFT-TARGET (standard speculative decoding):
     - Separate small model as the draft
     - Draft model: ~1-7B params, target model: ~70B+
     - Requires loading both models on GPU → memory overhead
     - Best when: draft model is well-aligned to target's domain

  2. MEDUSA (parallel draft heads):
     - Multiple small prediction heads attached to the target model itself
     - Each head predicts a future token position in parallel
     - No separate draft model needed (memory efficient)
     - Head k predicts token at position t+k given the hidden state at t
     - Tree-based verification: explore multiple candidate sequences

  3. EAGLE (self-speculation):
     - Uses the target model's own hidden states to predict future tokens
     - Lightweight feature-based prediction on top of the target model
     - Higher acceptance rate than Medusa (more context-aware)
     - Requires fine-tuning the speculation head

  4. LOOKAHEAD DECODING:
     - Uses n-gram patterns from the generation so far
     - No additional model or heads needed
     - Works best for repetitive or structured output (code, JSON)

  The best strategy depends on:
  - Memory constraints (can you fit a draft model alongside the target?)
  - Workload type (code vs conversation vs structured output)
  - Acceptable latency overhead (draft model inference adds latency if not overlapped)
  - Model architecture (some architectures are more speculation-friendly)
```

### Quantization Trade-offs

Quantization reduces the precision of model weights, directly reducing the bytes that must be read from memory per decode step:

```
Quantization — Precision Formats and Their Impact:

  ┌──────────┬───────┬────────────────┬──────────────────┬────────────────────┐
  │ Format   │ Bytes │ Model Size     │ Decode Throughput│ Quality Impact     │
  │          │/param │ (70B model)    │ (rel. to FP16)   │                    │
  ├──────────┼───────┼────────────────┼──────────────────┼────────────────────┤
  │ FP32     │ 4     │ 280 GB         │ 0.5×             │ Baseline (training)│
  │ FP16     │ 2     │ 140 GB         │ 1.0× (baseline)  │ Negligible loss    │
  │ BF16     │ 2     │ 140 GB         │ 1.0×             │ Negligible loss    │
  │ INT8     │ 1     │ 70 GB          │ ~2.0×            │ <1% loss typically │
  │ FP8      │ 1     │ 70 GB          │ ~2.0×            │ <1% loss           │
  │ INT4     │ 0.5   │ 35 GB          │ ~3.5-4.0×        │ 1-5% loss, varies  │
  │ INT3/NF4 │ ~0.4  │ ~28 GB         │ ~4-5×            │ Noticeable on some │
  │          │       │                │                  │ tasks              │
  └──────────┴───────┴────────────────┴──────────────────┴────────────────────┘

  Why throughput scales nearly linearly with quantization:
  - Decode is bandwidth-bound: time ≈ model_bytes / bandwidth
  - INT8 = half the bytes → half the time → 2× throughput
  - The compute savings are a bonus (INT8 Tensor Cores are 2× faster)
    but compute was already not the bottleneck

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Quantization Methods:

  POST-TRAINING QUANTIZATION (PTQ):
  - GPTQ: weight-only quantization using layer-wise reconstruction
    - Quantizes weights to INT4/INT8 after training
    - Uses calibration data to minimize quantization error
    - Fast to apply, widely supported
  - AWQ (Activation-Aware Weight Quantization):
    - Preserves "salient" weight channels (those with large activation magnitudes)
    - Better quality than naive round-to-nearest at INT4
    - Used by vLLM, TensorRT-LLM
  - SmoothQuant:
    - Smooths the activation distribution to make quantization easier
    - Allows INT8 for both weights AND activations (vs weight-only)
    - Better for prefill (activation quantization matters for compute-bound phase)

  WEIGHT-ONLY vs WEIGHT-AND-ACTIVATION:
  - Weight-only (GPTQ, AWQ): quantize weights, keep activations in FP16
    - Simpler, fewer accuracy issues
    - Helps decode (bandwidth-bound, reading weights is the bottleneck)
    - Doesn't help prefill as much (compute-bound, activation precision matters)
  - Weight-and-activation (SmoothQuant, FP8): quantize both
    - Harder to maintain quality (activations have outliers)
    - Helps both prefill and decode
    - H100 Tensor Cores support FP8 natively

  GGUF/GGML (llama.cpp format):
  - Mixed-precision: different quantization per layer
  - Important layers (first, last) at higher precision
  - Middle layers at lower precision
  - Supports CPU + GPU hybrid inference
  - Popular for local/edge deployment
```

### KV-Cache-Aware and LoRA-Aware Routing

Beyond basic load balancing, production inference platforms implement **intelligent request routing** that considers the state of each serving instance:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    REQ["Request:<br/>system_prompt='You are a coding assistant...'<br/>adapter=lora_code_v2"]
    ROUTER["Intelligent Router"]

    subgraph "GPU Pool"
        G1["GPU 1<br/>KV-cache: has 'coding assistant' prefix<br/>LoRA: code_v2 loaded"]
        G2["GPU 2<br/>KV-cache: has 'customer support' prefix<br/>LoRA: support_v1 loaded"]
        G3["GPU 3<br/>KV-cache: empty<br/>LoRA: none loaded"]
    end

    REQ --> ROUTER
    ROUTER -->|"Route to GPU 1:<br/>KV-cache hit + LoRA loaded<br/>= skip prefill + no cold load"| G1
    ROUTER -.->|"Fallback GPU 3:<br/>Full prefill + load LoRA"| G3

    style G1 fill:#a3be8c,color:#2e3440
    style G3 fill:#bf616a,color:#eceff4
```

```
Intelligent Routing Strategies:

1. KV-CACHE-AWARE ROUTING:
   ─────────────────────────
   Many requests share the same system prompt (e.g., "You are Claude, an AI
   assistant made by Anthropic..."). If a server already has this prefix in its
   KV-cache, routing the request there skips the prefill for the shared prefix.

   Savings: for a 2000-token system prompt on a 70B model:
   - Prefill time for 2000 tokens: ~20-50 ms (depending on GPU)
   - With KV-cache hit: ~0 ms (just process the user message)
   - At 1000 requests/sec, that's 20-50 seconds of GPU time saved per second

   Implementation:
   - Hash the system prompt → use as routing key
   - Maintain a registry of which servers have which prefix cached
   - Route requests with matching prefix to those servers
   - Fall back to least-loaded server if no cache hit

   This is the LLM equivalent of HTTP cache routing (send requests for
   the same content to the same cache server). Cross-reference:
   Building Blocks → 01_load_balancing.md (consistent hashing for affinity).

2. LoRA-AWARE ROUTING:
   ──────────────────────
   LoRA (Low-Rank Adaptation) adapters customize a base model for specific tasks.
   Loading a LoRA adapter takes time (100ms-seconds depending on adapter size).
   If a server already has the needed adapter loaded, route there.

   Implementation:
   - Each server reports which LoRA adapters are currently loaded
   - Router maintains an adapter → server mapping
   - Route to a server with the adapter already warm
   - If no server has it, pick the server with the most free memory to load it

   Baseten uses this pattern for multi-tenant model serving:
   - Base model loaded on all GPUs
   - Different customers have different LoRA adapters
   - Router ensures customer requests hit GPUs with their adapter loaded

3. GEO-AWARE ROUTING:
   ─────────────────────
   Route to geographically proximate GPUs to minimize network latency.
   A user in Tokyo shouldn't have their request processed in Virginia.

   For streaming responses (common in LLM serving):
   - Each token adds network latency
   - 500 tokens × 100ms network RTT = 50 seconds of added latency
   - Routing to a nearby GPU reduces per-token network overhead

4. LOAD-AWARE ROUTING:
   ──────────────────────
   Route based on current GPU utilization:
   - Queue depth (how many requests are waiting)
   - KV-cache utilization (how much memory is available for new requests)
   - Current batch size (can we fit another request?)
   Prefer servers with low queue depth and available KV-cache memory.
```

### Model Serving Frameworks

```
Model Serving Framework Comparison:

  ┌──────────────────┬──────────────────────────────────────────────────┐
  │ Framework        │ Key Features                                     │
  ├──────────────────┼──────────────────────────────────────────────────┤
  │ vLLM             │ • PagedAttention (the original implementation)   │
  │ (UC Berkeley)    │ • Continuous batching                            │
  │                  │ • Tensor parallelism for multi-GPU               │
  │                  │ • OpenAI-compatible API server                   │
  │                  │ • Broad model support (Llama, Mistral, etc.)     │
  │                  │ • De facto standard for open-source LLM serving  │
  ├──────────────────┼──────────────────────────────────────────────────┤
  │ TensorRT-LLM     │ • NVIDIA-optimized (TensorRT compiler backend)  │
  │ (NVIDIA)         │ • In-flight batching (continuous batching)       │
  │                  │ • Custom CUDA kernels for maximum performance    │
  │                  │ • FP8 quantization with H100 Tensor Cores       │
  │                  │ • Best raw performance on NVIDIA hardware        │
  │                  │ • More complex setup, less model flexibility     │
  ├──────────────────┼──────────────────────────────────────────────────┤
  │ TGI              │ • Production-focused (Docker, health checks)    │
  │ (Hugging Face)   │ • Continuous batching + flash attention          │
  │                  │ • Token streaming out of the box                 │
  │                  │ • Integrated with HF model hub                   │
  │                  │ • Good for quick deployment, less customizable   │
  ├──────────────────┼──────────────────────────────────────────────────┤
  │ SGLang           │ • Structured generation (JSON, regex constraints)│
  │ (LMSYS)          │ • RadixAttention (tree-based KV-cache sharing)  │
  │                  │ • Compressed FSM for constrained decoding        │
  │                  │ • Frontend language for complex LLM programs     │
  │                  │ • Best for structured output and multi-turn      │
  ├──────────────────┼──────────────────────────────────────────────────┤
  │ llama.cpp        │ • CPU + GPU hybrid inference                     │
  │ (ggerganov)      │ • GGUF quantization format (INT4, INT3, etc.)   │
  │                  │ • Runs on consumer hardware (laptops, phones)    │
  │                  │ • No GPU required (ARM NEON, AVX2 optimized)     │
  │                  │ • Best for edge/local deployment                 │
  └──────────────────┴──────────────────────────────────────────────────┘

  When to use what:
  - Default choice: vLLM (best balance of performance + flexibility)
  - Maximum NVIDIA performance: TensorRT-LLM (if you can handle the complexity)
  - Structured output: SGLang (JSON mode, regex constraints)
  - Edge/local: llama.cpp (consumer hardware, no GPU needed)
  - Quick HF deployment: TGI (Docker + HF hub integration)
```

### Multi-Model Serving and Routing

Production platforms serve multiple models — different sizes, different fine-tunes, different versions — and must route requests intelligently:

```
Multi-Model Serving Patterns:

1. MODEL CASCADING (small → large):
   ──────────────────────────────────
   Try the small model first. If it's not confident, escalate to the large model.

   Request → [7B Model] → confident? → Return response
                ↓ not confident
             [70B Model] → Return response

   Why: 80% of requests might be answerable by the small model at 1/10th the cost.
   Only the hard 20% need the expensive model.
   Net cost: 0.8 × cost_small + 0.2 × (cost_small + cost_large) ≈ 0.24 × cost_large
   That's 76% cost savings if the small model handles 80% of traffic.

   Implementation:
   - Confidence = max probability of the top token, perplexity, or classifier head
   - Threshold tuned on a representative dataset
   - Must be fast: small model inference + routing decision < large model inference

2. A/B TESTING (model versions):
   ────────────────────────────────
   Route a percentage of traffic to a new model version to compare quality.

   Request → [Router: 90/10 split] → 90% → Model v2.0 (current)
                                     → 10% → Model v2.1 (candidate)

   Metrics to compare:
   - Quality (human eval, LLM-as-judge, task-specific metrics)
   - Latency (TTFT, inter-token latency, total generation time)
   - Cost (tokens generated, GPU-seconds consumed)
   - Safety (refusal rates, content filter triggers)

3. TASK-SPECIFIC ROUTING:
   ─────────────────────────
   Route to specialized models based on the task type.

   Request → [Classifier/Router] → Code question → Code-specialized model
                                  → Math question → Math-specialized model
                                  → General → General model

   This is common at companies with multiple fine-tuned models.
   The router itself can be a small classifier or even an LLM.

4. MULTI-TENANT SERVING (LoRA):
   ──────────────────────────────
   Single base model, multiple LoRA adapters for different customers/tasks.

   Base Model (70B) loaded on all GPUs
   ├── Customer A: LoRA adapter α (legal domain)
   ├── Customer B: LoRA adapter β (medical domain)
   └── Customer C: LoRA adapter γ (code generation)

   LoRA adds ~0.1-1% parameters per adapter.
   Multiple adapters can be hot-loaded on the same GPU.
   Batching across adapters is possible (same base model forward pass,
   different LoRA projections applied per-request).
```

### Cost Modeling

```
Cost Modeling for LLM Inference:

  The fundamental metric: $/million tokens

  Calculation:
  ┌──────────────────────────────────────────────────────────────────┐
  │                                                                  │
  │  Cost per million tokens = GPU cost per hour                     │
  │                            ───────────────────                   │
  │                            tokens per hour                       │
  │                            × 1,000,000                           │
  │                                                                  │
  │  tokens per hour = tokens per second × 3600                     │
  │                                                                  │
  │  tokens per second = batch_size × (1 / time_per_decode_step)    │
  │                                                                  │
  └──────────────────────────────────────────────────────────────────┘

  Example: Llama 70B INT8 on 2× H100 ($8/hr total):
  - Decode: ~48 tok/s at batch=1
  - With continuous batching at batch=32: ~1,500 tok/s
  - Tokens per hour: 1,500 × 3600 = 5.4M tokens/hr
  - Cost: $8 / 5.4M × 1M = $1.48 / million output tokens

  Compare to API pricing:
  - OpenAI GPT-4o: $15/M output tokens (as of 2025)
  - Anthropic Claude 3.5 Sonnet: $15/M output tokens
  - Self-hosted at $1.48/M is ~10× cheaper... but:
    - You need the engineering team to operate it
    - GPU procurement and reservation costs
    - Utilization might be <50% (not always at max batch)
    - No SLA from yourself (you are the oncall)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Cost Optimization Levers:

  ┌─────────────────────────┬────────────────────────────────────────┐
  │ Lever                   │ Impact                                 │
  ├─────────────────────────┼────────────────────────────────────────┤
  │ Quantization (FP16→INT8)│ ~2× throughput → ~2× cost reduction   │
  │ Quantization (FP16→INT4)│ ~3.5× throughput → ~3.5× cost savings │
  │ Continuous batching     │ 2-5× throughput vs static batching     │
  │ PagedAttention          │ 2-4× batch size → proportional savings │
  │ Speculative decoding    │ 2-3× decode speed per request         │
  │ Prompt caching (KV)     │ Skip prefill for repeated prefixes     │
  │ Scale-to-zero           │ No GPU cost when no requests           │
  │ Spot/preemptible GPUs   │ 50-70% cost reduction (with risk)     │
  │ Smaller model           │ If quality is acceptable, huge savings │
  │ Model cascading         │ 50-80% cost reduction with routing     │
  └─────────────────────────┴────────────────────────────────────────┘

  The break-even analysis for self-hosting vs API:
  - Small scale (<1M tokens/day): Use an API. Engineering cost exceeds GPU savings.
  - Medium scale (1-100M tokens/day): Depends on team expertise.
  - Large scale (>100M tokens/day): Self-host. Savings justify the team.
  - At 1B tokens/day with GPT-4o: $15,000/day = $5.5M/year.
    Self-hosted Llama 70B: ~$1,500/day = $550K/year. 10× savings.
```

## Production Reality

### Anthropic's Multi-Platform Inference

Anthropic serves Claude across **multiple hardware platforms simultaneously**: AWS Trainium, NVIDIA GPUs, and Google TPUs. This multi-platform strategy provides resilience and capacity flexibility, but introduces a critical engineering challenge — **strict output equivalence across platforms**.

In September 2025, Anthropic published a detailed postmortem about infrastructure bugs that illustrate the challenges:

- **XLA:TPU compiler bug**: The XLA compiler for TPUs used an approximate top-k operation in bf16 instead of fp32 for the sampling step. This caused subtle token corruption — the model would occasionally select slightly wrong tokens, producing outputs that were grammatically correct but semantically off. The fix required changing a single compiler flag, but detecting the bug required comparing outputs across platforms at the token probability level.

- **Context window routing error**: A routing bug caused 16% of requests at peak to be processed with an incorrect context window length. Requests that should have had access to the full conversation history were truncated, causing the model to "forget" earlier parts of the conversation. This was an infrastructure routing problem, not a model problem.

Key lesson: different hardware platforms need different optimization paths (XLA for TPUs, CUDA for NVIDIA, custom compiler for Trainium) but must produce **identical outputs**. This means:
- Numerical precision must match across platforms (fp32 vs bf16 in critical paths)
- Sampling must be deterministic given the same seed and probabilities
- Tokenization, context assembly, and routing must be identical
- End-to-end testing must compare outputs across all platforms

### Baseten's Inference Stack

Baseten published a comprehensive guide to their inference stack architecture, which exemplifies production-grade LLM serving:

- **Disaggregated prefill and decode**: Separate GPU pools with different runtimes. Prefill workers are optimized for compute throughput (process long prompts quickly). Decode workers are optimized for memory bandwidth and batch size (generate tokens efficiently). KV-cache is transferred between pools via high-speed networking.

- **Multi-tier routing**: Requests are routed through multiple levels:
  1. Geo-aware load balancing (route to nearest region)
  2. Model-aware routing (route to servers with the correct model loaded)
  3. LoRA-aware routing (route to servers with the correct adapter)
  4. KV-cache-aware routing (route to servers with matching prefix cache)
  5. Load-aware routing (route to servers with available capacity)

- **Scale-to-zero and cold start**: GPU instances scale down to zero when idle (no traffic = no GPU cost). When a request arrives, an instance must cold-start: load the model into GPU memory. For a 70B model in INT8: loading 70 GB from storage to GPU takes 10-30 seconds depending on storage speed. Strategies to mitigate:
  - Keep warm instances based on traffic prediction
  - Use smaller models as warm fallbacks during cold start
  - Pre-load models to local NVMe SSD (faster than network storage)

### vLLM in Production

vLLM has become the de facto standard for open-source LLM serving, used by:

- **Anyscale/Ray Serve**: vLLM as the inference backend for Ray's model serving platform
- **Amazon SageMaker**: Offers vLLM-backed endpoints for LLM deployment
- **Modal**: Uses vLLM for their serverless GPU inference platform
- **Numerous startups**: Default choice for any team deploying open-source LLMs

Key production considerations with vLLM:
- **Memory management**: PagedAttention block size affects fragmentation vs overhead trade-off. Default of 16 tokens/block works well for most workloads. Smaller blocks = less waste but more block table overhead.
- **Tensor parallelism**: vLLM supports TP across GPUs within a node. Must set `--tensor-parallel-size` to the number of GPUs. Model must be evenly divisible.
- **Prefix caching**: vLLM supports automatic prefix caching (reuse KV-cache for shared system prompts across requests). Enable with `--enable-prefix-caching`. Significant TTFT reduction for multi-turn conversations.
- **Quantization support**: GPTQ, AWQ, FP8, and GGUF formats. AWQ generally recommended for best quality/speed trade-off at INT4.

### TensorRT-LLM for Maximum NVIDIA Performance

NVIDIA's TensorRT-LLM compiles models into optimized CUDA kernels:

- **Kernel fusion**: Combines multiple operations (attention + FFN + layer norm) into single kernels, reducing memory round-trips and kernel launch overhead.
- **FP8 on H100**: Native FP8 Tensor Core support gives 2× throughput vs FP16 with minimal quality loss. TensorRT-LLM's FP8 workflow includes calibration for per-tensor scaling.
- **Paged KV-cache**: TensorRT-LLM also implements paged attention (inspired by vLLM).
- **Trade-off vs vLLM**: ~10-30% faster inference on NVIDIA hardware, but significantly more complex to set up, less model flexibility, and requires model conversion/compilation step.

### The Streaming Response Pattern

LLM serving almost always uses **token streaming** — sending each token to the client as it's generated rather than waiting for the complete response:

```
Streaming Response Timeline:

  Without streaming (batch response):
  Client: [──────── waiting ────────] [receive full response]
  Server: [prefill][decode token 1][token 2]...[token N][send all]
  User perceived latency: TTFT + N × inter-token-time + network RTT

  With streaming (Server-Sent Events / SSE):
  Client: [wait][t1][t2][t3][t4][t5]...[tN][done]
  Server: [prefill][t1→send][t2→send][t3→send]...[tN→send]
  User perceived latency: TTFT + network RTT (first token appears quickly)
  Each subsequent token appears as soon as it's generated.

  Implementation: HTTP Server-Sent Events (SSE) or WebSocket
  - SSE is more common (simpler, works over HTTP/1.1 and HTTP/2)
  - OpenAI API format: `data: {"choices": [{"delta": {"content": "Hello"}}]}`
  - Each chunk is a JSON event with the new token(s)
  - Final event: `data: [DONE]`

  Why streaming matters for user experience:
  - 200ms TTFT feels instant (user sees first word immediately)
  - Even at 30 tok/s, a 500-token response takes 17 seconds total
  - Without streaming: 17 seconds of blank screen, then wall of text
  - With streaming: text appears word-by-word, feels responsive
```

## Complexity / Performance Summary

### Latency Breakdown

| Phase | Typical Latency | Bottleneck | Key Metric |
|-------|----------------|------------|------------|
| Tokenize | <1 ms | CPU | Negligible |
| Prefill (1K tokens, 70B) | 20-100 ms | Compute (TFLOPS) | Time-to-first-token (TTFT) |
| Prefill (8K tokens, 70B) | 100-500 ms | Compute | TTFT |
| Decode (per token, 70B FP16, batch=1) | ~43 ms (H100) | Memory bandwidth | Inter-token latency |
| Decode (per token, 70B INT8, batch=1) | ~21 ms (H100) | Memory bandwidth | Inter-token latency |
| Detokenize | <1 ms | CPU | Negligible |

### Throughput Comparison

| Configuration | Tokens/sec (decode) | Cost/hr | $/M output tokens |
|--------------|--------------------:|--------:|-----------------:|
| 70B FP16, 2×A100, batch=1 | ~14 | $5 | ~99 |
| 70B FP16, 2×A100, batch=32 | ~400 | $5 | ~3.47 |
| 70B INT8, 2×H100, batch=1 | ~48 | $8 | ~46 |
| 70B INT8, 2×H100, batch=32 | ~1,500 | $8 | ~1.48 |
| 70B INT4, 1×H100, batch=32 | ~2,000 | $4 | ~0.56 |
| 8B FP16, 1×A100, batch=64 | ~4,000 | $2.50 | ~0.17 |
| 8B INT8, 1×H100, batch=128 | ~10,000 | $4 | ~0.11 |

### Optimization Impact

| Optimization | Throughput Improvement | Quality Impact | Implementation Effort |
|-------------|----------------------|----------------|---------------------|
| Continuous batching (vs static) | 2-5× | None | Medium (use vLLM/TGI) |
| PagedAttention (vs contiguous) | 2-4× (via larger batch) | None | Low (built into vLLM) |
| INT8 quantization (vs FP16) | ~2× | <1% degradation | Low (AWQ/GPTQ tools) |
| INT4 quantization (vs FP16) | ~3.5× | 1-5% degradation | Low (tools available) |
| Speculative decoding | 2-3× per request | None (mathematically exact) | Medium-High |
| Disaggregated prefill/decode | 20-40% total improvement | None | High (infrastructure) |
| KV-cache prefix caching | Variable (TTFT reduction) | None | Low (vLLM flag) |

## Connections to Other Modules

- **[[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01 — Memory]]**: PagedAttention is the direct application of OS virtual memory paging to GPU KV-cache management. The "page" is a fixed-size KV block, the "page table" is the block table, "demand paging" is allocating blocks as the sequence grows, and "copy-on-write" enables KV-cache sharing for beam search. If you understand virtual memory from Module 01.02, you already understand the core idea behind vLLM — it's the same abstraction applied to a different memory hierarchy.

- **[[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Module 01 — Concurrency]]**: Continuous batching is a producer-consumer scheduling problem. Requests are producers (arriving at variable rates with variable sizes), the GPU is the consumer (processing a batch per decode step), and the scheduler decides which requests to include in each batch. The bounded buffer pattern from Module 01.03 appears in the request queue with backpressure (reject requests when the queue is too deep).

- **[[../../part_1_foundations/02_networking/03_application/application|Module 02 — Application Layer]]**: Token streaming uses Server-Sent Events (SSE) over HTTP, a persistent connection pattern similar to WebSockets but unidirectional. Understanding HTTP connection management from Module 02.03 helps you reason about load balancing streaming connections (you need connection affinity / sticky sessions).

- **[[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Module 04 — Partitioning]]**: Multi-GPU inference with tensor parallelism is horizontal partitioning of weight matrices. The same trade-offs apply: partitioning reduces per-node memory but adds communication overhead. Consistent hashing from Module 04.03 appears in KV-cache-aware routing.

- **[[../01_gpu_fundamentals/gpu_fundamentals|01. GPU Fundamentals]]**: The entire memory-bandwidth analysis in this module depends on understanding the roofline model and GPU memory hierarchy from Module 05.01. The compute vs bandwidth distinction explains why prefill is compute-bound and decode is bandwidth-bound.

- **[[../02_training_infrastructure/training_infrastructure|02. Training Infrastructure]]**: Tensor parallelism and pipeline parallelism from training reappear in multi-GPU inference. FSDP's demand-paging approach to parameter management is conceptually related to PagedAttention's demand-allocation approach to KV-cache. The same AllReduce communication patterns used in training appear in tensor-parallel inference.

- **[[../../part_3_building_blocks/07_building_blocks/01_load_balancing.md|Building Blocks: Load Balancing]]**: KV-cache-aware routing and LoRA-aware routing extend traditional load balancing with application-specific awareness. Consistent hashing enables affinity routing. The geo-aware routing pattern is standard anycast/GeoDNS load balancing.

- **[[../../part_3_building_blocks/07_building_blocks/02_caching.md|Building Blocks: Caching]]**: KV-cache prefix caching is an application-specific cache: the key is the prefix token sequence, the value is the computed KV-cache. Cache invalidation is simple (the prefix either matches exactly or it doesn't). Eviction policies (LRU over prefix groups) apply.

- **[[../../part_4_design_practice/08_high_level_design/07_llm_inference_platform.md|Design: LLM Inference Platform]]**: This module provides all the building blocks for the LLM inference platform design exercise. That exercise asks you to design a system like Baseten or Modal — with auto-scaling, multi-model serving, cost optimization, and the routing patterns covered here.

## Deep-Dive Questions

### 1. "Walk through the memory-bandwidth calculation for why LLM decode is bandwidth-bound. What are three engineering approaches to mitigate this, and what trade-offs does each introduce?"

**A strong answer touches on:**
- Calculate: 70B FP16 model reads ~140 GB of weights per decode step for just ~13 GFLOPS of compute. Arithmetic intensity ≈ 0.09 FLOPS/byte, far below the H100 ridge point of ~295 FLOPS/byte. The GPU's compute sits >99% idle.
- Mitigation 1 — Quantization (INT8/INT4): Reduces bytes read linearly (140 GB → 70 GB → 35 GB), nearly linearly improving decode throughput. Trade-off: quality degradation, especially at INT4 for reasoning-heavy tasks. Requires calibration and testing per model.
- Mitigation 2 — Batching: batch=N reads weights once for N tokens, multiplying arithmetic intensity by N. Trade-off: requires more KV-cache memory (each request needs its own cache), increases per-request latency slightly (batch overhead), and requires enough concurrent requests to fill the batch.
- Mitigation 3 — Speculative decoding: generates K tokens per weight read via draft-verify. Trade-off: needs draft model (extra memory), acceptance rate varies, adds implementation complexity, and the draft model itself consumes bandwidth.

### 2. "PagedAttention applies OS virtual memory concepts to KV-cache. Explain the analogy in detail. What's the equivalent of a TLB miss? What's the equivalent of page table fragmentation? Why does this matter for throughput?"

**A strong answer touches on:**
- Pages = fixed-size KV blocks (e.g., 16 tokens per block). Page table = block table mapping logical blocks to physical GPU memory addresses. Page fault = allocating a new physical block when the sequence grows beyond the current block. Free list = pool of unallocated physical blocks.
- TLB miss equivalent: accessing a KV block requires looking up the block table. Since the block table is small and accessed sequentially (blocks are allocated in order), this is always a "hit." There's no true TLB miss analog because KV-cache access patterns are completely predictable (sequential during attention computation).
- Page table fragmentation equivalent: traditional contiguous allocation wastes memory through internal fragmentation (pre-allocating for max_seq_len) and external fragmentation (free memory exists but not in a contiguous chunk). PagedAttention eliminates external fragmentation (any free block works) and reduces internal fragmentation to the last block only (<4% waste).
- Why it matters: 2-4× more concurrent requests fit in the same GPU memory → 2-4× higher throughput at the same cost. The vLLM paper showed this translated directly to 2-4× throughput improvement over TGI on the same hardware.

### 3. "Compare static, dynamic, and continuous batching for LLM inference. Why did continuous batching achieve 23× throughput improvement in the Anyscale benchmark? When might static batching still be appropriate?"

**A strong answer touches on:**
- Static batching: all requests in a batch run for the same number of steps (padded to the longest). When requests have different output lengths (common!), shorter requests waste GPU compute on padding tokens, and their results are delayed until the longest finishes. GPU utilization ~30-50%.
- Continuous batching: scheduling decisions happen at every decode iteration. Finished requests exit immediately (freeing KV-cache), new requests enter immediately. GPU always has a full batch of active requests. Utilization ~85-95%.
- The 23× improvement comes from: (a) no padding waste, (b) always-full batch, (c) lower average latency (short requests return quickly), (d) the multiplicative effect of all three combined.
- Static batching is still appropriate when: all requests have identical output length (e.g., classification, fixed-format extraction), latency isn't critical (offline batch processing), or the implementation complexity of continuous batching isn't justified (small scale).

### 4. "Explain disaggregated prefill and decode. Why does splitting these onto separate hardware improve overall system efficiency? What are the challenges of the KV-cache handoff?"

**A strong answer touches on:**
- Prefill is compute-bound (high arithmetic intensity from processing many tokens at once). Decode is bandwidth-bound (low arithmetic intensity, one token at a time). On a single GPU, prefill and decode compete: a long prefill blocks decode for existing requests (latency spikes), and the GPU can't be optimized for both simultaneously.
- Disaggregation benefits: prefill workers can be provisioned for compute (fewer GPUs, high TFLOPS), decode workers for bandwidth and memory (more GPUs, high HBM bandwidth and capacity). Each pool is sized independently based on its bottleneck. Prefill workers don't need large KV-cache memory. Decode workers don't need high TFLOPS.
- KV-cache handoff challenges: transferring the KV-cache from prefill to decode worker adds latency. For Llama 70B at 4K context: ~1.28 GB transfer. Over InfiniBand (50 GB/s): ~26 ms added to TTFT. Over NVLink (within server): ~1.4 ms. This handoff latency must be within the TTFT budget. Also: serialization/deserialization overhead, network reliability (what if the transfer fails mid-stream?), and scheduling complexity (which decode worker gets the cache?).

### 5. "Anthropic serves Claude across AWS Trainium, NVIDIA GPUs, and Google TPUs. What systems challenges does multi-platform serving introduce? How does the September 2025 XLA compiler bug illustrate these challenges?"

**A strong answer touches on:**
- Multi-platform challenges: different compilers (XLA for TPU, CUDA for NVIDIA, custom for Trainium), different numerical behavior (bf16 vs fp32 for intermediate computations), different optimization paths, different memory hierarchies and parallelism strategies. All platforms must produce identical outputs for the same input.
- The XLA/TPU bug: the XLA compiler used an approximate top-k operation in bf16 instead of fp32 during token sampling. This caused subtle token corruption — the wrong token was occasionally selected from the probability distribution. The error was small enough that outputs were grammatically correct but semantically wrong. Undetectable by simple output comparison; required statistical analysis of token probability distributions across platforms.
- Broader lessons: (1) numerical precision differences between platforms can cause subtle, hard-to-detect issues; (2) end-to-end equivalence testing across platforms is essential; (3) a single compiler flag can affect output quality; (4) production inference systems need cross-platform comparison infrastructure as a first-class concern.
- The context window routing error (16% of requests affected) shows that even the infrastructure layer (routing, context assembly) can cause severe issues unrelated to the model itself.

### 6. "You're designing a cost-optimized serving system for a 70B model handling 10,000 requests per minute with average 1,000-token prompts and 500-token completions. Walk through the capacity planning."

**A strong answer touches on:**
- Request rate: 10,000/min = ~167 requests/sec.
- Token throughput needed: 167 req/s × 500 output tokens = 83,500 tokens/sec decode throughput. Plus prefill: 167 req/s × 1,000 tokens ≈ 167K tokens/sec prefill throughput.
- GPU sizing for decode: Llama 70B INT8 on 2×H100 with continuous batching achieves ~1,500 tok/s. Need 83,500/1,500 ≈ 56 GPU pairs = 112 H100 GPUs for decode. Add 20% headroom for traffic spikes: ~134 H100 GPUs for decode.
- GPU sizing for prefill: if disaggregated, prefill at 167 req/s × 1,000 tokens, compute-bound. An H100 can prefill ~50K tokens/sec for a 70B model. Need 167K/50K ≈ 4 GPU pairs = 8 H100 GPUs for prefill. Prefill is much cheaper (compute-bound, high utilization per request).
- Total: ~142 H100 GPUs ≈ 18 servers (8 GPUs each). At $4/GPU/hr: ~$568/hr = $13,632/day = ~$5M/year.
- Cost per million output tokens: $568/hr / (83.5K tok/s × 3600 / 1M) ≈ $1.89/M tokens.
- Optimization opportunities: INT4 quantization could halve the GPU count. Model cascading with a 7B model for easy requests could reduce further. Spot instances for 50% cost reduction.

### 7. "Speculative decoding generates K candidate tokens with a draft model, then verifies all K in one forward pass of the target model. Why is verification 'free'? Under what conditions does speculative decoding hurt rather than help?"

**A strong answer touches on:**
- Verification is "free" because processing K tokens in parallel has the same bandwidth cost as processing 1 token — you read the model weights once regardless. The K tokens add compute (K× the FLOPS), but decode is bandwidth-bound, so the extra compute is "free" (GPU compute was idle anyway). Verification is effectively the same as a prefill step for K tokens.
- Speculative decoding hurts when: (1) the draft model's acceptance rate is too low — if you only accept 1 of 5 candidates, you've added the draft model's latency for no speedup; (2) the draft model itself is bandwidth-bound (too large) — a 13B draft for a 70B target may not be fast enough; (3) memory is tight — the draft model occupies GPU memory that could have been used for larger batch size (which might give better throughput); (4) high-temperature sampling — divergent distributions reduce acceptance rate; (5) the workload is already prefill-dominated (short completions, long prompts) — speculative decoding only helps decode.
- The speedup formula: expected_speedup ≈ average_accepted_tokens / (1 + draft_overhead). If draft model adds 10% overhead and accepts 3 of 5 tokens on average, speedup ≈ 3.5/1.1 ≈ 3.2×.

## Textbook References

### Primary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 1: Reliability, Scalability, Maintainability (latency vs throughput thinking)
  - Chapter 6: Partitioning (tensor parallelism as matrix partitioning)
  - Chapter 11: Stream Processing (real-time inference as a streaming pipeline)

- **Efficient Deep Learning** — Menghani (O'Reilly, 2024)
  - Part II: Model Optimization (quantization, pruning, distillation)
  - Part III: Systems Optimization (parallelism, serving frameworks)

### Key Papers
- **"Efficient Memory Management for Large Language Model Serving with PagedAttention"** — Kwon et al. (UC Berkeley, 2023). The vLLM paper. Introduces PagedAttention and demonstrates 2-4× throughput improvement through virtual memory-inspired KV-cache management.
- **"Fast Inference from Transformers via Speculative Decoding"** — Leviathan et al. (Google, 2023). The original speculative decoding paper. Proves that draft-verify produces mathematically identical outputs to standard decoding.
- **"Orca: A Distributed Serving System for Transformer-Based Generative Models"** — Yu et al. (Seoul National University, 2022). Introduces iteration-level scheduling (continuous batching).
- **"FlashAttention: Fast and Memory-Efficient Exact Attention with IO-Awareness"** — Dao et al. (Stanford, 2022). Optimized attention kernels that are aware of the GPU memory hierarchy. Used by all modern inference frameworks.
- **"MEDUSA: Simple LLM Inference Acceleration Framework with Multiple Decoding Heads"** — Cai et al. (2024). Parallel speculation heads without a separate draft model.
- **"EAGLE: Speculative Sampling Requires Rethinking Feature Uncertainty"** — Li et al. (2024). Self-speculation using hidden states for higher acceptance rates.

### Recommended Blog Posts
- **Baseten** — "The Baseten Inference Stack" (comprehensive inference architecture: disaggregated serving, routing, scale-to-zero)
- **Anthropic** — "Intermittent Infrastructure Bugs" (September 2025 multi-hardware postmortem: XLA compiler bug, context window routing error)
- **vLLM Team** — "Efficient Memory Management for Large Language Model Serving with PagedAttention" (paper walkthrough and vLLM design)
- **Anyscale** — "How Continuous Batching Enables 23x Throughput in LLM Inference" (benchmarks demonstrating continuous batching's impact)
- **NVIDIA Technical Blog** — "Mastering LLM Techniques: Inference Optimization" (comprehensive optimization guide)
- **Lilian Weng** — "Large Transformer Model Inference Optimization" (excellent technical overview of all inference optimizations)
- **Kipply's Blog** — "Transformer Inference Arithmetic" (step-by-step arithmetic of inference bandwidth and compute)

## Exercises

### [`kv_cache_calculator.py`](exercises/kv_cache_calculator.py)
Calculate KV-cache memory for various model configurations. Determine maximum batch sizes on different GPU types. Compare contiguous pre-allocation vs PagedAttention's non-contiguous allocation in terms of memory utilization and effective batch size.

**System design connection**: "This is the core calculation for LLM inference platform capacity planning. Every team running models in production — at Anthropic, OpenAI, Baseten, Modal — does this math to determine how many GPUs they need and what batch size they can achieve. Getting this calculation wrong means either wasting money on over-provisioned GPUs or dropping requests because you can't fit enough concurrent users."

### [`batching_simulator.py`](exercises/batching_simulator.py)
Simulate static vs dynamic vs continuous batching for a stream of LLM inference requests. Generate requests with varying arrival times and output lengths, measure average latency, p99 latency, throughput (tokens/sec), and GPU utilization for each batching strategy.

**System design connection**: "This is why vLLM and TGI use continuous batching. The Anyscale benchmark showed 23× throughput improvement from continuous batching alone. Understanding *why* requires simulating the interaction between variable-length requests and GPU scheduling — exactly what this exercise does."
