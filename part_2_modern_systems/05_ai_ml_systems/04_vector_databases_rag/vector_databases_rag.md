# Vector Databases & RAG

## What Is It?

Retrieval-Augmented Generation (RAG) is the dominant architecture for connecting LLMs to external knowledge. Instead of relying solely on what the model memorized during training, RAG retrieves relevant documents from a knowledge base and injects them into the prompt as context. The LLM then generates an answer grounded in the retrieved information — reducing hallucination, enabling access to private/current data, and making the system auditable (you can point to the source documents behind every answer).

The key enabling technology is **vector search**: converting text into dense numerical vectors (embeddings) where semantic similarity maps to geometric proximity, then using specialized index structures to find the closest vectors efficiently. This is fundamentally a nearest-neighbor search problem — but at production scale (millions to billions of vectors in 768-3072 dimensions), brute-force search is infeasible. Approximate Nearest Neighbor (ANN) algorithms like **HNSW** (graph-based), **IVF** (cluster-based), and **LSH** (hash-based) trade a small amount of recall for orders-of-magnitude speedup.

The critical systems insight: **just because you have embeddings doesn't mean you need a dedicated vector database.** For many production use cases — especially when you already run PostgreSQL — pgvector (a PostgreSQL extension) provides sufficient vector search capability without the operational complexity of a separate system. A dedicated vector DB (Pinecone, Weaviate, Milvus, Qdrant) is justified when you need to index hundreds of millions of vectors, require sub-10ms latency at high QPS, or need features like automatic re-indexing and managed infrastructure. This mirrors the guidance for time-series databases: don't reach for a specialized tool until your general-purpose database demonstrably can't handle the workload.

## How It Works

### Embeddings: From Text to Vectors

Embedding models convert text into dense vectors in a high-dimensional space where semantic similarity corresponds to geometric proximity:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Embedding Model"
        INPUT["'PostgreSQL uses<br/>MVCC for concurrency'"]
        MODEL["Transformer Encoder<br/>(e.g., text-embedding-3-small)"]
        VEC["[0.023, -0.041, 0.087, ..., -0.012]<br/>768-3072 dimensions"]
    end

    INPUT --> MODEL --> VEC

    subgraph "Similarity in Vector Space"
        V1["'PostgreSQL concurrency' → vec₁"]
        V2["'MySQL isolation levels' → vec₂"]
        V3["'best pizza in NYC' → vec₃"]
        SIM["cos(vec₁, vec₂) = 0.89  (similar)<br/>cos(vec₁, vec₃) = 0.12  (unrelated)"]
    end

    V1 --> SIM
    V2 --> SIM
    V3 --> SIM
```

```
Embedding Models — What to Know:

  ┌──────────────────────────┬────────┬───────────────────────────────────┐
  │ Model                    │ Dims   │ Notes                             │
  ├──────────────────────────┼────────┼───────────────────────────────────┤
  │ OpenAI text-embedding-3  │ 256-   │ Commercial. Truncatable dims.     │
  │ -small / -large          │ 3072   │ Best balance of cost/quality.     │
  │ Cohere embed-v3          │ 1024   │ Commercial. Strong multilingual.  │
  │ Voyage AI voyage-3       │ 1024   │ Commercial. Optimized for code.   │
  │ BGE-large-en-v1.5        │ 1024   │ Open source. Strong English.      │
  │ E5-mistral-7b-instruct   │ 4096   │ Open source. LLM-based embedder.  │
  │ GTE-Qwen2               │ 768-   │ Open source. Good multilingual.   │
  │                          │ 1024   │                                   │
  └──────────────────────────┴────────┴───────────────────────────────────┘

  Key trade-offs:
  - Higher dimensions → more expressive but more memory and slower search
  - Larger models → better quality but higher embedding latency and cost
  - Domain-specific fine-tuning → significantly better retrieval for specialized corpora
  - Matryoshka embeddings → train at high dims, truncate at query time for speed

  Production throughput:
  - Cloud API (OpenAI): ~3,000-5,000 embeddings/sec (rate limited)
  - Self-hosted (768-dim model, 1× A100): ~1,000-2,000 embeddings/sec
  - Self-hosted (small model, batched): ~5,000-10,000 embeddings/sec

  Similarity metrics:
  - Cosine similarity: most common, normalized, range [-1, 1]
  - Dot product: faster (skip normalization), requires pre-normalized vectors
  - Euclidean distance (L2): used when magnitude matters
  - Most embedding models produce normalized vectors → cosine = dot product
```

### Vector Search Algorithms

Finding the most similar vectors in a collection of millions is a nearest-neighbor search problem. Exact brute-force search (compute similarity to every vector) is O(n) per query — too slow at scale. ANN (Approximate Nearest Neighbor) algorithms trade a small amount of recall for dramatic speedup:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "ANN Algorithm Families"
        BRUTE["Brute Force (Flat)<br/>O(n) per query<br/>100% recall<br/>Only viable for <100K vectors"]
        HNSW["HNSW (Graph-based)<br/>O(log n) per query<br/>95-99% recall<br/>Best general-purpose choice"]
        IVF["IVF (Cluster-based)<br/>O(n/k) per query<br/>90-98% recall<br/>Good for very large datasets"]
        LSH["LSH (Hash-based)<br/>O(1) amortized<br/>80-95% recall<br/>Fast but lower accuracy"]
    end

    QUERY["Query Vector"] --> BRUTE
    QUERY --> HNSW
    QUERY --> IVF
    QUERY --> LSH

    style HNSW fill:#a3be8c,color:#2e3440
```

#### HNSW (Hierarchical Navigable Small World Graphs)

HNSW is the most widely used ANN algorithm. It builds a multi-layer graph where each layer is a navigable small-world network with progressively fewer nodes:

```
HNSW — How It Works:

  The graph has multiple layers. Higher layers have fewer nodes (like express
  lanes on a highway). Search starts at the top layer and descends:

  Layer 2 (few nodes, long-range connections):
  ┌──────────────────────────────────────────────────┐
  │   A ─────────────────── D ──────────── G          │
  └──────────────────────────────────────────────────┘
                   ↓                   ↓
  Layer 1 (more nodes, medium connections):
  ┌──────────────────────────────────────────────────┐
  │   A ──── C ──── D ──── F ──── G ──── I           │
  └──────────────────────────────────────────────────┘
                              ↓
  Layer 0 (all nodes, short-range connections):
  ┌──────────────────────────────────────────────────┐
  │   A─B─C─D─E─F─G─H─I─J─K─L─M─N─O─P─Q─R─S─T      │
  │   (each node connected to M nearest neighbors)    │
  └──────────────────────────────────────────────────┘

  Search algorithm:
  1. Enter at the top layer at a fixed entry point
  2. Greedily traverse to the node closest to the query vector
  3. When no closer neighbor exists at this layer, descend to the next layer
  4. At layer 0, perform a more thorough search (expand to ef_search neighbors)
  5. Return the top-K closest nodes found

  Why it's fast:
  - Top layers act as "express lanes" — jump to the approximate region quickly
  - Lower layers refine the search locally
  - O(log n) hops on average (similar to skip lists)

  Key parameters:
  - M: max connections per node (higher = better recall, more memory)
  - ef_construction: search depth during index building (higher = better index, slower build)
  - ef_search: search depth at query time (higher = better recall, slower query)

  Typical performance (1M vectors, 768 dims):
  - Query latency: 1-5 ms
  - Recall@10: 95-99% (depending on parameters)
  - Memory: ~1.5× the raw vector data (vectors + graph edges)
  - Build time: minutes to hours depending on M and ef_construction

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  HNSW in Production:
  - Used by: Pinecone, Weaviate, Qdrant, pgvector (with pg_hnsw), Milvus, Elasticsearch
  - It's the default ANN algorithm for nearly every vector database
  - The main downsides: high memory usage (entire graph in memory) and slow index
    build time for very large datasets (billions of vectors)
  - Cross-reference: systems-forge Module 34 covers the HNSW data structure itself —
    the insertion algorithm, layer assignment probability, and graph connectivity proofs
```

#### IVF (Inverted File Index)

IVF partitions vectors into clusters, then only searches the clusters closest to the query:

```
IVF — How It Works:

  1. BUILD: Cluster all vectors into K centroids using k-means
  2. ASSIGN: Each vector is assigned to its nearest centroid
  3. QUERY: Find the nprobe nearest centroids, then search only those clusters

  ┌────────────────────────────────────────────────────┐
  │           Vector Space (2D for illustration)        │
  │                                                    │
  │    Cluster 1          Cluster 2        Cluster 3   │
  │    ┌───────┐          ┌───────┐        ┌───────┐   │
  │    │ · · · │          │ · · · │        │ · · · │   │
  │    │  ★  · │          │ · ★ · │        │ · ★   │   │
  │    │ · · · │          │ · · · │        │ · · · │   │
  │    └───────┘          └───────┘        └───────┘   │
  │                                                    │
  │    Cluster 4          Cluster 5                    │
  │    ┌───────┐          ┌───────┐                    │
  │    │ ·   · │          │ · · · │                    │
  │    │  ★ ·  │  ← query │ · ★ · │                    │
  │    │ · · · │    ×     │ · · · │                    │
  │    └───────┘          └───────┘                    │
  │                                                    │
  │    Query × is closest to centroid ★ of Cluster 4   │
  │    With nprobe=2, also search Cluster 5            │
  │    Skip Clusters 1, 2, 3 entirely                  │
  └────────────────────────────────────────────────────┘

  Key parameters:
  - nlist (K): number of clusters (more = finer partitions, slower build)
  - nprobe: number of clusters to search at query time (more = better recall, slower)

  Trade-offs vs HNSW:
  - Lower memory: vectors stored on disk, only centroids in memory
  - Faster index build: k-means is faster than building HNSW graph
  - Supports on-disk indexes better (only load relevant clusters)
  - Lower recall at the same speed: cluster boundaries can separate true neighbors
  - Best for: very large datasets (billions) where HNSW's memory is prohibitive

  IVF variants:
  - IVF-Flat: exact search within each cluster (highest recall)
  - IVF-PQ: Product Quantization compresses vectors within clusters (less memory)
  - IVF-HNSW: use HNSW to find nearest centroids (faster than flat centroid search)
```

#### LSH (Locality-Sensitive Hashing)

LSH uses hash functions designed so that similar vectors hash to the same bucket with high probability:

```
LSH — How It Works:

  1. Choose L hash functions, each consisting of K random hyperplane projections
  2. Each hash function maps vectors to a bucket (binary code from which side
     of each hyperplane the vector falls on)
  3. Query: hash the query, check all vectors in the same bucket(s)

  Hash function (simplified):
  - Pick a random hyperplane h
  - If vector · h > 0 → bit = 1, else bit = 0
  - K hyperplanes → K-bit hash code
  - Nearby vectors likely get the same hash code

  Trade-offs:
  - Sublinear query time: O(n^ρ) where ρ < 1
  - Lower recall than HNSW/IVF at comparable speed
  - Memory efficient (just store hash tables)
  - Theoretically well-understood guarantees
  - Less popular in production (HNSW dominates)

  Used primarily in:
  - Near-duplicate detection (Simhash for web deduplication)
  - Very high-dimensional sparse vectors
  - Situations where theoretical guarantees matter
```

### Chunking Strategies

Before embedding, documents must be split into chunks — the retrieval unit. Chunking strategy dramatically affects retrieval quality:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    DOC["Source Document<br/>(could be thousands of tokens)"]

    subgraph "Chunking Strategies"
        FIX["Fixed-Size Chunks<br/>Split every N tokens<br/>Simple, breaks mid-sentence"]
        REC["Recursive Character<br/>Split on paragraphs, then<br/>sentences, then words"]
        SEM["Semantic Chunking<br/>Use embedding similarity to<br/>find natural boundaries"]
        STR["Structure-Aware<br/>Split on headers, sections,<br/>tables, code blocks"]
    end

    DOC --> FIX
    DOC --> REC
    DOC --> SEM
    DOC --> STR

    subgraph "Each Chunk Gets"
        EMB["Embedded → vector"]
        META["Metadata attached<br/>(source doc, section, page)"]
        IDX["Indexed for retrieval"]
    end

    FIX --> EMB
    REC --> EMB
    SEM --> EMB
    STR --> EMB
    EMB --> META --> IDX
```

```
Chunking Strategies — Detailed:

1. FIXED-SIZE CHUNKING
   ─────────────────────
   Split document every N tokens (e.g., 512) with optional overlap (e.g., 50 tokens).

   Document: "PostgreSQL uses MVCC for concurrency control. Each row has a
   version chain... [continues for 2000 tokens]"

   Chunk 1: tokens [0-511]     (512 tokens)
   Chunk 2: tokens [462-973]   (512 tokens, 50-token overlap with chunk 1)
   Chunk 3: tokens [924-1435]  (512 tokens, 50-token overlap with chunk 2)
   ...

   Pros: simple, predictable chunk sizes, easy to implement
   Cons: breaks mid-sentence, mid-paragraph, mid-thought
   Overlap mitigates boundary issues but increases storage

2. RECURSIVE CHARACTER SPLITTING
   ──────────────────────────────
   Split hierarchically: first by double newlines (paragraphs), then by single
   newlines, then by sentences, then by words. Merge small chunks up to max size.

   This is LangChain's default and the most commonly used strategy:
   - Try splitting on "\n\n" (paragraphs) first
   - If chunks are too large, split on "\n" (lines)
   - If still too large, split on ". " (sentences)
   - If still too large, split on " " (words)

   Pros: respects document structure better than fixed-size
   Cons: still somewhat mechanical, doesn't understand content

3. SEMANTIC CHUNKING
   ──────────────────
   Use embedding similarity between adjacent sentences to find natural breakpoints.
   When consecutive sentences have low similarity, that's a topic boundary.

   sent_1: "PostgreSQL stores rows in heap files."        → vec₁
   sent_2: "Each row has a transaction ID for MVCC."      → vec₂  cos(v₁,v₂) = 0.82
   sent_3: "The visibility map tracks which pages are clean." → vec₃  cos(v₂,v₃) = 0.75
   sent_4: "Indexing in PostgreSQL supports B-trees."     → vec₄  cos(v₃,v₄) = 0.41 ← SPLIT HERE
   sent_5: "Composite indexes follow the leftmost prefix." → vec₅

   Pros: semantically coherent chunks, best retrieval quality
   Cons: requires embedding each sentence first (2× embedding cost), slower

4. DOCUMENT-STRUCTURE-AWARE CHUNKING
   ───────────────────────────────────
   Parse document structure (Markdown headers, HTML tags, PDF sections, code fences)
   and split at structural boundaries.

   For Markdown: split at ## headings, keep each section as a chunk
   For code: split at function/class boundaries
   For HTML: split at <section>, <article>, <h2> tags
   For PDFs: split at page boundaries, section headings

   Pros: respects author's intended structure, metadata-rich chunks
   Cons: structure quality varies, some documents have poor structure

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Chunk Size — The Critical Trade-off:

  ┌────────────────────────┬────────────────────────────┐
  │ Small chunks (128-256) │ Large chunks (1024-2048)   │
  ├────────────────────────┼────────────────────────────┤
  │ More precise retrieval │ More context per chunk      │
  │ Less context per chunk │ Less precise retrieval      │
  │ More chunks to index   │ Fewer chunks to index       │
  │ Higher embedding cost  │ Lower embedding cost        │
  │ Noisier embeddings     │ Diluted embeddings          │
  │ Better for factoid Q&A │ Better for complex questions│
  └────────────────────────┴────────────────────────────┘

  In practice, 256-512 tokens with 50-100 token overlap is a common starting
  point. Tune based on your retrieval evaluation metrics.

  Metadata enrichment:
  Always store metadata with each chunk:
  - Source document ID and title
  - Section/heading hierarchy
  - Page number (for PDFs)
  - Timestamps (created, modified)
  - Access control tags (who can see this?)
  This metadata is essential for filtering, citation, and access control.
```

### Hybrid Search: Dense + Sparse

Dense vector search alone has a weakness: it can miss exact keyword matches. A query for "MVCC" might retrieve chunks about "concurrency control" (semantically similar) but miss a chunk that specifically says "MVCC" in a context the embedding model didn't capture well. Hybrid search combines dense vector search with sparse keyword search:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    QUERY["User Query:<br/>'How does PostgreSQL MVCC work?'"]

    subgraph "Dense Path (Semantic)"
        EMBED_Q["Embed query → vector"]
        VEC_SEARCH["Vector search (HNSW)<br/>Find top-K by cosine similarity"]
        DENSE_RESULTS["Dense results:<br/>1. 'concurrency control in PG' (0.91)<br/>2. 'row versioning with txn IDs' (0.87)<br/>3. 'isolation levels explained' (0.83)"]
    end

    subgraph "Sparse Path (Keyword)"
        BM25["BM25 keyword search<br/>TF-IDF based scoring"]
        SPARSE_RESULTS["Sparse results:<br/>1. 'MVCC in PostgreSQL' (12.4)<br/>2. 'MVCC vs locking' (10.1)<br/>3. 'PostgreSQL MVCC vacuum' (9.8)"]
    end

    QUERY --> EMBED_Q --> VEC_SEARCH --> DENSE_RESULTS
    QUERY --> BM25 --> SPARSE_RESULTS

    subgraph "Fusion"
        RRF["Reciprocal Rank Fusion<br/>Merge ranked lists<br/>Score = Σ 1/(k + rank)"]
        FINAL["Final results:<br/>1. 'MVCC in PostgreSQL'<br/>2. 'concurrency control in PG'<br/>3. 'row versioning with txn IDs'<br/>..."]
    end

    DENSE_RESULTS --> RRF
    SPARSE_RESULTS --> RRF
    RRF --> FINAL

    style RRF fill:#a3be8c,color:#2e3440
```

```
Hybrid Search — Why and How:

  Dense (vector) search strengths:
  - Semantic understanding ("car" matches "automobile")
  - Handles paraphrasing and synonyms
  - Works across languages (with multilingual embeddings)
  - Good for natural language queries

  Sparse (BM25/keyword) search strengths:
  - Exact term matching ("MVCC" matches "MVCC")
  - Handles rare/domain-specific terms that embeddings may not capture
  - No embedding model needed (cheaper)
  - Well-understood, battle-tested (Lucene, Elasticsearch)

  Combining them catches what each misses individually.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Reciprocal Rank Fusion (RRF):

  Given ranked lists from dense and sparse search:
  For each document d, RRF score = Σ 1/(k + rank(d))
  where k is a constant (typically 60) and rank is the position in each list.

  Example:
  Dense ranks:  [A=1, B=2, C=3, D=4]
  Sparse ranks: [C=1, A=2, E=3, B=4]

  RRF scores (k=60):
  A: 1/(60+1) + 1/(60+2) = 0.0164 + 0.0161 = 0.0325  ← rank 1
  C: 1/(60+3) + 1/(60+1) = 0.0159 + 0.0164 = 0.0323  ← rank 2
  B: 1/(60+2) + 1/(60+4) = 0.0161 + 0.0156 = 0.0317  ← rank 3
  D: 1/(60+4) + 0         = 0.0156                     ← rank 4
  E: 0        + 1/(60+3)  = 0.0159                     ← rank 5

  RRF is simple, parameter-free (except k), and works well in practice.
  It doesn't require score normalization between dense and sparse systems.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Alternative fusion strategies:
  - Weighted linear combination: α × dense_score + (1-α) × sparse_score
    (requires score normalization, α is a tunable hyperparameter)
  - Cross-encoder reranking: use a cross-encoder model to rerank the
    merged candidate set (most accurate, but expensive — O(k) model calls)
  - Learned fusion: train a small model to combine scores (best but requires data)
```

### The RAG Pipeline

The full RAG pipeline has two phases: **offline ingestion** (prepare documents for retrieval) and **online query** (retrieve and generate):

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Offline: Ingestion Pipeline"
        DOCS["Source Documents<br/>(PDFs, web pages, DBs,<br/>Confluence, Notion, etc.)"]
        PARSE["Parse & Extract<br/>(PDF parser, HTML→text,<br/>structured data extraction)"]
        CHUNK["Chunk<br/>(recursive splitting,<br/>overlap, metadata)"]
        EMBED["Embed<br/>(batch embedding,<br/>768-3072 dims)"]
        INDEX["Index & Store<br/>(HNSW index + metadata<br/>in vector DB)"]
    end

    DOCS --> PARSE --> CHUNK --> EMBED --> INDEX

    subgraph "Online: Query Pipeline"
        Q["User Query"]
        Q_EMBED["Embed Query<br/>(same model as ingestion)"]
        RETRIEVE["Retrieve Top-K<br/>(vector search +<br/>optional BM25 hybrid)"]
        RERANK["Rerank<br/>(cross-encoder or<br/>LLM-based reranker)"]
        AUGMENT["Augment Prompt<br/>(inject retrieved chunks<br/>into system/user message)"]
        GENERATE["Generate Answer<br/>(LLM with retrieved context)"]
        CITE["Return Answer<br/>+ Citations"]
    end

    Q --> Q_EMBED --> RETRIEVE --> RERANK --> AUGMENT --> GENERATE --> CITE
    INDEX -.->|"vector index"| RETRIEVE

    style EMBED fill:#88c0d0,color:#2e3440
    style RETRIEVE fill:#a3be8c,color:#2e3440
    style GENERATE fill:#d08770,color:#eceff4
```

```
RAG Pipeline — Stage by Stage:

1. PARSE & EXTRACT
   ────────────────
   Convert raw documents into clean text:
   - PDFs: extract text preserving structure (PyPDF2, Unstructured, DocTR for OCR)
   - HTML: strip tags, preserve structure (heading hierarchy, lists, tables)
   - Structured data: convert DB rows/JSON to natural language descriptions
   - Code: extract docstrings, function signatures, comments

   This stage is often the messiest — real documents have headers, footers,
   watermarks, multi-column layouts, embedded images, tables.

2. CHUNK
   ─────
   Split parsed text into retrieval units (see Chunking Strategies above).
   Attach metadata: source document, section hierarchy, timestamps, access tags.

   Critical design decision: chunk size. 256-512 tokens is typical.

3. EMBED
   ─────
   Convert each chunk to a dense vector using an embedding model.
   This is the most expensive part of ingestion:
   - 1M chunks × 512 tokens × ~$0.02/1K tokens ≈ $10 for OpenAI
   - Self-hosted: 1M chunks at 2K embeddings/sec = ~8 minutes on 1 GPU
   - Re-embedding on document updates multiplies this cost

   CRITICAL: use the same embedding model for ingestion and query.
   Vectors from different models live in different spaces and are incomparable.

4. INDEX & STORE
   ──────────────
   Store vectors + metadata in a vector database:
   - Build HNSW (or IVF) index over the vectors
   - Store chunk text and metadata alongside vectors
   - Index metadata fields for filtered search (e.g., "search only HR documents")

5. EMBED QUERY
   ────────────
   At query time, embed the user's question with the same model.
   Single embedding call — fast (< 50 ms).

6. RETRIEVE
   ────────
   Find the top-K most similar chunks:
   - Vector search: cosine similarity against the HNSW index
   - Optional: BM25 keyword search + RRF fusion (hybrid search)
   - Optional: metadata filtering (date range, document type, access control)
   - Typical K: 5-20 chunks

7. RERANK (optional but recommended)
   ──────────────────────────────────
   Reorder retrieved chunks using a more expensive model:
   - Cross-encoder: takes (query, chunk) pairs, outputs relevance score
     More accurate than bi-encoder similarity but O(K) forward passes
   - LLM-based: ask an LLM "Is this chunk relevant to the query?"
   - Reranking the top-50 from retrieval to select top-5 significantly improves quality

   Why not just use the reranker for initial retrieval?
   It's too slow: cross-encoder on 1M chunks = 1M forward passes.
   Bi-encoder (embedding) + HNSW narrows to K candidates cheaply.

8. AUGMENT PROMPT
   ──────────────
   Inject retrieved chunks into the LLM prompt:

   System: "Answer the user's question based on the following context."
   Context:
     [Chunk 1: "PostgreSQL uses MVCC..." — source: db_internals.pdf, p.42]
     [Chunk 2: "Row versioning allows..." — source: transactions.md]
     [Chunk 3: ...]
   User: "How does PostgreSQL handle concurrent reads and writes?"

   Context window budget: model context (e.g., 128K) minus system prompt minus
   conversation history minus expected response length = available for retrieved chunks.

9. GENERATE & CITE
   ────────────────
   LLM generates an answer grounded in the retrieved context.
   For citation: instruct the model to reference source documents by name/number.
   Verify: check that cited sources actually support the claims (faithfulness eval).
```

### Reranking: The Second-Stage Filter

```
Reranking — Why It Matters:

  Bi-encoder (embedding) retrieval is fast but imprecise:
  - Query and chunk are embedded INDEPENDENTLY
  - Similarity is computed via a single dot product
  - The model can't "see" the query and chunk together

  Cross-encoder reranking is slow but precise:
  - Query and chunk are processed TOGETHER as a single input
  - The model attends across both, understanding their relationship
  - Much better at judging relevance

  The two-stage approach gives you the best of both:
  Stage 1: Bi-encoder retrieves top-50 candidates (fast, broad)
  Stage 2: Cross-encoder reranks top-50 → selects top-5 (slow, precise)

  Popular rerankers:
  - Cohere Rerank: commercial API, easy to integrate
  - BGE-reranker-v2: open source, strong performance
  - ColBERT: late-interaction model (middle ground between bi/cross-encoder)
  - LLM-based: use an LLM to score relevance (expensive but flexible)

  Impact: reranking typically improves recall@5 by 10-20% over retrieval alone.
  At the cost of ~100-500ms latency for reranking 50 candidates.
```

## Production Reality

### pgvector: When You Don't Need a Dedicated Vector DB

**For many production RAG systems, pgvector is the right choice.** pgvector is a PostgreSQL extension that adds vector column types, distance operators, and HNSW/IVF indexes. If you already run PostgreSQL (and most companies do), pgvector means:

- **No new infrastructure**: vectors live alongside your relational data. JOINs between vectors and metadata are native SQL queries. Access control uses your existing row-level security policies.
- **Transactional guarantees**: vector updates are part of PostgreSQL transactions. If a document update fails, the embedding update rolls back too. No consistency gap between your metadata and your vectors.
- **Operational simplicity**: one database to back up, monitor, and scale. Your existing PgBouncer connection pooling, read replicas, and failover all work with vectors.
- **Sufficient performance**: pgvector with HNSW handles ~1M vectors at sub-10ms query latency on a single instance. With read replicas, you can scale to thousands of QPS.

**When pgvector isn't enough:**
- **Scale**: beyond ~10M vectors, pgvector's HNSW index becomes memory-constrained and index build times grow. Dedicated vector DBs like Milvus and Qdrant are designed for billions of vectors with disk-backed indexes.
- **Query speed at scale**: if you need <5ms p99 at 10K QPS across 100M+ vectors, dedicated systems with purpose-built indexes and sharding win.
- **Advanced features**: some dedicated vector DBs offer automatic embedding (send text, get vectors), built-in reranking, multi-vector search, and managed embedding model hosting.

This decision parallels the TSDB guidance: don't reach for InfluxDB when PostgreSQL with TimescaleDB handles your time-series workload. Don't reach for Pinecone when pgvector handles your vector workload.

### Production RAG Challenges

Real production RAG systems face challenges that tutorials and demos don't show:

**Stale Embeddings**: Source documents change. When someone edits a Confluence page, the old embedding is now stale. Options:
- Re-embed on every edit (expensive, but simple)
- Batch re-embedding on a schedule (stale window, but cheaper)
- Track document hashes and re-embed only changed chunks
- This is a CDC (change data capture) problem — connect to Module 04.06 Stream Processing

**Access Control**: User A shouldn't see search results from documents they don't have access to. This requires:
- Storing access control tags as metadata on each chunk
- Filtering at query time: `WHERE user_id IN (allowed_users) OR group IN (user_groups)`
- Pre-filtering (filter before vector search) vs post-filtering (filter after)
- Pre-filtering is safer but harder to implement efficiently in vector indexes
- pgvector makes this easy: `WHERE` clause on the same table

**Context Window Management**: You retrieved 20 chunks, but you can only fit 10 in the context window. Which 10?
- Relevance-based: top-10 by reranker score
- Diversity-based: cluster retrieved chunks and pick one per cluster (avoid redundancy)
- Source-based: ensure representation across different source documents
- Recency-based: prefer more recent documents for time-sensitive queries

**Evaluation**: How do you measure if your RAG system is actually good?
- **Retrieval quality**: does the correct chunk appear in top-K? (Recall@K, MRR)
- **Generation quality**: is the answer correct? (LLM-as-judge, human eval)
- **Faithfulness**: does the answer actually follow the retrieved context? (not hallucinated)
- **Relevance**: are the retrieved chunks actually relevant to the query?
- Build evaluation datasets: (question, expected_answer, source_document) triples
- The RAGAS framework provides automated metrics for all of these

**Chunking Failures at Scale**: With millions of documents from different sources, no single chunking strategy works everywhere. A PDF with tables needs different treatment than a Markdown file. A legal document needs different chunk sizes than a FAQ page. Production systems often run multiple chunking strategies based on document type.

### Glean, Notion AI, and Enterprise RAG

Enterprise search products like **Glean** (enterprise search across all SaaS tools), **Notion AI** (search across Notion workspace), and **Confluence AI** demonstrate production RAG at scale:

- **Glean** indexes documents across Google Workspace, Slack, Confluence, Jira, GitHub, and dozens more. Their system maintains per-user access control by syncing permissions from each source system. Embedding freshness is maintained through webhooks and polling from each integration. At their scale (~100M+ documents for large enterprises), they use a custom distributed vector index, not pgvector.

- **Notion AI** has a simpler indexing problem (one data source — Notion blocks) but a harder structural one: Notion's block-based document model means chunks must respect block boundaries and hierarchical structure. Their retrieval must handle cross-page references, linked databases, and block-level permissions.

- **Perplexity** combines web-scale RAG with real-time search: their system embeds and indexes web pages in near-real-time, combines BM25 and dense retrieval, and uses citation-grounded generation. The freshness requirement (embedding new web content within minutes) drives a streaming ingestion architecture.

### The Vector DB Landscape

```
Vector Database Comparison (2025):

  ┌──────────────┬────────────┬─────────────────────────────────────────────┐
  │ Database     │ Type       │ Key Characteristics                         │
  ├──────────────┼────────────┼─────────────────────────────────────────────┤
  │ pgvector     │ Extension  │ PostgreSQL extension. HNSW + IVF indexes.   │
  │              │ (Postgres) │ Best when: you already run PG, <10M vectors,│
  │              │            │ need JOINs with relational data, want one DB│
  ├──────────────┼────────────┼─────────────────────────────────────────────┤
  │ Pinecone     │ Managed    │ Fully managed, serverless option. Simple    │
  │              │ (cloud)    │ API. Best when: you want zero ops, moderate │
  │              │            │ scale. Con: vendor lock-in, cost at scale.  │
  ├──────────────┼────────────┼─────────────────────────────────────────────┤
  │ Weaviate     │ Open source│ Rich feature set: hybrid search, built-in  │
  │              │ (Go)       │ vectorizers, multi-tenancy. Best when: need │
  │              │            │ built-in ML model integration. Con: complex.│
  ├──────────────┼────────────┼─────────────────────────────────────────────┤
  │ Qdrant       │ Open source│ Written in Rust. Fast, low memory overhead. │
  │              │ (Rust)     │ Good filtering. Best when: need performance │
  │              │            │ with metadata filtering. Con: smaller ecosystem│
  ├──────────────┼────────────┼─────────────────────────────────────────────┤
  │ Milvus       │ Open source│ Designed for billion-scale. Distributed     │
  │              │ (Go/C++)   │ architecture. Best when: massive scale. Con:│
  │              │            │ complex to operate, heavy infrastructure.   │
  ├──────────────┼────────────┼─────────────────────────────────────────────┤
  │ Chroma       │ Open source│ Lightweight, Python-native. SQLite backend. │
  │              │ (Python)   │ Best when: prototyping, local development.  │
  │              │            │ Con: not production-ready at scale.         │
  ├──────────────┼────────────┼─────────────────────────────────────────────┤
  │ Elasticsearch│ Extension  │ 8.x added dense vector search (HNSW) +     │
  │ (kNN)        │ (Java)     │ native hybrid search with BM25. Best when: │
  │              │            │ already using ES for search. Con: heavy.    │
  └──────────────┴────────────┴─────────────────────────────────────────────┘

  Decision framework:
  ┌─────────────────────────────────────────────────────────────────────┐
  │ Already running PostgreSQL?                                        │
  │   └── Vectors < 10M? → pgvector (simplest, lowest operational cost)│
  │   └── Vectors > 10M? → Consider Qdrant or Milvus                  │
  │                                                                    │
  │ Already running Elasticsearch?                                     │
  │   └── Use ES kNN search (native hybrid with BM25)                 │
  │                                                                    │
  │ Starting fresh, need managed service?                              │
  │   └── Pinecone (simplest) or Weaviate Cloud                       │
  │                                                                    │
  │ Need billion-scale, can operate infrastructure?                    │
  │   └── Milvus (distributed) or Qdrant (simpler)                    │
  │                                                                    │
  │ Prototyping / local development?                                   │
  │   └── Chroma (in-process Python)                                  │
  └─────────────────────────────────────────────────────────────────────┘
```

### RAG vs Fine-Tuning vs Long Context

RAG is not the only way to give an LLM access to external knowledge. Understanding when to use each approach is a staff-level design decision:

```
When to Use RAG vs Alternatives:

  ┌───────────────┬─────────────────────────┬───────────────────────────┐
  │ Approach      │ Best For                │ Limitations               │
  ├───────────────┼─────────────────────────┼───────────────────────────┤
  │ RAG           │ Large, changing knowledge│ Retrieval quality limits  │
  │               │ bases. Access control.   │ answer quality. Added     │
  │               │ Citability. Fresh data.  │ latency. Complex pipeline.│
  ├───────────────┼─────────────────────────┼───────────────────────────┤
  │ Fine-tuning   │ Teaching model new style │ Expensive ($$$). Doesn't  │
  │               │ or behavior. Domain      │ work well for facts       │
  │               │ adaptation. Format ctrl. │ (hallucination risk).     │
  ├───────────────┼─────────────────────────┼───────────────────────────┤
  │ Long context  │ Small knowledge bases    │ Cost scales with context  │
  │ (stuff all    │ that fit in context.     │ length. "Lost in the     │
  │  docs in)     │ When retrieval precision │ middle" problem — model   │
  │               │ matters less than having │ ignores middle context.   │
  │               │ complete context.        │ Can't scale to millions   │
  │               │                         │ of documents.             │
  ├───────────────┼─────────────────────────┼───────────────────────────┤
  │ RAG +         │ Domain-adapted model     │ Highest cost and          │
  │ fine-tuning   │ with current knowledge.  │ complexity. Worth it for  │
  │               │ Best quality for         │ high-value applications.  │
  │               │ specialized domains.     │                           │
  └───────────────┴─────────────────────────┴───────────────────────────┘

  The trend: as context windows grow (GPT-4o: 128K, Claude: 200K, Gemini: 2M),
  long-context "stuffing" becomes viable for smaller knowledge bases. But RAG
  still wins when:
  - Knowledge base > context window (millions of documents)
  - You need access control (not every user should see every document)
  - You need citations (point to exact source)
  - You need freshness (documents change frequently)
  - Cost matters (long context is expensive per query)
```

## Complexity / Performance Summary

### Index Build Time

| Algorithm | 1M vectors (768 dims) | 10M vectors | 100M vectors |
|-----------|----------------------|-------------|--------------|
| Brute force (flat) | None (no index) | None | None |
| HNSW (M=16, ef=200) | ~5-15 min | ~1-3 hours | ~10-30 hours |
| IVF (nlist=1024) | ~2-5 min | ~20-60 min | ~3-10 hours |
| LSH (L=10, K=12) | ~1-3 min | ~10-30 min | ~1-5 hours |

### Query Latency

| Algorithm | 1M vectors | 10M vectors | 100M vectors | Recall@10 |
|-----------|-----------|-------------|--------------|-----------|
| Brute force | ~50-200 ms | ~500 ms-2s | Infeasible | 100% |
| HNSW (ef=64) | ~1-3 ms | ~3-8 ms | ~10-30 ms | 95-99% |
| IVF (nprobe=10) | ~2-5 ms | ~5-15 ms | ~15-50 ms | 90-96% |
| LSH | ~1-3 ms | ~2-5 ms | ~5-15 ms | 80-92% |

### Memory Usage

| Algorithm | 1M vectors (768 dims, FP32) | Notes |
|-----------|---------------------------|-------|
| Raw vectors only | ~3 GB | Vectors alone |
| HNSW (M=16) | ~4.5-5 GB | Vectors + graph edges |
| IVF (nlist=1024) | ~3.1 GB | Vectors + centroids |
| IVF-PQ (64 subquantizers) | ~0.5 GB | Compressed vectors |

### RAG Pipeline Latency Budget

| Stage | Typical Latency | Notes |
|-------|----------------|-------|
| Query embedding | 20-50 ms | Single embedding API call |
| Vector search (HNSW, 1M) | 1-5 ms | Depends on index size, ef_search |
| BM25 keyword search | 5-20 ms | If hybrid search enabled |
| Fusion (RRF) | <1 ms | Simple rank computation |
| Reranking (cross-encoder, top-50) | 100-300 ms | Optional but impactful |
| LLM generation (TTFT) | 200-1000 ms | Depends on model and prompt size |
| **Total (without reranking)** | **~250-1100 ms** | |
| **Total (with reranking)** | **~350-1400 ms** | |

## Connections to Other Modules

- **[[../../part_1_foundations/03_databases/02_indexing/indexing|Module 03 — Indexing]]**: HNSW and IVF are index structures, just like B-trees and LSM trees. The same trade-offs apply: index build time vs query speed, memory vs disk, exact vs approximate. B-trees give you O(log n) exact search over ordered keys; HNSW gives you O(log n) approximate search over high-dimensional vectors. Understanding how B-tree page splits and LSM compaction work helps you reason about HNSW graph construction and IVF cluster rebalancing.

- **[[../../part_1_foundations/03_databases/01_storage_engines/storage_engines|Module 03 — Storage Engines]]**: Vector databases face the same storage engine decisions as traditional databases. Qdrant uses a custom storage engine optimized for vectors. Milvus uses a log-structured architecture for write-heavy embedding ingestion. pgvector inherits PostgreSQL's heap storage and MVCC — which means vector index entries can bloat just like B-tree index entries (dead tuples from updates require VACUUM).

- **[[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Module 04 — Stream Processing]]**: Keeping embeddings fresh when source documents change is a CDC (Change Data Capture) problem. Connect a Debezium-style CDC pipeline to your document store, stream changes through a chunking/embedding pipeline, and update the vector index. This is stream processing applied to the RAG ingestion pipeline.

- **[[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Module 04 — Partitioning]]**: At billion-scale, vector indexes must be sharded across multiple machines. IVF naturally partitions by cluster (assign clusters to shards). HNSW is harder to partition (graph edges can cross shard boundaries). The same rebalancing challenges from Module 04.03 apply when adding new shards to a distributed vector index.

- **[[../03_inference_serving/inference_serving|03. Inference Serving]]**: The LLM generation step in RAG is inference serving. Understanding KV-cache, batching, and cost modeling from Module 05.03 helps you reason about the cost of RAG at scale: every RAG query generates an LLM inference call with a potentially long prompt (system + retrieved chunks + query). Prompt caching (prefix KV-cache reuse) is especially valuable for RAG because the system prompt is shared across queries.

- **[[../05_agentic_architecture/agentic_architecture|05. Agentic Architecture]]**: RAG is the simplest tool-using pattern — "search a knowledge base." Agent memory (long-term retrieval) IS a RAG pipeline. Agentic architectures generalize RAG from "retrieve once, generate once" to "retrieve multiple times, reason across retrievals, decide when to stop retrieving." Understanding RAG is a prerequisite for reasoning about agent architectures.

- **systems-forge Module 34 (HNSW)**: The HNSW data structure implementation — layer assignment probability (geometric distribution), graph construction algorithm (greedy insertion with neighbor selection heuristic), and the proof that small-world properties enable O(log n) search — is covered in the companion DS&A repository. This module focuses on how HNSW is used in production vector databases; systems-forge covers the data structure itself.

- **[[../../part_3_building_blocks/07_building_blocks/07_search_systems.md|Building Blocks: Search Systems]]**: RAG's hybrid search (dense + sparse) is an evolution of traditional search systems. BM25 and inverted indexes from Module 07.07 form the sparse component. Understanding Elasticsearch architecture helps you reason about hybrid search implementation. Elasticsearch 8.x's native kNN search demonstrates the convergence of traditional search and vector search.

- **[[../../part_4_design_practice/08_high_level_design/08_rag_enterprise_search.md|Design: RAG Enterprise Search]]**: This module provides all the building blocks for the enterprise RAG search design exercise. That exercise asks you to design a system like Glean — with multi-source document ingestion, per-user access control, embedding freshness, and hybrid search at enterprise scale.

## Deep-Dive Questions

### 1. "HNSW achieves O(log n) approximate nearest neighbor search. Explain how the multi-layer graph structure enables this. What happens to search quality as the dataset grows from 1M to 100M to 1B vectors? What are the memory implications?"

**A strong answer touches on:**
- The hierarchical layers act like skip list levels: upper layers have fewer nodes with long-range edges for coarse navigation, lower layers have all nodes with short-range edges for fine refinement. Search starts at the top and descends — each layer halves the search space, giving O(log n) hops.
- As dataset grows: index build time grows superlinearly (each insertion does O(log n) graph updates × M neighbors), memory grows linearly (~1.5× raw vector data for graph edges), query latency grows logarithmically (more layers). At 1B vectors with 768 dims in FP32: ~4.5 TB for vectors + graph. This doesn't fit in memory on a single machine — you need sharding.
- Quality: with fixed parameters, recall@10 can degrade slightly at very large scale because the greedy search has more opportunities to get trapped in local optima. Increasing ef_search maintains recall but increases latency. The practical limit for single-node HNSW is ~50-100M vectors.

### 2. "You're building a RAG system for an enterprise with 10M documents across Confluence, Google Drive, and Slack. A user asks a question and expects an answer in <2 seconds with citations. Walk through the architecture, focusing on the trade-offs at each stage."

**A strong answer touches on:**
- Ingestion: CDC connectors to each source, per-source parsers, unified chunking pipeline, embedding in batch, HNSW index. Must sync permissions from each source for access control.
- Chunking trade-off: smaller chunks (256 tokens) give precise retrieval but may lack context. Larger chunks (1024) provide context but dilute embedding relevance. Parent-child chunking (embed small chunks, retrieve parent document sections) is a production pattern.
- The 2-second budget: ~50ms embedding + ~5ms vector search + ~300ms reranking + ~1000ms LLM generation = ~1.35s leaves margin. If reranking pushes over budget, skip it or use a faster reranker. LLM generation dominates — shorter retrieved context = faster generation.
- Access control: pre-filter on user's permitted documents before vector search (safer but may reduce result pool) vs post-filter (faster search but may return too few results after filtering). Pre-filter requires metadata indexes that support efficient filtering alongside vector search.
- Citation: embed source document ID and chunk position in metadata, instruct the LLM to cite by reference number, post-process to verify cited chunks actually support the claims.

### 3. "Compare pgvector with a dedicated vector database like Qdrant or Pinecone. Under what conditions would you choose each? What are the operational implications of adding pgvector to an existing PostgreSQL deployment?"

**A strong answer touches on:**
- pgvector advantages: zero new infrastructure, relational JOINs with vectors, PostgreSQL's ACID guarantees, existing backup/replication/monitoring, row-level security for access control. For <10M vectors at moderate QPS, it's the simplest and cheapest option.
- pgvector operational implications: HNSW index build consumes significant CPU and memory (may impact other queries during build), index takes additional disk space (~1.5× vector data), VACUUM must handle vector index entries (potential bloat), and connection pooling considerations if embedding generation is done in-process.
- Dedicated DB advantages: designed for billion-scale (sharding, distributed indexing), sub-millisecond queries at high QPS, built-in embedding model integration, managed offerings reduce operational burden.
- Decision heuristic: start with pgvector. Migrate to a dedicated vector DB when you hit one of: (1) >10M vectors and growing, (2) need <5ms p99 at >1K QPS, (3) the index build time disrupts your PostgreSQL workload, (4) you need features like automatic embedding or built-in reranking.

### 4. "Hybrid search combines dense vector retrieval with sparse BM25 keyword search. Why does this improve retrieval quality? How would you implement it in a system using pgvector? What about using Elasticsearch?"

**A strong answer touches on:**
- Dense search excels at semantic similarity (paraphrasing, synonyms) but can miss exact keyword matches, especially for rare terms, acronyms, or domain-specific jargon. Sparse BM25 excels at exact matching but misses semantic similarity. Hybrid catches both failure modes.
- pgvector implementation: store vectors in a vector column with HNSW index, store text in a tsvector column with GIN index. Run both searches in SQL, combine with RRF in application code. Single database, single query plan. Downside: tsvector is PostgreSQL's built-in full-text search, which is less feature-rich than Elasticsearch's BM25.
- Elasticsearch implementation: use ES 8.x kNN search for dense vectors alongside native BM25 for sparse search. ES supports reciprocal rank fusion natively. Advantage: battle-tested BM25 with analyzers, stemmers, and language support. Disadvantage: running Elasticsearch is operationally heavy.
- RRF vs learned fusion: RRF is simple and parameter-free. Learned fusion (train a model to weight dense vs sparse scores) can be better but requires labeled data. Start with RRF, move to learned fusion if you have evaluation data.

### 5. "Explain the chunking-embedding-retrieval quality loop. How does chunk size affect embedding quality, and how does embedding quality affect retrieval, and how does retrieval quality affect generation? How would you tune this for a codebase search application vs a legal document search application?"

**A strong answer touches on:**
- The quality loop: smaller chunks → more focused embeddings → better precision but less context per retrieval → may need more chunks in prompt → larger prompt → higher LLM cost and potential "lost in the middle" degradation. Larger chunks → diluted embeddings → worse precision but better context → fewer chunks needed → smaller prompt but wrong chunks are more costly (irrelevant context confuses the LLM).
- Codebase search: structure-aware chunking at function/class boundaries. Code has natural boundaries (function definitions, class definitions) that should never be split. Include docstrings and signatures in the chunk. Embedding models trained on code (Voyage Code, CodeBERT) significantly outperform general-purpose embeddings. Chunk size: the whole function (variable, but typically 100-500 tokens).
- Legal document search: larger chunks (512-1024 tokens) because legal reasoning often depends on surrounding clauses and definitions. Section-aware chunking that respects article/clause boundaries. Keyword search is critical (legal documents use precise terminology). Consider hierarchical retrieval: first retrieve the relevant section, then the relevant paragraph within it.

### 6. "Your RAG system works well on your test set but performs poorly in production. Users report that the system 'doesn't find relevant documents' even though you know they exist in the knowledge base. What are the possible causes, and how would you debug this?"

**A strong answer touches on:**
- Retrieval failure modes: (1) chunking split the relevant information across two chunks and neither chunk alone is a good match; (2) the embedding model doesn't understand the user's domain terminology; (3) the query is phrased very differently from how the information appears in the documents (vocabulary mismatch); (4) access control filtering removes relevant results; (5) the index is stale (document was updated but not re-embedded).
- Debugging approach: log the retrieved chunks for failing queries. Compute similarity scores to the correct chunk manually. If the correct chunk exists but scores low, the embedding model is the problem. If the correct chunk doesn't exist at all, check if the document was indexed and chunked correctly. If the correct chunk scores high but wasn't in top-K, the index parameters (ef_search) may be too low.
- Mitigations: query expansion (rephrase the query, search multiple times), hypothetical document embedding (HyDE — ask the LLM to generate a hypothetical answer, then embed that instead of the query), hybrid search (add BM25 for exact term matching), metadata filtering to narrow the search space, and better chunking with overlap.

## Textbook References

### Primary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann
  - Chapter 3: Storage and Retrieval (index structures, LSM trees, B-trees — foundational for understanding vector indexes as another index type)
  - Chapter 6: Partitioning (relevant when sharding vector indexes at scale)
  - Chapter 10: Batch Processing (relevant for batch embedding pipelines)

- **Introduction to Information Retrieval** — Manning, Raghavan, Schütze (Cambridge University Press)
  - Chapter 6: Scoring, Term Weighting, and the Vector Space Model (TF-IDF, BM25 — the sparse search component)
  - Chapter 14: Vector Space Classification (foundations of similarity search)

### Key Papers
- **"Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks"** — Lewis et al. (Meta, 2020). The original RAG paper. Introduced the retrieve-then-generate paradigm.
- **"Efficient and Robust Approximate Nearest Neighbor Search Using Hierarchical Navigable Small World Graphs"** — Malkov and Yashunin (2018). The HNSW paper. Core algorithm behind most vector databases.
- **"Product Quantization for Nearest Neighbor Search"** — Jégou et al. (2011). PQ compression used in IVF-PQ indexes. Enables billion-scale search with compressed vectors.
- **"ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction over BERT"** — Khattab and Zaharia (2020). Late-interaction retrieval model that bridges bi-encoder and cross-encoder approaches.
- **"Lost in the Middle: How Language Models Use Long Contexts"** — Liu et al. (2023). Shows LLMs perform worse on information in the middle of long contexts — directly relevant to RAG prompt construction.
- **"Precise Zero-Shot Dense Retrieval without Relevance Labels"** — Gao et al. (2023). HyDE — Hypothetical Document Embeddings for improved zero-shot retrieval.

### Recommended Blog Posts
- **Pinecone Learning Center** — "Retrieval Augmented Generation" (comprehensive RAG pipeline architecture)
- **LangChain Documentation** — "Chunking Strategies" (practical guide to chunking implementations)
- **pgvector GitHub** — Performance benchmarks and HNSW tuning guide
- **Weaviate Blog** — "Hybrid Search Explained" (dense + sparse fusion strategies)
- **Anthropic Cookbook** — "Contextual Retrieval" (using context to improve chunk embeddings)
- **Jerry Liu (LlamaIndex)** — "Building Production RAG" (production challenges and solutions)

## Exercises

### [`rag_pipeline.py`](exercises/rag_pipeline.py)
Build a simplified RAG pipeline. Given a corpus of text documents, implement: chunking (fixed-size with overlap), embedding (simulated with a deterministic hash-based pseudo-embedding), indexing (brute-force cosine similarity), retrieval (top-K), and evaluation against known question-answer pairs. Measure whether the correct source document chunk appears in the top-K results (Recall@K).

**System design connection**: "This is the architecture behind enterprise search products like Glean, Notion AI, and every company adding 'AI search' to their product. The chunking, embedding, indexing, and retrieval pipeline you build here — with its precision/recall trade-offs, chunk size tuning, and evaluation methodology — is exactly what production RAG teams build, debug, and optimize. The only differences at scale are the embedding model (real transformer vs our hash-based simulation), the index algorithm (HNSW vs our brute-force), and the infrastructure (distributed vector DB vs our in-memory list)."
