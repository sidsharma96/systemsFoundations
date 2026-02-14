# Building Block 07: Search Systems

## What It Is

Search systems provide full-text search, relevance ranking, faceted navigation, and analytics capabilities that traditional databases cannot efficiently support. At the core is the **inverted index** -- a data structure that maps terms to the documents containing them, enabling sub-second search across billions of documents.

A relational database can do `WHERE name = 'redis'` efficiently with a B-tree index. But it cannot do `WHERE body CONTAINS 'distributed caching strategies'` with relevance ranking, typo tolerance, synonym expansion, and faceted filtering -- at least not without scanning every row. That is the domain of search systems.

When a design problem involves "search for X," "filter by Y," "autocomplete Z," or "aggregate across semi-structured data," you need a search system. The dominant production choice is **Elasticsearch** (or its fork, **OpenSearch**), built on Apache Lucene. Alternatives include **Apache Solr** (also Lucene-based), **Meilisearch** (lightweight, typo-tolerant), and **Typesense** (developer-friendly, low-latency).

The fundamental trade-off of search systems is **index freshness vs query performance**. A search index is a **secondary, denormalized, read-optimized view** of your primary data. It is not a database. It trades write consistency for blazing read speed.

---

## When to Use It

| Scenario | Why a Search System Helps | Example |
|----------|--------------------------|---------|
| Full-text search | Search across document bodies, not just exact field matches | Product search, article search, documentation search |
| Typeahead / autocomplete | Prefix matching with sub-100ms latency | Search bars, address lookup, username suggestions |
| Faceted navigation | Filter by category, price range, color, rating simultaneously | E-commerce product filters, job board filters |
| Log analysis and observability | Searching and aggregating across petabytes of structured logs | ELK stack (Elasticsearch + Logstash + Kibana) |
| Analytics / aggregations | Real-time aggregations on semi-structured data | Dashboard metrics, funnel analysis, error rate tracking |
| Geospatial queries | Find entities within a radius or bounding box | Nearby restaurants, available drivers, store locators |
| Fuzzy matching | Tolerating typos, misspellings, phonetic variations | "elastcsearch" still finds "elasticsearch" |

### When NOT to Use a Search System

- **Primary data storage**: Elasticsearch is NOT a database. It can lose data (no true ACID guarantees, no referential integrity). Always maintain a source-of-truth database.
- **Exact key-value lookups**: A Redis or DynamoDB lookup is faster and simpler if you only need `GET by ID`.
- **Transactional workloads**: Search systems have no transactions. If you need `UPDATE ... WHERE` with consistency guarantees, use your relational database.
- **Small datasets with simple queries**: If you have 10K rows and only need `LIKE '%term%'`, PostgreSQL's `pg_trgm` extension or full-text search is simpler than running an Elasticsearch cluster.
- **Real-time requirements below 1 second**: Elasticsearch has a default 1-second refresh interval. Documents are not searchable until the next refresh. If you need sub-second indexing-to-search latency, you need additional engineering (near-real-time refresh, or a different architecture).

---

## How It Works

### The Inverted Index

The fundamental data structure of search systems. Instead of storing "document -> words" (a forward index, which is how the source data is structured), you build "word -> documents" (an inverted index, which is what you need for searching).

```
Forward Index (how data is stored):     Inverted Index (how search works):

doc1: "redis is fast"                   "redis"       -> [doc1, doc3]
doc2: "kafka is distributed"            "is"          -> [doc1, doc2, doc3]
doc3: "redis is distributed"            "fast"        -> [doc1]
                                        "kafka"       -> [doc2]
                                        "distributed" -> [doc2, doc3]
```

Each entry in the inverted index is called a **posting list** -- the list of document IDs containing that term. Posting lists are typically sorted by document ID (for efficient merging via intersection/union) and compressed using delta encoding and variable-byte encoding.

**Boolean query execution** uses set operations on posting lists:

```
Query: "redis AND distributed"

Step 1: Look up posting list for "redis"       -> [doc1, doc3]
Step 2: Look up posting list for "distributed"  -> [doc2, doc3]
Step 3: Intersect the two lists                 -> [doc3]

Result: doc3 ("redis is distributed")
```

For `OR` queries, you take the union. For `NOT`, you take the difference. Lucene optimizes this by processing the smallest posting list first and using skip lists for fast intersection.

### Text Analysis Pipeline

Before indexing, raw text goes through an **analysis chain** that transforms it into searchable terms. The same analysis must be applied at both index time and query time for matches to work.

```
Raw Text: "The Quick Brown Foxes jumped over the Lazy Dogs!"
          │
          ▼
    ┌─────────────┐
    │  Tokenizer   │  Split into tokens
    │  (standard)  │  -> ["The", "Quick", "Brown", "Foxes", "jumped", "over", "the", "Lazy", "Dogs"]
    └──────┬──────┘
           ▼
    ┌─────────────┐
    │  Lowercase   │  Normalize case
    │  Filter      │  -> ["the", "quick", "brown", "foxes", "jumped", "over", "the", "lazy", "dogs"]
    └──────┬──────┘
           ▼
    ┌─────────────┐
    │  Stop Words  │  Remove common words (optional)
    │  Filter      │  -> ["quick", "brown", "foxes", "jumped", "lazy", "dogs"]
    └──────┬──────┘
           ▼
    ┌─────────────┐
    │  Stemmer     │  Reduce to root form (Porter/Snowball)
    │  Filter      │  -> ["quick", "brown", "fox", "jump", "lazi", "dog"]
    └──────┬──────┘
           ▼
    ┌─────────────┐
    │  Synonyms    │  Expand with synonyms (optional)
    │  Filter      │  -> ["quick", "fast", "brown", "fox", "jump", "lazi", "dog"]
    └─────────────┘

These are the terms stored in the inverted index.
```

**Analysis choices matter enormously**:
- **Stemming** means searching for "running" also finds "ran" and "runs" -- but "stemmer" might stem to "stemmer" or "stem" depending on the algorithm.
- **Stop word removal** reduces index size but means you cannot search for "to be or not to be" (all stop words).
- **Synonyms** expand recall (more results) but can reduce precision (less relevant results).
- Custom analyzers are critical for domain-specific search (medical terms, legal jargon, code identifiers).

### Relevance Scoring

When a query matches multiple documents, how do you rank them?

#### TF-IDF (Term Frequency x Inverse Document Frequency)

The classic scoring model:

- **TF (Term Frequency)**: How often does the term appear in THIS document? More occurrences = more relevant.
- **IDF (Inverse Document Frequency)**: How rare is the term across ALL documents? Rarer terms are more discriminating. "the" appears everywhere (low IDF), "elasticsearch" appears rarely (high IDF).

```
Score(term, doc) = TF(term, doc) × IDF(term)

Example: Query "distributed caching"

Document A: "Distributed caching is essential for distributed systems"
  TF("distributed") = 2/8 = 0.25
  TF("caching")     = 1/8 = 0.125

Document B: "Caching strategies for web applications"
  TF("distributed") = 0/5 = 0.0
  TF("caching")     = 1/5 = 0.2

IDF("distributed") = log(1000/50)  = 3.0  (appears in 50 of 1000 docs -- somewhat rare)
IDF("caching")     = log(1000/200) = 1.6  (appears in 200 of 1000 docs -- less rare)

Score A = (0.25 × 3.0) + (0.125 × 1.6) = 0.95
Score B = (0.0 × 3.0)  + (0.2 × 1.6)   = 0.32

Document A wins -- it contains both terms, with the rarer term appearing twice.
```

#### BM25 (Best Matching 25)

The default scoring function in Elasticsearch (and most modern search engines). An improvement over TF-IDF with two key refinements:

1. **Term frequency saturation**: Diminishing returns for repeated terms. The 10th occurrence of "caching" in a document adds less relevance than the 1st. Controlled by parameter `k1` (default: 1.2).
2. **Document length normalization**: Shorter documents containing the term score higher than longer documents. A 100-word document mentioning "caching" 3 times is more focused than a 10,000-word document mentioning it 3 times. Controlled by parameter `b` (default: 0.75).

```
BM25(term, doc) = IDF(term) × (TF × (k1 + 1)) / (TF + k1 × (1 - b + b × |doc| / avgdl))

Where:
  k1  = term frequency saturation parameter (higher = less saturation)
  b   = document length normalization (0 = no normalization, 1 = full normalization)
  |doc| = document length
  avgdl = average document length across the index
```

The key insight: BM25 is what makes search results feel "right." Without length normalization, a 500-page PDF containing your search term once would score the same as a focused 2-paragraph blog post. BM25 fixes this.

### Elasticsearch Architecture

```mermaid
graph TB
    Client[Client Application]

    subgraph Cluster["Elasticsearch Cluster"]
        CN[Coordinating Node]

        subgraph Node1["Node 1 (Master-eligible)"]
            P0[Primary Shard 0]
            R2[Replica Shard 2]
        end

        subgraph Node2["Node 2 (Data)"]
            P1[Primary Shard 1]
            R0[Replica Shard 0]
        end

        subgraph Node3["Node 3 (Data)"]
            P2[Primary Shard 2]
            R1[Replica Shard 1]
        end
    end

    Client -->|query| CN
    CN -->|scatter| P0
    CN -->|scatter| P1
    CN -->|scatter| P2
    P0 -->|local results| CN
    P1 -->|local results| CN
    P2 -->|local results| CN
    CN -->|merged results| Client
```

**Cluster hierarchy**:

| Concept | What It Is | Analogy |
|---------|-----------|---------|
| **Cluster** | Group of nodes with a shared cluster name | The database |
| **Node** | Single Elasticsearch instance. Roles: master, data, coordinating, ingest | A server |
| **Index** | Logical namespace with settings and mappings | A database table |
| **Shard** | An index is split into shards. Each shard is a self-contained Lucene index | A partition |
| **Replica** | Copy of a primary shard on a different node. Provides redundancy + read throughput | A read replica |

```
Index: "products" (3 primary shards, 1 replica each)

Node 1 (Master):           Node 2 (Data):           Node 3 (Data):
┌────────────────┐    ┌────────────────┐    ┌────────────────┐
│  Primary S0    │    │  Primary S1    │    │  Primary S2    │
│  Replica S2    │    │  Replica S0    │    │  Replica S1    │
│                │    │                │    │                │
│  Lucene idx x2 │    │  Lucene idx x2 │    │  Lucene idx x2 │
└────────────────┘    └────────────────┘    └────────────────┘

Each shard = 1 Lucene index = 1 set of inverted index segments
Replicas are placed on DIFFERENT nodes from their primary (redundancy)
```

**Query execution (scatter-gather)**:

```
1. Client sends query to ANY node (that node becomes the "coordinating node")
2. Coordinating node determines which shards hold relevant data
3. Coordinating node broadcasts query to one copy of each shard (primary or replica)
4. Each shard executes the query against its local Lucene index
5. Each shard returns top-N document IDs + scores (NOT full documents)
6. Coordinating node merges all shard results, globally re-ranks
7. Coordinating node fetches full documents for the final top-N (fetch phase)
8. Returns results to client

┌────────┐   scatter    ┌─────────┐
│        │─────────────→│ Shard 0 │──→ top 10 (IDs + scores)
│        │              └─────────┘           │
│ Coord  │   scatter    ┌─────────┐           │ merge
│ Node   │─────────────→│ Shard 1 │──→ top 10─┤ + re-rank
│        │              └─────────┘           │ + fetch
│        │   scatter    ┌─────────┐           │
│        │─────────────→│ Shard 2 │──→ top 10─┘
└────────┘              └─────────┘
     │
     ▼
  Global top 10 (full documents) → Client
```

This is the **scatter-gather** pattern -- the same pattern used in distributed databases for cross-partition queries. The cost scales linearly with the number of shards queried.

**Shard sizing considerations**:

| Factor | Guideline | Why |
|--------|-----------|-----|
| Shard size | 10-50 GB per shard | Smaller = faster recovery, larger = fewer shards to manage |
| Shard count | Start with # of data nodes | Each shard has overhead (heap, threads, file descriptors) |
| Oversharding | Avoid hundreds of tiny shards | Memory overhead per shard is ~20-50 MB of heap. 1000 shards = 20-50 GB just for shard metadata |
| Undersharding | Avoid single 500GB shard | Cannot scale horizontally, recovery takes hours |
| Rule of thumb | shard count = ceil(total_data / 30GB) | Balance between parallelism and overhead |

### Lucene Segments and Near-Real-Time Search

Inside each shard, Lucene writes data in **immutable segments**. Understanding segments explains why Elasticsearch is "near-real-time" rather than real-time.

```
Write Path:

Document write → In-memory buffer → (refresh, default 1s) → New segment (searchable)
                                                                    │
                                                              (merge, background)
                                                                    │
                                                              Larger segment
                                                              (fewer segments = faster search)

┌──────────────────────────────────────────────┐
│               Lucene Shard                    │
│                                               │
│  In-memory    Segment 0   Segment 1  Seg 2   │
│  buffer       (10K docs)  (50K docs) (2K)    │
│  (not yet     ◄─────────────────────────────  │
│  searchable)    searchable after refresh       │
│                                               │
│  Refresh (1s) → buffer flushed to new segment │
│  Merge (bg)   → small segments merged into    │
│                  larger ones (compaction)      │
└──────────────────────────────────────────────┘
```

**Key implications**:
- Documents are NOT searchable until the next **refresh** (default: 1 second)
- This is why Elasticsearch is "near-real-time" -- there is a 1-second window where new documents exist but cannot be found
- Segments are **immutable**. Deletes are handled by a `.del` file (marks documents as deleted). Actual removal happens during segment merges.
- Too many small segments degrade search performance (each segment is searched independently). Background merging keeps the segment count manageable.

### Aggregations

Elasticsearch doubles as an analytics engine through its aggregation framework. Aggregations run alongside search queries, operating on the same documents that match the query.

```
Three types of aggregations:

1. BUCKET: Group documents
   ┌──────────────────────────────────────┐
   │  terms: group by category             │
   │  ┌──────┐ ┌──────┐ ┌──────┐         │
   │  │Shoes │ │Shirts│ │Pants │          │
   │  │ 1.2K │ │  800 │ │  650 │          │
   │  └──────┘ └──────┘ └──────┘         │
   │  Also: date_histogram, range, filter  │
   └──────────────────────────────────────┘

2. METRIC: Calculate statistics within buckets
   ┌──────────────────────────────────────┐
   │  avg price per category:              │
   │  Shoes: $85.20  Shirts: $42.50       │
   │  Also: sum, min, max, percentiles,   │
   │        cardinality (HyperLogLog)      │
   └──────────────────────────────────────┘

3. PIPELINE: Aggregations on aggregation results
   ┌──────────────────────────────────────┐
   │  moving_avg of daily_sales            │
   │  derivative of monthly_revenue        │
   │  bucket_sort by sub-aggregation       │
   └──────────────────────────────────────┘
```

**Example**: "Average price by category, with count and percentile distribution, for products added in the last 30 days" -- this is a single Elasticsearch query with nested aggregations. Doing this in a relational database would require a complex `GROUP BY` with window functions, and at scale would be far slower because Elasticsearch uses columnar doc_values for aggregation.

### Typeahead / Autocomplete

Two primary approaches:

**Approach 1: Edge N-gram Tokenizer**

Index "elasticsearch" as edge n-grams: "e", "el", "ela", "elas", "elast", "elasti", "elastic", "elastics", "elasticse", "elasticsearch". A query for "ela" matches because "ela" is in the index.

```
Index time (edge n-gram analyzer):
  "elasticsearch" → ["e", "el", "ela", "elas", ..., "elasticsearch"]

Query time (keyword analyzer — no n-grams):
  User types "ela" → search for "ela" → matches!

Pros: Flexible (works with any query type), supports relevance scoring
Cons: Larger index size (many n-gram tokens per document)
```

**Approach 2: Completion Suggester (FST-based)**

Elasticsearch's built-in autocomplete. Uses a **Finite State Transducer (FST)** stored entirely in memory. Extremely fast (microseconds) but limited to prefix matching on a single field.

```
FST for ["fast", "faster", "falcon", "fall"]:

         ┌─ s → t (fast) → e → r (faster)
    f → a─┤
         └─ l → c → o → n (falcon)
              └─ l (fall)

Memory-efficient: shared prefixes stored once
Lookup: O(length of query), not O(number of terms)
```

**Approach 3: Search-as-you-type field type**

Elasticsearch's `search_as_you_type` field creates multiple sub-fields with different n-gram strategies, optimized for typeahead without manual configuration.

### Geospatial Search

Search systems support spatial queries through specialized data structures:

- **geo_point**: Latitude/longitude coordinates. Supports distance queries ("within 5km"), bounding box queries, distance sorting.
- **geo_shape**: Complex shapes (polygons, routes, areas). Supports intersection, containment, and "within" queries.
- **Geohash-based indexing**: Internally, geo coordinates are encoded as geohashes -- hierarchical strings that represent increasingly precise grid cells. Adjacent geohashes share prefixes, enabling efficient spatial range queries on the inverted index.

```
Geohash precision levels:

Level 1: ~5000km × 5000km   (continent-scale)
Level 5: ~5km × 5km         (neighborhood-scale)
Level 7: ~150m × 150m       (street-scale)
Level 9: ~5m × 5m           (building-scale)

Query "within 5km of (37.7749, -122.4194)":
  1. Compute geohash at appropriate precision
  2. Find all adjacent geohash cells that intersect the 5km radius
  3. Look up posting lists for those geohash prefixes
  4. Post-filter by exact distance calculation
```

---

## Implementation Patterns

### Index-Per-Time-Period (for Logs/Events)

For time-series data (logs, events, metrics), create separate indexes per time period. This is the dominant pattern for observability use cases.

```
Index lifecycle:

logs-2024-01-13  logs-2024-01-14  logs-2024-01-15  logs-2024-01-16
   (cold)           (warm)           (warm)           (hot)
   │                 │                │                │
   │  Read-only,     │  Read-only,    │  Read-only,    │  Active writes,
   │  on cheap       │  on SSD,       │  on SSD,       │  on fast SSD,
   │  storage,       │  1 replica     │  1 replica     │  2 replicas
   │  0 replicas     │                │                │
   │                 │                │                │
   └─── DELETE ──────┘                │                │
       (after 30d)                    │                │
                                      └── alias: "logs-current" ──┘

Alias "logs-current" points to the last 7 days of indexes.
Application queries "logs-current" without knowing the actual index names.
```

**Why this pattern?**
- **Fast deletes**: Drop an entire index instead of deleting billions of individual documents (instant vs hours).
- **Tiered storage**: Hot indexes on fast SSDs, warm on slower disks, cold on object storage.
- **Isolated settings**: Hot indexes get more replicas and resources; cold indexes are compressed and read-only.
- **No reindexing needed**: Settings are per-index, not per-document.

Elasticsearch's **Index Lifecycle Management (ILM)** automates this: hot -> warm -> cold -> frozen -> delete, based on index age, size, or document count.

### Denormalization for Search

Search systems do not support joins. You must **denormalize at index time** -- flatten related entities into a single document.

```
Relational Model:                    Search Document (denormalized):

┌──────────────┐                     {
│ products     │                       "product_id": 123,
│ id: 123      │                       "name": "Running Shoes",
│ name: "..."  │──┐                    "brand_name": "Nike",        ← from brands table
│ brand_id: 5  │  │                    "category_name": "Footwear", ← from categories table
│ category: 7  │  │                    "category_path": ["Sports", "Footwear", "Running"],
└──────────────┘  │                    "avg_rating": 4.5,           ← pre-computed from reviews
                  │                    "review_count": 1247,
┌──────────────┐  │                    "price": 129.99,
│ brands       │──┘                    "in_stock": true,
│ id: 5        │                       "tags": ["lightweight", "road", "neutral"],
│ name: "Nike" │                       "location": {"lat": 37.77, "lon": -122.41}
└──────────────┘                     }
```

The trade-off: when any source entity changes (brand renamed, new review posted), you must update the search document. This is handled by the indexing pipeline.

### Indexing Pipeline

The canonical pattern for keeping search indexes in sync with the source database:

```mermaid
flowchart LR
    DB[(Primary DB)] -->|CDC| K[Kafka]
    K -->|consume| W[Index Worker]
    W -->|enrich & denormalize| W
    W -->|bulk index| ES[(Elasticsearch)]

    API[Application] -->|write| DB
    API -->|read| ES
```

```
Detailed pipeline:

Source DB (PostgreSQL)
    │
    ▼ CDC (Debezium captures WAL changes)
    │
    ▼ Kafka topic: "db.public.products"
    │
    ▼ Index Worker (consumer group)
    │   ├── Deserialize change event
    │   ├── Enrich: fetch related data (brand name, category path)
    │   ├── Transform: build denormalized search document
    │   └── Bulk index to Elasticsearch (batch of 500-1000 docs)
    │
    ▼ Elasticsearch
        └── Document searchable after next refresh (1s)

End-to-end latency: typically 2-10 seconds (CDC + Kafka + processing + refresh)
```

**Key considerations**:
- **Bulk indexing**: Always use the Bulk API. Individual index requests have high overhead per document. Batch sizes of 500-1000 documents, or 5-15 MB per batch.
- **Idempotency**: Use document IDs from the source database as Elasticsearch document IDs. Re-indexing the same document is safe (overwrites).
- **Index lag**: The delay between a database write and the document being searchable. Monitor this metric. For most use cases, 2-10 seconds is acceptable.
- **Full reindex capability**: You must be able to rebuild the entire index from scratch (schema change, analyzer change, data corruption). This means your pipeline should support both incremental (CDC) and full (scan source table) modes.

### Relevance Tuning

Out-of-the-box relevance is rarely good enough for production. Common tuning strategies:

**Field boosting**: Matches in the title should score higher than matches in the body.

```json
{
  "query": {
    "multi_match": {
      "query": "distributed caching",
      "fields": ["title^3", "body^1", "tags^2"]
    }
  }
}
```

**Function score**: Incorporate non-text signals into relevance.

```json
{
  "query": {
    "function_score": {
      "query": { "match": { "body": "distributed caching" } },
      "functions": [
        { "field_value_factor": { "field": "popularity", "modifier": "log1p" } },
        { "gauss": { "publish_date": { "origin": "now", "scale": "30d" } } }
      ],
      "boost_mode": "multiply"
    }
  }
}
```

This multiplies the text relevance score by a popularity factor (log-scaled) and a recency decay (Gaussian, centered on now, with 30-day scale). More popular and more recent documents rank higher.

**Learning to Rank (LTR)**: Train an ML model to re-rank search results. Features include text relevance score, click-through rate, document freshness, user affinity. Used by Google, Bing, Amazon, and any serious search team. Elasticsearch supports LTR via plugins.

---

## Scale Characteristics

| Scale | Architecture | What Works | What Breaks |
|-------|-------------|-----------|-------------|
| **10 QPS** | Single Elasticsearch node, 1 primary shard | Everything | Nothing |
| **1K QPS** | 3-node cluster, 1 replica per shard | Read throughput via replicas | Nothing if mappings are properly configured |
| **10K QPS** | Multi-node cluster, optimized mappings, SSD storage | Parallel shard queries, cached aggregations | Deep pagination, complex aggregations on high-cardinality fields |
| **100K QPS** | Large cluster (50+ nodes), hot-warm-cold architecture, query caching | Tiered storage, ILM, dedicated coordinating nodes | Cluster coordination overhead, JVM GC pauses, reindexing at scale takes hours |
| **1M QPS** | Multiple clusters, read-only replicas, CDN for search results, application-level caching | Cluster isolation, cached common queries | Cross-cluster search latency, index lag from source, operational complexity |

### What Breaks at Scale (and How to Fix It)

**Deep pagination**: Requesting page 500 of search results (`from: 10000, size: 20`) requires each shard to score and sort 10,020 documents, then the coordinating node merges N × 10,020 results. This is O(shards × offset) -- prohibitively expensive at depth.

```
Page 1: Each shard returns top 20       → Coord merges 3 × 20 = 60 docs (fast)
Page 500: Each shard returns top 10020  → Coord merges 3 × 10020 = 30060 docs (slow)

Solution: Use search_after (keyset pagination)
  - Query includes the sort value of the last result on the previous page
  - Each shard only needs to find docs AFTER that value (no offset scanning)
  - O(page_size) per shard, regardless of page depth
```

**JVM heap pressure**: Elasticsearch runs on the JVM. Large clusters with many shards, heavy aggregations, or large field data caches can trigger long GC pauses (100ms-1s+), causing request timeouts and cluster instability.

**The oversharding problem**: Creating too many shards (e.g., daily indexes for 5 years = 1,825 indexes × shards per index). Each shard consumes heap memory for metadata, file handles, and thread pool resources. Mitigate with ILM (delete or shrink old indexes) and rollover policies.

### Production Cluster Sizing Guide

Sizing an Elasticsearch cluster requires reasoning about data volume, query throughput, and retention:

```
Sizing Formula:
  storage_needed = daily_data × retention_days × (1 + replica_count) × 1.15 (overhead)
  shard_count    = ceil(storage_needed / 30GB)
  node_count     = max(shard_count / shards_per_node, query_throughput / qps_per_node)

Example: Log aggregation for 500 services
  Daily data:     200 GB/day (compressed)
  Retention:      30 days
  Replicas:       1
  Storage:        200 × 30 × 2 × 1.15 = 13.8 TB
  Shards:         ceil(13800 / 30) = 460 shards
  Nodes:          460 / 20 (shards per node) = 23 data nodes
  Query load:     1K QPS → 3-5 coordinating nodes
  Total:          23 data + 5 coordinating + 3 master = 31 nodes
```

**Node types and their roles**:

| Node Type | Purpose | Sizing Rule |
|-----------|---------|-------------|
| **Master** | Cluster state, shard allocation | 3 dedicated (always odd for quorum), 4 vCPU, 8GB RAM |
| **Data (hot)** | Active indexes, recent data | SSD, 32-64GB RAM, 50% heap / 50% OS cache |
| **Data (warm)** | Older indexes, read-heavy | HDD or cheaper SSD, 32GB RAM |
| **Data (cold)** | Archival, infrequent access | Cheapest storage, searchable snapshots |
| **Coordinating** | Query routing, result merging | CPU-heavy, 16-32GB RAM, no data storage |
| **Ingest** | Pipeline processing (parsing, enriching) | CPU-heavy, separate from data nodes at scale |

**Critical tuning parameters**:
- `heap_size`: 50% of RAM, never exceed 32GB (compressed oops threshold)
- `refresh_interval`: 1s (search) or 30s+ (log ingestion) — each refresh creates a new segment
- `translog.durability`: `async` for log ingestion (faster), `request` for search (safer)
- `index.number_of_replicas`: 1 for search (HA + read scaling), 0 during bulk indexing (speed)

---

## Trade-offs and Anti-patterns

### Trade-offs

| Decision | Option A | Option B | When to Choose A | When to Choose B |
|----------|----------|----------|-----------------|-----------------|
| Refresh interval | 1s (default) | 30s or higher | Search freshness matters (product search) | Write throughput matters (bulk indexing, log ingestion) |
| Shard count | Few large shards | Many small shards | Stable data size, simpler operations | Need horizontal scaling, parallel query execution |
| Analyzer | Standard (generic) | Custom (domain-specific) | Prototyping, generic content | Production, domain-specific vocabulary |
| Denormalization | Full (all related data in one doc) | Partial (nested/parent-child) | Simple queries, fast reads | Complex relationships, frequent parent updates |
| Index strategy | Single index | Index-per-tenant or index-per-time | Small/medium datasets, simple operations | Multi-tenant isolation, time-series data |

### Anti-patterns

**Elasticsearch as primary database**: This is the most common and most dangerous anti-pattern. Elasticsearch provides no ACID transactions, can lose acknowledged writes during network partitions, and has no referential integrity. It is a secondary index -- always maintain a source-of-truth database and rebuild the index from it when needed.

**Oversharding**: Creating hundreds of tiny shards wastes memory and CPU. Each shard has a fixed overhead of 20-50 MB of JVM heap. A cluster with 10,000 tiny shards may spend more memory on shard metadata than on actual data. Start with fewer shards and add more as data grows.

**Deep pagination with from/size**: Using `from: 100000, size: 20` forces each shard to score and sort 100,020 documents. Use `search_after` for deep pagination, or reconsider the UX (does anyone actually navigate to page 5000?).

**Mapping explosion**: With dynamic mapping enabled, every unique JSON key in indexed documents creates a new field in the mapping. Indexing arbitrary user-submitted JSON can create millions of fields, exhausting memory. Use strict mappings in production, or set `dynamic: false` / `dynamic: strict`.

**Ignoring the analyzer**: The default `standard` analyzer works for English prose but fails for email addresses (`john@example.com` tokenized as `john`, `example.com`), URLs, code identifiers (`camelCaseVariable`), and non-English languages. Test your analyzer with real queries using the `_analyze` API.

**Near-real-time treated as real-time**: A document indexed at T=0 is not searchable until the next refresh at T=1s. If your application writes a document and immediately searches for it, it may not find it. Solutions: explicit `?refresh=wait_for` (expensive, use sparingly), or design the application to tolerate the delay.

**Large documents**: Indexing multi-MB documents (PDFs, full HTML pages) bloats the index and slows queries. Extract and index only the relevant text. Store the full document in object storage (S3) with a reference in the search index.

**Not using the Bulk API**: Indexing documents one at a time has enormous per-request overhead (HTTP connection, request parsing, segment flush). Always use the Bulk API for indexing. Optimal batch size: 500-1000 documents or 5-15 MB per request.

---

## Real-World Examples

### Wikipedia

Elasticsearch powers search across 60M+ articles in 300+ languages. The CirrusSearch extension replaces the original MySQL-based search with Elasticsearch.

- **Scale**: 60M+ documents, 300+ language-specific analyzers, ~5 billion searches per month
- **Challenge**: Each language requires a different analyzer (stemming, tokenization rules differ dramatically between English and Chinese, for example)
- **Architecture**: Dedicated Elasticsearch clusters per datacenter, with replication between datacenters for availability

### GitHub

Elasticsearch powers code search, issue search, PR search, and repository search across billions of files.

- **Code search**: Index billions of lines of code. Custom analyzers handle code-specific tokenization (split `camelCase`, handle dots in package names, preserve operators)
- **Challenge**: Keeping the search index in sync as millions of pushes happen daily
- **Scale**: 200M+ repositories, billions of files, custom code-aware analyzers

### Uber

Elasticsearch supports multiple search use cases across the Uber platform.

- **Trip search**: Riders and drivers can search trip history by location, time, or keywords
- **Marketplace analytics**: Real-time aggregations on supply/demand data across cities
- **Geospatial**: Finding nearby drivers uses geospatial queries (geo_point with distance filters)
- **Scale**: Petabytes of data across multiple Elasticsearch clusters, handling tens of thousands of queries per second

### Netflix

Elasticsearch powers both content search (what to watch) and operational observability.

- **Content search**: Titles, actors, genres, descriptions. Relevance tuning incorporates viewing history and personalization signals
- **Operational**: ELK stack for log analysis across thousands of microservices. Netflix is one of the largest ELK deployments in production
- **Kibana dashboards**: Engineering teams use Kibana for real-time service health monitoring

### Slack

Elasticsearch powers message search across all workspaces.

- **Scale**: Billions of messages indexed, searching across a user's entire workspace history
- **Challenge**: Access control -- a user should only see messages from channels they have access to. Implemented via document-level security (filtering by channel membership at query time)
- **Architecture**: Sharded by workspace for isolation. Large workspaces get dedicated shards

### Shopify

Elasticsearch powers product search across millions of merchant stores.

- **Multi-tenant**: Each merchant's products are logically isolated but stored in shared infrastructure
- **Relevance**: Custom relevance tuning per merchant (a fashion store and a hardware store need different ranking)
- **Scale**: Hundreds of millions of products across millions of stores, handling Black Friday traffic spikes

### The ELK Stack (Elastic + Logstash + Kibana)

The dominant open-source observability stack:

```
┌─────────┐     ┌──────────┐     ┌───────────────┐     ┌─────────┐
│  Apps   │────→│ Logstash  │────→│ Elasticsearch │←────│ Kibana  │
│ (logs)  │     │ (parse,   │     │ (index,       │     │ (query, │
│         │     │  enrich,  │     │  search,      │     │  visual-│
│         │     │  transform│     │  aggregate)   │     │  ize)   │
└─────────┘     └──────────┘     └───────────────┘     └─────────┘

Modern variant: Filebeat (lightweight shipper) → Kafka (buffer) → Logstash → Elasticsearch
```

Used by virtually every engineering organization for log analysis and operational debugging.

---

## Named Design Patterns

This building block enables several of the [[07_building_blocks/building_blocks#Named Design Patterns|named design patterns]]:

### Scaling Reads

Search indexes are **denormalized, read-optimized views** of your primary data. The inverted index structure enables sub-second full-text search that would take minutes on a relational database. By sharding across nodes and adding replicas, search systems scale reads horizontally without touching the primary database.

The canonical CQRS (Command Query Responsibility Segregation) pattern applies: writes go to the primary database, a CDC pipeline propagates changes to Elasticsearch, and reads come from the search index. This separates the write-optimized model (relational, normalized, ACID) from the read-optimized model (denormalized, inverted index).

```
Command Side:                    Query Side:
┌──────────────┐                ┌──────────────────┐
│  PostgreSQL  │───CDC/Kafka───→│  Elasticsearch    │
│  (normalized,│                │  (denormalized,   │
│   ACID,      │                │   inverted index, │
│   writes)    │                │   reads)          │
└──────────────┘                └──────────────────┘
     ▲                                   │
     │ write                      read   │
     │                                   ▼
   ┌──────────────────────────────────────┐
   │          Application Layer           │
   └──────────────────────────────────────┘
```

### Scaling Writes

Search indexing pipelines absorb write spikes by decoupling ingestion from indexing. Writes land in Kafka first, then workers index documents into Elasticsearch at a controlled rate. During burst write events (viral content, batch imports), the Kafka buffer grows while the indexing pipeline processes at a sustainable throughput. Elasticsearch's near-real-time refresh (1s default) naturally batches individual writes into segment flushes.

Every Elasticsearch query also demonstrates **scatter-gather**: the coordinating node scatters the query to all relevant shards, each shard executes locally, and results are gathered and merged. Understanding this pattern explains why shard count affects latency (more shards = more fan-out = higher tail latency).

### Managing Long-Running Tasks

Full reindexing of a search index is a long-running task that can take hours or days for large datasets. The pattern: trigger reindex job → workers read from source DB in batches → write to new index → alias swap when complete. Progress tracking (documents indexed / total), failure handling (resume from last checkpoint), and blue-green index deployment (write to new index, swap alias atomically) are all instances of the Managing Long-Running Tasks pattern.

---

## Appears In Design Exercises

| Exercise | How Search Systems Are Used |
|----------|----------------------------|
| [[08_high_level_design/08_rag_enterprise_search\|08: RAG Enterprise Search]] | Hybrid search (vector + keyword), document indexing with chunking, relevance ranking, BM25 + semantic reranking |
| [[08_high_level_design/14_log_aggregation\|14: Log Aggregation]] | Log indexing with time-based indexes, full-text log search, aggregations for dashboards, ILM for retention |
| [[08_high_level_design/04_twitter_timeline\|04: Twitter Timeline]] | Tweet search by keyword/hashtag, user search with autocomplete, trending topics via aggregations |
| [[08_high_level_design/06_social_graph\|06: Social Graph]] | People search with fuzzy matching, friend-of-friend suggestion ranking, typeahead for user names |
| [[08_high_level_design/13_realtime_analytics\|13: Analytics Dashboard]] | Aggregation queries for real-time dashboards, metric exploration, date histogram for time-series visualization |
| [[08_high_level_design/18_ride_matching\|18: Ride Matching]] | Geospatial search for nearby drivers (geo_point + distance filter), ETA-based sorting |
| [[08_high_level_design/19_stock_trading\|19: Stock Trading]] | Symbol/company search with autocomplete, order history search with date range and status filters, full-text search across SEC filings and earnings transcripts |
| [[08_high_level_design/20_collaborative_spreadsheet\|20: Collaborative Spreadsheet]] | Cell content search across large spreadsheets (find/replace), document search across a user's workbooks, formula reference search for dependency tracking |
| [[08_high_level_design/21_food_delivery\|21: Food Delivery Platform]] | Restaurant search by cuisine/name/location with geospatial filtering, menu item search, typeahead for restaurant names |
| [[08_high_level_design/22_ticket_booking\|22: Ticket Booking System]] | Event search by name/venue/artist/date, faceted search (genre, price range, city), autocomplete for event discovery |

---

## Connections

### Theory Modules

- **[[03_databases/02_indexing/indexing|Module 03.02 (Indexing)]]**: B-tree indexes support exact lookups and range scans. Inverted indexes support full-text search. They solve different problems -- and a production system often needs both (PostgreSQL for transactional reads, Elasticsearch for search). Understanding both indexing structures is essential for choosing the right tool.
- **[[04_distributed_systems/03_partitioning/partitioning|Module 04.03 (Partitioning)]]**: Elasticsearch shards ARE partitions. Shard routing (hash of `_id` or custom routing) determines which shard holds a document. The scatter-gather query pattern is a direct consequence of partitioned data. All the theory about partition rebalancing, hot spots, and partition-aware routing applies directly.
- **[[05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|Module 05.04 (Vector Databases & RAG)]]**: Vector search (approximate nearest neighbor) complements keyword search. Modern search systems combine both: BM25 for keyword relevance + vector similarity for semantic relevance. Elasticsearch 8.x supports native vector search via HNSW indexes. RAG systems use this hybrid approach.
- **[[04_distributed_systems/05_batch_processing/batch_processing|Module 04.05 (Batch Processing)]]**: Full reindexing of a search index from a source database is a batch processing job. Understanding MapReduce/Spark helps design efficient reindex pipelines that don't overwhelm the source database.

### Building Blocks

- **[[07_building_blocks/04_databases_at_scale|04: Databases at Scale]]**: The primary database is the source of truth; the search index is a secondary, denormalized, read-optimized view. CDC from the database feeds the search index. PostgreSQL's built-in full-text search may suffice for simple cases, but Elasticsearch is needed for complex search requirements.
- **[[07_building_blocks/03_message_queues|03: Message Queues]]**: Kafka sits between the source database and the search index in the CDC pipeline. It decouples the write path from the indexing path, provides buffering during index rebuilds, and enables replay for reindexing.
- **[[07_building_blocks/02_caching|02: Caching]]**: Cache frequent search results (especially for autocomplete and faceted navigation where the same queries recur). A Redis cache in front of Elasticsearch can absorb repetitive queries and reduce cluster load.
- **[[07_building_blocks/01_load_balancing|01: Load Balancing]]**: Elasticsearch's coordinating nodes act as internal load balancers, distributing queries across shard replicas. External load balancers distribute client requests across coordinating nodes.

### Textbook References

- **"Elasticsearch: The Definitive Guide"** (Clinton Gormley, Zachary Tong): Comprehensive guide to Elasticsearch internals, mapping, analysis, and query DSL. Available free online.
- **"Introduction to Information Retrieval"** (Manning, Raghavan, Schutze -- Stanford): The theoretical foundation of search systems. Covers inverted indexes, TF-IDF, BM25, text analysis, and relevance scoring. Free online at https://nlp.stanford.edu/IR-book/.
- **DDIA Chapter 3 (Storage and Retrieval)**: Covers inverted indexes as a storage structure alongside B-trees and LSM-trees. Explains why different access patterns require different data structures.
- **"Relevant Search"** (Doug Turnbull, John Berryman): Practical guide to search relevance engineering with Elasticsearch and Solr. Covers boosting, function scores, and learning to rank.
