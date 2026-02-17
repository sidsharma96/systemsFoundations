# Design: Content Delivery Network

## Brief

Design a CDN — like Cloudflare, Akamai, or Fastly — that caches and serves content from edge locations worldwide. The system must handle static assets (images, JS/CSS, videos), dynamic content acceleration, cache invalidation, TLS termination, DDoS protection, and geographic routing. The core challenge: serve content from the nearest edge location with sub-50ms latency while keeping the cache consistent with the origin server, across hundreds of Points of Presence (PoPs) worldwide.

## Before You Begin

Spend 5 minutes thinking about:
- What's the difference between a CDN cache and an application cache (like Redis)? Why do you need edge locations?
- How does a CDN know which edge location to route a user to? (DNS-based vs. anycast)
- What makes cache invalidation "the hardest problem in computer science"? Why is it harder at CDN scale?
- How does a CDN handle content that changes frequently (API responses, personalized pages) vs. rarely (static assets)?
- What's "origin shielding" and why is it important?

## Requirements

### Functional Requirements
1. Cache and serve static content (images, CSS, JS, fonts, video segments) from edge locations
2. Geographic routing: route users to the nearest edge location
3. Cache invalidation: purge cached content within 5 seconds globally on demand
4. TLS termination at the edge (HTTPS from user to edge, configurable origin connection)
5. Origin shielding: collapse requests to the origin through a shield tier to reduce origin load
6. Custom cache rules: per-path TTLs, cache key customization, query string handling
7. Video delivery: HLS/DASH segment caching with manifest awareness
8. Analytics: per-URL hit/miss ratios, bandwidth by region, latency distributions

### Non-Functional Requirements
- **Latency**: <50ms TTFB for cache hits (user to edge), <200ms for cache misses (user → edge → origin → edge → user)
- **Availability**: 99.99% uptime (CDN is the front door for millions of websites)
- **Throughput**: 100+ Tbps aggregate bandwidth capacity
- **Cache hit ratio**: >95% for static content at steady state
- **Purge latency**: Global purge completes in <5 seconds across all PoPs
- **Scalability**: Serve millions of domains, billions of unique URLs

### Out of Scope
- Edge compute (serverless functions at the edge — mentioned but not designed)
- WAF (Web Application Firewall) rule engine details
- DNS hosting service
- Image/video transformation at the edge (resize, transcode)
- Streaming video transcoding (assume pre-transcoded HLS/DASH)

## Scale Parameters

- **Points of Presence (PoPs)**: ~300 worldwide (Cloudflare has 300+, Akamai has 4,200+)
- **Servers per PoP**: 10-1,000 (varies by PoP tier — major metros have more)
- **Total edge servers**: ~50,000
- **Domains served**: ~25M
- **Requests per second** (aggregate): ~50M
- **Bandwidth**: ~100 Tbps peak
- **Unique cached objects**: ~100B URLs across all domains
- **Cache storage per PoP**: 10-500TB (SSD + HDD)
- **Purge requests per day**: ~10M
- **TLS handshakes per second**: ~5M (aggregate across all PoPs)

## Design Sections

### 1. Edge Cache Architecture

Think about: Each PoP has a fleet of servers that cache content. How do you organize the cache within a PoP, decide what to cache, and handle cache misses?

Consider:
- Cache hierarchy within a PoP: L1 (hot content in RAM, ~GB) → L2 (warm content on SSD, ~TB) → L3 (cold content on HDD, ~100TB)
- Cache key design: `domain + path + query_string` (or subset of query string). What about `Accept-Encoding`, `Accept-Language`, cookies?
- Cache eviction: LRU? LFU? ARC (adaptive replacement cache)? How do you handle the working set for a PoP serving 500K domains?
- Cache admission: not every response should be cached. Heuristics: cache only if `Cache-Control` allows it, file size is reasonable, content type is cacheable.
- Consistent hashing within a PoP: route requests for the same URL to the same server (maximize cache hit rate per server) vs. round-robin (distribute load evenly)

**Interviewer follow-up**: "Your PoP has 100 servers. You use consistent hashing to route requests for the same URL to the same server. A news article goes viral — one URL gets 100,000 requests/sec. That one server becomes a hotspot. How do you handle hot content?"

**Interviewer follow-up**: "Cache key `domain + path + query_string` means `example.com/image.png?v=1` and `example.com/image.png?v=2` are different cache entries, even if the response is identical. How do you handle cache key optimization? What about A/B test query parameters that don't affect the response?"

### 2. Geographic Routing and Anycast

Think about: When a user in Tokyo makes a request, it should be served by the Tokyo PoP, not the New York PoP. How do you route users to the nearest PoP?

Consider:
- DNS-based routing (GeoDNS): resolve the CDN domain to the IP of the nearest PoP based on the user's DNS resolver location. Limitations: DNS caching means routing changes are slow; user DNS resolver location ≠ user location.
- Anycast routing: all PoPs advertise the same IP address via BGP. The internet's routing infrastructure naturally sends packets to the nearest PoP. Limitations: BGP convergence can cause flapping; TCP connection migration on route changes is disruptive.
- Hybrid: anycast for initial routing, with DNS overrides for specific cases (maintenance, capacity management)
- Failover: if a PoP goes down, how do traffic routes shift to the next-nearest PoP?

**Interviewer follow-up**: "You're using anycast. A PoP in Frankfurt goes down. BGP withdraws the route, and traffic shifts to Amsterdam (the next-nearest PoP). But all TCP connections to Frankfurt's IP are broken — users see errors until they reconnect. How do you minimize the impact?"

**Interviewer follow-up**: "A large ISP's DNS resolver is in New York, but most of their users are in Miami. GeoDNS routes Miami users to the New York PoP instead of the Miami PoP. This is the 'DNS resolver location mismatch' problem. How do you handle it?"

### 3. Cache Invalidation and Purge System

Think about: When an origin server updates content, the CDN must serve the new version. This is cache invalidation — and at CDN scale (300 PoPs, 100B cached objects), it's extraordinarily challenging.

Consider:
- TTL-based expiration: origin sets `Cache-Control: max-age=3600`. After 1 hour, the edge re-fetches. Simple but imprecise — content might change before the TTL expires.
- Active purge: origin sends a purge request (`PURGE /image.png`) to the CDN API. The CDN removes the object from all PoPs. Must complete within 5 seconds globally.
- Purge granularity: single URL, wildcard (`/images/*`), surrogate key / cache tag (purge all objects tagged "product-123"), full domain purge
- `stale-while-revalidate`: serve stale content while asynchronously fetching the updated version. Reduces latency for cache revalidation.
- Versioned URLs: `image.v3.png` or `image.png?v=3`. Sidestep invalidation entirely — new URL = new cache entry. Old version expires naturally.

**Interviewer follow-up**: "You receive a purge request for `example.com/api/data.json`. This URL is cached in 300 PoPs. How do you propagate the purge to all 300 PoPs within 5 seconds? What's the communication architecture?"

**Interviewer follow-up**: "Surrogate keys let origins tag cached objects (e.g., all product pages tagged 'product-catalog'). A purge of the tag invalidates all matching objects. With 100B cached objects, how do you efficiently find all objects matching a tag? Can you maintain a tag→URL index at this scale?"

### 4. Origin Shielding and Multi-Tier Caching

Think about: Without shielding, a cache miss at any PoP sends a request directly to the origin server. With 300 PoPs, a popular origin could receive 300 simultaneous requests for the same uncached object. Origin shielding collapses these into a single request.

Consider:
- Shield tier: a small set of PoPs (e.g., 5-10 regional shields) that sit between the edge PoPs and the origin. Edge cache miss → shield cache → origin.
- Request coalescing (request collapsing): when multiple edge PoPs request the same uncached object, the shield combines them into a single origin request and distributes the response to all waiting edges.
- Shield location: ideally near the origin server (low latency to origin, high latency to some edges). Trade-off: shield near origin reduces origin load but adds latency for distant edges.
- Shield cache size: the shield tier caches more aggressively than edge PoPs (larger storage, higher TTLs) because it serves as the last line before the origin.

**Interviewer follow-up**: "Your origin server can handle 10K requests/sec. Without shielding, a cache expiration storm sends 50K requests/sec from 300 PoPs. With a single shield, you collapse to ~1 request per object. But the shield itself must handle 50K requests/sec from edge PoPs. How do you scale the shield tier?"

**Interviewer follow-up**: "An origin returns a `Vary: Accept-Encoding` header, meaning the response differs by encoding (gzip vs. brotli vs. identity). Now the same URL has 3 variants in the cache. How does this affect cache hit rates and shield effectiveness?"

### 5. TLS Termination at Scale

Think about: The CDN terminates TLS for millions of domains. Each domain has its own certificate. TLS handshakes are CPU-intensive. How do you handle this at 5M handshakes/sec?

Consider:
- Certificate management: storing and serving certificates for 25M domains. SNI (Server Name Indication) tells the edge server which certificate to use.
- TLS session resumption: reuse previous session parameters to avoid full handshakes. Session tickets vs. session IDs.
- OCSP stapling: include the certificate's revocation status in the TLS handshake (avoid client-side OCSP lookups).
- Hardware acceleration: AES-NI for symmetric encryption, dedicated crypto offload for asymmetric operations.
- Certificate storage: 25M certificates × ~5KB each = ~125GB. Each edge server needs access to the certificate for any domain it might serve.

**Interviewer follow-up**: "A new domain is onboarded to your CDN. Within minutes, users hit edge servers worldwide requesting that domain. Each edge server needs the domain's TLS certificate. How do you distribute the certificate to 50,000 edge servers quickly?"

**Interviewer follow-up**: "You store 25M certificates and edge servers fetch them on demand from a distributed KV store. At 5M TLS handshakes/sec, even with aggressive caching, the certificate KV store handles thousands of lookups/sec for long-tail domains. A certificate for a popular domain expires and auto-renews, but the renewed certificate takes 30 seconds to propagate to all edge servers. During those 30 seconds, some users see TLS errors. How do you ensure zero-downtime certificate rotation across 50,000 servers?"

### 6. DDoS Protection and Hot Content Handling

Think about: CDNs are natural DDoS mitigation because they absorb traffic at the edge, keeping it away from the origin. But the CDN itself must withstand attacks.

Consider:
- Volumetric attacks: absorb via anycast distribution (attack traffic spreads across 300 PoPs)
- Application-layer attacks: high rate of legitimate-looking HTTP requests targeting a single URL. How do you distinguish attack traffic from a viral event?
- Rate limiting at the edge: per-IP, per-URL, per-domain rate limits
- Hot content handling: when one URL receives millions of requests/sec, the single cache server (via consistent hashing) becomes a bottleneck. Solution: "hot object replication" — replicate hot content to multiple servers within the PoP.
- Challenge pages: serve a JavaScript challenge or CAPTCHA to suspicious clients before forwarding to the cache

**Interviewer follow-up**: "A news website is hit with an application-layer DDoS — 10M requests/sec to their homepage, all from unique IPs with valid-looking User-Agent headers. How do you distinguish this from legitimate viral traffic during a breaking news event?"

**Interviewer follow-up**: "A single URL goes viral and receives 2M requests/sec across your CDN. With consistent hashing, one server per PoP handles this URL. Even with hot object replication to 10 servers within the PoP, each server handles 200K req/sec. The content is dynamic with a 5-second TTL, so every 5 seconds the cache expires and 10 servers per PoP simultaneously request the origin. How do you combine hot object replication with request coalescing and stale-while-revalidate to handle this without origin overload?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Anycast vs. GeoDNS for routing** — Anycast is simpler (one IP for all PoPs, routing handled by BGP) and provides natural DDoS absorption (attack traffic distributed across PoPs). But BGP route changes can cause TCP connection disruption, and routing is determined by BGP topology, not geographic distance (a user in Miami might be routed to New York if their ISP's BGP path is shorter). GeoDNS provides more control over routing decisions but is limited by DNS resolver location accuracy and DNS caching delays. Most modern CDNs use anycast as the primary mechanism.

2. **Cache hit rate vs. cache freshness** — Long TTLs maximize cache hit rates (>99%) but serve stale content after origin updates. Short TTLs ensure freshness but reduce hit rates and increase origin load. The practical approach: long TTLs for versioned/immutable assets (cache forever), short TTLs for dynamic content, and `stale-while-revalidate` for content that benefits from both freshness and performance.

3. **Consistent hashing within PoP vs. full replication** — Consistent hashing routes each URL to one server, maximizing that server's cache hit rate and minimizing PoP-wide storage duplication. But it creates hotspots for popular content. Full replication (every server has every object) eliminates hotspots but wastes storage and reduces the effective cache size. The hybrid: consistent hashing by default, with hot content replicated to multiple servers.

4. **Origin shielding: single shield vs. multi-tier** — A single shield layer (5-10 regional shields) collapses most duplicate requests but adds one extra hop of latency for cache misses. Multi-tier (edge → regional PoP → shield → origin) provides more caching layers but adds more latency hops. At Akamai's scale (4,200+ PoPs), multiple tiers are necessary. For smaller CDNs (50-300 PoPs), a single shield tier suffices.

5. **Purge speed vs. purge reliability** — Fast purges (sub-second) require a real-time push system to all PoPs. Reliable purges (guaranteed delivery) require acknowledgment from every PoP. A purge system that's fast but might miss a PoP (temporary network partition) is risky — one PoP serves stale content. A purge system that waits for all PoPs to acknowledge is slower. The practical approach: push purge to all PoPs with best-effort speed, with a background consistency checker that verifies purge completion and retries failed PoPs.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs the edge cache with a tiered architecture (RAM → SSD → HDD) and consistent hashing within the PoP
- [ ] Explains geographic routing (anycast or GeoDNS) with specific trade-offs
- [ ] Addresses cache invalidation with multiple mechanisms (TTL, active purge, surrogate keys, versioned URLs)
- [ ] Designs origin shielding with request coalescing to protect the origin server
- [ ] Discusses TLS termination at scale (certificate distribution, session resumption, SNI)
- [ ] Handles the hot content / hotspot problem (replication within PoP, rate limiting)
- [ ] Addresses DDoS protection as a natural CDN capability with edge-level mitigations
- [ ] Provides cache key design considerations (Vary headers, query string handling)
- [ ] Discusses the purge propagation architecture (how purge reaches 300 PoPs in <5 seconds)
- [ ] Considers operational concerns: PoP failure and traffic rerouting, cache warming for new PoPs

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **A CDN is fundamentally a distributed caching system with geographic affinity — and all the classic caching problems (invalidation, cold start, thundering herd) manifest at global scale.** Cache stampede (thundering herd) happens when a popular cached object expires and 300 PoPs simultaneously request it from the origin. Request coalescing at the shield tier is the primary mitigation. Cold cache problems occur when a new PoP comes online or when cache is cleared — the PoP must fetch all content from origin or shield. Cache warming (pre-fetching popular content) mitigates this. The engineering challenge is that these problems happen simultaneously across 300 PoPs — local solutions must work globally.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (stampede, cold start, invalidation)]], [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (multi-tier caching)]], Scaling Reads, Dealing with Contention

2. **Versioned/content-addressed URLs are the single most effective CDN optimization — they sidestep cache invalidation entirely.** If every asset URL contains its content hash (`styles.a3f8b2c1.css`), the content at that URL never changes. The CDN can cache it forever (`Cache-Control: immutable, max-age=31536000`). When the content changes, the application generates a new URL. No purge needed. Netflix, Figma, and most modern web applications use this pattern for static assets. The operational lesson: if your CDN architecture relies heavily on active purges, you should first ask whether versioned URLs can eliminate the need.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (immutable caching)]], [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage (content-addressed)]], Scaling Reads, Handling Large Blobs

3. **Origin shielding with request coalescing is what makes CDNs viable for high-traffic origins — without it, the CDN amplifies origin load instead of reducing it.** Without a shield, a cache miss at all 300 PoPs sends 300 requests to the origin. With a shield tier (5-10 regional shields), edge misses go to the shield, and the shield sends at most 1 request to the origin per unique URL. Request coalescing at the shield means that even if 100 edge PoPs simultaneously miss, only 1 origin request is made. The shield effectively converts a CDN from a "distributed amplifier" into a "distributed absorber." Netflix's Open Connect takes this further: ISP-embedded appliances (18,000+ servers) serve as the ultimate edge, with the origin only serving cache fills.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (origin shielding)]], [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (request coalescing)]], Scaling Reads, Dealing with Contention

4. **Global purge in <5 seconds requires a purpose-built fan-out system — it's essentially a distributed consensus problem with a hard time deadline.** The purge system must: (a) receive the purge request at any API endpoint, (b) fan it out to all 300 PoPs via a message bus (Kafka, custom pub/sub), (c) have each PoP delete the object from its local cache and acknowledge, (d) report completion. The 5-second budget leaves ~1-2 seconds for network propagation, ~1 second for fan-out, and ~1-2 seconds for local cache deletion. Surrogate key purges are harder: each PoP must maintain a tag→URL reverse index to find all objects matching a tag. This index adds memory overhead (~10-20% of cache metadata) but enables efficient tag-based purges.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (global fan-out)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (tag-based invalidation)]], Real-time Updates, Multi-Step Processes

5. **TLS at CDN scale is a certificate distribution and session management problem more than a crypto performance problem.** AES encryption is hardware-accelerated (AES-NI) and negligible in CPU cost. The expensive part is the initial TLS handshake (RSA/ECDSA operations). TLS 1.3 reduces this to 1-RTT (vs. 2-RTT in TLS 1.2). Session resumption (TLS session tickets) eliminates the crypto cost for returning visitors. The operational challenge: distributing 25M certificates to 50,000 edge servers, rotating certificates before expiry, and serving the correct certificate for each incoming SNI. Cloudflare stores certificates in a distributed KV store (their KV product) that edge servers query during the TLS handshake, with aggressive local caching for hot certificates.
   - *Pattern Tags*: [[../../part_1_foundations/02_networking/03_application/application|Application (TLS)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (certificate caching)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (certificate store)]], Scaling Reads, Handling Large Blobs

6. **The CDN's natural architecture — anycast routing to hundreds of PoPs — makes it the best DDoS absorption layer, but application-layer attacks require intelligence, not just capacity.** Volumetric attacks (UDP floods, SYN floods) are absorbed by distributing across PoPs — a 1 Tbps attack hitting 300 PoPs is ~3.3 Gbps per PoP, easily handled. Application-layer attacks (HTTP floods, slow-read attacks) require per-request analysis: rate limiting per IP, behavioral fingerprinting (request patterns that look like bots), JavaScript challenges (bots can't execute JS), and machine learning models that classify traffic in real-time. The key insight: DDoS protection isn't a feature added to a CDN — it's an emergent property of the CDN's distributed architecture, enhanced by edge intelligence.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (DDoS mitigation)]], [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (anycast)]], [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (edge security)]], Scaling Reads, Dealing with Contention

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/02_networking/01_fundamentals/fundamentals|Networking Fundamentals]] — BGP routing, anycast, DNS resolution
  - [[../../part_1_foundations/02_networking/03_application/application|Application Layer]] — HTTP caching headers, TLS, HTTP/2 and HTTP/3
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — consistent hashing within PoPs, geographic partitioning
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — cache replication, purge propagation as a replication problem
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge]] — the foundational building block module for this exercise
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — cache eviction, invalidation, stampede prevention — CDN is caching at global scale
  - [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] — geographic routing, PoP-internal load balancing, anycast
  - [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting]] — DDoS protection, per-domain rate limiting
- **Related exercises**:
  - [[11_feature_flag_system|Design: Feature Flag System]] — similar edge distribution and real-time update propagation challenges
  - [[16_video_transcoding|Design: Video Transcoding Pipeline]] — CDN delivery is the downstream of the transcoding pipeline (HLS/DASH)
  - [[../10_low_level_design/08_write_through_cache|Design: Write-Through Cache]] — cache write patterns at the component level
- **systems-forge modules**:
  - Hash maps — cache storage, consistent hash ring
  - LRU/LFU caches — eviction policy implementations
  - Bloom filters — cache admission filtering (avoid caching one-hit-wonders)
  - Consistent hashing — request routing within PoPs, content distribution
