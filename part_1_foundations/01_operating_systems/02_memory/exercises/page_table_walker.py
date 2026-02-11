"""
Page Table Walker — Two-level page table with TLB simulation.

Build a two-level page table with a TLB cache. Simulate different memory
access patterns (sequential, random, strided) and measure TLB hit rates.

System Design Connection:
    TLB behavior directly affects database performance. When PostgreSQL does
    a sequential scan, it accesses pages in order — excellent TLB locality.
    When it does a random B-tree lookup, each node access may miss the TLB.
    This is one reason why PostgreSQL's query planner sometimes chooses a
    sequential scan over an index scan for large result sets — the TLB and
    cache locality of sequential access can outweigh the I/O savings of an
    index.

    Understanding TLB hit rates helps you reason about:
    - Why databases use huge pages (2MB) for buffer pools
    - Why sequential scans can beat index scans for large result sets
    - Why DPDK uses 1GB pages for packet buffers
    - Why vLLM's PagedAttention cares about block size
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class PageSize(Enum):
    """Supported page sizes."""
    STANDARD = 4096        # 4 KB — default on most systems
    HUGE_2MB = 2097152     # 2 MB — huge pages
    HUGE_1GB = 1073741824  # 1 GB — gigantic pages


@dataclass
class PageTableEntry:
    """A single entry in a page table.

    Attributes:
        pfn: Physical Frame Number (None if page not present).
        present: Whether the page is in physical memory.
        writable: Whether the page is writable.
        accessed: Whether the page has been read (set by hardware on access).
        dirty: Whether the page has been written (set by hardware on write).
        user: Whether the page is accessible from user mode.
    """
    pfn: Optional[int] = None
    present: bool = False
    writable: bool = True
    accessed: bool = False
    dirty: bool = False
    user: bool = True


@dataclass
class TLBEntry:
    """A single TLB cache entry.

    Attributes:
        vpn: Virtual Page Number.
        pfn: Physical Frame Number.
        valid: Whether this entry is valid.
        last_accessed: Timestamp of last access (for LRU eviction).
    """
    vpn: int = 0
    pfn: int = 0
    valid: bool = False
    last_accessed: int = 0


@dataclass
class TranslationResult:
    """Result of a single address translation.

    Attributes:
        virtual_address: The input virtual address.
        physical_address: The resulting physical address (None if page fault).
        tlb_hit: Whether the TLB contained the translation.
        page_fault: Whether the translation caused a page fault.
        page_table_accesses: Number of memory accesses for the page table walk
            (0 if TLB hit, 2 for a two-level walk).
    """
    virtual_address: int
    physical_address: Optional[int]
    tlb_hit: bool
    page_fault: bool
    page_table_accesses: int


@dataclass
class AccessPatternStats:
    """Statistics from running an access pattern through the MMU.

    Attributes:
        pattern_name: Name of the access pattern (e.g., "sequential", "random").
        total_accesses: Total number of memory accesses.
        tlb_hits: Number of TLB hits.
        tlb_misses: Number of TLB misses.
        page_faults: Number of page faults.
        tlb_hit_rate: TLB hits / total accesses.
        effective_access_time_ns: Weighted average access time in nanoseconds.
            TLB hit: ~1ns, TLB miss (cached walk): ~40ns, Page fault: ~5000ns.
    """
    pattern_name: str
    total_accesses: int
    tlb_hits: int
    tlb_misses: int
    page_faults: int
    tlb_hit_rate: float
    effective_access_time_ns: float


class TLB:
    """Translation Lookaside Buffer — a fully associative cache for translations.

    Implements a fixed-size cache of virtual-to-physical page translations
    with LRU eviction policy.

    The TLB is the single most critical performance structure in the memory
    system. A TLB hit resolves an address in ~1 cycle. A miss requires a
    page table walk (2-4 memory accesses = ~100-400 cycles).
    """

    def __init__(self, num_entries: int = 64) -> None:
        """Initialize the TLB with a fixed number of entries.

        Args:
            num_entries: Number of TLB entries (typically 64-1024).

        HINT: Create a list of TLBEntry objects. Track a global clock for
        LRU ordering.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def lookup(self, vpn: int) -> Optional[int]:
        """Look up a virtual page number in the TLB.

        Args:
            vpn: Virtual Page Number to look up.

        Returns:
            Physical Frame Number if found (TLB hit), None if not found (TLB miss).

        HINT: Search all entries for a valid entry with matching VPN.
        If found, update last_accessed for LRU tracking.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def insert(self, vpn: int, pfn: int) -> Optional[tuple[int, int]]:
        """Insert a new translation into the TLB.

        If the TLB is full, evict the least recently used entry.

        Args:
            vpn: Virtual Page Number.
            pfn: Physical Frame Number.

        Returns:
            The evicted (vpn, pfn) tuple if an eviction occurred, None otherwise.

        HINT: First check for an invalid entry to use. If all entries are
        valid, evict the one with the smallest last_accessed timestamp.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def flush(self) -> None:
        """Flush (invalidate) all TLB entries.

        Called on context switch (process changes its page table).

        HINT: Mark all entries as invalid.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def invalidate(self, vpn: int) -> None:
        """Invalidate a specific TLB entry.

        Called when a page table entry is modified (e.g., page eviction).

        Args:
            vpn: Virtual Page Number to invalidate.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class TwoLevelPageTable:
    """A two-level page table simulating x86 address translation.

    Virtual address format (simplified for simulation):
        [PD Index (10 bits) | PT Index (10 bits) | Offset (12 bits)]

    The page directory (level 1) contains pointers to page tables (level 2).
    Page tables contain the actual VPN → PFN mappings.

    This structure saves memory by only allocating page tables for address
    ranges the process actually uses.
    """

    def __init__(
        self,
        page_size: int = 4096,
        pd_bits: int = 10,
        pt_bits: int = 10
    ) -> None:
        """Initialize the two-level page table.

        Args:
            page_size: Size of a page in bytes.
            pd_bits: Number of bits for the page directory index.
            pt_bits: Number of bits for the page table index.

        HINT: The page directory is a list of Optional[list[PageTableEntry]].
        Initially all entries are None (no page tables allocated).
        Track the next available physical frame number for allocation.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def map_page(self, vpn: int, pfn: int, writable: bool = True) -> None:
        """Create a mapping from a virtual page to a physical frame.

        Args:
            vpn: Virtual Page Number.
            pfn: Physical Frame Number.
            writable: Whether the page is writable.

        HINT: Split VPN into pd_index and pt_index. If the page table for
        pd_index doesn't exist yet, allocate it. Then set the PTE.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def translate(self, virtual_address: int) -> tuple[Optional[int], int]:
        """Translate a virtual address to a physical address via page table walk.

        This simulates the hardware page table walker.

        Args:
            virtual_address: The virtual address to translate.

        Returns:
            Tuple of (physical_address, memory_accesses).
            physical_address is None if the page is not mapped (page fault).
            memory_accesses is the number of memory reads during the walk
            (1 for PD read + 1 for PT read = 2 for a two-level table).

        HINT:
        1. Extract offset = virtual_address & (page_size - 1)
        2. Extract VPN = virtual_address >> offset_bits
        3. Split VPN into pd_index and pt_index
        4. Access 1: Read page directory entry
        5. Access 2: Read page table entry
        6. If present: physical_address = (PFN << offset_bits) | offset
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def unmap_page(self, vpn: int) -> Optional[int]:
        """Remove a page mapping.

        Args:
            vpn: Virtual Page Number to unmap.

        Returns:
            The PFN that was mapped, or None if the page wasn't mapped.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def get_mapped_pages(self) -> list[tuple[int, int]]:
        """Get all currently mapped VPN → PFN pairs.

        Returns:
            List of (vpn, pfn) tuples for all mapped pages.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


class MMU:
    """Memory Management Unit — coordinates TLB and page table for translation.

    The MMU is the hardware component that translates virtual addresses to
    physical addresses. It first checks the TLB (fast path), then falls back
    to a page table walk (slow path).

    This simulation tracks hits, misses, and page faults to measure the
    effectiveness of different access patterns.
    """

    def __init__(
        self,
        page_table: TwoLevelPageTable,
        tlb: TLB,
        page_fault_handler: Optional[callable] = None
    ) -> None:
        """Initialize the MMU.

        Args:
            page_table: The page table to use for translations.
            tlb: The TLB cache.
            page_fault_handler: Optional callback for page faults.
                Takes (vpn) and returns pfn (simulates loading a page from disk).
                If None, page faults are not handled.

        HINT: Store references and initialize counters for tracking
        TLB hits, misses, and page faults.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def translate(self, virtual_address: int) -> TranslationResult:
        """Translate a virtual address through the TLB and page table.

        Fast path (TLB hit):
            1. Extract VPN from virtual address.
            2. Look up VPN in TLB.
            3. If found, compute physical address and return.

        Slow path (TLB miss):
            1. Walk the page table (2 memory accesses for two-level).
            2. If page is present, insert into TLB and return.
            3. If page is not present (page fault), call page_fault_handler.

        Args:
            virtual_address: The virtual address to translate.

        Returns:
            TranslationResult with details of the translation.
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def access_memory(self, virtual_addresses: list[int]) -> AccessPatternStats:
        """Translate a sequence of virtual addresses and collect statistics.

        Args:
            virtual_addresses: List of virtual addresses to access.

        Returns:
            AccessPatternStats with aggregate statistics.

        HINT: Translate each address, counting TLB hits, misses, and page faults.
        Calculate effective access time:
            time = (hits * 1ns) + (misses_no_fault * 40ns) + (faults * 5000ns)
            effective = time / total_accesses
        """
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")

    def reset_stats(self) -> None:
        """Reset all statistics counters."""
        raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def generate_sequential_addresses(
    start: int,
    count: int,
    stride: int = 1,
    page_size: int = 4096
) -> list[int]:
    """Generate sequential memory access addresses.

    Args:
        start: Starting virtual address.
        count: Number of addresses to generate.
        stride: Access stride in bytes (1 = every byte, page_size = every page).
        page_size: Page size for alignment calculations.

    Returns:
        List of virtual addresses.

    HINT: Sequential access has excellent TLB locality — many accesses
    hit the same page before moving to the next.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def generate_random_addresses(
    address_range: int,
    count: int,
    seed: int = 42
) -> list[int]:
    """Generate random memory access addresses.

    Args:
        address_range: Maximum virtual address (exclusive).
        count: Number of addresses to generate.
        seed: Random seed for reproducibility.

    Returns:
        List of virtual addresses.

    HINT: Random access has poor TLB locality — each access likely
    hits a different page, causing TLB misses.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def generate_strided_addresses(
    start: int,
    count: int,
    stride: int,
    page_size: int = 4096
) -> list[int]:
    """Generate strided memory access addresses.

    Used to simulate matrix column access, linked list traversal, etc.

    Args:
        start: Starting virtual address.
        count: Number of addresses to generate.
        stride: Stride between accesses in bytes.
        page_size: Page size for alignment calculations.

    Returns:
        List of virtual addresses.

    HINT: If stride > page_size, every access hits a different page.
    This models column-wise access in a row-major matrix — terrible
    TLB behavior, which is why databases store data in column format
    for analytics workloads.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def compare_access_patterns(
    page_table: TwoLevelPageTable,
    tlb_entries: int = 64,
    num_accesses: int = 10000
) -> dict[str, AccessPatternStats]:
    """Compare TLB hit rates across different access patterns.

    Sets up a page table with mapped pages, then runs sequential, random,
    and strided access patterns through the MMU.

    Args:
        page_table: A page table with pre-mapped pages.
        tlb_entries: Number of TLB entries.
        num_accesses: Number of memory accesses per pattern.

    Returns:
        Dictionary mapping pattern name to its statistics.

    HINT: For each pattern:
    1. Create a fresh TLB (to isolate measurements).
    2. Create an MMU with the shared page table and fresh TLB.
    3. Generate the access pattern addresses.
    4. Run through MMU and collect stats.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
