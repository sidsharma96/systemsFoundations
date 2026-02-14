# Transport Layer

## What Is It?

The transport layer answers a critical question: how do you build reliable, ordered communication on top of a network (IP) that can drop, duplicate, reorder, and corrupt packets? TCP and UDP provide two answers — reliable streams and unreliable datagrams — and the evolution from HTTP/1.1 through HTTP/2 to HTTP/3/QUIC shows how these transport choices have been rethought over three decades to solve real-world performance problems.

Understanding transport isn't just about TCP internals — it's about understanding why modern systems make the choices they do. Why does gRPC use HTTP/2? Because it needs multiplexed streams for bidirectional communication. Why is QUIC built on UDP? Because TCP's head-of-line blocking can't be fixed without replacing TCP. Why does Figma use WebSockets? Because real-time collaboration needs persistent, low-latency, bidirectional connections. These are all transport-layer decisions.

## How It Works

### UDP: Simple Datagrams

UDP adds minimal overhead to IP — just source/destination ports and a checksum. No connections, no reliability, no ordering.

```
UDP Header (8 bytes):
 0              15 16             31
+----------------+----------------+
|   Source Port  | Destination Port|
+----------------+----------------+
|    Length       |   Checksum     |
+----------------+----------------+
```

**When to use UDP:**
- **DNS**: Single request-response, retransmit at application level if no reply
- **Video/audio streaming**: Late data is useless — better to skip than wait for retransmission
- **Game state updates**: Latest state overwrites old state — no need for ordering
- **QUIC**: A reliable protocol built on top of UDP (more below)

### TCP: Reliable Byte Streams

TCP provides a reliable, ordered, byte-stream abstraction on top of IP's unreliable packets.

```
TCP Header (20-60 bytes):
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|          Source Port          |       Destination Port        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                        Sequence Number                        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                    Acknowledgment Number                      |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|  Data |       |U|A|P|R|S|F|                                   |
| Offset| Rsvd  |R|C|S|S|Y|I|            Window                |
|       |       |G|K|H|T|N|N|                                   |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|           Checksum            |         Urgent Pointer        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```

### Connection Establishment: Three-Way Handshake

Every TCP connection starts with three packets — a 1.5 RTT overhead before any data flows:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
sequenceDiagram
    participant C as Client
    participant S as Server

    Note over S: LISTEN state
    C->>S: SYN (seq=x)
    Note over C: SYN_SENT
    S->>C: SYN-ACK (seq=y, ack=x+1)
    Note over S: SYN_RCVD
    C->>S: ACK (seq=x+1, ack=y+1)
    Note over C,S: ESTABLISHED
    C->>S: Data can flow with this ACK
```

**Why 1.5 RTTs matter**: For a cross-continent connection (100ms RTT), the handshake alone takes 150ms. Add TLS (another 1-2 RTTs for TLS 1.2, 1 RTT for TLS 1.3), and you're at 250-350ms before the first byte of application data. This is why connection pooling and HTTP/2 multiplexing exist — amortizing connection setup cost over many requests.

### Connection Termination

TCP uses a four-way close (each side independently closes its half):

```
Client                              Server
  │                                   │
  │──── FIN ─────────────────────────>│
  │                                   │ (Server can still send data)
  │<─── ACK ──────────────────────────│
  │                                   │
  │<─── FIN ──────────────────────────│
  │                                   │
  │──── ACK ─────────────────────────>│
  │                                   │
  │  TIME_WAIT (2×MSL = 60-120s)      │
  │──────────────────────> CLOSED     │
```

**TIME_WAIT**: After sending the final ACK, the client enters TIME_WAIT for 2×MSL (Maximum Segment Lifetime, typically 60 seconds). This ensures that delayed packets from this connection don't get confused with a new connection using the same port pair. TIME_WAIT is correct behavior but causes problems on high-traffic servers (see Production Reality).

### TCP State Machine

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
stateDiagram-v2
    [*] --> CLOSED
    CLOSED --> LISTEN: passive open
    CLOSED --> SYN_SENT: active open, send SYN

    LISTEN --> SYN_RCVD: recv SYN, send SYN-ACK
    SYN_SENT --> ESTABLISHED: recv SYN-ACK, send ACK
    SYN_RCVD --> ESTABLISHED: recv ACK

    ESTABLISHED --> FIN_WAIT_1: close, send FIN
    ESTABLISHED --> CLOSE_WAIT: recv FIN, send ACK

    FIN_WAIT_1 --> FIN_WAIT_2: recv ACK
    FIN_WAIT_1 --> CLOSING: recv FIN, send ACK
    FIN_WAIT_2 --> TIME_WAIT: recv FIN, send ACK
    CLOSING --> TIME_WAIT: recv ACK

    CLOSE_WAIT --> LAST_ACK: close, send FIN
    LAST_ACK --> CLOSED: recv ACK

    TIME_WAIT --> CLOSED: 2×MSL timeout
```

### Reliability Mechanisms

TCP achieves reliability through four mechanisms:

**1. Sequence numbers and acknowledgments:**
```
Sender                                    Receiver
  │                                         │
  │── Seq=1000, 500 bytes ────────────────>│
  │                                         │
  │── Seq=1500, 500 bytes ────────────────>│
  │                                         │
  │<─────────── ACK=2000 ─────────────────│
  │  "I have received all bytes up to 2000" │
  │                                         │
  │── Seq=2000, 500 bytes ─────── X  LOST  │
  │                                         │
  │── Seq=2500, 500 bytes ────────────────>│
  │                                         │
  │<─────────── ACK=2000 (duplicate) ─────│
  │  "I still need byte 2000"              │
```

ACKs are **cumulative**: ACK=N means "I've received all bytes up to N-1." This simplifies the protocol but means a lost segment blocks acknowledgment of later segments — head-of-line blocking at the receiver.

**2. Retransmission with adaptive timeout:**

TCP estimates the round-trip time (RTT) and sets the retransmission timeout (RTO) dynamically:

```
SRTT = (1 - α) × SRTT + α × SampleRTT       (α = 0.125)
RTTVAR = (1 - β) × RTTVAR + β × |SRTT - SampleRTT|  (β = 0.25)
RTO = SRTT + 4 × RTTVAR

Example:
  SampleRTT = 100ms, 120ms, 90ms, 110ms
  SRTT ≈ 105ms
  RTTVAR ≈ 10ms
  RTO ≈ 105 + 40 = 145ms
```

On each timeout: RTO doubles (exponential backoff). After a successful ACK: RTO resets to the calculated value.

**3. Fast Retransmit**: Three duplicate ACKs trigger immediate retransmission without waiting for the RTO timer — much faster recovery from a single lost packet.

**4. Selective ACKs (SACK)**: TCP option that lets the receiver report exactly which segments it has, so the sender only retransmits what's missing (not everything after the gap).

### Flow Control: Sliding Window

Flow control prevents a fast sender from overwhelming a slow receiver. The receiver advertises its available buffer space (`rwnd` — receive window) in every ACK:

```
Sender's byte stream:
│ Sent & ACKed │ Sent, not ACKed │  Can send  │ Cannot send │
├───────────────┼─────────────────┼────────────┼─────────────┤
0            1000             2500         4000          ∞
                ▲                  ▲           ▲
            send_una           send_nxt   send_una + rwnd

rwnd = 4000 - 1000 = 3000 bytes
"In flight" = 2500 - 1000 = 1500 bytes
"Can still send" = 3000 - 1500 = 1500 bytes
```

**Effective sending window** = min(rwnd, cwnd) — the actual window is the smaller of the flow control window and the congestion window.

### Congestion Control

Congestion control prevents senders from overwhelming the **network** (routers, links). The sender maintains a congestion window (`cwnd`) — its estimate of how much data the network can handle.

```
┌─────────────────────────────────────────────────────────────┐
│                                                             │
│  cwnd                                                       │
│   ▲                                                         │
│   │     Slow Start         Congestion Avoidance             │
│   │    (exponential)        (linear, +1 MSS/RTT)            │
│   │         │                    │                           │
│   │         │  ssthresh          │          ╱╲               │
│   │         │     │              │         ╱  ╲              │
│   │         ▼     ▼              ▼        ╱    ╲  3 dup ACKs│
│   │        ╱╲────────────────────────────╱      ╲           │
│   │       ╱                                      ╲          │
│   │      ╱   cwnd doubles                    ssthresh = cwnd/2
│   │     ╱    each RTT                        cwnd = ssthresh │
│   │    ╱                                         │           │
│   │   ╱                                          ▼           │
│   │  ╱                                    ──────────── ...   │
│   │ ╱                                     Congestion         │
│   │╱                                      Avoidance          │
│   └──────────────────────────────────── time ──────────────> │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

**Slow Start**: Start with cwnd = 1 MSS (typically 10 segments since 2010). Double each RTT until `ssthresh`.
**Congestion Avoidance**: After ssthresh, increase by 1 MSS per RTT (linear growth).
**Fast Recovery** (on 3 duplicate ACKs): Set ssthresh = cwnd/2, cwnd = ssthresh. Don't reset to slow start.
**Timeout**: Set ssthresh = cwnd/2, cwnd = 1 MSS. Full restart from slow start.

**Modern congestion control algorithms**:

| Algorithm | Approach | Used By |
|-----------|---------|---------|
| CUBIC | Loss-based, cubic function for window growth | Linux default, most servers |
| BBR | Model-based, estimates bottleneck bandwidth and RTT | Google (YouTube, internal), Netflix |
| BBRv2 | Improved BBR with better fairness and loss handling | Google (rolling out) |
| COPA | Delay-based, targets 50% of buffering capacity | Research, some CDNs |

**BBR** (Bottleneck Bandwidth and Round-trip propagation time): Developed by Google because loss-based algorithms (CUBIC, Reno) don't work well on modern networks with deep buffers (bufferbloat). BBR estimates the actual bottleneck bandwidth and keeps just enough data in flight to saturate it — no more, no less. YouTube saw 4-14% throughput improvement and 33-53% reduction in rebuffering after deploying BBR.

### Key Formulas

| Formula | Definition | Why It Matters |
|---------|-----------|---------------|
| **BDP** = Bandwidth × RTT | Maximum data in flight for full utilization | A 1 Gbps link with 100ms RTT needs 12.5 MB in flight |
| **Effective Window** = min(rwnd, cwnd) | Actual sending rate | Bottleneck is whichever is smaller |
| **Throughput** ≈ Window / RTT | Approximate sending rate | Explains why high-latency links are slow |
| **Time to send** = Handshake + Data/Throughput | Total transfer time | Handshake dominates for small transfers |

### The HTTP/1.1 → HTTP/2 → HTTP/3 Evolution

This evolution is driven by transport-layer limitations. Each generation solves problems the previous one couldn't:

```
HTTP/1.1 (1997):                    HTTP/2 (2015):
┌─────────────┐                     ┌─────────────┐
│ TCP Conn 1  │ GET /page.html      │             │ Stream 1: GET /page.html
│             │ (wait for response)  │  Single     │ Stream 3: GET /style.css
├─────────────┤                     │  TCP Conn   │ Stream 5: GET /app.js
│ TCP Conn 2  │ GET /style.css      │             │ Stream 7: GET /image.png
│             │ (wait for response)  │  Multiplexed│
├─────────────┤                     │  Streams    │ ← All interleaved on
│ TCP Conn 3  │ GET /app.js         │             │   one connection
│             │ (wait for response)  └─────────────┘
├─────────────┤
│ TCP Conn 4  │ GET /image.png      Problem: TCP packet loss blocks
│             │                     ALL streams (HOL blocking)
└─────────────┘
6 connections per host limit         HTTP/3 / QUIC (2022):
                                    ┌─────────────┐
                                    │             │ Stream 1: GET /page.html
                                    │  Single     │ Stream 3: GET /style.css
                                    │  UDP "Conn" │ Stream 5: GET /app.js ← lost
                                    │             │ Stream 7: GET /image.png
                                    │  Independent│
                                    │  Streams    │ Only stream 5 is blocked,
                                    │             │ others continue!
                                    └─────────────┘
```

**HTTP/1.1 problems:**
- Head-of-line blocking: one request per TCP connection at a time (pipelining exists but is rarely used — responses must be in order)
- Browsers open 6 TCP connections per host as a workaround → 6 handshakes, 6 slow starts
- Uncompressed headers: Cookie headers alone can be several KB, repeated on every request

**HTTP/2 improvements:**
- **Binary framing**: Messages split into frames, identified by stream ID
- **Multiplexing**: Multiple streams on one TCP connection — no head-of-line blocking at the HTTP layer
- **Header compression (HPACK)**: Shared header table, Huffman encoding — 85-88% reduction
- **Server push**: Server can proactively send resources before client requests them
- **Stream prioritization**: Client indicates which resources are most important

**HTTP/2's remaining problem — TCP head-of-line blocking:**
```
TCP byte stream (carrying HTTP/2 frames from streams 1, 3, 5):

│ S1 frame │ S3 frame │ S5 frame │ S1 frame │ S3 frame │
                        ▲
                   TCP packet lost!

TCP must retransmit and deliver in order.
ALL frames after the lost packet are delayed,
even though S1 and S3 frames are complete.
```

This is TCP's fundamental limitation: it guarantees in-order byte delivery. A single lost packet blocks everything behind it, even data belonging to independent HTTP/2 streams. On lossy networks (mobile, WiFi), this makes HTTP/2 sometimes *slower* than HTTP/1.1 (which uses separate TCP connections).

**HTTP/3 / QUIC solves this:**
- Built on **UDP**, not TCP — no kernel-level head-of-line blocking
- Each QUIC stream has **independent loss recovery** — a lost packet on stream 5 only blocks stream 5
- **TLS 1.3 integrated** into the handshake — connection setup in 1 RTT (vs 2-3 RTTs for TCP+TLS)
- **0-RTT resumption**: Previously connected clients can send data immediately on reconnection
- **Connection migration**: QUIC connections are identified by a Connection ID, not the IP+port 4-tuple. Switching from WiFi to cellular doesn't break the connection.

### gRPC: RPC over HTTP/2

gRPC is Google's RPC framework, built on HTTP/2. It's the dominant protocol for inter-service communication in microservices:

```
gRPC Architecture:

Client                                 Server
┌───────────────┐                     ┌───────────────┐
│ Client Stub   │                     │ Service Impl  │
│ (generated)   │                     │               │
├───────────────┤                     ├───────────────┤
│ gRPC Channel  │                     │ gRPC Server   │
├───────────────┤                     ├───────────────┤
│ HTTP/2 Stream │◄───────────────────►│ HTTP/2 Stream │
│               │   Binary Protobuf   │               │
└───────────────┘   over HTTP/2       └───────────────┘
```

**Why HTTP/2 for gRPC?**
- **Multiplexing**: Many concurrent RPCs on one TCP connection (no connection-per-request overhead)
- **Bidirectional streaming**: Both client and server can send multiple messages on one stream
- **Header compression**: Metadata (like distributed tracing headers) is efficiently compressed

**gRPC communication patterns:**

| Pattern | Description | Use Case |
|---------|------------|----------|
| Unary | One request, one response | Standard API calls |
| Server streaming | One request, stream of responses | Feed updates, log tailing |
| Client streaming | Stream of requests, one response | File upload, sensor data |
| Bidirectional streaming | Streams in both directions | Chat, real-time collaboration |

**gRPC Deadlines**: Every gRPC call has a deadline (timeout). The remaining deadline is propagated across service boundaries — if Service A calls B with a 5s deadline, and B calls C after 2s, C gets a 3s deadline. This prevents cascading timeouts where a slow downstream service ties up resources in every upstream service.

### WebSockets: Persistent Bidirectional Channels

WebSockets provide full-duplex communication over a single TCP connection — essential for real-time features:

```
HTTP Upgrade Handshake:

Client                                  Server
  │                                       │
  │── GET /chat HTTP/1.1 ───────────────>│
  │   Connection: Upgrade                 │
  │   Upgrade: websocket                  │
  │   Sec-WebSocket-Key: dGhlIHNhbX...    │
  │                                       │
  │<── HTTP/1.1 101 Switching Protocols ──│
  │    Upgrade: websocket                 │
  │    Sec-WebSocket-Accept: s3pPLM...    │
  │                                       │
  │◄════ WebSocket frames (binary) ══════►│
  │      Full-duplex, no HTTP overhead    │
  │                                       │
```

After the upgrade, the connection is no longer HTTP — it's a raw bidirectional byte stream with minimal framing overhead (2-14 bytes per frame vs 100+ bytes for HTTP headers).

**WebSocket challenges at scale:**
- **Connection affinity**: A WebSocket connection is stateful — the client must connect to the same backend server for the duration. Load balancers must support sticky sessions (by connection, not by request).
- **File descriptor limits**: Each WebSocket connection consumes a file descriptor. A server handling 100K connections needs `ulimit -n` set appropriately. See [[../01_operating_systems/03_concurrency/concurrency|OS — Concurrency]] for event loop models that handle this efficiently.
- **Reconnection handling**: Network glitches drop WebSocket connections. Clients must implement reconnection with exponential backoff. The server must handle the client re-establishing state after reconnection.
- **Horizontal scaling**: You can't round-robin WebSocket connections across multiple servers if they share state. Solutions: centralized state store (Redis Pub/Sub), or partition connections by room/channel.

## Production Reality

### TCP Tuning in Production

TCP defaults were designed for 1990s networks. Modern high-traffic servers need tuning:

**TIME_WAIT accumulation**: On a server handling thousands of short-lived connections per second (e.g., an HTTP server behind a load balancer), thousands of sockets accumulate in TIME_WAIT (60-120 seconds each). Each TIME_WAIT socket consumes memory and a slot in the connection table.

```
$ ss -s
TCP:   15230 (estab 1205, closed 12000, timewait 12000)
                                         ^^^^^^^^^^^^^^^^
                                         This is the problem
```

Mitigations:
- **`tcp_tw_reuse`**: Allow reusing TIME_WAIT sockets for new outbound connections (safe — includes timestamp checks)
- **Connection pooling**: Reuse connections instead of creating new ones (PgBouncer, HTTP/2 multiplexing)
- **Reduce MSL**: Lower `tcp_fin_timeout` (Linux default: 60s)
- **HTTP/2 or gRPC**: One long-lived connection with multiplexed streams eliminates TIME_WAIT churn

**Initial congestion window**: Linux defaults to `initcwnd=10` (10 segments ≈ 14.6 KB). Google's research showed increasing to 10 (from the original 3-4) improved page load times. For small HTTP responses (< 14KB), the entire response fits in the first flight — no slow start delay.

**TCP keepalive**: By default, TCP keepalive probes are sent after 2 hours of idle time. Most load balancers and NAT gateways have shorter idle timeouts (e.g., AWS NLB: 350 seconds). If your keepalive interval exceeds the NAT timeout, idle connections are silently dropped. Set `tcp_keepalive_time` to something shorter than your infrastructure's idle timeout (e.g., 60 seconds).

### gRPC in Production

**Connection management**: gRPC uses long-lived HTTP/2 connections. But L4 load balancers (like AWS NLB) route at the connection level, not the request level — a long-lived gRPC connection always goes to the same backend. This causes **load imbalance** when backends are added or removed.

Solutions:
- **Client-side load balancing**: gRPC clients discover backends via DNS or service discovery and rotate requests across multiple connections
- **L7 load balancing** (Envoy, Istio): Parse HTTP/2 frames and route individual RPCs to different backends
- **Periodic connection cycling**: Close and re-establish connections periodically to rebalance

**gRPC and health checking**: gRPC has a standard health checking protocol (`grpc.health.v1.Health`). Load balancers that understand gRPC can use this for health checks instead of TCP connect checks (which only verify the port is open, not that the service is functioning).

### WebSockets in Production: Figma, Notion, Slack

Real-time applications depend on WebSockets for low-latency bidirectional communication:

**Figma's multiplayer architecture**:
```
                         ┌──────────────────┐
                         │   WebSocket      │
  User A (Browser) ◄────►│   Server         │◄────► User B (Browser)
                         │   (per-document) │
                         │                  │
                         │  In-memory state │
                         │  (document ops)  │
                         └────────┬─────────┘
                                  │
                                  ▼
                         ┌──────────────────┐
                         │  Storage Service │
                         │  (checkpoint)    │
                         └──────────────────┘
```

Users editing the same Figma document connect via WebSockets to the same multiplayer server. The server holds the document's live state in memory, applies operations from each client, and broadcasts changes to all connected users. This is connection-affinity by design — all users on the same document must connect to the same server.

**Notion's approach**: Notion uses WebSockets for real-time updates but with a block-based document model. Each block (paragraph, heading, table, etc.) has its own version. Concurrent edits to different blocks don't conflict. Edits to the same block use operational transformation (OT) for conflict resolution.

**Slack's WebSocket infrastructure**: Slack maintains millions of concurrent WebSocket connections. They use a gateway service that terminates WebSocket connections and relays events via an internal message bus. The gateway is stateless (connection state is in a fast data store), allowing horizontal scaling.

> **Design exercise connections**: WebSocket architecture is central to [[../../part_4_design_practice/08_high_level_design/01_figma_multiplayer|Figma Multiplayer]] (document-level connection affinity), [[../../part_4_design_practice/08_high_level_design/02_notion_realtime_editor|Notion Editor]] (block-level real-time sync), and [[../../part_4_design_practice/08_high_level_design/09_realtime_voice_ai|Real-Time Voice AI]] (bidirectional audio streaming). The gateway-plus-message-bus pattern from Slack is a reusable architecture for any real-time system at scale.

### Real-Time Collaboration: CRDTs, OT, and Eg-walker

Real-time collaborative editing (Figma, Notion, Google Docs) requires resolving concurrent edits from multiple users. Three approaches have evolved:

**Operational Transformation (OT)** — used by Google Docs:
- A central server receives operations from all clients
- Server transforms operations to account for concurrent edits
- Requires a single serialization point (the server)
- Well-understood but complex transformation rules

**CRDTs (Conflict-free Replicated Data Types)** — used by some peer-to-peer systems:
- Data structures that can be merged without conflicts by mathematical design
- No central server needed — fully peer-to-peer
- High memory overhead: metadata grows with edit history
- Figma originally used CRDTs for canvas objects

**Eg-walker (Event Graph Walker)** — adopted by Figma (2024-2025) for text collaboration:

Figma's "Canvas, Meet Code" blog post (June 2025) reveals they moved beyond CRDTs for their code editing feature. They adopted Eg-walker, a 2024 algorithm that combines the best of OT and CRDTs:

```
Eg-walker Approach:

1. Represent edits as a Directed Acyclic Causal Graph:

   User A: insert 'H' ──► insert 'i'
                    ╲
                     ╲   (concurrent)
                      ╲
   User B:             insert '!'

2. On merge, temporarily build CRDT structures
   to resolve conflicts (like git rebase)

3. After merge, discard CRDT structures
   (saves memory — no permanent CRDT metadata)

Key insight: CRDTs are great for MERGING but expensive
to MAINTAIN. Eg-walker uses them transiently.
```

**Why Eg-walker over CRDTs:**
- CRDTs maintain metadata permanently — for a document with 100K edits, this metadata becomes substantial
- Eg-walker only builds CRDT structures during merge, then discards them — memory usage proportional to current document size, not edit history
- Works like "git rebase for text" — re-applies operations in causal order, resolving conflicts as they arise
- Directly relevant to [[../../part_4_design_practice/08_high_level_design/01_figma_multiplayer|Design Exercise: Figma Multiplayer]], [[../../part_4_design_practice/08_high_level_design/02_notion_realtime_editor|Notion Editor]], and [[../../part_4_design_practice/08_high_level_design/03_collaborative_code_editor|Collaborative Code Editor]]

### Figma's Multiplayer WAL: Crash Recovery for Real-Time Systems

Figma's "Making Multiplayer More Reliable" blog post describes a critical reliability improvement: adding a write-ahead log to their multiplayer service.

**The problem**: Figma's multiplayer servers hold document state in memory. Previously, they checkpointed this state to storage every 30-60 seconds. If a server crashed between checkpoints, up to 60 seconds of edits were lost.

```
Before WAL:

User edit → In-memory state ──(every 30-60s)──► Storage
                                   ▲
                              Server crash here
                              = up to 60s of lost edits

After WAL:

User edit → WAL (append-only, durable) → In-memory state ──► Storage
                    ▲
               Crash recovery: replay WAL to restore
               all edits since last checkpoint
```

**The pattern is identical to database WAL** — the same concept from [[../../part_1_foundations/01_operating_systems/04_persistence/persistence|OS — Persistence]] and [[../../part_1_foundations/03_databases/04_recovery/recovery|Databases — Recovery]]:

| Database WAL | Figma Multiplayer WAL |
|-------------|----------------------|
| Write SQL operations to WAL before modifying data pages | Write edit operations to WAL before applying to in-memory document state |
| On crash: replay WAL from last checkpoint | On crash: replay WAL from last storage checkpoint |
| Checkpoint = flush dirty pages to disk | Checkpoint = serialize document state to storage |
| WAL is append-only → fast, sequential writes | WAL is append-only → fast, durable |

This is a powerful cross-domain connection: the WAL pattern from databases solves the same durability problem in a real-time collaboration system.

### HTTP/3 and QUIC in Production

QUIC/HTTP/3 adoption is accelerating. As of 2025, approximately 30% of web traffic uses HTTP/3:

**Who uses it:**
- **Google**: All Google services (Search, YouTube, Gmail) serve QUIC traffic
- **Cloudflare**: Offers HTTP/3 by default on all plans
- **Meta**: Facebook and Instagram serve QUIC traffic
- **Akamai**: CDN supports QUIC for edge delivery

**Why QUIC matters for mobile:**
- Mobile networks have 2-5% packet loss (vs < 0.1% for wired). TCP head-of-line blocking is devastating at 5% loss — HTTP/2 performance collapses. QUIC's independent streams mean only affected streams are delayed.
- **Connection migration**: When a phone switches from WiFi to cellular, the IP address changes. TCP connections break (they're identified by the IP+port 4-tuple). QUIC connections survive because they're identified by a Connection ID carried in each packet.
- **0-RTT**: Returning clients can send data immediately on connection, using previously negotiated cryptographic parameters. Critical for mobile where every RTT is expensive (50-200ms on cellular).

> **Design exercise connection**: QUIC's mobile advantages (connection migration, 0-RTT, independent stream loss recovery) are directly relevant to any design exercise with mobile clients — especially [[../../part_4_design_practice/08_high_level_design/18_ride_matching|Ride Matching]] (drivers on cellular networks), [[../../part_4_design_practice/08_high_level_design/09_realtime_voice_ai|Real-Time Voice AI]] (low-latency mobile audio), and [[../../part_4_design_practice/08_high_level_design/05_notification_system|Notification System]] (reliable mobile push delivery).

## Complexity / Performance Summary

| Metric | Value | Notes |
|--------|-------|-------|
| TCP handshake | 1.5 RTT | 150ms cross-continent |
| TLS 1.3 handshake | +1 RTT | +100ms cross-continent |
| TLS 1.2 handshake | +2 RTT | +200ms cross-continent |
| QUIC handshake | 1 RTT (combined with TLS) | +100ms total |
| QUIC 0-RTT resumption | 0 RTT | Immediate data for returning clients |
| TCP initial window | 14.6 KB (10 segments) | Google's recommended default |
| TIME_WAIT duration | 60-120 seconds | 2×MSL |
| TCP keepalive default | 7200 seconds | Way too long for cloud — reduce to 60s |
| WebSocket frame overhead | 2-14 bytes | vs 100+ bytes for HTTP headers |
| gRPC protobuf overhead | ~5-10× smaller than JSON | Binary encoding + schema |
| HTTP/2 header compression | 85-88% reduction | HPACK shared table |

## Connections to Other Modules

- **[[../01_operating_systems/01_processes/processes|OS — Processes]]**: The connection model (process-per-connection, thread-per-connection, event loop) determines how many concurrent TCP connections a server can handle. PostgreSQL's process-per-connection model limits it to ~1000 connections; Nginx's event loop handles 100K+.
- **[[../01_operating_systems/03_concurrency/concurrency|OS — Concurrency]]**: epoll/kqueue are how event-loop-based servers (Nginx, Node.js, Redis) handle many TCP connections on a single thread. Understanding the event loop model is essential for reasoning about WebSocket server capacity.
- **[[../01_operating_systems/04_persistence/persistence|OS — Persistence]]**: Figma's multiplayer WAL uses the same write-ahead logging pattern as file system journaling and database recovery. The concept of "write to durable log before modifying state" is universal.
- **[[01_fundamentals/fundamentals|Fundamentals]]**: TCP/UDP run on top of IP. MTU limits affect TCP segment size (MSS = MTU - 40 bytes for IP+TCP headers). IP fragmentation interacts with TCP path MTU discovery.
- **[[03_application/application|Application]]**: HTTP, gRPC, and WebSocket are application protocols carried over TCP (or QUIC). The transport choice affects application behavior — HTTP/2 over TCP has HOL blocking; HTTP/3 over QUIC doesn't.
- **[[../../part_1_foundations/03_databases/databases|Databases]]**: TCP connection pooling (PgBouncer, ProxySQL) exists because TCP+TLS handshake cost is too high for per-query connections. Database replication uses TCP connections with tuned keepalive and window sizes.
- **[[../../part_1_foundations/03_databases/04_recovery/recovery|Databases — Recovery]]**: The WAL concept (Figma multiplayer WAL ↔ PostgreSQL WAL) is the same pattern applied in different domains.
- **[[../../part_1_foundations/04_distributed_systems/distributed_systems|Distributed Systems]]**: gRPC is the standard for inter-service RPC. Raft consensus messages travel over TCP — network partitions (TCP connection failures) trigger leader elections. QUIC's connection migration is relevant for mobile distributed system clients. **Critical nuance**: TCP provides reliable delivery between two endpoints, but in a distributed system you still need application-level acknowledgment. TCP guarantees the bytes reached the remote OS kernel's buffer — not that the application processed them. If the application crashes after TCP delivers the data but before it's committed, the message is lost. This is why Kafka, SQS, and every reliable message queue implement application-level acknowledgments on top of TCP. See [[../../part_1_foundations/04_distributed_systems/06_stream_processing/stream_processing|Stream Processing]] for exactly-once semantics built on at-least-once delivery.
- **[[../../part_4_design_practice/08_high_level_design/01_figma_multiplayer|Design: Figma Multiplayer]]**: Eg-walker, multiplayer WAL, and WebSocket infrastructure are directly applicable to this design exercise.
- **[[../../part_4_design_practice/08_high_level_design/02_notion_realtime_editor|Design: Notion Real-Time Editor]]**: WebSocket connection management, block-level OT, and the WAL pattern for crash recovery all apply.
- **[[../../part_4_design_practice/08_high_level_design/03_collaborative_code_editor|Design: Collaborative Code Editor]]**: Eg-walker for text collaboration, WebSocket infrastructure for cursor presence, and gRPC for language server protocol integration.
- **[[../../part_4_design_practice/08_high_level_design/09_realtime_voice_ai|Design: Real-Time Voice AI]]**: WebSocket streaming for bidirectional audio, QUIC for mobile connection resilience.
- **[[../../part_4_design_practice/08_high_level_design/07_llm_inference_platform|Design: LLM Inference Platform]]**: gRPC for model serving APIs, SSE for token streaming, HTTP/2 multiplexing for concurrent inference requests.

## Deep-Dive Questions

### 1. "Explain the difference between HTTP/1.1 keep-alive, HTTP/2 multiplexing, and HTTP/3 QUIC streams. Why wasn't HTTP/2 sufficient — what problem does QUIC solve that HTTP/2 can't?"

**A strong answer touches on:**
- HTTP/1.1 keep-alive reuses TCP connections but still processes one request at a time per connection (no true multiplexing). Browsers work around this by opening 6 connections per host.
- HTTP/2 multiplexes many logical streams over one TCP connection — solving HTTP-layer head-of-line blocking. But TCP sees all streams as one byte stream: a lost packet blocks ALL streams until retransmission completes.
- QUIC moves to UDP and implements streams at the transport level with independent loss recovery. A lost packet on stream 5 only blocks stream 5. On lossy networks (2-5% loss on mobile), this prevents the cascading delays that make HTTP/2 slower than HTTP/1.1.
- QUIC also integrates TLS 1.3 into its handshake (1 RTT total), supports 0-RTT resumption, and connection migration. These are impossible to fix in TCP because TCP is implemented in OS kernels — deploying TCP changes takes years. QUIC runs in user space over UDP, enabling rapid iteration.

### 2. "Your WebSocket-based real-time service needs to handle 1M concurrent connections. What are the bottlenecks at the network layer? How would you architect the infrastructure?"

**A strong answer touches on:**
- **File descriptors**: Each connection is an fd. Default `ulimit` is 1024. Need `ulimit -n 1048576` and `fs.file-max` sysctl tuning.
- **Memory**: Each TCP connection needs send/receive buffers (~8-32 KB). At 1M connections: 8-32 GB just for TCP buffers. Plus application-level state per connection.
- **epoll scalability**: Linux epoll scales well to millions of connections (O(1) per event), but you need to tune `somaxconn`, `netdev_max_backlog`, and connection tracking table sizes.
- **Load balancer**: AWS NLB supports millions of connections but routes at L4 (connection-level). You need connection affinity (sticky sessions by document/room ID) so related clients connect to the same backend.
- **Architecture**: Gateway tier (stateless WebSocket termination, 10-50 servers each handling 20K-100K connections) → message bus (Redis Pub/Sub or Kafka) → stateful service tier (holds document/room state). The gateway tier is horizontally scalable; the stateful tier is partitioned by room/document.
- **Reconnection**: At 1M connections, some percentage are always reconnecting (mobile clients, network switches). The system must handle reconnection storms gracefully — use exponential backoff with jitter on the client side.

### 3. "TCP's congestion control (slow start, AIMD) was designed for 1980s networks. How do modern variants (BBR, CUBIC) differ? Why did Google develop BBR and where is it deployed?"

**A strong answer touches on:**
- Classic TCP (Reno) and CUBIC are **loss-based**: they increase sending rate until they observe packet loss, then back off. This works well when loss = congestion. But modern networks have large buffers in routers — "bufferbloat." Loss-based algorithms fill these buffers before detecting congestion, adding seconds of latency (the buffer fills before packets are dropped).
- BBR is **model-based**: it estimates bottleneck bandwidth (the rate at which data exits the bottleneck link) and minimum RTT (the RTT when buffers are empty). It targets sending at exactly bottleneck bandwidth with minimal buffering — no buffer-filling, much lower latency.
- Google deployed BBR on YouTube and saw 4-14% throughput improvement and 33-53% less rebuffering. It's also used for Google's internal datacenter traffic and B4 WAN.
- BBR has fairness concerns: BBRv1 could be unfair to CUBIC flows sharing the same bottleneck. BBRv2 addresses this with better loss responsiveness.
- This connects to the BDP (Bandwidth-Delay Product) formula: on a 1 Gbps link with 100ms RTT, the ideal amount of data in flight is 12.5 MB. BBR tries to maintain exactly this amount.

### 4. "Figma's multiplayer service added a WAL for crash recovery. Explain the parallel between Figma's multiplayer WAL and a database WAL. What trade-offs does each make?"

**A strong answer touches on:**
- Both use the same pattern: write operations to an append-only durable log before modifying the primary state (in-memory document for Figma, data pages for PostgreSQL).
- Both periodically checkpoint (write current state to durable storage) so the WAL can be truncated — otherwise it grows without bound.
- Figma's WAL trades write latency for durability: every edit must be durably written before being acknowledged to the user. PostgreSQL makes the same trade-off with `synchronous_commit`.
- Key difference: PostgreSQL's WAL also supports replication (streaming WAL to replicas). Figma's multiplayer WAL is currently for crash recovery only, not replication — though the architecture could extend to it.
- The broader pattern: any in-memory system with durability requirements (Redis AOF, Kafka segment logs, Figma multiplayer) converges on WAL. This is why [[../../part_1_foundations/03_databases/04_recovery/recovery|Databases — Recovery]] is relevant far beyond databases.

### 5. "Explain Eg-walker and why Figma adopted it over CRDTs for their code editor. How does it relate to the CAP theorem and the consistency models in distributed systems?"

**A strong answer touches on:**
- CRDTs maintain permanent metadata for conflict resolution — every character in a CRDT text document has a unique ID and tombstones for deleted characters. For a document with 100K edits, this metadata becomes substantial (10-100× overhead).
- Eg-walker represents edits as a DAG (directed acyclic graph) of causal events. On merge, it temporarily constructs CRDT state just for the conflicting region, resolves conflicts, then discards the CRDT state. Memory usage is proportional to document size, not edit history.
- This is analogous to "git rebase" — replaying operations in order, resolving conflicts as they arise, rather than maintaining a permanent merge structure.
- CAP connection: Figma's architecture uses a central server (not peer-to-peer), so it's CP — the server serializes operations. Eg-walker is the conflict resolution algorithm, not a distributed consensus protocol. But it could support a more AP architecture (offline editing with later merge) because its merge operation is deterministic.
- This is directly relevant to the collaborative editor design exercises, where candidates must choose between OT, CRDTs, and hybrid approaches.

### 6. "Your gRPC-based microservice architecture experiences load imbalance: some backend instances handle 10× more traffic than others. What's happening and how do you fix it?"

**A strong answer touches on:**
- gRPC uses HTTP/2 with long-lived connections. If the load balancer routes at L4 (TCP connection level), all RPCs on a connection go to the same backend. When backends scale up, new instances get no traffic until new connections are created.
- Root cause: L4 load balancers (like AWS NLB) balance connections, not requests. A gRPC client creates one connection per backend — if there are 10 backends, each gets ~10% of connections. But if 2 backends restart, new connections may all go to the same replacement backend.
- Fix 1: **L7 load balancing** (Envoy proxy, Istio sidecar). Envoy understands HTTP/2 framing and routes individual RPCs (not connections) to backends. This is why Envoy/Istio is so popular for gRPC.
- Fix 2: **Client-side load balancing** with gRPC's built-in `round_robin` or `pick_first` policies. The gRPC client resolves backends via DNS and creates connections to all of them.
- Fix 3: **Periodic connection cycling**. Close and recreate connections every N minutes to redistribute across backends. gRPC supports `max_connection_age` on the server side for this.
- This connects to [[../../part_3_building_blocks/07_building_blocks/01_load_balancing|Building Blocks — Load Balancing]] for L4 vs L7 trade-offs.

### 7. "QUIC runs on UDP instead of TCP. Won't firewalls and middleboxes block it? How has this played out in practice?"

**A strong answer touches on:**
- Yes, some corporate firewalls and middleboxes block UDP/443 (QUIC's port). About 3-5% of clients can't use QUIC due to network restrictions.
- HTTP/3 implementations handle this with **fallback**: try QUIC first, fall back to TCP-based HTTP/2 or HTTP/1.1 if QUIC fails. The `Alt-Svc` HTTP header tells clients that QUIC is available.
- Middlebox ossification is the *reason* QUIC uses UDP. TCP has been so heavily inspected and modified by middleboxes that TCP protocol extensions (like TCP Fast Open) are often broken by middleboxes that don't understand them. By using UDP, QUIC encrypts its transport headers — middleboxes can't inspect or modify them, preventing ossification.
- In practice: Google reports ~90% of clients can use QUIC. Cloudflare reports similar numbers. For the 3-5% that can't, fallback works seamlessly. The benefits for the 95% outweigh the fallback cost.

## Recommended Reading

### Blog Posts and Articles
- **"How Figma's Multiplayer Technology Works" (Evan Wallace, 2019)** — The original architecture: WebSocket-based, CRDT for canvas objects, server as serialization point. Essential reading before the Figma design exercise.
- **"Making Multiplayer More Reliable" (Figma Engineering, 2023)** — Adding WAL to multiplayer for crash recovery. Beautifully illustrates how database durability patterns apply to real-time systems.
- **"Canvas, Meet Code: Building Figma's Code Layers" (Figma Engineering, 2025)** — Eg-walker adoption for text collaboration. Shows the cutting edge of collaborative editing algorithms.
- **"HTTP/3: the past, the present, and the future" (Cloudflare Blog)** — Clear explanation of the HTTP/1.1 → HTTP/2 → HTTP/3 evolution with performance data.
- **"BBR: Congestion-Based Congestion Control" (Cardwell et al., ACM Queue 2016)** — Google's BBR congestion control algorithm. Explains why loss-based congestion control fails on modern networks.
- **"Introduction to gRPC" (gRPC.io)** — Official overview of gRPC concepts, communication patterns, and streaming.

### Textbook References

| Topic | TCP/IP Illustrated | Computer Networking | Other |
|-------|-------------------|--------------------|----|
| TCP fundamentals | Ch. 12-14: TCP Connection, Data Flow | Ch. 3.5: Connection-Oriented Transport | — |
| TCP congestion control | Ch. 14: TCP Timeout & Retransmission | Ch. 3.7: Congestion Control | Jacobson 1988 paper |
| UDP | Ch. 10: UDP | Ch. 3.3: Connectionless Transport | — |
| Flow control | Ch. 15: TCP Data Flow | Ch. 3.5.5: Flow Control | — |
| HTTP/2 | — | Ch. 2.2.5: HTTP/2 | Grigorik, "High Perf Browser Networking" |
| HTTP/3 / QUIC | — | — | RFC 9000; Cloudflare blog |
| gRPC | — | — | grpc.io docs |
| WebSockets | — | — | RFC 6455; Grigorik Ch. 17 |
| CRDTs | — | — | Shapiro et al. 2011 |
| Eg-walker | — | — | Kleppmann et al. 2024 |

## Exercises

### 1. Reliable Transport (`exercises/reliable_transport.py`)

Build a reliable transport protocol on top of simulated UDP. Implement sequence numbers, acknowledgments, retransmission with adaptive timeout, and a sliding window. Measure throughput as a function of window size and simulated packet loss rate.

**System design connection**: This is what QUIC does on top of UDP — but QUIC adds independent stream management (no head-of-line blocking), TLS integration, and connection migration. Understanding reliable transport from the ground up helps you reason about message delivery guarantees in distributed systems: at-most-once (UDP), at-least-once (TCP retransmission), and exactly-once (application-level deduplication on top of at-least-once).
