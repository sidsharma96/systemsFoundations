# Design: RAG Pipeline for Enterprise Search

## Brief

Design an enterprise search system powered by Retrieval-Augmented Generation. Employees across a 50,000-person company search a unified knowledge base — Google Docs, Confluence, Slack messages, GitHub repos, Notion pages, JIRA tickets — and receive AI-generated answers grounded in company documents. The system must respect document-level access control (users only see results from documents they have permission to view) and keep the index fresh as source documents change.

## Before You Begin

Spend 5 minutes thinking about:
- What's the difference between keyword search (BM25) and semantic search (vector embeddings)? When does each fail?
- How do you chunk a long document for embedding? What happens if a chunk boundary splits a critical paragraph?
- How do you enforce access control in a search system? Can you filter at retrieval time, or must you filter before indexing?
- What happens when a source document is updated? How do you keep embeddings fresh?
- What's the latency budget? If the LLM generation takes 1-3 seconds, how much time is left for retrieval?

## Requirements

### Functional Requirements
1. Unified search across 10+ data sources (Google Docs, Confluence, Slack, GitHub, Notion, JIRA, SharePoint, email)
2. Hybrid search: combine semantic (vector) search with keyword (BM25) search
3. AI-generated answers with citations pointing to source documents and specific passages
4. Document-level access control: users only retrieve documents they have permission to view
5. Near-real-time indexing: document changes reflected in search within 5 minutes
6. Search filters: by source, date range, author, document type
7. Conversational follow-ups: refine a search within the context of previous queries

### Non-Functional Requirements
- **Latency**: End-to-end (query to answer) in <3 seconds (p95); retrieval alone in <200ms
- **Relevance**: Top-5 retrieved chunks contain the correct answer for >85% of answerable queries
- **Availability**: 99.9% uptime
- **Freshness**: Document updates reflected in <5 minutes; new documents indexed within 15 minutes
- **Scale**: Support 50,000 users, 50M documents, 500M chunks

### Out of Scope
- Building the LLM itself (we use an inference API — either external or the platform from Exercise 07)
- Source connector development (assume connectors exist that provide documents + metadata + permissions)
- Analytics dashboard (search quality metrics, usage stats)
- Document summarization (separate feature, not search)

## Scale Parameters

- **Total documents**: ~50M across all sources
- **Total chunks** (after chunking): ~500M
- **Embedding dimensions**: 768-1536 (model dependent)
- **Vector index size**: ~500M vectors × 768 dims × 4 bytes = ~1.5TB raw
- **Document updates per day**: ~2M (edits, new documents, deletions)
- **Search queries per day**: ~500K
- **Peak queries per second**: ~50 QPS
- **Average query latency budget**: retrieval <200ms, reranking <300ms, LLM generation <2s
- **Users**: ~50K employees, ~10K DAU for search

## Design Sections

### 1. Document Ingestion and Chunking Pipeline

Think about: Documents arrive from diverse sources in diverse formats — HTML, Markdown, PDF, Slack messages, code files. They must be parsed, chunked, embedded, and indexed. How do you build this pipeline?

Consider:
- Source connectors: polling vs. webhook-based change detection per source
- Document parsing: extracting clean text from HTML, PDF, DOCX, code files
- Chunking strategy: fixed-size (simple but breaks context), recursive splitting (respects paragraph/section boundaries), semantic chunking (group by meaning), structure-aware (use headers and sections)
- Chunk overlap: overlapping chunks (e.g., 20% overlap) prevent information loss at boundaries
- Chunk metadata: source document ID, section title, page number, author, creation date, permissions
- Hierarchical chunking: embed small chunks for precision, retrieve parent sections for context

**Interviewer follow-up**: "A Confluence page is 15,000 words with 20 sections, tables, and embedded images. Walk me through how you chunk this. How do you handle the tables — do you embed them as text, as structured data, or skip them?"

**Interviewer follow-up**: "You chose 512-token chunks with 20% overlap. A critical piece of information spans tokens 500-520, split across two chunks. Both chunks contain partial context. How does this affect retrieval quality? What's your mitigation?"

### 2. Embedding Pipeline and Vector Index

Think about: Every chunk must be converted to a vector embedding and indexed for fast similarity search. With 500M chunks, the embedding pipeline must be efficient and the vector index must be scalable.

Consider:
- Embedding model selection: OpenAI `text-embedding-3-large` (3072 dims, API cost), Cohere `embed-v3`, or self-hosted open-source (e.g., `bge-large`, 1024 dims)
- Embedding throughput: processing 500M chunks initially + 2M updates/day
- Vector index algorithm: HNSW (fast queries, high memory), IVF (lower memory, slightly slower), IVF-PQ (compressed, lowest memory)
- Vector database choice: pgvector (simple, <10M vectors), Qdrant/Weaviate (10M-1B), Milvus (1B+)
- Index partitioning: by tenant? by source? by document type?
- Re-embedding on model upgrade: when you switch embedding models, all 500M chunks need re-embedding

**Interviewer follow-up**: "You're using HNSW with 500M vectors at 768 dimensions. The index requires ~1.5TB of memory (raw vectors) plus ~2.5TB for the HNSW graph structure. How do you deploy this? Single machine with 4TB RAM? Distributed across nodes? What are the query latency implications of distribution?"

**Interviewer follow-up**: "You want to upgrade your embedding model from v1 to v2. The new model produces better embeddings but is incompatible with v1. You can't re-embed 500M chunks instantly. How do you migrate without downtime or degraded search quality?"

### 3. Hybrid Search and Retrieval

Think about: Pure vector search misses exact keyword matches ("error code ERR-4032"). Pure keyword search misses semantic meaning ("how do we handle customer refunds" won't match a document titled "Return Policy"). How do you combine both?

Consider:
- BM25 keyword search on the original text (using Elasticsearch or equivalent)
- Vector similarity search on the embeddings
- Fusion strategy: Reciprocal Rank Fusion (RRF) to merge two ranked lists, or learned fusion
- Query preprocessing: expand the query with synonyms, handle typos, extract entities
- Two-phase retrieval: broad retrieval (top 100 from hybrid search) → reranking (cross-encoder model scores each chunk against the query, return top 10)

**Interviewer follow-up**: "Your hybrid search returns 100 candidates from BM25 and 100 from vector search. After RRF fusion, you have 150 unique chunks (50 overlap). You send all 150 to a cross-encoder reranker. The reranker takes 2ms per chunk — that's 300ms total. Is this acceptable? What if the reranker takes 5ms per chunk?"

**Interviewer follow-up**: "A user searches for 'Q3 OKRs'. BM25 returns exact matches but from last year's documents (high keyword relevance, wrong time). Vector search returns this quarter's strategy documents (semantically relevant, no exact keyword match). How does your fusion handle this?"

### 4. Access Control at Retrieval Time

Think about: This is the hardest unsolved problem in enterprise RAG. Users must only see documents they have permission to view. But permissions are complex (role-based, group-based, individual sharing, inherited from parent folders) and change frequently.

Consider:
- Pre-filtering: store permission metadata with each chunk, filter before retrieval
- Post-filtering: retrieve broadly, then filter results by permission (risk: you might filter out all top results)
- Permission sync: how do you keep permission metadata current when source system permissions change?
- Permission models vary per source: Google Docs uses sharing links; Confluence uses space/page permissions; Slack uses channel membership
- Performance: adding a permission filter to a vector search query changes the query plan

**Interviewer follow-up**: "You're using pre-filtering: each chunk has an ACL (access control list) stored as metadata, and the vector query includes a filter `user_id IN chunk.acl`. But ACLs can have 1,000+ entries (entire departments). How do you make this filter efficient at query time across 500M chunks?"

**Interviewer follow-up**: "An admin changes permissions on a Confluence space containing 10,000 pages. All chunks from those pages need their ACL metadata updated. How quickly does this propagate? What happens if a user searches during the propagation window — could they see documents they shouldn't?"

### 5. Answer Generation and Citation

Think about: After retrieval, you send the top-K chunks to an LLM with the user's query and ask it to generate an answer grounded in the retrieved context. How do you ensure accuracy and attribution?

Consider:
- Prompt construction: system prompt + retrieved chunks (with source metadata) + user query + instruction to cite sources
- Context window budget: how many chunks do you include? (More chunks = more context but higher cost and latency)
- Citation format: inline citations linking to source documents and specific passages
- Hallucination mitigation: instruct the model to say "I don't know" when the retrieved context doesn't contain the answer
- Streaming: stream the answer token-by-token for perceived latency reduction
- Conversational context: for follow-up questions, include the previous query and answer in the prompt

**Interviewer follow-up**: "You retrieve 10 chunks, each ~500 tokens, plus the user's query (50 tokens) and system prompt (200 tokens). Total input: ~5,250 tokens. The LLM generates ~500 tokens of answer. At $15/million input tokens and $60/million output tokens, what's the cost per query? At 500K queries/day, what's the daily LLM cost?"

**Interviewer follow-up**: "The LLM generates an answer that cites Document A, but the actual information came from Document B (the LLM attributed incorrectly). How do you detect and prevent misattribution?"

### 6. Freshness and Incremental Indexing

Think about: Documents change constantly — edits, new documents, deletions, permission changes. The search index must stay fresh without re-indexing everything.

Consider:
- Change detection: per-source connectors detect updates (webhooks, polling, change feeds)
- Incremental processing: re-chunk and re-embed only changed documents
- Stale chunk cleanup: when a document is edited, old chunks must be replaced, not duplicated
- Deletion handling: when a document is deleted, all its chunks must be removed from the vector index
- Consistency: a partial update (some chunks re-embedded, others stale) can return contradictory results

**Interviewer follow-up**: "A user edits a Google Doc, adding a new section. Your webhook fires, you re-chunk the document, re-embed the new chunks, and update the vector index. But the document now has 12 chunks instead of 10. How do you atomically swap old chunks for new ones without a window where the document has 0 chunks (stale deletion) or 22 chunks (duplicates)?"

**Interviewer follow-up**: "Your webhook-based change detection works for Google Docs and Slack, but Confluence only supports polling. You poll every 60 seconds, but during a major incident, 500 Confluence pages are updated simultaneously. Your embedding pipeline can process 50 documents/minute. How do you handle this backlog without breaching the 5-minute freshness SLA? What's your prioritization strategy when the queue backs up?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Chunk size: small vs. large** — Small chunks (256 tokens) enable precise retrieval (the returned text is tightly relevant) but lose context (the chunk might not contain enough information to answer the question). Large chunks (1024 tokens) preserve context but reduce retrieval precision (the relevant sentence is buried in irrelevant text). The practical solution: embed small chunks for retrieval, but retrieve the parent section (larger context) for the LLM. This "small-to-big" pattern gets the best of both.

2. **Self-hosted embedding vs. API-based** — API-based (OpenAI, Cohere) is simpler to operate and produces high-quality embeddings but has per-token cost, rate limits, and sends company data to a third party. Self-hosted (bge-large, e5-large) eliminates data sovereignty concerns and per-query cost but requires GPU infrastructure and model management. For enterprise with sensitive data, self-hosted is often required.

3. **Pre-filtering vs. post-filtering for access control** — Pre-filtering (apply ACL as a query filter) guarantees users never see unauthorized results but can degrade retrieval quality (the vector index is searched over a restricted subset). Post-filtering (retrieve broadly, then filter) preserves retrieval quality but risks returning empty results if all top candidates are filtered out, and has a data leakage risk if the post-filter fails. Pre-filtering is the safer default.

4. **Dedicated vector database vs. pgvector** — pgvector is simple to operate (it's just PostgreSQL), supports JOINs with relational data (permissions, metadata), and handles ACL filtering natively with SQL. But it struggles beyond ~10-50M vectors and lacks features like dynamic index updates. Dedicated vector DBs (Qdrant, Milvus) scale to billions of vectors but add operational complexity and require a separate permission enforcement mechanism. At 500M chunks, a dedicated vector DB is likely necessary.

5. **Cross-encoder reranking vs. direct LLM reranking** — A cross-encoder reranker (~100M parameters) scores each chunk against the query with high accuracy at 2-5ms per chunk. Using the LLM itself to rerank (score each chunk's relevance in the prompt) is more accurate but costs 10-100x more in compute. The two-stage approach (cross-encoder reranking then LLM for generation) is the standard pattern.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Designs a chunking strategy that considers document structure (not just fixed-size splitting)
- [ ] Explains hybrid search (BM25 + vector) with a concrete fusion strategy (RRF or learned)
- [ ] Addresses access control as a first-class concern with a specific enforcement mechanism (pre-filter vs. post-filter)
- [ ] Discusses embedding model selection trade-offs (quality, cost, data sovereignty)
- [ ] Provides vector index sizing calculations and database choice reasoning
- [ ] Designs the answer generation prompt with citation requirements and hallucination mitigation
- [ ] Addresses freshness: incremental re-indexing, atomic chunk replacement, stale data handling
- [ ] Calculates the cost per query (embedding + retrieval + reranking + LLM generation)
- [ ] Handles the embedding model upgrade problem (migrating 500M vectors)
- [ ] Considers the "small-to-big" retrieval pattern (embed small, retrieve large context)

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Retrieval quality is the bottleneck, not LLM quality — "garbage in, garbage out" applies to RAG.** If the retrieval step returns irrelevant chunks, the best LLM in the world can't generate a correct answer. Teams consistently underinvest in retrieval quality (chunking strategy, embedding model selection, hybrid search, reranking) and overinvest in prompt engineering. The evaluation priority should be: retrieval recall@10 first (does the correct chunk appear in the top 10?), then answer quality. A retrieval recall@10 of 85%+ is the target — below that, the LLM doesn't have the information it needs.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems (relevance)]], [[../../part_2_modern_systems/05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|Vector Databases & RAG (retrieval quality)]], Scaling Reads

2. **The "small-to-big" chunking pattern — embed small chunks, retrieve parent context — is the most impactful RAG optimization.** Embed 256-token chunks for precise retrieval, but when a chunk matches, send the surrounding 1024-token parent section to the LLM. This decouples retrieval precision (small chunks match the query tightly) from generation context (the LLM needs enough surrounding text to synthesize a coherent answer). Implementation: store a `parent_chunk_id` on each small chunk, and resolve to the parent at retrieval time. This one technique often improves answer quality by 15-25% over naive fixed-size chunking.
   - *Pattern Tags*: [[../../part_2_modern_systems/05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|Vector Databases & RAG (chunking)]], [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems (hierarchical retrieval)]], Scaling Reads

3. **Access control in enterprise RAG is a security-critical, performance-sensitive problem with no clean solution.** The naive approach (store per-user ACLs on each chunk) doesn't scale — a chunk visible to 10,000 users has a 10,000-entry ACL. The group-based approach (store group IDs, resolve user→groups at query time) is more compact but requires a fast group membership lookup. The filtering approach matters: pre-filtering (restrict the vector search space) is secure but degrades recall; post-filtering (search broadly, then filter) risks leaking metadata (the user sees "15 results found" then "3 results shown"). The production pattern: expand user identity to a set of group/role IDs at query time, filter the vector index by group membership, accept the retrieval quality trade-off.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (ACL storage)]], [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems (filtered search)]], Dealing with Contention

4. **Hybrid search (BM25 + vector + reranker) consistently outperforms pure vector search by 10-20% on enterprise queries.** Enterprise queries are often a mix of semantic ("how does our deployment process work?") and lexical ("ERR-4032", "JIRA-1234", "Q3 OKRs"). Pure vector search misses exact-match identifiers; pure BM25 misses semantic similarity. The three-stage pipeline — BM25 retrieval (top 100) + vector retrieval (top 100) → RRF fusion (top 150) → cross-encoder reranking (top 10) — captures both modalities. The reranker is critical: it's a 100M-parameter cross-encoder that jointly encodes query + chunk and scores relevance, costing ~2-3ms per pair. At 150 candidates, that's 300-450ms — a significant portion of the latency budget, but worth it.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems (hybrid search)]], [[../../part_2_modern_systems/05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|Vector Databases & RAG (reranking)]], Scaling Reads

5. **Embedding model migration is the "schema migration" problem of RAG systems — and just as painful.** When you upgrade from embedding model v1 to v2, all 500M chunks need re-embedding because v1 and v2 vectors are incompatible (different embedding spaces). You can't mix them in the same index. The migration strategy: build a parallel index with v2 embeddings, run dual-read (query both indexes, merge results) during migration, switch over when complete. At 3,000 embeddings/sec (self-hosted) for 500M chunks, the re-embedding takes ~46 hours. During this window, search quality may be inconsistent. This is why embedding model selection is a consequential early decision — switching costs are high.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (schema migration)]], [[../../part_2_modern_systems/05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|Vector Databases & RAG (embedding lifecycle)]], Multi-Step Processes

6. **The cost model for enterprise RAG is dominated by LLM generation, not retrieval.** Retrieval (vector search + BM25 + reranking) costs <$0.001 per query in compute. LLM generation costs $0.10-0.50 per query (5K input tokens + 500 output tokens at GPT-4 class pricing). At 500K queries/day, that's $50K-250K/day in LLM costs. Cost optimization levers: (a) use a smaller model for simple queries (model cascading — route easy queries to a 7B model, hard queries to a 70B model), (b) cache common answers (same query from multiple users), (c) reduce retrieved context (fewer, better chunks), (d) limit output length. The retrieval pipeline's job is to deliver the minimum necessary context — every extra irrelevant chunk increases LLM cost without improving answer quality.
   - *Pattern Tags*: [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving (cost optimization, model cascading)]], [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (answer caching)]], Scaling Reads

</details>

## Connections

- **Theory modules**:
  - [[../../part_2_modern_systems/05_ai_ml_systems/04_vector_databases_rag/vector_databases_rag|Vector Databases & RAG]] — the foundational module: embedding, chunking, HNSW/IVF, hybrid search, reranking
  - [[../../part_2_modern_systems/05_ai_ml_systems/03_inference_serving/inference_serving|Inference Serving]] — the LLM generation component and its cost/latency characteristics
  - [[../../part_1_foundations/03_databases/02_indexing/indexing|Indexing]] — inverted indexes (BM25), B-tree indexes for metadata filtering
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — incremental indexing pipeline (document change → re-chunk → re-embed → update index)
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/07_search_systems|Search Systems]] — BM25 keyword search, inverted indexes, relevance scoring
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — document change events, embedding pipeline orchestration
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — chunk metadata storage, ACL storage, vector index partitioning
  - [[../../part_3_building_blocks/07_building_blocks/09_blob_storage|Blob Storage]] — raw document storage, embedding model weights
- **Related exercises**:
  - [[07_llm_inference_platform|Design: LLM Inference Platform]] — the generation component of this pipeline
  - [[../09_deep_dive_exercises/02_why_did_they_choose/why_did_they_choose|Why Did They Choose?]] — architecture decision analysis relevant to vector DB selection
  - [[14_log_aggregation|Design: Log Aggregation]] — similar ingestion → index → search pipeline but for structured logs
- **systems-forge modules**:
  - Graphs (HNSW) — the vector index is a navigable small-world graph
  - Hash maps — chunk metadata storage, ACL lookups
  - Trees (B-tree) — metadata filter indexes, inverted index posting lists
