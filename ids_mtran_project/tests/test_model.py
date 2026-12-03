"""Shape / gradient test for every model at several matrix sizes. Needs torch (run on Colab or locally)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import torch
from ids_mtran.model import MODEL_NAMES, build_model

for side in (8, 16, 24):
    x = torch.rand(4, 1, side, side)
    for name in MODEL_NAMES:
        m = build_model(name, 5, side, d_model=64, n_heads=4, ff_dim=128, n_layers=2, dropout=0.1, channels=32)
        out = m(x)
        assert out.shape == (4, 5), (name, side, out.shape)
        out.sum().backward()
        print(f"OK side={side:2d} {name:13s} params={sum(p.numel() for p in m.parameters()):>9,}")
print("ALL MODEL TESTS PASSED")
