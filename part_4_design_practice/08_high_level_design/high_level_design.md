# High-Level Design Exercises

How to approach system design interviews and self-study exercises. This module contains 22 design exercises — 18 core exercises spanning six company archetypes (collaborative tools, social platforms, AI-native systems, infrastructure, data/analytics, and media/commerce) plus 4 supplementary exercises covering advanced patterns (stream aggregation, financial systems, flash sale contention, and file sync).

## The 5-Step Framework

Every design conversation follows the same arc. Internalize this structure until it becomes automatic.

### Step 1: Clarify Requirements (5 minutes)

The brief is deliberately vague. Your first job is to ask questions, not draw boxes.

**Functional requirements** — What does the system actually do?
- What are the core user actions? (post, read, search, collaborate)
- What are the data entities and relationships?
- What features are explicitly out of scope?

**Non-functional requirements** — How well does it need to do it?
- Latency targets (p50, p99 — not just "fast")
- Availability target (99.9%? 99.99%?)
- Consistency model (strong? eventual? causal?)
- Durability guarantees (can we lose data? how much?)

**Distinguish must-haves from nice-to-haves.** An interviewer who says "design Twitter" might mean the timeline, the search, the DM system, or the ads platform. Narrow the scope before designing.

> **Anti-pattern**: Jumping straight to "let's put a load balancer in front of some servers." You're solving a problem you haven't defined yet.

### Step 2: Estimate Scale (5 minutes)

Back-of-envelope math grounds the design in reality. Without numbers, you can't justify your architectural choices.

**What to estimate:**
- Daily active users (DAU) and peak concurrent users
- Read/write ratio and requests per second (RPS)
- Data volume: storage per record, total storage over time
- Bandwidth: ingress and egress at peak
- Working set size (does it fit in memory?)

**How to estimate:**
1. Start with DAU
2. Derive peak RPS: `DAU * actions_per_day / 86400 * peak_multiplier`
3. Derive storage: `records_per_day * bytes_per_record * retention_period`
4. Sanity-check against known systems (see [[estimation|Module 11: Estimation]])

> **Anti-pattern**: Skipping estimation entirely, then proposing a single PostgreSQL instance for a system handling 500K writes/second.

### Step 3: High-Level Design (10 minutes)

Draw the major components and data flow. This is your system's skeleton.

**What to include:**
- Client types (web, mobile, API consumers)
- API layer (REST, gRPC, WebSocket)
- Core services and their responsibilities
- Data stores (and why you chose each one)
- Async processing (queues, workers)
- Caching layers

**What NOT to include yet:**
- Implementation details of any single component
- Specific database schemas
- Failure handling

This diagram should fit on one whiteboard panel. If it doesn't, you've gone too deep too early.

> **Anti-pattern**: Drawing 15 microservices with arrows everywhere. Start with 3-5 components and expand only when the interviewer asks.

### Step 4: Deep Dive (20 minutes)

This is where the interview is won or lost. Pick 2-3 components that are architecturally interesting and go deep.

**What "deep" means:**
- Data model and access patterns
- Algorithms and data structures (consistent hashing, fan-out, CRDT)
- Scaling strategy (partitioning, replication, caching)
- Failure modes and recovery
- Concrete trade-offs with reasoning

**How to pick what to deep-dive on:**
- What's the hardest part of this system? (Usually the answer to "what makes this different from a CRUD app?")
- What will break first at scale?
- What does the interviewer seem interested in?

> **Anti-pattern**: Spending 15 minutes on the database schema for a system where the interesting challenge is real-time collaboration.

### Step 5: Wrap Up (5 minutes)

Demonstrate operational maturity by discussing what happens after the code ships.

**Cover:**
- Monitoring and alerting (what SLIs would you track?)
- Deployment strategy (canary, blue-green)
- Known limitations and future improvements
- Cost considerations at scale
- How the system degrades under failure (graceful degradation plan)

> **Anti-pattern**: Ending with "and that's it." Always leave the interviewer thinking you'd be great to operate this system with at 3 AM.

---

## Common Mistakes

### 1. Solving Before Understanding
Jumping to architecture before clarifying requirements. Every minute spent on requirements saves five minutes of misdirected design.

### 2. One-Size-Fits-All Architecture
Proposing the same "load balancer → API servers → database + cache" for every problem. Design exercises test whether you can identify what makes *this* system unique.

### 3. Ignoring Failure Modes
Production systems fail. Network partitions happen, disks fill up, services crash. A design that only works on the happy path is incomplete. Ask yourself: "What happens when X goes down?"

### 4. Not Discussing Trade-offs
Every architectural decision is a trade-off. If you pick eventual consistency, explain what you gain (availability, latency) and what you lose (stale reads). If you pick strong consistency, explain the cost. "It depends" is the right answer — followed by "and here's what it depends on."

### 5. Over-Engineering
Adding components you can't justify. Every box on the diagram should answer the question: "What problem does this solve that I can't solve without it?" If you can't answer, remove it.

### 6. Ignoring the Numbers
Saying "we'll shard the database" without knowing whether you need sharding. A single PostgreSQL instance handles 50K queries/second. Do you actually need more?

### 7. Recency Bias
Defaulting to the newest technology (Kafka for everything, microservices for a 10-person team). Choose technology that fits the problem, not what's trending on Hacker News.

---

## Self-Evaluation Tips

After completing each exercise, grade yourself honestly against these dimensions:

### Requirement Scoping
- Did you identify the core problem before designing?
- Did you distinguish functional from non-functional requirements?
- Did you explicitly state what's out of scope?

### Scale Awareness
- Did your numbers match the system's realistic scale?
- Did your architecture match your numbers? (Don't design for 1M RPS if you estimated 1K RPS.)
- Did you identify which components hit scaling limits first?

### Trade-off Articulation
- Did you identify at least 2-3 non-obvious trade-offs?
- Did you explain both sides of each trade-off?
- Did you make a decision and justify it, rather than waffling?

### Depth vs. Breadth Balance
- Did you go deep on the most interesting components?
- Did you avoid spending time on commodity components (auth, basic CRUD)?
- Would an interviewer walk away knowing your technical depth?

### Operational Maturity
- Did you discuss monitoring, deployment, and failure scenarios?
- Did you consider cost and operational burden?
- Did you mention graceful degradation?

---

## Pattern Linking

> Each exercise tags which **Building Blocks** ([[01_load_balancing|Load Balancing]], [[02_caching|Caching]], [[03_message_queues|Message Queues]], etc.) and **Named Patterns** it uses. After completing an exercise, review those building blocks to reinforce the connection.

The power of system design fluency comes from recognizing that the same patterns recur across very different systems:

- **Fan-out** appears in Twitter timelines, notification systems, and chat group delivery
- **Consistent hashing** appears in caches, database sharding, and CDN routing
- **CRDTs/OT** appear in Figma, Notion, collaborative editors, and distributed counters
- **Write-ahead logs** appear in databases, Kafka, and any system that needs durability
- **Backpressure** appears in message queues, stream processing, and rate limiting

When you finish a design exercise, ask: "Which 3-4 building blocks did I use? Could I explain each one from first principles?" If not, go back to [[building_blocks|Module 07]] and fill the gap.

---

## Exercise Index

### Collaborative / Real-Time

| # | Exercise | Key Challenge | Primary Building Blocks |
|---|----------|---------------|------------------------|
| 01 | [[01_figma_multiplayer\|Figma Multiplayer]] | Conflict resolution, real-time sync | WebSockets, CRDTs/OT, Caching |
| 02 | [[02_notion_realtime_editor\|Notion Real-Time Editor]] | Block-based model, offline-first | WebSockets, Message Queues, Databases at Scale |
| 03 | [[03_collaborative_code_editor\|Collaborative Code Editor]] | Syntax-aware sync, LSP integration | WebSockets, CRDTs/OT, API Design |

### Social / Feed

| # | Exercise | Key Challenge | Primary Building Blocks |
|---|----------|---------------|------------------------|
| 04 | [[04_twitter_timeline\|Twitter Timeline]] | Fan-out, celebrity problem | Caching, Message Queues, Databases at Scale |
| 05 | [[05_notification_system\|Notification System]] | Multi-channel delivery, deduplication | Message Queues, Rate Limiting, API Design |
| 06 | [[06_social_graph_service\|Social Graph Service]] | Graph queries at scale, privacy | Caching, Databases at Scale, Service Mesh |

### AI-Native

| # | Exercise | Key Challenge | Primary Building Blocks |
|---|----------|---------------|------------------------|
| 07 | [[07_llm_inference_platform\|LLM Inference Platform]] | GPU scaling, cold start | Load Balancing, Caching, Message Queues |
| 08 | [[08_rag_enterprise_search\|RAG Enterprise Search]] | Chunking, hybrid retrieval | Search Systems, Blob Storage, Message Queues |
| 09 | [[09_realtime_voice_ai\|Real-Time Voice AI]] | Streaming audio, low latency | CDNs/Edge, Load Balancing, API Design |

### Infrastructure / Platform

| # | Exercise | Key Challenge | Primary Building Blocks |
|---|----------|---------------|------------------------|
| 10 | [[10_distributed_task_queue\|Distributed Task Queue]] | Exactly-once, workflow orchestration | Message Queues, Databases at Scale, Rate Limiting |
| 11 | [[11_feature_flag_system\|Feature Flag System]] | Real-time evaluation, SDK design | Caching, API Design, CDNs/Edge |
| 12 | [[12_cdn_design\|CDN Design]] | Cache invalidation, edge routing | CDNs/Edge, Load Balancing, Blob Storage |

### Data / Analytics

| # | Exercise | Key Challenge | Primary Building Blocks |
|---|----------|---------------|------------------------|
| 13 | [[13_realtime_analytics\|Real-Time Analytics]] | Metric ingestion, time-series storage | Message Queues, Databases at Scale, Caching |
| 14 | [[14_log_aggregation\|Log Aggregation]] | Petabyte-scale indexing | Search Systems, Blob Storage, Message Queues |
| 15 | [[15_ab_testing_platform\|A/B Testing Platform]] | Statistical rigor, experiment assignment | Databases at Scale, Message Queues, API Design |

### Media / Commerce

| # | Exercise | Key Challenge | Primary Building Blocks |
|---|----------|---------------|------------------------|
| 16 | [[16_video_transcoding\|Video Transcoding]] | Distributed encoding, adaptive bitrate | Message Queues, Blob Storage, CDNs/Edge |
| 17 | [[17_payment_processing\|Payment Processing]] | Idempotency, exactly-once | Databases at Scale, Message Queues, API Design |
| 18 | [[18_ride_matching\|Ride Matching]] | Geospatial indexing, real-time matching | Caching, Load Balancing, Databases at Scale |

### Supplementary — Advanced Patterns

| # | Exercise | Key Challenge | Primary Building Blocks |
|---|----------|---------------|------------------------|
| 19 | [[19_ad_click_aggregator\|Ad Click Aggregator]] | Hot shards, stream aggregation, exactly-once counting | Message Queues, Databases at Scale, Rate Limiting |
| 20 | [[20_stock_trading_platform\|Stock Trading Platform]] | Read/write path split, saga/compensation, financial correctness | Databases at Scale, Message Queues, API Design |
| 21 | [[21_ticketmaster\|Ticket Booking System]] | Flash sale contention, seat holds with TTL, virtual queues | Databases at Scale, Caching, Rate Limiting |
| 22 | [[22_dropbox_file_sync\|File Storage & Sync]] | Chunked upload, content-addressable dedup, sync protocol | Blob Storage, Databases at Scale, CDNs/Edge |

---

## Connections

- **Prerequisites**: [[building_blocks|Module 07: Building Blocks]] — know your tools before designing with them
- **Theory foundation**: [[../part_1_foundations/overview|Part 1: Foundations]] — OS, networking, databases, distributed systems
- **Complementary practice**: [[../09_deep_dive_exercises/deep_dive_exercises|Module 09: Deep-Dive Exercises]] — "what happens when" and "why did they choose" questions
- **Component-level design**: [[../10_low_level_design/low_level_design|Module 10: Low-Level Design]] — zoom into individual components
- **Estimation**: [[../../part_5_estimation/11_estimation/estimation|Module 11: Estimation]] — reference numbers for back-of-envelope calculations
