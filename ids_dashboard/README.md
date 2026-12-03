# IDS-MTran Dashboard

FastAPI backend + plain HTML/JS frontend (no npm, no build step) around the models trained with `ids_mtran`.

* **Live Demo** – replays real test-set flows as "live traffic" through the model: threat status banner, live feed with
  confidence and ground-truth check, threats-by-type chart, threat-rate timeline, an *Attack burst* button.
* **Analyze CSV** – upload a file of flows, get per-flow verdicts, class distribution, flagged-flow table, CSV export.
* **Model Results** – accuracy / precision / recall / F1 / FPS, comparison against CNN/RNN/LSTM/ViT and ablations,
  confusion matrix, loss curve, per-class table.

## 0. See the UI right now (no models needed)
```bash
pip install -r requirements.txt
IDS_MOCK=1 uvicorn backend.app:app --port 8000        # Windows PowerShell:  $env:IDS_MOCK=1; uvicorn backend.app:app --port 8000
# open http://localhost:8000
```
Mock mode uses fake predictions (a banner says so). If `models/` is empty it starts in mock mode automatically.

## 1. Get your real models in
After training in Colab, each run is a folder in `MyDrive/ids_mtran_runs/` (e.g. `nsl_kdd__multi__mtran__paper`).
Copy the folders you want into `models/` (keep the folder names). Each needs `model.pt`, `preprocessor.pkl`, `metrics.json`.
Copy the baseline/ablation folders too if you want the comparison table.

Colab cell to bundle them for download:
```python
import shutil; from google.colab import files
shutil.make_archive('/content/ids_bundles', 'zip', OUT); files.download('/content/ids_bundles.zip')
```

## 2. Create demo traffic (once per dataset)
The live demo replays raw test rows, so it needs them. In Colab (where the datasets are), from the training project folder:
```bash
python scripts/make_demo_samples.py --dataset nsl_kdd --root /content/data --out /content/demo_data
```
Use the same `--split`, `--seed`, `--cap_per_class` as the training run. Copy the resulting `demo_data/*.csv` into this project's `demo_data/`.

## 3. Run
```bash
uvicorn backend.app:app --port 8000
```
Open http://localhost:8000. Pick a model in the header; the Live Demo works for models whose dataset has a file in `demo_data/`.

## API
| Route | Purpose |
|---|---|
| `GET /api/models` | list loaded bundles with headline metrics |
| `GET /api/models/{id}/metrics` · `/history` · `/files/{confusion_matrix.png\|loss_curve.png}` | results |
| `GET /api/compare?dataset=&task=&split=` | models on the same dataset/task |
| `POST /api/predict` | `{model, record:{...raw features...}}` -> label + confidence |
| `POST /api/predict/batch` | multipart `model`, `file` (CSV) -> summary + per-flow rows |
| `GET /api/demo/stream?model=&rate=&attack_share=` | Server-Sent Events replay |

## Limits (say these in your report)
* The model classifies **flow-feature records** (e.g. NSL-KDD's 41 fields), not raw packets. Real live capture would need a flow
  extractor (e.g. CICFlowMeter) in front of it; the demo replays recorded flows.
* One model per dataset: datasets have different columns, so a CSV must match the selected model's dataset.
* `preprocessor.pkl` is a Python pickle: only load bundles you trained yourself.
* No authentication or rate limiting. Do not expose it to the internet as is.
