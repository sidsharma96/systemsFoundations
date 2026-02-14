# Operational Patterns

## What Is It?

Operational patterns are the practices and mechanisms that keep systems alive under change and failure. They are the answer to "how do you deploy safely?", "what happens when this service is down?", and "how do you handle overload?" -- the questions that separate a system that works in a demo from a system that works in production at scale.

Every outage postmortem reveals a failure in operational patterns. The Cloudflare outage on June 21, 2022 (outage to 19 data centers, ~50% of requests dropped) was a deployment without sufficient canary analysis. The Meta outage of October 4, 2021 (6 hours, all properties offline) was an operational change -- a BGP configuration update -- without adequate blast radius containment. The AWS us-east-1 Kinesis outage (November 25, 2020, ~7 hours) was a failure cascade without sufficient circuit breaking. These were not code bugs. They were operational pattern failures.

Understanding operational patterns means knowing:
- **How to deploy safely**: Rolling, blue-green, canary, cell-based -- and when each is appropriate
- **How to fail gracefully**: Circuit breakers, load shedding, graceful degradation
- **How to control blast radius**: Feature flags, cell-based architecture, progressive rollouts
- **How to respond when things break**: Incident response, severity classification, blameless postmortems

This is the module that transforms "I built a feature" into "I shipped a feature to production safely and can operate it at scale." Every staff-level engineer interview will probe these patterns -- directly (design a deployment system) or indirectly (how would you roll this out to 500M users?).

---

## How It Works

### Deployment Strategies

The choice of deployment strategy determines your blast radius (how many users are affected by a bad deploy), your rollback time (how fast you can undo it), and your infrastructure cost (how many extra resources you need).

#### Rolling Deployment

The simplest progressive strategy. Replace instances of the old version with the new version one (or a few) at a time. Kubernetes default.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    subgraph "Step 1: Start"
        A1[v1] --- A2[v1] --- A3[v1] --- A4[v1]
    end
    subgraph "Step 2: Replace 1st"
        B1["v2 ✓"] --- B2[v1] --- B3[v1] --- B4[v1]
    end
    subgraph "Step 3: Replace 2nd"
        C1["v2 ✓"] --- C2["v2 ✓"] --- C3[v1] --- C4[v1]
    end
    subgraph "Step 4: Complete"
        D1["v2 ✓"] --- D2["v2 ✓"] --- D3["v2 ✓"] --- D4["v2 ✓"]
    end
```

```
Rolling Deployment Timeline:

Time ──────────────────────────────────────────────────────>
Pod 1: [====== v1 ======][ drain ][====== v2 ======]
Pod 2: [=========== v1 ===========][ drain ][====== v2 ======]
Pod 3: [================ v1 ================][ drain ][=== v2 ===]
Pod 4: [===================== v1 =====================][ drain ][v2]

  maxUnavailable: 1       (at most 1 pod down at a time)
  maxSurge: 1             (at most 1 extra pod during rollout)

Rollback: kubectl rollout undo deployment/my-app
  - Re-applies previous ReplicaSet
  - Same rolling process in reverse
  - Time: O(minutes) depending on pod count
```

| Property | Value |
|----------|-------|
| Blast radius | 1/N per step (one instance at a time) |
| Rollback time | Minutes (reverse rolling update) |
| Extra infrastructure | 0-1 instances (maxSurge) |
| Mixed versions during deploy | Yes -- must handle version compatibility |
| K8s config | `strategy.type: RollingUpdate` |

**Rollback strategy**: Kubernetes tracks previous ReplicaSets. `kubectl rollout undo` re-applies the previous version using the same rolling process. For faster rollback, increase `maxUnavailable`.

#### Blue-Green Deployment

Maintain two identical environments. Route all traffic to one (blue), deploy to the other (green), then switch traffic instantly.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TD
    LB[Load Balancer] -->|"100% traffic"| Blue
    LB -.->|"0% traffic"| Green

    subgraph Blue["Blue Environment (v1 - ACTIVE)"]
        B1[Instance 1] --- B2[Instance 2] --- B3[Instance 3]
    end

    subgraph Green["Green Environment (v2 - STANDBY)"]
        G1[Instance 1] --- G2[Instance 2] --- G3[Instance 3]
    end

    style Blue fill:#2e5a3e,stroke:#a3be8c
    style Green fill:#3b4252,stroke:#4c566a
```

```
Blue-Green Switchover:

Before:
  LB ───── 100% ────> [Blue: v1]    (serving traffic)
                       [Green: v2]   (deployed, tested, idle)

Switchover (instant):
  LB ───── 100% ────> [Green: v2]   (now serving traffic)
                       [Blue: v1]    (idle, ready for rollback)

Rollback (instant):
  LB ───── 100% ────> [Blue: v1]    (traffic switched back)
                       [Green: v2]   (failed version, investigate)
```

| Property | Value |
|----------|-------|
| Blast radius | 100% (instant switchover) |
| Rollback time | Seconds (switch LB back) |
| Extra infrastructure | 2x (full duplicate environment) |
| Mixed versions during deploy | No -- clean cutover |
| Best for | Stateless services, when you need instant rollback |

**Rollback strategy**: Switch the load balancer back to the blue environment. This is instantaneous -- typically a DNS or L7 routing change. The risk is in the switchover itself: if the new version has a data migration issue, rollback may not be clean.

**Database challenge**: The hard part of blue-green is the database. Both environments share the same database, so schema migrations must be backward-compatible. The typical pattern: (1) deploy new version that works with both old and new schema, (2) run migration, (3) deploy version that drops old schema support.

#### Canary Deployment

Deploy the new version to a small percentage of traffic first. Monitor metrics. If healthy, gradually expand. If unhealthy, roll back with minimal blast radius.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TD
    LB[Load Balancer]
    LB -->|"95% traffic"| Baseline
    LB -->|"5% traffic"| Canary

    subgraph Baseline["Baseline (v1)"]
        B1[Instance 1] --- B2[Instance 2] --- B3[Instance 3]
    end

    subgraph Canary["Canary (v2)"]
        C1[Instance 1]
    end

    Canary -->|metrics| K[Kayenta Analysis]
    Baseline -->|metrics| K
    K -->|pass| Promote[Promote to 100%]
    K -->|fail| Rollback[Rollback canary]
```

```
Canary Progressive Rollout:

  5% ─────> 10% ─────> 25% ─────> 50% ─────> 100%
  │         │          │          │           │
  │ analyze │ analyze  │ analyze  │ analyze   │ done
  │ 30 min  │ 30 min   │ 30 min   │ 30 min    │
  │         │          │          │           │
  ▼         ▼          ▼          ▼           ▼
  pass?     pass?      pass?      pass?       ✓ promote
  │  │      │  │       │  │       │  │
  │  └─ rollback       │  └─ rollback
  └─ next step         └─ next step
```

| Property | Value |
|----------|-------|
| Blast radius | 5% initially, increases with each step |
| Rollback time | Seconds (route canary traffic back to baseline) |
| Extra infrastructure | Small (1 canary instance) |
| Mixed versions during deploy | Yes -- canary and baseline run simultaneously |
| Best for | Statistical validation of deployment health |

**Rollback strategy**: Route canary traffic back to baseline instances. The canary instance is terminated. Because only a small percentage of traffic was affected, impact is minimal.

#### Cell-Based Deployment

Partition your service into independent "cells" (isolated deployments, each serving a subset of traffic). Deploy to one cell at a time. If a deployment breaks a cell, other cells are unaffected.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TD
    Router[Cell Router] -->|"users A-F"| Cell1
    Router -->|"users G-M"| Cell2
    Router -->|"users N-S"| Cell3
    Router -->|"users T-Z"| Cell4

    subgraph Cell1["Cell 1 (v2 - deploying)"]
        C1A[App] --- C1B[App] --- C1C[DB]
    end
    subgraph Cell2["Cell 2 (v1)"]
        C2A[App] --- C2B[App] --- C2C[DB]
    end
    subgraph Cell3["Cell 3 (v1)"]
        C3A[App] --- C3B[App] --- C3C[DB]
    end
    subgraph Cell4["Cell 4 (v1)"]
        C4A[App] --- C4B[App] --- C4C[DB]
    end

    style Cell1 fill:#4c3a2e,stroke:#d08770
```

```
Cell-Based Deployment Sequence:

Time ──────────────────────────────────────────────────>
Cell 1: [=== v1 ===][ deploy v2 ][ bake 1h ][=== v2 ===]
Cell 2: [========= v1 =====================][ deploy v2 ][ bake ][v2]
Cell 3: [================================= v1 ===========][ deploy v2 ]
Cell 4: [============================================ v1 ====][ deploy ]

  Each cell is FULLY INDEPENDENT:
  - Own compute (EC2/K8s cluster)
  - Own database (sharded)
  - Own caches (Redis, etc.)
  - Own failure domain

  If Cell 1's deploy is bad:
  - Only users A-F are affected (25% blast radius)
  - Cells 2-4 continue serving normally
  - Rollback Cell 1 independently
```

| Property | Value |
|----------|-------|
| Blast radius | 1/N cells (e.g., 25% with 4 cells) |
| Rollback time | Minutes (rollback one cell) |
| Extra infrastructure | None beyond cell isolation cost |
| Mixed versions during deploy | Yes -- across cells |
| Best for | Critical services where blast radius must be bounded |

**Rollback strategy**: Roll back the individual cell. Since cells are independent, rollback is isolated. The rest of the system continues serving normally on the current version.

---

### Canary Analysis — Netflix Kayenta

The biggest problem with canary deployments is the human element: someone stares at dashboards and decides "this looks OK." This is error-prone, slow, and doesn't scale. Netflix's Kayenta solves this with automated statistical canary analysis.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TD
    Deploy[Spinnaker Pipeline] -->|"deploy canary"| Canary[Canary Cluster v2]
    Deploy -->|"deploy baseline"| Baseline[Baseline Cluster v1]
    Deploy -->|"route 5% traffic"| LB[Load Balancer]

    LB -->|"5%"| Canary
    LB -->|"5% identical traffic"| Baseline

    Canary -->|"metrics"| Atlas[Atlas Metrics Store]
    Baseline -->|"metrics"| Atlas

    Atlas --> Kayenta[Kayenta Analysis]
    Kayenta -->|"Mann-Whitney U test<br/>per metric"| Judge[Canary Judge]

    Judge -->|"PASS: all metrics healthy"| Promote[Promote canary to 100%]
    Judge -->|"FAIL: regression detected"| Rollback[Rollback canary]
    Judge -->|"MARGINAL: inconclusive"| Extend[Extend canary duration]
```

**Critical detail**: Kayenta deploys a *separate baseline cluster* running the current version alongside the canary. It does NOT compare the canary against production. Why? Because production traffic patterns change over time (diurnal patterns, weekday/weekend). By deploying a fresh baseline simultaneously, both canary and baseline experience the same traffic patterns, making the statistical comparison valid.

```
Kayenta Analysis Flow:

1. DEPLOY
   ┌─────────────────────────────────────────────────────┐
   │ Spinnaker deploys:                                   │
   │   - Canary cluster: N instances running v2           │
   │   - Baseline cluster: N instances running v1         │
   │   - Routes equal traffic % to both                   │
   └─────────────────────────────────────────────────────┘
                            │
                            ▼
2. COLLECT (30 min - 3 hours, configurable)
   ┌─────────────────────────────────────────────────────┐
   │ Both clusters report metrics to Atlas:               │
   │   - Latency: p50, p95, p99                          │
   │   - Error rates: 5xx, 4xx                           │
   │   - CPU utilization                                  │
   │   - Custom business metrics (stream starts,          │
   │     playback failures, etc.)                         │
   └─────────────────────────────────────────────────────┘
                            │
                            ▼
3. ANALYZE (per metric)
   ┌─────────────────────────────────────────────────────┐
   │ For each metric:                                     │
   │   canary_samples  = [0.23, 0.25, 0.21, 0.24, ...]  │
   │   baseline_samples = [0.22, 0.23, 0.24, 0.22, ...]  │
   │                                                      │
   │   Run Mann-Whitney U test:                           │
   │     H0: distributions are the same                   │
   │     H1: canary distribution is worse                 │
   │                                                      │
   │   Result per metric: PASS / HIGH / LOW               │
   │     PASS: no statistically significant difference    │
   │     HIGH: canary metric significantly higher         │
   │     LOW:  canary metric significantly lower          │
   └─────────────────────────────────────────────────────┘
                            │
                            ▼
4. JUDGE
   ┌─────────────────────────────────────────────────────┐
   │ Aggregate all metric results:                        │
   │   Score = (pass_count) / (total_metrics) * 100       │
   │                                                      │
   │   Score >= 95 → PASS → promote canary                │
   │   Score >= 75 → MARGINAL → extend canary duration    │
   │   Score < 75  → FAIL → rollback canary               │
   └─────────────────────────────────────────────────────┘
```

**Why Mann-Whitney U instead of t-test?** The Mann-Whitney U test is non-parametric -- it does not assume that metrics follow a normal distribution. Latency distributions are famously non-normal (heavy-tailed), so a parametric test like the t-test would give misleading results.

---

### Feature Flags

Feature flags (also called feature toggles) are runtime configuration that enables or disables features without a deployment. They decouple *deployment* (code reaches production) from *release* (users see the feature).

```
Without feature flags:
  deploy = release
  You must deploy to enable a feature.
  You must deploy again to disable it.

With feature flags:
  deploy ≠ release
  Code is deployed with the feature behind a flag (off).
  Flag is turned on for 5% of users. Monitor.
  Flag expanded to 50%. Monitor.
  Flag set to 100%. Feature is "released."
  (Or: flag turned off instantly if problems arise.)
```

#### Flag Types

| Flag Type | Purpose | Lifetime | Example |
|-----------|---------|----------|---------|
| **Release flag** | Gradual rollout of new features | Days to weeks | New checkout flow: 0% → 5% → 50% → 100% |
| **Ops flag (kill switch)** | Disable features under load or failure | Permanent | Disable recommendations when rec service is down |
| **Experiment flag** | A/B testing | Weeks to months | Show variant A or B of the landing page |
| **Permission flag** | Feature gating by user attribute | Permanent | Premium features for paid users only |

#### Flag Lifecycle

```
Feature Flag Lifecycle:

  CREATED ────> ACTIVE ────> SERVING 100% ────> REMOVED
     │            │              │                  │
     │            │              │                  └─ code path cleaned up
     │            │              │                     (flag references deleted,
     │            │              │                      dead code removed)
     │            │              │
     │            │              └─ flag is now always-on
     │            │                 (tech debt if left here!)
     │            │
     │            └─ flag is evaluated for each request
     │               (targeting rules applied)
     │
     └─ flag exists in config, defaulting to OFF

  ⚠️  DANGER ZONE: "serving 100%" but never removed
  ─────────────────────────────────────────────────────
  This is feature flag tech debt. Stripe reportedly had
  thousands of stale flags before building automated
  cleanup tooling. Stale flags:
  - Make code harder to reason about (dead branches)
  - Increase cognitive load for new engineers
  - Can cause subtle bugs if accidentally toggled
  - Bloat the flag evaluation path
```

#### Flag Evaluation Architecture (LaunchDarkly Model)

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TD
    App[Application Server] -->|"evaluate flag"| SDK[LaunchDarkly SDK]
    SDK -->|"check local cache"| Cache[In-Memory Flag Store]
    Cache -->|"flag rules found"| Eval[Local Evaluation Engine]
    Eval -->|"return variant"| App

    LD[LaunchDarkly Service] -->|"SSE stream<br/>(real-time updates)"| SDK
    SDK -->|"update cache"| Cache

    Dashboard[Dashboard UI] -->|"update flag rule"| LD
```

```
Flag Evaluation Flow (LaunchDarkly SDK):

  Request arrives for user_id=12345
                │
                ▼
  ┌─────────────────────────────────┐
  │ 1. Check kill switch            │
  │    flag.enabled == false?       │──── YES ──> return default (OFF)
  │    (flag globally disabled)     │
  └─────────────────────────────────┘
                │ NO
                ▼
  ┌─────────────────────────────────┐
  │ 2. Check individual targeting   │
  │    user_id in [12345, 67890]?   │──── YES ──> return specific variant
  │    (specific user overrides)    │
  └─────────────────────────────────┘
                │ NO
                ▼
  ┌─────────────────────────────────┐
  │ 3. Check segment rules          │
  │    user.plan == "enterprise"?   │──── YES ──> return enterprise variant
  │    user.country == "US"?        │
  │    (attribute-based targeting)  │
  └─────────────────────────────────┘
                │ NO
                ▼
  ┌─────────────────────────────────┐
  │ 4. Check percentage rollout     │
  │    hash(flag_key + user_id)     │
  │    mod 100 < rollout_pct?       │──── YES ──> return new variant
  │    (deterministic assignment)   │
  └─────────────────────────────────┘
                │ NO
                ▼
         return default variant

  Key properties:
  - ALL evaluation happens locally (no network call per request)
  - Deterministic: same user always gets same variant (via hash)
  - Updates propagated via SSE stream (sub-second propagation)
  - If SDK loses connection: continues using cached rules (stale but functional)
```

**Why local evaluation matters**: LaunchDarkly evaluates flags in-process using a cached ruleset. There is zero network latency added per flag check. This is critical -- a feature flag system that adds a network call per evaluation would be unusable for hot paths (imagine adding 5ms to every request for a flag check). The trade-off is that flag updates are eventually consistent: when you toggle a flag in the dashboard, it takes milliseconds to seconds for all SDK instances to receive the update via the SSE stream.

---

### Circuit Breaker Pattern

When a downstream service is failing, continuing to send requests to it makes things worse: you waste resources waiting for timeouts, you overload the failing service (preventing recovery), and you cascade the failure to your callers. A circuit breaker detects the failure and "opens the circuit" -- fast-failing requests without even attempting the call.

```
Circuit Breaker State Machine:

           ┌───────────────────────────────────────────────────┐
           │                                                   │
           │    ┌─────────────────────────────────┐            │
           │    │          CLOSED                  │            │
           │    │    (normal operation)            │            │
           │    │                                  │            │
           │    │  Requests pass through to        │            │
           │    │  downstream service.             │            │
           │    │                                  │            │
           │    │  Track: failure_count,           │            │
           │    │         success_count,           │            │
           │    │         error_rate over window   │            │
           │    └──────────────┬──────────────────┘            │
           │                   │                               │
           │                   │ error_rate > threshold        │
           │                   │ (e.g., > 50% over 10s)       │
           │                   │ OR consecutive_failures > N   │
           │                   ▼                               │
           │    ┌─────────────────────────────────┐            │
           │    │          OPEN                    │            │
           │    │    (circuit tripped)             │            │
           │    │                                  │            │
           │    │  All requests FAIL IMMEDIATELY   │            │
           │    │  (no call to downstream)         │            │
           │    │                                  │            │
           │    │  Return: fallback value,         │            │
           │    │          cached response,        │            │
           │    │          or error                │            │
           │    └──────────────┬──────────────────┘            │
           │                   │                               │
           │                   │ timeout expires               │
           │                   │ (e.g., 30 seconds)            │
           │                   ▼                               │
           │    ┌─────────────────────────────────┐            │
           │    │        HALF-OPEN                 │            │
  success  │    │  (testing recovery)              │            │
  count    │    │                                  │            │  failure
  >= N     │    │  Allow LIMITED requests through  │            │  in probe
           │    │  (e.g., 1-3 probe requests)      │            │
           │    │                                  │            │
           │    │  If probes succeed: → CLOSED     │            │
           │    │  If probes fail:   → OPEN        │            │
           │    └──────────────┬──────────────────┘            │
           │                   │                               │
           │         probes    │    probes                     │
           │         succeed   │    fail                       │
           │                   │                               │
           └───────────────────┘───────────────────────────────┘
             (back to CLOSED)     (back to OPEN, reset timeout)
```

#### Circuit Breaker Parameters

| Parameter | Typical Value | Too Aggressive | Too Lenient |
|-----------|---------------|----------------|-------------|
| **Failure threshold** | 50% error rate over 10s | 10% over 5s: opens on transient errors | 90% over 60s: allows cascading failure for a full minute |
| **Timeout (open duration)** | 30 seconds | 5s: hammers recovering service | 5 minutes: slow recovery even after service is back |
| **Half-open probe count** | 3 requests | 1: single success re-closes (might be fluke) | 20: slow to re-close, wastes recovery time |
| **Minimum request volume** | 20 requests in window | 5: too few samples, unreliable | 100: takes too long to detect failure |

#### Circuit Breaker in Practice: Netflix Hystrix (and Resilience4j)

```
Hystrix Circuit Breaker Configuration:

  circuitBreaker:
    enabled: true
    requestVolumeThreshold: 20     # min requests before CB evaluates
    errorThresholdPercentage: 50   # % failures to trip
    sleepWindowInMilliseconds: 5000  # time in OPEN before trying HALF-OPEN

  Execution:
    isolation:
      thread:
        timeoutInMilliseconds: 1000  # per-request timeout

  Fallback:
    enabled: true
    # What to return when circuit is OPEN:
    # - cached value
    # - default value
    # - call alternative service

  Metrics window: 10 seconds, 10 buckets of 1 second each
  (sliding window for real-time error rate calculation)
```

> **Netflix sunset Hystrix in 2018** in favor of resilience patterns built into their adaptive concurrency limit libraries. The open-source community moved to **Resilience4j** (Java) and **Polly** (.NET). The circuit breaker pattern itself remains universally used -- the implementation just evolved.

---

### Load Shedding

When a system is overloaded, you have two choices: (1) try to serve all requests and fail for everyone (cascading failure), or (2) reject some requests gracefully so the rest can be served successfully. Load shedding is option 2.

```
Without Load Shedding:

  Incoming: ████████████████████████████████ (1000 RPS)
  Capacity: ████████████ (400 RPS)
  Result:   All 1000 requests slow, then timeout
            Cascading failure to callers
            Recovery takes minutes (queue buildup)

With Load Shedding:

  Incoming: ████████████████████████████████ (1000 RPS)
  Capacity: ████████████ (400 RPS)
  Admitted: ████████████ (400 RPS → served successfully)
  Shed:     ████████████████████ (600 RPS → immediate 503)
  Result:   400 users get fast, correct responses
            600 users get fast 503s (can retry later)
            System stays healthy
```

#### Priority-Based Shedding

Not all requests are equal. When shedding load, reject low-priority requests first:

```
Load Shedding Priority Tiers:

  Priority 1 (CRITICAL - never shed):
    - Health checks (if these fail, LB stops routing to you)
    - Payment processing (money is involved)
    - Authentication (if this fails, nothing works)

  Priority 2 (HIGH - shed last):
    - Core user-facing reads (timeline, feed)
    - Search queries
    - API calls from paying customers

  Priority 3 (MEDIUM - shed early):
    - Analytics events
    - Non-critical writes (read receipts, view counts)
    - Background job scheduling

  Priority 4 (LOW - shed first):
    - Recommendation generation
    - Prefetch / precompute
    - Non-essential notifications

  As load increases:
  100% capacity: ┃ P1 │ P2 │ P3 │ P4 ┃  all served
   80% capacity: ┃ P1 │ P2 │ P3 │    ┃  P4 shed
   60% capacity: ┃ P1 │ P2 │    │    ┃  P3, P4 shed
   40% capacity: ┃ P1 │    │    │    ┃  P2, P3, P4 shed
```

#### Google's CoDel (Controlled Delay) for Queue Management

Google's approach to load shedding from the "The Tail at Scale" paper and SRE book: reject requests that have already waited too long in the queue. The insight: if a request has been in the queue for 500ms, the client has probably already timed out. Serving it wastes server resources and the response will be discarded.

```
CoDel Algorithm (simplified):

  Request arrives at server:
    enqueue_time = now()

  Request dequeued for processing:
    wait_time = now() - enqueue_time

    if wait_time > TARGET (e.g., 5ms):
      if queue_has_been_above_target_for > INTERVAL (e.g., 100ms):
        DROP request (503 Service Unavailable)
        # This request has waited too long.
        # The client likely already timed out.
        # Don't waste server CPU on a dead request.

  Key insight: CoDel doesn't drop based on queue LENGTH.
  It drops based on queue DELAY. A long queue that drains
  fast is fine. A short queue with long wait times is not.
```

#### Client-Side Load Shedding: Exponential Backoff with Jitter

When clients receive a 503, they must not all retry immediately (thundering herd). Exponential backoff with jitter spreads retries over time:

```
Exponential Backoff with Jitter:

  Retry 1: wait random(0, 1s)
  Retry 2: wait random(0, 2s)
  Retry 3: wait random(0, 4s)
  Retry 4: wait random(0, 8s)
  Retry 5: wait random(0, 16s)   ← cap at max_backoff

  Without jitter (BAD):
  ────────────────────────────────────────────>  time
  ▼▼▼▼▼▼▼▼▼▼           ▼▼▼▼▼▼▼▼▼▼          ▼▼▼▼▼▼▼▼▼▼
  (all retry             (all retry           (all retry
   at 1s)                 at 2s)               at 4s)

  With jitter (GOOD):
  ────────────────────────────────────────────>  time
  ▼  ▼ ▼  ▼▼  ▼  ▼▼  ▼ ▼ ▼   ▼▼ ▼  ▼ ▼  ▼▼ ▼   ▼ ▼  ▼
  (retries spread uniformly across the window)

  Server-side signal:
  HTTP 503 Service Unavailable
  Retry-After: 30    ← server tells client how long to wait
```

---

### Graceful Degradation

Graceful degradation is the practice of serving reduced-quality responses rather than failing entirely. A system that degrades gracefully remains useful even when parts of it are broken.

```
Degradation Levels:

  Level 0: FULL FUNCTIONALITY
  ┌────────────────────────────────────────────────┐
  │ All services healthy.                          │
  │ Full personalization, recommendations,         │
  │ real-time data, all features enabled.           │
  └────────────────────────────────────────────────┘
            │  (recommendation service down)
            ▼
  Level 1: DEGRADED WITH NOTICE
  ┌────────────────────────────────────────────────┐
  │ Core functionality works.                      │
  │ "Recommendations temporarily unavailable"      │
  │ Show trending/popular items instead.           │
  │ Search results not personalized.               │
  └────────────────────────────────────────────────┘
            │  (primary database read latency > 1s)
            ▼
  Level 2: ESSENTIAL ONLY
  ┌────────────────────────────────────────────────┐
  │ Only critical user flows work.                 │
  │ Serve cached/stale data with timestamp.        │
  │ Disable search, disable writes to non-critical │
  │ paths, serve lower-resolution media.           │
  └────────────────────────────────────────────────┘
            │  (primary database down)
            ▼
  Level 3: MAINTENANCE MODE
  ┌────────────────────────────────────────────────┐
  │ Static maintenance page.                       │
  │ Status page updated.                           │
  │ All requests → "We're working on it"           │
  │ Only health checks and internal tools work.    │
  └────────────────────────────────────────────────┘
```

#### Real-World Degradation Patterns

| Technique | What It Does | Used By |
|-----------|-------------|---------|
| **Serve cached data** | Return stale but valid data from cache | Netflix: cached catalog when backend is slow |
| **Disable non-essential features** | Turn off recommendations, suggestions | Amazon: disable "customers also bought" under load |
| **Reduce quality** | Lower resolution images/video, simplified UI | YouTube: auto-adjusts video quality based on server load |
| **Static fallback** | Serve pre-rendered static pages | Twitter: "fail whale" was a static page; modern approach is cached timeline |
| **Read-only mode** | Accept reads but reject writes | GitHub: read-only mode during database maintenance |
| **Regional fallback** | Route to different region | Stripe: automatic regional failover for payment processing |

---

### Incident Response

Incident response is the structured process for detecting, triaging, mitigating, and learning from production incidents. A team without incident response is a team that panics when things break.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph LR
    D[Detection] --> T[Triage]
    T --> M[Mitigation]
    M --> R[Resolution]
    R --> P[Postmortem]
    P --> I[Improvement]
    I -->|"prevent recurrence"| D
```

#### Severity Classification

```
Severity Levels:

  SEV1 / P1 — CRITICAL
  ─────────────────────────────────────────────────
  Customer-facing outage. Revenue impacted.
  Examples: checkout broken, login down, data loss
  Response: All-hands, incident commander, comms lead
  Target MTTM*: < 15 minutes
  Escalation: VP/CTO notified

  SEV2 / P2 — HIGH
  ─────────────────────────────────────────────────
  Significant degradation. Some users affected.
  Examples: search slow, mobile app errors, partial outage
  Response: On-call team + relevant service owners
  Target MTTM: < 30 minutes
  Escalation: Engineering manager notified

  SEV3 / P3 — MEDIUM
  ─────────────────────────────────────────────────
  Internal impact or minor user-facing issue.
  Examples: internal tool down, non-critical feature broken
  Response: On-call team investigates, fixes in business hours
  Target MTTM: < 2 hours

  SEV4 / P4 — LOW
  ─────────────────────────────────────────────────
  Cosmetic, minor, or no immediate user impact.
  Examples: log noise, minor UI glitch, tech debt alert
  Response: Ticketed, addressed in normal sprint

  * MTTM = Mean Time To Mitigate (not resolve — mitigate)
```

#### Incident Timeline

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
gantt
    title Incident Lifecycle (SEV1 Example)
    dateFormat  HH:mm
    axisFormat %H:%M

    section Detection
    Alert fires                    :d1, 14:00, 2m
    On-call acknowledges           :d2, after d1, 3m

    section Triage
    Incident declared              :t1, after d2, 2m
    Severity classified            :t2, after t1, 3m
    Incident channel created       :t3, after t2, 2m

    section Mitigation
    Root cause hypothesis          :m1, after t3, 10m
    Mitigation applied             :m2, after m1, 5m
    Customer impact resolved       :m3, after m2, 3m

    section Resolution
    Root cause fix deployed        :r1, after m3, 60m
    Monitoring confirmed stable    :r2, after r1, 30m

    section Postmortem
    Postmortem written             :p1, after r2, 1440m
    Action items assigned          :p2, after p1, 60m
```

#### Incident Roles

```
Incident Response Roles (Google/PagerDuty model):

  INCIDENT COMMANDER (IC)
  ├── Owns the incident. Makes decisions.
  ├── Delegates tasks. Does NOT debug directly.
  ├── Decides severity level and escalation.
  └── "I need someone to check the database logs."
       NOT "Let me check the database logs."

  COMMUNICATIONS LEAD
  ├── Updates status page.
  ├── Sends internal updates (Slack, email).
  ├── Manages customer communication.
  └── Posts regular updates even when there's no new info.
       "Still investigating" is better than silence.

  OPERATIONS LEAD
  ├── Hands-on debugging and mitigation.
  ├── Executes rollbacks, restarts, failovers.
  └── Reports findings to Incident Commander.

  SCRIBE
  ├── Takes notes in the incident channel.
  ├── Timestamps all actions and decisions.
  └── This timeline becomes the postmortem foundation.
```

#### Blameless Postmortem

```
Postmortem Structure (Google SRE model):

  1. TITLE + SEVERITY + DURATION
     "SEV1: Checkout service outage — 47 minutes"

  2. SUMMARY (2-3 sentences)
     What broke, who was affected, how long.

  3. IMPACT
     - 47 minutes of checkout failures
     - ~$2.1M estimated revenue impact
     - 12,000 users saw error pages

  4. TIMELINE (timestamped)
     14:00 — Deploy of checkout-service v2.3.1 begins
     14:05 — Canary shows elevated error rate (missed by automation)
     14:12 — Full rollout completes
     14:15 — PagerDuty alerts on-call (error rate > 5%)
     ...

  5. ROOT CAUSE
     "5 whys" analysis:
     1. Why did checkout fail? → DB connection pool exhausted
     2. Why was pool exhausted? → New code opened connections without closing them
     3. Why wasn't this caught? → Integration tests don't test connection cleanup
     4. Why didn't canary catch it? → Canary analysis window was 5 minutes,
        pool exhaustion takes 15 minutes under load
     5. Why was the pool configured so small? → Default settings, never tuned

  6. WHAT WENT WELL
     - On-call responded within 3 minutes
     - Rollback was clean and fast

  7. WHAT WENT WRONG
     - Canary window too short for slow-burn failures
     - No alert on connection pool saturation

  8. ACTION ITEMS (with owners and deadlines)
     - [ ] Add connection pool utilization alert (owner: @alice, due: Jan 15)
     - [ ] Extend canary analysis to 30 minutes (owner: @bob, due: Jan 10)
     - [ ] Add integration test for connection cleanup (owner: @carol, due: Jan 20)

  CRITICAL: BLAMELESS means:
  - "The deploy script ran without canary validation"
    NOT "Bob deployed without checking the canary"
  - Focus on SYSTEM failures, not PEOPLE failures
  - Ask "how did the system allow this?" not "who screwed up?"
```

---

## Production Reality

> This is the section that matters in interviews. Knowing the theory of circuit breakers is table stakes. Knowing how Netflix evolved from Chaos Monkey to ChAP, how Stripe uses feature flags for payment processing, and how Amazon's cell-based architecture limits blast radius -- that's what separates staff-level answers.

### Netflix Chaos Engineering Evolution

Netflix's chaos engineering program is the gold standard and a frequent interview topic. Understanding its evolution -- not just "Chaos Monkey kills instances" -- demonstrates deep operational thinking.

#### The Origin Story: The 2008 Database Corruption

In August 2008, Netflix experienced a three-day outage caused by database corruption in its Oracle data center. This was the catalyst for the migration to AWS (2008-2016) and the birth of the chaos engineering philosophy: **if your architecture can't survive the loss of any single component, your architecture is wrong.**

#### Chaos Monkey (2010)

```
Chaos Monkey — Generation 1:

  WHAT IT DOES:
    Randomly terminates EC2 instances in production
    during business hours (9 AM - 3 PM, weekdays)

  WHY BUSINESS HOURS:
    If something breaks, engineers are awake and at
    their computers to fix it. The goal is resilience,
    not heroics.

  CONFIGURATION:
    ┌───────────────────────────────────────────────┐
    │ Probability: 1/N chance per instance per day   │
    │ Schedule:    Weekdays, 9 AM - 3 PM PST        │
    │ Scope:       All production ASGs (opt-out)     │
    │ Action:      Terminate EC2 instance            │
    └───────────────────────────────────────────────┘

  WHAT IT PROVED:
    - Services MUST be stateless (no in-memory state that can't be lost)
    - Auto-scaling groups MUST be configured to replace terminated instances
    - Health checks MUST be robust (detect dead instances quickly)
    - Clients MUST retry (with backoff) when a server disappears

  CULTURAL IMPACT:
    Before Chaos Monkey: "Our service should handle instance failure"
    After Chaos Monkey:  "Our service DOES handle instance failure,
                          because it happens every day"
```

#### Simian Army (2011-2015)

Netflix expanded from one monkey to an entire army of chaos tools, each testing a different failure mode:

```
The Simian Army:

  ┌─────────────────────────────────────────────────────────────┐
  │                    SIMIAN ARMY                               │
  ├─────────────────────┬───────────────────────────────────────┤
  │ Tool                │ What It Tests                          │
  ├─────────────────────┼───────────────────────────────────────┤
  │ Chaos Monkey        │ Instance failure resilience            │
  │ Chaos Gorilla       │ Entire AZ failure resilience           │
  │ Chaos Kong          │ Entire REGION failure resilience       │
  │ Latency Monkey      │ Network degradation handling           │
  │ Conformity Monkey   │ Instances adhering to best practices   │
  │ Doctor Monkey       │ Instance health checks                 │
  │ Janitor Monkey      │ Cleanup of unused resources            │
  │ Security Monkey     │ Security configuration violations      │
  │ 10-18 Monkey        │ Localization/internationalization      │
  └─────────────────────┴───────────────────────────────────────┘

  Chaos Gorilla: Simulates an AWS Availability Zone failure.
  ────────────────────────────────────────────────────────
  Netflix runs across 3 AZs in a region. Chaos Gorilla takes
  out an entire AZ to verify that traffic redistributes to
  the remaining 2 AZs without customer impact.

  This is why Netflix provisions 3x the minimum capacity:
  each AZ can handle 50% of total traffic (N+1 redundancy
  at the AZ level).

  Chaos Kong: Simulates an entire AWS region failure.
  ─────────────────────────────────────────────────────
  Netflix streams from 3 AWS regions (us-east-1, us-west-2,
  eu-west-1). Chaos Kong verifies that failing an entire
  region routes traffic to surviving regions.

  Latency Monkey: Injects artificial delays into service calls.
  ──────────────────────────────────────────────────────────────
  Adds configurable latency (100ms, 500ms, 2s) to RESTful
  client-server communication. Tests:
  - Do callers time out correctly?
  - Do circuit breakers trip?
  - Is the user experience acceptable with degraded latency?
```

#### FIT — Failure Injection Testing (~2014-2018)

The Simian Army was powerful but blunt. Chaos Monkey kills random instances. Chaos Gorilla kills an entire AZ. There was no way to test *specific* failure scenarios for *specific* services with *controlled* blast radius. FIT solved this.

```
FIT (Failure Injection Testing):

  KEY INNOVATION: Request-level failure injection
  ───────────────────────────────────────────────

  Instead of killing infrastructure, FIT injects failures
  at the REQUEST level using metadata propagated through
  the call chain.

  How it works:
  ┌──────────────────────────────────────────────────────┐
  │ 1. Test request is tagged with failure instruction:   │
  │    X-Netflix-FIT: {"service": "recommendations",     │
  │                     "failure": "timeout",             │
  │                     "delay_ms": 5000}                 │
  │                                                       │
  │ 2. Request flows through the normal service mesh      │
  │                                                       │
  │ 3. When the tagged request reaches the                │
  │    "recommendations" service, the FIT sidecar         │
  │    intercepts and injects the specified failure        │
  │                                                       │
  │ 4. All other (non-tagged) requests are unaffected     │
  └──────────────────────────────────────────────────────┘

  Blast Radius Control:

  Chaos Monkey:  ████████████████████████████████  (all traffic to instance)
  Chaos Gorilla: ████████████████████████████████  (all traffic to AZ)
  FIT:           ██                                (only tagged test requests)

  This allows Netflix to test failure scenarios in production
  WITHOUT affecting real user traffic. Examples:

  - "What happens to checkout when the user profile service
     returns 500s?" → Tag test requests to fail at user-profile
  - "What happens to streaming when the CDN returns slow
     responses?" → Tag test requests with latency injection
  - "What happens to recommendations when the ML model
     service is unavailable?" → Tag requests to timeout
```

#### ChAP — Chaos Automation Platform (Current Generation)

ChAP represents the state of the art in chaos engineering at Netflix. It automates the entire chaos experiment lifecycle.

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TD
    DG[Service Dependency Graph] -->|"identify critical paths"| Design[Experiment Design]
    Design -->|"auto-generate experiments"| Setup[Experiment Setup]
    Setup -->|"route % of traffic"| Control[Control Group]
    Setup -->|"route % of traffic + inject failure"| Experiment[Experiment Group]

    Control -->|"metrics"| Kayenta[Kayenta Analysis]
    Experiment -->|"metrics"| Kayenta

    Kayenta -->|"no customer impact"| Pass[Experiment Passes]
    Kayenta -->|"customer impact detected"| Fail[Experiment Fails]
    Kayenta -->|"abort threshold exceeded"| Abort[Auto-Abort]

    Fail -->|"file findings"| Report[Resilience Report]
    Pass -->|"record result"| Report
    Report -->|"track over time"| Dashboard[Resilience Dashboard]
```

```
ChAP — How It Works:

  1. AUTOMATED EXPERIMENT DESIGN
  ─────────────────────────────────────────────────────
  ChAP reads the service dependency graph and automatically
  determines which failure scenarios to test:

  Service A
  ├── depends on Service B (critical path)
  ├── depends on Service C (critical path)
  └── depends on Service D (non-critical, has fallback)

  ChAP generates experiments:
  - "What happens to A when B is unavailable?"
  - "What happens to A when C has 2x latency?"
  - "What happens to A when D returns errors?"

  2. CONTROLLED BLAST RADIUS
  ─────────────────────────────────────────────────────
  Traffic is split into two groups:

  Total traffic to Service A: 100%
  ├── Control group:    2% of traffic (normal behavior)
  └── Experiment group: 2% of traffic (failure injected)

  The remaining 96% of traffic is completely unaffected.

  3. AUTOMATIC ABORT
  ─────────────────────────────────────────────────────
  ChAP continuously monitors customer-facing metrics
  (stream starts per second, error rates, etc.)

  If customer impact exceeds a predefined threshold:
  → Experiment is AUTOMATICALLY aborted
  → Traffic routing returns to normal within seconds
  → The finding is still recorded ("this failure mode
     impacts customers")

  4. CONTINUOUS VALIDATION
  ─────────────────────────────────────────────────────
  ChAP experiments run as part of the deployment pipeline:

  Code merge → Build → Unit tests → Integration tests
  → Canary deploy → ChAP chaos experiments → Full rollout

  This means every deployment is automatically validated
  for resilience, not just correctness.

  5. STATISTICAL ANALYSIS (via Kayenta)
  ─────────────────────────────────────────────────────
  ChAP uses the SAME Kayenta framework used for canary
  analysis to compare control vs experiment groups.
  This ensures that the comparison is statistically
  rigorous, not eyeball-based.
```

```
Netflix Chaos Engineering Evolution Summary:

  2010        2011-2015      2014-2018        2018+
  ┌──────┐   ┌──────────┐   ┌─────────┐   ┌──────────┐
  │Chaos │   │ Simian   │   │  FIT    │   │  ChAP    │
  │Monkey│──>│ Army     │──>│         │──>│          │
  └──────┘   └──────────┘   └─────────┘   └──────────┘

  Kill       Kill AZs,      Request-level   Automated
  random     inject         failure         experiment
  instances  latency,       injection,      design,
             check          controlled      continuous
             conformity     blast radius    validation

  Scope:     Scope:         Scope:          Scope:
  Instance   Infrastructure Specific        Automated,
                            service +       continuous,
                            specific        integrated
                            request         into CD pipeline

  Each generation solved the previous generation's limitation:
  - Chaos Monkey: "We can survive instance failure" (but what about AZ failure?)
  - Simian Army: "We can survive AZ/region failure" (but blast radius is huge)
  - FIT: "We can test specific failures safely" (but it's manual and ad-hoc)
  - ChAP: "We continuously validate resilience automatically" (current state)
```

### Google's Deploy-Observe-Rollback

Google's SRE book codifies deployment as an operational discipline, not just a CI/CD pipeline step.

```
Google SRE Deployment Principles:

  1. CANARY ALL CHANGES
  ─────────────────────────────────────────────────
  No change — code, config, data — goes to 100% without
  a canary phase. Even "trivial" changes are canaried,
  because trivial changes cause the majority of outages.

  2. PROGRESSIVE ROLLOUTS
  ─────────────────────────────────────────────────
  Google's typical rollout:
    1 instance → 1% → 5% → 25% → 50% → 100%
  Each stage has a mandatory "bake time" (observation period).

  3. AUTOMATED ROLLBACK ON SLO VIOLATION
  ─────────────────────────────────────────────────
  If error budget burn rate exceeds threshold during
  a rollout, the rollout is AUTOMATICALLY stopped and
  rolled back. No human decision needed.

  SLO: 99.9% availability (error budget: 0.1%)
  If deployment causes error rate to consume budget
  at 10x normal rate → automatic rollback

  4. DEPLOY DURING BUSINESS HOURS
  ─────────────────────────────────────────────────
  "No Friday deploys" is the folk version. The real rule:
  deploy when the maximum number of relevant engineers
  are available to respond. This typically means:
  - Not Friday afternoon
  - Not before major holidays
  - Not outside business hours unless necessary
  - Not during peak traffic periods

  5. HERMETIC BUILDS
  ─────────────────────────────────────────────────
  The artifact deployed to canary is the EXACT same
  artifact deployed to production. No "works on staging
  but not prod" failures from build inconsistency.
```

### Stripe's Flag-Driven Development

Stripe processes hundreds of billions of dollars in payment volume annually. A bug in their deployment process doesn't just cause error pages -- it causes financial transactions to fail, which means real money is lost or stuck. This makes Stripe's operational patterns among the most rigorous in the industry.

```
Stripe Feature Flag Practices:

  1. EVERY FEATURE BEHIND A FLAG
  ─────────────────────────────────────────────────
  No exceptions. Even internal tooling changes go
  behind flags. This gives Stripe instant rollback
  capability for any change.

  2. GRADUAL ROLLOUT BY MERCHANT RISK TIER
  ─────────────────────────────────────────────────
  Stripe doesn't roll out by random percentage.
  They roll out by merchant risk tier:

  Tier 1: Internal test merchants (Stripe's own test accounts)
  Tier 2: Low-volume merchants (small impact if broken)
  Tier 3: Medium-volume merchants
  Tier 4: High-volume enterprise merchants (Shopify, Amazon)

  New payment flow rollout:
    Day 1:  Tier 1 (internal) ✓
    Day 3:  Tier 2 (low-volume) ✓
    Week 2: Tier 3 (medium-volume) ✓
    Week 4: Tier 4 (enterprise) ✓

  3. INSTANT KILL SWITCH
  ─────────────────────────────────────────────────
  Every feature that touches the payment path has a
  kill switch flag. If a new feature causes payment
  failures, it can be disabled in seconds — no deploy
  needed, no rollback waiting, no pipeline.

  4. FLAG-GUARDED MIGRATIONS
  ─────────────────────────────────────────────────
  Stripe uses flags for database migrations:

  Phase 1: Write to both old and new path (flag: dual_write=on)
  Phase 2: Read from new path (flag: read_new=on for 10%)
  Phase 3: Read from new path for 100% (flag: read_new=on for 100%)
  Phase 4: Stop writing to old path (flag: dual_write=off)
  Phase 5: Clean up old path

  At any phase, flipping a flag rolls back to the previous state.
```

### Amazon's Cell-Based Architecture

Amazon pioneered cell-based architecture for isolating blast radius at the infrastructure level. It's the physical manifestation of the bulkhead pattern.

```
Amazon Cell-Based Architecture:

  Traditional Architecture:
  ┌──────────────────────────────────────────────┐
  │            Single Deployment Unit             │
  │                                              │
  │   ALL traffic → ALL instances → ALL databases │
  │                                              │
  │   Bad deploy affects: 100% of traffic        │
  └──────────────────────────────────────────────┘

  Cell-Based Architecture:
  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐
  │  Cell 1  │ │  Cell 2  │ │  Cell 3  │ │  Cell 4  │
  │          │ │          │ │          │ │          │
  │  App     │ │  App     │ │  App     │ │  App     │
  │  Cache   │ │  Cache   │ │  Cache   │ │  Cache   │
  │  DB      │ │  DB      │ │  DB      │ │  DB      │
  │          │ │          │ │          │ │          │
  │ Users    │ │ Users    │ │ Users    │ │ Users    │
  │ A-F      │ │ G-M      │ │ N-S      │ │ T-Z      │
  └──────────┘ └──────────┘ └──────────┘ └──────────┘

  Bad deploy to Cell 1 affects: 25% of traffic
  Cells 2-4 continue serving normally.

  Cell Properties:
  ─────────────────────────────────────────────────
  - Each cell is a COMPLETE, INDEPENDENT stack
  - No shared state between cells (no cross-cell calls)
  - Each cell has its own database, cache, compute
  - Cell assignment is deterministic (hash of user ID)
  - Cell router at the edge decides which cell handles each request

  Used by:
  - Amazon DynamoDB (cells per partition key range)
  - AWS (separate cells for separate service partitions)
  - Slack (workspace-based cells)
  - Roblox (game server cells)
```

### Meta's Gatekeeper

Meta's Gatekeeper is a feature flag system that operates at a scale few others match: billions of users, millions of flag evaluations per second, across mobile apps, web, and backend services.

```
Meta Gatekeeper:

  SCALE
  ─────────────────────────────────────────────────
  - Billions of users across Facebook, Instagram, WhatsApp
  - Thousands of active feature flags at any time
  - Millions of flag evaluations per second

  TARGETING RULES (more complex than most systems)
  ─────────────────────────────────────────────────
  Gatekeeper supports targeting by:
  - Country / region
  - Device type (iOS, Android, web)
  - App version
  - Employee vs non-employee
  - A/B test group assignment
  - User ID (individual targeting)
  - User segment (new users, power users, etc.)
  - Internal dogfooding groups
  - Percentage rollout (per-universe)

  "Universe" is Meta's term for a targeting dimension.
  You can roll out to 10% of US iOS users while keeping
  it at 0% for Android users and 100% for employees.

  CLIENT-SIDE EVALUATION (mobile)
  ─────────────────────────────────────────────────
  For mobile apps (Facebook, Instagram):
  1. On app start, fetch flag configuration from server
  2. Cache flag rules locally on device
  3. All flag evaluations happen on-device (no network call)
  4. Periodic refresh (every few minutes) + push updates
     for critical flag changes

  This means:
  - Flag changes propagate in minutes, not seconds (mobile)
  - Server-side flags propagate in seconds (backend services)
  - Killing a feature on mobile requires waiting for
    app refresh cycle (or push notification to trigger re-fetch)

  GATEKEEPER FOR INCIDENT RESPONSE
  ─────────────────────────────────────────────────
  When Meta has an incident, Gatekeeper kill switches
  are the first line of defense:

  1. Feature causing crashes? → Gatekeeper kill switch (seconds)
  2. Feature causing high server load? → Gatekeeper disable (seconds)
  3. Need a hotfix? → Deploy behind Gatekeeper flag, roll out 1% first
```

---

## Complexity / Performance Summary

### Deployment Strategy Comparison

| Strategy | Blast Radius | Rollback Time | Infra Cost | Complexity | Mixed Versions | Best For |
|----------|-------------|---------------|------------|------------|----------------|----------|
| **Rolling** | 1/N per step | Minutes | Minimal (+1 instance) | Low | Yes | Most services (K8s default) |
| **Blue-Green** | 100% (instant cut) | Seconds | 2x (full duplicate) | Medium | No (clean cut) | Stateless services needing instant rollback |
| **Canary** | 1-5% initially | Seconds | Minimal (+1 cluster) | High (needs analysis) | Yes | Services where statistical validation matters |
| **Cell-Based** | 1/N cells | Minutes | None beyond cell cost | High (cell infra) | Yes (across cells) | Critical services (payments, data stores) |

### Resilience Pattern Comparison

| Pattern | What It Protects Against | Overhead | Failure Mode If Misconfigured |
|---------|------------------------|----------|-------------------------------|
| **Circuit Breaker** | Cascading failure from downstream | ~microseconds per check | Too aggressive: healthy calls rejected. Too lenient: cascade continues |
| **Load Shedding** | Overload causing total failure | Priority classification cost | Wrong priorities: critical requests shed. No shedding: total failure |
| **Graceful Degradation** | Partial system failure | Development cost (fallback paths) | Fallback paths untested: crash on activation |
| **Feature Flags** | Bad feature rollout | Flag evaluation cost (~microseconds) | Stale flags: confusion. Missing kill switch: no emergency disable |
| **Chaos Engineering** | Unknown failure modes | Experiment cost + risk | Too aggressive: cause the outage you're testing for |

---

## Connections to Other Modules

| Module | Connection |
|--------|-----------|
| [[../../part_1_foundations/01_operating_systems/03_concurrency/concurrency\|Concurrency]] | Bounded buffers and backpressure are the OS-level foundation for load shedding. When a producer outpaces a consumer, you either block (backpressure), drop (load shedding), or crash. |
| [[../../part_1_foundations/04_distributed_systems/02_replication/replication\|Replication]] | Partial failures in distributed replication are exactly what circuit breakers protect against. A replica that's slow but not dead is the hardest failure mode. |
| [[../../part_1_foundations/04_distributed_systems/04_consensus/consensus\|Consensus]] | Split-brain scenarios during network partitions are a common incident response trigger. Understanding Raft/Paxos helps you reason about what happens during a partition. |
| [[../01_monitoring_metrics/monitoring_metrics\|Monitoring & Metrics]] | Metrics drive deployment decisions (canary analysis) and circuit breaker thresholds (error rate windows). Without good metrics, operational patterns are flying blind. |
| [[../02_distributed_tracing/distributed_tracing\|Distributed Tracing]] | Traces show circuit breaker trips, retry storms, and load shedding behavior across the call graph. Tracing is how you debug operational patterns in action. |
| [[../04_production_debugging/production_debugging\|Production Debugging]] | When operational patterns fail -- when the circuit breaker doesn't trip, when the canary doesn't catch the bug, when load shedding drops the wrong requests -- you need production debugging skills. |
| [[../../part_3_building_blocks/07_building_blocks/08_rate_limiting\|Building Blocks: Rate Limiting]] | Rate limiting (per-client quotas) vs load shedding (global capacity protection). Rate limiting protects against abusive clients; load shedding protects against aggregate overload. They complement each other. |
| [[../../part_4_design_practice/08_high_level_design/11_feature_flag_system\|Design: Feature Flag System]] | Directly builds on feature flag concepts from this module. The design exercise asks you to architect a system like LaunchDarkly or Gatekeeper. |
| [[../../part_4_design_practice/10_low_level_design/circuit_breaker\|LLD: Circuit Breaker]] | Implementation-level detail of the circuit breaker state machine, including thread safety, metric windows, and fallback strategies. |

---

## Deep-Dive Questions

### 1. Netflix's Chaos Engineering Evolution
Trace the evolution from Chaos Monkey to ChAP. For each generation, what limitation of the previous generation did it solve? Why was ChAP's integration into the CD pipeline a game-changer compared to ad-hoc chaos experiments?

> **Strong answer touches on**: Chaos Monkey solved the "we assume instances are reliable" problem but had uncontrolled blast radius across the full instance. Simian Army expanded failure modes (AZ, region, latency) but was still infrastructure-level and coarse-grained. FIT introduced request-level injection with controlled blast radius but was manual and ad-hoc. ChAP automated experiment design from dependency graphs, integrated with Kayenta for statistical rigor, and made chaos experiments part of the deployment pipeline -- meaning resilience is continuously validated, not just occasionally tested.

### 2. Canary Deployment with Statistical Analysis
You're designing a canary analysis system like Kayenta. Why is it critical to deploy a separate baseline cluster rather than comparing against production? What statistical test would you use and why? How do you handle the case where the canary period is too short to detect slow-burn regressions (e.g., memory leaks)?

> **Strong answer touches on**: Comparing against production is invalid because traffic patterns change over time (diurnal, weekly). A fresh baseline ensures both groups see the same traffic. Mann-Whitney U because latency distributions are non-normal (heavy-tailed). For slow-burn regressions: extend canary duration, monitor resource metrics (memory, connection pool, file descriptors) alongside request metrics, use derivative-based detection (is memory trending upward?).

### 3. Circuit Breaker Tuning
Your circuit breaker has a 50% error threshold over a 10-second window. What happens if the threshold is too aggressive (e.g., 10% over 5 seconds)? What happens if it's too lenient (e.g., 90% over 60 seconds)? How would you determine the right parameters for a specific service?

> **Strong answer touches on**: Too aggressive: circuit opens on transient errors or normal variance, causing unnecessary service disruption -- the circuit breaker itself becomes a source of outages. Too lenient: cascading failure continues for too long, overwhelming the failing service and its callers. Right parameters depend on: baseline error rate (set threshold above normal variance), downstream service SLO, caller timeout budget, and the cost of false positives vs false negatives. Start lenient and tighten based on production data.

### 4. Load Shedding Priority Decisions
You're running an e-commerce platform during a flash sale. The system is at 120% capacity. How do you decide which requests to shed? What if the "low priority" recommendation service is responsible for 30% of conversion rate?

> **Strong answer touches on**: Priority is not fixed -- it depends on business context. During a flash sale, checkout and cart operations are highest priority. Recommendations might normally be "medium" priority but during a sale they drive conversion. The answer is dynamic priority based on business context, not static tiers. Also: distinguish between shedding (reject entirely) and degradation (serve lower-quality response). Recommendations could serve popular items instead of personalized ones -- degraded but not shed.

### 5. Feature Flag Tech Debt and Lifecycle Management
A team has 2,000 feature flags, 800 of which have been serving 100% for over 6 months. What problems does this cause? How would you design a flag lifecycle management system to prevent this?

> **Strong answer touches on**: Problems: dead code branches (cognitive load, confusion), accidentally toggling a stale flag causes production issues, flag evaluation overhead, harder to reason about code paths. Lifecycle system: mandatory expiration dates on flags, automated alerts when flags reach 100% for >N days, automated PR generation to remove stale flags (remove flag check + dead code branch), flag ownership tracking (who owns this flag?), dashboards showing flag age distribution. Stripe and Meta both built automated flag cleanup tooling.

### 6. Cell-Based vs Canary Deployment
Compare cell-based deployment to canary deployment. When would you choose one over the other? Can you combine them? What are the infrastructure trade-offs?

> **Strong answer touches on**: Canary validates new code on a small traffic sample. Cell-based isolates blast radius at the infrastructure level. Canary is about *testing before full rollout*; cell-based is about *limiting damage during rollout*. You can combine them: canary within each cell before rolling to the next cell (Amazon does this for DynamoDB). Cell-based requires significant infrastructure investment (isolated stacks per cell) but gives stronger isolation guarantees. Canary is cheaper but doesn't prevent blast radius if you promote a bad canary (the canary period was too short, or the failure mode doesn't manifest in the canary's traffic sample).

### 7. Designing Incident Response for a New Team
You're the tech lead of a new team at a growing startup. There's no incident response process. How would you design one? What's the minimum viable incident response process, and what would you add as the team scales?

> **Strong answer touches on**: Minimum viable: (1) on-call rotation with escalation policy (PagerDuty), (2) severity classification (SEV1/2/3), (3) incident Slack channel convention, (4) postmortem template and requirement for SEV1/2. As the team scales: incident commander role, communications lead, runbooks for common incidents, status page, incident metrics (MTTD, MTTM, MTTR), postmortem action item tracking. The key insight: incident response is a practice that improves iteratively. Start simple and evolve based on what breaks.

---

## Textbook References

| Reference | Relevant Sections |
|-----------|-------------------|
| **Google SRE Book** (Beyer et al.) | Ch 6: Monitoring Distributed Systems; Ch 17: Testing for Reliability (chaos engineering principles); Ch 28: Accelerating SREs to On-Call and Beyond (incident response); Ch 29: Dealing with Interrupts (operational load) |
| **Release It!** (Michael Nygard, 2nd edition) | Ch 4: Stability Patterns (circuit breaker, bulkhead); Ch 5: Stability Anti-Patterns (cascading failure, blocked threads); Ch 11: Deploy (deployment strategies, feature flags) |
| **DDIA** (Kleppmann) | Ch 1: Reliability, Scalability, Maintainability (foundational concepts for operational patterns); fault tolerance philosophy |
| **The Site Reliability Workbook** (Beyer et al.) | Ch 6: Eliminating Toil; Ch 8: On-Call; Ch 9: Incident Response; Ch 10: Postmortem Culture |
| **Chaos Engineering** (Rosenthal et al., O'Reilly) | Comprehensive coverage of Netflix's chaos engineering evolution, experiment design, and organizational adoption |

---

## Exercises

No implementation exercises -- operational patterns appear in every design exercise's operational concerns section, and are directly exercised in [[../../part_4_design_practice/08_high_level_design/11_feature_flag_system|Design: Feature Flag System]].

The operational patterns in this module are best practiced through design exercises:
- **Feature Flag System Design**: Architect a system like LaunchDarkly/Gatekeeper with targeting rules, real-time propagation, and local evaluation
- **Deployment Pipeline Design**: Design a CD pipeline with canary analysis, progressive rollout, and automated rollback
- **Circuit Breaker Implementation**: See [[../../part_4_design_practice/10_low_level_design/circuit_breaker|LLD: Circuit Breaker]] for a hands-on implementation exercise

Every design exercise in Module 08 will ask about deployment strategy, rollback plan, and degradation behavior. The patterns in this module are the vocabulary for those answers.
