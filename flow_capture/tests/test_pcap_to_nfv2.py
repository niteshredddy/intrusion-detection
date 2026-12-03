"""Tests for PCAP -> NF-CSE-CIC-IDS2018-v2 conversion."""
from __future__ import annotations

import socket
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcap_to_nfv2 import NF_V2_COLUMNS, pcap_to_dataframe  # noqa: E402


def _eth_ipv4(src_ip: str, dst_ip: str, proto: int, l4: bytes, ttl: int = 64) -> bytes:
    eth = b"\xaa\xbb\xcc\xdd\xee\xff\x11\x22\x33\x44\x55\x66\x08\x00"
    total_len = 20 + len(l4)
    ip_hdr = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        total_len,
        1,
        0,
        ttl,
        proto,
        0,
        socket.inet_aton(src_ip),
        socket.inet_aton(dst_ip),
    )
    return eth + ip_hdr + l4


def _tcp(sport: int, dport: int, seq: int, ack: int, flags: int, win: int, payload: bytes = b"") -> bytes:
    off_flags = (5 << 12) | (flags & 0x3F)
    return struct.pack("!HHIIHHHH", sport, dport, seq, ack, off_flags, win, 0, 0) + payload


def _udp(sport: int, dport: int, payload: bytes) -> bytes:
    return struct.pack("!HHHH", sport, dport, 8 + len(payload), 0) + payload


def _write_pcap(path: Path, packets: list[tuple[float, bytes]]) -> None:
    ghdr = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    chunks = [ghdr]
    for ts, frame in packets:
        sec = int(ts)
        usec = int(round((ts - sec) * 1_000_000))
        chunks.append(struct.pack("<IIII", sec, usec, len(frame), len(frame)))
        chunks.append(frame)
    path.write_bytes(b"".join(chunks))


def test_pcap_matches_exact_nf_cse_cic_ids2018_columns(tmp_path: Path):
    pcap = tmp_path / "lab_sample.pcap"
    http_req = b"GET / HTTP/1.1\r\nHost: shop\r\n\r\n"
    http_resp = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
    dns_query = struct.pack("!HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0) + b"\x04shop\x00" + struct.pack("!HH", 1, 1)

    pkts = [
        # Client -> Shop SYN
        (1000.000, _eth_ipv4("172.28.0.50", "172.28.0.10", 6, _tcp(51234, 8080, 100, 0, 0x02, 64240))),
        # Shop -> Client SYN-ACK
        (1000.005, _eth_ipv4("172.28.0.10", "172.28.0.50", 6, _tcp(8080, 51234, 200, 101, 0x12, 65160))),
        # Client -> Shop HTTP GET
        (1000.010, _eth_ipv4("172.28.0.50", "172.28.0.10", 6, _tcp(51234, 8080, 101, 201, 0x18, 64240, http_req))),
        # Retransmitted HTTP GET segment
        (1000.050, _eth_ipv4("172.28.0.50", "172.28.0.10", 6, _tcp(51234, 8080, 101, 201, 0x18, 64240, http_req))),
        # Shop -> Client HTTP 200 OK
        (1000.060, _eth_ipv4("172.28.0.10", "172.28.0.50", 6, _tcp(8080, 51234, 201, 101 + len(http_req), 0x18, 65160, http_resp))),
        # Separate UDP DNS flow
        (1001.000, _eth_ipv4("172.28.0.50", "172.28.0.2", 17, _udp(40000, 53, dns_query))),
    ]
    _write_pcap(pcap, pkts)

    df = pcap_to_dataframe(pcap)
    assert list(df.columns) == NF_V2_COLUMNS
    assert len(df) == 2

    tcp_row = df.iloc[0]
    assert tcp_row["IPV4_SRC_ADDR"] == "172.28.0.50"
    assert tcp_row["IPV4_DST_ADDR"] == "172.28.0.10"
    assert tcp_row["L4_SRC_PORT"] == 51234
    assert tcp_row["L4_DST_PORT"] == 8080
    assert tcp_row["PROTOCOL"] == 6
    assert tcp_row["L7_PROTO"] == 7.0
    assert tcp_row["IN_PKTS"] == 3
    assert tcp_row["OUT_PKTS"] == 2
    assert tcp_row["RETRANSMITTED_IN_PKTS"] == 1
    assert tcp_row["RETRANSMITTED_IN_BYTES"] == len(http_req)
    assert tcp_row["FLOW_DURATION_MILLISECONDS"] == 60
    assert tcp_row["TCP_WIN_MAX_IN"] == 64240
    assert tcp_row["TCP_WIN_MAX_OUT"] == 65160

    dns_row = df.iloc[1]
    assert dns_row["PROTOCOL"] == 17
    assert dns_row["L7_PROTO"] == 5.0
    assert dns_row["DNS_QUERY_ID"] == 0x1234
    assert dns_row["DNS_QUERY_TYPE"] == 1
