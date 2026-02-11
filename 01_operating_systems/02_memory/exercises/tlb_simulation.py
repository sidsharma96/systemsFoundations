#!/usr/bin/env python3
"""
TLB (Translation Lookaside Buffer) Simulation

Simulates TLB behavior to understand:
1. Hit rates and their impact on performance
2. Different replacement policies
3. Effect of access patterns on TLB performance

OSTEP Reference: Chapter 19

Usage:
    python tlb_simulation.py
"""

from dataclasses import dataclass
from typing import Optional, List, Dict
from enum import Enum
from collections import OrderedDict
import random


class ReplacementPolicy(Enum):
    FIFO = "fifo"
    LRU = "lru"
    RANDOM = "random"
    CLOCK = "clock"


@dataclass
class TLBEntry:
    """Represents a single TLB entry."""
    vpn: int
    pfn: int
    valid: bool = True
    dirty: bool = False
    reference: bool = True  # For clock algorithm


@dataclass
class TLBStats:
    """Statistics from TLB simulation."""
    hits: int = 0
    misses: int = 0
    evictions: int = 0

    @property
    def total(self) -> int:
        return self.hits + self.misses

    @property
    def hit_rate(self) -> float:
        if self.total == 0:
            return 0.0
        return self.hits / self.total

    def __str__(self) -> str:
        return (
            f"Hits: {self.hits}, Misses: {self.misses}, "
            f"Hit Rate: {self.hit_rate:.2%}, Evictions: {self.evictions}"
        )


class TLB:
    """
    Simulates a Translation Lookaside Buffer.

    Supports multiple replacement policies:
    - FIFO: Evict oldest entry
    - LRU: Evict least recently used entry
    - RANDOM: Evict random entry
    - CLOCK: Second-chance algorithm
    """

    def __init__(self, size: int, policy: ReplacementPolicy = ReplacementPolicy.LRU):
        self.size = size
        self.policy = policy
        self.entries: Dict[int, TLBEntry] = {}
        self.stats = TLBStats()

        # For FIFO: order of insertion
        self.fifo_order: List[int] = []

        # For LRU: OrderedDict maintains access order
        self.lru_order: OrderedDict = OrderedDict()

        # For Clock: circular buffer with hand pointer
        self.clock_entries: List[Optional[int]] = [None] * size
        self.clock_hand: int = 0

    def lookup(self, vpn: int) -> Optional[int]:
        """
        Look up a VPN in the TLB.

        Returns PFN if hit, None if miss.
        """
        if vpn in self.entries and self.entries[vpn].valid:
            self.stats.hits += 1
            self._update_on_access(vpn)
            return self.entries[vpn].pfn
        else:
            self.stats.misses += 1
            return None

    def insert(self, vpn: int, pfn: int) -> Optional[int]:
        """
        Insert a new TLB entry.

        Returns the evicted VPN if eviction occurred, None otherwise.
        """
        evicted_vpn = None

        # Check if we need to evict
        if len(self.entries) >= self.size and vpn not in self.entries:
            evicted_vpn = self._evict()
            self.stats.evictions += 1

        # Insert new entry
        self.entries[vpn] = TLBEntry(vpn=vpn, pfn=pfn)
        self._update_on_insert(vpn)

        return evicted_vpn

    def _update_on_access(self, vpn: int) -> None:
        """Update metadata on TLB hit."""
        if self.policy == ReplacementPolicy.LRU:
            # Move to end (most recently used)
            if vpn in self.lru_order:
                self.lru_order.move_to_end(vpn)

        elif self.policy == ReplacementPolicy.CLOCK:
            # Set reference bit
            self.entries[vpn].reference = True

    def _update_on_insert(self, vpn: int) -> None:
        """Update metadata on TLB insert."""
        if self.policy == ReplacementPolicy.FIFO:
            if vpn not in self.fifo_order:
                self.fifo_order.append(vpn)

        elif self.policy == ReplacementPolicy.LRU:
            self.lru_order[vpn] = True

        elif self.policy == ReplacementPolicy.CLOCK:
            # Find empty slot or use current hand position
            for i in range(self.size):
                if self.clock_entries[i] is None:
                    self.clock_entries[i] = vpn
                    return
            self.clock_entries[self.clock_hand] = vpn

    def _evict(self) -> int:
        """Select and evict an entry based on replacement policy."""
        if self.policy == ReplacementPolicy.FIFO:
            return self._evict_fifo()
        elif self.policy == ReplacementPolicy.LRU:
            return self._evict_lru()
        elif self.policy == ReplacementPolicy.RANDOM:
            return self._evict_random()
        elif self.policy == ReplacementPolicy.CLOCK:
            return self._evict_clock()

    def _evict_fifo(self) -> int:
        """Evict the oldest entry."""
        vpn = self.fifo_order.pop(0)
        del self.entries[vpn]
        return vpn

    def _evict_lru(self) -> int:
        """Evict the least recently used entry."""
        vpn, _ = self.lru_order.popitem(last=False)
        del self.entries[vpn]
        return vpn

    def _evict_random(self) -> int:
        """Evict a random entry."""
        vpn = random.choice(list(self.entries.keys()))
        del self.entries[vpn]
        if vpn in self.fifo_order:
            self.fifo_order.remove(vpn)
        return vpn

    def _evict_clock(self) -> int:
        """Evict using clock (second-chance) algorithm."""
        while True:
            vpn = self.clock_entries[self.clock_hand]
            if vpn is not None and vpn in self.entries:
                if not self.entries[vpn].reference:
                    # Evict this one
                    del self.entries[vpn]
                    self.clock_entries[self.clock_hand] = None
                    return vpn
                else:
                    # Give second chance
                    self.entries[vpn].reference = False

            self.clock_hand = (self.clock_hand + 1) % self.size

    def flush(self) -> None:
        """Flush all TLB entries (e.g., on context switch)."""
        self.entries.clear()
        self.fifo_order.clear()
        self.lru_order.clear()
        self.clock_entries = [None] * self.size
        self.clock_hand = 0

    def dump(self) -> None:
        """Print current TLB state."""
        print(f"\nTLB State ({self.policy.value}, {len(self.entries)}/{self.size} entries):")
        print("-" * 40)
        for vpn, entry in self.entries.items():
            print(f"  VPN {vpn:4d} -> PFN {entry.pfn:4d} "
                  f"(D={int(entry.dirty)}, R={int(entry.reference)})")
        print("-" * 40)


class MemorySimulator:
    """Simulates memory accesses with TLB."""

    def __init__(self, tlb: TLB, page_table: Dict[int, int]):
        self.tlb = tlb
        self.page_table = page_table

    def access(self, vpn: int, is_write: bool = False) -> int:
        """
        Access a virtual page.

        Returns the physical frame number.
        """
        # Try TLB first
        pfn = self.tlb.lookup(vpn)

        if pfn is None:
            # TLB miss - walk page table
            if vpn not in self.page_table:
                raise ValueError(f"Page fault: VPN {vpn} not in page table")

            pfn = self.page_table[vpn]
            self.tlb.insert(vpn, pfn)

        # Update dirty bit on write
        if is_write and vpn in self.tlb.entries:
            self.tlb.entries[vpn].dirty = True

        return pfn


def sequential_access_pattern(num_pages: int, iterations: int = 1) -> List[int]:
    """Generate sequential access pattern."""
    return list(range(num_pages)) * iterations


def random_access_pattern(num_pages: int, num_accesses: int) -> List[int]:
    """Generate random access pattern."""
    return [random.randint(0, num_pages - 1) for _ in range(num_accesses)]


def locality_access_pattern(num_pages: int, num_accesses: int, locality: float = 0.8) -> List[int]:
    """
    Generate access pattern with locality.

    locality: probability of accessing a 'hot' page (smaller working set)
    """
    hot_pages = list(range(min(10, num_pages)))
    cold_pages = list(range(10, num_pages))

    accesses = []
    for _ in range(num_accesses):
        if random.random() < locality and hot_pages:
            accesses.append(random.choice(hot_pages))
        elif cold_pages:
            accesses.append(random.choice(cold_pages))
        else:
            accesses.append(random.choice(hot_pages))

    return accesses


def strided_access_pattern(num_pages: int, stride: int, num_accesses: int) -> List[int]:
    """Generate strided access pattern (e.g., array column access)."""
    return [(i * stride) % num_pages for i in range(num_accesses)]


def run_simulation(name: str, tlb: TLB, page_table: Dict[int, int],
                   accesses: List[int], verbose: bool = False) -> TLBStats:
    """Run a TLB simulation with given access pattern."""
    sim = MemorySimulator(tlb, page_table)

    for i, vpn in enumerate(accesses):
        sim.access(vpn)

        if verbose and i < 20:
            print(f"Access VPN {vpn}: {'HIT' if tlb.stats.hits > i else 'MISS'}")

    print(f"\n{name}:")
    print(f"  {tlb.stats}")

    return tlb.stats


def compare_policies(num_pages: int, tlb_size: int, accesses: List[int]) -> None:
    """Compare different TLB replacement policies."""
    print("\n" + "=" * 60)
    print("COMPARING TLB REPLACEMENT POLICIES")
    print("=" * 60)
    print(f"Pages: {num_pages}, TLB Size: {tlb_size}, Accesses: {len(accesses)}")

    # Create page table (simple 1:1 mapping for simulation)
    page_table = {i: i for i in range(num_pages)}

    results = {}
    for policy in ReplacementPolicy:
        tlb = TLB(tlb_size, policy)
        stats = run_simulation(policy.value.upper(), tlb, page_table, accesses)
        results[policy.value] = stats.hit_rate

    # Summary
    print("\n" + "-" * 40)
    print("Hit Rate Summary:")
    for policy, rate in sorted(results.items(), key=lambda x: x[1], reverse=True):
        bar = "#" * int(rate * 40)
        print(f"  {policy:8s}: {rate:6.2%} {bar}")


def exercise_tlb_size_impact() -> None:
    """
    Exercise: Observe how TLB size affects hit rate.
    """
    print("\n" + "=" * 60)
    print("EXERCISE: TLB SIZE IMPACT")
    print("=" * 60)

    num_pages = 100
    num_accesses = 10000
    page_table = {i: i for i in range(num_pages)}

    # Access pattern with locality (80% accesses to 10 pages)
    accesses = locality_access_pattern(num_pages, num_accesses, 0.8)

    print("\nAccess pattern: 80% locality to 10 hot pages")
    print("\nTLB Size vs Hit Rate:")
    print("-" * 40)

    for tlb_size in [4, 8, 16, 32, 64]:
        tlb = TLB(tlb_size, ReplacementPolicy.LRU)
        sim = MemorySimulator(tlb, page_table)

        for vpn in accesses:
            sim.access(vpn)

        bar = "#" * int(tlb.stats.hit_rate * 40)
        print(f"  Size {tlb_size:3d}: {tlb.stats.hit_rate:6.2%} {bar}")


def exercise_access_patterns() -> None:
    """
    Exercise: Observe how access patterns affect hit rate.
    """
    print("\n" + "=" * 60)
    print("EXERCISE: ACCESS PATTERN IMPACT")
    print("=" * 60)

    num_pages = 100
    num_accesses = 1000
    tlb_size = 16
    page_table = {i: i for i in range(num_pages)}

    patterns = [
        ("Sequential", sequential_access_pattern(num_pages, 10)),
        ("Random", random_access_pattern(num_pages, num_accesses)),
        ("High Locality (90%)", locality_access_pattern(num_pages, num_accesses, 0.9)),
        ("Medium Locality (50%)", locality_access_pattern(num_pages, num_accesses, 0.5)),
        ("Stride 1", strided_access_pattern(num_pages, 1, num_accesses)),
        ("Stride 7", strided_access_pattern(num_pages, 7, num_accesses)),
        ("Stride 16", strided_access_pattern(num_pages, 16, num_accesses)),
    ]

    print(f"\nTLB Size: {tlb_size}, Total Pages: {num_pages}")
    print("-" * 50)

    for name, accesses in patterns:
        tlb = TLB(tlb_size, ReplacementPolicy.LRU)
        sim = MemorySimulator(tlb, page_table)

        for vpn in accesses:
            sim.access(vpn)

        bar = "#" * int(tlb.stats.hit_rate * 30)
        print(f"  {name:25s}: {tlb.stats.hit_rate:6.2%} {bar}")


def exercise_context_switch_cost() -> None:
    """
    Exercise: Measure the cost of TLB flush on context switch.
    """
    print("\n" + "=" * 60)
    print("EXERCISE: CONTEXT SWITCH COST")
    print("=" * 60)

    num_pages = 50
    tlb_size = 16
    accesses_per_process = 100

    page_table = {i: i for i in range(num_pages)}
    accesses = locality_access_pattern(num_pages, accesses_per_process, 0.8)

    # Scenario 1: Single process, no context switches
    print("\nScenario 1: Single process (no context switches)")
    tlb = TLB(tlb_size, ReplacementPolicy.LRU)
    sim = MemorySimulator(tlb, page_table)

    for _ in range(5):  # 5 "time slices"
        for vpn in accesses:
            sim.access(vpn)

    print(f"  {tlb.stats}")

    # Scenario 2: Multiple processes, frequent context switches
    print("\nScenario 2: 5 processes with context switches (TLB flush each time)")
    total_stats = TLBStats()

    for _ in range(5):  # 5 context switches
        tlb = TLB(tlb_size, ReplacementPolicy.LRU)
        sim = MemorySimulator(tlb, page_table)

        for vpn in accesses:
            sim.access(vpn)

        total_stats.hits += tlb.stats.hits
        total_stats.misses += tlb.stats.misses

    print(f"  {total_stats}")
    print(f"\n  Hit rate dropped from {500/500:.0%} to {total_stats.hit_rate:.2%} due to flushes!")

    # Explanation
    print("\n  This is why ASIDs (Address Space IDs) are important!")
    print("  With ASIDs, TLB entries from different processes can coexist.")


if __name__ == "__main__":
    # Basic demonstration
    print("TLB Simulation")
    print("=" * 60)

    # Simple example
    num_pages = 20
    tlb_size = 4
    page_table = {i: i * 10 for i in range(num_pages)}  # VPN i -> PFN i*10

    accesses = [0, 1, 2, 3, 0, 1, 4, 0, 1, 2, 3, 4, 5]

    tlb = TLB(tlb_size, ReplacementPolicy.LRU)
    run_simulation("Simple LRU Example", tlb, page_table, accesses, verbose=True)
    tlb.dump()

    # Compare policies with locality pattern
    accesses = locality_access_pattern(100, 1000, 0.8)
    compare_policies(100, 16, accesses)

    # Exercises
    exercise_tlb_size_impact()
    exercise_access_patterns()
    exercise_context_switch_cost()

    print("\n" + "=" * 60)
    print("ADDITIONAL EXERCISES")
    print("=" * 60)
    print("""
1. Modify the simulation to track AMAT (Average Memory Access Time):
   AMAT = TLB_hit_time + (miss_rate * page_table_walk_time)
   Assume: TLB hit = 1 cycle, page table walk = 100 cycles

2. Implement a two-level TLB (L1 small/fast, L2 larger/slower)

3. Simulate the effect of huge pages (2MB instead of 4KB):
   - How does this affect TLB coverage?
   - What's the tradeoff with internal fragmentation?

4. Create an access pattern that makes Clock algorithm perform
   worse than Random. (Hint: think about reference bit clearing)

5. Implement ASID support to avoid full TLB flushes on context switch
""")
