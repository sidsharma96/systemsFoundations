"""
Tests for RAG Pipeline — Fully Implemented

These tests define the specification that the learner's implementation must pass.
They cover each component of the RAG pipeline: pseudo-embedding, cosine similarity,
chunking, vector indexing, retrieval, and end-to-end evaluation.

Run with: pytest test_rag_pipeline.py -v
"""

import math

import pytest

from rag_pipeline import (
    Chunk,
    Document,
    EvalResult,
    RAGPipeline,
    RetrievalResult,
    VectorIndex,
    chunk_document,
    cosine_similarity,
    pseudo_embed,
)


# ---------------------------------------------------------------------------
# Test corpus: documents about systems concepts
# ---------------------------------------------------------------------------

SAMPLE_DOCUMENTS = [
    Document(
        doc_id="doc_postgres",
        title="PostgreSQL Internals",
        content=(
            "PostgreSQL uses Multi-Version Concurrency Control (MVCC) to handle "
            "concurrent transactions. Each row has a transaction ID that indicates "
            "which transaction created it and which deleted it. This allows readers "
            "and writers to proceed without blocking each other. The visibility map "
            "tracks which pages contain only tuples visible to all active transactions. "
            "VACUUM reclaims space from dead tuples that are no longer visible to any "
            "transaction. PostgreSQL stores data in heap files organized as pages of "
            "8KB each. Indexes are stored separately from the heap. The buffer pool "
            "caches frequently accessed pages in shared memory."
        ),
        metadata={"source": "database_internals", "topic": "databases"},
    ),
    Document(
        doc_id="doc_kafka",
        title="Apache Kafka Architecture",
        content=(
            "Kafka is a distributed event streaming platform. Messages are organized "
            "into topics, and topics are split into partitions. Each partition is an "
            "ordered, immutable sequence of records that is continually appended to. "
            "Producers write messages to topics. Consumers read messages from topics "
            "using consumer groups for parallel processing. Kafka stores messages on "
            "disk using an append-only log structure. Replication provides fault "
            "tolerance by maintaining copies of each partition across multiple brokers. "
            "The ISR (In-Sync Replicas) set tracks which replicas are caught up with "
            "the leader."
        ),
        metadata={"source": "distributed_systems", "topic": "streaming"},
    ),
    Document(
        doc_id="doc_hnsw",
        title="HNSW Vector Search",
        content=(
            "Hierarchical Navigable Small World (HNSW) graphs are the most widely "
            "used algorithm for approximate nearest neighbor search. HNSW builds a "
            "multi-layer graph where each layer is a navigable small world network. "
            "The top layers have fewer nodes with long-range connections, acting like "
            "express lanes. The bottom layer contains all nodes with short-range "
            "connections. Search starts at the top layer and greedily descends through "
            "layers, finding progressively closer neighbors. The key parameters are M "
            "(max connections per node), ef_construction (build-time search depth), "
            "and ef_search (query-time search depth). HNSW achieves O(log n) query "
            "time with 95-99 percent recall."
        ),
        metadata={"source": "vector_databases", "topic": "search"},
    ),
    Document(
        doc_id="doc_raft",
        title="Raft Consensus Protocol",
        content=(
            "Raft is a consensus protocol designed to be understandable. It ensures "
            "that a cluster of servers agrees on a sequence of commands even when "
            "some servers fail. Raft uses a strong leader model where one server is "
            "elected leader and handles all client requests. The leader replicates "
            "log entries to followers. If the leader fails, a new election occurs. "
            "Raft guarantees safety: a committed entry will never be lost, as long "
            "as a majority of servers are operational. Terms are used as logical "
            "clocks to detect stale leaders. Each server votes for at most one "
            "candidate per term."
        ),
        metadata={"source": "distributed_systems", "topic": "consensus"},
    ),
    Document(
        doc_id="doc_memory",
        title="Virtual Memory and Paging",
        content=(
            "Virtual memory provides each process with its own address space, "
            "isolated from other processes. The operating system divides memory into "
            "fixed-size pages (typically 4KB). A page table maps virtual addresses "
            "to physical addresses. The TLB (Translation Lookaside Buffer) caches "
            "recent page table entries for fast translation. When a page is not in "
            "physical memory, a page fault occurs and the OS loads it from disk. "
            "Demand paging loads pages only when accessed. Copy-on-write shares "
            "physical pages between parent and child processes after fork until "
            "one process writes to the page."
        ),
        metadata={"source": "operating_systems", "topic": "memory"},
    ),
]

# Evaluation queries: (query, expected_doc_id)
EVAL_SET = [
    ("How does PostgreSQL handle concurrent access?", "doc_postgres"),
    ("What is MVCC and how does it work?", "doc_postgres"),
    ("How does Kafka organize messages into partitions?", "doc_kafka"),
    ("What is the ISR set in Kafka replication?", "doc_kafka"),
    ("How does HNSW approximate nearest neighbor search work?", "doc_hnsw"),
    ("What parameters control HNSW search quality?", "doc_hnsw"),
    ("How does Raft leader election work?", "doc_raft"),
    ("What is virtual memory paging?", "doc_memory"),
    ("How does copy-on-write work after fork?", "doc_memory"),
    ("What is the TLB translation lookaside buffer?", "doc_memory"),
]


# ===========================================================================
# Tests: pseudo_embed
# ===========================================================================

class TestPseudoEmbed:
    """Tests for the pseudo-embedding function."""

    def test_returns_correct_dimension(self):
        """Embedding vector has the requested dimensionality."""
        vec = pseudo_embed("hello world", dim=64)
        assert len(vec) == 64

    def test_custom_dimension(self):
        """Embedding respects custom dimension parameter."""
        vec = pseudo_embed("test text", dim=128)
        assert len(vec) == 128

    def test_deterministic(self):
        """Same text always produces the same embedding."""
        vec1 = pseudo_embed("PostgreSQL uses MVCC")
        vec2 = pseudo_embed("PostgreSQL uses MVCC")
        assert vec1 == vec2

    def test_different_texts_different_vectors(self):
        """Different texts produce different embeddings."""
        vec1 = pseudo_embed("PostgreSQL database")
        vec2 = pseudo_embed("Kafka streaming platform")
        assert vec1 != vec2

    def test_unit_normalized(self):
        """Non-empty text produces a unit-length vector (L2 norm ≈ 1.0)."""
        vec = pseudo_embed("some text to embed", dim=64)
        magnitude = math.sqrt(sum(x * x for x in vec))
        assert abs(magnitude - 1.0) < 1e-6, f"Expected unit vector, got magnitude {magnitude}"

    def test_empty_text_returns_zero_vector(self):
        """Empty text returns a zero vector."""
        vec = pseudo_embed("", dim=64)
        assert all(x == 0.0 for x in vec)
        assert len(vec) == 64

    def test_similar_texts_higher_similarity(self):
        """Texts sharing many words should have higher cosine similarity than unrelated texts."""
        vec_pg1 = pseudo_embed("PostgreSQL database MVCC concurrency control")
        vec_pg2 = pseudo_embed("PostgreSQL MVCC transaction concurrency")
        vec_unrelated = pseudo_embed("recipe chocolate cake baking oven")

        sim_related = cosine_similarity(vec_pg1, vec_pg2)
        sim_unrelated = cosine_similarity(vec_pg1, vec_unrelated)

        assert sim_related > sim_unrelated, (
            f"Related texts similarity ({sim_related:.3f}) should be > "
            f"unrelated texts similarity ({sim_unrelated:.3f})"
        )

    def test_single_word(self):
        """Single-word text produces a valid unit vector."""
        vec = pseudo_embed("hello", dim=32)
        assert len(vec) == 32
        magnitude = math.sqrt(sum(x * x for x in vec))
        assert abs(magnitude - 1.0) < 1e-6


# ===========================================================================
# Tests: cosine_similarity
# ===========================================================================

class TestCosineSimilarity:
    """Tests for cosine similarity computation."""

    def test_identical_vectors(self):
        """Identical vectors have cosine similarity of 1.0."""
        vec = [1.0, 2.0, 3.0]
        assert abs(cosine_similarity(vec, vec) - 1.0) < 1e-6

    def test_orthogonal_vectors(self):
        """Orthogonal vectors have cosine similarity of 0.0."""
        vec_a = [1.0, 0.0, 0.0]
        vec_b = [0.0, 1.0, 0.0]
        assert abs(cosine_similarity(vec_a, vec_b)) < 1e-6

    def test_opposite_vectors(self):
        """Opposite vectors have cosine similarity of -1.0."""
        vec_a = [1.0, 2.0, 3.0]
        vec_b = [-1.0, -2.0, -3.0]
        assert abs(cosine_similarity(vec_a, vec_b) - (-1.0)) < 1e-6

    def test_zero_vector_returns_zero(self):
        """A zero vector produces similarity of 0.0 (no division error)."""
        vec_a = [1.0, 2.0, 3.0]
        vec_b = [0.0, 0.0, 0.0]
        assert cosine_similarity(vec_a, vec_b) == 0.0

    def test_both_zero_vectors(self):
        """Two zero vectors produce similarity of 0.0."""
        vec_a = [0.0, 0.0, 0.0]
        vec_b = [0.0, 0.0, 0.0]
        assert cosine_similarity(vec_a, vec_b) == 0.0

    def test_known_similarity(self):
        """Verify a known cosine similarity calculation."""
        vec_a = [1.0, 0.0]
        vec_b = [1.0, 1.0]
        # cos(45°) = 1/√2 ≈ 0.7071
        expected = 1.0 / math.sqrt(2)
        assert abs(cosine_similarity(vec_a, vec_b) - expected) < 1e-6

    def test_symmetry(self):
        """Cosine similarity is symmetric: sim(a, b) == sim(b, a)."""
        vec_a = [1.0, 2.0, 3.0, 4.0]
        vec_b = [4.0, 3.0, 2.0, 1.0]
        assert abs(cosine_similarity(vec_a, vec_b) - cosine_similarity(vec_b, vec_a)) < 1e-9

    def test_range(self):
        """Cosine similarity is in [-1, 1]."""
        test_pairs = [
            ([1.0, 2.0, 3.0], [4.0, 5.0, 6.0]),
            ([1.0, -1.0, 1.0], [-1.0, 1.0, -1.0]),
            ([0.5, 0.5], [0.5, -0.5]),
        ]
        for vec_a, vec_b in test_pairs:
            sim = cosine_similarity(vec_a, vec_b)
            assert -1.0 - 1e-6 <= sim <= 1.0 + 1e-6, f"Similarity {sim} out of range"


# ===========================================================================
# Tests: chunk_document
# ===========================================================================

class TestChunkDocument:
    """Tests for document chunking."""

    def test_basic_chunking(self):
        """Document is split into chunks of the specified size."""
        doc = Document(doc_id="test", title="Test", content="A" * 500)
        chunks = chunk_document(doc, chunk_size=200, chunk_overlap=50)
        assert len(chunks) > 1
        # First chunk should be exactly chunk_size characters
        assert len(chunks[0].text) == 200

    def test_chunk_ids_are_unique(self):
        """Each chunk gets a unique ID."""
        doc = Document(doc_id="test", title="Test", content="Hello world " * 100)
        chunks = chunk_document(doc, chunk_size=100, chunk_overlap=20)
        chunk_ids = [c.chunk_id for c in chunks]
        assert len(chunk_ids) == len(set(chunk_ids)), "Chunk IDs must be unique"

    def test_chunk_id_format(self):
        """Chunk IDs follow the format '{doc_id}_chunk_{index}'."""
        doc = Document(doc_id="mydoc", title="Test", content="A" * 500)
        chunks = chunk_document(doc, chunk_size=200, chunk_overlap=50)
        for i, chunk in enumerate(chunks):
            assert chunk.chunk_id == f"mydoc_chunk_{i}"

    def test_chunks_reference_source_document(self):
        """Each chunk stores the source document's doc_id."""
        doc = Document(doc_id="source_1", title="Test", content="A" * 500)
        chunks = chunk_document(doc, chunk_size=200, chunk_overlap=50)
        for chunk in chunks:
            assert chunk.doc_id == "source_1"

    def test_overlap_between_chunks(self):
        """Consecutive chunks overlap by the specified number of characters."""
        content = "ABCDEFGHIJ" * 50  # 500 characters
        doc = Document(doc_id="test", title="Test", content=content)
        chunks = chunk_document(doc, chunk_size=100, chunk_overlap=30)

        # Check that consecutive chunks overlap
        for i in range(len(chunks) - 1):
            overlap_text = chunks[i].text[-30:]  # Last 30 chars of chunk i
            next_start = chunks[i + 1].text[:30]  # First 30 chars of chunk i+1
            assert overlap_text == next_start, (
                f"Chunk {i} ending doesn't match chunk {i+1} beginning"
            )

    def test_empty_document(self):
        """Empty document produces no chunks."""
        doc = Document(doc_id="empty", title="Empty", content="")
        chunks = chunk_document(doc, chunk_size=200, chunk_overlap=50)
        assert chunks == []

    def test_short_document_single_chunk(self):
        """Document shorter than chunk_size produces a single chunk."""
        doc = Document(doc_id="short", title="Short", content="Hello world")
        chunks = chunk_document(doc, chunk_size=200, chunk_overlap=50)
        assert len(chunks) == 1
        assert chunks[0].text == "Hello world"

    def test_character_offsets(self):
        """Chunks store correct start and end character offsets."""
        content = "X" * 400
        doc = Document(doc_id="test", title="Test", content=content)
        chunks = chunk_document(doc, chunk_size=200, chunk_overlap=50)

        for chunk in chunks:
            # The chunk text should match the original content at the stored offsets
            assert chunk.text == content[chunk.start_char:chunk.end_char]

    def test_chunks_cover_entire_document(self):
        """Chunking covers the entire document content (no characters lost)."""
        content = "The quick brown fox jumps over the lazy dog. " * 20
        doc = Document(doc_id="test", title="Test", content=content)
        chunks = chunk_document(doc, chunk_size=100, chunk_overlap=25)

        # First chunk starts at 0
        assert chunks[0].start_char == 0
        # Last chunk ends at end of document
        assert chunks[-1].end_char == len(content)

    def test_metadata_inherited(self):
        """Chunks inherit metadata from the source document."""
        doc = Document(
            doc_id="test", title="Test", content="A" * 500,
            metadata={"source": "test_source", "topic": "testing"},
        )
        chunks = chunk_document(doc, chunk_size=200, chunk_overlap=50)
        for chunk in chunks:
            assert "source" in chunk.metadata
            assert chunk.metadata["source"] == "test_source"

    def test_no_overlap_produces_non_overlapping_chunks(self):
        """With zero overlap, chunks are contiguous and non-overlapping."""
        content = "A" * 400
        doc = Document(doc_id="test", title="Test", content=content)
        chunks = chunk_document(doc, chunk_size=200, chunk_overlap=0)
        assert len(chunks) == 2
        assert chunks[0].end_char == chunks[1].start_char


# ===========================================================================
# Tests: VectorIndex
# ===========================================================================

class TestVectorIndex:
    """Tests for the brute-force vector index."""

    def _make_chunk(self, chunk_id: str, doc_id: str = "doc1", text: str = "test") -> Chunk:
        """Helper to create a chunk."""
        return Chunk(chunk_id=chunk_id, doc_id=doc_id, text=text, start_char=0, end_char=len(text))

    def test_empty_index(self):
        """New index has length 0."""
        idx = VectorIndex(embedding_dim=4)
        assert len(idx) == 0

    def test_add_and_length(self):
        """Adding chunks increases the index length."""
        idx = VectorIndex(embedding_dim=4)
        chunk = self._make_chunk("c1")
        idx.add_chunk(chunk, [1.0, 0.0, 0.0, 0.0])
        assert len(idx) == 1

        idx.add_chunk(self._make_chunk("c2"), [0.0, 1.0, 0.0, 0.0])
        assert len(idx) == 2

    def test_search_returns_most_similar(self):
        """Search returns chunks ordered by cosine similarity (descending)."""
        idx = VectorIndex(embedding_dim=4)

        # Add three chunks with known vectors
        idx.add_chunk(self._make_chunk("exact"), [1.0, 0.0, 0.0, 0.0])
        idx.add_chunk(self._make_chunk("similar"), [0.9, 0.1, 0.0, 0.0])
        idx.add_chunk(self._make_chunk("different"), [0.0, 0.0, 0.0, 1.0])

        # Query close to "exact"
        results = idx.search([1.0, 0.0, 0.0, 0.0], top_k=3)

        assert len(results) == 3
        assert results[0].chunk.chunk_id == "exact"
        assert results[1].chunk.chunk_id == "similar"
        assert results[2].chunk.chunk_id == "different"

    def test_search_respects_top_k(self):
        """Search returns at most top_k results."""
        idx = VectorIndex(embedding_dim=4)
        for i in range(10):
            idx.add_chunk(self._make_chunk(f"c{i}"), [float(i), 0.0, 0.0, 0.0])

        results = idx.search([5.0, 0.0, 0.0, 0.0], top_k=3)
        assert len(results) == 3

    def test_search_fewer_than_top_k(self):
        """If index has fewer items than top_k, return all items."""
        idx = VectorIndex(embedding_dim=4)
        idx.add_chunk(self._make_chunk("c1"), [1.0, 0.0, 0.0, 0.0])
        idx.add_chunk(self._make_chunk("c2"), [0.0, 1.0, 0.0, 0.0])

        results = idx.search([1.0, 0.0, 0.0, 0.0], top_k=10)
        assert len(results) == 2

    def test_search_returns_retrieval_results(self):
        """Search results are RetrievalResult objects with chunk and score."""
        idx = VectorIndex(embedding_dim=4)
        chunk = self._make_chunk("c1")
        idx.add_chunk(chunk, [1.0, 0.0, 0.0, 0.0])

        results = idx.search([1.0, 0.0, 0.0, 0.0], top_k=1)
        assert len(results) == 1
        assert isinstance(results[0], RetrievalResult)
        assert results[0].chunk.chunk_id == "c1"
        assert abs(results[0].score - 1.0) < 1e-6  # Exact match → similarity 1.0

    def test_search_scores_descending(self):
        """Results are sorted by score in descending order."""
        idx = VectorIndex(embedding_dim=4)
        idx.add_chunk(self._make_chunk("c1"), [1.0, 0.0, 0.0, 0.0])
        idx.add_chunk(self._make_chunk("c2"), [0.7, 0.7, 0.0, 0.0])
        idx.add_chunk(self._make_chunk("c3"), [0.0, 1.0, 0.0, 0.0])

        results = idx.search([1.0, 0.0, 0.0, 0.0], top_k=3)
        for i in range(len(results) - 1):
            assert results[i].score >= results[i + 1].score

    def test_search_empty_index(self):
        """Searching an empty index returns an empty list."""
        idx = VectorIndex(embedding_dim=4)
        results = idx.search([1.0, 0.0, 0.0, 0.0], top_k=5)
        assert results == []


# ===========================================================================
# Tests: RAGPipeline
# ===========================================================================

class TestRAGPipeline:
    """Tests for the end-to-end RAG pipeline."""

    def test_ingest_returns_chunk_count(self):
        """Ingestion returns the total number of chunks created."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        count = pipeline.ingest(SAMPLE_DOCUMENTS)
        assert count > 0
        assert count > len(SAMPLE_DOCUMENTS)  # Each doc produces multiple chunks

    def test_ingest_populates_index(self):
        """After ingestion, the vector index contains all chunks."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        count = pipeline.ingest(SAMPLE_DOCUMENTS)
        assert len(pipeline.index) == count

    def test_retrieve_returns_results(self):
        """Retrieval returns RetrievalResult objects."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        results = pipeline.retrieve("How does PostgreSQL handle concurrency?", top_k=5)
        assert len(results) > 0
        assert len(results) <= 5
        assert all(isinstance(r, RetrievalResult) for r in results)

    def test_retrieve_relevance(self):
        """Retrieved chunks should be relevant to the query."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        # Query about PostgreSQL MVCC should retrieve PostgreSQL chunks
        results = pipeline.retrieve("PostgreSQL MVCC concurrency transaction", top_k=3)
        top_doc_ids = [r.chunk.doc_id for r in results]
        assert "doc_postgres" in top_doc_ids, (
            f"Expected doc_postgres in top results, got {top_doc_ids}"
        )

    def test_retrieve_different_queries_different_results(self):
        """Different queries should generally retrieve different top results."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        results_pg = pipeline.retrieve("PostgreSQL MVCC concurrency", top_k=1)
        results_kafka = pipeline.retrieve("Kafka partitions streaming messages", top_k=1)

        # The top result for each query should come from different documents
        assert results_pg[0].chunk.doc_id != results_kafka[0].chunk.doc_id, (
            "Distinct queries should retrieve from different source documents"
        )

    def test_retrieve_scores_descending(self):
        """Retrieved results are ordered by score (descending)."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        results = pipeline.retrieve("HNSW graph search", top_k=5)
        for i in range(len(results) - 1):
            assert results[i].score >= results[i + 1].score


# ===========================================================================
# Tests: RAGPipeline.evaluate
# ===========================================================================

class TestRAGPipelineEvaluation:
    """Tests for the evaluation method."""

    def test_evaluate_returns_correct_structure(self):
        """Evaluation returns a dict with required keys."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)

        assert "recall_at_k" in eval_result
        assert "mrr" in eval_result
        assert "results" in eval_result
        assert "num_queries" in eval_result
        assert "num_hits" in eval_result

    def test_evaluate_num_queries(self):
        """Evaluation processes all queries in the eval set."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        assert eval_result["num_queries"] == len(EVAL_SET)
        assert len(eval_result["results"]) == len(EVAL_SET)

    def test_evaluate_results_are_eval_results(self):
        """Each result in the results list is an EvalResult object."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        for r in eval_result["results"]:
            assert isinstance(r, EvalResult)
            assert isinstance(r.query, str)
            assert isinstance(r.expected_doc_id, str)
            assert isinstance(r.retrieved_doc_ids, list)
            assert isinstance(r.hit, bool)
            assert r.rank is None or isinstance(r.rank, int)

    def test_evaluate_recall_range(self):
        """Recall@K is between 0.0 and 1.0."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        assert 0.0 <= eval_result["recall_at_k"] <= 1.0

    def test_evaluate_mrr_range(self):
        """MRR is between 0.0 and 1.0."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        assert 0.0 <= eval_result["mrr"] <= 1.0

    def test_evaluate_nonzero_recall(self):
        """With our pseudo-embedding approach, we should achieve some retrieval hits.

        Our pseudo-embed uses word hashing, so queries that share words with the
        relevant document should retrieve it. We expect at least some hits.
        """
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        assert eval_result["recall_at_k"] > 0.0, (
            "Expected at least some retrieval hits with our pseudo-embedding"
        )
        assert eval_result["num_hits"] > 0

    def test_evaluate_hit_rank_is_positive(self):
        """For hits, the rank should be a positive integer (1-indexed)."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        for r in eval_result["results"]:
            if r.hit:
                assert r.rank is not None
                assert r.rank >= 1
                assert r.rank <= 5  # Can't be ranked beyond top_k

    def test_evaluate_miss_rank_is_none(self):
        """For misses, the rank should be None."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        for r in eval_result["results"]:
            if not r.hit:
                assert r.rank is None

    def test_evaluate_consistency(self):
        """num_hits should equal the count of hits in results."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        actual_hits = sum(1 for r in eval_result["results"] if r.hit)
        assert eval_result["num_hits"] == actual_hits

    def test_evaluate_recall_calculation(self):
        """recall_at_k equals num_hits / num_queries."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        expected_recall = eval_result["num_hits"] / eval_result["num_queries"]
        assert abs(eval_result["recall_at_k"] - expected_recall) < 1e-9

    def test_evaluate_higher_k_better_recall(self):
        """Increasing top_k should not decrease recall (monotonic)."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        recall_k3 = pipeline.evaluate(EVAL_SET, top_k=3)["recall_at_k"]
        recall_k10 = pipeline.evaluate(EVAL_SET, top_k=10)["recall_at_k"]

        assert recall_k10 >= recall_k3, (
            f"Recall@10 ({recall_k10}) should be >= Recall@3 ({recall_k3})"
        )

    def test_evaluate_mrr_calculation(self):
        """MRR should be the average of reciprocal ranks."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET, top_k=5)
        results = eval_result["results"]

        expected_mrr = sum(
            (1.0 / r.rank if r.hit and r.rank else 0.0)
            for r in results
        ) / len(results)

        assert abs(eval_result["mrr"] - expected_mrr) < 1e-9


# ===========================================================================
# Tests: Edge cases and integration
# ===========================================================================

class TestEdgeCases:
    """Tests for edge cases and integration scenarios."""

    def test_single_document(self):
        """Pipeline works with a single document."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        docs = [SAMPLE_DOCUMENTS[0]]
        count = pipeline.ingest(docs)
        assert count > 0

        results = pipeline.retrieve("PostgreSQL MVCC", top_k=3)
        assert len(results) > 0

    def test_large_chunk_size(self):
        """Chunk size larger than document produces a single chunk."""
        pipeline = RAGPipeline(chunk_size=10000, chunk_overlap=0)
        docs = [SAMPLE_DOCUMENTS[0]]
        count = pipeline.ingest(docs)
        assert count == 1

    def test_small_chunk_size_many_chunks(self):
        """Very small chunk size produces many chunks."""
        pipeline = RAGPipeline(chunk_size=50, chunk_overlap=10)
        docs = [SAMPLE_DOCUMENTS[0]]
        count = pipeline.ingest(docs)
        assert count > 10

    def test_evaluate_with_single_query(self):
        """Evaluation works with a single query."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(
            [("How does PostgreSQL handle concurrency?", "doc_postgres")],
            top_k=5,
        )
        assert eval_result["num_queries"] == 1

    def test_evaluate_with_nonexistent_doc(self):
        """Evaluation handles queries where the expected doc doesn't exist."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(
            [("Some random query", "doc_nonexistent")],
            top_k=5,
        )
        assert eval_result["num_queries"] == 1
        assert eval_result["num_hits"] == 0
        assert eval_result["recall_at_k"] == 0.0

    def test_multiple_ingestions(self):
        """Ingesting documents in multiple batches accumulates in the index."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)

        count1 = pipeline.ingest(SAMPLE_DOCUMENTS[:2])
        count2 = pipeline.ingest(SAMPLE_DOCUMENTS[2:])

        assert len(pipeline.index) == count1 + count2

    def test_retrieved_doc_ids_in_eval_result(self):
        """EvalResult.retrieved_doc_ids contains doc_ids from top-K results."""
        pipeline = RAGPipeline(chunk_size=200, chunk_overlap=50)
        pipeline.ingest(SAMPLE_DOCUMENTS)

        eval_result = pipeline.evaluate(EVAL_SET[:1], top_k=3)
        result = eval_result["results"][0]

        # retrieved_doc_ids should have at most top_k entries
        assert len(result.retrieved_doc_ids) <= 3
        # All retrieved doc_ids should be from our corpus
        valid_doc_ids = {d.doc_id for d in SAMPLE_DOCUMENTS}
        for doc_id in result.retrieved_doc_ids:
            assert doc_id in valid_doc_ids
