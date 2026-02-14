# Production Debugging Scenarios

Five structured debugging scenarios that simulate real production incidents. Each scenario provides the symptoms and monitoring data an on-call engineer would see, then walks you through a systematic debugging process.

**How to use these scenarios:**
1. Read **The Symptom** and **The Monitoring Data** sections
2. Stop and work through **Your Task** before reading further — form your own hypotheses
3. Then read the **Guided Debugging Walkthrough** to see how an experienced engineer would approach it
4. Compare your reasoning to the **Root Cause** and **Key Insights**

These scenarios build the diagnostic reasoning you need for on-call rotations, debugging interviews, and the "Your System Is Broken" exercises in [[../../../../part_4_design_practice/09_deep_dive_exercises/deep_dive_exercises|Module 09]].

---

## Scenario 1: The p99 Latency Spike

### The Symptom

You are on-call for the social feed service. At 2:17 PM, PagerDuty fires:

```
[FIRING] feed-api-p99-latency
Severity: warning
Service: feed-api
Metric: http_request_duration_seconds{endpoint="/api/feed"} p99 > 1000ms for 5m
Current value: 2,412ms
Threshold: 1,000ms
Dashboard: https://grafana.internal/d/feed-api
```

You open the Grafana dashboard and see this:

```
Feed API Latency — /api/feed (last 1 hour)
=============================================================

 Latency (ms)
 2500 |                                    .......p99........
 2000 |                                  ..
 1500 |                                .
 1000 |-----threshold-----------------.---------------------
  500 |
  200 | ......p99..............p99...
  100 |
   50 | ......p50..............p50.....p50...................
    0 |_____________________________________________________
      1:45    1:55    2:05    2:15    2:25    2:35    2:45
                                ^
                            deployment
                            feed-api v2.14.3
                            at 2:12 PM
```

Key observations from the dashboard:
- **p50 latency**: barely moved — 45ms before, 52ms after
- **p99 latency**: jumped from 200ms to 2,412ms at approximately 2:15 PM
- **p999 latency**: 4,800ms (not shown on main dashboard, checked manually)
- **Error rate**: 0.3% (unchanged from baseline)
- **Request rate**: 1,200 req/s (normal for this time of day)
- **HTTP 200 responses**: 99.7% (normal)

### The Monitoring Data

**Deployment log** (from CI/CD):
```
2:12:03 PM  Deployment started: feed-api v2.14.3
2:12:45 PM  Rolling update: 2/8 pods updated
2:13:22 PM  Rolling update: 4/8 pods updated
2:14:01 PM  Rolling update: 6/8 pods updated
2:14:38 PM  Rolling update: 8/8 pods updated — complete
2:14:40 PM  Health checks passing on all 8 pods
```

**Changelog for v2.14.3** (from Git):
```
- feat: add muted-users filter to feed generation
- fix: correct timezone handling in feed cursor pagination
- chore: bump dependencies
```

**Application logs** (sampled):
```
2:16:42 INFO  [feed-api-pod-3] request_id=abc123 user_id=9182734
  endpoint=/api/feed latency_ms=2847 follower_count=1247
  db_queries=1249 cache_hit=false

2:16:42 INFO  [feed-api-pod-5] request_id=def456 user_id=4421098
  endpoint=/api/feed latency_ms=38 follower_count=82
  db_queries=3 cache_hit=true

2:16:43 INFO  [feed-api-pod-1] request_id=ghi789 user_id=7735201
  endpoint=/api/feed latency_ms=3102 follower_count=983
  db_queries=985 cache_hit=false
```

**Database metrics** (PostgreSQL):
```
Active connections:   142 / 200 max  (was 85 before deployment)
Queries per second:   8,400          (was 2,100 before deployment)
Average query time:   2.1ms          (unchanged)
Slow query log:       no queries > 100ms individually
```

**Trace waterfall** for a slow request (request_id=abc123):
```
[feed-api] GET /api/feed                            ----2847ms---->
  |
  +--[feed-api] authenticate_user                   --2ms-->
  |
  +--[feed-api] get_follower_list                   --12ms-->
  |     |
  |     +--[postgres] SELECT followers              --8ms-->
  |
  +--[feed-api] check_muted_users                   ------2801ms------->
  |     |
  |     +--[postgres] SELECT is_muted (user 1)      --2ms-->
  |     +--[postgres] SELECT is_muted (user 2)      --2ms-->
  |     +--[postgres] SELECT is_muted (user 3)      --2ms-->
  |     |   ... (1,247 individual queries)
  |     +--[postgres] SELECT is_muted (user 1247)   --2ms-->
  |
  +--[feed-api] rank_and_assemble_feed              --32ms-->
```

### Your Task

Walk through your debugging approach:
1. What data do you check first?
2. What hypotheses do you form from the initial symptom (p99 moved, p50 didn't)?
3. How do you narrow down to the root cause?
4. What would you do to mitigate immediately?

Stop and think through this before reading the walkthrough.

### Guided Debugging Walkthrough

**Step 1: Characterize the problem precisely.**

The first thing a disciplined debugger does is resist the urge to jump into logs. Instead, characterize the problem:
- *What* changed? p99 latency jumped 12x. p50 barely moved.
- *When* did it start? Approximately 2:15 PM.
- *What else changed at that time?* A deployment completed at 2:14 PM.
- *Who is affected?* Only a subset of requests — p50 is fine, so the median user is unaffected.

The p99-vs-p50 divergence is the critical signal. If all requests were slower, both percentiles would move. When only p99 moves, it means a *subset* of requests got dramatically slower while most requests are fine. Your first hypothesis should be: **something about a specific subset of requests triggers the slow path.**

**Step 2: Correlate with changes.**

The timeline is clear: deployment at 2:12-2:14 PM, latency spike at 2:15 PM. This is the strongest signal you have — always check for recent deployments, config changes, and infrastructure changes first.

Read the changelog: "add muted-users filter to feed generation." This is a new code path in the exact endpoint that's alerting. High suspicion.

**Step 3: Look at the distribution of slow requests.**

Check the application logs for a pattern. Compare the slow requests vs fast requests:

| Request | Latency | Follower Count | DB Queries |
|---------|---------|----------------|------------|
| abc123 | 2,847ms | 1,247 | 1,249 |
| def456 | 38ms | 82 | 3 |
| ghi789 | 3,102ms | 983 | 985 |

The pattern jumps out: **db_queries is approximately equal to follower_count**, and latency correlates with both. The fast request has 82 followers and 3 queries (the expected number for the old code path). The slow requests have 1,000+ followers and 1,000+ queries.

This is the classic **N+1 query pattern**: one query to get the follower list, then one query *per follower* to check something.

**Step 4: Confirm with traces.**

The trace waterfall confirms it. The `check_muted_users` span takes 2,801ms and contains 1,247 sequential database queries, each taking approximately 2ms. The math checks out: 1,247 queries x 2ms = approximately 2,494ms of serial database time, plus overhead.

**Step 5: Understand why only p99 is affected.**

Run a quick query on your user base: what percentage of users have more than 500 followers? Answer: approximately 5%. These power users trigger the slow N+1 path. The remaining 95% of users have fewer followers, so their `check_muted_users` path is fast enough to stay under the radar. This is why p99 (top 1% slowest) moved dramatically while p50 (median) barely changed.

**Step 6: Identify the fix.**

The immediate mitigation is a rollback to v2.14.2. The proper fix is to replace the N+1 pattern with a single batch query:

```sql
-- N+1 pattern (current, broken):
SELECT is_muted FROM muted_users WHERE user_id = $1 AND muted_id = $2;
-- Called 1,247 times in a loop

-- Batch pattern (correct):
SELECT muted_id FROM muted_users
WHERE user_id = $1 AND muted_id = ANY($2::bigint[]);
-- Called once with an array of 1,247 IDs
```

The batch query returns in approximately 8ms regardless of follower count.

### Root Cause

Deployment v2.14.3 introduced a "muted users" filter in the feed generation code path. For each follower, it executes a separate database query to check if that follower is muted. For users with many followers (approximately 5% of the user base, those with 500+ followers), this creates an N+1 query pattern: 1 query to get the follower list + N queries to check mute status. Each individual query is fast (2ms), so it does not appear in the slow query log, but 1,000+ sequential 2ms queries add up to seconds of latency.

<details>
<summary><strong>Key Insights</strong></summary>

1. **p99 vs p50 divergence always points to a bimodal distribution.** When p99 spikes but p50 holds steady, you are looking at a subset of requests hitting a different code path. The debugging question becomes: "What is different about the slow requests?" Look for user attributes (follower count, account age, feature flags), request parameters (payload size, query complexity), or data characteristics (hot keys, large result sets).

2. **N+1 queries are invisible in average database metrics.** Each individual query is fast (2ms), so it never appears in the slow query log. The database's average query time does not change. But the *number* of queries per request explodes, which shows up as increased queries-per-second and connection pressure. Always log and monitor **query count per request**, not just individual query duration.

3. **Deployment correlation is the single highest-value first check.** Before diving into traces, logs, or profiling, ask: "What changed?" Check deployments, config changes, infrastructure changes, and upstream/downstream deployments. In most production environments, the majority of incidents correlate with a recent change. The timestamp correlation between the 2:14 PM deployment completion and the 2:15 PM latency spike is the strongest signal.

4. **Structured logs with request-level metadata are essential.** The logs that made this diagnosis fast included `follower_count` and `db_queries` per request. Without these, you would be left guessing why some requests are slow. Log the dimensions that segment your traffic: user tier, feature flags enabled, payload size, cache hit/miss, query count.

5. **Individual queries being fast does not mean the code path is fast.** This is the N+1 trap. Code review should catch this: any database query inside a loop is a red flag. Automated N+1 detection tools (like `bullet` for Rails or custom middleware that counts queries per request) can prevent this class of issue entirely.

</details>

### Connection

- **[[../../01_monitoring_metrics/monitoring_metrics|Module 06.01 — Monitoring & Metrics]]**: Percentile behavior — why p99 and p50 can diverge and what that means
- **[[../../../../part_1_foundations/03_databases/02_indexing/indexing|Module 03.02 — Indexing]]**: Query patterns, batch queries vs sequential queries, EXPLAIN ANALYZE
- **[[../../../../part_1_foundations/03_databases/03_transactions/transactions|Module 03.03 — Transactions]]**: Connection pool pressure from excessive queries
- **[[../../03_operational_patterns/operational_patterns|Module 06.03 — Operational Patterns]]**: Rollback as immediate mitigation, canary deployments to catch this earlier

---

## Scenario 2: Slow Database Query After Schema Change

### The Symptom

Your team manages the order management service. On Monday morning, the DBA applied a planned schema migration to add a new composite index to the `orders` table. The index was designed to speed up a new feature's queries. Thirty minutes after the migration, the operations team escalates:

```
[FIRING] orders-dashboard-latency
Severity: critical
Service: orders-dashboard
Metric: pg_query_duration{query="dashboard_summary"} p95 > 200ms for 10m
Current value: 812ms
Threshold: 200ms
Previous baseline: 15ms
```

The Grafana panel for the critical dashboard query:

```
Dashboard Summary Query Latency (last 4 hours)
=============================================================

 Latency (ms)
 900 |                              ...p95.................
 800 |                             .
 700 |                            .
 600 |                           .
 500 |                          .
 400 |                        ..
 300 |                      ..
 200 |---threshold--------..----------------------------
 100 |
  15 | ......p95.........
   0 |_____________________________________________________
      6:00    7:00    8:00    9:00    10:00   11:00
                          ^
                      migration applied
                      at 8:15 AM
```

The team is confused: the new index was supposed to *help* performance, not hurt it.

### The Monitoring Data

**Schema migration applied:**
```sql
-- Migration: add composite index for new order-status-timeline feature
CREATE INDEX CONCURRENTLY idx_orders_user_status_created
ON orders (user_id, status, created_at DESC);

-- This index was designed for queries like:
-- SELECT * FROM orders
-- WHERE user_id = $1 AND status = $2
-- ORDER BY created_at DESC LIMIT 20;
```

**Existing indexes on the `orders` table (before migration):**
```
idx_orders_pkey           (id)                  -- primary key
idx_orders_user_id        (user_id)             -- lookups by user
idx_orders_created_at     (created_at)          -- range queries on date
idx_orders_status         (status)              -- filter by status
```

**The slow query** (the dashboard summary query):
```sql
-- Dashboard summary: count of orders in the last 24 hours, grouped by status
SELECT status, COUNT(*) as order_count
FROM orders
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY status;
```

**EXPLAIN ANALYZE before the migration** (retrieved from query log history):
```
GroupAggregate  (cost=0.56..8234.12 rows=5 width=12)
                (actual time=0.892..14.231 rows=5 loops=1)
  Group Key: status
  ->  Index Scan using idx_orders_created_at on orders
        (cost=0.56..8012.34 rows=44521 width=4)
        (actual time=0.034..11.892 rows=43872 loops=1)
        Index Cond: (created_at > (now() - '24:00:00'::interval))
Planning Time: 0.218 ms
Execution Time: 14.287 ms
```

**EXPLAIN ANALYZE after the migration:**
```
GroupAggregate  (cost=0.56..142891.23 rows=5 width=12)
                (actual time=12.441..811.203 rows=5 loops=1)
  Group Key: status
  ->  Index Scan using idx_orders_user_status_created on orders
        (cost=0.56..141234.56 rows=44521 width=4)
        (actual time=12.102..798.445 rows=43872 loops=1)
        Filter: (created_at > (now() - '24:00:00'::interval))
        Rows Removed by Filter: 2847293
Planning Time: 0.312 ms
Execution Time: 811.445 ms
```

**PostgreSQL statistics:**
```
Table: orders
  Total rows: ~12,000,000
  Rows in last 24 hours: ~44,000
  Distinct user_id values: ~2,100,000
  Distinct status values: 5

pg_stat_user_indexes (relevant rows):
  idx_orders_created_at          | idx_scan: 14,291 | idx_tup_read: 623,410
  idx_orders_user_status_created | idx_scan: 28,441 | idx_tup_read: 84,291,033
  idx_orders_user_id             | idx_scan: 91,203 | idx_tup_read: 412,891
  idx_orders_status              | idx_scan: 2,102  | idx_tup_read: 9,283
```

**Database server metrics:**
```
CPU usage:        45% (was 22%)
I/O read bytes:   380 MB/min (was 85 MB/min)
Shared buffers hit ratio: 71% (was 94%)
```

### Your Task

Walk through your debugging approach:
1. Both EXPLAIN ANALYZE outputs return 43,872 rows. Why is one 55x slower?
2. What is fundamentally different about how the two index scans work?
3. Why did PostgreSQL choose the new (worse) index?
4. What is the immediate fix? What is the long-term fix?

Stop and think through this before reading the walkthrough.

### Guided Debugging Walkthrough

**Step 1: Compare the two EXPLAIN ANALYZE outputs carefully.**

Both queries return the same 43,872 rows (correct, nothing changed in the data). But look at the differences:

Before (using `idx_orders_created_at`):
```
Index Scan using idx_orders_created_at
  Index Cond: (created_at > ...)
  -- No "Filter" line. No "Rows Removed by Filter"
```

After (using `idx_orders_user_status_created`):
```
Index Scan using idx_orders_user_status_created
  Filter: (created_at > ...)
  Rows Removed by Filter: 2,847,293
```

The critical difference is **Index Cond vs Filter**:
- **Index Cond** means the condition is applied *within the index scan itself* — the database navigates the index B-tree directly to the matching entries. It only reads the relevant index entries.
- **Filter** means the database reads index entries and then *applies the filter after reading each one*. It reads far more entries than it needs and discards most of them.

**Step 2: Understand why the composite index cannot use `created_at` efficiently.**

The new composite index is on `(user_id, status, created_at DESC)`. In a B-tree index, data is sorted lexicographically by the columns in order. This means:

```
Index structure (conceptual):
  user_1, cancelled, 2024-01-15
  user_1, cancelled, 2024-01-03
  user_1, delivered,  2024-01-14
  user_1, delivered,  2024-01-02
  user_1, pending,    2024-01-15
  user_2, cancelled, 2024-01-14
  user_2, delivered,  2024-01-15
  ...
```

The entries for `created_at > yesterday` are scattered throughout the entire index — they are not contiguous. To find all recent orders, the database would have to scan every `user_id` and every `status` combination to check the `created_at` value. This is the **leftmost prefix rule**: a composite index on `(A, B, C)` can efficiently look up queries that filter on `A`, `(A, B)`, or `(A, B, C)`, but it *cannot* efficiently look up queries that only filter on `C`.

The old index on `(created_at)` alone is perfect for this query: all entries where `created_at > yesterday` are contiguous in the index, so the database navigates directly to the right spot and scans forward.

**Step 3: Understand why PostgreSQL chose the wrong index.**

PostgreSQL's query planner uses cost-based optimization. It estimates the cost of different plans and picks the cheapest one. The planner saw that `idx_orders_user_status_created` contains the `created_at` column and estimated that it could use this index. The planner's cost estimate was lower for the new index because of an incorrect selectivity estimate — the planner underestimated how many rows it would need to filter out.

This happens because the planner's statistics (from `ANALYZE`) may not accurately model the correlation between columns in the composite index. The planner thought: "This index has `created_at`, and it's a newer, more specific index — it might be more selective." It was wrong.

You can verify by checking:
```sql
-- See the planner's estimates vs actuals
EXPLAIN (ANALYZE, BUFFERS) SELECT status, COUNT(*)
FROM orders WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY status;
```

The `Rows Removed by Filter: 2,847,293` line confirms the planner's mistake — it expected to filter out far fewer rows.

**Step 4: Verify with pg_stat_user_indexes.**

The statistics show `idx_orders_user_status_created` has `idx_tup_read: 84,291,033` — it's reading 84 million index tuples. Meanwhile, `idx_orders_created_at` usage dropped (its `idx_scan` count would have been much higher before the migration).

**Step 5: Apply the fix.**

Immediate fix — force the query to use the correct index:
```sql
-- Option 1: Use a planner hint (via pg_hint_plan extension)
/*+ IndexScan(orders idx_orders_created_at) */
SELECT status, COUNT(*) FROM orders
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY status;

-- Option 2: Temporarily disable the problematic index for this query
-- by setting planner cost parameters
SET enable_indexscan = off;  -- too broad, not recommended

-- Option 3 (best immediate fix): Update statistics
ANALYZE orders;
-- Then if still wrong, set statistics target higher:
ALTER TABLE orders ALTER COLUMN created_at SET STATISTICS 1000;
ANALYZE orders;
```

Long-term fixes:
- Run `ANALYZE` after creating new indexes so the planner has accurate statistics
- Use `pg_hint_plan` for critical queries where the planner's choice must be stable
- Add the dashboard query to a query regression test suite that checks EXPLAIN plans
- Consider making the old index a *covering index* to make it even more attractive to the planner:
  ```sql
  CREATE INDEX idx_orders_created_at_covering
  ON orders (created_at) INCLUDE (status);
  ```
  This allows an index-only scan (no table access needed) and makes the planner strongly prefer it.

### Root Cause

The PostgreSQL query planner switched from the optimal single-column index `idx_orders_created_at` to the new composite index `idx_orders_user_status_created` for a query that only filters on `created_at`. Because `created_at` is the *third* column in the composite index (not the first), the index cannot efficiently seek to the matching entries. Instead, it scans a large portion of the index and applies the `created_at` filter *after* reading each entry, discarding 2.8 million rows. The old single-column index on `created_at` could seek directly to the right position, reading only the 44,000 matching entries.

<details>
<summary><strong>Key Insights</strong></summary>

1. **Adding indexes can make queries slower.** This is counterintuitive but common. The query planner may choose a new index that is *worse* for an existing query, even though the new index was designed for a different query. Always check the EXPLAIN plans for existing critical queries *before and after* adding new indexes. Consider maintaining a catalog of critical queries with their expected plans.

2. **The leftmost prefix rule is fundamental to composite indexes.** A composite index on `(A, B, C)` is useful for queries filtering on `A`, or `(A, B)`, or `(A, B, C)`. It is *not* useful for queries filtering only on `B` or only on `C`, because the matching entries are scattered throughout the index. This is the B-tree's sorting guarantee: data is sorted by `A` first, then by `B` within each `A` value, then by `C` within each `(A, B)` pair. You can connect this directly to the B-tree implementation from [[../../../../part_1_foundations/03_databases/02_indexing/indexing|Module 03.02]].

3. **EXPLAIN ANALYZE is the single most important database debugging tool.** The difference between `Index Cond` (efficient: condition pushed into the index scan) and `Filter` (inefficient: condition applied after reading from the index) is the key signal. `Rows Removed by Filter` tells you exactly how much wasted work is happening. Always compare estimated rows vs actual rows — large discrepancies indicate stale statistics.

4. **`pg_stat_user_indexes` reveals index usage patterns.** The `idx_tup_read` column shows how many index entries each index reads. A high `idx_tup_read` relative to useful rows returned is a sign of an inefficient index scan. After schema changes, monitor this table to see if index usage patterns shifted unexpectedly.

5. **Run `ANALYZE` after schema changes.** PostgreSQL's query planner depends on accurate table and column statistics. After adding or dropping indexes, always run `ANALYZE` on the affected table. For critical tables, consider increasing the statistics target (`ALTER TABLE ... ALTER COLUMN ... SET STATISTICS 1000`) for columns used in WHERE clauses and join conditions.

</details>

### Connection

- **[[../../../../part_1_foundations/03_databases/02_indexing/indexing|Module 03.02 — Indexing]]**: B-tree structure, composite index column ordering, the leftmost prefix rule
- **[[../../../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03.01 — Storage Engines]]**: Page-level I/O — why reading 2.8M index entries is expensive (each requires page access)
- **[[../../01_monitoring_metrics/monitoring_metrics|Module 06.01 — Monitoring & Metrics]]**: Database metrics — connection count, queries per second, buffer hit ratio
- **[[../../03_operational_patterns/operational_patterns|Module 06.03 — Operational Patterns]]**: Schema change processes — always have a rollback plan for migrations

---

## Scenario 3: Intermittent 503s from a Downstream Service

### The Symptom

Your user-facing API (`checkout-api`) returns HTTP 503 errors to approximately 3% of requests. Customer support is fielding complaints about intermittent checkout failures. The alert:

```
[FIRING] checkout-api-error-rate
Severity: critical
Service: checkout-api
Metric: http_responses_total{status="503"} / http_responses_total > 2% for 15m
Current value: 3.1%
Threshold: 2%
Impact: ~37 failed checkouts per minute
```

The error rate dashboard:

```
Checkout API Error Rate (last 2 hours)
=============================================================

 Error %
 5.0 |       .                    .
 4.0 |      . .        .        . .     .
 3.0 |  .. .   . . .. . . ..  ..   . .. . .  .. .
 2.0 |---threshold-------------------------------------------
 1.0 | .         .        .               .
 0.5 |
 0.0 |_____________________________________________________
      10:00   10:30   11:00   11:30   12:00   12:30
```

The pattern is noisy — error rate bounces between 1% and 5%, not a clean step function.

### The Monitoring Data

**Application error logs** (checkout-api):
```
11:14:22 ERROR [checkout-api-pod-2] request_id=r8812
  Failed to get recommendations: context deadline exceeded
  downstream_service=recommendation-service
  timeout=5000ms
  action=returning_503_to_client

11:14:23 ERROR [checkout-api-pod-5] request_id=r8815
  Failed to get recommendations: context deadline exceeded
  downstream_service=recommendation-service
  timeout=5000ms
  action=returning_503_to_client

11:14:24 INFO  [checkout-api-pod-1] request_id=r8818
  Recommendations fetched successfully
  downstream_service=recommendation-service
  latency_ms=72
```

All 503s are caused by timeouts calling the recommendation service. Some requests succeed normally (72ms). Others timeout after 5 seconds.

**Recommendation service dashboard** (aggregate across all 3 replicas):
```
Recommendation Service — Aggregate Metrics
=============================================================

Request rate:  450 req/s (normal)
Error rate:    0.1% (normal — within SLO)
p50 latency:   35ms (normal)
p95 latency:   62ms (normal)
p99 latency:   80ms (normal)
CPU usage:     45% (normal)
Memory usage:  3.2GB / 8GB (normal)
```

The recommendation service looks perfectly healthy by every aggregate metric.

**Checkout-api's client-side metrics** for calls to recommendation service:
```
Outbound calls to recommendation-service:
  Success rate:   97.1%
  Timeout rate:   2.9% (these become the 503s)
  p50 latency:    38ms
  p99 latency:    5001ms (hitting the 5s timeout)

  By target pod (from service mesh / Envoy sidecar):
    recommendation-pod-0:  success=99.8%  p99=78ms
    recommendation-pod-1:  success=99.9%  p99=71ms
    recommendation-pod-2:  success=91.2%  p99=5001ms    <--- !!!
```

**Recommendation-pod-2 specific metrics:**
```
CPU usage:     42% (normal)
Memory usage:  3.1GB / 8GB (normal)
Network I/O:   normal
Disk I/O:
  Read latency p50:   0.4ms (normal)
  Read latency p99:   8,420ms    <--- !!!
  Read IOPS:          120 (normal count, but some are very slow)
  Disk errors:        12 in last hour (from dmesg)
```

**dmesg output from the node running recommendation-pod-2:**
```
[14231.892] sd 2:0:0:0: [sda] tag#312 FAILED Result: hostbyte=DID_OK
             driverbyte=DRIVER_SENSE
[14231.892] sd 2:0:0:0: [sda] tag#312 Sense Key: Medium Error
             [current] [descriptor]
[14231.892] sd 2:0:0:0: [sda] tag#312 ASC=0x11 ASCQ=0x00
[14231.893] blk_update_request: I/O error, dev sda, sector 71823104
             op 0x0 (READ) flags 0x0 phys_seg 1 prio class 0
[14232.104] EXT4-fs warning (device sda1): ext4_end_bio:345:
             I/O error 10 writing to inode 2891034
```

**Load balancer health check configuration** (Kubernetes):
```yaml
livenessProbe:
  httpGet:
    path: /health
    port: 8080
  initialDelaySeconds: 10
  periodSeconds: 15
  failureThreshold: 3

readinessProbe:
  httpGet:
    path: /health
    port: 8080
  periodSeconds: 10
  failureThreshold: 2
```

**The /health endpoint implementation** (from code review):
```python
@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.2.3"}
```

The health endpoint returns a hardcoded response. It does not check database connectivity, disk access, or model loading status.

### Your Task

Walk through your debugging approach:
1. How can the recommendation service look healthy while causing 3% of checkout requests to fail?
2. Why does the health check not catch the problem?
3. What would you do to mitigate immediately?
4. How would you prevent this class of problem in the future?

Stop and think through this before reading the walkthrough.

### Guided Debugging Walkthrough

**Step 1: Notice the contradiction.**

The recommendation service's aggregate dashboard looks healthy: p99 of 80ms, 0.1% error rate. But the checkout-api is timing out on 3% of calls to it. How can both be true?

The answer is almost always one of these: (a) the downstream service is measuring something different than what the caller sees, (b) there is a network issue between them, or (c) **aggregate metrics are hiding a per-instance problem**.

**Step 2: Check per-instance metrics.**

This is the critical step. The client-side metrics from checkout-api, broken down by target pod, reveal the answer immediately:

```
recommendation-pod-0:  success=99.8%  p99=78ms     -- healthy
recommendation-pod-1:  success=99.9%  p99=71ms     -- healthy
recommendation-pod-2:  success=91.2%  p99=5001ms   -- SICK
```

Replica-2 is failing 8.8% of the time (timing out at 5s). With 3 replicas and round-robin load balancing, approximately one-third of requests go to replica-2, and 8.8% of those fail. One-third of 8.8% is approximately 2.9% — matching the observed 3% error rate.

**Step 3: Understand why aggregate metrics hide the problem.**

The recommendation service's own aggregate metrics average across all 3 replicas. Replica-2's occasional 10-second I/O stalls are rare enough (approximately 8.8% of its requests) that when averaged with two healthy replicas, the aggregate p99 stays at 80ms. The recommendation service's error rate is 0.1% because replica-2's I/O stalls are *slow*, not *errors* — the request hangs until the caller gives up (5s timeout), but from the recommendation service's perspective, it eventually completes or the connection is closed by the client.

**Step 4: Diagnose the root cause on replica-2.**

Replica-2's disk I/O metrics tell the story:
- Read latency p50 is normal (0.4ms) — most reads work fine
- Read latency p99 is 8,420ms — some reads take over 8 seconds
- dmesg shows `Medium Error` and `I/O error` — the physical disk has bad sectors

The disk is failing. Most reads hit healthy sectors and complete normally. But when a read hits a bad sector, the disk controller retries internally (firmware retries are typically 3-5 attempts with exponential backoff), which can take 5-10 seconds before returning an error to the OS.

**Step 5: Understand why the health check did not catch it.**

The health check endpoint (`/health`) returns a hardcoded `{"status": "ok"}`. It does not:
- Read from disk
- Load the recommendation model
- Execute a sample query
- Check any actual functionality

The health check answers: "Is the process alive and accepting HTTP connections?" — which replica-2 is. The health check does *not* answer: "Can this replica serve requests correctly?" — which replica-2 intermittently cannot.

**Step 6: Mitigate and fix.**

Immediate mitigation:
```bash
# Remove the sick replica from the load balancer
kubectl delete pod recommendation-pod-2
# Kubernetes will schedule a new pod on a healthy node
```

Short-term fixes:
- Improve the health check to exercise the actual code path:
  ```python
  @app.get("/health")
  async def health():
      try:
          # Read a known file from disk (the model file)
          result = await run_sample_inference()
          return {"status": "ok", "inference_latency_ms": result.latency}
      except Exception as e:
          return JSONResponse(
              status_code=503,
              content={"status": "unhealthy", "error": str(e)}
          )
  ```
- Add per-instance circuit breaking in the checkout-api (so if replica-2 starts failing, stop sending it traffic before the health check catches up)

Long-term fixes:
- Implement per-instance success rate monitoring with automatic removal
- Add disk health monitoring (SMART metrics) with alerts on early warning signs
- Use outlier detection at the load balancer level (Envoy's outlier detection can automatically eject instances with high error rates)

### Root Cause

One of the recommendation service's three replicas (replica-2) has a failing disk with bad sectors. When a request hits a bad sector, the disk controller's internal retry mechanism causes I/O stalls of 5-10 seconds. This makes approximately 8.8% of replica-2's requests hang long enough to exceed the caller's 5-second timeout. The Kubernetes health check does not detect the problem because it only checks HTTP connectivity (a hardcoded `/health` response) without exercising the disk-dependent code path. With round-robin load balancing across 3 replicas, one-third of requests hit replica-2, and 8.8% of those timeout, producing the observed approximately 3% error rate.

<details>
<summary><strong>Key Insights</strong></summary>

1. **Aggregate metrics hide sick instances.** This is one of the most common and dangerous observability gaps. When you have N replicas and one is sick, the aggregate p99 can look fine because the healthy replicas dominate the average. Always have per-instance dashboards for critical services. The rule: if a service has more than one replica, you must be able to view metrics per-instance, not just in aggregate. Envoy's per-upstream metrics and service mesh observability make this easier.

2. **Health checks must exercise the actual code path.** A health check that returns a hardcoded response only confirms the process is alive. A meaningful health check should test the *dependencies* the service actually uses: read from disk, query the database, load the model, make a sample inference. The trade-off is that deeper health checks are slower and can themselves fail — so use a tiered approach: a fast liveness probe ("am I alive?") and a slower readiness probe ("can I serve traffic?").

3. **Client-side metrics are more trustworthy than server-side metrics for caller impact.** The recommendation service reports 0.1% errors because from its perspective, stalled requests are still in-progress, not failed. The checkout-api's outbound call metrics (broken down by target pod) reveal the actual caller experience. Always monitor both client-side and server-side latency for critical inter-service calls.

4. **Per-instance circuit breaking prevents repeated calls to sick replicas.** A circuit breaker that tracks success rate *per target instance* would stop sending traffic to replica-2 after detecting its high failure rate. This is different from a circuit breaker per *service* (which would stop all calls to the recommendation service). Envoy's outlier detection implements exactly this pattern: eject individual instances from the load balancer pool when they exceed an error rate threshold.

5. **Disk failures are gradual, not binary.** Disks do not simply "work" or "not work." They degrade over time, with increasing bad sectors causing intermittent slow reads. SMART monitoring can detect early warning signs (reallocated sector count, pending sector count) before they cause application-level impact. In cloud environments, EBS volumes can similarly experience degraded performance — monitor I/O latency percentiles, not just IOPS.

</details>

### Connection

- **[[../../01_monitoring_metrics/monitoring_metrics|Module 06.01 — Monitoring & Metrics]]**: Per-instance vs aggregate metrics, the USE method (disk saturation/errors)
- **[[../../02_distributed_tracing/distributed_tracing|Module 06.02 — Distributed Tracing]]**: Client-side span timing reveals true downstream latency
- **[[../../03_operational_patterns/operational_patterns|Module 06.03 — Operational Patterns]]**: Circuit breaker pattern, health check design, graceful degradation
- **[[../../../../part_1_foundations/04_distributed_systems/02_replication/replication|Module 04.02 — Replication]]**: Partial failure — one replica failing while others are healthy
- **[[../../../../part_1_foundations/01_operating_systems/04_persistence/persistence|Module 01.04 — Persistence]]**: Disk I/O, storage device failure modes

---

## Scenario 4: Growing Kafka Consumer Lag

### The Symptom

The data platform team notices that the Kafka consumer lag for the `order-events` consumer group has been steadily growing for 3 days. Previously it was at 0 (real-time consumption). It is now at 2 million messages and growing.

```
[FIRING] kafka-consumer-lag-growing
Severity: warning (upgraded to critical after 48h)
Service: order-events-processor
Consumer group: order-processor-group
Topic: order-events (12 partitions)
Current lag: 2,014,892 messages
Lag growth rate: ~28,000 messages/hour
```

```
Consumer Lag — order-events (last 5 days)
=============================================================

 Lag (messages)
 2.0M |                                              ...
 1.5M |                                        .....
 1.0M |                                  .....
 0.5M |                            .....
    0 | ........................
      Day 1    Day 2    Day 3    Day 4    Day 5 (today)
                        ^
                    lag starts growing
                    (Day 3, ~10 AM)
```

There is no corresponding increase in producer throughput:

```
Producer throughput — order-events (last 5 days):
  Day 1:  5,200 msg/s average
  Day 2:  5,100 msg/s average
  Day 3:  5,300 msg/s average
  Day 4:  5,150 msg/s average
  Day 5:  5,250 msg/s average (today, so far)
```

The consumer service has not been deployed recently (last deployment was 2 weeks ago).

### The Monitoring Data

**Consumer group status:**
```
$ kafka-consumer-groups --describe --group order-processor-group

TOPIC          PARTITION  CURRENT-OFFSET  LOG-END-OFFSET  LAG
order-events   0          14,291,034      14,458,921      167,887
order-events   1          14,287,112      14,455,003      167,891
order-events   2          14,293,445      14,461,332      167,887
...            ...        ...             ...             ~167,800 each
order-events   11         14,289,871      14,457,761      167,890
```

Lag is evenly distributed across all 12 partitions — this is not a single partition problem.

**Consumer service metrics:**
```
Consumer throughput:    192 msg/s (was 5,200 msg/s before Day 3)
Consumer instances:     4 pods (unchanged, 3 partitions each)
CPU usage per pod:      12% (was 35%)
Memory usage per pod:   1.8GB / 4GB (normal)
GC pause time:          < 5ms (normal)
Thread pool:            not exhausted
```

Consumer throughput dropped from 5,200 msg/s to 192 msg/s. CPU usage *decreased* (the consumer is doing less compute work per second, spending more time waiting).

**Consumer application logs** (sampled, Day 5):
```
10:22:01 INFO  Processing event: order.created        latency_ms=3
10:22:01 INFO  Processing event: order.paid            latency_ms=5
10:22:01 INFO  Processing event: order.shipped         latency_ms=4
10:22:01 WARN  Unknown event type: order.refund.initiated
               Calling validation API for unknown event...
10:22:03 INFO  Validation API response: 200 OK         latency_ms=2012
10:22:03 INFO  Processing event: order.delivered       latency_ms=3
10:22:03 INFO  Processing event: order.created         latency_ms=4
10:22:04 WARN  Unknown event type: order.refund.initiated
               Calling validation API for unknown event...
10:22:06 INFO  Validation API response: 200 OK         latency_ms=2008
```

**Per-event-type processing latency** (computed from logs):
```
Event Type                   Count/hour    Avg Latency
order.created                8,200         3ms
order.paid                   7,800         5ms
order.shipped                4,100         4ms
order.delivered              3,900         3ms
order.cancelled              620           4ms
order.refund.initiated       1,150         2,010ms     <--- !!!
```

**Producer deployment history:**
```
Day 1:  No deployments
Day 2:  No deployments
Day 3:  refund-service v3.2.0 deployed at 9:45 AM
          Changelog: "feat: emit order.refund.initiated events to order-events topic"
Day 4:  No deployments
Day 5:  No deployments (today)
```

**Validation API metrics** (the external API being called):
```
Endpoint:  https://partner-validation.external.com/v1/validate
p50:       1,800ms
p99:       4,200ms
Timeout:   5,000ms (configured in consumer code)
Availability: 99.5%
```

**The relevant consumer code** (from code review):
```python
def process_event(event):
    match event.type:
        case "order.created":
            handle_order_created(event)      # ~3ms
        case "order.paid":
            handle_order_paid(event)          # ~5ms
        case "order.shipped":
            handle_order_shipped(event)       # ~4ms
        case "order.delivered":
            handle_order_delivered(event)     # ~3ms
        case "order.cancelled":
            handle_order_cancelled(event)     # ~4ms
        case _:
            logger.warning(f"Unknown event type: {event.type}")
            # "Validate" unknown events with external partner
            response = validation_client.validate(
                event, timeout=5000   # 5 second timeout
            )
            logger.info(f"Validation API response: {response.status}")
```

### Your Task

Walk through your debugging approach:
1. Consumer lag is growing but producer throughput is flat. What does this tell you?
2. What is the per-event analysis revealing?
3. How do you calculate the expected throughput impact?
4. What are the immediate and long-term fixes?

Stop and think through this before reading the walkthrough.

### Guided Debugging Walkthrough

**Step 1: Establish the fundamental equation.**

Consumer lag grows when: `producer_rate > consumer_rate`. Producer rate is unchanged at approximately 5,200 msg/s. Consumer rate dropped from 5,200 msg/s to 192 msg/s. So the consumer got *slower*. The question is: why?

Key observations that narrow the search:
- The consumer was not deployed recently (rules out consumer code change)
- Lag is evenly distributed across partitions (rules out partition skew or a single stuck consumer)
- CPU usage *decreased* (rules out compute-bound work — the consumer is waiting on something)
- Memory and GC are normal (rules out memory pressure)

**Step 2: Check what changed on Day 3.**

Even though the *consumer* was not deployed, something else changed. Check the broader ecosystem: producer deployments, schema changes, infrastructure changes, upstream service changes.

The deployment log reveals: `refund-service v3.2.0` deployed on Day 3 at 9:45 AM. This service started emitting a new event type: `order.refund.initiated`. This new event type did not exist before Day 3.

**Step 3: Analyze per-event-type processing time.**

This is the critical diagnostic step. Break down processing latency by event type:

| Event Type | Avg Latency | Volume/hour |
|---|---|---|
| order.created | 3ms | 8,200 |
| order.paid | 5ms | 7,800 |
| order.shipped | 4ms | 4,100 |
| order.delivered | 3ms | 3,900 |
| order.cancelled | 4ms | 620 |
| **order.refund.initiated** | **2,010ms** | **1,150** |

The new event type takes 500x longer to process than every other event type.

**Step 4: Calculate the throughput impact.**

Before Day 3 (no refund events):
```
Events/hour:  ~24,720 known events
Processing time:  ~24,720 * 4ms average = ~99 seconds of processing per hour
Effective throughput: limited by other factors, ~5,200 msg/s
```

After Day 3 (with refund events):
```
Refund events/hour:   1,150
Refund processing time: 1,150 * 2,010ms = 2,311 seconds per hour
Other events/hour:    ~24,720
Other processing time: 24,720 * 4ms = ~99 seconds per hour
Total processing time: 2,410 seconds per hour
```

Each consumer processes events serially within a partition. With 12 partitions and 4 consumers (3 partitions each), each consumer handles approximately 1/4 of the events. But the 2-second delay on refund events *blocks* the partition, meaning all events behind a refund event must wait.

Effective throughput per partition:
```
Events per partition per hour: ~2,160
Refund events per partition per hour: ~96
Time spent on refund events: 96 * 2.01s = 193 seconds/hour
Time spent on other events: 2,064 * 0.004s = 8 seconds/hour
Total processing time: 201 seconds/hour
Throughput: 2,160 events / (201s processing) = ~10.7 events/s per partition

Before: ~433 events/s per partition
After: ~10.7 events/s per partition
Total: 12 partitions * 10.7 = ~128 events/s
```

This approximately matches the observed 192 msg/s (the actual number is slightly higher because refund events are not perfectly evenly distributed across time).

**Step 5: Identify the root cause in code.**

The consumer's `match` statement has a default case (`case _`) that calls an external validation API with a 2-second average response time. This default case was designed as a safety net for truly unknown events, but nobody expected a high-volume event type to hit it. The refund events are legitimate — the consumer just does not have a handler for them yet.

**Step 6: Fix.**

Immediate fix — add a no-op handler for the new event type:
```python
case "order.refund.initiated":
    logger.info(f"Received refund event, skipping (not yet handled)")
    # TODO: implement refund handling
    pass
```

This restores throughput immediately because the event is processed in microseconds instead of 2 seconds.

Long-term fixes:
- Change the default handler to log-and-skip (never call external APIs in the default path):
  ```python
  case _:
      logger.warning(f"Unknown event type: {event.type}")
      metrics.increment("unknown_event_type", tags={"type": event.type})
      # Do NOT call external APIs — fast-path skip
  ```
- Add per-event-type processing latency metrics (the lack of this metric is why it took 3 days to diagnose)
- Establish event contracts between producer and consumer teams (the refund-service team should have coordinated with the order-events-processor team before emitting new event types)
- Add consumer throughput alerts (consumer_rate vs producer_rate) that fire within hours, not days

### Root Cause

Three days ago, the refund-service was deployed with a new feature that emits `order.refund.initiated` events to the `order-events` Kafka topic. The consumer's event handler does not recognize this event type, so it falls through to the default case, which calls an external validation API averaging 2,010ms per call. With approximately 1,150 refund events per hour, the 2-second processing time per event consumes the majority of the consumer's processing time, reducing throughput from 5,200 msg/s to approximately 192 msg/s. The consumer processes events serially within each partition, so one slow event blocks all subsequent events in that partition.

<details>
<summary><strong>Key Insights</strong></summary>

1. **Consumer lag without producer throughput increase means the consumer got slower.** This is the fundamental equation: `lag growth rate = producer rate - consumer rate`. If producer rate is constant and lag is growing, consumer throughput dropped. The debugging question becomes: "What made the consumer slower?" Always check both sides of the equation before investigating.

2. **Per-event-type metrics are essential for event-driven systems.** Aggregate consumer throughput masked the problem because most events were processed quickly. Only by breaking down latency per event type does the 500x difference become visible. Every event consumer should emit: (a) count per event type, (b) processing latency per event type, (c) error rate per event type. This is analogous to per-endpoint metrics for HTTP services.

3. **Unknown event types need a fast-path default handler.** In event-driven architectures, new event types will appear. The default handler should be a cheap no-op (log a metric and skip), never an expensive operation like calling an external API. Design for the principle: **processing an unknown event should be cheaper than processing a known event**, not more expensive.

4. **Schema evolution requires cross-team coordination.** The refund-service team added a new event type without coordinating with downstream consumers. This is an event contract violation. Establish schema registries (Confluent Schema Registry, Protobuf), consumer-producer contracts, and deployment checklists that include "notify downstream consumers of new event types." This connects to the broader distributed systems challenge of managing change across independently deployed services from [[../../../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Module 04.06]].

5. **Serial processing within a partition means one slow event blocks everything behind it.** Kafka guarantees ordering within a partition, which requires serial processing. If one event takes 2 seconds, all events behind it in that partition wait 2 seconds. Consider: (a) isolating slow operations to a separate consumer group, (b) moving expensive processing to async workers, (c) setting aggressive timeouts on any I/O in the hot path.

</details>

### Connection

- **[[../../../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Module 04.06 — Stream Processing]]**: Consumer groups, partition-level ordering, consumer lag
- **[[../../01_monitoring_metrics/monitoring_metrics|Module 06.01 — Monitoring & Metrics]]**: Per-event-type metrics, consumer lag as a health indicator
- **[[../../03_operational_patterns/operational_patterns|Module 06.03 — Operational Patterns]]**: Cross-team deployment coordination, event contract management
- **[[../../../../part_1_foundations/04_distributed_systems/02_replication/replication|Module 04.02 — Replication]]**: Lag measurement and monitoring — consumer lag is analogous to replication lag

---

## Scenario 5: Memory Leak Over Weeks

### The Symptom

A Go service (`image-processor`) runs in Kubernetes with a memory limit of 8GB. Every 3 weeks, it gets OOM-killed. After restart, it uses 2GB and the cycle begins again. The team has been restarting it manually for months but now needs to find the root cause.

```
[FIRING] image-processor-memory-high
Severity: warning
Service: image-processor
Metric: container_memory_rss{pod=~"image-processor.*"} > 6GB for 1h
Current value: 7.2GB
Limit: 8GB
Estimated time to OOM: ~4 days at current growth rate
```

```
Image Processor RSS Memory (last 30 days)
=============================================================

 RSS (GB)
 8.0 |  X                         X             .........
 7.0 |  |                         |           ..
 6.0 |---warning-threshold--------|----------.----------
 5.0 |  |                         |        .
 4.0 |  |                         |      .
 3.0 |  |                         |    .
 2.0 |  +-..........................+...
 1.0 |
 0.0 |_____________________________________________________
      Week 1    Week 2    Week 3    Week 4   Week 5
      ^restart                      ^restart
      (OOM-killed)                  (OOM-killed)

   X = OOM kill event, + = restart
```

The pattern is unmistakable: linear memory growth from 2GB to 8GB over approximately 21 days, then OOM-kill, restart, repeat.

### The Monitoring Data

**Go runtime metrics** (from `/debug/pprof` and Prometheus exporter):
```
go_memstats_heap_alloc_bytes:        1,520,000,000  (1.52 GB)
go_memstats_heap_sys_bytes:          1,890,000,000  (1.89 GB)
go_memstats_heap_idle_bytes:           370,000,000  (370 MB)
go_memstats_heap_inuse_bytes:        1,520,000,000  (1.52 GB)
go_memstats_stack_inuse_bytes:          12,000,000  (12 MB)
go_goroutine_count:                           142   (normal)
```

**Container-level metrics** (from Kubernetes/cAdvisor):
```
container_memory_rss:              7,200,000,000  (7.2 GB)
container_memory_cache:               80,000,000  (80 MB)
container_memory_working_set_bytes: 7,180,000,000  (7.18 GB)
```

The discrepancy is glaring:
```
Go heap reports:    1.52 GB in use
Container RSS:     7.2 GB
Unaccounted:       5.68 GB         <--- Where is this memory?
```

**Go heap profile** (`go tool pprof`):
```
(pprof) top 10
Showing nodes accounting for 1.48GB, 97.37% of 1.52GB total
      flat  flat%   sum%        cum   cum%
   512.01MB 33.68% 33.68%   512.01MB 33.68%  image-processor/handler.ProcessImage
   384.01MB 25.26% 58.95%   384.01MB 25.26%  image-processor/handler.LoadModel
   256.01MB 16.84% 75.79%   256.01MB 16.84%  encoding/json.Unmarshal
   128.01MB  8.42% 84.21%   128.01MB  8.42%  net/http.(*Transport).dialConn
    96.01MB  6.32% 90.53%    96.01MB  6.32%  image-processor/cache.Store
    48.01MB  3.16% 93.69%    48.01MB  3.16%  compress/gzip.NewReader
    32.01MB  2.11% 95.79%    32.01MB  2.11%  bytes.makeSlice
    24.01MB  1.58% 97.37%    24.01MB  1.58%  crypto/tls.(*Conn).readHandshake
```

The heap profile accounts for 1.52GB and has been stable at this level for weeks. The heap is *not growing*. The leak is not in Go-managed memory.

**Service architecture** (from code review and documentation):
```
image-processor service:
  - Receives image URLs via HTTP API
  - Downloads images (JPEG, PNG, WebP)
  - Calls a C library (libvips via cgo) for image processing:
    - Resize to multiple thumbnail sizes
    - Format conversion
    - Quality optimization
  - Uploads processed images to S3
  - Processing rate: ~1,000 images/hour
```

**Process memory map** (`/proc/<pid>/smaps` summary):
```
Category              Size
---------------------------------
Heap (Go + C):        7.1 GB
  - Go heap:          1.89 GB  (go_memstats_heap_sys_bytes)
  - C heap (malloc):  5.21 GB  <--- This is the leak
Stack:                12 MB
mmap'd files:         80 MB
Shared libraries:     45 MB
Other:                15 MB
---------------------------------
Total RSS:            7.2 GB
```

**Monitoring the leak rate:**
```
RSS growth over the last 7 days:
  Day 1 (after restart): 2.05 GB
  Day 2: 2.53 GB     (+480 MB)
  Day 3: 3.01 GB     (+480 MB)
  Day 4: 3.49 GB     (+480 MB)
  Day 5: 3.97 GB     (+480 MB)
  Day 6: 4.45 GB     (+480 MB)
  Day 7: 4.93 GB     (+480 MB)

Growth rate: ~480 MB/day
Per-hour growth: ~20 MB/hour
Images processed per hour: ~1,000
Estimated leak per image: ~20 KB
```

**The relevant cgo code** (simplified):
```go
// #cgo LDFLAGS: -lvips
// #include <vips/vips.h>
import "C"
import "unsafe"

type ImageProcessor struct {
    // Go-side state
}

func (p *ImageProcessor) CreateThumbnail(imgData []byte, width, height int) ([]byte, error) {
    // Pin Go memory and pass to C
    cData := C.CBytes(imgData)            // Allocates C memory, copies Go data
    defer C.free(cData)                    // Free the input copy

    var outBuf unsafe.Pointer
    var outLen C.size_t

    // Call libvips to create thumbnail
    err := C.vips_thumbnail_buffer(
        (*C.char)(cData), C.size_t(len(imgData)),
        &outBuf, &outLen,
        C.int(width),
        // ... options ...
    )
    if err != 0 {
        return nil, fmt.Errorf("vips error: %s", C.GoString(C.vips_error_buffer()))
    }

    // Copy result back to Go-managed memory
    result := C.GoBytes(outBuf, C.int(outLen))

    // BUG: outBuf was allocated by libvips via g_malloc()
    // It needs to be freed with g_free(), but this line is MISSING:
    // C.g_free(outBuf)

    return result, nil
}
```

The `outBuf` pointer is allocated by libvips (via glib's `g_malloc`) on the C heap. The code copies the data into Go-managed memory (`C.GoBytes`), but never calls `C.g_free(outBuf)` to free the C-side allocation. Go's garbage collector does not know about this allocation and will never free it.

### Your Task

Walk through your debugging approach:
1. The Go heap is 1.52GB but RSS is 7.2GB. What could account for the difference?
2. Why does `go tool pprof` not show the leak?
3. How would you identify where the non-Go memory is being allocated?
4. How does the math work out — does the leak rate match the RSS growth?

Stop and think through this before reading the walkthrough.

### Guided Debugging Walkthrough

**Step 1: Recognize the RSS vs heap discrepancy.**

This is the most important diagnostic signal. When a Go service reports:
- Go heap: 1.52 GB (from `go_memstats_heap_alloc_bytes`)
- Container RSS: 7.2 GB (from `container_memory_rss`)

There is 5.68 GB of memory that Go's runtime does not know about. This immediately rules out a Go-level memory leak (which pprof would show). The possible sources of non-Go memory:

1. **cgo / C library allocations** (malloc, g_malloc, etc.) — not tracked by Go's GC
2. **Memory-mapped files** (mmap) — tracked in RSS but not in Go heap
3. **Thread stacks for C threads** — C code may spawn its own threads
4. **Go runtime overhead** (heap_sys vs heap_alloc) — but this is usually small

Given that this service uses cgo to call libvips, C library allocations are the prime suspect.

**Step 2: Confirm with process memory maps.**

On Linux, `/proc/<pid>/smaps` (or `pmap -x <pid>`) shows every memory mapping in the process. The summary reveals 5.21 GB in the C heap (allocations made via `malloc` or `g_malloc`). This confirms: the leak is in C-allocated memory.

**Step 3: Understand why Go's pprof cannot see the leak.**

Go's `pprof` heap profiler instruments `runtime.mallocgc` — the Go memory allocator. When C code calls `malloc()` or `g_malloc()`, this goes through the C standard library's allocator (glibc's `malloc`), which is completely separate from Go's allocator. Go's garbage collector does not track, scan, or free C allocations.

This is a fundamental property of cgo: **C allocations are invisible to Go**. The Go documentation explicitly warns: "C code may freely allocate memory using the C allocator, but must free it as well."

**Step 4: Calculate the leak rate and verify the hypothesis.**

```
RSS growth rate:          480 MB/day = 20 MB/hour
Images processed/hour:    1,000
Leak per image:           20 MB / 1,000 = 20 KB per image
```

A typical thumbnail buffer for a resized image is 10-50 KB (depending on dimensions and format). A leak of approximately 20 KB per image is consistent with one un-freed output buffer per image processing call.

Cross-check with the 21-day OOM cycle:
```
Growth from 2 GB to 8 GB = 6 GB
At 480 MB/day: 6,000 MB / 480 MB = 12.5 days
```

Wait — this gives 12.5 days, but the observed cycle is 21 days. The discrepancy is because Linux's memory allocator (`glibc malloc`) reuses freed memory. Some of the C memory is being freed (the input buffer `cData` is freed by `defer C.free(cData)`), and the allocator reuses those freed blocks for new allocations. The *net* leak rate (new allocations minus reuse of leaked blocks) is slower than the *gross* allocation rate. The 21-day cycle and approximately 285 MB/day net growth (6 GB / 21 days) mean that approximately 60% of the leaked memory is being "reused" by subsequent allocations that happen to fit in the freed blocks.

Alternatively, a more straightforward calculation: 285 MB/day net growth, 24,000 images/day, gives approximately 12 KB net leak per image — still consistent with a leaked thumbnail buffer (some images produce smaller thumbnails).

**Step 5: Identify the specific leak with C memory tools.**

Since pprof cannot help, use C memory debugging tools:

Option 1 — Valgrind (heavyweight, development/staging only):
```bash
valgrind --leak-check=full --show-leak-kinds=all ./image-processor
```
Valgrind would report the leaked `g_malloc` blocks and show the call stack where they were allocated.

Option 2 — AddressSanitizer (compile-time instrumentation):
```bash
CGO_CFLAGS="-fsanitize=address" CGO_LDFLAGS="-fsanitize=address" go build
```
ASan would report the leak on process exit.

Option 3 — jemalloc with leak detection:
```bash
LD_PRELOAD=/usr/lib/libjemalloc.so MALLOC_CONF="prof:true,prof_leak:true" ./image-processor
```

Option 4 — Manual code review (often fastest for cgo):
Search for every C function that allocates memory and verify there is a corresponding free. In this case, `vips_thumbnail_buffer` allocates `outBuf`, and there is no `g_free(outBuf)` call.

**Step 6: Fix the leak.**

```go
func (p *ImageProcessor) CreateThumbnail(imgData []byte, width, height int) ([]byte, error) {
    cData := C.CBytes(imgData)
    defer C.free(cData)

    var outBuf unsafe.Pointer
    var outLen C.size_t

    err := C.vips_thumbnail_buffer(
        (*C.char)(cData), C.size_t(len(imgData)),
        &outBuf, &outLen,
        C.int(width),
    )
    if err != 0 {
        return nil, fmt.Errorf("vips error: %s", C.GoString(C.vips_error_buffer()))
    }

    // Copy result to Go memory
    result := C.GoBytes(outBuf, C.int(outLen))

    // FIX: Free the C-allocated output buffer
    C.g_free(C.gpointer(outBuf))

    return result, nil
}
```

Add a regression test that processes 10,000 images in a loop and asserts that RSS does not grow beyond a threshold.

### Root Cause

The Go service uses cgo to call libvips (a C image processing library). The `vips_thumbnail_buffer` function allocates an output buffer on the C heap (via `g_malloc`). After copying the result into Go-managed memory, the code neglects to call `g_free()` on the C-allocated buffer. Each image processing call leaks approximately 12-20 KB of C heap memory. At 1,000 images per hour, this accumulates to approximately 285-480 MB per day. Over 21 days, RSS grows from 2 GB (baseline) to 8 GB (the Kubernetes memory limit), triggering an OOM kill. Go's `pprof` heap profiler does not detect the leak because C allocations are outside Go's garbage-collected heap.

<details>
<summary><strong>Key Insights</strong></summary>

1. **RSS vs heap discrepancy is the primary signal for off-heap leaks.** When a service's RSS (total resident memory) significantly exceeds its reported heap usage, memory is being consumed outside the language runtime's managed heap. In Go, this means cgo allocations, mmap'd regions, or thread stacks. In Java, this means native memory (JNI, direct ByteBuffers, memory-mapped files) or metaspace. In Python, this means C extension allocations (NumPy, Pillow, etc.). Always monitor *both* language-level heap metrics and container-level RSS. The gap between them is the "dark memory" that your language-level profiler cannot see.

2. **Go's pprof only tracks Go heap allocations.** This is a fundamental limitation of Go's memory profiler. Any memory allocated by C code (via cgo), by the operating system (via mmap), or by Go's own runtime internals (thread stacks, GC metadata) is invisible to pprof. For services that use cgo extensively (image processing, cryptography, database drivers with C bindings), you must use C-level tools (valgrind, ASan, jemalloc profiling) to find leaks. This connects directly to the process memory model from [[../../../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01.02 — Memory]]: understanding what RSS includes (all physical pages mapped to the process) vs what the language heap includes (only pages managed by the language allocator).

3. **Memory leaks in production are diagnosed by rate, not by snapshots.** A single memory snapshot tells you "RSS is high." A time-series of RSS tells you "RSS grows at 480 MB/day." The growth *rate* lets you calculate: leak-per-operation = growth-rate / operation-rate. In this case: 20 MB/hour / 1,000 images/hour = 20 KB/image. This number immediately narrows the search to "what 20 KB allocation per image is not being freed?" — which points directly to the thumbnail output buffer.

4. **cgo memory management requires explicit discipline.** Go's garbage collector manages Go memory automatically. C memory must be managed manually. Every `C.CBytes()` needs a `C.free()`. Every C function that allocates memory (check the documentation for return values that "must be freed by the caller") needs a corresponding free in Go code. Common patterns: use `defer C.free(...)` immediately after allocation, add `// #cgo` comments documenting the memory contract, and write tests that process many items and check for RSS growth. This is the same discipline required in C/C++ code — cgo does not provide safety here.

5. **Linear memory growth with periodic OOM-kills is the signature of a slow memory leak.** If your service's memory usage is a sawtooth pattern (grows linearly, drops to baseline on restart, grows again), you have a leak. The period of the sawtooth tells you the severity: days (moderate leak), hours (severe leak), minutes (critical leak). For this class of problem, consider implementing a memory budget: if RSS exceeds 80% of the limit, trigger a graceful restart before the OOM killer intervenes ungracefully. This buys time to diagnose while preventing customer-facing impact.

</details>

### Connection

- **[[../../../../part_1_foundations/01_operating_systems/02_memory/memory|Module 01.02 — Memory]]**: Process memory model — RSS, virtual memory, heap vs stack vs mmap, page-level allocation
- **[[../../../../part_1_foundations/01_operating_systems/01_processes/processes|Module 01.01 — Processes]]**: OOM killer behavior, cgroup memory limits, process lifecycle
- **[[../../01_monitoring_metrics/monitoring_metrics|Module 06.01 — Monitoring & Metrics]]**: Container-level vs application-level memory metrics, USE method (utilization of memory resource)
- **[[../../../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Module 05.03 — Inference Serving]]**: Similar pattern with GPU memory — model weights and KV-cache are not tracked by the language runtime's profiler

---

## Summary: Debugging Methodology Across All Scenarios

The five scenarios above exercise different debugging muscles, but they share a common methodology:

| Step | What You Do | Scenario 1 Example | Scenario 5 Example |
|------|------------|--------------------|--------------------|
| **1. Characterize** | Define what changed, when, and who is affected | p99 moved, p50 didn't — subset of users | RSS grows linearly, heap is stable — off-heap leak |
| **2. Correlate** | Check for recent changes (deploys, configs, traffic patterns) | Deployment at 2:12 PM matches the spike | No recent deploy — but service uses cgo |
| **3. Segment** | Break down by dimension (user, instance, event type, endpoint) | Slow requests correlate with high follower count | RSS vs heap gap points to C allocations |
| **4. Quantify** | Do the math — do the numbers add up? | 1,247 queries * 2ms = 2,494ms (matches latency) | 20 KB/image * 1,000 images/hr = 20 MB/hr (matches growth) |
| **5. Reproduce** | Confirm the hypothesis with a specific test | EXPLAIN ANALYZE on the N+1 query | valgrind on the C library |
| **6. Fix + Prevent** | Mitigate immediately, then add monitoring to prevent recurrence | Rollback + batch query + N+1 detection | g_free() + RSS monitoring + memory budget |

These scenarios connect directly to the "Your System Is Broken" exercises in [[../../../part_4_design_practice/09_deep_dive_exercises/03_your_system_is_broken|Module 09.03]] and to every design exercise in Module 08 (which should include monitoring and debugging considerations in the operational concerns section).
