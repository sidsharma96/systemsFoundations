# Networking

This section covers computer networking from physical fundamentals through application-layer protocols. Understanding networking is essential for building distributed systems and debugging production issues.

## Learning Objectives

By completing this section, you will understand:

1. The TCP/IP protocol stack and how layers interact
2. How reliable communication is built on unreliable networks
3. TCP's mechanisms for reliability, flow control, and congestion control
4. Application-layer protocols (HTTP, DNS) and their design
5. Network debugging and analysis techniques

## Core Concepts

### The Protocol Stack

```
+------------------+  +------------------+
|   Application    |  |   Application    |
|    (HTTP, DNS)   |  |    (HTTP, DNS)   |
+--------+---------+  +--------+---------+
         |                     |
+--------v---------+  +--------v---------+
|    Transport     |  |    Transport     |
|   (TCP, UDP)     |  |   (TCP, UDP)     |
+--------+---------+  +--------+---------+
         |                     |
+--------v---------+  +--------v---------+
|     Network      |  |     Network      |
|      (IP)        |  |      (IP)        |
+--------+---------+  +--------+---------+
         |                     |
+--------v---------+  +--------v---------+
|   Data Link      |  |   Data Link      |
|   (Ethernet)     |  |   (Ethernet)     |
+--------+---------+  +--------+---------+
         |                     |
         +------> Network <----+
```

### Key Principles

1. **Layering**: Each layer provides services to the layer above
2. **Encapsulation**: Each layer adds its header to the payload
3. **End-to-End Principle**: Keep the network simple, intelligence at endpoints
4. **Best-Effort Delivery**: IP provides no guarantees; higher layers add reliability

## Section Structure

### [01. Fundamentals](./01_fundamentals/)
- Network architecture and layering
- IP addressing and subnetting
- Routing basics
- ARP and ICMP

### [02. Transport Layer](./02_transport/)
- UDP: Connectionless, unreliable, fast
- TCP: Connection-oriented, reliable
- Flow control and congestion control
- TCP state machine

### [03. Application Layer](./03_application/)
- DNS: Name resolution
- HTTP: The web protocol
- TLS/HTTPS: Secure communication
- Common patterns (load balancing, CDN)

## References

### Primary Texts
- **TCP/IP Illustrated, Volume 1** - Stevens, Fall
  - Definitive reference for protocol details
  - Chapter-by-chapter packet analysis

- **Computer Networking: A Top-Down Approach** - Kurose, Ross
  - Excellent conceptual explanations
  - Good for understanding the "why"

### Supplementary
- **High Performance Browser Networking** - Ilya Grigorik (free online)
- **Beej's Guide to Network Programming** (free online)
- RFCs for specific protocols

### Papers
- "Congestion Avoidance and Control" - Jacobson (1988)
- "The Design Philosophy of the DARPA Internet Protocols" - Clark (1988)
- "End-to-End Arguments in System Design" - Saltzer, Reed, Clark (1984)

## Exercises Overview

| Topic | Conceptual | Implementation |
|-------|------------|----------------|
| Fundamentals | IP addressing, routing | Packet parsing |
| Transport | TCP state analysis | Reliable transport |
| Application | HTTP analysis | Simple HTTP server |

## Time Estimate

- Reading: 15-20 hours
- Exercises: 10-15 hours
- Total: 3-4 weeks at 10 hours/week

## Prerequisites

- Basic understanding of binary and hexadecimal
- Familiarity with Unix command line
- Basic socket programming concepts helpful

## Tools

- **Wireshark**: Packet capture and analysis
- **tcpdump**: Command-line packet capture
- **netcat (nc)**: TCP/UDP testing
- **curl**: HTTP client
- **dig/nslookup**: DNS queries
- **traceroute**: Path analysis
