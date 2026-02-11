# Exercise: TCP State Analysis

## Objective
Understand TCP connection lifecycle, state transitions, and common issues.

## Exercise 1: Three-Way Handshake Trace

Given this packet capture:

```
1. 10:00:00.000  192.168.1.100:45678 -> 93.184.216.34:80
   Flags: SYN, Seq=1000, Win=65535

2. 10:00:00.050  93.184.216.34:80 -> 192.168.1.100:45678
   Flags: SYN,ACK, Seq=5000, Ack=1001, Win=65535

3. 10:00:00.051  192.168.1.100:45678 -> 93.184.216.34:80
   Flags: ACK, Seq=1001, Ack=5001, Win=65535
```

**Questions**:

1. What are the initial sequence numbers for each side?
   - Client ISN: ___
   - Server ISN: ___

2. Why is the ACK number in packet 2 equal to 1001?

3. After packet 3, what state is each end in?
   - Client: ___
   - Server: ___

4. If the client sends data next, what will be the sequence number?

## Exercise 2: Data Transfer Analysis

Continuing from Exercise 1:

```
4. 10:00:00.100  192.168.1.100:45678 -> 93.184.216.34:80
   Flags: PSH,ACK, Seq=1001, Ack=5001, Len=100

5. 10:00:00.150  93.184.216.34:80 -> 192.168.1.100:45678
   Flags: ACK, Seq=5001, Ack=1101, Win=65535

6. 10:00:00.200  93.184.216.34:80 -> 192.168.1.100:45678
   Flags: PSH,ACK, Seq=5001, Ack=1101, Len=500

7. 10:00:00.201  192.168.1.100:45678 -> 93.184.216.34:80
   Flags: ACK, Seq=1101, Ack=5501, Win=65535
```

**Questions**:

1. In packet 4, the client sends 100 bytes. After this:
   - Client's next seq will be: ___
   - Server should ACK: ___

2. In packet 5, server ACKs 1101. What does this mean?

3. In packet 6, server sends 500 bytes starting at seq 5001. After this:
   - Next expected seq from server: ___

4. Draw the sliding window state after packet 7.

## Exercise 3: Connection Termination

```
8. 10:00:01.000  192.168.1.100:45678 -> 93.184.216.34:80
   Flags: FIN,ACK, Seq=1101, Ack=5501

9. 10:00:01.050  93.184.216.34:80 -> 192.168.1.100:45678
   Flags: ACK, Seq=5501, Ack=1102

10. 10:00:01.100  93.184.216.34:80 -> 192.168.1.100:45678
    Flags: FIN,ACK, Seq=5501, Ack=1102

11. 10:00:01.101  192.168.1.100:45678 -> 93.184.216.34:80
    Flags: ACK, Seq=1102, Ack=5502
```

**Questions**:

1. After packet 8, what state is the client in?

2. After packet 9, what state is the server in?

3. After packet 11, what states are client and server in?

4. Why does the client enter TIME_WAIT instead of CLOSED?

5. How long does TIME_WAIT typically last? Why this duration?

## Exercise 4: Retransmission Scenario

```
Time    Sender                         Receiver
0ms     Send seq=1000, len=100    ->
50ms                                   <- ACK 1100
100ms   Send seq=1100, len=100    ->   (packet lost!)
150ms   (timeout waiting for ACK)
200ms   Send seq=1100, len=100    ->   (retransmit)
250ms                                  <- ACK 1200
```

**Questions**:

1. What is the RTO (Retransmission Timeout) in this example?

2. If the first packet's RTT was 50ms, how might the sender calculate RTO?

3. What if the ACK for the retransmission was also lost? What would happen?

4. How does exponential backoff affect the RTO?

## Exercise 5: Duplicate ACKs and Fast Retransmit

```
Time    Sender                         Receiver
0ms     Send seq=1000, len=100    ->
10ms    Send seq=1100, len=100    ->   (packet lost!)
20ms    Send seq=1200, len=100    ->
30ms    Send seq=1300, len=100    ->
40ms                                   <- ACK 1100 (for seq=1000)
50ms                                   <- ACK 1100 (dup ack 1, out of order)
60ms                                   <- ACK 1100 (dup ack 2, out of order)
70ms                                   <- ACK 1100 (dup ack 3!)
75ms    Send seq=1100, len=100    ->   (fast retransmit)
85ms                                   <- ACK 1400 (cumulative ACK)
```

**Questions**:

1. Why does the receiver keep sending ACK 1100?

2. Why is 3 duplicate ACKs the trigger for fast retransmit?

3. What does the ACK 1400 at time 85ms indicate?

4. How is fast retransmit better than waiting for timeout?

## Exercise 6: Flow Control

Receiver has a buffer size of 10,000 bytes.

```
Initial state:
- Receiver buffer: empty
- Advertised window (rwnd): 10000

Events:
1. Sender sends 5000 bytes
2. Receiver receives 5000 bytes (buffer now has 5000, rwnd = 5000)
3. Application reads 2000 bytes (buffer now has 3000, rwnd = 7000)
4. Sender sends 7000 bytes
5. Receiver receives 7000 bytes (buffer now has 10000, rwnd = 0)
6. Sender tries to send but window is 0!
```

**Questions**:

1. What happens when rwnd = 0?

2. How does the sender know when it can send again?

3. What is the "Zero Window Probe"?

4. What is "Silly Window Syndrome" and how is it prevented?

## Exercise 7: Congestion Control

Trace through TCP slow start and congestion avoidance:

```
Initial: cwnd = 1 MSS, ssthresh = 64 MSS
MSS = 1000 bytes

RTT 1: Send 1 MSS, receive ACK
       cwnd = 2 MSS (slow start: double)

RTT 2: Send 2 MSS, receive 2 ACKs
       cwnd = 4 MSS

RTT 3: Send 4 MSS, receive 4 ACKs
       cwnd = 8 MSS

... continue slow start ...

RTT 7: cwnd = 64 MSS, hit ssthresh!
       Switch to congestion avoidance

RTT 8: cwnd = 65 MSS (add 1 MSS)
RTT 9: cwnd = 66 MSS
...
RTT 20: cwnd = 77 MSS
        Packet loss detected (3 dup ACKs)!

After loss:
- ssthresh = cwnd/2 = 38 MSS
- cwnd = ssthresh + 3 = 41 MSS (fast recovery)
```

**Questions**:

1. Why does slow start grow exponentially while congestion avoidance grows linearly?

2. Why set ssthresh = cwnd/2 after loss?

3. In fast recovery, why start at ssthresh + 3?

4. What's the difference between loss detected by timeout vs 3 dup ACKs?

## Exercise 8: Troubleshooting Scenarios

### Scenario A: Connection Refused
```
Client sends SYN to 192.168.1.10:8080
Server responds with RST
```

What does this mean? List possible causes.

### Scenario B: Connection Timeout
```
Client sends SYN to 10.0.0.50:443
No response
Client retransmits SYN (3 times)
Connection times out
```

What could cause this? List diagnostic steps.

### Scenario C: Half-Open Connection
```
Client state: ESTABLISHED
Server state: CLOSED (crashed and restarted)
Client sends data
Server responds with RST
```

Explain what happened and why.

### Scenario D: Too Many TIME_WAIT
Server shows 50,000 connections in TIME_WAIT state.

What problems does this cause? How would you address it?

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1 Solutions

1. Client ISN: 1000, Server ISN: 5000
2. ACK = 1001 because it acknowledges byte 1000 (the SYN counts as 1 byte) and asks for byte 1001 next
3. Both are in ESTABLISHED state
4. Sequence number 1001

### Exercise 3 Solutions

1. Client: FIN_WAIT_1
2. Server: CLOSE_WAIT
3. Client: TIME_WAIT, Server: CLOSED
4. TIME_WAIT ensures:
   - Final ACK has time to reach server
   - Old packets don't confuse new connections on same port
5. 2*MSL (typically 60-120 seconds). MSL = Maximum Segment Lifetime

### Exercise 5 Solutions

1. Receiver sends ACK 1100 because it's still waiting for byte 1100; it got 1200, 1300, 1400 out of order but can't acknowledge them until 1100 arrives
2. 3 is a balance: 1-2 could be normal reordering; 3+ likely indicates loss
3. ACK 1400 means receiver got everything up to byte 1399 (including retransmitted 1100-1199 and buffered 1200-1399)
4. Fast retransmit reacts in ~3*RTT vs timeout which could be 200ms+

### Exercise 6 Solutions

1. Sender stops sending (zero window)
2. Receiver sends window update when space frees up
3. Sender periodically sends 1-byte probe to check if window opened
4. Silly Window Syndrome: inefficient tiny segments. Prevented by:
   - Receiver: Don't advertise small windows (wait until buffer half empty)
   - Sender: Nagle's algorithm (wait until can send full segment or no unacked data)

### Exercise 8 Solutions

**Scenario A**: RST means "no process listening on that port" or firewall rejection. Causes:
- Service not running
- Wrong port
- Firewall actively rejecting

**Scenario B**: No response means packets not reaching server or responses not returning. Check:
- Firewall rules
- Routing
- Server is up
- ARP resolution working

**Scenario D**: Solutions for too many TIME_WAIT:
- SO_REUSEADDR socket option
- Reduce TIME_WAIT duration (tcp_fin_timeout)
- Use connection pooling
- Consider HTTP keepalive

</details>
