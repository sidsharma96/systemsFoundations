# Design: Payment Processing System

## Brief

Design a payment processing system — like Stripe's core payment API, Adyen, or Square — that handles payment authorization, capture, refund, and settlement across multiple payment methods. The system must guarantee that money is never lost, never double-charged, and every operation behaves as exactly-once despite distributed failures.

## Before You Begin

Spend 5 minutes thinking about:
- What happens if the API server crashes after charging the customer's card but before recording the result? How do you prevent a double-charge on retry?
- Why is a payment not a single operation but a multi-step state machine (authorize, capture, settle, refund)?
- How does the system guarantee that the total money debited always equals the total money credited, across millions of concurrent transactions?
- What's the difference between synchronous payment processing (block until the bank responds) and asynchronous (accept the request, process in the background, notify via webhook)?
- Why can't you use floating-point numbers for money? What goes wrong?

## Requirements

### Functional Requirements
1. Create a payment intent that tracks a payment through its lifecycle (creation to settlement or cancellation)
2. Authorize a payment against a customer's payment method (card, bank transfer, digital wallet)
3. Capture an authorized payment (full or partial capture)
4. Refund a captured payment (full or partial refund)
5. Route payments to the optimal payment processor (Visa, Mastercard, Amex networks) with automatic fallback
6. Maintain a double-entry ledger where every money movement has a corresponding debit and credit
7. Support idempotent API calls via client-provided idempotency keys
8. Provide webhook notifications for asynchronous payment state changes
9. Settle captured payments in batches with acquiring banks on a daily cycle

### Non-Functional Requirements
- **Correctness**: Zero monetary discrepancy — the ledger must always balance (sum of debits = sum of credits)
- **Latency**: Payment authorization in <2 seconds at p99 (includes external processor round-trip)
- **Availability**: 99.995% uptime for the payment API (downtime = merchants losing revenue)
- **Durability**: Zero data loss on any committed payment operation
- **Idempotency**: Duplicate API calls with the same idempotency key return the cached response, never re-execute
- **Compliance**: PCI DSS Level 1 compliant — card numbers never stored in plaintext, tokenized at ingress

### Out of Scope
- Fraud detection and risk scoring (assume a separate fraud service provides a risk score)
- Recurring billing and subscription management
- Multi-currency FX conversion (assume single-currency per payment)
- Merchant onboarding and KYC
- Dispute/chargeback management workflow

## Scale Parameters

- **API requests per day**: ~2B (includes reads, creates, updates)
- **Payments processed per day**: ~15M successful payments
- **Peak payment attempts per second**: ~5,000
- **Average payment amount**: $65 (but ranges from $0.50 to $500,000)
- **Refund rate**: ~3% of captured payments
- **Authorization success rate**: ~92% (varies by card type, region, processor)
- **Idempotency key collision rate**: ~2% of requests are retries
- **Daily settlement volume**: ~$1B across all merchants
- **Active merchants**: ~500,000
- **Payment methods supported**: credit/debit cards (70%), digital wallets (20%), bank transfers (10%)

## Design Sections

### 1. Payment State Machine

Think about: A payment is not a single operation — it's a lifecycle with well-defined states and transitions. The state machine is the backbone of correctness. Every payment has a current state, and only specific transitions are valid.

Consider:
- States: `requires_payment_method` → `requires_confirmation` → `processing` → `requires_capture` → `succeeded` / `failed` / `canceled`
- Each transition is triggered by an explicit API call or an external event (processor callback)
- Invalid transitions must be rejected (e.g., you cannot refund a payment that hasn't been captured)
- State changes are persisted as an append-only event log (event sourcing) — the current state is derived from replaying events
- How do you handle external processor callbacks that arrive out of order or after a timeout?

**Interviewer follow-up**: "A payment is in the `processing` state. The processor webhook says 'authorized' but your timeout already fired and moved the payment to `failed`. You now have a successful authorization that you think failed. How do you reconcile this?"

**Interviewer follow-up**: "You're using event sourcing for payment state. A payment has 12 events in its history. How do you efficiently query 'give me all payments in the succeeded state for merchant X in the last 24 hours' without replaying every event?"

### 2. Ledger and Double-Entry Bookkeeping

Think about: Every money movement must be recorded as a pair of entries — a debit from one account and a credit to another. A $100 charge creates: debit $100 from the customer's payment method, credit $100 to the merchant's platform balance. The fundamental invariant: sum of all debits = sum of all credits, always.

Consider:
- Ledger entries are immutable and append-only — you never update or delete a ledger entry. Corrections are new entries (a refund is a new debit+credit pair, not a deletion of the original)
- Account types: customer payment method, merchant balance, platform fee account, reserve account, processor settlement account
- All amounts stored as integers in the smallest currency unit (cents for USD, yen for JPY) — never floating-point
- How do you compute an account balance? (Sum all credits minus sum all debits for that account)
- How do you handle partial captures and partial refunds in the ledger?

**Interviewer follow-up**: "Your system processes 15M payments/day. Each payment generates 2-6 ledger entries. That's 30-90M rows per day in the ledger table. How do you query account balances efficiently without scanning millions of rows each time?"

**Interviewer follow-up**: "A $100 payment is captured. The merchant's balance shows $100. A $30 partial refund is issued. Walk me through the exact ledger entries created and the resulting account balances."

### 3. Idempotency and Exactly-Once Processing

Think about: Payment APIs must be safe to retry. Network failures, client timeouts, and load balancer retries mean the server will receive duplicate requests. The idempotency key pattern ensures that the second execution of the same request returns the cached result instead of re-charging the customer.

Consider:
- The client sends an `Idempotency-Key` header (a UUID) with every mutating request
- The server stores: `{idempotency_key, request_hash, response, status, created_at}` in a fast key-value store
- On receiving a request, the server checks for an existing key: if found and complete, return the cached response; if found and in-progress, return 409 (conflict); if not found, proceed with execution
- Keys expire after 24-72 hours — after expiry, the same key can be reused
- What happens if two identical requests arrive simultaneously (within milliseconds)?

**Interviewer follow-up**: "Two identical requests with the same idempotency key arrive at two different API servers within 5ms of each other. Neither server has seen the key before. How do you prevent both from executing the payment? What's the locking strategy?"

**Interviewer follow-up**: "The API server processes a payment, stores the result keyed by the idempotency key, and returns 200 to the client. The client's TCP connection drops before receiving the response. The client retries. Your idempotency store returns the cached 200. But what if the original request failed at the processor and was recorded as failed — should the retry attempt a new processor call or return the cached failure?"

### 4. Payment Gateway Integration

Think about: Your system doesn't move money directly — it communicates with external payment processors (Visa, Mastercard, Amex, bank networks) via gateway APIs. These are the slowest and least reliable components in the system.

Consider:
- Multi-processor routing: route Visa cards to processor A, Mastercard to processor B, with fallback to processor C if the primary is down
- Smart routing: choose the processor with the highest approval rate for the card type, issuing bank, and region
- Timeout handling: processor calls have 5-10 second timeouts — what state is the payment in if the call times out?
- PCI compliance: card numbers are tokenized at the edge (the core system never sees raw PANs)
- Response normalization: each processor returns different response codes — normalize them into your internal status codes

**Interviewer follow-up**: "Processor A goes down. You failover to Processor B. But Processor A already authorized the payment before going down — you just didn't receive the response. Now Processor B also authorizes it. The customer is double-authorized. How do you detect and resolve this?"

**Interviewer follow-up**: "You want to implement smart routing to improve approval rates. You route 90% of Visa transactions through Processor A (higher approval rate) and 10% through Processor B (exploration). How do you make routing decisions without adding latency? Is this a multi-armed bandit problem?"

### 5. Settlement and Payout

Think about: Authorization and capture happen in real-time, but actual money movement happens in batch. Settlement is the process of reconciling captured payments with acquiring banks and transferring funds. It follows T+2 settlement cycles (transaction + 2 business days).

Consider:
- At end of day, batch all captured payments by processor and submit settlement files
- Settlement reconciliation: compare your records against the processor's settlement report — discrepancies must be flagged and investigated
- Merchant payout: after settlement, transfer funds from the platform account to the merchant's bank account minus platform fees
- Reserve management: hold a percentage of funds (rolling reserve) to cover potential refunds and chargebacks
- What happens when a refund is issued after settlement? (The refund amount is deducted from the next settlement batch)

**Interviewer follow-up**: "A merchant processes $100K in payments today. Your platform fee is 2.9% + $0.30 per transaction. Settlement is T+2. The merchant requests an instant payout. How do you handle this? What's the risk?"

**Interviewer follow-up**: "Your settlement file shows $10M in captures, but the processor's report shows $9.98M. There's a $20K discrepancy across 150 transactions. How do you investigate and resolve this systematically?"

### 6. Reconciliation and the Completer Process

Think about: In a distributed system, operations can get "stuck" — a payment in `processing` for 10 minutes because the API server crashed after sending the request to the processor but before recording the response. The completer (also called a reconciler or sweeper) is a background process that finds and resolves these stuck operations.

Consider:
- The completer scans for payments in transient states (`processing`, `requires_capture`) that have exceeded their expected duration
- For stuck `processing` payments: query the processor for the actual status, then update the local state to match
- For captures without settlement: ensure all captured payments are included in the daily settlement batch
- End-of-day reconciliation: sum all ledger entries and verify the balance equation (total debits = total credits)
- The completer must itself be idempotent — it may run multiple times on the same stuck payment

**Interviewer follow-up**: "Your completer runs every 60 seconds and picks up payments stuck in `processing` for more than 5 minutes. It queries the processor and discovers the payment was actually authorized successfully. It updates the payment to `requires_capture`. But what if the merchant's capture request arrived during this window and was rejected because the payment was still marked as `processing`? How do you prevent race conditions between the completer and the normal API flow?"

**Interviewer follow-up**: "At end of day, your reconciliation finds that 0.01% of transactions have discrepancies between your ledger and the processor's records. That's 1,500 transactions. What's your automated resolution strategy vs. what requires human review?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Synchronous vs. asynchronous payment processing** — Synchronous processing (block the API call until the processor responds) gives the client an immediate result but ties up server resources for 1-5 seconds per payment and is vulnerable to processor latency spikes. Asynchronous processing (accept the request, return a pending status, notify via webhook) decouples your system from processor latency but shifts complexity to the client (they must handle webhooks). Stripe uses synchronous for card payments (clients expect immediate results) and asynchronous for bank transfers (which take days to clear).

2. **Single vs. multi-processor architecture** — A single processor is simpler to integrate and reconcile but creates a single point of failure and removes negotiating leverage. Multi-processor adds routing complexity and reconciliation overhead but provides fallback capability, competitive pricing, and higher aggregate approval rates. At scale, multi-processor is non-negotiable — Stripe, Adyen, and Square all route across dozens of processors.

3. **Strong consistency vs. availability for payment operations** — Payment state changes (authorization, capture, refund) demand strong consistency — you cannot have two servers disagreeing about whether a payment is captured. This means choosing CP over AP for the payment state store. But read-heavy operations (merchant dashboards, analytics) can tolerate eventual consistency. The split: strongly consistent primary for writes, eventually consistent replicas for reads.

4. **Event sourcing vs. state-based storage for payment lifecycle** — Event sourcing (storing every state transition as an immutable event) provides a complete audit trail, enables replay and debugging, and naturally supports the compliance requirement. State-based storage (a single `payments` row with a `status` column) is simpler to query and faster for reads. The pragmatic answer: event-source the writes (append-only event log), materialize the current state into a queryable projection for reads.

5. **Centralized ledger vs. distributed ledger** — A centralized ledger (single database) is easier to enforce the balance invariant on but becomes a write bottleneck at scale. A distributed ledger (sharded by merchant or region) scales writes but makes cross-shard balance verification harder. Stripe uses a centralized ledger with careful write optimization (batching, async ledger entry creation) — correctness trumps throughput.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Defines the payment state machine with explicit states, valid transitions, and rejection of invalid transitions
- [ ] Explains double-entry bookkeeping with concrete examples of ledger entries for a payment lifecycle
- [ ] Designs idempotency handling with specific storage, locking for concurrent duplicates, and key expiration
- [ ] Addresses the "stuck payment" problem with a completer/reconciler process
- [ ] Stores monetary amounts as integers in smallest currency units, never floating-point
- [ ] Handles multi-processor routing with fallback and addresses the double-authorization edge case
- [ ] Separates real-time payment processing from batch settlement and explains the T+2 cycle
- [ ] Discusses PCI compliance at the architecture level (tokenization at edge, scope reduction)
- [ ] Provides end-of-day reconciliation strategy (ledger balance verification, processor reconciliation)
- [ ] Addresses API versioning or backward compatibility for merchant integrations

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Payments are state machines, not request-response calls.** A payment transitions through well-defined states: `requires_payment_method` → `requires_confirmation` → `processing` → `succeeded` / `failed` / `canceled`. Each transition is triggered by an API call or external event. Invalid transitions are rejected — you cannot capture a payment that hasn't been authorized, and you cannot refund a payment that hasn't been captured. This state machine is the single most important correctness mechanism. Stripe's PaymentIntent API is literally a state machine exposed over REST. Every bug in payment processing traces back to a state transition that was allowed when it shouldn't have been, or a transition that was lost due to a crash.
   - *Pattern Tags*: Multi-Step Processes, [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (state management)]], [[../../part_1_foundations/03_databases/04_recovery/recovery|Recovery (state reconstruction)]]

2. **Double-entry bookkeeping is the fundamental invariant of any money system.** Every money movement creates exactly two ledger entries: a debit from one account and a credit to another. A $100 charge: debit $100 from customer payment source, credit $100 to merchant balance. A $30 refund: debit $30 from merchant balance, credit $30 to customer payment source. The invariant — sum of all debits equals sum of all credits — is verified continuously. Ledger entries are immutable and append-only; corrections are new entries, never edits. This is not optional engineering; it's the same principle banks have used for 700 years. If your ledger doesn't balance, money has been created or destroyed, and you have a critical bug.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (append-only logs)]], [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (ACID)]], Dealing with Contention

3. **The Idempotency-Key header turns at-least-once delivery into exactly-once from the client's perspective.** The client generates a UUID and sends it with every mutating API call. The server stores the idempotency key, the request parameters hash, and the response. On retry, the server returns the cached response without re-executing. Concurrent duplicates are handled with a distributed lock on the idempotency key — the second request blocks or returns 409. Keys expire after 24-72 hours. This pattern is critical because network failures between client and server are common, and payment retries without idempotency protection cause double-charges. Stripe processes billions of API calls and reports that ~2% are retries caught by idempotency keys.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (idempotency)]], Dealing with Contention, [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (response caching)]]

4. **The completer process (reconciler/sweeper) is the safety net that makes the whole system work despite crashes.** A background process runs every 30-60 seconds and scans for payments stuck in transient states: `processing` for more than 5 minutes, captures that haven't been settled, refunds that haven't been confirmed by the processor. For each stuck payment, the completer queries the external processor for the true state and updates the local record to match. The completer must be idempotent (safe to run multiple times on the same stuck payment) and must handle race conditions with the normal API flow (use optimistic locking or compare-and-swap on state transitions). Without the completer, every server crash would leave orphaned payments that require manual intervention. Stripe calls this their most important background process.
   - *Pattern Tags*: Multi-Step Processes, [[../../part_1_foundations/03_databases/04_recovery/recovery|Recovery (background reconciliation)]], [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus (distributed coordination)]]

5. **Never use floating-point for money — store amounts as integers in the smallest currency unit.** $10.50 is stored as `1050` (cents). JPY 1000 is stored as `1000` (yen has no subunit). Floating-point arithmetic introduces rounding errors: `0.1 + 0.2 = 0.30000000000000004` in IEEE 754. Over millions of transactions, these errors compound and cause the ledger to not balance. The fix is simple — integer arithmetic on cents — but the consequences of getting it wrong are severe. Every payment company (Stripe, Adyen, Square, PayPal) stores amounts as integers. The API may accept `"amount": 10.50` for developer convenience, but it's immediately converted to `1050` at the API boundary.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (data representation)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (schema design)]], Dealing with Contention

6. **API versioning with backward-compatible change modules allows evolution without breaking merchants.** Stripe maintains hundreds of API versions simultaneously. Each version is a date (e.g., `2025-01-15`). When a breaking change is made, a new version is created with a "change module" that transforms requests and responses between the old and new format. A merchant pinned to `2024-06-01` sends a request that passes through a chain of change modules: `v2024-06-01 → transform → v2024-09-01 → transform → v2025-01-15 → internal`. This architecture allows the internal system to evolve freely while maintaining backward compatibility for every merchant. The alternative — maintaining separate codepaths per version — becomes unmaintainable. Stripe's version change modules are the reason they can ship breaking changes weekly without breaking a single merchant integration.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (versioning)]], Multi-Step Processes

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]] — ACID guarantees for payment state changes, ledger entry atomicity
  - [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus]] — distributed agreement on payment state across replicas
  - [[../../part_1_foundations/03_databases/04_recovery/recovery|Recovery]] — WAL for payment state durability, completer process for crash recovery
  - [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] — ordering payment events, handling out-of-order processor callbacks
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — payment ledger storage, event sourcing, materialized state projections
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — idempotency keys, API versioning, webhook design
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — async payment event processing, settlement batch generation
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — fraud prevention rate limits, processor call throttling
- **Related exercises**:
  - [[10_distributed_task_queue|Design: Distributed Task Queue]] — the completer/sweeper process is a specialized task queue pattern
  - [[18_ride_matching|Design: Ride-Matching System]] — payment settlement for completed rides
  - [[20_stock_trading_platform|Design: Stock Trading Platform]] — same saga/compensation pattern for multi-step financial transactions
  - [[21_ticketmaster|Design: Ticket Booking System]] — payment integration for hold-to-purchase checkout flow
- **systems-forge modules**:
  - State machines — the payment lifecycle is a finite state machine with guarded transitions
  - Hash maps — idempotency key store, payment lookup by ID
  - Queues — settlement batching, async webhook delivery
