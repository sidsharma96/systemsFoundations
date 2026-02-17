# Reference Numbers

These are the numbers every systems engineer should have internalized. You don't need to memorize exact values --- you need the right order of magnitude. Knowing that an SSD random read is ~16μs (not ~1ms and not ~100ns) is what lets you reason about system performance during design.

All numbers are approximate and reflect 2025/2026 commodity hardware and cloud pricing.

## Latency Numbers

### Hardware Latency Hierarchy

| Operation | Latency | Relative to L1 |
|-----------|---------|-----------------|
| L1 cache reference | 1 ns | 1× |
| Branch mispredict | 3 ns | 3× |
| L2 cache reference | 4 ns | 4× |
| L3 cache reference | 40 ns | 40× |
| Mutex lock/unlock | 17 ns | 17× |
| Main memory reference | 100 ns | 100× |
| Compress 1 KB (Snappy/Zippy) | 2 μs | 2,000× |
| SSD random read (4 KB) | 16 μs | 16,000× |
| Read 1 MB sequentially from SSD | 49 μs | 49,000× |
| SSD random write (4 KB) | 50 μs | 50,000× |
| Round trip within same datacenter | 500 μs | 500,000× |
| HDD sequential read 1 MB | 825 μs | 825,000× |
| HDD seek (random read) | 2-10 ms | 2-10M× |
| Send packet CA → Netherlands → CA | 150 ms | 150M× |

### Key Latency Insights

```
Memory is       ~100× faster than SSD
SSD is          ~50×  faster than HDD (random)
SSD is          ~15×  faster than HDD (sequential)
Same-DC network ~10×  slower than SSD random read
Cross-continent ~300× slower than same-DC network
```

### Network Latency by Distance

| Route | Round-Trip Time |
|-------|-----------------|
| Same rack | 0.1-0.5 ms |
| Same datacenter | 0.5-1 ms |
| Same region (e.g., us-east-1a → us-east-1b) | 1-2 ms |
| Cross-region same continent (us-east → us-west) | 30-70 ms |
| Cross-continent (US → Europe) | 80-120 ms |
| Cross-continent (US → Asia) | 150-250 ms |
| Worst case (South America → Southeast Asia) | 300-400 ms |

### Database Operation Latency

| Operation | Latency |
|-----------|---------|
| Redis GET (same datacenter) | 0.1-0.5 ms |
| Redis SET (same datacenter) | 0.1-0.5 ms |
| PostgreSQL simple SELECT by PK (indexed) | 0.5-2 ms |
| PostgreSQL INSERT (single row, with WAL fsync) | 1-5 ms |
| PostgreSQL complex JOIN query | 10-100 ms |
| Elasticsearch simple query | 5-50 ms |
| DynamoDB single-item read | 1-5 ms |
| S3 GET (first byte) | 50-200 ms |

### HTTP / API Latency

| Operation | Latency |
|-----------|---------|
| DNS lookup (uncached) | 20-100 ms |
| DNS lookup (cached) | <1 ms |
| TLS handshake (TLS 1.3, 1-RTT) | 1 RTT = 1-150 ms |
| TLS handshake (TLS 1.2, 2-RTT) | 2 RTT = 2-300 ms |
| HTTP request to same-region service | 1-10 ms |
| HTTP request to cross-region service | 50-200 ms |
| CDN edge cache hit | 5-30 ms |
| CDN cache miss (origin fetch) | 50-500 ms |

---

## Throughput Numbers

### Server Throughput

| System / Operation | Throughput |
|--------------------|------------|
| Single-threaded HTTP server (simple) | 10K-50K req/sec |
| Nginx (static files, keep-alive) | 50K-100K req/sec |
| Nginx (reverse proxy to upstream) | 10K-50K req/sec |
| Go HTTP server (simple handler) | 50K-200K req/sec |
| Node.js HTTP server (async I/O) | 10K-50K req/sec |
| Java (Spring Boot, simple endpoint) | 10K-30K req/sec |

### Database Throughput

| System / Operation | Throughput |
|--------------------|------------|
| Redis (GET/SET, pipeline) | 100K-500K ops/sec |
| Redis (single command, no pipeline) | 50K-100K ops/sec |
| PostgreSQL (simple PK lookups) | 10K-50K queries/sec |
| PostgreSQL (INSERT, batched) | 10K-50K rows/sec |
| PostgreSQL (complex analytical query) | 1-100 queries/sec |
| MySQL/InnoDB (simple PK lookups) | 10K-50K queries/sec |
| DynamoDB (provisioned, per partition) | 3K reads or 1K writes/sec |
| Cassandra (single node) | 10K-50K ops/sec |
| Elasticsearch (bulk index) | 10K-50K docs/sec |
| ClickHouse (analytical scan) | 1-2B rows/sec (columnar) |

### Message Queue Throughput

| System / Operation | Throughput |
|--------------------|------------|
| Kafka producer (per broker) | 200K-1M msgs/sec |
| Kafka consumer (per partition) | 10K-100K msgs/sec |
| Kafka (per partition, sequential) | ~10 MB/sec write |
| RabbitMQ (per queue) | 10K-50K msgs/sec |
| Amazon SQS (standard) | unlimited (managed) |
| Amazon SQS (FIFO) | 3K msgs/sec (with batching) |

### Storage Throughput

| Medium | Sequential Read | Sequential Write | Random IOPS |
|--------|----------------|-----------------|-------------|
| NVMe SSD | 3-7 GB/s | 2-5 GB/s | 500K-1M |
| SATA SSD | 500-550 MB/s | 400-500 MB/s | 50K-100K |
| HDD (7200 RPM) | 100-200 MB/s | 80-150 MB/s | 100-200 |
| EBS gp3 (AWS) | up to 1 GB/s | up to 1 GB/s | 16K |
| EBS io2 (AWS) | up to 4 GB/s | up to 4 GB/s | 256K |
| S3 (per request) | ~100 MB/s | ~100 MB/s | N/A |

### Network Throughput

| Link | Bandwidth |
|------|-----------|
| 1 GbE (commodity) | 125 MB/s |
| 10 GbE (standard server) | 1.25 GB/s |
| 25 GbE (modern server) | 3.1 GB/s |
| 100 GbE (datacenter spine) | 12.5 GB/s |
| 400 GbE (hyperscaler fabric) | 50 GB/s |
| NVLink (GPU-to-GPU, H100) | 900 GB/s (bidirectional) |
| PCIe Gen5 x16 | 64 GB/s |

---

## GPU Numbers

### GPU Specifications (Inference-Relevant)

| Spec | A100 (80 GB) | H100 (80 GB SXM) | H200 (141 GB) |
|------|-------------|-------------------|----------------|
| Architecture | Ampere | Hopper | Hopper |
| HBM Capacity | 80 GB HBM2e | 80 GB HBM3 | 141 GB HBM3e |
| Memory Bandwidth | 2.0 TB/s | 3.35 TB/s | 4.8 TB/s |
| FP16 TFLOPS | 312 | 990 | 990 |
| INT8 TOPS | 624 | 1,979 | 1,979 |
| FP8 TFLOPS | N/A | 1,979 | 1,979 |
| TDP | 400W | 700W | 700W |
| Interconnect | NVLink 600 GB/s | NVLink 900 GB/s | NVLink 900 GB/s |
| Year | 2020 | 2022 | 2024 |

### GPU Cloud Pricing (Late 2025 / Early 2026)

Prices have dropped significantly from early 2024 due to increased supply:

| GPU | On-Demand ($/hr) | Spot/Preemptible ($/hr) | Reserved 1-yr ($/hr) |
|-----|-------------------|------------------------|---------------------|
| A100 40 GB | $1.50-2.00 | $0.60-1.00 | $1.00-1.40 |
| A100 80 GB | $2.00-2.50 | $0.80-1.20 | $1.30-1.70 |
| H100 80 GB | $2.85-3.50 | $1.20-2.00 | $2.00-2.50 |
| H200 141 GB | $4.00-5.50 | $2.00-3.00 | $3.00-4.00 |
| L40S 48 GB | $1.00-1.50 | $0.40-0.70 | $0.70-1.00 |

Note: H100 pricing dropped from ~$8/hr in early 2024 to $2.85-3.50/hr by late 2025 as supply from large cluster buildouts exceeded demand.

### LLM Inference Performance

| Model Size | GPUs Needed (FP16) | Decode Tokens/sec (per GPU set) | Time to First Token | Memory for Weights |
|-----------|-------------------|--------------------------------|--------------------|--------------------|
| 7B | 1× A100/H100 | 80-150 tok/s | 50-200 ms | ~14 GB |
| 13B | 1× A100/H100 | 40-80 tok/s | 100-300 ms | ~26 GB |
| 34B | 1× H100 80GB | 20-40 tok/s | 200-500 ms | ~68 GB |
| 70B | 2× A100/H100 (TP) | 20-40 tok/s | 300-800 ms | ~140 GB |
| 405B | 8× H100 (TP) | 5-15 tok/s | 500-2000 ms | ~810 GB |

TP = Tensor Parallelism. Decode throughput assumes continuous batching (vLLM/TGI). Batch size significantly affects throughput --- larger batches amortize memory reads.

### LLM Inference Cost

| Approach | Cost per 1M Output Tokens |
|----------|--------------------------|
| OpenAI GPT-4o (API, 2025) | $5-15 |
| Claude Sonnet 4.5 (API, 2025) | $15 |
| Self-hosted 70B on 2× H100 (on-demand) | $1-3 |
| Self-hosted 70B on 2× H100 (spot) | $0.30-0.80 |
| Self-hosted 7B on 1× A100 (on-demand) | $0.10-0.30 |
| Self-hosted 7B on 1× A100 (spot) | $0.03-0.10 |

Self-hosted costs assume ~80% GPU utilization. Real costs vary 2-5× based on batching efficiency, quantization, and utilization.

### Embedding Generation

| Model | GPU | Throughput | Dimensions |
|-------|-----|------------|------------|
| OpenAI text-embedding-3-small | API | ~3,000 embeddings/sec | 1,536 |
| OpenAI text-embedding-3-large | API | ~1,000 embeddings/sec | 3,072 |
| Open-source (e.g., BGE-large) | 1× A100 | 500-2,000 embeddings/sec | 1,024 |
| Open-source (e.g., E5-small) | 1× A100 | 2,000-5,000 embeddings/sec | 384-768 |

### KV-Cache Memory

```
KV-cache per token per layer = 2 × num_heads × head_dim × bytes_per_element

Example: Llama 70B (80 layers, 64 heads, head_dim=128, FP16)
  Per token: 2 × 64 × 128 × 2 bytes × 80 layers = 2.6 MB/token
  1024-token sequence: 2.6 MB × 1024 = 2.6 GB
  Max batch size (80GB GPU, 140GB for weights on 2 GPUs):
    Remaining memory per GPU ≈ 10 GB
    Max concurrent sequences ≈ 10GB / 2.6GB ≈ 3-4 (without PagedAttention)
    With PagedAttention: ~2× more due to reduced fragmentation
```

---

## Storage and Cost Numbers

### Cloud Storage Pricing (AWS, 2025/2026)

| Service | Cost | Notes |
|---------|------|-------|
| S3 Standard | $0.023/GB/month | First 50 TB/month |
| S3 Infrequent Access | $0.0125/GB/month | 30-day minimum |
| S3 Glacier Instant | $0.004/GB/month | Millisecond retrieval |
| S3 Glacier Deep | $0.00099/GB/month | 12-hour retrieval |
| EBS gp3 | $0.08/GB/month | 3K baseline IOPS, up to 16K provisioned |
| EBS io2 | $0.125/GB/month + $0.065/IOPS | Up to 256K IOPS |
| EFS (Standard) | $0.30/GB/month | Managed NFS |

### Cloud Storage API Costs

| Operation | Cost |
|-----------|------|
| S3 PUT/POST/LIST | $0.005 per 1,000 requests |
| S3 GET/SELECT | $0.0004 per 1,000 requests |
| S3 data transfer out (first 100 GB) | Free |
| S3 data transfer out (next 10 TB) | $0.09/GB |
| S3 data transfer out (next 40 TB) | $0.085/GB |
| Cross-region replication | $0.02/GB transferred |

### Cloud Compute Pricing (AWS, 2025/2026)

| Instance Type | vCPUs | RAM | Cost (on-demand) | Typical Use |
|---------------|-------|-----|-------------------|-------------|
| t3.micro | 2 | 1 GB | $0.0104/hr | Dev/test |
| m6i.xlarge | 4 | 16 GB | $0.192/hr | General purpose |
| m6i.4xlarge | 16 | 64 GB | $0.768/hr | Application server |
| r6i.4xlarge | 16 | 128 GB | $1.008/hr | Memory-intensive (Redis, in-memory DB) |
| c6i.8xlarge | 32 | 64 GB | $1.36/hr | Compute-intensive |
| i3.2xlarge | 8 | 61 GB | $0.624/hr | Storage-optimized (local NVMe) |

### Managed Database Pricing (AWS RDS, 2025/2026)

| Instance | vCPUs | RAM | Cost (on-demand) |
|----------|-------|-----|-------------------|
| db.t3.micro | 2 | 1 GB | $0.017/hr |
| db.r6g.large | 2 | 16 GB | $0.26/hr |
| db.r6g.2xlarge | 8 | 64 GB | $1.04/hr |
| db.r6g.8xlarge | 32 | 256 GB | $4.15/hr |
| db.r6g.16xlarge | 64 | 512 GB | $8.30/hr |

Add ~30% for Multi-AZ deployment (automatic failover replica).

### Managed Service Costs

| Service | Cost Model |
|---------|------------|
| ElastiCache Redis (r6g.large) | ~$0.25/hr per node |
| MSK (Kafka, kafka.m5.large) | ~$0.21/hr per broker |
| OpenSearch (m6g.large) | ~$0.17/hr per node |
| DynamoDB (on-demand) | $1.25/1M write units, $0.25/1M read units |
| CloudFront (CDN) | $0.085/GB (first 10 TB) |
| Lambda | $0.20/1M requests + $0.0000166667/GB-second |

---

## Capacity Reference Points

### "What Can One Machine Handle?"

| Workload | Single Server Capacity |
|----------|-----------------------|
| Static file serving (Nginx) | 50K-100K req/sec |
| Simple API (Go/Rust) | 50K-200K req/sec |
| Simple API (Java/Python) | 10K-50K req/sec |
| PostgreSQL (simple queries) | 10K-50K queries/sec |
| PostgreSQL (complex queries) | 100-1K queries/sec |
| Redis (in-memory ops) | 100K-500K ops/sec |
| Kafka (per broker, produce) | 200K-1M msgs/sec |
| Kafka (per broker, throughput) | 200-600 MB/sec |
| Elasticsearch (search queries) | 1K-10K queries/sec |
| Elasticsearch (bulk indexing) | 10K-50K docs/sec |

### "When Do You Need to Shard?"

| Resource | Single Instance Limit | Time to Shard |
|----------|----------------------|---------------|
| PostgreSQL table rows | ~1B rows (manageable), >10B gets painful | When single-query latency degrades |
| PostgreSQL storage | ~10 TB practical | When backup/restore takes too long |
| Redis dataset | ~100 GB per instance | When eviction rate is too high |
| Elasticsearch index | ~50 GB per shard | When search latency exceeds targets |
| Kafka partition | ~1 TB practical | When retention can't keep up |
| MongoDB collection | ~1B documents | When working set exceeds RAM |

### Connection Limits

| System | Max Concurrent Connections |
|--------|--------------------------|
| PostgreSQL (recommended) | 100-300 (degrades above 500) |
| MySQL | 500-1000 (thread-per-connection) |
| Redis | 10K (default), 65K (tunable) |
| Nginx | 10K-100K (event-driven) |
| Single server (file descriptors) | 65K (default), 1M+ (tunable) |
| PgBouncer (per instance) | 10K+ client connections → 100-300 PG connections |

---

## Availability Numbers

| Nines | Percentage | Downtime/Year | Downtime/Month |
|-------|------------|---------------|----------------|
| 2 nines | 99% | 3.65 days | 7.2 hours |
| 3 nines | 99.9% | 8.76 hours | 43.8 minutes |
| 3.5 nines | 99.95% | 4.38 hours | 21.9 minutes |
| 4 nines | 99.99% | 52.6 minutes | 4.38 minutes |
| 5 nines | 99.999% | 5.26 minutes | 26.3 seconds |

### Compound Availability

```
Serial:   A_total = A1 × A2 × A3
Parallel: A_total = 1 - (1 - A)^n

Example: 3 services in series, each 99.9%
  0.999³ = 99.7% (less than any individual)

Example: 2 replicas in parallel, each 99.9%
  1 - (0.001)² = 99.9999% (much better than individual)
```

---

## Quick Estimation Cheat Sheet

### Time Conversions

```
1 day   ≈ 100K seconds     (exact: 86,400)
1 month ≈ 2.5M seconds     (exact: 2,592,000)
1 year  ≈ 30M seconds      (exact: 31,536,000)
```

### Request Rate Conversions

```
1M requests/day     ≈ 12 req/sec
10M requests/day    ≈ 120 req/sec
100M requests/day   ≈ 1,200 req/sec
1B requests/day     ≈ 12,000 req/sec
Peak ≈ 2-3× average
```

### Storage Quick Math

```
1 KB × 1M records  = 1 GB
1 KB × 1B records  = 1 TB
1 MB × 1M records  = 1 TB
1 MB × 1B records  = 1 PB
With 3× replication: multiply by 3
```

### Bandwidth Quick Math

```
1 KB × 1K req/sec = 1 MB/s ≈ 8 Mbps
1 KB × 1M req/sec = 1 GB/s ≈ 8 Gbps
10 KB × 100K req/sec = 1 GB/s ≈ 8 Gbps
```

### Cost Quick Math

```
1 TB on S3 = $23/month
1 TB on EBS = $80/month
1 PB on S3 = $23K/month
1 server (m6i.xlarge) = $140/month
1 H100 GPU (on-demand) = $2,100-2,500/month
1 A100 GPU (on-demand) = $1,500-1,800/month
```

## Connections

- **[[estimation|Estimation Methodology]]** --- the 4-step method for using these numbers in calculations
- **[[exercises/estimation_drills|Estimation Drills]]** --- practice problems that apply these reference numbers
- **[[../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01.02 — Memory]]** --- cache hierarchy, TLB, page sizes
- **[[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03.01 — Storage Engines]]** --- SSD vs HDD implications for B-tree vs LSM
- **[[../../part_2_modern_systems/05_ai_ml_systems/01_gpu_fundamentals/gpu_fundamentals|Module 05.01 — GPU Fundamentals]]** --- GPU specs, memory bandwidth, FLOPS
- **[[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Module 05.03 — Inference Serving]]** --- KV-cache sizing, batching throughput
- **[[../../part_3_building_blocks/07_building_blocks/02_caching|Module 07.02 — Caching]]** --- Redis/Memcached throughput numbers
- **[[../../part_3_building_blocks/07_building_blocks/03_message_queues|Module 07.03 — Message Queues]]** --- Kafka/RabbitMQ throughput numbers
