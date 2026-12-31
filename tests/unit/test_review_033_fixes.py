"""Regression tests for ergo-agent-sdk 0.3.3 fixes from the Fable 5.2 PyPI 0.3.2 trial."""

import json
from unittest.mock import MagicMock

import httpx
import pytest

from ergo_agent.core.models import Balance
from ergo_agent.core.node import ErgoNode, ErgoNodeError
from ergo_agent.defi.spectrum import SpectrumDEXError
from ergo_agent.tools import ErgoToolkit, SafetyConfig

WALLET = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"
TX_ID = "ab" * 32
BLOCK_ID = "cd" * 32


def _node_with_handler(handler):
    node = ErgoNode(node_url="http://node.local:9053", explorer_url="http://explorer.local:9050")
    node._client = httpx.Client(transport=httpx.MockTransport(handler))
    return node


def test_depth_zero_included_tx_returns_pending_not_not_found():
    def handler(req):
        if "/mempool/transactions/byAddress/" in req.url.path:
            return httpx.Response(200, json={"items": []})
        return httpx.Response(
            200,
            json={
                "id": TX_ID,
                "blockId": BLOCK_ID,
                "inclusionHeight": 4500,
                "numConfirmations": 0,
                "inputs": [],
                "outputs": [],
            },
        )

    toolkit = ErgoToolkit(_node_with_handler(handler), MagicMock(address=WALLET))
    status = toolkit.get_transaction_status(TX_ID)
    assert status["status"] == "pending"
    assert status["confirmations"] == 0
    assert status["block_id"] == BLOCK_ID
    assert status["inclusion_height"] == 4500
    assert "0 confirmations" in status["note"]

    via_tool = json.loads(toolkit.execute_tool("get_transaction_status", {"tx_id": TX_ID}))
    assert via_tool == status


def test_malformed_depth_zero_does_not_claim_block_inclusion():
    for bad in (
        {"id": TX_ID, "blockId": "", "inclusionHeight": 4500, "numConfirmations": 0},
        {"id": TX_ID, "blockId": BLOCK_ID, "inclusionHeight": None, "numConfirmations": 0},
        {"id": TX_ID, "blockId": BLOCK_ID, "inclusionHeight": True, "numConfirmations": 0},
        {"id": TX_ID, "blockId": BLOCK_ID, "inclusionHeight": -1, "numConfirmations": 0},
    ):
        def handler(req, payload=bad):
            if "/mempool/transactions/byAddress/" in req.url.path:
                return httpx.Response(200, json={"items": []})
            return httpx.Response(200, json=payload)

        toolkit = ErgoToolkit(_node_with_handler(handler), MagicMock(address=WALLET))
        status = toolkit.get_transaction_status(TX_ID)
        assert status["status"] == "not_found"


def test_get_erg_price_raises_when_oracle_and_spectrum_both_fail():
    node = MagicMock()
    toolkit = ErgoToolkit(node, MagicMock(address=WALLET))
    toolkit._oracle.get_erg_usd_price = MagicMock(side_effect=ErgoNodeError("Oracle box not found"))

    for bad_fallback in (
        MagicMock(side_effect=SpectrumDEXError("Spectrum unreachable")),
        MagicMock(return_value=0.0),
        MagicMock(return_value=-1.0),
        MagicMock(return_value=float("nan")),
        MagicMock(return_value=float("inf")),
    ):
        toolkit._spectrum.get_erg_price_in_sigusd = bad_fallback
        with pytest.raises(ErgoNodeError):
            toolkit.get_erg_price()

        tool_out = json.loads(toolkit.execute_tool("get_erg_price", {}))
        assert "error" in tool_out
        assert "erg_usd" not in tool_out


def test_get_erg_price_falls_back_when_oracle_is_nonpositive_and_spectrum_valid():
    node = MagicMock()
    toolkit = ErgoToolkit(node, MagicMock(address=WALLET))
    toolkit._oracle.get_erg_usd_price = MagicMock(return_value=0.0)
    toolkit._spectrum.get_erg_price_in_sigusd = MagicMock(return_value=1.23456)

    res = toolkit.get_erg_price()
    assert res["erg_usd"] == 1.2346
    assert res["source"] == "Spectrum DEX spot price"


def test_get_wallet_balance_includes_exact_erg_nanoerg():
    node = MagicMock()
    node.get_balance.return_value = Balance(address=WALLET, erg=2.01, erg_nanoerg=2_010_000_000, tokens=[])
    toolkit = ErgoToolkit(node, MagicMock(address=WALLET))

    bal = toolkit.get_wallet_balance()
    assert bal["erg_nanoerg"] == 2_010_000_000
    assert bal["erg"] == 2.01


def test_safety_status_rounds_daily_erg_remaining_to_nanoerg():
    safety = SafetyConfig(max_erg_per_tx=2.5, max_erg_per_day=3.0)
    safety.record_action(erg_spent=2.01)
    safety.record_action(erg_spent=0.50)

    status = safety.get_status()
    assert status["daily_erg_spent"] == 2.51
    assert status["daily_erg_remaining"] == 0.49


def test_readme_documents_external_apis_safety_violation_and_status_fields():
    import pathlib

    readme = (pathlib.Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
    for required in (
        "api.spectrum.fi",
        "api.tokenjay.app",
        "api.llama.fi",
        "SafetyViolation",
        "block_id",
        "inclusion_height",
        "erg_nanoerg",
    ):
        assert required in readme, f"README missing {required}"
    assert "\u2014" not in readme and "\u2013" not in readme
