# Design: Figma's Multiplayer Engine

## Brief

Design the real-time collaboration system behind a browser-based design tool like Figma. Multiple users open the same document and see each other's changes — cursor movements, shape edits, text changes — with near-zero latency. The document is a complex tree of graphical objects, not just text.

## Before You Begin

Spend 5 minutes thinking about:
- How is a design document different from a text document for collaboration purposes?
- What happens when two users edit the same rectangle's color simultaneously?
- What consistency model does a visual design tool need? Can users briefly see different states?
- How many concurrent editors per document is realistic? What about viewers?
- What's the difference between cursor presence (showing where someone is) and operational sync (merging edits)?

## Requirements

### Functional Requirements
1. Multiple users can simultaneously edit a shared design document in real-time
2. All users see consistent document state within a short convergence window (~100ms)
3. Each user's cursor position, selection, and viewport are visible to other collaborators
4. Undo/redo works correctly per-user even during concurrent editing
5. Changes persist — closing and reopening shows the latest state
6. Offline edits are rare but should not cause data loss when reconnecting

### Non-Functional Requirements
- **Latency**: Local edits render immediately (0ms). Remote edits appear within 50-150ms (same region)
- **Availability**: 99.95% uptime for the collaboration service
- **Consistency**: Eventual consistency with convergence — all clients reach the same state
- **Scalability**: Up to 100 concurrent editors per document, 500 observers
- **Durability**: Zero data loss on committed changes

### Out of Scope
- Rendering engine and canvas implementation
- Asset management (image uploads, fonts)
- Version history / branching
- Commenting system
- Export functionality

## Scale Parameters

- **Daily active users**: ~4-5M DAU
- **Concurrent documents being edited**: ~500K at peak
- **Average collaborators per document**: 2-5 (but tail can reach 100+)
- **Document size**: 10KB-50MB (median ~500KB, large files with many components)
- **Edit operations per second per document**: 10-50 (bursty — drag operations generate rapid updates)
- **Cursor/presence updates**: 10-30 per second per active user
- **Persistent storage**: ~2PB total across all documents

## Design Sections

### 1. Document Model and Operation Representation

Think about: A Figma document is not a flat text string — it's a tree of objects (frames, shapes, text layers, groups). Each object has an ID and a set of properties (position, color, size, rotation, opacity, etc.). How do you represent edits to this structure?

Consider:
- How do you identify a specific property on a specific object? (Object ID + property key)
- What does an "operation" look like? (Set object X's property Y to value Z)
- How do you handle structural changes — adding a child, removing an object, reordering layers?
- What's the minimal unit of conflict? Two users changing the same property on the same object.

**Interviewer follow-up**: "Two users simultaneously edit the same text layer. User A types 'Hello' at position 0, User B types 'World' at position 5 of the original empty text. How does your system resolve this? Is the result 'HelloWorld', 'WorldHello', or something else?"

**Interviewer follow-up**: "How do object IDs get assigned? If two users create new objects simultaneously, how do you avoid ID collisions without a server round-trip?"

### 2. Conflict Resolution Strategy

Think about: You need a strategy for when two users edit the same object at the same time. The classic approaches are Operational Transformation (OT) and Conflict-free Replicated Data Types (CRDTs). But Figma's document is a property map, not a text string — does that change the trade-offs?

Consider:
- Last-writer-wins (LWW) per property: simple, works well for non-text properties (color, position, size)
- What granularity of conflict detection? Per-object? Per-property? Per-character?
- Do you need a centralized server to determine ordering, or can clients resolve conflicts independently?
- What are the trade-offs of true decentralized CRDTs vs. a centralized authority that simplifies ordering?

**Interviewer follow-up**: "Your system uses last-writer-wins per property. User 1 drags a rectangle from (0,0) to (100,100) — this generates a stream of position updates. User 2 changes that rectangle's color from red to blue. Walk me through exactly what happens. Can the color change be 'lost' because a position update overwrites it?"

**Interviewer follow-up**: "For text editing within a design tool (like text layers or code blocks), LWW per-property breaks down — you can't just take the last full text string. What do you do differently for text vs. non-text properties?"

### 3. Server Architecture and State Management

Think about: The server needs to receive operations from all clients, determine ordering, apply conflict resolution, and broadcast the resolved state. How do you architect this for hundreds of thousands of concurrent documents?

Consider:
- One process per active document vs. shared process pool
- Where does the authoritative document state live? (In-memory, database, or both?)
- How do you handle document lifecycle — opening, checkpointing, closing?
- What happens when the server process for a document crashes?

**Interviewer follow-up**: "Your document server holds state in memory. A document has 100 concurrent editors generating 50 ops/sec total. The server crashes. How do you recover? What's the data loss window?"

**Interviewer follow-up**: "How do you decide when to write the in-memory state to persistent storage? Every operation? Batched? What are the trade-offs of each approach?"

### 4. Real-Time Transport Layer

Think about: You need a persistent, bidirectional, low-latency connection between each client and the document server. How do you implement this at scale?

Consider:
- WebSocket as the primary transport
- Connection management: what happens on disconnect/reconnect?
- Message format: binary vs. JSON vs. protobuf
- Operation batching: individual ops or micro-batches?
- How do you handle clients on slow or unstable connections without blocking other clients?

**Interviewer follow-up**: "A user's internet connection drops for 30 seconds, during which they make 15 edits locally. They reconnect. Walk me through the reconciliation process. How does the client know what it missed? How does the server handle the client's queued operations?"

**Interviewer follow-up**: "You're choosing between JSON, protobuf, and a custom binary format for operation messages. Each edit generates a message that's broadcast to all connected clients. At 50 ops/sec with 100 clients, that's 5,000 messages/sec through the server. How does message format choice affect throughput, and what's the dominant cost — serialization, network transfer, or deserialization?"

### 5. Presence System (Cursors, Selections, Viewports)

Think about: Presence — showing where other users' cursors are, what they've selected, and what part of the canvas they're viewing — is separate from document sync. It has different requirements: higher frequency, lower durability, and tolerance for loss.

Consider:
- Presence updates don't need persistence or conflict resolution — they're ephemeral
- Update frequency: cursor position changes every frame during a drag (60 Hz)
- How do you avoid flooding the server and other clients with presence data?
- Viewport awareness: should you send presence updates for users whose cursors are off-screen?

**Interviewer follow-up**: "100 users are in the same document. Each sends cursor position updates 30 times per second. That's 3,000 presence messages per second that need to be broadcast to 99 other users each. How do you handle this without overwhelming the network?"

**Interviewer follow-up**: "A user's viewport shows only 10% of the canvas. Should the server send them presence updates for cursors outside their viewport? What's the trade-off between bandwidth savings and the 'surprise cursor' problem when the user pans their view?"

### 6. Persistence and Checkpoint Strategy

Think about: The authoritative state lives in memory on the document server, but you need durability. How and when do you write to persistent storage?

Consider:
- Full document snapshots vs. operation log (event sourcing)
- Checkpoint frequency vs. recovery time trade-off
- Storage format: how do you serialize a complex document tree efficiently?
- How do you handle the "cold open" — loading a document that hasn't been accessed in weeks?

**Interviewer follow-up**: "A document is 50MB. Writing a full checkpoint every 30 seconds is expensive. But if you only store the operation log, recovery requires replaying potentially millions of operations. How do you balance this?"

**Interviewer follow-up**: "A large enterprise customer has 500 design files, each with 5-20 concurrent editors. That's potentially 5,000+ active document processes. How do you manage process lifecycle — when do you spin up a document process, when do you tear it down, and how do you handle the 'thundering herd' when a popular file is opened by 50 people at once?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Centralized server authority vs. true peer-to-peer CRDTs** — A centralized server simplifies conflict resolution (the server determines operation order) and avoids the full complexity of decentralized CRDTs. The cost is a single point of failure per document and added latency for the server round-trip. For a product with reliable connectivity and a cloud-first model, centralization wins. For offline-first tools, CRDTs may be necessary.

2. **Last-writer-wins vs. merge semantics** — LWW is simple and predictable: if two users change the same property, one wins. The alternative — merging changes (like combining two text edits) — is more complex but preserves more intent. The right answer depends on the property type: LWW for colors, positions, sizes; merge semantics for text content.

3. **Operation granularity: per-property vs. per-object vs. per-subtree** — Fine-grained operations (per-property) minimize conflicts but increase message volume. Coarse-grained operations (per-object) reduce messages but cause unnecessary conflicts. The sweet spot is per-property for most edits, with batched structural operations.

4. **In-memory state vs. durable-first architecture** — Holding document state in memory provides the lowest latency for reads and writes. The risk is data loss on crash. The alternative — writing every operation to durable storage before acknowledging — adds latency. The pragmatic approach is in-memory with periodic checkpoints and a WAL for the gap.

5. **Checkpoint frequency vs. recovery time** — Frequent checkpoints minimize data loss and recovery time but consume I/O and storage bandwidth. Infrequent checkpoints are cheaper but increase the recovery window. A 30-60 second checkpoint interval with WAL for interim operations balances both.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Clearly defines the document model (tree of objects with typed properties, not just "a document")
- [ ] Explains conflict resolution strategy with specific examples (LWW per property, not hand-waving about "CRDTs")
- [ ] Separates the concerns of document sync vs. presence (different durability and frequency requirements)
- [ ] Addresses the server architecture for concurrent documents (process-per-document, in-memory state)
- [ ] Discusses persistence strategy with specific checkpoint/WAL trade-offs
- [ ] Handles reconnection and offline scenarios (operation buffering, state reconciliation)
- [ ] Considers the text-editing special case (why LWW breaks for text content)
- [ ] Provides realistic scale numbers and matches architecture to them
- [ ] Discusses failure modes (server crash, split-brain, slow clients)
- [ ] Demonstrates awareness that "real-time" has different meanings for different operations (local render vs. remote propagation)

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Figma does NOT use true CRDTs — they use a centralized server as the ordering authority.** The server receives operations from all clients, assigns a global ordering, resolves conflicts, and broadcasts the result. This eliminates the hardest part of CRDTs (decentralized convergence) at the cost of requiring server connectivity. The server is the single source of truth for operation ordering, which dramatically simplifies the conflict resolution algorithm. Clients apply operations optimistically and roll back if the server disagrees.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (WebSockets)]], [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]], Dealing with Contention

2. **The document model is a tree of objects — each with a unique ID and a property map — similar to the HTML DOM.** Conflict resolution operates at the property level: if two users change different properties on the same object (e.g., one changes color, another changes position), both changes apply with no conflict. Conflict only occurs when two users change the *same property* on the *same object*, resolved by last-writer-wins. This per-property granularity is why most concurrent edits in practice don't conflict at all.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (data modeling)]], Real-time Updates

3. **The server creates a separate process per active document, holding document state in-memory and checkpointing to persistent storage every 30-60 seconds (with WAL for durability between checkpoints).** This process-per-document model provides isolation (one document's load doesn't affect another) and simplifies concurrency (single-threaded processing of operations within a document). Checkpoints are full document snapshots. The WAL captures operations between checkpoints so crash recovery replays at most 30-60 seconds of operations, not the entire document history.
   - *Pattern Tags*: Scaling Writes, [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (in-memory state)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (WAL)]]

4. **Atomic property changes mean edits don't partially merge.** If the current value of a text property is "B", User 1 changes it to "AB", and User 2 changes it to "BC", the result is either "AB" or "BC" — never "ABC". This is a deliberate design choice: property-level LWW treats each write as a complete replacement, not a character-level merge. For the design tool's primary use case (shapes, colors, positions), this is the right trade-off. Users rarely type into the same text layer simultaneously, and when they do, losing one edit is acceptable.
   - *Pattern Tags*: Dealing with Contention, [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (conflict resolution)]]

5. **Clients generate their own unique object IDs (UUIDs or similar) without server coordination.** This is critical for latency — creating a new shape must render immediately without waiting for a server round-trip to assign an ID. UUID collisions are statistically impossible at this scale. The server never assigns IDs; it only validates and orders operations that reference client-generated IDs.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (idempotency)]], Scaling Writes

6. **For text editing within the design tool (e.g., Code Layers, introduced 2025), Figma moved to Eg-walker — an event-graph-based algorithm that replaces CRDTs for text.** Eg-walker uses an event graph (a DAG of editing operations, similar to a git commit graph) and a git-rebase-like conflict model: when concurrent edits conflict, one branch is "rebased" onto the other. This provides better merge semantics for text than LWW (which would lose edits) without the full overhead of CRDTs (which require complex metadata per character). This shows that the "right" conflict resolution strategy depends on the data type — Figma uses different algorithms for property maps vs. text content.
   - *Pattern Tags*: Real-time Updates, Dealing with Contention, [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (event sourcing)]]

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] — Lamport clocks, causal ordering (how the server determines operation order)
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — leader-follower model (the document server is the leader, clients are followers)
  - [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] — the document server's single-threaded processing per document avoids internal concurrency bugs
  - [[../../part_1_foundations/01_operating_systems/04_persistence/persistence|Persistence]] — WAL + checkpoint is the same durability pattern used in databases
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — WebSocket protocol design, message format
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — in-memory document state as a write-through cache
  - [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] — routing clients to the correct document server (connection affinity)
- **Related exercises**:
  - [[02_notion_realtime_editor|Design: Notion Real-Time Editor]] — similar real-time sync but with block-based model and offline-first
  - [[03_collaborative_code_editor|Design: Collaborative Code Editor]] — similar collaboration but with syntax-aware constraints
  - [[22_dropbox_file_sync|Design: File Storage & Sync]] — similar sync and conflict resolution problem (file tree vs. document tree)
  - [[20_stock_trading_platform|Design: Stock Trading Platform]] — similar real-time pub/sub fan-out for market data
- **systems-forge modules**:
  - Trees and DAGs — the document model is a tree; the event graph (Eg-walker) is a DAG
  - Hash maps — property maps on each object are hash maps
