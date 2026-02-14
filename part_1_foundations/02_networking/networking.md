# Module 02: Networking

## Why Networking?

Every distributed system is a network application. The abstractions you design — APIs, real-time collaboration, streaming pipelines, microservice communication — all depend on understanding what happens to bytes between machines. Networking is where latency, reliability, and consistency stop being theoretical and become measurable:

| Network Abstraction | What It Does | Where It Reappears |
|---------------------|-------------|-------------------|
| **IP / Routing** | Addresses and delivers packets across networks | VPC design, DNS-based load balancing, container networking (CNI), BGP outages |
| **TCP / UDP** | Reliable streams or fast datagrams | Connection pooling, HTTP/2 multiplexing, QUIC/HTTP/3, gRPC streams, WebSockets |
| **HTTP / TLS** | Application-level request-response with encryption | Reverse proxies, API design (REST/gRPC/GraphQL), CDN caching, TLS handshake cost |
| **DNS** | Name → address resolution | Service discovery, failover, TTL caching headaches, GeoDNS routing |

These aren't just protocol trivia — they're the foundation of every production system's reliability and performance characteristics. When your microservice has mysterious 30-second timeouts, it's TCP `TIME_WAIT`. When a deployment causes a brief outage, it's DNS TTL caching. When your real-time collaboration feature drops edits, it's understanding why TCP head-of-line blocking led to QUIC. When Cloudflare or AWS has a major outage, it's a BGP misconfiguration propagating across the internet.

This module teaches the protocols, then immediately connects them to the production systems where they matter.

## Module Map

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Module 02: Networking"
        F[01 Fundamentals<br/>IP, routing, DNS,<br/>cloud networking]
        T[02 Transport<br/>TCP, UDP, HTTP/2,<br/>HTTP/3/QUIC, gRPC]
        A[03 Application<br/>HTTP servers, TLS,<br/>APIs, CDNs]
    end

    F -->|"IP delivers packets for"| T
    T -->|"streams carry"| A
    F -->|"DNS resolves names for"| A

    subgraph "Reappears In"
        DB[Module 03: Databases<br/>Connection pooling,<br/>replication traffic]
        DIST[Module 04: Distributed<br/>RPC, consensus protocols,<br/>partition detection]
        AI[Module 05: AI/ML<br/>Model serving APIs,<br/>streaming inference]
        OPS[Module 06: Observability<br/>Trace propagation,<br/>health checks]
    end

    T -.->|"connection models"| DB
    A -.->|"gRPC, WebSockets"| DIST
    A -.->|"streaming APIs"| AI
    A -.->|"HTTP headers carry traces"| OPS
    F -.->|"service discovery"| DIST
```

## How the Three Subtopics Connect

### Fundamentals → Transport
IP provides unreliable, best-effort packet delivery. Transport protocols (TCP, UDP, QUIC) build reliability, ordering, and congestion control on top of IP. You can't reason about TCP retransmission timeouts without understanding that IP can drop, duplicate, or reorder packets.

### Fundamentals → Application
DNS translates human-readable names to IP addresses — the first step in every network request. Understanding DNS TTLs, caching layers, and resolution latency is essential for reasoning about deployment strategies, failover, and service discovery.

### Transport → Application
HTTP, gRPC, and WebSocket protocols are carried over transport connections. The evolution from HTTP/1.1 (one request per TCP connection) to HTTP/2 (multiplexed streams on one TCP connection) to HTTP/3 (QUIC over UDP, eliminating TCP head-of-line blocking) is driven by transport-layer limitations. Understanding these layers lets you reason about why your reverse proxy configuration matters, why gRPC uses HTTP/2 specifically, and why mobile apps benefit from QUIC.

## What's in Each Subtopic

### [[01_fundamentals/fundamentals|01. Fundamentals]]
The protocol stack, IP addressing, routing, DNS resolution, packet encapsulation. **Production reality**: cloud networking (VPCs, security groups), DNS in production (TTL caching headaches, DNS-based load balancing), container networking (veth pairs, CNI plugins, overlay networks), BGP and internet routing (why BGP misconfigurations cause cloud outages).

**Exercise:**
- `packet_parser.py` — Parse raw Ethernet frames, extract IP/TCP headers, reconstruct HTTP payload

### [[02_transport/transport|02. Transport]]
TCP reliability mechanisms, UDP, congestion control, the HTTP/1.1 → HTTP/2 → HTTP/3/QUIC evolution. **Production reality**: TCP tuning (window sizes, TIME_WAIT), gRPC internals (HTTP/2 streams, deadlines), WebSockets (upgrade, connection affinity, load balancing), real-time collaboration protocols (Eg-walker, Figma's multiplayer WAL).

**Exercise:**
- `reliable_transport.py` — Build reliable transport on UDP with sequence numbers, ACKs, retransmission, sliding window

### [[03_application/application|03. Application]]
HTTP protocol mechanics, TLS handshake and performance, API design patterns, CDN architecture. **Production reality**: reverse proxies (Nginx, HAProxy), TLS 1.3 improvements, REST vs gRPC vs GraphQL trade-offs, CDN edge caching and invalidation, DNS-based service discovery.

**Exercise:**
- `http_server.py` — Build an HTTP/1.1 server from TCP sockets with routing, keep-alive, and concurrent connections

## How Networking Concepts Underpin Everything Else

| Later Module | Networking Concept in Action |
|-------------|------------------------------|
| **Databases: Connection Pooling** | TCP connection overhead drives the need for PgBouncer, ProxySQL — each TCP handshake costs 1.5 RTTs |
| **Databases: Replication** | Leader-follower replication traffic crosses networks — replication lag is partly network latency |
| **Distributed: RPC** | gRPC (HTTP/2) is the standard for inter-service communication in microservices |
| **Distributed: Consensus** | Raft/Paxos messages travel over TCP — network partitions cause split-brain |
| **Distributed: Partition Detection** | TCP keepalives vs application-level heartbeats for failure detection |
| **AI/ML: Inference APIs** | Streaming token delivery (SSE/WebSocket), request routing, load balancing across GPU workers |
| **Building Blocks: Load Balancing** | L4 (TCP) vs L7 (HTTP) load balancing — fundamentally different capabilities |
| **Building Blocks: CDNs** | Edge caching, TLS termination, origin shielding — all networking concepts |
| **Building Blocks: API Design** | REST/gRPC/GraphQL/WebSocket — each makes different networking trade-offs |
| **Observability: Tracing** | Trace context propagation via HTTP headers (W3C Trace Context) |
| **Design: Figma Multiplayer** | WebSocket infrastructure, CRDT/OT sync, Eg-walker conflict resolution |

## Time Estimate

| Activity | Hours |
|----------|-------|
| Reading (READMEs + textbook references) | 10-14 |
| Implementation exercises | 10-12 |
| Deep-dive questions (self-study) | 4-6 |
| **Total** | **24-32** |

## Prerequisites

- Python 3.11+ (for all exercises)
- Basic understanding of binary and hexadecimal
- Familiarity with common networking tools (curl, ping, traceroute)
- Completion of [[../01_operating_systems/operating_systems|Module 01: Operating Systems]] recommended (process models, epoll/event loops)

## References

### Primary Texts
- **TCP/IP Illustrated, Volume 1** — Stevens
  - The definitive reference for TCP/IP protocols. Chapters 1-4 (fundamentals), 12-24 (TCP), 25 (UDP)
- **Computer Networking: A Top-Down Approach** — Kurose & Ross
  - Application-layer-first perspective, excellent for HTTP, DNS, and socket programming

### Supplementary Texts
- **DDIA** (Designing Data-Intensive Applications) — Kleppmann, Ch. 8 (network faults, unreliable networks)
- **High Performance Browser Networking** — Grigorik (free online)
  - Chapters on HTTP/2, WebSocket, TLS, and mobile network optimization
- **Beej's Guide to Network Programming** — Free online reference for socket programming

### Key Papers and Blog Posts
- **"An Argument for Increasing TCP's Initial Congestion Window"** — Dukkipati et al. (Google, 2010)
- **"QUIC: A UDP-Based Multiplexed and Secure Transport"** — Langley et al. (Google, 2017)
- **"How Figma's Multiplayer Technology Works"** — Evan Wallace (Figma Engineering, 2019)
- **"Making Multiplayer More Reliable"** — Figma Engineering (2023) — WAL for multiplayer crash recovery
- **"Canvas, Meet Code: Building Figma's Code Layers"** — Figma Engineering (2025) — Eg-walker adoption
- **"HTTP/3: the past, the present, and the future"** — Cloudflare Blog
