"""
MapReduce Framework Simulator

Implement a simplified MapReduce framework with map, shuffle, and reduce
phases. Run word count and inverted index jobs to understand the core
abstraction that powers distributed batch processing.

System Design Connection:
    MapReduce is the foundation of distributed batch processing. While Spark
    has largely replaced Hadoop MapReduce, the fundamental abstraction remains:
    map (transform records into key-value pairs), shuffle (partition and sort by
    key across the network), reduce (aggregate values per key). Understanding
    the shuffle phase — the most expensive part — is critical for optimizing
    Spark jobs, Flink batch jobs, and any distributed data pipeline. The shuffle
    is where network I/O, disk spills, and data skew problems manifest.

DDIA Reference: Chapter 10 (Batch Processing)
MapReduce Paper: "MapReduce: Simplified Data Processing on Large Clusters"
    — Dean & Ghemawat (2004)

Usage:
    pytest test_mapreduce_sim.py
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator


# Type aliases for clarity
MapFunction = Callable[[str, Any], list[tuple[str, Any]]]
ReduceFunction = Callable[[str, list[Any]], Any]


@dataclass
class MapReduceJob:
    """
    A MapReduce job definition.

    Attributes:
        name: Human-readable job name.
        mapper: Function (key, value) -> list of (output_key, output_value).
        reducer: Function (key, list_of_values) -> aggregated_result.
        num_reducers: Number of reduce partitions (determines shuffle partitioning).
    """
    name: str
    mapper: MapFunction
    reducer: ReduceFunction
    num_reducers: int = 3


@dataclass
class ShuffleStats:
    """
    Statistics about the shuffle phase.

    Attributes:
        total_kv_pairs: Total key-value pairs output by all mappers.
        pairs_per_reducer: Number of pairs routed to each reducer.
        unique_keys_per_reducer: Number of unique keys per reducer.
        largest_key_group: The key with the most values (potential skew).
        largest_key_count: Number of values for the largest key.
    """
    total_kv_pairs: int = 0
    pairs_per_reducer: dict[int, int] = field(default_factory=dict)
    unique_keys_per_reducer: dict[int, int] = field(default_factory=dict)
    largest_key_group: str = ""
    largest_key_count: int = 0


class MapReduceEngine:
    """
    A simplified MapReduce execution engine.

    Executes MapReduce jobs in three phases:
        1. Map: Apply the mapper function to each input record in parallel
           (simulated — each input split processed independently)
        2. Shuffle: Partition mapper output by key hash, sort by key within
           each partition, group values by key
        3. Reduce: Apply the reducer function to each (key, [values]) group

    The engine tracks statistics for each phase to help understand
    performance characteristics (especially shuffle cost).
    """

    def __init__(self) -> None:
        """Initialize the MapReduce engine."""
        # HINT: Nothing special needed, maybe initialize stats tracking
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def run(
        self,
        job: MapReduceJob,
        input_data: list[tuple[str, Any]],
    ) -> dict[str, Any]:
        """
        Execute a MapReduce job on the input data.

        Args:
            job: The MapReduce job definition (mapper + reducer + config).
            input_data: List of (key, value) input records.
                For text processing, this is typically
                [("doc1", "text..."), ("doc2", "text..."), ...].

        Returns:
            Dict mapping output keys to reduced values.
        """
        # HINT:
        # 1. Map phase: call self._map_phase(job.mapper, input_data)
        # 2. Shuffle phase: call self._shuffle_phase(map_output, job.num_reducers)
        # 3. Reduce phase: call self._reduce_phase(job.reducer, shuffled_data)
        # 4. Return the reduce output
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _map_phase(
        self,
        mapper: MapFunction,
        input_data: list[tuple[str, Any]],
    ) -> list[tuple[str, Any]]:
        """
        Execute the map phase.

        Apply the mapper function to each input record. Each mapper call
        can produce zero or more output key-value pairs.

        Args:
            mapper: The map function (key, value) -> [(out_key, out_value), ...].
            input_data: The input records.

        Returns:
            Flat list of all key-value pairs emitted by all mapper calls.
        """
        # HINT: For each (key, value) in input_data, call mapper(key, value),
        # collect all emitted (out_key, out_value) pairs into a flat list.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _shuffle_phase(
        self,
        map_output: list[tuple[str, Any]],
        num_reducers: int,
    ) -> tuple[dict[int, dict[str, list[Any]]], ShuffleStats]:
        """
        Execute the shuffle phase.

        Steps:
            1. Partition: Assign each key to a reducer using hash(key) % num_reducers
            2. Sort: Within each reducer partition, sort by key
            3. Group: Group values by key within each partition

        This is the most expensive phase in real MapReduce — it requires
        transferring data across the network (all values for a given key
        must end up at the same reducer).

        Args:
            map_output: All key-value pairs from the map phase.
            num_reducers: Number of reducer partitions.

        Returns:
            Tuple of:
                - Dict mapping reducer_id to {key: [values]} for that reducer
                - ShuffleStats with statistics about the shuffle
        """
        # HINT:
        # 1. Partition: for each (key, value), compute hash(key) % num_reducers
        #    to assign to a reducer
        # 2. Group: Within each reducer, collect values by key
        #    (defaultdict(list), append values)
        # 3. Sort: Sort keys within each reducer (for deterministic output)
        # 4. Compute ShuffleStats: total pairs, per-reducer counts,
        #    largest key group (data skew indicator)
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def _reduce_phase(
        self,
        reducer: ReduceFunction,
        shuffled_data: dict[int, dict[str, list[Any]]],
    ) -> dict[str, Any]:
        """
        Execute the reduce phase.

        Apply the reducer function to each (key, [values]) group across
        all reducer partitions.

        Args:
            reducer: The reduce function (key, [values]) -> result.
            shuffled_data: Output from shuffle phase, partitioned by reducer.

        Returns:
            Dict mapping each key to its reduced result.
        """
        # HINT: For each reducer partition, for each (key, values) group,
        # call reducer(key, values) and store the result.
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def last_shuffle_stats(self) -> ShuffleStats | None:
        """Return shuffle statistics from the last run."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


# ============================================================================
# Pre-defined mapper and reducer functions for common jobs
# ============================================================================

def word_count_mapper(doc_id: str, text: str) -> list[tuple[str, int]]:
    """
    Mapper for word count: emit (word, 1) for each word in the text.

    Args:
        doc_id: Document identifier (unused in output but present as input key).
        text: The document text.

    Returns:
        List of (word, 1) pairs.
    """
    # HINT: Split text into words (lowercase), emit (word, 1) for each.
    # Handle basic punctuation stripping.
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def word_count_reducer(word: str, counts: list[int]) -> int:
    """
    Reducer for word count: sum all counts for a word.

    Args:
        word: The word being counted.
        counts: List of 1s (one per occurrence).

    Returns:
        Total count.
    """
    # HINT: return sum(counts)
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def inverted_index_mapper(doc_id: str, text: str) -> list[tuple[str, str]]:
    """
    Mapper for inverted index: emit (word, doc_id) for each unique word.

    An inverted index maps each word to the set of documents containing it.
    This is the foundation of search engines (Elasticsearch, Lucene).

    Args:
        doc_id: Document identifier.
        text: The document text.

    Returns:
        List of (word, doc_id) pairs (one per unique word in the document).
    """
    # HINT: Split text into words (lowercase), deduplicate per document,
    # emit (word, doc_id) for each unique word.
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def inverted_index_reducer(word: str, doc_ids: list[str]) -> list[str]:
    """
    Reducer for inverted index: collect all document IDs containing a word.

    Args:
        word: The word.
        doc_ids: List of document IDs containing this word.

    Returns:
        Sorted, deduplicated list of document IDs.
    """
    # HINT: return sorted(set(doc_ids))
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
