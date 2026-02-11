# Exercise: HTTP Analysis

## Objective
Understand HTTP request/response lifecycle, headers, and caching behavior.

## Exercise 1: Parse HTTP Requests

Analyze these HTTP requests and identify key components.

### Request A
```
GET /api/users/123 HTTP/1.1
Host: api.example.com
Authorization: Bearer eyJhbGciOiJIUzI1NiIs...
Accept: application/json
User-Agent: MyApp/1.0
Cache-Control: no-cache
```

**Questions**:
1. What resource is being requested?
2. What domain will this be sent to?
3. What type of authentication is used?
4. What response format does the client prefer?
5. Will this request use a cached response?

### Request B
```
POST /api/orders HTTP/1.1
Host: shop.example.com
Content-Type: application/json
Content-Length: 95

{"items": [{"id": "SKU123", "quantity": 2}], "shipping": "express"}
```

**Questions**:
1. Is this request idempotent?
2. What happens if this request is sent twice?
3. What does Content-Length indicate?
4. What response status code indicates success?

### Request C
```
PUT /documents/report.pdf HTTP/1.1
Host: storage.example.com
Content-Type: application/pdf
If-Match: "abc123"
Content-Length: 51200
```

**Questions**:
1. What does If-Match header do?
2. What happens if the ETag doesn't match?
3. Is PUT idempotent? Why?

## Exercise 2: Parse HTTP Responses

Analyze these responses:

### Response A
```
HTTP/1.1 200 OK
Date: Mon, 15 Jan 2024 10:30:00 GMT
Content-Type: application/json
Content-Length: 256
Cache-Control: max-age=3600
ETag: "v2-1234"
X-Request-Id: abc-123-def

{"id": 123, "name": "John Doe", "email": "john@example.com"}
```

**Questions**:
1. How long can this response be cached?
2. What's the purpose of the ETag?
3. What's the purpose of X-Request-Id?
4. How would a conditional request for this resource look?

### Response B
```
HTTP/1.1 301 Moved Permanently
Location: https://www.example.com/new-page
Content-Length: 0
```

**Questions**:
1. What should the client do?
2. Difference between 301 and 302?
3. Difference between 301 and 308?

### Response C
```
HTTP/1.1 429 Too Many Requests
Retry-After: 60
Content-Type: application/json

{"error": "Rate limit exceeded", "limit": 100, "window": "1m"}
```

**Questions**:
1. What happened?
2. What should the client do?
3. What design pattern is this implementing?

## Exercise 3: Caching Scenarios

For each scenario, determine if the cached response can be used:

### Scenario A
```
Cached response (received 30 minutes ago):
  Cache-Control: max-age=3600
  ETag: "abc123"

New request:
  GET /resource
  Cache-Control: no-cache
```

Can the cache serve the response directly? What must happen?

### Scenario B
```
Cached response (received 2 hours ago):
  Cache-Control: max-age=3600
  Last-Modified: Mon, 15 Jan 2024 08:00:00 GMT
```

Is the cached response fresh or stale? What should happen?

### Scenario C
```
Request:
  GET /user/profile
  Authorization: Bearer token123

Cached response:
  Cache-Control: max-age=3600, private
```

Can a shared cache (CDN/proxy) serve this? Why or why not?

### Scenario D
```
Request:
  GET /static/app.js

Cached response (30 seconds old):
  Cache-Control: max-age=31536000, immutable
  ETag: "v3-5678"
```

For how long can this be cached? What does "immutable" mean?

## Exercise 4: HTTP/2 Analysis

Compare HTTP/1.1 and HTTP/2 for this scenario:

A webpage needs to load:
- index.html
- style.css
- app.js
- logo.png
- 3 API calls

### HTTP/1.1 Analysis
```
Assumptions:
- 6 parallel connections per domain
- RTT = 50ms

Timeline:
Connection 1: TCP handshake (1 RTT) + GET index.html (1 RTT)
              Then GET style.css (1 RTT)
...
```

Calculate total time with HTTP/1.1.

### HTTP/2 Analysis
```
Assumptions:
- 1 connection, multiplexed
- RTT = 50ms

Timeline:
TCP handshake (1 RTT)
All 7 requests sent simultaneously
Responses stream back
```

Calculate total time with HTTP/2.

What's the speedup?

## Exercise 5: Real-World Debugging

### Scenario: Slow Page Load

```
User reports: "The website is slow"

Investigation with browser dev tools:
- DNS lookup: 150ms
- TCP connect: 200ms (to server in another continent)
- TLS handshake: 400ms (TLS 1.2)
- Time to First Byte: 800ms
- Content download: 50ms (small page)
- Total: ~1600ms
```

**Questions**:
1. What's the biggest contributor to latency?
2. How would HTTP/2 help? How much?
3. How would a CDN help?
4. How would TLS 1.3 help?
5. List 3 improvements in order of impact.

### Scenario: Cache Not Working

```
Request:
  GET /api/products

Response:
  HTTP/1.1 200 OK
  Cache-Control: max-age=300
  Vary: Authorization, Accept-Language

User complaint: "Every request goes to the server"
```

Why might caching not be working? How would you debug?

## Exercise 6: Design Challenges

### Challenge A: API Design
Design HTTP endpoints for a simple blog:
- List all posts
- Get single post
- Create post
- Update post
- Delete post
- List comments for a post

For each, specify:
- Method
- Path
- Request body (if any)
- Response status codes

### Challenge B: Caching Strategy
You have an e-commerce site with:
- Product pages (change rarely)
- Product prices (change daily)
- User cart (changes frequently, user-specific)
- Static assets (CSS, JS, images)

Design caching headers for each resource type.

### Challenge C: Rate Limiting
Design a rate limiting scheme for an API:
- 100 requests per minute per user
- 1000 requests per minute for the entire system
- Different limits for different endpoints

What headers would you use? How would clients handle 429 responses?

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1 Solutions

**Request A**:
1. /api/users/123
2. api.example.com
3. Bearer token (OAuth 2.0 / JWT)
4. application/json
5. No, Cache-Control: no-cache requires revalidation

**Request B**:
1. No, POST is not idempotent
2. Might create duplicate orders (need idempotency key)
3. Body is 95 bytes
4. 201 Created (or 200 OK)

**Request C**:
1. Only update if ETag matches (optimistic locking)
2. Server returns 412 Precondition Failed
3. Yes, same PUT produces same result

### Exercise 3 Solutions

**Scenario A**: Cache can't serve directly. Must revalidate:
```
GET /resource
If-None-Match: "abc123"
```
Server returns 304 if unchanged, or 200 with new content.

**Scenario B**: Stale (2 hours > 1 hour max-age). Must revalidate using If-Modified-Since.

**Scenario C**: No, "private" means only browser can cache, not shared caches. Authorization header also makes it private by default.

**Scenario D**: Can be cached for 1 year (31536000 seconds). "immutable" means don't bother revalidating even if user refreshes.

### Exercise 5 Solutions

**Slow Page Load**:
1. TLS handshake (400ms) and TCP connect (200ms) are biggest
2. HTTP/2 allows multiplexing but doesn't help these specific issues
3. CDN: Reduces RTT dramatically (server closer to user)
4. TLS 1.3: 1-RTT handshake vs 2-RTT for TLS 1.2 (saves ~200ms)
5. Improvements:
   1. CDN (biggest impact on all RTT-based delays)
   2. TLS 1.3 (halve TLS handshake)
   3. Preconnect hints for critical domains

**Cache Not Working**:
- Vary: Authorization means different cache entry per user
- If Authorization header is always different, no cache hits
- Debug: Check if Authorization header is consistent

### Exercise 6 Solutions

**Challenge A: Blog API**:
```
GET  /posts              -> 200 (list of posts)
GET  /posts/:id          -> 200 (single post), 404 (not found)
POST /posts              -> 201 (created), 400 (invalid)
PUT  /posts/:id          -> 200 (updated), 404 (not found)
DELETE /posts/:id        -> 204 (deleted), 404 (not found)
GET  /posts/:id/comments -> 200 (list of comments)
```

**Challenge B: Caching**:
```
Product pages: Cache-Control: public, max-age=86400, stale-while-revalidate=3600
Product prices: Cache-Control: public, max-age=300 (or use Vary header)
User cart: Cache-Control: private, no-store
Static assets: Cache-Control: public, max-age=31536000, immutable
              (use content hash in filename)
```

</details>
