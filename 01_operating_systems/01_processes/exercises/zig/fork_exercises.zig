// Process Management Exercises in Zig
//
// These exercises teach the same concepts as the C version but with Zig's
// cleaner syntax and better safety guarantees.
//
// Zig can call POSIX C functions directly - fork(), exec(), wait() are
// still the underlying system calls.
//
// Build: zig build-exe fork_exercises.zig
// Run:   ./fork_exercises
//
// Reference: OSTEP Chapter 5 (Process API)

const std = @import("std");
const c = @cImport({
    @cInclude("unistd.h");
    @cInclude("sys/wait.h");
    @cInclude("sys/types.h");
    @cInclude("stdlib.h");
    @cInclude("string.h");
});

// ============================================================================
// Exercise 1: Basic Fork
// ============================================================================
//
// fork() creates a copy of the current process. It returns:
// - In parent: the child's PID (positive number)
// - In child: 0
// - On error: -1
//
// Key insight: After fork(), TWO processes run this same code!

fn exercise1_basic_fork() !void {
    std.debug.print("\n=== Exercise 1: Basic Fork ===\n", .{});

    const pid = c.fork();

    if (pid < 0) {
        std.debug.print("Fork failed!\n", .{});
        return error.ForkFailed;
    } else if (pid == 0) {
        // Child process
        std.debug.print("Child: I am the child, my PID is {}\n", .{c.getpid()});
        std.debug.print("Child: My parent's PID is {}\n", .{c.getppid()});
    } else {
        // Parent process
        std.debug.print("Parent: I am the parent, my PID is {}\n", .{c.getpid()});
        std.debug.print("Parent: My child's PID is {}\n", .{pid});

        // Wait for child to finish
        _ = c.wait(null);
    }
}

// ============================================================================
// Exercise 2: Variable Independence
// ============================================================================
//
// After fork(), parent and child have SEPARATE copies of all variables.
// Changes in one process don't affect the other.

fn exercise2_variable_independence() !void {
    std.debug.print("\n=== Exercise 2: Variable Independence ===\n", .{});

    var shared_var: i32 = 100;
    std.debug.print("Before fork: shared_var = {}\n", .{shared_var});

    const pid = c.fork();

    if (pid < 0) {
        return error.ForkFailed;
    } else if (pid == 0) {
        // Child modifies its copy
        shared_var = 200;
        std.debug.print("Child: modified shared_var to {}\n", .{shared_var});
        c.exit(0);
    } else {
        // Parent waits, then checks its copy
        _ = c.wait(null);
        std.debug.print("Parent: shared_var is still {}\n", .{shared_var});
        std.debug.print("(The child's change didn't affect the parent!)\n", .{});
    }
}

// ============================================================================
// Exercise 3: Process Ordering with wait()
// ============================================================================
//
// Without wait(), parent and child run concurrently (order is random).
// With wait(), parent blocks until child finishes.

fn exercise3_process_ordering() !void {
    std.debug.print("\n=== Exercise 3: Process Ordering ===\n", .{});

    const pid = c.fork();

    if (pid < 0) {
        return error.ForkFailed;
    } else if (pid == 0) {
        // Child: do some "work"
        std.debug.print("Child: Starting work...\n", .{});
        _ = c.sleep(1); // Sleep 1 second
        std.debug.print("Child: Work complete!\n", .{});
        c.exit(42); // Exit with status 42
    } else {
        std.debug.print("Parent: Waiting for child...\n", .{});

        var status: c_int = 0;
        _ = c.waitpid(pid, &status, 0);

        // Extract exit status (it's encoded in the status word)
        if (c.WIFEXITED(status)) {
            const exit_code = c.WEXITSTATUS(status);
            std.debug.print("Parent: Child exited with status {}\n", .{exit_code});
        }
    }
}

// ============================================================================
// Exercise 4: exec() - Replace Process Image
// ============================================================================
//
// exec() replaces the current process with a new program.
// The PID stays the same, but ALL code and data are replaced.
//
// Common pattern: fork() then exec() in the child

fn exercise4_exec() !void {
    std.debug.print("\n=== Exercise 4: exec() ===\n", .{});

    const pid = c.fork();

    if (pid < 0) {
        return error.ForkFailed;
    } else if (pid == 0) {
        std.debug.print("Child: About to exec 'ls -la'\n", .{});

        // execvp takes: program name, null-terminated array of args
        // Use C-compatible pointer type for interop
        const args: [*:null]const ?[*:0]const u8 = &[_:null]?[*:0]const u8{
            "ls",
            "-la",
            "/tmp",
        };

        // After exec, this code is GONE - replaced by 'ls'
        _ = c.execvp("ls", @ptrCast(args));

        // Only reaches here if exec failed
        std.debug.print("Child: exec failed!\n", .{});
        c.exit(1);
    } else {
        _ = c.wait(null);
        std.debug.print("Parent: Child finished executing 'ls'\n", .{});
    }
}

// ============================================================================
// Exercise 5: Pipes - Inter-Process Communication
// ============================================================================
//
// Pipes allow one-way communication between processes.
// pipe() creates two file descriptors: pipe_fd[0] for reading, pipe_fd[1] for writing

fn exercise5_pipes() !void {
    std.debug.print("\n=== Exercise 5: Pipes ===\n", .{});

    var pipe_fd: [2]c_int = undefined;

    if (c.pipe(&pipe_fd) < 0) {
        return error.PipeFailed;
    }

    const pid = c.fork();

    if (pid < 0) {
        return error.ForkFailed;
    } else if (pid == 0) {
        // Child: read from pipe
        _ = c.close(pipe_fd[1]); // Close write end

        var buffer: [100]u8 = undefined;
        const bytes_read = c.read(pipe_fd[0], &buffer, buffer.len);

        if (bytes_read > 0) {
            std.debug.print("Child received: {s}\n", .{buffer[0..@intCast(bytes_read)]});
        }

        _ = c.close(pipe_fd[0]);
        c.exit(0);
    } else {
        // Parent: write to pipe
        _ = c.close(pipe_fd[0]); // Close read end

        const message = "Hello from parent!";
        _ = c.write(pipe_fd[1], message.ptr, message.len);

        _ = c.close(pipe_fd[1]);
        _ = c.wait(null);
        std.debug.print("Parent: Message sent through pipe\n", .{});
    }
}

// ============================================================================
// Exercise 6: Multiple Children
// ============================================================================
//
// A parent can create multiple children and wait for all of them.

fn exercise6_multiple_children() !void {
    std.debug.print("\n=== Exercise 6: Multiple Children ===\n", .{});

    const num_children = 3;
    var child_pids: [num_children]c.pid_t = undefined;

    // Create multiple children
    for (0..num_children) |i| {
        const pid = c.fork();

        if (pid < 0) {
            return error.ForkFailed;
        } else if (pid == 0) {
            // Child
            std.debug.print("Child {}: PID = {}\n", .{ i, c.getpid() });
            _ = c.sleep(@intCast(i)); // Sleep different amounts
            std.debug.print("Child {}: Done!\n", .{i});
            c.exit(@intCast(i));
        } else {
            child_pids[i] = pid;
        }
    }

    // Parent waits for all children
    std.debug.print("Parent: Waiting for all children...\n", .{});
    for (child_pids) |child_pid| {
        var status: c_int = 0;
        _ = c.waitpid(child_pid, &status, 0);
        if (c.WIFEXITED(status)) {
            std.debug.print("Parent: Child {} exited with {}\n", .{ child_pid, c.WEXITSTATUS(status) });
        }
    }
}

// ============================================================================
// Exercise 7: Zombie Processes
// ============================================================================
//
// A zombie is a child that has exited but whose parent hasn't called wait().
// The kernel keeps minimal info about it until the parent retrieves the status.

fn exercise7_zombie_demo() !void {
    std.debug.print("\n=== Exercise 7: Zombie Process Demo ===\n", .{});

    const pid = c.fork();

    if (pid < 0) {
        return error.ForkFailed;
    } else if (pid == 0) {
        std.debug.print("Child: Exiting immediately\n", .{});
        c.exit(0);
    } else {
        std.debug.print("Parent: Child created (PID {})\n", .{pid});
        std.debug.print("Parent: NOT calling wait() - child becomes zombie\n", .{});
        std.debug.print("Parent: Run 'ps aux | grep Z' in another terminal to see it\n", .{});
        _ = c.sleep(5); // Give time to observe

        // Now clean up
        _ = c.wait(null);
        std.debug.print("Parent: Called wait(), zombie is gone\n", .{});
    }
}

// ============================================================================
// TODO Exercises for You
// ============================================================================

// TODO: Exercise 8 - Implement a simple shell
// A shell is a loop that:
// 1. Prints a prompt
// 2. Reads a command
// 3. fork()s a child
// 4. Child exec()s the command
// 5. Parent wait()s for child
// 6. Repeat
//
// fn exercise8_simple_shell() !void {
//     // Your implementation here
// }

// TODO: Exercise 9 - Pipeline (like "ls | grep foo")
// Create two children connected by a pipe
// Child 1 runs first command, output goes to pipe
// Child 2 reads from pipe, runs second command
//
// fn exercise9_pipeline() !void {
//     // Your implementation here
// }

// ============================================================================
// Main
// ============================================================================

pub fn main() !void {
    std.debug.print("===========================================\n", .{});
    std.debug.print("  Process Management Exercises (Zig)\n", .{});
    std.debug.print("===========================================\n", .{});

    try exercise1_basic_fork();
    try exercise2_variable_independence();
    try exercise3_process_ordering();
    try exercise4_exec();
    try exercise5_pipes();
    try exercise6_multiple_children();

    // Uncomment to run zombie demo (takes 5+ seconds)
    // try exercise7_zombie_demo();

    std.debug.print("\n=== All exercises completed! ===\n", .{});
}
