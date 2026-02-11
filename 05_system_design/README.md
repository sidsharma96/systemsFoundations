# System Design

System design brings together all previous knowledge to architect scalable, reliable systems. This section provides frameworks for reasoning about large-scale systems.

## Learning Objectives

By completing this section, you will be able to:

1. Make accurate back-of-envelope estimations
2. Identify and apply common building blocks
3. Analyze tradeoffs in system design decisions
4. Design systems for specific requirements
5. Communicate design decisions effectively

## Section Structure

### [01. Estimation](./01_estimation/)
- Back-of-envelope calculations
- Powers of 2 reference
- Latency numbers
- Storage and bandwidth estimation
- **[Availability & SLOs](./01_estimation/availability.md)**: SLA/SLO/SLI, nines, MTTR/MTBF/RPO

### [02. Building Blocks](./02_building_blocks/)
- Load balancers
- Caches
- Message queues
- CDNs
- Databases (SQL vs NoSQL)
- Search systems
- **Deep Dives**:
  - [Load Balancing](./02_building_blocks/load_balancing_deep_dive.md): L4 vs L7, algorithms, health checks
  - [Caching Strategies](./02_building_blocks/caching_strategies.md): Read/write patterns, eviction, anti-patterns
  - [Rate Limiting](./02_building_blocks/rate_limiting.md): Token bucket, sliding window, load shedding

### [03. Case Studies](./03_case_studies/)
- **Interview-Style**: URL shortener, rate limiter, distributed cache, news feed, chat
- **[Industry Case Studies](./03_case_studies/industry_case_studies.md)**: Real-world lessons from WhatsApp, GitHub, Netflix, Airbnb, LinkedIn, Notion, Stripe

## Design Process Framework

### Step 1: Requirements Clarification (5 min)
- Functional requirements: What does the system do?
- Non-functional requirements: Scale, latency, availability
- Out of scope: What are we NOT building?

### Step 2: Estimation (5 min)
- Users/requests per day
- Storage requirements
- Bandwidth requirements
- Number of servers needed

### Step 3: High-Level Design (10 min)
- Draw major components
- Show data flow
- Identify key decisions

### Step 4: Deep Dive (20 min)
- Discuss critical components in detail
- Address bottlenecks
- Explain tradeoffs

### Step 5: Wrap Up (5 min)
- Summarize design
- Discuss future improvements
- Address operational concerns

## Core Principles

### Scalability Patterns

**Horizontal vs Vertical Scaling**:
- Vertical: Bigger machines (limited)
- Horizontal: More machines (preferred)

**Stateless Services**:
- No server-side session state
- Any server can handle any request
- Enables easy horizontal scaling

**Data Partitioning**:
- Distribute data across machines
- Key-based (hash) or range-based
- Consider hot spots and rebalancing

### Reliability Patterns

**Redundancy**:
- No single points of failure
- Multiple instances of each component
- Multi-region deployment

**Failure Handling**:
- Circuit breakers
- Retry with exponential backoff
- Graceful degradation

### Performance Patterns

**Caching**:
- Cache at multiple layers
- Consider cache invalidation
- Trade-off: Freshness vs performance

**Asynchronous Processing**:
- Decouple components with queues
- Handle spikes with buffering
- Improve user-perceived latency

## References

- **Designing Data-Intensive Applications** - Kleppmann (synthesis)
- **System Design Interview** - Alex Xu
- Company engineering blogs (Netflix, Uber, Facebook)

## Key Mindsets

1. **Start simple**: Don't over-engineer initially
2. **Know your numbers**: Estimation grounds design in reality
3. **Understand tradeoffs**: No perfect solution exists
4. **Design for failure**: Assume everything fails
5. **Consider operations**: Monitoring, debugging, deployment
