# Estimation

Back-of-envelope estimation is the skill that separates hand-wavy design from grounded engineering. In a 45-minute system design interview, you have ~5 minutes for estimation --- and those 5 minutes determine whether your architecture is sized for reality or fantasy. The goal isn't precision (you'll never be within 2x). The goal is the right order of magnitude: knowing whether you need 10 servers or 10,000 changes every downstream decision.

## Why Estimation Matters

Estimation isn't about math. It's about judgment. When you estimate that a system needs 500TB of storage, you've implicitly decided:
- You need a distributed storage system, not a single PostgreSQL instance
- Sharding or object storage is likely involved
- Cost is a real concern (~$11K/month on S3)

When you estimate 50K requests per second, you've decided:
- A single server won't handle it
- Caching is probably essential
- You need to think about load balancing

**The estimation drives the architecture.** Get the order of magnitude wrong and you'll either over-engineer (spending 30 minutes designing a sharding strategy for a system that fits on one machine) or under-engineer (proposing a single PostgreSQL instance for a system that needs 10TB of writes per day).

## The 4-Step Method

Every estimation follows four steps. Practice this structure until it's automatic:

### Step 1: Define the Question Precisely

Vague questions produce vague answers. Before calculating anything, clarify exactly what you're estimating:

- **Bad**: "How much storage do we need?"
- **Good**: "How much storage do we need for 5 years of user profile data, assuming 10M new users per year?"

- **Bad**: "How many servers?"
- **Good**: "How many application servers to handle 100K peak QPS for our read API, where each request does 1 Redis lookup and 1 DB query?"

If you're in an interview, state your assumptions out loud. The interviewer wants to see your reasoning, not your arithmetic.

### Step 2: Identify the Key Variables

Break the problem into independent variables you can estimate. Usually 3-5 variables:

```
Storage = (number of items) × (size per item) × (retention period) × (replication factor)

QPS = (users) × (actions per user per day) / (seconds per day)

Bandwidth = (QPS) × (response size)

Servers = (peak QPS) / (QPS per server)
```

For each variable, decide: do I know this, can I derive it, or do I need to assume it? State assumptions explicitly.

### Step 3: Calculate (Napkin Math)

Round aggressively. The goal is speed and correctness to the nearest order of magnitude:

- Use powers of 10 and powers of 2 interchangeably (1K ≈ 10^3 ≈ 2^10)
- Round to one significant figure: 86,400 seconds/day ≈ 100K seconds/day
- Keep intermediate results rough: 3.7M ≈ 4M
- Multiply by breaking into factors: 365 × 24 ≈ 400 × 25 = 10,000

**The number line to internalize:**

```
1 second
  → 100K seconds/day
  → 2.5M seconds/month
  → 30M seconds/year

1 request/second
  → 86K requests/day ≈ 100K/day
  → 2.6M/month ≈ 3M/month
  → 31M/year ≈ 30M/year
```

### Step 4: Sanity Check

Every estimate needs a reality check. Compare against known reference points:

- "We calculated 50K QPS. Redis handles 100K-500K ops/sec, so one Redis instance is enough for the cache layer. That checks out."
- "We calculated 500TB of storage. That's about $11K/month on S3. For a company at this scale, that's reasonable."
- "We calculated we need 3,000 H100 GPUs. H100 cloud cost is ~$3/hour, so that's $9,000/hour ≈ $80M/year. Does this company have that budget?"

If the result feels wrong, it probably is. Recheck your assumptions.

## Common Estimation Patterns

### Pattern 1: Daily Active Users → QPS

```
DAU: 100M
Actions per user per day: 10
Total daily: 1B

Average QPS: 1B / 100K seconds ≈ 10K QPS
Peak QPS (2-3× average): 20-30K QPS
```

### Pattern 2: Storage Growth

```
New records per day: 1M
Size per record: 500 bytes
Daily new storage: 500MB
Annual: 500MB × 365 ≈ 180GB
With 3× replication: ~540GB
5-year projection: ~2.7TB
```

### Pattern 3: Bandwidth

```
Read QPS: 50K
Average response: 10KB
Outbound bandwidth: 50K × 10KB = 500MB/s = 4 Gbps
Need: 10 Gbps NIC or multiple servers
```

### Pattern 4: Server Count

```
Peak QPS: 100K
Single server capacity: 10K QPS (for this workload)
Servers needed: 10
With redundancy (N+2): 12 servers
```

### Pattern 5: Cache Sizing

```
Total data: 10TB
Hot data (80/20 rule): 20% accessed frequently
Cache size: 10TB × 0.2 = 2TB
Redis instance: ~100GB RAM max practical
Cluster size: 2TB / 100GB = 20 Redis nodes
```

### Pattern 6: GPU Capacity for LLM Inference

```
Model: 70B parameters
FP16 memory: 70B × 2 bytes = 140GB
GPUs needed just for weights: 140GB / 80GB = 2 H100s (tensor parallel)
Throughput per GPU pair (single request, no batching): ~30 tokens/sec
Target: 1000 req/sec × 100 tokens/req = 100K tokens/sec
GPU pairs needed: 100K / 30 ≈ 3,334 pairs = 6,668 GPUs
With continuous batching (~6× throughput): ~1,100 pairs = ~2,200 GPUs
```

Note: The single-request estimate (6,668 GPUs) vs batched estimate (~2,200 GPUs) shows why batching strategy dominates GPU fleet sizing. See [[exercises/estimation_drills|Drill 9]] for the detailed batched calculation.

## Common Mistakes

### Mistake 1: Forgetting the Peak-to-Average Ratio

Average QPS ≠ peak QPS. Systems must handle peaks, not averages. Traffic patterns are spiky:
- **Typical web service**: peak = 2-3× average
- **Flash sale / live event**: peak = 10-100× average
- **Global service with diurnal pattern**: peak = 2× average (but the "trough" in one timezone overlaps the peak in another)

Always design for peak, not average. State your peak-to-average ratio explicitly.

### Mistake 2: Ignoring Replication and Overhead

Raw data size is never the total storage:
- **Replication**: 3× for durability (Kafka, HDFS, Cassandra)
- **Indexes**: 20-50% overhead on top of data
- **Metadata**: file system overhead, block headers, tombstones
- **Compaction headroom**: LSM-tree databases need 2× space for compaction
- **Practical rule**: multiply raw storage by 3-5× for total disk needed

### Mistake 3: Confusing Throughput and Latency

High throughput doesn't mean low latency:
- Kafka: 1M messages/sec throughput, but a single produce may take 5-50ms
- Batch processing: millions of records per hour, but each "request" takes hours
- GPU inference: 30 tokens/sec, but time-to-first-token is 500ms

Always state both: "throughput of X per second, at Y latency per request."

### Mistake 4: Not Stating Assumptions

Every estimation rests on assumptions. Unstated assumptions make your estimate uncheckable:
- "I'm assuming 300M MAU with 50% daily active" (state the ratio)
- "I'm assuming 500 bytes per record including metadata" (state the size)
- "I'm assuming 3× replication" (state the durability strategy)

An interviewer can't help you correct a wrong assumption if you don't state it.

### Mistake 5: False Precision

Spending time on exact arithmetic defeats the purpose:
- **Wrong**: "86,400 seconds per day × 365 days = 31,536,000 seconds per year"
- **Right**: "~30M seconds per year"

The answer is the same order of magnitude. Save your mental energy for architectural decisions.

### Mistake 6: Estimating Without Reference Points

If you don't know what a "normal" QPS looks like, you can't sanity check:
- Single PostgreSQL: 10K-50K simple queries/sec
- Single Redis: 100K-500K ops/sec
- Kafka broker: 1M messages/sec, limited by network
- Single application server: 10K-50K req/sec
- H100 GPU (70B model): ~30 tokens/sec decode

Memorize the [[reference_numbers|reference numbers]]. They're your anchor.

## Estimation in the Interview

### Timing

In a 45-minute system design interview:
- **Minutes 0-5**: Clarify requirements, state scale parameters
- **Minutes 5-8**: Quick estimation (QPS, storage, bandwidth)
- **Minutes 8-40**: Design (your estimation informs every decision here)
- **Minutes 40-45**: Operational concerns, bottleneck analysis

### What Interviewers Look For

1. **Structure**: Do you follow a systematic approach, or randomly throw numbers?
2. **Assumptions**: Do you state them? Are they reasonable?
3. **Order of magnitude**: Are you in the right ballpark?
4. **So what?**: Does your estimate influence your design? (If you calculate 100K QPS but then propose an architecture for 1K QPS, you've wasted the estimation.)
5. **Fluency**: Can you do this quickly? Spending 10 minutes on estimation leaves only 30 minutes for design.

### The "So What?" Test

Every estimate should lead to a design decision:

| Estimate | "So What?" |
|----------|------------|
| 50K QPS | Need load balancer + multiple servers, can't be single instance |
| 500TB storage | Need sharding or object storage, single DB won't work |
| 4 Gbps outbound | Need CDN for static content, can't serve from origin alone |
| 100ms network RTT cross-region | Need data locality, can't serve all reads from one region |
| 6,668 GPUs for inference | $20M+/year — need batching, quantization, cost optimization |

If your estimate doesn't change a decision, you calculated something that doesn't matter. Focus on the estimates that drive architectural choices.

## Quick Reference

### Powers of 2

| Power | Value | Approx | Name |
|-------|-------|--------|------|
| 10 | 1,024 | ~1K | Thousand |
| 20 | 1,048,576 | ~1M | Million |
| 30 | 1,073,741,824 | ~1B | Billion |
| 40 | ~1.1 × 10^12 | ~1T | Trillion |

### Data Size Reference

| Item | Size |
|------|------|
| char / ASCII byte | 1 byte |
| int32 | 4 bytes |
| int64 / timestamp | 8 bytes |
| UUID | 16 bytes |
| SHA-256 hash | 32 bytes |
| IPv4 address | 4 bytes |
| IPv6 address | 16 bytes |
| Tweet-sized text | ~300 bytes |
| Photo metadata | ~1 KB |
| JSON API response | ~1-10 KB |
| HTML page | ~100 KB |
| JPEG image | ~300 KB |
| 1 min video (720p) | ~50 MB |
| 1 hour video (1080p) | ~3-5 GB |

### Time Conversions

```
1 day   = 86,400 seconds   ≈ 100K seconds
1 month = 2,592,000 seconds ≈ 2.5M seconds
1 year  = 31,536,000 seconds ≈ 30M seconds

1M requests/day   ≈ 12 req/sec
1B requests/day   ≈ 12K req/sec
100K requests/day ≈ 1.2 req/sec
```

### The 80/20 Rule for Caching

```
If 20% of data serves 80% of requests:
  Cache size ≈ 20% of total hot dataset
  With overhead (fragmentation, metadata): multiply by 1.5×

Example: 10TB total data, 2TB is the hot set
  Cache: 2TB × 0.2 = 400GB minimum
  Practical: ~600GB with overhead
```

## Connections

- **[[reference_numbers|Reference Numbers]]** --- the comprehensive number tables (latency, throughput, GPU, storage/cost) that power every estimation
- **[[availability|Measuring Availability]]** --- availability nines, SLOs, compound availability calculations
- **[[exercises/estimation_drills|Estimation Drills]]** --- 19 practice problems with detailed walk-throughs
- **[[../../part_4_design_practice/08_high_level_design/high_level_design|Module 08 — Design Exercises]]** --- every design exercise starts with estimation
- **[[../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Module 06.01 — Monitoring & Metrics]]** --- estimation numbers become SLO targets and alert thresholds
- **[[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Module 05.03 — Inference Serving]]** --- GPU capacity estimation for LLM workloads
- **[[../../part_3_building_blocks/07_building_blocks/02_caching|Module 07.02 — Caching]]** --- cache sizing estimation
- **[[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Module 07.04 — Databases at Scale]]** --- storage and QPS estimation for sharding decisions

## References

- "Numbers Everyone Should Know" --- Jeff Dean, Google
- "Napkin Math" --- Simon Eskildsen
- *Designing Data-Intensive Applications* --- Martin Kleppmann, Chapter 1 ("Reliability, Scalability, Maintainability") for thinking about scale
- *The Google SRE Book* --- Chapter 4 ("Service Level Objectives") for availability estimation
- *System Design Interview* --- Alex Xu, Chapter 2 ("Back-of-the-Envelope Estimation")
