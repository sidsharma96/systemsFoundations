# Your System Is Broken

You're the on-call engineer. Your pager went off. You have real monitoring data — Grafana dashboards, Datadog traces, error logs — and you need to diagnose the root cause systematically.

## The Skill Being Tested

A mid-level engineer guesses: "maybe it's the database?" A staff-level engineer follows a systematic process: define the problem, examine the data, form hypotheses, test them, and narrow down the root cause. Then they propose both a mitigation (stop the bleeding now) and a fix (prevent recurrence).

## Exercises

1. [[latency_spike|Latency Spike: p99 jumped from 50ms to 2.1 seconds, but CPU and memory look normal]]
2. [[slow_query|Slow Query: a query went from 5ms to 8 seconds after a seemingly innocent schema change]]
3. [[partial_failure|Partial Failure: 5% of requests failing while 95% succeed — and it's getting worse]]
4. [[kafka_consumer_lag|Kafka Consumer Lag: consumer group falling behind by millions of messages]]
5. [[memory_leak|Memory Leak: RSS grows 50MB/day, OOM kills every 10 days]]

## How to Approach

1. **Don't guess — read the data.** The monitoring data is there for a reason.
2. **Classify the problem** — latency, errors, throughput, or resource exhaustion?
3. **Check the timeline** — when did it start? What changed? Deploys, traffic patterns, upstream dependencies.
4. **Form specific hypotheses** and identify which metric confirms or refutes each one
5. **Think mitigation vs. fix** — what do you do right now (rollback? scale up? shed load?) vs. what's the permanent fix?
6. **Consider cascading effects** — is this the root cause, or a symptom of something upstream?
