"""Tests for strict target network guard in run_lab_attack.py."""
from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

ATTACK_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ATTACK_DIR))

from run_lab_attack import TargetRefusedError, main, validate_lab_target  # noqa: E402


def test_allows_only_isolated_lab_subnet():
    assert validate_lab_target("172.28.0.10") == "172.28.0.10"
    assert validate_lab_target("172.28.0.50") == "172.28.0.50"

    def fake_shop_dns(host, *_args, **_kw):
        if host == "shop":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.28.0.10", 0))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    assert validate_lab_target("shop", resolver=fake_shop_dns) == "172.28.0.10"
    with pytest.raises(TargetRefusedError):
        validate_lab_target("example.com", resolver=fake_shop_dns)


@pytest.mark.parametrize(
    "bad_target",
    [
        "",
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.1",
        "8.8.8.8",
        "172.17.0.2",
        "172.28.1.10",
        "172.28.0.0",
        "172.28.0.255",
        "http://172.28.0.10:8080",
        "172.28.0.10:8080",
    ],
)
def test_refuses_outside_and_invalid_targets(bad_target: str):
    with pytest.raises(TargetRefusedError):
        validate_lab_target(bad_target)


def test_cli_exits_nonzero_for_external_target():
    rc = main(["--mode", "scan", "--target", "8.8.8.8"])
    assert rc == 2
