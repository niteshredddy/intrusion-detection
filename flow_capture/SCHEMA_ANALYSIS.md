# NF-CSE-CIC-IDS2018 Schema Analysis & Live Capture Compatibility

## 1. Training Data Schema (`NF-CSE-CIC-IDS2018.zip`)

Inspected `ids_mtran_project/data/NF-CSE-CIC-IDS2018.zip`, which contains:
- `b3427ed8ad063a09_MOHANAD_A4706/data/NF-CSE-CIC-IDS2018-v2.csv`
- `b3427ed8ad063a09_MOHANAD_A4706/data/NetFlow_v2_Features.csv`

`NF-CSE-CIC-IDS2018-v2.csv` has **45 columns**:
- **Metadata / dropped by `ids_mtran.data._drop()`**: `IPV4_SRC_ADDR`, `IPV4_DST_ADDR` (retained by capture/ingest for source-IP incident grouping, stripped before model preprocessing)
- **Labels (not present on live flows)**: `Label`, `Attack`
- **41 Feature columns** (or 39 if trained with `--drop_ports`, which drops `L4_SRC_PORT` and `L4_DST_PORT`):
  `L4_SRC_PORT`, `L4_DST_PORT`, `PROTOCOL`, `L7_PROTO`, `IN_BYTES`, `IN_PKTS`, `OUT_BYTES`, `OUT_PKTS`, `TCP_FLAGS`, `CLIENT_TCP_FLAGS`, `SERVER_TCP_FLAGS`, `FLOW_DURATION_MILLISECONDS`, `DURATION_IN`, `DURATION_OUT`, `MIN_TTL`, `MAX_TTL`, `LONGEST_FLOW_PKT`, `SHORTEST_FLOW_PKT`, `MIN_IP_PKT_LEN`, `MAX_IP_PKT_LEN`, `SRC_TO_DST_SECOND_BYTES`, `DST_TO_SRC_SECOND_BYTES`, `RETRANSMITTED_IN_BYTES`, `RETRANSMITTED_IN_PKTS`, `RETRANSMITTED_OUT_BYTES`, `RETRANSMITTED_OUT_PKTS`, `SRC_TO_DST_AVG_THROUGHPUT`, `DST_TO_SRC_AVG_THROUGHPUT`, `NUM_PKTS_UP_TO_128_BYTES`, `NUM_PKTS_128_TO_256_BYTES`, `NUM_PKTS_256_TO_512_BYTES`, `NUM_PKTS_512_TO_1024_BYTES`, `NUM_PKTS_1024_TO_1514_BYTES`, `TCP_WIN_MAX_IN`, `TCP_WIN_MAX_OUT`, `ICMP_TYPE`, `ICMP_IPV4_TYPE`, `DNS_QUERY_ID`, `DNS_QUERY_TYPE`, `DNS_TTL_ANSWER`, `FTP_COMMAND_RET_CODE`

## 2. `preprocessor.pkl` Status

`ids_dashboard/models/` is currently empty — no trained `NF-CSE-CIC-IDS2018` model bundle or `preprocessor.pkl` is present yet. Until a trained bundle is placed in `ids_dashboard/models/`, the dashboard runs in mock mode.

## 3. Live Capture Matchability & Honest Gaps

`flow_capture/pcap_to_nfv2.py` extracts **exact column names** matching all 41 feature columns plus `IPV4_SRC_ADDR` and `IPV4_DST_ADDR`.

Known differences between pure-Python PCAP extraction and the nProbe-generated `NF-CSE-CIC-IDS2018-v2.csv`:
1. **`L7_PROTO` (nDPI protocol ID)**: The training CSV uses nDPI `master.sub` numeric IDs (e.g. `7.0` HTTP, `91.126` TLS, `5.x` DNS). Standard PCAP parsing does not run nDPI, so `pcap_to_nfv2.py` uses a deterministic port/payload heuristic (`7.0` for HTTP/80/8080, `91.0` for TLS/443, `5.0` for DNS/53, `92.0` for SSH/22, `1.0` for FTP/20-21, `0.0` otherwise).
2. **Duration / throughput edge cases**: In the training CSV, short/single-burst flows can exhibit `FLOW_DURATION_MILLISECONDS = 0` (or nProbe uint32 wraparound artifacts like `4294963`) while throughput uses a 1 ms floor. `pcap_to_nfv2.py` computes true non-negative durations in milliseconds and uses a 1 ms floor for throughput/bytes-per-second.

### Options
- **Option A (implemented, open-source)**: Capture PCAPs in the lab sidecar and convert with `pcap_to_nfv2.py` (uses port/payload heuristic for `L7_PROTO`).
- **Option B (exact generator parity)**: Run `nProbe` (with nDPI) or `NFStream` with nDPI in the capture container if licensed/installed, exporting NetFlow v2 CSVs.
- **Option C (domain adaptation)**: Retrain or fine-tune `ids_mtran` on `NF-CSE-CIC-IDS2018` without `L7_PROTO` (and/or with `--drop_ports`) so live traffic features match the training distribution more closely.
