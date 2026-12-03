"""Convert PCAP captures into NF-CSE-CIC-IDS2018-v2 NetFlow records.

Produces all 43 non-label columns of NF-CSE-CIC-IDS2018-v2.csv:
IPV4_SRC_ADDR, IPV4_DST_ADDR, plus the 41 numeric/protocol flow features.
"""
from __future__ import annotations

import ipaddress
import socket
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import pandas as pd

NF_V2_COLUMNS = [
    "IPV4_SRC_ADDR",
    "L4_SRC_PORT",
    "IPV4_DST_ADDR",
    "L4_DST_PORT",
    "PROTOCOL",
    "L7_PROTO",
    "IN_BYTES",
    "IN_PKTS",
    "OUT_BYTES",
    "OUT_PKTS",
    "TCP_FLAGS",
    "CLIENT_TCP_FLAGS",
    "SERVER_TCP_FLAGS",
    "FLOW_DURATION_MILLISECONDS",
    "DURATION_IN",
    "DURATION_OUT",
    "MIN_TTL",
    "MAX_TTL",
    "LONGEST_FLOW_PKT",
    "SHORTEST_FLOW_PKT",
    "MIN_IP_PKT_LEN",
    "MAX_IP_PKT_LEN",
    "SRC_TO_DST_SECOND_BYTES",
    "DST_TO_SRC_SECOND_BYTES",
    "RETRANSMITTED_IN_BYTES",
    "RETRANSMITTED_IN_PKTS",
    "RETRANSMITTED_OUT_BYTES",
    "RETRANSMITTED_OUT_PKTS",
    "SRC_TO_DST_AVG_THROUGHPUT",
    "DST_TO_SRC_AVG_THROUGHPUT",
    "NUM_PKTS_UP_TO_128_BYTES",
    "NUM_PKTS_128_TO_256_BYTES",
    "NUM_PKTS_256_TO_512_BYTES",
    "NUM_PKTS_512_TO_1024_BYTES",
    "NUM_PKTS_1024_TO_1514_BYTES",
    "TCP_WIN_MAX_IN",
    "TCP_WIN_MAX_OUT",
    "ICMP_TYPE",
    "ICMP_IPV4_TYPE",
    "DNS_QUERY_ID",
    "DNS_QUERY_TYPE",
    "DNS_TTL_ANSWER",
    "FTP_COMMAND_RET_CODE",
]

# Heuristic nDPI master protocol IDs (approximate; true NF-v2 uses nProbe/nDPI).
_PORT_L7 = {
    20: 1.0,
    21: 1.0,
    22: 92.0,
    53: 5.0,
    80: 7.0,
    8080: 7.0,
    8000: 7.0,
    443: 91.0,
    8443: 91.0,
    3389: 0.0,
}

_HTTP_METHODS = (b"GET ", b"POST ", b"PUT ", b"HEAD ", b"DELETE ", b"OPTIONS ", b"HTTP/")


@dataclass
class _FlowState:
    src_ip: str
    src_port: int
    dst_ip: str
    dst_port: int
    proto: int
    first_ts: float
    last_ts: float
    in_first_ts: float | None = None
    in_last_ts: float | None = None
    out_first_ts: float | None = None
    out_last_ts: float | None = None
    in_bytes: int = 0
    in_pkts: int = 0
    out_bytes: int = 0
    out_pkts: int = 0
    client_tcp_flags: int = 0
    server_tcp_flags: int = 0
    min_ttl: int = 255
    max_ttl: int = 0
    min_pkt_len: int = 65535
    max_pkt_len: int = 0
    retrans_in_bytes: int = 0
    retrans_in_pkts: int = 0
    retrans_out_bytes: int = 0
    retrans_out_pkts: int = 0
    b_128: int = 0
    b_256: int = 0
    b_512: int = 0
    b_1024: int = 0
    b_1514: int = 0
    win_max_in: int = 0
    win_max_out: int = 0
    icmp_type: int = 0
    icmp_ipv4_type: int = 0
    dns_query_id: int = 0
    dns_query_type: int = 0
    dns_ttl_answer: int = 0
    ftp_ret_code: int = 0
    l7_proto: float = 0.0
    _seen_in_seq: set[tuple[int, int]] = field(default_factory=set)
    _seen_out_seq: set[tuple[int, int]] = field(default_factory=set)

    def to_record(self) -> dict:
        dur_ms = max(0, int(round((self.last_ts - self.first_ts) * 1000.0)))
        dur_in_ms = (
            max(0, int(round((self.in_last_ts - self.in_first_ts) * 1000.0)))
            if self.in_first_ts is not None and self.in_last_ts is not None
            else 0
        )
        dur_out_ms = (
            max(0, int(round((self.out_last_ts - self.out_first_ts) * 1000.0)))
            if self.out_first_ts is not None and self.out_last_ts is not None
            else 0
        )
        # nProbe uses a 1 ms minimum window when computing per-second / bps rates.
        sec_in = max(dur_in_ms / 1000.0, 0.001) if self.in_pkts else 1.0
        sec_out = max(dur_out_ms / 1000.0, 0.001) if self.out_pkts else 1.0
        in_rate = float(self.in_bytes / sec_in) if self.in_pkts else 0.0
        out_rate = float(self.out_bytes / sec_out) if self.out_pkts else 0.0
        in_bps = int(round(in_rate * 8.0))
        out_bps = int(round(out_rate * 8.0))

        min_len = self.min_pkt_len if self.min_pkt_len < 65535 else 0
        min_ttl = self.min_ttl if self.min_ttl <= self.max_ttl else 0
        return {
            "IPV4_SRC_ADDR": self.src_ip,
            "L4_SRC_PORT": self.src_port,
            "IPV4_DST_ADDR": self.dst_ip,
            "L4_DST_PORT": self.dst_port,
            "PROTOCOL": self.proto,
            "L7_PROTO": float(self.l7_proto),
            "IN_BYTES": self.in_bytes,
            "IN_PKTS": self.in_pkts,
            "OUT_BYTES": self.out_bytes,
            "OUT_PKTS": self.out_pkts,
            "TCP_FLAGS": self.client_tcp_flags | self.server_tcp_flags,
            "CLIENT_TCP_FLAGS": self.client_tcp_flags,
            "SERVER_TCP_FLAGS": self.server_tcp_flags,
            "FLOW_DURATION_MILLISECONDS": dur_ms,
            "DURATION_IN": dur_in_ms,
            "DURATION_OUT": dur_out_ms,
            "MIN_TTL": min_ttl,
            "MAX_TTL": self.max_ttl,
            "LONGEST_FLOW_PKT": self.max_pkt_len,
            "SHORTEST_FLOW_PKT": min_len,
            "MIN_IP_PKT_LEN": min_len,
            "MAX_IP_PKT_LEN": self.max_pkt_len,
            "SRC_TO_DST_SECOND_BYTES": round(in_rate, 3),
            "DST_TO_SRC_SECOND_BYTES": round(out_rate, 3),
            "RETRANSMITTED_IN_BYTES": self.retrans_in_bytes,
            "RETRANSMITTED_IN_PKTS": self.retrans_in_pkts,
            "RETRANSMITTED_OUT_BYTES": self.retrans_out_bytes,
            "RETRANSMITTED_OUT_PKTS": self.retrans_out_pkts,
            "SRC_TO_DST_AVG_THROUGHPUT": in_bps,
            "DST_TO_SRC_AVG_THROUGHPUT": out_bps,
            "NUM_PKTS_UP_TO_128_BYTES": self.b_128,
            "NUM_PKTS_128_TO_256_BYTES": self.b_256,
            "NUM_PKTS_256_TO_512_BYTES": self.b_512,
            "NUM_PKTS_512_TO_1024_BYTES": self.b_1024,
            "NUM_PKTS_1024_TO_1514_BYTES": self.b_1514,
            "TCP_WIN_MAX_IN": self.win_max_in,
            "TCP_WIN_MAX_OUT": self.win_max_out,
            "ICMP_TYPE": self.icmp_type,
            "ICMP_IPV4_TYPE": self.icmp_ipv4_type,
            "DNS_QUERY_ID": self.dns_query_id,
            "DNS_QUERY_TYPE": self.dns_query_type,
            "DNS_TTL_ANSWER": self.dns_ttl_answer,
            "FTP_COMMAND_RET_CODE": self.ftp_ret_code,
        }


def iter_pcap_packets(pcap_path: str | Path) -> Iterator[tuple[float, int, bytes]]:
    """Yield (timestamp_sec, link_type, frame_bytes) from a standard libpcap file."""
    data = Path(pcap_path).read_bytes()
    if len(data) < 24:
        return
    magic = data[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        endian = "<"
    elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        endian = ">"
    else:
        raise ValueError(f"Unsupported PCAP magic header {magic!r}; capture with standard libpcap (-F pcap)")
    nano = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
    _, _, _, _, _, _, link_type = struct.unpack(endian + "IHHiIII", data[:24])
    off = 24
    pkt_hdr = struct.Struct(endian + "IIII")
    while off + 16 <= len(data):
        ts_sec, ts_sub, incl_len, _orig_len = pkt_hdr.unpack_from(data, off)
        off += 16
        if off + incl_len > len(data):
            break
        ts = ts_sec + (ts_sub / 1e9 if nano else ts_sub / 1e6)
        yield ts, link_type, data[off : off + incl_len]
        off += incl_len


def _extract_ipv4(frame: bytes, link_type: int) -> bytes | None:
    """Return slice starting at IPv4 header for Ethernet (1), Raw IP (101), or Linux SLL (113)."""
    if link_type == 1:  # Ethernet
        if len(frame) < 14:
            return None
        etype = struct.unpack("!H", frame[12:14])[0]
        off = 14
        if etype == 0x8100 and len(frame) >= 18:  # 802.1Q VLAN tag
            etype = struct.unpack("!H", frame[16:18])[0]
            off = 18
        return frame[off:] if etype == 0x0800 else None
    if link_type == 113:  # Linux cooked capture v1
        if len(frame) < 16:
            return None
        etype = struct.unpack("!H", frame[14:16])[0]
        return frame[16:] if etype == 0x0800 else None
    if link_type == 101:  # Raw IP
        return frame
    return None


def _guess_l7(sport: int, dport: int, payload: bytes) -> float:
    for port in (dport, sport):
        if port in _PORT_L7:
            return _PORT_L7[port]
    if payload.startswith(_HTTP_METHODS):
        return 7.0
    return 0.0


def _parse_dns(payload: bytes) -> tuple[int, int, int]:
    """Extract (query_id, query_type, answer_ttl) from a UDP/TCP DNS payload if valid."""
    if len(payload) < 12:
        return 0, 0, 0
    qid, _flags, qdcount, ancount, _, _ = struct.unpack("!HHHHHH", payload[:12])
    if qdcount == 0 or qdcount > 16:
        return 0, 0, 0
    pos = 12
    # Skip QNAME labels
    while pos < len(payload):
        ln = payload[pos]
        if ln == 0:
            pos += 1
            break
        if ln >= 0xC0:
            pos += 2
            break
        pos += 1 + ln
    if pos + 4 > len(payload):
        return qid, 0, 0
    qtype, _qclass = struct.unpack("!HH", payload[pos : pos + 4])
    pos += 4
    ttl = 0
    if ancount > 0 and pos < len(payload):
        # Skip answer NAME
        if payload[pos] >= 0xC0:
            pos += 2
        else:
            while pos < len(payload):
                ln = payload[pos]
                pos += 1
                if ln == 0:
                    break
                pos += ln
        if pos + 8 <= len(payload):
            _atype, _aclass, ttl = struct.unpack("!HHI", payload[pos : pos + 8])
    return qid, qtype, ttl


def pcap_to_flows(
    pcap_path: str | Path,
    idle_timeout: float = 15.0,
    active_timeout: float = 120.0,
) -> list[dict]:
    """Parse a PCAP file into a list of NF-CSE-CIC-IDS2018-v2 flow dictionaries."""
    active: dict[tuple[str, int, str, int, int], _FlowState] = {}
    finished: list[_FlowState] = []

    def close_flow(key: tuple[str, int, str, int, int]):
        st = active.pop(key, None)
        if st is not None:
            finished.append(st)

    for ts, link_type, frame in iter_pcap_packets(pcap_path):
        ip = _extract_ipv4(frame, link_type)
        if ip is None or len(ip) < 20:
            continue
        ver_ihl = ip[0]
        if (ver_ihl >> 4) != 4:
            continue
        ihl = (ver_ihl & 0x0F) * 4
        if ihl < 20 or len(ip) < ihl:
            continue
        ip_len = struct.unpack("!H", ip[2:4])[0]
        ttl = ip[8]
        proto = ip[9]
        src_ip = str(ipaddress.IPv4Address(ip[12:16]))
        dst_ip = str(ipaddress.IPv4Address(ip[16:20]))
        l4 = ip[ihl:ip_len] if ip_len <= len(ip) else ip[ihl:]

        sport, dport, tcp_flags, win, seq, payload = 0, 0, 0, 0, 0, b""
        icmp_t, icmp_v4_t = 0, 0

        if proto == socket.IPPROTO_TCP and len(l4) >= 20:
            sport, dport, seq, _ack, off_flags, win = struct.unpack("!HHIIHH", l4[:16])
            doff = ((off_flags >> 12) & 0x0F) * 4
            tcp_flags = off_flags & 0x3F
            payload = l4[doff:] if doff <= len(l4) else b""
        elif proto == socket.IPPROTO_UDP and len(l4) >= 8:
            sport, dport, _ulen, _csum = struct.unpack("!HHHH", l4[:8])
            payload = l4[8:]
        elif proto == socket.IPPROTO_ICMP and len(l4) >= 4:
            icmp_v4_t, code = l4[0], l4[1]
            icmp_t = icmp_v4_t * 256 + code

        fwd_key = (src_ip, sport, dst_ip, dport, proto)
        rev_key = (dst_ip, dport, src_ip, sport, proto)

        if fwd_key in active:
            key = fwd_key
            is_fwd = True
        elif rev_key in active:
            key = rev_key
            is_fwd = False
        else:
            key = fwd_key
            is_fwd = True
            active[key] = _FlowState(
                src_ip=src_ip,
                src_port=sport,
                dst_ip=dst_ip,
                dst_port=dport,
                proto=proto,
                first_ts=ts,
                last_ts=ts,
                l7_proto=_guess_l7(sport, dport, payload),
            )

        st = active[key]
        if (ts - st.last_ts > idle_timeout) or (ts - st.first_ts > active_timeout):
            close_flow(key)
            key = fwd_key
            is_fwd = True
            st = _FlowState(
                src_ip=src_ip,
                src_port=sport,
                dst_ip=dst_ip,
                dst_port=dport,
                proto=proto,
                first_ts=ts,
                last_ts=ts,
                l7_proto=_guess_l7(sport, dport, payload),
            )
            active[key] = st

        st.last_ts = max(st.last_ts, ts)
        st.min_ttl = min(st.min_ttl, ttl)
        st.max_ttl = max(st.max_ttl, ttl)
        pkt_len = ip_len if ip_len > 0 else len(ip)
        st.min_pkt_len = min(st.min_pkt_len, pkt_len)
        st.max_pkt_len = max(st.max_pkt_len, pkt_len)

        if pkt_len <= 128:
            st.b_128 += 1
        elif pkt_len <= 256:
            st.b_256 += 1
        elif pkt_len <= 512:
            st.b_512 += 1
        elif pkt_len <= 1024:
            st.b_1024 += 1
        else:
            st.b_1514 += 1

        if st.l7_proto == 0.0 and payload:
            st.l7_proto = _guess_l7(sport, dport, payload)

        if proto == socket.IPPROTO_ICMP:
            st.icmp_type = icmp_t
            st.icmp_ipv4_type = icmp_v4_t
        elif (sport == 53 or dport == 53) and proto == socket.IPPROTO_UDP and payload:
            qid, qtype, ans_ttl = _parse_dns(payload)
            if qid:
                st.dns_query_id = qid
            if qtype:
                st.dns_query_type = qtype
            if ans_ttl:
                st.dns_ttl_answer = ans_ttl
        elif (sport == 21 or dport == 21) and proto == socket.IPPROTO_TCP and len(payload) >= 3:
            if payload[:3].isdigit():
                st.ftp_ret_code = int(payload[:3])

        if is_fwd:
            st.in_bytes += pkt_len
            st.in_pkts += 1
            st.in_first_ts = ts if st.in_first_ts is None else min(st.in_first_ts, ts)
            st.in_last_ts = ts if st.in_last_ts is None else max(st.in_last_ts, ts)
            if proto == socket.IPPROTO_TCP:
                st.client_tcp_flags |= tcp_flags
                st.win_max_in = max(st.win_max_in, win)
                if len(payload) > 0:
                    seg = (seq, len(payload))
                    if seg in st._seen_in_seq:
                        st.retrans_in_pkts += 1
                        st.retrans_in_bytes += len(payload)
                    else:
                        st._seen_in_seq.add(seg)
        else:
            st.out_bytes += pkt_len
            st.out_pkts += 1
            st.out_first_ts = ts if st.out_first_ts is None else min(st.out_first_ts, ts)
            st.out_last_ts = ts if st.out_last_ts is None else max(st.out_last_ts, ts)
            if proto == socket.IPPROTO_TCP:
                st.server_tcp_flags |= tcp_flags
                st.win_max_out = max(st.win_max_out, win)
                if len(payload) > 0:
                    seg = (seq, len(payload))
                    if seg in st._seen_out_seq:
                        st.retrans_out_pkts += 1
                        st.retrans_out_bytes += len(payload)
                    else:
                        st._seen_out_seq.add(seg)

    for st in active.values():
        finished.append(st)
    finished.sort(key=lambda s: s.first_ts)
    return [st.to_record() for st in finished]


def pcap_to_dataframe(pcap_path: str | Path, **kw) -> pd.DataFrame:
    """Convert a PCAP file to a DataFrame with exact NF-CSE-CIC-IDS2018-v2 columns."""
    rows = pcap_to_flows(pcap_path, **kw)
    if not rows:
        return pd.DataFrame(columns=NF_V2_COLUMNS)
    return pd.DataFrame(rows, columns=NF_V2_COLUMNS)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Convert PCAP to NF-CSE-CIC-IDS2018-v2 CSV")
    ap.add_argument("pcap", help="Input .pcap file (libpcap format)")
    ap.add_argument("-o", "--out", required=True, help="Output CSV path")
    args = ap.parse_args()
    df = pcap_to_dataframe(args.pcap)
    df.to_csv(args.out, index=False)
    print(f"wrote {len(df)} flows to {args.out}")
