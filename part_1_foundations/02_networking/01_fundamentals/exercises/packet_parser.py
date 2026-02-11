"""
Packet Parser — Parse raw network packet bytes.

Given raw bytes representing an Ethernet frame, extract and validate headers
at each layer of the protocol stack:
  1. Ethernet header (14 bytes): destination MAC, source MAC, EtherType
  2. IP header (20+ bytes): version, header length, TTL, protocol, addresses
  3. TCP header (20+ bytes): source/destination port, sequence/ack numbers, flags
  4. Application payload: the HTTP or other application data carried by TCP

System design connection:
    This is what tcpdump, Wireshark, and every network monitoring tool does.
    Understanding packet structure helps you reason about MTU sizes, packet
    fragmentation, and why jumbo frames matter for inter-datacenter replication.
    When debugging production network issues, you're reading these exact header
    fields in packet captures. This exercise builds the same parsing logic used
    in DPI (deep packet inspection) firewalls and WAFs.

Run tests:
    pytest test_packet_parser.py -v
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field


@dataclass
class EthernetHeader:
    """Parsed Ethernet frame header.

    Attributes:
        dst_mac: Destination MAC address as "aa:bb:cc:dd:ee:ff" string.
        src_mac: Source MAC address as "aa:bb:cc:dd:ee:ff" string.
        ethertype: 16-bit EtherType field (e.g., 0x0800 for IPv4).
    """

    dst_mac: str
    src_mac: str
    ethertype: int


@dataclass
class IPHeader:
    """Parsed IPv4 header.

    Attributes:
        version: IP version (should be 4 for IPv4).
        ihl: Internet Header Length in 32-bit words (minimum 5 = 20 bytes).
        dscp: Differentiated Services Code Point (6 bits).
        ecn: Explicit Congestion Notification (2 bits).
        total_length: Total packet length in bytes (header + payload).
        identification: Unique packet identifier for fragmentation.
        flags: 3-bit flags field (bit 0: reserved, bit 1: DF, bit 2: MF).
        fragment_offset: Fragment offset in 8-byte units.
        ttl: Time to Live (decremented at each hop).
        protocol: Transport layer protocol (6=TCP, 17=UDP).
        checksum: Header checksum.
        src_ip: Source IP address as "a.b.c.d" string.
        dst_ip: Destination IP address as "a.b.c.d" string.
    """

    version: int
    ihl: int
    dscp: int
    ecn: int
    total_length: int
    identification: int
    flags: int
    fragment_offset: int
    ttl: int
    protocol: int
    checksum: int
    src_ip: str
    dst_ip: str


@dataclass
class TCPHeader:
    """Parsed TCP segment header.

    Attributes:
        src_port: Source port number (0-65535).
        dst_port: Destination port number (0-65535).
        seq_num: 32-bit sequence number.
        ack_num: 32-bit acknowledgment number.
        data_offset: Header length in 32-bit words (minimum 5 = 20 bytes).
        flags: TCP flags as a set of strings.
            Valid flags: {"FIN", "SYN", "RST", "PSH", "ACK", "URG"}.
        window_size: Receive window size in bytes.
        checksum: TCP checksum.
        urgent_pointer: Urgent pointer (valid only if URG flag set).
    """

    src_port: int
    dst_port: int
    seq_num: int
    ack_num: int
    data_offset: int
    flags: set[str]
    window_size: int
    checksum: int
    urgent_pointer: int


@dataclass
class ParsedPacket:
    """A fully parsed network packet with headers at each layer.

    Attributes:
        ethernet: The Ethernet header.
        ip: The IP header (None if EtherType is not IPv4).
        tcp: The TCP header (None if protocol is not TCP).
        payload: The application-layer payload bytes.
    """

    ethernet: EthernetHeader
    ip: IPHeader | None = None
    tcp: TCPHeader | None = None
    payload: bytes = b""


def format_mac(mac_bytes: bytes) -> str:
    """Convert 6 bytes to a MAC address string like 'aa:bb:cc:dd:ee:ff'.

    Args:
        mac_bytes: Exactly 6 bytes representing a MAC address.

    Returns:
        MAC address as a colon-separated hex string (lowercase).

    Raises:
        ValueError: If mac_bytes is not exactly 6 bytes.

    HINT: Use format specifiers to convert each byte to two-digit hex.
    Join with colons.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def format_ipv4(ip_bytes: bytes) -> str:
    """Convert 4 bytes to an IPv4 address string like '192.168.1.1'.

    Args:
        ip_bytes: Exactly 4 bytes representing an IPv4 address.

    Returns:
        IPv4 address as a dotted decimal string.

    Raises:
        ValueError: If ip_bytes is not exactly 4 bytes.

    HINT: Each byte is one octet of the IP address (0-255).
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def parse_ethernet(data: bytes) -> tuple[EthernetHeader, bytes]:
    """Parse an Ethernet frame header from raw bytes.

    The Ethernet header is 14 bytes:
      - Bytes 0-5:   Destination MAC address (6 bytes)
      - Bytes 6-11:  Source MAC address (6 bytes)
      - Bytes 12-13: EtherType (2 bytes, big-endian)

    Args:
        data: Raw bytes starting with an Ethernet header.

    Returns:
        A tuple of (EthernetHeader, remaining_bytes) where remaining_bytes
        is everything after the 14-byte Ethernet header.

    Raises:
        ValueError: If data is less than 14 bytes.

    HINT: Use struct.unpack_from with format '!6s6sH' to unpack the three
    fields in one call. The '!' means network byte order (big-endian).
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def parse_ip(data: bytes) -> tuple[IPHeader, bytes]:
    """Parse an IPv4 header from raw bytes.

    The IPv4 header is at least 20 bytes. The IHL field (lower 4 bits of
    byte 0) gives the header length in 32-bit words.

    Header layout (20 bytes minimum):
      Byte 0:     Version (upper 4 bits) | IHL (lower 4 bits)
      Byte 1:     DSCP (upper 6 bits) | ECN (lower 2 bits)
      Bytes 2-3:  Total Length (big-endian)
      Bytes 4-5:  Identification (big-endian)
      Bytes 6-7:  Flags (upper 3 bits) | Fragment Offset (lower 13 bits)
      Byte 8:     TTL
      Byte 9:     Protocol
      Bytes 10-11: Header Checksum (big-endian)
      Bytes 12-15: Source IP (4 bytes)
      Bytes 16-19: Destination IP (4 bytes)

    Args:
        data: Raw bytes starting with an IPv4 header.

    Returns:
        A tuple of (IPHeader, remaining_bytes) where remaining_bytes starts
        at the transport layer header (offset = IHL * 4 bytes).

    Raises:
        ValueError: If data is too short for the header or version is not 4.

    HINT: Extract version and IHL from byte 0 using bit shifting.
    Use struct.unpack_from('!BBHHHBBH4s4s', data) for the fixed fields.
    The IHL tells you where the header ends and payload begins.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def parse_tcp(data: bytes) -> tuple[TCPHeader, bytes]:
    """Parse a TCP segment header from raw bytes.

    The TCP header is at least 20 bytes. The Data Offset field (upper 4 bits
    of byte 12) gives the header length in 32-bit words.

    Header layout (20 bytes minimum):
      Bytes 0-1:   Source Port (big-endian)
      Bytes 2-3:   Destination Port (big-endian)
      Bytes 4-7:   Sequence Number (big-endian, unsigned)
      Bytes 8-11:  Acknowledgment Number (big-endian, unsigned)
      Byte 12:     Data Offset (upper 4 bits) | Reserved (lower 4 bits)
      Byte 13:     Flags: URG|ACK|PSH|RST|SYN|FIN (6 lower bits)
      Bytes 14-15: Window Size (big-endian)
      Bytes 16-17: Checksum (big-endian)
      Bytes 18-19: Urgent Pointer (big-endian)

    Args:
        data: Raw bytes starting with a TCP header.

    Returns:
        A tuple of (TCPHeader, payload_bytes) where payload_bytes is the
        TCP payload (offset = data_offset * 4 bytes).

    Raises:
        ValueError: If data is too short for the header.

    HINT: Parse flags byte by checking individual bits:
      bit 0 (0x01) = FIN, bit 1 (0x02) = SYN, bit 2 (0x04) = RST,
      bit 3 (0x08) = PSH, bit 4 (0x10) = ACK, bit 5 (0x20) = URG.
    Build a set of flag name strings for each set bit.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def parse_packet(data: bytes) -> ParsedPacket:
    """Parse a complete network packet from raw Ethernet frame bytes.

    Parses layer by layer:
      1. Ethernet header (always parsed)
      2. IP header (only if EtherType == 0x0800 for IPv4)
      3. TCP header (only if IP protocol == 6 for TCP)
      4. Remaining bytes become the application payload

    Args:
        data: Raw bytes of a complete Ethernet frame.

    Returns:
        A ParsedPacket with headers populated at each applicable layer.

    Raises:
        ValueError: If the frame is too short to contain an Ethernet header.

    HINT: Chain the parse functions. Each returns remaining bytes that feed
    into the next parser. Check EtherType and protocol before parsing
    the next layer — not all packets are IPv4/TCP.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def compute_ip_checksum(header_bytes: bytes) -> int:
    """Compute the IPv4 header checksum.

    The checksum algorithm:
      1. Treat the header as a sequence of 16-bit words (big-endian).
      2. Set the checksum field (bytes 10-11) to zero for computation.
      3. Sum all 16-bit words.
      4. Add any carry (bits above 16) back into the lower 16 bits.
      5. Take the one's complement (bitwise NOT, masked to 16 bits).

    Args:
        header_bytes: The complete IPv4 header bytes (20+ bytes).

    Returns:
        The computed checksum as a 16-bit unsigned integer.

    HINT: Use struct.unpack to read 16-bit words. Remember to zero out
    bytes 10-11 before computing. The result should match the checksum
    in the original header if the packet is not corrupted.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")


def validate_ip_checksum(header_bytes: bytes) -> bool:
    """Validate an IPv4 header's checksum.

    A valid header's checksum will compute to 0 when the checksum field
    is included in the computation (alternatively, compute the checksum
    with the field zeroed and compare to the stored value).

    Args:
        header_bytes: The complete IPv4 header bytes.

    Returns:
        True if the checksum is valid, False otherwise.

    HINT: Sum all 16-bit words (including the checksum field).
    Fold carries. If the result is 0xFFFF, the checksum is valid.
    """
    raise NotImplementedError("YOUR IMPLEMENTATION HERE")
