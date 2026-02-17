# Design: In-Process Pub/Sub System

## Brief

An in-process publish/subscribe system allows components within a single application to communicate through named topics without direct coupling. A publisher sends a message to a topic; all subscribers to that topic receive it. Unlike distributed pub/sub (Kafka, Redis Pub/Sub), this component lives entirely in-process --- no network, no serialization, just function calls and data structures. It's the backbone of event-driven architectures within a service: domain events, cache invalidation, plugin systems, and GUI frameworks (React's event system, Android's LiveData, .NET's EventAggregator).

## Requirements

### Functional

1. Subscribe to a topic with a callback handler
2. Publish a message to a topic (delivered to all current subscribers)
3. Unsubscribe from a topic (by subscription ID)
4. Support wildcard/pattern subscriptions (e.g., "orders.*" matches "orders.created", "orders.cancelled")
5. Support message filtering (subscriber receives only messages matching a predicate)
6. Guarantee delivery order: messages published in sequence are delivered in sequence per subscriber

### Non-Functional

- **Zero-copy delivery when possible**: pass reference, not clone
- **Thread-safe**: publishers and subscribers may be on different threads
- **Fault isolation**: subscriber errors must not crash the publisher or block other subscribers
- **Memory-bounded**: support for bounded topic buffers with backpressure or drop policy
- **Observable**: expose topic count, subscriber count, message throughput, slow subscriber detection

## API Design

Think about: What interface would consumers of this component use?

- What does `subscribe(topic, handler)` return? A subscription ID? An unsubscribe handle?
- Is `publish(topic, message)` synchronous (blocks until all handlers run) or asynchronous (enqueues and returns)?
- How do you handle typed messages? Generic `Any` type? Generics/templates? Topic-type registry?
- How do you express wildcard patterns? String glob? Regex? Hierarchical topic tree?
- Is there a `request/reply` pattern? (Publish and wait for a response from one subscriber)

**Interviewer follow-up**: "Synchronous vs asynchronous delivery --- what are the implications for debugging, ordering, and performance? When would you choose each?"

## Data Model

Think about: What internal state does this component maintain?

- How do you store the topic-to-subscriber mapping? (HashMap<Topic, Vec<Subscriber>>?)
- How do you handle wildcard subscriptions efficiently? (Trie? Linear scan of patterns on each publish?)
- What does a Subscriber struct contain? (ID, handler function, filter predicate, async/sync flag)
- How do you represent the message buffer for async delivery? (Per-topic queue? Per-subscriber queue? Shared ring buffer?)
- How do you detect and handle slow subscribers? (Queue depth threshold? Timeout?)

**Interviewer follow-up**: "A topic has 1000 subscribers and you publish a message. If one subscriber takes 500ms, what happens to the other 999? Design it so one slow subscriber doesn't block the rest."

## Key Algorithms

Think about: What are the core operations?

- **Publish (sync)**: Lock topic map -> iterate subscribers -> invoke each handler -> unlock. What's the lock granularity? (Global lock? Per-topic lock? Lock-free?)
- **Publish (async)**: Lock topic map -> enqueue message in each subscriber's queue -> signal subscriber threads -> unlock. How do you bound the queue?
- **Wildcard matching**: Given publish("orders.us.created") and subscriptions on "orders.*", "orders.us.*", "orders.**.created", "*.*.created", find all matches. Trie-based matching is O(pattern_depth) vs linear scan O(num_subscriptions).
- **Backpressure**: When a subscriber's queue is full --- drop oldest? Drop newest? Block publisher? Signal publisher to slow down?

**Interviewer follow-up**: "Compare fan-out strategies: clone the message once per subscriber, vs. reference counting (Arc/shared_ptr), vs. immutable message with copy-on-write. What are the memory vs. safety trade-offs?"

## Failure Scenarios

Think about: What can go wrong?

1. **Subscriber throws an exception**: One handler crashes. Does the publish fail? Do remaining subscribers still receive the message? (Must isolate handler failures)
2. **Slow subscriber causes memory growth**: Async queue grows unbounded because the subscriber can't keep up. OOM risk. How do you detect and mitigate?
3. **Deadlock on publish-within-subscribe**: A subscriber's handler publishes to another topic, which re-enters the pub/sub system. If the lock is not reentrant, deadlock.
4. **Subscriber leaks (never unsubscribes)**: Long-lived pub/sub with short-lived subscribers leads to growing subscriber lists and handler closures holding references to dead objects. How do you detect and clean up?
5. **Ordering violation under async delivery**: Two messages published in sequence arrive at a subscriber out of order because they were dispatched to different threads.

**Interviewer follow-up**: "How does this in-process design change when you move to distributed pub/sub across services? What new problems appear?"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The delivery model is the design's identity**: Synchronous delivery (call handlers inline during publish) gives strong ordering and simplicity but couples publisher latency to subscriber performance. Asynchronous delivery (enqueue and return) decouples them but introduces ordering complexity and requires per-subscriber queues. Most production in-process pub/sub systems default to async with a configurable thread pool, because one slow subscriber blocking all publishers is unacceptable.

2. **Per-subscriber queues, not per-topic queues**: A per-topic queue means all subscribers share a buffer, and a slow subscriber blocks the entire topic. Per-subscriber queues isolate throughput --- a fast subscriber drains its queue independently of slow ones. The cost is memory (N queues instead of 1), but the isolation is essential. This mirrors Kafka's design: each consumer group maintains its own offset.

3. **Wildcard matching is a trie problem**: Naive wildcard matching (linear scan of all subscription patterns for each publish) is O(S) per publish where S is the total number of subscriptions. A topic trie (each level is a topic segment: orders -> us -> created) reduces this to O(D) where D is the topic depth, regardless of how many subscriptions exist. MQTT brokers (Mosquitto, EMQX) use this approach to handle millions of subscriptions efficiently.

4. **The reentrant publish problem is subtle**: If a subscriber handler calls publish() on a different topic, and publish() holds a lock, you get deadlock (unless the lock is reentrant). If the lock IS reentrant, you get nested delivery --- the second publish's handlers run before the first publish's remaining handlers, violating delivery order. The clean solution: enqueue the nested publish and process it after the current delivery completes (breadth-first, not depth-first).

5. **Weak references prevent subscriber leaks**: In garbage-collected languages, storing subscriber handlers in the pub/sub system creates a strong reference that prevents the subscriber object from being collected. Using weak references allows the subscriber to be collected when nothing else references it, and the pub/sub system lazily removes dead weak references. In Rust/C++, this translates to `Weak<>` / `weak_ptr` and checking liveness on each delivery.

6. **In-process pub/sub is the gateway drug to event sourcing**: Once you have topic-based message delivery within a process, the natural next step is persisting those messages (event log) and replaying them to rebuild state. In-process pub/sub teaches the core pattern --- decoupled producers and consumers communicating through named channels --- that scales up to Kafka, EventStoreDB, and full event-sourcing architectures.

</details>

## Connections

- **Theory**: [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] --- threading models, locks, condition variables for async delivery
- **Theory**: [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] --- pub/sub is the in-process version of stream processing
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] --- distributed pub/sub (Kafka, RabbitMQ) extends this pattern across services
- **Design exercise**: [[../08_high_level_design/11_feature_flag_system|Feature Flag System]] --- flag updates propagated via pub/sub to local caches
- **Design exercise**: [[../08_high_level_design/05_notification_system|Notification System]] --- pub/sub routes notifications to delivery channels
- **Deep dive**: [[../09_deep_dive_exercises/04_cross_domain_synthesis/backpressure_patterns|Backpressure Patterns]] --- subscriber backpressure mirrors TCP flow control and Kafka consumer lag
- **Related**: [[09_event_sourcing|Event Sourcing]] --- pub/sub + persistence = event sourcing
- **Related**: [[10_webhook_delivery|Webhook Delivery]] --- external pub/sub over HTTP
