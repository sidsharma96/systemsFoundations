# Design: Ticket Booking System

## Brief

Design the backend for a ticket booking platform — like Ticketmaster, StubHub, or Eventbrite — that lets users search for events, browse available seats, and purchase tickets. The system must handle the extreme concurrency of flash sales: when tickets for a Taylor Swift concert go on sale, 100,000+ users hit the same event page simultaneously, all competing for a limited inventory of seats.

## Before You Begin

Spend 5 minutes thinking about:
- When 100K users load the seat map for a 50,000-seat venue at the same time, should each user see real-time seat availability? What happens when 1,000 users all try to book the same seat simultaneously?
- What's the difference between a database lock on a seat row and a temporary "hold" on a seat? Why can't you use database locks for a ticket booking system where the user takes 5 minutes to enter payment details?
- How is a flash sale (100K users, 50K seats, all at once) architecturally different from steady-state ticket sales (100 users/hour over weeks)?
- At what point does the "right" solution become a product decision rather than a technical one? (Hint: virtual queues, lottery systems, staggered releases)
- Why do systems like Ticketmaster use separate infrastructure for event discovery (search, browse) and ticket purchase (checkout)?

## Requirements

### Functional Requirements
1. Users can search for events by name, artist, genre, date, location, and venue
2. Users can view a venue seat map with real-time seat availability (available, held, sold)
3. Users can select seats and hold them temporarily while completing checkout (hold duration: 5-10 minutes)
4. Users can complete the purchase (payment processing) within the hold window
5. Double-booking prevention: a seat is sold to exactly one user, even under extreme concurrent demand
6. For high-demand events, implement a virtual queue that meters users into the purchase flow
7. Users receive booking confirmation via email/SMS with a digital ticket (QR code or barcode)

### Non-Functional Requirements
- **Latency**: Search results in <200ms, seat map load in <500ms, checkout initiation in <1 second
- **Throughput**: Handle 100K+ concurrent users on a single event page during flash sales
- **Consistency**: Strong consistency for seat inventory — no double-booking, ever
- **Availability**: 99.95% uptime; during flash sales, graceful degradation (queue users rather than error)
- **Durability**: Zero loss of completed bookings
- **Scalability**: Support 500K events with 10M+ total seats across all events

### Out of Scope
- Ticket resale / secondary market
- Venue management and event creation
- Dynamic pricing / yield management algorithms
- Delivery of physical tickets
- Detailed seating preferences (accessibility, companion seats) — assume basic seat selection
- Artist/venue payout and revenue distribution

## Scale Parameters

- **Total events**: ~500K active events (concerts, sports, theater, conferences)
- **Total seats across all events**: ~10M (most events are small — 100-1,000 seats)
- **Daily ticket sales**: ~1M tickets/day
- **Peak ticket sales**: ~100K tickets/minute during major on-sales (Taylor Swift, Super Bowl)
- **Concurrent users during flash sale**: 100K-500K on a single event page
- **Seat holds per minute during flash sale**: ~50K holds/minute
- **Hold duration**: 5-10 minutes (configurable per event)
- **Hold-to-purchase conversion rate**: ~70% (30% of holds expire)
- **Search queries per day**: ~50M
- **Event page views per day**: ~100M
- **Unique monthly visitors**: ~80M

## Design Sections

### 1. Event Discovery and Search

Think about: Users discover events through search (artist name, genre, date) and browse (featured events, recommendations). This is a read-heavy, latency-sensitive path that serves 50M queries/day. The event catalog changes slowly (new events added daily, not per-second), so aggressive caching and indexing are appropriate.

Consider:
- Elasticsearch for full-text search: index events by name, artist, genre, venue, date, location (geo-point). Support fuzzy matching (typos), autocomplete, and faceted search (filter by city, date range, genre).
- CDN-cached event pages: the event detail page (description, venue info, pricing tiers) is mostly static. Cache it at the CDN edge with a 5-minute TTL. The dynamic element (seat availability) is loaded separately via an API call.
- Read replicas: serve search and browse queries from read replicas of the event database. The primary is reserved for writes (new events, updates).
- Personalization: rank search results by user location, past purchase history, and trending events. This is a lightweight re-ranking on top of Elasticsearch results — not a heavy ML model in the critical path.

**Interviewer follow-up**: "Taylor Swift announces a new tour. Within minutes, millions of users search for 'Taylor Swift tickets.' Your Elasticsearch cluster handles 50M queries/day normally, but this spike is 10x the normal load concentrated on one query. How do you handle this without degrading search performance for other events?"

**Interviewer follow-up**: "An event's details change — the artist adds a second show, or the venue changes. How quickly does this update propagate to users? Is it acceptable for CDN-cached pages to show stale information for 5 minutes?"

### 2. Seat Map and Inventory Model

Think about: The seat inventory for a venue is a fixed, structured data model — every seat has an ID, section, row, number, and a status (available, held, sold). The seat map is the most contended data structure in the system during a flash sale. How do you model it for both fast reads (display the map) and safe writes (book a seat)?

Consider:
- Seat inventory table: `(event_id, seat_id, section, row, number, status, hold_expires_at, holder_session_id, booking_id)`. One row per seat per event.
- Status transitions: `AVAILABLE → HELD → SOLD` (and `HELD → AVAILABLE` on hold expiry). The only valid transitions are: AVAILABLE → HELD (user selects seat), HELD → SOLD (user completes payment), HELD → AVAILABLE (hold expires or user releases).
- Seat map rendering: the full seat map for a 50,000-seat venue is loaded once (layout is static). Real-time availability is overlaid via a separate API call that returns a compact bitmap or diff: `{seat_id: status}` for all seats that have changed since the client's last fetch.
- Availability aggregation: for the event listing page, show aggregate availability ("Section A: 245 seats available") computed periodically (every 10 seconds), not the full per-seat map.

**Interviewer follow-up**: "A 50,000-seat venue has a flash sale. 100K users load the seat map simultaneously. If each user polls for real-time availability every 2 seconds, that's 50K requests/second to the seat inventory service. How do you serve this without overwhelming the database?"

**Interviewer follow-up**: "Two users both see seat A-101 as 'available' on their screen. Both click 'select' within 100ms of each other. Walk me through exactly what happens at the database level. How do you ensure only one succeeds?"

### 3. Seat Hold Mechanism

Think about: When a user selects a seat, it must be held (reserved) for them while they enter payment details — typically 5-10 minutes. This is NOT a database lock (database locks don't survive across HTTP requests and tie up database resources). You need an application-level hold with a TTL.

Consider:
- Hold implementation: transition the seat status from AVAILABLE to HELD with `hold_expires_at = now() + hold_duration` and `holder_session_id = user's session`. Use optimistic concurrency control (OCC): `UPDATE seats SET status = 'HELD', hold_expires_at = ... WHERE event_id = ? AND seat_id = ? AND status = 'AVAILABLE'`. If the affected row count is 0, the seat was already held/sold — return an error.
- Hold expiry: a background sweeper process runs every 30 seconds and releases expired holds: `UPDATE seats SET status = 'AVAILABLE', holder_session_id = NULL WHERE status = 'HELD' AND hold_expires_at < now()`. This is essential — without it, seats held by users who abandoned checkout would be locked forever.
- Hold extension: should users be able to extend their hold? (Generally no — it would let users "camp" on seats without purchasing.)
- Bulk holds: users often select multiple seats (e.g., 4 seats together). All seats in a group must be held atomically — either all are held or none are. Use a database transaction across all seats in the group.
- Hold count limits: limit each user to holding at most N seats across all active sessions to prevent hoarding (e.g., max 6 seats per user per event).

**Interviewer follow-up**: "Your hold sweeper runs every 30 seconds. A seat's hold expired 29 seconds ago but hasn't been released yet. During this 29-second window, is the seat shown as 'available' or 'held' to other users? What's the user experience impact?"

**Interviewer follow-up**: "A user holds 4 seats, enters payment info, and clicks 'pay.' The payment takes 8 seconds to process. Their hold expires at second 6 (they were slow). The payment succeeds, but the hold has already been released and one of the 4 seats was re-held by another user. How do you handle this race condition?"

### 4. Flash Sale and Virtual Queue

Think about: A regular event sells 100 tickets/hour over weeks. A flash sale sells 50,000 tickets in 5 minutes. The system architecture that handles steady-state sales gracefully will collapse under flash sale load. The mark of a staff-level answer is recognizing that the "great" solution to flash sales is not purely technical — it's also a product design decision.

Consider:
- Virtual queue: when concurrent demand exceeds a threshold, put users in a virtual waiting room. Assign each user a random queue position (not FIFO — FIFO rewards bots with fast connections). Admit users from the queue at a controlled rate (e.g., 1,000 users per minute into the purchase flow).
- Queue mechanics: user enters the queue → receives a queue position and estimated wait time → the system periodically admits batches → when admitted, the user has N minutes to complete checkout → if they don't, they're removed and their slot goes to the next user.
- Rate limiting the purchase flow: even with a queue, the purchase flow (hold seats → process payment → confirm) has a maximum sustainable throughput. If you can process 500 checkouts/second, admit 500 users/second from the queue.
- Bot prevention: CAPTCHAs, device fingerprinting, and behavioral analysis at queue entry to prevent automated scalpers from securing seats.
- Lottery system: for extreme demand (500K users, 50K seats), a lottery may be fairer than a queue. Users register interest during a window, then winners are randomly selected and given a purchase window.
- Staggered release: release seats in batches over time (e.g., 10K seats at 10 AM, 10K at 2 PM, 10K the next day) to spread load and give more users a fair chance.

**Interviewer follow-up**: "Your virtual queue assigns random positions. A user gets position 50,001 out of 50,000 seats. They wait 2 hours in the queue, are finally admitted, and discover all seats are sold. How do you minimize this frustration? Should you tell users their chances upfront?"

**Interviewer follow-up**: "A sophisticated bot network uses 10,000 residential IP addresses and passes your CAPTCHA. They enter the queue with 10,000 'users' and secure 10,000 seats. How do you detect and mitigate this? What signals distinguish 10,000 real users from 10,000 bot accounts?"

### 5. Checkout and Payment Integration

Think about: The checkout flow converts a held seat into a sold seat. It involves payment processing (an external dependency with its own latency and failure modes) and must complete within the hold window. The hold gives a natural timeout: if payment fails or takes too long, the hold expires and the seat goes back to the pool.

Consider:
- Checkout flow: (1) verify hold is still valid and not expired, (2) initiate payment (create a payment intent with amount = ticket price + fees), (3) process payment (call payment processor — this is the slowest step, 1-5 seconds), (4) on payment success, atomically transition seat from HELD to SOLD and record the booking, (5) send confirmation.
- Payment failure: if payment fails (card declined, insufficient funds), release the hold and show the user an error. They can retry with a different payment method within their hold window.
- Hold-payment race condition: the hold might expire while payment is processing. Option A: extend the hold during payment processing (prevents the race but requires coordination). Option B: after payment succeeds, verify the hold is still yours — if the seat was re-held by another user in the interim, refund the payment (compensating transaction).
- Idempotency: the checkout request carries an idempotency key. Retries don't create duplicate bookings or double-charge.
- Booking confirmation: after successful payment, generate a unique booking reference, create a digital ticket (QR code), and send confirmation via email/SMS asynchronously.

**Interviewer follow-up**: "The payment processor takes 8 seconds (unusually slow). The user's hold expires at second 6. The payment succeeds at second 8. The seat was released at second 6 and is now held by another user. What do you do? Refund the first user? Bump the second user?"

**Interviewer follow-up**: "Your payment processor has a 2% failure rate. During a flash sale with 50K checkouts, that's 1,000 failed payments. Each failed payment releases its held seats back to the pool. How do you efficiently re-offer these released seats to users who are still in the queue?"

### 6. Real-Time Seat Availability Updates

Think about: During a flash sale, seat availability changes rapidly — hundreds of seats per second transition from available to held to sold. Users looking at the seat map need to see these changes to avoid repeatedly selecting sold seats. But broadcasting every seat status change to 100K concurrent users is a massive fan-out problem.

Consider:
- Server-Sent Events (SSE) or WebSocket: push seat status changes to connected clients. Each client subscribes to a specific event's seat map updates.
- Change aggregation: don't push individual seat changes — batch changes over a short window (1-2 seconds) and push a diff: `{seats: [{id: "A-101", status: "held"}, {id: "A-102", status: "sold"}, ...]}`.
- Section-level granularity: for large venues, users view one section at a time. Only push updates for the section the user is currently viewing, not the entire venue.
- CDN/edge aggregation: use edge servers to aggregate and fan out updates. The seat inventory service publishes changes to a central channel; edge servers subscribe and broadcast to their connected clients.
- Fallback to polling: if the push infrastructure has issues, clients fall back to polling every 5 seconds. The API returns a compact availability bitmap with an ETag for conditional requests.

**Interviewer follow-up**: "100K users are viewing the seat map for a 50,000-seat venue. Seats are transitioning at 500 changes/second. Each change is pushed to 100K clients. That's 50M messages/second. How do you scale this? Is it feasible to push every change?"

**Interviewer follow-up**: "A user selects seat A-101. While they enter payment details, another user sees A-101 as 'held' (not available). But the hold expires 5 minutes later. How do you notify the second user that A-101 is available again? Push notification? Or does the user need to refresh?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Optimistic vs. pessimistic concurrency for seat booking** — Optimistic concurrency (attempt to hold, fail if already taken — `UPDATE WHERE status = 'AVAILABLE'`) works well when contention is moderate (most seats are not contested by multiple users simultaneously). Pessimistic concurrency (lock the seat row before showing it to the user) prevents contention but ties up database resources and doesn't scale for flash sales where thousands of users attempt the same seats. For ticket booking, optimistic concurrency wins — most seat selection conflicts are resolved by the user simply picking a different seat.

2. **Application-level holds vs. database-level locks** — Database locks (SELECT FOR UPDATE) are tempting because they're atomic and consistent. But they tie up database connections for the entire hold duration (5-10 minutes), which is unsustainable at scale (50K concurrent holds would require 50K persistent database connections). Application-level holds (a status column with an expiry timestamp, released by a background sweeper) decouple the hold duration from database connection lifetime. The trade-off: application-level holds require a sweeper process and have a small window where expired holds haven't been released yet.

3. **Virtual queue vs. first-come-first-served** — First-come-first-served (FCFS) is the simplest model: whoever clicks "buy" first gets the seat. But FCFS under extreme load means 100K simultaneous requests hitting the system, most of which fail. The system spends resources processing requests that can't succeed. A virtual queue meters demand: only admit as many users as the system can serve. The trade-off is added complexity and wait time for users, but dramatically better system stability and user experience (waiting in a queue is less frustrating than seeing error pages).

4. **Real-time seat map vs. approximate availability** — Showing every user a perfectly real-time seat map during a flash sale requires pushing hundreds of updates per second to 100K clients. Showing approximate availability ("Section A has ~200 seats available" with a 10-second refresh) is much cheaper and often sufficient — users don't need to see individual seat status changes until they're ready to select. The hybrid: show section-level approximate counts in the browse view, show real-time per-seat status only when the user zooms into a specific section.

5. **Lottery vs. queue for extreme demand** — A queue preserves a sense of fairness (everyone waits their turn) but doesn't help when there are 500K users and 50K seats — most queuers will wait for nothing. A lottery (register, random selection, purchase window for winners) is fairer in expectation and eliminates the infrastructure challenge of managing a 500K-person queue. The trade-off: lotteries require a registration window (users can't get instant gratification) and feel less "fair" to users who want to be rewarded for showing up first.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Separates event discovery (search, browse — read-heavy, cacheable) from ticket purchase (checkout — write-heavy, consistent)
- [ ] Models seat inventory with explicit status transitions (AVAILABLE → HELD → SOLD) and addresses the hold expiry mechanism
- [ ] Uses optimistic concurrency control for seat holding, not database-level locks
- [ ] Designs a background sweeper for expired hold cleanup with discussion of the race condition window
- [ ] Addresses the flash sale problem with a concrete mechanism (virtual queue, lottery, or rate limiting)
- [ ] Handles the hold-payment race condition (hold expires during payment processing)
- [ ] Designs real-time seat availability updates with an appropriate fan-out strategy
- [ ] Discusses bot prevention strategies for flash sales
- [ ] Provides realistic scale numbers and matches architecture to them (100K concurrent users, 50K seats)
- [ ] Recognizes that the "great" solution includes product design (queues, lotteries, staggered releases), not just engineering

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The fundamental challenge of ticket booking is not "how to sell tickets" — it's "how to manage contention on a finite, non-fungible inventory under extreme burst demand." Each seat is unique — it can't be replicated, sharded, or cached.** Unlike e-commerce (where you can add more inventory), a venue has exactly 50,000 seats and no more. Unlike digital goods (where selling the same "item" to two users is fine), selling the same seat to two users is a business-critical failure. This means the seat inventory must use strong consistency for writes, and the system must degrade gracefully when demand exceeds supply — which during flash sales is always. The architectural insight is that you separate the contention point (seat inventory writes) from everything else (search, browsing, seat map display) and protect the contention point with admission control (virtual queues).
   - *Pattern Tags*: Dealing with Contention, [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (optimistic concurrency)]], Scaling Writes

2. **Application-level holds with TTL solve the "shopping cart" problem without tying up database resources.** A user selects seats and spends 5 minutes entering payment info. During this time, those seats must not be available to other users. Database-level locks (SELECT FOR UPDATE) would hold a database connection and transaction open for 5 minutes per user — at 50K concurrent holds during a flash sale, you'd need 50K database connections, which exceeds any reasonable connection pool. Instead, the seat status column is updated to HELD with a `hold_expires_at` timestamp. A background sweeper process runs every 30 seconds and sets expired holds back to AVAILABLE. The hold is an optimistic reservation: the user gets exclusive access, but the system doesn't hold any database resources during the hold period. This is the same pattern Amazon uses for shopping cart reservations.
   - *Pattern Tags*: Dealing with Contention, [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (optimistic locking)]], [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency (lock-free design)]]

3. **The mark of a staff engineer is recognizing that the "great" solution to flash sales isn't purely technical — it's also about product design.** Three approaches, each with trade-offs: (a) **Virtual queue**: meter users into the purchase flow at a rate the system can handle (e.g., 1,000 users/minute). Users wait in a random-position queue. Pro: system never overloads. Con: users wait 30-60 minutes, and many wait for nothing (seats sell out before their turn). (b) **Lottery**: users register during a window, winners are randomly selected and given a purchase window. Pro: fairest, eliminates infrastructure challenge. Con: no instant gratification, requires a multi-phase process. (c) **Staggered release**: release seats in batches over hours or days. Pro: spreads load, gives more users a chance. Con: fans who can't participate in the first batch feel disadvantaged. Ticketmaster uses all three depending on the event. The pure engineering answer (just handle 100K concurrent requests with enough servers) misses the point: even if your system can handle the load, the user experience of 80% of users failing to get seats is terrible.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (admission control)]], Dealing with Contention, Scaling Writes

4. **Optimistic concurrency control (OCC) via conditional updates is the right concurrency strategy for seat booking — not distributed locks.** The booking operation is: `UPDATE seats SET status = 'HELD', holder = ?, hold_expires_at = ? WHERE event_id = ? AND seat_id = ? AND status = 'AVAILABLE'`. If the `affected_rows` count is 0, the seat is no longer available — the user picks a different seat. This is a compare-and-swap at the database level: the WHERE clause acts as the "expected current value" check. It's lockless (no SELECT FOR UPDATE), fast (single SQL statement), and handles concurrent requests gracefully — the database's own row-level locking ensures exactly one UPDATE succeeds per seat. For bulk holds (4 seats together), wrap the UPDATEs in a transaction — if any seat fails, roll back all. OCC works well here because conflicts are resolved quickly (user picks another seat) and the contention window is small (milliseconds for the UPDATE, not minutes for a hold).
   - *Pattern Tags*: Dealing with Contention, [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (compare-and-swap)]], [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency (optimistic locking)]]

5. **The hold-payment race condition is the trickiest edge case, and the right solution depends on whether you prioritize the user who held or the system's simplicity.** Scenario: user holds seat A-101, enters payment, hold expires at T=5min, payment succeeds at T=6min. Between T=5 and T=6, another user grabbed the seat. Option A (hold extension): extend the hold when payment processing starts. This prevents the race but requires coordination between the checkout service and the hold sweeper. Option B (compensating transaction): if payment succeeds but the hold is gone, refund the payment and show the user an error. This is simpler but creates a bad user experience. Option C (pre-authorize): authorize the payment before the hold expires (takes 1-2 seconds), then capture after confirming the hold is still valid. This narrows the race window to milliseconds. The production answer at Ticketmaster: hold extension (option A) with a generous buffer — when payment processing starts, the hold is extended by an additional 2 minutes. If payment still hasn't completed after the extension, release the hold and cancel the payment.
   - *Pattern Tags*: Multi-Step Processes, [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions (compensating transactions)]], Dealing with Contention

6. **Event search and ticket purchase should be on completely separate infrastructure — and during flash sales, the search/browse path should be served entirely from cache/CDN while the purchase path gets dedicated database resources.** During a Taylor Swift on-sale, the event page doesn't change (same venue, same artist, same pricing tiers). But 100K users hitting the event page generate massive read load. The solution: cache the event page at the CDN edge (full page cache, 5-minute TTL), serve seat availability from a read replica with a 5-10 second lag, and reserve the primary database entirely for seat holds and purchases. This is a classic read/write split taken to the extreme: during a flash sale, the read path is 100% cache-served, and all database capacity goes to the write path (the contention point). Search queries for non-flash-sale events continue to hit Elasticsearch as normal — the flash sale doesn't degrade the search experience for users looking at other events.
   - *Pattern Tags*: Scaling Reads, [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (CDN, read replicas)]], [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDN (edge caching)]]

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]] — optimistic concurrency control for seat booking, atomicity for bulk holds, compensating transactions for failed payments
  - [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] — contention management, optimistic vs. pessimistic locking, lock-free hold mechanism
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — event-level partitioning for seat inventory, isolating flash sale events from steady-state traffic
  - [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] — Elasticsearch for event search, seat inventory indexes for fast availability queries
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — CDN-cached event pages, seat availability cache (read replicas), search result cache
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — seat inventory (strong consistency), event catalog (read replicas), booking records
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — virtual queue admission control, per-user hold limits, bot prevention rate limits
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — SSE/WebSocket for real-time seat updates, REST for search and checkout
  - [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDN]] — edge-cached event pages, static seat map layouts
- **Related exercises**:
  - [[17_payment_processing|Design: Payment Processing System]] — payment integration for checkout, idempotency, hold-payment coordination
  - [[20_stock_trading_platform|Design: Stock Trading Platform]] — similar inventory contention problem (seats ↔ shares), optimistic concurrency
  - [[18_ride_matching|Design: Ride-Matching System]] — similar real-time matching under contention (drivers ↔ seats), state machine lifecycle
  - [[04_twitter_timeline|Design: Twitter Timeline]] — similar fan-out problem for real-time seat availability updates
- **systems-forge modules**:
  - Hash maps — seat inventory lookup by (event_id, seat_id), session-to-hold mapping
  - Bitmaps — compact representation of seat availability (1 bit per seat: 0 = available, 1 = taken)
  - Queues — virtual waiting room queue, expired hold cleanup queue
  - State machines — seat lifecycle (available → held → sold), checkout flow state machine
