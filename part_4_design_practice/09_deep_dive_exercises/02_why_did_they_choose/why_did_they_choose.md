# Why Did They Choose...

Analyze real architecture decisions made by specific companies at specific scales. When an interviewer asks "why did Discord migrate from Cassandra to ScyllaDB?", they're not looking for "ScyllaDB is faster" — they want to hear you reason about the specific workload characteristics, failure modes, and operational constraints that made one choice better than another *in that context*.

## The Skill Being Tested

A mid-level engineer can list pros and cons of different technologies. A staff-level engineer can explain why those pros and cons matter differently depending on the workload, scale, team, and business context. The key word is *context* — there are no universally right answers, only answers that are right for a given set of constraints.

## Exercises

1. [[cassandra_vs_postgres|Why do some companies choose Cassandra over PostgreSQL (and vice versa)?]]
2. [[redis_single_thread|Why is Redis single-threaded? When does this decision break down?]]
3. [[bigtable_design|Why did Google design Bigtable the way they did?]]
4. [[kafka_append_log|Why does Kafka use an append-only log instead of a traditional message queue?]]
5. [[discord_db_migrations|Why did Discord migrate from MongoDB → Cassandra → ScyllaDB?]]
6. [[openai_postgresql|Why did OpenAI stay on unsharded PostgreSQL for 800M users?]]

## How to Approach

1. **Start with the workload characteristics** — read/write ratio, access patterns, data model, consistency needs
2. **Consider the scale** — what works at 1K RPS may break at 100K RPS, but what works at 100K RPS may be unnecessary at 1K RPS
3. **Think about the team and operations** — a technology requiring 3 DBAs may not be right for a startup
4. **Identify the constraint that dominated the decision** — usually one factor outweighs all others
5. **Present the counter-argument** — "here's when you'd make the opposite choice"
