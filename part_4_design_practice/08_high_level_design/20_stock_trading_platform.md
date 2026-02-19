# Design: Stock Trading Platform

## Brief

Design the backend systems for an online stock trading platform — like Robinhood, Interactive Brokers, or Schwab — that lets retail investors view real-time market data, place buy/sell orders, and manage their portfolios. The system must stream live price updates to millions of concurrent users, process orders with financial correctness guarantees, and maintain an accurate ledger of all positions and cash balances.

## Before You Begin

Spend 5 minutes thinking about:
- What's the fundamental difference between displaying a stock price (informational, stale is OK) and executing an order at that price (transactional, correctness is critical)? How does this split drive the architecture?
- An order goes through multiple steps: validate → reserve funds → route to exchange → execute → settle. What happens if the system crashes between "reserve funds" and "route to exchange"? How do you prevent the user's funds from being locked forever?
- During Apple earnings, 500K users are watching AAPL's price tick by tick via WebSocket. Each market data update must fan out to all 500K connections. How is this different from a chat system's fan-out?
- Why can't you use eventual consistency for a user's cash balance? What goes wrong if two buy orders execute concurrently against the same balance?
- What happens between when a trade executes (T) and when securities actually change hands (T+1 settlement)? Who bears the risk?

## Requirements

### Functional Requirements
1. Stream real-time market data (price quotes, bid/ask, volume) for ~10,000 listed securities to connected clients via WebSocket
2. Place market orders (execute at current price) and limit orders (execute when price reaches target)
3. Validate orders against account balance (buy) or share holdings (sell) before submission
4. Route orders to exchanges/market makers and receive execution confirmations (fills)
5. Maintain accurate portfolio state: positions (shares held per symbol), cash balance, buying power, unrealized P&L
6. Support order lifecycle: pending → submitted → partially filled → filled / cancelled / rejected
7. Provide order history and trade confirmations with regulatory-grade audit trail

### Non-Functional Requirements
- **Latency**: Market data updates delivered to clients within 100ms of exchange feed receipt
- **Order processing**: Order acknowledged within 200ms, routed to exchange within 500ms
- **Availability**: 99.99% during market hours (9:30 AM - 4:00 PM ET), 99.9% off-hours
- **Consistency**: Strong consistency for account balances and positions — no overdrafts, no phantom shares
- **Durability**: Zero data loss for any order or trade — every financial event is persisted before acknowledgment
- **Throughput**: Handle 500K+ concurrent WebSocket connections for market data, 50K orders/second at peak (market open, earnings releases)

### Out of Scope
- Options, futures, and derivatives trading
- Margin trading and lending
- Cryptocurrency trading
- Tax lot accounting and tax reporting
- Regulatory compliance (SEC/FINRA reporting) — assume a separate compliance service
- Social/community features (copy trading, public portfolios)

## Scale Parameters

- **Registered users**: ~30M accounts
- **Daily active users**: ~5M DAU
- **Concurrent users at peak (market open)**: ~2M
- **Concurrent WebSocket connections**: ~1.5M
- **Market data updates per second**: ~500K ticks/second across all securities during active trading
- **Securities tracked**: ~10,000 (US equities)
- **Orders per day**: ~15M
- **Peak order rate**: ~50K orders/second (market open, major earnings)
- **Average order value**: ~$500 (retail skew — many small orders)
- **Hot symbols**: Top 50 symbols (AAPL, TSLA, NVDA, etc.) generate ~40% of all order volume
- **Trade settlement cycle**: T+1 (trade date + 1 business day)
- **Portfolio positions per user**: Average 8-12 holdings, max ~500

## Design Sections

### 1. Market Data Distribution

Think about: Exchange feeds deliver 500K price updates per second. Each update must reach every client watching that symbol — and some symbols (AAPL, TSLA) have hundreds of thousands of watchers. This is a massive pub/sub fan-out problem with strict latency requirements.

Consider:
- Market data source: exchanges provide raw feeds via TCP/multicast. A market data handler normalizes feeds from multiple exchanges (NYSE, NASDAQ, IEX) into a unified format with the national best bid/offer (NBBO).
- Pub/sub by symbol: clients subscribe to symbols they're watching. The system maintains a topic per symbol (or per symbol group) and fans out updates to subscribed clients.
- Fan-out architecture: a single AAPL update must reach 500K subscribers. Direct fan-out from the market data handler is infeasible. Use a tree of fan-out servers: market data handler → regional distribution servers (10-20 per region) → edge WebSocket servers (hundreds) → clients.
- Throttling and conflation: raw exchange feeds send updates at microsecond intervals. Retail clients don't need (and their browsers can't render) 1,000 updates per second for one symbol. Conflate updates: send at most one update per symbol per 100ms to each client. The latest price always wins.
- Snapshot + delta: when a client connects, send the current snapshot (latest price, bid, ask, volume, daily change). Then stream deltas (price changed, volume changed) to minimize bandwidth.

**Interviewer follow-up**: "AAPL has 500K concurrent subscribers. A price update arrives. Your WebSocket servers need to send this update to 500K connections. At 100 bytes per update, that's 50MB of egress per tick. AAPL ticks 100 times per second. How do you handle 5GB/s of egress for a single symbol?"

**Interviewer follow-up**: "A user opens the app and requests price data for 50 symbols in their watchlist. That's 50 subscription requests. How do you batch this efficiently? What happens if the user's connection drops and reconnects — do they miss price updates during the gap?"

### 2. Order Placement and Validation

Think about: When a user taps "Buy 10 shares of AAPL," the system must validate the order (does the user have enough buying power?), reserve funds, and route the order to an exchange — all in under 500ms. This is the write-heavy transactional path where consistency is non-negotiable.

Consider:
- Order validation pipeline: (1) authenticate the user, (2) check buying power (cash balance + unsettled funds - pending orders), (3) check regulatory restrictions (trading halted? pattern day trader?), (4) reserve the estimated cost (for market orders, reserve slightly more than the current price to account for price movement between submission and execution).
- Fund reservation: buying power must be decremented atomically when an order is placed. If two buy orders arrive simultaneously for the same account, both cannot succeed if the combined cost exceeds the balance. This requires strong consistency — either database-level locking or serialized processing per account.
- Idempotency: the client may retry order submission on timeout. Each order carries a client-generated `idempotency_key`. The server returns the same order ID for duplicate submissions.
- Order state machine: `CREATED → VALIDATING → SUBMITTED → PENDING_EXCHANGE → PARTIALLY_FILLED → FILLED / CANCELLED / REJECTED`. State transitions are persisted as events (event sourcing) with the current state materialized for queries.
- Rate limiting: per-user order rate limits prevent runaway automated trading from retail accounts (e.g., max 100 orders/minute).

**Interviewer follow-up**: "A user has $10,000 in buying power. They submit two market buy orders simultaneously: 50 shares of AAPL at ~$200 ($10,000) and 20 shares of TSLA at ~$300 ($6,000). Both pass initial validation (each individually fits within $10,000). How do you prevent both from executing? What's the locking strategy?"

**Interviewer follow-up**: "A user places a market buy order for 100 shares of a low-volume penny stock. The current ask is $1.00, but only 10 shares are available at that price. The next 90 shares execute at $1.50-$5.00 (price slippage). The user expected to pay $100 but was charged $350. How does your system handle this?"

### 3. Order Routing and Exchange Integration

Think about: Your platform doesn't match orders internally (unless you're also a market maker) — you route orders to external exchanges and market makers. This is the slowest and least controllable part of the pipeline, with external dependencies that can fail, timeout, or return unexpected results.

Consider:
- Multi-exchange routing: route orders to the exchange/venue with the best available price (NBBO compliance). This is legally required for US equities.
- FIX protocol: exchanges communicate via the FIX (Financial Information Exchange) protocol — a standardized message format for order entry, execution reports, and cancellations.
- Execution reports (fills): the exchange sends back execution reports — partial fills (50 of 100 shares filled at $200.05), full fills, and rejections. Each fill creates a trade record.
- Timeout handling: if the exchange doesn't respond within 5 seconds, the order is in an ambiguous state. You can't retry (might create a duplicate order on the exchange). The reconciler process queries the exchange for the order's actual status.
- PFOF (Payment for Order Flow): some retail brokers route orders to market makers (Citadel, Virtu) who pay for the order flow. The routing decision balances execution quality (best price, speed of fill) against revenue (PFOF rebates).

**Interviewer follow-up**: "Your FIX connection to NYSE drops for 30 seconds. During this window, you had 500 pending orders. Some may have been filled on the exchange before the disconnect. When the connection restores, how do you reconcile your local order state with the exchange's state?"

**Interviewer follow-up**: "A user places a limit sell order for 100 shares of AAPL at $200.00. The exchange partially fills 60 shares at $200.00, then the price drops. The remaining 40 shares are still pending on the exchange. The user wants to cancel the remaining 40. Walk me through the cancel flow and the race condition if a fill arrives while the cancel is in transit."

### 4. Portfolio and Balance Management

Think about: The user's portfolio — their cash balance, stock positions, pending orders, and buying power — is the most critical data in the system. It must always be consistent: you can never show a user more buying power than they actually have, and you can never allow them to sell shares they don't own.

Consider:
- Account ledger: every financial event (deposit, withdrawal, order fill, dividend, settlement) creates an entry in the account ledger. The ledger is append-only and immutable. The current balance is derived by summing all ledger entries.
- Position tracking: for each (account, symbol) pair, maintain: quantity, average cost basis, unrealized P&L (computed from current market price). Positions change only when fills occur.
- Buying power calculation: `buying_power = cash_balance + unsettled_credits - unsettled_debits - reserved_for_pending_orders`. This is more complex than just "how much cash do you have" because of T+1 settlement.
- Settlement: when a trade executes on Tuesday, the cash doesn't actually move until Wednesday (T+1). Between T and T+1, the buyer's account shows "unsettled debit" and the seller's shows "unsettled credit." A settlement batch process runs daily to convert unsettled amounts into settled cash.
- Concurrency control: all balance modifications must be serialized per account. Use database row-level locking on the account row or process all operations for an account through a single-threaded actor/partition.

**Interviewer follow-up**: "A user has $5,000 cash. They buy 10 shares of AAPL at $200 ($2,000 debit). The trade settles tomorrow (T+1). Before settlement, they sell the 10 shares at $205 ($2,050 credit). They now have $5,000 cash + $2,050 unsettled credit - $2,000 unsettled debit = $5,050 buying power. But is this $5,050 actually available for a new purchase? What are the regulatory rules?"

**Interviewer follow-up**: "Your portfolio service stores positions in a database. A fill notification arrives: 'User X bought 100 shares of AAPL at $200.' Simultaneously, a market data update arrives showing AAPL at $201. The portfolio service must update position quantity AND recalculate unrealized P&L. How do you ensure the P&L shown to the user is consistent — not showing a quantity of 100 shares at the old P&L from before the fill?"

### 5. Order Book and Limit Order Management

Think about: Market orders execute immediately at the best available price. Limit orders, however, persist until the price reaches the target or the order expires. A user places a limit buy for AAPL at $195 when the current price is $200 — the order may sit for hours, days, or never execute. How do you monitor millions of outstanding limit orders against a continuous stream of price updates?

Consider:
- Outstanding limit order store: maintain all active limit orders in a data structure that can efficiently answer "which limit orders should trigger given the current price of symbol X?"
- Price-triggered matching: when a market data update shows AAPL's ask price dropped to $195 or below, find all limit buy orders for AAPL with a limit price ≥ $195 and route them to the exchange for execution.
- In-practice: most retail brokers don't do internal price matching — they send limit orders to the exchange, which manages the order book. The broker's job is to monitor fill/cancel reports from the exchange. But the broker still needs to track outstanding orders for: buying power reservation, user display, and GTC (good-till-cancelled) order management.
- Order expiry: day orders expire at market close (4 PM ET). GTC orders persist across days. Expired orders must be cancelled, and reserved funds released.
- After-hours trading: some brokers allow pre-market (4 AM - 9:30 AM) and after-hours (4 PM - 8 PM) trading with limit orders only. Market data during extended hours is thinner and more volatile.

**Interviewer follow-up**: "A user has 10,000 active GTC limit orders across 500 symbols (they're using an automated strategy). Each market data tick for any of those 500 symbols requires checking if any limit orders should trigger. At 500K ticks/second, how do you evaluate these efficiently?"

**Interviewer follow-up**: "It's 3:59:55 PM — 5 seconds before market close. 2 million day orders need to be cancelled. How do you batch-cancel these without overwhelming the exchange FIX connections? What happens if a fill arrives during the cancel window?"

### 6. Resilience, Reconciliation, and Audit Trail

Think about: A stock trading platform is a regulated financial system. Every order, fill, cancellation, and balance change must be logged with an immutable audit trail. The system must reconcile its state with external exchanges daily. And failures in the critical path (order routing, balance management) must be handled without financial loss.

Consider:
- Audit trail: every user action and system event is logged to an immutable append-only event store with timestamps, actor IDs, and before/after states. This log is legally required (SEC Rule 17a-4) and must be retained for 6+ years.
- Daily reconciliation: compare your internal state (orders, fills, positions) against exchange-provided daily trade reports. Discrepancies (breaks) are flagged and investigated. At Robinhood's scale, even 0.01% breaks across 15M orders/day is 1,500 discrepancies requiring resolution.
- Disaster recovery: the order processing pipeline must have hot standby replicas. If the primary fails, the standby takes over with zero data loss for committed orders. This requires synchronous replication for the order database.
- Circuit breakers: if the exchange connection becomes unreliable (high latency, intermittent failures), stop accepting new orders rather than allowing them to enter an ambiguous state. Show users a "trading temporarily unavailable" message.
- Corporate actions: stock splits, dividends, and mergers change position quantities and values. A 4:1 stock split means every user's position quantity must be multiplied by 4 and the cost basis divided by 4. This is a mass update across millions of accounts, executed overnight as a batch process.

**Interviewer follow-up**: "A 4:1 stock split for TSLA affects 2 million accounts on your platform. You need to update every affected position record: multiply quantity by 4, divide cost basis by 4. How do you execute this batch operation without locking the account table for the duration? What happens if a user places an order for TSLA during the split processing?"

**Interviewer follow-up**: "Your daily reconciliation reveals that your system shows a user bought 100 shares of AAPL, but the exchange report shows only 50 shares were filled. The other 50 were rejected (exchange-side) but the rejection message was lost due to a FIX connection drop. The user's account already shows 100 shares. How do you resolve this?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Read path vs. write path consistency models** — Market data distribution (the read path) can tolerate eventual consistency and staleness — a price that's 100ms stale is fine for display. Order processing and balance management (the write path) require strong consistency — you cannot allow overdrafts or phantom positions. This architectural split means you can scale the read path horizontally with replicas and caches, while the write path requires careful serialization per account. Mixing these consistency models is the core architectural decision.

2. **Event sourcing vs. state-based storage for order lifecycle** — Event sourcing (store every state transition as an immutable event) provides a complete audit trail required by regulations, enables replay for debugging, and naturally handles the order state machine. State-based storage (a single orders row with a status column) is simpler to query. The pragmatic answer for a trading platform: event-source all financial events (legally required), materialize current state into queryable views for the API and UI.

3. **Internal order matching vs. exchange-only routing** — Some platforms (Robinhood via Citadel, Virtu) route all orders to external market makers for execution. Others (Interactive Brokers) route to exchanges directly and can internalize crosses (matching a buy and sell for the same stock within the broker). Internal matching is more complex but can offer better price improvement. For most retail platforms, external routing is simpler and regulatory compliance is handled by the market maker.

4. **Per-account serialization vs. optimistic concurrency** — Serializing all operations per account (single-threaded actor or partitioned queue) eliminates race conditions on balance but limits throughput to one operation at a time per account. Optimistic concurrency (read-check-write with version numbers) allows parallel reads but retries on conflicts. For retail trading (a single user rarely submits multiple orders within milliseconds), serialization is simpler and the throughput is sufficient. For institutional trading (algorithmic order streams), optimistic concurrency may be necessary.

5. **Real-time portfolio valuation vs. on-demand computation** — Continuously recalculating every user's portfolio value as market prices change (500K ticks/second × 30M accounts with positions in those securities) is computationally prohibitive. On-demand computation (calculate P&L only when the user opens their portfolio screen) is cheaper but creates spiky load and slower page loads. The hybrid: pre-compute for active users (those with the app open) using streaming updates, compute on-demand for inactive users.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Separates market data distribution (read path, eventual consistency) from order processing (write path, strong consistency)
- [ ] Designs the market data fan-out architecture with multi-tier distribution and conflation strategy
- [ ] Models the order lifecycle as a state machine with explicit transitions, failure handling, and the concept of partial fills
- [ ] Addresses fund reservation and buying power with strong consistency guarantees (no overdrafts)
- [ ] Explains the T+1 settlement cycle and how unsettled funds affect buying power
- [ ] Handles the hot symbol problem (AAPL/TSLA during earnings) for both market data and order routing
- [ ] Designs exchange integration via FIX protocol with timeout handling and daily reconciliation
- [ ] Implements idempotent order submission to prevent duplicate orders on network retry
- [ ] Provides an audit trail strategy that meets regulatory requirements (immutable event log, long retention)
- [ ] Discusses failure modes: exchange disconnect, partial fills, lost execution reports, and the reconciliation process that catches discrepancies

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The fundamental architectural insight is the separation of the informational plane (market data) from the transactional plane (orders and balances) — they have radically different consistency, latency, and scaling requirements.** Market data is a massive fan-out problem: 500K ticks/second from exchanges must reach millions of subscribers with low latency. It's read-heavy, tolerates staleness (a price 100ms old is fine), and scales horizontally with pub/sub fan-out trees. Order processing is the opposite: write-heavy, requires strong consistency (no overdrafts), and must be serialized per account. Building a trading platform as a monolith that mixes these two planes will fail — the read path needs stateless fan-out servers, the write path needs stateful, serialized processing. This is CQRS (Command-Query Responsibility Segregation) applied to financial systems, and it's how every real trading platform is architected.
   - *Pattern Tags*: Scaling Reads, Dealing with Contention, [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication (read replicas vs. write primary)]]

2. **The order lifecycle is a saga — a multi-step distributed transaction where each step has a compensating action.** The order flow: (1) validate → (2) reserve funds → (3) route to exchange → (4) await fill → (5) update positions → (6) settle. If step 3 fails after step 2 succeeds, you must compensate by releasing the reserved funds. If step 4 times out, you don't know if the exchange executed the order — you can't release funds (might cause overdraft) or charge the user (might double-charge). The reconciler process resolves these ambiguous states by querying the exchange. This is the same saga pattern used in payment processing (Exercise 17) — but with the added complexity that you don't control the exchange's behavior. The key insight: every step that creates a financial obligation must have an explicit compensating action, and the system must be able to identify and resolve "stuck" orders in ambiguous states.
   - *Pattern Tags*: Multi-Step Processes, [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (saga pattern)]], [[../../part_1_foundations/03_databases/04_recovery/recovery|Recovery (compensating transactions)]]

3. **Market data fan-out is solved with a hierarchical pub/sub tree, not direct server-to-client distribution.** A single AAPL tick reaching 500K subscribers directly from one server would require 50MB of egress per tick. At 100 ticks/second for AAPL, that's 5GB/s — impossible for one server. The solution is a tree: the market data handler sends the tick to 20 regional distributors, each distributor sends to 50 edge WebSocket servers, each edge server sends to ~500 clients. Each server only does 20-50 sends per tick, which is manageable. Additionally, conflation at each tree level reduces redundant updates: if two AAPL ticks arrive within 100ms, the edge server sends only the latest value. This is the same architecture used by Bloomberg Terminal's data distribution, Reuters Elektron, and every professional market data system.
   - *Pattern Tags*: Scaling Reads, [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (pub/sub fan-out)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (WebSockets)]]

4. **Buying power is not just "cash balance" — it's a derived computation that accounts for unsettled trades, pending orders, and regulatory restrictions, and it must be computed atomically.** `buying_power = settled_cash + unsettled_credits - unsettled_debits - reserved_for_pending_orders - regulatory_holds`. In the US, securities settle T+1: if you sell AAPL on Monday, the $2,000 credit doesn't become settled cash until Tuesday. But you can usually use unsettled credits for new purchases (Regulation T allows this for long equity). However, if you buy with unsettled funds and then sell the new position before the original sale settles, you commit a "good faith violation" (3 in 12 months = account restriction). The buying power calculation must enforce these rules in real-time, atomically, before every order. This is why per-account serialization is critical — parallel buying power checks on the same account can both pass individually but overdraft when combined.
   - *Pattern Tags*: Dealing with Contention, [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (ACID for financial correctness)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (ledger design)]]

5. **Hot symbols (AAPL, TSLA, NVDA during earnings) create contention on both the read path and the write path — and require different mitigation strategies for each.** On the read path: a hot symbol has 500K subscribers receiving 100 ticks/second — solved by the hierarchical fan-out tree and conflation (collapse multiple ticks into one update per 100ms). On the write path: a hot symbol has 50K orders/second concentrated on accounts that hold that symbol — ordering, validation, and position updates contend on the same data. The write-path mitigation is partitioning the order pipeline by account (not by symbol), so hot-symbol orders are spread across all account partitions. The key insight: market data hotness (read) and order hotness (write) require different solutions because the bottleneck is different — egress bandwidth for reads, database contention for writes.
   - *Pattern Tags*: Dealing with Contention, Scaling Writes, [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning (account-level sharding)]]

6. **The daily reconciliation process is the last line of defense — and it catches discrepancies that no amount of real-time error handling can prevent.** Every night after market close, the platform downloads trade reports from every exchange and market maker, then compares them against internal records: (1) every fill in the exchange report must have a matching internal trade record, (2) every internal trade record must have a matching exchange fill, (3) position quantities and cash balances must match the clearinghouse's records. Breaks fall into categories: missing fills (exchange executed, broker didn't record — caused by dropped FIX messages), phantom fills (broker recorded, exchange didn't execute — caused by stale state), and quantity mismatches (partial fill amounts differ). Automated resolution handles ~95% of breaks (re-query exchange, apply missing fills). The remaining 5% require human review. At scale (15M orders/day), even a 0.001% break rate means 150 daily discrepancies — each representing real money in the wrong place.
   - *Pattern Tags*: Multi-Step Processes, [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing (reconciliation)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (event sourcing)]]

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]] — ACID guarantees for order placement and balance updates, saga pattern for multi-step order lifecycle
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — synchronous replication for order database (zero data loss), read replicas for portfolio queries
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — market data ingestion and fan-out, real-time portfolio valuation for active users
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — account-level partitioning for order processing, symbol-level partitioning for market data
  - [[../../part_1_foundations/03_databases/04_recovery/recovery|Recovery]] — WAL for order state durability, reconciler for resolving ambiguous order states
  - [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] — hot-symbol contention (multiple orders for AAPL competing for the same balance row), optimistic locking for order validation, lock-free market data fan-out
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — WebSocket for market data streaming, REST for order placement, FIX protocol for exchange communication
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — account ledger (strong consistency), position store, order event log
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — market data distribution bus, order event pipeline, settlement batch queue
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — market data price cache (latest quote per symbol), portfolio cache for active users
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — per-user order rate limits, API rate limits for automated trading clients
- **Related exercises**:
  - [[17_payment_processing|Design: Payment Processing System]] — same saga/compensation pattern for multi-step financial transactions, ledger design
  - [[19_ad_click_aggregator|Design: Ad Click Aggregator]] — similar high-throughput event ingestion and stream processing (market data as an event stream)
  - [[05_notification_system|Design: Notification System]] — push notification for order fills, price alerts
  - [[01_figma_multiplayer|Design: Figma Multiplayer]] — similar real-time pub/sub fan-out for market data (different domain, same pattern)
- **systems-forge modules**:
  - State machines — order lifecycle (pending → submitted → filled), account states
  - Priority queues / heaps — limit order book (sorted by price), best-bid/best-ask maintenance
  - Hash maps — account lookup, position lookup by (account, symbol), symbol-to-subscribers mapping
  - Queues — order processing queue, settlement batch queue
