# Design: Job Scheduler

## Brief

A job scheduler manages the execution of deferred and recurring tasks. It accepts jobs with execution times (run at 3:00 PM, run every 5 minutes, run after a 30-second delay), stores them durably, and dispatches them to workers at the right time. It's the engine behind Celery Beat, Quartz, Kubernetes CronJobs, Temporal's timer service, and every "scheduled notification" or "retry after 5 minutes" feature in production.

## Requirements

### Functional

1. Schedule a one-time job for a specific future time
2. Schedule a recurring job with a cron expression (e.g., "every 5 minutes," "daily at 9 AM UTC")
3. Cancel a scheduled job before it executes
4. Ensure exactly-once execution (no duplicates, no missed jobs)
5. Support job priorities (high-priority jobs execute first when workers are contended)
6. Persist scheduled jobs across restarts (crash recovery)
7. Distribute job dispatching across multiple scheduler instances (HA)

### Non-Functional

- **Timing precision**: Within 1 second of scheduled time under normal load
- **Scalability**: Handle 1M+ pending scheduled jobs
- **Durability**: No job loss on scheduler crash
- **Availability**: Scheduler failure should not lose pending jobs; recovery replays from durable store
- **Monitoring**: Expose next_fire_time, pending_job_count, late_job_count, missed_job_count

## API Design

Think about: What interface would consumers of this component use?

- How does a caller schedule a job? `schedule(job, run_at)` vs `schedule(job, cron_expr)` vs a unified interface?
- What is a "job"? A function reference? A serialized payload? A message to enqueue?
- How does the caller track a scheduled job? (Job ID returned on schedule, used for cancellation)
- How does the caller define retry behavior? (Max retries, backoff strategy, dead letter)
- What happens when a job's scheduled time has already passed? (Execute immediately? Skip? Error?)

**Interviewer follow-up**: "How would you support job dependencies --- job B runs only after job A completes successfully? Is this still a scheduler or does it become a workflow engine?"

## Data Model

Think about: What internal state does this component maintain?

- What does a scheduled job record look like? (job_id, payload, scheduled_time, status, cron_expr, next_fire_time, retry_count)
- Where are jobs stored? (Database table? Redis sorted set? Both?)
- How do you efficiently query "all jobs where next_fire_time <= now"? (Index? Sorted set?)
- How do you handle recurring jobs? (Compute next_fire_time after each execution? Store the cron expression and recompute?)
- What statuses can a job have? (pending, dispatched, running, completed, failed, cancelled)

**Interviewer follow-up**: "Redis sorted set (ZRANGEBYSCORE by fire time) vs PostgreSQL table with index on next_fire_time --- what are the durability and scalability trade-offs?"

## Key Algorithms

Think about: What are the core operations?

- **Tick/poll loop**: How does the scheduler know when to dispatch? (Poll every second? Event-driven with a timer? Sorted set with peek at next fire time?)
- **Batch dispatch**: When 1000 jobs are due at the same second, how do you dispatch them efficiently? (Batch query, batch enqueue to worker queue)
- **Exactly-once dispatch**: Two scheduler instances both see the same due job. How do you prevent double dispatch? (Optimistic locking? Distributed lock? Claim with CAS?)
- **Cron parsing**: Given "0 */5 * * *", compute the next fire time after a given timestamp. What library or algorithm handles this?
- **Partition-based assignment**: With 3 scheduler instances and 1M jobs, how do you partition so each instance handles a subset? (Hash-based? Range-based on job ID?)

**Interviewer follow-up**: "Your scheduler polls every second but a traffic spike creates 100K jobs all due in the same second. What happens? How do you prevent the dispatcher from falling behind?"

## Failure Scenarios

Think about: What can go wrong?

1. **Scheduler crashes mid-dispatch**: Job was due, scheduler fetched it, but crashed before dispatching. On restart, is the job re-dispatched or lost? (Need a "claimed" status with timeout)
2. **Worker crashes after receiving job**: Job was dispatched but worker died before completing. How does the scheduler know? (Heartbeat? Completion acknowledgment? Timeout + retry?)
3. **Clock drift**: The scheduler's system clock is 5 seconds behind. Jobs fire 5 seconds late. How do you mitigate? (NTP sync? Health check for clock drift?)
4. **Database is slow**: The poll query takes 3 seconds instead of 10ms. Jobs pile up. How do you handle the backlog without dispatching duplicates?
5. **Recurring job runs longer than its interval**: A job scheduled every 5 minutes takes 7 minutes to complete. Does the next execution start immediately? Queue up? Skip?

**Interviewer follow-up**: "How does Temporal solve the exactly-once timer problem? What can you learn from their approach?"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The sorted set is the scheduler**: A Redis sorted set with score=scheduled_timestamp and member=job_id is the natural data structure for a scheduler. `ZRANGEBYSCORE 0 now LIMIT 0 100` fetches the next 100 due jobs in O(log N + 100). This is fundamentally a priority queue keyed by time. PostgreSQL with an index on `next_fire_time` works similarly but with higher overhead per poll.

2. **Exactly-once requires claim-and-complete**: The only way to prevent duplicate dispatch across multiple scheduler instances is a two-phase pattern: (1) atomically claim the job (set status='dispatched', set claimed_by=instance_id, set claim_expires_at=now+timeout), (2) dispatch to the worker queue, (3) worker acknowledges completion. If the claim expires without completion, another instance can re-claim. This is the same pattern used by SQS's visibility timeout and Kafka's consumer group protocol.

3. **Cron is surprisingly hard**: Parsing "*/5 * * * *" and computing the next fire time after an arbitrary timestamp involves handling DST transitions, leap seconds, month-end boundaries, and the distinction between "day of month" and "day of week" fields. In production, use a well-tested library (croniter in Python, quartz in Java). The number of edge cases in cron parsing is a known source of bugs.

4. **Separation of scheduling from execution**: A job scheduler should not execute jobs --- it should dispatch them to a work queue (Kafka, SQS, Redis Streams). This separation means the scheduler only needs to be fast at "determine what's due" and "enqueue it," while the work queue handles fan-out, retry, and back-pressure. Mixing scheduling and execution creates a component that's both time-sensitive and resource-intensive, which is hard to scale.

5. **The poll interval creates a latency floor**: If you poll every second, jobs can be up to 1 second late. If you poll every 100ms, you reduce latency but increase database load by 10x. The hybrid approach: poll at a coarse interval (1s), but also maintain an in-memory timer for the next known fire time (fetched on the previous poll). When the timer fires, poll immediately. This gives sub-second precision without constant polling.

6. **Idempotent job handlers are non-negotiable**: No scheduler can guarantee truly exactly-once execution in the presence of failures. At best, you get at-least-once dispatch with idempotent handlers. The job handler must check whether the work was already done (idempotency key in the database) before doing it. This shifts the exactly-once guarantee from the scheduler (where it's impossible) to the handler (where it's a simple check).

</details>

## Connections

- **Theory**: [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] --- clock synchronization, distributed timers
- **Theory**: [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus]] --- leader election for scheduler HA
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] --- job scheduler dispatches to work queues
- **Design exercise**: [[../08_high_level_design/10_distributed_task_queue|Distributed Task Queue]] --- the high-level system that contains a scheduler
- **Design exercise**: [[../08_high_level_design/05_notification_system|Notification System]] --- scheduled notifications need a job scheduler
- **Deep dive**: [[../09_deep_dive_exercises/02_why_did_they_choose/kafka_append_log|Kafka's Append-Only Log]] --- delayed message delivery patterns
- **Related**: [[05_pub_sub_system|Pub/Sub System]] --- scheduler dispatches jobs via pub/sub
- **Related**: [[09_event_sourcing|Event Sourcing]] --- event replay can reconstruct scheduler state
