# Design: Social Graph Service

## Brief

Design a service that stores and queries the social graph — the network of relationships between users (follows, friends, blocks, mutes) — for a large social platform. The service must support real-time graph mutations, fast relationship queries ("does A follow B?"), friend-of-friend traversals, and serve as the foundation for feed generation, recommendations, and privacy enforcement.

## Before You Begin

Spend 5 minutes thinking about:
- What's the difference between a directed graph (Twitter: A follows B doesn't mean B follows A) and an undirected graph (Facebook: A and B are friends)?
- How do you store a graph with 2B nodes and 1T edges? Can this fit in a relational database?
- What does a "2-hop query" mean? ("Show me friends-of-friends who also follow account X") How expensive is this at scale?
- How does the social graph interact with other systems — feed generation, recommendations, privacy checks?
- What's the read/write ratio for a social graph? (Hint: overwhelmingly reads)

## Requirements

### Functional Requirements
1. Store directed relationships between users (follow, friend, block, mute)
2. Point queries: "Does user A follow user B?" — answered in <5ms
3. List queries: "Who does user A follow?" / "Who follows user A?" — paginated
4. Count queries: "How many followers does user A have?" — answered in <5ms
5. Mutual queries: "Which users does both A and B follow?" (mutual friends/follows)
6. N-hop traversals: "Friends of friends of user A" (2-hop), with filtering
7. Graph mutations: follow, unfollow, block, mute — reflected in queries within 5 seconds
8. Privacy enforcement: blocked/muted users are filtered from all query results

### Non-Functional Requirements
- **Latency**: Point queries in <5ms (p99), list queries in <20ms for first page, traversals in <100ms for 2-hop
- **Availability**: 99.99% uptime (the social graph is a dependency for nearly every feature)
- **Throughput**: 1M queries/sec at peak (reads), 10K mutations/sec at peak (writes)
- **Consistency**: Writes are immediately visible to the writing user (read-your-writes). Other users see mutations within 5 seconds (eventual consistency)
- **Durability**: No relationship data lost

### Out of Scope
- User profile data (name, bio, avatar) — separate service
- Content (posts, tweets) — separate service
- Recommendation algorithms (people you may know) — separate service, but uses this graph
- Direct messaging — separate service
- User search — separate service

## Scale Parameters

- **Total users**: ~2B registered accounts
- **Active users**: ~500M DAU
- **Average edges per user**: ~500 (follows + followers + blocks + mutes combined)
- **Total edges**: ~500B (directed edges)
- **Celebrity users** (>10M followers): ~10,000
- **Graph queries per second**: ~1M at peak (dominated by point lookups and follower list reads)
- **Graph mutations per second**: ~10K at peak (follows/unfollows)
- **Privacy checks per second**: ~5M (every content view requires a block/mute check)

## Design Sections

### 1. Data Model — How to Store a Graph

Think about: A social graph is a directed graph with labeled edges. The fundamental question is how to represent this in storage — adjacency list, adjacency matrix, edge list, or a dedicated graph database.

Consider:
- Each edge has: source_user, target_user, edge_type (follow, block, mute), created_at
- Forward index: user_id → list of users they follow (outgoing edges)
- Reverse index: user_id → list of users who follow them (incoming edges / followers)
- Do you need both forward and reverse indexes? (Yes — "who do I follow" and "who follows me" are both common queries)
- What about edge attributes? (Follow with notifications enabled, close friends list, etc.)

**Interviewer follow-up**: "You're using adjacency lists in a key-value store. User A has 50M followers. That's a single key with 50M values. How do you handle this? Is the adjacency list for a celebrity stored differently than for a regular user?"

**Interviewer follow-up**: "Why not use a graph database like Neo4j? What are the trade-offs of a dedicated graph DB vs. a key-value or relational approach at this scale?"

### 2. Storage Layer Architecture

Think about: 500B edges across 2B users. This doesn't fit in a single database. How do you partition, replicate, and cache the graph?

Consider:
- Sharding strategy: shard by user_id (all outgoing edges for a user on the same shard) or shard by edge (source_id, target_id)?
- Replication: read replicas for query throughput, leader for mutations
- Storage engine: MySQL/PostgreSQL? Custom key-value store? RocksDB?
- How much of the graph fits in memory? (500B edges × ~16 bytes per edge = ~8TB — doesn't fit in a single machine, but fits in a modest cluster's total memory)
- Hot partitions: celebrity accounts are accessed far more frequently

**Interviewer follow-up**: "You shard by source_user_id. This means all of User A's follows are on one shard. But 'who follows User A' (reverse index) is scattered across all shards — follower X's outgoing follow to A is on X's shard. How do you handle the reverse lookup efficiently?"

**Interviewer follow-up**: "Your graph store uses eventual consistency across replicas. A user unfollows someone, then immediately checks their following list. They still see the unfollowed user. How do you solve this?"

### 3. Caching Layer — TAO-Style Architecture

Think about: At 1M queries/sec, you need an aggressive caching layer. Facebook's TAO (The Associations and Objects) cache is the canonical example of a social graph cache.

Consider:
- Cache structure: associations cache (edge queries: does A follow B?) and object cache (user metadata)
- Cache consistency: when a user follows/unfollows, how do you invalidate the cache across all regions?
- Write-through vs. write-around: do mutations update the cache immediately or wait for the DB write to propagate?
- Cache hierarchy: per-datacenter leader cache → per-datacenter follower caches → persistent storage
- Negative caching: caching "A does NOT follow B" is important for privacy checks (block/mute lookups)

**Interviewer follow-up**: "Your cache is partitioned by user_id. A celebrity user's cache shard is hit 1000x more than an average user's. How do you handle this hot-key problem?"

**Interviewer follow-up**: "User A blocks User B. This must take effect immediately across all caches — B should not see A's content, and A should not see B's content. But cache invalidation across multiple datacenters takes time. What's your strategy?"

### 4. Multi-Hop Traversals

Think about: "Friends of friends" is a 2-hop traversal. "People you may know" might require 3-hop traversals. These are expensive on large graphs — a user with 1,000 friends, each with 1,000 friends, has up to 1M friends-of-friends.

Consider:
- 2-hop fan-out: user's friends × friends' friends = potentially millions of nodes
- How do you bound the traversal? (Limit depth, limit fan-out per hop, sample instead of exhaustive)
- Do you compute multi-hop results in real-time or pre-compute them?
- How do you filter and deduplicate traversal results? (Remove already-followed users, remove blocked users)
- Can you use graph partitioning to speed up traversals? (Frequently co-accessed users on the same partition)

**Interviewer follow-up**: "You're computing 'friends of friends' for a user with 5,000 friends. Each friend has an average of 500 friends. That's 2.5M candidate nodes before deduplication. You need to return the top 20 ranked by some relevance signal. Walk me through the algorithm and its performance characteristics."

**Interviewer follow-up**: "Can you precompute friends-of-friends? How often would you need to refresh it? What's the storage cost?"

### 5. Privacy and Access Control

Think about: The social graph doesn't just store relationships — it enforces visibility rules. Blocking, muting, and privacy settings must be applied to every query that touches the graph or the content it gates.

Consider:
- Block semantics: A blocks B → B cannot see A's content, A doesn't see B's content, B is removed from A's followers
- Mute semantics: A mutes B → A doesn't see B's content in their feed, but B can still see A
- Private/protected accounts: followers must be approved
- How do you enforce these rules efficiently at query time? (Pre-filter in the cache layer, not post-filter)
- Where do privacy checks happen — in the graph service or in the calling service?

**Interviewer follow-up**: "Every time a user views their timeline, the system must check 50 tweets to verify that none are from blocked or muted users. That's 50 point lookups in the block/mute graph per timeline request, at 300K timeline requests/sec. How do you make this fast?"

**Interviewer follow-up**: "User A blocks User B. User B has already been fan-out into User A's timeline cache. How do you retroactively remove User B's content from User A's pre-computed timeline?"

### 6. Graph Mutations and Consistency

Think about: Follow/unfollow events are writes that must propagate through the system — updating the graph store, invalidating caches, triggering downstream effects (fan-out changes in the timeline service, recommendation updates).

Consider:
- Write path: mutation request → validate → write to leader → replicate → invalidate cache → trigger downstream events
- Cascading effects: a follow triggers timeline fan-out; an unfollow triggers timeline cleanup; a block triggers content removal
- How do you handle "mass unfollow" (a user unfollows 1,000 accounts at once)?
- Consistency: the writing user sees the change immediately (read-your-writes); other users see it within seconds

**Interviewer follow-up**: "A celebrity account gets suspended. All 50M of their followers need their timelines updated — the celebrity's tweets must be removed. This is a 'mass unfollow' triggered by the platform. How does your system handle this without disrupting normal operations?"

**Interviewer follow-up**: "A user rapidly follows and unfollows the same account 50 times in 10 seconds — either through a buggy client or intentional abuse. Each mutation triggers cache invalidation and downstream events (timeline fan-out changes, notification triggers). How does your write path handle this? Do you deduplicate, rate-limit, or coalesce these mutations?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Dedicated graph database vs. sharded key-value/relational store** — Graph databases (Neo4j, JanusGraph) offer native traversal operators and index-free adjacency. But they struggle at the scale of 500B edges and 1M queries/sec. Facebook, Twitter, and LinkedIn all use custom graph stores built on top of MySQL or RocksDB with application-level graph semantics. The reason: at this scale, you need fine-grained control over sharding, caching, and replication that graph DBs don't provide.

2. **Single graph service vs. separate services per edge type** — One service for all edge types (follows, blocks, mutes, friends) simplifies the API and enables cross-type queries ("who do I follow that also blocks me?"). Separate services per edge type allow independent scaling and deployment (the block list has very different access patterns than the follow graph). The pragmatic approach: one service with separate storage per edge type.

3. **Forward + reverse indexes vs. forward-only with scatter-gather** — Maintaining both forward (who I follow) and reverse (who follows me) indexes doubles write cost but makes both query directions O(1). Forward-only requires scatter-gather across all shards for reverse lookups (O(N) where N is the number of shards). At 1M queries/sec, the scatter-gather approach is too expensive for reverse lookups. Dual indexes are the standard choice.

4. **Cache consistency model: strong vs. eventual** — Strong consistency (invalidate cache before acknowledging the mutation) adds latency to writes but prevents stale reads. Eventual consistency (acknowledge immediately, invalidate asynchronously) is faster for writes but allows brief windows of stale data. The hybrid: read-your-writes consistency for the mutating user (route to the leader), eventual consistency for everyone else.

5. **Pre-computed multi-hop results vs. real-time traversal** — Pre-computing "friends of friends" for all users is storage-intensive (each user's 2-hop neighborhood can be millions of nodes) and goes stale quickly. Real-time traversal is fresh but expensive for large neighborhoods. The practical approach: real-time traversal with aggressive sampling (don't traverse all friends, sample a representative subset) and short-lived caching of traversal results.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Defines the data model with both forward and reverse indexes, justifying the dual-index overhead
- [ ] Chooses a storage approach (sharded KV/relational, not a naive graph DB) with clear reasoning
- [ ] Designs a caching layer with specific attention to cache consistency for mutations (especially blocks)
- [ ] Addresses the celebrity / hot-key problem (users with millions of followers)
- [ ] Handles multi-hop traversals with bounding strategies (sampling, depth limits, fan-out limits)
- [ ] Discusses privacy enforcement as a first-class concern (not an afterthought) — blocks, mutes, private accounts
- [ ] Separates the graph mutation path from the query path, with different consistency models
- [ ] Addresses cascading effects of mutations (timeline fan-out, recommendation updates)
- [ ] Provides realistic scale numbers and cache sizing calculations
- [ ] Discusses the interaction between the graph service and downstream consumers (timeline, recommendations, privacy)

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Facebook's TAO is the canonical architecture for social graph serving: a two-level cache (leader + follower caches) in front of a sharded MySQL store.** TAO provides two primitives: "objects" (nodes — users) and "associations" (edges — follows, blocks). The cache is write-through for the leader region and cross-region invalidation via a message bus. This architecture handles Facebook's scale (~1T edges, millions of queries/sec) because: (a) the working set fits in memory across the cache tier, (b) most queries (point lookups) hit the cache and never touch MySQL, and (c) the two-level cache hierarchy (leader cache for mutations, follower caches for reads) provides read scalability within each datacenter.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (TAO model)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (sharded MySQL)]], Scaling Reads

2. **The social graph is the most upstream service in the entire platform — it's a dependency for almost everything.** Timeline generation queries the graph (who does this user follow?). Content visibility checks the graph (is this user blocked?). Recommendations traverse the graph (friends-of-friends). Notifications check the graph (should this user receive this notification?). This makes the graph service's availability and latency requirements among the strictest in the platform. A graph service outage cascades into failures across every consumer. This is why 99.99% availability is non-negotiable and why the caching layer is so aggressive.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/10_service_mesh|Service Mesh (dependency management)]], [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (critical path)]], Scaling Reads

3. **The privacy enforcement problem is harder than it appears because it must be applied retroactively and eagerly.** When User A blocks User B, the system must: (1) prevent future content from B appearing to A, (2) remove B's existing content from A's pre-computed timeline, (3) prevent A's existing content from appearing to B, (4) remove A's content from B's timeline, (5) prevent B from appearing in A's search results, followers list, etc. This is not just "filter at read time" — it requires active cleanup across multiple downstream caches and materialized views. The block must propagate through the system within seconds, not minutes.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (invalidation cascading)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (event propagation)]], Multi-Step Processes

4. **Follower counts should be stored as a separate, eventually-consistent counter — not computed from the adjacency list.** Computing `SELECT COUNT(*) FROM follows WHERE target_id = X` on a 50M-row result set is too slow for real-time display. Instead, maintain a separate counter (in Redis or a counter table) that's incremented/decremented on follow/unfollow. The counter may be slightly inaccurate (a follow event hasn't propagated yet), but that's acceptable for display purposes. For celebrities, counter updates must be batched (don't increment Redis 1000 times/sec for a trending account — batch into per-second updates).
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (counter caching)]], [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (write coalescing)]], Dealing with Contention

5. **The adjacency list for a celebrity user (50M followers) cannot be stored as a single row or key.** It must be paginated in storage — stored as multiple chunks (page 1: followers 1-10K, page 2: followers 10K-20K, etc.). The list query ("who follows User A?") returns pages with a cursor, not the entire list. The cache entry for a celebrity's follower list is also paginated — the first page is hot-cached, later pages are fetched on demand. This pagination is essential: a single 50M-entry list would cause memory pressure in the cache and timeout on serialization.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (cursor pagination)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (large adjacency lists)]], Handling Large Blobs

6. **Multi-hop traversals in production use bounded exploration with sampling, not exhaustive BFS.** A naive 2-hop BFS from a user with 5,000 friends fans out to potentially 25M nodes — far too expensive for a real-time request. Production systems use a combination of: (a) fan-out limits (explore only the top 500 friends by engagement), (b) early termination (stop when you have enough candidates), (c) pre-computed "close friends" subgraph (a smaller graph of strong connections), and (d) offline batch computation of 2-hop neighborhoods that are refreshed hourly. The online traversal is a quick probe, not an exhaustive search.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing (pre-computation)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (traversal results)]], Scaling Reads

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — graph partitioning, shard-by-user strategy, cross-shard traversals
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — leader-follower for graph storage, read replicas for query throughput
  - [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] — forward and reverse indexes as graph access patterns
  - [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]] — consistency of follow/unfollow operations across indexes
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — TAO-style multi-level graph cache
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — sharded storage for 500B edges
  - [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] — distributing graph queries, handling hot partitions (celebrities)
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — propagating graph mutations to downstream consumers (timeline, recommendations)
- **Related exercises**:
  - [[04_twitter_timeline|Design: Twitter Timeline]] — the timeline consumes the social graph for fan-out decisions
  - [[05_notification_system|Design: Notification System]] — notifications use the graph to determine recipients
  - [[../10_low_level_design/06_distributed_lock|Design: Distributed Lock]] — cache invalidation across regions requires coordination
- **systems-forge modules**:
  - Graphs (adjacency list, BFS/DFS) — the social graph is a directed graph; traversals use BFS
  - Hash maps — the adjacency list cache is a hash map of user_id → edges
  - Bloom filters — fast negative lookups ("A does NOT follow B") for privacy checks
