# IDS-MTran Dashboard

FastAPI backend + plain HTML/JS frontend (no npm, no build step) around the models trained with `ids_mtran`.

* **Live Demo** – replays real test-set flows as "live traffic" through the model: threat status banner, live feed with
  confidence and ground-truth check, threats-by-type chart, threat-rate timeline, an *Attack burst* button.
* **Incidents** – ingests live flows (`POST /api/ingest`) from the isolated badminton shop lab and groups attack detections from the same source IP and attack type within a configurable time window into single incidents (e.g. `DoS attacks-Slowloris from 172.28.0.50, 1,200 flows in 30 s, confidence 0.97`).
* **Analyze CSV** – upload a file of flows, get per-flow verdicts, class distribution, flagged-flow table, CSV export.
* **Model Results** – accuracy / precision / recall / F1 / FPS, comparison against CNN/RNN/LSTM/ViT and ablations,
  confusion matrix, loss curve, per-class table.

## 0. See the UI right now (no models needed)
From `ids_dashboard/`:
```bash
pip install -r requirements.txt
IDS_MOCK=1 uvicorn backend.app:app --port 8000
# Windows PowerShell:
# $env:IDS_MOCK=1; uvicorn backend.app:app --port 8000
# Open http://localhost:8000
```
Mock mode uses fake predictions (a banner says so). If `models/` is empty it starts in mock mode automatically.

## 1. Get your real models in
After training (e.g. on `nf_cse_cic_ids2018` for the web-shop demo), each run is a folder such as `nf_cse_cic_ids2018__multi__mtran__paper`.
Copy the folders you want into `ids_dashboard/models/` (keep the folder names). Each needs `model.pt`, `preprocessor.pkl`, `metrics.json`.
Copy the baseline/ablation folders too if you want the comparison table.

Colab cell to bundle them for download:
```python
import shutil; from google.colab import files
shutil.make_archive('/content/ids_bundles', 'zip', OUT); files.download('/content/ids_bundles.zip')
```

## 2. Create demo traffic (once per dataset, for Live Demo)
The Live Demo tab replays raw test rows, so it needs `demo_data/<dataset>.csv`:
```bash
python scripts/make_demo_samples.py --dataset nsl_kdd --root /content/data --out demo_data
```
Use the same `--split`, `--seed`, `--cap_per_class` as the training run. Copy the resulting `demo_data/*.csv` into `ids_dashboard/demo_data/`.

## 3. Run the dashboard
From `ids_dashboard/`:
```bash
uvicorn backend.app:app --port 8000
```
Open http://localhost:8000. Pick a model in the header; Live Demo works for models whose dataset has a file in `demo_data/`.

## 4. Isolated Badminton Shop Lab + Live Attack Detection Demo
The lab runs a FastAPI badminton store (`shop` at `172.28.0.10:8080`) and a `tcpdump` -> NF-CSE-CIC-IDS2018-v2 flow extractor (`capture`) on an `internal: true` Docker bridge (`172.28.0.0/24`, no published host ports, unreachable from outside the machine).

1. **Start the dashboard** (terminal 1, from `ids_dashboard/`):
   ```bash
   uvicorn backend.app:app --port 8000
   # Or with explicit mock mode if models/ is empty:
   # $env:IDS_MOCK=1; uvicorn backend.app:app --port 8000
   ```
2. **Start the isolated shop + flow capture sidecar** (terminal 2, from `badminton_shop/`):
   ```bash
   docker compose up -d --build
   ```
3. **Start the host-side flow forwarder** (terminal 3, from project root):
   ```bash
   python flow_capture/forward_flows.py --dir badminton_shop/captured_flows --url http://127.0.0.1:8000/api/ingest
   ```
   (The capture container writes `.jsonl` flow batches to `badminton_shop/captured_flows/` so `badminton_lab_net` remains strictly `internal: true` with no outbound network access.)
4. **Generate benign traffic and lab-only attacks** (terminal 4, from `badminton_shop/`):
   ```bash
   docker compose --profile attack build attacker
   docker compose --profile attack run --rm attacker --mode benign --target 172.28.0.10
   docker compose --profile attack run --rm attacker --mode scan --target 172.28.0.10
   docker compose --profile attack run --rm attacker --mode slowloris --target 172.28.0.10
   docker compose --profile attack run --rm attacker --mode bruteforce --target 172.28.0.10
   docker compose --profile attack run --rm attacker --mode synflood --target 172.28.0.10
   ```
   The attack script refuses any target outside `172.28.0.0/24`.
5. Open http://localhost:8000 and switch to the **Incidents** tab to inspect grouped detections.
6. Stop the lab when finished:
   ```bash
   docker compose --profile attack down
   ```

## 5. Automated tests
From project root (using the dashboard venv or an environment with `fastapi`, `httpx`, `pandas`, `numpy`, `pytest`):
```bash
pytest -v ids_dashboard/tests/test_api.py badminton_shop/tests/test_shop.py flow_capture/tests/test_pcap_to_nfv2.py badminton_shop/lab_attacks/tests/test_target_guard.py
```

## 6. Cloud deployment (Public URL, without attack lab)
See [DEPLOY.md](DEPLOY.md) for Hugging Face Spaces (Docker), Render (`render.yaml`), and Railway instructions (`IDS_PUBLIC_DEMO=1`).

## API
| Route | Purpose |
|---|---|
| `GET /api/health` | health & mock-mode status |
| `GET /api/models` | list loaded bundles with headline metrics |
| `GET /api/models/{id}/metrics` · `/history` · `/files/{confusion_matrix.png\|loss_curve.png}` | results |
| `GET /api/compare?dataset=&task=&split=` | models on the same dataset/task |
| `POST /api/predict` | `{model, record:{...raw features...}}` -> label + confidence |
| `POST /api/predict/batch` | multipart `model`, `file` (CSV) -> summary + per-flow rows |
| `GET /api/demo/stream?model=&rate=&attack_share=` | Server-Sent Events replay |
| `POST /api/ingest` | `{model?, flows:[{...}]}` -> classify flows & store detections in memory |
| `GET /api/ingest/recent?limit=100` | recent ingested flow detections |
| `POST /api/ingest/clear` | clear in-memory ingested flows and incidents |
| `GET /api/incidents?window_sec=60&min_flows=1` | group attack detections by source IP & time window |

## Limits (say these in your report)
* The model classifies **flow-feature records** (not HTTP payloads or raw packets). Content-level attacks such as SQL injection and XSS are not inspected by the flow model.
* `flow_capture/pcap_to_nfv2.py` matches all 43 non-label columns of `NF-CSE-CIC-IDS2018-v2.csv`, using a port/payload heuristic for `L7_PROTO` instead of nDPI (see `flow_capture/SCHEMA_ANALYSIS.md`).
* One model per dataset: datasets have different columns, so an uploaded CSV (or ingested batch for a real model) must match the selected model's dataset.
* `preprocessor.pkl` is a Python pickle: only load bundles you trained yourself.
* No authentication or rate limiting on the dashboard. Do not expose it to the internet as is.
