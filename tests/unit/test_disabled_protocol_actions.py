"""Unsafe protocol placeholders must refuse before constructing a transaction."""

import sys
from types import ModuleType
from unittest.mock import MagicMock, patch

import pytest

from ergo_agent.defi.rosen import RosenBridge
from ergo_agent.defi.sigmausd import SigmaUSD
from ergo_agent.defi.spectrum import SpectrumDEX
from ergo_agent.tools.safety import SafetyConfig
from ergo_agent.tools.toolkit import ErgoToolkit


@pytest.mark.parametrize("allowed", [None, ["spectrum", "sigmausd", "rosen"]])
@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize(
    "method,args,guide",
    [
        ("swap_erg_for_token", ("SigUSD", 1.0), "get_swap_quote"),
        ("bridge_assets", ("Cardano", "addr1", 1.0), "get_rosen_bridge_status"),
        ("mint_sigusd", (100,), "get_sigmausd_state"),
        ("redeem_sigusd", (100,), "get_sigmausd_state"),
        ("mint_sigmrsv", (100,), "get_sigmausd_state"),
        ("redeem_sigmrsv", (100,), "get_sigmausd_state"),
    ],
)
def test_toolkit_refuses_before_side_effects(allowed, dry_run, method, args, guide):
    node = MagicMock()
    wallet = MagicMock()
    wallet.read_only = False
    safety = (
        SafetyConfig(dry_run=dry_run)
        if allowed is None
        else SafetyConfig(allowed_contracts=allowed, dry_run=dry_run)
    )
    toolkit = ErgoToolkit(node, wallet, safety)
    toolkit._sigmausd.get_bank_state = MagicMock(
        return_value={"sigusd_price_nanoerg": 20_000_000, "sigrsv_price_nanoerg": 20_000_000}
    )
    toolkit._spectrum.get_quote = MagicMock()

    with patch("ergo_agent.core.builder.TransactionBuilder") as builder:
        with pytest.raises(RuntimeError, match="unavailable") as refusal:
            getattr(toolkit, method)(*args)
        builder.assert_not_called()
    assert guide in str(refusal.value)

    toolkit._sigmausd.get_bank_state.assert_not_called()
    toolkit._spectrum.get_quote.assert_not_called()
    node.submit_transaction.assert_not_called()
    wallet.sign_transaction.assert_not_called()


@pytest.mark.parametrize(
    "method,args",
    [
        ("build_mint_sigusd_tx", (100,)),
        ("build_mint_sigrsv_tx", (100,)),
        ("build_redeem_sigusd_tx", (100,)),
        ("build_redeem_sigrsv_tx", (100,)),
    ],
)
def test_sigmausd_builder_refuses_before_bank_or_node(method, args):
    node = MagicMock()
    client = SigmaUSD(node)
    client.get_bank_state = MagicMock()
    with patch("httpx.Client.get", side_effect=AssertionError("network call")):
        with pytest.raises(RuntimeError, match="unavailable") as refusal:
            getattr(client, method)(*args, MagicMock())
    assert "get_bank_state()" in str(refusal.value)
    client.get_bank_state.assert_not_called()
    node.get_unspent_boxes.assert_not_called()


def test_rosen_builder_refuses_before_node():
    node = MagicMock()
    with patch("httpx.Client.get", side_effect=AssertionError("network call")):
        with pytest.raises(RuntimeError, match="unavailable") as refusal:
            RosenBridge(node).build_bridge_tx("Cardano", "addr1", 1.0, {}, MagicMock())
    assert "get_bridge_status()" in str(refusal.value)
    node.get_unspent_boxes.assert_not_called()
    node._resolve_address_to_tree.assert_not_called()


def test_spectrum_builder_refuses_before_quote():
    dex = SpectrumDEX(MagicMock())
    dex.get_quote = MagicMock()
    with pytest.raises(RuntimeError, match="unavailable") as refusal:
        dex.build_swap_order("ERG", "SigUSD", 1.0, "9invalid")
    assert "get_quote()" in str(refusal.value)
    dex.get_quote.assert_not_called()


def test_spectrum_contract_accessor_refuses_and_bad_constants_are_absent():
    dex = SpectrumDEX(MagicMock())
    with pytest.raises(RuntimeError, match="unavailable.*truncated"):
        dex._get_swap_contract_ergo_tree("ERG", "SigUSD")
    for name in ("BANK_ADDRESS", "BANK_NFT_ID"):
        assert not hasattr(SigmaUSD, name)
    assert SigmaUSD.ORACLE_NFT_ID == (
        "011d3364de07e5a26f0c4eef0852cddb387039a921b7154ef3cab22c6eda887f"
    )
    assert not hasattr(RosenBridge, "ROSEN_BANK_ADDRESS")


def test_tool_lists_and_dispatch_do_not_offer_disabled_actions(monkeypatch):
    toolkit = ErgoToolkit(MagicMock(), MagicMock())
    disabled = {
        "swap_erg_for_token", "bridge_assets", "mint_sigusd", "redeem_sigusd",
        "mint_sigmrsv", "redeem_sigmrsv",
    }
    assert not disabled & {t["function"]["name"] for t in toolkit.to_openai_tools()}
    assert not disabled & {t["name"] for t in toolkit.to_anthropic_tools()}

    langchain = ModuleType("langchain_core")
    langchain_tools = ModuleType("langchain_core.tools")

    def fake_tool(fn):
        fn.name = fn.__name__
        return fn

    langchain_tools.tool = fake_tool
    monkeypatch.setitem(sys.modules, "langchain_core", langchain)
    monkeypatch.setitem(sys.modules, "langchain_core.tools", langchain_tools)
    assert not disabled & {tool.name for tool in toolkit.to_langchain_tools()}

    for name in disabled:
        assert "Unknown tool" in toolkit.execute_tool(name, {})


@pytest.mark.parametrize("dry_run", [False, True])
def test_treasury_proposal_refuses_before_safety_or_submission(dry_run):
    node = MagicMock()
    wallet = MagicMock()
    toolkit = ErgoToolkit(node, wallet, SafetyConfig(dry_run=dry_run))
    with pytest.raises(RuntimeError, match="unavailable.*governance contract"):
        toolkit.create_treasury_proposal("unlisted", "target", 9_999.0, "proposal")
    assert "Unknown tool" in toolkit.execute_tool("create_treasury_proposal", {})
    node.submit_transaction.assert_not_called()
    wallet.sign_transaction.assert_not_called()
