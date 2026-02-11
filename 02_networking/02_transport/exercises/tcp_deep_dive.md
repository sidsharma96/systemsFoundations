# Exercise: TCP Deep Dive (from TCP/IP Illustrated)

## Exercise 1: TCP Congestion Control Algorithms

### Background
TCP has evolved multiple congestion control algorithms over the years.

**TCP Tahoe** (Original):
- Slow Start: cwnd starts at 1 MSS, doubles every RTT
- Congestion Avoidance: After ssthresh, grow by 1 MSS per RTT
- On timeout: ssthresh = cwnd/2, cwnd = 1, restart slow start

**TCP Reno**:
- Adds Fast Retransmit: 3 duplicate ACKs trigger retransmit
- Adds Fast Recovery: After fast retransmit, cwnd = ssthresh + 3, stay in CA

**TCP Cubic** (Linux default):
- Uses cubic function instead of linear growth
- More aggressive window growth after recovery
- Better for high BDP networks

**BBR** (Bottleneck Bandwidth and RTT):
- Model-based, not loss-based
- Estimates bottleneck bandwidth and minimum RTT
- Better for lossy links (wireless)

### Task: Trace Through Congestion Control

Initial state: cwnd = 1 MSS, ssthresh = 64 MSS, MSS = 1KB

Trace cwnd evolution:

```
RTT 1: cwnd = ?  (slow start)
RTT 2: cwnd = ?
RTT 3: cwnd = ?
...
RTT 7: cwnd = ?  (assume reaches ssthresh here)
RTT 8: cwnd = ?  (congestion avoidance begins)
RTT 9: cwnd = ?
RTT 10: 3 duplicate ACKs received (fast retransmit)
       ssthresh = ?, cwnd = ?
RTT 11: cwnd = ?  (fast recovery)
```

---

## Exercise 2: Silly Window Syndrome

### Scenario
Receiver has 1KB buffer. Sender has lots of data.

```
Initial state:
  - Receiver buffer: empty (1024 bytes free)
  - Sender: has 10KB to send

Timeline:
1. Sender sends 1024 bytes
2. Receiver ACKs, window = 0 (buffer full)
3. Application reads 100 bytes
4. Receiver sends window update: window = 100
5. Sender sends 100 bytes
6. Receiver ACKs, window = 0
7. Application reads 50 bytes
8. ...
```

### Questions

1. What's wrong with this pattern?
2. How does the receiver prevent it? (Clark's solution)
3. How does the sender prevent it? (Nagle's algorithm)
4. When should Nagle's algorithm be disabled?

---

## Exercise 3: Delayed ACKs

### Background
TCP can delay ACKs to piggyback them on data or combine multiple ACKs.

**Rules** (typical):
- ACK at least every other segment
- ACK within 200ms (configurable)
- ACK immediately if out-of-order

### Scenario
```
Time    Sender                          Receiver
0ms     SEQ=0, 1000 bytes -->
50ms                        <-- ACK=1000 (delayed until...)
100ms   SEQ=1000, 1000 bytes -->
150ms                        <-- ACK=2000 (ack both)
200ms   SEQ=2000, 1000 bytes -->
```

### Questions

1. Why delay ACKs?
2. How does this interact with Nagle's algorithm? (Nagle + delayed ACK problem)
3. What is TCP_NODELAY?
4. What is TCP_QUICKACK?

---

## Exercise 4: TIME_WAIT Accumulation

### Scenario
A web server handles many short connections.

```
Server                              Client
  |<---- SYN --------------------|
  |----- SYN-ACK --------------->|
  |<---- ACK --------------------|
  |----- HTTP Response --------->|
  |----- FIN ------------------->|  (server closes first)
  |<---- FIN-ACK ----------------|
  |                              |
TIME_WAIT (2*MSL = 60s typically)
```

### Questions

1. Why does the server enter TIME_WAIT?
2. What problem does this cause with many connections?
3. What is `SO_REUSEADDR`? Does it help?
4. What is `SO_REUSEPORT`?
5. How do connection pools help?
6. Why is it better for clients to close first?

---

## Exercise 5: RTT Estimation

### Background
TCP must estimate RTT to set retransmission timeout (RTO).

**Jacobson's Algorithm**:
```
SRTT = (1 - α) * SRTT + α * RTT_sample
RTTVAR = (1 - β) * RTTVAR + β * |SRTT - RTT_sample|
RTO = SRTT + 4 * RTTVAR

Typical values: α = 1/8, β = 1/4
```

### Task
Initial: SRTT = 100ms, RTTVAR = 50ms

Measured RTT samples: 120ms, 80ms, 150ms, 90ms

Calculate SRTT, RTTVAR, and RTO after each sample.

---

## Exercise 6: TCP Fast Open (TFO)

### Background
Normal TCP: 1 RTT for handshake before data
TFO: Send data in SYN packet

```
Normal:
  SYN -->
  <-- SYN-ACK
  ACK + Data -->     (2 RTT total for first data)

TFO (first connection):
  SYN -->
  <-- SYN-ACK + Cookie
  ACK + Data -->     (still 2 RTT)

TFO (subsequent):
  SYN + Cookie + Data -->
  <-- SYN-ACK + Data  (1 RTT!)
  ACK -->
```

### Questions

1. Why can't we always send data in SYN?
2. What does the cookie protect against?
3. What are the limitations?

---

## Exercise 7: Analyzing Real TCP Traffic

### Task
Given this tcpdump output, answer the questions.

```
10:00:00.000000 IP client.45678 > server.80: Flags [S], seq 1000000, win 65535, options [mss 1460,sackOK,TS val 123 ecr 0,nop,wscale 7], length 0
10:00:00.010000 IP server.80 > client.45678: Flags [S.], seq 2000000, ack 1000001, win 28960, options [mss 1460,sackOK,TS val 456 ecr 123,nop,wscale 7], length 0
10:00:00.020000 IP client.45678 > server.80: Flags [.], ack 2000001, win 512, options [nop,nop,TS val 124 ecr 456], length 0
10:00:00.025000 IP client.45678 > server.80: Flags [P.], seq 1000001:1000501, ack 2000001, win 512, options [nop,nop,TS val 124 ecr 456], length 500
10:00:00.035000 IP server.80 > client.45678: Flags [.], ack 1000501, win 227, options [nop,nop,TS val 457 ecr 124], length 0
```

### Questions

1. What is the initial sequence number for each side?
2. What is the negotiated MSS?
3. What is the RTT estimate? (from timestamp echo)
4. What is the effective window size? (after scaling)
5. How many bytes were sent in the data segment?

---

## Exercise 8: Head-of-Line Blocking

### Scenario
TCP in-order delivery causes HOL blocking.

```
Sender sends: Packet 1, Packet 2, Packet 3
Packet 2 lost
Receiver has: Packet 1, _, Packet 3

Receiver must wait for Packet 2 retransmit
before delivering Packet 3 to application!
```

### Questions

1. How does this affect latency-sensitive applications?
2. How does QUIC (HTTP/3) solve this?
3. What is SCTP's approach?
4. When is HOL blocking acceptable?

---

## Solutions

### Exercise 1 Solution

```
RTT 1: cwnd = 1 MSS
RTT 2: cwnd = 2 MSS (slow start, double)
RTT 3: cwnd = 4 MSS
RTT 4: cwnd = 8 MSS
RTT 5: cwnd = 16 MSS
RTT 6: cwnd = 32 MSS
RTT 7: cwnd = 64 MSS (reaches ssthresh)
RTT 8: cwnd = 65 MSS (congestion avoidance: +1)
RTT 9: cwnd = 66 MSS
RTT 10: 3 dup ACKs
        ssthresh = 66/2 = 33 MSS
        cwnd = 33 + 3 = 36 MSS (fast recovery)
RTT 11: cwnd = 37 MSS (in congestion avoidance)
```

### Exercise 5 Solution

```
Initial: SRTT = 100ms, RTTVAR = 50ms, RTO = 100 + 4*50 = 300ms
α = 1/8 = 0.125, β = 1/4 = 0.25

Sample 1: RTT = 120ms
  SRTT = 0.875 * 100 + 0.125 * 120 = 102.5ms
  RTTVAR = 0.75 * 50 + 0.25 * |102.5-120| = 41.875ms
  RTO = 102.5 + 4 * 41.875 = 270ms

Sample 2: RTT = 80ms
  SRTT = 0.875 * 102.5 + 0.125 * 80 = 99.69ms
  RTTVAR = 0.75 * 41.875 + 0.25 * |99.69-80| = 36.33ms
  RTO = 99.69 + 4 * 36.33 = 245ms

...continue for other samples
```
