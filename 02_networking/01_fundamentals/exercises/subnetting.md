# Exercise: IP Addressing and Subnetting

## Objective
Master IP address manipulation, subnet calculations, and CIDR notation.

## Exercise 1: Binary Conversion

Convert between decimal and binary representations.

### Decimal to Binary
| Decimal | Binary |
|---------|--------|
| 192 | |
| 168 | |
| 255 | |
| 127 | |
| 10 | |

### Binary to Decimal
| Binary | Decimal |
|--------|---------|
| 11001010 | |
| 00001111 | |
| 10101010 | |
| 11111110 | |

## Exercise 2: Subnet Mask to CIDR

Convert subnet masks to CIDR notation.

| Subnet Mask | CIDR |
|-------------|------|
| 255.255.255.0 | |
| 255.255.0.0 | |
| 255.255.255.128 | |
| 255.255.255.240 | |
| 255.255.252.0 | |
| 255.255.255.192 | |

## Exercise 3: CIDR to Subnet Mask

Convert CIDR notation to subnet masks.

| CIDR | Subnet Mask | Host Bits | Usable Hosts |
|------|-------------|-----------|--------------|
| /24 | | | |
| /16 | | | |
| /27 | | | |
| /30 | | | |
| /22 | | | |
| /25 | | | |

## Exercise 4: Network Address Calculation

Given an IP address and subnet mask, find the network address, broadcast address, and host range.

### Example
```
IP: 192.168.1.100/24

Subnet Mask: 255.255.255.0
Network:     192.168.1.0
Broadcast:   192.168.1.255
First Host:  192.168.1.1
Last Host:   192.168.1.254
Usable:      254 hosts
```

### Problems

**A. 10.0.50.100/8**
```
Network:     ________________
Broadcast:   ________________
First Host:  ________________
Last Host:   ________________
Usable:      ________________
```

**B. 172.16.45.200/16**
```
Network:     ________________
Broadcast:   ________________
First Host:  ________________
Last Host:   ________________
Usable:      ________________
```

**C. 192.168.10.75/26**
```
Network:     ________________
Broadcast:   ________________
First Host:  ________________
Last Host:   ________________
Usable:      ________________
```

**D. 10.100.200.50/22**
```
Network:     ________________
Broadcast:   ________________
First Host:  ________________
Last Host:   ________________
Usable:      ________________
```

## Exercise 5: Subnet Design

Design subnets to meet requirements.

### Scenario A
You have 192.168.1.0/24 and need to create 4 equal subnets.

1. What subnet mask do you need?
2. What is the CIDR notation for each subnet?
3. List all 4 subnets with their ranges.

### Scenario B
You have 10.0.0.0/16 and need subnets for:
- Engineering: 500 hosts
- Sales: 100 hosts
- HR: 25 hosts
- IT: 10 hosts

1. What's the minimum subnet size for each department?
2. Assign subnet addresses using VLSM (Variable Length Subnet Masking).
3. How much address space is wasted?

### Scenario C
A company has been allocated 203.0.113.0/24 by their ISP. They need:
- 1 subnet for servers (6 hosts max)
- 2 subnets for offices (30 hosts each)
- Point-to-point links requiring 2 hosts each (4 links)

Design an efficient addressing scheme.

## Exercise 6: Route Selection

Given this routing table:

| Destination | Gateway | Interface | Metric |
|-------------|---------|-----------|--------|
| 0.0.0.0/0 | 192.168.1.1 | eth0 | 100 |
| 10.0.0.0/8 | 192.168.1.254 | eth0 | 10 |
| 10.10.0.0/16 | 192.168.1.253 | eth0 | 10 |
| 10.10.10.0/24 | 192.168.1.252 | eth0 | 10 |
| 192.168.1.0/24 | 0.0.0.0 | eth0 | 0 |

Which gateway is used for packets to:

| Destination IP | Matching Route | Gateway |
|----------------|----------------|---------|
| 10.10.10.50 | | |
| 10.10.20.100 | | |
| 10.20.30.40 | | |
| 8.8.8.8 | | |
| 192.168.1.100 | | |

## Exercise 7: Supernetting (Route Aggregation)

Combine these routes into the minimum number of summarized routes.

### Set A
```
192.168.0.0/24
192.168.1.0/24
192.168.2.0/24
192.168.3.0/24
```

Can these be summarized? To what?

### Set B
```
10.0.0.0/24
10.0.1.0/24
10.0.2.0/24
10.0.3.0/24
10.0.4.0/24
10.0.5.0/24
10.0.6.0/24
10.0.7.0/24
```

What's the summary route?

### Set C
```
172.16.0.0/24
172.16.2.0/24
172.16.4.0/24
172.16.6.0/24
```

Can these be summarized to a single route? If not, why?

## Exercise 8: Practical Scenarios

### Scenario: Same Subnet?
Determine if these pairs of hosts are on the same subnet:

| Host A | Host B | Subnet Mask | Same Subnet? |
|--------|--------|-------------|--------------|
| 192.168.1.10 | 192.168.1.200 | /24 | |
| 192.168.1.10 | 192.168.2.10 | /24 | |
| 10.0.1.50 | 10.0.2.50 | /16 | |
| 10.0.1.50 | 10.0.2.50 | /24 | |
| 172.16.10.100 | 172.16.10.200 | /25 | |

### Scenario: Network Troubleshooting
Host 192.168.1.100/24 cannot reach 192.168.2.50/24. The default gateway is 192.168.1.1.

1. Are the hosts on the same subnet?
2. Does Host A need to use the gateway?
3. What would you check first?

## Solutions

<details>
<summary>Click to reveal solutions</summary>

### Exercise 1 Solutions

Decimal to Binary:
- 192 = 11000000
- 168 = 10101000
- 255 = 11111111
- 127 = 01111111
- 10 = 00001010

Binary to Decimal:
- 11001010 = 202
- 00001111 = 15
- 10101010 = 170
- 11111110 = 254

### Exercise 2 Solutions

| Subnet Mask | CIDR |
|-------------|------|
| 255.255.255.0 | /24 |
| 255.255.0.0 | /16 |
| 255.255.255.128 | /25 |
| 255.255.255.240 | /28 |
| 255.255.252.0 | /22 |
| 255.255.255.192 | /26 |

### Exercise 3 Solutions

| CIDR | Subnet Mask | Host Bits | Usable Hosts |
|------|-------------|-----------|--------------|
| /24 | 255.255.255.0 | 8 | 254 |
| /16 | 255.255.0.0 | 16 | 65534 |
| /27 | 255.255.255.224 | 5 | 30 |
| /30 | 255.255.255.252 | 2 | 2 |
| /22 | 255.255.252.0 | 10 | 1022 |
| /25 | 255.255.255.128 | 7 | 126 |

### Exercise 4 Solutions

**C. 192.168.10.75/26**
```
Network:     192.168.10.64
Broadcast:   192.168.10.127
First Host:  192.168.10.65
Last Host:   192.168.10.126
Usable:      62 hosts
```

**D. 10.100.200.50/22**
```
Network:     10.100.200.0
Broadcast:   10.100.203.255
First Host:  10.100.200.1
Last Host:   10.100.203.254
Usable:      1022 hosts
```

### Exercise 6 Solutions

| Destination IP | Matching Route | Gateway |
|----------------|----------------|---------|
| 10.10.10.50 | 10.10.10.0/24 | 192.168.1.252 |
| 10.10.20.100 | 10.10.0.0/16 | 192.168.1.253 |
| 10.20.30.40 | 10.0.0.0/8 | 192.168.1.254 |
| 8.8.8.8 | 0.0.0.0/0 | 192.168.1.1 |
| 192.168.1.100 | 192.168.1.0/24 | Direct (local) |

### Exercise 7 Solutions

Set A: 192.168.0.0/22 (covers .0, .1, .2, .3)
Set B: 10.0.0.0/21 (covers .0 through .7)
Set C: Cannot be summarized to single route (not contiguous)

</details>
