# Module 10: Low-Level Component Design

Low-level component design sits between algorithm problems and full system design. Instead of designing Twitter's timeline (high-level) or implementing a B-tree (algorithms), you design the **connection pool** that sits between your service and the database, or the **circuit breaker** that prevents cascading failures.

These exercises test whether you can take a well-defined component, design its API, choose the right internal data structures, handle concurrency and failure modes, and reason about performance characteristics --- all in 45 minutes.

## Why This Matters

Staff-level engineers don't just draw architecture diagrams. They design the components *inside* the boxes. When a team says "we need a rate limiter," someone has to decide:

- What interface does it expose?
- What data structures make it fast?
- What happens when the Redis backing store is unreachable?
- How does it behave under 10x traffic spikes?

That someone is you.

## The 4-Phase Approach

Every component design follows the same progression. Internalize this until it becomes automatic.

### Phase 1: API Design (10 minutes)

Start with the **consumer's perspective**. What methods does this component expose? What are the parameters and return types? How does error handling work?

Key questions:
- Who calls this component? (Application code? Framework? Other components?)
- Is it synchronous or asynchronous?
- What configuration does it need at initialization?
- What are the error cases and how are they surfaced? (Exceptions? Result types? Error codes?)
- Is it thread-safe? Does the caller need to worry about concurrency?

> **Anti-pattern**: Designing the internals first and wrapping an API around them. The API should reflect the consumer's mental model, not your implementation.

### Phase 2: Data Model (10 minutes)

What internal state does this component maintain? What data structures make the operations efficient?

Key questions:
- What state is mutable? What is immutable?
- What is the memory footprint? Does it grow unboundedly?
- How is state protected from concurrent access? (Locks? Lock-free structures? Single-threaded event loop?)
- Is any state persisted? What happens on restart?

> **Anti-pattern**: Using a hash map for everything. Choose data structures that match your access patterns. A connection pool needs a queue. A rate limiter needs a counter with time bucketing. A circuit breaker needs a state machine.

### Phase 3: Key Algorithms (10 minutes)

What are the core operations and what are their performance characteristics?

Key questions:
- What is the time complexity of each API method?
- Are there any hot paths that need to be lock-free?
- What algorithms power the non-trivial operations? (Eviction? Scheduling? Routing?)
- What are the edge cases? (Empty state? Full capacity? Clock skew?)

> **Anti-pattern**: Over-optimizing before establishing correctness. Get the semantics right first, then optimize the hot path.

### Phase 4: Failure Scenarios (10 minutes)

What can go wrong, and how does the component behave when it does?

Key questions:
- What happens when a dependency (network, disk, clock) is unavailable?
- What happens under resource exhaustion? (Memory? File descriptors? Thread pool?)
- What happens during a partial failure? (Some replicas up, some down?)
- How does the component degrade gracefully? (Shed load? Return stale data? Fail fast?)
- What monitoring/observability does the component expose?

> **Anti-pattern**: "It throws an exception." That's not a design --- that's punting. Define *what kind* of exception, *when* it's thrown, and *what the caller should do*.

## The 10 Exercises

Each exercise targets a specific class of component that appears in nearly every production system.

| # | Exercise | Core Challenge | Real-World Analog |
|---|----------|---------------|-------------------|
| 01 | [[01_connection_pool\|Connection Pool]] | Resource lifecycle + bounded concurrency | PgBouncer, HikariCP, Go's `database/sql` |
| 02 | [[02_circuit_breaker\|Circuit Breaker]] | State machine + failure detection | Netflix Hystrix, resilience4j, Envoy |
| 03 | [[03_distributed_rate_limiter\|Distributed Rate Limiter]] | Distributed counting + time windowing | Stripe, Cloudflare, Kong |
| 04 | [[04_job_scheduler\|Job Scheduler]] | Priority queue + time-based execution | Celery Beat, Quartz, Kubernetes CronJob |
| 05 | [[05_pub_sub_system\|Pub/Sub System]] | Fan-out + ordering + durability | Redis Pub/Sub, Google Pub/Sub, SNS |
| 06 | [[06_distributed_lock\|Distributed Lock]] | Consensus-lite + fencing + TTL | Redlock, ZooKeeper, etcd |
| 07 | [[07_url_shortener\|URL Shortener]] | Encoding + storage + redirect perf | Bitly, TinyURL |
| 08 | [[08_write_through_cache\|Write-Through Cache]] | Consistency + invalidation + eviction | Application-level caching, DAX, Readthrough |
| 09 | [[09_event_sourcing\|Event Sourcing Store]] | Append-only log + projections + replay | Stripe ledger, EventStoreDB, Axon |
| 10 | [[10_webhook_delivery\|Webhook Delivery System]] | Reliable delivery + retry + backoff | Stripe webhooks, GitHub webhooks, Svix |

## How to Use These Exercises

1. **Read the Brief and Requirements** — understand what you're building and the constraints
2. **Design the API first** — write method signatures and document behavior on paper or whiteboard
3. **Choose your data structures** — draw the internal state and how it changes
4. **Walk through the algorithms** — trace key operations step by step
5. **Attack the failure scenarios** — for each one, explain what the component does
6. **Check Key Insights** — open the collapsible section and see what you missed

**Time target**: 45 minutes per exercise, matching a real coding interview slot.

## What Separates Senior from Staff-Level Answers

| Dimension | Senior | Staff |
|-----------|--------|-------|
| **API** | Correct methods | Correct methods + error semantics + configuration surface |
| **Data model** | Working structure | Right structure for the access pattern + bounded memory |
| **Algorithms** | Correct | Correct + complexity analysis + concurrency-safe |
| **Failures** | "It retries" | Specific failure modes with specific degradation strategies |
| **Production** | "Use Redis" | Explains *why* Redis (or why not), names real systems |

## Connections

- **Prerequisite**: [[../../part_1_foundations/overview|Part 1: Theory Foundations]] — concurrency, persistence, and networking fundamentals power these designs
- **Prerequisite**: [[../../part_3_building_blocks/07_building_blocks/building_blocks|Module 07: Building Blocks]] — these exercises design the internals of building blocks
- **Complementary**: [[../08_high_level_design/high_level_design|Module 08: High-Level Design]] — high-level designs use these components; low-level designs zoom into them
- **Complementary**: [[../09_deep_dive_exercises/deep_dive_exercises|Module 09: Deep-Dive Exercises]] — depth-first analysis complements component design
- **Reference**: [[../../part_5_estimation/11_estimation/estimation|Module 11: Estimation]] — capacity math informs non-functional requirements
