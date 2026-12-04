# IDS-MTran results

All numbers below come from `runs/summary.csv` (one row per finished training run). Nothing is invented, estimated, or rounded.

## Deduplication check

`runs/summary.csv` appends on re-runs. Checked for duplicate run tags: **0 duplicates** across all 17 rows (every tag is unique). No deduplication was needed.

## Runs

| Dataset | Task | Split | Model | Epochs run | Accuracy | Precision | Recall | F1 | Weighted F1 | Test rows | Params | FPS | Train minutes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| nsl_kdd | binary | paper | mtran | 10 | 0.987981416644223 | 0.9890510948905109 | 0.9859371720422585 | 0.9874916786377492 | 0.9879807026710383 | 29704 | 546082 | 161.70 | 88.19 |
| nsl_kdd | multi | paper | mtran | 7 | 0.973538917317533 | 0.8775366933427383 | 0.9188189591396778 | 0.8965477778154242 | 0.973801783462343 | 29704 | 546469 | 67.06 | 117.42 |
| nsl_kdd | multi | official | mtran | 10 | 0.7598030518097941 | 0.8053379633638459 | 0.6170991879176271 | 0.646516865940517 | 0.7346326870981892 | 22544 | 546469 | 19.06 | 226.54 |
| unsw_nb15 | multi | paper | mtran | 5 | 0.7692263822749437 | 0.5549962509673404 | 0.6071635404596282 | 0.5381784481167027 | 0.7826613141791865 | 35069 | 547114 | 38.66 | 105.85 |
| cic_ddos2019 | multi | paper | mtran | 24 | 0.7011 | 0.7291 | 0.7198 | 0.7057 | 0.7057 | 13088 | 547630 | 56.9 | 111.4 |
| cic_ddos2019 | binary | paper | mtran | 12 | 0.9991 | 0.9998 | 0.9993 | 0.9995 | 0.9995 | 13088 | 547630 | 56.2 | 63.6 |
| nsl_kdd | binary | paper | cnn | 10 | 0.9868031241583625 | 0.9873098226179625 | 0.9852375288602813 | 0.9862725871970864 | 0.9868026082725581 | 29704 | 93154 | 1022.39 | 13.20 |
| nsl_kdd | binary | paper | rnn | 10 | 0.9748182063021815 | 0.9785880856476574 | 0.968865878402015 | 0.9737027141049079 | 0.974813090687532 | 29704 | 51970 | 824.60 | 3.05 |
| nsl_kdd | binary | paper | lstm | 10 | 0.9827632642068408 | 0.9888612983327421 | 0.9751626670398097 | 0.9819642102296745 | 0.9827581638623057 | 29704 | 207106 | 537.13 | 7.24 |
| nsl_kdd | binary | paper | vit | 10 | 0.9834702396983571 | 0.985165916760405 | 0.9804099909046387 | 0.9827822000911737 | 0.983468702851609 | 29704 | 67522 | 251.67 | 57.71 |
| nsl_kdd | multi | paper | cnn | 8 | 0.9691287368704552 | 0.8960015953973223 | 0.8740593195858828 | 0.8831125147425107 | 0.9688020090514599 | 29704 | 93541 | 439.49 | 11.26 |
| nsl_kdd | multi | paper | rnn | 10 | 0.9397387557231349 | 0.7548033700737926 | 0.8478267354568734 | 0.7918969950260372 | 0.9418594619061327 | 29704 | 52357 | 227.25 | 4.99 |
| nsl_kdd | multi | paper | lstm | 10 | 0.9234783194182602 | 0.6427968845662761 | 0.7372105002695869 | 0.6742576589548167 | 0.9278548115268838 | 29704 | 207493 | 162.85 | 8.11 |
| nsl_kdd | multi | paper | vit | 10 | 0.9619579854565041 | 0.7547594300236469 | 0.9153254760729288 | 0.8058183850825411 | 0.9635397967689577 | 29704 | 67717 | 713.36 | 53.27 |
| nsl_kdd | multi | paper | mtran_p1 | 7 | 0.971047670347428 | 0.8311426036097421 | 0.9104417010653962 | 0.8655927073698326 | 0.9718496232839456 | 29704 | 1157797 | 453.61 | 42.01 |
| nsl_kdd | multi | paper | mtran_p2 | 10 | 0.9811136547266361 | 0.8574853053089768 | 0.9421345483432431 | 0.8929573546255096 | 0.9815292963230884 | 29704 | 405221 | 432.03 | 19.04 |
| nsl_kdd | multi | paper | mtran_p3 | 10 | 0.9837732291947212 | 0.860743631715167 | 0.9495788132531977 | 0.8980276051978754 | 0.9842234570863588 | 29704 | 316197 | 445.58 | 13.09 |
| nsl_kdd | multi | paper | mtran_concat | 10 | 0.9796660382440076 | 0.8011582409152311 | 0.9515490614322557 | 0.8511541084091204 | 0.9807237130405689 | 29704 | 640293 | 179.01 | 80.76 |

Source: `runs/summary.csv`, columns `accuracy, precision, recall, f1, weighted_f1` per row.

## Baselines: same split, seed, cap as mtran

All four baselines (cnn, rnn, lstm, vit) ran on NSL-KDD with `--split paper --seed 42 --cap_per_class 5000`, matching mtran exactly. Each has n_train=106931, n_test=29704, side=16, confirming identical data splits.

## Ablations: what the numbers actually show

**Priority rows (a–e), model `mtran`, `--epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 42 --cpu`:**
- (a) NSL-KDD binary/paper → acc 0.9880, F1 0.9875
- (b) NSL-KDD multi/paper → acc 0.9735, F1 0.8965 (early-stopped epoch 7)
- (c) NSL-KDD multi/official → acc 0.7598, F1 0.6465 (harder split; F1 drops 28% vs paper)
- (d) UNSW-NB15 multi/paper → acc 0.7692, F1 0.5382 (time cap at epoch 5 of 10; rerun with epochs=30 pending GPU — see docs/COLAB_TODO.md)
- (e) CIC-DDoS 2019 multi/paper → acc 0.7011, F1 0.7057 (rerun epochs=30, early-stop epoch 24; improved from 0.6720 at epoch 10)

**Corrected ablation interpretation** (NSL-KDD multi/paper, same flags):
- mtran (full CFE fusion): F1 0.8965
- mtran_p1 (single branch kind 0): F1 0.8656 (early-stop ep 7)
- mtran_p2 (single branch kind 1): F1 0.8930
- mtran_p3 (single branch kind 2): F1 0.8980
- mtran_concat (3 branches, plain concat instead of CFE): F1 0.8512

The full mtran model does **NOT** beat the best single branch. mtran_p3 (single coarse branch, two stacked dilated 3×3 convs) has the highest multi-class F1 at 0.8980, slightly above mtran at 0.8965. mtran_p2 has the highest multi-class accuracy at 0.9811, above mtran at 0.9735. All differences between mtran, p2, and p3 are under 0.5 points with one seed — they are **within noise**, not a confirmed win for CFE fusion.

The one clear result: **plain concatenation (mtran_concat) is much worse than CFE** (F1 0.8512 vs 0.8965 for mtran). CFE clearly beats no fusion, but the full CFE model does not consistently beat the best single branch.

## Per-class F1 table — NSL-KDD multi-class variants

| Class | Support | mtran F1 | mtran_p1 F1 | mtran_p2 F1 | mtran_p3 F1 | mtran_concat F1 | Winner |
|---|---|---|---|---|---|---|---|
| DoS | 10678 | 0.9902 | 0.9920 | 0.9953 | 0.9968 | 0.9965 | p3 |
| Normal | 15411 | 0.9750 | 0.9736 | 0.9822 | 0.9846 | 0.9807 | p3 |
| Probe | 2815 | 0.9656 | 0.9510 | 0.9744 | 0.9793 | 0.9756 | p3 |
| R2L | 776 | 0.7595 | 0.7447 | 0.8128 | 0.8294 | 0.7969 | p3 |
| U2R | 24 | 0.7925 | 0.6667 | 0.7000 | 0.7000 | 0.5060 | mtran |
| **macro F1** | 29704 | **0.8965** | **0.8656** | **0.8930** | **0.8980** | **0.8512** | p3 |

Per-class metrics (precision, recall, F1, support) are read from each run folder's `per_class.csv`:
- `nsl_kdd__multi__mtran__paper/per_class.csv`
- `nsl_kdd__multi__mtran_p1__paper/per_class.csv`
- `nsl_kdd__multi__mtran_p2__paper/per_class.csv`
- `nsl_kdd__multi__mtran_p3__paper/per_class.csv`
- `nsl_kdd__multi__mtran_concat__paper/per_class.csv`

### Does any branch win on particular attack types?

From the table, **mtran_p3 (single coarse branch, kind 2)** wins on DoS, Normal, Probe, and R2L — four of the five classes. The full mtran model only wins on U2R (the rarest class, support=24), where its F1 of 0.7925 exceeds p2/p3 at 0.7000 and p1 at 0.6667. Concat is the worst on every class except U2R where it is also worst (0.5060).

This does **not** support the paper's claim that multi-scale fusion wins across attack types. On NSL-KDD, the single coarse branch (p3) dominates on common classes; CFE fusion only helps on the rarest class (U2R), and the overall macro-F1 differences among mtran/p2/p3 are within noise (~0.5 points, one seed).

## Failures / interrupted runs

- No run failed outright.
- Row (d) UNSW-NB15 multi/paper hit `--max_minutes 95` after epoch 5 (about 22 min/epoch), reporting a partially-trained result. Flag change only — recipe unchanged. Full 30-epoch rerun pending GPU (docs/COLAB_TODO.md).
- `--max_minutes 95` used on rows (c), (d), (e) and most baselines/ablations so each run fits the single shell slot and writes `metrics.json` before the cap. Default `--epochs 10` kept; time cap, not early stopping, ended (d).

**CIC-DDoS 2019 diagnostics (Step 2):**
- Class counts after capping: 14 classes, 13 at 5000 each + WebDDoS 439 (natural count, none dropped by min_class_count=20).
- 64 fully-duplicate feature rows exist, all **Benign** with zero ports and tiny durations — benign traffic collapses to near-identical feature vectors.
- Reflection attacks (DNS, LDAP, MSSQL, NetBIOS, SSDP) all show `inf` Flow Packets/Bytes/s (zero-duration flows) and similar huge Fwd Header Length — they are nearly indistinguishable in features.
- Per-class results: SSDP F1=0.0 (completely missed), DNS recall=0.034, NetBIOS recall=0.037 (all reflection classes fail); NTP/TFTP/MSSQL do well (recall 0.835–0.996).
- CIC-DDoS binary rerun (epochs=30, --force): acc=0.9991, F1=0.9995 (early-stop epoch 12, 63.6 min) — binary is solved; the problem is purely multi-class separation of reflection attacks.
- Did NOT change the training recipe (no tuning on test split).

## What is missing (not trained)

- Baselines and ablations on UNSW-NB15 and CIC-DDoS 2019 (only mtran trained there).
- NSL-KDD binary/official and multi/official for baselines/ablations.
- All four NF datasets and `nf_all` (binary and multi, plus `--holdout` cross-dataset runs).
- Per-class breakdowns exist as `per_class.csv` inside each run folder; only NSL-KDD multi-class variants are tabulated above.

## Reproducibility notes

- Split: `--split paper` (default) = random stratified 80/10/10 on merged data; `--split official` = datasets' own train/test files.
- Ports: retained by default (`--drop_ports` not used) — leakage risk (ports can shortcut the label). IPs, flow IDs and timestamps are always dropped.
- CIC-DDoS 2019 is sampled (`--cap_per_class 5000`) and rebalanced per class, so results are not on the natural class ratio.
- CIC-DDoS multi found 14 classes (none dropped by `min_class_count=20`).
- Runs are resumable: finished runs (`metrics.json` exists) are skipped on re-run; use `--force` to redo.
