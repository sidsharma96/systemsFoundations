# Design: Notification System at Scale

## Brief

Design a notification system that delivers messages across multiple channels — push notifications, email, SMS, and in-app — for a large consumer platform. The system must handle user preferences, deduplication, batching/digesting, priority levels, and delivery guarantees. Think of the notification infrastructure that powers platforms like Instagram, Uber, or Slack.

## Before You Begin

Spend 5 minutes thinking about:
- What are the different notification channels, and how do their delivery guarantees differ? (Push can fail silently, SMS costs money, email has spam risk)
- What happens when a user receives 100 notifications in 10 minutes? How do you avoid notification fatigue?
- What's the difference between "at-least-once" and "exactly-once" delivery for notifications? Which matters more?
- How do you handle the case where a notification is generated but the user has since uninstalled the app or changed their email?
- Who decides what notification to send — the producing service or the notification system?

## Requirements

### Functional Requirements
1. Accept notification requests from internal services via API
2. Deliver notifications through multiple channels: push (iOS APNs, Android FCM), email, SMS, in-app
3. Respect user notification preferences (per-channel, per-notification-type)
4. Support priority levels: critical (delivery immediately), high (within seconds), normal (can batch), low (digest)
5. Deduplication: don't send the same notification twice even if the request is retried
6. Batching/digesting: group related notifications ("5 people liked your post" instead of 5 separate notifications)
7. Delivery tracking: track sent, delivered, opened, clicked status per notification
8. Template rendering: notifications reference templates with variable substitution

### Non-Functional Requirements
- **Latency**: Critical notifications delivered within 1 second, normal within 30 seconds
- **Throughput**: Handle 1M notification events/minute at peak
- **Reliability**: No critical notifications lost (at-least-once for critical, best-effort for low priority)
- **Availability**: 99.95% uptime
- **Scalability**: Support 500M registered users, 100M DAU

### Out of Scope
- Notification content generation (we receive structured events, not raw data)
- User preference UI (we expose an API for preferences)
- A/B testing of notification content
- Rich notification layout (cards, actions) — we send text + deep link

## Scale Parameters

- **Registered users**: ~500M
- **Daily active users**: ~100M DAU
- **Notification events per day**: ~10B (likes, comments, follows, transactions, alerts, etc.)
- **After filtering/preferences**: ~2B notifications actually sent per day
- **Push notifications per day**: ~1.5B
- **Emails per day**: ~300M
- **SMS per day**: ~100M (expensive, used sparingly)
- **In-app notifications per day**: ~2B (overlaps with push)
- **Peak notification rate**: ~50K/sec (during viral events or platform-wide campaigns)

## Design Sections

### 1. Event Ingestion and Priority Routing

Think about: Dozens of internal services generate notification-worthy events — the social service (likes, follows), the commerce service (orders, payments), the messaging service (new messages), and operational services (security alerts). How do you ingest these events and route them by priority?

Consider:
- API design: what does the notification request look like? (user_id, event_type, channel_preferences, priority, template_id, template_variables, idempotency_key)
- Priority queues: separate queues for critical/high/normal/low, or a single queue with priority ordering?
- Rate limiting at ingestion: prevent a misbehaving service from flooding the notification system
- Idempotency: the producing service might retry — how do you prevent duplicate notifications?

**Interviewer follow-up**: "A misbehaving service sends 10M notification requests in 1 minute instead of the expected 100K. How does your system protect itself? How do you ensure that this flood doesn't delay critical notifications from other services?"

**Interviewer follow-up**: "You're using an idempotency key to prevent duplicates. Where do you store these keys? For how long? At 10B events/day, the key store grows quickly."

### 2. User Preference Filtering and Channel Selection

Think about: Not every event results in a notification. Users have preferences: "notify me of direct messages via push, email weekly digest of likes, never send me SMS for marketing." How do you apply these filters efficiently at scale?

Consider:
- Preference model: per-user, per-notification-type, per-channel settings
- Default preferences: what happens for a new notification type the user hasn't configured?
- Quiet hours / Do Not Disturb: respect time zones and user-defined quiet periods
- Regulatory requirements: CAN-SPAM compliance for email, TCPA for SMS
- Channel fallback: if push delivery fails, should you fall back to email?

**Interviewer follow-up**: "You need to check user preferences for 50K notifications per second. Each check requires reading the user's preference document. How do you make this fast? What's the caching strategy?"

**Interviewer follow-up**: "A user is in a different time zone. It's 3 AM their time. They have Do Not Disturb enabled. But the notification is a security alert (someone logged into their account from a new device). How does your system handle this?"

### 3. Deduplication and Batching Engine

Think about: Raw events are granular ("User X liked your post", "User Y liked your post"). Users don't want 50 individual push notifications. How do you aggregate related events into batched notifications?

Consider:
- Deduplication window: same event + same recipient within N minutes → deduplicate
- Batching/aggregation: group events by type and target ("5 people liked your post")
- Windowing strategy: time-based (aggregate over 5 minutes) vs. count-based (aggregate after N events)
- When to flush: after the window expires, or when the batch reaches a threshold, or when a high-priority event arrives
- How does batching interact with priority? (Critical = immediate, never batch; low = always batch)

**Interviewer follow-up**: "User A's post goes viral. In 10 minutes, 10,000 people like it. You batch: '10,000 people liked your post.' But User A also wants to know *who* liked it (at least the notable ones). How do you handle personalization within batched notifications?"

**Interviewer follow-up**: "Your batching window is 5 minutes. User A gets a like at minute 0, and another at minute 4. You batch them. At minute 6 (after the window closes), another like arrives. Is that a new batch or appended to the previous one? What about the notification that was already sent?"

### 4. Channel-Specific Delivery

Think about: Each delivery channel has its own API, rate limits, failure modes, and cost structure. The notification system must abstract these differences while handling each channel's quirks.

Consider:
- Push (APNs/FCM): device token management, token invalidation (uninstalls), silent push, batching to provider APIs
- Email: SMTP/API providers (SendGrid, SES), reputation management, bounce handling, unsubscribe links
- SMS: cost per message ($0.01-0.05), carrier rate limits, short code management, delivery receipts
- In-app: WebSocket or polling for active users, persistence for offline users
- Each channel has different retry strategies: push is fire-and-forget (APNs doesn't guarantee delivery), email can retry, SMS has delivery receipts

**Interviewer follow-up**: "You send a push notification via APNs, and APNs returns success. But the user's phone is off. The notification is 'delivered' to Apple but not to the user. Three hours later, the user turns on their phone and gets 50 stale push notifications. How do you handle notification relevance decay?"

**Interviewer follow-up**: "Your email sending rate is throttled by your ESP to 10K/minute to protect sender reputation. You have 500K emails queued. How do you prioritize which emails go first? How do you handle the backlog without losing notifications?"

### 5. Delivery Tracking and Observability

Think about: You need to know whether notifications were sent, delivered, opened, and clicked. This data feeds analytics, debugging, and the feedback loop for notification quality.

Consider:
- Tracking pipeline: sent → delivered → opened → clicked (each is a separate event)
- Push: APNs/FCM provide delivery callbacks (limited); open tracking requires app-level instrumentation
- Email: delivery/bounce callbacks from ESP, open tracking via pixel, click tracking via redirect link
- SMS: delivery receipts from carriers (unreliable)
- In-app: straightforward — the client marks notifications as read
- Storage: where do you store the tracking data? How long do you retain it?

**Interviewer follow-up**: "Your product team wants to know the 'notification open rate' by notification type. You need to aggregate tracking data across 2B notifications/day. What's your data pipeline?"

**Interviewer follow-up**: "Email open tracking relies on a tracking pixel. Many email clients block images by default, so your open rate shows 30% but the real rate is 55%. How do you account for this measurement gap? How does inaccurate tracking data affect your batching and preference-learning algorithms?"

### 6. Failure Handling and Reliability

Think about: Notifications touch many external systems (APNs, FCM, SMS carriers, email providers) that can fail. How do you ensure reliability without over-delivering?

Consider:
- Retry strategy per channel: exponential backoff, max retries, dead-letter queue for permanently failed notifications
- Provider failover: what if your primary email provider (SendGrid) goes down? Fail over to a secondary (SES)?
- Poison messages: what if a notification request is malformed? How do you handle it without blocking the queue?
- Monitoring: alerting on delivery failure rate spikes, latency increases, queue depth growth

**Interviewer follow-up**: "Your push notification provider (FCM) has an outage for 30 minutes. 5M push notifications queue up. When FCM recovers, should you send all 5M? Some are now 30 minutes old — are they still relevant? How do you handle the notification stampede on recovery?"

**Interviewer follow-up**: "Your primary email provider returns a 500 error on 5% of requests for 10 minutes. Some emails were sent before the error, some were not. You fail over to your backup provider. How do you determine exactly which notifications were successfully delivered by the primary provider before failover, to avoid double-sending?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **At-least-once vs. exactly-once delivery** — True exactly-once is extremely hard across external providers (you can't un-send a push notification). At-least-once with deduplication at the application level is the practical choice. The deduplication window is a tuning parameter: too short and you miss duplicates from slow retries; too long and the dedup store grows large.

2. **Immediate delivery vs. intelligent batching** — Immediate delivery maximizes notification freshness but risks notification fatigue. Batching reduces noise but delays information. The right answer is priority-dependent: security alerts are immediate, social likes are batched, marketing is digested. The batching window duration is a product decision with engineering trade-offs.

3. **Per-channel workers vs. unified pipeline** — Dedicated workers per channel (push worker, email worker, SMS worker) allow channel-specific optimization and independent scaling. A unified pipeline is simpler to operate but couples all channels — an email backlog shouldn't slow down push delivery. Most production systems use separate workers per channel with a shared upstream pipeline.

4. **Pull-based preference checking vs. push-based preference caching** — Checking user preferences on every notification request requires a fast lookup (cached or in-memory). Alternatively, preference changes can be pushed to the notification workers, keeping an in-memory copy. Push is faster at notification time but adds complexity for preference updates. The hybrid: cache preferences with a short TTL, invalidate on change.

5. **Provider abstraction depth** — A thin abstraction layer (one interface per channel) is simple but means changing providers requires code changes. A thick abstraction (provider-agnostic notification model with runtime provider selection) is more complex but enables A/B testing providers, failover, and cost optimization. The right depth depends on how often you switch providers (in practice: rarely for push, occasionally for email/SMS).

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs the event ingestion API with idempotency keys and priority routing
- [ ] Addresses user preference filtering with a caching strategy for high throughput
- [ ] Explains the batching/digesting strategy with concrete windowing and flush logic
- [ ] Separates channel-specific delivery concerns (different retry strategies, rate limits, costs)
- [ ] Discusses deduplication with specific storage and TTL trade-offs
- [ ] Handles failure scenarios: provider outages, notification stampede on recovery, poison messages
- [ ] Addresses notification relevance decay (stale notifications after delays)
- [ ] Considers cost optimization for SMS (expensive) and email (reputation)
- [ ] Provides a delivery tracking pipeline for analytics
- [ ] Matches architecture to scale (50K/sec peak, 2B notifications/day)

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The notification system is an event-driven pipeline, not a request-response service.** The producing service fires an event ("user X liked user Y's post") and doesn't wait for delivery. The notification system processes this event through multiple stages: ingestion → preference filtering → deduplication → batching → template rendering → channel routing → delivery → tracking. Each stage is a queue-to-worker pattern. This pipeline architecture allows each stage to scale independently and fail independently without blocking upstream stages.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (pipeline stages)]], [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]], Multi-Step Processes

2. **Deduplication and batching are inherently at odds with low latency.** Dedup requires a time window (wait to see if a duplicate arrives). Batching requires a time window (wait to see if more events arrive to aggregate). Both add latency. The resolution is priority-based processing: critical notifications skip dedup and batching entirely (deliver immediately, accept the risk of duplicates). Normal notifications accept a 1-5 minute processing delay for better UX (fewer, richer notifications). This priority split runs through the entire pipeline, not just the queue.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (windowing)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (priority)]], Scaling Writes

3. **Device token management is the hidden operational burden of push notifications.** Users uninstall apps, switch phones, disable notifications. APNs and FCM return "invalid token" on delivery attempt — you must handle this feedback to clean up stale tokens. A user might have 3 devices (phone, tablet, laptop) each with a different push token. The token registry (user_id → [device_tokens]) must be kept current. At 500M registered users with an average 1.5 devices each, that's 750M tokens to manage, with a churn rate of ~5-10% per month.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (device token registry)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (invalidation)]], Scaling Writes

4. **Notification fatigue is a product problem solved by engineering constraints.** The engineering tools: per-user rate limits (no more than N push notifications per hour), batching (aggregate similar events), digesting (daily/weekly email summaries), channel escalation (start with in-app, escalate to push only if unread after 10 minutes), and smart suppression (don't notify if the user is already active in the app — they can see the event themselves). These are implemented as configurable rules in the preference/routing layer, not hardcoded logic.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (per-user throttling)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (configuration)]], Scaling Reads

5. **The cost structure drives architectural decisions for SMS and email.** Push notifications are essentially free (no per-message cost from APNs/FCM). Email costs $0.10-1.00 per 1,000 emails via ESPs but has reputational costs (high send volumes trigger spam filters). SMS costs $0.01-0.05 per message — at 100M SMS/day, that's $1-5M/day. This cost asymmetry means the system should aggressively batch and filter for SMS, moderate for email, and be liberal with push. Cost-aware routing (prefer push over SMS for non-critical notifications) is a first-class architectural concern, not an afterthought.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (cost-aware routing)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (channel workers)]], Scaling Writes

6. **Provider failover for email and SMS is harder than it seems because of state.** If SendGrid is down and you fail over to SES, you can't simply replay the last hour of emails — some may have been sent by SendGrid before the failure. Without cross-provider dedup, you risk double-sending. The solution: track delivery status per notification in a durable store (not just in the provider's system), and use idempotency keys that work across providers. This adds complexity but prevents the common failure mode of double-notification during provider switchover.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (delivery ledger)]], [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus (idempotency)]], Multi-Step Processes

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — the notification pipeline is a stream processing system with windowed aggregation (batching)
  - [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing]] — digest emails are batch-processed (daily/weekly summaries)
  - [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]] — idempotency and exactly-once delivery relate to transactional guarantees
  - [[../../part_1_foundations/02_networking/02_transport/transport|Transport]] — push notification transport (persistent connections), WebSocket for in-app
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — the backbone of the pipeline (Kafka for ingestion, SQS/RabbitMQ for per-channel delivery)
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — per-user notification rate limits, per-channel provider rate limits
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — notification request API, preference API, tracking webhooks
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — device token registry, notification delivery ledger, preference store
- **Related exercises**:
  - [[04_twitter_timeline|Design: Twitter Timeline]] — fan-out from events to users is a shared pattern
  - [[06_social_graph_service|Design: Social Graph Service]] — the social graph determines "who to notify" for social events
  - [[../10_low_level_design/10_webhook_delivery|Design: Webhook Delivery]] — notification delivery to external channels shares retry and reliability patterns
- **systems-forge modules**:
  - Priority queues — priority-based notification routing
  - Hash maps — idempotency key store, user preference cache
  - Bloom filters — fast deduplication check (approximate, but space-efficient at scale)
