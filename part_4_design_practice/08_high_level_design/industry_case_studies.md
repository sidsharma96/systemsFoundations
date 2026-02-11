# Real-World Industry Case Studies

Learning from how successful companies solve scaling challenges provides invaluable context for system design. These case studies are drawn from engineering blogs and conference talks.

---

## WhatsApp: Serving 1 Billion Users with 50 Engineers

In 2016, WhatsApp reached a billion users with remarkable efficiency:
- 42 billion messages sent daily
- 1.6 billion pictures sent daily
- 250 million videos sent daily
- Only ~50 engineers

### Engineering Philosophy

**1. Keep Things Small**
```
Team size: 1-3 engineers per team
Server ratio goal: 1 million users per server
Principle: Fewer systems = fewer things to break
```

**2. Keep Things Simple**
- "Just Enough Engineering" mantra
- Avoid over-investing in systems
- Simplest approach is usually the right approach
- Avoid automation unless absolutely necessary

**3. Single-Minded Focus**
- Product dedicated to core communications
- No bells and whistles
- Simpler product = easier to scale

### Technical Stack

**Erlang**
- Designed for concurrency from the start
- Fault tolerance is a first-class feature
- Hot code swapping for zero-downtime deployments
- OTP for distributed systems primitives

**FreeBSD**
- OS choice based on founders' Yahoo! experience
- Strong networking stack
- Predictable performance

**Vertical Scaling First**
- Maximize each server before adding more
- Fewer servers = simpler operations
- Easier to reason about system behavior

### Key Takeaways

1. Small, focused teams can scale to billions of users
2. Simplicity is a feature, not a limitation
3. Vertical scaling is underrated
4. Technology choices should match team expertise

---

## GitHub: Monolith to Microservices

GitHub scaled a Ruby on Rails monolith to serve 50 million developers and 100 million repositories before transitioning to microservices.

### Why They Changed

The monolith worked well initially:
- Everyone knew the codebase
- Easy onboarding (up and running in hours)
- Simple deployment model

But at scale:
- Deploys took over a day
- Code changes had unintended consequences
- Unclear ownership boundaries
- Difficult for new engineers (especially non-Ruby)

### Transition Strategy

**Step 1: Data Separation First**

```
Schema Domains:
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│   Repositories  │  │      Users      │  │    Projects     │
├─────────────────┤  ├─────────────────┤  ├─────────────────┤
│ pull_requests   │  │ users           │  │ projects        │
│ issues          │  │ profiles        │  │ boards          │
│ review_comments │  │ settings        │  │ columns         │
└─────────────────┘  └─────────────────┘  └─────────────────┘
```

- Identified functional boundaries in database schemas
- Grouped tables into "schema domains"
- SQL linters to detect cross-domain queries
- Rewrote queries that crossed boundaries

**Step 2: Extract Core Services First**

```
Dependency Direction:

    Monolith ──────────────> Microservice
    (inside)                   (outside)

    CORRECT: Inside → Outside
    WRONG: Outside → Inside (creates distributed monolith)
```

First extraction: Authentication & Authorization
- Used Twirp (gRPC-like) for communication
- Maintained dependency direction

**Step 3: Database Partitioning with Vitess**

```
Before (2019): 950,000 queries/sec on single cluster
After (2021):  1,200,000 queries/sec across partitioned clusters
               Average load per host halved
```

- Virtual partitioning before physical separation
- Used Vitess for MySQL sharding
- Zero-downtime migrations

### Anti-Patterns to Avoid

1. **Distributed Monolith**: Microservices with tight coupling
2. **Shared Databases**: Multiple services accessing same tables directly
3. **Orphaned Tooling**: Keeping monolith-only tools that prevent migration

### Key Takeaways

1. Data separation comes before service separation
2. Maintain clear dependency directions
3. Hybrid monolith-microservices can work well
4. Extract core services first, features later

---

## Notion: Sharding PostgreSQL

Notion sharded their Postgres database at application level when they hit scalability limits.

### When to Shard

Signs they needed sharding:
- VACUUM process consistently stalling
- Risk of transaction ID wraparound
- Read replicas couldn't keep up

### Approach: Application-Level Sharding

```
Why not third-party solutions (Citus)?
- Opaque sharding logic
- Hard to debug
- Less control over data placement
```

### Shard Key Selection

```
Chosen: workspace_id (UUID)

Workspace A ──┐
Workspace B ──┼──> Hash(UUID) ──> Shard Assignment
Workspace C ──┘

Benefits:
- Natural isolation boundary
- Uniform UUID distribution
- Queries rarely cross workspaces
```

### Shard Topology

```
460 logical shards
 32 physical databases
~15 logical shards per database

Reasoning:
- Handles current data
- Room for 2 years of growth
- Flexible rebalancing
```

### Migration Strategy

```
1. Double-write
   ├─> Old DB
   └─> New Sharded DB

2. Backfill
   Old Data ──> New Sharded DB

3. Verification
   Compare old vs new data

4. Switch-over
   ├─> Start with double-reads
   └─> Migrate all reads to new DB
```

### Key Takeaways

1. Vacuum issues are a sign you're outgrowing single Postgres
2. Application-level sharding gives more control
3. Choose shard key based on natural data boundaries
4. Plan for more logical shards than you need

---

## Netflix: Prioritized Load Shedding

Netflix handles 220 million users across multiple devices, requiring sophisticated load management.

### Problem

During incidents:
- Under-scaled services
- Network issues
- Cloud provider outages
- Code bugs

Users must still be able to stream content.

### Solution: Prioritized Load Shedding

**Request Priority Scoring (0-100)**

```
0 = Highest priority (never shed)
100 = Lowest priority (shed first)

Dimensions:
┌─────────────────┬──────────────────────────────────────────┐
│ Functionality   │ Impact on user experience                │
│ Throughput      │ Volume of traffic type                   │
│ Criticality     │ Is there an acceptable fallback?         │
│ Request State   │ User-initiated vs app-initiated          │
└─────────────────┴──────────────────────────────────────────┘
```

**Example Priority Assignments**

```
High Priority (0-20):
- Stream playback requests
- Authentication

Medium Priority (20-50):
- Browse/search requests
- Profile data

Low Priority (50-100):
- Trailer autoplays
- Background logging
- Analytics events
```

### Implementation in Zuul (API Gateway)

```
Request Flow:
                                    ┌──────────────┐
Request ─> NLB ─> Zuul ─> Filters ─>│ Add Priority │
                           │        │    Score     │
                           │        └──────────────┘
                           ▼
                    ┌──────────────┐
                    │   Global     │ (Protect gateway itself)
                    │  Throttling  │
                    └──────────────┘
                           │
                           ▼
                    ┌──────────────┐
                    │   Service    │ (Protect individual services)
                    │  Throttling  │
                    └──────────────┘
```

**Throttling Algorithm**

```
Overload %    Priority Threshold
   35%    ─>     95 (only very low priority shed)
   50%    ─>     80
   80%    ─>     50 (half of traffic shed)
```

### Validation with Chaos Testing

1. Create failure injection points in Zuul
2. A/B test with small user groups
3. Measure playback experience impact
4. Iterate on priority assignments

### Key Takeaways

1. Not all requests are equal - prioritize them
2. Define graceful fallbacks for low-priority requests
3. Implement at the edge (API gateway)
4. Test with real traffic using chaos engineering

---

## Airbnb: Architecture Evolution

Airbnb evolved through three distinct architectural phases.

### Phase 1: Monolith (2008-2017)

```
Ruby on Rails Monolith

Pros:
+ Full-stack engineers could work on anything
+ Single team could ship end-to-end features
+ Simple local development
+ Easy code navigation

Cons (at scale):
- Impossible to understand entire codebase
- Unclear ownership
- Slow deploys (sometimes > 1 day)
- Code changes caused unintended effects
```

### Phase 2: Microservices (2017-2020)

**Service Types**

```
┌────────────────────┐
│ UI Aggregation     │ ─ Combines data for frontend
├────────────────────┤
│ Business Logic     │ ─ Functions, combinations
├────────────────────┤
│ Workflow Services  │ ─ Write orchestration
├────────────────────┤
│ Data Services      │ ─ Read/write data
└────────────────────┘
```

**Ownership**: One team per service (teams can own multiple services)

**Challenges Emerged**:
- Managing service dependencies became difficult
- Building features required coordinating many teams
- Priority alignment across teams was hard

### Phase 3: Micro + Macroservices (2020-)

```
                    ┌─────────────────┐
                    │ Internal Backend│
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │ Data Aggregator │
                    └────────┬────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │                    │                    │
┌───────▼───────┐   ┌───────▼───────┐   ┌───────▼───────┐
│ Service Block │   │ Service Block │   │ Service Block │
│  (Bookings)   │   │  (Payments)   │   │  (Search)     │
├───────────────┤   ├───────────────┤   ├───────────────┤
│ microservice  │   │ microservice  │   │ microservice  │
│ microservice  │   │ microservice  │   │ microservice  │
│ microservice  │   │ microservice  │   │ microservice  │
└───────────────┘   └───────────────┘   └───────────────┘
```

**Service Blocks**: Collections of related microservices with unified APIs

**Data Aggregator**: Single source of truth for API schemas
- Risk: Can become a new monolith
- Mitigation: Strict discipline about what belongs where

### Key Takeaways

1. Architecture should evolve with company growth
2. Monoliths work well for startups
3. Microservices solve ownership but create coordination overhead
4. Hybrid approaches can balance both concerns

---

## LinkedIn: Scaling HDFS to 1 Exabyte

LinkedIn stores 1 exabyte (1 million TB) across HDFS clusters.

### Scale Context

```
2015: 20 PB (largest cluster)
2021: 500 PB (largest cluster)
       1 EB (total across all clusters)

Growth: ~25x in 6 years
```

### HDFS Architecture

```
┌─────────────┐
│  NameNode   │ ─ Metadata, file-to-block mappings
└──────┬──────┘
       │ coordinates
       │
┌──────▼──────────────────────────────────┐
│              DataNodes                   │
├──────────┬──────────┬──────────┬────────┤
│ Block A  │ Block B  │ Block C  │  ...   │
│ (128MB)  │ (128MB)  │ (128MB)  │        │
└──────────┴──────────┴──────────┴────────┘

Client ─> NameNode: "Where is file X?"
NameNode ─> Client: "DataNode 3, Block B"
Client ─> DataNode 3: Read Block B
```

### Challenge: NameNode as Single Point of Failure

```
Problem:
- NameNode restart: > 1 hour for 500 PB cluster
- All jobs suspended during restart
- Expensive downtime

At 500 PB:
- Millions of files
- Massive metadata
- Cold start is extremely slow
```

### Solutions

**1. NameNode Federation**
- Multiple NameNodes, each managing a portion of namespace
- Reduces single node metadata load

**2. Observer NameNodes**
- Read-only replicas of active NameNode
- Handle read traffic
- Reduce load on active NameNode

**3. Router-Based Federation**
- Client-side routing layer
- Abstracts underlying NameNode topology
- Enables transparent scaling

### Performance at Scale

```
Metrics:
- 10,000+ nodes in largest cluster
- Average RPC latency: < 10ms
- Handles petabytes of daily writes
```

### Key Takeaways

1. Single points of failure become critical at scale
2. Federate metadata to reduce bottlenecks
3. Cold start time matters for reliability
4. Read replicas can dramatically reduce load

---

## Stripe: Rate Limiting at Scale

Stripe's approach to protecting their payment API.

### Four Types of Limiters

**1. Request Rate Limiter**
- Restricts users to N requests/second
- Allows brief bursts above cap
- Token bucket algorithm

**2. Concurrent Requests Limiter**
- Restricts N API requests in progress simultaneously
- Protects CPU-intensive endpoints

**3. Fleet Usage Load Shedder**
```
Traffic Types:
┌──────────────────┬──────────────────┐
│ Critical Methods │ create_charge    │
│ Non-Critical     │ list_charges     │
└──────────────────┴──────────────────┘

Reservation: 10% of infrastructure for critical requests
If non-critical exceeds 90%, return 503
```

**4. Worker Utilization Load Shedder**

```
Priority Tiers (shed from bottom up):
1. Test mode traffic
2. GETs
3. POSTs
4. Critical methods

When workers back up, start shedding tier 1, then 2, etc.
```

### Token Bucket Implementation

```python
class TokenBucket:
    def __init__(self, capacity, refill_rate):
        self.capacity = capacity
        self.tokens = capacity
        self.refill_rate = refill_rate  # tokens/second
        self.last_refill = time.time()

    def allow_request(self):
        self._refill()
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False

    def _refill(self):
        now = time.time()
        elapsed = now - self.last_refill
        self.tokens = min(
            self.capacity,
            self.tokens + elapsed * self.refill_rate
        )
        self.last_refill = now
```

### Key Takeaways

1. Multiple layers of protection (rate limit + load shed)
2. Distinguish between request types
3. Reserve capacity for critical operations
4. Different strategies for different failure modes

---

## Uber: API Gateway Architecture

How Uber routes billions of requests through their API Gateway.

### Components

```
Request Flow:

┌─────────────┐
│   Client    │
└──────┬──────┘
       │
┌──────▼──────┐
│  Protocol   │ ─ Deserialize JSON/Thrift/Protobuf
│  Manager    │
└──────┬──────┘
       │
┌──────▼──────┐
│ Middleware  │ ─ Rate limiting, auth, etc.
│   Stack     │   (YAML configured)
└──────┬──────┘
       │
┌──────▼──────┐
│  Endpoint   │ ─ Request validation,
│  Handler    │   payload transformation
└──────┬──────┘
       │
┌──────▼──────┐
│   Client    │ ─ Protocol-aware service call
└─────────────┘
```

### Configuration-Driven

Engineers configure their endpoints via UI:
- Path and request/response types
- Rate limits
- Allowed apps
- Observability settings

Gateway generates functional APIs from config.

### Middleware Chain

```yaml
middleware:
  - name: rate_limiter
    config:
      requests_per_second: 100
  - name: authenticator
    config:
      required: true
  - name: circuit_breaker
    config:
      threshold: 50%
```

If any middleware fails, request short-circuits with appropriate response.

### Key Takeaways

1. Configuration-driven APIs reduce boilerplate
2. Middleware chains provide composable functionality
3. Protocol abstraction enables flexibility
4. Self-service reduces gateway team bottleneck

---

## Exercises

### Exercise 1: Apply WhatsApp Principles

Your startup is scaling from 100K to 10M users:

1. What systems would you keep simple vs. invest in?
2. How would you structure your team?
3. What technology choices would you make?

### Exercise 2: Plan a Monolith Decomposition

You have a Django monolith with:
- User management
- Payment processing
- Notification system
- Analytics

Following GitHub's approach:
1. Define schema domains
2. Identify cross-domain queries to fix
3. Which service would you extract first? Why?

### Exercise 3: Design Load Shedding

For an e-commerce platform during Black Friday:

1. Create a request priority taxonomy
2. Identify graceful fallbacks for each priority level
3. Define throttling thresholds

### Exercise 4: Choose a Sharding Strategy

Your SaaS platform is hitting database limits:
- 50M users across 10K organizations
- Organizations vary from 10 to 100K users
- Heavy read workload with moderate writes

1. What would be your shard key?
2. How many shards would you plan for?
3. Design the migration strategy

---

## References

- "WhatsApp Engineering" - Rick Reed, Erlang Factory 2014
- "GitHub's Journey from Monolith to Microservices" - Sha Ma, QCon 2020
- "How Notion Sharded Their Database" - Notion Engineering Blog
- "Zuul's Journey to Non-Blocking" - Netflix Tech Blog
- "Airbnb's Great Migration" - Jessica Tai, QCon 2020
- "Scaling HDFS to 1 Exabyte" - LinkedIn Engineering Blog
- "Stripe's Rate Limiters" - Stripe Engineering Blog
- "Uber's API Gateway" - Uber Engineering Blog
