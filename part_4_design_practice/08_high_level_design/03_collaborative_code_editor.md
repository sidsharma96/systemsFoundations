# Design: Collaborative Code Editor

## Brief

Design the backend for a collaborative code editor — like VS Code or Cursor but with real-time multiplayer. Multiple developers work in the same codebase simultaneously, seeing each other's cursors, edits, and terminal output. The editor needs to handle syntax-aware editing, integrate with language servers for intellisense, and provide shared embedded terminals. Think of it as Figma for code.

## Before You Begin

Spend 5 minutes thinking about:
- How is code editing different from document editing for collaboration? (Syntax matters, indentation is semantic, a single character can break the entire file)
- What's the collaboration unit — a file, a function, a project? Can two people edit the same line?
- How do you handle the case where User A's edit introduces a syntax error that breaks User B's autocomplete?
- What's the role of the language server protocol (LSP) in a multiplayer editor? Who runs the language server — each client or a shared server?
- How do embedded terminals work? Is terminal state shared or per-user?

## Requirements

### Functional Requirements
1. Multiple developers can simultaneously edit files in a shared project workspace
2. Real-time cursor positions, selections, and active file indicators for all collaborators
3. Syntax highlighting and language-aware features (autocomplete, go-to-definition, error diagnostics) work correctly during collaboration
4. Shared or per-user integrated terminal sessions
5. File operations: create, rename, delete, and move files and directories
6. Undo/redo is per-user and does not undo other users' changes
7. Workspace awareness: see which files other collaborators have open

### Non-Functional Requirements
- **Latency**: Local keystrokes render in <10ms. Remote edits appear within 100-200ms
- **Consistency**: All collaborators see the same file content once edits converge (eventual consistency, convergence within 200ms)
- **Availability**: 99.9% uptime for the collaboration layer
- **Scalability**: Up to 20 concurrent editors per workspace, 50 observers
- **Durability**: No edits lost — even if the server crashes mid-session

### Out of Scope
- Code execution / compute environments (assume terminal connects to a pre-existing container)
- Git integration details (push, pull, merge, branches)
- AI code generation / copilot features
- Deployment pipeline
- IDE extensions / plugin system

## Scale Parameters

- **Daily active users**: ~2M DAU (for a major cloud IDE product)
- **Concurrent active workspaces**: ~200K at peak
- **Files per workspace**: 100-10,000 (median ~500)
- **Average file size**: 5-50KB (code files), up to 5MB (generated files, data)
- **Edit operations per second per active file**: 5-30 (bursty during active typing)
- **Language server requests per workspace**: 2-10/sec (autocomplete, diagnostics, hover)
- **Terminal sessions**: 1-3 per user, with output bandwidth of 1-100KB/sec

## Design Sections

### 1. Collaboration Model — File-Level vs. Character-Level

Think about: In a design tool like Figma, the collaboration unit is a single document. In a code editor, the workspace has hundreds of files. How do you scope collaboration?

Consider:
- Do all collaborators share the entire workspace state, or only the files they have open?
- When two users edit the same file, how do you merge character-level changes? (This is a text-CRDT / OT problem)
- When two users edit different files, is there any interaction? (File-level operations like rename/delete can still conflict)
- How does file creation/deletion propagate to other users?

**Interviewer follow-up**: "User A renames `utils.js` to `helpers.js`. Simultaneously, User B edits `utils.js` and adds an import to it from another file. Walk me through how your system handles this — the file User B is editing no longer has the path they think it does."

**Interviewer follow-up**: "In practice, how do you avoid the 'two people editing the same function' problem from being annoying? Figma solves this with spatial separation (large canvas). What's the code editor equivalent?"

### 2. Text CRDT/OT for Code Files

Think about: Code is linear text, so you need a text collaboration algorithm. But code has properties that plain text doesn't — indentation is semantic, brackets must balance, and a single missing semicolon can cascade errors across the file.

Consider:
- OT (Operational Transformation) vs. CRDT (Yjs, Automerge, diamond-types) for text merging
- How do you represent operations? Character-by-character insertions/deletions, or larger chunks?
- How does the text-level collaboration interact with syntax highlighting and error diagnostics?
- What happens when User A's edit causes a syntax error in a region User B is actively editing?

**Interviewer follow-up**: "You chose a text CRDT (Yjs). Each character now carries metadata — logical timestamps, origin info. For a 10,000-line file, how much overhead does this add? What happens to CRDT metadata when you save the file to disk?"

**Interviewer follow-up**: "User A selects lines 50-100 and deletes them. User B is typing on line 75. In your CRDT model, what happens to User B's cursor? What does User B see?"

### 3. Language Server Integration in Multiplayer

Think about: Language servers (LSP) provide autocomplete, diagnostics, go-to-definition, and refactoring. In single-player mode, one language server runs per workspace. In multiplayer, all edits from all users need to be reflected in the language server's view of the code.

Consider:
- Where does the language server run? On each client? On the server? One per workspace?
- If the language server runs on the server, how do you keep it synchronized with all real-time edits?
- Diagnostics (errors, warnings) — are they computed once and shared, or per-user?
- Autocomplete is latency-sensitive — can you afford a server round-trip for each keystroke?

**Interviewer follow-up**: "The language server takes 500ms to re-analyze the project after a change. During those 500ms, three more edits arrive. How do you handle this? Do you queue edits? Debounce? What does the user see during this window?"

**Interviewer follow-up**: "Different users might have different TypeScript settings or extensions. How do you handle workspace configuration in a multiplayer context?"

### 4. Workspace and File System Abstraction

Think about: The code editor operates on a project — a tree of files and directories. This file system might be local, remote (SSH), or a container-based cloud workspace. How do you abstract this for collaboration?

Consider:
- Virtual file system: all file operations go through an abstraction layer
- File locking vs. concurrent editing: should two users be able to edit the same file? (Yes — that's the whole point)
- Large binary files: `.png`, `.wasm`, `node_modules` — these shouldn't go through the CRDT layer
- File watching: when a build tool or test runner modifies files, how do those changes propagate to collaborators?

**Interviewer follow-up**: "User A runs `npm install` in their terminal, which creates 50,000 files in `node_modules/`. Should these file creations propagate to User B's editor in real time? How do you handle bulk file system changes from non-editor processes?"

**Interviewer follow-up**: "User A runs `git checkout feature-branch`, which modifies 200 files including 3 files that User B has open with unsaved changes. How does your virtual file system layer handle this? Does User B lose their unsaved edits, or do you detect the conflict and let them choose?"

### 5. Terminal Sharing and Session Management

Think about: Embedded terminals are a key feature. But terminal sharing is fundamentally different from text collaboration — terminal output is a stream, not a document.

Consider:
- Shared terminal (all users see the same terminal) vs. per-user terminals visible to others
- Terminal output can be high-bandwidth (a build log, `cat` on a large file)
- How do you handle input in a shared terminal? Can multiple users type simultaneously?
- Terminal state includes more than text — cursor position, colors (ANSI escape codes), scrollback buffer

**Interviewer follow-up**: "User A is running a long-running test suite in a shared terminal. User B opens the workspace and should see the terminal output so far. How much terminal history do you retain? How do you replay terminal state for late-joining users?"

**Interviewer follow-up**: "A shared terminal is streaming build output at 100KB/sec. One collaborator is on a slow 3G connection with 50KB/sec bandwidth. Do you drop terminal frames for the slow client, buffer them, or degrade gracefully? How do you prevent one slow consumer from affecting the experience for other collaborators?"

### 6. Persistence, Recovery, and Session Lifecycle

Think about: A code editing session can last hours. Files are constantly being modified. How do you persist changes and recover from failures?

Consider:
- Auto-save: how often do you write to the underlying file system?
- Crash recovery: if the collaboration server crashes, how do you recover the session?
- Session lifecycle: what happens when the last user leaves? When the first user reopens the workspace?
- Conflict between editor state and disk state (e.g., `git pull` changes files underneath the editor)

**Interviewer follow-up**: "A user has unsaved changes in 15 files, and the collaboration server crashes. The server restarts. How does the user recover their unsaved work? What if two users both had unsaved changes to the same file?"

**Interviewer follow-up**: "The last user leaves a workspace at 5 PM. Nobody opens it again until 9 AM the next day. Do you keep the collaboration server and CRDT state in memory for 16 hours? What's the cold-start cost when the first user reopens the workspace? How do you decide when to tear down idle sessions?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **OT vs. CRDT for text editing** — OT is simpler with a central server and has decades of production experience (Google Docs uses OT). CRDTs (Yjs, Automerge) work without a central server and support offline editing natively. CRDTs carry per-character metadata overhead (~2-5x raw text size in memory). For a cloud-based editor (always-online), OT is simpler. For an offline-capable editor, CRDTs are necessary.

2. **Server-side vs. client-side language server** — Running the language server on the server ensures all users see consistent diagnostics and is easier to synchronize with real-time edits. But it adds latency for autocomplete (server round-trip) and requires server-side compute per workspace. Client-side language servers are faster for the individual user but create divergent diagnostics across collaborators.

3. **Shared terminal model vs. per-user terminals** — A shared terminal is simpler and enables pair programming. But it creates coordination problems (two people typing in the same terminal). Per-user terminals with view-only sharing for observers is more flexible but more complex to implement and consumes more server resources.

4. **File-level collaboration scope vs. workspace-level** — File-level scoping (only sync files that are opened by collaborators) reduces bandwidth and complexity. Workspace-level (sync the entire file tree) ensures collaborators see file operations (creates, renames) immediately. The pragmatic approach: sync the file tree structure globally, sync file contents only for open files.

5. **Eager CRDT synchronization vs. lazy file loading** — Eagerly initializing a CRDT for every file in the workspace ensures instant collaboration when a user opens any file, but wastes memory and bandwidth for files nobody opens. Lazy initialization (spin up the CRDT when a file is first opened by a collaborator) is more efficient but adds latency on first open.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Distinguishes between file-tree-level sync and within-file text collaboration (different problems, different solutions)
- [ ] Selects and justifies a text collaboration algorithm (OT or CRDT) with trade-offs
- [ ] Addresses language server integration — where it runs, how it stays synchronized, latency for autocomplete
- [ ] Handles file system operations (rename, delete) that interact with active editing sessions
- [ ] Discusses terminal sharing model with concrete consideration of bandwidth and state replay
- [ ] Addresses the "non-editor file changes" problem (build tools, git operations modifying files)
- [ ] Covers session lifecycle: what happens on crash, reconnect, last user leaving
- [ ] Considers the metadata overhead of CRDTs (or server state for OT) and its impact on performance
- [ ] Provides a persistence strategy (auto-save frequency, crash recovery)
- [ ] Scales to realistic numbers — 200K concurrent workspaces, 500 files per workspace

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **The hardest part isn't text collaboration — it's the interaction between real-time edits and the broader toolchain.** Text CRDTs/OT are well-understood problems with battle-tested libraries (Yjs, ShareDB, OT.js). The unique challenge in a code editor is that edits trigger cascading effects: a language server re-analysis, diagnostic updates, file watcher events, and terminal interactions. Coordinating these side effects across multiple collaborators is where the real complexity lives.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (event propagation)]], [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (event-driven)]], Multi-Step Processes

2. **File-tree synchronization and file-content synchronization are two separate systems with different characteristics.** The file tree is small (a list of paths and metadata) and can be eagerly synced to all collaborators. File content is large and should only be synced for files that at least one collaborator has open. This separation mirrors how Notion handles block metadata (eager) vs. block content (lazy). The file tree sync uses a simple last-writer-wins model (rename/delete are atomic operations), while file content uses a CRDT for character-level merging.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (partitioning)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (lazy loading)]], Scaling Reads

3. **The language server should run server-side, shared across all collaborators in a workspace, with debounced synchronization.** Running one language server per client wastes compute and produces divergent diagnostics. A shared server-side language server receives a merged view of all edits (via the CRDT/OT layer), debounces analysis (re-analyze at most every 300ms), and broadcasts diagnostics to all clients. Autocomplete, however, needs lower latency — it can use a client-side prediction with server-side validation pattern, similar to how games handle client-side prediction.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing (resource allocation)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (prediction/invalidation)]], Scaling Reads

4. **CRDT metadata is the hidden cost of collaboration.** Libraries like Yjs store logical clock metadata per character — an empty file has zero overhead, but a 10,000-line file that's been heavily edited can have CRDT metadata 3-5x the size of the raw text. This metadata lives in memory, not on disk (the saved file is just the plain text). Solutions: periodic CRDT garbage collection (compacting tombstones and old metadata), limiting the collaboration history depth, and initializing new CRDTs from the saved file state when sessions restart.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (compaction)]], [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order (logical clocks)]], Scaling Writes

5. **Terminal sharing is a broadcast problem, not a collaboration problem.** Unlike text editing (where merging two users' changes is hard), terminal sharing is straightforward: there's one canonical terminal state (the server-side PTY process). The challenges are bandwidth (terminal output can be high-volume), late-joiner state replay (how do you reconstruct the terminal screen for a user who joins mid-session?), and input arbitration (if two users type in a shared terminal, keystrokes are interleaved). The terminal is essentially a server-rendered stream — much closer to video streaming than to document collaboration.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (streaming)]], Real-time Updates

6. **The "non-editor process" problem (git pull, npm install, build tools) requires file system event coalescing.** When `npm install` creates 50,000 files, you don't send 50,000 individual create events to collaborators. Instead, the file system watcher coalesces rapid changes into batched updates, with a debounce window (e.g., 1 second). Large bulk operations are detected heuristically (>100 changes in 1 second) and communicated as a single "workspace changed, resync file tree" event rather than individual operations. This is analogous to how databases handle bulk imports differently from individual inserts.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues (batching)]], [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting|Rate Limiting (debouncing)]], Scaling Writes

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] — CRDT logical timestamps, causal ordering of edits
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — the collaboration server replicates file state to all connected clients
  - [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency|Concurrency]] — terminal multiplexing, concurrent edit processing
  - [[../../part_1_foundations/02_networking/02_transport/transport|Transport]] — WebSocket as the collaboration transport, handling reconnection
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — WebSocket protocol for collaboration, REST for file operations
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — CRDT state as in-memory cache, lazy file content loading
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — operation propagation, terminal output streaming
  - [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Load Balancing]] — routing collaborators to the same workspace server (sticky sessions)
- **Related exercises**:
  - [[01_figma_multiplayer|Design: Figma Multiplayer]] — similar real-time collaboration but with a property-map model instead of linear text
  - [[02_notion_realtime_editor|Design: Notion Real-Time Editor]] — similar offline-first + collaboration challenge but with block-based model
  - [[../10_low_level_design/05_pub_sub_system|Design: Pub/Sub System]] — terminal output broadcasting is a pub/sub pattern
- **systems-forge modules**:
  - Trees — the file system and AST are both trees
  - Ropes/piece tables — efficient text editing data structures often used under CRDTs
