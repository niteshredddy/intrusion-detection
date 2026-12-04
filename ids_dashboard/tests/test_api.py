"""Automated API tests for the IDS-MTran dashboard (mock mode)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

DASHBOARD_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DASHBOARD_DIR))

os.environ["IDS_MOCK"] = "1"
from backend.app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.fixture(scope="module")
def mock_model_id(client: TestClient) -> str:
    r = client.get("/api/models")
    assert r.status_code == 200
    models = r.json()
    assert len(models) >= 1
    mock_models = [m for m in models if m["mock"]]
    assert len(mock_models) == 1
    return mock_models[0]["id"]


def test_frontend_and_health(client: TestClient):
    r = client.get("/")
    assert r.status_code == 200
    assert "IDS-MTran" in r.text

    h = client.get("/api/health")
    assert h.status_code == 200
    data = h.json()
    assert data["ok"] is True
    assert data["mock"] is True
    assert data["models"] >= 1


def test_models_metrics_history_compare(client: TestClient, mock_model_id: str):
    r = client.get(f"/api/models/{mock_model_id}/metrics")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["id"] == mock_model_id
    assert "DoS" in body["classes"]

    h = client.get(f"/api/models/{mock_model_id}/history")
    assert h.status_code == 200
    assert h.json() == []

    f = client.get(f"/api/models/{mock_model_id}/files/confusion_matrix.png")
    assert f.status_code == 404

    cmp = client.get("/api/compare", params={"dataset": "nsl_kdd", "task": "multi", "split": "paper"})
    assert cmp.status_code == 200
    assert any(row["id"] == mock_model_id for row in cmp.json())

    missing = client.get("/api/models/nonexistent/metrics")
    assert missing.status_code == 404


def test_predict_one(client: TestClient, mock_model_id: str):
    r = client.post(
        "/api/predict",
        json={
            "model": mock_model_id,
            "record": {"protocol_type": "tcp", "service": "http", "src_bytes": 120, "dst_bytes": 450, "count": 4},
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert "prediction" in body
    assert 0.0 <= body["confidence"] <= 1.0
    assert isinstance(body["is_attack"], bool)

    bad = client.post("/api/predict", json={"model": mock_model_id, "record": {"protocol_type": "tcp"}})
    assert bad.status_code == 400


def test_predict_batch_valid_empty_and_nonfinite(client: TestClient, mock_model_id: str):
    csv_ok = b"protocol_type,service,src_bytes,dst_bytes,count\ntcp,http,100,200,5\nudp,domain_u,NaN,Infinity,2\n"
    r = client.post(
        "/api/predict/batch",
        data={"model": mock_model_id},
        files={"file": ("sample.csv", csv_ok, "text/csv")},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["n"] == 2
    assert len(body["rows"]) == 2
    # Non-finite values in preview must sanitize to None (null in JSON)
    assert body["rows"][1]["preview"]["src_bytes"] is None
    assert body["rows"][1]["preview"]["dst_bytes"] is None

    csv_empty = b"protocol_type,service,src_bytes,dst_bytes,count\n"
    r_empty = client.post(
        "/api/predict/batch",
        data={"model": mock_model_id},
        files={"file": ("empty.csv", csv_empty, "text/csv")},
    )
    assert r_empty.status_code == 400

    csv_missing = b"protocol_type,service\ntcp,http\n"
    r_miss = client.post(
        "/api/predict/batch",
        data={"model": mock_model_id},
        files={"file": ("missing.csv", csv_missing, "text/csv")},
    )
    assert r_miss.status_code == 400


def test_demo_stream(client: TestClient, mock_model_id: str):
    with client.stream("GET", f"/api/demo/stream?model={mock_model_id}&rate=20&attack_share=0.5") as resp:
        assert resp.status_code == 200
        events = []
        for line in resp.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
                if len(events) >= 3:
                    break
        assert len(events) == 3
        assert events[0]["model"] == mock_model_id
        assert "pred" in events[1]
        assert "conf" in events[1]


def test_ingest_and_recent(client: TestClient, mock_model_id: str):
    assert client.post("/api/ingest/clear").status_code == 200

    flows = [
        {
            "IPV4_SRC_ADDR": "172.28.0.50",
            "IPV4_DST_ADDR": "172.28.0.10",
            "L4_SRC_PORT": 50000 + i,
            "L4_DST_PORT": 8080,
            "PROTOCOL": 6,
            "IN_BYTES": 120,
            "IN_PKTS": 2,
            "OUT_BYTES": 0,
            "OUT_PKTS": 0,
            "ts": 1700000000.0 + i,
        }
        for i in range(4)
    ]
    r = client.post("/api/ingest", json={"model": mock_model_id, "flows": flows})
    assert r.status_code == 200
    body = r.json()
    assert body["model"] == mock_model_id
    assert body["n"] == 4
    assert body["stored_total"] == 4
    assert len(body["detections"]) == 4
    assert body["detections"][0]["src_ip"] == "172.28.0.50"

    recent = client.get("/api/ingest/recent?limit=10").json()
    assert recent["total_seen"] == 4
    assert recent["stored"] == 4
    assert len(recent["items"]) == 4

    empty = client.post("/api/ingest", json={"flows": []})
    assert empty.status_code == 400

    assert client.post("/api/ingest/clear").status_code == 200
    assert client.get("/api/ingest/recent").json()["stored"] == 0


def test_incidents_grouping(client: TestClient, mock_model_id: str, monkeypatch):
    from backend import app as backend_app

    assert client.post("/api/ingest/clear").status_code == 200
    b = backend_app.reg.get(mock_model_id)

    def fake_predict(df):
        return ["DoS attacks-Slowloris"] * len(df), [0.97] * len(df)

    monkeypatch.setattr(b, "predict", fake_predict)

    flows = [
        {"IPV4_SRC_ADDR": "172.28.0.50", "IPV4_DST_ADDR": "172.28.0.10", "ts": 1000.0},
        {"IPV4_SRC_ADDR": "172.28.0.50", "IPV4_DST_ADDR": "172.28.0.10", "ts": 1030.0},
        # Outside 60s window -> separate incident
        {"IPV4_SRC_ADDR": "172.28.0.50", "IPV4_DST_ADDR": "172.28.0.10", "ts": 1200.0},
    ]
    r = client.post("/api/ingest", json={"model": b.id, "flows": flows})
    assert r.status_code == 200

    inc_res = client.get("/api/incidents?window_sec=60").json()
    assert inc_res["incident_count"] == 2
    newest, older = inc_res["incidents"][0], inc_res["incidents"][1]
    assert newest["count"] == 1
    assert older["count"] == 2
    assert older["duration_s"] == 30.0
    assert older["confidence"] == 0.97
    assert "DoS attacks-Slowloris from 172.28.0.50, 2 flows in 30 s, confidence 0.97" == older["summary"]

    assert client.post("/api/ingest/clear").status_code == 200


def test_lab_status_and_action_validation(client: TestClient):
    r = client.get("/api/lab/status")
    assert r.status_code == 200
    body = r.json()
    assert body["shop"]["target_ip"] == "172.28.0.10"
    assert body["shop"]["subnet"] == "172.28.0.0/24"
    assert "ingest_model" in body

    bad = client.post("/api/lab/action", json={"action": "arbitrary_cmd"})
    assert bad.status_code == 400


def test_public_demo_mode_blocks_lab_actions(client: TestClient, monkeypatch):
    monkeypatch.setenv("IDS_PUBLIC_DEMO", "1")
    h = client.get("/api/health").json()
    assert h["public_demo"] is True
    st = client.get("/api/lab/status").json()
    assert st["public_demo"] is True
    assert st["shop"]["online"] is False
    res = client.post("/api/lab/action", json={"action": "scan"})
    assert res.status_code == 403


def test_ingest_token_protection(client: TestClient, mock_model_id: str, monkeypatch):
    monkeypatch.setenv("IDS_INGEST_TOKEN", "secret-demo-token")
    r_unauth = client.post("/api/ingest", json={"model": mock_model_id, "flows": [{"protocol_type": "tcp"}]})
    assert r_unauth.status_code == 401
    r_auth = client.post(
        "/api/ingest",
        headers={"X-Ingest-Token": "secret-demo-token"},
        json={"model": mock_model_id, "flows": [{"protocol_type": "tcp", "service": "http", "src_bytes": 10, "dst_bytes": 20, "count": 1}]},
    )
    assert r_auth.status_code == 200
    assert client.post("/api/ingest/clear").status_code == 401
    assert client.post("/api/ingest/clear", headers={"X-Ingest-Token": "secret-demo-token"}).status_code == 200





