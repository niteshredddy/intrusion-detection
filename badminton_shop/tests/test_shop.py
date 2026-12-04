"""Unit tests for the isolated badminton shop FastAPI application."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

SHOP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SHOP_DIR))

from app.main import app  # noqa: E402


def test_storefront_products_cart_and_login():
    client = TestClient(app)

    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True

    r = client.get("/")
    assert r.status_code == 200
    assert "Yonex Astrox 99 Pro" in r.text

    r = client.get("/api/products", params={"q": "shuttle"})
    assert r.status_code == 200
    assert len(r.json()["products"]) >= 1

    # Invalid form login returns 200 with error text (standard HTML form for Hydra http-post-form)
    bad = client.post("/login", data={"username": "alice", "password": "wrong"}, follow_redirects=False)
    assert bad.status_code == 200
    assert "Invalid username or password" in bad.text

    # Invalid JSON login returns 401
    bad_json = client.post(
        "/login",
        data={"username": "alice", "password": "wrong"},
        headers={"Accept": "application/json"},
    )
    assert bad_json.status_code == 401

    # Valid login sets session and redirects
    ok = client.post("/login", data={"username": "alice", "password": "badminton123"}, follow_redirects=False)
    assert ok.status_code == 303

    # Add to cart, check API cart, checkout
    add = client.post("/cart/add", data={"product_id": "astrox-99", "qty": "2"}, follow_redirects=False)
    assert add.status_code == 303

    cart = client.get("/api/cart").json()
    assert cart["user"] == "alice"
    assert cart["total_qty"] == 2
    assert cart["subtotal"] == 498.0

    chk = client.post("/cart/checkout", follow_redirects=False)
    assert chk.status_code == 303
    assert "ORD-" in chk.headers["location"]

    cart_after = client.get("/api/cart").json()
    assert cart_after["total_qty"] == 0
