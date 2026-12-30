"""The node API key must stay on requests to the configured private node."""

import httpx
import pytest

from ergo_agent.core.node import ErgoNode, ErgoNodeError
from ergo_agent.core.wallet import Wallet

ADDRESS = "9iPgSVU3yrRnTxtJC6hYA7bS5mMqZtjeJHrT3fNdLV7JZVpY5By"
BOX = {"boxId": "box-id", "value": 1_000_000, "ergoTree": "10010101d17300"}


@pytest.mark.parametrize("node_url", ["https://own-node.example:9053", "https://api.ergoplatform.com"])
def test_public_methods_and_fallbacks_scope_key(monkeypatch, node_url):
    seen = []
    mode = {"fallback": False, "timeout": False}

    def handle(request):
        url = str(request.url)
        seen.append((url, request.headers.get("api_key")))
        path = request.url.path
        if path.startswith("/blockchain/box/") or path.startswith("/utxo/"):
            return httpx.Response(404)
        if path == "/transactions" and request.method == "POST":
            if mode["timeout"]:
                raise httpx.ReadTimeout("mock timeout")
            if mode["fallback"]:
                return httpx.Response(400, text="should be in UTXO")
            return httpx.Response(200, json="tx-id")
        if path.endswith("/networkState"):
            data = {"height": 1}
        elif path.endswith("/balance/total"):
            data = {"confirmed": {"nanoErgs": 0, "tokens": []}}
        elif "/boxes/unspent/" in path:
            data = {"items": [BOX]}
        elif path.endswith("/boxes/box-id"):
            data = BOX
        elif path.endswith("/transactions/tx-id"):
            data = {"inputs": [], "outputs": []}
        elif path.endswith("/mempool/transactions/submit"):
            data = {"id": "tx-id"}
        elif "/mempool/" in path or path.endswith("/transactions") and request.method == "GET":
            data = {"items": []}
        elif path.endswith("/script/p2sAddress"):
            data = {"address": "script-address"}
        elif path.endswith("/wallet/transaction/sign"):
            data = {"id": "signed"}
        else:
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")
        return httpx.Response(200, json=data)

    original_client = httpx.Client
    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original_client(transport=transport, **kwargs)
    )
    node = ErgoNode(node_url=node_url, api_key="test-key")
    assert "api_key" not in node._client.headers

    assert node.get_height() == 1
    assert node.get_network_info()["height"] == 1
    assert node.get_balance(ADDRESS).erg == 0
    assert node.get_unspent_boxes(ADDRESS)
    assert node.get_box_by_id("box-id")
    assert node.get_boxes_by_token_id("token-id")
    assert node.get_boxes_by_ergo_tree("tree")
    assert node.get_transaction("tx-id")
    assert node.get_mempool_transactions(ADDRESS) == []
    assert node.get_transaction_history(ADDRESS) == []
    assert node.get_oracle_pool_box("token-id")
    assert node.submit_transaction({"id": "signed"}) == "tx-id"
    mode["fallback"] = True
    assert node.submit_transaction({"id": "signed"}) == "tx-id"
    mode["fallback"] = False
    mode["timeout"] = True
    with pytest.raises(ErgoNodeError, match="timed out"):
        node.submit_transaction({"id": "signed"})
    mode["timeout"] = False
    assert node.compile_script("{ sigmaProp(true) }")["address"] == "script-address"
    assert node.compile_script("{ sigmaProp(true) }", compile_node_url=node_url)
    Wallet.from_node_wallet(ADDRESS).sign_transaction(
        {"inputs": [{"boxId": "box-id"}]}, node
    )
    node.close()

    assert any("/wallet/transaction/sign" in url for url, _ in seen)
    assert any("node.ergo.watch" in url for url, _ in seen)
    assert any("/api/v1/mempool/transactions/submit" in url for url, _ in seen)
    for url, key in seen:
        if url.startswith("https://own-node.example:9053/") and "/script/" not in url:
            assert key == "test-key"
        else:
            assert key is None


@pytest.mark.parametrize(
    "node_url",
    [
        "https://API.ERGOPLATFORM.COM", "HTTPS://api.ergoplatform.com",
        "https://api.ergoplatform.com:443", "http://api.ergoplatform.com",
        "https://api.ergoplatform.com/api", "https://api.ergoplatform.com.",
        "https://API-TESTNET.ERGOPLATFORM.COM:443",
        "https://NODE.ERGO.WATCH./node",
    ],
)
def test_public_host_spellings_never_receive_key(monkeypatch, node_url):
    seen = []

    def handle(request):
        seen.append((str(request.url), request.headers.get("api_key")))
        if request.url.path.endswith("/networkState"):
            return httpx.Response(200, json={"height": 1})
        return httpx.Response(200, json="tx-id")

    original_client = httpx.Client
    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original_client(transport=transport, **kwargs)
    )
    node = ErgoNode(
        node_url=node_url, explorer_url="https://explorer.example", api_key="test-key"
    )
    assert node._node_headers() == {}
    assert node.get_height() == 1
    assert node.submit_transaction({"id": "signed"}) == "tx-id"
    assert all(key is None for _, key in seen)
    node.close()


@pytest.mark.parametrize(
    "node_url",
    ["http://own-node.example:9053", "HTTPS://OWN-NODE.EXAMPLE:9053/api", "https://own-node.example."],
)
def test_private_host_spellings_keep_key(node_url):
    node = ErgoNode(node_url=node_url, api_key="test-key")
    assert node._node_headers() == {"api_key": "test-key"}
    node.close()


def test_redirect_does_not_follow_with_key(monkeypatch):
    seen = []

    def handle(request):
        seen.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://api.ergoplatform.com/"})

    original_client = httpx.Client
    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original_client(transport=transport, **kwargs)
    )
    node = ErgoNode(node_url="http://own-node.example:9053", api_key="test-key")
    with pytest.raises(ErgoNodeError, match="Transaction rejected"):
        node.submit_transaction({"id": "signed"})
    assert len(seen) == 1
    node.close()
