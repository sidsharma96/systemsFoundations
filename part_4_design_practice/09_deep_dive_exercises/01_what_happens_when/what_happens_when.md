# What Happens When...

Trace the full journey of an operation through every layer of the stack. When an interviewer asks "walk me through what happens when you type a URL in your browser," they're testing whether you understand the systems you use daily — not just the API surface, but the machinery underneath.

## The Skill Being Tested

A mid-level engineer can name the layers: "DNS, then TCP, then HTTP." A staff-level engineer can explain *what happens inside each layer*: the DNS recursive resolution chain, TCP's three-way handshake and why SYN cookies exist, TLS 1.3's 0-RTT optimization and the replay attack trade-off.

The depth of your trace reveals the depth of your understanding.

## Exercises

1. [[url_to_page|You type a URL and press Enter — walk me through everything until the page renders]]
2. [[postgres_insert|You execute INSERT INTO users (name) VALUES ('Alice') — walk me through everything PostgreSQL does]]
3. [[kafka_produce|A producer calls producer.send() — walk me through the message's journey to a consumer]]
4. [[k8s_deployment|You run kubectl apply -f deployment.yaml — walk me through what Kubernetes does]]

## How to Approach

1. **Start at the highest layer and work down** — don't jump to the interesting part
2. **Name specific protocols, data structures, and system calls** — not just "it sends a request"
3. **Call out where things can go wrong** at each step
4. **Mention performance-relevant details** — cache hits, connection reuse, batching
5. **Connect to production systems** — "this is the step where PgBouncer sits" or "this is where the CDN would intercept"
