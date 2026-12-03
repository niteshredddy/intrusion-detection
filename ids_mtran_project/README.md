# IDS-MTran – multi-scale Transformer intrusion detection

Re-implementation of *"A novel multi-scale network intrusion detection model with transformer"* (Sci. Rep. 14:23239, 2024)
for seven datasets: **NSL-KDD, UNSW-NB15, CIC-DDoS 2019, NF-BoT-IoT, NF-ToN-IoT, NF-UNSW-NB15, NF-CSE-CIC-IDS2018**
(plus `nf_all`, the four NetFlow sets combined, for cross-dataset testing).

## Layout
```
ids_mtran/data.py      loaders (reads zips in place), uniform per-class sampling, splits, Preprocessor
ids_mtran/model.py     IDSMTran (conv branches -> PwP -> Transformer encoders -> CFE) + CNN/RNN/LSTM/ViT baselines
ids_mtran/train.py     one run: focal loss, Adam, early stopping, metrics, plots, FPS
ids_mtran/run_all.py   loop over datasets x tasks x models, results -> runs/summary.csv
notebooks/colab_runner.ipynb   end-to-end Colab notebook (mounts Drive, runs everything)
tests/                 synthetic-data tests (data pipeline, model shapes, 2-epoch smoke training)
```

## Run on Colab (recommended: GPU + reads your Drive directly)
Open `notebooks/colab_runner.ipynb` in Colab, set the runtime to GPU, run top to bottom.

## Run locally / in Antigravity
```bash
pip install -r requirements.txt
python tests/test_data.py && python tests/test_model.py        # sanity checks, no real data needed
python -m ids_mtran.train --dataset nsl_kdd --task multi --root ./data --epochs 30
python -m ids_mtran.run_all --root ./data --suite main --datasets nsl_kdd unsw_nb15
python -m ids_mtran.run_all --root ./data --suite ablation --datasets nsl_kdd --tasks multi
python -m ids_mtran.train --dataset nf_all --task binary --holdout nf_ton_iot --root ./data   # cross-dataset
```
`./data` must contain the files exactly as they are in your Drive folder (zips stay zipped).

## Models (`--model`)
`mtran` (full) · `mtran_p1/p2/p3` (single-branch ablation) · `mtran_concat` (no CFE) · `cnn` · `rnn` · `lstm` · `vit`

## What follows the paper, and what I had to choose
Follows the paper: one-hot -> 3σ outliers -> min-max -> zero-pad -> square matrix; three conv branches (1×1; 1×1 + dilated 3×3;
1×1 + two stacked dilated 3×3); PwP (avg-pool -> up-sample -> patches, low-level patches fused into higher-level ones);
one Transformer encoder per branch (2 stacked layers, sinusoidal PE); CFE (cross up/down-sampling, concat, 1×1 conv, distil, three
linear layers); focal loss; Adam β=(0.99, 0.9999), lr 1e-3, batch 512, 100 epochs, early stopping.

Not specified in the paper, so my defaults (all CLI flags): patch sizes (2, 4, 8), 32 conv channels, d_model 64, 4 heads, FFN 128,
dropout 0.1, focal γ=2, α = inverse-frequency^0.5, early-stop patience 10 on validation macro-F1. The matrix side is rounded up to a
multiple of 8. Expect to tune these; your numbers will not exactly match the paper's.

## Things to know before trusting a number
1. **Split.** The paper's sample counts (Fig. 5) equal NSL-KDD Train+Test *merged* (148,517) and the UNSW-NB15 *training file only*
   (175,341), so the 99% results most likely come from a random split of merged data. `--split paper` (default) does that.
   `--split official` uses the datasets' own train/test files; on NSL-KDD's KDDTest+ expect far lower accuracy for every model
   (it contains attack variants absent from training).
2. **No leakage in preprocessing:** scaler, outlier bounds and one-hot vocab are fit on the train split only.
3. **Outliers:** `--outlier clip` clips to μ±3σ (paper step 2). On heavy-tailed flow features this can erase real attack signal;
   compare with `--outlier none`.
4. **Large sets are sampled.** CIC-DDoS and NF-* use an exact uniform reservoir of `--cap_per_class` (default 20,000) rows per class,
   which also rebalances them. Binary results on those sets therefore are not on the natural class ratio.
5. **Shortcut features.** Ports and IPs can leak the label in these datasets. IPs/flow IDs/timestamps are always dropped; add
   `--drop_ports` to drop port columns too.
6. **NF cross-dataset runs** use binary labels only, since attack names differ between the NF sets.
7. Every run writes to `runs/<dataset>__<task>__<model>__<split>/`: `metrics.json`, `per_class.csv`, `history.csv`,
   `confusion_matrix.png`, `loss_curve.png`, `model.pt`, `preprocessor.pkl`; `runs/summary.csv` collects all runs.
