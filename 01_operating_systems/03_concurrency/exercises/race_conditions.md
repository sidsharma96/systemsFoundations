# Exercise: Race Conditions

## Objective
Learn to identify race conditions, understand why they occur, and fix them correctly.

## What is a Race Condition?

A race condition occurs when:
1. Multiple threads access shared data
2. At least one access is a write
3. Accesses are not properly synchronized

The outcome depends on the unpredictable timing of thread execution.

## Exercise 1: Identify the Race

For each code snippet, identify:
1. What shared data is accessed?
2. Where is the race condition?
3. What could go wrong?

### Snippet A: Counter
```c
int counter = 0;

void increment() {
    counter++;
}

// Thread 1 calls increment() 1000 times
// Thread 2 calls increment() 1000 times
// Expected final value: 2000
// Actual: Sometimes less than 2000
```

**Questions**:
1. Why might the final value be less than 2000?
2. Draw a timing diagram showing how two increments can "lose" one update.
3. What is the critical section here?

### Snippet B: Lazy Initialization
```c
static Object* singleton = NULL;

Object* get_instance() {
    if (singleton == NULL) {
        singleton = create_object();
    }
    return singleton;
}
```

**Questions**:
1. What could go wrong with concurrent calls?
2. Could this create multiple objects?
3. Could this return a partially constructed object?

### Snippet C: Check-then-Act
```c
int balance = 100;

void withdraw(int amount) {
    if (balance >= amount) {
        balance -= amount;
    }
}

// Thread 1: withdraw(80)
// Thread 2: withdraw(80)
```

**Questions**:
1. Can both withdrawals succeed?
2. What would be the final balance?
3. This is a classic TOCTOU bug. What does TOCTOU stand for?

### Snippet D: List Modification
```c
struct node {
    int data;
    struct node* next;
};

struct node* head = NULL;

void add_to_front(int value) {
    struct node* new_node = malloc(sizeof(struct node));
    new_node->data = value;
    new_node->next = head;
    head = new_node;
}
```

**Questions**:
1. What could go wrong with concurrent insertions?
2. Draw a diagram showing how a node could be lost.
3. Which operations need to be atomic?

## Exercise 2: Fix the Races

Provide corrected versions of each snippet from Exercise 1.

### Fix A: Counter
```c
// Your solution here
```

### Fix B: Lazy Initialization (Double-Checked Locking)
```c
// Your solution here
// Hint: Be careful - naive double-checked locking is broken!
```

### Fix C: Check-then-Act
```c
// Your solution here
```

### Fix D: List Modification
```c
// Your solution here
```

## Exercise 3: Reasoning About Correctness

### Scenario: Bank Transfer
```c
pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

void transfer(Account* from, Account* to, int amount) {
    pthread_mutex_lock(&lock);
    if (from->balance >= amount) {
        from->balance -= amount;
        to->balance += amount;
    }
    pthread_mutex_unlock(&lock);
}
```

**Questions**:
1. Is this correct? What invariant does the lock protect?
2. What is the performance problem with this approach?
3. How could you improve it while maintaining correctness?

### Scenario: Improved Bank Transfer (per-account locks)
```c
void transfer(Account* from, Account* to, int amount) {
    pthread_mutex_lock(&from->lock);
    pthread_mutex_lock(&to->lock);

    if (from->balance >= amount) {
        from->balance -= amount;
        to->balance += amount;
    }

    pthread_mutex_unlock(&to->lock);
    pthread_mutex_unlock(&from->lock);
}
```

**Questions**:
1. Is this correct for single transfers?
2. What happens if Thread 1 transfers A->B and Thread 2 transfers B->A?
3. How would you fix the deadlock potential?

## Exercise 4: Timing Windows

Consider this code:
```c
int ready = 0;
int data = 0;

void producer() {
    data = 42;          // Line P1
    ready = 1;          // Line P2
}

void consumer() {
    while (ready == 0)  // Line C1
        ;               // spin
    printf("%d\n", data); // Line C2
}
```

**Questions**:
1. Without any synchronization, could the consumer print 0?
2. Why might the compiler or CPU reorder these operations?
3. What synchronization would fix this?

## Exercise 5: Finding Races in Real Code

Review this pseudocode for a thread pool:
```c
struct task_queue {
    Task* tasks[MAX_TASKS];
    int head, tail;
    int count;
};

void enqueue(Task* task) {
    if (count < MAX_TASKS) {
        tasks[tail] = task;
        tail = (tail + 1) % MAX_TASKS;
        count++;
    }
}

Task* dequeue() {
    if (count > 0) {
        Task* task = tasks[head];
        head = (head + 1) % MAX_TASKS;
        count--;
        return task;
    }
    return NULL;
}
```

**Questions**:
1. List all the race conditions you can find.
2. Which variables are shared?
3. Write a corrected version using mutex and condition variable.

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1 Solutions

**Snippet A**: The increment `counter++` is three operations:
1. Load counter to register
2. Increment register
3. Store back to counter

If both threads load the same value (e.g., 100), both increment to 101 and store 101. One increment is lost.

**Snippet B**: Two threads could both see `singleton == NULL` and both call `create_object()`. Also, one thread might see a partially constructed object if `singleton` is assigned before construction completes.

**Snippet C**: TOCTOU = Time Of Check to Time Of Use. Both threads check balance >= 80 (sees 100), both pass, both withdraw, final balance = -60.

**Snippet D**: Two threads could both read `head`, create nodes pointing to the old head, then both update `head`. One node is lost.

### Exercise 2 Solutions

**Fix A**:
```c
pthread_mutex_t counter_lock = PTHREAD_MUTEX_INITIALIZER;
int counter = 0;

void increment() {
    pthread_mutex_lock(&counter_lock);
    counter++;
    pthread_mutex_unlock(&counter_lock);
}
```

**Fix B** (using pthread_once for correctness):
```c
static Object* singleton = NULL;
static pthread_once_t once = PTHREAD_ONCE_INIT;

static void create_singleton() {
    singleton = create_object();
}

Object* get_instance() {
    pthread_once(&once, create_singleton);
    return singleton;
}
```

**Fix C**:
```c
pthread_mutex_t balance_lock = PTHREAD_MUTEX_INITIALIZER;
int balance = 100;

void withdraw(int amount) {
    pthread_mutex_lock(&balance_lock);
    if (balance >= amount) {
        balance -= amount;
    }
    pthread_mutex_unlock(&balance_lock);
}
```

**Fix D**:
```c
pthread_mutex_t list_lock = PTHREAD_MUTEX_INITIALIZER;

void add_to_front(int value) {
    struct node* new_node = malloc(sizeof(struct node));
    new_node->data = value;

    pthread_mutex_lock(&list_lock);
    new_node->next = head;
    head = new_node;
    pthread_mutex_unlock(&list_lock);
}
```

### Exercise 3 Solutions

**Bank Transfer Deadlock Fix** (lock ordering):
```c
void transfer(Account* from, Account* to, int amount) {
    // Always lock the account with lower address first
    Account* first = (from < to) ? from : to;
    Account* second = (from < to) ? to : from;

    pthread_mutex_lock(&first->lock);
    pthread_mutex_lock(&second->lock);

    if (from->balance >= amount) {
        from->balance -= amount;
        to->balance += amount;
    }

    pthread_mutex_unlock(&second->lock);
    pthread_mutex_unlock(&first->lock);
}
```

### Exercise 4 Solution

Yes, the consumer could print 0 due to:
1. Compiler reordering (might move ready=1 before data=42)
2. CPU reordering (out-of-order execution)
3. Memory visibility (data write not visible to other CPU)

Fix: Use memory barriers or proper synchronization:
```c
pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
pthread_cond_t cond = PTHREAD_COND_INITIALIZER;
int ready = 0;
int data = 0;

void producer() {
    pthread_mutex_lock(&lock);
    data = 42;
    ready = 1;
    pthread_cond_signal(&cond);
    pthread_mutex_unlock(&lock);
}

void consumer() {
    pthread_mutex_lock(&lock);
    while (ready == 0)
        pthread_cond_wait(&cond, &lock);
    printf("%d\n", data);
    pthread_mutex_unlock(&lock);
}
```

</details>
