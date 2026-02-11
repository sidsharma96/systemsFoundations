# Load Balancing Deep Dive

Load balancers distribute incoming traffic across multiple servers to improve availability, reliability, and performance.

## Types of Load Balancers

### Layer 4 (Transport Layer)

Operates at TCP/UDP level. Makes routing decisions based on:
- Source IP
- Destination IP
- Source Port
- Destination Port
- Protocol (TCP/UDP)

```
Client Request
     ↓
[L4 Load Balancer]  ← Reads TCP/UDP headers only
     ↓
Server Pool
```

**Characteristics:**
- Very fast (no packet inspection)
- Lower latency
- Can't route based on content
- Can't cache responses
- Simpler to implement

**Examples:** AWS NLB, HAProxy (L4 mode), Nginx (stream)

### Layer 7 (Application Layer)

Operates at HTTP/HTTPS level. Makes routing decisions based on:
- URL path
- HTTP headers (Host, cookies, etc.)
- Request body
- SSL/TLS termination

```
Client Request (HTTP)
     ↓
[L7 Load Balancer]  ← Parses HTTP, can inspect content
     ↓
     ├── /api/* → API Servers
     ├── /static/* → CDN
     └── /ws/* → WebSocket Servers
```

**Characteristics:**
- Content-aware routing
- Can cache responses
- SSL termination
- More compute-intensive
- Can modify requests/responses

**Examples:** AWS ALB, Nginx, HAProxy (HTTP mode), Envoy

### Comparison

| Feature | L4 | L7 |
|---------|----|----|
| Speed | Faster | Slower |
| CPU usage | Lower | Higher |
| Content routing | No | Yes |
| SSL termination | Limited | Yes |
| Caching | No | Yes |
| WebSocket support | Basic | Full |
| Health checks | TCP/UDP | HTTP |

## Load Balancing Algorithms

### Round Robin

Requests distributed sequentially across servers.

```
Request 1 → Server A
Request 2 → Server B
Request 3 → Server C
Request 4 → Server A  (cycles back)
...
```

**Pros:** Simple, even distribution
**Cons:** Ignores server load, request complexity

**Weighted Round Robin:**
```
Server A (weight=3): Gets 3 requests
Server B (weight=1): Gets 1 request
Server C (weight=2): Gets 2 requests
```

### Least Connections

Routes to server with fewest active connections.

```
Server A: 10 connections
Server B: 5 connections  ← Next request goes here
Server C: 8 connections
```

**Pros:** Adapts to varying request durations
**Cons:** Doesn't account for connection "weight"

**Weighted Least Connections:**
```
Score = connections / weight

Server A: 10 conns, weight 2 → score = 5
Server B: 5 conns, weight 1 → score = 5
Server C: 8 conns, weight 4 → score = 2  ← Lowest, gets request
```

### IP Hash

Hash client IP to determine server.

```
hash(client_ip) % num_servers = server_index

Same client always goes to same server (session affinity)
```

**Pros:** Sticky sessions without cookies
**Cons:** Uneven distribution if IPs clustered

### Least Response Time

Routes to server with fastest response + fewest connections.

```
Server A: 50ms avg, 10 connections
Server B: 30ms avg, 15 connections  ← Better performance
Server C: 80ms avg, 5 connections
```

**Pros:** Optimizes for user experience
**Cons:** Requires response time tracking

### Random

Randomly selects a server.

```
Simple: random(0, num_servers)

Power of Two Choices:
  1. Pick two random servers
  2. Route to one with fewer connections

Surprisingly effective! Avoids worst-case clustering.
```

### Consistent Hashing

Used when servers are added/removed frequently.

```
Hash Ring:
     0°
      Server A (45°)
   /           \
  /             Server B (120°)
 |               |
 |               |
  \             /
   Server C (270°)
     180°

hash(request_key) → position on ring → nearest server clockwise
```

**When server removed:** Only keys from that server redistribute
**When server added:** Only keys nearest the new position move

**Virtual nodes:** Each server has multiple positions to improve distribution

## Session Persistence (Sticky Sessions)

Sometimes requests from same user must go to same server:
- Shopping cart stored in server memory
- WebSocket connections
- Upload sessions

### Methods

**1. Cookie-based:**
```
Set-Cookie: SERVERID=server_a

Subsequent requests include cookie, LB routes to server_a
```

**2. IP-based:**
```
hash(client_ip) → always same server
Problem: NAT, proxies make IPs unreliable
```

**3. Application-based:**
```
Session ID in URL: /page?session=abc123
LB extracts and routes based on session ID
```

### Tradeoffs

Sticky sessions:
- Simplify application logic
- BUT reduce load distribution
- AND complicate failover

Better approach: **Stateless applications**
- Store session in Redis/database
- Any server can handle any request

## Health Checks

### Passive Health Checks

Monitor actual traffic for failures:
```
Server A responds with 500 errors 5x in 10 seconds
→ Mark unhealthy, stop routing
```

### Active Health Checks

Periodically probe servers:
```
Every 5 seconds:
  GET /health → 200 OK = healthy
  GET /health → timeout/500 = unhealthy
```

**Health check endpoint should verify:**
- Database connectivity
- Cache availability
- Critical dependencies
- Sufficient disk/memory

### Health Check Configuration

```yaml
health_check:
  interval: 5s          # How often to check
  timeout: 2s           # Max wait for response
  unhealthy_threshold: 3 # Failures before marking unhealthy
  healthy_threshold: 2   # Successes before marking healthy
  path: /health
  expected_status: 200
```

## Advanced Patterns

### Two-Tier Load Balancing

```
                    Internet
                       ↓
               [L4 Load Balancer]  ← Fast, handles raw TCP
                    ↓     ↓
    [L7 LB Pool]  ←→  [L7 LB Pool]  ← Content routing
         ↓                 ↓
    [App Servers]    [App Servers]
```

Used by: Facebook, Google, Netflix

### Global Load Balancing (GSLB)

```
User DNS Query
     ↓
[DNS-based GSLB]
     ↓ Returns IP of nearest/healthiest data center
User connects to regional LB
     ↓
[Regional Load Balancer]
     ↓
[App Servers]
```

Methods:
- GeoDNS: Route by user location
- Latency-based: Route to lowest latency DC
- Health-based: Route away from unhealthy DCs

### Service Mesh (Envoy/Istio)

```
[Service A] ←→ [Sidecar Proxy] ←→ [Sidecar Proxy] ←→ [Service B]

Each service has a proxy that handles:
- Load balancing
- Service discovery
- Retries
- Circuit breaking
- Observability
```

## Real-World Examples

### Netflix Zuul

- L7 API Gateway
- Dynamic routing rules
- Canary deployments
- Load shedding under stress

### Uber's Architecture

```
[Nginx] → [API Gateway] → [Service Mesh] → [Microservices]
  L4         L7 routing      L7 per-service
```

### Facebook

```
[Edge POP] → [Shiv (L4)] → [Proxygen (L7)] → [Backend]
  CDN         TCP balancing   HTTP routing
```

## Best Practices

1. **Start simple:** Round robin is often sufficient
2. **Use health checks:** Both active and passive
3. **Plan for spikes:** Use connection queuing
4. **Monitor closely:** Track latency per backend
5. **Test failover:** Regularly kill backends in staging
6. **Consider session affinity tradeoffs:** Prefer stateless

## References

- Nginx Load Balancing Documentation
- HAProxy Configuration Manual
- "Maglev: A Fast and Reliable Software Network Load Balancer" - Google
- "Ananta: Cloud Scale Load Balancing" - Microsoft
