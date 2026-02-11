# Measuring Availability

Understanding availability is critical for designing reliable systems and setting appropriate expectations with stakeholders.

## Service Level Terminology

### Service Level Agreement (SLA)

An SLA is a **contract** between a service provider and customers that defines:
- Availability guarantees (uptime percentage)
- Performance guarantees (latency, throughput)
- Consequences of not meeting guarantees (credits, refunds)

**Examples:**
- AWS EC2: 99.99% monthly availability
- Google Cloud Compute: 99.99% monthly availability
- Azure VMs: 99.9% to 99.99% depending on configuration

### Service Level Objective (SLO)

An SLO is a **specific target** within the SLA.

**Examples:**
- "99.9% of requests will complete successfully"
- "P99 latency will be under 200ms"
- "No more than 1% of requests will fail"

### Service Level Indicator (SLI)

An SLI is the **actual measurement** of a metric.

**Examples:**
- Success rate: 99.87% (SLO target: 99.9%)
- P99 latency: 185ms (SLO target: 200ms)
- Error rate: 0.8% (SLO target: <1%)

```
SLI (what you measure) → SLO (your target) → SLA (your promise)
```

## The Nines of Availability

| Nines | Percentage | Downtime/Year | Downtime/Month | Downtime/Week |
|-------|------------|---------------|----------------|---------------|
| 1 nine | 90% | 36.5 days | 3 days | 16.8 hours |
| 2 nines | 99% | 3.65 days | 7.2 hours | 1.68 hours |
| 3 nines | 99.9% | 8.76 hours | 43.8 minutes | 10.1 minutes |
| 4 nines | 99.99% | 52.6 minutes | 4.38 minutes | 1.01 minutes |
| 5 nines | 99.999% | 5.26 minutes | 26.3 seconds | 6.05 seconds |

### What the Nines Mean in Practice

**3 nines (99.9%)**:
- ~40 minutes downtime per month
- Achievable with standard redundancy
- Typical for most web applications

**4 nines (99.99%)**:
- ~4 minutes downtime per month
- Requires active-active failover
- Typical for critical business systems

**5 nines (99.999%)**:
- ~26 seconds downtime per month
- Requires sophisticated architecture
- Typical for financial/healthcare systems

### Calculating Compound Availability

If system depends on multiple components in series:

```
Total Availability = A1 × A2 × A3 × ...

Example: Web App -> Load Balancer -> Database
         99.9%        99.99%         99.9%

Total = 0.999 × 0.9999 × 0.999 = 99.78%
```

With redundancy (parallel components):

```
Availability = 1 - (1 - A)^n

Example: 2 database replicas, each 99.9%
Availability = 1 - (1 - 0.999)^2 = 1 - 0.000001 = 99.9999%
```

## Latency Measurement

### Averages vs Percentiles

**Mean latency** can be misleading due to outliers:
```
Latencies: 10ms, 12ms, 11ms, 15ms, 500ms
Mean: 109.6ms (misleading!)
Median: 12ms (more representative)
```

**Percentiles** show the distribution:
- P50 (median): 50% of requests faster than this
- P90: 90% of requests faster than this
- P95: 95% of requests faster than this
- P99: 99% of requests faster than this

### Why P99 Matters

```
If you have 1000 requests/second and P99 = 500ms:
  - 990 users get response < 500ms
  - 10 users per second wait > 500ms
  - That's 36,000 slow requests per hour!
```

### Tail Latency Causes

- Garbage collection pauses
- Network congestion
- Disk I/O queuing
- Lock contention
- Cold cache misses
- Background processes

## Other Key Metrics

### MTTR (Mean Time To Recovery)

Average time to restore service after a failure.

```
MTTR = Total downtime / Number of incidents

Lower MTTR = Better availability
```

**Reducing MTTR:**
- Automated failover
- Good monitoring and alerting
- Runbooks and playbooks
- Chaos engineering practice

### MTBF (Mean Time Between Failures)

Average time between failures.

```
MTBF = Total uptime / Number of failures

Higher MTBF = More reliable components
```

### RPO (Recovery Point Objective)

Maximum acceptable data loss measured in time.

```
RPO = 1 hour means:
  - In a disaster, you can lose up to 1 hour of data
  - Backups must happen at least every hour
```

### RTO (Recovery Time Objective)

Maximum acceptable time to restore service.

```
RTO = 4 hours means:
  - Service must be back online within 4 hours
  - DR infrastructure must support this timeline
```

## Availability Patterns

### Active-Passive (Warm Standby)

```
[Active Server] ←→ [Passive Server]
       ↓                  (idle)
   [Clients]

On failure: Passive takes over (failover time: seconds to minutes)
```

### Active-Active

```
[Server A] ←→ [Server B]
    ↓    ↘  ↙     ↓
       [Clients]

Traffic split between servers
On failure: Remaining server handles all traffic
```

### Multi-Region

```
Region A              Region B
[Server] [DB]    ←→   [Server] [DB]
    ↓                      ↓
[Regional Users]    [Regional Users]

Survives entire region failures
```

## Real-World Considerations

### Error Budget

```
If SLO = 99.9%, you have 0.1% error budget

Error Budget = 100% - SLO = 0.1%

This is your "budget" for:
  - Deployments
  - Experiments
  - Incidents
```

### Choosing Your SLO

Consider:
1. User expectations
2. Cost to achieve (each nine costs more)
3. Dependencies' SLOs
4. Business impact of downtime

```
If your database is 99.9%, you can't promise 99.99% for your app!
```

### Monitoring Availability

Track:
- Request success rate
- Error rates by type
- Latency percentiles
- Dependency health
- Synthetic probes

Alert on:
- SLO burn rate (consuming error budget too fast)
- Error rate spikes
- Latency degradation

## Exercises

1. Your app depends on 3 services (99.9%, 99.9%, 99.95%). What's max availability?
2. You need 99.99% availability. Each server is 99.9%. How many do you need?
3. Your SLO is 99.9% monthly. You've had 30 minutes downtime. How much budget remains?

## References

- Google SRE Book: Chapter 4 (Service Level Objectives)
- Google SRE Workbook: Chapter 2 (Implementing SLOs)
- "Availability in Globally Distributed Storage Systems" - Google
