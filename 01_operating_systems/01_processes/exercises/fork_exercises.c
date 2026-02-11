/*
 * Fork Exercises
 *
 * Practice with the Unix process API: fork(), exec(), wait()
 *
 * OSTEP Reference: Chapter 5
 *
 * Compile: gcc -Wall -o fork_exercises fork_exercises.c
 * Run: ./fork_exercises
 *
 * Exercises:
 * 1. Predict the output before running
 * 2. Modify code to achieve specific behaviors
 * 3. Handle edge cases and errors properly
 */

#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/wait.h>
#include <string.h>
#include <errno.h>


/*
 * Exercise 1: Basic Fork
 *
 * Question: How many times is "Hello" printed?
 * Predict before running!
 */
void exercise1_basic_fork(void) {
    printf("\n=== Exercise 1: Basic Fork ===\n");

    fork();
    printf("Hello\n");
}


/*
 * Exercise 2: Fork Tree
 *
 * Question: How many processes exist at the end?
 * How many times is "X" printed?
 */
void exercise2_fork_tree(void) {
    printf("\n=== Exercise 2: Fork Tree ===\n");

    fork();
    fork();
    printf("X (PID: %d)\n", getpid());
}


/*
 * Exercise 3: Variable Independence
 *
 * Question: What is the final value of x in parent? In child?
 */
void exercise3_variable_independence(void) {
    printf("\n=== Exercise 3: Variable Independence ===\n");

    int x = 100;

    pid_t pid = fork();
    if (pid == 0) {
        // Child
        x = x + 10;
        printf("Child: x = %d\n", x);
    } else {
        // Parent
        x = x - 10;
        printf("Parent: x = %d\n", x);
    }
}


/*
 * Exercise 4: Ordering with Wait
 *
 * Question: What is the guaranteed ordering of A, B, C?
 */
void exercise4_ordering(void) {
    printf("\n=== Exercise 4: Ordering ===\n");

    pid_t pid = fork();

    if (pid == 0) {
        printf("A\n");
        exit(0);
    } else {
        wait(NULL);  // Wait for child
        printf("B\n");
    }
    printf("C\n");
}


/*
 * Exercise 5: Exit Status
 *
 * Demonstrate how parent retrieves child's exit status.
 */
void exercise5_exit_status(void) {
    printf("\n=== Exercise 5: Exit Status ===\n");

    pid_t pid = fork();

    if (pid == 0) {
        // Child exits with status 42
        printf("Child (PID %d) exiting with status 42\n", getpid());
        exit(42);
    } else {
        int status;
        pid_t child_pid = wait(&status);

        if (WIFEXITED(status)) {
            printf("Child %d exited with status: %d\n",
                   child_pid, WEXITSTATUS(status));
        }
    }
}


/*
 * Exercise 6: Exec
 *
 * Replace the current process image with another program.
 */
void exercise6_exec(void) {
    printf("\n=== Exercise 6: Exec ===\n");

    pid_t pid = fork();

    if (pid == 0) {
        // Child: execute 'ls -la'
        printf("Child about to exec ls...\n");

        char *args[] = {"ls", "-la", NULL};
        execvp("ls", args);

        // This only runs if exec fails!
        perror("execvp failed");
        exit(1);
    } else {
        wait(NULL);
        printf("Parent: child finished executing ls\n");
    }
}


/*
 * Exercise 7: Pipe Communication
 *
 * Parent and child communicate through a pipe.
 */
void exercise7_pipe(void) {
    printf("\n=== Exercise 7: Pipe ===\n");

    int pipefd[2];  // pipefd[0] for reading, pipefd[1] for writing

    if (pipe(pipefd) == -1) {
        perror("pipe");
        exit(1);
    }

    pid_t pid = fork();

    if (pid == 0) {
        // Child: write to pipe
        close(pipefd[0]);  // Close unused read end

        const char *message = "Hello from child!";
        write(pipefd[1], message, strlen(message) + 1);
        printf("Child: sent message through pipe\n");

        close(pipefd[1]);
        exit(0);
    } else {
        // Parent: read from pipe
        close(pipefd[1]);  // Close unused write end

        char buffer[100];
        read(pipefd[0], buffer, sizeof(buffer));
        printf("Parent: received '%s'\n", buffer);

        close(pipefd[0]);
        wait(NULL);
    }
}


/*
 * Exercise 8: Multiple Children
 *
 * Create multiple children and wait for all of them.
 */
void exercise8_multiple_children(void) {
    printf("\n=== Exercise 8: Multiple Children ===\n");

    int num_children = 3;
    pid_t children[3];

    for (int i = 0; i < num_children; i++) {
        pid_t pid = fork();

        if (pid == 0) {
            // Child
            printf("Child %d (PID %d) starting\n", i, getpid());
            sleep(i + 1);  // Different sleep times
            printf("Child %d (PID %d) done\n", i, getpid());
            exit(i);
        } else {
            children[i] = pid;
        }
    }

    // Parent waits for all children
    for (int i = 0; i < num_children; i++) {
        int status;
        pid_t pid = wait(&status);
        printf("Parent: child %d finished with status %d\n",
               pid, WEXITSTATUS(status));
    }
}


/*
 * Exercise 9: Zombie Process
 *
 * Demonstrates what happens when parent doesn't wait.
 * Run 'ps aux | grep zombie' in another terminal to see the zombie!
 */
void exercise9_zombie(void) {
    printf("\n=== Exercise 9: Zombie Process ===\n");
    printf("Run 'ps aux | grep Z' in another terminal within 5 seconds!\n");

    pid_t pid = fork();

    if (pid == 0) {
        printf("Child (PID %d) exiting immediately\n", getpid());
        exit(0);
    } else {
        // Parent does NOT call wait - child becomes zombie
        printf("Parent sleeping for 5 seconds (child is zombie)...\n");
        sleep(5);
        printf("Parent now waiting...\n");
        wait(NULL);
        printf("Zombie cleaned up!\n");
    }
}


/*
 * Exercise 10: Orphan Process
 *
 * What happens when parent exits before child?
 */
void exercise10_orphan(void) {
    printf("\n=== Exercise 10: Orphan Process ===\n");

    pid_t pid = fork();

    if (pid == 0) {
        printf("Child (PID %d, Parent: %d) starting...\n",
               getpid(), getppid());
        sleep(2);
        printf("Child (PID %d, Parent: %d) - parent changed!\n",
               getpid(), getppid());
        // Note: parent PID will likely be 1 (init) or another reaper
        exit(0);
    } else {
        printf("Parent (PID %d) exiting immediately...\n", getpid());
        exit(0);  // Parent exits, child becomes orphan
    }
}


/*
 * CHALLENGE: Implement a simple shell
 *
 * TODO: Implement a shell that:
 * 1. Reads commands from stdin
 * 2. Forks a child to execute each command
 * 3. Waits for the command to complete
 * 4. Loops until user types 'exit'
 */
void challenge_simple_shell(void) {
    printf("\n=== Challenge: Simple Shell ===\n");
    printf("Type commands (or 'exit' to quit)\n");

    char line[256];

    while (1) {
        printf("mysh> ");
        fflush(stdout);

        if (fgets(line, sizeof(line), stdin) == NULL) {
            break;
        }

        // Remove newline
        line[strcspn(line, "\n")] = 0;

        if (strcmp(line, "exit") == 0) {
            break;
        }

        if (strlen(line) == 0) {
            continue;
        }

        /*
         * TODO: Implement command execution
         *
         * Steps:
         * 1. Fork a child process
         * 2. In child: parse line into args and call execvp
         * 3. In parent: wait for child
         *
         * Hint: You can use strtok() to split the line into words
         */

        printf("TODO: Execute '%s'\n", line);
    }

    printf("Shell exiting.\n");
}


int main(int argc, char *argv[]) {
    printf("Fork Exercises\n");
    printf("==============\n");

    if (argc > 1) {
        int ex = atoi(argv[1]);
        switch (ex) {
            case 1: exercise1_basic_fork(); break;
            case 2: exercise2_fork_tree(); break;
            case 3: exercise3_variable_independence(); break;
            case 4: exercise4_ordering(); break;
            case 5: exercise5_exit_status(); break;
            case 6: exercise6_exec(); break;
            case 7: exercise7_pipe(); break;
            case 8: exercise8_multiple_children(); break;
            case 9: exercise9_zombie(); break;
            case 10: exercise10_orphan(); break;
            case 11: challenge_simple_shell(); break;
            default:
                printf("Unknown exercise: %d\n", ex);
                return 1;
        }
    } else {
        printf("\nUsage: %s <exercise_number>\n", argv[0]);
        printf("\nExercises:\n");
        printf("  1  - Basic fork\n");
        printf("  2  - Fork tree\n");
        printf("  3  - Variable independence\n");
        printf("  4  - Ordering with wait\n");
        printf("  5  - Exit status\n");
        printf("  6  - Exec\n");
        printf("  7  - Pipe communication\n");
        printf("  8  - Multiple children\n");
        printf("  9  - Zombie process\n");
        printf("  10 - Orphan process\n");
        printf("  11 - Simple shell (challenge)\n");
    }

    return 0;
}
