"""Tests for the Page Layout Simulator exercise."""

import pytest

from page_layout import (
    PAGE_SIZE,
    HEADER_SIZE,
    Record,
    PageIOStats,
    RowStore,
    ColumnStore,
    compare_io,
)


# --- Record Tests ---


class TestRecord:
    """Tests for the Record dataclass."""

    def test_row_size_basic(self):
        """Record size includes fixed fields + variable fields with length prefixes."""
        r = Record(id=1, name="Alice", category="books", price=9.99, quantity=5, description="A book")
        size = r.row_size()
        # id: 4 + name: 5+2 + category: 5+2 + price: 8 + quantity: 4 + description: 6+2 = 38
        assert size == 38

    def test_row_size_empty_strings(self):
        """Empty strings still have length prefixes."""
        r = Record(id=1, name="", category="", price=0.0, quantity=0, description="")
        size = r.row_size()
        # id: 4 + name: 0+2 + category: 0+2 + price: 8 + quantity: 4 + description: 0+2 = 22
        assert size == 22

    def test_row_size_long_strings(self):
        """Long strings increase row size proportionally."""
        r = Record(id=1, name="A" * 100, category="B" * 50, price=1.0, quantity=1, description="C" * 200)
        size = r.row_size()
        # id: 4 + name: 100+2 + category: 50+2 + price: 8 + quantity: 4 + description: 200+2 = 372
        assert size == 372

    def test_row_size_positive(self):
        """Row size is always positive."""
        r = Record(id=0, name="x", category="y", price=0.0, quantity=0, description="z")
        assert r.row_size() > 0


# --- PageIOStats Tests ---


class TestPageIOStats:
    """Tests for PageIOStats tracking."""

    def test_initial_stats(self):
        """Stats start at zero."""
        stats = PageIOStats()
        assert stats.pages_read == 0
        assert stats.pages_written == 0

    def test_reset(self):
        """Reset clears all counters."""
        stats = PageIOStats(pages_read=10, pages_written=5)
        stats.reset()
        assert stats.pages_read == 0
        assert stats.pages_written == 0


# --- RowStore Tests ---


class TestRowStore:
    """Tests for the row-oriented storage engine."""

    def _make_record(self, id: int, category: str = "electronics") -> Record:
        """Helper to create a test record."""
        return Record(
            id=id,
            name=f"item_{id}",
            category=category,
            price=float(id * 10),
            quantity=id,
            description=f"Description for item {id}",
        )

    def test_insert_single(self):
        """Inserting a single record works."""
        store = RowStore()
        store.insert(self._make_record(1))
        assert store.num_pages >= 1

    def test_insert_tracks_writes(self):
        """Each insert counts as a page write."""
        store = RowStore()
        store.insert(self._make_record(1))
        assert store.stats.pages_written >= 1

    def test_insert_multiple_records_same_page(self):
        """Multiple small records fit on one page."""
        store = RowStore()
        for i in range(5):
            store.insert(self._make_record(i))
        # Small records (~60 bytes each) should fit many per 8KB page
        assert store.num_pages == 1

    def test_insert_fills_pages(self):
        """Inserting many records creates multiple pages."""
        store = RowStore()
        for i in range(500):
            store.insert(self._make_record(i))
        assert store.num_pages > 1

    def test_point_lookup_found(self):
        """Point lookup returns the correct record."""
        store = RowStore()
        for i in range(100):
            store.insert(self._make_record(i))
        store.stats.reset()
        result = store.point_lookup(50)
        assert result is not None
        assert result.id == 50
        assert result.price == 500.0

    def test_point_lookup_not_found(self):
        """Point lookup returns None for missing key."""
        store = RowStore()
        for i in range(10):
            store.insert(self._make_record(i))
        store.stats.reset()
        result = store.point_lookup(999)
        assert result is None

    def test_point_lookup_counts_pages_read(self):
        """Point lookup tracks pages read."""
        store = RowStore()
        for i in range(100):
            store.insert(self._make_record(i))
        store.stats.reset()
        store.point_lookup(50)
        assert store.stats.pages_read > 0

    def test_scan_with_filter(self):
        """Scan returns matching records."""
        store = RowStore()
        categories = ["electronics", "books", "clothing"]
        for i in range(30):
            store.insert(self._make_record(i, category=categories[i % 3]))
        store.stats.reset()
        results = store.scan_with_filter("category", "books")
        assert len(results) == 10

    def test_scan_reads_all_pages(self):
        """Full scan reads every page."""
        store = RowStore()
        for i in range(500):
            store.insert(self._make_record(i))
        total_pages = store.num_pages
        store.stats.reset()
        store.scan_with_filter("category", "electronics")
        assert store.stats.pages_read == total_pages

    def test_aggregate_scan(self):
        """Aggregate scan computes correct average."""
        store = RowStore()
        # Insert 10 records with price = 10*i, all category "books"
        for i in range(1, 11):
            store.insert(self._make_record(i, category="books"))
        store.stats.reset()
        avg = store.aggregate_scan("price", "category", "books")
        # Prices: 10, 20, 30, ..., 100. Average = 55.0
        assert avg == pytest.approx(55.0)

    def test_aggregate_scan_no_match(self):
        """Aggregate scan returns 0.0 when no records match."""
        store = RowStore()
        store.insert(self._make_record(1, category="books"))
        store.stats.reset()
        avg = store.aggregate_scan("price", "category", "nonexistent")
        assert avg == 0.0

    def test_aggregate_scan_reads_all_pages(self):
        """Aggregate scan reads every page (row store has no column pruning)."""
        store = RowStore()
        for i in range(500):
            store.insert(self._make_record(i))
        total_pages = store.num_pages
        store.stats.reset()
        store.aggregate_scan("price", "category", "electronics")
        assert store.stats.pages_read == total_pages


# --- ColumnStore Tests ---


class TestColumnStore:
    """Tests for the column-oriented storage engine."""

    def _make_record(self, id: int, category: str = "electronics") -> Record:
        """Helper to create a test record."""
        return Record(
            id=id,
            name=f"item_{id}",
            category=category,
            price=float(id * 10),
            quantity=id,
            description=f"Description for item {id}",
        )

    def test_insert_single(self):
        """Inserting a single record works."""
        store = ColumnStore()
        store.insert(self._make_record(1))
        assert store.num_pages() >= 1

    def test_insert_tracks_writes(self):
        """Insertions track page writes."""
        store = ColumnStore()
        store.insert(self._make_record(1))
        # Each column gets a page write
        assert store.stats.pages_written >= 1

    def test_insert_multiple(self):
        """Multiple inserts work correctly."""
        store = ColumnStore()
        for i in range(100):
            store.insert(self._make_record(i))
        # At least some pages for each column
        for col in ColumnStore.COLUMN_SIZES:
            assert store.num_pages(col) >= 1

    def test_point_lookup_found(self):
        """Point lookup reconstructs full record from columns."""
        store = ColumnStore()
        for i in range(50):
            store.insert(self._make_record(i))
        store.stats.reset()
        result = store.point_lookup(25)
        assert result is not None
        assert result.id == 25
        assert result.price == 250.0

    def test_point_lookup_not_found(self):
        """Point lookup returns None for missing key."""
        store = ColumnStore()
        for i in range(10):
            store.insert(self._make_record(i))
        store.stats.reset()
        result = store.point_lookup(999)
        assert result is None

    def test_point_lookup_reads_all_columns(self):
        """Point lookup in column store reads from all column files."""
        store = ColumnStore()
        for i in range(100):
            store.insert(self._make_record(i))
        store.stats.reset()
        store.point_lookup(50)
        # Must read from multiple columns (at least id + other columns)
        num_columns = len(ColumnStore.COLUMN_SIZES)
        assert store.stats.pages_read >= num_columns

    def test_aggregate_scan(self):
        """Aggregate scan computes correct average."""
        store = ColumnStore()
        for i in range(1, 11):
            store.insert(self._make_record(i, category="books"))
        store.stats.reset()
        avg = store.aggregate_scan("price", "category", "books")
        assert avg == pytest.approx(55.0)

    def test_aggregate_scan_reads_only_needed_columns(self):
        """Aggregate scan reads only filter + aggregate columns, not all."""
        store = ColumnStore()
        for i in range(1000):
            store.insert(self._make_record(i))
        total_all_pages = store.num_pages()
        filter_pages = store.num_pages("category")
        agg_pages = store.num_pages("price")
        store.stats.reset()
        store.aggregate_scan("price", "category", "electronics")
        # Should read only category + price columns, not all 6
        assert store.stats.pages_read <= filter_pages + agg_pages
        assert store.stats.pages_read < total_all_pages

    def test_aggregate_scan_no_match(self):
        """Aggregate scan returns 0.0 when no records match."""
        store = ColumnStore()
        store.insert(self._make_record(1, category="books"))
        store.stats.reset()
        avg = store.aggregate_scan("price", "category", "nonexistent")
        assert avg == 0.0


# --- Comparison Tests ---


class TestCompareIO:
    """Tests comparing row store vs column store I/O characteristics."""

    def test_compare_io_returns_correct_structure(self):
        """compare_io returns the expected result structure."""
        result = compare_io(num_records=1000)
        assert "point_lookup" in result
        assert "analytical_scan" in result
        assert "row_store" in result["point_lookup"]
        assert "column_store" in result["point_lookup"]

    def test_row_store_better_for_point_lookup(self):
        """Row store reads fewer pages for point lookups than column store."""
        result = compare_io(num_records=5000)
        # Row store: scan until found (partial scan)
        # Column store: must read from ALL column files
        # For a scan without index, row store scans rows sequentially
        # Column store must reconstruct from all columns
        row_pages = result["point_lookup"]["row_store"]
        col_pages = result["point_lookup"]["column_store"]
        # Row store should read fewer or comparable pages
        # (row store stops when found; column store reads all column files)
        assert row_pages <= col_pages

    def test_column_store_better_for_analytics(self):
        """Column store reads fewer pages for analytical scans."""
        result = compare_io(num_records=5000)
        row_pages = result["analytical_scan"]["row_store"]
        col_pages = result["analytical_scan"]["column_store"]
        # Column store only reads 2 columns out of 6
        # Row store reads all columns (entire rows)
        assert col_pages < row_pages

    def test_column_store_much_better_for_analytics_at_scale(self):
        """At scale, column store advantage is significant."""
        result = compare_io(num_records=10000)
        row_pages = result["analytical_scan"]["row_store"]
        col_pages = result["analytical_scan"]["column_store"]
        # Column store should read roughly 1/3 the pages
        # (2 columns out of 6, but column pages pack more values)
        assert col_pages < row_pages * 0.7  # At least 30% fewer pages
