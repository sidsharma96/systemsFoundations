# SystemsFoundations Makefile
# Provides utilities for building exercises and running tests

.PHONY: all clean help check setup test

# Compiler settings
CC = gcc
CFLAGS = -Wall -Wextra -g -std=c11 -pthread
PYTHON = python3

# Directories
OS_DIR = 01_operating_systems
NET_DIR = 02_networking
DB_DIR = 03_databases
DIST_DIR = 04_distributed_systems
DESIGN_DIR = 05_system_design

# Default target
all: help

help:
	@echo "SystemsFoundations - Learning Repository"
	@echo ""
	@echo "Usage: make [target]"
	@echo ""
	@echo "Targets:"
	@echo "  setup        - Install required Python packages"
	@echo "  check        - Verify all exercise files exist"
	@echo "  test-os      - Run operating systems exercises"
	@echo "  test-net     - Run networking exercises"
	@echo "  test-db      - Run database exercises"
	@echo "  test-dist    - Run distributed systems exercises"
	@echo "  test-all     - Run all exercises"
	@echo "  clean        - Remove compiled files and caches"
	@echo "  lint         - Check Python code style"
	@echo ""
	@echo "Individual exercise compilation:"
	@echo "  make os/scheduler    - Build process scheduler simulation"
	@echo "  make os/allocator    - Build memory allocator"
	@echo "  make db/btree        - Build B-tree implementation"

# Setup Python environment
setup:
	$(PYTHON) -m pip install --user pytest matplotlib numpy

# Check that all exercise files exist
check:
	@echo "Checking exercise structure..."
	@find . -name "exercises" -type d | while read dir; do \
		if [ -z "$$(ls -A $$dir 2>/dev/null)" ]; then \
			echo "Warning: Empty exercises directory: $$dir"; \
		fi \
	done
	@echo "Check complete."

# Operating Systems exercises
os/scheduler: $(OS_DIR)/01_processes/exercises/scheduler_sim.py
	@echo "Scheduler simulation ready to run"
	$(PYTHON) $<

os/allocator: $(OS_DIR)/02_memory/exercises/memory_allocator.c
	$(CC) $(CFLAGS) -o $(OS_DIR)/02_memory/exercises/allocator $<
	@echo "Memory allocator built: $(OS_DIR)/02_memory/exercises/allocator"

# Database exercises
db/btree: $(DB_DIR)/02_indexing/exercises/btree.py
	@echo "B-tree implementation ready"
	$(PYTHON) $<

# Test targets
test-os:
	@echo "Running OS exercises..."
	@find $(OS_DIR) -name "*.py" -path "*/exercises/*" -exec $(PYTHON) {} \;

test-net:
	@echo "Running networking exercises..."
	@find $(NET_DIR) -name "*.py" -path "*/exercises/*" -exec $(PYTHON) {} \;

test-db:
	@echo "Running database exercises..."
	@find $(DB_DIR) -name "*.py" -path "*/exercises/*" -exec $(PYTHON) {} \;

test-dist:
	@echo "Running distributed systems exercises..."
	@find $(DIST_DIR) -name "*.py" -path "*/exercises/*" -exec $(PYTHON) {} \;

test-all: test-os test-net test-db test-dist
	@echo "All exercises complete."

# Linting
lint:
	@echo "Checking Python code style..."
	$(PYTHON) -m py_compile $$(find . -name "*.py")
	@echo "Lint check complete."

# Clean build artifacts
clean:
	find . -name "*.o" -delete
	find . -name "*.pyc" -delete
	find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
	find . -type f -executable -name "allocator" -delete
	@echo "Clean complete."

# Progress tracking
progress:
	@echo "=== Study Progress ==="
	@echo ""
	@echo "Operating Systems:"
	@for dir in $(OS_DIR)/*/; do \
		name=$$(basename $$dir); \
		count=$$(find $$dir -name "*.py" -o -name "*.c" 2>/dev/null | wc -l); \
		echo "  $$name: $$count exercises"; \
	done
	@echo ""
	@echo "Networking:"
	@for dir in $(NET_DIR)/*/; do \
		name=$$(basename $$dir); \
		count=$$(find $$dir -name "*.py" -o -name "*.c" 2>/dev/null | wc -l); \
		echo "  $$name: $$count exercises"; \
	done
	@echo ""
	@echo "Databases:"
	@for dir in $(DB_DIR)/*/; do \
		name=$$(basename $$dir); \
		count=$$(find $$dir -name "*.py" -o -name "*.c" 2>/dev/null | wc -l); \
		echo "  $$name: $$count exercises"; \
	done
