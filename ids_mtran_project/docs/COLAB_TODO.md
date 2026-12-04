# Colab TODO — GPU runs pending

## Step 2 pending: UNSW-NB15 reruns (epochs=30, patience=5, NO time cap)

Reason: CIC-DDoS reruns (multi + binary) took ~3 hours on this CPU. UNSW-NB15 at ~21 min/epoch × 30 epochs × 2 tasks would add ~10+ hours, exceeding the 6-hour CPU budget. Per Step 2 instructions, these reruns are deferred to Colab GPU.

Current UNSW-NB15 results (from `runs/summary.csv`, epoch 5 time-capped partial):
- multi/paper/mtran: acc=0.7692, F1=0.5382 (time cap at epoch 5)

Colab GPU commands (using colab_runner.ipynb conventions; run in `/content` with data mounted):

```python
# UNSW-NB15 multi-class, paper split, 30 epochs, no time cap
!python -m ids_mtran.train --dataset unsw_nb15 --task multi --model mtran --root /content/data --out /content/ids_mtran_runs --split paper --epochs 30 --patience 5 --batch 512 --cap_per_class 5000 --seed 42

# UNSW-NB15 binary, paper split, 30 epochs, no time cap
!python -m ids_mtran.train --dataset unsw_nb15 --task binary --model mtran --root /content/data --out /content/ids_mtran_runs --split paper --epochs 30 --patience 5 --batch 512 --cap_per_class 5000 --seed 42
```

Expected runtime on GPU: much faster than CPU; both should complete well within a Colab session.

## Step 3 pending (optional GPU): seeds 43 and 44 on NSL-KDD multi-class

CPU-estimated: mtran/cnn/p3 × 2 seeds ≈ 90 minutes — small enough for CPU but also runnable on Colab.

```python
!python -m ids_mtran.train --dataset nsl_kdd --task multi --model mtran --root /content/data --out /content/ids_mtran_runs --split paper --epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 43 --force
!python -m ids_mtran.train --dataset nsl_kdd --task multi --model mtran --root /content/data --out /content/ids_mtran_runs --split paper --epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 44 --force
!python -m ids_mtran.train --dataset nsl_kdd --task multi --model mtran_p3 --root /content/data --out /content/ids_mtran_runs --split paper --epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 43 --force
!python -m ids_mtran.train --dataset nsl_kdd --task multi --model mtran_p3 --root /content/data --out /content/ids_mtran_runs --split paper --epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 44 --force
!python -m ids_mtran.train --dataset nsl_kdd --task multi --model cnn --root /content/data --out /content/ids_mtran_runs --split paper --epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 43 --force
!python -m ids_mtran.train --dataset nsl_kdd --task multi --model cnn --root /content/data --out /content/ids_mtran_runs --split paper --epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 44 --force
```

## Step 4 pending: nf_cse_cic_ids2018 three variants

All features / --drop_ports / --drop_ports + live-compatible subset, binary and multi. CPU time unknown; time one epoch first.

```python
!python -m ids_mtran.train --dataset nf_cse_cic_ids2018 --task binary --model mtran --root /content/data --out /content/ids_mtran_runs --split paper --epochs 10 --patience 5 --batch 512 --cap_per_class 5000 --seed 42 --drop_ports --drop_cols L7_PROTO,DNS_QUERY_ID,DNS_QUERY_TYPE,DNS_TTL_ANSWER,FTP_COMMAND_RET_CODE,MIN_TTL,MAX_TTL
```
