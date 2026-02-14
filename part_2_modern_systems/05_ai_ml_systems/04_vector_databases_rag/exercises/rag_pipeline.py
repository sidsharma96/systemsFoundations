"""
RAG Pipeline — Chunk, Embed, Retrieve, Evaluate

Build a simplified Retrieval-Augmented Generation pipeline. Given a corpus of text
documents, implement the core stages: chunking, embedding, indexing, retrieval, and
evaluation.

This is the architecture behind enterprise search products like Glean, Notion AI,
and every company adding "AI search" to their product. The chunking, embedding,
indexing, and retrieval pipeline you build here — with its precision/recall trade-offs,
chunk size tuning, and evaluation methodology — is exactly what production RAG teams
build, debug, and optimize.

Simplifications in this exercise:
- Embeddings are simulated using a deterministic hash-based pseudo-embedding
  (no transformer model required). This preserves the systems concepts (similarity
  search, top-K retrieval, evaluation) without requiring GPU or API access.
- Indexing is brute-force cosine similarity (no HNSW or IVF). In production you'd
  use a vector database with ANN indexing for O(log n) instead of O(n) search.
- No LLM generation step — we focus on retrieval quality (does the correct chunk
  appear in top-K?) rather than generation quality.

Cross-references:
- Module 03.02 (Indexing): HNSW and IVF are index structures, like B-trees for vectors
- Module 05.03 (Inference Serving): The LLM generation step uses inference serving
- Module 05.04 (Vector Databases & RAG): Theory behind all concepts implemented here
- systems-forge Module 34 (HNSW): The data structure powering production vector search
- Design Exercise 08 (RAG Enterprise Search): Uses this pipeline at enterprise scale
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass
class Document:
    """A source document in the knowledge base.

    Attributes:
        doc_id: Unique identifier for this document.
        title: Human-readable title.
        content: Full text content of the document.
        metadata: Optional metadata (source, author, date, access tags, etc.).
    """
    doc_id: str
    title: str
    content: str
    metadata: dict = field(default_factory=dict)


@dataclass
class Chunk:
    """A chunk produced by splitting a document.

    Attributes:
        chunk_id: Unique identifier for this chunk.
        doc_id: ID of the source document this chunk came from.
        text: The text content of this chunk.
        start_char: Character offset where this chunk starts in the original document.
        end_char: Character offset where this chunk ends in the original document.
        metadata: Inherited + chunk-specific metadata.
    """
    chunk_id: str
    doc_id: str
    text: str
    start_char: int
    end_char: int
    metadata: dict = field(default_factory=dict)


@dataclass
class RetrievalResult:
    """A single result from a retrieval query.

    Attributes:
        chunk: The retrieved chunk.
        score: Similarity score (higher = more similar).
    """
    chunk: Chunk
    score: float


@dataclass
class EvalResult:
    """Evaluation result for a single query.

    Attributes:
        query: The query text.
        expected_doc_id: The document ID that contains the correct answer.
        retrieved_doc_ids: List of document IDs from top-K retrieval (in rank order).
        hit: Whether expected_doc_id appears in retrieved_doc_ids.
        rank: Rank position of expected_doc_id (1-indexed), or None if not found.
    """
    query: str
    expected_doc_id: str
    retrieved_doc_ids: list[str]
    hit: bool
    rank: int | None


# ---------------------------------------------------------------------------
# Pseudo-Embedding
# ---------------------------------------------------------------------------

def pseudo_embed(text: str, dim: int = 64) -> list[float]:
    """Generate a deterministic pseudo-embedding for a text string.

    This simulates an embedding model using hashing. It does NOT capture real
    semantic meaning — texts with similar words will get somewhat similar vectors
    due to the bag-of-words hashing approach, which is sufficient to demonstrate
    the retrieval pipeline mechanics.

    The approach:
    1. Normalize text (lowercase, split into words)
    2. For each word, hash it to a vector position and increment
    3. Normalize the resulting vector to unit length

    Args:
        text: Input text to embed.
        dim: Dimensionality of the output vector.

    Returns:
        A list of floats of length `dim`, normalized to unit length.
        Returns a zero vector (all zeros) only if text is empty.

    HINT: For each word, use hashlib to get a deterministic hash, convert to an
    integer, mod by dim to get an index, and accumulate at that index. Then
    L2-normalize the vector (divide each element by the vector's magnitude).
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


# ---------------------------------------------------------------------------
# Cosine Similarity
# ---------------------------------------------------------------------------

def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two vectors.

    cosine_similarity = (A · B) / (||A|| × ||B||)

    Args:
        vec_a: First vector.
        vec_b: Second vector (must be same length as vec_a).

    Returns:
        Cosine similarity in range [-1, 1].
        Returns 0.0 if either vector has zero magnitude.

    HINT: Compute dot product, then magnitudes, then divide.
    Handle the zero-magnitude edge case to avoid division by zero.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

def chunk_document(
    document: Document,
    chunk_size: int = 200,
    chunk_overlap: int = 50,
) -> list[Chunk]:
    """Split a document into fixed-size character chunks with overlap.

    Chunks are created by sliding a window of `chunk_size` characters across the
    document content, advancing by `chunk_size - chunk_overlap` characters each step.

    Each chunk gets a unique ID in the format "{doc_id}_chunk_{index}" where index
    is the 0-based chunk number.

    Args:
        document: The document to chunk.
        chunk_size: Maximum number of characters per chunk.
        chunk_overlap: Number of overlapping characters between consecutive chunks.

    Returns:
        List of Chunk objects. Returns an empty list for empty documents.
        The last chunk may be shorter than chunk_size.

    HINT:
    1. Calculate the step size: chunk_size - chunk_overlap
    2. Slide a window across document.content, creating a chunk at each position
    3. Each chunk stores start_char and end_char for traceability
    4. Inherit document metadata into each chunk, plus add chunk-specific metadata
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


# ---------------------------------------------------------------------------
# Index (Vector Store)
# ---------------------------------------------------------------------------

class VectorIndex:
    """A simple brute-force vector index for chunk retrieval.

    In production, this would be an HNSW or IVF index in a vector database
    (pgvector, Pinecone, Qdrant, etc.). Our brute-force implementation is O(n)
    per query — fine for demonstration, infeasible at millions of vectors.

    The index stores chunks alongside their pre-computed embedding vectors.
    """

    def __init__(self, embedding_dim: int = 64):
        """Initialize an empty vector index.

        Args:
            embedding_dim: Dimensionality of embedding vectors.

        HINT: Store chunks and their vectors in parallel lists (or a list of tuples).
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def add_chunk(self, chunk: Chunk, embedding: list[float]) -> None:
        """Add a chunk and its embedding to the index.

        Args:
            chunk: The chunk to index.
            embedding: Pre-computed embedding vector for this chunk.

        HINT: Append the chunk and embedding to your internal storage.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def search(self, query_embedding: list[float], top_k: int = 5) -> list[RetrievalResult]:
        """Find the top-K most similar chunks to the query embedding.

        Uses brute-force cosine similarity computation against all indexed chunks.

        Args:
            query_embedding: Embedding vector for the query.
            top_k: Number of results to return.

        Returns:
            List of RetrievalResult objects, sorted by score descending (most similar first).
            Returns fewer than top_k results if the index has fewer chunks.

        HINT:
        1. Compute cosine similarity between query_embedding and every stored embedding
        2. Sort by similarity descending
        3. Return the top-K results as RetrievalResult objects
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def __len__(self) -> int:
        """Return the number of chunks in the index.

        HINT: Return the length of your internal storage.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


# ---------------------------------------------------------------------------
# RAG Pipeline
# ---------------------------------------------------------------------------

class RAGPipeline:
    """A complete Retrieval-Augmented Generation pipeline.

    Orchestrates the full flow: ingest documents → chunk → embed → index,
    then at query time: embed query → retrieve → return results.

    This is the same architecture used by Glean, Notion AI, and enterprise
    search systems — the only differences are the embedding model (real
    transformer vs our hash), the index (HNSW vs brute-force), and scale.
    """

    def __init__(self, chunk_size: int = 200, chunk_overlap: int = 50, embedding_dim: int = 64):
        """Initialize the RAG pipeline.

        Args:
            chunk_size: Character count per chunk.
            chunk_overlap: Overlap characters between chunks.
            embedding_dim: Dimensionality of pseudo-embeddings.

        HINT: Store configuration and create an empty VectorIndex.
        Also store a mapping from doc_id → Document for reference.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def ingest(self, documents: list[Document]) -> int:
        """Ingest a list of documents into the pipeline.

        For each document:
        1. Split into chunks using chunk_document()
        2. Embed each chunk using pseudo_embed()
        3. Add each (chunk, embedding) pair to the vector index

        Args:
            documents: List of documents to ingest.

        Returns:
            Total number of chunks created and indexed across all documents.

        HINT: Iterate over documents, chunk each one, embed each chunk,
        and add to the index. Track the total chunk count.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def retrieve(self, query: str, top_k: int = 5) -> list[RetrievalResult]:
        """Retrieve the most relevant chunks for a query.

        1. Embed the query using the same pseudo_embed function
        2. Search the vector index for top-K similar chunks

        Args:
            query: The user's question or search query.
            top_k: Number of results to return.

        Returns:
            List of RetrievalResult objects, sorted by relevance (most relevant first).

        HINT: Embed the query, then call self.index.search().
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def evaluate(
        self,
        eval_set: list[tuple[str, str]],
        top_k: int = 5,
    ) -> dict:
        """Evaluate retrieval quality against a ground-truth evaluation set.

        For each (query, expected_doc_id) pair in the evaluation set:
        1. Run retrieval with top_k
        2. Check if any chunk from expected_doc_id appears in the top-K results
        3. Record the rank position if found

        Args:
            eval_set: List of (query_text, expected_doc_id) tuples.
                Each tuple means: "for this query, a chunk from this document
                should appear in the top-K results."
            top_k: Number of results to retrieve per query.

        Returns:
            A dictionary with:
            - "recall_at_k": fraction of queries where expected doc was in top-K
            - "mrr": Mean Reciprocal Rank (average of 1/rank for hits, 0 for misses)
            - "results": list of EvalResult objects for each query
            - "num_queries": total number of queries evaluated
            - "num_hits": number of queries where the expected doc was found in top-K

        HINT:
        1. For each query, call self.retrieve()
        2. Extract the doc_ids from the retrieved chunks
        3. Check if expected_doc_id is in the list
        4. If found, record the 1-based rank position
        5. recall_at_k = num_hits / num_queries
        6. MRR = mean of (1/rank for hits, 0 for misses)
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")
