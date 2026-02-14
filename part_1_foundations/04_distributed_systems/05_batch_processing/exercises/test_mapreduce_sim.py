"""
Tests for the MapReduce Framework Simulator exercise.

These tests define the spec for a simplified MapReduce engine with map,
shuffle, and reduce phases. The learner must implement the engine and
pre-defined mapper/reducer functions to pass all tests.

System Design Connection:
    Understanding MapReduce internals is essential for debugging Spark jobs,
    reasoning about data skew in shuffle-heavy pipelines, and designing
    distributed batch systems. The shuffle phase tested here is the #1 source
    of performance problems in production data pipelines at companies like
    Netflix, Uber, and LinkedIn.
"""

import pytest

from mapreduce_sim import (
    MapReduceEngine,
    MapReduceJob,
    ShuffleStats,
    word_count_mapper,
    word_count_reducer,
    inverted_index_mapper,
    inverted_index_reducer,
)


# ==========================================================================
# Word Count Mapper Tests
# ==========================================================================


def test_word_count_mapper_basic():
    """Mapper emits (word, 1) for each word, including duplicates."""
    result = word_count_mapper("doc1", "hello world hello")
    assert result == [("hello", 1), ("world", 1), ("hello", 1)]


def test_word_count_mapper_empty_string():
    """Empty document produces no mapper output."""
    result = word_count_mapper("doc1", "")
    assert result == []


def test_word_count_mapper_lowercase():
    """Mapper converts words to lowercase."""
    result = word_count_mapper("doc1", "Hello WORLD hELLo")
    assert result == [("hello", 1), ("world", 1), ("hello", 1)]


def test_word_count_mapper_strips_periods():
    """Mapper strips trailing periods from words."""
    result = word_count_mapper("doc1", "end. sentence.")
    words = [pair[0] for pair in result]
    assert "end" in words
    assert "sentence" in words
    assert "end." not in words
    assert "sentence." not in words


def test_word_count_mapper_strips_commas():
    """Mapper strips commas from words."""
    result = word_count_mapper("doc1", "one, two, three")
    words = [pair[0] for pair in result]
    assert "one" in words
    assert "two" in words
    assert "three" in words
    # No word should contain a comma
    for word, count in result:
        assert "," not in word


def test_word_count_mapper_all_counts_are_one():
    """Every emitted value is 1."""
    result = word_count_mapper("doc1", "the quick brown fox jumps")
    for word, count in result:
        assert count == 1


def test_word_count_mapper_preserves_word_order():
    """Mapper emits words in the order they appear."""
    result = word_count_mapper("doc1", "alpha beta gamma")
    words = [pair[0] for pair in result]
    assert words == ["alpha", "beta", "gamma"]


# ==========================================================================
# Word Count Reducer Tests
# ==========================================================================


def test_word_count_reducer_sums_counts():
    """Reducer sums all counts for a word."""
    assert word_count_reducer("hello", [1, 1, 1]) == 3


def test_word_count_reducer_single_count():
    """Single occurrence returns 1."""
    assert word_count_reducer("rare", [1]) == 1


def test_word_count_reducer_large_count():
    """Reducer handles large lists of counts."""
    assert word_count_reducer("the", [1] * 1000) == 1000


# ==========================================================================
# Inverted Index Mapper Tests
# ==========================================================================


def test_inverted_index_mapper_unique_words_only():
    """Mapper emits each unique word only once per document, even if repeated."""
    result = inverted_index_mapper("d1", "the cat and the dog")
    # "the" appears twice in text but should only emit once
    words = [pair[0] for pair in result]
    assert words.count("the") == 1
    assert words.count("cat") == 1
    assert words.count("and") == 1
    assert words.count("dog") == 1
    assert len(result) == 4


def test_inverted_index_mapper_doc_id_in_values():
    """All emitted values are the doc_id."""
    result = inverted_index_mapper("d1", "the cat and the dog")
    for word, doc_id in result:
        assert doc_id == "d1"


def test_inverted_index_mapper_lowercase():
    """Mapper converts words to lowercase."""
    result = inverted_index_mapper("d1", "Hello WORLD")
    words = [pair[0] for pair in result]
    assert "hello" in words
    assert "world" in words
    assert "Hello" not in words
    assert "WORLD" not in words


def test_inverted_index_mapper_empty_doc():
    """Empty document produces no mapper output."""
    result = inverted_index_mapper("d1", "")
    assert result == []


# ==========================================================================
# Inverted Index Reducer Tests
# ==========================================================================


def test_inverted_index_reducer_sorts_and_deduplicates():
    """Reducer returns sorted, deduplicated list of doc IDs."""
    result = inverted_index_reducer("cat", ["d1", "d3", "d1", "d2"])
    assert result == ["d1", "d2", "d3"]


def test_inverted_index_reducer_single_doc():
    """Single document ID returned as-is in a list."""
    result = inverted_index_reducer("rare", ["d5"])
    assert result == ["d5"]


def test_inverted_index_reducer_already_sorted():
    """Reducer works even when input is already sorted and unique."""
    result = inverted_index_reducer("word", ["d1", "d2", "d3"])
    assert result == ["d1", "d2", "d3"]


def test_inverted_index_reducer_all_duplicates():
    """Reducer deduplicates when all entries are the same."""
    result = inverted_index_reducer("word", ["d1", "d1", "d1"])
    assert result == ["d1"]


# ==========================================================================
# MapReduceEngine - Word Count End-to-End
# ==========================================================================


def test_word_count_end_to_end():
    """Full word count pipeline produces correct counts."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
        num_reducers=3,
    )
    input_data = [
        ("doc1", "hello world"),
        ("doc2", "hello foo"),
        ("doc3", "world foo bar"),
    ]
    result = engine.run(job, input_data)
    assert result["hello"] == 2
    assert result["world"] == 2
    assert result["foo"] == 2
    assert result["bar"] == 1


def test_word_count_end_to_end_single_doc_repeated():
    """Single document with repeated words counts correctly."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
    )
    input_data = [("doc1", "the the the")]
    result = engine.run(job, input_data)
    assert result["the"] == 3


def test_word_count_end_to_end_no_overlap():
    """Documents with no overlapping words produce count=1 for each."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
    )
    input_data = [
        ("doc1", "alpha"),
        ("doc2", "beta"),
        ("doc3", "gamma"),
    ]
    result = engine.run(job, input_data)
    assert result == {"alpha": 1, "beta": 1, "gamma": 1}


# ==========================================================================
# MapReduceEngine - Inverted Index End-to-End
# ==========================================================================


def test_inverted_index_end_to_end():
    """Full inverted index pipeline produces correct postings lists."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="inverted_index",
        mapper=inverted_index_mapper,
        reducer=inverted_index_reducer,
        num_reducers=3,
    )
    input_data = [
        ("d1", "cat dog"),
        ("d2", "dog fish"),
        ("d3", "cat fish bird"),
    ]
    result = engine.run(job, input_data)
    assert result["cat"] == ["d1", "d3"]
    assert result["dog"] == ["d1", "d2"]
    assert result["fish"] == ["d2", "d3"]
    assert result["bird"] == ["d3"]


def test_inverted_index_end_to_end_single_word():
    """Word appearing in all documents lists all doc IDs."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="inverted_index",
        mapper=inverted_index_mapper,
        reducer=inverted_index_reducer,
    )
    input_data = [
        ("d1", "common"),
        ("d2", "common extra"),
        ("d3", "common"),
    ]
    result = engine.run(job, input_data)
    assert result["common"] == ["d1", "d2", "d3"]


# ==========================================================================
# MapReduceEngine - Shuffle Stats
# ==========================================================================


def test_shuffle_stats_populated_after_run():
    """After running a job, last_shuffle_stats is not None."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
        num_reducers=3,
    )
    input_data = [("doc1", "hello world"), ("doc2", "hello")]
    engine.run(job, input_data)
    stats = engine.last_shuffle_stats
    assert stats is not None
    assert isinstance(stats, ShuffleStats)


def test_shuffle_stats_total_kv_pairs():
    """total_kv_pairs matches the number of mapper outputs."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
        num_reducers=3,
    )
    # "hello world" -> 2 pairs, "hello" -> 1 pair, "world foo" -> 2 pairs = 5 total
    input_data = [
        ("doc1", "hello world"),
        ("doc2", "hello"),
        ("doc3", "world foo"),
    ]
    engine.run(job, input_data)
    stats = engine.last_shuffle_stats
    assert stats.total_kv_pairs == 5


def test_shuffle_stats_largest_key_group():
    """largest_key_group identifies the most frequent word."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
        num_reducers=3,
    )
    # "hello" appears 3 times (once per doc), others appear less
    input_data = [
        ("doc1", "hello world"),
        ("doc2", "hello foo"),
        ("doc3", "hello bar"),
    ]
    engine.run(job, input_data)
    stats = engine.last_shuffle_stats
    assert stats.largest_key_group == "hello"
    assert stats.largest_key_count == 3


def test_shuffle_stats_pairs_per_reducer():
    """pairs_per_reducer sums to total_kv_pairs."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
        num_reducers=3,
    )
    input_data = [
        ("doc1", "alpha beta gamma delta"),
        ("doc2", "alpha epsilon"),
    ]
    engine.run(job, input_data)
    stats = engine.last_shuffle_stats
    total_from_reducers = sum(stats.pairs_per_reducer.values())
    assert total_from_reducers == stats.total_kv_pairs


def test_shuffle_stats_unique_keys_per_reducer():
    """unique_keys_per_reducer sums to total unique keys across all reducers."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
        num_reducers=3,
    )
    input_data = [
        ("doc1", "a b c d e"),
    ]
    engine.run(job, input_data)
    stats = engine.last_shuffle_stats
    total_unique = sum(stats.unique_keys_per_reducer.values())
    # 5 unique words distributed across reducers
    assert total_unique == 5


def test_shuffle_stats_none_before_run():
    """Before any run, last_shuffle_stats is None."""
    engine = MapReduceEngine()
    assert engine.last_shuffle_stats is None


# ==========================================================================
# MapReduceEngine - Map Phase
# ==========================================================================


def test_map_phase_produces_flat_list():
    """_map_phase produces a flat list of (word, 1) pairs."""
    engine = MapReduceEngine()
    input_data = [("doc1", "hello world")]
    result = engine._map_phase(word_count_mapper, input_data)
    assert result == [("hello", 1), ("world", 1)]


def test_map_phase_multiple_docs():
    """_map_phase combines output from all documents."""
    engine = MapReduceEngine()
    input_data = [
        ("doc1", "hello"),
        ("doc2", "world"),
    ]
    result = engine._map_phase(word_count_mapper, input_data)
    assert ("hello", 1) in result
    assert ("world", 1) in result
    assert len(result) == 2


def test_map_phase_preserves_all_duplicates():
    """_map_phase does not deduplicate — all mapper emissions are kept."""
    engine = MapReduceEngine()
    input_data = [
        ("doc1", "hello hello"),
        ("doc2", "hello"),
    ]
    result = engine._map_phase(word_count_mapper, input_data)
    hello_pairs = [pair for pair in result if pair[0] == "hello"]
    assert len(hello_pairs) == 3


def test_map_phase_empty_input():
    """_map_phase with no input produces empty list."""
    engine = MapReduceEngine()
    result = engine._map_phase(word_count_mapper, [])
    assert result == []


# ==========================================================================
# MapReduceEngine - Shuffle Phase
# ==========================================================================


def test_shuffle_phase_deterministic_assignment():
    """Same key always goes to the same reducer."""
    engine = MapReduceEngine()
    map_output = [("hello", 1), ("world", 1), ("hello", 1), ("world", 1)]
    shuffled, stats = engine._shuffle_phase(map_output, num_reducers=3)

    # Find which reducer has "hello" and "world"
    hello_reducer = None
    world_reducer = None
    for reducer_id, key_groups in shuffled.items():
        if "hello" in key_groups:
            hello_reducer = reducer_id
        if "world" in key_groups:
            world_reducer = reducer_id

    assert hello_reducer is not None, "hello must be assigned to a reducer"
    assert world_reducer is not None, "world must be assigned to a reducer"

    # Run again — same assignment
    shuffled2, _ = engine._shuffle_phase(map_output, num_reducers=3)
    for reducer_id, key_groups in shuffled2.items():
        if "hello" in key_groups:
            assert reducer_id == hello_reducer
        if "world" in key_groups:
            assert reducer_id == world_reducer


def test_shuffle_phase_groups_values_by_key():
    """Values for the same key are grouped together within a reducer."""
    engine = MapReduceEngine()
    map_output = [("hello", 1), ("hello", 1), ("hello", 1)]
    shuffled, stats = engine._shuffle_phase(map_output, num_reducers=3)

    # Find the reducer containing "hello"
    for reducer_id, key_groups in shuffled.items():
        if "hello" in key_groups:
            assert key_groups["hello"] == [1, 1, 1]
            break
    else:
        pytest.fail("hello not found in any reducer")


def test_shuffle_phase_partitions_keys_across_reducers():
    """Keys are distributed across reducers via hash partitioning."""
    engine = MapReduceEngine()
    # Use many distinct keys to increase chance of distribution
    map_output = [(f"word_{i}", 1) for i in range(20)]
    shuffled, stats = engine._shuffle_phase(map_output, num_reducers=3)

    # At least 2 of 3 reducers should have some keys (probabilistic but safe
    # with 20 distinct keys)
    non_empty_reducers = sum(1 for r in shuffled.values() if len(r) > 0)
    assert non_empty_reducers >= 2


def test_shuffle_phase_returns_shuffle_stats():
    """Shuffle phase returns a ShuffleStats instance."""
    engine = MapReduceEngine()
    map_output = [("a", 1), ("b", 1), ("a", 1)]
    _, stats = engine._shuffle_phase(map_output, num_reducers=2)
    assert isinstance(stats, ShuffleStats)
    assert stats.total_kv_pairs == 3


def test_shuffle_phase_hash_based_partitioning():
    """Keys are assigned to reducers via hash(key) % num_reducers."""
    engine = MapReduceEngine()
    map_output = [("test_key", 1)]
    expected_reducer = hash("test_key") % 5
    shuffled, _ = engine._shuffle_phase(map_output, num_reducers=5)

    assert expected_reducer in shuffled
    assert "test_key" in shuffled[expected_reducer]


# ==========================================================================
# MapReduceEngine - Reduce Phase
# ==========================================================================


def test_reduce_phase_calls_reducer_per_key():
    """Reducer is called once per unique key, collecting results."""
    engine = MapReduceEngine()
    shuffled_data = {
        0: {"hello": [1, 1, 1]},
        1: {"world": [1, 1]},
    }
    result = engine._reduce_phase(word_count_reducer, shuffled_data)
    assert result["hello"] == 3
    assert result["world"] == 2


def test_reduce_phase_across_partitions():
    """Results are collected across all reducer partitions."""
    engine = MapReduceEngine()
    shuffled_data = {
        0: {"a": [1], "b": [1, 1]},
        1: {"c": [1, 1, 1]},
        2: {},
    }
    result = engine._reduce_phase(word_count_reducer, shuffled_data)
    assert result == {"a": 1, "b": 2, "c": 3}


def test_reduce_phase_empty_partitions():
    """Empty reducer partitions produce no output."""
    engine = MapReduceEngine()
    shuffled_data = {
        0: {},
        1: {},
        2: {"only": [1]},
    }
    result = engine._reduce_phase(word_count_reducer, shuffled_data)
    assert result == {"only": 1}


def test_reduce_phase_with_inverted_index():
    """Reduce phase works with inverted index reducer."""
    engine = MapReduceEngine()
    shuffled_data = {
        0: {"cat": ["d1", "d3", "d1"]},
        1: {"dog": ["d2"]},
    }
    result = engine._reduce_phase(inverted_index_reducer, shuffled_data)
    assert result["cat"] == ["d1", "d3"]
    assert result["dog"] == ["d2"]


# ==========================================================================
# Empty Input Tests
# ==========================================================================


def test_empty_input_word_count():
    """Word count with no documents returns empty dict."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
    )
    result = engine.run(job, [])
    assert result == {}


def test_empty_document_no_mapper_output():
    """Empty document text produces no mapper output."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
    )
    result = engine.run(job, [("doc1", "")])
    assert result == {}


def test_empty_input_inverted_index():
    """Inverted index with no documents returns empty dict."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="inverted_index",
        mapper=inverted_index_mapper,
        reducer=inverted_index_reducer,
    )
    result = engine.run(job, [])
    assert result == {}


# ==========================================================================
# Single Document with Repeated Words
# ==========================================================================


def test_single_document_repeated_words():
    """'the the the' produces {'the': 3}."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
    )
    result = engine.run(job, [("doc1", "the the the")])
    assert result == {"the": 3}


def test_single_document_many_repeats():
    """Handles a large number of repetitions in one document."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
    )
    text = " ".join(["spam"] * 100)
    result = engine.run(job, [("doc1", text)])
    assert result == {"spam": 100}


# ==========================================================================
# Custom Mapper/Reducer Tests
# ==========================================================================


def test_custom_max_value_job():
    """Custom MapReduce job: find max value per key."""
    def max_mapper(key: str, value: str) -> list[tuple[str, int]]:
        """Emit (category, amount) pairs from CSV-like records."""
        parts = value.split(",")
        return [(parts[0], int(parts[1]))]

    def max_reducer(key: str, values: list[int]) -> int:
        """Return the max value for each key."""
        return max(values)

    engine = MapReduceEngine()
    job = MapReduceJob(
        name="max_per_category",
        mapper=max_mapper,
        reducer=max_reducer,
        num_reducers=2,
    )
    input_data = [
        ("r1", "fruit,10"),
        ("r2", "vegetable,5"),
        ("r3", "fruit,25"),
        ("r4", "vegetable,15"),
        ("r5", "fruit,8"),
    ]
    result = engine.run(job, input_data)
    assert result["fruit"] == 25
    assert result["vegetable"] == 15


def test_custom_collect_values_job():
    """Custom MapReduce job: collect all values per key into a sorted list."""
    def tag_mapper(key: str, value: str) -> list[tuple[str, str]]:
        """Emit (tag, item) for each tag in the item."""
        item, tags_str = value.split(":")
        return [(tag.strip(), item) for tag in tags_str.split(",")]

    def collect_reducer(key: str, values: list[str]) -> list[str]:
        """Collect and sort all values."""
        return sorted(values)

    engine = MapReduceEngine()
    job = MapReduceJob(
        name="tag_index",
        mapper=tag_mapper,
        reducer=collect_reducer,
        num_reducers=2,
    )
    input_data = [
        ("r1", "apple:fruit,red"),
        ("r2", "carrot:vegetable,orange"),
        ("r3", "tomato:fruit,red,vegetable"),
    ]
    result = engine.run(job, input_data)
    assert result["fruit"] == ["apple", "tomato"]
    assert result["red"] == ["apple", "tomato"]
    assert result["vegetable"] == sorted(["carrot", "tomato"])
    assert result["orange"] == ["carrot"]


# ==========================================================================
# MapReduceJob Dataclass Tests
# ==========================================================================


def test_job_default_num_reducers():
    """MapReduceJob defaults to 3 reducers."""
    job = MapReduceJob(
        name="test",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
    )
    assert job.num_reducers == 3


def test_job_custom_num_reducers():
    """MapReduceJob accepts custom number of reducers."""
    job = MapReduceJob(
        name="test",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
        num_reducers=10,
    )
    assert job.num_reducers == 10


# ==========================================================================
# Shuffle Stats Edge Cases
# ==========================================================================


def test_shuffle_stats_with_single_key():
    """When all mapper output has the same key, that key is the largest."""
    engine = MapReduceEngine()
    job = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
        num_reducers=3,
    )
    input_data = [("doc1", "only only only")]
    engine.run(job, input_data)
    stats = engine.last_shuffle_stats
    assert stats.largest_key_group == "only"
    assert stats.largest_key_count == 3
    assert stats.total_kv_pairs == 3


def test_shuffle_stats_updated_on_each_run():
    """Running a new job updates the shuffle stats."""
    engine = MapReduceEngine()

    # First run
    job1 = MapReduceJob(
        name="word_count",
        mapper=word_count_mapper,
        reducer=word_count_reducer,
    )
    engine.run(job1, [("doc1", "a b c")])
    stats1_total = engine.last_shuffle_stats.total_kv_pairs
    assert stats1_total == 3

    # Second run with different data
    engine.run(job1, [("doc1", "x y")])
    stats2_total = engine.last_shuffle_stats.total_kv_pairs
    assert stats2_total == 2
    assert stats2_total != stats1_total


# ==========================================================================
# Multi-reducer Correctness
# ==========================================================================


def test_different_num_reducers_same_result():
    """Changing num_reducers does not affect final word count results."""
    input_data = [
        ("doc1", "hello world"),
        ("doc2", "hello foo"),
        ("doc3", "world foo bar"),
    ]

    for num_reducers in [1, 2, 3, 5, 10]:
        engine = MapReduceEngine()
        job = MapReduceJob(
            name="word_count",
            mapper=word_count_mapper,
            reducer=word_count_reducer,
            num_reducers=num_reducers,
        )
        result = engine.run(job, input_data)
        assert result["hello"] == 2, f"Failed with num_reducers={num_reducers}"
        assert result["world"] == 2, f"Failed with num_reducers={num_reducers}"
        assert result["foo"] == 2, f"Failed with num_reducers={num_reducers}"
        assert result["bar"] == 1, f"Failed with num_reducers={num_reducers}"


def test_single_reducer_collects_all_keys():
    """With num_reducers=1, all keys go to reducer 0."""
    engine = MapReduceEngine()
    map_output = [("a", 1), ("b", 1), ("c", 1)]
    shuffled, stats = engine._shuffle_phase(map_output, num_reducers=1)
    assert 0 in shuffled
    assert set(shuffled[0].keys()) == {"a", "b", "c"}
