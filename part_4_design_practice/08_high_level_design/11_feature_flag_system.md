# Design: Feature Flag System

## Brief

Design a feature flag platform — like LaunchDarkly, Statsig, or Unleash — that enables engineering teams to toggle features on and off at runtime without deploying code. The system supports targeting rules (enable for 10% of users, enable for users in segment "beta-testers", enable for user ID 12345), flag dependencies, real-time flag updates, and an SDK that evaluates flags locally with near-zero latency. The core challenge: flag evaluation happens on every request in the application's hot path — it must be faster than a function call, not a network round-trip.

## Before You Begin

Spend 5 minutes thinking about:
- Why can't you just use config files or environment variables for feature flags?
- What's the difference between evaluating a flag locally (in-process SDK) vs. making an API call to a flag service? What are the latency implications?
- How do you update flag values across thousands of application instances without restarting them?
- What happens if the flag service is down? Should your application use the last known flag values or fail-safe defaults?
- How do you ensure that a user always sees the same flag value within a session (flag consistency)?

## Requirements

### Functional Requirements
1. Create, update, and delete feature flags via admin UI and API
2. Targeting rules: boolean flags, percentage rollouts, user segment targeting, individual user overrides
3. Server-side SDK: evaluate flags in-process with microsecond latency
4. Client-side SDK: evaluate flags in browser/mobile with flag data downloaded at initialization
5. Real-time flag updates: changes propagate to all SDK instances within 10 seconds
6. Flag dependencies: flag B can only be enabled if flag A is also enabled
7. Audit log: full history of flag changes (who changed what, when)
8. Environments: separate flag configurations for development, staging, production

### Non-Functional Requirements
- **Evaluation latency**: <1ms per flag evaluation in the SDK (in-process, no network call)
- **Update latency**: Flag changes reflected in all SDK instances within 10 seconds
- **Availability**: 99.99% effective availability (SDK continues working even if the backend is down)
- **Scalability**: Support 100,000 application instances evaluating flags, 10,000 unique flags
- **Throughput**: Each application instance evaluates ~1,000 flags/sec; aggregate: 100M evaluations/sec

### Out of Scope
- A/B testing with statistical analysis (flag system provides assignment; stats engine is separate)
- Feature management workflow (approval chains, scheduled rollouts — UI/process concerns)
- Flag-gated data migrations
- Cost attribution per flag

## Scale Parameters

- **Total flags**: ~10,000 across all projects and environments
- **SDK instances** (connected applications): ~100,000 at peak
- **Flag evaluations per second** (aggregate): ~100M
- **Flag changes per day**: ~500 (relatively rare writes)
- **Targeting rules per flag**: 1-20 rules (most flags have 2-3)
- **User segments**: ~1,000 defined segments, largest segment: 10M users
- **Flag data payload size**: ~500KB-2MB per environment (all flags + rules serialized)
- **SSE/WebSocket connections**: ~100,000 (one per SDK instance)

## Design Sections

### 1. Flag Data Model and Evaluation Engine

Think about: A flag has a key, a type (boolean, string, number, JSON), and a set of targeting rules that determine the value for a given evaluation context (user attributes, environment). The evaluation engine must be fast enough to run in the application's hot path.

Consider:
- Flag structure: key, type, default value, targeting rules (ordered list), fallthrough value
- Targeting rule structure: conditions (attribute matches), percentage rollout, value to serve
- Evaluation logic: iterate through rules in order, first matching rule wins. If no rule matches, return fallthrough value.
- User context: attributes passed to the evaluation (user_id, email, plan, country, custom attributes)
- Percentage rollout: deterministic hashing (`hash(flag_key + user_id) % 100 < percentage`) — same user always gets the same value
- Performance: the evaluation engine is a pure function — no I/O, no state mutation, just attribute matching and hashing

**Interviewer follow-up**: "You use `hash(flag_key + user_id) % 100` for percentage rollouts. You enable flag 'new-checkout' at 10%. Then you increase it to 20%. The original 10% of users should still be in the enabled group — you don't want users to flip back and forth. Does your hashing scheme guarantee this?"

**Interviewer follow-up**: "A targeting rule says 'enable for users in segment beta-testers.' The segment has 100,000 user IDs. How do you represent this in the SDK's local data store? Downloading 100K user IDs to every application instance seems expensive."

### 2. SDK Architecture — Local Evaluation vs. Remote Evaluation

Think about: The SDK is the most critical component — it runs inside every application instance and evaluates flags on every request. The evaluation must be <1ms, which means it cannot make a network call per evaluation.

Consider:
- Local evaluation: the SDK downloads all flag data at initialization and evaluates locally (in-process, in-memory). No network call per evaluation.
- Flag data synchronization: the SDK periodically polls for updates or receives push updates (SSE/WebSocket)
- Initialization: what happens during the first few seconds when the SDK hasn't loaded flag data yet? (Use hardcoded defaults? Block until loaded?)
- Offline resilience: if the backend is unreachable, the SDK uses the last known flag data from a local cache (file, localStorage)
- Client-side vs. server-side: client-side SDKs (browser/mobile) should NOT receive all targeting rules (security risk — rules might expose business logic). Instead, the server evaluates for the user and sends only the final flag values.

**Interviewer follow-up**: "Your SDK initializes by downloading ~1MB of flag data. You have 100,000 application instances. They all restart during a deployment. That's 100,000 simultaneous requests for 1MB each — 100GB of bandwidth in seconds. How do you handle this thundering herd?"

**Interviewer follow-up**: "Your SDK stores flag data in memory. A memory leak in the application causes it to OOM-kill. On restart, the SDK re-initializes and downloads flag data. During the download (~200ms), all flag evaluations return the default value. For a flag that controls a critical payment flow, this means 200ms of incorrect behavior on every application restart. How do you mitigate this?"

### 3. Real-Time Flag Updates — Push Propagation

Think about: When an engineer toggles a flag in the admin UI, that change must propagate to 100,000 SDK instances within 10 seconds. How do you push updates at this scale?

Consider:
- Server-Sent Events (SSE) vs. WebSocket vs. polling for change notification
- Update payload: send the full flag data set (~1MB) on every change? Or send a diff/patch?
- Connection management: 100,000 persistent connections from SDK instances to the update service
- Fan-out architecture: the update service can't maintain 100K connections on a single server. Use a pub/sub layer (Redis Pub/Sub, Kafka) to fan out to multiple edge servers.
- Ordering: what if two flag changes happen in quick succession? The SDK must apply them in order.
- Efficiency: most flag changes affect 1 flag out of 10,000. Sending 1MB for a 100-byte change is wasteful.

**Interviewer follow-up**: "You're using SSE with 100K connections spread across 50 edge servers (2,000 connections each). An engineer changes a flag. The change must propagate to all 50 servers, which then push to their connected SDKs. What's the fan-out architecture? How do you ensure all 50 servers receive the update?"

**Interviewer follow-up**: "An SDK instance is behind a corporate proxy that doesn't support SSE. How does it receive flag updates? What's the fallback mechanism?"

### 4. Segment Management and Large Audiences

Think about: Targeting rules reference segments — predefined groups of users. A segment might be "beta-testers" (100K users), "enterprise-plan" (5M users), or "country:US" (100M users). How do you evaluate segment membership efficiently?

Consider:
- Segment types: static lists (explicit user IDs), rule-based (user.plan == "enterprise"), computed (users who logged in last 7 days)
- Static list segments: how do you transmit a list of 100K user IDs to 100K SDK instances? (That's 100K × 100K IDs — doesn't scale)
- Segment evaluation: for rule-based segments, evaluate the rule against the user context at flag evaluation time
- Precomputed segment membership: server-side precompute "is user X in segment Y?" and include in the user context
- Large segment optimization: use Bloom filters or server-side segment evaluation for large static lists

**Interviewer follow-up**: "You have a segment 'high-value-users' with 500K user IDs. You can't download this to every SDK instance. How do you evaluate 'enable for high-value-users' without a network call per evaluation?"

**Interviewer follow-up**: "You use a Bloom filter to approximate large segment membership in the SDK. Your Bloom filter has a 1% false positive rate for a 500K-member segment. That means ~1% of non-segment users incorrectly receive the feature. For a billing-related flag that grants a discount, this 1% false positive rate costs real money. How do you handle segments where false positives are unacceptable? Can you combine Bloom filters with server-side verification?"

### 5. Consistency and Correctness

Think about: Flags affect critical code paths (payment flows, feature access, pricing). Incorrect evaluation can charge users the wrong price or expose unfinished features. What correctness guarantees does the system need?

Consider:
- Sticky evaluation: a user should see the same flag value throughout a session (even if the flag changes mid-session)
- Deterministic rollout: percentage-based rollouts must be deterministic — same user, same result, every time
- Flag dependencies: flag B requires flag A to be enabled. If A is disabled, B must also be disabled regardless of its own rules.
- Cross-environment safety: a flag enabled in staging but not production should never leak into production
- Testing: how do you test targeting rules before they go live?

**Interviewer follow-up**: "An engineer enables a flag at 5%, observes no issues, and increases it to 10%. They expect the original 5% of users to remain in the treatment group. But your hashing scheme reassigns some users when the percentage changes. How do you prevent this?"

**Interviewer follow-up**: "Two flags interact: flag A controls the new checkout UI, flag B controls a new payment processor. A user has both flags enabled. It turns out the new checkout UI has a bug with the new payment processor. How do you quickly disable just this combination?"

### 6. Backend Infrastructure and Admin API

Think about: The backend stores flag definitions, serves flag data to SDKs, processes changes, and maintains audit logs. The write path (flag changes) is infrequent but critical; the read path (SDK initialization and updates) is high-throughput.

Consider:
- Storage: PostgreSQL for flag definitions, audit logs, segments. Redis for real-time flag data serving.
- API design: CRUD for flags, rules, segments. Bulk operations (enable/disable multiple flags atomically).
- Caching: flag data is read-heavy (100K SDK instances polling/connecting) and write-rare (~500 changes/day). Aggressive caching with invalidation on change.
- Multi-environment: separate flag configurations per environment, with the ability to promote a configuration from staging to production.
- Audit log: immutable append-only log of all flag changes with user attribution

**Interviewer follow-up**: "You need to serve flag data to 100,000 SDK instances. Each instance requests ~1MB of flag data on initialization and polls every 30 seconds for updates. At 100K instances polling every 30 seconds, that's ~3,300 requests/sec. How do you serve this without overwhelming your backend? Can you use a CDN?"

**Interviewer follow-up**: "An engineer accidentally creates a circular flag dependency: flag A depends on flag B, and flag B depends on flag A. When the SDK evaluates flag A, it checks flag B, which checks flag A, causing an infinite loop. How does your system detect and prevent circular dependencies at creation time? What happens at evaluation time if a cycle slips through?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Local evaluation (in-process SDK) vs. remote evaluation (API call per flag)** — Local evaluation gives microsecond latency and works when the backend is down. But it requires downloading all flag data to every instance (bandwidth, memory) and means flag changes take seconds to propagate (eventual consistency). Remote evaluation is always fresh but adds network latency (5-50ms per evaluation) and creates a dependency on the flag service for every request. The industry has converged on local evaluation for server-side SDKs — the latency benefit is decisive. Client-side SDKs use a hybrid: server evaluates flags for the specific user, client receives only the final values.

2. **SSE vs. polling for flag updates** — SSE provides near-instant propagation (~1-2 seconds) but requires persistent connections (100K connections = significant infrastructure). Polling every 30 seconds is simpler and stateless but adds up to 30 seconds of staleness. The practical answer: SSE as the primary mechanism, with polling as a fallback for environments where SSE doesn't work (corporate proxies, Lambda functions).

3. **Full flag data sync vs. incremental diffs** — Sending the full flag data set (~1MB) on every change is simple and self-healing (if a diff is missed, the next full sync corrects it). Incremental diffs are more efficient but require ordering, missed-update detection, and periodic full syncs as a fallback. Most production systems use full sync (flag data is small enough) with compression (gzip brings 1MB to ~100KB).

4. **Segment data in SDK vs. segment evaluation on server** — Small segments (rule-based, <1,000 user IDs) can be embedded in the SDK's flag data and evaluated locally. Large segments (100K+ user IDs) can't be downloaded to every instance. The solution: evaluate large segment membership server-side and include the result in the user context that's passed to the SDK. This shifts the problem from the SDK to the application's user context construction.

5. **Flag change propagation speed vs. system stability** — Instant propagation is desirable but can cause issues: if a buggy flag is enabled globally, instant propagation affects all users within seconds. Gradual propagation (roll out the flag change to SDKs over 5 minutes) provides a window to detect issues before full blast. But engineers expect flags to take effect immediately. The compromise: instant propagation by default, with an optional "gradual rollout" mode for high-risk flags.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Explains the local evaluation model (in-process, no network per evaluation) and why it's necessary for <1ms latency
- [ ] Designs the SDK architecture: initialization, flag data storage, evaluation engine, offline resilience
- [ ] Addresses flag data synchronization with a specific push mechanism (SSE, WebSocket, or polling with trade-offs)
- [ ] Handles the thundering herd on SDK initialization (100K instances restarting)
- [ ] Designs deterministic percentage rollouts with stable hashing (users don't flip on percentage changes)
- [ ] Addresses large segment evaluation (can't download 100K+ user ID lists to every SDK)
- [ ] Discusses flag change propagation latency and its interaction with the consistency model
- [ ] Handles SDK offline resilience (local cache, stale data usage, graceful degradation)
- [ ] Considers the client-side SDK security model (don't expose targeting rules to the browser)
- [ ] Provides operational concerns: audit logging, environment separation, testing rules before deployment

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The flag evaluation latency constraint (<1ms) fundamentally shapes the architecture — it forces local evaluation, which means every SDK instance is a replica of the flag database.** This is a distributed systems problem disguised as a product feature. 100,000 SDK instances each hold a copy of the flag configuration. Changes must propagate to all replicas within 10 seconds. The flag service is a replicated state machine with eventual consistency. Understanding this framing is what separates a staff-level answer: you're not just building a config API — you're building a distributed data replication system where the "database" is the SDK instances.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication (leader-follower)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (distributed cache)]], Scaling Reads, Real-time Updates

2. **The SDK's offline resilience is more important than the backend's availability — and this inverts the typical reliability thinking.** If the backend has 99.9% uptime (8.7 hours of downtime/year), the SDK must handle those hours gracefully. Because the SDK evaluates locally from cached data, the backend can be completely down and the application still evaluates flags correctly using stale data. The SDK's local cache (file-based for server-side, localStorage for client-side) persists across restarts. This means the effective availability of flag evaluation is ~99.99%+ even though the backend is only 99.9%. The design priority is: SDK resilience > backend availability > propagation speed.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (offline resilience)]], [[../../part_2_modern_systems/06_observability_operations/03_operational_patterns/operational_patterns|Operational Patterns (graceful degradation)]], Scaling Reads

3. **Deterministic percentage rollouts using consistent hashing is a correctness requirement, not an optimization.** When a flag is at 10% and increased to 20%, the original 10% must remain in the treatment group — you can't reassign users. The hash function `hash(flag_key + user_id) % 100` assigns each user a stable bucket (0-99). At 10%, buckets 0-9 are enabled. At 20%, buckets 0-19 are enabled — the original 0-9 are preserved. This is the same principle as consistent hashing in distributed caches: when the capacity changes, most assignments remain stable. If your hashing doesn't provide this stability, every percentage change causes users to experience feature flipping.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (consistent hashing)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (stable assignment)]], Dealing with Contention

4. **Client-side SDKs must NEVER receive targeting rules — only pre-evaluated flag values for the specific user.** If you send targeting rules to the browser (e.g., "enable for users with plan=enterprise"), you expose business logic, pricing tiers, and internal segmentation to anyone who inspects the payload. Instead, the server-side flag service evaluates the flag for user X and sends only the result: `{feature_new_pricing: true}`. This means client-side flag evaluation is a network call (to your backend, which evaluates locally), not a local evaluation. This is a security constraint that shapes the entire client-side SDK architecture.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (security)]], [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (edge evaluation)]], Scaling Reads

5. **Flag data is small enough (~1MB) that full-sync-on-change is simpler and more reliable than incremental diffs.** At 10,000 flags with an average of 3 rules each, the serialized flag data is ~500KB-2MB. With gzip compression, that's ~50-200KB. Sending this on every change (500 changes/day) is trivial in bandwidth terms. Incremental diffs save bandwidth but introduce ordering dependencies (what if a diff is missed?), require a sequence number protocol, and need periodic full syncs as a correction mechanism. The engineering effort of incremental diffs isn't justified by the bandwidth savings at this data size. This is a case where "the simple solution that works" beats "the elegant solution that's complex."
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (invalidation strategy)]], [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication (full vs. incremental)]], Scaling Reads, Real-time Updates

6. **The kill switch use case — instantly disabling a broken feature across all servers — is the flag system's most critical operational function, and it sets the upper bound for propagation latency.** When a newly launched feature causes a production incident, the engineer toggles the flag off. The propagation time (flag change to all SDKs reflecting the change) directly determines the incident's blast radius. At 10 seconds propagation, a bad deploy affects users for 10 seconds after the kill switch is hit. At 60 seconds (polling), the incident continues for a full minute. This is why SSE/WebSocket push is worth the infrastructure complexity — it's not about developer convenience, it's about incident response speed. The flag system is a safety mechanism, not just a deployment tool.
   - *Pattern Tags*: [[../../part_2_modern_systems/06_observability_operations/03_operational_patterns/operational_patterns|Operational Patterns (kill switch)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (real-time updates, SSE)]], Real-time Updates

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — the SDK local evaluation model is a distributed replication system
  - [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] — flag change ordering, version numbers for flag data sets
  - [[../../part_1_foundations/02_networking/02_transport/transport|Transport]] — SSE/WebSocket for real-time flag updates
  - [[../../part_2_modern_systems/06_observability_operations/03_operational_patterns/operational_patterns|Operational Patterns]] — feature flags as a deployment safety mechanism, kill switches, canary releases
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — SDK local cache, CDN for flag data, offline resilience
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — SSE for real-time updates, REST for flag management, SDK design
  - [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge]] — CDN for flag data distribution, edge evaluation for client-side SDKs
  - [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] — consistent hashing for percentage rollouts, connection distribution for SSE
- **Related exercises**:
  - [[15_ab_testing_platform|Design: A/B Testing Platform]] — flag-based experiment assignment is the foundation of A/B testing
  - [[12_cdn_design|Design: CDN]] — similar edge distribution and cache invalidation challenges
  - [[../10_low_level_design/02_circuit_breaker|Design: Circuit Breaker]] — feature flags as a runtime circuit breaker mechanism
- **systems-forge modules**:
  - Hash maps — flag data store in SDK, segment membership lookup
  - Bloom filters — efficient membership testing for large segments
  - Consistent hashing — deterministic percentage rollout assignment
