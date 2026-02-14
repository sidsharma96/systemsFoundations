# Networking Fundamentals

## What Is It?

Networking fundamentals are the answer to a deceptively simple question: how does data get from one machine to another? The Internet Protocol (IP) provides the addressing and routing substrate that everything else — TCP connections, HTTP requests, gRPC calls, WebSocket streams — is built on.

Understanding these fundamentals isn't just academic — they're the reason production systems break in specific ways. When your Kubernetes pod can't reach another pod, it's a CNI plugin issue. When a deployment causes a brief outage, it's DNS TTL caching. When AWS has a multi-hour outage affecting half the internet, it's a BGP route leak. When your inter-service latency doubles, it might be packets taking a longer path through an overlay network. These are all fundamentals problems.

## How It Works

### The Protocol Stack

Every network communication follows a layered architecture. Each layer provides services to the layer above and uses services from the layer below:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    subgraph "Protocol Stack"
        APP["Application Layer<br/>HTTP, DNS, gRPC, WebSocket<br/><i>What to send</i>"]
        TRANS["Transport Layer<br/>TCP, UDP, QUIC<br/><i>How to deliver reliably</i>"]
        NET["Network Layer<br/>IP, ICMP<br/><i>How to route across networks</i>"]
        LINK["Link Layer<br/>Ethernet, WiFi, ARP<br/><i>How to send on a single link</i>"]
        PHY["Physical Layer<br/>Copper, Fiber, Radio<br/><i>Bits on a wire</i>"]
    end

    APP --> TRANS --> NET --> LINK --> PHY
```

| Layer | Protocol | Data Unit | Key Functions |
|-------|----------|-----------|---------------|
| Application | HTTP, DNS, gRPC | Message | Application logic, serialization |
| Transport | TCP, UDP, QUIC | Segment / Datagram | Reliability, ordering, flow control |
| Network | IP, ICMP | Packet | Addressing, routing across networks |
| Link | Ethernet, WiFi | Frame | Node-to-node delivery on one link |
| Physical | — | Bits | Electrical/optical signal transmission |

### Packet Encapsulation

Each layer wraps the data from the layer above with its own header. This is **encapsulation** — the fundamental mechanism of layered networking:

```
Application Data: "GET /index.html HTTP/1.1\r\n..."
         │
         ▼
┌──────────────────────────────────┐
│ TCP Header (20B)                 │
│  src_port=49152, dst_port=80     │
│  seq=1000, ack=1, flags=ACK      │
│ ┌──────────────────────────────┐ │
│ │ Application Data             │ │
│ └──────────────────────────────┘ │
└──────────────────────────────────┘
         │
         ▼
┌──────────────────────────────────────┐
│ IP Header (20B)                      │
│  src=192.168.1.100, dst=93.184.216.34│
│  TTL=64, protocol=TCP                │
│ ┌──────────────────────────────────┐ │
│ │ TCP Header + Application Data    │ │
│ └──────────────────────────────────┘ │
└──────────────────────────────────────┘
         │
         ▼
┌──────────────────────────────────────────┐
│ Ethernet Header (14B)                    │
│  dst_mac=aa:bb:cc:dd:ee:ff               │
│  src_mac=11:22:33:44:55:66               │
│  ethertype=0x0800 (IPv4)                 │
│ ┌──────────────────────────────────────┐ │
│ │ IP Header + TCP Header + App Data    │ │
│ └──────────────────────────────────────┘ │
│ Ethernet Trailer (FCS, 4B)               │
└──────────────────────────────────────────┘
```

**Why encapsulation matters in practice**: MTU (Maximum Transmission Unit) limits the total frame size — typically 1500 bytes for Ethernet. If your IP packet exceeds MTU, it's fragmented (bad for performance) or dropped with ICMP "fragmentation needed" (if Don't Fragment is set). This is why jumbo frames (9000B MTU) are used in datacenter networks for inter-service replication — larger packets reduce per-packet overhead.

### IP Addressing

**IPv4**: 32 bits, written as four decimal octets. 4.3 billion possible addresses — exhausted globally.

```
Address:  192.168.1.100
Binary:   11000000.10101000.00000001.01100100
              │                        │
         Network Part              Host Part
         (determined by subnet mask)
```

**CIDR Notation**: `/prefix` specifies how many leading bits are the network portion.

```
10.0.0.0/24:
  Network bits: 24    (first 3 octets)
  Host bits:    8     (last octet)
  Addresses:    2^8 = 256
  Usable hosts: 254   (exclude network + broadcast)
  Range: 10.0.0.0 – 10.0.0.255

10.0.0.0/16:
  Network bits: 16    (first 2 octets)
  Host bits:    16    (last 2 octets)
  Addresses:    2^16 = 65,536
  Range: 10.0.0.0 – 10.0.255.255
```

**Private IP Ranges (RFC 1918)** — used inside every cloud VPC:

| Range | CIDR | Addresses | Typical Use |
|-------|------|-----------|-------------|
| 10.0.0.0 – 10.255.255.255 | 10.0.0.0/8 | 16.7M | AWS/GCP/Azure VPCs |
| 172.16.0.0 – 172.31.255.255 | 172.16.0.0/12 | 1M | Docker default bridge |
| 192.168.0.0 – 192.168.255.255 | 192.168.0.0/16 | 65K | Home networks |

### IP Header Format

```
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|Version|  IHL  |    DSCP   |ECN|         Total Length          |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|         Identification        |Flags|     Fragment Offset     |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|  Time to Live |    Protocol   |        Header Checksum        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                       Source Address                          |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                    Destination Address                        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```

Key fields for production debugging:
- **TTL** (Time to Live): Decremented at each hop. Reaches 0 → packet dropped. `traceroute` works by sending packets with increasing TTL values.
- **Protocol**: Identifies the transport layer (6 = TCP, 17 = UDP)
- **Flags**: DF (Don't Fragment) bit — if set and packet exceeds MTU, router sends ICMP "fragmentation needed" back

### Routing: How Packets Find Their Way

Routers forward packets hop-by-hop using routing tables. Each router makes an independent forwarding decision based on the destination IP:

```
Router's Routing Table:
Destination        Gateway          Interface    Metric
0.0.0.0/0          192.168.1.1      eth0         100    (default route)
10.0.0.0/8         10.0.0.1         eth1         10     (datacenter)
10.0.1.0/24        10.0.1.1         eth2         5      (specific subnet)
192.168.1.0/24     —                eth0         0      (directly connected)
```

**Longest Prefix Match**: When multiple routes match, the most specific (longest prefix) wins. For destination `10.0.1.50`:
- Matches `0.0.0.0/0` (default, /0)
- Matches `10.0.0.0/8` (/8)
- Matches `10.0.1.0/24` (/24) ← **wins** (most specific)

This is the same algorithm used by cloud security groups, firewall rules, and API route matching.

### DNS: The Internet's Phone Book

DNS translates human-readable names to IP addresses. It's a distributed, hierarchical database:

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'darkMode': true, 'background': '#2e3440', 'primaryColor': '#3b4252', 'primaryTextColor': '#eceff4', 'primaryBorderColor': '#81a1c1', 'lineColor': '#88c0d0', 'secondaryColor': '#434c5e', 'tertiaryColor': '#2e3440', 'nodeTextColor': '#eceff4', 'edgeLabelBackground': '#3b4252', 'clusterBkg': '#2e3440', 'clusterBorder': '#4c566a', 'titleColor': '#d8dee9', 'textColor': '#d8dee9'}}}%%
graph TB
    ROOT["Root DNS Servers (.)"]
    COM["TLD: .com"]
    ORG["TLD: .org"]
    EXAMPLE["example.com NS"]
    GOOGLE["google.com NS"]
    WWW["www.example.com<br/>A: 93.184.216.34"]

    ROOT --> COM
    ROOT --> ORG
    COM --> EXAMPLE
    COM --> GOOGLE
    EXAMPLE --> WWW
```

**Resolution process** (iterative):

```
User types "www.example.com" in browser

1. Browser cache → miss
2. OS resolver cache → miss
3. Recursive resolver (e.g., 8.8.8.8 or ISP resolver)
   │
   ├── Ask root server: "Where is .com?"
   │   └── Root: "Ask a]b].gtld-servers.net"
   │
   ├── Ask .com TLD: "Where is example.com?"
   │   └── TLD: "Ask ns1.example.com (93.184.216.100)"
   │
   └── Ask example.com NS: "What is www.example.com?"
       └── NS: "A record: 93.184.216.34, TTL=3600"

4. Resolver caches result for 3600 seconds
5. Returns 93.184.216.34 to browser
```

**DNS Record Types**:

| Type | Purpose | Example |
|------|---------|---------|
| A | IPv4 address | `example.com → 93.184.216.34` |
| AAAA | IPv6 address | `example.com → 2606:2800:220:1:...` |
| CNAME | Alias (canonical name) | `www.example.com → example.com` |
| NS | Authoritative name server | `example.com → ns1.example.com` |
| MX | Mail server | `example.com → mail.example.com` |
| SRV | Service location (port + host) | `_grpc._tcp.api.example.com` |
| TXT | Arbitrary text | SPF, DKIM, domain verification |

### ARP: Mapping IP to MAC

ARP (Address Resolution Protocol) maps IP addresses to MAC addresses on a local network segment. IP routing gets a packet to the right network — ARP gets it to the right machine on that network.

```
Host A (10.0.0.5) wants to send to Host B (10.0.0.10):

1. A checks ARP cache for 10.0.0.10 → miss
2. A broadcasts: "Who has 10.0.0.10? Tell 10.0.0.5"
   (sent to MAC ff:ff:ff:ff:ff:ff — all hosts on segment)
3. B replies: "10.0.0.10 is at aa:bb:cc:dd:ee:ff"
4. A caches the mapping, sends the frame to aa:bb:cc:dd:ee:ff
```

**If the destination is on a different network**: A sends the frame to the gateway router's MAC address (resolved via ARP). The router then forwards the IP packet to the next hop.

## Production Reality

### Cloud Networking: VPCs, Security Groups, and Load Balancers

Every major cloud provider implements software-defined networking (SDN) that maps to the fundamentals above:

**VPCs (Virtual Private Clouds)** are isolated network segments using private IP ranges. A typical AWS VPC:

```
VPC: 10.0.0.0/16 (65,536 addresses)
├── Public Subnet: 10.0.1.0/24 (us-east-1a)
│   ├── ALB (Application Load Balancer)
│   └── NAT Gateway → Internet Gateway
├── Private Subnet: 10.0.2.0/24 (us-east-1a)
│   ├── App Server (10.0.2.15)
│   └── App Server (10.0.2.16)
├── Private Subnet: 10.0.3.0/24 (us-east-1b)
│   ├── App Server (10.0.3.15)
│   └── App Server (10.0.3.16)
└── Private Subnet: 10.0.4.0/24 (us-east-1a)
    └── RDS Database (10.0.4.10)
```

**Security Groups** are stateful firewall rules applied at the network interface level — they're essentially per-instance routing rules that use longest-prefix-match logic on port/protocol/source.

**NAT (Network Address Translation)**: Since private IPs aren't routable on the public internet, NAT gateways translate private IPs to public IPs for outbound traffic. This is why every cloud instance has both a private IP (used for internal communication) and optionally a public IP (via NAT/elastic IP). NAT breaks direct peer-to-peer connectivity — relevant for WebRTC, game servers, and any protocol requiring inbound connections.

### DNS in Production

DNS is deceptively simple in textbooks and nightmarish in production:

**DNS-based load balancing**: Return multiple A records and let clients pick one (round-robin). Route 53 (AWS), Cloud DNS (GCP), and Cloudflare all offer weighted, latency-based, and geolocation-based DNS routing. But DNS load balancing has a fundamental problem: **you can't remove a server instantly** because clients cache DNS responses for the TTL duration.

**TTL headaches during deployments**: You're migrating from old servers to new ones. You update DNS to point to new IPs. But clients, recursive resolvers, and CDN edges have cached the old IPs. With a 3600s (1 hour) TTL, it takes up to an hour for all clients to see the change. The fix: lower TTL to 60s *before* the migration, wait for the old TTL to expire, then make the change. After migration, raise TTL back.

```
Migration timeline:
T-1h:   Lower TTL from 3600s to 60s
T-0:    (wait for old TTL to expire everywhere)
T+1h:   Update DNS records to new IPs
T+1h1m: 95%+ of traffic hits new IPs
T+2h:   Raise TTL back to 3600s
```

**DNS caching layers** — a single DNS lookup passes through multiple caches, any of which might serve a stale answer:
1. Browser DNS cache (Chrome: `chrome://net-internals/#dns`)
2. OS resolver cache (`/etc/resolv.conf`, systemd-resolved)
3. Corporate DNS resolver / ISP resolver
4. Recursive resolver cache (Google 8.8.8.8, Cloudflare 1.1.1.1)

**Service discovery via DNS**: Kubernetes CoreDNS resolves service names to cluster IPs (`my-service.my-namespace.svc.cluster.local`). Consul provides DNS-based service discovery for non-Kubernetes environments. HashiCorp's Consul uses DNS SRV records to include port information alongside the IP address.

> **Design exercise connections**: DNS is foundational to [[../../part_4_design_practice/08_high_level_design/12_cdn_design|CDN Design]] (GeoDNS for geographic routing, anycast for PoP selection), [[../../part_4_design_practice/08_high_level_design/11_feature_flag_system|Feature Flag System]] (DNS-based service discovery for SDK configuration endpoints), and every design exercise involving multi-region deployment. TTL caching trade-offs affect failover speed in [[../../part_4_design_practice/08_high_level_design/17_payment_processing|Payment Processing]] (where delayed DNS failover means dropped transactions).

### IPv4 Exhaustion and NAT

The Internet ran out of IPv4 addresses (4.3 billion) in 2011. The practical consequences:

- **Every cloud instance** has a private IP (10.x.x.x) and communicates through NAT gateways for internet access
- **NAT breaks end-to-end connectivity** — a machine behind NAT can initiate connections outbound, but inbound connections require port forwarding or NAT traversal (STUN/TURN)
- **Carrier-grade NAT (CGNAT)**: ISPs share a single public IP among hundreds of customers. This breaks IP-based rate limiting and geolocation
- **IPv6 adoption** is slowly increasing (Google reports ~45% of traffic is IPv6) but most production systems still primarily use IPv4

### BGP and Internet Routing

BGP (Border Gateway Protocol) is how the internet's backbone works. Autonomous Systems (ASes) — large networks like ISPs, cloud providers, and enterprises — exchange routing information via BGP:

```
AS Layout (simplified):

┌─────────────────┐      ┌──────────────────┐
│  AS 16509       │      │  AS 15169        │
│  (Amazon/AWS)   │◄────►│  (Google)        │
│                 │ BGP  │                  │
└───────┬─────────┘      └────────┬─────────┘
        │                         │
        │ BGP                     │ BGP
        │                         │
┌───────▼─────────┐      ┌───────▼──────────┐
│  AS 3356        │◄────►│  AS 6939         │
│  (Lumen/L3)     │ BGP  │  (Hurricane Elec)│
│  Transit ISP    │      │  Transit ISP     │
└─────────────────┘      └──────────────────┘
```

**Why engineers should care about BGP**:

- **Cloud outages**: In 2021, Facebook's 6-hour outage was caused by a BGP configuration change that withdrew all their routes — the entire Facebook AS disappeared from the internet. Engineers couldn't even reach the datacenter to fix it because the door access system depended on the same network.
- **Route leaks**: In 2019, a small ISP in Pennsylvania accidentally announced BGP routes for Cloudflare's IP space through their network, causing a chunk of Cloudflare traffic to be misrouted through a path that couldn't handle the bandwidth.
- **Anycast routing**: Cloudflare, Google DNS (8.8.8.8), and CDNs use BGP anycast — the same IP address announced from multiple locations. BGP routes traffic to the nearest announcement. This is how CDNs achieve geographic load distribution without DNS-based routing.

### Container Networking: Docker and Kubernetes

Container networking maps directly to the fundamentals — it's IP routing, NAT, and bridging implemented in software:

**Docker networking**:

```
Host Machine
├── eth0 (192.168.1.100)  ← physical interface
├── docker0 (172.17.0.1)  ← virtual bridge (like a software switch)
│   ├── veth-abc ←──── Container A (172.17.0.2)
│   ├── veth-def ←──── Container B (172.17.0.3)
│   └── veth-ghi ←──── Container C (172.17.0.4)
│
│   Container-to-container: routed through docker0 bridge
│   Container-to-internet: NAT via iptables (172.17.0.x → 192.168.1.100)
```

Each container gets its own network namespace (isolated network stack, IP address, routing table) connected to the host via a **veth pair** — a virtual Ethernet cable with one end in the container and one end on the host's bridge.

**Kubernetes networking** (CNI model):

K8s has three networking requirements:
1. Every pod gets its own IP address
2. Pods on any node can communicate with pods on any other node without NAT
3. The IP a pod sees for itself is the same IP others see for it

```
Node A (10.0.1.0/24)                  Node B (10.0.2.0/24)
┌─────────────────────┐               ┌─────────────────────┐
│ Pod 1 (10.0.1.5)    │               │ Pod 3 (10.0.2.8)    │
│ Pod 2 (10.0.1.6)    │               │ Pod 4 (10.0.2.9)    │
│                     │               │                     │
│ cbr0 (bridge)       │               │ cbr0 (bridge)       │
│         │           │               │         │           │
└─────────┼───────────┘               └─────────┼───────────┘
          │                                     │
          └──────── Overlay Network ────────────┘
                   (VXLAN / IPinIP / WireGuard)
```

**CNI plugins** (Calico, Cilium, Flannel, Weave) implement cross-node pod communication differently:
- **Calico**: Uses BGP to distribute pod routes between nodes. No overlay — pure L3 routing. Lowest overhead.
- **Cilium**: Uses eBPF (extended Berkeley Packet Filter) for packet processing — faster than iptables. Also provides network policy enforcement and observability.
- **Flannel**: Simple overlay network (VXLAN). Each node gets a subnet, cross-node traffic is encapsulated.
- **Weave**: Mesh overlay with automatic peer discovery.

**Kubernetes Services**: A `ClusterIP` Service provides a stable virtual IP that load-balances across pod endpoints. Implemented via `kube-proxy` using iptables rules or IPVS (IP Virtual Server) — essentially a software L4 load balancer running on every node.

> **Design exercise connections**: Container networking underpins service-to-service communication in every microservice design exercise. Understanding CNI plugins, service discovery, and overlay network overhead is directly relevant to [[../../part_4_design_practice/08_high_level_design/10_distributed_task_queue|Distributed Task Queue]] (worker-to-coordinator communication), [[../../part_4_design_practice/08_high_level_design/14_log_aggregation|Log Aggregation]] (agent-to-collector networking on every node), and [[../../part_4_design_practice/08_high_level_design/07_llm_inference_platform|LLM Inference Platform]] (GPU node networking for model serving).

## Complexity / Performance Summary

| Operation | Typical Latency | Notes |
|-----------|----------------|-------|
| Same datacenter RTT | 0.5 ms | Within same AZ |
| Cross-AZ RTT (same region) | 1-2 ms | e.g., us-east-1a ↔ us-east-1b |
| Cross-region RTT | 50-150 ms | us-east-1 ↔ eu-west-1 |
| DNS lookup (cached) | < 1 ms | From local resolver cache |
| DNS lookup (uncached, full resolution) | 50-200 ms | Root → TLD → authoritative |
| ARP resolution | < 1 ms | Local broadcast + response |
| BGP convergence (after route change) | 30-90 seconds | Can cause minutes of unreachability |
| MTU (standard Ethernet) | 1500 bytes | Payload after headers: ~1460 bytes (TCP) |
| MTU (jumbo frames, datacenter) | 9000 bytes | Used for database replication, storage |
| Typical packet overhead | 54 bytes | Ethernet(14) + IP(20) + TCP(20) |

## Connections to Other Modules

- **[[../01_operating_systems/03_concurrency/concurrency|OS — Concurrency]]**: The event loop model (epoll/kqueue) used by Nginx and Node.js is how high-concurrency servers handle thousands of network connections on a single thread.
- **[[../01_operating_systems/04_persistence/persistence|OS — Persistence]]**: Network I/O uses the same file descriptor abstraction as disk I/O. `select()`, `poll()`, and `epoll()` work on both network sockets and files.
- **[[02_transport/transport|Transport]]**: IP provides the unreliable delivery that TCP builds reliability on top of. Understanding IP fragmentation and MTU helps debug TCP performance issues.
- **[[03_application/application|Application]]**: DNS resolution is the first step in every HTTP request. CDNs use anycast + GeoDNS — both routing-layer mechanisms.
- **[[../../part_1_foundations/03_databases/databases|Databases]]**: Database connection pooling exists because TCP connection setup (3-way handshake + TLS) is expensive. Replication traffic is ordinary network traffic affected by cross-region latency.
- **[[../../part_1_foundations/04_distributed_systems/distributed_systems|Distributed Systems]]**: Network partitions are the "P" in CAP. Understanding routing, BGP, and overlay networks helps you reason about partition scenarios. Kubernetes networking (CNI, Services) is distributed systems infrastructure.
- **[[../../part_2_modern_systems/06_observability_operations/observability_operations|Observability]]**: Network debugging (MTR, traceroute, tcpdump) is essential for diagnosing production connectivity issues. Understanding packet structure helps you read tcpdump/Wireshark captures.
- **[[../../part_4_design_practice/08_high_level_design/12_cdn_design|Design: CDN]]**: DNS-based routing (GeoDNS, anycast), BGP for PoP selection, and edge network architecture all build directly on the fundamentals from this module.
- **[[../../part_4_design_practice/08_high_level_design/10_distributed_task_queue|Design: Distributed Task Queue]]**: Container networking (CNI, K8s Services) determines how workers discover coordinators and communicate across nodes.

## Deep-Dive Questions

### 1. "Your service has pods in us-east-1 and eu-west-1. A user in London makes a request. Trace the network path: DNS resolution, routing, load balancing, to your pod. What adds latency at each hop?"

**A strong answer touches on:**
- DNS: GeoDNS or latency-based routing (Route 53) resolves to the eu-west-1 load balancer IP. If DNS is cached, this is instant; if not, 50-200ms for full resolution.
- TLS handshake: 1 RTT for TLS 1.3, adding ~10-20ms within the same region.
- Load balancer to pod: L7 ALB terminates TLS, selects a target pod based on routing rules. Within the same AZ, this adds < 1ms.
- Cross-region fallback: If eu-west-1 is down and DNS fails over to us-east-1, the London user now pays ~80ms RTT per round trip — the distance penalty is unavoidable (speed of light in fiber ≈ 200km/ms).
- Largest latency contributors: geographic distance (unavoidable), DNS resolution (cacheable), TLS handshake (amortized over connection), and application processing.

### 2. "Explain how Kubernetes pod-to-pod networking works. What is a CNI plugin? How does a packet get from Pod A to Pod B when they're on different nodes?"

**A strong answer touches on:**
- Each pod has its own network namespace with a unique IP. No NAT — pods communicate directly via IP addresses.
- CNI (Container Network Interface) plugins implement the network plumbing. Calico uses BGP to distribute routes (each node announces its pod subnet). Cilium uses eBPF for in-kernel packet processing.
- Cross-node packet flow: Pod A sends to Pod B's IP → packet exits Pod A's namespace via veth pair → hits the node's routing table → routed to Pod B's node (via overlay encapsulation or direct BGP route) → enters Pod B's namespace via veth pair.
- kube-proxy implements Services by installing iptables/IPVS rules on every node that DNAT the ClusterIP to a randomly selected backend pod IP.

### 3. "Your service experiences intermittent connection resets from one specific downstream service. What network-level debugging would you do? What tools would you use?"

**A strong answer touches on:**
- Start with `netstat`/`ss` to check connection state: are connections accumulating in `TIME_WAIT` or `CLOSE_WAIT`? `TIME_WAIT` buildup suggests connection churn; `CLOSE_WAIT` suggests the application isn't closing connections.
- Use `tcpdump` to capture traffic between the two services and look for RST packets. Are they from the server (connection rejected/aborted), from a load balancer (health check failure evicting a backend), or from a NAT gateway (connection timeout)?
- Check for iptables/security group changes, conntrack table overflow (a common cause of dropped connections on high-traffic NAT gateways), or MTU mismatch (packets being silently dropped because of path MTU issues).
- Use `mtr` or `traceroute` to check if the network path has changed. Network re-routing can cause brief connection drops.

### 4. "DNS-based load balancing is simple but has fundamental limitations. What are they? How do services like Cloudflare and AWS ELB solve them?"

**A strong answer touches on:**
- DNS TTL means you can't remove a server immediately — clients will continue sending traffic to decommissioned IPs until their cache expires.
- DNS responses don't account for server health or load — a dead server's IP can be returned to clients. Health-checked DNS (Route 53 health checks) mitigates this but reacts slowly (30-60 seconds).
- Client-side DNS caching is unpredictable — Java's default DNS TTL is 30 seconds, but some resolvers ignore TTL entirely.
- Solution: L4/L7 load balancers (ALB, NLB, HAProxy) use a single stable IP (or anycast IP) as the DNS target. Behind that IP, the LB performs real-time health checking and load distribution. DNS resolves to the LB, and the LB routes to healthy backends — decoupling DNS from individual server health.

### 5. "Explain BGP anycast. How does Cloudflare serve 300+ points of presence with the same IP address? What happens during a localized network failure?"

**A strong answer touches on:**
- Anycast: Cloudflare announces the same IP prefix (e.g., 1.1.1.0/24) from every PoP via BGP. Each router on the internet routes traffic to the "nearest" announcement (shortest AS path, lowest IGP cost).
- The "nearest" is determined by BGP path selection — not geographic distance. A BGP route via a Tier 1 ISP with a direct peering connection might be "closer" than a geographically nearer PoP with worse connectivity.
- During a PoP failure: Cloudflare withdraws the BGP announcement from the failed PoP. BGP reconverges (30-90 seconds) and traffic shifts to the next-nearest PoP. No DNS changes needed — the IP stays the same, routing changes.
- Downside: anycast doesn't work well for stateful connections (TCP) because route changes can shift traffic mid-connection. CDNs handle this with ECMP and connection-level affinity. QUIC's connection ID solves this more elegantly than TCP.

### 6. "A Kubernetes service using Calico CNI is experiencing packet loss between pods on different nodes. Walk through the layers you'd investigate."

**A strong answer touches on:**
- Start at the application level: are retries hiding intermittent failures? Check application logs and metrics.
- Check node-level networking: `ip route` on both nodes — are BGP routes for the peer's pod subnet present? Calico uses a BGP agent (BIRD) on each node. If BGP peering is down between nodes, cross-node pod routes are lost.
- Check the underlay: is there packet loss between the node IPs themselves? `ping`/`mtr` between nodes. Could be a physical switch issue, NIC driver bug, or cloud network throttling (some cloud instances have bandwidth limits that cause drops under load).
- Check for MTU issues: if Calico is using IPinIP encapsulation, the inner packet MTU must account for the encapsulation overhead. MTU mismatch causes silent drops of large packets (PMTUD can fail in some environments).
- Check conntrack table: on high-traffic nodes, the conntrack table (used by iptables for connection tracking) can fill up, causing new connections to be dropped. Look at `conntrack -C` vs `nf_conntrack_max`.

## Recommended Reading

### Blog Posts and Articles
- **"How DNS Works" (Julia Evans, 2022)** — Clear visual explanation of DNS resolution, record types, and caching. Excellent for building intuition.
- **"Life of a Packet in Kubernetes" (Google, 2017)** — Traces a packet through every K8s networking layer — pod, service, node, and external. The canonical reference for K8s networking.
- **"The Facebook Outage (October 2021)" (Cloudflare Blog)** — Deep technical analysis of how a BGP withdrawal took Facebook offline for 6 hours. Shows why BGP matters.
- **"Investigating Interdomain Routing Anomalies" (NANOG presentations)** — For those who want to understand how BGP route leaks cause outages.

### Textbook References

| Topic | TCP/IP Illustrated | Computer Networking | Other |
|-------|-------------------|--------------------|----|
| Protocol stack / layering | Ch. 1: Introduction | Ch. 1: Computer Networks and the Internet | — |
| IP addressing, CIDR | Ch. 2: Internet Address Architecture | Ch. 4.3: IPv4 Addressing | — |
| IP forwarding, routing | Ch. 5: Internet Protocol | Ch. 4.1-4.2: Network Layer | — |
| ARP | Ch. 4: ARP | Ch. 6.4: Link-Layer Addressing | — |
| DNS | Ch. 11: DNS | Ch. 2.4: DNS | — |
| BGP | — | Ch. 5.4: Routing Among ISPs: BGP | Halabi, "Internet Routing Architectures" |
| Container networking | — | — | "Kubernetes in Action" Ch. 11 (Lukša) |

## Exercises

### 1. Packet Parser (`exercises/packet_parser.py`)

Parse raw network packet bytes — Ethernet frames containing IP packets containing TCP segments carrying HTTP data. Given a byte sequence, extract and validate headers at each layer, and reconstruct the application payload.

**System design connection**: Understanding packet structure helps you reason about MTU sizes, packet fragmentation, and why jumbo frames matter for inter-datacenter replication. When you see a `tcpdump` capture in production debugging, you're reading these exact header fields. This is also the foundation for understanding DPI (deep packet inspection) used in firewalls, WAFs, and network monitoring tools.
