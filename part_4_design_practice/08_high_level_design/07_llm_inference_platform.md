# Design: LLM Inference Serving Platform

## Brief

Design a multi-tenant LLM inference platform — like Baseten, Modal, Together AI, or Fireworks — that serves multiple models to multiple customers. The platform must handle GPU auto-scaling (including scale-to-zero for cost), continuous batching across requests, intelligent request routing, model versioning, and cost optimization. The core challenge: GPU time costs $3-6/hour, and every idle second is burned money.

## Before You Begin

Spend 5 minutes thinking about:
- What makes LLM inference different from traditional web service scaling? (GPU resources are expensive, scarce, and have unique bottlenecks)
- What's the difference between the prefill phase and the decode phase? Why does this matter for system design?
- What is "scale-to-zero" and why is it important for a multi-tenant platform? What's the cold start penalty?
- How does batching work for LLM inference? Why is continuous batching superior to static batching?
- How do you route requests when some GPUs have "warm" KV-caches for certain system prompts?

## Requirements

### Functional Requirements
1. Serve inference requests for multiple LLM models (7B to 405B parameters) across multiple customers
2. Support streaming token output (SSE) and non-streaming (batch) responses
3. Auto-scale GPU instances per model: scale up on demand, scale to zero when idle
4. Continuous batching — dynamically add new requests to in-flight batches
5. Model versioning: deploy new model versions with traffic shifting (canary)
6. Support LoRA adapters: serve multiple fine-tuned variants on a single base model
7. Provide usage metering: tokens consumed per customer per model, for billing
8. Expose an OpenAI-compatible API (drop-in replacement)

### Non-Functional Requirements
- **Latency**: Time-to-first-token (TTFT) <500ms for warm instances, <5s including cold start
- **Throughput**: Maximize tokens/sec/GPU (target: 2-5x improvement over naive serving)
- **Availability**: 99.9% uptime for the API layer; individual model availability depends on tier
- **Cost efficiency**: GPU utilization >70% during active serving; $0 cost when a model has no traffic
- **Scalability**: Serve 1,000+ distinct models across the platform, 100K+ requests/sec aggregate

### Out of Scope
- Model training and fine-tuning pipeline
- Model marketplace / discovery
- Prompt engineering tools
- Evaluation and benchmarking framework
- On-premise / VPC deployment

## Scale Parameters

- **Models hosted on platform**: ~2,000 distinct model deployments (base models + LoRA variants)
- **Total GPU fleet**: ~10,000 GPUs (mix of A100 80GB, H100 80GB, H200 141GB)
- **Peak aggregate requests/sec**: ~100K inference requests/sec across all models
- **Request distribution**: Power-law — 10% of models serve 90% of traffic
- **Average request**: 500 input tokens, 200 output tokens
- **P99 cold start time**: ~10-30 seconds (model load from storage to GPU memory)
- **GPU cost**: $2-4/hr (A100), $3-6/hr (H100)
- **Platform revenue model**: Per-token pricing ($0.20-$15.00 per million output tokens depending on model)

## Design Sections

### 1. Inference Engine Architecture

Think about: The core inference loop is: tokenize → prefill (process the full prompt, generate KV-cache) → decode (generate tokens one at a time, autoregressively) → detokenize. How do you optimize each phase, and how do they differ in resource utilization?

Consider:
- Prefill is compute-bound (matrix multiplications on the full prompt); decode is memory-bandwidth-bound (reading model weights and KV-cache for each token)
- KV-cache memory per request: `2 × num_layers × num_heads × head_dim × seq_len × bytes_per_element`. For a 70B model at FP16 with 2K context, this is ~5GB per request
- How does PagedAttention (vLLM) change KV-cache memory management? (Non-contiguous allocation, like virtual memory pages)
- What's the maximum batch size on an H100 80GB for a 70B FP16 model? (Model weights ~140GB across 2 GPUs, remaining memory for KV-cache)

**Interviewer follow-up**: "A 70B FP16 model requires ~140GB of GPU memory for weights alone. An H100 has 80GB. How do you serve this model? Walk me through the tensor parallelism setup — what's the inter-GPU communication overhead, and how does it affect latency?"

**Interviewer follow-up**: "You're using continuous batching. A batch has 30 requests in the decode phase. A new request arrives with a 10K token prompt that requires a long prefill. How do you handle this without stalling the decode phase for the existing 30 requests?"

### 2. Request Routing and Load Balancing

Think about: Unlike traditional web services where any server can handle any request, LLM inference routing has unique constraints: models must be loaded on the GPU, KV-caches are server-local, and LoRA adapters can be hot-swapped.

Consider:
- Model-aware routing: route requests to GPUs that have the correct model loaded
- KV-cache-aware routing: if a system prompt is shared across requests (e.g., same customer, same app), route to a GPU that has that prefix cached
- LoRA-aware routing: multiple LoRA adapters can share a base model; route fine-tuned requests to a GPU with the base model + the right adapter
- Load-aware routing: avoid overloading a single GPU while others are idle
- Queue management: what happens when all GPUs for a model are full?

**Interviewer follow-up**: "100 customers all use Llama 70B but with different system prompts. Each system prompt generates ~2K tokens of KV-cache. How do you decide whether to share GPU instances across customers or dedicate instances per customer? What's the memory trade-off?"

**Interviewer follow-up**: "You have 20 GPUs serving Llama 70B. GPU #7 has a warm KV-cache for Customer A's system prompt, but GPU #7 is at 90% utilization while GPU #12 is at 30%. Do you route Customer A's next request to #7 (cache hit, high load) or #12 (cache miss, low load)? How do you make this decision?"

### 3. Auto-Scaling and Cold Start Management

Think about: GPU instances cost $3-6/hour. A model with no traffic should scale to zero. But loading a model from scratch (cold start) takes 10-30 seconds. How do you balance cost and latency?

Consider:
- Scale-to-zero: unload the model from GPU memory after N minutes of inactivity
- Cold start components: download model weights from storage (seconds to minutes), load into GPU memory (seconds), warm up (first inference is slower)
- Predictive scaling: can you predict traffic patterns and pre-warm GPUs?
- Keep-warm pools: maintain a minimum number of warm instances for high-priority models
- Model weight caching: keep weights on local NVMe SSD even when GPU memory is freed

**Interviewer follow-up**: "A customer's model has bursty traffic: 0 requests for 3 hours, then 500 requests in 10 seconds, then silence again. Your scale-to-zero policy freed the GPU during the idle period. Now you have a cold start. 500 users are waiting. How do you handle this burst without unacceptable latency?"

**Interviewer follow-up**: "You have 10,000 GPUs and 2,000 models. At any given time, ~500 models are active. How do you manage the bin-packing problem — which models go on which GPUs? What happens when a new model needs to load but all GPUs are occupied?"

### 4. Multi-Model and Multi-Tenant Architecture

Think about: The platform serves thousands of models to thousands of customers. This creates isolation, fairness, and resource allocation challenges.

Consider:
- Tenant isolation: one customer's traffic spike shouldn't degrade another customer's latency
- Fair queuing: rate limiting per customer, per model, with burst allowance
- Resource quotas: GPU-hours per customer per billing period
- Model placement: large models (70B+) require multi-GPU; small models (7B) can share a GPU
- GPU multiplexing: can you run two 7B models on one H100 simultaneously? (Yes, with careful memory management)

**Interviewer follow-up**: "Customer A is on your $100/month plan. Customer B is on your $10,000/month plan. Both use Llama 70B. During a traffic spike, you don't have enough GPU capacity for both. How does your system prioritize? Where in the architecture does this priority enforcement happen?"

**Interviewer follow-up**: "Two customers have fine-tuned LoRA adapters on the same Llama 70B base. Can you serve both on the same GPU? What's the memory overhead of a LoRA adapter vs. the full model?"

### 5. Model Deployment and Versioning

Think about: Models need to be deployed, updated, and rolled back. A new model version might have different performance characteristics, memory requirements, or output quality.

Consider:
- Deployment pipeline: upload model weights → validate → register → deploy to GPU pool
- Traffic shifting: canary deployments (send 5% of traffic to new version, compare quality metrics)
- Rollback: instant rollback to previous version on quality regression
- Model registry: metadata about each model (size, quantization, GPU requirements, max context length)
- A/B testing: compare two model versions on the same traffic

**Interviewer follow-up**: "You deploy a new quantized version of Llama 70B (INT8 instead of FP16). It uses half the GPU memory and is 2x faster, but quality might differ. How do you validate this in production before routing all traffic? What quality metrics do you compare?"

**Interviewer follow-up**: "A customer reports that the v2 of their fine-tuned model is producing worse results than v1, which you already deallocated. They want an instant rollback. Your model registry shows v1's weights are still in blob storage but no GPU has it loaded. How do you execute this rollback, and what's the latency before v1 is serving traffic again?"

### 6. Observability, Billing, and Cost Optimization

Think about: Every token generated has a cost (GPU time) and a revenue (per-token pricing). The platform's margin depends on maximizing GPU utilization and minimizing waste.

Consider:
- Per-request metering: input tokens, output tokens, time-to-first-token, total latency, GPU-seconds consumed
- Billing aggregation: aggregate per-customer per-model usage for invoicing
- Cost attribution: which customer's requests consumed which GPU-hours?
- Efficiency metrics: tokens/sec/GPU, GPU utilization %, batch utilization %, KV-cache hit rate
- Spot vs. on-demand GPU instances: use spot instances for batch/non-latency-sensitive workloads, on-demand for real-time

**Interviewer follow-up**: "Your platform processes 100K requests/sec. Each request generates a metering event with 15 fields. That's 100K events/sec of structured data. How do you collect, aggregate, and store this for billing without adding latency to the inference path?"

**Interviewer follow-up**: "A customer's bill shows 10M output tokens for the month. They claim they only made 50K requests with an average of 100 output tokens each (5M tokens). The discrepancy is 5M tokens. How do you investigate? What auditing capabilities does your metering pipeline need to support dispute resolution?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Scale-to-zero vs. keep-warm pools** — Scale-to-zero eliminates cost for idle models but introduces cold start latency (10-30s). Keep-warm pools guarantee low latency but waste GPU-hours on idle instances. The right answer is tiered: free/low-tier models scale to zero; paid/high-tier models keep minimum warm instances. Predictive warming based on historical traffic patterns can reduce cold starts for bursty workloads.

2. **Shared GPU (multiplexing) vs. dedicated GPU per model** — Running two 7B models on one H100 improves utilization but creates noisy-neighbor problems (one model's large batch steals memory from the other). Dedicated GPUs provide isolation but waste capacity for low-traffic models. The practical approach: multiplex small models (7B-13B), dedicate GPUs for large models (70B+), and use memory isolation mechanisms (per-model KV-cache budgets).

3. **KV-cache-aware routing vs. load-balanced routing** — Routing to a GPU with a warm KV-cache prefix saves prefill compute (reuse the cached prefix, only compute the new tokens). But this creates load imbalance — popular system prompts concentrate traffic on specific GPUs. The trade-off: cache reuse saves 30-80% of prefill time for long system prompts, but only if the GPU isn't already overloaded. A cost function that weighs cache benefit against queue depth finds the optimum.

4. **Disaggregated prefill/decode vs. co-located** — Prefill is compute-bound; decode is memory-bandwidth-bound. Running both on the same GPU means neither phase optimally uses the hardware. Disaggregated architectures use separate GPU pools for prefill and decode, transferring the KV-cache between them. This maximizes hardware utilization but adds network transfer latency and complexity. Worth it at large scale; overhead too high for small deployments.

5. **Per-token pricing vs. per-GPU-second pricing** — Per-token pricing is simple for customers but disconnects revenue from cost (a long-context request with few output tokens is expensive to serve but generates little revenue). Per-GPU-second pricing aligns revenue with cost but is confusing for customers and makes costs unpredictable. Most platforms use per-token pricing with different rates for input vs. output tokens (output tokens are ~3-5x more expensive because decode is slower per token).

## Evaluation Rubric

What a strong answer addresses:

- [ ] Distinguishes prefill (compute-bound) from decode (memory-bandwidth-bound) and explains architectural implications
- [ ] Explains KV-cache memory management with specific calculations (how many concurrent requests fit on one GPU)
- [ ] Designs continuous batching with handling for new requests arriving during in-flight decoding
- [ ] Addresses request routing with model-awareness, KV-cache-awareness, and load-awareness
- [ ] Proposes a concrete auto-scaling strategy with cold start mitigation (not just "auto-scale")
- [ ] Handles multi-tenancy: isolation, fair queuing, tiered priority
- [ ] Discusses model deployment pipeline with canary/rollback and quality validation
- [ ] Addresses GPU multiplexing for small models and tensor parallelism for large models
- [ ] Provides cost analysis: GPU cost per token, margin, utilization targets
- [ ] Considers the LoRA adapter multiplexing opportunity (many fine-tunes on one base model)

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Disaggregated prefill and decode is the architectural frontier of LLM serving.** Prefill is compute-bound (~500 FLOPS/byte arithmetic intensity on H100) while decode is memory-bandwidth-bound (~1 FLOP/byte). Co-locating them on the same GPU means the GPU oscillates between compute-heavy and bandwidth-heavy phases, never optimally utilizing either resource. Disaggregated architectures (as explored by systems like Splitwise and DistServe) run prefill on compute-optimized GPUs and decode on bandwidth-optimized GPUs, transferring the KV-cache via high-speed interconnect (NVLink/InfiniBand). This can improve total throughput by 1.5-2x at the cost of KV-cache transfer latency (~1-5ms for a 5GB cache over 400Gbps InfiniBand). The key insight: prefill and decode have fundamentally different hardware requirements, and separating them unlocks hardware-specific optimization.
   - *Pattern Tags*: [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving (disaggregated architecture)]], [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (heterogeneous routing)]], Scaling Reads

2. **KV-cache-aware routing is the LLM equivalent of CDN cache affinity — and equally impactful.** When 100 requests share the same system prompt (e.g., a customer's chatbot with a 2K-token system prompt), the prefill for that system prompt can be computed once and reused. Routing subsequent requests to the same GPU that has the prefix KV-cache warm saves 30-80% of prefill computation. This is architecturally identical to CDN routing: send requests to the edge node that has the content cached. The routing decision is a cost function: `benefit = prefill_savings(cache_hit) - queuing_delay(target_gpu)`. Systems like SGLang's RadixAttention implement this with a radix tree of cached prefixes, enabling prefix sharing across requests with partially overlapping prompts.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (prefix caching)]], [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (cache-aware)]], [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving (RadixAttention)]], Scaling Reads

3. **Continuous batching transforms GPU economics by decoupling request arrival from batch processing.** Static batching waits for N requests, processes them together, and returns all results — achieving only 30-50% GPU utilization because short requests pad to the longest sequence. Continuous batching (iteration-level scheduling) inserts new requests into the batch between decode iterations and evicts completed requests immediately. This achieves 85-95% utilization because the GPU is never waiting. The implementation complexity is significant: the KV-cache must support dynamic allocation (PagedAttention), the scheduler must handle preemption (evict low-priority requests if memory is exhausted), and the batch size fluctuates every iteration. vLLM pioneered this approach, and it's now table-stakes for production inference.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (dynamic scheduling)]], [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving (continuous batching, PagedAttention)]], Scaling Reads, Dealing with Contention

4. **The cold start problem for LLM inference is qualitatively different from serverless cold starts — model weights are tens of gigabytes, not megabytes.** Loading a 70B FP16 model requires reading ~140GB from storage into GPU memory. Even from local NVMe SSD at 7GB/s, that's 20 seconds — not including tensor parallelism setup across GPUs. Mitigation strategies: (a) keep model weights on local NVMe even when GPU memory is freed (reduces cold start to GPU load only, ~5-10s), (b) use quantized checkpoints (INT8 halves the transfer), (c) predictive pre-warming based on traffic patterns, (d) maintain a small "warm pool" for high-tier customers. The fundamental insight: cold start latency is dominated by data transfer, not computation, so the solution is caching and prediction, not faster compute.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage (model weight storage)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (tiered: NVMe → GPU)]], [[../../part_2_modern_systems/05_ai_ml_systems/01_gpu_fundamentals/gpu_fundamentals|GPU Fundamentals (memory hierarchy)]], Handling Large Blobs

5. **LoRA adapter multiplexing is the key to cost-effective multi-tenant fine-tuned serving.** A LoRA adapter is 0.1-1% the size of the base model (a 70B model's LoRA adapter is ~100-700MB vs. 140GB for the full model). Multiple LoRA adapters can share a single base model on the same GPU, with hot-swapping between requests in microseconds. This means 100 customers with custom fine-tunes can share a single GPU pool running the base model, with per-request adapter loading. The routing challenge: batch requests by adapter (requests using the same LoRA can be batched together for efficiency) vs. mix adapters in a batch (lower latency for rare adapters but reduced batch efficiency). Punica and S-LoRA demonstrate techniques for batching across different adapters simultaneously.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (LoRA-aware routing)]], [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving (LoRA serving)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (multi-tenancy)]], Scaling Reads, Dealing with Contention

6. **The metering and billing pipeline must be decoupled from the inference hot path — but token counts must be exact, not approximate.** Unlike web request metering (where approximate counts are acceptable), LLM billing is per-token, and customers scrutinize their bills. The inference engine must emit exact token counts per request (input and output) as a structured event. These events flow through Kafka to a metering service that aggregates per-customer per-model usage. The aggregation must be idempotent (retries don't double-count) and auditable (customers can query their detailed usage). The challenge at 100K requests/sec: that's 100K metering events/sec, each requiring durable storage and aggregation. This is a classic stream processing problem — Kafka → Flink/Spark Streaming → billing database.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (metering pipeline)]], [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (aggregation)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (metering)]], Multi-Step Processes, Scaling Writes

</details>

## Connections

- **Theory modules**:
  - [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving]] — the foundational module: prefill/decode, KV-cache, PagedAttention, continuous batching, speculative decoding
  - [[../../part_2_modern_systems/05_ai_ml_systems/01_gpu_fundamentals/gpu_fundamentals|GPU Fundamentals]] — memory hierarchy, compute vs. bandwidth bottlenecks, roofline model
  - [[../../part_1_foundations/01_operating_systems/02_memory/memory|Memory Management]] — PagedAttention is directly analogous to OS virtual memory paging
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — tensor parallelism partitions model layers across GPUs
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] — KV-cache-aware, LoRA-aware, and model-aware routing
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — request queuing, metering event pipeline
  - [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage]] — model weight storage and distribution
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — per-customer request throttling, fair queuing
- **Related exercises**:
  - [[08_rag_enterprise_search|Design: RAG Enterprise Search]] — the RAG pipeline calls this inference platform for embedding and generation
  - [[09_realtime_voice_ai|Design: Real-Time Voice AI]] — same GPU serving challenges with additional streaming audio constraints
  - [[../10_low_level_design/01_connection_pool|Design: Connection Pool]] — GPU instance pooling is analogous to connection pooling
- **systems-forge modules**:
  - Priority queues — request scheduling and preemption
  - Hash maps — KV-cache page tables, model registry
  - Radix trees — prefix-based KV-cache sharing (RadixAttention)
