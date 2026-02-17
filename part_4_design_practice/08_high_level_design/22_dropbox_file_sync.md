# Design: File Storage and Sync Service

## Brief

Design a cloud file storage and synchronization service — like Dropbox, Google Drive, or OneDrive — that lets users upload files from any device, sync them across all their devices, and share them with others. The system must handle large file uploads efficiently (multi-gigabyte files), detect and resolve sync conflicts when the same file is edited on two devices simultaneously, and deduplicate storage using content-addressable storage.

## Before You Begin

Spend 5 minutes thinking about:
- What happens if you upload a 5GB video file and the network drops at 4.2GB? Do you start over? How do you implement resumable uploads?
- 1,000 users upload the exact same 100MB PDF (a popular company document). Should you store 1,000 copies, or one copy with 1,000 references? How do you detect duplicates?
- A user edits a file on their laptop while offline. Their colleague edits the same file on their desktop. When both come online, how do you detect the conflict? How do you resolve it?
- Why do Dropbox and Google Drive use presigned URLs to let clients upload directly to object storage (S3/GCS) instead of uploading through the application server?
- When a user changes a single paragraph in a 50MB PowerPoint file, do you re-upload the entire 50MB? How does Dropbox avoid this?

## Requirements

### Functional Requirements
1. Upload files (any type, any size up to 50GB) from desktop, mobile, and web clients
2. Download files to any of the user's connected devices
3. Automatic sync: changes made on one device appear on all other devices within seconds
4. Chunked upload with resumability: large files are uploaded in chunks, and interrupted uploads resume from the last successful chunk
5. File sharing: users can share files/folders with specific users or via a shareable link with configurable permissions (view, edit)
6. Version history: maintain previous versions of files for 30-60 days, allowing rollback
7. Conflict detection and resolution: when the same file is edited on two devices simultaneously, detect the conflict and preserve both versions

### Non-Functional Requirements
- **Upload throughput**: Handle 100K+ concurrent file uploads
- **Sync latency**: File changes propagated to other devices within 5 seconds (when online)
- **Availability**: 99.95% for uploads, 99.99% for downloads (downloads served from CDN/object storage)
- **Durability**: 99.999999999% (11 nines) for stored files — zero data loss
- **Storage efficiency**: Deduplicate identical file content across users to reduce storage costs
- **Scalability**: Support 500M+ registered users, 100B+ stored files

### Out of Scope
- Real-time collaborative editing (that's Figma/Google Docs, not Dropbox)
- Full-text search within files
- Photo/video-specific features (thumbnails, galleries, transcoding)
- Desktop app sync engine implementation details (file system watchers, local database)
- Encryption key management and zero-knowledge encryption

## Scale Parameters

- **Registered users**: ~700M
- **Daily active users**: ~15M DAU
- **Files stored**: ~100B total, growing by ~1B/month
- **Total storage**: ~2 exabytes (2,000 PB) logical; ~500PB physical (after deduplication and compression)
- **Daily uploads**: ~1B file operations/day (new files + updates)
- **Average file size**: ~1.5MB (median ~300KB — dominated by documents and photos; tail includes multi-GB videos)
- **Large files (>100MB)**: ~0.5% of files, but ~40% of storage volume
- **Concurrent uploads**: ~100K at peak
- **Sync events per second**: ~50K (file change notifications across devices)
- **Chunk size**: 4MB (Dropbox's default)
- **Deduplication ratio**: ~4:1 (4 logical bytes for every 1 physical byte stored)

## Design Sections

### 1. Chunked Upload with Resumability

Think about: Uploading a 5GB file as a single HTTP request is unreliable — any network interruption means starting over. Chunking the file into fixed-size pieces (4MB) means a failure only loses one chunk, and the upload resumes from where it left off. This is how S3 multipart upload works — and in an interview, you must understand the mechanics, not just say "use S3."

Consider:
- Chunking process: the client splits the file into 4MB chunks (last chunk may be smaller). Each chunk is hashed (SHA-256) to produce a content hash (chunk_hash). The client sends the file metadata (filename, total size, total chunks, file_hash of the complete file) to the metadata service, which returns an upload_id.
- Chunk upload: each chunk is uploaded independently to object storage via a presigned URL. The client sends: `PUT /upload/{upload_id}/chunk/{chunk_number}` with the chunk data. The server verifies the chunk hash matches expectations.
- Resumability: the client maintains a local record of which chunks have been uploaded. On interruption, the client queries the server for the list of successfully uploaded chunks and resumes from the first missing chunk.
- Presigned URLs: the metadata service generates short-lived (15-minute) presigned URLs that allow the client to upload directly to object storage (S3, GCS) without the data flowing through the application server. This offloads bandwidth from the app tier to the storage tier.
- Completion: after all chunks are uploaded, the client sends a "complete upload" request. The server verifies all chunks are present, assembles the logical file record, and triggers sync notifications.

**Interviewer follow-up**: "A user uploads a 2GB file in 500 chunks. After uploading 490 chunks, their internet drops for 2 hours. When they reconnect, the presigned URLs for the remaining chunks have expired (15-minute TTL). How does the client resume? Does it need to re-request new presigned URLs?"

**Interviewer follow-up**: "You're using presigned URLs for direct-to-S3 upload. But presigned URLs bypass your application server — you can't inspect the data for malware or validate file types during upload. How do you handle content validation and security scanning?"

### 2. Content-Addressable Storage and Deduplication

Think about: When 1,000 users upload the exact same file (a popular company memo, a default OS file, a shared library), naive storage would keep 1,000 copies. Content-addressable storage (CAS) uses the file's content hash (SHA-256) as the storage key. If two files have the same hash, they're identical — store one copy, reference it twice. Dropbox achieves a ~4:1 deduplication ratio with this approach.

Consider:
- Content hash as key: the SHA-256 hash of the file content (or of each chunk, for chunk-level dedup) serves as the storage key. `chunk_storage_key = SHA-256(chunk_data)`.
- Chunk-level dedup: deduplication at the chunk level (4MB) is more powerful than file-level dedup. If a user modifies the first page of a 50MB PowerPoint, only the chunks containing that page are new — the other chunks are unchanged and already stored. The upload only needs to transfer the changed chunks.
- Dedup check before upload: before uploading each chunk, the client sends the chunk hash to the server. If the server already has a chunk with that hash, it skips the upload ("I already have this chunk"). This saves both bandwidth and storage. For common files, a 500MB file might require zero data transfer.
- Reference counting: each chunk has a reference count (how many file versions reference it). When a file is deleted, decrement the reference count for each of its chunks. When a chunk's reference count reaches 0, it can be garbage collected (deleted from object storage).
- Hash collision: SHA-256 collision probability is ~1 in 2^128. At 100B files, this is effectively zero. But for extra safety, some systems verify byte-level equality for chunks with the same hash before deduplicating. This is usually skipped in practice.

**Interviewer follow-up**: "A user has a 2GB file that's already been uploaded by another user. Your dedup check confirms all 500 chunks already exist. The 'upload' completes in milliseconds with zero data transfer. But the user is on a different account — should you grant them access to chunks uploaded by someone else? How do you handle access control with content-addressable storage?"

**Interviewer follow-up**: "You dedup at the 4MB chunk level. A user inserts one byte at the beginning of a 100MB file. Every chunk boundary shifts — all 25 chunks are now different despite only 1 byte changing. How does Dropbox handle this? (Hint: content-defined chunking vs. fixed-size chunking.)"

### 3. Metadata Service and File Tree

Think about: The metadata service maintains the file system tree for every user: directories, files, sharing permissions, and version history. It's the brain of the system — every sync operation begins with a metadata query. The actual file content lives in object storage; the metadata service only tracks what files exist, where they are, and who owns them.

Consider:
- File tree model: each entry (file or directory) has: `{file_id, parent_id, name, type, latest_version_id, owner_id, shared_with, created_at, modified_at}`. The tree is a hierarchical namespace similar to a file system.
- Version model: each file has an ordered list of versions. Each version has: `{version_id, file_id, chunk_list: [chunk_hash_1, chunk_hash_2, ...], size, created_at, created_by_device_id}`. The chunk list references chunks in the content-addressable store.
- Sync cursor: each device maintains a "sync cursor" — a monotonically increasing version number. When a device asks "what changed since I last synced?", the server returns all file changes with version numbers greater than the cursor. This is the core of the sync protocol.
- Sharding: shard metadata by user_id (or namespace_id for shared folders). All operations for a user's file tree hit the same shard, enabling transactional consistency within a user's namespace.
- Namespace joins: shared folders span multiple users' namespaces. A shared folder has its own namespace with its own change log. Users mount the shared namespace into their file tree.

**Interviewer follow-up**: "A user has 500,000 files in their Dropbox. A new device connects and needs to sync for the first time. How do you efficiently send the initial file tree to the device without transferring 500K individual file records over the network?"

**Interviewer follow-up**: "A user renames a folder that contains 10,000 files. In your metadata model, does this require updating 10,000 records? How do you make folder renames O(1) instead of O(n)?"

### 4. Sync Protocol and Conflict Resolution

Think about: The sync protocol is the heartbeat of a file storage service. It ensures that changes made on one device appear on all other devices. The challenge is handling concurrent edits: a user edits a file on their laptop (offline), and a colleague edits the same file on their desktop. When both devices sync, the system detects a conflict.

Consider:
- Change detection (client-side): the desktop client watches the local file system for changes (file watchers on macOS/Windows/Linux). When a file changes, the client computes the new chunk hashes, determines which chunks are new, uploads them, and sends the new file metadata (with new version) to the metadata service.
- Change notification (server-side): when the metadata service receives a file update, it sends a push notification (via long-polling or WebSocket) to all other devices connected to the same namespace: "file X has a new version."
- Change download: the receiving device queries the metadata service for the new version's chunk list, determines which chunks it already has locally (chunk-level dedup on the client side), downloads only the new chunks, and assembles the updated file locally.
- Conflict detection: a conflict occurs when two devices upload new versions of the same file concurrently (both based on the same parent version). The server detects this when it receives the second upload: the parent version no longer matches the latest version.
- Conflict resolution: Dropbox's approach — keep both versions. The server stores both as separate versions. On the user's device, the conflicting version appears as `filename (Conflicted copy from Device B 2026-02-14).ext`. The user manually merges or deletes. This is a "last-write-wins with conflict copies" strategy — simple, predictable, and avoids data loss.

**Interviewer follow-up**: "User A edits 'report.docx' on their laptop while offline. User B edits 'report.docx' on their desktop while online (the server has B's changes). User A comes online. How does the sync protocol detect this conflict? What if A's version is "better" — can the system merge them?"

**Interviewer follow-up**: "A user has 3 devices: laptop, desktop, and phone. They edit a file on the laptop, which syncs to the server. The server notifies the desktop and phone. The desktop downloads the update. The phone is on a slow cellular connection — the download takes 30 seconds. During those 30 seconds, the user edits the file again on the laptop. Now the phone is receiving a version that's already stale. How does the protocol handle this?"

### 5. Large File Optimization and CDN Distribution

Think about: While the average file is 1.5MB, the tail distribution includes multi-gigabyte videos, disk images, and database dumps. These large files stress both upload and download infrastructure. For downloads, especially shared files accessed by many users globally, CDN distribution is critical.

Consider:
- Presigned download URLs: when a user requests a file download, the metadata service generates a presigned URL pointing to the CDN or object storage. The client downloads directly, bypassing the application server.
- CDN for shared files: a file shared via a public link might be downloaded thousands of times. The first download is served from the origin (object storage); subsequent downloads are served from CDN edge caches. CDN TTL: set by cache-control headers on the presigned URL.
- Bandwidth optimization: for file updates, the client computes a diff between the old and new chunk lists. Only changed chunks are uploaded/downloaded. For a 1GB file where 40MB changed, only 10 chunks (40MB) transfer instead of 250 chunks (1GB).
- Transfer prioritization: small files (documents, code) are prioritized over large files (videos, backups) for sync. This ensures the user sees their document updates quickly even if a large file upload is in progress.
- Regional storage: store files in the region closest to the owner. For globally shared files, replicate to the region where they're most frequently accessed.

**Interviewer follow-up**: "A user shares a 500MB file via a public link that goes viral — 100K downloads in one hour. Your origin object storage can handle this, but bandwidth costs are significant. How does the CDN help, and what's the cache hit ratio you'd expect?"

**Interviewer follow-up**: "A user in Germany uploads a file. Their colleague in Japan needs to download it within 5 seconds (the sync latency SLA). The file is stored in the EU region. A cross-region download from EU to Japan adds 200ms of latency. How do you meet the SLA for the initial sync (before CDN caching)?"

### 6. Sharing and Access Control

Think about: File sharing adds a social dimension to what is otherwise a single-user file system. Shared folders must appear in multiple users' file trees, changes by any user must sync to all participants, and permissions must be enforced at every access point (metadata API, download URL, sync protocol).

Consider:
- Permission model: Owner, Editor (read + write), Viewer (read-only), Commenter (read + annotate). Permissions are set per file or per folder (inherited by contents).
- Shared folder namespace: a shared folder is its own namespace with its own change log. Each participant "mounts" the shared folder into their personal file tree. Changes by any participant publish to the shared namespace's change log, and all participants' devices receive sync notifications.
- Link sharing: generate a shareable URL with embedded access token. The link can be: (a) anyone with the link can view, (b) anyone with the link can edit, (c) restricted to specific email addresses. Link permissions can be revoked at any time.
- Access control enforcement: every file operation (read, write, share, delete) checks permissions against the requesting user. For presigned download URLs: the URL is generated only after permission verification; the URL itself doesn't contain permission data (it's a time-limited token for the storage layer).
- Large shared folders: a shared folder with 50 users and 100K files generates significant sync traffic — every file change notifies 50 devices. Notification batching and coalescing (group multiple changes into one notification per sync interval) reduce this load.

**Interviewer follow-up**: "A user shares a folder with 50 colleagues. Each colleague has 3 devices. A file in the shared folder is updated. That's 150 sync notifications. If the folder has 100 updates per day, that's 15,000 notifications per day from one folder. How do you scale notifications for large shared folders?"

**Interviewer follow-up**: "A user generates a 'view-only' shareable link and posts it on Twitter. 10,000 people click the link. How do you serve these downloads efficiently? Does each click hit your metadata service, or can you cache the permission check?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Fixed-size chunking vs. content-defined chunking** — Fixed-size chunks (4MB blocks) are simple to implement: split the file at fixed boundaries. But inserting data at the beginning of a file shifts all chunk boundaries, making every chunk "new" even though most content is unchanged. Content-defined chunking (Rabin fingerprint / rolling hash) sets chunk boundaries based on content patterns, so insertions only affect nearby chunks. Dropbox uses content-defined chunking for better dedup and smaller diffs. The trade-off: content-defined chunking has variable chunk sizes (harder to optimize storage) and requires a more complex client implementation.

2. **Server-mediated sync vs. peer-to-peer sync (LAN sync)** — Server-mediated sync routes all changes through the cloud: Device A → Server → Device B. This is simple and reliable but adds latency and uses internet bandwidth even when both devices are on the same LAN. Dropbox LAN Sync detects devices on the same network and transfers files directly, falling back to server sync if LAN transfer fails. The trade-off: LAN sync adds client complexity (discovery, direct transfer protocol, consistency with server state) but dramatically speeds up sync for common scenarios (two devices in the same office).

3. **Immediate sync vs. batched sync** — Syncing every file change immediately (on-save) provides the freshest state but generates high sync traffic for rapid-fire edits (e.g., a developer saving code every 10 seconds). Batched sync (coalesce changes over a 5-10 second window) reduces traffic but adds latency. The hybrid: immediate sync for files under 10MB, batched sync for large files and high-frequency changes. Dropbox uses a debounce: if a file changes multiple times within a short window, only the final state is synced.

4. **Conflict resolution: last-write-wins vs. preserve-both vs. auto-merge** — Last-write-wins (LWW) is simplest but loses one user's changes silently. Preserve-both (Dropbox's "conflicted copy") avoids data loss but requires manual resolution. Auto-merge (like Google Docs) preserves intent but requires understanding the file format (only works for text-like formats). For a generic file storage service that handles arbitrary file types (binary, images, executables), preserve-both is the only safe choice — you can't auto-merge a JPEG.

5. **Dedup at upload time vs. post-upload** — Checking for duplicate chunks before upload (client sends hash, server responds "already have it") saves bandwidth but adds a round-trip per chunk. Post-upload dedup (upload everything, dedup in background) is simpler but wastes bandwidth. The production answer: client-side dedup check for chunks (minimal overhead, major bandwidth savings for duplicate content). Dropbox saves petabytes of transfer per day with client-side dedup checks.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs chunked upload with resumability, including the metadata service and presigned URL workflow
- [ ] Explains content-addressable storage and chunk-level deduplication with content hash as the storage key
- [ ] Separates the metadata service (file tree, versions, permissions) from the storage layer (object storage for chunks)
- [ ] Designs the sync protocol: change detection (client), notification (server push), conflict detection (version mismatch), and conflict resolution strategy
- [ ] Handles large files with presigned URLs for both upload and download, bypassing the application server
- [ ] Addresses the content-defined chunking optimization for better dedup and smaller diffs (vs. fixed-size chunking)
- [ ] Discusses CDN distribution for popular shared files with cache-control strategy
- [ ] Designs the shared folder model with namespace-level sync and multi-user notifications
- [ ] Provides realistic scale numbers and matches architecture to them (100B files, 500PB physical storage after dedup)
- [ ] Addresses conflict resolution with a clear strategy (preserve both copies) and explains why auto-merge is impractical for generic file types

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Dropbox's architecture has three sharply separated components: metadata (what files exist), block storage (the actual bytes), and the sync engine (keeping devices consistent) — and this separation is the key architectural decision.** The metadata service is a strongly consistent database (sharded MySQL) that stores the file tree, version history, and chunk manifests. Block storage is a content-addressable object store (originally S3, now Dropbox's custom Magic Pocket) that stores deduplicated chunks keyed by SHA-256 hash. The sync engine is a notification service (long-polling or WebSocket) that tells devices when files have changed. These three components scale independently: metadata scales by sharding per user, block storage scales by adding storage nodes, and the sync engine scales by adding notification servers. Coupling any two of these (e.g., storing file metadata alongside file content) would force them to scale together, wasting resources.
   - *Pattern Tags*: Scaling Reads, Scaling Writes, [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (separation of concerns)]]

2. **Content-defined chunking (using a Rabin fingerprint / rolling hash) is what makes Dropbox's sync efficient — and it's dramatically better than fixed-size chunking for detecting changes.** Fixed-size chunking (split every 4MB) means that inserting one byte at the start of a file shifts all chunk boundaries — every chunk appears "new" even though the content is 99.999% unchanged. Content-defined chunking uses a rolling hash (Rabin fingerprint) over a sliding window of bytes to detect natural breakpoints in the content. The breakpoints are determined by the content itself, so inserting data only affects chunks near the insertion point. The result: a single-byte edit in a 1GB file produces 1-2 new chunks instead of 250. This reduces both upload bandwidth and storage (only changed chunks are stored as new). The chunk size varies (typically 1-8MB, averaging ~4MB), which makes storage management slightly more complex but the bandwidth savings are massive.
   - *Pattern Tags*: Handling Large Blobs, Scaling Writes, [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines (content-defined partitioning)]]

3. **Presigned URLs are the critical scalability trick — they let clients upload to and download from object storage directly, bypassing the application server entirely.** Without presigned URLs, every byte of every file would flow through the application server: client → app server → object storage. At 100K concurrent uploads averaging 1.5MB each, that's 150GB/s of bandwidth through the app tier — impossible. With presigned URLs, the flow is: client → metadata service (get presigned URL, ~1KB request) → client → object storage (upload chunk directly, no app server involvement). The metadata service handles only lightweight metadata operations, while the heavy data transfer happens between client and object storage. The presigned URL is a short-lived (15-minute), cryptographically signed URL that authorizes a specific upload/download operation. This is the same pattern used by S3, GCS, and Azure Blob Storage — and in an interview, you should be able to explain how you'd implement it, not just say "use S3."
   - *Pattern Tags*: Handling Large Blobs, [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (presigned URLs)]], [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage (direct upload)]]

4. **Conflict resolution for generic file storage must use "preserve both copies" — auto-merge is impossible for arbitrary binary files.** Google Docs can auto-merge because it understands the document structure (text, paragraphs, formatting). Dropbox can't auto-merge a JPEG, an Excel spreadsheet, or an SQLite database — it doesn't understand these formats. The only safe approach: when two devices modify the same file concurrently (both upload a new version based on the same parent version), the server accepts both and marks one as a "conflicted copy." The original filename keeps the version from the first device to sync; the second device's version is renamed to `filename (Conflicted copy from DeviceName YYYY-MM-DD).ext`. The user sees both files and manually resolves the conflict. This is a deliberate product decision: losing data silently (last-write-wins) is worse than creating an extra file. The conflict rate in practice is very low (<0.01% of syncs) because most files are edited by one person on one device.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication (conflict resolution)]], [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order (vector clocks for conflict detection)]], Multi-Step Processes

5. **The sync protocol is a variant of "polling with a cursor" that achieves near-real-time performance through server push notifications.** Each device maintains a sync cursor — a monotonically increasing sequence number representing "I've seen all changes up to this point." When a device connects, it sends its cursor to the server. The server returns all changes since that cursor. The device applies changes locally and advances its cursor. For real-time sync, the server pushes a "you have new changes" notification via long-polling or WebSocket when another device modifies a file. The device then pulls the actual changes using its cursor. This pull-based-with-push-hint architecture is more robust than pure push (the cursor ensures no changes are missed even if push notifications are dropped) and more responsive than pure polling (notifications trigger immediate pulls instead of waiting for the next poll interval). Dropbox achieves ~2-5 second sync latency with this approach.
   - *Pattern Tags*: Real-time Updates, [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (long-polling, cursor-based sync)]], Scaling Reads

6. **Deduplication saves Dropbox ~75% of physical storage — turning 2 exabytes of logical data into ~500PB of physical storage — and it works because of content-addressable storage at the chunk level.** The dedup ratio of ~4:1 comes from three sources: (a) identical files across users (the same OS update package, the same shared document — file-level dedup), (b) similar files with minor differences (a document revised 10 times shares 90%+ of its chunks across versions — chunk-level dedup), (c) common content within different files (standard headers, templates, boilerplate — chunk-level dedup across unrelated files). The content-addressable store maps SHA-256(chunk_data) → chunk_bytes. A reference count tracks how many file versions point to each chunk. When the last reference is removed (file deleted, old version expired), the chunk is garbage collected. The garbage collector runs as a background process, scanning for chunks with reference count 0. It must be careful: a chunk might have zero references momentarily (between deleting the last file pointing to it and a new upload of the same content). A grace period (24-48 hours) prevents premature garbage collection.
   - *Pattern Tags*: Handling Large Blobs, [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage (content-addressable storage)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (reference counting, garbage collection)]]

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — sync as replication across devices, conflict detection (divergent version histories), conflict resolution strategies
  - [[../../part_1_foundations/04_distributed_systems/01_time_and_order/time_and_order|Time and Order]] — version ordering, vector clocks for conflict detection across devices
  - [[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Storage Engines]] — content-addressable storage, chunk storage as a key-value store, reference counting and garbage collection
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — metadata sharding by user/namespace, object storage distribution
  - [[../../part_1_foundations/01_operating_systems/04_persistence/persistence|Persistence]] — file system semantics, fsync guarantees for local sync database
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage]] — object storage for file chunks (S3, GCS, Magic Pocket), presigned URLs, CDN integration
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — metadata store (sharded MySQL), version history, reference counting
  - [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDN]] — edge distribution for popular shared files, presigned download URLs
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — chunked upload API, presigned URL generation, cursor-based sync API
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — sync notification pipeline, deferred chunk garbage collection
- **Related exercises**:
  - [[01_figma_multiplayer|Design: Figma Multiplayer]] — similar sync and conflict resolution problem (different data model: document tree vs. file tree)
  - [[16_video_transcoding|Design: Video Transcoding Pipeline]] — similar large file upload and object storage patterns
  - [[12_cdn_design|Design: CDN]] — edge distribution for file downloads, cache invalidation for updated files
  - [[02_notion_realtime_editor|Design: Notion Real-Time Editor]] — similar sync protocol (cursor-based change tracking) and conflict resolution
- **systems-forge modules**:
  - Hash maps — content-addressable storage (SHA-256 → chunk), metadata lookups
  - Trees — file system tree representation, namespace hierarchy
  - Bloom filters — quick check for chunk existence before upload (server-side dedup check)
  - Rolling hash — Rabin fingerprint for content-defined chunking boundaries
