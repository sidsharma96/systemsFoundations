#!/usr/bin/env python3
"""
B-tree Implementation

A complete B-tree implementation for educational purposes.
This demonstrates the core concepts of B-tree indexing.

Database Internals Reference: Chapters 2-4

Usage:
    python btree.py

Exercises:
    1. Trace through insertions by hand
    2. Implement delete operation (marked with TODO)
    3. Add range query support
    4. Visualize the tree structure
"""

from typing import List, Optional, Tuple, Any
from dataclasses import dataclass


@dataclass
class BTreeNode:
    """
    A B-tree node.

    Properties:
    - keys: Sorted list of keys
    - children: List of child node pointers (empty for leaf)
    - is_leaf: True if this is a leaf node
    """
    keys: List[Any]
    children: List['BTreeNode']
    is_leaf: bool

    def __init__(self, is_leaf: bool = True):
        self.keys = []
        self.children = []
        self.is_leaf = is_leaf


class BTree:
    """
    B-tree implementation.

    A B-tree of order t has the following properties:
    - Every node has at most 2t - 1 keys
    - Every node (except root) has at least t - 1 keys
    - Root has at least 1 key (if tree is non-empty)
    - All leaves are at the same depth
    """

    def __init__(self, t: int = 3):
        """
        Initialize B-tree with minimum degree t.

        t = 3 means:
        - Max keys per node: 2t - 1 = 5
        - Min keys per node (non-root): t - 1 = 2
        """
        self.t = t
        self.root = BTreeNode(is_leaf=True)

    def search(self, key: Any, node: Optional[BTreeNode] = None) -> Tuple[Optional[BTreeNode], int]:
        """
        Search for a key in the B-tree.

        Returns:
            (node, index) if found
            (None, -1) if not found
        """
        if node is None:
            node = self.root

        i = 0
        # Find the first key greater than or equal to search key
        while i < len(node.keys) and key > node.keys[i]:
            i += 1

        # Check if we found the key
        if i < len(node.keys) and key == node.keys[i]:
            return (node, i)

        # If leaf node, key not found
        if node.is_leaf:
            return (None, -1)

        # Recurse to appropriate child
        return self.search(key, node.children[i])

    def insert(self, key: Any) -> None:
        """
        Insert a key into the B-tree.

        Strategy:
        1. If root is full, split it first (tree grows at root)
        2. Insert into non-full tree
        """
        root = self.root

        # If root is full, split it
        if len(root.keys) == 2 * self.t - 1:
            # Create new root
            new_root = BTreeNode(is_leaf=False)
            new_root.children.append(self.root)
            self.root = new_root

            # Split old root
            self._split_child(new_root, 0)

            # Insert into new tree
            self._insert_non_full(new_root, key)
        else:
            self._insert_non_full(root, key)

    def _insert_non_full(self, node: BTreeNode, key: Any) -> None:
        """
        Insert key into a node that is guaranteed to be non-full.
        """
        i = len(node.keys) - 1

        if node.is_leaf:
            # Insert into leaf node in sorted order
            node.keys.append(None)  # Make space
            while i >= 0 and key < node.keys[i]:
                node.keys[i + 1] = node.keys[i]
                i -= 1
            node.keys[i + 1] = key
        else:
            # Find child to recurse into
            while i >= 0 and key < node.keys[i]:
                i -= 1
            i += 1

            # Split child if full
            if len(node.children[i].keys) == 2 * self.t - 1:
                self._split_child(node, i)
                # After split, determine which child to use
                if key > node.keys[i]:
                    i += 1

            self._insert_non_full(node.children[i], key)

    def _split_child(self, parent: BTreeNode, child_index: int) -> None:
        """
        Split a full child node.

        Before: parent -> child (full, 2t-1 keys)
        After: parent -> [left_child, right_child]
               with median key promoted to parent
        """
        t = self.t
        child = parent.children[child_index]

        # Create new node for right half
        new_node = BTreeNode(is_leaf=child.is_leaf)

        # Move right half of keys to new node
        median_index = t - 1
        median_key = child.keys[median_index]

        new_node.keys = child.keys[t:]  # Right half
        child.keys = child.keys[:median_index]  # Left half (exclude median)

        # Move children if not leaf
        if not child.is_leaf:
            new_node.children = child.children[t:]
            child.children = child.children[:t]

        # Insert median key into parent
        parent.keys.insert(child_index, median_key)
        parent.children.insert(child_index + 1, new_node)

    def delete(self, key: Any) -> None:
        """
        TODO Exercise: Implement B-tree deletion.

        Cases to handle:
        1. Key in leaf node: Simply remove
        2. Key in internal node:
           a. Replace with predecessor (max in left subtree)
           b. Replace with successor (min in right subtree)
           c. Merge children if both are at minimum
        3. After deletion, may need to rebalance:
           - Borrow from sibling
           - Merge with sibling
        """
        raise NotImplementedError("Exercise: Implement B-tree deletion")

    def get_min(self, node: Optional[BTreeNode] = None) -> Optional[Any]:
        """Get minimum key in tree/subtree."""
        if node is None:
            node = self.root

        if len(node.keys) == 0:
            return None

        while not node.is_leaf:
            node = node.children[0]

        return node.keys[0]

    def get_max(self, node: Optional[BTreeNode] = None) -> Optional[Any]:
        """Get maximum key in tree/subtree."""
        if node is None:
            node = self.root

        if len(node.keys) == 0:
            return None

        while not node.is_leaf:
            node = node.children[-1]

        return node.keys[-1]

    def range_query(self, low: Any, high: Any) -> List[Any]:
        """
        TODO Exercise: Return all keys in range [low, high].

        Hint:
        1. Find the leaf containing 'low' (or first key >= low)
        2. Scan leaf nodes using linked list (need to add this)
        3. Stop when you see a key > high
        """
        result = []
        self._range_query_helper(self.root, low, high, result)
        return result

    def _range_query_helper(self, node: BTreeNode, low: Any, high: Any, result: List[Any]) -> None:
        """Helper for range query - simple recursive approach."""
        i = 0
        while i < len(node.keys):
            # Recurse to left child if not leaf and might contain keys in range
            if not node.is_leaf and node.keys[i] > low:
                self._range_query_helper(node.children[i], low, high, result)

            # Add key if in range
            if low <= node.keys[i] <= high:
                result.append(node.keys[i])

            # Stop if we've passed the high bound
            if node.keys[i] > high:
                return

            i += 1

        # Recurse to rightmost child if not leaf
        if not node.is_leaf:
            self._range_query_helper(node.children[-1], low, high, result)

    def print_tree(self, node: Optional[BTreeNode] = None, level: int = 0) -> None:
        """Print tree structure for visualization."""
        if node is None:
            node = self.root

        print("  " * level + f"[{', '.join(map(str, node.keys))}]")

        if not node.is_leaf:
            for child in node.children:
                self.print_tree(child, level + 1)

    def get_height(self, node: Optional[BTreeNode] = None) -> int:
        """Get height of the tree."""
        if node is None:
            node = self.root

        if node.is_leaf:
            return 1

        return 1 + self.get_height(node.children[0])

    def count_nodes(self, node: Optional[BTreeNode] = None) -> int:
        """Count total nodes in tree."""
        if node is None:
            node = self.root

        count = 1
        if not node.is_leaf:
            for child in node.children:
                count += self.count_nodes(child)

        return count


def test_btree():
    """Test B-tree operations."""
    print("=" * 60)
    print("B-Tree Test")
    print("=" * 60)

    btree = BTree(t=2)  # Order 2: max 3 keys, min 1 key per node

    # Insert sequence
    keys = [10, 20, 5, 6, 12, 30, 7, 17]

    print("\nInserting keys:", keys)
    print("-" * 40)

    for key in keys:
        btree.insert(key)
        print(f"\nAfter inserting {key}:")
        btree.print_tree()

    # Search tests
    print("\n" + "=" * 60)
    print("Search Tests")
    print("-" * 40)

    for key in [6, 15, 30]:
        node, idx = btree.search(key)
        if node:
            print(f"Found {key} at index {idx} in node {node.keys}")
        else:
            print(f"{key} not found")

    # Range query
    print("\n" + "=" * 60)
    print("Range Query Test")
    print("-" * 40)

    low, high = 6, 20
    result = btree.range_query(low, high)
    print(f"Keys in range [{low}, {high}]: {result}")

    # Statistics
    print("\n" + "=" * 60)
    print("Tree Statistics")
    print("-" * 40)
    print(f"Height: {btree.get_height()}")
    print(f"Total nodes: {btree.count_nodes()}")
    print(f"Min key: {btree.get_min()}")
    print(f"Max key: {btree.get_max()}")


def test_large_btree():
    """Test B-tree with many insertions."""
    print("\n" + "=" * 60)
    print("Large B-Tree Test (1000 insertions)")
    print("=" * 60)

    import random

    btree = BTree(t=50)  # Higher order for efficiency
    keys = list(range(1000))
    random.shuffle(keys)

    for key in keys:
        btree.insert(key)

    print(f"Height: {btree.get_height()}")
    print(f"Total nodes: {btree.count_nodes()}")

    # Verify all keys are findable
    all_found = all(btree.search(k)[0] is not None for k in keys)
    print(f"All keys found: {all_found}")

    # Range query test
    result = btree.range_query(100, 200)
    expected = list(range(100, 201))
    print(f"Range query [100, 200] correct: {sorted(result) == expected}")


if __name__ == "__main__":
    test_btree()
    test_large_btree()

    print("\n" + "=" * 60)
    print("EXERCISES")
    print("=" * 60)
    print("""
1. Trace through insertion of [3, 7, 1, 5, 9, 2, 8, 4, 6] with t=2
   Draw the tree after each insertion.

2. Implement the delete() method:
   - Handle deletion from leaf nodes
   - Handle deletion from internal nodes (predecessor/successor)
   - Implement rebalancing (borrow/merge)

3. Add leaf node linking for efficient range queries:
   - Add 'next' pointer to BTreeNode
   - Maintain the linked list during insert/split
   - Optimize range_query to use leaf links

4. Implement bulk loading:
   - Given sorted keys, build B-tree bottom-up
   - This is more efficient than individual inserts

5. Add disk persistence:
   - Serialize nodes to fixed-size pages
   - Implement a buffer manager
   - Handle page reads/writes

6. Analyze complexity:
   - What's the height of a B-tree with N keys and order t?
   - How many disk I/Os for search? Insert?
   - How does t affect performance?
""")
