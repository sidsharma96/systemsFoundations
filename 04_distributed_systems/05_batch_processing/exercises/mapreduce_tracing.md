# Exercise: MapReduce Tracing

## Exercise 1: Word Count

Trace the classic word count example through MapReduce.

### Input
```
Split 1: "the quick brown fox"
Split 2: "the fox jumps"
Split 3: "quick quick fox"
```

### Task

Fill in each stage:

**Map Phase (3 mappers, one per split):**
```
Mapper 1 output:
  ?

Mapper 2 output:
  ?

Mapper 3 output:
  ?
```

**Shuffle Phase (partition by first letter: a-m -> Reducer 1, n-z -> Reducer 2):**
```
To Reducer 1:
  ?

To Reducer 2:
  ?
```

**Reduce Phase:**
```
Reducer 1 output:
  ?

Reducer 2 output:
  ?
```

<details>
<summary>Solution</summary>

```
Map Phase:
Mapper 1: (the,1), (quick,1), (brown,1), (fox,1)
Mapper 2: (the,1), (fox,1), (jumps,1)
Mapper 3: (quick,1), (quick,1), (fox,1)

Shuffle (a-m to R1, n-z to R2):
To Reducer 1: brown->[1], fox->[1,1,1], jumps->[1]
To Reducer 2: the->[1,1], quick->[1,1,1]

Reduce:
Reducer 1: (brown,1), (fox,3), (jumps,1)
Reducer 2: (the,2), (quick,3)
```
</details>

---

## Exercise 2: Inverted Index

Build a search index mapping words to documents.

### Input
```
doc1.txt: "hello world"
doc2.txt: "hello there"
doc3.txt: "world peace"
```

### Task

Design the MapReduce job:
1. What does the mapper emit?
2. What does the reducer produce?
3. Trace through the example input.

**Expected output:**
```
hello -> [doc1, doc2]
peace -> [doc3]
there -> [doc2]
world -> [doc1, doc3]
```

---

## Exercise 3: Top-K URLs

Find the 10 most frequently accessed URLs from web logs.

### Input (sample)
```
log1: /home, /about, /home, /products
log2: /home, /home, /contact
log3: /products, /home, /about
```

### Challenge
A naive approach uses two MapReduce jobs. Design both.

**Job 1: Count URLs**
```
Mapper emits: ?
Reducer produces: ?
```

**Job 2: Find Top K**
```
Mapper emits: ?
Reducer produces: ?
```

### Optimization Challenge
Can you do this in a single MapReduce job? What are the tradeoffs?

---

## Exercise 4: Distributed Grep

Find all lines containing a pattern across a large dataset.

### Input
```
file1: "error: disk full"
       "info: started"
       "error: timeout"
file2: "info: completed"
       "error: connection failed"
```

### Task
Design a MapReduce job to find all lines containing "error".

**Questions:**
1. Do you need a reducer?
2. What's the mapper output?
3. How does this compare to Unix grep?

---

## Exercise 5: Session Analysis

Analyze user sessions from clickstream data.

### Input
```
user_id, timestamp, action
1, 10:00, login
1, 10:05, view_page
1, 10:30, view_page  <- New session (>20min gap)
1, 10:35, logout
2, 10:00, login
2, 10:10, purchase
```

### Task
Calculate session statistics per user:
- Number of sessions
- Average session length
- Actions per session

**Hint:** Sessions are separated by gaps > 20 minutes.

---

## Exercise 6: Data Skew

### Scenario
You're counting page views by URL. One URL ("/home") accounts for 90% of all views.

```
/home: 900M views
/about: 10M views
/contact: 5M views
... (100K other URLs with few views each)
```

### Questions
1. What problem does this cause in MapReduce?
2. How would you detect this problem?
3. Propose two solutions.

### Solution Approaches

**Approach 1: Salted Keys**
```
Instead of:
  (/home, 1)

Emit:
  (/home_0, 1) through (/home_99, 1)  <- Random suffix

Add a second job to aggregate salted keys.
```

**Approach 2: Combiner**
```
Run a combiner on mapper output before shuffle.
Mapper output: (/home,1), (/home,1), ...
After combiner: (/home, 1000)  <- Much less data to shuffle
```

---

## Exercise 7: PageRank Iteration

PageRank requires multiple iterations. Design the MapReduce jobs.

### Graph
```
A -> B, C
B -> C
C -> A
D -> A, B
```

### PageRank Formula
```
PR(page) = 0.15 + 0.85 * sum(PR(neighbor) / outlinks(neighbor))
```

### Task
Design one iteration of PageRank:

**Input:** Current PageRank values
```
A: 0.25
B: 0.25
C: 0.25
D: 0.25
```

**Mapper:** What does it emit for each page?

**Reducer:** How does it compute new PageRank?

**Output:** New PageRank values after one iteration.

---

## Exercise 8: Comparing Frameworks

Given this computation:
```
1. Read log files
2. Filter lines containing "ERROR"
3. Extract timestamp and message
4. Group by hour
5. Count errors per hour
6. Sort by count (descending)
7. Take top 10
```

### Task
Write this in:
1. Unix pipeline
2. MapReduce (how many jobs?)
3. Spark (pseudocode)

### Compare
| Aspect | Unix | MapReduce | Spark |
|--------|------|-----------|-------|
| # of passes over data | ? | ? | ? |
| Intermediate storage | ? | ? | ? |
| Parallelism | ? | ? | ? |
| Fault tolerance | ? | ? | ? |
