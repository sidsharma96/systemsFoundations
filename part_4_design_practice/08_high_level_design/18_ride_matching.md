# Design: Ride-Matching System

## Brief

Design the real-time ride-matching and dispatch system for a ride-hailing platform like Uber, Lyft, or Grab. The system matches riders requesting trips with available drivers nearby, considering location, ETA, driver preferences, surge pricing, and ride pooling. Focus on the critical path from "rider requests a ride" to "driver is assigned and en route."

## Before You Begin

Spend 5 minutes thinking about:
- How do you efficiently find the nearest available drivers when millions of drivers are moving simultaneously?
- What happens when two riders request a ride at the same time and the best driver is the same for both? How do you avoid double-dispatch?
- Should you always assign the nearest driver, or is there a better global optimization?
- How does surge pricing interact with matching? Does higher price mean faster match?
- What makes ride pooling (shared rides) fundamentally harder than single-rider matching?

## Requirements

### Functional Requirements
1. Riders can request a ride specifying pickup location, destination, and ride type (economy, premium, XL, pool)
2. The system matches riders with available drivers in real-time, targeting match within 10 seconds
3. Drivers receive dispatch notifications with rider details; they can accept or decline within a timeout
4. If a driver declines or times out, the system cascades to the next best driver
5. Dynamic pricing (surge) adjusts fares based on real-time supply-demand imbalance per zone
6. Ride pooling matches multiple riders heading in similar directions into one vehicle
7. ETA estimation for driver arrival at pickup and trip duration to destination
8. Drivers and riders can cancel; the system re-matches the affected party

### Non-Functional Requirements
- **Latency**: Rider receives a match within 10 seconds in normal conditions, 30 seconds during high demand
- **Throughput**: Handle 300K+ concurrent ride requests globally at peak
- **Availability**: 99.99% uptime for the matching service (revenue-critical path)
- **Consistency**: No double-dispatch — a driver must never be assigned to two riders simultaneously
- **Freshness**: Driver location data no more than 4 seconds stale at matching time

### Out of Scope
- Payment processing and fare calculation (see [[17_payment_processing]])
- Driver onboarding and background checks
- Navigation and turn-by-turn routing
- Rider/driver rating system
- Customer support and dispute resolution

## Scale Parameters

- **Trips per day**: ~25M globally (Uber scale)
- **Concurrent active drivers**: ~5M at peak
- **Concurrent ride requests**: ~300K at peak
- **Driver location updates**: ~5M drivers × 1 update/4 seconds = ~1.25M location events/sec
- **Matches per second**: ~300 at peak per city, ~10K globally
- **Cities served**: ~10,000
- **Average match time**: ~5 seconds (95th percentile < 15 seconds)
- **Driver acceptance rate**: ~80% on first dispatch
- **Surge zones computed**: ~500K H3 cells globally, recalculated every 1-2 minutes
- **Ride pool match candidates evaluated per request**: ~50-200

## Design Sections

### 1. Location Tracking and Spatial Indexing

Think about: 5 million drivers are moving simultaneously, each sending GPS coordinates every 3-4 seconds. You need to answer the query "find available drivers within 3 km of this pickup point" in under 100ms. How do you index and query this continuously shifting spatial dataset?

Consider:
- Driver location ingestion pipeline: mobile app → location service → spatial index. What happens when a driver's GPS is jittery or offline?
- Geospatial indexing options: geohash (string prefix matching), Uber H3 (hexagonal grid), Google S2 (spherical cells), R-tree (in-memory spatial tree), PostGIS (database-level spatial queries)
- Update frequency vs. staleness: drivers send updates every 3-4 seconds, but network delays can make data 5-10 seconds stale. How does staleness affect matching quality?
- Index partitioning: do you partition spatially (by city/region) or globally? How do you handle drivers near city/region boundaries?

**Interviewer follow-up**: "You're using a geospatial index that requires updates for every driver location change — 1.25M updates per second globally. How do you keep the index fresh without the write load becoming the bottleneck? Can you use an eventually consistent index, or does matching require strong consistency?"

**Interviewer follow-up**: "A driver is at the boundary between two spatial cells (e.g., two H3 hexagons or two geohash prefixes). A rider on the other side of the boundary requests a ride. How does your spatial query avoid missing this driver?"

### 2. Matching Algorithm

Think about: The simplest approach — assign the nearest available driver — is suboptimal. If two riders request rides simultaneously and the nearest driver is the same for both, a greedy assignment leaves one rider waiting much longer. How do you balance individual rider wait time against globally efficient matching?

Consider:
- Greedy nearest-driver: simple, fast, locally optimal, but globally suboptimal. Each match is independent.
- Batch matching: collect ride requests over a short window (2-5 seconds), then solve the assignment problem for the batch. Minimizes total wait time across all riders in the window.
- Scoring function: distance is not the only factor. Include driver rating, vehicle type match, driver heading (already driving toward the rider?), estimated pickup time (accounts for traffic), driver preferences (airport queue, high-demand areas).
- Ride type routing: UberX, XL, Black, Comfort each have different vehicle requirements. How do you filter candidates before scoring?
- Cold start: what happens in a new city with few drivers? How does the algorithm degrade gracefully?

**Interviewer follow-up**: "You're using batch matching with a 3-second window. During that window, 50 ride requests and 80 available drivers accumulate in one city zone. This is a bipartite matching problem. How do you solve it in under 100ms? Can you use the Hungarian algorithm at this scale, or do you need an approximation?"

**Interviewer follow-up**: "A rider requests an UberX, but the nearest UberX driver is 12 minutes away. An UberXL driver is 3 minutes away. Should you offer the rider an UberXL at UberX price? How does your system handle cross-category matching?"

### 3. Supply-Demand Balancing and Dynamic Pricing

Think about: At 2 AM on a Saturday, 500 people in downtown leave bars and request rides simultaneously. Only 50 drivers are nearby. Surge pricing is the economic mechanism to balance supply and demand, but it must be computed in near real-time per geographic zone.

Consider:
- Surge computation: demand (ride requests per zone per time window) vs. supply (available drivers per zone). Surge multiplier = f(demand/supply ratio). How frequently do you recompute?
- Zone granularity: too large (city-wide surge) is unfair to riders in low-demand neighborhoods. Too small (block-level surge) creates jarring price differences across streets. What's the right granularity?
- Demand forecasting: use historical data (events, weather, time-of-day patterns) to predict demand before it materializes. Pre-position drivers in anticipated high-demand areas.
- Supply repositioning: show drivers heatmaps of high-demand zones, offer incentives to relocate. How do you avoid all drivers chasing the same hotspot?
- Price elasticity: higher prices reduce demand (some riders wait or take transit) and increase supply (more drivers come online). The surge multiplier should converge to market-clearing price.

**Interviewer follow-up**: "A major concert ends at 10 PM. You predict a demand spike in the concert venue area. But the concert runs 30 minutes late. Your surge pricing already kicked in based on the prediction, but riders haven't appeared yet — drivers are sitting idle at 2.5x surge. How do you handle prediction errors?"

**Interviewer follow-up**: "Two adjacent surge zones have 1.0x and 2.5x multipliers. A rider standing at the boundary sees 2.5x, walks 50 meters, and sees 1.0x. How do you smooth pricing boundaries to avoid this jarring experience?"

### 4. Dispatch and Acceptance Flow

Think about: After the matching algorithm selects a driver, the system must dispatch the request to the driver, handle their response, and manage the cascading fallback if they decline. This is a state machine with strict timing constraints and concurrency hazards.

Consider:
- Dispatch notification: push notification with rider details, pickup location, ETA. The driver has 10-15 seconds to accept.
- Acceptance timeout: if the driver doesn't respond, cascade to the next best driver. How many cascade levels before you tell the rider "no drivers available"?
- Double-dispatch prevention: while Driver A is considering the request, another matching cycle must NOT assign Driver A to a different rider. How do you lock driver availability?
- Rider cancellation during dispatch: the rider cancels while a driver is reviewing the request. How do you handle the race condition?
- ETA computation: must account for real-time traffic, road closures, one-way streets. Pre-compute ETAs for candidate drivers or compute on-demand during matching?

**Interviewer follow-up**: "Driver A receives a dispatch, but their phone loses connectivity for 8 seconds. From the system's perspective, the driver hasn't responded. You cascade to Driver B, who accepts. Then Driver A's phone reconnects and they accept too. Now two drivers think they're assigned. How do you resolve this?"

**Interviewer follow-up**: "Your acceptance timeout is 15 seconds. If the first driver declines at second 14, you cascade to the second driver. The rider has now waited 14 seconds plus matching time. After 3 cascades, the rider has waited over a minute. How do you set timeouts to balance driver decision time vs. rider patience?"

### 5. Ride Pooling / Shared Rides

Think about: Ride pooling (UberPool, Lyft Shared) adds a combinatorial dimension: you must match a rider not just to a driver, but to an existing ride that's heading in a compatible direction. Detour for existing passengers must be minimal.

Consider:
- Detour constraint: adding a pool rider can increase existing passengers' trip time by at most X% (typically 25-40%). How do you compute detour efficiently?
- Rider-to-pool assignment: for each incoming rider, evaluate all active pool rides in the area. Score by detour penalty, route compatibility, pickup/dropoff ordering.
- Pickup/dropoff sequencing: with 2-3 riders in a pool, the optimal stop ordering is a variant of the traveling salesman problem. At what pool size does exact optimization become infeasible?
- Real-time re-optimization: as pool riders are added or dropped off, re-optimize the remaining route. A rider added midway may change the optimal dropoff order.
- Pricing for pools: riders pay less, but the driver earns more (sum of pool fares > single fare). How does surge interact with pool pricing?

**Interviewer follow-up**: "A pool ride has Passenger A heading north. Rider B requests a pool heading east. The detour to pick up and drop off B adds 8 minutes to A's trip (35% increase). Your threshold is 25%. Do you reject the match? What if no other pool is available — should you start a new pool vehicle for B?"

**Interviewer follow-up**: "Three riders are pooled. Rider 1's optimal dropoff is first, but picking up Rider 3 first and then dropping off in the order 3 → 1 → 2 minimizes total trip time. How do you balance individual fairness (Rider 1 was there first) vs. system efficiency?"

### 6. Reliability and Consistency

Think about: The ride-matching system is the revenue-critical path. A bug that double-dispatches drivers or loses ride requests directly costs money and trust. How do you design for correctness under concurrent load and partial failures?

Consider:
- Ride lifecycle state machine: `REQUESTED → MATCHING → DISPATCHED → ACCEPTED → DRIVER_EN_ROUTE → ARRIVED → IN_PROGRESS → COMPLETED / CANCELLED`. Each transition has preconditions and side effects.
- Double-dispatch prevention: use optimistic locking or a distributed lock on driver_id during the dispatch window. What's the lock TTL? What happens if the lock holder crashes?
- GPS drift and loss: a driver's location jumps 500 meters due to GPS drift, or stops updating entirely (tunnel, dead battery). How do you detect and handle stale/invalid locations?
- Driver app crash: the driver's app crashes mid-ride. The rider sees "driver en route" but the driver isn't navigating. How does the system detect this and recover?
- Idempotency: a rider's app retries the ride request due to network timeout. How do you prevent creating two ride requests?

**Interviewer follow-up**: "Your matching service runs on 10 instances behind a load balancer. Two instances simultaneously try to match two different riders to the same driver. How do you ensure only one succeeds? What's the coordination mechanism?"

**Interviewer follow-up**: "A driver's GPS shows them at the pickup location, but the rider says the driver isn't there. The GPS is wrong (urban canyon, multi-level parking). How does your system handle location inaccuracy for critical state transitions like 'driver arrived'?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Nearest driver vs. globally optimal matching** — Greedy nearest-driver assignment is simple, fast (O(1) per request), and easy to explain to users. But it's globally suboptimal: assigning Driver A to Rider 1 (2 min away) might leave Rider 2 waiting 15 minutes when Driver A was 3 min from Rider 2 and Driver B was 4 min from Rider 1. Batch matching (collecting requests over a short window and solving the assignment problem) produces better global outcomes but adds latency (the batching window) and computational complexity. Uber's DISCO system uses a hybrid: greedy for low-demand periods, batch optimization when supply is constrained.

2. **Real-time matching vs. batched matching windows** — Matching immediately on request minimizes individual rider wait time when supply is abundant. Batching over 2-5 second windows enables global optimization but adds guaranteed latency. The batch window duration is a tuning parameter: too short and you rarely have enough requests to optimize; too long and riders perceive the system as slow. Most platforms dynamically adjust the batch window based on current supply-demand ratio.

3. **Precision vs. latency in ETA calculation** — A precise ETA requires real-time traffic data, road graph traversal, and turn-by-turn routing — expensive computation (50-200ms per route). A rough ETA uses straight-line distance with a city-specific multiplier — fast (< 1ms) but inaccurate. For matching (evaluating 50-200 candidate drivers), you need fast ETAs. For the final match (showing the rider "driver arrives in 7 minutes"), you need precision. The two-pass approach: rough ETA for candidate filtering, precise ETA for the top 5-10 candidates.

4. **Driver autonomy vs. platform-controlled dispatch** — Some platforms let drivers see the rider's destination before accepting (more autonomy, but drivers cherry-pick profitable rides, leaving short/unprofitable trips underserved). Others hide the destination until acceptance (platform control, better coverage, but drivers feel less agency). Uber experimented with both: showing destinations increased driver satisfaction but created service gaps in certain areas. The trade-off is marketplace fairness vs. driver retention.

5. **Surge pricing: market efficiency vs. user experience** — Economically, surge pricing is optimal: it clears the market, incentivizes supply, and rations demand. But riders perceive it as exploitative, especially during emergencies. Capping surge (e.g., max 3x) sacrifices efficiency for goodwill. Smooth, predictable surge (gradual ramps, no sudden spikes) is better UX but responds slower to demand shocks. Lyft's approach of showing "no surge, but longer wait" as an alternative reframes the trade-off for the rider.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs a spatial indexing strategy for driver locations with specific index choice (H3, geohash, S2) and justification
- [ ] Explains the matching algorithm beyond "find the nearest driver" — addresses global optimization vs. greedy trade-offs
- [ ] Handles the dispatch flow as a state machine with explicit concurrency controls (double-dispatch prevention)
- [ ] Designs surge pricing with zone granularity, computation frequency, and smoothing strategies
- [ ] Addresses ride pooling with detour constraints, route compatibility scoring, and pickup/dropoff ordering
- [ ] Discusses ETA computation trade-offs (fast approximate vs. slow precise) and when to use each
- [ ] Handles failure modes: driver app crash, GPS drift, network loss during dispatch, rider cancellation races
- [ ] Provides realistic scale numbers and matches architecture to them (1.25M location updates/sec, 300K concurrent requests)
- [ ] Considers supply repositioning and demand prediction as proactive mechanisms, not just reactive matching
- [ ] Demonstrates awareness of the marketplace dynamics: driver incentives, rider experience, and how engineering decisions affect both sides

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Uber's H3 hexagonal grid system is the foundation of modern ride-hailing spatial operations — and the choice of hexagons over squares is deliberate and critical.** H3 divides the Earth's surface into a hierarchy of hexagonal cells across 16 resolutions: from ~4.3M km² (resolution 0) to ~0.9 m² (resolution 15). Common resolutions are res 7 (~5.16 km²) for city-level supply-demand zones, res 9 (~0.11 km²) for pickup matching areas, and res 12 (~0.0003 km²) for precise location indexing. A GPS coordinate converts to an H3 cell index (a 64-bit integer), which turns spatial operations into simple relational database operations — equality checks, JOINs, and GROUP BYs on cell IDs instead of expensive geometric computations. H3 powers dynamic pricing (surge multiplier per cell), demand prediction (forecast requests per cell per time bucket), driver matching (find drivers in the same cell plus its 6 neighbors via `k_ring`), and supply heatmaps. Why hexagons over squares? All 6 neighbors of a hexagon are equidistant from the center cell — squares have diagonal neighbors at √2 distance, which creates inconsistent radius searches. Hexagons better approximate circles (critical for "find drivers within 2 km"), exhibit less distortion at varying latitudes than rectangular grids, and have superior clustering properties for density analysis. Google S2 (spherical geometry cells) is the main alternative, used at Lyft and Google Maps, but H3's hexagonal uniformity wins for ride-hailing's core spatial operations.
   - *Pattern Tags*: Scaling Reads, [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning (spatial partitioning)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (geospatial indexing)]]

2. **Uber's DISCO (Dispatch Optimization) system uses a hybrid greedy-plus-batch matching strategy, not pure nearest-driver assignment.** In low-demand periods (supply >> demand), DISCO uses greedy matching — the nearest available driver is assigned immediately because there's no contention. In high-demand periods (supply ≈ demand or supply < demand), DISCO batches ride requests over a short window (2-5 seconds) and solves a bipartite matching optimization: minimize the total estimated pickup time across all rider-driver pairs in the batch. This is modeled as a minimum-cost bipartite matching problem, solved with approximation algorithms (the Hungarian algorithm is O(n³), too slow for 50+ pairs; auction-based algorithms and greedy heuristics with local improvements scale better). The dynamic switching between greedy and batch modes is controlled by a real-time supply-demand ratio per H3 zone. This hybrid approach gives the best of both worlds: instant matches when drivers are plentiful, optimized matches when every driver counts.
   - *Pattern Tags*: Scaling Reads, Real-time Updates, [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency (concurrent matching)]]

3. **The dispatch flow is a distributed state machine with the hardest problem being double-dispatch prevention under concurrent load.** When the matching algorithm selects Driver A for Rider 1, it must atomically mark Driver A as "unavailable" so that a parallel matching cycle doesn't assign Driver A to Rider 2. This requires a distributed lock or compare-and-swap on the driver's availability status. Uber uses an optimistic concurrency approach: the matching service reads the driver's status, computes the match, then attempts to write "DISPATCHED" with a version check. If another instance already claimed the driver, the write fails and the system retries with the next-best driver. The lock TTL must be short (15-20 seconds — the acceptance window) but must survive the dispatch-accept roundtrip. If the driver's app crashes and never responds, the lock must expire and release the driver back to the available pool. This is the same pattern as inventory reservation in e-commerce — hold stock temporarily during checkout, release if the transaction doesn't complete.
   - *Pattern Tags*: [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency (distributed locking)]], [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus|Consensus (compare-and-swap)]], Dealing with Contention

4. **Location data is a high-throughput stream processing problem, not a database problem.** At 1.25M location updates per second, writing every update to a traditional database is infeasible. Instead, driver locations flow through a stream processing pipeline: mobile app → message queue (Kafka) → stream processor (Flink/Samza) → in-memory spatial index. The spatial index is an in-memory data structure (sharded by city or H3 resolution-4 cell) that the matching service queries directly. Persistence is secondary — the spatial index is rebuilt from the stream on restart. Location history is written to a time-series store (for ETA model training and analytics) asynchronously, not on the critical matching path. The key insight is separation of the hot path (real-time matching queries against in-memory index) from the cold path (historical location storage for analytics).
   - *Pattern Tags*: Real-time Updates, [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (location pipeline)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (high-throughput ingestion)]]

5. **Ride pooling is computationally a different class of problem from single-rider matching — it's a variant of the dial-a-ride problem (DARP), which is NP-hard.** Single-rider matching is bipartite matching (riders to drivers). Pool matching requires evaluating: for each incoming rider, which existing pool rides are compatible (heading in a similar direction), what detour would adding this rider impose on current passengers (must stay under 25-40% threshold), and what is the optimal pickup/dropoff sequence for all passengers (a mini-TSP per vehicle). With 2-3 passengers, exact enumeration of stop orderings is feasible (3! = 6 permutations). At 4+ passengers, heuristic search is necessary. Uber and Lyft use insertion heuristics: for each candidate pool, try inserting the new rider's pickup and dropoff at every position in the current route, compute detour, and keep the best insertion. This is O(n²) per candidate pool, multiplied by the number of candidate pools (~50-200), all within a 100ms budget.
   - *Pattern Tags*: Scaling Reads, [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning (route segmentation)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (ETA cache)]]

6. **Surge pricing is not just a price — it's a real-time feedback control system that shapes both supply and demand.** DiDi and Uber model surge as a control loop: measure supply-demand imbalance per H3 cell every 1-2 minutes, compute a surge multiplier, publish the price, observe the response (riders cancel or wait, drivers reposition toward high-surge zones), and re-measure. The multiplier has two effects: it suppresses demand (price-elastic riders choose alternatives) and attracts supply (drivers earn more, so they drive toward surging areas or come online). The system must dampen oscillation — if surge drops too fast when supply arrives, drivers leave, demand rebounds, and surge spikes again. Exponential smoothing and minimum surge duration (e.g., surge stays for at least 5 minutes even if supply catches up) prevent this. Demand prediction using ML models (trained on historical data: time-of-day, weather, events, holidays) allows pre-surge — gently raising prices before the demand spike materializes, giving drivers time to reposition.
   - *Pattern Tags*: Real-time Updates, [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (real-time aggregation)]], [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (demand throttling)]]

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — spatial partitioning (H3/S2 cells), city-level sharding of matching services
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — real-time location event processing, surge computation as windowed aggregation
  - [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] — event ordering for dispatch state machine, handling out-of-order location updates
  - [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] — double-dispatch prevention, concurrent matching instances, optimistic locking
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — geospatial queries, driver location index, ride state store
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — location event stream (Kafka), dispatch event pipeline
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — driver location cache, ETA cache, surge multiplier cache
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — dispatch rate control, API rate limiting for rider/driver apps
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — rider request API, driver dispatch API, location streaming API
- **Related exercises**:
  - [[17_payment_processing|Design: Payment Processing System]] — ride fare settlement and payment capture after trip completion
  - [[05_notification_system|Design: Notification System]] — driver dispatch notifications, rider status updates
  - [[06_social_graph_service|Design: Social Graph Service]] — similar graph matching and relationship traversal problems
- **systems-forge modules**:
  - Priority queues / heaps — ranking candidate drivers by score during matching
  - Spatial data structures — R-trees, k-d trees, hexagonal grids for geospatial indexing
  - Hash maps — driver availability registry, ride state lookup, H3 cell index
  - State machines — ride lifecycle management (requested → matched → in-progress → completed)
