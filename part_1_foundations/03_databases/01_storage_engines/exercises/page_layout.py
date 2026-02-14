"""
Page Layout Simulator: Row-Oriented vs Column-Oriented Storage

System Design Connection:
    This is the fundamental decision behind ClickHouse (column) vs PostgreSQL (row).
    When designing a Real-Time Analytics Dashboard, understanding this I/O difference
    tells you why you'd choose ClickHouse for the analytics path and PostgreSQL for
    the metadata path.

    At OpenAI's scale (800M users), analytical queries over ChatGPT usage data
    run on column-oriented stores, while user session data lives in PostgreSQL's
    row-oriented heap.

Exercise:
    1. Implement row-oriented and column-oriented page storage
    2. Insert 100K records with multiple columns
    3. Compare I/O (pages read) for:
       (a) Point lookup: SELECT * WHERE id = X
       (b) Analytical scan: SELECT AVG(price) WHERE category = Y
    4. Observe why column stores dominate for analytics but lose for point lookups
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


# Constants
PAGE_SIZE = 8192  # 8 KB pages, same as PostgreSQL
HEADER_SIZE = 64  # Page header overhead


@dataclass
class Record:
    """A database record with multiple typed columns.

    Attributes:
        id: Primary key (integer, 4 bytes)
        name: Variable-length string (avg ~20 bytes)
        category: Category string (avg ~10 bytes)
        price: Price as float (8 bytes)
        quantity: Integer quantity (4 bytes)
        description: Variable-length text (avg ~50 bytes)
    """

    id: int
    name: str
    category: str
    price: float
    quantity: int
    description: str

    def row_size(self) -> int:
        """Calculate the total serialized size of this record in bytes.

        Include sizes for: id (4 bytes), name (len + 2 byte length prefix),
        category (len + 2 byte length prefix), price (8 bytes),
        quantity (4 bytes), description (len + 2 byte length prefix).

        The 2-byte length prefix is needed for variable-length fields to
        know where one field ends and the next begins.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


@dataclass
class PageIOStats:
    """Track I/O statistics for storage operations.

    Attributes:
        pages_read: Number of pages read from "disk"
        pages_written: Number of pages written to "disk"
    """

    pages_read: int = 0
    pages_written: int = 0

    def reset(self) -> None:
        """Reset all counters to zero."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class RowStore:
    """Row-oriented storage engine.

    Each page stores complete rows (all columns together).
    This is how PostgreSQL and MySQL/InnoDB store data.

    Internal structure:
        - self._pages: list of lists, each inner list contains Records
        - self._page_sizes: tracks current used bytes per page
        - self._stats: PageIOStats for tracking I/O

    HINT: When inserting, check if the current page has enough space.
    If not, create a new page. Each record must fit entirely within one page.
    """

    def __init__(self) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def stats(self) -> PageIOStats:
        """Return the I/O statistics tracker."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def num_pages(self) -> int:
        """Return the total number of pages in this store."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def insert(self, record: Record) -> None:
        """Insert a record into the row store.

        Find the last page. If the record fits (page_used + record_size <= PAGE_SIZE - HEADER_SIZE),
        append to that page. Otherwise, create a new page.

        Each insert counts as 1 page write in stats (writing the page back).

        Args:
            record: The record to insert.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def point_lookup(self, record_id: int) -> Record | None:
        """Find a record by its primary key (id).

        Scan pages sequentially until the record is found.
        Each page examined counts as 1 page read.

        In a real database, an index would avoid this scan.
        Here we simulate the worst case (no index, heap scan).

        Args:
            record_id: The primary key to search for.

        Returns:
            The matching Record, or None if not found.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def scan_with_filter(self, column: str, value: Any) -> list[Record]:
        """Scan all pages and return records matching a filter.

        Read every page and check the specified column against the value.
        Each page examined counts as 1 page read.

        This simulates: SELECT * FROM table WHERE column = value

        Args:
            column: The column name to filter on (e.g., "category").
            value: The value to match.

        Returns:
            List of matching Records.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def aggregate_scan(self, agg_column: str, filter_column: str, filter_value: Any) -> float:
        """Scan all pages, filter rows, and compute AVG on a column.

        Read every page. For each record where filter_column == filter_value,
        accumulate the value of agg_column. Return the average.
        Each page examined counts as 1 page read.

        This simulates: SELECT AVG(agg_column) FROM table WHERE filter_column = filter_value

        Args:
            agg_column: Column to aggregate (e.g., "price").
            filter_column: Column to filter on (e.g., "category").
            filter_value: Value to match in filter_column.

        Returns:
            The average value of agg_column for matching records.
            Returns 0.0 if no records match.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class ColumnStore:
    """Column-oriented storage engine.

    Each column is stored separately. A page holds values from ONE column only.
    This is how ClickHouse, DuckDB, and Parquet store data.

    Internal structure:
        - self._columns: dict mapping column_name -> list of pages,
          where each page is a list of (row_index, value) tuples
        - self._column_page_sizes: dict mapping column_name -> list of current sizes
        - self._num_records: total number of records inserted
        - self._stats: PageIOStats for tracking I/O

    HINT: When inserting a record, split it across columns.
    Each column value goes into that column's current page.
    Track row indices so you can reconstruct full records when needed.
    """

    # Column names and their per-value byte sizes for page capacity calculation
    COLUMN_SIZES: dict[str, int] = {
        "id": 4,
        "name": 22,  # avg 20 + 2 byte length prefix
        "category": 12,  # avg 10 + 2 byte length prefix
        "price": 8,
        "quantity": 4,
        "description": 52,  # avg 50 + 2 byte length prefix
    }

    def __init__(self) -> None:
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    @property
    def stats(self) -> PageIOStats:
        """Return the I/O statistics tracker."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def num_pages(self, column: str | None = None) -> int:
        """Return the number of pages.

        Args:
            column: If specified, return pages for that column only.
                    If None, return total pages across all columns.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def insert(self, record: Record) -> None:
        """Insert a record into the column store.

        Split the record into individual column values and store each
        in the corresponding column's page. If a column's current page
        is full, create a new page for that column.

        Each column written counts as 1 page write in stats.

        Args:
            record: The record to insert.

        HINT: For each column, check if the current page has room.
        Use COLUMN_SIZES[column] for the per-value size estimate.
        Available space per page = PAGE_SIZE - HEADER_SIZE.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def point_lookup(self, record_id: int) -> Record | None:
        """Find a record by its primary key (id).

        In a column store, a point lookup requires reading from EVERY column
        to reconstruct the full row. First, find the row index in the id column,
        then read the corresponding value from each other column.

        Each page read from any column counts as 1 page read.

        Args:
            record_id: The primary key to search for.

        Returns:
            The reconstructed Record, or None if not found.

        HINT: Scan the "id" column pages to find the row_index.
        Then for each other column, find the page containing that row_index.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def aggregate_scan(self, agg_column: str, filter_column: str, filter_value: Any) -> float:
        """Scan column pages, filter, and compute AVG.

        Only reads the filter_column and agg_column pages — NOT all columns.
        This is the key advantage of column stores for analytical queries.

        Step 1: Scan filter_column pages to find matching row indices.
        Step 2: Scan agg_column pages to get values for matching row indices.
        Step 3: Compute and return the average.

        Each page read counts as 1 page read.

        Args:
            agg_column: Column to aggregate (e.g., "price").
            filter_column: Column to filter on (e.g., "category").
            filter_value: Value to match in filter_column.

        Returns:
            The average value for matching records.
            Returns 0.0 if no records match.

        HINT: This should read ONLY 2 columns worth of pages,
        not all 6 columns. That's the column store advantage.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def compare_io(num_records: int = 100_000) -> dict[str, dict[str, int]]:
    """Insert records and compare I/O between row and column stores.

    Generate num_records with realistic data, insert into both stores,
    then run point lookup and analytical scan queries. Return the
    page read counts for comparison.

    Args:
        num_records: Number of records to insert.

    Returns:
        Dict with structure:
        {
            "point_lookup": {"row_store": pages_read, "column_store": pages_read},
            "analytical_scan": {"row_store": pages_read, "column_store": pages_read},
        }

    HINT: Generate records with categories from a small set (e.g., 10 categories)
    and realistic sizes. After inserting, reset stats before each query type.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
