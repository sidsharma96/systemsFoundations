# Design: Twitter's Home Timeline

## Brief

Design the system that generates a user's home timeline — the feed of tweets from accounts they follow, ranked and delivered in near-real-time. When a user opens the app, they should see recent, relevant tweets within milliseconds. When someone they follow posts, the tweet should appear in their timeline within seconds.

## Before You Begin

Spend 5 minutes thinking about:
- What's the difference between fan-out-on-write (push) and fan-out-on-read (pull)? When is each approach better?
- What happens when a celebrity with 50M followers tweets? How is that different from a regular user with 200 followers tweeting?
- Should the timeline be purely chronological or ranked by relevance? How does that affect the system architecture?
- What's the read/write ratio for a timeline system? (Hint: far more reads than writes)
- How fresh does the timeline need to be? Can you serve a slightly stale timeline from cache?

## Requirements

### Functional Requirements
1. Users see a feed of tweets from accounts they follow when they open the app
2. New tweets from followed accounts appear in the timeline within 5 seconds
3. Timeline supports ranked ordering (not purely chronological) based on relevance signals
4. Timeline includes retweets, quoted tweets, and replies as appropriate
5. Tweets are paginated — the user can scroll to load older content
6. Users can interact with timeline tweets (like, retweet, reply) inline

### Non-Functional Requirements
- **Latency**: Timeline load (first page) in <200ms at p99
- **Availability**: 99.99% uptime (timeline is the core product)
- **Freshness**: New tweets visible in follower timelines within 5 seconds (median), 30 seconds (p99)
- **Throughput**: Handle peak load during major events (elections, Super Bowl) — 5-10x normal traffic
- **Consistency**: Eventual consistency is acceptable — a user might not see a tweet for a few seconds

### Out of Scope
- Tweet composition and media upload
- Search and trending topics
- DM system
- Ads injection pipeline (though we'll note where it fits)
- Notifications for mentions/likes

## Scale Parameters

- **Daily active users**: ~250M DAU
- **Monthly active users**: ~550M MAU
- **Tweets per day**: ~500M new tweets
- **Average followers per user**: ~200 (but power-law distribution — median is much lower)
- **Celebrity users** (>1M followers): ~50,000 accounts
- **Timeline reads per day**: ~5B (users refresh/open multiple times)
- **Peak timeline reads**: ~300K/sec
- **Average follow list size**: 200 accounts
- **Timeline page size**: 50 tweets

## Design Sections

### 1. Fan-Out Strategy — The Core Architectural Decision

Think about: When User A tweets, how do you make that tweet appear in the timelines of all of User A's followers? This is the defining decision of the entire system.

**Fan-out-on-write (push model)**: When a user tweets, pre-compute and write the tweet ID into every follower's timeline cache.
- Pro: Timeline reads are instant — just read the pre-computed list
- Con: One tweet from a user with 50M followers generates 50M writes

**Fan-out-on-read (pull model)**: When a user opens their timeline, query the recent tweets from all accounts they follow and merge them on the fly.
- Pro: No write amplification — a tweet is stored once
- Con: Timeline reads are slow — if you follow 500 accounts, that's 500 lookups + merge + rank

Consider: Is there a hybrid approach?

**Interviewer follow-up**: "You chose a hybrid: push for regular users, pull for celebrities. How do you define the celebrity threshold? What happens when a regular user's tweet goes viral and temporarily has celebrity-like characteristics (millions of retweets)?"

**Interviewer follow-up**: "Justin Bieber tweets. He has 100M followers. In your push model, that's 100M writes. At 100K writes/sec to your timeline cache, that takes ~17 minutes to fully fan out. But users expect the tweet within seconds. How do you handle this?"

### 2. Timeline Cache Architecture

Think about: Whether you use push, pull, or hybrid, you need a fast cache layer to serve timeline reads. What does this cache look like?

Consider:
- Data structure: per-user sorted list of tweet IDs (not full tweet objects), sorted by ranking score or timestamp
- Cache size per user: how many tweet IDs do you store? (Last 800? Last 3 days?)
- Cache storage: Redis sorted sets? Memcached? Custom in-memory store?
- Cache miss handling: what happens when a user's timeline isn't cached? (Cold start problem)
- Cache eviction: LRU per user, or time-based expiry?

**Interviewer follow-up**: "You're storing timeline caches in Redis. With 250M DAU and 800 tweet IDs per user (8 bytes each), that's 250M * 6.4KB = ~1.6TB of timeline data in Redis. How many Redis instances do you need? How do you partition them?"

**Interviewer follow-up**: "A user hasn't opened the app in 6 months. They open it today. Their timeline cache is empty. How do you generate their timeline? This is the cold start problem — talk me through it."

### 3. Tweet Storage and Retrieval

Think about: The timeline cache stores tweet IDs, not the full tweet content. When the user opens their timeline, you need to hydrate those IDs into full tweet objects with author info, media, engagement counts, etc.

Consider:
- Tweet storage: a tweet is small (text + metadata), but 500M per day adds up
- Multi-get pattern: load 50 tweets by ID in a single batch
- What data does a tweet object include? (Author profile, media URLs, like/retweet counts, reply preview)
- How do you handle deleted tweets? (The tweet ID is in the timeline cache but the tweet no longer exists)
- How do you handle protected/blocked accounts? (Filter at read time, not write time)

**Interviewer follow-up**: "The engagement counts (likes, retweets) on a tweet change constantly. A popular tweet might get 100K likes per minute. How do you keep the counts fresh in the timeline without re-fetching every tweet on every timeline load?"

**Interviewer follow-up**: "A tweet is in 50M users' timeline caches. The author deletes the tweet. How do you remove it from all 50M cached timelines? Do you proactively purge, lazily filter at read time, or something else? What's the latency for a deleted tweet to disappear from all timelines?"

### 4. Ranking and Relevance

Think about: A purely chronological timeline is simple but doesn't surface the most relevant content. Modern timelines use ranking models to reorder tweets. How does ranking interact with the push/pull architecture?

Consider:
- Ranking signals: recency, author engagement score, user-author affinity, tweet engagement velocity, content type
- Where does ranking happen — at fan-out time (pre-rank) or at read time (rank-on-read)?
- How does ranking interact with the timeline cache? (Pre-ranked cache vs. raw cache + rank-on-read)
- Freshness vs. relevance trade-off: should a highly relevant tweet from 12 hours ago appear above a mediocre tweet from 5 minutes ago?

**Interviewer follow-up**: "You rank at read time. The user follows 500 accounts. You pull the top 200 candidate tweets, score them with your ranking model, and return the top 50. What's the latency budget for ranking? Can you afford an ML model inference in this path?"

**Interviewer follow-up**: "How do you prevent 'filter bubbles' — where the ranking model only shows content from a narrow set of accounts the user engages with most, reducing exposure to diverse content?"

### 5. Real-Time Tweet Delivery

Think about: Beyond the pull-based timeline, users who have the app open should see new tweets appear in near-real-time. This is a push channel separate from the fan-out mechanism.

Consider:
- Long-polling vs. WebSocket vs. SSE for real-time delivery
- Do you push the full tweet or a "new content available" signal (then the client pulls)?
- How do you handle the user who is scrolled far down in their timeline — do you interrupt them?
- Rate limiting: if a user follows an account that tweets 50 times per hour, do you push every tweet?

**Interviewer follow-up**: "During the Super Bowl, tweet volume spikes 10x. 300K users per second are loading timelines. Your real-time push system is trying to deliver tweets to 100M connected users. How do you handle this traffic spike without degrading the core timeline read path?"

**Interviewer follow-up**: "A user follows 2,000 accounts. They open the app and their timeline cache is warm with 800 pre-computed tweet IDs from fan-out. But 5 of those accounts are celebrity accounts whose tweets were NOT pushed (they're on the pull path). How does the read-time merge work? How do you ensure the 5 celebrity accounts' tweets are properly interleaved with the 795 pushed tweets?"

### 6. Data Pipeline and Analytics

Think about: The timeline system generates massive amounts of data — which tweets were shown, which were engaged with, how far users scrolled. This data feeds the ranking model and business analytics.

Consider:
- Impression logging: every tweet shown in a timeline is an event
- Click/engagement tracking: likes, retweets, time spent on tweet
- How do you collect this data at 300K timeline loads/sec without impacting timeline latency?
- Feedback loop: engagement data feeds back into the ranking model

**Interviewer follow-up**: "You're logging ~15B tweet impressions per day (300K loads/sec * 50 tweets/load). How do you store and process this data? What's the pipeline from impression event to ranking model update?"

**Interviewer follow-up**: "A user scrolls through 200 tweets in 3 minutes. Each scroll generates impression events. Some tweets are scrolled past in under 1 second ('skip impressions') while others are lingered on for 10+ seconds ('engaged impressions'). How do you distinguish these in your event pipeline, and which is more valuable for the ranking model?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Fan-out-on-write vs. fan-out-on-read vs. hybrid** — Pure push (fan-out-on-write) gives instant reads but breaks for celebrities. Pure pull (fan-out-on-read) handles celebrities but makes every timeline read expensive. The hybrid (push for users with <50K followers, pull for celebrities, merge at read time) is what Twitter actually converged on. The threshold is a tuning parameter, not a binary decision.

2. **Chronological vs. ranked timeline** — Chronological is simpler to implement, easier to reason about, and preferred by some users. Ranked timelines increase engagement metrics (time spent, interactions) but require an ML inference in the read path and can create filter bubbles. Most platforms moved to ranked, but the option to switch to chronological (like Twitter's "Latest Tweets") is valuable.

3. **Cache tweet IDs vs. full tweet objects** — Caching only IDs means every timeline read requires a multi-get to hydrate tweet objects (adding ~10-30ms). Caching full objects means updates (like counts, deleted tweets) must propagate to every cached timeline that contains that tweet — massive invalidation overhead. IDs-only with a separate tweet object cache is the standard approach.

4. **Consistency of engagement counts vs. read latency** — Likes and retweet counts change rapidly. Showing perfectly accurate counts requires a real-time counter read per tweet. Showing slightly stale counts (cached, updated every 30-60 seconds) is much cheaper. Users don't notice the difference for most tweets; for viral tweets, staleness is more noticeable but still acceptable.

5. **Push-based real-time delivery vs. poll-based refresh** — Push (WebSocket/SSE) gives true real-time updates but requires maintaining millions of persistent connections. Polling (client fetches every 30-60 seconds) is simpler and stateless but wastes bandwidth and adds latency. A hybrid: push a "new content" signal via a lightweight channel, client pulls the actual content on next refresh.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Clearly articulates the fan-out-on-write vs. fan-out-on-read trade-off with specific numbers
- [ ] Proposes a hybrid approach for the celebrity problem with a concrete threshold and explanation
- [ ] Designs the timeline cache with specific data structures (sorted sets of tweet IDs) and sizing calculations
- [ ] Separates tweet ID storage (timeline cache) from tweet object storage (content cache) — two distinct caching layers
- [ ] Addresses the cold start problem (user with empty cache)
- [ ] Discusses ranking: where it happens, what signals it uses, its latency impact
- [ ] Handles real-time delivery as a separate concern from timeline reads
- [ ] Provides realistic scale estimates and matches architecture to them
- [ ] Discusses operational concerns: traffic spikes during events, monitoring, degradation strategy
- [ ] Addresses edge cases: deleted tweets, blocked users, protected accounts

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Twitter's actual architecture is a hybrid fan-out: push for users with fewer than ~50K followers, pull for celebrities, merge at read time.** This was the result of years of evolution. The original timeline was pure pull (query all followees' tweets). This was replaced by pure push (pre-compute every user's timeline). Pure push broke when celebrities joined — Katy Perry's tweet required 80M+ writes. The hybrid model does push fan-out for 99% of tweets (regular users) and only does the expensive pull-and-merge for the ~0.1% of tweets from high-follower accounts. The merge happens at read time and adds ~10-20ms to timeline reads.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (pre-computation)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (fan-out)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]], Scaling Writes, Scaling Reads

2. **The timeline is a cache, not a database.** Twitter stores timelines as sorted lists of tweet IDs in Redis (originally Memcached). If the cache is lost, it's regenerated — not recovered. This is a critical architectural insight: the timeline is a materialized view, computed from the source of truth (the tweets table + the follow graph). Treating it as a cache (acceptable to lose, regenerable) simplifies the system dramatically compared to treating it as durable storage.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (materialized view)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (derived data)]], Scaling Reads

3. **Write amplification is the fundamental cost of fan-out-on-write, and it's measured in the thousands.** When a user with 10K followers tweets, the system performs 10K writes to fan the tweet ID into 10K timeline caches. Globally, 500M tweets/day × average 200 followers = 100B timeline cache writes per day. This write amplification is the price for sub-200ms timeline reads. Understanding and quantifying this trade-off is what separates a senior from a mid-level answer.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (write amplification)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (write patterns)]], Scaling Writes

4. **Ranking at read time is a latency tax that modern timelines accept for engagement gains.** Running an ML ranking model on 200-500 candidate tweets per timeline read adds 20-50ms. This is acceptable within a 200ms budget because the model runs on pre-computed features (author score, historical engagement, user-author affinity) — not real-time feature computation. The features are updated offline in batch pipelines and cached. The ranking model itself is a lightweight inference (logistic regression or small neural network), not a large model.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (feature caching)]], [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (ML routing)]], Scaling Reads

5. **The engagement count consistency problem is solved by approximation, not real-time accuracy.** Like and retweet counts shown in the timeline are approximate — cached and refreshed every 30-60 seconds (or on explicit user interaction). The exact count lives in a counter service backed by Redis or a dedicated counting system. Viral tweets may show counts that are thousands behind reality, which is acceptable. The alternative — reading live counts for each of 50 tweets per timeline load — adds unacceptable latency and load to the counter service.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (staleness tolerance)]], [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (request coalescing)]], Scaling Reads, Dealing with Contention

6. **The follow graph is a power-law distribution, and the architecture must handle both extremes.** The median user follows ~50 accounts and has ~30 followers. The 99th percentile follows ~2,000 accounts and has ~1,000 followers. The top 0.01% (celebrities) have millions of followers. A design that works for the median user breaks for celebrities, and vice versa. The hybrid fan-out model is the direct consequence of this distribution — you need different strategies for different parts of the curve.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (hotspot handling)]], [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (hot partition)]], Scaling Writes, Scaling Reads

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — fan-out is a stream processing problem; timeline generation is a streaming join
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — the timeline cache is a replicated materialized view of the follow graph + tweets
  - [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] — tweet lookup by ID, timeline as a secondary index
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — timeline cache partitioning by user ID, tweet store partitioning
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — timeline cache (Redis sorted sets), tweet object cache, engagement count cache
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — fan-out workers processing tweet events from Kafka
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — tweet storage, follow graph storage
  - [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] — distributing timeline read requests across API servers
- **Related exercises**:
  - [[06_social_graph_service|Design: Social Graph Service]] — the follow graph that feeds the timeline
  - [[05_notification_system|Design: Notification System]] — notification delivery has similar fan-out characteristics
  - [[../10_low_level_design/08_write_through_cache|Design: Write-Through Cache]] — the timeline cache write-through pattern on tweet creation
  - [[21_ticketmaster|Design: Ticket Booking System]] — similar fan-out problem for real-time seat availability updates
- **systems-forge modules**:
  - Sorted sets / priority queues — the timeline cache is a sorted set of tweet IDs
  - Hash maps — tweet object cache, user profile cache
  - Graphs — the follow graph drives the entire system
