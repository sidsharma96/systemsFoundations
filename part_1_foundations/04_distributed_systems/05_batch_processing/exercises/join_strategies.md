# Exercise: Join Strategies in Batch Processing

## Background

Joining datasets is one of the most expensive operations in batch processing. Choosing the right join strategy can make the difference between a job that runs in minutes versus hours.

---

## Exercise 1: Sort-Merge Join

### Scenario
Join user profiles (10GB) with activity logs (1TB).

**Users:**
```
user_id, name, country
1, Alice, US
2, Bob, UK
3, Carol, US
```

**Activity:**
```
user_id, action, timestamp
1, view, 2024-01-01 10:00
1, click, 2024-01-01 10:05
2, view, 2024-01-01 10:00
1, purchase, 2024-01-01 10:10
```

### Task

Trace through the sort-merge join:

**Step 1: Map Phase**
What key-value pairs does each mapper emit?

Users mapper:
```
?
```

Activity mapper:
```
?
```

**Step 2: Shuffle**
After partitioning by user_id, what does each reducer receive?

**Step 3: Reduce Phase**
How does the reducer produce joined output?

---

## Exercise 2: Broadcast Join

### Scenario
Same data as Exercise 1, but using broadcast join.

### Questions

1. Which table should be broadcast? Why?

2. How is the small table distributed?
```
Before job starts:
  ?
```

3. What does the mapper do?
```
For each activity record:
  ?
```

4. Is a reducer needed?

5. Compare network traffic:
   - Sort-merge join: ?
   - Broadcast join: ?

---

## Exercise 3: Choosing Join Strategies

For each scenario, recommend a join strategy and explain why.

### Scenario A
- Table 1: 100GB user profiles
- Table 2: 10TB activity logs
- Join key: user_id
- Both tables already partitioned by user_id

**Best strategy:** ?
**Why:** ?

### Scenario B
- Table 1: 500MB country codes
- Table 2: 5TB sales records
- Join key: country_code

**Best strategy:** ?
**Why:** ?

### Scenario C
- Table 1: 2TB orders
- Table 2: 2TB shipments
- Join key: order_id
- Neither table is partitioned

**Best strategy:** ?
**Why:** ?

### Scenario D
- Table 1: 100GB products
- Table 2: 1TB click events
- Join: click.url LIKE '%/product/' + product.id + '%'
- (Not an equi-join!)

**Best strategy:** ?
**Why:** ?

---

## Exercise 4: Multi-Way Joins

### Scenario
Join three tables:
- Users (1GB): user_id, name
- Orders (100GB): order_id, user_id, product_id
- Products (10GB): product_id, name, price

Goal: For each order, get user name and product info.

### Task

Design the join strategy. You have two options:

**Option A: Sequential joins**
```
Job 1: Users JOIN Orders -> temp
Job 2: temp JOIN Products -> output
```

**Option B: Single job with multiple join keys**
```
?
```

### Questions
1. How many MapReduce jobs for Option A?
2. How much intermediate data is written?
3. Can you do it in fewer jobs?
4. What's the tradeoff?

---

## Exercise 5: Handling Skewed Joins

### Scenario
Joining user activity with user profiles, but:
- 90% of activity is from 100 "power users"
- 10% is from 10M regular users

```
Activity per user:
  Power users (100): 10M activities each = 1B total
  Regular users (10M): 100 activities each = 1B total
```

### Problem
The reducers handling power users will be much slower!

### Task
Design a solution using one of these techniques:

**Technique 1: Salted Join**
```
1. Identify skewed keys
2. Salt the skewed keys (add random suffix)
3. Replicate the other table for skewed keys
4. Join with salted keys
```

Draw the data flow for a salted join.

**Technique 2: Separate Processing**
```
1. Separate skewed and non-skewed data
2. Process skewed data with broadcast join
3. Process non-skewed data with sort-merge join
4. Union results
```

Which approach would you choose? Why?

---

## Exercise 6: Join Ordering

### Scenario
Join four tables to produce a report:
- A: 1TB (1B rows)
- B: 100GB (100M rows)
- C: 10GB (10M rows)
- D: 1GB (1M rows)

Join conditions:
- A.x = B.x (10M matches)
- B.y = C.y (5M matches)
- C.z = D.z (1M matches)

### Task

Compare these join orders:

**Order 1:** ((A ⋈ B) ⋈ C) ⋈ D

Calculate intermediate sizes:
```
A ⋈ B = ? rows, ? GB (estimate)
(A ⋈ B) ⋈ C = ? rows
((A ⋈ B) ⋈ C) ⋈ D = ? rows
```

**Order 2:** A ⋈ (B ⋈ (C ⋈ D))

Calculate intermediate sizes:
```
C ⋈ D = ? rows
B ⋈ (C ⋈ D) = ? rows
A ⋈ (B ⋈ (C ⋈ D)) = ? rows
```

Which order is more efficient? Why?

---

## Exercise 7: Implementing Joins in Spark

Write Spark code for each join type.

### Data
```python
users = spark.read.parquet("users/")  # (user_id, name)
events = spark.read.parquet("events/")  # (user_id, action)
```

### Tasks

**Task 1: Sort-Merge Join**
```python
# Default join behavior
result = ?
```

**Task 2: Broadcast Join**
```python
# Force broadcast of users table
from pyspark.sql.functions import broadcast
result = ?
```

**Task 3: Check Join Strategy**
```python
# How to see which join strategy Spark chose?
result.explain()
```

### Questions
1. When does Spark automatically broadcast?
2. How can you force a specific join strategy?
3. What configuration controls broadcast threshold?

---

## Solutions

### Exercise 1 Solution

**Map Phase:**
```
Users mapper emits:
  (1, ("user", "Alice", "US"))
  (2, ("user", "Bob", "UK"))
  (3, ("user", "Carol", "US"))

Activity mapper emits:
  (1, ("activity", "view", "2024-01-01 10:00"))
  (1, ("activity", "click", "2024-01-01 10:05"))
  (2, ("activity", "view", "2024-01-01 10:00"))
  (1, ("activity", "purchase", "2024-01-01 10:10"))
```

**Shuffle (grouped by key):**
```
user_id=1: [("user","Alice","US"), ("activity",...), ("activity",...), ("activity",...)]
user_id=2: [("user","Bob","UK"), ("activity",...)]
user_id=3: [("user","Carol","US")]  <- No activities!
```

**Reduce:**
```
For user_id=1:
  Cross product: user record × each activity record
  Output: (1, Alice, US, view, ...), (1, Alice, US, click, ...), ...
```

### Exercise 5 Solution

**Salted Join approach for skewed keys:**

```
Step 1: Identify power users (user_ids with > 1M activities)
  power_users = [101, 102, ..., 200]

Step 2: For activities of power users, add random salt 0-99
  (101, activity) -> (101_42, activity)  # random suffix

Step 3: Replicate user profiles for power users 100x
  (101, "Alice") -> (101_0, "Alice"), (101_1, "Alice"), ..., (101_99, "Alice")

Step 4: Regular join now works - load is spread across 100 reducers per power user

Step 5: Remove salt from output
```
