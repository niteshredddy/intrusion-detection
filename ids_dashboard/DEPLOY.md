# Deploying the IDS-MTran Dashboard to a Public URL

For safety, cloud deployments run with `IDS_PUBLIC_DEMO=1` and `IDS_WATCH_CAPTURES=0`:
- All **34 trained models** and **4 dataset demo replays** (`Live Demo`, `Analyze CSV`, `Model Results`) work normally.
- The isolated `badminton_shop` Docker lab and attack tools (`POST /api/lab/action`) are disabled (`403`).

Total size of `ids_dashboard/models/` + `ids_dashboard/demo_data/` is **~51.5 MB**.

---

## Option 1: Hugging Face Spaces (Free, 16 GB RAM, 2 vCPU, Docker)

1. Create a new Space at https://huggingface.co/new-space:
   - **SDK**: `Docker` (Blank)
   - **Hardware**: `CPU basic · 2 vCPU · 16 GB` (free)
2. Clone the Space repo locally and copy `ids_dashboard/` contents into it (including `models/` and `demo_data/`):
   ```bash
   git clone https://huggingface.co/spaces/<your-user>/<your-space>
   cd <your-space>
   # Copy backend/, frontend/, ids_mtran/, models/, demo_data/, Dockerfile, .dockerignore
   git lfs install
   git lfs track "*.pt" "*.pkl" "*.png"
   git add .
   git commit -m "Deploy IDS-MTran dashboard"
   git push
   ```
   HF Spaces automatically builds `Dockerfile` and serves it on port `7860`.

---

## Option 2: Render (via `render.yaml`)

> Note: `.gitignore` ignores `ids_dashboard/models/` and `ids_dashboard/demo_data/*.csv` by default. For Git-connected cloud deploys, either force-add them on a deployment branch (`git add -f ids_dashboard/models ids_dashboard/demo_data`) or push the Docker image directly.

1. Push the repository (with `models/` and `demo_data/` on your deploy branch) to GitHub.
2. In Render Dashboard -> **New +** -> **Blueprint**, select your repo (Render reads `render.yaml`).
3. Render builds `ids_dashboard/Dockerfile` and exposes `https://<service>.onrender.com`.
   *(Use a Starter/Standard instance with >= 1 GB RAM because loading PyTorch + models needs ~600–900 MB RAM.)*

---

## Option 3: Railway

1. Install Railway CLI (`npm i -g @railway/cli`) and run inside `ids_dashboard/`:
   ```bash
   cd ids_dashboard
   railway login
   railway init
   railway up
   ```
2. Railway detects `ids_dashboard/Dockerfile` automatically (`IDS_PUBLIC_DEMO=1`), and `railway domain` generates your public `https://...up.railway.app` URL.

---

## Local Test of the Cloud Container Image

```bash
cd ids_dashboard
docker build -t ids-mtran-dashboard .
docker run --rm -p 127.0.0.1:7860:7860 ids-mtran-dashboard
# Open http://127.0.0.1:7860
```
