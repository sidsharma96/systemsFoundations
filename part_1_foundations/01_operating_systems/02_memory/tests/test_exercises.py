"""
Tests for Module 01: Operating Systems — Memory Exercises.

These tests define the specification for the page_table_walker exercise.
They are FULLY IMPLEMENTED — the learner implements the exercise stubs
to make these tests pass.

Note: The memory_allocator.c exercise is tested separately via a C test
harness or manual compilation. These tests focus on the Python exercise.
"""

import math

import pytest

from exercises.page_table_walker import (
    TLB,
    TLBEntry,
    TwoLevelPageTable,
    PageTableEntry,
    MMU,
    TranslationResult,
    AccessPatternStats,
    generate_sequential_addresses,
    generate_random_addresses,
    generate_strided_addresses,
    compare_access_patterns,
)


# ---------------------------------------------------------------------------
# TLB Tests
# ---------------------------------------------------------------------------


class TestTLB:
    """Tests for the Translation Lookaside Buffer."""

    @pytest.fixture
    def small_tlb(self) -> TLB:
        """A small TLB with 4 entries for easy testing."""
        return TLB(num_entries=4)

    @pytest.fixture
    def standard_tlb(self) -> TLB:
        """A standard-sized TLB."""
        return TLB(num_entries=64)

    def test_empty_lookup_returns_none(self, small_tlb):
        """Looking up in an empty TLB returns None (miss)."""
        assert small_tlb.lookup(0) is None
        assert small_tlb.lookup(100) is None

    def test_insert_and_lookup(self, small_tlb):
        """Inserted entries can be found."""
        small_tlb.insert(vpn=10, pfn=42)
        assert small_tlb.lookup(10) == 42

    def test_insert_multiple(self, small_tlb):
        """Multiple entries can coexist."""
        small_tlb.insert(vpn=1, pfn=100)
        small_tlb.insert(vpn=2, pfn=200)
        small_tlb.insert(vpn=3, pfn=300)

        assert small_tlb.lookup(1) == 100
        assert small_tlb.lookup(2) == 200
        assert small_tlb.lookup(3) == 300

    def test_miss_for_unknown_vpn(self, small_tlb):
        """Looking up a VPN that was never inserted returns None."""
        small_tlb.insert(vpn=1, pfn=100)
        assert small_tlb.lookup(99) is None

    def test_lru_eviction(self, small_tlb):
        """When TLB is full, least recently used entry is evicted."""
        # Fill the 4-entry TLB
        small_tlb.insert(vpn=1, pfn=10)
        small_tlb.insert(vpn=2, pfn=20)
        small_tlb.insert(vpn=3, pfn=30)
        small_tlb.insert(vpn=4, pfn=40)

        # Access VPN 1 to make it recently used
        small_tlb.lookup(1)

        # Insert VPN 5 — should evict VPN 2 (least recently used)
        evicted = small_tlb.insert(vpn=5, pfn=50)
        assert evicted is not None
        assert evicted[0] == 2  # VPN 2 was evicted
        assert evicted[1] == 20  # PFN 20

        # VPN 2 should be gone, VPN 1 should still be there
        assert small_tlb.lookup(2) is None
        assert small_tlb.lookup(1) == 10

    def test_insert_returns_none_when_not_full(self, small_tlb):
        """No eviction when TLB has free entries."""
        result = small_tlb.insert(vpn=1, pfn=10)
        assert result is None

    def test_flush_invalidates_all(self, small_tlb):
        """Flushing invalidates all entries."""
        small_tlb.insert(vpn=1, pfn=10)
        small_tlb.insert(vpn=2, pfn=20)

        small_tlb.flush()

        assert small_tlb.lookup(1) is None
        assert small_tlb.lookup(2) is None

    def test_invalidate_specific_entry(self, small_tlb):
        """Invalidating a specific VPN removes only that entry."""
        small_tlb.insert(vpn=1, pfn=10)
        small_tlb.insert(vpn=2, pfn=20)

        small_tlb.invalidate(1)

        assert small_tlb.lookup(1) is None
        assert small_tlb.lookup(2) == 20

    def test_invalidate_nonexistent_is_noop(self, small_tlb):
        """Invalidating a VPN not in the TLB does nothing."""
        small_tlb.insert(vpn=1, pfn=10)
        small_tlb.invalidate(99)  # Not in TLB
        assert small_tlb.lookup(1) == 10

    def test_insert_after_flush_works(self, small_tlb):
        """TLB works correctly after a flush."""
        small_tlb.insert(vpn=1, pfn=10)
        small_tlb.flush()
        small_tlb.insert(vpn=2, pfn=20)
        assert small_tlb.lookup(2) == 20

    def test_overwrite_existing_vpn(self, small_tlb):
        """Inserting same VPN again updates the PFN."""
        small_tlb.insert(vpn=1, pfn=10)
        small_tlb.insert(vpn=1, pfn=99)
        assert small_tlb.lookup(1) == 99


# ---------------------------------------------------------------------------
# Two-Level Page Table Tests
# ---------------------------------------------------------------------------


class TestTwoLevelPageTable:
    """Tests for the two-level page table."""

    @pytest.fixture
    def page_table(self) -> TwoLevelPageTable:
        """Default page table with 4KB pages."""
        return TwoLevelPageTable(page_size=4096, pd_bits=10, pt_bits=10)

    def test_map_and_translate(self, page_table):
        """Mapping a page and translating returns the correct physical address."""
        page_table.map_page(vpn=0, pfn=42)

        # Virtual address 0x00000100 → VPN 0, offset 0x100
        phys_addr, accesses = page_table.translate(0x100)
        assert phys_addr == (42 << 12) | 0x100
        assert accesses == 2  # PD read + PT read

    def test_translate_unmapped_returns_none(self, page_table):
        """Translating an unmapped address returns None (page fault)."""
        phys_addr, accesses = page_table.translate(0x1000)
        assert phys_addr is None
        assert accesses == 2  # Still reads PD + PT (or just PD if not allocated)

    def test_multiple_mappings(self, page_table):
        """Multiple pages can be mapped simultaneously."""
        page_table.map_page(vpn=0, pfn=10)
        page_table.map_page(vpn=1, pfn=20)
        page_table.map_page(vpn=1000, pfn=30)

        phys0, _ = page_table.translate(0)        # VPN 0, offset 0
        phys1, _ = page_table.translate(4096)      # VPN 1, offset 0
        phys1000, _ = page_table.translate(1000 * 4096 + 512)  # VPN 1000, offset 512

        assert phys0 == 10 << 12
        assert phys1 == 20 << 12
        assert phys1000 == (30 << 12) | 512

    def test_offset_preserved(self, page_table):
        """The offset portion of the address is preserved in translation."""
        page_table.map_page(vpn=0, pfn=42)

        for offset in [0, 1, 100, 2048, 4095]:
            phys, _ = page_table.translate(offset)
            assert phys & 0xFFF == offset

    def test_unmap_page(self, page_table):
        """Unmapping a page makes it inaccessible."""
        page_table.map_page(vpn=5, pfn=50)

        pfn = page_table.unmap_page(5)
        assert pfn == 50

        phys, _ = page_table.translate(5 * 4096)
        assert phys is None

    def test_unmap_nonexistent_returns_none(self, page_table):
        """Unmapping a page that was never mapped returns None."""
        assert page_table.unmap_page(999) is None

    def test_get_mapped_pages(self, page_table):
        """get_mapped_pages returns all current mappings."""
        page_table.map_page(vpn=0, pfn=10)
        page_table.map_page(vpn=5, pfn=50)
        page_table.map_page(vpn=100, pfn=1000)

        mapped = page_table.get_mapped_pages()
        assert len(mapped) == 3
        mapped_dict = dict(mapped)
        assert mapped_dict[0] == 10
        assert mapped_dict[5] == 50
        assert mapped_dict[100] == 1000

    def test_different_pd_entries(self, page_table):
        """Pages in different page directory entries work correctly."""
        # VPN 0 and VPN 1024 are in different PD entries (with 10-bit PT index)
        page_table.map_page(vpn=0, pfn=1)
        page_table.map_page(vpn=1024, pfn=2)

        phys0, _ = page_table.translate(0)
        phys1024, _ = page_table.translate(1024 * 4096)

        assert phys0 == 1 << 12
        assert phys1024 == 2 << 12

    def test_page_table_walk_accesses(self, page_table):
        """Each translation requires exactly 2 memory accesses."""
        page_table.map_page(vpn=0, pfn=1)
        _, accesses = page_table.translate(0)
        assert accesses == 2


# ---------------------------------------------------------------------------
# MMU Tests (TLB + Page Table integration)
# ---------------------------------------------------------------------------


class TestMMU:
    """Tests for the Memory Management Unit."""

    @pytest.fixture
    def setup_mmu(self):
        """Create an MMU with a page table that has some mappings."""
        pt = TwoLevelPageTable(page_size=4096, pd_bits=10, pt_bits=10)
        tlb = TLB(num_entries=4)

        # Map 10 pages
        for vpn in range(10):
            pt.map_page(vpn=vpn, pfn=vpn + 100)

        mmu = MMU(page_table=pt, tlb=tlb)
        return mmu, pt, tlb

    def test_first_access_is_tlb_miss(self, setup_mmu):
        """First access to a page is always a TLB miss."""
        mmu, _, _ = setup_mmu
        result = mmu.translate(0)

        assert result.tlb_hit is False
        assert result.page_fault is False
        assert result.page_table_accesses == 2
        assert result.physical_address is not None

    def test_second_access_is_tlb_hit(self, setup_mmu):
        """Second access to the same page is a TLB hit."""
        mmu, _, _ = setup_mmu

        # First access — miss
        mmu.translate(0)

        # Second access to same page — hit
        result = mmu.translate(100)  # Same page (VPN 0), different offset
        assert result.tlb_hit is True
        assert result.page_table_accesses == 0

    def test_page_fault_on_unmapped(self, setup_mmu):
        """Accessing an unmapped page results in a page fault."""
        mmu, _, _ = setup_mmu
        result = mmu.translate(999 * 4096)  # VPN 999, not mapped

        assert result.page_fault is True
        assert result.physical_address is None

    def test_page_fault_handler(self):
        """Page fault handler can map pages on demand."""
        pt = TwoLevelPageTable(page_size=4096, pd_bits=10, pt_bits=10)
        tlb = TLB(num_entries=4)

        def handle_fault(vpn: int) -> int:
            pfn = vpn + 500
            pt.map_page(vpn=vpn, pfn=pfn)
            return pfn

        mmu = MMU(page_table=pt, tlb=tlb, page_fault_handler=handle_fault)

        # Access unmapped page — should trigger handler
        result = mmu.translate(0)
        assert result.page_fault is True
        assert result.physical_address == 500 << 12  # PFN 500, offset 0

        # Second access should be TLB hit
        result2 = mmu.translate(100)
        assert result2.tlb_hit is True

    def test_access_memory_stats(self, setup_mmu):
        """access_memory collects correct statistics."""
        mmu, _, _ = setup_mmu

        # Sequential access within 2 pages
        addresses = [i for i in range(0, 8192, 4)]  # 2048 accesses in 2 pages
        stats = mmu.access_memory(addresses)

        assert stats.total_accesses == 2048
        assert stats.tlb_misses == 2  # First access to each page
        assert stats.tlb_hits == 2046
        assert stats.page_faults == 0
        assert stats.tlb_hit_rate == pytest.approx(2046 / 2048, abs=0.001)

    def test_reset_stats(self, setup_mmu):
        """reset_stats clears all counters."""
        mmu, _, _ = setup_mmu

        mmu.translate(0)
        mmu.translate(4096)

        mmu.reset_stats()
        stats = mmu.access_memory([0])
        assert stats.total_accesses == 1


# ---------------------------------------------------------------------------
# Access Pattern Generator Tests
# ---------------------------------------------------------------------------


class TestAddressGenerators:
    """Tests for address generation functions."""

    def test_sequential_addresses(self):
        """Sequential addresses are contiguous."""
        addrs = generate_sequential_addresses(start=0, count=100, stride=1)
        assert len(addrs) == 100
        assert addrs[0] == 0
        assert addrs[1] == 1
        assert addrs[99] == 99

    def test_sequential_with_stride(self):
        """Strided sequential addresses step correctly."""
        addrs = generate_sequential_addresses(start=0, count=5, stride=4096)
        assert len(addrs) == 5
        assert addrs[0] == 0
        assert addrs[1] == 4096
        assert addrs[4] == 4 * 4096

    def test_random_addresses_count(self):
        """Random addresses have the correct count."""
        addrs = generate_random_addresses(address_range=1000000, count=500)
        assert len(addrs) == 500

    def test_random_addresses_in_range(self):
        """Random addresses are within the specified range."""
        addrs = generate_random_addresses(address_range=1000, count=100)
        for addr in addrs:
            assert 0 <= addr < 1000

    def test_random_addresses_deterministic(self):
        """Same seed produces same addresses."""
        addrs1 = generate_random_addresses(address_range=1000000, count=100, seed=42)
        addrs2 = generate_random_addresses(address_range=1000000, count=100, seed=42)
        assert addrs1 == addrs2

    def test_random_different_seeds(self):
        """Different seeds produce different addresses."""
        addrs1 = generate_random_addresses(address_range=1000000, count=100, seed=42)
        addrs2 = generate_random_addresses(address_range=1000000, count=100, seed=99)
        assert addrs1 != addrs2

    def test_strided_addresses(self):
        """Strided addresses step by the given stride."""
        addrs = generate_strided_addresses(start=0, count=5, stride=8192)
        assert len(addrs) == 5
        assert addrs[0] == 0
        assert addrs[1] == 8192
        assert addrs[4] == 4 * 8192


# ---------------------------------------------------------------------------
# Access Pattern Comparison Tests
# ---------------------------------------------------------------------------


class TestAccessPatternComparison:
    """Tests for comparing access patterns via TLB hit rates."""

    @pytest.fixture
    def mapped_page_table(self) -> TwoLevelPageTable:
        """A page table with 256 mapped pages (1MB of virtual space)."""
        pt = TwoLevelPageTable(page_size=4096, pd_bits=10, pt_bits=10)
        for vpn in range(256):
            pt.map_page(vpn=vpn, pfn=vpn)
        return pt

    def test_sequential_has_high_hit_rate(self, mapped_page_table):
        """Sequential access should have very high TLB hit rate."""
        tlb = TLB(num_entries=64)
        mmu = MMU(page_table=mapped_page_table, tlb=tlb)

        # Sequential access: many accesses per page → high hit rate
        addresses = generate_sequential_addresses(start=0, count=10000, stride=1)
        stats = mmu.access_memory(addresses)

        # With 4KB pages, ~4096 accesses per page → very high hit rate
        assert stats.tlb_hit_rate > 0.95

    def test_random_has_lower_hit_rate(self, mapped_page_table):
        """Random access should have lower TLB hit rate than sequential."""
        # Sequential
        tlb_seq = TLB(num_entries=64)
        mmu_seq = MMU(page_table=mapped_page_table, tlb=tlb_seq)
        addrs_seq = generate_sequential_addresses(start=0, count=10000, stride=1)
        stats_seq = mmu_seq.access_memory(addrs_seq)

        # Random
        tlb_rand = TLB(num_entries=64)
        mmu_rand = MMU(page_table=mapped_page_table, tlb=tlb_rand)
        addrs_rand = generate_random_addresses(
            address_range=256 * 4096, count=10000, seed=42
        )
        stats_rand = mmu_rand.access_memory(addrs_rand)

        assert stats_seq.tlb_hit_rate > stats_rand.tlb_hit_rate

    def test_strided_cross_page_is_bad(self, mapped_page_table):
        """Strided access crossing page boundaries on every access has poor TLB behavior."""
        tlb = TLB(num_entries=4)  # Very small TLB
        mmu = MMU(page_table=mapped_page_table, tlb=tlb)

        # Stride = page_size means every access is a different page
        addresses = generate_strided_addresses(
            start=0, count=100, stride=4096
        )
        stats = mmu.access_memory(addresses)

        # With 4-entry TLB and 100 different pages, hit rate is very low
        # After first 4 pages fill the TLB, subsequent accesses may still miss
        assert stats.tlb_hit_rate < 0.5

    def test_compare_access_patterns(self, mapped_page_table):
        """compare_access_patterns returns results for all patterns."""
        results = compare_access_patterns(
            page_table=mapped_page_table,
            tlb_entries=64,
            num_accesses=1000
        )

        assert "sequential" in results or len(results) >= 2
        # Should have multiple patterns
        assert len(results) >= 2

        # All results should have the expected structure
        for name, stats in results.items():
            assert stats.total_accesses > 0
            assert 0.0 <= stats.tlb_hit_rate <= 1.0
            assert stats.effective_access_time_ns > 0

    def test_effective_access_time_formula(self, mapped_page_table):
        """Effective access time follows the weighted average formula."""
        tlb = TLB(num_entries=64)
        mmu = MMU(page_table=mapped_page_table, tlb=tlb)

        addresses = generate_sequential_addresses(start=0, count=100, stride=1)
        stats = mmu.access_memory(addresses)

        # Verify the formula:
        # time = (hits * 1) + ((misses - faults) * 40) + (faults * 5000)
        # effective = time / total
        expected_time = (
            stats.tlb_hits * 1.0
            + (stats.tlb_misses - stats.page_faults) * 40.0
            + stats.page_faults * 5000.0
        )
        expected_effective = expected_time / stats.total_accesses
        assert stats.effective_access_time_ns == pytest.approx(
            expected_effective, rel=0.01
        )

    def test_larger_tlb_improves_hit_rate(self, mapped_page_table):
        """A larger TLB should improve hit rate for random access."""
        addrs = generate_random_addresses(
            address_range=256 * 4096, count=5000, seed=42
        )

        # Small TLB
        tlb_small = TLB(num_entries=8)
        mmu_small = MMU(page_table=mapped_page_table, tlb=tlb_small)
        stats_small = mmu_small.access_memory(addrs)

        # Large TLB
        tlb_large = TLB(num_entries=256)
        mmu_large = MMU(page_table=mapped_page_table, tlb=tlb_large)
        stats_large = mmu_large.access_memory(addrs)

        assert stats_large.tlb_hit_rate >= stats_small.tlb_hit_rate
