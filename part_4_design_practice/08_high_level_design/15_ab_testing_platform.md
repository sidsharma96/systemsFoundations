# Design: A/B Testing Platform

## Brief

Design a feature experimentation and A/B testing platform — like Statsig, LaunchDarkly's experimentation layer, or Optimizely — that enables product teams to run controlled experiments at scale. The system assigns users to variants deterministically, collects behavioral metrics, and computes statistically valid results so teams can make data-driven shipping decisions.

## Before You Begin

Spend 5 minutes thinking about:
- What's the difference between a feature flag (on/off) and an A/B test (variant assignment + statistical measurement)? Where does the flag system end and the experimentation platform begin?
- If you assign users to experiment variants using `hash(user_id + experiment_id) % 100`, why is this better than storing assignments in a database? What properties does hashing give you?
- How do you run 10,000 concurrent experiments without experiments interfering with each other's results?
- What goes wrong if a product manager checks experiment results every day instead of waiting for the pre-determined sample size? (The "peeking problem")
- For a two-sided marketplace like Uber, why does user-level randomization fail for pricing experiments?

## Requirements

### Functional Requirements
1. Create experiments with multiple variants (control + 1-N treatments), traffic allocation percentages, and targeting rules
2. Deterministic user-to-variant assignment via hashing — consistent across sessions, devices, and services
3. Mutual exclusion layers: assign non-overlapping user pools to experiments that could interact
4. Event ingestion: collect user actions (clicks, purchases, page views) tied to experiment assignments
5. Metric definition: define primary and guardrail metrics (conversion rate, revenue per user, latency p99)
6. Statistical analysis: compute p-values, confidence intervals, and effect sizes with configurable significance levels
7. Gradual rollout: ramp experiment exposure from 1% to 100% with sticky assignments
8. Kill switch: instantly disable an experiment variant and reassign all users to control

### Non-Functional Requirements
- **Assignment latency**: <5ms per assignment decision (SDK-side, no network call in the hot path)
- **Event ingestion throughput**: 10B+ events/day with <30 second end-to-end latency to the metric pipeline
- **Assignment consistency**: same user always gets the same variant for a given experiment (deterministic)
- **Statistical correctness**: false positive rate controlled at configured alpha (typically 0.05)
- **Availability**: 99.99% for the assignment path (experiments can't break production if the platform is down)
- **Result freshness**: experiment dashboards updated within 1 hour of event collection

### Out of Scope
- Multi-armed bandit / adaptive allocation (mention but don't design)
- Experiment design wizard or sample size calculator UI
- ML model experimentation (model A vs. model B training pipelines)
- Regulatory compliance (GDPR consent for experimentation)
- Visual editor for web page experiments (Optimizely-style WYSIWYG)

## Scale Parameters

- **Concurrent experiments**: ~10,000 active at any time (Meta runs 10,000+, Netflix ~5,000)
- **Daily active users in experiments**: ~500M
- **Assignment evaluations per second**: ~2M (across all services)
- **Events ingested per day**: ~10B (clicks, impressions, conversions, revenue events)
- **Unique metrics tracked**: ~50,000 across all experiments
- **Experiment duration**: median 14 days, range 3-90 days
- **Variants per experiment**: 2-5 (most are simple A/B with 2 variants)
- **Mutual exclusion layers**: ~200 active layers
- **Event payload size**: ~500 bytes average per event
- **Raw event storage**: ~5TB/day, retained for 90 days (~450TB total)
- **Experiment configurations**: ~50KB total for all 10,000 experiments (small, easily cacheable)

## Design Sections

### 1. Experiment Configuration and Targeting

Think about: An experiment has a name, hypothesis, variants with traffic allocation, targeting rules (only iOS users, only US market), and a mutual exclusion layer assignment. The configuration must be compact enough to cache locally in every service that evaluates assignments.

Consider:
- Experiment data model: experiment ID, salt, variants (name, weight), targeting rules, mutual exclusion layer ID, start/end date, status (draft, running, paused, completed)
- Traffic allocation: percentages per variant (e.g., control: 50%, treatment: 50%) that must sum to 100% of the experiment's allocated traffic
- Targeting rules: user attributes (country, platform, account age) used to filter eligible users before assignment
- Mutual exclusion layers: partition the user space (0-99 buckets) across experiments so no user is in two conflicting experiments simultaneously
- Configuration distribution: push experiment configs to all services via the same mechanism as feature flags (SSE, polling, SDK cache)

**Interviewer follow-up**: "You have 10,000 experiments and 200 mutual exclusion layers. Each layer partitions users into non-overlapping segments. How do you model layers so that adding a new experiment to a layer doesn't require recalculating assignments for existing experiments?"

**Interviewer follow-up**: "A product manager wants to run an experiment only on 'power users' — users who have logged in at least 20 times in the past month. This attribute isn't available at assignment time. How do you handle targeting rules that depend on computed/derived attributes?"

### 2. Deterministic Assignment

Think about: The assignment function `hash(user_id + experiment_salt) % 100` maps each user to a bucket (0-99). The experiment's traffic allocation maps buckets to variants. This is stateless — no database lookup, no per-user storage, computable by any service independently.

Consider:
- Hash function choice: MD5, MurmurHash3, SHA-256 — must be fast, uniform, and deterministic. MurmurHash3 is common (fast, good distribution, not cryptographic — which is fine here)
- Two-level hashing: first hash determines the mutual exclusion layer bucket, second hash determines the variant within the experiment
- Salt per experiment: `hash(user_id + experiment_salt)` ensures different experiments get independent assignments (same user can be in treatment for experiment A and control for experiment B)
- Consistency during rollout changes: when traffic allocation changes from 10% to 20%, users in the original 10% must stay in their variant
- Cross-platform consistency: the same hash function must produce identical results in Python, Java, Go, JavaScript SDKs

**Interviewer follow-up**: "You use `hash(user_id + experiment_salt) % 100` for assignment. A new experiment is created with salt 'checkout_v2'. It turns out that users assigned to bucket 0-49 in this experiment significantly overlap with bucket 0-49 in another experiment with a different salt. Is this a real risk? How do you verify assignment independence?"

**Interviewer follow-up**: "Your mobile app caches the experiment config and computes assignments locally. The user clears the app cache and reinstalls. Will they get the same variant? What if the user is logged out — how do you assign anonymous users deterministically?"

### 3. Event Collection and Metric Computation

Think about: Every user action — page views, clicks, purchases, latency measurements — is an event that must be joined with the user's experiment assignments to compute per-variant metrics. At 10B events/day, this is a streaming data pipeline problem.

Consider:
- Event schema: `{user_id, event_type, timestamp, properties, experiment_assignments: [{exp_id, variant}]}`
- Assignment logging: log the assignment decision (user X → variant B for experiment Y) at assignment time, not just at event time. This creates the "exposure log."
- Metric types: count metrics (clicks), ratio metrics (conversion rate = purchases/visitors), mean metrics (average revenue per user), percentile metrics (p99 latency)
- Pre-experiment bias: compare control and treatment groups on pre-experiment behavior to detect randomization failures (SRM — Sample Ratio Mismatch)
- Aggregation pipeline: raw events → per-user per-experiment per-variant daily aggregates → per-variant metric summaries

**Interviewer follow-up**: "You're computing 'revenue per user' for an experiment. Some users make purchases 3 days after first seeing the treatment. How do you attribute this delayed conversion? What's the attribution window, and how does it affect your pipeline?"

**Interviewer follow-up**: "A user is assigned to the treatment variant on Monday. On Wednesday, the experiment is paused and resumed on Friday with a different traffic allocation. The user makes a purchase on Saturday. Which variant does this purchase count toward?"

### 4. Statistical Analysis Engine

Think about: The analysis engine computes whether the observed difference between control and treatment is statistically significant or due to random chance. Getting the statistics wrong means shipping harmful features or missing beneficial ones.

Consider:
- Frequentist approach: two-sample t-test or z-test, p-value < alpha (typically 0.05), confidence intervals. Requires fixed sample size determined before the experiment starts.
- Bayesian approach: compute posterior probability that treatment is better than control. No fixed sample size, but requires prior specification. Statsig and some teams at Netflix use Bayesian methods.
- Sequential testing: allows continuous monitoring without inflating false positive rates. Methods like always-valid p-values (mSPRT) or group sequential designs let you "peek" safely.
- Multiple comparisons: testing 50 metrics on one experiment inflates false discovery rate. Bonferroni correction (conservative) or Benjamini-Hochberg (less conservative) adjustments.
- Minimum Detectable Effect (MDE): the smallest effect size the experiment is powered to detect. Drives sample size requirements. A 0.1% conversion lift needs millions of users; a 5% lift needs thousands.
- Variance reduction: CUPED (Controlled-experiment Using Pre-Experiment Data) reduces variance by 20-50%, enabling faster experiments. Used at Meta, Microsoft, Netflix.

**Interviewer follow-up**: "A product manager runs an experiment for 2 weeks. After 3 days, they check the dashboard and see p=0.03 — 'significant!' They want to ship. Why is this problematic? How does your platform prevent premature decisions?"

**Interviewer follow-up**: "An experiment has 50 tracked metrics. Three show p<0.05. The PM claims three features improved. How many of these are likely false positives? How does your platform communicate this to non-statisticians?"

### 5. Interaction Detection and Isolation

Think about: When two experiments modify related features (e.g., one changes checkout button color, another changes checkout flow), they can interact — the combined effect isn't the sum of individual effects. At 10,000 concurrent experiments, interactions are inevitable without isolation.

Consider:
- Mutual exclusion layers: partition users so experiments in the same layer never overlap. Google's experiment infrastructure uses ~20 layers (UI layer, ranking layer, ads layer, etc.)
- Overlapping experiments: experiments in different layers can overlap (same user in both). This is safe only if the experiments are independent (UI color experiment + backend latency experiment).
- Interaction detection: monitor metrics for unexpected patterns when two experiments overlap. Use factorial analysis or interaction terms in regression models.
- Layer design: too few layers = limited experiment capacity per layer. Too many layers = small per-experiment sample sizes (each layer gets 1/N of traffic).
- Holdout groups: reserve 1-5% of users who see no experiments at all, providing a clean baseline for measuring cumulative experiment impact over time.

**Interviewer follow-up**: "You have a 'checkout layer' with 5 concurrent experiments, each getting 20% of traffic. A PM wants to add a 6th experiment. There's no room in the layer. What are the options? Can you expand the layer or compress existing experiments?"

**Interviewer follow-up**: "Two experiments in different layers both affect purchase conversion rate. How do you determine whether the observed conversion change is due to experiment A, experiment B, or their interaction? What statistical method do you use?"

### 6. Rollout and Kill Switch

Think about: Experiments often start at low traffic (1%) and ramp up. If a variant causes errors or revenue loss, it must be killed instantly. Assignment must remain sticky through rollout changes — users who were in the treatment at 1% should remain in treatment at 10%.

Consider:
- Gradual rollout: increase traffic allocation in stages (1% → 5% → 25% → 50% → 100%) with monitoring at each stage
- Sticky assignment through rollout: bucket 0-0 at 1%, buckets 0-4 at 5%, buckets 0-24 at 25%. Never reassign existing buckets.
- Kill switch: set experiment status to "killed", variant allocation to 100% control. Must propagate to all SDKs within seconds.
- Full rollout (graduation): the winning variant becomes the default. Remove the experiment, update the feature flag to serve the winning variant to 100%.
- Rollback: if post-graduation metrics regress, revert to the previous behavior. Requires the experiment infrastructure to track the "pre-experiment" state.
- Ramp-down: gradually reduce a losing variant's traffic (50% → 25% → 5% → 0%) instead of an abrupt kill, for less user disruption in long-running experiments.

**Interviewer follow-up**: "You ramp an experiment from 5% to 50%. Users in the original 5% have been in the treatment for a week. The new 45% just entered. Won't the behavior difference between 'week-old treatment users' and 'new treatment users' skew your metrics? How do you handle the novelty effect?"

**Interviewer follow-up**: "An experiment's kill switch is triggered, but 3 out of 100 SDK instances don't receive the config update due to a network partition. Those 3 instances continue serving the killed variant. How do you ensure kill switch reliability?"

## Key Trade-offs

The non-obvious decisions where reasonable engineers disagree:

1. **Stateless hashing vs. stored assignments** — Hashing (`hash(user_id + salt) % 100`) requires zero storage, is infinitely scalable, and works offline. But it can't support arbitrary targeting (e.g., "only users who purchased last week") without pre-computing eligibility. Stored assignments allow any targeting logic but require a database lookup per assignment, add latency, and create a single point of failure. The industry standard is hashing for assignment with server-side eligibility filtering for complex targeting.

2. **Sequential testing vs. fixed-horizon testing** — Fixed-horizon tests are statistically simpler and well-understood but require waiting for the full sample size — no peeking. Sequential testing (always-valid p-values, mSPRT) allows continuous monitoring and early stopping, but is more complex to implement and has slightly less statistical power. Google Vizier uses sequential testing; many teams still use fixed-horizon with guardrails against peeking.

3. **Pre-aggregated metrics vs. raw event queries** — Pre-aggregating metrics per variant per day enables instant dashboard loads and simple statistical computation. But it limits flexibility: ad-hoc segmentation ("how did the experiment perform for iOS users in France?") requires re-aggregation from raw events. The practical approach is both: pre-aggregate common metrics for dashboards, retain raw events for deep-dive analysis.

4. **Few large mutual exclusion layers vs. many small layers** — Fewer layers mean each experiment gets access to more traffic (larger sample sizes, faster significance). More layers mean better isolation between experiments but smaller per-experiment sample sizes. Google uses ~20 layers with thousands of experiments per layer. The right number depends on how many experiments interact — most don't, so most can overlap safely in different layers.

5. **Bayesian vs. frequentist analysis** — Frequentist methods (p-values, confidence intervals) are well-established, widely understood, and defensible in academic literature. Bayesian methods provide intuitive outputs ("92% probability treatment is better"), handle early stopping naturally, and allow incorporating prior knowledge. But Bayesian methods require prior specification (which can bias results) and are computationally more expensive at scale. Statsig uses a Bayesian framework; Meta and Microsoft primarily use frequentist methods with sequential testing.

## Evaluation Rubric

What a strong answer addresses:

- [ ] Explains deterministic hashing for assignment and why it's preferred over stored assignments (stateless, consistent, scalable)
- [ ] Designs mutual exclusion layers with clear bucket allocation and explains why they prevent experiment interactions
- [ ] Addresses the event ingestion pipeline at 10B events/day scale (Kafka, stream processing, aggregation)
- [ ] Discusses statistical correctness: peeking problem, multiple comparisons, sample ratio mismatch checks
- [ ] Designs the assignment SDK for <5ms latency with offline resilience (local config cache, same pattern as feature flags)
- [ ] Handles gradual rollout with sticky assignments (bucket-based ramp that preserves existing assignments)
- [ ] Addresses kill switch propagation and reliability (seconds-level propagation, fallback for unreachable instances)
- [ ] Distinguishes pre-aggregated metrics (fast dashboards) from raw event access (flexible drill-down)
- [ ] Discusses variance reduction techniques (CUPED) or mentions how large platforms accelerate experiments
- [ ] Considers network effects and marketplace experiments where user-level randomization breaks down

## Key Insights

<details>
<summary>Click to reveal after attempting the exercise</summary>

1. **Deterministic hashing (`hash(user_id + experiment_salt) % 100`) eliminates the need to store per-user assignments — the assignment is computed on-demand, stateless, and consistent across services.** Any service (web, mobile, backend, data pipeline) can independently compute the same assignment for the same user without coordination. This is why experimentation platforms scale to billions of users and 10,000+ concurrent experiments without an "assignment database." The salt ensures independence between experiments: the same user gets uncorrelated assignments across different experiments. If you're tempted to store assignments in Redis or a database, you've introduced a single point of failure and a scalability bottleneck that the hash function solves for free.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design (SDK)]], Stateless Design, Consistent Hashing, Scaling Reads

2. **Mutual exclusion layers prevent experiment interactions — users in experiment A's layer segment never overlap with experiment B's layer segment. This is how Google and Meta run 10,000+ concurrent experiments safely.** The key insight is the two-level bucketing: first, `hash(user_id + layer_salt) % 100` assigns the user to a layer bucket. Each experiment in the layer owns a range of buckets (e.g., experiment A: buckets 0-19, experiment B: buckets 20-39). Then, `hash(user_id + experiment_salt) % 100` determines the variant within that experiment. This means adding or removing experiments from a layer doesn't affect other experiments' assignments — isolation is structural, not incidental.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning (layer-based isolation)]], Traffic Management, Dealing with Contention

3. **Sequential testing solves the peeking problem: checking results daily with fixed-horizon tests inflates false positive rates from 5% to 20-30%. Sequential analysis methods (like always-valid p-values or mSPRT) allow continuous monitoring without statistical penalties.** In practice, product managers will check dashboards daily — you cannot rely on discipline to prevent peeking. The platform must either enforce lockout periods (hide results until sample size is reached) or use sequential testing that is mathematically valid under continuous monitoring. Google Vizier and Statsig use sequential methods. Microsoft's ExP platform uses a "traffic light" system: results are shown but marked as "not yet significant" to discourage premature decisions.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing (statistical computation)]], Sequential Analysis, Multi-Step Processes

4. **The assignment SDK must be low-latency (<5ms) and available even if the backend is down — this requires local experiment config caching, identical to the feature flag SDK pattern.** The experiment configuration (all 10,000 experiments, ~50KB) is downloaded at SDK initialization and cached locally. Assignment computation is a pure function: hash + bucket lookup, no I/O. If the experimentation backend is completely down, assignments continue working from the cached config. This means the experimentation platform's availability for assignment is effectively 99.99%+, decoupled from the backend's availability. The backend only matters for config updates and metric collection, not for real-time assignment.
   - *Pattern Tags*: [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching (local SDK cache)]], [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge (edge-side assignment)]], Scaling Reads

5. **Metric pre-computation vs. on-the-fly analysis is a classic latency-flexibility trade-off: pre-aggregate per-variant daily summaries for instant dashboard loads, but retain raw events for custom segmentation and drill-down.** At 10B events/day, running ad-hoc queries over raw events takes minutes to hours. Pre-computing per-variant aggregates (count, sum, sum-of-squares) per day enables the dashboard to compute t-tests and confidence intervals in milliseconds. But pre-aggregation locks in the dimensions — you can't retroactively slice by "iOS users in France" unless you pre-aggregated that dimension. The solution is a two-tier architecture: a real-time aggregation pipeline (Flink/Spark Streaming) for standard metrics, and a data warehouse (BigQuery/Snowflake) for raw event access.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing (real-time aggregation)]], [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale (metric storage)]], Scaling Reads, Scaling Writes

6. **Network effects and marketplace dynamics break user-level randomization: for two-sided platforms (Uber, Airbnb, DoorDash), changing pricing for treatment riders affects driver supply for everyone.** If you give 50% of riders a discount, those riders take more rides, reducing driver availability for control riders. The control group is contaminated — you're not measuring the treatment effect, you're measuring spillover. The solution is cluster-based randomization: randomize at the city or time level (geo-experiments, switchback experiments). Uber uses "switchback" experiments that alternate treatment/control every few hours in the same market. This trades statistical power (fewer independent clusters than independent users) for valid causal inference.
   - *Pattern Tags*: [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning (geo-level randomization)]], Causal Inference, Marketplace Design, Dealing with Contention

</details>

## Connections

- **Theory modules**:
  - [[../../part_1_foundations/04_distributed_systems/03_partitioning/partitioning|Partitioning]] — consistent hashing for user bucketing, mutual exclusion layers as user-space partitions
  - [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] — real-time metric aggregation from event streams
  - [[../../part_1_foundations/04_distributed_systems/05_batch_processing/batch_processing|Batch Processing]] — daily statistical computations, CUPED variance reduction, experiment reports
  - [[../../part_1_foundations/04_distributed_systems/02_replication/replication|Replication]] — experiment config distribution to SDK instances mirrors leader-follower replication
- **Building blocks**:
  - [[../../part_3_building_blocks/07_building_blocks/04_databases_at_scale|Databases at Scale]] — metric storage (time-series aggregates), experiment metadata, raw event warehouse
  - [[../../part_3_building_blocks/07_building_blocks/02_caching|Caching]] — local SDK config cache for assignment, pre-aggregated metric caching for dashboards
  - [[../../part_3_building_blocks/07_building_blocks/05_api_design|API Design]] — assignment SDK design, experiment management API, event ingestion API
  - [[../../part_3_building_blocks/07_building_blocks/06_cdns_edge|CDNs/Edge]] — edge-side assignment for client-side experiments, config distribution
  - [[../../part_3_building_blocks/07_building_blocks/03_message_queues|Message Queues]] — event ingestion pipeline (Kafka), experiment config change propagation
- **Related exercises**:
  - [[11_feature_flag_system|Design: Feature Flag System]] — flag evaluation is the foundation for experiment assignment; the SDK architecture is shared
  - [[13_realtime_analytics|Design: Real-Time Analytics Dashboard]] — the metric ingestion and aggregation pipeline is shared infrastructure
  - [[04_twitter_timeline|Design: Twitter Timeline]] — A/B testing ranking algorithms is a key use case for experimentation platforms
  - [[14_log_aggregation|Design: Log Aggregation Pipeline]] — exposure logging and event collection share pipeline patterns
- **systems-forge modules**:
  - Hash maps — experiment config lookup, metric aggregation accumulators
  - Hash functions — deterministic user bucketing (MurmurHash3), assignment independence via salting
  - Sampling — traffic allocation, holdout groups, statistical sampling theory
