# Design: Distributed Task Queue

## Brief

Design a distributed task queue system — like Celery, Temporal, or Inngest — that manages the execution of background jobs across a fleet of workers. The system handles task submission, routing, retry with backoff, dead-letter queues, priority levels, workflow orchestration (tasks with dependencies), and progress tracking. Think of the system that powers every "processing your upload" spinner, every scheduled report, and every async webhook delivery.

## Before You Begin

Spend 5 minutes thinking about:
- What's the difference between at-least-once and exactly-once execution? Why is exactly-once so hard in a distributed system?
- What happens when a worker crashes mid-task? How do you detect it and re-execute the task without double-processing?
- How do you implement task priorities without starving low-priority tasks?
- What's the difference between a task queue (Celery/SQS) and a workflow engine (Temporal/Airflow)? When do you need each?
- How do you handle a task that takes 2 hours? Is it different from one that takes 200ms?

## Requirements

### Functional Requirements
1. Submit tasks (immediate or scheduled) via API
2. Route tasks to appropriate workers based on task type, queue name, and resource requirements
3. Retry failed tasks with configurable backoff (exponential, linear, custom)
4. Dead-letter queue for tasks that exhaust retry attempts
5. Task priorities: critical, high, normal, low — with priority-based scheduling
6. Workflow orchestration: define task dependencies (task B runs after task A succeeds)
7. Progress tracking: task status (pending, running, succeeded, failed, retrying), result storage
8. Rate limiting: limit concurrent executions per task type or per tenant
9. Scheduled tasks: cron-like recurring tasks and delayed execution

### Non-Functional Requirements
- **Latency**: Task dispatch (submission to worker pickup) in <100ms for immediate tasks
- **Reliability**: No task lost — submitted tasks eventually execute (at-least-once guarantee)
- **Scalability**: Handle 100K task submissions/sec at peak, 50K concurrent worker executions
- **Availability**: 99.95% uptime for the task submission API
- **Durability**: Task state persists across system restarts — a submitted task survives infrastructure failures

### Out of Scope
- Worker application logic (we manage the queue, not the task code)
- Data pipeline orchestration (Airflow/Dagster territory — more complex DAGs)
- Real-time stream processing (Kafka Streams/Flink territory)
- Multi-region replication of task state

## Scale Parameters

- **Task submissions per day**: ~500M tasks
- **Peak submissions per second**: ~100K
- **Concurrent running tasks**: ~50K at peak
- **Average task duration**: 5 seconds (median), 30 seconds (p95), 5 minutes (p99)
- **Long-running tasks** (>10 minutes): ~1% of tasks
- **Retry rate**: ~5% of tasks fail at least once; average 2.3 attempts for retried tasks
- **Task result size**: 1KB-100KB (median ~5KB)
- **Worker fleet**: ~5,000 workers across multiple task types
- **Unique task types**: ~500

## Design Sections

### 1. Task Submission and Persistence

Think about: A task is submitted via API and must be durably stored before acknowledging the submission. How do you make this fast and reliable?

Consider:
- Task payload: task_type, arguments (serialized), priority, max_retries, retry_backoff, queue_name, scheduled_time, idempotency_key
- Durability: the task must be persisted before the API returns success. If the system crashes after acknowledging, the task must still execute.
- Idempotency: the caller might retry the submission — how do you prevent duplicate tasks?
- Serialization: how do you serialize task arguments? (JSON, protobuf, pickle — each has trade-offs)
- Storage: database (PostgreSQL), message broker (Kafka, RabbitMQ), or both?

**Interviewer follow-up**: "You're persisting tasks to PostgreSQL before enqueuing to RabbitMQ. That's two writes per submission. At 100K tasks/sec, your PostgreSQL is doing 100K inserts/sec. Is this sustainable? What are the alternatives?"

**Interviewer follow-up**: "A caller submits a task, your API inserts into the database and enqueues to RabbitMQ. The database write succeeds but the RabbitMQ enqueue fails. The task exists in the database but isn't queued. How do you handle this? Is this the outbox pattern?"

### 2. Worker Management and Task Dispatch

Think about: Workers are processes that poll for tasks, execute them, and report results. How do you manage worker lifecycle, task assignment, and failure detection?

Consider:
- Pull vs. push model: workers pull tasks from a queue (simpler, natural backpressure) vs. server pushes tasks to workers (better for priority handling)
- Worker registration: workers announce their capabilities (which task types they handle)
- Task assignment: FIFO within a priority level? Weighted fair queuing? Affinity-based (route to a worker with warm caches)?
- Heartbeat and liveness: workers send heartbeats; missed heartbeats → task reassignment
- Visibility timeout: when a worker picks up a task, it's "invisible" to other workers for N seconds. If the worker doesn't complete within N seconds, the task becomes visible again for re-execution.

**Interviewer follow-up**: "A worker picks up a task that takes 30 minutes. Your visibility timeout is 5 minutes. After 5 minutes, the task becomes visible again and another worker picks it up. Now two workers are executing the same task. How do you prevent this? What if you can't predict task duration?"

**Interviewer follow-up**: "You have 5,000 workers. 100 of them handle 'video_transcode' tasks (GPU-equipped). A burst of 1,000 video_transcode tasks arrives. You only have 100 workers for this type. How do you handle the backlog? Can you elastically scale workers?"

### 3. Retry Strategy and Dead-Letter Queue

Think about: Tasks fail for various reasons — transient errors (network timeout, service unavailable), permanent errors (invalid input, missing dependency), and resource errors (out of memory). The retry strategy must distinguish between these.

Consider:
- Retry classification: which errors are retryable? (HTTP 503: yes. HTTP 400: no. Timeout: yes, with backoff.)
- Backoff strategies: exponential (2s, 4s, 8s, 16s...), exponential with jitter (add randomness to prevent thundering herd), linear, custom
- Max retries: per-task-type configuration (payment webhooks: retry 10 times over 24 hours; image resize: retry 3 times over 5 minutes)
- Dead-letter queue: after max retries, move to DLQ for manual inspection or automated recovery
- Circuit breaker: if 50% of tasks of type X are failing, stop dispatching type X tasks for N seconds

**Interviewer follow-up**: "A downstream service goes down. 10,000 tasks of type 'send_webhook' start failing. Each retries with exponential backoff. When the service recovers in 30 minutes, a thundering herd of retries hits it simultaneously. How do you prevent this?"

**Interviewer follow-up**: "A task fails with a transient error on attempt 1, succeeds on attempt 2, but the result from attempt 1 was actually delayed (not failed) and arrives late. Now you have two results. How does your system handle this?"

### 4. Workflow Orchestration

Think about: Beyond individual tasks, you need to orchestrate workflows — sequences and DAGs of tasks with dependencies. "After image_upload completes, run image_resize AND generate_thumbnail in parallel, then when both complete, run update_cdn."

Consider:
- Workflow definition: code-based (like Temporal), configuration-based (YAML/JSON DAGs), or API-based?
- Dependency tracking: task B depends on task A. When A completes, trigger B. What if A fails?
- Fan-out/fan-in: one task spawns N child tasks (fan-out), then a parent task waits for all N to complete (fan-in)
- Conditional execution: "run task C only if task B returned status=approved"
- Saga pattern: if step 3 of 5 fails, run compensating actions for steps 1-2

**Interviewer follow-up**: "A workflow has 5 steps. Step 3 fails after steps 1 and 2 have already completed and committed side effects (sent an email, charged a credit card). How does your system handle rollback? What's the saga pattern?"

**Interviewer follow-up**: "You have a fan-out of 10,000 child tasks (process 10,000 images). The fan-in waits for all 10,000 to complete. 9,999 succeed and 1 fails after all retries. What happens to the workflow? Do you retry the entire fan-out?"

### 5. Exactly-Once Semantics (or as Close as Possible)

Think about: At-least-once execution is the natural guarantee of a retry-based system. But some tasks have side effects (charge a credit card, send an email) that shouldn't happen twice. How do you get closer to exactly-once?

Consider:
- Idempotent task design: make the task operation idempotent (charging $10 with key "order-123" only charges once)
- Distributed locking: acquire a lock before execution, release after completion
- Transaction outbox: use a database transaction to atomically mark the task as "in progress" and commit the result
- Deduplication window: track recently completed task IDs and reject re-executions
- The CAP trade-off: true exactly-once requires coordination, which affects availability and latency

**Interviewer follow-up**: "You use idempotency keys to prevent duplicate execution. The worker executes the task, writes the result to the database, and then crashes before acknowledging completion. The task is retried, the idempotency check finds the result already exists, and returns it. But what if the crash happened after the side effect (email sent) but before writing the result? The idempotency check fails, and the email is sent twice."

**Interviewer follow-up**: "You implement distributed locking so only one worker executes a given task at a time. Your lock has a 30-second TTL. The worker acquires the lock, starts executing, but hits a long GC pause of 35 seconds. The lock expires, another worker acquires it and executes the same task. The first worker resumes and also completes. You now have two successful executions with side effects. How do you design fencing tokens or lock validation to prevent this?"

### 6. Observability and Operational Concerns

Think about: With 500M tasks/day, you need deep visibility into system health, individual task status, and queue dynamics.

Consider:
- Metrics: queue depth by task type, task latency distribution (queue time + execution time), failure rate, retry rate, worker utilization
- Alerting: queue depth growing (workers can't keep up), high failure rate, stuck tasks (running for 10x expected duration)
- Task tracing: follow a task from submission through dispatch, execution, retry, and completion
- Admin operations: pause a queue, cancel a running task, bulk retry DLQ tasks, drain a worker
- Historical data: how long do you retain task records? (Task metadata forever for audit; task results for 30 days)

**Interviewer follow-up**: "It's 3 AM. An alert fires: the 'payment_webhook' queue depth has been growing for 20 minutes. It was 0, now it's 50,000. Walk me through your debugging process. What metrics do you check first?"

**Interviewer follow-up**: "You retain task metadata for audit purposes indefinitely, but task results for only 30 days. Your system processes 500M tasks/day. After a year, you have ~180B task metadata records in your database. Queries for task history by tenant or task type are timing out. How do you partition or archive this data while still supporting operational queries and compliance audits?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Database-backed queue vs. message broker vs. hybrid** — Database-backed (PostgreSQL with `SELECT FOR UPDATE SKIP LOCKED`) is simple, provides transactional guarantees, and avoids dual-write problems. But it struggles beyond ~10K tasks/sec due to row-level locking contention. Message brokers (RabbitMQ, SQS, Kafka) handle higher throughput but lack transactional guarantees with your application database. Temporal uses a hybrid: durable state in a database, execution routing via internal queues.

2. **Pull-based (workers poll) vs. push-based (server assigns)** — Pull is simpler and provides natural backpressure (workers only take what they can handle). Push enables better priority handling and load-aware assignment but requires the server to track worker capacity. Most production systems use pull with priority queues — workers pull from the highest-priority non-empty queue first.

3. **Visibility timeout vs. heartbeat-based liveness** — Visibility timeout (SQS model) is simple: task becomes retryable after N seconds if not acknowledged. But you must set N conservatively for long tasks (set too low → duplicate execution; set too high → slow failure recovery). Heartbeat-based (worker sends heartbeats, server detects absence) adapts to any task duration but is more complex to implement.

4. **Workflow state in the task queue vs. a separate orchestrator** — Embedding workflow orchestration in the task queue (Celery canvas, SQS with Step Functions) keeps the architecture simple. A separate orchestrator (Temporal, Cadence) provides stronger guarantees (exactly-once workflow progression, durable timers, replay-based recovery) but adds a dependency. For simple workflows (A → B → C), the task queue suffices. For complex workflows (sagas, fan-out/fan-in, conditional branching), a dedicated orchestrator is worth the complexity.

5. **Exactly-once vs. at-least-once with idempotent tasks** — True exactly-once execution (via distributed transactions) is expensive and fragile. Designing tasks to be idempotent and accepting at-least-once execution is pragmatic and battle-tested. The cost is pushed to the task developer (they must handle idempotency), but the infrastructure is simpler and more available. Stripe, for example, uses idempotency keys rather than exactly-once task execution.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs durable task persistence with specific storage choice and justification
- [ ] Handles the dual-write problem (database + queue) with a concrete solution (outbox, single source, or accepted trade-off)
- [ ] Explains worker-task assignment with failure detection (heartbeat or visibility timeout)
- [ ] Addresses the "long-running task" problem (tasks exceeding the visibility timeout)
- [ ] Designs retry with classification (retryable vs. permanent errors), backoff, and thundering herd mitigation
- [ ] Proposes workflow orchestration with dependency tracking, fan-out/fan-in, and failure handling
- [ ] Discusses exactly-once semantics honestly — acknowledges the difficulty, proposes idempotency as the practical solution
- [ ] Handles priority without starvation (weighted fair queuing or aging)
- [ ] Considers operational concerns: queue depth monitoring, task tracing, admin operations
- [ ] Matches architecture to scale: 100K submissions/sec, 50K concurrent executions

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The outbox pattern solves the dual-write problem — and it's the foundation of reliable task submission.** The naive approach (write to database, then enqueue to broker) has a failure window: the DB write succeeds but the enqueue fails, leaving a "lost" task. The outbox pattern: write the task to an "outbox" table in the same database transaction as the application data. A separate poller (or CDC using Debezium) reads the outbox and publishes to the broker. This guarantees that if the application transaction committed, the task will eventually be enqueued. Stripe uses this pattern for payment processing webhooks — they call it the "completer process." The trade-off: added latency (polling interval) and operational complexity (the poller is a critical component).
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (outbox pattern)]], [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (atomicity)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]], Scaling Writes, Multi-Step Processes

2. **Heartbeat-based liveness with renewable leases is superior to fixed visibility timeouts for production task queues.** SQS's visibility timeout model requires you to guess the task duration upfront. Set it to 5 minutes, and a 3-minute task that fails at 4 minutes isn't retried for another minute. A 10-minute task gets duplicated at 5 minutes. Temporal's approach: the worker acquires a lease (e.g., 30 seconds) and renews it with heartbeats. If the worker crashes, the lease expires in 30 seconds regardless of expected task duration. If the task is long-running, the worker keeps renewing. This separates failure detection time (lease duration, e.g., 30s) from task execution time (unlimited). The worker can also report progress in heartbeats, which the system uses for retries (resume from last checkpoint, not restart).
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (lease management)]], [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus (failure detection)]], Dealing with Contention

3. **Priority queues without starvation require aging — and most implementations get this wrong.** A naive priority queue always serves critical tasks before low-priority ones. Under sustained load, low-priority tasks never execute. The solution: priority aging — a low-priority task's effective priority increases over time. After waiting 10 minutes, a low-priority task is promoted to normal. After 30 minutes, to high. This ensures eventual execution while still preferring high-priority tasks under normal conditions. An alternative: weighted fair queuing — allocate 60% of workers to critical, 25% to normal, 15% to low. This guarantees progress at all priority levels.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (fair queuing)]], [[../../part_1_foundations/01_operating_systems/01_processes/processes|Processes (MLFQ scheduling)]], Dealing with Contention

4. **Exactly-once execution is a shared responsibility between the infrastructure and the task developer — neither can solve it alone.** The infrastructure provides: at-least-once delivery, deduplication at the queue level (idempotency keys prevent duplicate enqueue), and distributed locking (prevent concurrent execution of the same task). The task developer provides: idempotent operations (using idempotency keys for external side effects like payments), checkpointing (for long tasks, save progress so retries resume, not restart), and compensating actions (for sagas, undo completed steps on failure). Temporal's insight was making this explicit: the workflow framework handles durability and replay, but the activity functions must be idempotent.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (exactly-once)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (idempotency)]], Multi-Step Processes, Dealing with Contention

5. **PostgreSQL with `SELECT FOR UPDATE SKIP LOCKED` is a production-grade task queue up to ~10K tasks/sec — and you should start here before reaching for specialized systems.** This approach uses PostgreSQL as both the task store and the dispatch mechanism: workers run `SELECT ... FROM tasks WHERE status = 'pending' ORDER BY priority, created_at FOR UPDATE SKIP LOCKED LIMIT 1`, execute the task, and update the status. It's transactional (no dual-write problem), durable, supports priority, and leverages existing PostgreSQL infrastructure. It breaks down at high throughput due to row-level lock contention and index hotspots on the `status` column. Most startups should start here and migrate to a dedicated system (Temporal, SQS) only when they hit the ceiling.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (PostgreSQL as queue)]], [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (row-level locking)]], Scaling Writes, Dealing with Contention

6. **The thundering herd on recovery is the most common production incident for task queues — and it requires explicit engineering.** When a downstream service recovers after a 30-minute outage, thousands of retrying tasks converge simultaneously: exponential backoff timers from different tasks happen to align, the circuit breaker half-opens and lets a flood through, and manual DLQ reprocessing adds more. Mitigations: (a) add jitter to all backoff calculations (not just random, but uniformly distributed across the backoff window), (b) ramp up circuit breaker gradually (let 1%, then 5%, then 20% through), (c) rate-limit DLQ reprocessing, (d) coordinate recovery across task types (don't re-enable all task types simultaneously). Without these mitigations, recovery causes a second outage.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (recovery throttling)]], [[../../part_2_modern_systems/06_observability_operations/03_operational_patterns/operational_patterns|Operational Patterns (circuit breaker)]], Scaling Writes, Dealing with Contention

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus]] — leader election for task coordination, failure detection via heartbeats
  - [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]] — outbox pattern, transactional task submission, row-level locking
  - [[../../part_1_foundations/01_operating_systems/01_processes/processes|Processes]] — worker process management, scheduling algorithms (MLFQ for priority tasks)
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — tasks as events, windowed processing for scheduled tasks
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — the core abstraction: Kafka, RabbitMQ, SQS as task transport
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — task state storage, workflow state, PostgreSQL as queue
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — per-tenant task rate limiting, recovery throttling
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — task submission API, idempotency keys, webhook callbacks
- **Related exercises**:
  - [[05_notification_system|Design: Notification System]] — notification delivery is a specialized task queue
  - [[16_video_transcoding|Design: Video Transcoding Pipeline]] — transcoding jobs are tasks with GPU resource requirements
  - [[../10_low_level_design/04_job_scheduler|Design: Job Scheduler]] — the low-level component design for task scheduling
  - [[../10_low_level_design/02_circuit_breaker|Design: Circuit Breaker]] — failure detection and recovery pattern used within task execution
- **systems-forge modules**:
  - Priority queues / heaps — priority-based task dispatch
  - DAGs — workflow dependency graphs
  - Hash maps — task registry, idempotency key store, worker capability map
