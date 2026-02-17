# Design: Webhook Delivery System

## Brief

A webhook delivery system reliably delivers event notifications to external HTTP endpoints registered by users. When an event occurs (payment completed, PR merged, deployment finished), the system sends an HTTP POST to the registered URL with the event payload. The core challenge is reliable delivery --- external endpoints are unreliable, slow, or offline, so the system must retry with backoff, track delivery status, and handle permanent failures gracefully. Stripe, GitHub, Shopify, Twilio, and nearly every SaaS platform exposes webhooks. It's essentially a reliable, one-to-many HTTP delivery pipeline.

## Requirements

### Functional

1. Register a webhook endpoint (URL, events to subscribe to, secret for signature verification)
2. Deliver an event payload to all registered endpoints for that event type
3. Retry failed deliveries with exponential backoff (e.g., 1s, 10s, 100s, 1000s, 10000s)
4. Sign each delivery with HMAC-SHA256 using the endpoint's secret (so receivers can verify authenticity)
5. Track delivery status per endpoint per event (pending, delivered, failed, exhausted)
6. Disable endpoints that consistently fail (circuit breaker per endpoint)
7. Provide a manual retry/replay API for failed deliveries

### Non-Functional

- **Delivery latency**: <5 seconds for the first attempt after event occurs
- **At-least-once delivery**: every event reaches the endpoint at least once (duplicates possible)
- **Retry window**: up to 24 hours of retries before marking as permanently failed
- **Throughput**: deliver 10K events per second across all endpoints
- **Ordering**: best-effort ordering per endpoint (not guaranteed during retries)
- **Observability**: delivery success rate, retry rate, latency distribution, per-endpoint health

## API Design

Think about: What interface would consumers of this component use?

**Registration API** (for webhook consumers):
- `POST /webhooks` --- register endpoint with URL, events, secret
- `GET /webhooks` --- list registered endpoints
- `DELETE /webhooks/:id` --- unregister endpoint
- `PATCH /webhooks/:id` --- update URL, events, or secret

**Internal API** (for the event producer):
- `enqueue(event_type, payload)` --- enqueue delivery to all registered endpoints for this event type

**Delivery management API**:
- `GET /webhooks/:id/deliveries` --- delivery history (status, attempts, timestamps)
- `POST /webhooks/:id/deliveries/:delivery_id/retry` --- manual retry

How do you handle endpoint validation on registration? (Send a verification challenge? Trust the URL? Test delivery?)

**Interviewer follow-up**: "Stripe sends a signature header (Stripe-Signature) with every webhook. How does HMAC-SHA256 signing work? Why include a timestamp in the signed payload? (Hint: replay attack prevention)"

## Data Model

Think about: What internal state does this component maintain?

- **Endpoints table**: (endpoint_id, user_id, url, secret, event_types[], active, created_at, failure_count, disabled_at)
- **Deliveries table**: (delivery_id, endpoint_id, event_id, event_type, payload, status, attempts, next_retry_at, created_at, last_attempted_at, response_code, response_body)
- **Events table** (or event log): (event_id, event_type, payload, created_at)
- Where do you store pending retries? (Database poll? Redis sorted set by next_retry_at? Dedicated delay queue?)
- What indexes support "find all deliveries due for retry now"? (`WHERE status = 'pending' AND next_retry_at <= NOW()`)
- How much data does delivery tracking generate? (10K events/sec x 5 endpoints each x 500 bytes per delivery record = 25MB/sec)

**Interviewer follow-up**: "Delivery tracking at 10K events/sec generates enormous volume. Do you need to keep all delivery records forever? What's the retention strategy?"

## Key Algorithms

Think about: What are the core operations?

1. **Fan-out**: Event occurs --- query all active endpoints subscribed to this event type --- create one delivery record per endpoint --- enqueue for delivery. How do you handle fan-out to 10K endpoints efficiently?

2. **Delivery attempt**: HTTP POST to the endpoint URL with signed payload. If 2xx response: mark delivered. If 4xx: mark permanent failure (no retry for client errors). If 5xx or timeout: schedule retry.

3. **Exponential backoff**: next_retry_at = now + base_delay x 2^attempt_number (capped at max_delay). With jitter to prevent thundering herd on recovery. How do you implement jitter? (Random jitter: uniform random in [0, backoff]. Full jitter vs equal jitter --- AWS recommendation.)

4. **Per-endpoint circuit breaker**: If an endpoint fails N consecutive deliveries, disable it. Don't keep retrying a dead endpoint and wasting resources. How does the endpoint get re-enabled? (Manual? Periodic probe? TTL-based auto-enable?)

5. **HMAC-SHA256 signing**: `signature = HMAC-SHA256(secret, timestamp + "." + payload)`. Include timestamp to prevent replay attacks (receiver rejects if |now - timestamp| > 5 minutes).

**Interviewer follow-up**: "Your system delivers 10K events/sec but one endpoint is consistently slow (2 second response time). How do you prevent this slow endpoint from consuming all your worker capacity?"

## Failure Scenarios

Think about: What can go wrong?

1. **Endpoint permanently down**: 24 hours of retries exhaust. Events are lost from the endpoint's perspective. How does the endpoint owner recover? (Replay API, event log query by timestamp range)
2. **Duplicate delivery**: Network timeout --- the request reached the endpoint and was processed, but the response was lost. Your system retries, delivering the event twice. How does the receiver handle this? (Idempotency key in the payload --- delivery_id or event_id)
3. **Poison event**: A specific event payload causes the endpoint to crash. Every retry triggers the same crash. The delivery never succeeds and blocks the queue. How do you handle this? (Dead letter queue after max retries)
4. **Receiver is slow**: Endpoint takes 30 seconds to respond. Your worker thread is blocked for 30 seconds. With 1000 concurrent deliveries, you need 1000 worker threads just for this one slow endpoint. Solution: per-endpoint concurrency limits and request timeouts.
5. **Fan-out explosion**: An event type has 50K subscriber endpoints. A single event generates 50K delivery jobs. How do you process this without overwhelming the system? (Batch enqueue, rate-limited fan-out, priority queuing)

**Interviewer follow-up**: "Svix (webhook-as-a-service) delivers billions of webhooks per month. What architectural patterns enable this scale? (Hint: per-destination queuing, worker pool isolation, async I/O)"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Webhooks are fire-and-forget with best-effort retry --- not guaranteed delivery**: The fundamental contract is at-least-once delivery within the retry window (typically 24 hours). After exhausting retries, events may be lost from the receiver's perspective. This is why Stripe, GitHub, and Shopify all provide an events API alongside webhooks --- the receiver can always poll for events it might have missed. Webhooks are a notification mechanism, not a message queue.

2. **Per-destination queuing prevents head-of-line blocking**: If all deliveries share a single queue, one slow endpoint blocks deliveries to all other endpoints. The solution is per-destination queues (or per-destination worker pools) --- a slow endpoint only blocks its own deliveries. Svix uses this approach: each destination has its own delivery queue, and workers pull from queues round-robin. This mirrors Kafka's per-partition ordering guarantee.

3. **HMAC signing + timestamp prevents replay attacks**: Signing with `HMAC-SHA256(secret, timestamp + "." + payload)` lets the receiver verify both authenticity (only the sender knows the secret) and freshness (reject if timestamp is too old). Without the timestamp, an attacker who intercepts a webhook can replay it indefinitely. Stripe's webhook signature includes the timestamp as a separate header, allowing the receiver to validate both the HMAC and the recency.

4. **Exponential backoff with jitter is mandatory**: Without jitter, when an endpoint recovers from an outage, all pending retries fire at the same time (thundering herd). Full jitter (`random(0, base_delay x 2^attempt)`) spreads retries across the backoff window. AWS's analysis shows full jitter provides the best behavior --- it minimizes both client-side latency and server-side load during recovery.

5. **Circuit breakers per endpoint save resources**: A dead endpoint that won't respond wastes worker threads, network connections, and retry storage for every event. After N consecutive failures (e.g., 5), disable the endpoint and stop enqueuing deliveries. This is the same circuit breaker pattern from [[02_circuit_breaker|Circuit Breaker]], applied at the destination level. Auto-re-enable with a probe request (like Half-Open state) avoids requiring manual intervention.

6. **The webhook system IS event sourcing + pub/sub + delivery**: A webhook system is a composition of three patterns: (1) an event store (the events table --- append-only, ordered, replay-capable), (2) a pub/sub system (event types to subscriber endpoints), and (3) a reliable delivery mechanism (retry, backoff, circuit breaking). Recognizing this decomposition helps you design each layer independently. The events table is essentially an event-sourced log; the fan-out is pub/sub; the delivery pipeline is a job queue with per-destination isolation.

</details>

## Connections

- **Theory**: [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] --- webhook delivery is one-to-many replication of events
- **Theory**: [[../../part_1_foundations/02_networking/03_application/application|Application Layer]] --- HTTP semantics, status codes, TLS
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] --- webhook delivery queue backed by Kafka/SQS
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] --- webhook API design, idempotency, signing
- **Design exercise**: [[../08_high_level_design/17_payment_processing|Payment Processing]] --- Stripe's webhook delivery for payment events
- **Design exercise**: [[../08_high_level_design/05_notification_system|Notification System]] --- webhooks as a delivery channel alongside push/email/SMS
- **Deep dive**: [[../09_deep_dive_exercises/04_cross_domain_synthesis/backpressure_patterns|Backpressure Patterns]] --- per-destination backpressure mirrors TCP flow control
- **Related**: [[02_circuit_breaker|Circuit Breaker]] --- per-endpoint circuit breaker
- **Related**: [[04_job_scheduler|Job Scheduler]] --- retry scheduling with exponential backoff
- **Related**: [[09_event_sourcing|Event Sourcing]] --- the event log that feeds the webhook pipeline
