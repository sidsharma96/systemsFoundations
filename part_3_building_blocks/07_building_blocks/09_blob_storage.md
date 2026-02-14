# Building Block 09: Blob Storage

---

## What It Is

Blob (Binary Large Object) storage is purpose-built for storing and serving large unstructured data --- images, videos, documents, backups, logs, ML model weights, and any file that does not fit well in a traditional database. The key insight: **separate metadata (stored in a database) from the binary data itself (stored in blob storage)**. This lets you use the right tool for each job.

S3 (Amazon Simple Storage Service) defined this category and its API has become the de facto standard --- most blob storage systems (Google Cloud Storage, Azure Blob Storage, MinIO, Cloudflare R2) are S3-compatible. When someone says "put it in blob storage," they almost always mean "put it in S3 or something that speaks the S3 API."

At its core, blob storage is a **flat key-value store** where keys are strings (object keys) and values are arbitrarily large byte sequences (up to 5TB per object). The "/" in keys like `users/123/avatar.jpg` is just a convention --- there are no real directories. Blob storage is not a filesystem. It has no directory hierarchy, no rename operation, no append operation, and no partial update. You PUT a whole object and GET a whole object. This simplicity is what allows it to scale to exabytes.

> **Staff-level insight**: The decision of what goes in blob storage vs. what goes in a database vs. what goes in a filesystem is one of the foundational architectural choices in any system. The rule of thumb: if you need to query the data, put it in a database. If you need POSIX semantics (append, seek, partial read), use a filesystem. If you just need to store and retrieve opaque bytes by key, use blob storage. Most production systems use all three.

---

## When to Use It

| Scenario | Why Blob Storage Helps | Example |
|----------|----------------------|---------|
| User-uploaded content | Purpose-built for large binary data, decouples storage from compute | Profile photos, documents, attachments |
| Media serving (with CDN) | High-throughput reads, integrates with CDN for edge delivery | Images, video, audio streaming |
| Static website hosting | Serves HTML/CSS/JS directly without a web server | Single-page app deployments, marketing sites |
| Backup and archival | Tiered storage classes drop cost by 20x for infrequent access | Database snapshots, log archives, compliance data |
| ML model weights and training data | Handles multi-GB files, parallel reads for distributed training | PyTorch checkpoints, TFRecord datasets |
| Data lake storage | Decouples storage from compute for analytics | Parquet, ORC files queried by Spark/Trino/Athena |
| Any file > 1MB that does not need database queries | Cheaper, faster, and simpler than storing in PostgreSQL | PDFs, ZIPs, firmware images |

### When NOT to Use It

- **Data that needs to be queried**: You cannot run `SELECT * FROM s3 WHERE name = 'foo'`. Put queryable data in a database. (Exception: Athena/Trino can query Parquet files on S3, but that is a data lake pattern, not general-purpose.)
- **Small, frequently-updated records**: Blob storage has higher latency than databases for small reads. A 100-byte JSON blob that changes every second belongs in Redis or PostgreSQL, not S3.
- **Append-heavy workloads**: S3 does not support append. Every "update" is a full object overwrite. If you need append semantics, use a log service or filesystem.
- **Strongly consistent cross-object transactions**: S3 is strongly consistent for single-object operations, but there are no multi-object transactions. If you need "update file A and file B atomically," use a database.

---

## How It Works

### S3 Object Model

```
Bucket: my-app-uploads
├── users/123/avatar.jpg               (object key)
├── users/123/documents/resume.pdf
├── users/456/avatar.jpg
├── videos/abc/original.mp4
├── videos/abc/720p.mp4
└── models/v2/weights.bin

Each object has:
┌──────────────────────────────────────────────────────┐
│  Key:          "users/123/avatar.jpg"                │
│  Value:        [binary data, up to 5TB]              │
│  Metadata:     Content-Type: image/jpeg              │
│                x-amz-meta-uploaded-by: user_123      │
│  ETag:         "d41d8cd98f00b204e9800998ecf8427e"    │
│  Version ID:   "3sL4kqtJlcpXroDTDmJ+rmSpXd3dIbrH"   │
│  Storage Class: STANDARD                             │
│  Size:         2,048,576 bytes                       │
│  Last Modified: 2024-01-15T10:30:00Z                 │
└──────────────────────────────────────────────────────┘

Key concepts:
- Bucket:  Top-level namespace (globally unique name across all of AWS)
- Key:     Full "path" of the object within a bucket (no real directories)
- Prefix:  The "directory" portion of a key (used for listing, partitioning)
- ETag:    Hash of the object content (MD5 for single-part uploads)
```

### Presigned URLs

THE critical pattern for production file uploads and downloads. Your API server never touches the actual bytes --- it only generates a signed URL that grants temporary, scoped access to S3.

#### Upload Flow with Presigned URL

```
Step-by-step:

1. Client  ──→  API Server:  "I want to upload a 50MB video"
2. API Server:  Validate user, check quota, generate unique S3 key
3. API Server ──→ S3:  "Generate a presigned PUT URL for key X, valid 15 min"
4. API Server ──→ Client:  Return presigned URL + S3 key
5. Client   ──→  S3:  Upload video bytes directly using presigned URL
6. S3 ──→ SQS/EventBridge:  "Upload complete" notification
7. Worker ──→ Process:  Thumbnail, transcode, virus scan
8. Worker ──→ Database:  Update metadata record (status = "ready")
```

```mermaid
sequenceDiagram
    participant Client
    participant API as API Server
    participant S3
    participant Queue as SQS/EventBridge
    participant Worker as Processing Worker
    participant DB as Metadata DB

    Client->>API: POST /uploads (filename, content-type, size)
    API->>API: Validate user, check quota
    API->>S3: Generate presigned PUT URL (expires: 15 min)
    S3-->>API: Presigned URL
    API->>DB: INSERT upload record (status: "pending")
    API-->>Client: {presigned_url, upload_id, s3_key}

    Client->>S3: PUT object using presigned URL (direct upload)
    S3-->>Client: 200 OK

    S3->>Queue: Object created notification
    Queue->>Worker: Process new upload
    Worker->>S3: GET object (for processing)
    Worker->>Worker: Thumbnail, transcode, virus scan
    Worker->>S3: PUT processed variants (thumbnails, etc.)
    Worker->>DB: UPDATE upload (status: "ready", metadata)
```

#### Why Presigned URLs Are Essential

- **API server never proxies bytes**: Saves CPU, memory, and bandwidth on your servers. A 100MB upload costs zero server resources.
- **Client uploads at S3 speed**: Multi-Gbps throughput directly to S3, not bottlenecked by your server's bandwidth.
- **Time-limited**: Default 15 minutes, configurable up to 7 days. URL becomes useless after expiry.
- **Scoped**: Tied to a specific bucket, key, HTTP method, and optionally content-type and max size.
- **Credentials stay server-side**: The URL is signed with AWS credentials, but the client never sees the actual credentials.
- **Conditions enforceable**: You can require specific content-type, enforce max file size, and restrict to specific IP ranges.

```python
# Server-side: Generate presigned URL (Python / boto3)
import boto3
from datetime import datetime
import uuid

s3 = boto3.client('s3')

def create_upload_url(user_id: str, content_type: str, max_size_mb: int = 100):
    """Generate a presigned URL for direct client upload to S3."""
    s3_key = f"uploads/{user_id}/{uuid.uuid4()}/{datetime.utcnow().isoformat()}"

    presigned_url = s3.generate_presigned_url(
        'put_object',
        Params={
            'Bucket': 'my-app-uploads',
            'Key': s3_key,
            'ContentType': content_type,
        },
        ExpiresIn=900,  # 15 minutes
    )

    return {
        'upload_url': presigned_url,
        's3_key': s3_key,
    }
```

#### Download Flow

Same concept --- generate a presigned GET URL for private content. Or use CloudFront signed URLs for CDN-accelerated delivery.

```python
def create_download_url(s3_key: str, filename: str):
    """Generate a presigned URL for downloading a private object."""
    return s3.generate_presigned_url(
        'get_object',
        Params={
            'Bucket': 'my-app-uploads',
            'Key': s3_key,
            'ResponseContentDisposition': f'attachment; filename="{filename}"',
        },
        ExpiresIn=3600,  # 1 hour
    )
```

### Multipart Upload

For files larger than ~100MB, use multipart upload. This is how every production system handles large file uploads.

```
Multipart Upload Lifecycle:

1. INITIATE          2. UPLOAD PARTS (parallel)      3. COMPLETE
   ┌───────┐           ┌──────┐  ┌──────┐              ┌──────────┐
   │ Get   │           │Part 1│  │Part 2│              │ Assemble │
   │Upload │──────────→│ 5MB  │  │ 5MB  │─────────────→│ Final    │
   │  ID   │           │      │  │      │              │ Object   │
   └───────┘           └──────┘  └──────┘              └──────────┘
                       ┌──────┐  ┌──────┐
                       │Part 3│  │Part 4│
                       │ 5MB  │  │ 5MB  │
                       └──────┘  └──────┘

   Each part:
   - Size: 5MB to 5GB
   - Uploaded independently (can retry individual parts)
   - Gets its own ETag for integrity verification
   - Can be uploaded in parallel from multiple threads/machines
```

**How it works**:

1. **Initiate**: Tell S3 you are starting a multipart upload. S3 returns an upload ID.
2. **Upload parts**: Upload the file in chunks (5MB--5GB each). Parts can be uploaded in parallel from multiple threads or even multiple machines. Each part gets a part number and an ETag.
3. **Complete**: Send S3 the list of (part number, ETag) pairs. S3 assembles the final object from the parts in order.
4. **Abort** (on failure): Tell S3 to discard all uploaded parts and cancel the upload.

**Benefits**:
- Parallel upload: 8 threads uploading 5MB parts each = 40MB/s throughput
- Resume on failure: Re-upload only the failed part, not the entire file
- Handles files up to 5TB (10,000 parts x 5GB max per part)
- Each part gets its own ETag for integrity verification

> **Production tip**: Always set a lifecycle rule to abort incomplete multipart uploads after N days (e.g., 7 days). Orphaned parts from failed uploads accumulate invisibly and cost money. This is one of the most common S3 cost leaks.

```json
{
  "Rules": [{
    "ID": "abort-incomplete-multipart",
    "Status": "Enabled",
    "AbortIncompleteMultipartUpload": {
      "DaysAfterInitiation": 7
    }
  }]
}
```

**Python implementation** (boto3):

```python
import boto3
from concurrent.futures import ThreadPoolExecutor

s3 = boto3.client('s3')

def multipart_upload(bucket: str, key: str, file_path: str, part_size: int = 50 * 1024 * 1024):
    """Upload a large file using multipart upload with parallel parts."""

    # Step 1: Initiate
    upload = s3.create_multipart_upload(Bucket=bucket, Key=key)
    upload_id = upload['UploadId']

    try:
        parts = []
        part_number = 1

        with open(file_path, 'rb') as f:
            futures = []
            with ThreadPoolExecutor(max_workers=8) as executor:
                while True:
                    data = f.read(part_size)
                    if not data:
                        break
                    # Step 2: Upload parts in parallel
                    future = executor.submit(
                        _upload_part, bucket, key, upload_id, part_number, data
                    )
                    futures.append((part_number, future))
                    part_number += 1

                for pn, future in futures:
                    etag = future.result()
                    parts.append({'PartNumber': pn, 'ETag': etag})

        # Step 3: Complete
        s3.complete_multipart_upload(
            Bucket=bucket, Key=key, UploadId=upload_id,
            MultipartUpload={'Parts': sorted(parts, key=lambda p: p['PartNumber'])}
        )
    except Exception:
        # Step 4: Abort on failure
        s3.abort_multipart_upload(Bucket=bucket, Key=key, UploadId=upload_id)
        raise

def _upload_part(bucket, key, upload_id, part_number, data):
    """Upload a single part with retry."""
    response = s3.upload_part(
        Bucket=bucket, Key=key, UploadId=upload_id,
        PartNumber=part_number, Body=data
    )
    return response['ETag']
```

### Content-Addressable Storage (CAS)

Store objects by the hash of their content: `key = SHA256(content)`. This is a powerful pattern that shows up across many systems.

```
Content-Addressable Storage:

  File A ("hello world")        File B ("hello world")
        │                              │
        ▼                              ▼
  SHA256("hello world")         SHA256("hello world")
        │                              │
        ▼                              ▼
  b94d27b9934d3e08...           b94d27b9934d3e08...
        │                              │
        └──────────┬───────────────────┘
                   ▼
          Stored ONCE in blob storage
          Key: b94d27b9934d3e08...


  Logical name mapping (stored in database):
  ┌──────────────────────────────────────────┐
  │  user_123_avatar  →  b94d27b9934d3e08... │
  │  user_456_avatar  →  b94d27b9934d3e08... │  (same image!)
  │  user_789_avatar  →  a1b2c3d4e5f6...     │  (different image)
  └──────────────────────────────────────────┘
```

**Benefits**:
- **Automatic deduplication**: Same content = same key = stored once, no matter how many users upload it
- **Immutable by definition**: Changing the content changes the hash, which changes the key. Old key still points to old content.
- **Cache-forever friendly**: You can set `Cache-Control: max-age=31536000, immutable` because the content at a given key can never change
- **Integrity verification**: Re-hash the content on download and compare to the key. Corruption is immediately detectable.

**Used by**:
- **Git**: All objects (blobs, trees, commits) stored by SHA-1 hash of content
- **Docker**: Image layers stored by content hash (digest). `docker pull` checks if layer already exists locally.
- **IPFS**: Content-addressed distributed storage --- the address IS the content hash
- **Figma**: Canvas assets and components stored by content hash for deduplication
- **Terraform**: State files and provider plugins stored by hash

**Trade-off**: You cannot update in place. Changing content creates a new key. You need a separate mapping layer (`logical_name -> content_hash`) stored in a database. This adds a lookup step but provides clean separation of naming from storage.

### Storage Classes and Tiering

Not all data is accessed equally. Blob storage systems offer multiple storage tiers with different cost/latency trade-offs:

| Tier | Access Latency | Cost ($/GB/mo) | Min Storage Duration | Use Case |
|------|---------------|-----------------|---------------------|----------|
| S3 Standard | milliseconds | ~$0.023 | None | Active data, frequently accessed |
| S3 Infrequent Access (IA) | milliseconds | ~$0.0125 | 30 days | Backups, older data |
| S3 Glacier Instant Retrieval | milliseconds | ~$0.004 | 90 days | Archive with instant access |
| S3 Glacier Flexible Retrieval | 1-12 hours | ~$0.0036 | 90 days | Compliance archives |
| S3 Glacier Deep Archive | 12-48 hours | ~$0.00099 | 180 days | Long-term retention, rarely accessed |

**The math matters**: Storing 100TB in Standard costs ~$2,300/month. The same data in Glacier Deep Archive costs ~$99/month. For data accessed once a year, that is $26,400 in annual savings.

**Lifecycle policies** automate transitions between tiers based on object age:

```
Object Age:    0 ──────── 30 ──────── 90 ──────── 365 ────────→

Storage Tier:  Standard    Infrequent   Glacier       Glacier
               $0.023/GB   Access       Instant       Deep Archive
                           $0.0125/GB   $0.004/GB     $0.001/GB

  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────┐
  │ Standard │→ │    IA    │→ │ Glacier  │→ │ Glacier Deep │
  │ Hot data │  │ Warm data│  │ Cold data│  │  Frozen data │
  └──────────┘  └──────────┘  └──────────┘  └──────────────┘

  Monthly cost for 100TB:
  $2,300    →   $1,250    →    $400     →      $99
```

> **Staff-level insight**: Intelligent lifecycle policies are one of the highest-ROI optimizations in cloud infrastructure. Many teams overpay by 10-20x because they leave everything in Standard tier. The first thing to check in any S3 cost review: "Do we have lifecycle policies, and are they aggressive enough?"

### Consistency Model

S3 provides **strong read-after-write consistency** as of December 2020:

- After a successful PUT, a subsequent GET immediately returns the new object
- After a successful DELETE, a subsequent GET immediately returns 404
- LIST operations are also strongly consistent

This was a significant change. Before December 2020, S3 was eventually consistent for overwrite PUTs and DELETEs. Legacy documentation and blog posts may still reference the old behavior --- ignore them.

```
Strong Consistency (current):

  T0: PUT object "users/123/avatar.jpg"  →  200 OK
  T1: GET object "users/123/avatar.jpg"  →  Returns NEW version (guaranteed)
  T1: LIST prefix "users/123/"           →  Includes new object (guaranteed)

  T0: DELETE "users/123/avatar.jpg"      →  200 OK
  T1: GET "users/123/avatar.jpg"         →  404 Not Found (guaranteed)
```

**What S3 does NOT provide**:
- No multi-object transactions (cannot atomically update two objects)
- No conditional writes based on ETag (no compare-and-swap) --- though this was added for some operations in 2024
- No append operation
- No locking (use DynamoDB for distributed locking if needed)

### Versioning

When enabled, S3 keeps every version of every object:

```
Versioned Bucket:

PUT users/123/avatar.jpg  →  version: v1 (original)
PUT users/123/avatar.jpg  →  version: v2 (updated)
DELETE users/123/avatar.jpg → version: v3 (delete marker)

All three versions still exist:
  Key: users/123/avatar.jpg
  ├── v1: [original bytes]      (accessible by version ID)
  ├── v2: [updated bytes]       (accessible by version ID)
  └── v3: delete marker         (GET without version ID returns 404)

Recovery: GET with version ID v2 returns the second upload
```

**Benefits**: Accidental overwrite protection, audit trail, point-in-time recovery.

**Cost implication**: You pay for every version. Without lifecycle rules to expire old versions, storage costs grow unboundedly. Always pair versioning with a lifecycle rule that deletes non-current versions after N days.

---

## Implementation Patterns

### Upload Pipeline

The standard production pipeline for handling user uploads:

```
┌────────┐     ┌───────────┐     ┌──────┐     ┌──────────┐     ┌──────────┐
│ Client │────→│ API Server│────→│  S3  │────→│ SQS/SNS  │────→│ Workers  │
└────────┘     └───────────┘     └──────┘     └──────────┘     └──────────┘
  Upload         Generate          Store         Notify           Process
  request        presigned URL     bytes         on upload        (thumbnail,
                 + metadata                      complete         transcode,
                                                                  virus scan)
                                                                     │
                                                                     ▼
                                                               ┌──────────┐
                                                               │ Metadata │
                                                               │    DB    │
                                                               └──────────┘
                                                                Update status
                                                                to "ready"
```

```mermaid
graph LR
    A[Client] -->|1. Request upload| B[API Server]
    B -->|2. Presigned URL| A
    A -->|3. Direct upload| C[S3]
    C -->|4. Event notification| D[SQS Queue]
    D -->|5. Process| E[Worker Fleet]
    E -->|6. Read original| C
    E -->|7. Write variants| C
    E -->|8. Update metadata| F[PostgreSQL]
    F -->|9. Query| B
```

### Serving Media

Three patterns for serving content from blob storage, depending on access control needs:

**Public content** (static assets, public images):
```
Client ──→ CloudFront CDN ──→ S3 Origin
           (cached at edge)    (only on cache miss)

Cache-Control: public, max-age=31536000, immutable
(Use content-addressed keys for immutable caching)
```

**Private content** (user documents, paid content):
```
Option A: Presigned S3 URL (simple, no CDN benefit)
  Client ──→ API Server (generate URL) ──→ Client ──→ S3

Option B: CloudFront signed URL (CDN + access control)
  Client ──→ API Server (generate signed URL) ──→ Client ──→ CloudFront ──→ S3
```

**Transformed content** (image resizing, format conversion):
```
Client ──→ CDN ──→ Lambda@Edge / Imgix ──→ S3
                   (resize on the fly)     (original)

URL: /images/avatar.jpg?w=200&h=200&format=webp
CDN caches each (key, transform) combination
```

### Database + Blob Storage Pattern

The canonical pattern: metadata in a relational database, binary data in blob storage. They reference each other by S3 key.

```
PostgreSQL (metadata):                   S3 (actual files):
┌────────────────────────────────────┐  ┌────────────────────────────────────┐
│ uploads table                      │  │ Bucket: my-app-uploads             │
│ ──────────────────────────────     │  │                                    │
│ id:           UUID (PK)            │  │ uploads/550e8400.../original.jpg   │
│ user_id:      INTEGER (FK)         │  │ uploads/550e8400.../thumb_200.jpg  │
│ s3_key:       TEXT (NOT NULL)      │──→│ uploads/550e8400.../thumb_800.jpg  │
│ filename:     TEXT                  │  │                                    │
│ content_type: TEXT                  │  │                                    │
│ size_bytes:   BIGINT               │  │                                    │
│ status:       ENUM (pending,       │  │                                    │
│               processing, ready,   │  │                                    │
│               failed)              │  │                                    │
│ created_at:   TIMESTAMP            │  │                                    │
│ updated_at:   TIMESTAMP            │  │                                    │
└────────────────────────────────────┘  └────────────────────────────────────┘

Rules:
1. NEVER store binary data in the database
2. Store the S3 key as the foreign reference
3. Metadata queries hit PostgreSQL (fast, indexed)
4. Binary reads hit S3 directly (via presigned URL)
5. Deleting the DB record should also delete the S3 object (use a cleanup job)
```

### Orphan Cleanup

A common problem: metadata records are deleted but corresponding S3 objects remain (or vice versa). This causes storage cost leaks or broken references.

```
Orphan Cleanup Strategies:

1. Async cleanup job (recommended):
   - Periodically scan S3 objects
   - Check if corresponding metadata record exists in DB
   - Delete S3 objects with no metadata record
   - Handles both directions (DB → S3 and S3 → DB)

2. Soft-delete with deferred cleanup:
   - Mark DB record as "deleted" (soft delete)
   - Background job deletes S3 object after N days
   - Allows undo/recovery during the grace period

3. S3 event-driven cleanup:
   - DB delete triggers a message to SQS
   - Worker processes the message and deletes from S3
   - Risk: if the message is lost, orphan remains
```

### Cross-Region Replication

For global availability, disaster recovery, or data residency compliance:

```mermaid
graph LR
    subgraph US-East
        S3A[S3 Bucket<br>Primary]
    end
    subgraph EU-West
        S3B[S3 Bucket<br>Replica]
    end
    subgraph AP-Southeast
        S3C[S3 Bucket<br>Replica]
    end

    S3A -->|Async replication| S3B
    S3A -->|Async replication| S3C

    U1[US Users] --> S3A
    U2[EU Users] --> S3B
    U3[APAC Users] --> S3C
```

**S3 Cross-Region Replication (CRR)**:
- Automatic, asynchronous replication to buckets in other regions
- Replication lag: typically seconds to minutes (not suitable for real-time)
- Can filter by prefix or tag (replicate only specific objects)
- Replication Time Control (RTC): SLA of 99.99% of objects replicated within 15 minutes

**S3 Multi-Region Access Points**:
- Single global endpoint that routes requests to the nearest replica
- Automatically routes GET to the closest region with the object
- Active-active: writes go to nearest region, replicated to others

---

## Scale Characteristics

| Scale | Architecture | What Breaks |
|-------|-------------|-------------|
| 10 uploads/sec | Single bucket, presigned URLs, no CDN | Nothing. S3 handles this trivially. |
| 100 uploads/sec | Presigned URLs, CDN for downloads, simple processing pipeline | Nothing. This is still light load for S3. |
| 1K uploads/sec | Multipart upload for large files, parallel processing pipeline with SQS | Processing pipeline throughput becomes the bottleneck (transcoding, thumbnail generation, virus scanning). S3 itself is fine. |
| 10K uploads/sec | Randomized key prefixes, multiple SQS queues, auto-scaling worker fleet | S3 request rate limits per prefix (3,500 PUT/sec and 5,500 GET/sec per partition). Mitigate with key randomization. Processing pipeline needs horizontal scaling. |
| 100K+ uploads/sec | Multi-bucket strategy, multi-region, custom orchestration layer | Cost becomes the primary constraint ($0.005 per 1,000 PUT requests x 100K/sec = $43K/day). Processing pipeline at this scale requires sophisticated orchestration. |

### S3 Request Rate Limits and Key Design

S3 automatically partitions data by key prefix. Understanding this is critical for high-throughput workloads.

```
BAD: Date-based prefixes create hot partitions
  2024/01/15/photo_001.jpg    ──┐
  2024/01/15/photo_002.jpg    ──┤  All writes hit the SAME partition
  2024/01/15/photo_003.jpg    ──┤  (limited to 3,500 PUT/sec)
  2024/01/15/photo_004.jpg    ──┘

GOOD: Random prefixes spread writes across partitions
  a3f4b2c1/photo_001.jpg     ──→  Partition A
  7e2d9f83/photo_002.jpg     ──→  Partition B
  1b8c4a5e/photo_003.jpg     ──→  Partition C
  d9f2e7a4/photo_004.jpg     ──→  Partition D

Strategies:
1. UUID-based keys: "550e8400-e29b-41d4/photo.jpg"
2. Hash prefix: SHA256(user_id)[:8] + "/photo.jpg"
3. Reversed timestamp: "51-10-4202/photo.jpg" (reverses 2024-01-15)
```

> **Note**: S3 automatically scales partitions based on request rate. If you gradually ramp up, S3 adapts. But a sudden burst to a single prefix can hit rate limits before S3 re-partitions. Random prefixes avoid this entirely.

### Cost Modeling

Understanding S3 cost structure is essential for capacity planning at scale:

```
S3 Cost Components:

1. Storage:     $0.023 / GB / month (Standard)
2. PUT/POST:    $0.005 / 1,000 requests
3. GET:         $0.0004 / 1,000 requests
4. Data Transfer (egress): $0.09 / GB (to internet)
                           $0.00 / GB (to CloudFront, same region)

Example: Video platform serving 1M videos/day
  Storage:   500TB x $0.023     = $11,500/mo
  PUT:       100K/day x 30      = $0.45/mo    (negligible)
  GET:       1M/day x 30        = $12/mo      (negligible)
  Transfer:  1M x 50MB avg      = 50PB/mo x $0.09 = $4,500,000/mo  (!!!)

  Lesson: Egress is the killer cost. Use CloudFront ($0.01/GB) or
          Cloudflare R2 ($0/GB egress) to avoid S3 transfer costs.
```

---

## Trade-offs and Anti-patterns

### Anti-pattern: Storing Blobs in the Database

**What people do**: `INSERT INTO photos (id, data) VALUES (1, <10MB JPEG>)`

**Why it is a problem**:
- PostgreSQL WAL (write-ahead log) must write those 10MB on every update
- `pg_dump` backups include all binary data, making them enormous and slow
- Query performance degrades as table size grows with binary data
- Connection pool exhaustion: each connection transferring 10MB ties up a pool slot
- VACUUM has to process rows with large TOAST data, slowing maintenance

**What to do instead**: Store the S3 key in the database. The binary data lives in blob storage.

### Anti-pattern: Proxying Uploads Through Your API Server

**What people do**: Client uploads to API server, API server re-uploads to S3.

**Why it is a problem**:
- Your API server becomes the bottleneck (CPU, memory, bandwidth)
- A 100MB upload ties up a server thread/connection for the entire transfer duration
- You pay for server bandwidth twice (ingress + egress)
- You need to handle chunked transfer, partial failures, and timeouts in your code

**What to do instead**: Use presigned URLs. Client uploads directly to S3.

### Anti-pattern: No Lifecycle Policies

**What people do**: Upload to Standard tier and never transition.

**Why it is a problem**: Data that has not been accessed in 2 years still costs $0.023/GB/month. With lifecycle policies, it could cost $0.001/GB/month --- a 23x reduction.

**What to do instead**: Implement lifecycle policies from day one. Start with a conservative rule (e.g., transition to IA after 90 days, Glacier after 365 days) and tune.

### Anti-pattern: Ignoring Multipart Upload Cleanup

**What people do**: Initiate multipart uploads, sometimes fail, never clean up.

**Why it is a problem**: Orphaned parts are invisible in the S3 console and standard LIST operations, but you still pay for them. Some teams discover hundreds of GB of orphaned parts on their first audit.

**What to do instead**: Set an `AbortIncompleteMultipartUpload` lifecycle rule (7 days).

### Anti-pattern: Public Buckets

**What people do**: Set bucket ACL to public for convenience.

**Why it is a problem**: S3 bucket misconfiguration is consistently one of the top causes of data breaches. Public buckets have exposed customer data, credentials, and backups at Capital One, Twitch, US military contractors, and hundreds of other organizations.

**What to do instead**: Default to private. Block all public access at the account level (`S3 Block Public Access`). Use presigned URLs for controlled access.

### Anti-pattern: Sequential Key Naming

**What people do**: Use date-based prefixes like `2024/01/15/upload_001.jpg`.

**Why it is a problem**: All writes for a given day hit the same S3 partition. At high throughput (>3,500 PUT/sec to a single prefix), requests get throttled.

**What to do instead**: Use random prefixes (UUID, hash) to distribute writes across partitions.

### Anti-pattern: Using LIST Operations for Object Lookup

**What people do**: Call `ListObjectsV2` to check if a file exists or to find files matching a pattern.

**Why it is a problem**: LIST is O(n) — it scans objects lexicographically and returns up to 1,000 per request. With millions of objects, listing is slow (seconds), expensive ($0.005 per 1,000 LIST requests), and cannot be filtered by metadata. Teams that use LIST for "find all files uploaded by user X" end up scanning the entire bucket.

**What to do instead**: Store object metadata (key, owner, upload time, status) in a database. Use database queries for lookups, filtering, and pagination. The S3 key is stored as a column in the database. Only use LIST for administrative tasks (auditing, orphan cleanup) — never in the request path.

### Trade-off: Consistency vs. Performance for Metadata

When the upload pipeline is asynchronous (presigned URL → S3 event → processing → DB update), there is a window where the DB metadata says "pending" but the file exists in S3 (or vice versa).

**Options**:
1. **Optimistic**: Show "processing" state to user, poll/websocket for completion
2. **Synchronous confirmation**: Wait for processing to complete before confirming upload (simpler but slower)
3. **Hybrid**: Confirm upload immediately, show "processing" for transformations

---

## Real-World Examples

### Netflix

S3 is the backbone of Netflix's content pipeline. Studio master files (often multi-TB) are uploaded to S3. The encoding pipeline reads from S3, transcodes into dozens of bitrate/resolution variants, and writes encoded segments back to S3. The Open Connect CDN then pulls segments from S3 for edge distribution. Netflix stores exabytes of data in S3.

### Dropbox

Originally built entirely on S3. As they scaled to hundreds of petabytes, egress costs became prohibitive. They built **Magic Pocket**, a custom in-house blob storage system, and migrated off S3 in 2016. Metadata remains in MySQL with an edge cache layer. This migration saved them $75M over two years --- a case study in when to build vs. buy.

### Figma

Uses content-addressable storage for canvas data and design assets. Files are stored by SHA256 hash, enabling automatic deduplication when multiple users use the same image or component. The content hash also enables aggressive caching --- a given hash always returns the same content.

### GitHub

Git LFS (Large File Storage) stores large binary files (videos, datasets, compiled binaries) in S3-compatible blob storage rather than in the Git repository. Objects are content-addressed by SHA256. The Git repository stores a pointer file with the hash, and the LFS client fetches the actual blob from blob storage.

### Notion

Stores embedded images, file attachments, and PDF exports in S3. Access is controlled via presigned URLs generated when a user opens a page. Images are served through a CDN (Cloudflare) with presigned origin URLs.

### Cloudflare R2

Cloudflare's S3-compatible storage with zero egress fees. This directly challenges S3's egress pricing model. R2 uses the S3 API, so migration from S3 is often a configuration change. Companies with heavy download workloads (media streaming, CDN origin) can save 80-90% on transfer costs by switching from S3 to R2.

### Backblaze B2

Another S3-compatible alternative with significantly lower storage costs ($0.006/GB vs. $0.023/GB). Popular for backup and archival workloads. Free egress when paired with Cloudflare CDN via the Bandwidth Alliance.

### Uber

Uses a custom blob storage system for trip receipts, driver documents, and map tiles. The system handles billions of objects and uses content-addressing for deduplication. Metadata is stored in a Cassandra-backed service, with blob data on custom storage nodes.

---

## Named Design Patterns

This building block primarily enables:

### Handling Large Blobs

This IS the large blob building block. The core patterns:
- **Presigned URLs**: Client uploads/downloads directly to/from blob storage, bypassing your servers
- **Chunked upload (multipart)**: Break large files into parts, upload in parallel, reassemble
- **CDN delivery**: Serve blobs from edge locations for low-latency access worldwide
- **Content-addressed storage**: Store by hash for deduplication, immutability, and cache-friendliness

### Managing Long-Running Tasks

Blob storage serves as input/output for asynchronous processing pipelines:
- Upload triggers event notification
- Workers read from blob storage, process, write results back
- Database metadata tracks processing state
- Pattern: blob store as "shared filesystem" for distributed workers

### Multi-Step Processes

Blob upload pipelines are multi-step processes with compensation:
1. **Upload**: Client uploads via presigned URL → S3
2. **Validate**: Triggered by S3 event → check file type, size, malware scan
3. **Process**: Resize images, transcode video, extract text from PDF
4. **Record**: Update database metadata with processing results
5. **Compensate**: If any step fails, clean up partial state (delete S3 object, mark DB record as failed)

Each step must be idempotent (re-processing the same file produces the same output). The outbox pattern ensures the DB update and event publication are atomic. This is the same saga pattern used in payment processing, applied to media processing.

### Scaling Reads (via CDN Integration)

Blob storage + CDN is the canonical pattern for scaling read-heavy media workloads. S3 alone handles ~5,500 GET/sec per prefix partition — insufficient for viral content. CDN caching absorbs 95%+ of reads:
- Content-addressed URLs (hash-based) enable infinite cache TTL
- CDN serves from edge; S3 is hit only on cache miss
- Multi-CDN strategy (CloudFront + Cloudflare) for geographic coverage and redundancy

---

## Appears In Design Exercises

| Exercise | How Blob Storage Is Used |
|----------|--------------------------|
| [[08_high_level_design/16_video_transcoding\|16: Video Transcoding]] | Source video storage, encoded segment storage, HLS/DASH manifest hosting. Multipart upload for multi-GB source files. Lifecycle policies for source file cleanup. |
| [[08_high_level_design/12_cdn_design\|12: CDN Design]] | Origin storage for CDN-served content. Cross-region replication for multi-origin architectures. Content-addressed keys for immutable caching. |
| [[08_high_level_design/08_rag_enterprise_search\|08: RAG Enterprise Search]] | Document storage (PDFs, Word docs, spreadsheets) before chunking and embedding. Presigned URLs for original document download. |
| [[08_high_level_design/02_notion_realtime_editor\|02: Notion Editor]] | Embedded images and file attachments within documents. Presigned URLs for upload and access. Content-addressed storage for deduplication of shared assets. |
| [[08_high_level_design/14_log_aggregation\|14: Log Aggregation]] | Long-term log archival using S3 Glacier tiers. Compressed log segments stored in Parquet format for Athena queries. Lifecycle policies transition from Standard to Deep Archive. |
| [[08_high_level_design/09_realtime_voice_ai\|09: Real-Time Voice AI]] | Voice clone model weight storage (multi-GB files). Audio clip storage for processing pipeline. Presigned URLs for client-side audio upload. |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | Trade confirmation PDFs, regulatory reports (SEC filings), historical market data in Parquet format for backtesting and analysis. Statement generation pipeline stores outputs in blob storage. |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | Embedded images and file attachments within cells. Export files (PDF, CSV, XLSX) generated and stored for download. Presigned URLs for drag-and-drop image upload into cells. |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery Platform]] | Restaurant photos and menu images. Presigned URLs for restaurant onboarding uploads. CDN delivery for high-traffic listing pages. Image resizing pipeline for thumbnails. |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking System]] | Ticket PDF generation and storage for download/email. Venue seating chart images. Event promotional media (posters, banners). Presigned URLs for venue operators to upload event assets. |

---

## Connections

### Theory Modules

- **[[01_operating_systems/04_persistence/persistence|Module 01.04 (Persistence)]]**: File I/O fundamentals, durability guarantees, fsync semantics. Blob storage is the distributed version of "write bytes to a file and make sure they persist." Understanding how operating systems handle file writes gives intuition for why blob storage works the way it does.
- **[[04_distributed_systems/02_replication/replication|Module 04.02 (Replication)]]**: Cross-region replication in S3 uses the same async replication concepts as database replication. Same trade-offs: replication lag, consistency, failover. CRR is essentially leader-follower replication for objects.
- **[[04_distributed_systems/03_partitioning/partitioning|Module 04.03 (Partitioning)]]**: S3 internally partitions data by key prefix. The key design principles (random prefixes to avoid hot partitions) are the same partitioning concepts from distributed systems theory.
- **[[03_databases/01_storage_engines/storage_engines|Module 03.01 (Storage Engines)]]**: Content-addressable storage uses the same hash-based lookup that LSM trees and hash indexes use. Understanding storage engine internals explains why blob storage separates metadata from data.

### Building Blocks

- **[[07_building_blocks/06_cdns_edge|06: CDNs and Edge]]**: CDNs are the delivery layer for blob storage. S3 is the origin; CloudFront/Cloudflare is the edge cache. Almost every production blob storage deployment puts a CDN in front for read-heavy workloads.
- **[[07_building_blocks/03_message_queues|03: Message Queues]]**: S3 event notifications trigger processing via SQS, SNS, or EventBridge. The upload pipeline (upload → notify → process) depends on message queues for decoupling and reliability.
- **[[07_building_blocks/05_api_design|05: API Design]]**: Presigned URL generation is an API design pattern. The upload/download endpoints are part of your API surface. Rate limiting, authentication, and quota enforcement happen at the API layer before granting blob storage access.
- **[[07_building_blocks/02_caching|02: Caching]]**: CDN caching, browser caching (`Cache-Control` headers), and content-addressed storage all work together to minimize reads from blob storage. Cache-forever semantics with content hashes is the most effective caching strategy.
- **[[07_building_blocks/04_databases_at_scale|04: Databases at Scale]]**: The metadata-in-database, bytes-in-blob-storage split is the canonical pattern. Database indexes make metadata queryable; blob storage makes binary data scalable. They complement each other.

### Textbook References

- **DDIA Chapter 2 (Data Models and Query Languages)**: Discusses when to use different data models. Blob storage is the answer for unstructured binary data that does not need to be queried.
- **DDIA Chapter 3 (Storage and Retrieval)**: Hash-based storage, log-structured storage --- foundational concepts that underpin how blob storage systems work internally.
- **"Dynamo: Amazon's Highly Available Key-value Store" (DeCandia et al., 2007)**: The foundational paper behind S3's eventual consistency model (now superseded by strong consistency). Understanding Dynamo explains why S3 was eventually consistent for 14 years.
- **AWS S3 documentation**: The canonical reference for blob storage API design, consistency model, and best practices. [https://docs.aws.amazon.com/s3/](https://docs.aws.amazon.com/s3/)
- **"Exabytes at Scale: How Dropbox Reimagined Blob Storage" (Dropbox Tech Blog)**: The definitive case study on when and how to build custom blob storage. [https://dropbox.tech/infrastructure/magic-pocket-infrastructure](https://dropbox.tech/infrastructure/magic-pocket-infrastructure)
