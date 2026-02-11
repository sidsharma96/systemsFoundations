# Zig Systems Programming Exercises

These exercises cover the same systems programming concepts as the C versions, but using **Zig** - a modern systems programming language with better safety and ergonomics.

## Why Zig?

| Feature | Benefit for Learning |
|---------|---------------------|
| **C interop** | Can call fork(), exec(), etc. directly - same underlying system calls |
| **Clear errors** | Compile-time errors are readable, runtime errors include stack traces |
| **No hidden control flow** | What you see is what you get - easier to understand |
| **Memory safety** | Optional bounds checking helps catch bugs early |
| **Modern syntax** | Cleaner than C while still being low-level |

## Setup

### Install Zig

```bash
# macOS (Homebrew)
brew install zig

# Linux (various options)
# Download from: https://ziglang.org/download/

# Verify installation
zig version
```

### Build and Run Exercises

```bash
# Process management exercises
cd 01_processes/exercises/zig
zig build-exe fork_exercises.zig
./fork_exercises

# Memory allocator exercises
cd 02_memory/exercises/zig
zig build-exe memory_allocator.zig
./memory_allocator
```

## Exercise Overview

### 1. Process Management (`fork_exercises.zig`)

Learn how operating systems create and manage processes.

| Exercise | Concept | What You Learn |
|----------|---------|----------------|
| 1 | Basic Fork | `fork()` creates a copy of the process |
| 2 | Variable Independence | Parent and child have separate memory |
| 3 | Process Ordering | `wait()` synchronizes parent and child |
| 4 | exec() | Replace process with new program |
| 5 | Pipes | Inter-process communication |
| 6 | Multiple Children | Create and manage multiple processes |
| 7 | Zombies | What happens when child exits before wait() |

**Key Insight**: Zig calls the exact same POSIX functions as C (`fork`, `exec`, `wait`). The underlying system calls are identical - only the syntax is cleaner.

```zig
// Zig's C interop makes this clean
const c = @cImport({
    @cInclude("unistd.h");
});

const pid = c.fork();  // Same fork() as in C!
```

### 2. Memory Allocator (`memory_allocator.zig`)

Build your own malloc/free to understand heap memory management.

| Concept | What You Learn |
|---------|----------------|
| Block Headers | How allocators track memory blocks |
| Free List | Data structure for available memory |
| First-Fit | Simple allocation strategy |
| Splitting | Divide large blocks for efficiency |
| Coalescing | Merge free blocks to reduce fragmentation |
| Fragmentation | Why memory can be "full" but unusable |

**Key Insight**: This implements the same algorithms as C's malloc, but Zig's explicit pointers make the memory layout clearer:

```zig
// Clear pointer arithmetic in Zig
fn getUserData(self: *BlockHeader) *anyopaque {
    const header_ptr = @intFromPtr(self);
    const data_ptr = header_ptr + @sizeOf(BlockHeader);
    return @ptrFromInt(data_ptr);
}
```

## Learning Path

1. **Start with fork_exercises.zig**
   - Run each exercise and observe the output
   - Modify the code to experiment
   - Complete the TODO exercises (shell, pipeline)

2. **Move to memory_allocator.zig**
   - Study the block header structure
   - Run tests and observe heap dumps
   - Implement the TODO exercises (best-fit, realloc)

## Debugging Tips

```bash
# Get detailed output
zig build-exe -ODebug fork_exercises.zig

# Add safety checks
zig build-exe -OReleaseSafe memory_allocator.zig
```

## Comparison: C vs Zig

### Fork Example

**C:**
```c
pid_t pid = fork();
if (pid < 0) {
    perror("fork failed");
    exit(1);
} else if (pid == 0) {
    printf("Child: PID = %d\n", getpid());
} else {
    printf("Parent: child PID = %d\n", pid);
    wait(NULL);
}
```

**Zig:**
```zig
const pid = c.fork();
if (pid < 0) {
    return error.ForkFailed;
} else if (pid == 0) {
    std.debug.print("Child: PID = {}\n", .{c.getpid()});
} else {
    std.debug.print("Parent: child PID = {}\n", .{pid});
    _ = c.wait(null);
}
```

### Key Differences
- Zig uses error unions (`error.ForkFailed`) instead of magic return values
- Format strings are compile-time checked
- No header file management needed

## Additional Resources

- [Zig Language Reference](https://ziglang.org/documentation/master/)
- [Zig's @cImport](https://ziglang.org/documentation/master/#cImport) - How to call C code
- [OSTEP](https://pages.cs.wisc.edu/~remzi/OSTEP/) - The underlying OS concepts

## What You're Still Learning

Even though the syntax is different, you're learning the same fundamental concepts:

1. **Process Model** - How fork/exec/wait work at the OS level
2. **Memory Layout** - Heap organization, headers, free lists
3. **System Calls** - The interface between user programs and the kernel
4. **Resource Management** - Why cleanup (wait, free) matters

The system calls are the same. The kernel doesn't care if you called `fork()` from C or Zig - it does the same thing.
