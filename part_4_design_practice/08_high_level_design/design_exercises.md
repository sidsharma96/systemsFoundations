# System Design Exercises

Practice problems to apply system design concepts. For each problem, follow the design process:
1. Requirements clarification
2. Estimation
3. High-level design
4. Deep dive
5. Trade-offs discussion

---

## Exercise 1: Pastebin

Design a system like Pastebin where users can:
- Paste text and get a unique URL
- Access paste via URL
- Optional: Expiration, syntax highlighting

**Hints to consider**:
- How to generate unique URLs?
- Storage strategy for text content?
- How to handle hot pastes?
- Expiration cleanup mechanism?

---

## Exercise 2: Instagram

Design a photo-sharing social network:
- Post photos with captions
- Follow users
- News feed of followed users' posts
- Like and comment on posts

**Hints to consider**:
- Photo storage and delivery (CDN)
- Feed generation strategy
- Handling celebrity users
- Real-time updates for likes

---

## Exercise 3: Web Crawler

Design a web crawler that:
- Crawls the entire web
- Respects robots.txt
- Handles politeness (rate limiting per domain)
- Detects duplicates

**Hints to consider**:
- URL frontier management
- Distributed crawling
- Duplicate detection (URL and content)
- Handling different content types

---

## Exercise 4: Notification System

Design a notification service that:
- Sends push, email, SMS notifications
- Handles priorities (urgent vs normal)
- Respects user preferences
- Tracks delivery status

**Hints to consider**:
- Message queue architecture
- Rate limiting per user
- Retry strategies
- Analytics and monitoring

---

## Exercise 5: Typeahead/Autocomplete

Design an autocomplete system:
- Suggest as user types
- Personalized suggestions
- Handle misspellings
- Multi-language support

**Hints to consider**:
- Trie data structure
- Ranking suggestions
- Caching popular prefixes
- Real-time updates from user behavior

---

## Exercise 6: Distributed File Storage

Design a system like Google Drive:
- Upload/download files
- Share with others
- Sync across devices
- Version history

**Hints to consider**:
- File chunking for large files
- Delta sync for efficiency
- Conflict resolution
- Metadata vs content storage

---

## Exercise 7: Ticket Booking System

Design a concert/movie ticket booking system:
- View available seats
- Reserve seats (temporary hold)
- Purchase tickets
- Handle concurrent bookings

**Hints to consider**:
- Seat locking strategy
- Handling reservation expiry
- Double booking prevention
- Peak traffic handling

---

## Exercise 8: Video Streaming

Design a video streaming platform:
- Upload videos
- Stream to viewers
- Adaptive bitrate
- Live streaming

**Hints to consider**:
- Video transcoding pipeline
- CDN strategy
- Chunk-based delivery
- Live vs on-demand architecture

---

## Exercise 9: Location-Based Service

Design a nearby places service:
- Find restaurants/attractions near location
- Search with filters
- Real-time updates (open/closed)
- User reviews

**Hints to consider**:
- Geospatial indexing (Geohash, Quadtree)
- Search ranking factors
- Caching strategy for locations
- Handling location updates

---

## Exercise 10: Distributed Task Scheduler

Design a job scheduling system:
- Schedule one-time and recurring jobs
- At-least-once execution
- Handle failures and retries
- Distributed across machines

**Hints to consider**:
- Job storage and state machine
- Time-based triggering
- Worker pool management
- Exactly-once vs at-least-once

---

## How to Approach

### For each exercise:

**Step 1: Ask clarifying questions**
- What scale? (users, data size)
- What latency requirements?
- What's the read/write ratio?
- What consistency level needed?

**Step 2: Make estimations**
- Daily active users
- Requests per second
- Storage per year
- Bandwidth requirements

**Step 3: Draw high-level design**
- Major components
- Data flow
- API endpoints

**Step 4: Dive into critical components**
- Database schema
- Caching strategy
- Scaling approach

**Step 5: Discuss trade-offs**
- Consistency vs availability
- Latency vs throughput
- Cost vs performance

---

## Sample Solution: Pastebin

### Requirements
- 10M new pastes/day
- 100M reads/day (10:1 read/write)
- Max paste size: 10 MB
- Paste retention: 10 years

### Estimation
```
Write QPS: 10M / 86400 ≈ 120/sec
Read QPS: ≈ 1200/sec
Storage/day: 10M * 10KB avg = 100 GB
Storage/10 years: 365 TB
```

### High-Level Design
```
         +-> Write Service -> DB (pastes)
         |       |
LB ------+       +-> Object Storage (content)
         |
         +-> Read Service -> Cache -> DB
                               |
                               +-> CDN
```

### Key Decisions

**URL Generation**: Base62 encoded counter (7 chars = 3.5T URLs)

**Storage**:
- Metadata in SQL: id, short_url, created_at, expires_at
- Content in object storage (S3): cheap, scalable

**Caching**:
- Hot pastes in Redis
- 80/20 rule: cache 20% of daily pastes

### API Design
```
POST /api/paste
  Body: {content: "...", expiry: "1d"}
  Response: {url: "https://paste.example/abc123"}

GET /api/paste/{id}
  Response: {content: "...", created_at: "..."}
```

### Trade-offs
- Custom URLs: Requires uniqueness check, complicates generation
- Expiration: Background job to clean up, or lazy deletion
- Analytics: Adds write on every read, consider sampling
