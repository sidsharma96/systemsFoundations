"""
Tests for packet_parser.py — Packet Parser exercise.

These tests define the specification for the packet parser. They construct
raw packet bytes matching real protocol formats and verify that parsing
extracts correct header fields at each layer.

Run:
    pytest test_packet_parser.py -v
"""

from __future__ import annotations

import struct

import pytest

from packet_parser import (
    EthernetHeader,
    IPHeader,
    ParsedPacket,
    TCPHeader,
    compute_ip_checksum,
    format_ipv4,
    format_mac,
    parse_ethernet,
    parse_ip,
    parse_packet,
    parse_tcp,
    validate_ip_checksum,
)

# ---------------------------------------------------------------------------
# Helpers: build raw packet bytes for testing
# ---------------------------------------------------------------------------


def _mac_bytes(mac_str: str) -> bytes:
    """Convert 'aa:bb:cc:dd:ee:ff' to 6 bytes."""
    return bytes(int(x, 16) for x in mac_str.split(":"))


def _ip_bytes(ip_str: str) -> bytes:
    """Convert '192.168.1.1' to 4 bytes."""
    return bytes(int(x) for x in ip_str.split("."))


def _build_ip_header(
    src_ip: str = "192.168.1.100",
    dst_ip: str = "93.184.216.34",
    protocol: int = 6,
    ttl: int = 64,
    total_length: int | None = None,
    identification: int = 0x1234,
    flags: int = 0x02,  # DF
    fragment_offset: int = 0,
    payload_length: int = 0,
) -> bytes:
    """Build a valid IPv4 header with correct checksum."""
    version_ihl = (4 << 4) | 5  # version 4, IHL 5 (20 bytes)
    dscp_ecn = 0
    if total_length is None:
        total_length = 20 + payload_length
    flags_frag = (flags << 13) | fragment_offset

    # Build header with checksum = 0
    header = struct.pack(
        "!BBHHHBBH4s4s",
        version_ihl,
        dscp_ecn,
        total_length,
        identification,
        flags_frag,
        ttl,
        protocol,
        0,  # checksum placeholder
        _ip_bytes(src_ip),
        _ip_bytes(dst_ip),
    )

    # Compute checksum
    checksum = _compute_checksum(header)

    # Rebuild with correct checksum
    header = struct.pack(
        "!BBHHHBBH4s4s",
        version_ihl,
        dscp_ecn,
        total_length,
        identification,
        flags_frag,
        ttl,
        protocol,
        checksum,
        _ip_bytes(src_ip),
        _ip_bytes(dst_ip),
    )
    return header


def _compute_checksum(data: bytes) -> int:
    """Reference checksum implementation for test data construction."""
    if len(data) % 2 == 1:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        total += word
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def _build_tcp_header(
    src_port: int = 49152,
    dst_port: int = 80,
    seq_num: int = 1000,
    ack_num: int = 1,
    flags: int = 0x10,  # ACK
    window_size: int = 65535,
) -> bytes:
    """Build a TCP header (20 bytes, no options)."""
    data_offset_reserved = (5 << 4)  # 5 words = 20 bytes, reserved = 0
    return struct.pack(
        "!HHIIBBHHH",
        src_port,
        dst_port,
        seq_num,
        ack_num,
        data_offset_reserved,
        flags,
        window_size,
        0,  # checksum (not validated in this exercise)
        0,  # urgent pointer
    )


def _build_ethernet_frame(
    dst_mac: str = "ff:ff:ff:ff:ff:ff",
    src_mac: str = "aa:bb:cc:dd:ee:ff",
    ethertype: int = 0x0800,
    payload: bytes = b"",
) -> bytes:
    """Build an Ethernet frame header + payload."""
    return _mac_bytes(dst_mac) + _mac_bytes(src_mac) + struct.pack("!H", ethertype) + payload


def _build_full_packet(
    dst_mac: str = "ff:ff:ff:ff:ff:ff",
    src_mac: str = "aa:bb:cc:dd:ee:ff",
    src_ip: str = "192.168.1.100",
    dst_ip: str = "93.184.216.34",
    src_port: int = 49152,
    dst_port: int = 80,
    seq_num: int = 1000,
    ack_num: int = 1,
    tcp_flags: int = 0x18,  # PSH|ACK
    ttl: int = 64,
    app_payload: bytes = b"",
) -> bytes:
    """Build a complete Ethernet/IP/TCP packet with application payload."""
    tcp_header = _build_tcp_header(
        src_port=src_port,
        dst_port=dst_port,
        seq_num=seq_num,
        ack_num=ack_num,
        flags=tcp_flags,
    )
    ip_payload = tcp_header + app_payload
    ip_header = _build_ip_header(
        src_ip=src_ip,
        dst_ip=dst_ip,
        ttl=ttl,
        payload_length=len(ip_payload),
    )
    return _build_ethernet_frame(
        dst_mac=dst_mac,
        src_mac=src_mac,
        payload=ip_header + ip_payload,
    )


# ===========================================================================
# Tests
# ===========================================================================


class TestFormatMac:
    """Tests for MAC address formatting."""

    def test_standard_mac(self) -> None:
        mac = format_mac(b"\xaa\xbb\xcc\xdd\xee\xff")
        assert mac == "aa:bb:cc:dd:ee:ff"

    def test_broadcast_mac(self) -> None:
        mac = format_mac(b"\xff\xff\xff\xff\xff\xff")
        assert mac == "ff:ff:ff:ff:ff:ff"

    def test_zero_mac(self) -> None:
        mac = format_mac(b"\x00\x00\x00\x00\x00\x00")
        assert mac == "00:00:00:00:00:00"

    def test_leading_zeros_preserved(self) -> None:
        mac = format_mac(b"\x01\x02\x03\x04\x05\x06")
        assert mac == "01:02:03:04:05:06"

    def test_rejects_wrong_length(self) -> None:
        with pytest.raises(ValueError):
            format_mac(b"\xaa\xbb\xcc")


class TestFormatIPv4:
    """Tests for IPv4 address formatting."""

    def test_standard_ip(self) -> None:
        ip = format_ipv4(b"\xc0\xa8\x01\x64")  # 192.168.1.100
        assert ip == "192.168.1.100"

    def test_loopback(self) -> None:
        ip = format_ipv4(b"\x7f\x00\x00\x01")
        assert ip == "127.0.0.1"

    def test_all_zeros(self) -> None:
        ip = format_ipv4(b"\x00\x00\x00\x00")
        assert ip == "0.0.0.0"

    def test_all_ones(self) -> None:
        ip = format_ipv4(b"\xff\xff\xff\xff")
        assert ip == "255.255.255.255"

    def test_rejects_wrong_length(self) -> None:
        with pytest.raises(ValueError):
            format_ipv4(b"\xc0\xa8")


class TestParseEthernet:
    """Tests for Ethernet header parsing."""

    def test_basic_ipv4_frame(self) -> None:
        frame = _build_ethernet_frame(
            dst_mac="ff:ff:ff:ff:ff:ff",
            src_mac="aa:bb:cc:dd:ee:ff",
            ethertype=0x0800,
            payload=b"test payload",
        )
        header, remaining = parse_ethernet(frame)
        assert header.dst_mac == "ff:ff:ff:ff:ff:ff"
        assert header.src_mac == "aa:bb:cc:dd:ee:ff"
        assert header.ethertype == 0x0800
        assert remaining == b"test payload"

    def test_ipv6_ethertype(self) -> None:
        frame = _build_ethernet_frame(ethertype=0x86DD, payload=b"ipv6 data")
        header, remaining = parse_ethernet(frame)
        assert header.ethertype == 0x86DD
        assert remaining == b"ipv6 data"

    def test_arp_ethertype(self) -> None:
        frame = _build_ethernet_frame(ethertype=0x0806, payload=b"arp data")
        header, remaining = parse_ethernet(frame)
        assert header.ethertype == 0x0806

    def test_rejects_too_short(self) -> None:
        with pytest.raises(ValueError):
            parse_ethernet(b"\x00" * 13)  # needs 14 bytes

    def test_empty_payload(self) -> None:
        frame = _build_ethernet_frame(payload=b"")
        header, remaining = parse_ethernet(frame)
        assert remaining == b""


class TestParseIP:
    """Tests for IPv4 header parsing."""

    def test_basic_ip_header(self) -> None:
        ip_data = _build_ip_header(
            src_ip="10.0.0.1",
            dst_ip="10.0.0.2",
            protocol=6,
            ttl=128,
        )
        header, remaining = parse_ip(ip_data)
        assert header.version == 4
        assert header.ihl == 5
        assert header.src_ip == "10.0.0.1"
        assert header.dst_ip == "10.0.0.2"
        assert header.protocol == 6
        assert header.ttl == 128

    def test_ip_with_payload(self) -> None:
        payload = b"TCP header and data here"
        ip_data = _build_ip_header(payload_length=len(payload)) + payload
        header, remaining = parse_ip(ip_data)
        assert remaining == payload

    def test_udp_protocol(self) -> None:
        ip_data = _build_ip_header(protocol=17)
        header, _ = parse_ip(ip_data)
        assert header.protocol == 17

    def test_df_flag(self) -> None:
        ip_data = _build_ip_header(flags=0x02)  # DF set
        header, _ = parse_ip(ip_data)
        assert header.flags & 0x02  # DF bit is set

    def test_total_length(self) -> None:
        ip_data = _build_ip_header(total_length=60)
        header, _ = parse_ip(ip_data)
        assert header.total_length == 60

    def test_identification(self) -> None:
        ip_data = _build_ip_header(identification=0xABCD)
        header, _ = parse_ip(ip_data)
        assert header.identification == 0xABCD

    def test_rejects_too_short(self) -> None:
        with pytest.raises(ValueError):
            parse_ip(b"\x45" + b"\x00" * 18)  # needs 20 bytes

    def test_rejects_non_ipv4(self) -> None:
        bad_data = b"\x60" + b"\x00" * 19  # version 6
        with pytest.raises(ValueError):
            parse_ip(bad_data)


class TestParseTCP:
    """Tests for TCP header parsing."""

    def test_basic_tcp_header(self) -> None:
        tcp_data = _build_tcp_header(
            src_port=49152,
            dst_port=80,
            seq_num=1000,
            ack_num=2000,
            flags=0x10,  # ACK
        )
        header, payload = parse_tcp(tcp_data)
        assert header.src_port == 49152
        assert header.dst_port == 80
        assert header.seq_num == 1000
        assert header.ack_num == 2000
        assert "ACK" in header.flags
        assert header.data_offset == 5

    def test_syn_flag(self) -> None:
        tcp_data = _build_tcp_header(flags=0x02)  # SYN
        header, _ = parse_tcp(tcp_data)
        assert header.flags == {"SYN"}

    def test_syn_ack_flags(self) -> None:
        tcp_data = _build_tcp_header(flags=0x12)  # SYN|ACK
        header, _ = parse_tcp(tcp_data)
        assert header.flags == {"SYN", "ACK"}

    def test_fin_ack_flags(self) -> None:
        tcp_data = _build_tcp_header(flags=0x11)  # FIN|ACK
        header, _ = parse_tcp(tcp_data)
        assert header.flags == {"FIN", "ACK"}

    def test_psh_ack_flags(self) -> None:
        tcp_data = _build_tcp_header(flags=0x18)  # PSH|ACK
        header, _ = parse_tcp(tcp_data)
        assert header.flags == {"PSH", "ACK"}

    def test_rst_flag(self) -> None:
        tcp_data = _build_tcp_header(flags=0x04)  # RST
        header, _ = parse_tcp(tcp_data)
        assert header.flags == {"RST"}

    def test_all_flags(self) -> None:
        tcp_data = _build_tcp_header(flags=0x3F)  # All 6 flags
        header, _ = parse_tcp(tcp_data)
        assert header.flags == {"FIN", "SYN", "RST", "PSH", "ACK", "URG"}

    def test_tcp_with_payload(self) -> None:
        payload = b"GET / HTTP/1.1\r\n"
        tcp_data = _build_tcp_header() + payload
        header, parsed_payload = parse_tcp(tcp_data)
        assert parsed_payload == payload

    def test_window_size(self) -> None:
        tcp_data = _build_tcp_header(window_size=32768)
        header, _ = parse_tcp(tcp_data)
        assert header.window_size == 32768

    def test_rejects_too_short(self) -> None:
        with pytest.raises(ValueError):
            parse_tcp(b"\x00" * 19)  # needs 20 bytes


class TestParsePacket:
    """Tests for full packet parsing (Ethernet → IP → TCP → payload)."""

    def test_full_http_get_packet(self) -> None:
        http_payload = b"GET /index.html HTTP/1.1\r\nHost: example.com\r\n\r\n"
        raw = _build_full_packet(
            src_ip="192.168.1.100",
            dst_ip="93.184.216.34",
            src_port=49152,
            dst_port=80,
            app_payload=http_payload,
        )

        packet = parse_packet(raw)

        assert packet.ethernet.ethertype == 0x0800
        assert packet.ip is not None
        assert packet.ip.src_ip == "192.168.1.100"
        assert packet.ip.dst_ip == "93.184.216.34"
        assert packet.ip.protocol == 6
        assert packet.tcp is not None
        assert packet.tcp.src_port == 49152
        assert packet.tcp.dst_port == 80
        assert packet.payload == http_payload

    def test_syn_packet_no_payload(self) -> None:
        raw = _build_full_packet(tcp_flags=0x02, app_payload=b"")
        packet = parse_packet(raw)
        assert packet.tcp is not None
        assert packet.tcp.flags == {"SYN"}
        assert packet.payload == b""

    def test_non_ipv4_stops_at_ethernet(self) -> None:
        frame = _build_ethernet_frame(ethertype=0x86DD, payload=b"ipv6 data")
        packet = parse_packet(frame)
        assert packet.ethernet.ethertype == 0x86DD
        assert packet.ip is None
        assert packet.tcp is None
        assert packet.payload == b"ipv6 data"

    def test_non_tcp_stops_at_ip(self) -> None:
        udp_payload = b"udp data"
        ip_header = _build_ip_header(protocol=17, payload_length=len(udp_payload))
        frame = _build_ethernet_frame(payload=ip_header + udp_payload)
        packet = parse_packet(frame)
        assert packet.ip is not None
        assert packet.ip.protocol == 17
        assert packet.tcp is None

    def test_ttl_field(self) -> None:
        raw = _build_full_packet(ttl=32)
        packet = parse_packet(raw)
        assert packet.ip is not None
        assert packet.ip.ttl == 32

    def test_different_ports(self) -> None:
        raw = _build_full_packet(src_port=443, dst_port=52000)
        packet = parse_packet(raw)
        assert packet.tcp is not None
        assert packet.tcp.src_port == 443
        assert packet.tcp.dst_port == 52000

    def test_large_payload(self) -> None:
        big_payload = b"A" * 1400
        raw = _build_full_packet(app_payload=big_payload)
        packet = parse_packet(raw)
        assert len(packet.payload) == 1400
        assert packet.payload == big_payload


class TestIPChecksum:
    """Tests for IP checksum computation and validation."""

    def test_compute_checksum_known_header(self) -> None:
        ip_header = _build_ip_header(
            src_ip="192.168.1.100",
            dst_ip="93.184.216.34",
        )
        # Zero out checksum field for computation
        header_zeroed = ip_header[:10] + b"\x00\x00" + ip_header[12:]
        checksum = compute_ip_checksum(header_zeroed)
        # Should match what we embedded
        original_checksum = struct.unpack_from("!H", ip_header, 10)[0]
        assert checksum == original_checksum

    def test_validate_valid_checksum(self) -> None:
        ip_header = _build_ip_header()
        assert validate_ip_checksum(ip_header) is True

    def test_validate_corrupt_header(self) -> None:
        ip_header = _build_ip_header()
        # Corrupt one byte
        corrupted = ip_header[:8] + bytes([ip_header[8] ^ 0xFF]) + ip_header[9:]
        assert validate_ip_checksum(corrupted) is False

    def test_checksum_different_addresses(self) -> None:
        header1 = _build_ip_header(src_ip="10.0.0.1", dst_ip="10.0.0.2")
        header2 = _build_ip_header(src_ip="172.16.0.1", dst_ip="172.16.0.2")
        assert validate_ip_checksum(header1) is True
        assert validate_ip_checksum(header2) is True
        # Different addresses should produce different checksums
        cs1 = struct.unpack_from("!H", header1, 10)[0]
        cs2 = struct.unpack_from("!H", header2, 10)[0]
        assert cs1 != cs2

    def test_checksum_different_ttl(self) -> None:
        header1 = _build_ip_header(ttl=64)
        header2 = _build_ip_header(ttl=32)
        assert validate_ip_checksum(header1) is True
        assert validate_ip_checksum(header2) is True
