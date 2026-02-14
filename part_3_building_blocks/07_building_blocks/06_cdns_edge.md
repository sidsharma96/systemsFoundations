# CDNs & Edge

## What It Is

A Content Delivery Network (CDN) is a geographically distributed network of edge servers that cache and serve content close to users. The fundamental insight is physics: the speed of light in fiber optic cable is ~200,000 km/s, which means a round trip from New York to Singapore (~15,000 km) takes at least 150ms just for propagation — before any server processing. A CDN eliminates this latency by placing copies of content within 10-50ms of every user on the planet.

CDNs solve three problems simultaneously:

1. **Reduce latency** — content travels shorter physical distances to reach the user
2. **Reduce origin load** — edge servers absorb the vast majority of traffic, so your origin infrastructure stays small
3. **Improve availability** — if the origin goes down, cached content continues to be served from edge locations

**Edge computing** extends the CDN model beyond passive caching. Instead of just serving static files, edge locations run application logic — authentication checks, A/B routing, personalization, bot detection, request transformation. This moves computation closer to users, reducing round trips to a centralized backend.

At staff-level, the key insight is: **a CDN is not just an optimization — it is a fundamental architectural component that changes how you design systems**. When you know content will be served from edge, you design your origin differently (smaller, write-optimized, not read-optimized). When you have edge compute, you can move entire request-processing stages out of your datacenter.

The largest CDNs (Cloudflare, Akamai, CloudFront) serve 30-50% of all internet traffic. Netflix's custom CDN (Open Connect) delivers 100% of its video traffic from ISP-local servers. Understanding CDN architecture is not optional for systems design.

---

## When to Use It

- **Serving static assets (images, CSS, JS, fonts)** — always use a CDN. There is no scenario where serving static assets from a single origin is acceptable in production. Hashed filenames + long TTLs + CDN is the gold standard.
- **Video and audio streaming at scale** — HLS/DASH segment delivery from edge is how every major streaming platform works. Each 2-10 second video segment is a cacheable object.
- **Reducing latency for a global user base** — if your users span multiple continents, a CDN is the only way to deliver sub-100ms response times. Physical distance is the bottleneck, not server speed.
- **DDoS protection** — CDNs absorb volumetric attacks at the edge before they reach your origin. With 300+ PoPs globally, attack traffic is distributed across the network. Your origin IP stays hidden.
- **API response caching for semi-static data** — product catalogs, configuration data, feature flags, public API responses that change infrequently. Use `Cache-Control: s-maxage=60, stale-while-revalidate=300` to serve from edge with background revalidation.
- **Edge compute for latency-sensitive logic** — authentication token validation, geolocation-based content, A/B experiment assignment, bot detection, header manipulation, request routing. Every millisecond saved at the edge compounds across billions of requests.
- **Reducing egress costs** — CDN bandwidth is cheaper than origin bandwidth. Serving from edge reduces data transfer from your cloud provider's region, which is often the largest line item on your cloud bill.

**When NOT to use a CDN:**
- Highly personalized content that varies per user (e.g., authenticated dashboards) — unless you use edge compute for personalization
- Real-time data that changes sub-second (e.g., live stock prices) — WebSocket/SSE is better
- Internal service-to-service communication — CDN adds overhead, not value

---

## How It Works

### CDN Architecture Overview

A CDN consists of Points of Presence (PoPs) distributed globally. Each PoP contains edge servers with cache storage. When a user requests content, the CDN routes them to the nearest PoP, which either serves from cache (hit) or fetches from the origin server (miss).

```mermaid
flowchart TD
    User[User in Tokyo] -->|DNS query| DNS[DNS Resolution<br/>GeoDNS or Anycast]
    DNS -->|Nearest PoP IP| Edge[Edge PoP Tokyo<br/>Cache Layer]

    Edge --> CacheCheck{Cache<br/>Hit?}

    CacheCheck -->|Hit| Serve[Serve from Edge<br/>~5ms latency]

    CacheCheck -->|Miss| Shield{Origin Shield<br/>Configured?}

    Shield -->|Yes| OriginShield[Origin Shield PoP<br/>us-east-1<br/>Second Cache Layer]
    Shield -->|No| Origin[Origin Server]

    OriginShield --> ShieldCheck{Shield<br/>Cache Hit?}
    ShieldCheck -->|Hit| BackToEdge1[Serve to Edge<br/>Cache + Respond]
    ShieldCheck -->|Miss| Origin

    Origin -->|Response| BackToEdge2[Cache at Shield<br/>+ Edge + Respond]
```

### DNS Routing: Anycast vs GeoDNS

The first step in CDN delivery is routing the user to the nearest PoP. Two approaches:

**GeoDNS:**
```
User in Tokyo queries: cdn.example.com
  → Recursive resolver asks authoritative DNS
  → Authoritative DNS checks resolver's IP geolocation
  → Returns IP of Tokyo PoP: 103.21.244.x
  → User connects to Tokyo PoP

Limitations:
  - Relies on DNS TTLs (client caches old IP for TTL duration)
  - Failover speed limited by TTL (30s-300s typical)
  - Resolver IP may not match user location (corporate DNS, Google 8.8.8.8)
  - Requires maintaining geolocation database
```

**Anycast:**
```
All CDN PoPs advertise the SAME IP address via BGP:
  Tokyo PoP:    announces 104.16.0.0/24
  London PoP:   announces 104.16.0.0/24
  New York PoP: announces 104.16.0.0/24

User in Tokyo sends packet to 104.16.0.1:
  → Internet routing (BGP) delivers to nearest PoP by network topology
  → Tokyo PoP receives the packet

Advantages:
  - No DNS dependency — routing happens at the network layer
  - Automatic failover — if Tokyo PoP goes down, BGP withdraws the route,
    packets automatically flow to next-nearest PoP
  - No resolver IP mismatch problem
  - DDoS attacks are absorbed globally (traffic naturally distributes)

Disadvantages:
  - BGP convergence can take 30s-90s during failures
  - Less granular control than GeoDNS (can't route by country/ISP easily)
  - Stateful protocols (TCP) can break during BGP route changes
    (connection migrates to different PoP mid-stream)
```

**Production reality:** Cloudflare uses anycast exclusively. AWS CloudFront uses a combination of anycast and GeoDNS. Akamai historically used GeoDNS with thousands of DNS servers. Modern CDNs increasingly favor anycast for its simplicity and inherent DDoS resilience.

---

### Cache Key Design

The cache key determines what counts as the "same" content. Getting this wrong either destroys your cache hit rate (too specific) or serves wrong content to users (too broad).

```
Default cache key: URL path + query parameters

Example:
  GET /api/products?page=2&sort=price
  Cache key: /api/products?page=2&sort=price

  GET /api/products?sort=price&page=2       ← Same content, DIFFERENT key!
  Cache key: /api/products?sort=price&page=2  (query param order matters)
```

**Cache key components and their impact:**

```
┌─────────────────────────────────────────────────────────┐
│                    Cache Key Components                    │
├──────────────────┬──────────────────────────────────────┤
│ Component        │ Impact on Hit Rate                    │
├──────────────────┼──────────────────────────────────────┤
│ URL path         │ Always included. Base of every key.   │
│ Query params     │ Include only relevant params.         │
│                  │ Sort query params for consistency.    │
│ Accept-Encoding  │ Must include (gzip vs br vs none      │
│                  │ produce different bytes)              │
│ Accept-Language  │ Include if serving localized content  │
│ Cookies          │ AVOID — usually destroys hit rate     │
│ Device type      │ Include if serving different layouts  │
│ Country/Region   │ Include if content varies by geo      │
│ Custom header    │ e.g., API version header              │
└──────────────────┴──────────────────────────────────────┘
```

**Anti-pattern: Including session cookies in cache key**
```
Cache key with session cookie:
  /homepage + session=abc123  → cached version 1
  /homepage + session=def456  → cached version 2
  /homepage + session=ghi789  → cached version 3
  ...
  1 million users = 1 million cached copies of the SAME page
  Cache hit rate: ~0%

Fix: Strip cookies from cache key. Use edge compute for personalization.
```

---

### Cache Invalidation Strategies

Cache invalidation is one of the two hard problems in computer science. CDNs offer several approaches, each with different trade-offs:

#### TTL-Based Expiration

```
HTTP Response Headers from Origin:

Cache-Control: public, max-age=3600, s-maxage=86400

Breakdown:
  public       → CDN (shared cache) is allowed to cache this
  max-age=3600 → Browser caches for 1 hour
  s-maxage=86400 → CDN caches for 24 hours (overrides max-age for shared caches)

Timeline:
  T+0s:     Origin responds. CDN caches. Browser caches.
  T+3600s:  Browser cache expires. Next request goes to CDN.
  T+3600s:  CDN cache still valid (s-maxage=86400). Serves cached.
  T+86400s: CDN cache expires. Next request goes to origin.
```

**Stale-While-Revalidate:**
```
Cache-Control: public, s-maxage=60, stale-while-revalidate=300

Timeline:
  T+0s:   CDN caches response.
  T+30s:  Request arrives. Cache fresh (< 60s). Serve immediately.
  T+90s:  Request arrives. Cache stale (> 60s but < 360s).
           → Serve stale content immediately (user sees fast response)
           → Asynchronously fetch fresh content from origin
           → Update cache with fresh content
  T+400s: Request arrives. Cache expired (> 360s). Must fetch from origin.

This is the BEST UX pattern: users always get fast responses,
content is never more than ~60s stale.
```

#### Explicit Purge

```
Purge a specific URL:
  POST /purge
  {"url": "https://cdn.example.com/images/hero.jpg"}

  → CDN invalidates this URL across ALL PoPs
  → Next request for this URL fetches from origin

Problem: You must know the exact URL (including query params).
For a product catalog change, you might need to purge:
  /products/123
  /products/123?format=json
  /api/v1/products/123
  /categories/electronics  (listing page that includes product 123)
  ... potentially hundreds of URLs
```

#### Surrogate Keys (Cache Tags)

```
Origin response includes tags:
  Surrogate-Key: product:123 category:electronics homepage

CDN stores mapping:
  product:123      → [/products/123, /api/v1/products/123, ...]
  category:electronics → [/categories/electronics, /products/123, ...]
  homepage         → [/, /index.html]

When product 123 is updated:
  POST /purge
  {"tag": "product:123"}

  → CDN purges ALL URLs tagged with "product:123"
  → No need to enumerate individual URLs
  → Supported by Fastly (Surrogate-Key), Cloudflare (Cache-Tag),
    CloudFront (cache policies)
```

#### Versioned URLs (Content-Addressable)

```
Build pipeline produces hashed filenames:

  main.js        → main.a3f4b2c1.js
  styles.css     → styles.8e2d1f09.css
  hero.png       → hero.7bc4e3a2.png

HTML references:
  <script src="/assets/main.a3f4b2c1.js"></script>
  <link href="/assets/styles.8e2d1f09.css">

CDN serves with: Cache-Control: public, max-age=31536000, immutable

Why this works:
  - Content hash in filename guarantees uniqueness
  - New content = new filename = new cache entry
  - Old content is never invalidated — it just stops being referenced
  - "immutable" directive tells browser to never revalidate
  - ZERO invalidation needed. This is the gold standard.
```

**Strategy comparison:**

| Strategy | Speed | Complexity | Best For |
|----------|-------|-----------|----------|
| TTL | Automatic | Low | API responses, semi-static data |
| Stale-while-revalidate | Instant (serves stale) | Low | Dynamic content, best UX |
| Explicit purge | Seconds to minutes | Medium | Known URL changes |
| Surrogate keys | Seconds to minutes | Medium | Complex content relationships |
| Versioned URLs | Instant | Low (build step) | Static assets (JS, CSS, images) |

---

### Origin Shielding

Without origin shielding, every PoP that has a cache miss sends a request directly to the origin. With 200+ PoPs, a new deployment or cache expiration can trigger 200+ simultaneous requests to origin for the same content.

```
WITHOUT ORIGIN SHIELD:
┌──────────────┐
│ Edge PoP 1   │──┐
│ (cache miss)  │  │
└──────────────┘  │
┌──────────────┐  │
│ Edge PoP 2   │──┼───→ Origin Server
│ (cache miss)  │  │     (gets 200 requests
└──────────────┘  │      for same content)
┌──────────────┐  │
│ Edge PoP 3   │──┘
│ (cache miss)  │
└──────────────┘
      ...
(200 PoPs × 1 miss each = 200 origin requests)


WITH ORIGIN SHIELD:
┌──────────────┐
│ Edge PoP 1   │──┐
│ (cache miss)  │  │
└──────────────┘  │    ┌──────────────────┐
┌──────────────┐  │    │  Origin Shield    │
│ Edge PoP 2   │──┼──→ │  (us-east-1)     │ ──→ Origin Server
│ (cache miss)  │  │    │  Second cache     │     (gets 1 request)
└──────────────┘  │    │  layer            │
┌──────────────┐  │    └──────────────────┘
│ Edge PoP 3   │──┘
│ (cache miss)  │
└──────────────┘
      ...
(200 PoPs → 1 shield → 1 origin request)

Shield also coalesces concurrent requests:
  If 50 PoPs miss simultaneously for the same URL,
  shield sends ONE request to origin and fans out
  the response to all 50 PoPs.
```

**Request coalescing (collapse)** at the shield level is critical for preventing thundering herd:

```
T+0ms:    Edge PoP Tokyo → Shield: GET /popular-video-segment.ts
T+2ms:    Edge PoP London → Shield: GET /popular-video-segment.ts
T+5ms:    Edge PoP Sydney → Shield: GET /popular-video-segment.ts
T+8ms:    Edge PoP Sao Paulo → Shield: GET /popular-video-segment.ts

Shield behavior:
  T+0ms:    Receives first request. Cache miss. Fetch from origin.
  T+2ms:    Receives second request. Same URL. COALESCE — wait for first.
  T+5ms:    Third request coalesced.
  T+8ms:    Fourth request coalesced.
  T+150ms:  Origin responds. Shield caches.
            → Respond to ALL four coalesced requests simultaneously.

Origin saw: 1 request (not 4)
```

---

### TLS Termination at Edge

TLS handshakes are expensive in latency, not CPU (modern CPUs handle TLS easily). The latency cost comes from round trips:

```
TLS 1.2 Handshake (2 round trips):
  Client → Server: ClientHello
  Server → Client: ServerHello + Certificate
  Client → Server: Key Exchange + ChangeCipherSpec
  Server → Client: ChangeCipherSpec

  If client is 100ms away from server: 200ms just for TLS
  If client is 200ms away: 400ms

TLS 1.3 Handshake (1 round trip):
  Client → Server: ClientHello + Key Share
  Server → Client: ServerHello + Encrypted Extensions + Certificate
  (Application data can begin)

  100ms away: 100ms for TLS
  200ms away: 200ms

CDN TLS Termination:
  Client ←→ Edge PoP: TLS handshake over 5ms RTT  (edge is close)
  Edge PoP ←→ Origin: Keep-alive HTTP or TLS over private backbone

  Result: TLS adds 5-10ms instead of 200-400ms
```

```mermaid
sequenceDiagram
    participant C as Client (Tokyo)
    participant E as Edge PoP (Tokyo)
    participant O as Origin (US-East)

    Note over C,E: 5ms RTT
    Note over E,O: 150ms RTT

    C->>E: TLS Handshake (5ms RTT)
    E->>C: TLS Established
    Note over C,E: Total: ~10ms

    C->>E: HTTPS Request
    E->>E: Cache Hit? → Serve immediately

    Note over E,O: On cache miss only
    E->>O: HTTP (keep-alive, pre-established)
    O->>E: Response
    E->>C: HTTPS Response
```

---

### Edge Compute

Edge compute extends CDN PoPs from passive caches to active compute nodes. Instead of just serving cached content, edge locations run application logic.

**Runtime models:**

```
┌──────────────────────────────────────────────────────────────────┐
│                      Edge Compute Platforms                       │
├────────────────────┬─────────────────────────────────────────────┤
│ Cloudflare Workers │ V8 isolates (not containers)                │
│                    │ JavaScript / TypeScript / Wasm               │
│                    │ <1ms cold start                              │
│                    │ 128MB memory limit                           │
│                    │ 300+ PoPs, runs at ALL locations             │
│                    │ Workers KV for edge key-value storage        │
│                    │ Durable Objects for edge state               │
│                    │ R2 for S3-compatible edge storage            │
├────────────────────┼─────────────────────────────────────────────┤
│ AWS CloudFront     │ Two tiers:                                   │
│ Functions /        │  CloudFront Functions: JS only, <1ms,        │
│ Lambda@Edge        │    viewer request/response events            │
│                    │  Lambda@Edge: Node.js/Python, runs at        │
│                    │    regional edge caches (not all PoPs)       │
│                    │    5s (viewer) / 30s (origin) timeout        │
├────────────────────┼─────────────────────────────────────────────┤
│ Fastly Compute     │ Wasm-based (Rust, Go, JS compile to Wasm)   │
│                    │ Sub-millisecond cold start                   │
│                    │ Strong isolation via Wasm sandboxing         │
├────────────────────┼─────────────────────────────────────────────┤
│ Vercel Edge        │ Built on Cloudflare Workers                  │
│ Functions          │ Integrated with Next.js middleware            │
│                    │ Streaming SSR from edge                      │
└────────────────────┴─────────────────────────────────────────────┘
```

**Common edge compute use cases:**

```
1. A/B Test Assignment
   Edge receives request → hash(user_id + experiment_id) → assign variant
   → Set cookie → route to appropriate origin/cached variant
   No round trip to backend needed.

2. Authentication / Token Validation
   Edge receives request → validate JWT signature → reject or forward
   Invalid tokens never reach origin.

3. Geolocation-Based Content
   Edge knows user's country/city from IP → select content variant
   → Serve localized pricing, language, compliance banners

4. Bot Detection
   Edge inspects request fingerprint → challenge suspicious requests
   → Block known bots → only legitimate traffic reaches origin

5. Request Transformation
   Edge rewrites headers, normalizes URLs, adds tracing IDs
   → Origin receives clean, consistent requests

6. Incremental Static Regeneration (ISR)
   Vercel/Next.js pattern:
   → Serve cached static page from edge
   → If stale, trigger background regeneration
   → Next visitor gets fresh page
   Combines static performance with dynamic freshness.
```

---

### Multi-Tier Caching

Production CDN architectures use multiple cache tiers:

```
Request Flow (cache miss at each tier):

┌─────────┐   ┌──────────────┐   ┌───────────────┐   ┌────────────────┐   ┌────────┐
│ Browser │ → │  Edge PoP    │ → │ Regional PoP  │ → │ Origin Shield  │ → │ Origin │
│ Cache   │   │  (L1 cache)  │   │  (L2 cache)   │   │  (L3 cache)    │   │ Server │
└─────────┘   └──────────────┘   └───────────────┘   └────────────────┘   └────────┘
  max-age       s-maxage           shared regional      coalescing          source
  (user)        (per-PoP)          cache                + caching           of truth

Cache hit rates at each tier (typical):
  Browser:       ~40% (user revisits, back button)
  Edge PoP:      ~80% of remaining (popular content)
  Regional PoP:  ~90% of remaining (long-tail content)
  Origin Shield: ~95% of remaining (request coalescing)
  Origin:        Serves ~0.5-2% of total requests

Example with 1M requests:
  1,000,000 → Browser serves 400,000  (400K never leave browser)
  600,000   → Edge PoP serves 480,000 (80% hit rate)
  120,000   → Regional serves 108,000 (90% hit rate)
  12,000    → Shield serves 11,400    (95% hit rate)
  600       → Origin serves 600       (0.06% of original traffic)
```

---

## Implementation Patterns

### Static Asset Delivery Pipeline

The canonical pattern for serving static assets (JS, CSS, images, fonts):

```
Build & Deploy Pipeline:

1. Build step produces content-hashed filenames:
   src/main.js   → dist/main.a3f4b2c1.js
   src/styles.css → dist/styles.8e2d1f09.css

2. Upload to origin (S3, GCS, or origin server):
   aws s3 sync dist/ s3://my-assets-bucket/ \
     --cache-control "public, max-age=31536000, immutable"

3. HTML references new filenames:
   <script src="https://cdn.example.com/main.a3f4b2c1.js"></script>

4. CDN configuration:
   - Origin: s3://my-assets-bucket
   - Cache behavior: respect origin Cache-Control headers
   - Compression: Brotli preferred, gzip fallback
   - HTTP/2 or HTTP/3 enabled

5. Deployment:
   - Deploy new assets first (new hashed filenames)
   - Deploy new HTML that references new filenames
   - Old assets remain cached and accessible (old HTML still works)
   - No purge needed — ever
```

**Why this pattern is the gold standard:**

```
Problem: How do you deploy new JS without users seeing stale code?

Naive approach:
  /main.js with Cache-Control: max-age=60
  → Users see stale code for up to 60s after deploy
  → Cache purge takes seconds to propagate globally
  → Race condition: HTML loads, refers to new CSS, old CSS still cached

Content-hash approach:
  /main.a3f4b2c1.js with Cache-Control: immutable, max-age=31536000
  → New deploy creates /main.7de9c4f0.js (different hash = different URL)
  → New HTML references new URL
  → No cache invalidation. No race condition. No stale content.
  → Old and new versions coexist in cache (safe for rolling deploys)
```

---

### Dynamic Content Caching

Caching API responses at the CDN requires careful header configuration:

```
API endpoint: GET /api/products/123

Origin response headers:
  Cache-Control: public, s-maxage=60, stale-while-revalidate=300
  Vary: Accept-Encoding, Accept-Language
  ETag: "abc123def456"
  Surrogate-Key: product:123 category:electronics

Behavior:
  0-60s:    CDN serves cached response (FRESH)
  60-360s:  CDN serves stale response + revalidates in background
            (user sees fast response, cache updates async)
  360s+:    CDN must fetch from origin (EXPIRED)

Vary header creates separate cache entries:
  /api/products/123 + Accept-Encoding: gzip    → cache entry 1
  /api/products/123 + Accept-Encoding: br       → cache entry 2
  /api/products/123 + Accept-Language: en        → cache entry 3
  /api/products/123 + Accept-Language: ja        → cache entry 4
```

**Conditional requests with ETag:**

```
First request:
  Client → CDN → Origin
  Origin responds: 200 OK, ETag: "abc123"
  CDN caches response.

After TTL expires, CDN revalidates:
  CDN → Origin: GET /api/products/123
                If-None-Match: "abc123"

  If content unchanged:
    Origin responds: 304 Not Modified (no body)
    CDN extends cache TTL. Saves bandwidth.

  If content changed:
    Origin responds: 200 OK, ETag: "def456" (new body)
    CDN replaces cached content.
```

---

### Video Streaming (HLS/DASH)

Video streaming over CDN uses adaptive bitrate streaming protocols. The video is pre-segmented into small chunks, each independently cacheable.

```
Video Encoding Pipeline:
  Raw video → Transcoder → Multiple quality levels → Segments + Manifest

Output structure:
  /video/movie-123/
    manifest.m3u8            (HLS manifest — lists available qualities)
    720p/
      segment-001.ts         (2-second video chunk, 720p)
      segment-002.ts
      segment-003.ts
      ...
    1080p/
      segment-001.ts         (2-second video chunk, 1080p)
      segment-002.ts
      ...
    4k/
      segment-001.ts         (2-second video chunk, 4K)
      ...

manifest.m3u8 content:
  #EXTM3U
  #EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720
  720p/playlist.m3u8
  #EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080
  1080p/playlist.m3u8
  #EXT-X-STREAM-INF:BANDWIDTH=15000000,RESOLUTION=3840x2160
  4k/playlist.m3u8
```

**CDN caching for video:**

```
Cache behavior by content type:

  Manifest (.m3u8):
    Cache-Control: public, s-maxage=5
    → Short TTL (content may update for live streams)
    → Long TTL okay for VOD (manifest is static once published)

  Segments (.ts / .mp4):
    Cache-Control: public, max-age=31536000, immutable
    → Segments are immutable once created
    → Filename includes quality + segment number
    → Perfect for CDN caching — same as hashed static assets

Cache hit rate for popular content:
  First viewer: 100% cache miss (all segments fetched from origin)
  Second viewer: ~99% cache hit (segments already at edge PoP)
  Popular content: Effectively 100% hit rate at edge

Total cache entries per video:
  Duration: 2 hours = 7200 seconds
  Segment length: 2 seconds = 3600 segments
  Quality levels: 5 (360p, 480p, 720p, 1080p, 4K)
  Total segments: 3600 × 5 = 18,000 cache entries per video
```

```mermaid
sequenceDiagram
    participant P as Player
    participant E as Edge PoP
    participant O as Origin

    P->>E: GET manifest.m3u8
    E->>O: Cache miss → fetch manifest
    O->>E: manifest.m3u8
    E->>P: manifest.m3u8

    Note over P: Player detects bandwidth: 5 Mbps
    Note over P: Selects 1080p quality

    P->>E: GET 1080p/segment-001.ts
    E->>O: Cache miss → fetch segment
    O->>E: segment-001.ts (2s video)
    E->>P: segment-001.ts

    P->>E: GET 1080p/segment-002.ts
    E->>E: Cache HIT
    E->>P: segment-002.ts (instant)

    Note over P: Bandwidth drops to 2 Mbps
    Note over P: Switches to 720p

    P->>E: GET 720p/segment-003.ts
    E->>E: Cache HIT (different viewer cached this)
    E->>P: 720p/segment-003.ts
```

---

### Multi-CDN Strategy

Large-scale services use multiple CDNs for redundancy, performance optimization, and cost management.

```
Multi-CDN Architecture:

                    ┌─────────────────────────┐
                    │   Traffic Manager / DNS  │
                    │  (Route 53 / NS1 / GSLB)│
                    └──────────┬──────────────┘
                               │
              ┌────────────────┼────────────────┐
              │                │                │
    ┌─────────┴─────┐  ┌─────┴───────┐  ┌────┴──────────┐
    │  Cloudflare   │  │  CloudFront │  │    Fastly     │
    │  (Primary)    │  │  (Secondary)│  │  (Tertiary)   │
    │  Global       │  │  Americas   │  │  Europe       │
    └───────────────┘  └─────────────┘  └───────────────┘

Routing strategies:
  1. Primary/Failover:
     → All traffic to Cloudflare. If health check fails, switch to CloudFront.

  2. Geographic split:
     → EU traffic → Fastly (strong EU PoP presence)
     → US traffic → CloudFront (AWS integration)
     → APAC traffic → Cloudflare (strong APAC)

  3. Performance-based (real-time):
     → RUM (Real User Monitoring) measures CDN performance per region
     → Traffic manager routes to fastest CDN for each user's location
     → Services like Citrix Intelligent Traffic Management, NS1

  4. Cost optimization:
     → Route traffic to cheapest CDN for each region
     → Negotiate committed-use discounts with multiple CDNs
     → Shift overflow traffic to on-demand CDN
```

**Why multi-CDN matters:**
- **No single CDN is fastest everywhere.** Cloudflare may be faster in Asia, CloudFront in the US.
- **CDN outages happen.** Cloudflare had major outages in 2022 and 2023. Multi-CDN provides resilience.
- **Cost negotiation leverage.** Being able to shift traffic gives you leverage in contract negotiations.
- **Regulatory compliance.** Some regions may require data to be served from specific CDN providers.

---

## Scale Characteristics

| Scale | Architecture | What Works | What Breaks |
|-------|-------------|------------|-------------|
| **10 RPS** | No CDN strictly needed, but use one anyway for TLS termination and basic DDoS protection. Cloudflare free tier is sufficient. | Everything. Single origin handles this trivially. | Nothing. But you're paying a latency tax by not using a CDN for static assets. |
| **1K RPS** | Single CDN, default configuration. Origin behind CDN. | Standard CDN config with reasonable TTLs. Cache hit rate matters but isn't critical — origin can absorb misses. | Nothing significant. Start monitoring cache hit rates. |
| **10K RPS** | CDN with origin shield enabled. Tuned cache keys (strip unnecessary query params, cookies). Content-hashed static assets. | Origin shield prevents miss amplification. Stale-while-revalidate for API responses. Surrogate keys for invalidation. | Cache miss storms during deployments if not using versioned URLs. Origin gets slammed when TTLs expire simultaneously (TTL jitter helps). |
| **100K RPS** | CDN with tiered caching (edge → regional → shield → origin). Edge compute for dynamic personalization. Aggressive caching with surrogate-key invalidation. | Multi-tier caching reduces origin traffic to <1%. Edge compute handles authentication, A/B routing, geolocation. Request coalescing at shield. | Thundering herd on cache expiration for viral content. Global purge propagation takes 5-30 seconds — stale content served during window. Hot content at single PoP exceeds that PoP's capacity. CDN egress costs become significant. |
| **1M+ RPS** | Multi-CDN strategy. Custom PoP topology (Netflix Open Connect-style ISP embedding). Aggressive edge compute to minimize origin traffic. | Multi-CDN for redundancy and performance. ISP-local caching for video. Edge compute handles majority of logic. Origin is write-only. | Origin capacity during coordinated cache misses (e.g., simultaneous TTL expiry). CDN egress costs dominate infrastructure budget. Global purge latency (30-60s across all PoPs of all CDNs). Multi-CDN cache consistency — purge must propagate across all CDN providers. |

### Key Scaling Inflection Points

**Cache hit rate is king:**
```
At 100K RPS:
  95% cache hit rate → 5,000 RPS to origin     (manageable)
  90% cache hit rate → 10,000 RPS to origin    (need beefy origin)
  80% cache hit rate → 20,000 RPS to origin    (origin is bottleneck)

Every 1% improvement in cache hit rate reduces origin load by ~1,000 RPS.
At 1M RPS, 1% = 10,000 RPS difference.
```

**Thundering herd on popular content:**
```
Scenario: Homepage image TTL expires. 200 PoPs simultaneously request from origin.

Without mitigation:
  200 PoPs × 1 request = 200 concurrent requests to origin for same object

Mitigations:
  1. Origin shield with request coalescing → 1 request to origin
  2. TTL jitter: Add random offset to TTL (±10%)
     → PoPs expire at different times, spreading origin load
  3. Stale-while-revalidate: Serve stale while fetching
     → No user-facing latency spike during revalidation
  4. Background refresh: Proactively refresh popular content before TTL expires
```

**CDN egress costs at scale:**
```
1M RPS × 100KB average response = 100 GB/s egress = 8.64 PB/day

CDN egress pricing (approximate):
  Cloudflare: $0 (included in plan — this is their moat)
  CloudFront: $0.085/GB = ~$734,400/day at this scale
  Akamai:     Negotiated, but similar magnitude

This is why Netflix built Open Connect (custom CDN) and
Cloudflare's zero-egress model disrupted the industry.
```

---

## Trade-offs and Anti-patterns

### Caching Personalized Content Without Isolation

```
ANTI-PATTERN:
  GET /api/dashboard
  Response includes user-specific data
  Cache-Control: public, s-maxage=60

  → CDN caches User A's dashboard
  → User B requests /api/dashboard
  → CDN serves User A's data to User B
  → DATA LEAK (potentially PII, financial data)

FIX 1: Don't cache user-specific content at CDN
  Cache-Control: private, no-store

FIX 2: Use edge compute for personalization
  → CDN caches generic shell/template
  → Edge compute injects user-specific data
  → Each user sees personalized content, CDN caches are safe

FIX 3: Separate static from dynamic
  → Page shell (cached at CDN): /dashboard-shell.html
  → User data (not cached): /api/dashboard-data (Cache-Control: private)
  → Client-side JS assembles final page
```

### No Origin Shield

```
ANTI-PATTERN:
  CDN with 200+ PoPs, each fetching directly from origin on cache miss.

  New product image uploaded → purge old image → 200 PoPs expire
  → 200 simultaneous requests to origin
  → Origin returns 200 responses (same bytes, 200 times)
  → Wasted bandwidth, origin CPU, origin connections

FIX:
  Enable origin shield. All PoP cache misses go through a single
  shield node that coalesces requests. Origin sees 1 request, not 200.

  Cost: Additional latency on cache miss (~50ms for shield hop)
  Benefit: 100-200x reduction in origin load during cache events
```

### CDN as Security Theater

```
ANTI-PATTERN:
  "We're behind Cloudflare so we're protected from DDoS."
  But: origin IP is exposed via DNS history, certificate transparency,
  outbound email headers, or API responses.

  Attacker bypasses CDN → hits origin directly → DDoS succeeds.

CHECKLIST for proper CDN security:
  ✓ Origin IP not in DNS history (use new IP when adding CDN)
  ✓ Origin firewall allows ONLY CDN IP ranges
  ✓ No outbound services leak origin IP
  ✓ TLS certificate on origin doesn't expose it via CT logs
  ✓ Origin uses CDN-provided origin certificate (not public CA)
  ✓ Rate limiting at edge (not just at origin)
```

### Cache Invalidation as a Feature Dependency

```
ANTI-PATTERN:
  "When a product price changes, we purge the CDN cache and
  users see the new price within 5 seconds."

  Reality: Global purge takes 5-30 seconds. During that window,
  some users see old price, some see new. This is not a bug in
  the CDN — it's a fundamental property of distributed caches.

  If your business logic REQUIRES instant global consistency,
  CDN caching is the wrong tool.

DESIGN PRINCIPLE:
  Design for eventual consistency at the cache layer.
  If real-time accuracy matters, bypass CDN for that content.

  Example: Product price display → CDN cached (stale OK for 60s)
  Example: Cart checkout price  → Bypass CDN, read from database
           (stale price is NOT OK when charging money)
```

### Cookie-Polluted Cache Keys

```
ANTI-PATTERN:
  Origin sets: Set-Cookie: session_id=abc123
  CDN includes cookies in cache key by default.

  Result: Every user gets their own cache entry.
  1M users = 1M cache entries for the SAME content.
  Cache hit rate: effectively 0%.

FIX:
  Configure CDN to strip cookies from cache key for static assets.
  Only include cookies in cache key when content TRULY varies by cookie.

  Cloudflare: Page Rules → Cache Level: Everything, Ignore Query String
  CloudFront: Cache Policy → Cookies: None
  Fastly: Regex to strip cookies from cache key in VCL
```

### Over-Aggressive Caching Without Busting Strategy

```
ANTI-PATTERN:
  Cache-Control: public, max-age=31536000  (1 year)
  Applied to: /main.js (without content hash in filename)

  Deploy new code → filename is still /main.js
  → Users have old code cached for up to 1 year
  → Only fix: Tell users to hard-refresh (Ctrl+Shift+R)
  → Or purge CDN AND hope browser respects purge (it doesn't)

FIX:
  ALWAYS use content-hashed filenames for immutable caching.
  /main.js → /main.a3f4b2c1.js (hash of file contents)
  New deployment → /main.7de9c4f0.js (new hash, new URL)
  Old cached version is never stale — just unreferenced.
```

---

## Real-World Examples

### Netflix Open Connect

Netflix's custom CDN is the most extreme example of CDN optimization in production:

- **Architecture**: Custom hardware appliances (Open Connect Appliances — OCAs) placed directly inside ISP networks. Not rented rack space — dedicated Netflix boxes in ISP data centers.
- **Scale**: ~18,000 servers across ~6,000 locations in ~175 countries. Serves 100% of Netflix video traffic.
- **Why custom**: At Netflix's scale (~15% of all internet bandwidth), using a commercial CDN would cost billions annually. Building their own was cheaper.
- **How it works**: During off-peak hours, OCAs pre-fill content from Netflix's origin (AWS). During peak hours, all video serves from ISP-local OCAs. Zero egress from AWS for video delivery.
- **Fill strategy**: Popularity-based. Top 10% of content is placed on every OCA. Long-tail content is placed regionally based on predicted demand. A/B test thumbnails and trailers are pre-positioned before the experiment starts.
- **Failover**: If an OCA fails, traffic routes to the next-nearest OCA (possibly at a nearby ISP). If all local OCAs fail, traffic routes to regional OCAs, then to AWS origin as last resort.

### Cloudflare

- **Network**: 300+ cities, anycast-based. Every server in every city runs every Cloudflare service (no dedicated edge vs compute nodes — everything is everywhere).
- **Scale**: Handles over 20% of all web traffic. 57 million HTTP requests per second peak (2023).
- **Workers**: V8 isolate-based edge compute. Sub-millisecond cold start. KV store for edge state. Durable Objects for strongly consistent edge state. R2 for S3-compatible storage with zero egress.
- **Differentiation**: Zero egress fees (included in plan). This fundamentally disrupted CDN pricing and forced AWS/GCP to create competing products.
- **Tiered caching**: Argo Tiered Caching provides the origin shield pattern. Argo Smart Routing uses real-time network intelligence to route around congestion.

### Akamai

- **Network**: Oldest and largest CDN. 4,200+ PoPs in 1,400+ networks across 130+ countries. 365,000+ servers.
- **Scale**: Delivers 15-30% of all web traffic. Peak capacity exceeds 250 Tbps.
- **Enterprise focus**: Powers most Fortune 500 companies. Strong in media delivery (video streaming for major broadcasters), security (DDoS protection, WAF), and API acceleration.
- **EdgeWorkers**: Akamai's edge compute platform. JavaScript-based. Integrates with their CDN pipeline for request/response manipulation.
- **Linode integration**: Akamai acquired Linode (2022) to add cloud compute to their edge network, enabling full-stack edge applications.

### Vercel

- **Architecture**: Edge-first platform for frontend applications. Built on Cloudflare's network for edge delivery.
- **ISR (Incremental Static Regeneration)**: Pages are statically generated at build time, cached at edge, and regenerated in the background when stale. Combines static performance with dynamic freshness.
- **Edge Functions**: Run Next.js middleware at edge locations. Authentication, A/B routing, geolocation, and request rewriting happen at the edge before hitting serverless functions.
- **Image optimization**: On-demand image resizing and format conversion at the edge. Images are resized once, cached at edge, and served in optimal format (WebP/AVIF based on Accept header).

### Figma

- **Static assets**: Standard CDN delivery for the main application bundle, fonts, and images.
- **Multiplayer infrastructure**: WebSocket connections are routed through edge PoPs to the nearest backend. The PoP terminates TLS and routes to the regional server that owns the document's collaboration session.
- **Font delivery**: Custom font files are served via CDN with aggressive caching. Font subsetting reduces payload size.

---

## Named Design Patterns

This building block primarily enables the following architectural patterns:

### Scaling Reads

CDN is the **outermost cache layer** — the first line of defense against read traffic. Before a request touches your application servers, the CDN absorbs it.

```
Request flow with CDN as read-scaling layer:

User → CDN Edge (cache hit: ~85% of requests stop here)
     → Regional Cache (cache hit: ~10% of requests stop here)
     → Origin Shield (cache hit: ~4% of requests stop here)
     → Application Server (processes ~1% of original requests)
     → Database / Cache

Without CDN: Application servers must handle 100% of read traffic.
With CDN: Application servers handle ~1% of read traffic.
```

CDN read scaling is complementary to — not a replacement for — application-level caching (Redis/Memcached). The CDN handles the geographic distribution and bandwidth, while application caches handle computation-heavy read paths.

### Handling Large Blobs

CDN delivery for uploaded media, video segments, documents, and other large files:

```
Upload path (does NOT go through CDN):
  Client → Presigned URL → S3/GCS (direct upload)
  → Trigger processing pipeline (transcode, thumbnail, scan)
  → Store processed versions in blob storage

Delivery path (goes through CDN):
  Client → CDN Edge → S3/GCS origin (on cache miss)
  → CDN caches blob at edge
  → Subsequent requests served from edge

Key patterns:
  - Presigned URLs for upload (bypass CDN and application server)
  - Content-hashed filenames for CDN delivery (immutable caching)
  - HLS/DASH for video (segment-level caching)
  - Responsive images served via CDN with edge resize
```

---

## Appears In Design Exercises

| Exercise | How CDNs/Edge Is Used |
|----------|----------------------|
| [[08_high_level_design/12_cdn_design\|12: CDN Design]] | Core of the exercise — design the CDN itself. Cache hierarchy, origin shield, purge propagation, PoP selection, anycast routing. |
| [[08_high_level_design/16_video_transcoding\|16: Video Transcoding]] | HLS/DASH segment delivery from edge. Adaptive bitrate streaming. Manifest caching with short TTL, segment caching with long TTL. Pre-fill strategy for popular content. |
| [[08_high_level_design/01_figma_multiplayer\|01: Figma Multiplayer]] | Static asset delivery (JS bundle, fonts). Edge PoP for WebSocket proximity — TLS termination at edge reduces connection setup latency for real-time collaboration. |
| [[08_high_level_design/04_twitter_timeline\|04: Twitter Timeline]] | Image and video CDN for media-heavy feeds. Profile images cached at edge. Tweet media served via CDN with content-hashed URLs. |
| [[08_high_level_design/11_feature_flag_system\|11: Feature Flag System]] | Edge compute for flag evaluation. Flag rules cached at edge, evaluated at PoP level. Avoids round trip to flag service for every request. SSE/polling for flag updates to edge. |
| [[08_high_level_design/08_rag_enterprise_search\|08: RAG Enterprise Search]] | Document delivery from CDN. Cached search results for popular queries. Document thumbnails and previews served from edge. |
| [[08_high_level_design/15_ab_testing\|15: A/B Testing]] | Edge-based experiment assignment. User is assigned to variant at the edge using hash(user_id + experiment_id). No round trip to backend. Edge routes to appropriate content variant. |
| [[08_high_level_design/05_notification_system\|05: Notification System]] | Static assets for notification UI. Push notification payload construction at edge for reduced latency. |
| [[08_high_level_design/13_realtime_analytics\|13: Real-Time Analytics]] | Dashboard assets cached at CDN. Aggregated metrics cached with short TTL + stale-while-revalidate. |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | Chart library and trading UI static assets served from edge. Historical market data visualizations cached with short TTL. Research report PDFs delivered via CDN. |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | Static assets for the spreadsheet app (JS bundle, fonts, formula engine WASM). Shared template thumbnails cached at edge. Export file delivery (PDF/CSV) via CDN with presigned URLs. |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery Platform]] | Restaurant photos and menu images served from edge. Static assets for customer/courier apps. Geo-targeted promotional content cached at regional PoPs. |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking System]] | Event listing pages with venue images and promotional banners cached at edge. Ticket PDF delivery via CDN. Static seating charts served from PoPs. Cache invalidation on event updates (date changes, cancellations). |

---

## Connections

- **Theory foundations**:
  - [[02_networking/01_fundamentals/fundamentals|Module 02.01: Network Fundamentals]] — DNS resolution (how GeoDNS works), BGP routing (how anycast works), IP addressing, network topology. Understanding these is essential for reasoning about CDN routing decisions.
  - [[02_networking/03_application/application|Module 02.03: Application Layer]] — HTTP caching headers (Cache-Control, ETag, Vary), TLS handshake mechanics, HTTP/2 server push, HTTP/3 (QUIC) for improved CDN performance.
  - [[04_distributed_systems/02_replication/replication|Module 04.02: Replication]] — CDN caching is a form of read replication. Cache invalidation is the CDN equivalent of replica convergence. Eventual consistency models apply directly to CDN cache state.

- **Building blocks**:
  - [[07_building_blocks/02_caching|02: Caching]] — CDN is the outermost layer in the caching hierarchy: Browser → CDN → Application Cache (Redis) → Database Cache. Same invalidation principles apply at every layer. Cache-aside vs write-through patterns apply to CDN origin fetching.
  - [[07_building_blocks/09_blob_storage|09: Blob Storage]] — Blob storage (S3, GCS) is the typical origin for CDN-served static assets and media. Presigned URLs for uploads bypass the CDN; CDN serves the download path.
  - [[07_building_blocks/01_load_balancing|01: Load Balancing]] — GSLB and GeoDNS are shared infrastructure between CDN routing and global load balancing. Anycast is both a CDN routing mechanism and a load balancing technique. CDN PoP selection is a form of geographic load balancing.
  - [[07_building_blocks/08_rate_limiting|08: Rate Limiting]] — CDNs often implement rate limiting at the edge. Cloudflare Rate Limiting, CloudFront WAF rate rules. Edge-based rate limiting is more effective than origin-based because it stops abusive traffic before it consumes origin resources.
  - [[07_building_blocks/05_api_design|05: API Design]] — Cache-Control headers, ETags, and Vary headers are part of API design. API versioning affects CDN cache keys. GraphQL caching at CDN is harder than REST due to POST-based queries.

- **Textbook references**:
  - *High Performance Browser Networking* (Ilya Grigorik) — CDN mechanics, TLS optimization, HTTP/2 performance
  - *Designing Data-Intensive Applications* (Kleppmann), Ch. 5 — Replication concepts that parallel CDN cache distribution
  - Cloudflare Engineering Blog — Detailed posts on anycast, Workers architecture, cache internals
  - Netflix Tech Blog — Open Connect architecture, content delivery optimization, ISP partnerships
  - *Web Scalability for Startup Engineers* (Ejsmont) — CDN integration patterns for web applications
