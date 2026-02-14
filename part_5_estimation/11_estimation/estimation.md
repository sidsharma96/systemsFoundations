# Estimation

Back-of-envelope calculations help ground system design in reality. Knowing the right order of magnitude prevents over-engineering and under-engineering.

## Learning Objectives

After completing this section, you will be able to:

1. Quickly estimate storage, bandwidth, and compute requirements
2. Use latency numbers to identify bottlenecks
3. Calculate infrastructure needs for given traffic

## Essential Numbers

### Powers of 2

| Power | Value | Approx | Name |
|-------|-------|--------|------|
| 10 | 1,024 | ~1K | Thousand |
| 20 | 1,048,576 | ~1M | Million |
| 30 | 1,073,741,824 | ~1B | Billion |
| 40 | | ~1T | Trillion |

### Data Size Reference

| Unit | Size |
|------|------|
| char | 1 byte |
| int | 4 bytes |
| long | 8 bytes |
| UUID | 16 bytes |
| MD5 hash | 16 bytes |
| SHA-256 | 32 bytes |
| Timestamp | 8 bytes |
| IPv4 address | 4 bytes |
| IPv6 address | 16 bytes |

### Typical Data Sizes

| Item | Size |
|------|------|
| Tweet | ~300 bytes |
| Metadata for a photo | ~1 KB |
| HTML page | ~100 KB |
| JPEG image | ~300 KB |
| 1 minute video (HD) | ~100 MB |
| 1 hour video (HD) | ~5 GB |

### Latency Numbers (2024)

```
L1 cache reference                      1 ns
L2 cache reference                      4 ns
Branch mispredict                       3 ns
Mutex lock/unlock                      17 ns
Main memory reference                 100 ns
Compress 1KB with Zippy            2,000 ns = 2 us
SSD random read                   16,000 ns = 16 us
Read 1 MB sequentially from SSD   49,000 ns = 49 us
Round trip within datacenter     500,000 ns = 500 us = 0.5 ms
Read 1 MB sequentially from disk  825,000 ns = 825 us
Disk seek                       2,000,000 ns = 2 ms
Send packet CA -> Netherlands -> CA 150,000,000 ns = 150 ms
```

**Key insights**:
- Memory is ~100x faster than SSD
- SSD is ~50x faster than HDD
- Network within datacenter: ~0.5 ms
- Network across continents: ~150 ms

### Throughput Numbers

| Operation | Throughput |
|-----------|------------|
| SSD sequential write | 500 MB/s |
| SSD sequential read | 550 MB/s |
| HDD sequential write | 100 MB/s |
| 1 Gbps network | 125 MB/s |
| 10 Gbps network | 1.25 GB/s |

### Server Capacity

| Resource | Typical Capacity |
|----------|------------------|
| CPU cores | 32-128 |
| RAM | 256 GB - 1 TB |
| SSD | 1-10 TB |
| Network | 10-100 Gbps |
| Web server QPS (simple) | 10K-100K |
| Database QPS (complex queries) | 1K-10K |

## Estimation Techniques

### Traffic Estimation

```
Daily Active Users (DAU): 100M
Actions per user per day: 10
Total daily actions: 1B

Requests per second (RPS):
  1B / (24 * 3600) = 1B / 86400 ≈ 12,000 RPS

Peak RPS (2-3x average):
  ~30,000 RPS
```

### Storage Estimation

```
New users per day: 1M
Data per user: 10 KB
Daily storage: 10 GB

Annual storage: 10 GB * 365 = 3.65 TB

With 3x replication: ~11 TB/year
5-year projection: ~55 TB
```

### Bandwidth Estimation

```
Read requests: 1M/day
Average response: 100 KB
Daily outbound: 100 GB

Bandwidth:
  100 GB / 86400 s = 1.16 MB/s = ~10 Mbps (average)
  Peak (3x): ~30 Mbps
```

### Number of Servers

```
Peak QPS: 30,000
Server capacity: 1,000 QPS

Servers needed: 30 (plus redundancy)
With 2x redundancy: 60 servers
```

## Practice Problems

### Problem 1: Twitter-scale

```
Given:
- 300M monthly active users
- 50% are daily active
- Each user views 100 tweets/day
- Average tweet: 300 bytes

Calculate:
a) Daily tweet views
b) Peak QPS for tweet delivery
c) Daily bandwidth for serving tweets
```

### Problem 2: YouTube-scale

```
Given:
- 2B monthly users
- Average watch time: 40 min/day
- Average video: 720p (2.5 Mbps bitrate)
- 500 hours of video uploaded per minute

Calculate:
a) Daily bandwidth for streaming
b) Daily storage for new uploads
c) Annual storage growth
```

### Problem 3: WhatsApp-scale

```
Given:
- 2B users
- 100B messages/day
- Average message: 100 bytes
- 15% are images (avg 200 KB)

Calculate:
a) Storage per day for messages
b) Storage per day for images
c) Peak messages per second
```

## Estimation Cheat Sheet

### Quick Conversions

```
1 day = 86,400 seconds ≈ 100K seconds
1 month ≈ 2.5M seconds
1 year ≈ 30M seconds

1 million requests/day ≈ 12 requests/second
1 billion requests/day ≈ 12,000 requests/second
```

### Rule of Thumb for Caching

```
80/20 rule: 20% of data serves 80% of requests
Cache size: Store 20% of daily data

If daily data = 100 GB
Cache need ≈ 20 GB
With overhead: 30-50 GB
```

## Connections to Other Modules

- **[[../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Module 06.01 — Monitoring & Metrics]]**: Estimation reference numbers directly inform SLO definitions (99.9% = 43.2 min/month downtime), alert thresholds (what latency is "normal" for a cache hit vs a DB query), and capacity planning (when to scale before saturation)
- **[[../../part_2_modern_systems/06_observability_operations/04_production_debugging/production_debugging|Module 06.04 — Production Debugging]]**: Knowing normal reference numbers is how you spot anomalies during debugging — if an SSD read takes 10ms instead of 16μs, that's a 600x deviation indicating hardware degradation or queueing
- **[[../../part_4_design_practice/08_high_level_design/high_level_design|Module 08 — Design Exercises]]**: Every design exercise requires estimation for scale parameters, storage needs, bandwidth, and server count

## References

- "Numbers Everyone Should Know" - Jeff Dean
- "Napkin Math" - Simon Eskildsen

## Exercises

1. **[estimation_practice.md](./exercises/estimation_practice.md)**: Practice estimation problems
