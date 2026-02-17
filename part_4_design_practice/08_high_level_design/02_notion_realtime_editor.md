# Design: Notion's Real-Time Block Editor

## Brief

Design the backend for a collaborative document editor where documents are composed of blocks — paragraphs, headings, lists, tables, embeds, databases. Multiple users edit the same page simultaneously across devices, and the system must support offline editing with eventual sync. The block-based model means users rarely edit the same atomic unit, but structural changes (reordering, nesting) create interesting conflicts.

## Before You Begin

Spend 5 minutes thinking about:
- How is a block-based document different from a plain-text document for conflict resolution?
- What happens when one user is editing a paragraph while another user drags that paragraph to a new position?
- What does "offline-first" mean for a collaborative editor? How do you reconcile hours of divergent offline edits?
- What's the right granularity for a "block"? Is a single bullet point a block? A table cell? An entire table?
- How do block-level permissions work? (e.g., a locked section within an otherwise editable page)

## Requirements

### Functional Requirements
1. Documents are composed of typed blocks arranged in a tree (blocks can contain child blocks)
2. Multiple users can edit the same page concurrently with real-time sync
3. Offline editing works — changes sync when connectivity is restored
4. Block-level operations: create, delete, update content, move, nest/unnest
5. Rich block types: text (with inline formatting), headings, lists, toggles, tables, code blocks, embeds, database views
6. Comments and mentions anchored to specific blocks
7. Page-level and block-level permissions (some blocks can be locked or restricted)

### Non-Functional Requirements
- **Latency**: Local edits render instantly. Remote edits visible within 200ms (same region), 500ms (cross-region)
- **Availability**: 99.9% uptime
- **Consistency**: Eventual consistency with causal ordering (a user's own edits always appear in order)
- **Offline**: Support hours of offline editing with deterministic merge on reconnect
- **Durability**: Zero data loss on committed changes

### Out of Scope
- Full Notion database/relation system (treat databases as a block type with an external service)
- Search and indexing pipeline
- Import/export functionality
- Template system
- Public page sharing infrastructure

## Scale Parameters

- **Daily active users**: ~35M DAU
- **Concurrent page sessions**: ~2M at peak
- **Average blocks per page**: 50-200 (but pages with 5,000+ blocks exist)
- **Average edits per active session**: 100-300 operations per 30-minute session
- **Block operations per second (global)**: ~2M ops/sec at peak
- **Total pages**: ~5B
- **Total blocks**: ~500B
- **Storage**: ~50PB across all workspaces

## Design Sections

### 1. Block Data Model

Think about: Every block has a type, content, and position within the document tree. How do you represent this in a way that supports efficient editing, querying, and conflict resolution?

Consider:
- Block identity: unique ID, type, properties, content, parent pointer, ordering among siblings
- How do you order siblings? Array index? Fractional indexing? Linked list?
- What metadata does each block carry? (created_by, last_modified, version, permissions)
- How deep can nesting go? Is there a practical limit?

**Interviewer follow-up**: "You chose array-based ordering for sibling blocks. User A moves block 3 to position 1, User B moves block 5 to position 1. What happens? Now consider fractional indexing — how does that change the conflict story?"

**Interviewer follow-up**: "A page has 3,000 blocks. A user opens it. How much data do you send to the client? Do you send all 3,000 blocks immediately, or paginate? What are the trade-offs for collaborative editing if you paginate?"

### 2. Real-Time Sync Protocol

Think about: When a user edits a block, how does that change propagate to other users viewing the same page? What guarantees do you provide about ordering and consistency?

Consider:
- Operation types: `update_content(block_id, new_content)`, `move_block(block_id, new_parent, new_position)`, `create_block(...)`, `delete_block(block_id)`
- Causal ordering: if User A creates a block and User B replies to it, the reply must not appear before the creation
- How do you handle concurrent content edits within a single text block? (This is the same problem as Figma's text editing)
- Do you use OT, CRDTs, or a server-authoritative model?

**Interviewer follow-up**: "User A is offline for 2 hours, making 500 edits. When they reconnect, those edits need to merge with the 300 edits other users made during that time. Walk me through the reconciliation protocol. What's the worst case for merge conflicts?"

**Interviewer follow-up**: "How do you handle the case where User A edits the content of block X while User B deletes block X? What should the user experience be?"

### 3. Offline-First Architecture

Think about: Unlike Figma (which assumes connectivity), Notion supports meaningful offline editing. This changes the architecture fundamentally — you can't rely on a central server for ordering.

Consider:
- Local-first storage: the client maintains a full local copy of the page
- Change tracking: how does the client track what changed while offline?
- Merge strategy on reconnect: how do you reconcile divergent histories?
- What data structure supports efficient diff and merge? (Operation log? Version vectors?)

**Interviewer follow-up**: "Two users are both offline. User A restructures the entire page — moves blocks around, deletes sections, adds new content. User B edits the content of 10 blocks that User A deleted. When both reconnect, what happens? How do you avoid 'resurrection' of deleted blocks while preserving User B's content?"

**Interviewer follow-up**: "A user edits a page offline for 6 hours, accumulating 2,000 operations. When they reconnect, do you replay all 2,000 operations one by one against the server state, or do you compute a single diff? What are the latency and correctness trade-offs of each approach at scale?"

### 4. Storage and Persistence Layer

Think about: With 500B blocks across 5B pages, how do you store, query, and retrieve block data efficiently?

Consider:
- Block storage: relational DB (PostgreSQL), document DB (MongoDB), or custom storage?
- How do you load a page? Single query for all blocks, or block-by-block?
- How do you handle the write volume? (2M block operations/sec globally)
- Partitioning strategy: by page? By workspace? By block?
- Do you store the current state, the operation history, or both?

**Interviewer follow-up**: "You're using PostgreSQL with pages partitioned by workspace ID. A workspace has 100K pages and 10M blocks. The `blocks` table for this workspace has 10M rows. How do you ensure page-load queries (fetch all blocks for page X) are fast?"

**Interviewer follow-up**: "You mentioned storing operation history for undo/redo and offline merge. That history grows without bound. How do you manage it? When can you safely compact or discard old operations?"

### 5. Block-Level Permissions and Access Control

Think about: Different blocks on the same page can have different permission levels. A template might have locked header blocks that only admins can edit, while the body is editable by anyone.

Consider:
- Permission model: inherit from parent, override per block, role-based (viewer, editor, admin)
- How do you enforce permissions in real-time sync? (Server-side validation before broadcast)
- How do permissions interact with offline editing? (Client might not have current permissions)
- Performance: checking permissions per block on every operation could be expensive

**Interviewer follow-up**: "A user with editor permissions restructures a page, moving a locked block into a new position. Is this allowed? They're not editing the block's content, just its position. Where do you draw the permission boundary?"

**Interviewer follow-up**: "A workspace has 500 pages with block-level permissions. You need to check permissions on every real-time operation at 2M ops/sec globally. How do you keep the permission check latency under 5ms? What happens if the permission service is temporarily unavailable — do you fail open or fail closed?"

### 6. Rich Content and Embedded Objects

Think about: Blocks aren't just text. Tables, databases, embeds, and media all have unique editing and sync challenges.

Consider:
- Table blocks: a table is a block whose children are row blocks, which contain cell blocks — this is a deep nesting structure
- Database views: a database block references an external database service — how does sync work across this boundary?
- Embedded media: images and videos are stored separately (blob storage) — the block just holds a reference
- Code blocks: syntax highlighting needs language metadata; how does this interact with collaborative editing?

**Interviewer follow-up**: "Two users are editing the same table. User A adds a column, User B adds a row. These are structurally different operations. How does your system merge them? What if User A deletes the column that User B is actively editing a cell in?"

**Interviewer follow-up**: "A block contains an embedded image that's 15MB. Three users open the same page with this block. Do you serve the image from blob storage three times, or cache it? What happens if a user replaces the image while another user is still downloading the previous version?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Block granularity: fine vs. coarse** — A fine-grained model (every paragraph, every list item is a block) minimizes merge conflicts because users rarely edit the same block. But it increases the number of entities to sync, store, and render. A coarse model (a whole section is a block) reduces entity count but increases conflict probability. Notion chose fine granularity — each paragraph is a block — accepting the storage and sync overhead.

2. **Offline merge: automatic vs. manual conflict resolution** — Automatic merge (like git auto-merge) works silently for non-conflicting changes but can produce unexpected results for structural conflicts. Manual resolution (showing a diff to the user) is more correct but interrupts the workflow. The pragmatic approach: auto-merge for content edits within different blocks, surface conflicts for structural changes (moves, deletes) that affect blocks the user edited.

3. **Server-authoritative ordering vs. CRDTs for offline** — A centralized server simplifies online collaboration but doesn't work offline. True CRDTs work offline but add metadata overhead and complexity. A hybrid approach uses server ordering when online, CRDT-like merge when reconciling offline changes. This dual-mode system is more complex to implement but handles both cases well.

4. **Eager loading vs. lazy loading of blocks** — Loading all blocks on page open ensures the collaboration layer has the full document for conflict resolution. Lazy loading (viewport-based) reduces initial load time for large pages but complicates collaboration — you might receive an edit for a block you haven't loaded yet. The pragmatic solution: eager-load block metadata (IDs, types, parent pointers), lazy-load block content for off-screen blocks.

5. **Operation log retention vs. state snapshots** — Keeping the full operation history enables arbitrary undo, time travel, and audit trails. But the log grows without bound. State snapshots are compact but lose history. A compaction strategy that keeps recent operations (for undo) and periodic snapshots (for cold page loads) balances both.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Defines a clear block data model with tree structure, typed blocks, and sibling ordering strategy
- [ ] Explains the real-time sync protocol with specific operation types and ordering guarantees
- [ ] Addresses offline-first architecture — not just "sync later" but a concrete merge strategy
- [ ] Discusses the edit-delete conflict (User A edits content, User B deletes the block)
- [ ] Covers storage architecture that handles 500B blocks efficiently (partitioning, indexing)
- [ ] Addresses block-level permissions and their interaction with structural operations
- [ ] Handles large pages (3,000+ blocks) with a loading strategy that works for collaboration
- [ ] Discusses sibling ordering approach (fractional indexing vs. linked list vs. array) with trade-offs
- [ ] Considers the write volume (2M ops/sec) and partitioning strategy
- [ ] Mentions operational concerns: compaction of operation logs, data migration, schema evolution for block types

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Block-based editing reduces conflict probability to near zero for most workloads.** Because each block is an independent unit, two users only conflict when editing the *same block* at the *same time*. In practice, users work on different sections of a page. This is a fundamental advantage over text-based editors where any insertion shifts all subsequent positions. The block model turns a global ordering problem into many small, independent ordering problems.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (partitioning)]], Dealing with Contention

2. **Fractional indexing solves the sibling ordering problem without server coordination.** Instead of integer positions (which require renumbering on insert), each block's position is a fractional value between its neighbors. Inserting between positions 0.25 and 0.5 gets position 0.375. This works offline — two users inserting at the same position get different fractions and both appear. The trade-off is precision: after many insertions, the fractional representation grows. Periodic rebalancing (renumbering) is needed during quiet periods.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (ordering)]], [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]], Dealing with Contention

3. **Offline reconciliation is a three-way merge, not a two-way diff.** The client stores a "base version" (the last synced state), the "local version" (base + offline edits), and receives the "server version" (base + remote edits). Merge computes: local_changes = diff(base, local), remote_changes = diff(base, server), then applies both change sets to the base. This is exactly how `git merge` works. Without the base version, you can't distinguish "User A added this" from "User B deleted this."
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication (conflict resolution)]], [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order (version vectors)]], Multi-Step Processes

4. **The edit-delete conflict requires a policy decision, not a technical solution.** When User A edits a block's content while User B deletes it, technically both operations are valid. The product decision: Notion preserves the block (undoes the delete) because losing content is worse than keeping an unwanted block. The user who deleted it sees the block reappear with a marker. Alternative: move deleted-but-edited blocks to a "conflict bin." This is a product design decision masquerading as an engineering problem.
   - *Pattern Tags*: Dealing with Contention, [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (conflict semantics)]]

5. **Notion's actual architecture uses a hybrid sync model: server-authoritative when online, CRDT-like merge for offline reconciliation.** Online, the server acts as the single ordering authority (similar to Figma). Offline, clients accumulate an operation log with Lamport timestamps and version vectors. On reconnect, the client sends its operation log, the server merges it with the canonical state using causal ordering, and sends back the resolved state. This dual-mode approach is more complex than pure CRDT or pure OT, but matches the product reality: most editing is online (simple path), offline is the exception (complex path).
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (operation log)]], Real-time Updates

6. **Large pages (5,000+ blocks) require a tiered loading strategy.** Notion loads block metadata (IDs, types, parent relationships) eagerly for the full page, but loads block *content* lazily based on viewport position. This means the collaboration layer knows the full document structure (for conflict resolution on structural operations) but doesn't pay the bandwidth cost of loading all content. Blocks entering the viewport trigger content fetches. The challenge: an incoming real-time edit might reference a block whose content isn't loaded — the client applies the structural change immediately and fetches content on demand.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (lazy loading)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (pagination)]], Scaling Reads

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — the offline/online sync model is fundamentally a replication problem with conflict resolution
  - [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] — version vectors and causal ordering are critical for offline merge
  - [[../../part_1_foundations/03_databases/03_transactions/transactions|Transactions]] — block-level operations need atomicity (moving a block = delete from old parent + insert into new parent)
  - [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]] — block storage at 500B scale requires understanding of storage engine trade-offs
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — partitioning strategy for blocks table
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — block content caching, workspace-level caching
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — operation log as a durable queue for offline sync
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — WebSocket sync protocol, REST for initial page load
- **Related exercises**:
  - [[01_figma_multiplayer|Design: Figma Multiplayer]] — similar real-time sync but with a property-map model instead of blocks, no offline requirement
  - [[03_collaborative_code_editor|Design: Collaborative Code Editor]] — similar collaboration but with syntax constraints and language server integration
- **systems-forge modules**:
  - Trees — the document is a tree of blocks; tree operations (insert child, move subtree) are the core operations
  - Linked lists / fractional indexing — sibling ordering within a parent block
