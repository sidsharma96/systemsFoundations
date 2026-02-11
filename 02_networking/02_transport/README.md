# Transport Layer

The transport layer provides end-to-end communication services. This section focuses on TCP and UDP, with deep coverage of TCP's reliability mechanisms.

## Learning Objectives

After completing this section, you will be able to:

1. Compare UDP and TCP and choose appropriately
2. Explain TCP's three-way handshake and connection termination
3. Understand TCP's reliability, flow control, and congestion control
4. Analyze TCP state transitions
5. Explain how TCP achieves reliable delivery over unreliable IP

## Key Concepts

### UDP (User Datagram Protocol)

Simple, connectionless protocol with minimal overhead.

```
UDP Header (8 bytes):
 0      7 8     15 16    23 24    31
+--------+--------+--------+--------+
|   Source Port   |   Dest Port     |
+--------+--------+--------+--------+
|    Length       |   Checksum      |
+--------+--------+--------+--------+
```

**Characteristics**:
- Connectionless: No handshake
- Unreliable: No acknowledgments, no retransmission
- No ordering: Datagrams may arrive out of order
- No flow/congestion control
- Low latency, low overhead

**Use cases**: DNS, video streaming, gaming, VoIP

### TCP (Transmission Control Protocol)

Connection-oriented, reliable byte stream protocol.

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
|  Data |           |U|A|P|R|S|F|                               |
| Offset| Reserved  |R|C|S|S|Y|I|            Window             |
|       |           |G|K|H|T|N|N|                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|           Checksum            |         Urgent Pointer        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                    Options (if any)                           |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```

### Three-Way Handshake

```
Client                           Server
  |                                |
  |------ SYN (seq=x) ------------>|
  |                                |
  |<---- SYN-ACK (seq=y, ack=x+1) -|
  |                                |
  |------ ACK (seq=x+1, ack=y+1) ->|
  |                                |
Connection Established
```

**Why three messages?**
1. SYN: Client indicates it wants to connect
2. SYN-ACK: Server acknowledges and sends its sequence number
3. ACK: Client acknowledges server's sequence number

### Connection Termination (Four-Way)

```
Client                           Server
  |                                |
  |------ FIN ------------------->|
  |                                |
  |<----- ACK --------------------|
  |                                |
  |<----- FIN --------------------|
  |                                |
  |------ ACK ------------------->|
  |                                |
Connection Closed
```

Note: May see FIN-ACK combined (three-way close).

### TCP State Machine

```
                              +-----------+
                              |  CLOSED   |
                              +-----+-----+
                                    |
                 +------------------+------------------+
                 |                                     |
           active open                            passive open
            send SYN                               (listen)
                 |                                     |
                 v                                     v
           +-----------+                        +-----------+
           | SYN_SENT  |                        |  LISTEN   |
           +-----+-----+                        +-----+-----+
                 |                                    |
            recv SYN-ACK                          recv SYN
             send ACK                            send SYN-ACK
                 |                                    |
                 v                                    v
           +-----------+                        +-----------+
           |ESTABLISHED|<---------------------->| SYN_RCVD  |
           +-----------+     recv ACK           +-----------+
                 |
            ... data transfer ...
                 |
           +-----+-----+
           |           |
      close/send FIN   recv FIN/send ACK
           |           |
           v           v
     +-----------+ +-----------+
     | FIN_WAIT_1| | CLOSE_WAIT|
     +-----+-----+ +-----+-----+
           |           |
      recv ACK     close/send FIN
           |           |
           v           v
     +-----------+ +-----------+
     | FIN_WAIT_2| | LAST_ACK  |
     +-----+-----+ +-----+-----+
           |           |
      recv FIN     recv ACK
      send ACK         |
           |           v
           |     +-----------+
           +---->|  CLOSED   |
           |     +-----------+
           v
     +-----------+
     | TIME_WAIT |---(2*MSL timeout)---> CLOSED
     +-----------+
```

### Reliability Mechanisms

**Sequence Numbers**: Number each byte, detect missing/duplicate data
**Acknowledgments**: Receiver tells sender what it has received
**Retransmission**: Sender retransmits unacknowledged data
**Checksums**: Detect corrupted data

### Flow Control

Prevents sender from overwhelming receiver.

**Sliding Window**: Receiver advertises available buffer space (rwnd)

```
Sender's View:
|----sent and acked----|---sent not acked---|---can send---|---cannot send---|
                       ^                     ^              ^
                   send_una              send_nxt    send_una + rwnd
```

### Congestion Control

Prevents sender from overwhelming network.

**Congestion Window (cwnd)**: Sender's estimate of safe sending rate

**Algorithms**:
1. **Slow Start**: Double cwnd every RTT until threshold
2. **Congestion Avoidance**: Increase cwnd by 1 MSS per RTT
3. **Fast Retransmit**: 3 duplicate ACKs trigger retransmission
4. **Fast Recovery**: Don't go back to slow start after fast retransmit

```
cwnd
 ^
 |         /\
 |        /  \
 |       /    \  congestion (3 dup ACKs)
 |      /      \
 |     /        +----+
 |    /               \    threshold halved
 |   /                 \
 |  / slow start        \ congestion avoidance
 | /                     \
 +--------------------------> time
```

### Key Formulas

**Bandwidth-Delay Product**: BDP = Bandwidth * RTT
- Maximum data "in flight" for full utilization

**Effective Window**: min(rwnd, cwnd)
- Actual amount sender can have outstanding

**Throughput**: ~= Window Size / RTT

## References

- TCP/IP Illustrated, Volume 1: Chapters 12-24
- Computer Networking: A Top-Down Approach: Chapter 3
- RFC 793 (TCP), RFC 5681 (Congestion Control)
- "Congestion Avoidance and Control" - Jacobson (1988)

## Exercises

1. **[tcp_state_analysis.md](./exercises/tcp_state_analysis.md)**: Analyze TCP connections
2. **[tcp_deep_dive.md](./exercises/tcp_deep_dive.md)**: Advanced TCP topics from TCP/IP Illustrated
   - Congestion control algorithms (Tahoe, Reno, Cubic, BBR)
   - Silly window syndrome and Nagle's algorithm
   - Delayed ACKs and TIME_WAIT
   - RTT estimation (Jacobson's algorithm)
   - TCP Fast Open
3. **[reliable_transport.py](./exercises/reliable_transport.py)**: Build reliable transport on UDP

## Key Insights

1. **Reliability is layered**: IP is unreliable; TCP adds reliability on top
2. **ACKs are cumulative**: ACK n means "received all bytes up to n-1"
3. **Flow and congestion control are different**: Flow protects receiver, congestion protects network
4. **TIME_WAIT is important**: Ensures old packets don't confuse new connections
5. **Congestion is a shared resource problem**: TCP tries to be fair
