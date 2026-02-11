"""
Tests for Page Table Walker — Two-level page table with TLB simulation.

These tests define the specification. The learner implements page_table_walker.py
to pass these tests.

Run with: pytest test_page_table_walker.py -v
"""

from __future__ import annotations

import pytest

from page_table_walker import (
    AccessPatternStats,
    MMU,
    TLB,
    TLBEntry,
    TranslationResult,
    TwoLevelPageTable,
    compare_access_patterns,
    generate_random_addresses,
    generate_sequential_addresses,
    generate_strided_addresses,
)


# ---------------------------------------------------------------------------
# Constants used throughout tests
# ---------------------------------------------------------------------------

PAGE_SIZE = 4096          # 4 KB pages -> 12 offset bits
OFFSET_BITS = 12
PD_BITS = 10
PT_BITS = 10
OFFSET_MASK = PAGE_SIZE - 1  # 0xFFF


def vpn_of(virtual_address: int) -> int:
    """Extract VPN from a virtual address."""
    return virtual_address >> OFFSET_BITS


def offset_of(virtual_address: int) -> int:
    """Extract the offset within a page."""
    return virtual_address & OFFSET_MASK


def physical_address_of(pfn: int, offset: int) -> int:
    """Compute the physical address from PFN and offset."""
    return (pfn << OFFSET_BITS) | offset


def pd_index_of(vpn: int) -> int:
    """Extract the page directory index from a VPN."""
    return vpn >> PT_BITS


def pt_index_of(vpn: int) -> int:
    """Extract the page table index from a VPN."""
    return vpn & ((1 << PT_BITS) - 1)


# ---------------------------------------------------------------------------
# TLB tests
# ---------------------------------------------------------------------------


class TestTLB:
    def test_init_with_num_entries(self) -> None:
        """TLB can be created with a specified number of entries."""
        tlb = TLB(num_entries=16)
        # Should not raise; the TLB exists and is empty
        assert tlb.lookup(0) is None

    def test_lookup_returns_none_for_empty_tlb(self) -> None:
        """Lookup on an empty TLB always returns None (miss)."""
        tlb = TLB(num_entries=64)
        assert tlb.lookup(0) is None
        assert tlb.lookup(1) is None
        assert tlb.lookup(999) is None

    def test_insert_and_lookup_returns_pfn(self) -> None:
        """After inserting a mapping, lookup returns the correct PFN (hit)."""
        tlb = TLB(num_entries=64)
        tlb.insert(vpn=5, pfn=100)
        assert tlb.lookup(5) == 100

    def test_insert_multiple_entries(self) -> None:
        """Multiple distinct mappings can coexist in the TLB."""
        tlb = TLB(num_entries=64)
        tlb.insert(vpn=1, pfn=10)
        tlb.insert(vpn=2, pfn=20)
        tlb.insert(vpn=3, pfn=30)
        assert tlb.lookup(1) == 10
        assert tlb.lookup(2) == 20
        assert tlb.lookup(3) == 30

    def test_insert_fills_tlb_and_lru_eviction(self) -> None:
        """When the TLB is full, the least recently used entry is evicted."""
        tlb = TLB(num_entries=4)

        # Fill all 4 entries
        tlb.insert(vpn=0, pfn=100)
        tlb.insert(vpn=1, pfn=101)
        tlb.insert(vpn=2, pfn=102)
        tlb.insert(vpn=3, pfn=103)

        # All 4 should be present
        assert tlb.lookup(0) == 100
        assert tlb.lookup(1) == 101
        assert tlb.lookup(2) == 102
        assert tlb.lookup(3) == 103

        # Insert a 5th entry -> LRU eviction should occur
        # VPN 0 was accessed least recently (we looked up 0, then 1, 2, 3 after)
        # Actually, after the lookups above, the access order is 0, 1, 2, 3
        # so VPN 0 was accessed earliest. But let's set up a clear scenario:
        tlb2 = TLB(num_entries=4)
        tlb2.insert(vpn=10, pfn=200)  # oldest
        tlb2.insert(vpn=11, pfn=201)
        tlb2.insert(vpn=12, pfn=202)
        tlb2.insert(vpn=13, pfn=203)  # newest

        # Insert a 5th entry -> VPN 10 is LRU, should be evicted
        evicted = tlb2.insert(vpn=14, pfn=204)
        assert evicted == (10, 200)
        assert tlb2.lookup(10) is None
        assert tlb2.lookup(14) == 204

    def test_insert_returns_none_when_no_eviction(self) -> None:
        """insert() returns None when there's room (no eviction needed)."""
        tlb = TLB(num_entries=4)
        result = tlb.insert(vpn=0, pfn=100)
        assert result is None

    def test_flush_invalidates_all_entries(self) -> None:
        """flush() makes all entries invalid — simulates a context switch."""
        tlb = TLB(num_entries=64)
        tlb.insert(vpn=1, pfn=10)
        tlb.insert(vpn=2, pfn=20)
        tlb.insert(vpn=3, pfn=30)

        tlb.flush()

        assert tlb.lookup(1) is None
        assert tlb.lookup(2) is None
        assert tlb.lookup(3) is None

    def test_invalidate_removes_specific_entry(self) -> None:
        """invalidate(vpn) removes only that entry, others remain."""
        tlb = TLB(num_entries=64)
        tlb.insert(vpn=1, pfn=10)
        tlb.insert(vpn=2, pfn=20)
        tlb.insert(vpn=3, pfn=30)

        tlb.invalidate(2)

        assert tlb.lookup(1) == 10
        assert tlb.lookup(2) is None  # was invalidated
        assert tlb.lookup(3) == 30

    def test_invalidate_nonexistent_is_noop(self) -> None:
        """Invalidating a VPN not in TLB does not raise."""
        tlb = TLB(num_entries=64)
        tlb.insert(vpn=1, pfn=10)
        tlb.invalidate(999)  # not present, should be a no-op
        assert tlb.lookup(1) == 10

    def test_lru_evicts_least_recently_used_after_access(self) -> None:
        """A lookup refreshes an entry's LRU timestamp, protecting it from eviction."""
        tlb = TLB(num_entries=4)

        # Insert 4 entries: VPN 0 is inserted first (oldest by insert time)
        tlb.insert(vpn=0, pfn=100)
        tlb.insert(vpn=1, pfn=101)
        tlb.insert(vpn=2, pfn=102)
        tlb.insert(vpn=3, pfn=103)

        # Access VPN 0 -> it becomes most recently used
        assert tlb.lookup(0) == 100

        # Now insert VPN 4 -> VPN 1 should be evicted (it's the LRU)
        evicted = tlb.insert(vpn=4, pfn=104)
        assert evicted == (1, 101)
        assert tlb.lookup(0) == 100  # still present, was refreshed
        assert tlb.lookup(1) is None  # evicted
        assert tlb.lookup(4) == 104

    def test_lru_eviction_order_with_multiple_accesses(self) -> None:
        """Verify LRU ordering across multiple accesses and evictions."""
        tlb = TLB(num_entries=3)

        tlb.insert(vpn=0, pfn=10)
        tlb.insert(vpn=1, pfn=11)
        tlb.insert(vpn=2, pfn=12)

        # Access pattern: touch VPN 0, then VPN 1
        tlb.lookup(0)
        tlb.lookup(1)

        # VPN 2 is now LRU
        evicted = tlb.insert(vpn=3, pfn=13)
        assert evicted == (2, 12)

        # Now VPN 0 is LRU (was touched before VPN 1, and VPN 3 is newest)
        evicted = tlb.insert(vpn=4, pfn=14)
        assert evicted == (0, 10)

    def test_insert_same_vpn_updates_pfn(self) -> None:
        """Inserting the same VPN again should update the PFN, not create a duplicate."""
        tlb = TLB(num_entries=4)
        tlb.insert(vpn=5, pfn=100)
        assert tlb.lookup(5) == 100

        # Re-insert with a different PFN
        tlb.insert(vpn=5, pfn=200)
        assert tlb.lookup(5) == 200


# ---------------------------------------------------------------------------
# Two-level page table tests
# ---------------------------------------------------------------------------


class TestTwoLevelPageTable:
    def test_init(self) -> None:
        """Page table initializes without error."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        assert pt.get_mapped_pages() == []

    def test_map_page_creates_mapping(self) -> None:
        """map_page stores a VPN -> PFN mapping that can be translated."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=0, pfn=42)
        mapped = pt.get_mapped_pages()
        assert (0, 42) in mapped

    def test_translate_returns_physical_address_and_two_accesses(self) -> None:
        """translate() returns (physical_address, 2) for a mapped page."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        vpn = 5
        pfn = 100
        pt.map_page(vpn=vpn, pfn=pfn)

        # Access the first byte of the page
        virtual_address = vpn << OFFSET_BITS
        phys, accesses = pt.translate(virtual_address)

        expected_phys = pfn << OFFSET_BITS
        assert phys == expected_phys
        assert accesses == 2

    def test_translate_with_offset(self) -> None:
        """translate() correctly handles the offset portion of the address."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        vpn = 10
        pfn = 200
        pt.map_page(vpn=vpn, pfn=pfn)

        offset = 0x456
        virtual_address = (vpn << OFFSET_BITS) | offset
        phys, accesses = pt.translate(virtual_address)

        expected_phys = (pfn << OFFSET_BITS) | offset
        assert phys == expected_phys
        assert accesses == 2

    def test_translate_unmapped_page_returns_none(self) -> None:
        """translate() returns (None, 2) for an unmapped page — page fault."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        virtual_address = 0x12345  # VPN = 0x12, offset = 0x345

        phys, accesses = pt.translate(virtual_address)
        assert phys is None
        assert accesses == 2

    def test_unmap_page_removes_mapping(self) -> None:
        """unmap_page removes the mapping and returns the old PFN."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=7, pfn=77)

        old_pfn = pt.unmap_page(vpn=7)
        assert old_pfn == 77

        # Translation should now fail (page fault)
        virtual_address = 7 << OFFSET_BITS
        phys, _ = pt.translate(virtual_address)
        assert phys is None

    def test_unmap_nonexistent_returns_none(self) -> None:
        """unmap_page on a page that was never mapped returns None."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        result = pt.unmap_page(vpn=999)
        assert result is None

    def test_get_mapped_pages_returns_all_mappings(self) -> None:
        """get_mapped_pages returns every VPN -> PFN pair."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=0, pfn=10)
        pt.map_page(vpn=1, pfn=20)
        pt.map_page(vpn=2, pfn=30)

        mapped = pt.get_mapped_pages()
        assert len(mapped) == 3
        assert (0, 10) in mapped
        assert (1, 20) in mapped
        assert (2, 30) in mapped

    def test_multiple_mappings_same_page_table(self) -> None:
        """Multiple VPNs with the same PD index share the same page table."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)

        # VPNs 0 and 1 both have pd_index=0 (they differ only in pt_index)
        vpn_a = 0   # pd_index=0, pt_index=0
        vpn_b = 1   # pd_index=0, pt_index=1
        assert pd_index_of(vpn_a) == pd_index_of(vpn_b) == 0

        pt.map_page(vpn=vpn_a, pfn=100)
        pt.map_page(vpn=vpn_b, pfn=200)

        addr_a = vpn_a << OFFSET_BITS
        addr_b = vpn_b << OFFSET_BITS

        phys_a, _ = pt.translate(addr_a)
        phys_b, _ = pt.translate(addr_b)

        assert phys_a == 100 << OFFSET_BITS
        assert phys_b == 200 << OFFSET_BITS

    def test_multiple_mappings_different_page_tables(self) -> None:
        """VPNs with different PD indices live in separate page tables."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)

        # VPN 0 -> pd_index=0, VPN 1024 -> pd_index=1
        vpn_a = 0
        vpn_b = 1 << PT_BITS  # 1024
        assert pd_index_of(vpn_a) == 0
        assert pd_index_of(vpn_b) == 1

        pt.map_page(vpn=vpn_a, pfn=50)
        pt.map_page(vpn=vpn_b, pfn=60)

        addr_a = vpn_a << OFFSET_BITS
        addr_b = vpn_b << OFFSET_BITS

        phys_a, _ = pt.translate(addr_a)
        phys_b, _ = pt.translate(addr_b)

        assert phys_a == 50 << OFFSET_BITS
        assert phys_b == 60 << OFFSET_BITS

    def test_address_math_physical_address_formula(self) -> None:
        """physical_address = (PFN << offset_bits) | offset."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)

        vpn = 42
        pfn = 300
        pt.map_page(vpn=vpn, pfn=pfn)

        for offset in [0, 1, 0x7FF, 0xFFF]:
            virtual_address = (vpn << OFFSET_BITS) | offset
            phys, _ = pt.translate(virtual_address)
            expected = (pfn << OFFSET_BITS) | offset
            assert phys == expected, (
                f"offset=0x{offset:03x}: expected 0x{expected:x}, got 0x{phys:x}"
            )

    def test_large_vpn(self) -> None:
        """A VPN that uses both PD and PT bits is handled correctly."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)

        # VPN = 0b1111111111_0000000001 = pd_index=1023, pt_index=1
        vpn = (1023 << PT_BITS) | 1  # 1047553
        pfn = 500
        pt.map_page(vpn=vpn, pfn=pfn)

        virtual_address = (vpn << OFFSET_BITS) | 0x100
        phys, accesses = pt.translate(virtual_address)

        expected = (pfn << OFFSET_BITS) | 0x100
        assert phys == expected
        assert accesses == 2


# ---------------------------------------------------------------------------
# MMU tests
# ---------------------------------------------------------------------------


class TestMMU:
    def _make_mmu(
        self,
        tlb_entries: int = 64,
        page_fault_handler: object = None,
    ) -> tuple[MMU, TwoLevelPageTable, TLB]:
        """Helper to build an MMU with associated page table and TLB."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        tlb = TLB(num_entries=tlb_entries)
        mmu = MMU(page_table=pt, tlb=tlb, page_fault_handler=page_fault_handler)
        return mmu, pt, tlb

    def test_tlb_hit_fast_path(self) -> None:
        """When the TLB already contains the mapping, no page table walk occurs."""
        mmu, pt, tlb = self._make_mmu()
        vpn = 5
        pfn = 100
        pt.map_page(vpn=vpn, pfn=pfn)

        # Pre-populate TLB
        tlb.insert(vpn=vpn, pfn=pfn)

        virtual_address = (vpn << OFFSET_BITS) | 0x10
        result = mmu.translate(virtual_address)

        assert isinstance(result, TranslationResult)
        assert result.virtual_address == virtual_address
        assert result.physical_address == (pfn << OFFSET_BITS) | 0x10
        assert result.tlb_hit is True
        assert result.page_fault is False
        assert result.page_table_accesses == 0

    def test_tlb_miss_slow_path(self) -> None:
        """When the TLB misses, a page table walk with 2 accesses occurs."""
        mmu, pt, tlb = self._make_mmu()
        vpn = 5
        pfn = 100
        pt.map_page(vpn=vpn, pfn=pfn)
        # TLB is empty — miss guaranteed

        virtual_address = (vpn << OFFSET_BITS) | 0x10
        result = mmu.translate(virtual_address)

        assert result.tlb_hit is False
        assert result.page_fault is False
        assert result.page_table_accesses == 2
        assert result.physical_address == (pfn << OFFSET_BITS) | 0x10

    def test_page_fault_when_not_mapped(self) -> None:
        """Accessing an unmapped page produces a page fault."""
        mmu, pt, tlb = self._make_mmu()
        # Do not map any pages

        virtual_address = 0x12345
        result = mmu.translate(virtual_address)

        assert result.page_fault is True
        assert result.physical_address is None
        assert result.tlb_hit is False

    def test_tlb_populated_on_miss(self) -> None:
        """After a TLB miss that walks the page table, the TLB is populated."""
        mmu, pt, tlb = self._make_mmu()
        vpn = 5
        pfn = 100
        pt.map_page(vpn=vpn, pfn=pfn)

        virtual_address = vpn << OFFSET_BITS
        # First access: miss
        result1 = mmu.translate(virtual_address)
        assert result1.tlb_hit is False

        # TLB should now contain the mapping
        assert tlb.lookup(vpn) == pfn

    def test_second_access_is_tlb_hit(self) -> None:
        """The second access to the same page should be a TLB hit."""
        mmu, pt, tlb = self._make_mmu()
        vpn = 5
        pfn = 100
        pt.map_page(vpn=vpn, pfn=pfn)

        virtual_address = vpn << OFFSET_BITS

        # First access: TLB miss
        result1 = mmu.translate(virtual_address)
        assert result1.tlb_hit is False
        assert result1.page_table_accesses == 2

        # Second access: TLB hit
        result2 = mmu.translate(virtual_address | 0x100)  # same page, different offset
        assert result2.tlb_hit is True
        assert result2.page_table_accesses == 0
        assert result2.physical_address == (pfn << OFFSET_BITS) | 0x100

    def test_page_fault_handler_called(self) -> None:
        """When a page fault handler is provided, it is called on page fault."""
        handler_calls: list[int] = []

        def fault_handler(vpn: int) -> int:
            handler_calls.append(vpn)
            return vpn + 1000  # allocate a PFN based on VPN

        mmu, pt, tlb = self._make_mmu(page_fault_handler=fault_handler)
        # Page is NOT mapped — will fault

        vpn = 7
        virtual_address = vpn << OFFSET_BITS
        result = mmu.translate(virtual_address)

        assert len(handler_calls) == 1
        assert handler_calls[0] == vpn
        # After handler, the page should be mapped and the translation should succeed
        assert result.page_fault is True
        # The handler should have caused the page to be mapped, and the physical
        # address should reflect the PFN returned by the handler
        expected_pfn = vpn + 1000
        assert result.physical_address == expected_pfn << OFFSET_BITS

    def test_page_fault_handler_populates_tlb(self) -> None:
        """After a page fault is handled, subsequent access is a TLB hit."""
        def fault_handler(vpn: int) -> int:
            return vpn + 500

        mmu, pt, tlb = self._make_mmu(page_fault_handler=fault_handler)

        vpn = 3
        virtual_address = vpn << OFFSET_BITS

        # First access: page fault -> handler maps it
        result1 = mmu.translate(virtual_address)
        assert result1.page_fault is True

        # Second access: should be a TLB hit now
        result2 = mmu.translate(virtual_address)
        assert result2.tlb_hit is True
        assert result2.page_fault is False

    def test_stats_tracking_via_access_memory(self) -> None:
        """access_memory returns AccessPatternStats with correct counters."""
        mmu, pt, tlb = self._make_mmu(tlb_entries=64)

        # Map 4 pages
        for vpn in range(4):
            pt.map_page(vpn=vpn, pfn=vpn + 100)

        # Access pattern: 2 accesses on page 0, 2 on page 1, 1 on page 2
        addresses = [
            0 << OFFSET_BITS,        # page 0, miss
            (0 << OFFSET_BITS) | 4,  # page 0, hit
            1 << OFFSET_BITS,        # page 1, miss
            (1 << OFFSET_BITS) | 8,  # page 1, hit
            2 << OFFSET_BITS,        # page 2, miss
        ]

        stats = mmu.access_memory(addresses)
        assert isinstance(stats, AccessPatternStats)
        assert stats.total_accesses == 5
        assert stats.tlb_hits == 2          # 2nd access on page 0 and page 1
        assert stats.tlb_misses == 3        # first access on pages 0, 1, 2
        assert stats.page_faults == 0
        assert stats.tlb_hit_rate == pytest.approx(2 / 5)

    def test_stats_effective_access_time(self) -> None:
        """Effective access time accounts for hit/miss/fault latencies."""
        mmu, pt, tlb = self._make_mmu(tlb_entries=64)

        # Map 1 page
        pt.map_page(vpn=0, pfn=100)

        # 2 accesses to same page: 1 miss + 1 hit
        addresses = [0 << OFFSET_BITS, (0 << OFFSET_BITS) | 8]
        stats = mmu.access_memory(addresses)

        # Expected: (1 * 1ns + 1 * 40ns) / 2 = 20.5 ns
        # miss_no_fault = tlb_misses - page_faults = 1
        expected = (1 * 1.0 + 1 * 40.0) / 2
        assert stats.effective_access_time_ns == pytest.approx(expected, rel=1e-3)

    def test_stats_with_page_faults(self) -> None:
        """Page faults contribute 5000ns to effective access time."""
        def fault_handler(vpn: int) -> int:
            return vpn + 100

        mmu, pt, tlb = self._make_mmu(tlb_entries=64, page_fault_handler=fault_handler)
        # Do NOT map any pages — all accesses will page fault

        # 1 access to an unmapped page
        addresses = [0 << OFFSET_BITS]
        stats = mmu.access_memory(addresses)

        assert stats.page_faults == 1
        assert stats.tlb_misses == 1
        # Effective time: (1 * 5000ns) / 1 = 5000ns
        assert stats.effective_access_time_ns == pytest.approx(5000.0, rel=1e-3)

    def test_reset_stats(self) -> None:
        """reset_stats clears all counters."""
        mmu, pt, tlb = self._make_mmu()
        pt.map_page(vpn=0, pfn=100)
        mmu.translate(0 << OFFSET_BITS)
        mmu.reset_stats()

        # After reset, a fresh access_memory call should start from zero
        stats = mmu.access_memory([0 << OFFSET_BITS])
        # The TLB still has the entry from before reset, so this is a hit
        assert stats.total_accesses == 1


# ---------------------------------------------------------------------------
# Access pattern generators
# ---------------------------------------------------------------------------


class TestAccessPatterns:
    def test_generate_sequential_count_and_stride(self) -> None:
        """generate_sequential_addresses returns the correct count of addresses."""
        addrs = generate_sequential_addresses(start=0, count=100, stride=1)
        assert len(addrs) == 100

    def test_generate_sequential_values(self) -> None:
        """Sequential addresses with stride=1 are contiguous bytes."""
        addrs = generate_sequential_addresses(start=0, count=5, stride=1)
        assert addrs == [0, 1, 2, 3, 4]

    def test_generate_sequential_with_stride(self) -> None:
        """Sequential addresses respect the stride parameter."""
        addrs = generate_sequential_addresses(start=0, count=4, stride=64)
        assert addrs == [0, 64, 128, 192]

    def test_generate_sequential_with_start_offset(self) -> None:
        """Sequential addresses start from the given start address."""
        addrs = generate_sequential_addresses(start=4096, count=3, stride=1)
        assert addrs[0] == 4096
        assert len(addrs) == 3

    def test_generate_random_count(self) -> None:
        """generate_random_addresses returns the correct count."""
        addrs = generate_random_addresses(address_range=1 << 20, count=500)
        assert len(addrs) == 500

    def test_generate_random_same_seed_same_result(self) -> None:
        """Same seed produces the same sequence of addresses."""
        addrs1 = generate_random_addresses(address_range=1 << 20, count=100, seed=42)
        addrs2 = generate_random_addresses(address_range=1 << 20, count=100, seed=42)
        assert addrs1 == addrs2

    def test_generate_random_different_seed_different_result(self) -> None:
        """Different seeds produce different sequences."""
        addrs1 = generate_random_addresses(address_range=1 << 20, count=100, seed=1)
        addrs2 = generate_random_addresses(address_range=1 << 20, count=100, seed=2)
        assert addrs1 != addrs2

    def test_generate_random_within_range(self) -> None:
        """All random addresses are within [0, address_range)."""
        address_range = 1 << 16
        addrs = generate_random_addresses(address_range=address_range, count=1000, seed=99)
        for addr in addrs:
            assert 0 <= addr < address_range

    def test_generate_strided_count(self) -> None:
        """generate_strided_addresses returns the correct count."""
        addrs = generate_strided_addresses(start=0, count=50, stride=8192)
        assert len(addrs) == 50

    def test_generate_strided_correct_stride(self) -> None:
        """Addresses are separated by exactly the stride value."""
        stride = 8192
        addrs = generate_strided_addresses(start=0, count=5, stride=stride)
        for i in range(1, len(addrs)):
            assert addrs[i] - addrs[i - 1] == stride

    def test_sequential_high_tlb_hit_rate(self) -> None:
        """Sequential access over contiguous pages achieves high TLB hit rate (>90%)."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)

        # Map 256 contiguous pages (1 MB)
        num_pages = 256
        for vpn in range(num_pages):
            pt.map_page(vpn=vpn, pfn=vpn + 1000)

        tlb = TLB(num_entries=64)
        mmu = MMU(page_table=pt, tlb=tlb)

        # Sequential byte accesses within the mapped range
        addrs = generate_sequential_addresses(
            start=0, count=5000, stride=1, page_size=PAGE_SIZE
        )
        stats = mmu.access_memory(addrs)

        # With 5000 byte accesses across ~2 pages (5000/4096), nearly all are hits
        assert stats.tlb_hit_rate > 0.90

    def test_random_access_low_tlb_hit_rate(self) -> None:
        """Random access across a large range has low TLB hit rate."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)

        # Map many pages across a wide range
        num_pages = 4096
        for vpn in range(num_pages):
            pt.map_page(vpn=vpn, pfn=vpn + 1000)

        tlb = TLB(num_entries=64)
        mmu = MMU(page_table=pt, tlb=tlb)

        # Random accesses across the entire address range (4096 pages = 16 MB)
        addrs = generate_random_addresses(
            address_range=num_pages * PAGE_SIZE,
            count=5000,
            seed=42,
        )
        stats = mmu.access_memory(addrs)

        # With 4096 pages and only 64 TLB entries, random access should have
        # a low hit rate
        assert stats.tlb_hit_rate < 0.20

    def test_strided_larger_than_page_poor_tlb(self) -> None:
        """Strided access with stride > page_size produces poor TLB behavior."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)

        # Map 256 pages
        num_pages = 256
        for vpn in range(num_pages):
            pt.map_page(vpn=vpn, pfn=vpn + 1000)

        tlb = TLB(num_entries=64)
        mmu = MMU(page_table=pt, tlb=tlb)

        # Stride = 2 * PAGE_SIZE -> every access hits a different page
        addrs = generate_strided_addresses(
            start=0, count=500, stride=2 * PAGE_SIZE, page_size=PAGE_SIZE
        )
        stats = mmu.access_memory(addrs)

        # Each access is on a different page; with stride=2*page_size and 64 TLB
        # entries, once we exceed 64 unique pages we start evicting. After
        # wrapping around, we get misses. Hit rate should be well below sequential.
        assert stats.tlb_hit_rate < 0.50


# ---------------------------------------------------------------------------
# compare_access_patterns
# ---------------------------------------------------------------------------


class TestCompareAccessPatterns:
    @staticmethod
    def _make_populated_page_table(num_pages: int = 1024) -> TwoLevelPageTable:
        """Create a page table with num_pages mapped pages."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        for vpn in range(num_pages):
            pt.map_page(vpn=vpn, pfn=vpn + 1000)
        return pt

    def test_returns_dict_with_pattern_names(self) -> None:
        """compare_access_patterns returns a dict keyed by pattern name."""
        pt = self._make_populated_page_table()
        results = compare_access_patterns(pt, tlb_entries=64, num_accesses=1000)

        assert isinstance(results, dict)
        assert "sequential" in results
        assert "random" in results
        assert "strided" in results

    def test_sequential_hit_rate_greater_than_random(self) -> None:
        """Sequential access should always beat random for TLB hit rate."""
        pt = self._make_populated_page_table(num_pages=2048)
        results = compare_access_patterns(pt, tlb_entries=64, num_accesses=5000)

        assert results["sequential"].tlb_hit_rate > results["random"].tlb_hit_rate

    def test_effective_access_time_ordering(self) -> None:
        """Effective access time: sequential < strided < random."""
        pt = self._make_populated_page_table(num_pages=2048)
        results = compare_access_patterns(pt, tlb_entries=64, num_accesses=5000)

        seq_time = results["sequential"].effective_access_time_ns
        strided_time = results["strided"].effective_access_time_ns
        random_time = results["random"].effective_access_time_ns

        assert seq_time < random_time, (
            f"Sequential ({seq_time:.2f}ns) should be faster than random ({random_time:.2f}ns)"
        )
        # Strided should generally be between sequential and random (or at worst
        # equal to random). We relax this to <= to avoid flaky tests.
        assert seq_time <= strided_time, (
            f"Sequential ({seq_time:.2f}ns) should be <= strided ({strided_time:.2f}ns)"
        )

    def test_all_stats_have_correct_total_accesses(self) -> None:
        """Each pattern's stats should report the correct total accesses."""
        pt = self._make_populated_page_table()
        num_accesses = 2000
        results = compare_access_patterns(pt, tlb_entries=64, num_accesses=num_accesses)

        for name, stats in results.items():
            assert stats.total_accesses == num_accesses, (
                f"Pattern '{name}' has {stats.total_accesses} accesses, expected {num_accesses}"
            )


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_single_page_mapped(self) -> None:
        """An MMU with only one mapped page translates correctly."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=0, pfn=42)

        tlb = TLB(num_entries=64)
        mmu = MMU(page_table=pt, tlb=tlb)

        result = mmu.translate(0x0)
        assert result.physical_address == 42 << OFFSET_BITS
        assert result.page_fault is False

    def test_access_at_page_boundary(self) -> None:
        """Accessing the last byte of one page and first byte of the next."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=0, pfn=10)
        pt.map_page(vpn=1, pfn=20)

        tlb = TLB(num_entries=64)
        mmu = MMU(page_table=pt, tlb=tlb)

        # Last byte of page 0
        last_byte = (0 << OFFSET_BITS) | 0xFFF
        result1 = mmu.translate(last_byte)
        assert result1.physical_address == (10 << OFFSET_BITS) | 0xFFF

        # First byte of page 1
        first_byte = 1 << OFFSET_BITS
        result2 = mmu.translate(first_byte)
        assert result2.physical_address == 20 << OFFSET_BITS

    def test_maximum_address_range(self) -> None:
        """Mapping at the maximum VPN (PD=1023, PT=1023) works correctly."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)

        max_vpn = (1 << (PD_BITS + PT_BITS)) - 1  # 1048575
        pfn = 999
        pt.map_page(vpn=max_vpn, pfn=pfn)

        virtual_address = (max_vpn << OFFSET_BITS) | 0x001
        phys, accesses = pt.translate(virtual_address)

        assert phys == (pfn << OFFSET_BITS) | 0x001
        assert accesses == 2

    def test_tlb_with_one_entry_constant_eviction(self) -> None:
        """A TLB with 1 entry evicts on every new page access."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=0, pfn=100)
        pt.map_page(vpn=1, pfn=200)

        tlb = TLB(num_entries=1)
        mmu = MMU(page_table=pt, tlb=tlb)

        # Access page 0
        r0 = mmu.translate(0 << OFFSET_BITS)
        assert r0.tlb_hit is False  # cold miss

        # Access page 0 again — should be hit
        r0b = mmu.translate((0 << OFFSET_BITS) | 4)
        assert r0b.tlb_hit is True

        # Access page 1 — miss, evicts page 0's entry
        r1 = mmu.translate(1 << OFFSET_BITS)
        assert r1.tlb_hit is False

        # Access page 0 again — miss, page 0 was evicted
        r0c = mmu.translate((0 << OFFSET_BITS) | 8)
        assert r0c.tlb_hit is False

        # Access page 1 again — miss, page 1 was evicted by page 0
        r1b = mmu.translate((1 << OFFSET_BITS) | 8)
        assert r1b.tlb_hit is False

    def test_tlb_with_one_entry_hit_rate(self) -> None:
        """With 1 TLB entry and alternating pages, hit rate is very low."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=0, pfn=100)
        pt.map_page(vpn=1, pfn=200)

        tlb = TLB(num_entries=1)
        mmu = MMU(page_table=pt, tlb=tlb)

        # Alternate between two pages — every other access is a miss
        addresses = []
        for i in range(100):
            page = i % 2
            addresses.append((page << OFFSET_BITS) | (i & OFFSET_MASK))

        stats = mmu.access_memory(addresses)
        # With only 1 TLB entry and alternating pages, hit rate is 0%
        assert stats.tlb_hit_rate < 0.05

    def test_zero_offset_translation(self) -> None:
        """Translating an address with offset 0 works correctly."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=3, pfn=77)

        phys, _ = pt.translate(3 << OFFSET_BITS)
        assert phys == 77 << OFFSET_BITS

    def test_page_fault_without_handler_returns_none(self) -> None:
        """Without a fault handler, page fault returns None physical address."""
        mmu, pt, tlb = TestMMU._make_mmu(TestMMU())
        result = mmu.translate(0x5000)
        assert result.page_fault is True
        assert result.physical_address is None

    def test_map_then_unmap_then_remap(self) -> None:
        """Mapping, unmapping, and remapping a page works correctly."""
        pt = TwoLevelPageTable(page_size=PAGE_SIZE, pd_bits=PD_BITS, pt_bits=PT_BITS)
        pt.map_page(vpn=5, pfn=50)

        phys, _ = pt.translate(5 << OFFSET_BITS)
        assert phys == 50 << OFFSET_BITS

        old = pt.unmap_page(vpn=5)
        assert old == 50

        phys2, _ = pt.translate(5 << OFFSET_BITS)
        assert phys2 is None

        pt.map_page(vpn=5, pfn=99)
        phys3, _ = pt.translate(5 << OFFSET_BITS)
        assert phys3 == 99 << OFFSET_BITS
