"""Isolated lab badminton e-commerce web store (FastAPI).

Designed strictly for the isolated Docker Compose lab network (no external exposure).
"""
from __future__ import annotations

import html
import secrets
from typing import Any

from fastapi import Cookie, FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

app = FastAPI(title="ShuttleCourt Badminton Store (Lab)")

PRODUCTS: list[dict[str, Any]] = [
    {
        "id": "astrox-99",
        "name": "Yonex Astrox 99 Pro",
        "category": "Rackets",
        "price": 249.00,
        "stock": 14,
        "desc": "Head-heavy offensive racket with Rotational Generator System for steep smashes.",
    },
    {
        "id": "thruster-f",
        "name": "Victor Thruster F Enhanced",
        "category": "Rackets",
        "price": 219.00,
        "stock": 9,
        "desc": "Balanced power frame with anti-torsion shaft for fast doubles rallies.",
    },
    {
        "id": "aeronaut-9000c",
        "name": "Li-Ning Aeronaut 9000C",
        "category": "Rackets",
        "price": 199.00,
        "stock": 11,
        "desc": "Aerodynamic air-stream channels for rapid swing speed and crisp net control.",
    },
    {
        "id": "as50-shuttles",
        "name": "Yonex Aerosensa 50 (12-pack)",
        "category": "Shuttlecocks",
        "price": 42.00,
        "stock": 60,
        "desc": "Tournament-grade goose feather shuttlecocks with stable flight trajectory.",
    },
    {
        "id": "pc-65z3",
        "name": "Yonex Power Cushion 65Z3",
        "category": "Shoes",
        "price": 139.00,
        "stock": 20,
        "desc": "Non-marking radial blade sole with shock-absorbing court cushioning.",
    },
    {
        "id": "bg80-string",
        "name": "Yonex BG80 Power String",
        "category": "Strings",
        "price": 14.50,
        "stock": 85,
        "desc": "0.68mm Vectran braided string for hard-hitting repulsion and crisp sound.",
    },
    {
        "id": "super-grap",
        "name": "Yonex Super Grap (3-pack)",
        "category": "Grips",
        "price": 8.50,
        "stock": 120,
        "desc": "Tacky polyurethane overgrip for moisture control during long matches.",
    },
    {
        "id": "tour-bag",
        "name": "Babolat X-Feel 6-Racket Bag",
        "category": "Bags",
        "price": 69.00,
        "stock": 16,
        "desc": "Insulated racket compartment plus ventilated shoe pocket.",
    },
]
PRODUCT_MAP = {p["id"]: p for p in PRODUCTS}

# Lab-only demo accounts (not production credentials).
DEMO_USERS = {
    "alice": "badminton123",
    "bob": "shuttle2024",
}

SESSIONS: dict[str, dict[str, Any]] = {}


def _get_session(sid: str | None) -> tuple[str, dict[str, Any], bool]:
    if sid and sid in SESSIONS:
        return sid, SESSIONS[sid], False
    new_sid = secrets.token_urlsafe(16)
    SESSIONS[new_sid] = {"user": None, "cart": {}, "orders": []}
    return new_sid, SESSIONS[new_sid], True


def _attach_cookie(response: Response, sid: str, is_new: bool) -> Response:
    if is_new:
        response.set_cookie("lab_sid", sid, httponly=True, samesite="lax")
    return response


def _cart_summary(cart: dict[str, int]) -> tuple[list[dict[str, Any]], float, int]:
    items = []
    subtotal = 0.0
    total_qty = 0
    for pid, qty in cart.items():
        prod = PRODUCT_MAP.get(pid)
        if not prod or qty <= 0:
            continue
        line = round(prod["price"] * qty, 2)
        subtotal += line
        total_qty += qty
        items.append({"product": prod, "qty": qty, "line_total": line})
    return items, round(subtotal, 2), total_qty


def _layout(title: str, session: dict[str, Any], body: str) -> str:
    _, _, qty = _cart_summary(session["cart"])
    user = session.get("user")
    auth_html = (
        f'<span>Signed in as <b>{html.escape(user)}</b></span> '
        '<form method="post" action="/logout" style="display:inline"><button class="btn">Logout</button></form>'
        if user
        else '<a class="btn" href="/login">Login</a>'
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · ShuttleCourt Lab</title>
<style>
  body{{font-family:system-ui,-apple-system,sans-serif;margin:0;background:#f5f7fb;color:#1b2430}}
  header{{background:#12344d;color:#fff;padding:14px 24px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px}}
  header a{{color:#fff;text-decoration:none;font-weight:600}}
  .nav{{display:flex;gap:14px;align-items:center}}
  main{{max-width:1020px;margin:24px auto;padding:0 16px}}
  .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:16px}}
  .card{{background:#fff;border:1px solid #dde3ec;border-radius:10px;padding:16px;display:flex;flex-direction:column;justify-content:space-between}}
  .btn{{background:#1c64f2;color:#fff;border:0;border-radius:6px;padding:7px 12px;cursor:pointer;font-size:14px;text-decoration:none;display:inline-block}}
  .btn.alt{{background:#eef2f7;color:#1b2430}}
  .price{{font-size:18px;font-weight:700;color:#0e7490}}
  .muted{{color:#5b6778;font-size:13px}}
  .err{{background:#fee2e2;color:#991b1b;padding:10px 12px;border-radius:6px;margin-bottom:12px}}
  .ok{{background:#dcfce7;color:#166534;padding:10px 12px;border-radius:6px;margin-bottom:12px}}
  input[type=text],input[type=password],input[type=number]{{padding:8px 10px;border:1px solid #cbd5e1;border-radius:6px}}
  table{{width:100%;border-collapse:collapse;background:#fff;border-radius:8px;overflow:hidden}}
  th,td{{padding:10px 12px;border-bottom:1px solid #e2e8f0;text-align:left}}
</style>
</head>
<body>
<header>
  <div><a href="/">🏸 ShuttleCourt Badminton Store</a> <small style="opacity:.75">(Isolated Lab)</small></div>
  <div class="nav">
    <a href="/">Products</a>
    <a href="/cart">Cart ({qty})</a>
    {auth_html}
  </div>
</header>
<main>{body}</main>
</body>
</html>"""


@app.get("/health")
def health():
    return {"ok": True, "service": "badminton-shop", "products": len(PRODUCTS)}


@app.get("/api/products")
def api_products(q: str = "", category: str = ""):
    ql = q.strip().lower()
    cl = category.strip().lower()
    items = [
        p
        for p in PRODUCTS
        if (not ql or ql in p["name"].lower() or ql in p["desc"].lower() or ql in p["category"].lower())
        and (not cl or p["category"].lower() == cl)
    ]
    return {"products": items}


@app.get("/", response_class=HTMLResponse)
def home(q: str = "", lab_sid: str | None = Cookie(default=None)):
    sid, sess, is_new = _get_session(lab_sid)
    ql = q.strip().lower()
    items = [p for p in PRODUCTS if not ql or ql in p["name"].lower() or ql in p["category"].lower()]
    cards = "".join(
        f"""<div class="card">
          <div>
            <div class="muted">{html.escape(p['category'])}</div>
            <h3 style="margin:6px 0"><a href="/product/{html.escape(p['id'])}" style="color:#12344d;text-decoration:none">{html.escape(p['name'])}</a></h3>
            <p class="muted">{html.escape(p['desc'])}</p>
          </div>
          <div>
            <div class="price">${p['price']:.2f}</div>
            <form method="post" action="/cart/add" style="margin-top:10px;display:flex;gap:8px">
              <input type="hidden" name="product_id" value="{html.escape(p['id'])}">
              <input type="number" name="qty" value="1" min="1" max="10" style="width:56px">
              <button class="btn" type="submit">Add to cart</button>
            </form>
          </div>
        </div>"""
        for p in items
    ) or '<p class="muted">No matching badminton gear found.</p>'
    body = f"""
    <form method="get" action="/" style="margin-bottom:18px;display:flex;gap:8px">
      <input type="text" name="q" value="{html.escape(q)}" placeholder="Search rackets, shuttles, shoes..." style="flex:1;max-width:360px">
      <button class="btn" type="submit">Search</button>
    </form>
    <div class="grid">{cards}</div>
    """
    return _attach_cookie(HTMLResponse(_layout("Storefront", sess, body)), sid, is_new)


@app.get("/product/{product_id}", response_class=HTMLResponse)
def product_detail(product_id: str, lab_sid: str | None = Cookie(default=None)):
    prod = PRODUCT_MAP.get(product_id)
    if not prod:
        raise HTTPException(404, "Product not found")
    sid, sess, is_new = _get_session(lab_sid)
    body = f"""
    <div class="card">
      <div class="muted">{html.escape(prod['category'])}</div>
      <h2>{html.escape(prod['name'])}</h2>
      <p>{html.escape(prod['desc'])}</p>
      <p class="price">${prod['price']:.2f} <span class="muted">({prod['stock']} in stock)</span></p>
      <form method="post" action="/cart/add" style="display:flex;gap:8px;align-items:center">
        <input type="hidden" name="product_id" value="{html.escape(prod['id'])}">
        <input type="number" name="qty" value="1" min="1" max="10" style="width:70px">
        <button class="btn" type="submit">Add to cart</button>
        <a class="btn alt" href="/">Back to store</a>
      </form>
    </div>"""
    return _attach_cookie(HTMLResponse(_layout(prod["name"], sess, body)), sid, is_new)


@app.get("/login", response_class=HTMLResponse)
def login_page(lab_sid: str | None = Cookie(default=None)):
    sid, sess, is_new = _get_session(lab_sid)
    body = """
    <div class="card" style="max-width:420px;margin:20px auto">
      <h2>Sign in</h2>
      <p class="muted">Demo accounts: <code>alice / badminton123</code> or <code>bob / shuttle2024</code></p>
      <form method="post" action="/login" style="display:flex;flex-direction:column;gap:10px">
        <label>Username <input type="text" name="username" required style="width:100%"></label>
        <label>Password <input type="password" name="password" required style="width:100%"></label>
        <button class="btn" type="submit">Login</button>
      </form>
    </div>"""
    return _attach_cookie(HTMLResponse(_layout("Login", sess, body)), sid, is_new)


@app.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    lab_sid: str | None = Cookie(default=None),
):
    sid, sess, is_new = _get_session(lab_sid)
    wants_json = "application/json" in request.headers.get("accept", "")
    expected = DEMO_USERS.get(username.strip())
    if expected is None or expected != password:
        if wants_json:
            raise HTTPException(401, "Invalid credentials")
        body = """
        <div class="card" style="max-width:420px;margin:20px auto">
          <h2>Sign in</h2>
          <div class="err">Invalid username or password.</div>
          <form method="post" action="/login" style="display:flex;flex-direction:column;gap:10px">
            <label>Username <input type="text" name="username" required style="width:100%"></label>
            <label>Password <input type="password" name="password" required style="width:100%"></label>
            <button class="btn" type="submit">Login</button>
          </form>
        </div>"""
        return _attach_cookie(HTMLResponse(_layout("Login", sess, body), status_code=401), sid, is_new)

    sess["user"] = username.strip()
    if wants_json:
        resp = Response(content=f'{{"ok":true,"user":"{html.escape(sess["user"])}"}}', media_type="application/json")
        return _attach_cookie(resp, sid, is_new)
    return _attach_cookie(RedirectResponse("/", status_code=303), sid, is_new)


@app.post("/logout")
def logout(lab_sid: str | None = Cookie(default=None)):
    sid, sess, is_new = _get_session(lab_sid)
    sess["user"] = None
    return _attach_cookie(RedirectResponse("/", status_code=303), sid, is_new)


@app.get("/api/cart")
def api_cart(lab_sid: str | None = Cookie(default=None)):
    sid, sess, is_new = _get_session(lab_sid)
    items, subtotal, qty = _cart_summary(sess["cart"])
    return {
        "user": sess["user"],
        "items": [{"id": i["product"]["id"], "name": i["product"]["name"], "qty": i["qty"], "line_total": i["line_total"]} for i in items],
        "subtotal": subtotal,
        "total_qty": qty,
    }


@app.get("/cart", response_class=HTMLResponse)
def cart_page(msg: str = "", lab_sid: str | None = Cookie(default=None)):
    sid, sess, is_new = _get_session(lab_sid)
    items, subtotal, _ = _cart_summary(sess["cart"])
    banner = f'<div class="ok">{html.escape(msg)}</div>' if msg else ""
    if not items:
        body = f'{banner}<div class="card"><h2>Your cart is empty</h2><p><a class="btn" href="/">Browse badminton gear</a></p></div>'
    else:
        rows = "".join(
            f"""<tr>
              <td>{html.escape(i['product']['name'])}</td>
              <td>${i['product']['price']:.2f}</td>
              <td>{i['qty']}</td>
              <td>${i['line_total']:.2f}</td>
              <td><form method="post" action="/cart/remove"><input type="hidden" name="product_id" value="{html.escape(i['product']['id'])}"><button class="btn alt" type="submit">Remove</button></form></td>
            </tr>"""
            for i in items
        )
        body = f"""{banner}
        <h2>Shopping Cart</h2>
        <table><thead><tr><th>Product</th><th>Price</th><th>Qty</th><th>Total</th><th></th></tr></thead><tbody>{rows}</tbody></table>
        <div class="card" style="margin-top:16px;flex-direction:row;align-items:center">
          <b>Subtotal: ${subtotal:.2f}</b>
          <form method="post" action="/cart/checkout"><button class="btn" type="submit">Place Order</button></form>
        </div>"""
    return _attach_cookie(HTMLResponse(_layout("Cart", sess, body)), sid, is_new)


@app.post("/cart/add")
def cart_add(
    product_id: str = Form(...),
    qty: int = Form(1),
    lab_sid: str | None = Cookie(default=None),
):
    if product_id not in PRODUCT_MAP:
        raise HTTPException(404, "Unknown product")
    if qty < 1 or qty > 50:
        raise HTTPException(400, "Quantity must be between 1 and 50")
    sid, sess, is_new = _get_session(lab_sid)
    sess["cart"][product_id] = sess["cart"].get(product_id, 0) + qty
    return _attach_cookie(RedirectResponse("/cart", status_code=303), sid, is_new)


@app.post("/cart/remove")
def cart_remove(product_id: str = Form(...), lab_sid: str | None = Cookie(default=None)):
    sid, sess, is_new = _get_session(lab_sid)
    sess["cart"].pop(product_id, None)
    return _attach_cookie(RedirectResponse("/cart", status_code=303), sid, is_new)


@app.post("/cart/checkout")
def cart_checkout(lab_sid: str | None = Cookie(default=None)):
    sid, sess, is_new = _get_session(lab_sid)
    items, subtotal, _ = _cart_summary(sess["cart"])
    if not items:
        raise HTTPException(400, "Cart is empty")
    order_id = f"ORD-{secrets.token_hex(3).upper()}"
    sess["orders"].append({"order_id": order_id, "subtotal": subtotal, "user": sess["user"]})
    sess["cart"].clear()
    return _attach_cookie(RedirectResponse(f"/cart?msg=Order+{order_id}+placed+(${subtotal:.2f})", status_code=303), sid, is_new)
