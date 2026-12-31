"""Regression tests covering all findings from the 0.3.2 independent review."""

from __future__ import annotations

import inspect
import json
import math
import sys
import time
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

from ergo_agent.core.address import address_to_ergo_tree
from ergo_agent.core.builder import (
    MIN_BOX_VALUE_NANOERG,
    MIN_FEE_NANOERG,
    TransactionBuilder,
    TransactionBuilderError,
)
from ergo_agent.core.models import NANOERG_PER_ERG, Box, Token
from ergo_agent.core.node import ErgoNode, ErgoNodeError, SubmissionUnknown
from ergo_agent.core.wallet import Wallet, WalletError
from ergo_agent.tools import ErgoToolkit, SafetyConfig, SafetyViolation

WALLET = "3WyiE1JvoThnR19bNKhr4vZCaoATZAi2avQKSGLihy4fCzfiHcJW"
SHOP = "3WwRq8EdkgiBsG2EFeGXpNaYbCXgQJ8PWxpiZC2qj4Yzokiv5Y5J"
TREE = address_to_ergo_tree(WALLET)
SHOP_TREE = address_to_ergo_tree(SHOP)
TX_ID = "ab" * 32
OTHER_TX_ID = "cd" * 32


def _make_node(handler, url="http://127.0.0.1:9053"):
    node = ErgoNode(node_url=url, api_key="key")
    node._client = httpx.Client(transport=httpx.MockTransport(handler))
    return node


def _raw_box(box_id, value_nanoerg, tree=TREE, creation_height=1, assets=()):
    return {
        "boxId": box_id,
        "value": value_nanoerg,
        "ergoTree": tree,
        "creationHeight": creation_height,
        "assets": list(assets),
        "additionalRegisters": {},
        "transactionId": TX_ID,
        "index": 0,
    }


# ------------------------------------------------------------------
# B1: submit_transaction rejects non-matching or malformed 200 bodies
# ------------------------------------------------------------------


@pytest.mark.parametrize(
    "response_factory",
    [
        lambda: httpx.Response(200, json={}),
        lambda: httpx.Response(200, json={"error": "x"}),
        lambda: httpx.Response(200, json={"id": None}),
        lambda: httpx.Response(200, content=b"null", headers={"content-type": "application/json"}),
        lambda: httpx.Response(200, json=[]),
        lambda: httpx.Response(200, json="ok"),
        lambda: httpx.Response(200, json=OTHER_TX_ID),
        lambda: httpx.Response(200, json={"id": OTHER_TX_ID}),
        lambda: httpx.Response(200, json={"id": "not-hex"}),
    ],
)
def test_b1_submit_rejects_unexpected_200_body(response_factory):
    node = _make_node(lambda req: response_factory())
    with pytest.raises(SubmissionUnknown) as exc:
        node.submit_transaction({"id": TX_ID})
    assert exc.value.tx_id == TX_ID


def test_b1_submit_accepts_matching_64_hex_string_and_dict():
    for body in (TX_ID, {"id": TX_ID}):
        node = _make_node(lambda req, b=body: httpx.Response(200, json=b))
        assert node.submit_transaction({"id": TX_ID}) == TX_ID


# ------------------------------------------------------------------
# B2: get_transaction / get_transaction_status reject unconfirmed/corrupt 200
# ------------------------------------------------------------------


def test_b2_get_transaction_status_never_confirms_malformed_or_zero_conf():
    for body in (
        {},
        {"id": TX_ID, "blockId": None, "inclusionHeight": 100, "numConfirmations": 1},
        {"id": TX_ID, "blockId": "ef" * 32, "inclusionHeight": 100, "numConfirmations": 0},
        {"id": TX_ID, "blockId": "ef" * 32, "inclusionHeight": True, "numConfirmations": 2},
    ):
        def handler(req, b=body):
            if "/mempool/transactions/byAddress/" in req.url.path:
                return httpx.Response(200, json={"items": []})
            return httpx.Response(200, json=b)

        node = _make_node(handler)
        toolkit = ErgoToolkit(node, MagicMock(address=WALLET))
        result = toolkit.get_transaction_status(TX_ID)
        assert result["status"] != "confirmed"

    # Non-dict JSON (null), empty/HTML 200, and mismatched tx_id raise ErgoNodeError
    bad_responses = [
        lambda: httpx.Response(200, content=b"null", headers={"content-type": "application/json"}),
        lambda: httpx.Response(200, text="<html>bad gateway</html>"),
        lambda: httpx.Response(
            200, json={"id": OTHER_TX_ID, "blockId": "ef" * 32, "inclusionHeight": 100, "numConfirmations": 5}
        ),
    ]
    for make_resp in bad_responses:
        node = _make_node(lambda req, r=make_resp: r())
        with pytest.raises(ErgoNodeError):
            node.get_transaction(TX_ID)
        with pytest.raises(ErgoNodeError):
            ErgoToolkit(node, MagicMock(address=WALLET)).get_transaction_status(TX_ID)


# ------------------------------------------------------------------
# B3: get_spendable_boxes strict fixpoint closure & bad mempool response
# ------------------------------------------------------------------


def test_b3_rejects_stranger_two_hop_and_mixed_unconfirmed_txs():
    confirmed = [_raw_box("ours_0", 5 * NANOERG_PER_ERG)]
    waiting = [
        # Stranger 2-hop chain paying our tree: s0 -> s1 -> s2
        {"id": "s1tx", "inputs": [{"boxId": "s0"}], "outputs": [_raw_box("s1", 20 * NANOERG_PER_ERG)]},
        {"id": "s2tx", "inputs": [{"boxId": "s1"}], "outputs": [_raw_box("s2", 20 * NANOERG_PER_ERG)]},
        # Mixed tx spending our confirmed box + unconfirmed stranger box
        {
            "id": "mixtx",
            "inputs": [{"boxId": "ours_0"}, {"boxId": "stranger_unconf"}],
            "outputs": [_raw_box("mixed_out", 25 * NANOERG_PER_ERG)],
        },
    ]

    def handler(req):
        if req.url.path.startswith("/api/v1/boxes/unspent/byAddress/"):
            return httpx.Response(200, json={"items": confirmed})
        return httpx.Response(200, json=waiting)

    node = _make_node(handler)
    # ours_0 is spent in mempool; neither s1, s2, nor mixed_out is solely funded by confirmed own boxes
    assert node.get_spendable_boxes(WALLET) == []


@pytest.mark.parametrize(
    "response_factory",
    [
        lambda: httpx.Response(200, text="<html>oops</html>"),
        lambda: httpx.Response(200, content=b"null", headers={"content-type": "application/json"}),
        lambda: httpx.Response(200, json={"error": "bad"}),
    ],
)
def test_b3_bad_200_mempool_payload_raises_node_error(response_factory):
    def handler(req):
        if req.url.path.startswith("/api/v1/boxes/unspent/byAddress/"):
            return httpx.Response(200, json={"items": [_raw_box("ours_0", 5 * NANOERG_PER_ERG)]})
        return response_factory()

    node = _make_node(handler)
    with pytest.raises(ErgoNodeError):
        node.get_spendable_boxes(WALLET)


# ------------------------------------------------------------------
# B4 + M1 + m2: SafetyConfig validation, clock setback, atomic save, single read
# ------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        '{"actions": [], "spent": [[1700000000, NaN]]}',
        '{"actions": [], "spent": [[1700000000, Infinity]]}',
        '{"actions": [], "spent": [[1700000000, -100]]}',
        '{"actions": [true], "spent": []}',
        '{"actions": [], "spent": [[1700000000, true]]}',
        '"123"',
        "{}",
        '{"actions": "bad", "spent": []}',
    ],
)
def test_b4_damaged_state_file_rejected(tmp_path, content):
    path = tmp_path / "limits.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SafetyViolation):
        SafetyConfig(state_file=str(path))


@pytest.mark.parametrize("bad_amount", [math.nan, math.inf, -math.inf, -1.0, True])
def test_b4_validate_send_rejects_non_finite_negative_or_bool(bad_amount):
    cfg = SafetyConfig(max_erg_per_tx=10.0, max_erg_per_day=50.0)
    with pytest.raises(SafetyViolation):
        cfg.validate_send(bad_amount, WALLET)


def test_m1_clock_setback_still_drops_expired_actions():
    now = time.time()
    cfg = SafetyConfig(rate_limit_per_hour=2)
    # Future timestamp at head (after clock setback) followed by expired timestamp
    cfg._action_timestamps.extend([now + 600, now - 4000])
    assert cfg.get_status()["actions_last_hour"] == 1


def test_m2_failed_save_does_not_mutate_memory_or_leave_tmp_and_reserve_reads_once(tmp_path, monkeypatch):
    path = tmp_path / "limits.json"
    cfg = SafetyConfig(max_erg_per_tx=5.0, max_erg_per_day=10.0, state_file=str(path))
    cfg.record_action(1.0)

    # Count json.load calls during reserve(): must read disk once
    real_load = json.load
    reads = []

    def counting_load(*args, **kwargs):
        reads.append(1)
        return real_load(*args, **kwargs)

    monkeypatch.setattr("ergo_agent.tools.safety.json.load", counting_load)
    cfg.reserve(1.0, WALLET)
    assert len(reads) == 1
    assert cfg.get_status()["daily_erg_spent"] == 2.0

    # Failed os.replace must not mutate in-memory state and must clean up .tmp file
    monkeypatch.setattr("os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("disk full")))
    with pytest.raises(SafetyViolation):
        cfg.record_action(3.0)
    assert list(tmp_path.glob("*.tmp")) == []
    assert cfg._daily_spend_log and sum(e for _, e in cfg._daily_spend_log) == 2.0


# ------------------------------------------------------------------
# M2: mint_token checks and reserves consistent 0.001 ERG
# ------------------------------------------------------------------


def test_m2_mint_token_consistent_cap_check_and_reserve(monkeypatch):
    monkeypatch.setattr(
        "ergo_agent.core.builder.TransactionBuilder.build",
        lambda self: {"inputs": [{"boxId": "ef" * 32}]},
    )
    node = MagicMock()
    node.submit_transaction.return_value = TX_ID
    wallet = MagicMock(address=WALLET, read_only=False)
    wallet.sign_transaction.return_value = {"id": TX_ID}
    safety = SafetyConfig(max_erg_per_tx=0.001, max_erg_per_day=0.001, allowed_contracts=[WALLET])
    toolkit = ErgoToolkit(node, wallet, safety)
    result = toolkit.mint_token("T", "D", 10, 0)
    assert result["status"] == "submitted"
    assert toolkit.get_safety_status()["daily_erg_spent"] == pytest.approx(0.001)


# ------------------------------------------------------------------
# M3: get_spendable_boxes paginates past 50 boxes
# ------------------------------------------------------------------


def test_m3_get_spendable_boxes_paginates_past_50_boxes():
    page1 = [_raw_box(f"dust-{i}", MIN_BOX_VALUE_NANOERG) for i in range(50)]
    page2 = [_raw_box(f"big-{i}", 5 * NANOERG_PER_ERG) for i in range(5)]

    def handler(req):
        if req.url.path.startswith("/api/v1/boxes/unspent/byAddress/"):
            offset = int(req.url.params.get("offset", "0"))
            return httpx.Response(200, json={"items": page1 if offset == 0 else page2})
        return httpx.Response(200, json=[])

    node = _make_node(handler)
    boxes = node.get_spendable_boxes(WALLET)
    assert len(boxes) == 55
    assert any(b.box_id == "big-0" for b in boxes)


# ------------------------------------------------------------------
# M4 + M5: 0.3.1 node compat, creationHeight floor, change edge cases
# ------------------------------------------------------------------


def test_m4_legacy_node_without_get_spendable_boxes_and_lagging_height():
    legacy_box = SimpleNamespace(
        box_id="box-1",
        value=5 * NANOERG_PER_ERG,
        ergo_tree=TREE,
        creation_height=101,
        tokens=[],
    )
    legacy_node = SimpleNamespace(
        node_url="http://127.0.0.1:9053",
        get_unspent_boxes=lambda addr: [legacy_box],
        get_height=lambda: 100,  # Explorer lagging behind box creation_height 101
    )
    wallet = SimpleNamespace(address=WALLET)
    tx = TransactionBuilder(legacy_node, wallet).send_funds(SHOP, 1.0).build()
    assert all(out["creationHeight"] == 101 for out in tx["outputs"])


def test_m5_zero_erg_token_change_rejected_or_funded_and_tokenless_dust_balanced():
    tok = Token(token_id="aa" * 32, amount=100)
    # Case 1: change_nanoerg == 0 with leftover tokens and no extra UTXOs -> must raise (no 0-ERG box)
    box_exact = Box(
        box_id="b1",
        value=MIN_BOX_VALUE_NANOERG + MIN_FEE_NANOERG,
        ergo_tree=TREE,
        creation_height=10,
        tokens=[tok],
    )
    node1 = SimpleNamespace(
        node_url="http://127.0.0.1:9053",
        get_spendable_boxes=lambda addr: [box_exact],
        get_height=lambda: 20,
    )
    with pytest.raises(TransactionBuilderError, match="token change box"):
        TransactionBuilder(node1, SimpleNamespace(address=WALLET)).send_funds(SHOP, 0.001).build()

    # Case 2: change_nanoerg == 0 with leftover tokens, extra box available -> picks extra box cleanly
    box_extra = Box(box_id="b2", value=2 * MIN_BOX_VALUE_NANOERG, ergo_tree=TREE, creation_height=10, tokens=[])
    node2 = SimpleNamespace(
        node_url="http://127.0.0.1:9053",
        get_spendable_boxes=lambda addr: [box_exact, box_extra],
        get_height=lambda: 20,
    )
    tx2 = TransactionBuilder(node2, SimpleNamespace(address=WALLET)).send_funds(SHOP, 0.001).build()
    assert sum(o["value"] for o in tx2["outputs"]) == box_exact.value + box_extra.value
    assert any(o["assets"] == [{"tokenId": "aa" * 32, "amount": 100}] and o["value"] >= MIN_BOX_VALUE_NANOERG for o in tx2["outputs"])

    # Case 3: tokenless dust change (0 < change < MIN_BOX_VALUE_NANOERG) with no extra boxes -> folded into fee, balanced!
    box_dust = Box(
        box_id="b3",
        value=MIN_BOX_VALUE_NANOERG + MIN_FEE_NANOERG + 500_000,
        ergo_tree=TREE,
        creation_height=10,
        tokens=[],
    )
    node3 = SimpleNamespace(
        node_url="http://127.0.0.1:9053",
        get_spendable_boxes=lambda addr: [box_dust],
        get_height=lambda: 20,
    )
    tx3 = TransactionBuilder(node3, SimpleNamespace(address=WALLET)).send_funds(SHOP, 0.001).build()
    assert sum(o["value"] for o in tx3["outputs"]) == box_dust.value
    assert len(tx3["outputs"]) == 2  # recipient + fee (with dust folded in)


# ------------------------------------------------------------------
# M6: LangChain tools parity, amount_token, and execute_tool delegation
# ------------------------------------------------------------------


def test_m6_langchain_tools_delegate_to_execute_tool_and_support_amount_token(monkeypatch):
    lc_mod = ModuleType("langchain_core")
    lc_tools_mod = ModuleType("langchain_core.tools")
    lc_tools_mod.tool = lambda fn: fn
    monkeypatch.setitem(sys.modules, "langchain_core", lc_mod)
    monkeypatch.setitem(sys.modules, "langchain_core.tools", lc_tools_mod)

    node = MagicMock()
    wallet = MagicMock(address=WALLET, read_only=False)
    safety = SafetyConfig(max_erg_per_tx=1.0, max_erg_per_day=2.0, allowed_contracts=[SHOP])
    toolkit = ErgoToolkit(node, wallet, safety)

    tools = {fn.__name__: fn for fn in toolkit.to_langchain_tools()}
    assert "amount_token" in inspect.signature(tools["get_swap_quote"]).parameters
    assert "submission_unknown" in (tools["send_funds"].__doc__ or "")

    # SafetyViolation returns structured JSON instead of raising
    res = json.loads(tools["send_funds"](to=SHOP, amount_erg=5.0))
    assert res["error"] == "safety_violation"

    # SubmissionUnknown returns structured JSON instead of raising
    monkeypatch.setattr(toolkit, "send_funds", lambda **_: (_ for _ in ()).throw(SubmissionUnknown(TX_ID, "timeout")))
    res_unknown = json.loads(tools["send_funds"](to=SHOP, amount_erg=0.5))
    assert res_unknown["error"] == "submission_unknown"
    assert res_unknown["tx_id"] == TX_ID


# ------------------------------------------------------------------
# m1: Wallet._sign_via_node validates dict + non-empty string id
# ------------------------------------------------------------------


@pytest.mark.parametrize(
    "response_factory",
    [
        lambda: httpx.Response(200, content=b"null", headers={"content-type": "application/json"}),
        lambda: httpx.Response(200, text="<html>bad</html>"),
        lambda: httpx.Response(200, json=[]),
        lambda: httpx.Response(200, json={}),
        lambda: httpx.Response(200, json={"id": ""}),
        lambda: httpx.Response(200, json={"id": "   "}),
        lambda: httpx.Response(200, json={"id": "1"}),
        lambda: httpx.Response(200, json={"id": 123}),
    ],
)
def test_m1_wallet_sign_via_node_rejects_bad_payload(response_factory):
    node = _make_node(lambda req: response_factory())
    wallet = Wallet.from_node_wallet(WALLET)
    with pytest.raises(WalletError):
        wallet.sign_transaction({"inputs": []}, node)


# ------------------------------------------------------------------
# Round 2 findings (Carbon): M1, M2, m1, m2, m3
# ------------------------------------------------------------------


def test_r2_m1_rescue_loop_does_not_mutate_unrescuable_or_explicit_only():
    nft = Token(token_id="bb" * 32, amount=1)
    # 1. Tokenless dust (400_000) + small NFT box (200_000) cannot reach 1_000_000 -> fold 400_000 into fee without pulling NFT!
    b1 = Box(box_id="b1", value=1_001_500_000, ergo_tree=TREE, creation_height=10, tokens=[])
    bnft = Box(box_id="bnft", value=200_000, ergo_tree=TREE, creation_height=10, tokens=[nft])
    node1 = SimpleNamespace(
        node_url="http://127.0.0.1:9053",
        get_spendable_boxes=lambda addr: [b1, bnft],
        get_height=lambda: 20,
    )
    tx1 = TransactionBuilder(node1, SimpleNamespace(address=WALLET)).send_funds(SHOP, 1.0).build()
    assert [i["boxId"] for i in tx1["inputs"]] == ["b1"]
    assert sum(o["value"] for o in tx1["outputs"]) == b1.value

    # 2. Small tokenless box (300_000) that cannot reach 1_000_000 must NOT be swept into fee!
    b_small = Box(box_id="bsmall", value=300_000, ergo_tree=TREE, creation_height=10, tokens=[])
    node2 = SimpleNamespace(
        node_url="http://127.0.0.1:9053",
        get_spendable_boxes=lambda addr: [b1, b_small],
        get_height=lambda: 20,
    )
    tx2 = TransactionBuilder(node2, SimpleNamespace(address=WALLET)).send_funds(SHOP, 1.0).build()
    assert [i["boxId"] for i in tx2["inputs"]] == ["b1"]
    assert sum(o["value"] for o in tx2["outputs"]) == b1.value

    # 3. Explicit-only with tokenless dust does NOT fetch or append unsolicited wallet boxes
    c_box = Box(box_id="c_box", value=2_500_000, ergo_tree=TREE, creation_height=10, tokens=[])
    called = []
    node3 = SimpleNamespace(
        node_url="http://127.0.0.1:9053",
        get_spendable_boxes=lambda addr: (called.append(addr), [Box(box_id="w1", value=5_000_000, ergo_tree=TREE, creation_height=10, tokens=[])])[1],
        get_height=lambda: 20,
    )
    tx3 = (
        TransactionBuilder(node3, SimpleNamespace(address=WALLET))
        .with_input(c_box)
        .add_output_raw(ergo_tree=SHOP_TREE, value_nanoerg=1_000_000)
        .build()
    )
    assert called == []
    assert [i["boxId"] for i in tx3["inputs"]] == ["c_box"]
    assert sum(o["value"] for o in tx3["outputs"]) == c_box.value


def test_r2_m2_mempool_malformed_inputs_and_outputs_raise_node_error():
    confirmed = [_raw_box("ours_0", 5 * NANOERG_PER_ERG)]
    bad_waitings = [
        [{"id": "t1", "inputs": [{"boxId": "ours_0"}, {"boxId": None}], "outputs": [_raw_box("mixed", 20 * NANOERG_PER_ERG)]}],
        [{"id": "t2", "inputs": [], "outputs": [_raw_box("x", 1 * NANOERG_PER_ERG)]}],
        [{"id": "t3", "inputs": [{"boxId": "ours_0"}], "outputs": [{"ergoTree": TREE}]}],  # missing boxId/value
        [{"id": "t4", "inputs": [{"boxId": "ours_0"}], "outputs": ["not-a-dict"]}],
    ]
    for waiting in bad_waitings:
        def handler(req, w=waiting):
            if req.url.path.startswith("/api/v1/boxes/unspent/byAddress/"):
                return httpx.Response(200, json={"items": confirmed})
            return httpx.Response(200, json=w)

        node = _make_node(handler)
        with pytest.raises(ErgoNodeError):
            node.get_spendable_boxes(WALLET)


def test_r2_m1_non_positive_or_bool_token_amounts_rejected():
    node = MagicMock()
    wallet = MagicMock(address=WALLET, read_only=False)
    toolkit = ErgoToolkit(node, wallet, SafetyConfig(dry_run=True, allowed_contracts=[SHOP, WALLET]))
    for bad_tokens in ({"aa" * 32: -50}, {"aa" * 32: 0}, {"aa" * 32: True}, {"": 1}):
        with pytest.raises(ValueError):
            toolkit.send_funds(SHOP, 1.0, bad_tokens)
        with pytest.raises(TransactionBuilderError):
            TransactionBuilder(node, wallet).send_funds(SHOP, 1.0, bad_tokens)
    for bad_amt, bad_dec in ((0, 0), (-1, 0), (True, 0), (10, -1), (10, True)):
        with pytest.raises(ValueError):
            toolkit.mint_token("T", "D", bad_amt, bad_dec)
        with pytest.raises(TransactionBuilderError):
            TransactionBuilder(node, wallet).mint_token("T", "D", bad_amt, bad_dec)


def test_r2_m2_mempool_fallback_malformed_json_raises_node_error():
    bad_bodies = [
        lambda: httpx.Response(200, content=b"null", headers={"content-type": "application/json"}),
        lambda: httpx.Response(200, json=[]),
        lambda: httpx.Response(200, json={"items": None}),
        lambda: httpx.Response(200, json={"items": [None]}),
    ]
    for make_resp in bad_bodies:
        node = _make_node(lambda req, r=make_resp: r())
        with pytest.raises(ErgoNodeError):
            node.get_mempool_transactions(WALLET)


def test_r2_m3_huge_int_overflow_raises_safety_violation(tmp_path):
    huge = "1" + "0" * 400
    path = tmp_path / "limits.json"
    path.write_text(f'{{"actions": [], "spent": [[1700000000, {huge}]]}}', encoding="utf-8")
    with pytest.raises(SafetyViolation):
        SafetyConfig(state_file=str(path))
    with pytest.raises(SafetyViolation):
        SafetyConfig().validate_send(10**400, WALLET)
