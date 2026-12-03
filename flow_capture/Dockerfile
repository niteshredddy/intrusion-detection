FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends tcpdump && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pandas

WORKDIR /opt/flow_capture
COPY pcap_to_nfv2.py live_capture.py ./

CMD ["python", "live_capture.py", "--iface", "eth0", "--out-dir", "/captures", "--window", "3"]
