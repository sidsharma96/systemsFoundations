# What Happens When: A PostgreSQL INSERT

## The Question

You execute `INSERT INTO users (name, email) VALUES ('Alice', 'alice@example.com')`. Walk me through everything PostgreSQL does from the moment it receives this statement until the client gets confirmation.

## Why This Is Asked

This question tests whether a candidate truly understands how a relational database works beneath the SQL abstraction. Interviewers are looking for:

- **Durability guarantees**: Can the candidate explain WAL and why writes go to the log before the heap?
- **Storage internals**: Does the candidate know what a tuple, page, and heap file actually are?
- **MVCC mechanics**: Can the candidate explain how INSERT interacts with concurrent readers?
- **Production awareness**: Does the candidate understand connection overhead, index maintenance costs, and replication?
- **Failure reasoning**: Can the candidate explain what happens if the system crashes at various points in the pipeline?

A staff engineer working with PostgreSQL should be able to trace a write from TCP socket to disk and explain every durability and concurrency decision along the way.

## How to Approach

- **Start at the network boundary**: The client is just a TCP connection. Authentication and connection management happen before any SQL runs.
- **Follow the query pipeline**: Parse → Analyze → Rewrite → Plan → Execute. Every SQL statement walks this path.
- **Emphasize WAL-first**: The single most important concept. Nothing touches the heap until WAL is written.
- **Trace the physical layout**: Pages, tuples, headers, free space maps. Be specific about byte sizes and data structures.
- **End with background processes**: The story doesn't end at COMMIT. Checkpointing, bgwriter, and replication continue the lifecycle of this write.

## The Walkthrough

### Step 1: Connection and Authentication

The client establishes a TCP connection to PostgreSQL (default port 5432). PostgreSQL's `postmaster` process accepts the connection and **forks a new backend process** to handle it. This is the process-per-connection model — each client session gets a dedicated OS process with its own memory context.

Authentication is governed by `pg_hba.conf` (host-based authentication). The server checks, in order: connection type (local/host/hostssl), database, user, client address, and auth method (md5, scram-sha-256, cert, trust, etc.). SCRAM-SHA-256 is the modern default — a challenge-response protocol that never sends the password in cleartext.

After successful authentication, the backend process allocates private memory for this session: work_mem (for sorts/hashes), temp_buffers, and the session's transaction state.

#### What can go wrong

- **Connection exhaustion**: Each backend process consumes ~5-10MB of RSS. With `max_connections=500`, that's 2.5-5GB just for connection overhead — before any query runs. This is exactly why **PgBouncer** exists in production. PgBouncer maintains a pool of actual backend connections and multiplexes client connections onto them. In transaction pooling mode, a backend is assigned only for the duration of a transaction.
- **Authentication failures**: Misconfigured `pg_hba.conf` is the number one cause of "I can't connect" issues. Rules are evaluated top-to-bottom; the first match wins.
- **Fork overhead under load**: Under high connection churn (many short-lived connections), the fork cost becomes significant. PgBouncer eliminates this by reusing backends.

### Step 2: Parsing

The SQL string is fed to PostgreSQL's **lexer** (flex-generated) and **parser** (bison-generated). The parser validates SQL grammar and produces a **raw parse tree** — an abstract syntax tree representing the statement structure.

At this stage, PostgreSQL only checks syntax. It does not verify that the `users` table exists or that the column types match. The raw parse tree for our INSERT contains: the target relation name ("users"), the column list ("name", "email"), and the values expressions ("Alice", "alice@example.com").

#### What can go wrong

- **Syntax errors**: Malformed SQL is rejected here with a parse error that includes the position of the offending token. This is the cheapest possible failure — no catalog lookups, no locks acquired.
- **Injection attacks**: If the application concatenates strings instead of using parameterized queries, this is where injected SQL gets parsed as valid grammar. Prepared statements ($1, $2 parameters) prevent this by separating parsing from value binding.

### Step 3: Analysis and Rewriting

The **analyzer** (semantic analysis) transforms the raw parse tree into a **query tree** by resolving names to actual database objects. This involves catalog lookups:

- Does the `users` table exist? (pg_class lookup, acquires AccessShareLock on the relation)
- Do columns `name` and `email` exist in that table? (pg_attribute lookup)
- Do the value types match the column types? If not, can implicit casts resolve the mismatch? (pg_cast lookup)
- Are there any CHECK constraints on the columns? (pg_constraint lookup)
- Are there any DEFAULT values for columns not specified in the INSERT? (pg_attrdef lookup)

The **rewrite system** then applies any rules (from `CREATE RULE`) and expands views. For a simple INSERT into a base table, rewriting is typically a no-op. But if `users` were a view with an INSTEAD OF INSERT trigger, the rewriter would transform the query entirely.

#### What can go wrong

- **Missing table or column**: Detected here, not at parse time. Error messages include the specific relation or column name.
- **Type mismatch without implicit cast**: e.g., inserting a string into an integer column where no cast path exists.
- **Permission denied**: The analyzer checks that the current role has INSERT privilege on the target table.

### Step 4: Planning and Optimization

The **planner/optimizer** takes the query tree and produces an **execution plan**. For a simple INSERT with literal values, planning is straightforward — the planner generates a `ModifyTable` node on top of a `Result` node (which produces the constant values).

For more complex variants, planning does real work:
- `INSERT INTO users SELECT ... FROM staging` requires planning the SELECT subquery (join ordering, index selection, etc.)
- `INSERT ... ON CONFLICT DO UPDATE` (upsert) requires planning the conflict detection (index scan) and the update path
- Partitioned tables require routing the tuple to the correct partition based on the partition key

The plan is passed to the **executor**, which will carry it out step by step.

At this point, PostgreSQL also acquires the necessary **locks**. For INSERT, it acquires a `RowExclusiveLock` on the target table. This lock conflicts with `SHARE`, `SHARE ROW EXCLUSIVE`, `EXCLUSIVE`, and `ACCESS EXCLUSIVE` locks — meaning concurrent INSERTs don't block each other (both hold `RowExclusiveLock`, which doesn't self-conflict), but DDL operations like `ALTER TABLE` (which acquires `ACCESS EXCLUSIVE`) will block.

If there are any `BEFORE INSERT` **triggers** on the table, they fire now — before the actual tuple is written. Triggers can modify the tuple values, skip the insert entirely, or raise an exception. Row-level security (RLS) policies are also evaluated at this stage if enabled.

#### What can go wrong

- **Planner misestimates for complex INSERTs**: For `INSERT ... SELECT` with joins, the planner may choose a suboptimal plan if statistics are stale. `ANALYZE` updates statistics.
- **Partition routing overhead**: With hundreds of partitions, the routing decision adds measurable overhead per row. Partition pruning helps for bulk inserts.
- **Lock wait timeout**: If another transaction holds a conflicting lock (e.g., `ALTER TABLE` in progress), the INSERT waits. With `lock_timeout` set, it fails after the timeout rather than waiting indefinitely.
- **Trigger side effects**: Complex trigger chains can make a simple INSERT unexpectedly slow or fail. Triggers that query other tables can cause deadlocks.

### Step 5: WAL First (Write-Ahead Logging)

This is the most critical step. **Before modifying any data page**, PostgreSQL writes a WAL (Write-Ahead Log) record describing the intended change to the **WAL buffer** in shared memory.

The WAL record for our INSERT contains:
- The relation OID and fork number (main heap)
- The target page number and offset within the page
- The full tuple data being inserted
- For each index that needs updating: the index relation OID, the key value, and the heap TID

Each WAL record is identified by a **Log Sequence Number (LSN)** — a 64-bit value representing the byte offset in the WAL stream. LSNs are monotonically increasing and globally ordered.

The WAL-first rule (also called the "write-ahead logging protocol"): a data page cannot be flushed to disk unless all WAL records describing changes to that page have been flushed first. This is enforced by comparing the page's LSN (stored in the page header) against the flushed WAL position.

#### What can go wrong

- **WAL buffer full**: If the WAL buffer (`wal_buffers`, default ~3% of shared_buffers) fills up, writers must wait for the WAL writer to flush to disk. Under extreme write loads, this becomes a bottleneck.
- **WAL disk full**: If the `pg_wal` directory runs out of space, PostgreSQL halts all writes. This is a production emergency. Monitoring WAL disk usage is essential.

### Step 6: Heap Page Modification

PostgreSQL must find a page in the heap file with enough free space for the new tuple. It consults the **Free Space Map (FSM)** — a per-table data structure that tracks approximate free space per page. The FSM avoids scanning every page to find room.

The tuple is inserted into the target page with the following physical layout:

**Tuple header (23 bytes)**:
- `t_xmin` (4 bytes): Transaction ID that inserted this tuple (current txid)
- `t_xmax` (4 bytes): Transaction ID that deleted/updated this tuple (0 — no one has)
- `t_cid` (4 bytes): Command ID within the transaction
- `t_ctid` (6 bytes): Current tuple ID — (page number, offset within page)
- `t_infomask` (2 bytes): Status flags (committed, aborted, has-null, etc.)
- `t_infomask2` (2 bytes): Number of attributes + additional flags
- `t_hoff` (1 byte): Offset to tuple data

**Null bitmap** (variable): One bit per column. Only present if any column is nullable.

**Column data**: The actual values, aligned to type-specific boundaries. `name` and `email` are variable-length (`text` type), stored with a 4-byte length prefix each.

The page (default 8KB) is now **dirty** in `shared_buffers` — modified in memory but not yet on disk.

#### What can go wrong

- **Page full, FSM stale**: The FSM is approximate. If it directs us to a page that's actually full, PostgreSQL tries the next candidate and updates the FSM. After heavy DELETE/UPDATE churn, running `VACUUM` updates the FSM.
- **Table bloat**: Without regular VACUUM, dead tuples accumulate and the FSM reports pages as full even though they contain reclaimable space. The table file grows unboundedly.
- **TOAST (The Oversized-Attribute Storage Technique)**: If a tuple exceeds ~2KB, large column values are compressed and/or moved to a separate TOAST table. This is transparent but adds I/O.

### Step 7: Index Updates

For **every index** on the `users` table, PostgreSQL must insert a new entry pointing to the heap tuple's TID (page number, offset number).

For a B-tree index (the default):
1. Traverse from the root page down to the appropriate leaf page, holding pins and locks along the way
2. Find the correct position in the leaf page (sorted by key value)
3. Insert the new index tuple: (key value → heap TID)
4. If the leaf page is full, perform a **page split**: allocate a new page, redistribute entries, and insert a new entry in the parent page (which may itself split — cascading upward)

Each index modification generates its own WAL record. A table with 5 indexes means 6 WAL-logged write operations per INSERT (1 heap + 5 index entries).

#### What can go wrong

- **Index bloat**: B-tree page splits leave pages ~50% full on average. After heavy insert/delete patterns, the index may have significant wasted space. `REINDEX` rebuilds it.
- **Lock contention on hot pages**: If many concurrent INSERTs target the same index leaf page (e.g., a sequential primary key), they contend on the page-level lock. This is the "right-hand side" insertion bottleneck. UUIDs as primary keys spread inserts across the B-tree but destroy cache locality.
- **Unique constraint violation**: For unique indexes, PostgreSQL checks for duplicates before inserting. If a conflicting key exists, the INSERT fails with a unique_violation error (unless ON CONFLICT is specified).

### Step 8: COMMIT and Durability

When the transaction commits (explicitly or auto-commit), PostgreSQL:

1. Writes a COMMIT WAL record to the WAL buffer
2. **Flushes the WAL buffer to disk** — this is an `fsync()` (or `fdatasync()`) call on the WAL segment file
3. Updates the transaction status in `pg_xact` (formerly `pg_clog`) to "committed"

**This fsync is the durability point.** After it returns, the transaction is guaranteed to survive a crash — even though the heap and index pages may still be dirty in `shared_buffers`. Recovery can reconstruct them by replaying WAL from the last checkpoint.

**Group commit**: PostgreSQL batches multiple concurrent transactions' WAL flushes into a single `fsync()`. The `commit_delay` parameter adds a small wait (microseconds) before flushing to allow more transactions to join the batch. This amortizes the expensive disk fsync across many transactions — a classic **latency vs throughput trade-off**.

The client receives a "INSERT 0 1" confirmation.

#### What can go wrong

- **fsync failure**: If fsync fails (e.g., disk hardware error), PostgreSQL panics and shuts down. This is intentional — a failed fsync means durability cannot be guaranteed, and continuing could silently lose data. PostgreSQL 12+ improved handling of fsync failures after the infamous "PostgreSQL fsync bug" discovery.
- **synchronous_commit=off**: For applications that can tolerate small data loss, PostgreSQL can return success before WAL flush. Up to `wal_writer_delay` (200ms default) of committed transactions could be lost on crash.

### Step 9: Background — Checkpointing and Bgwriter

After COMMIT returns to the client, the dirty pages remain in `shared_buffers`. Two background processes handle writing them to the actual heap and index files on disk:

**bgwriter**: Continuously scans `shared_buffers` for dirty pages and writes them to disk, freeing up buffer space for new pages. Uses a clock-sweep algorithm. This prevents frontline queries from having to evict dirty pages themselves (which would add latency).

**checkpointer**: Periodically (every `checkpoint_timeout`, default 5 minutes, or every `max_wal_size`, default 1GB of WAL) performs a **checkpoint**:
1. Writes ALL dirty pages from `shared_buffers` to their heap/index files on disk
2. Fsyncs all those files
3. Writes a checkpoint record to WAL with the checkpoint LSN
4. Recycles WAL segment files older than the checkpoint LSN (they're no longer needed for recovery)

After a crash, recovery replays WAL starting from the last checkpoint LSN — not from the beginning of time. Frequent checkpoints mean faster recovery but more I/O during normal operation.

#### What can go wrong

- **Checkpoint storms**: A checkpoint must write all dirty pages. If `shared_buffers` is large (e.g., 32GB) and heavily modified, the checkpoint can generate massive I/O, slowing down foreground queries. `checkpoint_completion_target` (default 0.9) spreads the writes over 90% of the checkpoint interval.
- **Recovery time**: If checkpoints are infrequent and a crash occurs, recovery must replay a large volume of WAL. This extends downtime.
- **Full-page writes (FPW)**: After a checkpoint, the first modification to any page writes the entire 8KB page to WAL (not just the delta). This protects against torn pages (partial writes due to OS crash mid-fsync). FPW roughly doubles WAL volume immediately after a checkpoint, which impacts replication bandwidth and WAL archive storage.

### Step 10: Replication (If Configured)

If streaming replication is configured, WAL records are also sent to replica servers:

1. The **WAL sender** process on the primary reads WAL records and streams them over a TCP connection to the replica
2. The **WAL receiver** on the replica writes the records to its own `pg_wal` directory
3. The **startup process** (recovery mode) on the replica replays the WAL records, applying the same changes to its local heap and index files

**Synchronous replication** (`synchronous_commit=on` + `synchronous_standby_names`): The primary's COMMIT does not return to the client until at least one synchronous replica acknowledges receiving (and optionally applying) the WAL. This guarantees zero data loss on failover but adds network round-trip latency to every commit.

**Asynchronous replication** (default): COMMIT returns immediately after local WAL flush. The replica may lag behind. On failover, recent transactions may be lost (the replication lag window).

**Logical replication**: Instead of shipping raw WAL bytes, the publisher decodes WAL into logical change events (INSERT, UPDATE, DELETE) using the logical decoding framework. This enables selective replication (specific tables), cross-version replication, and feeding changes to external systems (CDC — Change Data Capture).

#### What can go wrong

- **Replication lag**: Under heavy write load, replicas fall behind. Queries hitting replicas may see stale data. Monitor `pg_stat_replication.replay_lag`.
- **Replication slot bloat**: If a replica goes down, the replication slot prevents WAL recycling, causing pg_wal to grow unboundedly until the primary runs out of disk.
- **Split-brain on failover**: Without proper fencing, a failed primary might come back and accept writes, diverging from the new primary. Tools like Patroni use consensus (etcd/ZooKeeper) to prevent this.
- **Logical replication conflicts**: Unlike physical replication, logical replication can encounter conflicts if the subscriber has local writes to the same table. Conflict resolution must be configured — the default is to stop replication and require manual intervention.

### Step 11: Visibility and MVCC

After the INSERT commits, the tuple becomes visible to other transactions — but not instantaneously to all. Visibility depends on each transaction's **snapshot**:

- Transactions using `READ COMMITTED` isolation (the default) take a new snapshot at the start of each statement. They will see our inserted tuple if their next statement starts after our COMMIT.
- Transactions using `REPEATABLE READ` or `SERIALIZABLE` isolation took their snapshot at the start of their transaction. If that snapshot was taken before our INSERT committed, they will **never** see our tuple for the duration of their transaction — even though it's committed on disk.

PostgreSQL determines visibility by checking the tuple's `t_xmin` against the reader's snapshot: if `t_xmin` is committed and is within the reader's visible transaction range, the tuple is visible. The `pg_xact` (CLOG) structure stores transaction commit/abort status as a bitmap — 2 bits per transaction ID. The first time a transaction checks another's status, it sets `hint bits` in the tuple's `t_infomask` header to cache the result, avoiding repeated CLOG lookups.

#### What can go wrong

- **Snapshot too old**: Long-running transactions with `REPEATABLE READ` isolation hold a snapshot that prevents VACUUM from cleaning up dead tuples visible to that snapshot. A single long-running transaction can cause table bloat for the entire database. Monitor `pg_stat_activity` for old transactions.
- **Serialization failures**: Under `SERIALIZABLE` isolation, PostgreSQL uses **Serializable Snapshot Isolation (SSI)** with predicate locks. If the system detects a potential serialization anomaly, it aborts one of the conflicting transactions with a `serialization_failure` error. The application must be prepared to retry.

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **WAL-first is why PostgreSQL survives crashes**: The heap page can remain dirty in `shared_buffers` indefinitely. The WAL record on disk is what guarantees the change can be reconstructed during recovery. This separation of the durability guarantee (WAL) from the actual data file update (background flush) is the foundational principle of crash recovery in every serious database.

2. **Process-per-connection is why PgBouncer exists**: Each connection forks a dedicated backend process consuming ~5-10MB of memory. At 500 connections, that's 2.5-5GB just for connection overhead, plus context-switching costs. PgBouncer's transaction-mode pooling lets thousands of application connections share tens of actual backends — a 10-50x multiplexing ratio is common in production.

3. **Tuple header overhead dominates narrow tables**: The 23-byte header plus null bitmap means that for a narrow mapping table (e.g., two integer columns = 16 bytes of data), the per-row overhead exceeds the data itself. Understanding this matters when estimating storage for tables with billions of rows and when choosing between normalized and denormalized schemas.

4. **Index maintenance is often the write bottleneck**: A table with 5 indexes means 6 write operations per INSERT (1 heap + 5 index entries), each generating WAL records. This is why bulk-loading best practices are: drop indexes, COPY the data, recreate indexes. The difference can be 10x or more in load speed. It also explains why adding an index to a high-write table is a decision with ongoing cost.

5. **fsync at COMMIT is the latency floor**: Group commit (`commit_delay`) batches multiple transactions' WAL flushes into one fsync, amortizing the disk I/O cost. With SSDs, a single fsync takes ~100-200us; with spinning disks, ~5-10ms. This is a direct latency vs throughput trade-off, and understanding it explains why high-throughput OLTP systems tune `commit_delay` carefully.

6. **MVCC means the INSERT never blocks readers**: `t_xmin` is set to the current transaction ID. Any concurrent transaction with a lower snapshot simply doesn't see this tuple — no locks needed on the read path. This is PostgreSQL's fundamental concurrency guarantee: writers never block readers, readers never block writers. The cost is dead tuple accumulation (requiring VACUUM) and the per-row versioning overhead.

</details>

## Connections

- **Theory modules**: [[../../../part_1_foundations/01_operating_systems/04_persistence/persistence|Persistence]], [[../../../part_1_foundations/03_databases/04_recovery/recovery|Recovery]], [[../../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]], [[../../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]], [[../../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]], [[../../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]]
- **Building blocks**: [[../../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]], [[../../../part_3_building_blocks/07_building_blocks/02_caching|Caching]]
- **Related deep-dives**: [[../02_why_did_they_choose/cassandra_vs_postgres|Cassandra vs Postgres]], [[../02_why_did_they_choose/openai_postgresql|OpenAI's Choice of PostgreSQL]]
- **Design exercises**: [[../../08_high_level_design/04_twitter_timeline|Twitter Timeline]]
- **Low-level design**: [[../../10_low_level_design/08_write_through_cache|Write-Through Cache]], [[../../10_low_level_design/09_event_sourcing|Event Sourcing]]
