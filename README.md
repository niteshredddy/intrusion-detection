# IDS-MTran: Multi-Scale Transformer Network Intrusion Detection

A deep-learning Intrusion Detection System (IDS) that classifies network traffic as normal or as a specific attack type,
plus a dashboard that shows its detections live. It re-implements and extends the paper
*"A novel multi-scale network intrusion detection model with transformer"* (Xi, Wang & Wang, *Scientific Reports* 14:23239, 2024).

| | |
|---|---|
| **Category** | Cyber security |
| **Stack** | Python, PyTorch, NumPy, pandas, scikit-learn, Matplotlib, FastAPI, HTML/JS, Chart.js |
| **Training** | Google Colab (GPU) |
| **Development** | Antigravity |
| **Mentor** | Paramesh |

---

## 1. What the project does

Network traffic is summarised as **flow records** (duration, bytes, packet counts, flags and so on). The system:

1. **Preprocesses** each record: one-hot encodes text fields, handles outliers (3σ), min-max normalises, zero-pads, and reshapes it into a square matrix.
2. **Extracts multi-scale features** with three parallel convolution branches (1×1; 1×1 + dilated 3×3; 1×1 + two stacked dilated 3×3).
3. **Enhances and patches** each branch with *Patching with Pooling* (PwP). Low-level patches are fused into higher-level ones.
4. **Models each scale with a Transformer encoder** (multi-head self-attention, sinusoidal positional encoding).
5. **Fuses the scales** with *Cross Feature Enrichment* (CFE) and classifies the flow with three linear layers.
6. Trains with **focal loss** to cope with the heavy class imbalance (normal traffic far outnumbers attacks).

Two kinds of task are supported: **binary** (normal vs attack) and **multi-class** (which attack type).

The idea behind the paper is that attacks leave traces at different scales. Fine scales show short bursts and packet-size changes, and coarse scales show overall trends. A single-scale model misses some of them.

---

## 2. Project components

```
project/
├── ids_mtran_project/        TRAINING PIPELINE (runs on Colab or locally)
│   ├── ids_mtran/
│   │   ├── data.py           loaders, sampling, splits, preprocessing
│   │   ├── model.py          IDS-MTran + CNN / RNN / LSTM / ViT baselines
│   │   ├── train.py          training, evaluation, plots, FPS, saves a run folder
│   │   └── run_all.py        loop over datasets x tasks x models
│   ├── notebooks/colab_runner.ipynb
│   └── tests/                synthetic-data tests
│
└── ids_dashboard/            DASHBOARD (runs locally, CPU is enough)
    ├── backend/              FastAPI: model registry, prediction, live stream
    ├── frontend/             single-page UI (no build step)
    ├── scripts/make_demo_samples.py
    ├── models/               <- trained run folders go here
    └── demo_data/            <- replay traffic goes here
```

### 2.1 Training pipeline
Reads the datasets directly from Google Drive (zips are read in place) and trains any combination of dataset, task and model.
Large datasets are sampled with a uniform per-class sample (`--cap_per_class`) instead of being loaded whole.
Each run writes a **run folder**:

| File | Purpose |
|---|---|
| `model.pt` | best weights (best validation macro-F1) |
| `preprocessor.pkl` | fitted preprocessing (one-hot vocabulary, scaling, matrix size) |
| `metrics.json`, `per_class.csv`, `history.csv` | results and settings |
| `confusion_matrix.png`, `loss_curve.png` | plots |

`runs/summary.csv` collects one row per run, and finished runs are skipped on re-run (`--force` redoes them).

### 2.2 Dashboard
* **Live Demo**: replays real test-set flows through the model as simulated live traffic, with a status banner (NORMAL / ELEVATED / UNDER ATTACK),
  live counters, threats-by-type chart, threat-rate timeline and an "Attack burst" button.
* **Analyze CSV**: upload a file of flows, get a verdict per flow, a class distribution and a CSV export.
* **Model Results**: metrics, comparison against the baselines and ablations, confusion matrix, loss curve and per-class table.
* **Mock mode** (`IDS_MOCK=1`) previews the whole UI before any model is trained. Its predictions are fake and it says so.

---

## 3. Datasets

| Dataset | Used for | Notes |
|---|---|---|
| NSL-KDD | paper benchmark | 5 classes (Normal, DoS, Probe, R2L, U2R) |
| UNSW-NB15 | paper benchmark | 10 classes |
| CIC-DDoS 2019 | paper benchmark | DDoS attack types; sampled |
| NF-BoT-IoT, NF-ToN-IoT, NF-UNSW-NB15, NF-CSE-CIC-IDS2018 | extension | NetFlow format with one shared schema; enables cross-dataset testing |

`nf_all` combines the four NetFlow sets. With `--holdout`, it trains on three and tests on the fourth.

---

## 4. Quick start

### Train (Colab)
1. Open `ids_mtran_project/notebooks/colab_runner.ipynb` in Colab and set the runtime to GPU.
2. Run it top to bottom. It mounts Drive, runs the tests, finds your data, and trains.
3. Results are saved to `MyDrive/ids_mtran_runs/`.

Or from a terminal:
```bash
pip install -r requirements.txt
python -m ids_mtran.train --dataset nsl_kdd --task multi --root ./data --epochs 30
python -m ids_mtran.run_all --root ./data --suite main --datasets nsl_kdd unsw_nb15
python -m ids_mtran.run_all --root ./data --suite ablation --datasets nsl_kdd --tasks multi
python -m ids_mtran.train --dataset nf_all --task binary --holdout nf_ton_iot --root ./data
```

### Run the dashboard (Antigravity / local)
```bash
cd ids_dashboard
pip install -r requirements.txt
IDS_MOCK=1 uvicorn backend.app:app --port 8000     # UI preview with fake predictions
# real models: copy run folders into models/, demo CSVs into demo_data/, then
uvicorn backend.app:app --port 8000                # open http://localhost:8000
```
Create demo traffic once per dataset (in Colab, where the data is):
```bash
python scripts/make_demo_samples.py --dataset nsl_kdd --root /content/data --out demo_data
```

---

## 5. Models compared

`mtran` (full), `mtran_p1 / p2 / p3` (single-branch ablation), `mtran_concat` (three branches without CFE),
and the baselines `cnn`, `rnn`, `lstm`, `vit` (single-scale Transformer).

Metrics: accuracy, precision, recall, F1, per-class results, confusion matrix, inference speed (FPS) and parameter count.

---

## 6. Results

*Fill this in from `runs/summary.csv` after training.*

| Dataset | Task | Split | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| NSL-KDD | binary | paper | | | | |
| NSL-KDD | multi | paper | | | | |
| NSL-KDD | multi | official | | | | |
| UNSW-NB15 | multi | paper | | | | |
| CIC-DDoS 2019 | multi | paper | | | | |

The paper reports above 99% accuracy on its three datasets. Compare honestly and explain any gap.

---

## 7. Important notes and limitations

* **The split matters.** The paper's sample counts match NSL-KDD train and test merged and the UNSW-NB15 training file only, so its results most likely come from a random split.
  `--split paper` (default) does the same. `--split official` uses the datasets' own train and test files, which is much harder.
  Report both.
* **Not everything is specified in the paper.** Patch sizes, embedding size, number of heads and the focal-loss settings are my choices, so your numbers won't match the paper exactly.
* **3σ clipping can hurt** on heavy-tailed traffic features. Compare `--outlier clip` with `--outlier none`.
* **Large datasets are sampled and rebalanced**, so binary results on them are not on the natural class ratio.
* **Ports can leak the label.** IPs, flow IDs and timestamps are always dropped; `--drop_ports` also drops port columns.
* **Flow features, not packets.** The model classifies flow records. Capturing live traffic needs a flow extractor (for example CICFlowMeter) in front of it. The dashboard demo replays recorded flows.
* **One model per dataset.** The datasets have different columns, so an uploaded CSV must match the selected model's dataset.
* **Attack names come from training labels.** The model can only name attacks it was trained on.
* **Content-level attacks** such as SQL injection and XSS are mostly invisible in flow features. Detecting them needs a request-level detector.
* **Security of the dashboard.** `preprocessor.pkl` is a Python pickle, so load only bundles you trained yourself. There is no authentication; don't expose it to the internet.

---

## 8. Status and roadmap

| Item | Status |
|---|---|
| Data loading and preprocessing for all seven datasets | Done, tested on synthetic data |
| IDS-MTran model, baselines and ablations | Written; shape tests run on Colab |
| Training, evaluation, plots, resume support | Done |
| Colab notebook | Done |
| Dashboard (API, live demo, CSV analysis, results) | Done; tested in mock mode only |
| Training on the real datasets | In progress |
| Results table and report | To do |
| `predict.py` (classify a CSV from the command line) | To do |
| Badminton e-commerce demo site with live attack detection | Planned (see below) |

### Planned: attack detection for a live web shop
A small badminton shop is built in an isolated lab. Its traffic is captured and converted to flows. The model classifies each flow, and the dashboard groups
detections from the same source into an incident ("Slowloris-type attack from 10.0.0.5, 1,200 flows in 30 seconds"). Attacks for the demo are generated only in that isolated lab, against the shop you own.
NF-CSE-CIC-IDS2018 is the most relevant training set because it contains web-oriented attacks. An optional second detector for SQL injection and XSS would read the request content.
Expect lower accuracy on the shop's own traffic than on the benchmark datasets, and measure it.

---

## 9. Reference

Xi, C., Wang, H. & Wang, X. A novel multi-scale network intrusion detection model with transformer. *Sci. Rep.* **14**, 23239 (2024).
https://doi.org/10.1038/s41598-024-74214-w
