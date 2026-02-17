# Your System Is Broken: The Slow Query

## The Scenario

Your team manages a SaaS platform with a user management service backed by PostgreSQL 15. Yesterday at 4:00 PM, the database team deployed a schema migration: added a nullable column `last_login_at TIMESTAMP` to the `users` table (50 million rows) and created a partial index `CREATE INDEX CONCURRENTLY idx_users_active_login ON users(last_login_at) WHERE status = 'active'`. The migration completed cleanly in 2 minutes with zero downtime --- `ALTER TABLE ... ADD COLUMN` with a nullable column and no default is a metadata-only operation in PostgreSQL, and the index was built concurrently.

Now, 18 hours later at 10:00 AM Wednesday, the customer support team reports that the admin user search page is completely unusable. Users type a name, hit search, and the page spins for 8-12 seconds before returning results or timing out entirely. Every other endpoint on the platform is functioning normally.

## The Monitoring Data

### Grafana Dashboard

**Endpoint Latency Panel** (time range: 9:30 AM - 10:30 AM):

| Metric | Current (10:00 AM) | Baseline | Change |
|---|---|---|---|
| `GET /api/v1/users/search` p50 | 8,200ms | 5ms | **1,640x slower** |
| `GET /api/v1/users/search` p99 | 12,400ms | 25ms | **496x slower** |
| `GET /api/v1/products` p50 | 4ms | 4ms | No change |
| `GET /api/v1/orders` p50 | 6ms | 6ms | No change |
| All other endpoints | Normal | Normal | No change |

**PostgreSQL Panel** (single primary instance):

| Metric | Current | Baseline | Status |
|---|---|---|---|
| Active connections | 48/50 max | 15 | **Near exhaustion** |
| CPU utilization | 92% | 25% | **Critical** |
| I/O wait | 45% | 3% | **Critical** |
| Disk read throughput | 890 MB/s | 45 MB/s | **20x increase** |
| Shared buffer hit ratio | 34% | 99.2% | **Collapsed** |
| Rows returned per query | 24,891 | 24,891 | Same (correct result set) |
| Rows scanned per query | 50,000,000 | 26,000 | **1,923x more rows scanned** |

**Application Error Rate**:
- Overall: 12% (up from 0.02%)
- All errors are connection acquisition timeouts on the user search endpoint
- No errors on any other endpoint

### Datadog Traces

**Normal endpoint** (GET /api/v1/products):
```
[7ms total]
  └─ API handler (1ms)
     └─ PostgreSQL query (3ms)
     └─ Serialize response (1ms)
```

**Slow endpoint** (GET /api/v1/users/search):
```
[8,143ms total]
  └─ API handler (1ms)
     └─ PostgreSQL query (8,102ms)  ← single query, all time spent here
     └─ Serialize response (2ms)
```

**The slow query** (extracted from trace metadata):
```sql
SELECT id, name, email
FROM users
WHERE name ILIKE '%smith%'
  AND status = 'active'
ORDER BY last_login_at DESC NULLS LAST
LIMIT 20
```

### EXPLAIN ANALYZE Output

Running `EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)` on the slow query:

```
Sort  (cost=892341.23..892341.28 rows=20 width=52) (actual time=8102.441..8102.447 rows=20 loops=1)
  Sort Key: last_login_at DESC NULLS LAST
  Sort Method: top-N heapsort  Memory: 27kB
  ->  Seq Scan on users  (cost=0.00..892339.00 rows=25000 width=52) (actual time=0.023..8089.112 rows=24891 loops=1)
        Filter: ((status = 'active'::text) AND (name ~~* '%smith%'::text))
        Rows Removed by Filter: 49975109
        Buffers: shared hit=18432 read=673201
Planning Time: 0.182 ms
Execution Time: 8102.531 ms
```

Key observation: `Seq Scan on users` --- sequential scan of all 50 million rows. `Rows Removed by Filter: 49,975,109` --- it scanned every row and discarded 99.95% of them. `Buffers: shared read=673201` --- 673,201 pages read from disk (approximately 5.1 GB of data).

### Log Snippets

```
09:42:15 SLOW_QUERY [duration: 8102ms] SELECT id, name, email FROM users WHERE name ILIKE '%smith%' AND status = 'active' ORDER BY last_login_at DESC NULLS LAST LIMIT 20
09:42:17 WARN  [pgpool] Connection pool near capacity: 46/50 active
09:42:22 SLOW_QUERY [duration: 9341ms] SELECT id, name, email FROM users WHERE name ILIKE '%smith%' AND status = 'active' ORDER BY last_login_at DESC NULLS LAST LIMIT 20
09:42:23 ERROR [pgpool] Connection acquisition timeout after 30000ms
09:42:30 SLOW_QUERY [duration: 10205ms] SELECT id, name, email FROM users WHERE name ILIKE '%smith%' AND status = 'active' ORDER BY last_login_at DESC NULLS LAST LIMIT 20
09:42:31 ERROR [pgpool] Connection acquisition timeout after 30000ms
09:42:38 WARN  [pgpool] Connection pool near capacity: 49/50 active
09:42:45 SLOW_QUERY [duration: 11847ms] SELECT id, name, email FROM users WHERE name ILIKE '%smith%' AND status = 'active' ORDER BY last_login_at DESC NULLS LAST LIMIT 20
09:42:46 ERROR [pgpool] Connection acquisition timeout after 30000ms
```

Slow query duration is increasing over time (8,102 -> 9,341 -> 10,205 -> 11,847ms) as I/O contention worsens with more concurrent scans competing for disk bandwidth.

## Why This Is Asked

This scenario tests whether a candidate can:

- **Use EXPLAIN ANALYZE as the primary debugging tool**: Without it, you cannot determine why a query is slow. The execution plan is the ground truth.
- **Understand query planner behavior**: The planner is a cost-based optimizer that makes decisions based on statistics, available indexes, and estimated costs. It can make wrong decisions.
- **Recognize that schema changes affect unrelated queries**: Adding a column or index can change the planner's cost model for queries that existed before the change.
- **Trace cascading failures**: One slow query exhausts the connection pool, which causes timeouts on all endpoints sharing that pool.
- **Reason about index selection**: Why did the planner abandon the trigram index? What changed in the cost estimates?

## How to Approach

- **Isolate the problem** --- one endpoint slow, all others fine means it is query-specific, not infrastructure-wide
- **Identify the exact query** --- extract it from traces or slow query logs
- **Run EXPLAIN ANALYZE** --- the execution plan tells you exactly what the database is doing and why
- **Compare to the baseline plan** --- what index was being used before? What changed?
- **Check the change history** --- what migrations, index changes, or configuration changes happened recently?
- **Understand the planner's decision** --- why did it choose Seq Scan over the available indexes?

## Investigation Path

### Step 1: Isolate the Affected Endpoint

One endpoint (`GET /api/v1/users/search`) is slow; all others are normal. This immediately rules out infrastructure-level problems (network, DNS, load balancer, application deployment) and points to a query-level issue. The PostgreSQL CPU at 92% and I/O wait at 45% are consequences of this one query running repeatedly, not the cause.

### Step 2: Identify the Slow Query

From Datadog traces, the entire 8,102ms is spent inside a single PostgreSQL query. Extract the exact SQL from the trace or from PostgreSQL's `pg_stat_statements`:

```sql
SELECT id, name, email FROM users
WHERE name ILIKE '%smith%' AND status = 'active'
ORDER BY last_login_at DESC NULLS LAST
LIMIT 20
```

This is the user search query. The `ILIKE '%smith%'` is a substring match (leading wildcard), `status = 'active'` is a filter, and `ORDER BY last_login_at DESC NULLS LAST` sorts by the newly added column.

### Step 3: Run EXPLAIN ANALYZE

The execution plan reveals a sequential scan of 50 million rows. The planner estimated 25,000 matching rows (close to the actual 24,891) but chose to find them by scanning the entire table rather than using an index.

Check which indexes exist on the `users` table:

```sql
SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'users';
```

Results:
- `idx_users_pkey` --- B-tree on `id`
- `idx_users_name_trgm` --- GIN trigram index on `name` (using `pg_trgm` extension)
- `idx_users_status` --- B-tree on `status`
- `idx_users_active_login` --- B-tree on `last_login_at WHERE status = 'active'` (new, from yesterday's migration)

The trigram GIN index on `name` should support `ILIKE '%smith%'` --- that is exactly what `pg_trgm` is designed for. Why is the planner not using it?

### Step 4: Compare to the Baseline Plan

Run the same query without the `ORDER BY last_login_at` clause:

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, name, email FROM users
WHERE name ILIKE '%smith%' AND status = 'active'
LIMIT 20;
```

```
Limit (actual time=12.441..12.892 rows=20 loops=1)
  ->  Bitmap Heap Scan on users (actual time=8.201..12.847 rows=20 loops=1)
        Recheck Cond: (name ~~* '%smith%'::text)
        Filter: (status = 'active'::text)
        ->  Bitmap Index Scan on idx_users_name_trgm (actual time=7.891..7.891 rows=26102 loops=1)
              Index Cond: (name ~~* '%smith%'::text)
              Buffers: shared hit=214
Planning Time: 0.201 ms
Execution Time: 12.941 ms
```

Without the `ORDER BY last_login_at DESC NULLS LAST`, the planner uses the trigram index and completes in 13ms. The `ORDER BY` clause is what changed the plan.

### Step 5: Understand the Planner's Decision

The planner's cost-based optimizer considers multiple strategies:

**Plan A (what it should do)**: Use the GIN trigram index to find ~25,000 matching rows, then sort them by `last_login_at`, then take the top 20. Estimated cost: index scan (cheap) + sort of 25,000 rows (moderate).

**Plan B (what it chose)**: Sequential scan of all 50,000,000 rows, filtering inline, which produces rows already accessible for sorting. The planner believed this would be cheaper because: (a) the new partial index `idx_users_active_login` on `(last_login_at) WHERE status = 'active'` signaled to the planner that it could potentially use an index-ordered scan for the `ORDER BY` + `WHERE status = 'active'` combination, but (b) the `ILIKE` predicate cannot be evaluated from that index, so the planner fell back to a sequential scan that handles all predicates and the sort in a single pass.

The critical factor: after adding the partial index, the planner's cost model for the sort step changed. It estimated that avoiding a separate sort step (by scanning in `last_login_at` order) would be cheaper than the trigram index scan + explicit sort. This estimate is **catastrophically wrong** for 50M rows but appears plausible to the planner based on stale or misleading statistics.

### Step 6: Verify the Root Cause

Force the planner to use the trigram index:

```sql
SET enable_seqscan = off;
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, name, email FROM users
WHERE name ILIKE '%smith%' AND status = 'active'
ORDER BY last_login_at DESC NULLS LAST
LIMIT 20;
```

```
Limit (actual time=18.201..18.244 rows=20 loops=1)
  ->  Sort (actual time=18.198..18.238 rows=20 loops=1)
        Sort Key: last_login_at DESC NULLS LAST
        Sort Method: top-N heapsort  Memory: 27kB
        ->  Bitmap Heap Scan on users (actual time=8.412..15.891 rows=24891 loops=1)
              Recheck Cond: (name ~~* '%smith%'::text)
              Filter: (status = 'active'::text)
              ->  Bitmap Index Scan on idx_users_name_trgm (actual time=7.956..7.956 rows=26102 loops=1)
Execution Time: 18.302 ms
```

18ms instead of 8,102ms. The trigram index + sort is 443x faster. The planner made the wrong choice.

### Step 7: Apply the Fix

**Immediate**: Run `ANALYZE users` to refresh the table statistics, which may give the planner better cost estimates. Check if the plan changes. If it does not, either:
- Rewrite the query to force the trigram index (use a CTE as an optimization fence):
  ```sql
  WITH matched AS (
    SELECT id, name, email, last_login_at
    FROM users
    WHERE name ILIKE '%smith%' AND status = 'active'
  )
  SELECT id, name, email FROM matched
  ORDER BY last_login_at DESC NULLS LAST LIMIT 20;
  ```
- Or create a composite index that serves both the trigram match and the sort.

**Permanent**: Create a composite approach that the planner cannot misoptimize.

## Root Cause

<details>
<summary>Click to reveal after attempting</summary>

The query planner changed its execution plan for the user search query because the newly added `ORDER BY last_login_at DESC NULLS LAST` clause interacted with the new partial index `idx_users_active_login ON users(last_login_at) WHERE status = 'active'`.

Before the migration, the query did not include `ORDER BY last_login_at` (the column did not exist). The planner used the `pg_trgm` GIN index on `name` to efficiently find the ~25,000 matching rows via bitmap index scan, then returned them. Total cost: ~13ms.

After the migration, the application code was updated to sort by `last_login_at` (showing recently active users first). The planner now had to consider both the `WHERE` predicates and the `ORDER BY` clause. The new partial index `idx_users_active_login` covers `(last_login_at) WHERE status = 'active'` --- it provides index-ordered access for the sort and satisfies the `status = 'active'` predicate. The planner estimated that scanning this index in order (avoiding an explicit sort) and applying the `ILIKE` filter inline would be cheaper than using the trigram index + explicit sort.

This estimate is wrong because:
1. The partial index covers all 35 million "active" users, but only 25,000 match the `ILIKE '%smith%'` predicate. Scanning 35M index entries to find 25K matches is far worse than using the trigram index to find 25K matches directly.
2. The planner underestimated the selectivity of the `ILIKE` predicate because trigram selectivity estimation is inherently imprecise.
3. The actual plan devolved further into a sequential scan because the planner determined that reading the heap pages in physical order (Seq Scan) would be cheaper than random I/O from the partial index scan for 35M rows.

The 18-hour delay between migration and incident occurred because the migration was deployed at 4:00 PM, but admin user search traffic peaks at 9:00-10:00 AM when the support team starts their shift. The slow query was always possible but was not triggered until enough concurrent search requests hit the system.

</details>

## Mitigation and Fix

<details>
<summary>Click to reveal after attempting</summary>

**Immediate mitigation**:
- Run `SET enable_seqscan = off` in the application's connection initialization for the user search query (or use a pg_hint_plan hint). This forces the planner to use the trigram index. This is a temporary band-aid.
- Alternatively, rewrite the query using a CTE to create an optimization fence that prevents the planner from merging the trigram filter with the sort:
  ```sql
  WITH matched AS MATERIALIZED (
    SELECT id, name, email, last_login_at FROM users
    WHERE name ILIKE $1 AND status = 'active'
  )
  SELECT * FROM matched ORDER BY last_login_at DESC NULLS LAST LIMIT 20;
  ```
- If connection pool is exhausted, restart application pods to reset connections. The 48/50 active connections are stuck in slow queries that may need to be terminated via `pg_terminate_backend()`.

**Permanent fix**:
- Run `ANALYZE users` to update table statistics, then test whether the planner makes the correct choice with fresh statistics.
- If statistics alone do not fix it, create a **composite index** that serves both predicates and the sort:
  ```sql
  CREATE INDEX CONCURRENTLY idx_users_search
  ON users USING gin (name gin_trgm_ops)
  WHERE status = 'active';
  ```
  This gives the planner a single index that handles both the trigram match and the status filter, making the cost estimate unambiguous.
- Add **query plan regression testing** to the CI/CD pipeline: before deploying any migration, run `EXPLAIN` on critical queries against a production-sized dataset and compare plans to the baseline. Alert if any plan changes from index scan to sequential scan.
- Implement **query timeout guardrails**: set `statement_timeout = 5000` for user-facing queries so that a rogue plan cannot hold a connection for 12+ seconds.

**Monitoring improvement**:
- Add a **rows-scanned-per-query alert** using `pg_stat_statements`: alert when `total_rows / calls` for any query increases by more than 10x from its rolling baseline.
- Add a **buffer hit ratio alert**: the shared buffer hit ratio collapsed from 99.2% to 34%, indicating massive cold reads. Alert when hit ratio drops below 90%.
- Add an **active connections alert**: alert when active connections exceed 80% of `max_connections` (40/50 in this case).
- Monitor **plan stability** for critical queries: log the plan hash from `pg_stat_statements` and alert when it changes.

</details>

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Schema changes affect query plans for existing queries, even when they "should not"**: Adding a column, adding an index, or running `ANALYZE` can change the planner's cost estimates for queries that existed long before the change. The new partial index on `last_login_at` changed the planner's evaluation of the user search query even though that index was created for a completely different purpose. This is why query plan regression testing is essential for production databases.

2. **EXPLAIN ANALYZE is the single most important debugging tool for database performance**: Without the execution plan, you are guessing. The plan shows exactly what the database is doing (Seq Scan vs. Index Scan), how many rows it examined (50M vs. 25K), and where the time is spent (8,089ms in the scan). No amount of dashboard staring substitutes for reading the plan. Every staff engineer must be fluent in reading execution plans.

3. **The query planner is a cost-based optimizer that makes wrong decisions with incomplete information**: The planner estimated that a sequential scan would be cheaper than a trigram index scan + sort. This estimate was wrong by a factor of 443x. The planner works with statistics (histograms, distinct counts, correlation values) that are approximations. Trigram selectivity is especially hard to estimate. Understanding that the planner is a heuristic optimizer --- not an oracle --- is essential for debugging query performance.

4. **Connection pool exhaustion is the cascade mechanism**: Each slow query holds a PostgreSQL connection for 8-12 seconds. With only 50 max connections and search requests arriving continuously, the pool exhausts within seconds. This turns a single-endpoint latency problem into a platform-wide availability problem, because other endpoints sharing the same connection pool cannot acquire connections. Connection pool partitioning (separate pools per endpoint criticality) mitigates this cascade.

5. **The 18-hour delay between cause and symptom is typical in production**: The migration ran at 4:00 PM, but the incident manifested at 10:00 AM the next day. The query plan changed immediately, but the search endpoint has minimal traffic in the evening. The symptom only appeared when the support team started their morning shift and search traffic spiked. Time-of-day traffic patterns are a common reason why production issues appear hours or days after the triggering change.

6. **Testing migrations against production-sized data is non-negotiable**: The migration passed all tests in staging, which had 1,000 rows in the `users` table. With 1,000 rows, the sequential scan completes in microseconds and the plan difference is invisible. The plan regression only manifests with 50 million rows and realistic data distributions. Production-sized test databases (anonymized snapshots or generated data matching production cardinality) are the only reliable way to catch these issues before they reach production.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] (B-tree vs. GIN indexes, query planner cost model), [[../../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]] (connection lifecycle, isolation and locking), [[../../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]] (sequential scan vs. index scan I/O patterns), [[../../../part_1_foundations/01_operating_systems/04_persistence/persistence|Persistence]] (disk I/O, buffer cache behavior)
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] (connection pooling, query optimization), [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] (buffer hit ratio, cold cache behavior)
- **Observability**: [[../../../part_2_modern_systems/06_observability_operations/01_monitoring_metrics/monitoring_metrics|Monitoring and Metrics]], [[../../../part_2_modern_systems/06_observability_operations/04_production_debugging/production_debugging|Production Debugging]]
- **Related deep-dives**: [[latency_spike|The Latency Spike]] (single bottleneck cascading to pool exhaustion), [[../01_what_happens_when/postgres_insert|What Happens When: PostgreSQL INSERT]] (planner internals, index maintenance)
- **Design exercises**: [[../../08_high_level_design/04_twitter_timeline|Twitter Timeline]] (query optimization at scale), [[../../08_high_level_design/06_social_graph_service|Social Graph Service]] (large table query patterns)
