# IDS-MTran: Multi-Scale Transformer Network Intrusion Detection & Live Docker Lab

A deep-learning Intrusion Detection System (IDS) that classifies network flow records as benign or as a specific attack type, complete with a **FastAPI + Chart.js monitoring dashboard** and an **isolated Docker Compose badminton e-commerce lab** for live packet capture, NetFlow-v2 conversion, and attack detection.

Re-implements and extends *"A novel multi-scale network intrusion detection model with transformer"* (Xi, Wang & Wang, *Scientific Reports* **14**, 23239, 2024).

| | |
|---|---|
| **Stack** | Python 3.12+, PyTorch, NumPy, pandas, scikit-learn, Matplotlib, FastAPI, HTML/JS, Chart.js, Docker Compose |
| **Trained Bundles Included** | **34** pre-trained models in `ids_dashboard/models/` (`mtran`, ablations, and `cnn`/`rnn`/`lstm`/`vit` baselines) |
| **Demo Data Included** | Test-split replay CSVs for `nsl_kdd`, `unsw_nb15`, `cic_ddos2019`, and `nf_cse_cic_ids2018` in `ids_dashboard/demo_data/` |
| **Live Lab** | Isolated FastAPI Badminton Shop (`172.28.0.10:8080`) + `tcpdump` NetFlow-v2 extractor + guarded attack runner (`172.28.0.0/24`) |

---

## 1. Architecture

![IDS-MTran Project Structural Architecture](ids_dashboard/architecture.png)

### How the components connect
1. **Model & Training Pipeline (`ids_mtran_project/`)**: Preprocesses raw flow records (`median` fill → $\mu \pm 3\sigma$ clip → min-max $[0,1]$ + one-hot → zero-padded $(1, \text{side}, \text{side})$ matrix), extracts multi-scale features via three parallel dilated conv branches + *Patching with Pooling* (`PwP`) + per-scale Transformer encoders + *Cross Feature Enrichment* (`CFE`), and trains with focal loss.
2. **Isolated Badminton Shop Lab (`badminton_shop/`)**: Runs a FastAPI badminton store (`ShuttleCourt`: products, search, session login, cart, checkout) and a `tcpdump` capture sidecar (`badminton_capture`) on an **`internal: true` Docker bridge (`172.28.0.0/24`)** with no published host ports.
3. **Live Flow Extraction (`flow_capture/`)**: Converts rotating 3-second PCAPs into **43-column `NF-CSE-CIC-IDS2018-v2` flow records** (`pcap_to_nfv2.py`) written to `badminton_shop/captured_flows/`.
4. **Monitoring Dashboard (`ids_dashboard/`)**: Automatically ingests captured shop flows (or accepts `POST /api/ingest`), runs real PyTorch inference (`nf_cse_cic_ids2018__multi__mtran__paper` by default), and groups attack detections by `(src_ip, attack_type)` within a configurable time window into live **Incidents**.

---

## 2. Repository Structure

```text
intrusion-detection/
├── README.md                          # Project overview, architecture, run & deploy guide
├── render.yaml                        # Render Blueprint (Docker deployment of dashboard)
├── ids_mtran_project/                 # Training & evaluation pipeline (Colab / local)
│   ├── ids_mtran/
│   │   ├── data.py                    # Dataset loaders (zip streaming, reservoir sampling), Preprocessor
│   │   ├── model.py                   # IDSMTran, ablations (mtran_p1..p3, mtran_concat), CNN/RNN/LSTM/ViT
│   │   ├── train.py                   # Focal loss, Adam, early stopping, metrics, plots
│   │   └── run_all.py                 # Benchmark & ablation sweep runner
│   ├── predict.py                     # CLI batch predictor for trained run folders
│   ├── notebooks/                     # Colab runner notebooks
│   └── tests/                         # Synthetic data, model shape, and smoke-training tests
├── ids_dashboard/                     # FastAPI backend + single-page HTML/JS dashboard
│   ├── backend/                       # app.py (API + capture watcher + incident grouping), registry.py
│   ├── frontend/                      # Shop Lab & Incidents, Live Demo, Analyze CSV, Model Results
│   ├── models/                        # 34 pre-trained model bundles (model.pt, preprocessor.pkl, metrics.json)
│   ├── demo_data/                     # Replay CSVs for Live Demo tab
│   ├── scripts/make_demo_samples.py   # Generates test-split demo CSVs
│   ├── Dockerfile & .dockerignore     # Public-safe container image (IDS_PUBLIC_DEMO=1)
│   ├── DEPLOY.md                      # Hugging Face Spaces, Render, and Railway guide
│   ├── README.md                      # Dashboard-specific API & run reference
│   └── tests/test_api.py              # Dashboard API & incident tests
├── badminton_shop/                    # Isolated Docker Compose lab
│   ├── docker-compose.yml             # shop + capture + attack-profiled attacker (internal: true)
│   ├── app/main.py                    # FastAPI badminton store
│   ├── lab_attacks/run_lab_attack.py  # nmap, hping3, slowhttptest, hydra, benign (refuses != 172.28.0.0/24)
│   └── tests/test_shop.py             # Storefront unit tests
└── flow_capture/                      # PCAP -> NF-CSE-CIC-IDS2018-v2 converter
    ├── pcap_to_nfv2.py                # Exact 43 non-label columns of NF-CSE-CIC-IDS2018-v2
    ├── live_capture.py                # Rotating tcpdump -> JSONL sidecar loop
    ├── forward_flows.py               # Optional host-side HTTP forwarder to POST /api/ingest
    ├── compare_with_training.py       # Feature-range check vs NF-CSE-CIC-IDS2018 training data
    ├── SCHEMA_ANALYSIS.md             # Schema mapping & nDPI/L7_PROTO gap analysis
    └── tests/test_pcap_to_nfv2.py     # Synthetic PCAP extraction tests
```

---

## 3. Quick Start — Full Live Lab (Local Machine with Docker)

Because the repository already includes all **34 trained models** and **4 demo CSVs**, anyone cloning this repo can run the complete live lab immediately without downloading datasets or retraining.

### Prerequisites
- Python 3.11+ (3.12 recommended)
- Docker Desktop / Docker Engine with `docker compose`

### Step 1: Clone and install dashboard dependencies
```bash
git clone https://github.com/niteshredddy/intrusion-detection.git
cd intrusion-detection/ids_dashboard

python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux/macOS:        source .venv/bin/activate

pip install --index-url https://download.pytorch.org/whl/cpu torch
pip install -r requirements.txt
```

### Step 2: Start the isolated Badminton Shop & Flow Capture containers
In a new terminal from `badminton_shop/`:
```bash
cd ../badminton_shop
docker compose up -d --build
docker compose --profile attack build attacker
```
Verify both containers are running (`badminton_shop` healthy, `badminton_capture` running):
```bash
docker compose ps
```

### Step 3: Start the Dashboard
From `ids_dashboard/` (with the virtual environment active):
```bash
uvicorn backend.app:app --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000**.

The **Shop Lab & Incidents** tab automatically:
- Probes `badminton_shop` (`172.28.0.10:8080`) and displays the live ShuttleCourt product catalog.
- Watches `badminton_shop/captured_flows/*.jsonl` and classifies captured NF-v2 flows with `nf_cse_cic_ids2018__multi__mtran__paper`.
- Groups attack detections by `(src_ip, attack_type)` within the selected time window (`15 s` – `5 min`).

*(Optional UI preview without real models: `IDS_MOCK=1 uvicorn backend.app:app --port 8000`.)*

### Step 4: Generate Benign Shop Traffic & Isolated Lab Attacks
You can click the action buttons directly in the **Shop Lab & Incidents** tab, or run them from `badminton_shop/`:
```bash
# 1. Normal browsing, login, cart, and checkout
docker compose --profile attack run --rm attacker --mode benign --target 172.28.0.10 --rounds 10

# 2. HTTP web-form brute force (Hydra)
docker compose --profile attack run --rm attacker --mode bruteforce --target 172.28.0.10

# 3. Slowloris DoS (slowhttptest)
docker compose --profile attack run --rm attacker --mode slowloris --target 172.28.0.10

# 4. Port scan (Nmap) and SYN flood (hping3)
docker compose --profile attack run --rm attacker --mode scan --target 172.28.0.10
docker compose --profile attack run --rm attacker --mode synflood --target 172.28.0.10
```
Wait 3–6 seconds after each run for the `tcpdump` rotation window to flush into the **Incidents** view.

### Step 5: Stop the Lab
```bash
cd badminton_shop
docker compose --profile attack down
```

---

## 4. Quick Start — Public Cloud Deployment (Render) & Remote Lab Streaming

For public presentations (e.g. **Render**), run the dashboard in **`IDS_PUBLIC_DEMO=1`** mode. This disables `POST /api/lab/action` (`403 Forbidden`) and local `docker exec` probing so the vulnerable shop and attack tools stay strictly inside your local Docker network, while keeping **Shop Lab & Incidents** (`POST /api/ingest`), **Live Demo (Replay)**, **Analyze CSV**, and **Model Results** available on the public URL.

### Deploy on Render (Free Web Service, Python 3)
1. In Render Dashboard: **New + → Web Service** → connect `niteshredddy/intrusion-detection`.
2. Configure:
   - **Language**: `Python 3`
   - **Branch**: `main`
   - **Root Directory**: `ids_dashboard`
   - **Build Command**:
     ```bash
     pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch && pip install --no-cache-dir -r requirements.txt
     ```
   - **Start Command**:
     ```bash
     uvicorn backend.app:app --host 0.0.0.0 --port $PORT
     ```
   - **Compute**: `Free` (`$0 / month`, `512 MB RAM`)
   - **Environment Variables**: `IDS_PUBLIC_DEMO=1`, `IDS_WATCH_CAPTURES=0` *(optional: `IDS_INGEST_TOKEN=<secret>` to protect `/api/ingest`)*
   - **Advanced → Health Check Path**: `/api/health`

### Stream Live Local Docker Lab Attacks to Your Render URL
Once your Render service is live (for example `https://intrusion-detection-1n8s.onrender.com`), you can launch traffic inside your isolated local Docker lab and stream the real captured NF-v2 flows to the public **Shop Lab & Incidents** tab:

**Terminal 1 — Flow forwarder (Windows PowerShell, from repo root):**
```powershell
cd "C:\Users\nites\OneDrive\Desktop\intrusion detection"
.\ids_dashboard\.venv\Scripts\python.exe flow_capture\forward_flows.py --dir badminton_shop\captured_flows --url https://intrusion-detection-1n8s.onrender.com/api/ingest
```
*(Linux/macOS: `python flow_capture/forward_flows.py --dir badminton_shop/captured_flows --url https://<your-render-app>.onrender.com/api/ingest`; pass `--token <secret>` if `IDS_INGEST_TOKEN` is set.)*

**Terminal 2 — Trigger benign traffic & isolated attacks (Windows PowerShell):**
```powershell
cd "C:\Users\nites\OneDrive\Desktop\intrusion detection\badminton_shop"
docker compose up -d
docker compose --profile attack run --rm attacker --mode benign --target 172.28.0.10 --rounds 10
docker compose --profile attack run --rm attacker --mode bruteforce --target 172.28.0.10
docker compose --profile attack run --rm attacker --mode slowloris --target 172.28.0.10 --duration 12
```
Open **`https://intrusion-detection-1n8s.onrender.com/`** → **Shop Lab & Incidents** tab and wait ~5–10 seconds for the live charts, attack-type chips, incident cards, and captured flows to appear.

See [ids_dashboard/DEPLOY.md](ids_dashboard/DEPLOY.md) for Docker / Hugging Face Spaces / Railway options.

---

## 5. Training Models from Scratch (`ids_mtran_project/`)

Place raw datasets (`KDDTrain+.txt`, `KDDTest+.txt`, `UNSW_NB15_*.csv`, `CSV-*.zip`, `NF-*.zip`) in `./data` (or Google Drive on Colab), then run from `ids_mtran_project/`:

```bash
pip install -r requirements.txt

# Train single run
python -m ids_mtran.train --dataset nsl_kdd --task multi --root ./data --epochs 50
python -m ids_mtran.train --dataset nf_cse_cic_ids2018 --task multi --root ./data --cap_per_class 3000 --epochs 15

# Run benchmark / ablation suites
python -m ids_mtran.run_all --root ./data --suite main --datasets nsl_kdd unsw_nb15 cic_ddos2019
python -m ids_mtran.run_all --root ./data --suite ablation --datasets nsl_kdd --tasks multi

# Classify a CSV from the CLI
python predict.py --run runs/nsl_kdd__multi__mtran__paper --csv flows.csv --out verdicts.csv

# Export demo replay CSV for the dashboard
cd ../ids_dashboard
python scripts/make_demo_samples.py --dataset nf_cse_cic_ids2018 --root ../ids_mtran_project/data --cap_per_class 3000 --seed 42 --out demo_data
```

---

## 6. Benchmark Results & Live Lab Findings

### A. Trained Models (`ids_dashboard/models/*/metrics.json`)

| Dataset | Task | Split | Model | Epochs | Accuracy | Precision | Recall | Macro-F1 | FPS |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `nsl_kdd` | binary | `paper` | `mtran` | 50 | 0.9934 | 0.9934 | 0.9930 | 0.9932 | 165.5 |
| `nsl_kdd` | multi | `paper` | `mtran` | 50 | 0.9911 | 0.8909 | 0.9599 | 0.9206 | 186.3 |
| `nsl_kdd` | multi | `official` | `mtran` | 26 | 0.7677 | 0.7634 | 0.6326 | 0.6607 | 175.3 |
| `unsw_nb15` | binary | `paper` | `mtran` | 49 | 0.9468 | 0.9635 | 0.9582 | 0.9608 | 184.6 |
| `unsw_nb15` | multi | `paper` | `mtran` | 31 | 0.7844 | 0.6169 | 0.6469 | 0.5887 | 136.4 |
| `cic_ddos2019` | binary | `paper` | `mtran` | 34 | 0.9999 | 1.0000 | 0.9999 | 0.9999 | 172.8 |
| `cic_ddos2019` | multi | `paper` | `mtran` | 10 | 0.6720 | 0.6833 | 0.6926 | 0.6297 | 55.4 |
| `nf_cse_cic_ids2018` | binary | `paper` | `mtran` | 9 | 0.9353 | 0.9988 | 0.9309 | 0.9637 | 151.2 |
| `nf_cse_cic_ids2018` | multi | `paper` | `mtran` | 15 | 0.8679 | 0.8369 | 0.7966 | 0.7892 | 148.5 |

All baseline (`cnn`, `rnn`, `lstm`, `vit`) and NSL-KDD ablation (`mtran_p1`, `mtran_p2`, `mtran_p3`, `mtran_concat`) bundles are also included and viewable in the **Model Results** tab.

### B. Live Docker Shop Lab Evaluation (`nf_cse_cic_ids2018__multi__mtran__paper`)

Measured directly from captured traffic inside `badminton_lab_net` (`172.28.0.50` → `172.28.0.10:8080`):

| Scenario | Tool | Captured Flows | Flagged Attack | Predicted Labels | Honest Explanation of Misses |
|---|---|---:|---:|---|---|
| **Benign shop** | `urllib` (10 rounds) | 49 | 0 (0.0%) | `Benign`: 49 | 0 false positives on normal browsing/cart/checkout. |
| **Brute Force Login** | `hydra` | 151 | 150 (99.3%) | `Infilteration`: 150, `Benign`: 1 | Flagged at 99.3% (mean conf `0.990`), mapped to `Infilteration` on port 8080. |
| **Slowloris DoS** | `slowhttptest` (12 s) | 1,559 | 1,404 (90.1%) | `SSH-Bruteforce`: 744, `Infilteration`: 660, `Benign`: 155 | High attack detection (90.1%), but 3 s `tcpdump` rotation chops 12 s connections and port `8080` differs from port `80` training flows. |
| **Port Scan** | `nmap -sT` | 58 | 1 (1.7%) | `Benign`: 57, `Infilteration`: 1 | `NF-CSE-CIC-IDS2018` has no `PortScan`/`Probe` class among its 15 labels. |
| **SYN Flood** | `hping3 -S -c 400` | 395 | 1 (0.3%) | `Benign`: 394, `Infilteration`: 1 | `NF-CSE-CIC-IDS2018` flood classes are HTTP/UDP floods (`HOIC`/`LOIC`/`Hulk`), not raw half-open TCP SYNs. |

---

## 7. Automated Tests

Run all **24** automated tests from the repository root:
```bash
pytest -v ids_dashboard/tests/test_api.py badminton_shop/tests/test_shop.py flow_capture/tests/test_pcap_to_nfv2.py badminton_shop/lab_attacks/tests/test_target_guard.py
```

And run the training pipeline synthetic tests from `ids_mtran_project/`:
```bash
python tests/test_data.py
python tests/test_model.py
```

---

## 8. Limitations & Security Notes

* **Flow features, not HTTP payloads**: IDS-MTran inspects flow statistics, not request bodies. Content-level attacks (SQL injection, XSS) require an HTTP-layer WAF/detector (`SQL Injection` test recall is `0.38`, `Brute Force -XSS` is `0.13` in the NF-CSE-CIC-IDS2018 bundle).
* **`L7_PROTO` approximation**: [pcap_to_nfv2.py](flow_capture/pcap_to_nfv2.py) estimates `L7_PROTO` from ports/HTTP prefixes instead of nDPI (`SCHEMA_ANALYSIS.md`).
* **Split difficulty**: `--split paper` uses a random stratified split (matching the paper's sample counts), whereas `--split official` tests on unseen attack distributions (e.g. NSL-KDD `KDDTest+`: `76.77%` vs `99.11%`).
* **Pickle & lab isolation**: `preprocessor.pkl` uses Python `pickle`—only load bundles you trained yourself. Never expose `badminton_shop`, `badminton_attacker`, or an unauthenticated local dashboard to the public internet.

---

## 9. Reference

Xi, C., Wang, H. & Wang, X. *A novel multi-scale network intrusion detection model with transformer.* **Scientific Reports** **14**, 23239 (2024). https://doi.org/10.1038/s41598-024-74214-w
