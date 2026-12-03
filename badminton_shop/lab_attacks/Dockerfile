FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    nmap \
    hping3 \
    slowhttptest \
    hydra \
    curl \
    iputils-ping \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/lab_attacks
COPY wordlist.txt run_lab_attack.py ./

ENTRYPOINT ["python3", "run_lab_attack.py"]
