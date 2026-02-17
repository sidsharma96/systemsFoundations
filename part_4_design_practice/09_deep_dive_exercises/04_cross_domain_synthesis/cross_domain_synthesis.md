# Cross-Domain Synthesis

These exercises connect the same fundamental pattern across operating systems, databases, networking, and distributed systems. Systems engineering has a small number of core ideas — caching, indirection, batching, backpressure, consensus — that repeat everywhere in different forms.

## The Skill Being Tested

A mid-level engineer knows each domain separately. A staff-level engineer sees the pattern: "virtual memory's page table is the same abstraction as a database's buffer pool, which is the same abstraction as vLLM's KV-cache page table." Seeing these connections lets you transfer expertise across domains and reason about unfamiliar systems by analogy.

## Exercises

1. [[virtual_memory_everywhere|Virtual Memory Everywhere: the page table abstraction across OS, databases, and LLM inference]]
2. [[consistency_tradeoffs|Consistency Trade-offs: the spectrum from linearizability to eventual consistency across every domain]]
3. [[backpressure_patterns|Backpressure Patterns: how TCP, Kafka, bounded buffers, and load shedding are the same idea]]

## How to Approach

1. **Identify the core abstraction** — what's the fundamental idea that's repeating?
2. **Map the concept across domains** — align the analogous components in a table
3. **Note where the analogy breaks down** — analogies are useful but imperfect
4. **Explain why the pattern exists** — what fundamental constraint causes it to emerge independently in every domain?
5. **Use the pattern to predict** — if you understand the pattern in domain A, what can you predict about domain B?
