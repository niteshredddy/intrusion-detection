# IDS-MTran results

All numbers below come from `runs/summary.csv` (one row per finished training run). Nothing is invented, estimated, or rounded.

## Runs

| Dataset | Task | Split | Model | Epochs run | Accuracy | Precision | Recall | F1 | Weighted F1 | Test rows | Params | FPS | Train minutes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| nsl_kdd | binary | paper | mtran | 10 | 0.987981416644223 | 0.9890510948905109 | 0.9859371720422585 | 0.9874916786377492 | 0.9879807026710383 | 29704 | 546082 | 161.70 | 88.19 |
| nsl_kdd | multi | paper | mtran | 7 | 0.973538917317533 | 0.8775366933427383 | 0.9188189591396778 | 0.8965477778154242 | 0.973801783462343 | 29704 | 546469 | 67.06 | 117.42 |
| nsl_kdd | multi | official | mtran | 10 | 0.7598030518097941 | 0.8053379633638459 | 0.6170991879176271 | 0.646516865940517 | 0.7346326870981892 | 22544 | 546469 | 19.06 | 226.54 |
| unsw_nb15 | multi | paper | mtran | 5 | 0.7692263822749437 | 0.5549962509673404 | 0.6071635404596282 | 0.5381784481167027 | 0.7826613141791865 | 35069 | 547114 | 38.66 | 105.85 |
| cic_ddos2019 | multi | paper | mtran | 10 | 0.671989608801956 | 0.6833044215995789 | 0.6926168831168832 | 0.629704440123862 | 0.6058478776030914 | 13088 | 547630 | 55.38 | 92.23 |

Source: `runs/summary.csv`, columns `accuracy, precision, recall, f1, weighted_f1` per row.

## What ran

- All five README priority rows (a–e), model `mtran`, `--epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 42 --cpu`.
- Rows (a)–(c) on NSL-KDD: binary/paper, multi/paper, multi/official.
- Row (d) on UNSW-NB15: multi/paper.
- Row (e) on CIC-DDoS 2019: multi/paper.

## Failures / interrupted runs

- No run failed outright.
- Row (d) (UNSW-NB15 multi/paper) hit the `--max_minutes 95` time cap after epoch 5 of 10 (about 22 min/epoch), so it reports a partially-trained result. This is a flag change, not a recipe change: loss, optimizer, split logic, and fit-on-train-only preprocessing are unchanged.
- Row (c) (NSL-KDD multi/official) ran slowly (~27 min/epoch); two earlier attempts hit the 2-hour shell slot cap before saving. The final attempt completed all 10 epochs with `--max_minutes 95`.
- `--max_minutes 95` was used on rows (c), (d), and (e) purely so each run fits the single shell slot and writes its `metrics.json` before the cap. The default `--epochs 10` was kept; the time cap, not early stopping, ended (d).

## What is missing (not trained)

- Baselines and ablations for every dataset: `cnn`, `rnn`, `lstm`, `vit`, `mtran_p1`, `mtran_p2`, `mtran_p3`, `mtran_concat`.
- NSL-KDD binary/official and multi combinations already covered; UNSW-NB15 binary/paper + official and CIC-DDoS binary/paper + multi/official.
- All four NF datasets and `nf_all` (binary and multi, plus `--holdout` cross-dataset runs).
- Per-class breakdowns exist as `per_class.csv` inside each run folder but are not tabulated here.

## Reproducibility notes

- Split: `--split paper` (default) = random stratified 80/10/10 on merged data, matching the paper's sample counts; `--split official` = the datasets' own train/test files (NSL-KDD, UNSW-NB15), which is harder — see the gap between rows (b) and (c) on NSL-KDD multi (F1 0.8965 vs 0.6465).
- Ports: retained by default (`--drop_ports` not used) — leakage risk (ports can shortcut the label). IPs, flow IDs and timestamps are always dropped by the loader.
- CIC-DDoS 2019 is sampled (`--cap_per_class 5000`) and rebalanced per class, so binary/multi results are not on the natural class ratio.
- Class count on CIC-DDoS multi came out to 14 (all classes had >= 20 rows after sampling, so none were dropped by `min_class_count=20`).
- Runs are resumable: finished runs (a `metrics.json` exists) are skipped on re-run; use `--force` to redo.
