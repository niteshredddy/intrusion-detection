# Notes for Agent B (`ids_mtran_project/` & `ids_dashboard/ids_mtran/`)

## 1. `_load_nf` in `ids_mtran/data.py` crashes on `NF-CSE-CIC-IDS2018.zip` (and likely other `NF-*` v2 zips)

- **File**: `ids_mtran/data.py` lines 74–82 (`_iter_csv_chunks`) and 180–192 (`_load_nf`)
- **What happens**: `NF-CSE-CIC-IDS2018.zip` contains two `.csv` files:
  1. `b3427ed8ad063a09_MOHANAD_A4706/data/NF-CSE-CIC-IDS2018-v2.csv` (the flow records, with `Label` and `Attack` columns)
  2. `b3427ed8ad063a09_MOHANAD_A4706/data/NetFlow_v2_Features.csv` (a 43-row feature glossary with columns `Feature,Description` and **no** `Label` or `Attack` column)
- Because `_iter_csv_chunks` yields every `.csv` member in the zip (only filtering `__macosx`), `_load_nf` reads `NetFlow_v2_Features.csv` and raises `KeyError: 'label'` on line 187 (`ch[cols["label"]]`).
- **Suggested fix**: In `_load_nf` (or `_iter_csv_chunks`), skip metadata/feature dictionary CSVs such as `NetFlow_v2_Features.csv` (or skip chunks that have neither `"attack"` nor `"label"` in `cols`).
