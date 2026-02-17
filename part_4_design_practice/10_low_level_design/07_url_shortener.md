# Design: URL Shortener

## Brief

A URL shortener maps long URLs to short, unique codes and redirects visitors from the short URL to the original. The core challenge is generating unique short codes efficiently, storing the mapping durably, and serving redirects at minimal latency. It seems simple --- and that's exactly why it's a great interview exercise. The depth is in the details: encoding strategy, collision handling, analytics, expiration, and abuse prevention. Real-world systems: Bitly, TinyURL, t.co (Twitter), goo.gl (deprecated), and every company's internal link shortener.

## Requirements

### Functional

1. Given a long URL, generate a short code and return the short URL
2. Given a short code, redirect to the original long URL (HTTP 301 or 302)
3. Custom short codes (vanity URLs): allow user-specified codes if available
4. Expiration: URLs can have optional TTL after which they stop redirecting
5. Analytics: track click count, referrer, geographic distribution per short URL
6. Deduplication: the same long URL submitted twice may or may not return the same short code (configurable)

### Non-Functional

- **Redirect latency**: <10ms (cache hit), <50ms (cache miss + DB lookup)
- **Write throughput**: 1,000 new URLs per second
- **Read throughput**: 100K redirects per second (100:1 read:write ratio)
- **Short code length**: 7 characters minimum (base62 gives 62^7 ~ 3.5 trillion unique codes)
- **Availability**: 99.99% for redirects (reads are critical), 99.9% for creation (writes are less critical)
- **Durability**: once created, a URL mapping must not be lost

## API Design

Think about: What interface would consumers of this component use?

- **Create**: `POST /shorten` with body `{url, custom_code?, expires_at?}` returns `{short_url, code, created_at, expires_at}`
- **Redirect**: `GET /:code` returns HTTP 301/302 to original URL
- **Analytics**: `GET /analytics/:code` returns `{clicks, created_at, last_clicked, referrers, geo}`
- When should you use 301 (permanent redirect, browser caches) vs 302 (temporary redirect, no caching)? What are the analytics implications?
- How do you handle invalid/expired codes? (404? Custom error page? Redirect to homepage?)
- Authentication: should creating short URLs require an API key?

**Interviewer follow-up**: "If you use HTTP 301, the browser caches the redirect and never hits your service again. You lose analytics. How do you balance caching for performance with analytics accuracy?"

## Data Model

Think about: What internal state does this component maintain?

- What does the URL mapping record look like? (`code`, `original_url`, `created_at`, `expires_at`, `user_id`, `click_count`)
- Primary key: the short code. But do you also need an index on `original_url` for deduplication?
- Where do analytics events go? (Same table? Separate events table? Time-series DB? Async pipeline?)
- What's the storage per record? (~500 bytes for code + URL + metadata). For 1 billion URLs: ~500 GB.
- Cache layer: what do you cache? (code-to-URL mapping for redirects)

**Interviewer follow-up**: "You have 1 billion URL mappings. What's the optimal way to partition the data? By code hash? By creation date? What are the access patterns?"

## Key Algorithms

Think about: What are the core operations?

1. **Code generation --- base62 encoding of auto-increment ID**: Use a database auto-increment counter, encode as base62 (`a-z`, `A-Z`, `0-9`). Deterministic, no collisions, sequential. But: predictable (users can enumerate), requires a centralized counter.

2. **Code generation --- random base62 string**: Generate a random 7-character base62 string. Check for collision in DB. Retry if collision. With 3.5T possible codes and 1B used, collision probability is ~0.03%. But: requires existence check on every write.

3. **Code generation --- hash-based**: MD5/SHA256 the URL, take the first 7 characters of base62-encoded hash. Deterministic for same URL (natural deduplication). But: hash collisions require handling.

4. **Code generation --- pre-generated key pool**: Generate codes in bulk offline, store in a pool table. On creation, claim a code from the pool. Fast, no collision at creation time, no counter. But: requires pool replenishment, concurrent claiming needs atomicity.

5. **Redirect hot path**: Look up code in cache (Redis) -> return URL. Cache miss -> DB lookup -> populate cache -> return URL. What's the cache eviction policy? What's the TTL?

**Interviewer follow-up**: "If you have 10 application servers, how do you generate unique codes without a single-point-of-failure centralized counter? Discuss at least two approaches."

## Failure Scenarios

Think about: What can go wrong?

1. **Counter single point of failure**: If using auto-increment, the counter DB is a single point of failure. How do you make it HA? (Multiple counters with different strides? Snowflake-style ID generation?)
2. **Cache inconsistency**: URL is deleted but cache still has the mapping. User follows a link that should be expired. How do you handle expiration in the cache layer?
3. **Abuse**: Attacker creates millions of short URLs pointing to phishing sites. How do you rate-limit creation? How do you scan for malicious destinations?
4. **Hot short URLs**: One viral short URL gets 1M clicks/second. How do you prevent a single Redis key from becoming a hotspot? (Replicate? Fan-out? CDN-level caching?)
5. **Database failover during write**: A URL is created on the primary, but the primary fails before replication completes. The short code is issued to the user but the mapping is lost. How do you handle this?

**Interviewer follow-up**: "A URL shortener is essentially a giant key-value store with a write-once, read-many pattern. Why not just use DynamoDB or a similar NoSQL store? What would you gain and lose vs PostgreSQL?"

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The code generation strategy defines the architecture**: Auto-increment ID encoded to base62 is simplest but creates a centralized bottleneck (the counter). Random strings are decentralized but require collision checks. Hash-based is deterministic but handles collisions. Pre-generated pool is fastest at creation but requires background replenishment. In practice, most production shorteners use auto-increment (Bitly) or pre-generated pool approaches because collision handling is a solved problem. The choice dictates your partitioning, uniqueness, and scaling strategies.

2. **301 vs 302 is a business decision, not a technical one**: HTTP 301 (permanent redirect) tells the browser to cache the redirect forever --- subsequent visits never hit your servers. Great for performance, terrible for analytics. HTTP 302 (temporary redirect) forces the browser to check with your server every time --- you see every click but handle more traffic. Most analytics-focused shorteners use 302. Performance-focused internal shorteners use 301. Some use 301 with a JavaScript analytics pixel on the destination page as a compromise.

3. **The read:write ratio makes this a cache-first system**: With 100:1 read:write, redirects dominate. A Redis cache with code-to-URL mappings handles 99%+ of redirect traffic. The database serves as the durable source of truth, queried only on cache misses. For a 1 billion URL dataset, the hot set (frequently accessed URLs) is typically <1% of total URLs, so even a modest cache is highly effective. The system is fundamentally a lookup table with a fast cache in front.

4. **Base62 encoding is 7 characters for 3.5 trillion codes**: 62^7 = 3,521,614,606,208. If you generate 1,000 URLs per second, you won't exhaust the space for 111,000 years. The practical limit is not code space but storage and caching. 8 characters gives 218 trillion --- even more headroom. Don't over-engineer the code length; 7 characters is sufficient for any realistic scale.

5. **Analytics are the hard part, not the shortening**: The redirect itself is a simple key-value lookup. The analytics --- tracking every click with timestamp, referrer, IP, user agent, geographic location --- generates far more data and requires a different storage pattern. Click events should go to an append-only log (Kafka -> analytics pipeline) rather than incrementing a counter in the URL table. This decouples the fast redirect path from the heavier analytics processing.

6. **The interview trap is over-complicating it**: URL shorteners are deliberately simple to test whether you can reason cleanly about trade-offs without gold-plating. A candidate who proposes Kafka, Cassandra, and a microservice architecture for a URL shortener has missed the point. PostgreSQL + Redis + a single service handles billions of URLs. The depth is in the details --- code generation, caching, analytics pipeline, abuse prevention --- not in adding more boxes to the architecture diagram.

</details>

## Connections

- **Theory**: [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] --- B-tree primary key lookup powers the redirect
- **Theory**: [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]] --- write-once, read-many pattern favors B-tree over LSM
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] --- Redis cache for the redirect hot path
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] --- partitioning the URL table at billions of rows
- **Building block**: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] --- REST API design, 301 vs 302, rate limiting
- **Design exercise**: [[../08_high_level_design/04_twitter_timeline|Twitter Timeline]] --- t.co shortener embedded in every tweet
- **Deep dive**: [[../09_deep_dive_exercises/01_what_happens_when/postgres_insert|PostgreSQL INSERT]] --- the write path for creating a short URL (parse → WAL → heap → index)
- **Related**: [[03_distributed_rate_limiter|Distributed Rate Limiter]] --- rate limiting URL creation to prevent abuse
- **Related**: [[08_write_through_cache|Write-Through Cache]] --- cache consistency for URL mappings
