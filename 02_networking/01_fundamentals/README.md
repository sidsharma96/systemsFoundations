# Networking Fundamentals

This section covers the foundational concepts of computer networking, including the protocol stack, IP addressing, and basic routing.

## Learning Objectives

After completing this section, you will be able to:

1. Explain the purpose of each layer in the TCP/IP stack
2. Perform IP address and subnet calculations
3. Understand how routing tables work
4. Explain ARP, ICMP, and their roles
5. Use network debugging tools effectively

## Key Concepts

### The Internet Protocol Stack

| Layer | Protocol | Unit | Key Functions |
|-------|----------|------|---------------|
| Application | HTTP, DNS, SMTP | Message | Application-specific logic |
| Transport | TCP, UDP | Segment/Datagram | End-to-end communication |
| Network | IP | Packet | Routing across networks |
| Link | Ethernet, WiFi | Frame | Node-to-node delivery |
| Physical | - | Bits | Physical transmission |

### IP Addressing

**IPv4 Address**: 32 bits, written as four octets (e.g., 192.168.1.1)

```
Address:  192.168.1.100
Binary:   11000000.10101000.00000001.01100100

Network vs Host:
With /24 (255.255.255.0):
  Network: 192.168.1.0
  Host:    .100
  Broadcast: 192.168.1.255
```

**CIDR Notation**: IP/prefix (e.g., 192.168.1.0/24)
- /24 means first 24 bits are network, remaining 8 bits are host
- 2^8 - 2 = 254 usable host addresses (excluding network and broadcast)

### Subnet Calculation

```
Given: 10.0.0.0/22

Network bits: 22
Host bits: 32 - 22 = 10
Addresses per subnet: 2^10 = 1024
Usable hosts: 1024 - 2 = 1022

Subnet mask: 255.255.252.0
  Binary: 11111111.11111111.11111100.00000000

Network range: 10.0.0.0 - 10.0.3.255
```

### Private IP Ranges (RFC 1918)

| Range | CIDR | # Addresses |
|-------|------|-------------|
| 10.0.0.0 - 10.255.255.255 | 10.0.0.0/8 | 16M |
| 172.16.0.0 - 172.31.255.255 | 172.16.0.0/12 | 1M |
| 192.168.0.0 - 192.168.255.255 | 192.168.0.0/16 | 65K |

### Routing

**Routing Table Entry**:
```
Destination     Gateway         Interface
0.0.0.0/0       192.168.1.1     eth0      (default route)
192.168.1.0/24  0.0.0.0         eth0      (directly connected)
10.0.0.0/8      192.168.1.254   eth0      (via gateway)
```

**Longest Prefix Match**: When multiple routes match, use the most specific (longest prefix).

### ARP (Address Resolution Protocol)

Maps IP addresses to MAC addresses on local network.

```
ARP Request (broadcast):
  "Who has 192.168.1.1? Tell 192.168.1.100"

ARP Reply (unicast):
  "192.168.1.1 is at aa:bb:cc:dd:ee:ff"
```

**ARP Cache**: Stores recent mappings to avoid repeated requests.

### ICMP (Internet Control Message Protocol)

Used for network diagnostics and error reporting.

| Type | Description | Example Use |
|------|-------------|-------------|
| 0 | Echo Reply | ping response |
| 3 | Destination Unreachable | Port closed, network unreachable |
| 8 | Echo Request | ping request |
| 11 | Time Exceeded | traceroute |

### Packet Encapsulation

```
Application Data
      |
      v
+------------------+
|   TCP Header     | <- Transport layer adds header
|------------------|
|   Application    |
|   Data           |
+------------------+
      |
      v
+------------------+
|   IP Header      | <- Network layer adds header
|------------------|
|   TCP Header     |
|------------------|
|   Application    |
|   Data           |
+------------------+
      |
      v
+------------------+
| Ethernet Header  | <- Link layer adds header and trailer
|------------------|
|   IP Header      |
|------------------|
|   TCP Header     |
|------------------|
|   Application    |
|   Data           |
|------------------|
| Ethernet Trailer |
+------------------+
```

### IP Header Format

```
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|Version|  IHL  |Type of Service|          Total Length         |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|         Identification        |Flags|      Fragment Offset    |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|  Time to Live |    Protocol   |         Header Checksum       |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                       Source Address                          |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                    Destination Address                        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```

## References

- TCP/IP Illustrated, Volume 1: Chapters 1-9
- Computer Networking: A Top-Down Approach: Chapters 1, 4
- RFC 791 (IP), RFC 826 (ARP), RFC 792 (ICMP)

## Exercises

1. **[subnetting.md](./exercises/subnetting.md)**: IP addressing and subnet calculations
2. **[packet_analysis.py](./exercises/packet_analysis.py)**: Parse and analyze IP packets

## Key Insights

1. **Layering enables modularity**: Each layer can be changed independently
2. **Addresses at each layer**: MAC (link), IP (network), Port (transport)
3. **Routing is hop-by-hop**: Each router makes independent forwarding decision
4. **Broadcast domains**: ARP works only on local network segment
5. **TTL prevents loops**: Packets are dropped if TTL reaches 0
