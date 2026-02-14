# Module 05: AI/ML Systems Engineering

## Why AI/ML Systems?

The fastest-growing infrastructure category in modern computing is not web servers, databases, or message queues — it's the systems that train and serve machine learning models. A single GPT-4 training run costs over $100M in compute. Serving an LLM at scale requires reasoning about GPU memory hierarchies, KV-cache fragmentation, batching strategies, and cost-per-token economics that have no analog in traditional backend engineering. Even if you never write a line of PyTorch, as a staff engineer at any company touching AI, you need to understand *why* inference is memory-bandwidth-bound, *why* continuous batching was a breakthrough, *how* RAG pipelines actually work under the hood, and *what* the systems implications of agentic architectures are.

This module bridges the gap between "I know ML models exist" and "I can reason about GPU utilization, parallelism strategies, serving costs, and retrieval system design in architecture discussions." It builds on concepts from Modules 01-04 — virtual memory ideas reappear in PagedAttention, distributed systems concepts underpin training parallelism, and database indexing techniques power vector search.

| AI/ML Systems Concept | What It Does | Where It Reappears |
|---|---|---|
| **GPU Fundamentals** | Understand the hardware that runs ML workloads | Capacity planning, cost estimation, inference performance reasoning |
| **Training Infrastructure** | Distribute training across hundreds of GPUs | Data/tensor/pipeline parallelism, ZeRO, FSDP, AllReduce communication |
| **Inference Serving** | Serve model predictions at low latency and high throughput | KV-cache management, continuous batching, speculative decoding, vLLM |
| **Vector Databases & RAG** | Retrieve relevant context for LLM generation | Embedding pipelines, ANN search (HNSW, IVF), chunking strategies |
| **Agentic Architecture** | Build systems where LLMs use tools and reason across steps | MCP, orchestration patterns, context engineering, multi-agent systems |

The core intellectual challenge is reasoning about **GPU economics and systems trade-offs**: memory bandwidth vs compute utilization, latency vs throughput, model quality vs serving cost, retrieval precision vs recall. A staff engineer needs to understand *why* quantization from FP16 to INT4 improves inference throughput primarily through bandwidth savings (not compute), *why* vLLM's PagedAttention borrows directly from OS virtual memory paging, *how* continuous batching increased GPU utilization from 30% to 90%+, and *when* RAG is the right architecture vs fine-tuning vs long-context models.

## Module Map

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Module 05: AI/ML Systems Engineering"
        GPU[01 GPU Fundamentals<br/>SM architecture, memory hierarchy,<br/>bandwidth vs compute, roofline model]
        TRAIN[02 Training Infrastructure<br/>Data/tensor/pipeline parallelism,<br/>ZeRO, FSDP, AllReduce, checkpointing]
        INF[03 Inference Serving<br/>KV-cache, PagedAttention, continuous<br/>batching, speculative decoding, vLLM]
        VDB[04 Vector Databases & RAG<br/>Embeddings, HNSW, IVF, chunking,<br/>hybrid search, RAG pipelines]
        AGT[05 Agentic Architecture<br/>Tool use, MCP, orchestration<br/>patterns, context engineering]
    end

    GPU -->|"hardware constraints<br/>shape training"| TRAIN
    GPU -->|"memory bandwidth<br/>bottleneck drives"| INF
    TRAIN -->|"trained models<br/>deployed via"| INF
    INF -->|"LLMs power"| VDB
    INF -->|"LLMs power"| AGT
    VDB -->|"retrieval feeds<br/>context to"| AGT

    subgraph "Builds On"
        MEM[Module 01: Memory<br/>Virtual memory, paging, TLB]
        CONC[Module 01: Concurrency<br/>Producer-consumer, scheduling]
        NET[Module 02: Networking<br/>gRPC, HTTP/2, WebSockets]
        DB_IDX[Module 03: Indexing<br/>B-tree, LSM-tree search structures]
        DS_PART[Module 04: Partitioning<br/>Hash partitioning, rebalancing]
        DS_REP[Module 04: Replication<br/>Consistency models, AllReduce]
        DS_BAT[Module 04: Batch Processing<br/>MapReduce, data pipelines]
    end

    subgraph "Feeds Into"
        BB[Module 07: Building Blocks<br/>Caching, load balancing,<br/>message queues]
        DD[Module 08: Design Exercises<br/>LLM inference platform,<br/>RAG enterprise search,<br/>real-time voice AI]
        OBS[Module 06: Observability<br/>GPU metrics, model monitoring,<br/>trace logging for agents]
        EST[Module 11: Estimation<br/>GPU cost modeling,<br/>tokens/sec calculations]
    end

    MEM -.->|"virtual memory paging →<br/>PagedAttention"| INF
    CONC -.->|"scheduling →<br/>GPU kernel scheduling"| GPU
    NET -.->|"gRPC for<br/>model serving"| INF
    DB_IDX -.->|"tree/graph indexes →<br/>HNSW, IVF"| VDB
    DS_PART -.->|"sharding →<br/>tensor parallelism"| TRAIN
    DS_REP -.->|"AllReduce as<br/>distributed agreement"| TRAIN
    DS_BAT -.->|"data pipelines →<br/>training data loading"| TRAIN

    INF -.->|"model serving<br/>infrastructure"| BB
    VDB -.->|"search systems"| BB
    INF -.->|"design: LLM platform"| DD
    VDB -.->|"design: RAG search"| DD
    AGT -.->|"design: voice AI"| DD
    INF -.->|"GPU utilization<br/>monitoring"| OBS
    GPU -.->|"GPU cost numbers"| EST
```

## How the Five Subtopics Connect

The five subtopics form a progression from hardware fundamentals to application-level architecture:

### GPU Fundamentals → Everything Else
You cannot reason about training costs, inference throughput, or serving economics without understanding the hardware. GPUs are not just "fast CPUs" — they are massively parallel processors with a memory hierarchy that determines whether your workload is compute-bound or memory-bandwidth-bound. This single distinction (compute vs memory bandwidth) explains why training is compute-bound, why autoregressive decoding is bandwidth-bound, and why quantization helps inference more through bandwidth savings than compute savings.

### Training Infrastructure → Inference Serving
Training produces the model; inference serves it. But the connection runs deeper. Training parallelism strategies (tensor parallelism, pipeline parallelism) reappear in inference when models are too large for a single GPU. FSDP's memory management techniques inform PagedAttention's approach. The communication patterns (AllReduce, AllGather) that dominate training also appear in multi-GPU inference. Understanding training helps you reason about model sizes, precision formats, and why certain models are expensive to serve.

### Inference Serving → RAG and Agents
Inference serving is the engine that powers both RAG and agentic systems. RAG pipelines make inference calls for embedding generation and LLM completion. Agents make multiple sequential inference calls (tool selection, reasoning, generation). Understanding inference throughput, latency, and cost directly informs how you architect RAG and agent systems — how many retrieval results to include, whether to use a small model for routing and a large model for generation, how to budget the context window.

### Vector Databases & RAG → Agentic Architecture
RAG is the simplest form of a tool-using LLM: the tool is "search a knowledge base." Agentic architectures generalize this to arbitrary tools (web search, code execution, API calls, database queries). The chunking, retrieval, and context management challenges of RAG reappear in agent memory systems. Agent memory (long-term retrieval from a knowledge base) IS a RAG pipeline. Understanding RAG is a prerequisite for reasoning about agent architecture.

## What's in Each Subtopic

### [[01_gpu_fundamentals/gpu_fundamentals|01. GPU Fundamentals]]
Conceptual GPU architecture: streaming multiprocessors (SMs), warps (32-thread groups), SIMT execution model. The memory hierarchy from registers to HBM. Why GPUs excel at ML workloads (massive parallelism + regular memory access patterns). The memory bandwidth bottleneck and why modern LLM inference is bandwidth-bound, not compute-bound. Key GPU specs for capacity planning (A100, H100, H200). The roofline model for reasoning about whether a workload is compute-limited or memory-limited. **No exercises** — this subtopic builds mental models for reasoning about GPU workloads, not implementation skills.

### [[02_training_infrastructure/training_infrastructure|02. Training Infrastructure]]
How to distribute model training across hundreds of GPUs. Data parallelism (replicate model, split data, AllReduce gradients). Tensor parallelism (split individual layers across GPUs for very large models). Pipeline parallelism (split model layers across GPUs sequentially, with pipeline bubbles). ZeRO optimization (progressive sharding of optimizer states, gradients, and parameters). FSDP as PyTorch's native ZeRO-3. Communication patterns (AllReduce, AllGather, ReduceScatter) and their bandwidth costs. Checkpointing strategies for fault tolerance and memory optimization. **No exercises** — understanding parallelism strategies informs capacity planning and cost reasoning.

### [[03_inference_serving/inference_serving|03. Inference Serving]]
The deepest subtopic in this module. The inference pipeline: tokenize → prefill → decode → detokenize. Why autoregressive decoding is memory-bandwidth-bound. KV-cache mechanics and memory calculations. PagedAttention (vLLM): virtual memory concepts applied to KV-cache management. Batching strategies from static to continuous. Speculative decoding for latency reduction. Quantization trade-offs. Model serving frameworks (vLLM, TensorRT-LLM, SGLang). Multi-model serving and cost modeling.

**Exercises:**
- `kv_cache_calculator.py` — Calculate KV-cache memory for various model configurations. Determine max batch sizes on different GPU types. Compare contiguous vs paged allocation efficiency. **System design connection**: "This is the core calculation for LLM inference platform capacity planning. Every team running models in production does this math."
- `batching_simulator.py` — Simulate static vs dynamic vs continuous batching. Measure latency distributions and throughput under varying request arrival patterns. **System design connection**: "This is why vLLM and TGI use continuous batching. Understanding batching trade-offs is critical for designing LLM serving platforms."

### [[04_vector_databases_rag/vector_databases_rag|04. Vector Databases & RAG]]
Embedding models and what they produce. Vector search algorithms: brute force, IVF (inverted file index), HNSW (hierarchical navigable small world graphs). Chunking strategies from naive fixed-size to semantic chunking. Hybrid search combining dense vectors with sparse keyword search (BM25). The full RAG pipeline: ingest → chunk → embed → index → retrieve → rerank → augment → generate. Production challenges: stale embeddings, context window management, citation/grounding, access control, evaluation.

**Exercise:**
- `rag_pipeline.py` — Build a simplified RAG pipeline with chunking, pseudo-embedding, indexing, retrieval, and evaluation against known question-answer pairs. **System design connection**: "This is the architecture behind enterprise search products like Glean, Notion AI, and every company adding 'AI search' to their product."

### [[05_agentic_architecture/agentic_architecture|05. Agentic Architecture]]
Tool use and function calling: how LLMs select and invoke tools. Context engineering: system prompts, conversation management, context window budgeting. MCP (Model Context Protocol): architecture, tools, resources, prompts. Agent memory: short-term, long-term, and working memory. Orchestration patterns: ReAct, plan-and-execute, tree-of-thought. Multi-agent systems with delegation and handoff. Evaluation and observability for agent systems. **No exercises** — this is a rapidly evolving space; the README provides the conceptual framework for reasoning about agent architectures.

## How AI/ML Systems Concepts Underpin Design Exercises

| Design Exercise | AI/ML Systems Concept in Action |
|---|---|
| **Design: LLM Inference Platform** | GPU fundamentals (capacity planning), inference serving (continuous batching, KV-cache), cost modeling (tokens/sec per GPU) |
| **Design: RAG Enterprise Search** | Vector databases (HNSW indexing), RAG pipeline (chunking, embedding, retrieval), hybrid search |
| **Design: Real-Time Voice AI** | Inference serving (streaming generation), GPU resource management, WebSocket streaming |
| **Design: Notification System** | Agentic patterns (AI-powered notification routing), embedding similarity for deduplication |
| **Design: Feature Flag System** | ML model serving patterns (A/B testing model versions, gradual rollout) |

## The GPU Economics Reality

Understanding AI/ML systems requires internalizing a fundamental economic reality: **GPUs are expensive and scarce**. Every systems decision in ML infrastructure is ultimately about GPU utilization — getting the most useful work per dollar spent.

| GPU | Memory | Bandwidth | FP16 TFLOPS | Cloud Cost (approx) |
|-----|--------|-----------|-------------|-------------------|
| A100 80GB | 80 GB HBM2e | 2.0 TB/s | 312 | $2-3/hr |
| H100 80GB | 80 GB HBM3 | 3.35 TB/s | 990 | $3.50-5/hr |
| H200 141GB | 141 GB HBM3e | 4.8 TB/s | 990 | $4-6/hr |

At $4/hr per GPU, a 64-GPU training cluster costs $256/hr ($6,144/day). A 2,048-GPU training run costs $8,192/hr ($196,608/day). Every percentage point of GPU utilization improvement saves real money. This is why continuous batching (90%+ utilization vs 30% with static batching) was transformative, why PagedAttention's memory efficiency matters, and why quantization is not just about model quality — it's about serving cost.

## Time Estimate

| Activity | Hours |
|----------|-------|
| Reading (READMEs + recommended blog posts) | 15-20 |
| Implementation exercises (inference + RAG) | 10-14 |
| Deep-dive questions (self-study) | 6-8 |
| **Total** | **31-42** |

## Prerequisites

- [[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01 — Memory]]: Virtual memory and paging concepts (directly applied in PagedAttention)
- [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Module 01 — Concurrency]]: Producer-consumer patterns (appear in batch processing and inference request queuing)
- [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Module 04 — Replication]]: Distributed agreement patterns (AllReduce in training is a form of distributed coordination)
- [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Module 04 — Partitioning]]: Data and computation partitioning (tensor and pipeline parallelism are partitioning strategies)
- [[../../part_1_foundations/03_databases/02_indexing/indexing|Module 03 — Indexing]]: Search data structures (vector indexes build on tree and graph concepts)
- Basic understanding of neural networks (what a forward pass and backward pass are, what parameters and gradients are)

## References

### Primary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 10: Batch Processing (training data pipelines)
  - Chapter 11: Stream Processing (real-time inference pipelines)
- **Efficient Deep Learning** — Menghani (O'Reilly, 2024)
  - Part II: Model Optimization (quantization, pruning, distillation)
  - Part III: Systems Optimization (parallelism, serving)

### Key Papers
- "Megatron-LM: Training Multi-Billion Parameter Language Models Using Model Parallelism" — Shoeybi et al. (NVIDIA, 2020). Tensor parallelism for Transformers.
- "ZeRO: Memory Optimizations Toward Training Trillion Parameter Models" — Rajbhandari et al. (Microsoft, 2020). The ZeRO optimizer that FSDP is based on.
- "Efficient Memory Management for Large Language Model Serving with PagedAttention" — Kwon et al. (UC Berkeley, 2023). The vLLM paper.
- "Fast Inference from Transformers via Speculative Decoding" — Leviathan et al. (Google, 2023). Speculative decoding with draft models.
- "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks" — Lewis et al. (Meta, 2020). The original RAG paper.
- "Efficient and Robust Approximate Nearest Neighbor Search Using HNSW Graphs" — Malkov and Yashunin (2018). The HNSW algorithm used in most vector databases.

### Recommended Blog Posts
- **vLLM Blog** — "vLLM: Easy, Fast, and Cheap LLM Serving with PagedAttention" (core vLLM concepts)
- **NVIDIA Technical Blog** — "Mastering LLM Techniques: Inference Optimization" (comprehensive inference optimization guide)
- **Lilian Weng** — "Large Transformer Model Inference Optimization" (excellent technical overview)
- **Anthropic Engineering** — "Building Effective Agents" (agentic architecture patterns)
- **Pinecone Learning Center** — "Retrieval Augmented Generation" (RAG pipeline architecture)
- **Netflix Tech Blog** — "Scaling Media Machine Learning at Netflix" (production ML infrastructure)
- **Meta Engineering** — "How Meta trains large language models at scale" (training infrastructure)
