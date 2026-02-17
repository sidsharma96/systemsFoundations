# Estimation Drills

19 back-of-envelope estimation exercises. For each one: read the question, state your assumptions, attempt the calculation on paper, then check against the walk-through.

The goal is not matching the exact answer. The goal is being within 2-5× of the right order of magnitude and following a structured approach.

**How to use these drills:**
1. Cover the walk-through (it's in a collapsible section)
2. Set a timer for 3-5 minutes
3. Write your assumptions and calculation on paper
4. Uncover the walk-through and compare
5. Focus on where your reasoning differed, not where your arithmetic differed

---

## Drill 1: Twitter Home Timeline Storage

**Question**: Twitter has 300M monthly active users, with 50% daily active. Each user sees a home timeline of 200 tweets per day. Tweets average 300 bytes of text plus 1 KB of metadata. How much storage is needed per day to serve all home timelines if you pre-compute (fan-out-on-write) each user's timeline?

**Key assumptions to state:**
- What fraction of users are daily active?
- How many tweets per timeline?
- Do you store full tweet content or just tweet IDs in the timeline?
- How much replication?

**Hints**: Think about whether you store full tweets or just pointers (tweet IDs). A tweet ID is 8 bytes. The answer changes dramatically based on this choice.

<details>
<summary>Walk-through calculation</summary>

**Approach**: Fan-out-on-write means pre-computing each user's timeline.

**If storing tweet IDs only (the typical approach):**
- DAU: 150M (50% of 300M)
- Tweets per timeline: 200
- Size per entry: tweet_id (8 bytes) + metadata (timestamp 8 bytes, score 4 bytes) = 20 bytes
- Storage per user timeline: 200 × 20 bytes = 4 KB
- Total daily: 150M × 4 KB = 600 GB

**If storing full tweet content (naive approach):**
- Size per tweet in timeline: 300 bytes (text) + 1 KB (metadata) = 1.3 KB
- Storage per user timeline: 200 × 1.3 KB = 260 KB
- Total daily: 150M × 260 KB = 39 TB

**With 3× replication**: 600 GB × 3 = 1.8 TB (IDs) or 39 TB × 3 = 117 TB (full content)

**Sanity check**: Twitter's actual approach uses Redis sorted sets storing tweet IDs, with tweet content looked up separately. The ~600 GB (pre-replication) for timeline caches fits comfortably in a Redis cluster. The 39 TB approach would be prohibitively expensive in Redis — this is why they store IDs, not content.

**The "so what?"**: This estimate explains the fan-out-on-write architecture. At 600 GB for timeline caches, a Redis cluster of ~60 nodes (10 GB each) handles it. This is feasible. Fan-out-on-write works for most users. For celebrities with millions of followers, the fan-out cost is too high (writing to 10M+ timelines per tweet), which is why Twitter uses a hybrid approach.

</details>

---

## Drill 2: YouTube Daily Storage Growth

**Question**: YouTube receives 500 hours of video uploaded per minute. Assume video is stored in 3 quality levels (480p at 1 Mbps, 720p at 2.5 Mbps, 1080p at 5 Mbps). How much new storage does YouTube need per day? Per year?

**Key assumptions to state:**
- Number of quality levels / bitrates
- Whether all uploads are transcoded to all levels
- Replication factor
- Whether you account for the original upload too

**Hints**: Convert hours of video to seconds, multiply by bitrate (in bits/sec), convert to bytes. Remember: 8 bits = 1 byte.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Daily upload volume in seconds**
- 500 hours/minute × 60 minutes/hour × 24 hours/day
- = 500 × 1,440 = 720,000 hours/day
- = 720,000 × 3,600 = 2.6 billion seconds of video per day

**Step 2: Storage per second of video (all quality levels)**
- 480p: 1 Mbps = 125 KB/sec
- 720p: 2.5 Mbps = 312.5 KB/sec
- 1080p: 5 Mbps = 625 KB/sec
- Total per second: 125 + 312.5 + 625 ≈ 1,063 KB/sec ≈ 1 MB/sec

**Step 3: Daily storage**
- 2.6B seconds × 1 MB/second = 2.6 PB/day

**Step 4: With 3× replication**
- 2.6 PB × 3 = 7.8 PB/day

**Step 5: Annual**
- 7.8 PB/day × 365 = 2,847 PB ≈ 2.8 EB/year

**Sanity check**: Reports estimate YouTube stores over 1 exabyte total. Our ~2.8 EB/year growth (with replication) seems aggressive but plausible — YouTube aggressively uses tiered storage (hot → warm → cold) and not all videos are stored at all quality levels forever. The raw upload rate is accurate; actual storage growth is likely 1-3 EB/year after deduplication, compression improvements, and lifecycle policies.

**The "so what?"**: At this scale, object storage (like Google's Colossus) is the only option. No database handles this. Storage cost on S3 equivalent: 2.6 PB × $23/TB/month = $60K/day ≈ $22M/year. YouTube uses custom infrastructure, not S3, but the cost magnitude is correct.

</details>

---

## Drill 3: WhatsApp Message Throughput

**Question**: WhatsApp handles 100 billion messages per day. 85% are text (average 100 bytes), 10% are images (average 200 KB), and 5% are video (average 5 MB). What's the peak messages-per-second? What's the daily storage? What bandwidth is required?

**Key assumptions to state:**
- Peak-to-average ratio
- End-to-end encryption overhead
- Whether you count both send and receive as separate operations

**Hints**: Start with QPS from daily volume. Then calculate storage separately for each message type. Bandwidth = QPS × average message size.

<details>
<summary>Walk-through calculation</summary>

**Peak QPS:**
- Average QPS: 100B / 86,400 sec ≈ 1.16M messages/sec
- Peak (2× average): ~2.3M messages/sec

**Daily storage by type:**
- Text: 85B msgs × 100 bytes = 8.5 TB
- Images: 10B msgs × 200 KB = 2,000 TB = 2 PB
- Video: 5B msgs × 5 MB = 25,000 TB = 25 PB
- **Total: ~27 PB/day**

**With 3× replication: ~81 PB/day**

**Bandwidth (average):**
- Total data per day: 27 PB
- Average bandwidth: 27 PB / 86,400 sec = 312 TB/sec... wait, that can't be right.

**Correction**: 27 PB = 27,000 TB = 27,000,000 GB
- 27,000,000 GB / 86,400 sec ≈ 312 GB/sec ≈ 2.5 Tbps average
- Peak (2×): ~5 Tbps

**Sanity check**: Meta reportedly has tens of Tbps of network capacity across its datacenters. 2.5 Tbps for WhatsApp alone is substantial but feasible for a company of Meta's scale. The storage is dominated by video (25 PB/day, 93% of total) — this is why WhatsApp implemented auto-delete and storage management features.

**The "so what?"**: The storage is dominated by media, not text (27 PB vs 8.5 TB — a 3,000× difference). This means: (1) media storage should be on object storage (not database), (2) text messages can live in a database or Kafka, (3) bandwidth optimization (compression, adaptive quality) matters enormously for the media path.

</details>

---

## Drill 4: Redis Cluster Sizing for Session Store

**Question**: Your application has 50M daily active users. Each user session is 2 KB (user profile, preferences, auth token). Sessions expire after 30 minutes of inactivity, but a user may have multiple sessions (mobile + web, average 1.5 sessions per user). What Redis cluster size do you need?

**Key assumptions to state:**
- Peak concurrent sessions (not all 50M are online simultaneously)
- Session size including Redis overhead
- Replication factor for Redis cluster

**Hints**: Not all 50M DAU are online at the same time. Think about the peak concurrency ratio. Also, Redis has per-key overhead (~100 bytes for metadata).

<details>
<summary>Walk-through calculation</summary>

**Step 1: Peak concurrent users**
- 50M DAU, but users aren't all online simultaneously
- Typical peak concurrency: ~10-20% of DAU
- Peak concurrent users: 50M × 0.15 = 7.5M
- Sessions per user: 1.5
- Peak concurrent sessions: 7.5M × 1.5 = 11.25M ≈ 11M

**Step 2: Memory per session**
- Session data: 2 KB
- Redis overhead per key (hash table entry, SDS string, metadata): ~100 bytes
- Total per session: ~2.1 KB

**Step 3: Total memory**
- 11M sessions × 2.1 KB = 23.1 GB

**Step 4: Redis cluster sizing**
- Redis practical memory: ~75% of physical (leave room for fragmentation, COW during snapshot)
- Effective memory per node: if using 32 GB instances, usable = 24 GB
- Nodes needed for data: 23.1 GB / 24 GB ≈ 1 node

**Step 5: With replication**
- 1 primary + 1 replica = 2 nodes minimum
- For availability across AZs: 1 primary + 2 replicas = 3 nodes
- Total: 3 × 32 GB Redis instances

**Sanity check**: 23 GB of session data fits in a single large Redis instance (r6g.2xlarge with 52 GB). With replication, 3 nodes. AWS ElastiCache: 3 × r6g.xlarge ($0.25/hr each) ≈ $550/month. Very reasonable for 50M DAU.

**The "so what?"**: Session storage is a surprisingly small problem even at 50M DAU. The key insight is that peak concurrent sessions (~11M) is much smaller than total DAU. This is why Redis works well for sessions — the dataset fits comfortably in memory.

</details>

---

## Drill 5: Kafka Cluster for Event Streaming

**Question**: Your analytics platform ingests events from 1,000 microservices. Average event size is 500 bytes. Total throughput: 500K events/sec at peak. Events must be retained for 7 days. How many Kafka brokers do you need? How much disk?

**Key assumptions to state:**
- Messages per second and size
- Replication factor
- Retention period
- Partition count (for parallelism)
- Broker throughput capacity

**Hints**: Kafka throughput is typically network-bound. A single broker handles 200-600 MB/sec of throughput. Disk = daily volume × retention days × replication factor.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Throughput in MB/sec**
- 500K events/sec × 500 bytes = 250 MB/sec of ingest
- With replication factor 3: each message is written 3 times
- Total disk write throughput: 250 MB/sec × 3 = 750 MB/sec

**Step 2: Broker count for throughput**
- Single broker: ~200-400 MB/sec write throughput (practical)
- Brokers needed for throughput: 750 / 300 ≈ 3 brokers
- With headroom (60% utilization target): 3 / 0.6 = 5 brokers

**Step 3: Partition count**
- Consumer parallelism: need enough partitions for consumer groups
- Rule of thumb: 10-20 partitions per broker for this throughput
- Total partitions: ~50-100

**Step 4: Disk for 7-day retention**
- Raw data per day: 250 MB/sec × 86,400 sec = 21.6 TB/day
- With 3× replication: 64.8 TB/day
- 7-day retention: 64.8 × 7 = 453.6 TB total

**Step 5: Disk per broker**
- 453.6 TB / 5 brokers = ~91 TB per broker
- Using 10 TB disks: 10 disks per broker (or use i3 instances with local NVMe)

**Sanity check**: Confluent recommends 6-12 TB per broker for typical workloads. Our 91 TB per broker is very high, suggesting we may need more brokers for disk distribution. With 15 brokers instead: 30 TB/broker (3 × 10 TB disks) — more manageable. So the answer is ~10-15 brokers.

**Revised**: 10-15 Kafka brokers, each with 30-50 TB of disk, handling 500K events/sec with 7-day retention.

**The "so what?"**: Kafka sizing is typically driven by disk (retention × throughput × replication), not CPU or memory. The replication factor 3 triples your storage needs. This is why many teams use tiered storage (Kafka's tiered storage feature offloads old segments to S3) to reduce broker disk requirements.

</details>

---

## Drill 6: CDN Bandwidth for a News Site

**Question**: A major news site serves 500M page views per day. Each page loads 2 MB of assets (HTML, CSS, JS, images). The CDN cache hit ratio is 95%. What bandwidth does the CDN need? What bandwidth hits the origin?

**Key assumptions to state:**
- Peak-to-average ratio (news sites are very spiky)
- Cache hit ratio
- Whether assets are already compressed (gzip)

**Hints**: Total bandwidth = page views × page size. CDN handles 95%, origin handles 5%. News sites have much higher peak-to-average ratios than typical sites (breaking news events).

<details>
<summary>Walk-through calculation</summary>

**Step 1: Average bandwidth**
- 500M page views/day × 2 MB per page = 1,000 TB/day = 1 PB/day
- Average bandwidth: 1 PB / 86,400 sec ≈ 11.6 GB/sec ≈ 93 Gbps

**Step 2: Peak bandwidth**
- News sites: peak = 5-10× average (breaking news)
- Peak: 93 Gbps × 5 = ~465 Gbps
- Round to: ~500 Gbps peak

**Step 3: CDN bandwidth (95% cache hit)**
- CDN serves: 500 Gbps × 0.95 = 475 Gbps
- Origin receives: 500 Gbps × 0.05 = 25 Gbps

**Step 4: Origin servers for bandwidth**
- Each server: 10 Gbps NIC
- Servers needed for bandwidth alone: 25 / 10 = 3 servers
- With headroom: ~5-8 origin servers

**Step 5: Cost**
- CDN egress: ~$0.02/GB at this scale (volume discount)
- Daily CDN egress: 1 PB × 0.95 = 950 TB ≈ $19K/day ≈ $570K/month
- With aggressive CDN pricing (enterprise): ~$200-300K/month

**Sanity check**: Major CDN providers (Cloudflare, Fastly, Akamai) serve multi-Tbps total. A single large customer at 500 Gbps peak is significant but well within CDN capacity. The cost (~$200-300K/month) is typical for a top-50 news site.

**The "so what?"**: The 95% cache hit ratio means your origin only sees 25 Gbps — a few servers can handle it. Without a CDN, you'd need 50+ origin servers just for bandwidth, plus the latency would be terrible. This is why every content-heavy site uses a CDN. The CDN cost ($200-300K/month) is far less than the infrastructure cost of serving from origin.

</details>

---

## Drill 7: PostgreSQL Sharding Decision

**Question**: Your SaaS application stores customer data. You have 10M customers, each with an average of 10K rows (orders, events, records). Average row size is 500 bytes. The database grows by 2% per month. You're currently on a single PostgreSQL instance. When will you need to shard?

**Key assumptions to state:**
- Current data size
- Growth rate
- PostgreSQL single-instance practical limits
- Query patterns (do customers query only their own data?)

**Hints**: Calculate current size, project growth, and compare against PostgreSQL limits (typically ~1-5 TB for good performance, up to 10 TB with careful management). Consider whether you need to shard at all.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Current data size**
- 10M customers × 10K rows × 500 bytes = 50 TB of raw data
- Wait — let's recheck: 10M × 10K = 100B rows. 100B × 500 bytes = 50 TB.

**Step 2: With indexes and overhead**
- Indexes: ~30% of data = 15 TB
- MVCC overhead (dead tuples, bloat): ~20% = 10 TB
- WAL and temp space: ~5 TB
- Total: ~80 TB

**Step 3: PostgreSQL limits**
- Single instance practical limit: ~5-10 TB for good performance
- At 80 TB: already well beyond single-instance capacity
- **You need to shard NOW (or yesterday)**

**Step 4: Growth projection**
- 2% monthly growth = 27% annual growth (compound)
- Year 1: 80 TB → 102 TB
- Year 2: 102 TB → 129 TB
- Year 3: 129 TB → 164 TB

**Step 5: Sharding strategy**
- Shard key: customer_id (each customer's data stays together)
- Shard count: 80 TB / 5 TB per shard = 16 shards minimum
- With growth headroom: start with 32 shards
- Each shard: 80 TB / 32 = 2.5 TB (comfortable)

**Sanity check**: 100B rows across 32 PostgreSQL instances = ~3B rows per shard. PostgreSQL handles 1-10B rows per table well with proper indexing. 2.5 TB per shard is comfortable. The customer_id shard key ensures no cross-shard queries for typical operations.

**The "so what?"**: The answer isn't "in X months" — it's "you already need to shard." At 50 TB of raw data, a single PostgreSQL instance is unworkable. The sharding decision should have happened at ~2-5 TB. This illustrates why estimation matters early: if you'd estimated 50 TB at the start, you'd have designed for sharding from day one.

</details>

---

## Drill 8: Notification System Delivery Rate

**Question**: Your notification system serves 100M users. On average, each user receives 20 notifications per day across push, email, and SMS. Breakdown: 80% push, 15% email, 5% SMS. What's the peak notification delivery rate? What infrastructure do you need for each channel?

**Key assumptions to state:**
- Peak-to-average ratio
- Delivery latency requirements per channel
- Batch vs real-time delivery

**Hints**: Push notifications go through APNs/FCM (which have rate limits). Email has different throughput characteristics than push. SMS is the most expensive and slowest channel.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Daily volume by channel**
- Total: 100M × 20 = 2B notifications/day
- Push: 2B × 0.80 = 1.6B/day
- Email: 2B × 0.15 = 300M/day
- SMS: 2B × 0.05 = 100M/day

**Step 2: Peak QPS by channel**
- Average total QPS: 2B / 86,400 ≈ 23K/sec
- Peak (3× for notifications — spiky around events): ~70K/sec
- Push peak: 70K × 0.80 = 56K/sec
- Email peak: 70K × 0.15 = 10.5K/sec
- SMS peak: 70K × 0.05 = 3.5K/sec

**Step 3: Infrastructure per channel**

*Push (APNs/FCM):*
- APNs: can handle ~100K notifications/sec per connection, need few connections
- FCM: similar throughput, HTTP/2 based
- Internal queue: Kafka topic with enough partitions for 56K/sec
- Push workers: 56K/sec ÷ 5K/sec per worker ≈ 12 workers

*Email (SES/SendGrid):*
- AWS SES: ~500 emails/sec baseline (can request increase to 50K/sec)
- At 10.5K/sec peak: need SES production access or 3-5 email provider accounts
- Email workers: 10.5K/sec ÷ 2K/sec per worker ≈ 6 workers
- Template rendering adds latency: batch rendering helps

*SMS (Twilio/SNS):*
- Twilio: ~100 SMS/sec per phone number, need number pool
- At 3.5K/sec: need ~35 Twilio numbers in rotation
- SMS cost: $0.0075/SMS × 100M/day = $750K/day = **$22.5M/month**
- This is why companies aggressively limit SMS notifications

**Sanity check**: Major platforms send billions of push notifications daily. 1.6B/day is in the range of a top-10 app. The SMS cost ($22.5M/month) explains why companies push users toward push notifications and only use SMS for high-value actions (auth codes, payment confirmations).

**The "so what?"**: The cost distribution is wildly uneven. Push is essentially free (FCM/APNs don't charge per message). Email is cheap (~$0.10/1000 via SES = $30K/month for 300M). SMS is cripplingly expensive ($22.5M/month). This cost structure drives the product decision: minimize SMS, maximize push, use email as middle ground.

</details>

---

## Drill 9: LLM Inference GPU Fleet

**Question**: You're building an API that serves a 70B parameter LLM. Target throughput: 1,000 requests per second, with each request generating ~100 output tokens. What GPU fleet do you need? What's the cost?

**Key assumptions to state:**
- Model precision (FP16, INT8, INT4)
- GPU type (A100 vs H100)
- Tokens per second per GPU pair
- Batching efficiency
- Time-to-first-token requirements

**Hints**: A 70B FP16 model needs ~140 GB, requiring 2 GPUs (tensor parallelism). Throughput per GPU pair depends heavily on batch size and batching strategy. Continuous batching (vLLM) achieves much higher throughput than static batching.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Model memory requirements (FP16)**
- Parameters: 70B × 2 bytes (FP16) = 140 GB
- GPUs for weights: 140 GB / 80 GB per H100 = 2 H100s (tensor parallel pair)
- KV-cache per request at 1024 tokens: ~2.6 GB (see reference_numbers.md)
- Remaining memory per GPU pair for KV-cache: (160 - 140) GB = 20 GB
- Max concurrent requests per pair: 20 GB / 2.6 GB ≈ 7-8

**Step 2: Throughput per GPU pair**
- Decode speed (single request): ~30-40 tokens/sec per pair
- With continuous batching (batch of 8): ~150-200 tokens/sec aggregate
- Per request in batch: ~25-30 tokens/sec (slightly slower due to shared bandwidth)

**Step 3: Total throughput needed**
- 1,000 requests/sec × 100 tokens/request = 100,000 output tokens/sec

**Step 4: GPU pairs needed**
- Throughput per pair (continuous batching): ~150-200 tokens/sec
- GPU pairs: 100,000 / 175 ≈ 572 pairs = 1,144 H100s
- With headroom for TTFT and load variance (1.5×): ~1,716 H100s ≈ 860 pairs

**Step 5: Cost**
- On-demand H100: ~$3.00/hr
- 1,716 H100s × $3.00/hr = $5,148/hr
- Monthly: $5,148 × 730 hours = $3.76M/month
- Annual: ~$45M/year

**With INT8 quantization:**
- Model size halved: 70 GB (fits on 1 H100)
- Throughput ~1.8× higher (bandwidth savings)
- GPU count: ~1,716 / 1.8 / 2 ≈ 477 H100s
- Cost: ~$1.0M/month

**Sanity check**: Major AI companies (OpenAI, Anthropic) operate tens of thousands of GPUs. A 1,000 req/sec service for a 70B model requiring ~1,700 H100s at $45M/year is consistent with the scale of large API providers. Smaller companies would use INT4/INT8 quantization and smaller models to reduce cost by 5-10×.

**The "so what?"**: This estimate reveals why quantization matters so much: INT8 reduces cost from $3.76M/month to ~$1M/month. It also explains why API providers charge $5-15/M tokens for large models — the infrastructure is genuinely expensive. Self-hosted inference only makes sense at high utilization (>70%); otherwise, API pricing is more cost-effective.

</details>

---

## Drill 10: Chat Application Concurrent Connections

**Question**: A Slack-like chat application has 20M DAU. Users are connected via WebSocket while the app is open (average 4 hours/day). How many concurrent WebSocket connections at peak? How many servers do you need?

**Key assumptions to state:**
- What fraction of DAU is online simultaneously
- Average session duration
- Server capacity for WebSocket connections
- Memory per connection

**Hints**: WebSocket connections are long-lived. Each consumes memory on the server (kernel socket buffers, application state). A single server can handle 10K-100K concurrent connections depending on per-connection memory.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Peak concurrent connections**
- 20M DAU × 4 hours/day average session
- Assuming sessions spread across 16 active hours:
- Average concurrent: 20M × (4/16) = 5M concurrent
- Peak (during business hours, ~1.5× average): ~7.5M concurrent

**Step 2: Memory per connection**
- Kernel socket buffers: ~4 KB (reduced from default)
- Application state (user ID, subscriptions, buffers): ~2 KB
- Go/Node.js connection object overhead: ~2 KB
- Total per connection: ~8 KB

**Step 3: Memory for all connections**
- 7.5M × 8 KB = 60 GB total
- Per server (64 GB RAM, leaving 20 GB for OS/app): 44 GB usable
- Connections per server: 44 GB / 8 KB = 5.5M

Wait — that's more than our total. But we also need CPU for message routing.

**Step 4: CPU considerations**
- Each connection sends/receives ~1 message per second (average)
- 7.5M messages/sec total
- Single core: ~50K msg/sec (with JSON parsing, routing)
- Cores needed: 7.5M / 50K = 150 cores
- 32-core servers: 150 / 32 ≈ 5 servers for CPU

**Step 5: File descriptor limits**
- Linux default: 65K per process (tunable to 1M+)
- Practical per server: ~500K-1M connections
- Servers for FD: 7.5M / 500K = 15 servers

**Step 6: Final server count**
- Bottleneck is file descriptors/connections per server: 15 servers
- With redundancy (N+3): 18 servers
- Memory: 18 × 64 GB = 1.15 TB total (plenty)

**Sanity check**: Slack reportedly handles millions of concurrent connections. Discord has reported handling millions of concurrent voice+text connections. 15-20 servers for 7.5M connections is consistent with reports from companies running large WebSocket fleets using Go or Rust.

**The "so what?"**: WebSocket servers are typically connection-count-limited, not CPU or memory limited. The 500K connection-per-server limit comes from OS-level constraints (file descriptors, epoll scalability). This is why companies like Discord use custom server implementations in low-overhead languages (Rust, Go, Elixir) rather than frameworks with high per-connection overhead.

</details>

---

## Drill 11: Search Index Size

**Question**: An e-commerce site has 100M products. Each product has a title (100 chars), description (1,000 chars), 20 attribute fields (50 chars each), and 5 numeric fields. You're building an Elasticsearch index. How large is the index? How many Elasticsearch nodes do you need?

**Key assumptions to state:**
- Index overhead (inverted index is larger than raw data)
- Number of replicas
- Shard sizing strategy
- Whether you store the full document or just the index

**Hints**: Elasticsearch inverted indexes are typically 1.5-3× the raw text size due to term dictionaries, postings lists, and doc values. Plan for ~50 GB per shard (Elasticsearch recommendation).

<details>
<summary>Walk-through calculation</summary>

**Step 1: Raw document size**
- Title: 100 bytes
- Description: 1,000 bytes
- Attributes: 20 × 50 = 1,000 bytes
- Numeric fields: 5 × 8 = 40 bytes
- Metadata (timestamps, IDs): ~100 bytes
- Total per document: ~2,240 bytes ≈ 2.2 KB

**Step 2: Raw data volume**
- 100M documents × 2.2 KB = 220 GB

**Step 3: Index size**
- Elasticsearch overhead (inverted index, doc values, stored fields): ~2.5× raw
- Index size: 220 GB × 2.5 = 550 GB

**Step 4: Shard planning**
- Recommended shard size: 30-50 GB
- Primary shards: 550 GB / 40 GB = ~14 primary shards
- With 1 replica: 14 × 2 = 28 total shards

**Step 5: Node sizing**
- Rule of thumb: 2-3 shards per node, 30-50 GB heap, 50% of RAM for OS cache
- 64 GB RAM nodes: 32 GB heap + 32 GB file cache
- Each node holds ~80-120 GB of index data
- Nodes needed: 550 GB × 2 (replicas) / 100 GB per node = 11 nodes

**Step 6: With redundancy and search performance**
- 11 data nodes + 3 master nodes + 2 coordinating nodes = 16 nodes
- Round to: ~12-16 Elasticsearch nodes

**Cost**: 16 × m6i.4xlarge ($0.768/hr) ≈ $9K/month

**Sanity check**: E-commerce platforms with 100M products (Alibaba, Amazon scale) run Elasticsearch clusters with dozens to hundreds of nodes. Our ~16 nodes for search-only (not logging) is reasonable for a mid-size catalog.

**The "so what?"**: The 2.5× overhead from raw data to index size is critical to remember. 220 GB of product data becomes 1.1 TB of Elasticsearch storage (with replicas). This overhead means you should be selective about what you index — index the fields you search on, store the full document in the primary database.

</details>

---

## Drill 12: Video Conferencing Bandwidth

**Question**: A video conferencing service (like Zoom) has 10M concurrent meetings, averaging 4 participants each. Video bitrate: 1.5 Mbps per participant (720p). Audio: 64 Kbps. What total bandwidth does the service need? Should the architecture use peer-to-peer, SFU, or MCU?

**Key assumptions to state:**
- Forwarding architecture (P2P, SFU, MCU)
- Whether video is relayed through servers or sent directly
- Upload vs download asymmetry

**Hints**: In SFU (Selective Forwarding Unit) architecture, each participant sends one stream to the server, and the server forwards it to all other participants. Calculate upload and download separately.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Total participants**
- 10M meetings × 4 participants = 40M concurrent participants

**Step 2: Bandwidth per participant (SFU architecture)**

*Upload (each participant → server):*
- Video: 1.5 Mbps
- Audio: 64 Kbps
- Total upload: ~1.56 Mbps per participant

*Download (server → each participant):*
- Receives video from 3 other participants: 3 × 1.5 Mbps = 4.5 Mbps
- Receives audio from 3 others: 3 × 64 Kbps = 192 Kbps
- Total download: ~4.7 Mbps per participant

**Step 3: Total server bandwidth**
- Upload from all participants: 40M × 1.56 Mbps = 62.4 Pbps ingest
- Download to all participants: 40M × 4.7 Mbps = 188 Pbps egress
- Total: ~250 Pbps

That's an enormous number. Let's sanity check.

**Step 4: Sanity check and adjustment**
- 250 Pbps is unrealistic for a single provider. Zoom reportedly handles ~300M daily meeting participants (not all concurrent).
- 10M **concurrent** meetings is likely too high. Zoom at peak might have 1-3M concurrent meetings.
- Let's recalculate for 1M concurrent meetings (4M participants):
  - Upload: 4M × 1.56 Mbps = 6.24 Tbps
  - Download: 4M × 4.7 Mbps = 18.8 Tbps
  - Total: ~25 Tbps
- This is large but feasible for a major cloud provider.

**Step 5: Server count**
- Each media server: 10 Gbps NIC, handles ~2,000-3,000 participant streams
- Servers for 4M participants: 4M / 2,500 = 1,600 media servers
- Across regions (5-10 regions): 160-320 servers per region

**Architecture comparison:**
- **P2P (2-3 participants)**: Each sends to all others. Works for small meetings (no server bandwidth needed). Breaks at >4 participants (N² streams).
- **SFU (4-50 participants)**: Server relays streams. Linear bandwidth scaling. No transcoding (lower server CPU). This is what Zoom/Meet use.
- **MCU (large rooms)**: Server mixes all streams into one composite. Lower client download (1 stream). Much higher server CPU (transcoding). Used for webinars/large events.

**The "so what?"**: Video conferencing is dominated by egress bandwidth (3× ingest for a 4-person call). SFU architecture is the standard because it avoids expensive server-side transcoding while keeping bandwidth manageable. The architecture shifts to MCU (or simulcast + SFU) for large meetings because download bandwidth becomes unsustainable (50 × 1.5 Mbps = 75 Mbps per participant in a 50-person meeting).

</details>

---

## Drill 13: Object Storage Cost Projection

**Question**: Your company stores user-generated content: 10M users upload 5 photos per month (average 3 MB each) and 1 video per month (average 50 MB). Content is kept forever. What's the 5-year storage cost on S3? What's the monthly cost in year 5?

**Key assumptions to state:**
- S3 storage tier (Standard vs IA vs Glacier)
- Whether older content can be moved to cheaper tiers
- Access patterns (how often is old content viewed?)
- Whether you account for request costs

**Hints**: The gotcha is that storage accumulates. Year 1 data is still stored in year 5. Calculate the total accumulated storage, not just annual growth.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Monthly new storage**
- Photos: 10M users × 5 photos × 3 MB = 150 TB/month
- Videos: 10M users × 1 video × 50 MB = 500 TB/month
- Total new data: 650 TB/month

**Step 2: Accumulated storage over 5 years**
- Year 1: 650 TB × 12 = 7.8 PB
- Year 2: 7.8 + 7.8 = 15.6 PB
- Year 3: 15.6 + 7.8 = 23.4 PB
- Year 4: 23.4 + 7.8 = 31.2 PB
- Year 5: 31.2 + 7.8 = 39 PB
- Total at end of year 5: **39 PB**

**Step 3: Cost without lifecycle policy (all S3 Standard)**
- 39 PB = 39,000 TB
- Monthly cost: 39,000 TB × $23/TB = $897K/month in year 5
- 5-year total: average storage over 5 years ≈ 19.5 PB
  - Average monthly cost: 19,500 × $23 = $448K/month
  - 5-year total: $448K × 60 months = **$26.9M**

**Step 4: Cost with intelligent lifecycle policy**
- Hot (< 30 days, S3 Standard): 650 TB × $23/TB = $15K/month
- Warm (30 days - 1 year, S3 IA): ~7.8 PB × $12.50/TB = $97.5K/month (year 5)
- Cold (> 1 year, S3 Glacier Instant): ~31.2 PB × $4/TB = $124.8K/month (year 5)
- Year 5 monthly with lifecycle: $15K + $97.5K + $124.8K = **$237K/month**
- Savings: 74% reduction vs all-Standard

**Sanity check**: Instagram stores billions of photos. At 10M users, our system is mid-scale. The $237K/month with lifecycle management is reasonable for a company with 10M active users. The key insight is that lifecycle policies save ~74% — this is why every production system uses tiered storage.

**The "so what?"**: Storage cost grows linearly and never decreases (if you keep content forever). The critical architectural decision is lifecycle policy: move content to cheaper tiers based on access recency. Without this, costs spiral from $15K/month in month 1 to $897K/month in year 5.

</details>

---

## Drill 14: Rate Limiter Memory

**Question**: Your API serves 50M unique API keys. You implement a sliding window rate limiter allowing 100 requests per minute per key. You use Redis sorted sets (one per key, storing timestamps). How much Redis memory do you need at peak? Is this feasible?

**Key assumptions to state:**
- What fraction of API keys are active simultaneously
- Sorted set memory overhead per element
- Whether you need to handle all 50M keys concurrently

**Hints**: Not all 50M keys are active simultaneously. Think about peak concurrent active keys. Each sorted set element (timestamp) in Redis uses ~40-80 bytes including overhead.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Active keys at any moment**
- 50M total API keys
- Active in any given minute: ~5% = 2.5M keys (most keys are inactive)
- Peak concurrent active: ~5M keys (2× average for safety)

**Step 2: Memory per key**
- Sliding window: store last 100 request timestamps
- Each sorted set member: score (8 bytes) + member (timestamp string, ~15 bytes) + Redis overhead (~50 bytes per entry)
- Per entry: ~73 bytes
- Per key (100 entries): 73 × 100 = 7.3 KB
- Plus sorted set overhead (header): ~200 bytes
- Total per key: ~7.5 KB

**Step 3: Total memory**
- Active keys at peak: 5M
- Memory: 5M × 7.5 KB = 37.5 GB

**Step 4: Redis cluster sizing**
- 37.5 GB of data
- Redis usable memory (75% of physical): use 64 GB instances → 48 GB usable
- Nodes for data: 1 node (37.5 GB < 48 GB)
- With replicas: 3 nodes (1 primary + 2 replicas)

**Step 5: Could it be worse?**
- If ALL 50M keys were active (worst case):
- 50M × 7.5 KB = 375 GB — needs a 6-8 node Redis cluster
- Still feasible, but expensive

**Alternative: Fixed window counter**
- Store just a counter per key per window: 1 key × 16 bytes = 16 bytes per key
- 5M active keys × 16 bytes = 80 MB — dramatically less
- Trade-off: fixed window allows burst at window boundary; sliding window is smoother

**Sanity check**: Cloudflare and Stripe both run Redis-based rate limiters at this scale. Cloudflare handles billions of requests per day with a combination of in-memory and Redis-based rate limiting. Our 37.5 GB is well within a Redis cluster's capacity.

**The "so what?"**: The choice between sliding window (sorted set) and fixed window (counter) has a 500× difference in memory. For 5M keys: 37.5 GB vs 80 MB. If memory is tight, use fixed window or sliding window counter (approximation). If precision matters, pay the sorted set cost.

</details>

---

## Drill 15: MapReduce Job Duration

**Question**: You need to process 10 TB of log data to compute daily analytics. Each mapper processes 100 MB/sec. Reduce phase aggregates by user_id (100M unique users). You have a 200-node Hadoop cluster, each with 16 cores and 10 Gbps NIC. How long does the job take?

**Key assumptions to state:**
- Map parallelism (tasks per node)
- Shuffle/sort overhead
- Network bandwidth during shuffle
- Reduce parallelism

**Hints**: MapReduce has 3 phases: Map (embarrassingly parallel), Shuffle (network-intensive), Reduce (parallel by key). Shuffle is typically the bottleneck.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Map phase**
- Data: 10 TB
- Mappers per node: 16 (one per core)
- Total mapper slots: 200 × 16 = 3,200 concurrent mappers
- Each mapper: 100 MB/sec
- Aggregate map throughput: 3,200 × 100 MB/sec = 320 GB/sec
- Map time: 10 TB / 320 GB/sec = 31.25 seconds
- With overhead (task startup, splits, spills): ~2-3 minutes

**Step 2: Shuffle phase**
- Map output (assume 50% of input after filtering/projection): 5 TB
- Each node sends data to all other nodes (hash by user_id)
- Each node sends: 5 TB / 200 = 25 GB
- Each node receives: 5 TB / 200 = 25 GB
- Network per node: 10 Gbps = 1.25 GB/sec
- Send time: 25 GB / 1.25 GB/sec = 20 seconds per node
- But shuffle involves disk writes (merge sort) and all-to-all communication
- Practical shuffle time: 3-5× network time = 60-100 seconds ≈ 1.5-2 minutes

**Step 3: Reduce phase**
- 100M unique user_ids
- Reducers: ~3,200 (one per core)
- Users per reducer: 100M / 3,200 ≈ 31K users
- Each reducer processes its partition: ~1.5 GB of data
- At 100 MB/sec processing: 15 seconds per reducer
- Reduce phase: ~30 seconds with overhead

**Step 4: Total job time**
- Map: ~2-3 minutes
- Shuffle: ~2-3 minutes
- Reduce: ~1 minute
- **Total: ~5-7 minutes**

**Sanity check**: Large companies report MapReduce jobs on 10 TB taking 10-30 minutes on clusters of this size, depending on job complexity. Our 5-7 minutes is at the optimistic end, which makes sense for a relatively simple aggregation. Complex joins would take longer.

**The "so what?"**: The shuffle is the bottleneck, not map or reduce. This is why: (1) Spark keeps data in memory during shuffle (faster than Hadoop's disk-based shuffle), (2) combiner functions that reduce data before shuffle are critical, (3) network bandwidth between nodes limits job speed more than CPU.

</details>

---

## Drill 16: Ad Click Aggregation Storage and Compute

**Question**: An ad click aggregation system processes 200 billion click/impression events per day. Each raw event is 200 bytes. Events must be aggregated into per-advertiser, per-campaign, per-minute rollups for real-time dashboards and per-hour rollups for billing. Raw events are retained for 7 days, minute rollups for 30 days, and hourly rollups for 2 years. Estimate the storage and compute requirements.

**Key assumptions to state:**
- Number of unique advertisers and campaigns
- Aggregation ratio (how much smaller are rollups than raw data?)
- Ingestion throughput requirements
- Query latency targets for dashboards vs billing

**Hints**: Think about the cardinality of the aggregation key (advertiser × campaign × minute). This determines rollup size. The raw event volume is the dominant storage cost. See [[../../../part_4_design_practice/08_high_level_design/19_ad_click_aggregator|Exercise 19: Ad Click Aggregator]] for the full design context.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Raw event ingestion rate**
- 200B events/day / 86,400 sec = 2.3M events/sec
- Peak (2×): ~4.6M events/sec

**Step 2: Raw event storage**
- Daily: 200B × 200 bytes = 40 TB/day
- 7-day retention: 40 × 7 = 280 TB
- With 3× replication: 840 TB ≈ **840 TB for raw events**

**Step 3: Minute rollup size**
- Assume: 1M advertisers, average 10 campaigns each = 10M campaign-advertiser pairs
- Per-minute rollup: 10M rows × 1,440 minutes/day = 14.4B rows/day
- Each rollup row: campaign_id (8) + advertiser_id (8) + minute (8) + impressions (8) + clicks (8) + cost (8) + metadata (50) ≈ 100 bytes
- Daily minute rollup: 14.4B × 100 bytes = 1.44 TB/day
- 30-day retention: 1.44 × 30 = **43.2 TB**
- (Aggregation ratio: 40 TB → 1.44 TB = ~28× compression)

**Step 4: Hourly rollup size**
- Per-hour rollup: 10M rows × 24 hours = 240M rows/day
- Daily hourly rollup: 240M × 100 bytes = 24 GB/day
- 2-year retention: 24 GB × 730 days = **17.5 TB**

**Step 5: Total storage**
- Raw events (7d): 840 TB
- Minute rollups (30d): 43.2 TB (with replication: ~130 TB)
- Hourly rollups (2yr): 17.5 TB (with replication: ~52.5 TB)
- **Total: ~1 PB**

**Step 6: Compute for real-time aggregation**
- 4.6M events/sec at peak
- Stream processing (Flink/Kafka Streams): each worker processes ~50K events/sec
- Workers needed: 4.6M / 50K = 92 stream processing workers
- With headroom: ~120 workers (c6i.2xlarge, 8 vCPUs each)

**Step 7: Compute cost**
- 120 stream workers × $0.34/hr = $41/hr = **$30K/month**
- Storage (1 PB, mix of S3 and local SSD): ~$25K/month
- Kafka cluster (for ingestion at 4.6M msgs/sec): ~20 brokers, $15K/month
- **Total infrastructure: ~$70K/month**

**Sanity check**: Google's ad system processes trillions of events daily. Meta's ad analytics processes hundreds of billions. Our 200B/day is in the range of a large ad platform. The ~$70K/month cost is modest — real ad platforms spend millions on infrastructure because they also run ML models for ad ranking, real-time bidding, and fraud detection on top of the raw aggregation.

**The "so what?"**: Aggregation provides massive storage savings (40 TB/day raw → 1.44 TB/day minute rollups → 24 GB/day hourly rollups). The architecture is a tiered aggregation pipeline: raw events → minute → hour → day. Each tier reduces storage by 20-50× and is queried by different use cases (real-time dashboards use minute rollups, billing uses hourly, and debugging/auditing uses raw events with short retention).

</details>

---

## Drill 17: Real-Time Stock Price Streaming

**Question**: A stock trading platform streams real-time prices to 5 million concurrent users. Each user tracks an average of 100 symbols. Prices update every 100ms per symbol for actively traded symbols (top 1,000), every 1 second for moderately traded symbols (next 9,000), and every 5 seconds for the remaining symbols. Estimate the total message throughput and bandwidth. What architecture handles this?

**Key assumptions to state:**
- How many unique symbols total
- Message size per price update
- Whether users receive all updates or only for symbols they watch
- Fan-out strategy (push vs poll)

**Hints**: Calculate the aggregate update rate across all symbols first. Then determine how fan-out works — each update must reach every user watching that symbol. The top 1,000 symbols dominate throughput. See [[../../../part_4_design_practice/08_high_level_design/20_stock_trading_platform|Exercise 20: Stock Trading Platform]] for the full design context.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Aggregate update rate (from exchange)**
- Top 1,000 symbols: 1,000 × 10 updates/sec = 10,000 updates/sec
- Moderate 9,000 symbols: 9,000 × 1 update/sec = 9,000 updates/sec
- Remaining symbols (assume 40,000): 40,000 × 0.2 updates/sec = 8,000 updates/sec
- **Total updates from exchange: ~27,000 updates/sec**

**Step 2: Message size**
- Per price update: symbol (8 bytes) + bid (8) + ask (8) + last (8) + volume (8) + timestamp (8) + change (8) + metadata (20) ≈ 76 bytes
- With WebSocket framing + JSON overhead: ~150 bytes per message
- With binary protocol (Protobuf/FlatBuffers): ~80 bytes

**Step 3: Fan-out — how many messages per update?**
- 5M users, each watching 100 symbols from a pool of 50,000
- Average watchers per symbol: 5M × 100 / 50,000 = 10,000 users per symbol
- But distribution is highly skewed:
  - Top 100 symbols (AAPL, MSFT, etc.): ~500K-1M watchers each
  - Top 1,000 symbols: ~50K-100K watchers each
  - Moderate symbols: ~5K-10K watchers each
  - Tail symbols: ~100-1K watchers each

**Step 4: Total messages delivered to users**
- Top 1,000 symbols: 10K updates/sec × 75K avg watchers = 750M messages/sec
- Moderate 9,000 symbols: 9K updates/sec × 7.5K avg watchers = 67.5M messages/sec
- Remaining 40,000: 8K updates/sec × 500 avg watchers = 4M messages/sec
- **Total fan-out: ~820M messages/sec to users**

That's enormous. Let's think about optimization.

**Step 5: Optimization — batching and coalescing**
- Instead of sending each update individually, batch updates per user every 100-250ms
- Each batch: ~5-20 updates bundled into one WebSocket frame
- Effective messages/sec: 820M / 10 (batch factor) = **82M messages/sec**
- Per user: 82M / 5M = ~16 batched messages/sec per user

**Step 6: Bandwidth**
- Per batch (10 updates × 80 bytes binary): 800 bytes + frame overhead ≈ 1 KB
- Per user: 16 KB/sec
- Total: 5M × 16 KB/sec = 80 GB/sec = **640 Gbps**

**Step 7: Server count**
- WebSocket server: handles ~100K-200K concurrent connections
- 5M / 150K = ~34 WebSocket gateway servers
- Each server egress: 640 Gbps / 34 ≈ 19 Gbps — need 25 GbE NICs
- With headroom and redundancy: ~50 gateway servers

**Step 8: Architecture**
```
Exchange feed → Feed handlers (parse/normalize)
  → Message bus (Kafka/in-memory pub/sub by symbol)
  → Symbol-to-subscriber routing layer
  → WebSocket gateway servers
  → Users
```

**Sanity check**: Robinhood handles millions of concurrent users streaming prices. Traditional platforms (Bloomberg, Reuters) push millions of updates per second. Our 82M messages/sec (after batching) and 640 Gbps are consistent with large retail trading platforms. The key is that batching/coalescing reduces the problem by 10× — without it, 820M msgs/sec would require an impractical number of servers.

**The "so what?"**: The fan-out from 27K exchange updates/sec to 820M user messages/sec is a ~30,000× amplification. This makes the system egress-bandwidth-dominated. The critical optimization is message coalescing (batch updates per user) and binary protocols (80 bytes vs 150 bytes per update = 47% bandwidth savings). Additionally, not all users need every update — only send updates for symbols the user is actively viewing, not all 100 in their watchlist.

</details>

---

## Drill 18: KV-Cache Memory and Max Batch Size

**Question**: You're serving a 70B parameter LLM (80 layers, 64 KV-heads, head dimension 128) on 2× H100 GPUs in FP16. Each request has an average input of 512 tokens and generates up to 512 output tokens (1,024 total sequence length). What's the KV-cache memory per request? What's the maximum batch size? How does INT8 KV-cache quantization change the answer?

**Key assumptions to state:**
- Model architecture (layers, heads, head_dim)
- Precision (FP16 vs INT8 for KV-cache)
- Total GPU memory available vs memory consumed by weights
- Whether you use PagedAttention (reduces fragmentation)

**Hints**: KV-cache stores key and value tensors for every layer, for every token generated so far. The formula is: `2 × num_layers × num_kv_heads × head_dim × bytes_per_element × seq_len`. Model weights consume most of the memory; KV-cache competes for the remainder. See [[../reference_numbers|Reference Numbers — KV-Cache Memory]] for the formula.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Model weight memory**
- 70B parameters × 2 bytes (FP16) = 140 GB
- Across 2 H100s (tensor parallel): 70 GB per GPU
- Total GPU memory: 2 × 80 GB = 160 GB
- Memory remaining for KV-cache: 160 - 140 = 20 GB

**Step 2: KV-cache per token**
- Per token per layer: 2 (K+V) × 64 heads × 128 dim × 2 bytes (FP16) = 32,768 bytes = 32 KB
- Per token (all 80 layers): 32 KB × 80 = 2,560 KB ≈ 2.5 MB/token

**Step 3: KV-cache per request**
- Sequence length: 1,024 tokens (512 input + 512 output)
- Per request: 2.5 MB × 1,024 = 2,560 MB ≈ 2.5 GB

**Step 4: Maximum batch size (FP16 KV-cache)**
- Available memory: 20 GB
- Per request: 2.5 GB
- Max batch: 20 / 2.5 = 8 concurrent requests
- With PagedAttention (~30% less waste from fragmentation): effective max ~10-11 requests

**Step 5: With INT8 KV-cache quantization**
- Per token per layer: 2 × 64 × 128 × 1 byte (INT8) = 16,384 bytes = 16 KB
- Per token (all layers): 16 KB × 80 = 1.25 MB/token
- Per request (1,024 tokens): 1.25 MB × 1,024 = 1.28 GB
- Max batch: 20 / 1.28 ≈ 15 concurrent requests
- ~1.9× improvement in batch size, meaning ~1.9× higher throughput

**Step 6: Throughput impact**
- FP16 KV-cache: batch of 8, decode ~150-200 tokens/sec aggregate
- INT8 KV-cache: batch of 15, decode ~280-380 tokens/sec aggregate
- Nearly 2× throughput improvement from KV-cache quantization alone

**Sanity check**: vLLM documentation reports that KV-cache quantization (FP8/INT8) increases throughput by 1.5-2× on memory-bound workloads, which matches our 1.9× calculation. The 2.5 GB per request for a 70B model at 1,024 sequence length is consistent with published benchmarks. This is why PagedAttention + KV-cache quantization are the two most impactful optimizations for LLM serving throughput.

**The "so what?"**: KV-cache is the binding constraint on batch size, and batch size directly determines throughput. A 70B model on 2× H100s can only serve 8 concurrent requests with FP16 KV-cache. INT8 KV-cache nearly doubles this to 15. This means the cost per token drops ~2× with KV-cache quantization (at minimal quality loss). For capacity planning: always calculate KV-cache memory first — it determines how many requests your GPU fleet can serve concurrently.

</details>

---

## Drill 19: RAG Pipeline Infrastructure Cost

**Question**: You're building an enterprise RAG (Retrieval-Augmented Generation) system for a company with 5 million documents (average 10 pages each, ~5,000 tokens per page). You need to: (1) chunk and embed all documents, (2) store vectors for retrieval, (3) serve 1,000 search queries per second with <200ms p99 latency. Estimate the one-time embedding cost, ongoing storage cost, and serving infrastructure.

**Key assumptions to state:**
- Chunking strategy (chunk size, overlap)
- Embedding model and dimensions
- Vector database choice and overhead
- Whether you self-host or use API for embeddings
- Replication factor for the vector index

**Hints**: Start by calculating total chunks (documents × pages × chunks per page). Then: embedding cost = chunks × cost per embedding. Storage = chunks × (vector dimensions × bytes + metadata). Serving infrastructure depends on query throughput and index size. See [[../../../part_4_design_practice/08_high_level_design/08_rag_enterprise_search|Exercise 08: RAG Enterprise Search]] for the full design context.

<details>
<summary>Walk-through calculation</summary>

**Step 1: Calculate total chunks**
- Documents: 5M
- Pages per document: 10 → 50M pages
- Tokens per page: 5,000
- Chunk size: 512 tokens with 50-token overlap
- Chunks per page: 5,000 / (512 - 50) ≈ 11 chunks/page
- **Total chunks: 50M × 11 = 550M chunks**

**Step 2: One-time embedding cost**

*Option A: OpenAI API (text-embedding-3-small)*
- Input tokens: 550M chunks × 512 tokens = 281B tokens
- Cost: $0.02 per 1M tokens (text-embedding-3-small)
- Embedding cost: 281B / 1M × $0.02 = **$5,620**
- Throughput: ~3,000 embeddings/sec → 550M / 3,000 = 183,333 sec ≈ **51 hours**

*Option B: Self-hosted (BGE-large on A100)*
- Throughput: ~1,000 embeddings/sec per A100
- GPUs for 24-hour completion: 550M / (1,000 × 86,400) ≈ 6.4 → 7 A100s
- Cost: 7 × $2.00/hr × 24 hours = **$336**
- Much cheaper if you have GPU access; API is simpler operationally

**Step 3: Vector storage**
- Embedding dimensions: 1,536 (text-embedding-3-small) or 1,024 (BGE-large)
- Using 1,024 dimensions, FP32: 1,024 × 4 bytes = 4 KB per vector
- Metadata per chunk (doc_id, chunk_id, text snippet, timestamps): ~500 bytes
- Total per chunk: 4.5 KB
- Raw storage: 550M × 4.5 KB = **2.475 TB**
- HNSW index overhead: ~1.5-2× raw vectors for the graph structure
- Total with index: 2.475 TB × 1.7 = **4.2 TB**
- With replication (3×): **12.6 TB**

**Step 4: Vector database sizing**
- Dataset: 12.6 TB (with replication)
- HNSW performs best when the index fits in memory
- Memory-optimized instances (r6g.4xlarge, 128 GB RAM): each holds ~100 GB of index
- Nodes needed: 4.2 TB / 100 GB = 42 nodes (for a single replica)
- With 3 replicas: 42 × 3 = 126 nodes... that's expensive

*Alternative: Use pgvector or Qdrant with disk-based index*
- HNSW on disk: 10-50× slower than in-memory, but ~200 GB per node is feasible
- Nodes: 4.2 TB / 200 GB = 21 nodes (with 3× replication = 63 nodes)
- Or use quantized vectors: INT8 reduces storage 4× → 1.05 TB index → 16 nodes with replicas

**Step 5: Serving infrastructure for 1,000 QPS**
- Each vector search: ~5-20ms (HNSW in-memory), ~50-100ms (on-disk)
- In-memory: each node handles ~200-500 QPS
- Nodes for QPS: 1,000 / 300 = 4 nodes (bottleneck is dataset distribution, not QPS)
- The node count is driven by dataset size (42+ nodes), not query throughput

**Step 6: Monthly cost estimate**
- Vector DB nodes (Qdrant/Weaviate on r6g.2xlarge, quantized): ~20 nodes
  - 20 × $0.50/hr = $10/hr = **$7,300/month**
- Storage (EBS gp3, 12.6 TB across cluster): ~$1,000/month
- Embedding re-index (monthly for updated docs, ~10% churn):
  - 55M chunks × $0.02/1M tokens × 512 = **$562/month** (API)
- LLM for generation (assuming 1,000 QPS × ~1,000 tokens/response):
  - 1,000 × 1,000 × 86,400 / 1M × $3 (70B model API) = **$259K/month** — this dominates!
- **Total: ~$270K/month** (generation dominates; retrieval is ~$8K/month)

**Sanity check**: Enterprise search platforms (Glean, Hebbia) report infrastructure costs in the hundreds-of-thousands/month range for large deployments. The key insight from our estimate: the retrieval infrastructure (~$8K/month) is 30× cheaper than the generation infrastructure (~$260K/month). This is why RAG systems optimize generation cost (smaller models, caching, routing) more aggressively than retrieval cost.

**The "so what?"**: Three critical insights emerge: (1) Self-hosted embedding is ~17× cheaper than API ($336 vs $5,620 for initial embed), but API is operationally simpler. (2) Vector storage is manageable (~4.2 TB for 550M chunks) — the real cost is keeping it in memory for low-latency search. Quantized vectors (INT8) reduce storage 4× and make the problem much more tractable. (3) LLM generation cost dominates everything by 30×. Optimizing the retrieval pipeline has diminishing returns compared to optimizing generation (smaller model, prompt caching, response caching for common queries).

</details>

---

## Summary: Which Reference Numbers Each Drill Uses

| Drill | Key Reference Numbers Used |
|-------|---------------------------|
| 1. Twitter Timeline | Redis ops/sec, memory per key |
| 2. YouTube Storage | Video bitrates, S3 cost |
| 3. WhatsApp Messages | Network bandwidth, storage tiers |
| 4. Redis Sessions | Redis memory overhead, connection limits |
| 5. Kafka Cluster | Kafka broker throughput, disk per broker |
| 6. CDN Bandwidth | Network throughput, CDN pricing |
| 7. PostgreSQL Sharding | DB row limits, single-instance capacity |
| 8. Notifications | Channel costs (push/email/SMS), APNs throughput |
| 9. LLM GPU Fleet | H100 specs, tokens/sec, GPU pricing |
| 10. Chat WebSockets | File descriptors, memory per connection |
| 11. Search Index | Elasticsearch overhead, shard sizing |
| 12. Video Conferencing | Video bitrates, SFU architecture |
| 13. Object Storage Cost | S3 tiered pricing, lifecycle policies |
| 14. Rate Limiter | Redis sorted set memory, alternative approaches |
| 15. MapReduce | Disk throughput, network bandwidth, shuffle cost |
| 16. Ad Click Aggregation | Stream processing throughput, tiered rollups |
| 17. Stock Price Streaming | WebSocket connections, fan-out amplification |
| 18. KV-Cache Memory | GPU memory, KV-cache formula, batch size limits |
| 19. RAG Pipeline Cost | Embedding throughput, vector storage, LLM generation cost |

## Connections

- **[[../reference_numbers|Reference Numbers]]** --- the number tables used in every drill
- **[[../estimation|Estimation Methodology]]** --- the 4-step method practiced here
- **[[../../../part_4_design_practice/08_high_level_design/04_twitter_timeline|Exercise 04 — Twitter Timeline]]** --- Drill 1 estimates the timeline storage
- **[[../../../part_4_design_practice/08_high_level_design/16_video_transcoding|Exercise 16 — Video Transcoding]]** --- Drill 2 estimates YouTube's storage growth
- **[[../../../part_4_design_practice/08_high_level_design/05_notification_system|Exercise 05 — Notification System]]** --- Drill 8 estimates notification infrastructure
- **[[../../../part_4_design_practice/08_high_level_design/07_llm_inference_platform|Exercise 07 — LLM Inference Platform]]** --- Drill 9 estimates GPU fleet sizing
- **[[../../../part_4_design_practice/08_high_level_design/12_cdn_design|Exercise 12 — CDN Design]]** --- Drill 6 estimates CDN bandwidth
- **[[../../../part_4_design_practice/08_high_level_design/19_ad_click_aggregator|Exercise 19 — Ad Click Aggregator]]** --- Drill 16 estimates ad aggregation infrastructure
- **[[../../../part_4_design_practice/08_high_level_design/20_stock_trading_platform|Exercise 20 — Stock Trading Platform]]** --- Drill 17 estimates real-time price streaming
- **[[../../../part_3_building_blocks/07_building_blocks/02_caching|Module 07.02 — Caching]]** --- Drills 4 and 14 size Redis clusters
- **[[../../../part_3_building_blocks/07_building_blocks/03_message_queues|Module 07.03 — Message Queues]]** --- Drill 5 sizes a Kafka cluster
- **[[../../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Module 05.03 — Inference Serving]]** --- Drills 9 and 18 use GPU inference and KV-cache numbers
- **[[../../../part_2_modern_systems/05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|Module 05.04 — Vector Databases & RAG]]** --- Drill 19 estimates RAG pipeline cost
- **[[../../../part_4_design_practice/08_high_level_design/08_rag_enterprise_search|Exercise 08 — RAG Enterprise Search]]** --- Drill 19 estimates the infrastructure for enterprise RAG
